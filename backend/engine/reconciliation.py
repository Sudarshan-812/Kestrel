from __future__ import annotations

from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from itertools import combinations

from backend.config import get_settings
from backend.engine.entity_resolution import ResolvedTransaction, normalize_entity_text
from backend.schemas.kestrel import (
    CanonicalInvoice,
    InvoiceReconciliationSchema,
    ReconciliationStatus,
)
from rapidfuzz import fuzz


def _parse_date(d: str) -> datetime:
    return datetime.strptime(d[:10], "%Y-%m-%d")


def _within_tds_or_fee_tolerance(
    invoice_amt: Decimal, paid_amt: Decimal, currency: str
) -> tuple[bool, str | None]:
    """
    Check if paid_amt matches invoice_amt within statutory TDS (1%, 2%, 10%)
    or Stripe gateway fee (2.9% + $0.30).
    """
    if invoice_amt <= Decimal("0.00"):
        return False, None
    diff = invoice_amt - paid_amt
    if abs(diff) <= Decimal("1.00"):
        return True, None

    if currency == "INR":
        for rate, label in (
            (Decimal("0.01"), "TDS_1_PCT"),
            (Decimal("0.02"), "TDS_2_PCT"),
            (Decimal("0.03"), "TDS_3_PCT"),
            (Decimal("0.10"), "TDS_10_PCT"),
        ):
            expected_tds = (invoice_amt * rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if abs(diff - expected_tds) <= max(Decimal("5.00"), invoice_amt * Decimal("0.005")):
                return True, label
    else:
        # Stripe 2.9% + $0.30 or 3% gateway fee
        stripe_fee = (invoice_amt * Decimal("0.029") + Decimal("0.30")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        if abs(diff - stripe_fee) <= max(Decimal("5.00"), invoice_amt * Decimal("0.005")):
            return True, "STRIPE_FEE_2_9_PCT"

    return False, None


def reconcile_invoices(
    *,
    investigation_id: str,
    invoices: list[CanonicalInvoice],
    resolved_txns: list[ResolvedTransaction],
    circular_txn_ids: set[str],
    gstr3b_outward_total: Decimal | None = None,
    gstr2b_itc_total: Decimal | None = None,
    gstr3b_itc_claimed: Decimal | None = None,
) -> tuple[list[InvoiceReconciliationSchema], list[str]]:
    """
    Tolerance-aware invoice-to-bank reconciliation engine.
    Returns (reconciliation_records, gst_cross_check_notes).
    """
    settings = get_settings()
    outward_invoices = [inv for inv in invoices if inv.direction == "OUTWARD"]

    # Candidate credit transactions (non-internal)
    credit_txns = [
        r for r in resolved_txns if r.txn.credit > Decimal("0.00") and not r.is_internal_transfer
    ]
    used_txn_ids: set[str] = set()
    records: list[InvoiceReconciliationSchema] = []

    for inv in outward_invoices:
        inv_dt = _parse_date(inv.invoice_date)
        inv_norm = normalize_entity_text(inv.counterparty_raw)

        # Find candidate credits within date window [-3, +30] days
        candidates: list[ResolvedTransaction] = []
        for r in credit_txns:
            if r.txn.txn_id in used_txn_ids:
                continue
            txn_dt = _parse_date(r.txn.timestamp)
            day_delta = (txn_dt - inv_dt).days
            if not (settings.RECON_DATE_MIN_DAYS <= day_delta <= settings.RECON_DATE_MAX_DAYS):
                continue

            party_score = fuzz.token_set_ratio(
                inv_norm, normalize_entity_text(r.resolved_entity)
            )
            if party_score >= 75 or r.txn.payment_method == "Stripe Settlement":
                candidates.append(r)

        matched_txns: list[ResolvedTransaction] = []
        adjustment_reason: str | None = None
        status: ReconciliationStatus = "Unmatched"
        notes = "No corresponding bank inflow observed within reconciliation window."

        # 1. Exact or TDS/fee-tolerant single-credit match
        for c in candidates:
            ok, reason = _within_tds_or_fee_tolerance(inv.amount, c.txn.credit, inv.currency)
            if ok:
                matched_txns = [c]
                adjustment_reason = reason
                break

        # 2. Many-to-one subset sum up to 3 credits
        if not matched_txns and len(candidates) >= 2:
            for k in (2, 3):
                for combo in combinations(candidates, k):
                    total = sum((x.txn.credit for x in combo), Decimal("0.00"))
                    ok, reason = _within_tds_or_fee_tolerance(inv.amount, total, inv.currency)
                    if ok:
                        matched_txns = list(combo)
                        adjustment_reason = reason
                        break
                if matched_txns:
                    break

        # 3. Partial credit match if no full/tolerant match found
        if not matched_txns and candidates:
            best_partial = max(candidates, key=lambda x: x.txn.credit)
            matched_txns = [best_partial]

        bank_matched = sum((x.txn.credit for x in matched_txns), Decimal("0.00")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        diff = (inv.amount - bank_matched).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        linked_ids = [x.txn.txn_id for x in matched_txns]
        has_circular = any(tid in circular_txn_ids for tid in linked_ids)

        if matched_txns:
            used_txn_ids.update(linked_ids)
            if has_circular:
                status = "Needs Review"
                notes = (
                    f"Matched in amount to {', '.join(linked_ids)}, but flagged due to upstream circular flow."
                )
            elif adjustment_reason:
                status = "Matched"
                notes = f"Matched cleanly with {adjustment_reason} variance ({diff})."
            elif abs(diff) <= Decimal("1.00"):
                status = "Matched"
                notes = "Full bank settlement verified against declared invoice."
            else:
                status = "Partial"
                notes = f"Partial settlement received; {diff} remains uncollected."

        records.append(
            InvoiceReconciliationSchema(
                id=inv.invoice_id,
                investigation_id=investigation_id,
                counterparty=inv.counterparty_raw,
                invoice_date=inv.invoice_date,
                invoice_amount=float(inv.amount),
                bank_matched_amount=float(bank_matched),
                difference=float(max(Decimal("0.00"), diff)),
                currency=inv.currency,
                status=status,
                linked_transaction_ids=linked_ids,
                notes=notes,
                gst_or_tax_ref=inv.gst_or_tax_ref,
                adjustment_reason=adjustment_reason,
            )
        )

    # GSTR-1 vs GSTR-3B & GSTR-2B vs GSTR-3B cross-checks
    gst_notes: list[str] = []
    if gstr3b_outward_total is not None:
        gstr1_total = sum((inv.amount for inv in outward_invoices), Decimal("0.00"))
        if abs(gstr1_total - gstr3b_outward_total) > Decimal("100.00"):
            gst_notes.append(
                f"GSTR-1 outward ({gstr1_total}) diverges from GSTR-3B ({gstr3b_outward_total})."
            )
    if gstr2b_itc_total is not None and gstr3b_itc_claimed is not None:
        if gstr3b_itc_claimed > gstr2b_itc_total + Decimal("100.00"):
            gst_notes.append(
                f"GSTR-3B ITC claimed ({gstr3b_itc_claimed}) exceeds GSTR-2B eligible ITC ({gstr2b_itc_total})."
            )

    return records, gst_notes
