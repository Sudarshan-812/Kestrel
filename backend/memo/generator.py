from __future__ import annotations

import json
from datetime import datetime, timezone

from backend.engine.llm_client import LLMClient
from backend.memo.citation_verifier import verify_memo_citations
from backend.schemas.kestrel import (
    BehavioralSignalSchema,
    CreditMemoSchema,
    EvidenceRecordSchema,
    InvestigationMetricsSchema,
    InvoiceReconciliationSchema,
    MemoSectionSchema,
    MemoVerificationSummarySchema,
    TransactionRecordSchema,
)


def _fmt_amt(amount: float, currency: str) -> str:
    sym = "₹" if currency == "INR" else "$"
    return f"{sym}{amount:,.2f}"


def build_deterministic_memo(
    *,
    investigation_id: str,
    company_name: str,
    period_label: str,
    currency: str,
    metrics: InvestigationMetricsSchema,
    transactions: list[TransactionRecordSchema],
    reconciliation: list[InvoiceReconciliationSchema],
    signals: list[BehavioralSignalSchema],
    evidence: list[EvidenceRecordSchema],
    is_negative_control: bool = False,
) -> CreditMemoSchema:
    """Zero-key deterministic credit committee memo with exact verifiable citations."""
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    circular_txns = [t for t in transactions if t.is_circular]
    unmatched_invs = [r for r in reconciliation if r.status in {"Unmatched", "Partial", "Needs Review"}]
    matched_invs = [r for r in reconciliation if r.status == "Matched"]

    if is_negative_control or (
        not circular_txns
        and all(e.review_status == "Cleared" for e in evidence)
        and metrics.reconciliation_coverage >= 90.0
    ):
        recommendation = "Proceed — No Adverse Forensic Indicators Observed"
    elif circular_txns or any(e.severity == "Critical" for e in evidence):
        recommendation = "Hold for Senior Credit Committee Review — Verify Flagged Evidence"
    else:
        recommendation = "Conditional Review — Obtain Supporting Receivables & Bank Confirmation"

    # Build grounded sections using exact IDs
    exec_paras = [
        (
            f"{company_name} reported {_fmt_amt(metrics.reported_turnover, currency)} in turnover for {period_label}. "
            f"Deterministic bank-to-ledger reconciliation verified {_fmt_amt(metrics.verified_bank_inflows, currency)} "
            f"in third-party operating inflows (Adjusted DSCR: {metrics.adjusted_dscr:.2f}x vs. Headline DSCR: {metrics.headline_dscr:.2f}x)."
        )
    ]
    if circular_txns:
        c_refs = ", ".join(f"[{t.id}]" for t in circular_txns[:4])
        exec_paras.append(
            f"Bounded temporal cycle detection flagged {_fmt_amt(metrics.flagged_volume, currency)} in circular leg volume across {c_refs}."
        )

    recon_paras = [
        f"Invoice-to-bank reconciliation coverage stands at {metrics.reconciliation_coverage:.1f}% across {len(reconciliation)} outward invoices."
    ]
    if matched_invs:
        m_refs = ", ".join(f"[{r.id}]" for r in matched_invs[:3])
        recon_paras.append(f"Verified settlements include {m_refs}.")
    if unmatched_invs:
        u_refs = ", ".join(f"[{r.id}]" for r in unmatched_invs[:3])
        recon_paras.append(f"Exceptions requiring underwriting follow-up: {u_refs}.")

    sig_paras: list[str] = []
    for sig in signals[:3]:
        refs = ", ".join(f"[{tid}]" for tid in sig.affected_transaction_ids[:3])
        sig_paras.append(
            f"{sig.name} ({sig.severity}): {sig.explanation}" + (f" ({refs})" if refs else "")
        )
    if not sig_paras:
        sig_paras.append("No adverse behavioral or balance-continuity anomalies were triggered.")

    ev_paras = []
    for ev in evidence[:4]:
        ev_paras.append(f"[{ev.id}] {ev.type} ({ev.severity}): {ev.summary}")
    if not ev_paras:
        ev_paras.append("No adverse evidence items registered.")

    sections = [
        MemoSectionSchema(id="executive_summary", title="1. Executive Summary", paragraphs=exec_paras),
        MemoSectionSchema(
            id="reconciliation_results",
            title="2. Financial Reconciliation & Cashflow Quality",
            paragraphs=recon_paras,
        ),
        MemoSectionSchema(
            id="behavioral_signals",
            title="3. Behavioral Signals & Network Findings",
            paragraphs=sig_paras,
        ),
        MemoSectionSchema(
            id="supporting_evidence",
            title="4. Supporting Evidence & Limitations",
            paragraphs=[
                *ev_paras,
                "Limitations: Analysis is bounded to submitted bank statements and declared invoice ledgers; all signals are investigative indicators subject to human review.",
            ],
        ),
    ]

    draft = CreditMemoSchema(
        investigation_id=investigation_id,
        prepared_at=now_iso,
        analyst_name="Kestrel Deterministic Engine",
        recommendation=recommendation,
        verification=MemoVerificationSummarySchema(
            verified_references=0,
            invalid_references=0,
            unsupported_claims=0,
            pending_human_review=0,
        ),
        sections=sections,
        analyst_notes="Generated deterministically from verified ledger evidence.",
    )
    draft.verification = verify_memo_citations(
        memo=draft,
        transactions=transactions,
        invoices=reconciliation,
        evidence=evidence,
    )
    return draft


