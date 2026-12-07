from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from backend.engine.circular_graph import CircularLoopEvidence
from backend.engine.entity_resolution import ResolvedTransaction
from backend.schemas.kestrel import (
    CanonicalInvoice,
    InvestigationMetricsSchema,
    InvoiceReconciliationSchema,
    MonthlyCashflowPointSchema,
)


def compute_financial_metrics(
    *,
    resolved_txns: list[ResolvedTransaction],
    invoices: list[CanonicalInvoice],
    reconciliation: list[InvoiceReconciliationSchema],
    circular_loops: list[CircularLoopEvidence],
    circular_txn_ids: set[str],
    monthly_debt_service: Decimal,
    findings_count: int,
) -> tuple[InvestigationMetricsSchema, list[MonthlyCashflowPointSchema]]:
    """
    Compute all financial metrics deterministically using Decimal(0.01).
    """
    outward_invoices = [inv for inv in invoices if inv.direction == "OUTWARD"]
    reported_turnover = sum((inv.amount for inv in outward_invoices), Decimal("0.00"))

    gross_bank_inflows = sum(
        (r.txn.credit for r in resolved_txns if not r.is_internal_transfer),
        Decimal("0.00"),
    )
    circular_inflows = sum(
        (r.txn.credit for r in resolved_txns if r.txn.txn_id in circular_txn_ids),
        Decimal("0.00"),
    )
    verified_bank_inflows = max(
        Decimal("0.00"), gross_bank_inflows - circular_inflows
    ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    operating_outflows = sum(
        (
            r.txn.debit
            for r in resolved_txns
            if not r.is_internal_transfer and r.txn.txn_id not in circular_txn_ids
        ),
        Decimal("0.00"),
    )
    net_operating_cashflow = (verified_bank_inflows - operating_outflows).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )

    gross_outflows = sum(
        (r.txn.debit for r in resolved_txns if not r.is_internal_transfer),
        Decimal("0.00"),
    )
    headline_net = gross_bank_inflows - gross_outflows

    # Flagged transaction volume = sum of circular loop inflated volumes
    flagged_volume = sum(
        (loop.inflated_volume for loop in circular_loops), Decimal("0.00")
    ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    # Monthly cashflow aggregation
    monthly_in: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    monthly_out: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    monthly_rep: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))

    for r in resolved_txns:
        if r.is_internal_transfer:
            continue
        ym = r.txn.timestamp[:7]
        monthly_in[ym] += r.txn.credit
        monthly_out[ym] += r.txn.debit

    for inv in outward_invoices:
        ym = inv.invoice_date[:7]
        monthly_rep[ym] += inv.amount

    all_months = sorted(set(monthly_in.keys()) | set(monthly_out.keys()) | set(monthly_rep.keys()))
    monthly_points: list[MonthlyCashflowPointSchema] = []
    for ym in all_months:
        label = datetime.strptime(ym, "%Y-%m").strftime("%b")
        monthly_points.append(
            MonthlyCashflowPointSchema(
                month=label,
                inflows=float(monthly_in[ym]),
                outflows=float(monthly_out[ym]),
                reported_turnover=float(monthly_rep[ym]),
            )
        )

    # DSCR: headline vs adjusted true DSCR
    num_months = max(1, len(all_months))
    total_debt_service = monthly_debt_service * Decimal(num_months)
    if total_debt_service > Decimal("0.00"):
        headline_dscr = float(
            (headline_net / total_debt_service).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        )
        adjusted_dscr = float(
            (net_operating_cashflow / total_debt_service).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
        )
    else:
        headline_dscr = 1.50 if headline_net > 0 else 0.75
        adjusted_dscr = 1.50 if net_operating_cashflow > 0 else 0.75

    # Reconciliation coverage
    total_inv_amt = sum((Decimal(str(r.invoice_amount)) for r in reconciliation), Decimal("0.00"))
    matched_inv_amt = sum(
        (
            Decimal(str(r.bank_matched_amount))
            for r in reconciliation
            if r.status in {"Matched", "Partial"}
        ),
        Decimal("0.00"),
    )
    if total_inv_amt > Decimal("0.00"):
        recon_cov = float(
            ((matched_inv_amt / total_inv_amt) * Decimal("100")).quantize(
                Decimal("0.1"), rounding=ROUND_HALF_UP
            )
        )
    else:
        recon_cov = 100.0

    metrics = InvestigationMetricsSchema(
        reported_turnover=float(reported_turnover),
        verified_bank_inflows=float(verified_bank_inflows),
        net_operating_cashflow=float(net_operating_cashflow),
        estimated_dscr=adjusted_dscr,
        headline_dscr=headline_dscr,
        adjusted_dscr=adjusted_dscr,
        flagged_volume=float(flagged_volume),
        reconciliation_coverage=recon_cov,
        transaction_count=len(resolved_txns),
        findings_count=findings_count,
    )
    return metrics, monthly_points
