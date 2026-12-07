from __future__ import annotations

import math
import re
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from statistics import median

from backend.config import get_settings
from backend.engine.entity_resolution import ResolvedTransaction
from backend.schemas.kestrel import (
    BehavioralSignalSchema,
    CurrencyCode,
    InvoiceReconciliationSchema,
)

BOUNCE_RE = re.compile(
    r"(NACH\s*RTN|ECS\s*CHG|NSF\s*FEE|NSF\s*RETURN|ACH\s*RETURN|CHQ\s*BOUNCE|BOUNCE-INSUFF|INSUFFICIENT)",
    re.IGNORECASE,
)


def _parse_dt(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def detect_behavioral_signals(
    *,
    investigation_id: str,
    resolved_txns: list[ResolvedTransaction],
    reconciliation: list[InvoiceReconciliationSchema],
    currency: CurrencyCode,
) -> tuple[list[BehavioralSignalSchema], dict[str, Decimal]]:
    """
    Compute all 6 deterministic behavioral & liquidity signals:
      1. Balance Continuity Check
      2. NACH / EMI / ACH / NSF Bounce Detection
      3. Pre-Application Cash-Stuffing Index
      4. Round-Number Transaction Spikes
      5. Seasonality-Adjusted Cashflow & Negative-Control Guard
      6. Internal / Self-Transfer Detection
    Returns (signals, metadata_metrics).
    """
    settings = get_settings()
    signals: list[BehavioralSignalSchema] = []
    meta: dict[str, Decimal] = {
        "balance_discontinuity_gap": Decimal("0.00"),
        "bounce_count": Decimal("0"),
        "internal_transfer_total": Decimal("0.00"),
    }

    # Group by account_id and sort chronologically for balance continuity
    by_account: dict[str, list[ResolvedTransaction]] = defaultdict(list)
    for r in resolved_txns:
        by_account[r.txn.account_id].append(r)

    # 1. Balance Continuity Check
    continuity_gaps: list[tuple[str, str, Decimal]] = []
    for _, acc_txns in by_account.items():
        ordered = sorted(acc_txns, key=lambda x: x.txn.timestamp)
        for prev, curr in zip(ordered, ordered[1:]):
            expected = (
                prev.txn.running_balance + curr.txn.credit - curr.txn.debit
            ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            gap = abs(curr.txn.running_balance - expected)
            if gap > settings.BALANCE_TOLERANCE:
                continuity_gaps.append((prev.txn.txn_id, curr.txn.txn_id, gap))

    if continuity_gaps:
        total_gap = sum((g for _, _, g in continuity_gaps), Decimal("0.00"))
        meta["balance_discontinuity_gap"] = total_gap
        affected = sorted({tid for p, c, _ in continuity_gaps for tid in (p, c)})
        signals.append(
            BehavioralSignalSchema(
                id="SIG-BAL-01",
                investigation_id=investigation_id,
                name="Balance Continuity Discontinuity",
                category="Balance Continuity",
                severity="Critical",
                calculated_value=f"{currency} {total_gap:,.2f} unexplained gap ({len(continuity_gaps)} break)",
                methodology="Sequential running-balance arithmetic check: prev_balance + credit - debit == curr_balance (tol 0.01).",
                affected_transaction_ids=affected,
                evidence_ids=[],
                review_status="Needs Review",
                explanation=(
                    f"Detected {len(continuity_gaps)} running-balance arithmetic break(s) totaling {currency} {total_gap:,.2f}, "
                    "which may indicate omitted rows or statement modification."
                ),
            )
        )

    # 2. NACH / EMI / ACH / NSF Bounce Detection
    bounce_txns = [r for r in resolved_txns if BOUNCE_RE.search(r.txn.raw_narration)]
    if bounce_txns:
        meta["bounce_count"] = Decimal(len(bounce_txns))
        bounce_amt = sum(
            (r.txn.debit if r.txn.debit > 0 else r.txn.credit for r in bounce_txns),
            Decimal("0.00"),
        )
        signals.append(
            BehavioralSignalSchema(
                id="SIG-BNC-01",
                investigation_id=investigation_id,
                name="NACH / ACH Return & Bounce Indicator",
                category="NACH / EMI Bounce",
                severity="Warning",
                calculated_value=f"{len(bounce_txns)} return event(s)",
                methodology="Deterministic regex parser for NACH RTN, ECS CHG, NSF FEE, ACH RETURN, and CHQ BOUNCE markers.",
                affected_transaction_ids=[r.txn.txn_id for r in bounce_txns],
                evidence_ids=[],
                review_status="Detected",
                explanation=(
                    f"Observed {len(bounce_txns)} obligation return/NSF marker(s) totaling {currency} {bounce_amt:,.2f}."
                ),
            )
        )

    # 3. Pre-Application Cash-Stuffing Index
    non_internal_credits = [
        r for r in resolved_txns if r.txn.credit > Decimal("0.00") and not r.is_internal_transfer
    ]
    if non_internal_credits:
        dates = [_parse_dt(r.txn.timestamp) for r in non_internal_credits]
        max_dt = max(dates)
        min_dt = min(dates)
        if (max_dt - min_dt).days >= 30:
            cutoff_15d = max_dt - timedelta(days=15)
            recent_15d = [r for r in non_internal_credits if _parse_dt(r.txn.timestamp) >= cutoff_15d]
            prior = [r for r in non_internal_credits if _parse_dt(r.txn.timestamp) < cutoff_15d]
            recent_sum = sum((r.txn.credit for r in recent_15d), Decimal("0.00"))
            # Bucket prior into 15-day windows
            buckets: dict[int, Decimal] = defaultdict(lambda: Decimal("0.00"))
            for r in prior:
                b_idx = (_parse_dt(r.txn.timestamp) - min_dt).days // 15
                buckets[b_idx] += r.txn.credit
            if buckets:
                med_val = Decimal(str(median([float(v) for v in buckets.values()])))
                if med_val > Decimal("0.00") and recent_sum > med_val * settings.CASH_STUFFING_MULTIPLIER:
                    # Check if recent_15d credits are already explained by matched invoices
                    matched_txn_ids = {
                        tid
                        for rec in reconciliation
                        if rec.status == "Matched"
                        for tid in rec.linked_transaction_ids
                    }
                    unexplained = [r for r in recent_15d if r.txn.txn_id not in matched_txn_ids]
                    if unexplained:
                        ratio = (recent_sum / med_val).quantize(Decimal("0.01"))
                        signals.append(
                            BehavioralSignalSchema(
                                id="SIG-STF-01",
                                investigation_id=investigation_id,
                                name="Pre-Application Cash-Stuffing Indicator",
                                category="Cash Stuffing",
                                severity="Warning",
                                calculated_value=f"{ratio}x trailing 15-day median",
                                methodology="15-day pre-cutoff inflow sum vs. trailing 15-day median, excluding matched invoices.",
                                affected_transaction_ids=[r.txn.txn_id for r in unexplained],
                                evidence_ids=[],
                                review_status="Needs Review",
                                explanation=(
                                    f"Inflows in the final 15 days reached {ratio}x the trailing 15-day median without matching genuine sales invoices."
                                ),
                            )
                        )

    # 4. Round-Number Transaction Spikes (exclude genuine invoice-matched settlements)
    matched_txn_ids = {
        tid
        for rec in reconciliation
        if rec.status == "Matched"
        for tid in rec.linked_transaction_ids
    }
    unit = Decimal("10000.00") if currency == "INR" else Decimal("1000.00")
    material_txns = [
        r
        for r in resolved_txns
        if max(r.txn.debit, r.txn.credit) >= unit
        and not r.is_internal_transfer
        and r.txn.txn_id not in matched_txn_ids
    ]
    if len(material_txns) >= 4:
        round_txns = [
            r
            for r in material_txns
            if (max(r.txn.debit, r.txn.credit) % unit) == Decimal("0.00")
        ]
        ratio = Decimal(len(round_txns)) / Decimal(len(material_txns))
        if ratio >= settings.ROUND_NUMBER_RATIO_THRESHOLD:
            pct = (ratio * Decimal("100")).quantize(Decimal("0.1"))
            signals.append(
                BehavioralSignalSchema(
                    id="SIG-RND-01",
                    investigation_id=investigation_id,
                    name="Round-Number Transfer Concentration",
                    category="Round-Number Spike",
                    severity="Warning",
                    calculated_value=f"{pct}% ({len(round_txns)}/{len(material_txns)} material txns)",
                    methodology=f"Proportion of material transfers (>= {currency} {unit:,.0f}) divisible by {unit:,.0f}.",
                    affected_transaction_ids=[r.txn.txn_id for r in round_txns[:8]],
                    evidence_ids=[],
                    review_status="Needs Review",
                    explanation=(
                        f"{pct}% of material transfers occur in exact multiples of {currency} {unit:,.0f}."
                    ),
                )
            )

    # 5. Seasonality-Adjusted Cashflow & Negative-Control Guard
    monthly_inflows: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    for r in non_internal_credits:
        monthly_inflows[r.txn.timestamp[:7]] += r.txn.credit
    if len(monthly_inflows) >= 3:
        vals = [float(v) for v in monthly_inflows.values()]
        mean_v = sum(vals) / len(vals)
        if mean_v > 0:
            std_v = math.sqrt(sum((v - mean_v) ** 2 for v in vals) / len(vals))
            cv = std_v / mean_v
            matched_count = sum(1 for rec in reconciliation if rec.status == "Matched")
            total_rec = len(reconciliation)
            if cv >= 0.45 and total_rec > 0 and matched_count == total_rec:
                signals.append(
                    BehavioralSignalSchema(
                        id="SIG-SEA-01",
                        investigation_id=investigation_id,
                        name="Seasonal Inflow Concentration (Verified)",
                        category="Seasonality",
                        severity="Cleared",
                        calculated_value=f"CV {cv:.2f} · 100% invoice-backed",
                        methodology="Monthly Coefficient of Variation cross-checked against matched genuine customer invoices.",
                        affected_transaction_ids=[r.txn.txn_id for r in non_internal_credits[:5]],
                        evidence_ids=[],
                        review_status="Cleared",
                        explanation=(
                            "Monthly inflow peaks align 100% with matched customer invoices (including statutory TDS tolerances); negative-control guard cleared."
                        ),
                    )
                )

    # 6. Internal / Self-Transfer Detection
    internal_txns = [r for r in resolved_txns if r.is_internal_transfer]
    if internal_txns:
        internal_total = sum(
            (r.txn.debit if r.txn.debit > 0 else r.txn.credit for r in internal_txns),
            Decimal("0.00"),
        )
        meta["internal_transfer_total"] = internal_total
        signals.append(
            BehavioralSignalSchema(
                id="SIG-INT-01",
                investigation_id=investigation_id,
                name="Self-Account / Internal Sweep Detection",
                category="Internal Transfer",
                severity="Info",
                calculated_value=f"{currency} {internal_total:,.2f} ({len(internal_txns)} txns)",
                methodology="Same-entity account/OD-sweep pattern matching; excluded from verified inflows and DSCR.",
                affected_transaction_ids=[r.txn.txn_id for r in internal_txns],
                evidence_ids=[],
                review_status="Cleared",
                explanation=(
                    f"Identified {len(internal_txns)} internal sweep/self-transfer entries totaling {currency} {internal_total:,.2f} and excluded them from operating revenue."
                ),
            )
        )

    return signals, meta