async def generate_credit_memo(
    *,
    investigation_id: str,
    company_name: str,
    period_label: str,
    currency: str,
    metrics: InvestigationMetricsSchema,
    transactions: list[TransactionRecordSchema],
    reconciliation: list[InvoiceReconciliationSchema],
    signals: list[BehavioralSignalSchema],
    evidence: list[EvidenceRecordSchema],
    is_negative_control: bool = False,
    llm_client: LLMClient | None = None,
) -> CreditMemoSchema:
    """
    Generate an evidence-grounded Credit Memo.
    Uses LLM if configured, verifies citations deterministically, auto-retries once
    on invalid citations, and falls back to the deterministic template if needed.
    """
    fallback = build_deterministic_memo(
        investigation_id=investigation_id,
        company_name=company_name,
        period_label=period_label,
        currency=currency,
        metrics=metrics,
        transactions=transactions,
        reconciliation=reconciliation,
        signals=signals,
        evidence=evidence,
        is_negative_control=is_negative_control,
    )

    llm = llm_client or LLMClient()
    if llm.active_provider == "none":
        return fallback

    context_payload = {
        "company_name": company_name,
        "period": period_label,
        "currency": currency,
        "metrics": metrics.model_dump(by_alias=True),
        "valid_txn_ids": [t.id for t in transactions[:25]],
        "valid_invoice_ids": [r.id for r in reconciliation[:25]],
        "valid_evidence_ids": [e.id for e in evidence],
        "signals": [s.model_dump(by_alias=True) for s in signals],
        "evidence": [e.model_dump(by_alias=True) for e in evidence],
    }

    system_prompt = (
        "You are a senior credit underwriting analyst. Synthesize a concise Credit Committee Memo "
        "ONLY from the provided deterministic JSON. Every transaction, invoice, or evidence reference "
        "MUST use exact inline brackets like [TXN-001], [INV-204], or [EVD-101]. "
        "Return valid JSON: {\"recommendation\": str, \"sections\": [{\"id\": str, \"title\": str, \"paragraphs\": [str]}], \"analyst_notes\": str}."
    )

    for attempt in range(2):
        prompt = json.dumps(context_payload)
        if attempt == 1:
            prompt += "\nPREVIOUS ATTEMPT HAD INVALID CITATION IDS. Use ONLY IDs listed in valid_txn_ids, valid_invoice_ids, valid_evidence_ids."

        parsed = await llm.complete_json(system_prompt, prompt)
        if not parsed or not isinstance(parsed.get("sections"), list):
            continue

        try:
            sections = [MemoSectionSchema(**s) for s in parsed["sections"]]
            candidate = CreditMemoSchema(
                investigation_id=investigation_id,
                prepared_at=fallback.prepared_at,
                analyst_name=f"Kestrel Synthesis ({llm.active_provider})",
                recommendation=str(parsed.get("recommendation") or fallback.recommendation),
                verification=fallback.verification,
                sections=sections,
                analyst_notes=str(parsed.get("analyst_notes") or fallback.analyst_notes),
            )
            verification = verify_memo_citations(
                memo=candidate,
                transactions=transactions,
                invoices=reconciliation,
                evidence=evidence,
            )
            candidate.verification = verification
            if verification.invalid_references == 0:
                return candidate
        except Exception:
            continue

    return fallback
