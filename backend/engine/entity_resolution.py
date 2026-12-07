from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Literal

from backend.config import get_settings
from backend.engine.llm_client import LLMClient, get_cache
from backend.schemas.kestrel import (
    CanonicalInvoice,
    CanonicalTransaction,
    ResolutionMethodLabel,
    ResolutionStatus,
)
from rapidfuzz import fuzz, process

TierMethod = Literal["REGEX", "FUZZY_DICT", "LLM_CACHED", "UNRESOLVED"]

MERCHANT_DICTIONARY: dict[str, str] = {
    "BPCL": "Bharat Petroleum Corporation Ltd",
    "BHARAT PETRO": "Bharat Petroleum Corporation Ltd",
    "IOCL": "Indian Oil Corporation Ltd",
    "HPCL": "Hindustan Petroleum Corporation Ltd",
    "BAJAJFIN": "Bajaj Finance Limited",
    "BAJAJ FIN": "Bajaj Finance Limited",
    "HDFC BANK": "HDFC Bank Ltd",
    "ICICI": "ICICI Bank Ltd",
    "STRIPE": "Stripe Inc.",
    "AMAZON WEB SERVICES": "Amazon Web Services, Inc.",
    "AWS": "Amazon Web Services, Inc.",
    "GOOGLE CLOUD": "Google Cloud",
    "AIRTEL": "Bharti Airtel Ltd",
    "JIO": "Reliance Jio Infocomm Ltd",
    "TATA POWER": "Tata Power Company Ltd",
}

SELF_PATTERNS = re.compile(
    r"(INTERNAL\s+SWEEP|OD\s+RETURN|SELF\s+TRANSFER|OWN\s+ACCOUNT|OD-\d+|CC\s+SWEEP)",
    re.IGNORECASE,
)

# Tier 0 Regexes
UPI_RE = re.compile(r"^UPI/(?:DR|CR)?/?\d*/(?P<party>[^/]+)", re.IGNORECASE)
BANK_RAIL_RE = re.compile(
    r"^(?:RTGS|NEFT|IMPS)/(?:P2A/)?[A-Z0-9]+/(?P<party>[^/]+)",
    re.IGNORECASE,
)
NACH_RE = re.compile(r"^(?:NACH|ECS)/(?:DR|CR|RTN)/(?P<party>[^/]+)", re.IGNORECASE)
ACH_WIRE_RE = re.compile(
    r"^(?:ACH(?:\s+DEBIT|\s+CREDIT)?|WIRE)\s*/\s*(?P<party>[^/]+)",
    re.IGNORECASE,
)
STRIPE_RE = re.compile(r"^STRIPE\s+(?:TRANSFER|PAYOUT)", re.IGNORECASE)


@dataclass
class ResolvedTransaction:
    txn: CanonicalTransaction
    counterparty: str
    resolved_entity: str
    tier_method: TierMethod
    resolution_method: ResolutionMethodLabel
    confidence: float
    resolution_status: ResolutionStatus
    is_internal_transfer: bool = False


def normalize_entity_text(raw: str) -> str:
    cleaned = re.sub(r"[^A-Z0-9\s]", " ", raw.upper())
    cleaned = re.sub(r"\b(PVT|LTD|LIMITED|LLP|INC|CORP|CO|THE)\b", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _extract_candidate_party(narration: str) -> tuple[str | None, float]:
    for pattern in (UPI_RE, BANK_RAIL_RE, NACH_RE, ACH_WIRE_RE):
        m = pattern.search(narration.strip())
        if m:
            party = m.group("party").strip()
            # Handle "SHREE TO KAVERI IMPEX" -> destination entity is KAVERI IMPEX
            if " TO " in party.upper():
                party = party.upper().split(" TO ")[-1].strip()
            return party, 0.94
    if STRIPE_RE.search(narration.strip()):
        return "Stripe Inc.", 0.98
    return None, 0.0


async def resolve_entities(
    *,
    company_name: str,
    transactions: list[CanonicalTransaction],
    invoices: list[CanonicalInvoice],
    llm_client: LLMClient | None = None,
) -> tuple[list[ResolvedTransaction], dict[str, float]]:
    """
    Hybrid 3-tier entity resolution:
      Tier 0: Deterministic Regex
      Tier 1: RapidFuzz against invoice counterparties + merchant dictionary (>= 86)
      Tier 2: Batched LLM fallback (cached by normalized string hash)
    """
    settings = get_settings()
    cache = get_cache()
    llm = llm_client or LLMClient()

    known_entities: list[str] = list(
        {inv.counterparty_raw.strip() for inv in invoices if inv.counterparty_raw.strip()}
        | set(MERCHANT_DICTIONARY.values())
    )
    norm_to_canonical: dict[str, str] = {
        normalize_entity_text(e): e for e in known_entities if normalize_entity_text(e)
    }

    company_norm = normalize_entity_text(company_name)
    results: list[ResolvedTransaction | None] = [None] * len(transactions)
    unresolved_indices: list[int] = []

    tier_counts = {"REGEX": 0, "FUZZY_DICT": 0, "LLM_CACHED": 0, "UNRESOLVED": 0}

    for idx, txn in enumerate(transactions):
        narr = txn.raw_narration.strip()

        # Self-account / internal transfer check
        if SELF_PATTERNS.search(narr) or (
            company_norm and company_norm in normalize_entity_text(narr)
            and ("SWEEP" in narr.upper() or "OD" in narr.upper() or "INTERNAL" in narr.upper())
        ):
            results[idx] = ResolvedTransaction(
                txn=txn,
                counterparty=f"{company_name} — Internal Account",
                resolved_entity=f"{company_name} (Self — Internal)",
                tier_method="REGEX",
                resolution_method="Deterministic Rule",
                confidence=0.98,
                resolution_status="Internal Transfer",
                is_internal_transfer=True,
            )
            tier_counts["REGEX"] += 1
            continue

        # Tier 0: Regex extraction
        candidate, conf = _extract_candidate_party(narr)
        if candidate:
            cand_norm = normalize_entity_text(candidate)
            # Check exact/substring dictionary hit
            matched_dict = None
            for key, canonical in MERCHANT_DICTIONARY.items():
                if key in candidate.upper():
                    matched_dict = canonical
                    break

            if matched_dict:
                results[idx] = ResolvedTransaction(
                    txn=txn,
                    counterparty=candidate.title() if candidate.isupper() else candidate,
                    resolved_entity=matched_dict,
                    tier_method="FUZZY_DICT",
                    resolution_method="Entity Alias Table",
                    confidence=0.96,
                    resolution_status="Resolved",
                )
                tier_counts["FUZZY_DICT"] += 1
                continue

            # Try matching candidate against known invoice counterparties via RapidFuzz
            if norm_to_canonical and cand_norm:
                best = process.extractOne(
                    cand_norm,
                    list(norm_to_canonical.keys()),
                    scorer=fuzz.token_set_ratio,
                )
                if best and best[1] >= settings.FUZZY_MATCH_THRESHOLD:
                    canonical_name = norm_to_canonical[best[0]]
                    results[idx] = ResolvedTransaction(
                        txn=txn,
                        counterparty=canonical_name,
                        resolved_entity=canonical_name,
                        tier_method="REGEX",
                        resolution_method="Deterministic Rule",
                        confidence=round(best[1] / 100.0, 2),
                        resolution_status="Resolved",
                    )
                    tier_counts["REGEX"] += 1
                    continue

            # Regex succeeded cleanly even without invoice match
            pretty = candidate.title() if candidate.isupper() else candidate
            results[idx] = ResolvedTransaction(
                txn=txn,
                counterparty=pretty,
                resolved_entity=pretty,
                tier_method="REGEX",
                resolution_method="Deterministic Rule",
                confidence=conf,
                resolution_status="Resolved",
            )
            tier_counts["REGEX"] += 1
            continue

        # Tier 1: Direct RapidFuzz over full narration
        narr_norm = normalize_entity_text(narr)
        matched_dict = next(
            (v for k, v in MERCHANT_DICTIONARY.items() if k in narr.upper()), None
        )
        if matched_dict:
            results[idx] = ResolvedTransaction(
                txn=txn,
                counterparty=matched_dict,
                resolved_entity=matched_dict,
                tier_method="FUZZY_DICT",
                resolution_method="Entity Alias Table",
                confidence=0.92,
                resolution_status="Resolved",
            )
            tier_counts["FUZZY_DICT"] += 1
            continue

        if norm_to_canonical and narr_norm:
            best = process.extractOne(
                narr_norm,
                list(norm_to_canonical.keys()),
                scorer=fuzz.WRatio,
            )
            if best and best[1] >= settings.FUZZY_MATCH_THRESHOLD:
                canonical_name = norm_to_canonical[best[0]]
                results[idx] = ResolvedTransaction(
                    txn=txn,
                    counterparty=canonical_name,
                    resolved_entity=canonical_name,
                    tier_method="FUZZY_DICT",
                    resolution_method="Entity Alias Table",
                    confidence=round(best[1] / 100.0, 2),
                    resolution_status="Resolved",
                )
                tier_counts["FUZZY_DICT"] += 1
                continue

        unresolved_indices.append(idx)

    # Tier 2: Batched LLM fallback (cached by normalized string hash)
    if unresolved_indices:
        batch_size = settings.LLM_BATCH_SIZE
        for start in range(0, len(unresolved_indices), batch_size):
            batch_idxs = unresolved_indices[start : start + batch_size]
            pending_for_llm: list[tuple[int, str, str]] = []

            for idx in batch_idxs:
                narr = transactions[idx].raw_narration.strip()
                norm_hash = hashlib.sha256(normalize_entity_text(narr).encode()).hexdigest()
                cached_val = await cache.get(f"er:{norm_hash}")
                if cached_val:
                    results[idx] = ResolvedTransaction(
                        txn=transactions[idx],
                        counterparty=cached_val,
                        resolved_entity=cached_val,
                        tier_method="LLM_CACHED",
                        resolution_method="LLM Fallback (Verified)",
                        confidence=0.85,
                        resolution_status="Resolved",
                    )
                    tier_counts["LLM_CACHED"] += 1
                else:
                    pending_for_llm.append((idx, narr, norm_hash))

            if pending_for_llm and llm.active_provider != "none":
                payload = [{"id": str(i), "narration": n} for i, n, _ in pending_for_llm]
                resp = await llm.complete_json(
                    "Extract canonical counterparty entity names from bank narrations. Return JSON {\"entities\": {\"<id>\": \"<entity_name>\"}}.",
                    str(payload),
                )
                entities_map = resp.get("entities", {}) if isinstance(resp, dict) else {}
                for idx, narr, norm_hash in pending_for_llm:
                    resolved = entities_map.get(str(idx))
                    if resolved and isinstance(resolved, str):
                        await cache.set(f"er:{norm_hash}", resolved)
                        results[idx] = ResolvedTransaction(
                            txn=transactions[idx],
                            counterparty=resolved,
                            resolved_entity=resolved,
                            tier_method="LLM_CACHED",
                            resolution_method="LLM Fallback (Verified)",
                            confidence=0.82,
                            resolution_status="Resolved",
                        )
                        tier_counts["LLM_CACHED"] += 1
                    else:
                        results[idx] = _unresolved_record(transactions[idx])
                        tier_counts["UNRESOLVED"] += 1
            else:
                for idx, _, _ in pending_for_llm:
                    results[idx] = _unresolved_record(transactions[idx])
                    tier_counts["UNRESOLVED"] += 1

    total = max(1, len(transactions))
    tier_pcts = {
        "tier0_regex_pct": round(tier_counts["REGEX"] / total * 100, 1),
        "tier1_fuzzy_pct": round(tier_counts["FUZZY_DICT"] / total * 100, 1),
        "tier2_llm_pct": round(tier_counts["LLM_CACHED"] / total * 100, 1),
    }
    return [r for r in results if r is not None], tier_pcts


def _unresolved_record(txn: CanonicalTransaction) -> ResolvedTransaction:
    fallback_name = txn.raw_narration[:36].strip() or "Unresolved Counterparty"
    return ResolvedTransaction(
        txn=txn,
        counterparty=fallback_name,
        resolved_entity=fallback_name,
        tier_method="UNRESOLVED",
        resolution_method="Unresolved",
        confidence=0.35,
        resolution_status="Unresolved",
    )
