from __future__ import annotations

from decimal import Decimal

import pytest

from backend.engine.behavioral_signals import detect_behavioral_signals
from backend.engine.circular_graph import detect_circular_flows
from backend.engine.entity_resolution import resolve_entities
from backend.engine.metrics import compute_financial_metrics
from backend.engine.reconciliation import reconcile_invoices
from backend.schemas.kestrel import CanonicalInvoice, CanonicalTransaction


def _tx(
    tid: str,
    ts: str,
    narr: str,
    *,
    debit: str = "0.00",
    credit: str = "0.00",
    bal: str = "100000.00",
    method: str = "NEFT",
    currency: str = "INR",
    account_id: str = "PRIMARY",
) -> CanonicalTransaction:
    return CanonicalTransaction(
        txn_id=tid,
        timestamp=ts,
        raw_narration=narr,
        payment_method=method,  # type: ignore[arg-type]
        debit=Decimal(debit),
        credit=Decimal(credit),
        running_balance=Decimal(bal),
        currency=currency,  # type: ignore[arg-type]
        account_id=account_id,
    )


@pytest.mark.asyncio
async def test_entity_resolution_tiers_and_internal_sweep() -> None:
    txns = [
        _tx("T1", "2026-08-01T10:00:00Z", "UPI/423198/BPCL FLEET/DIESEL", debit="5000.00", method="UPI"),
        _tx("T2", "2026-08-01T11:00:00Z", "IMPS/P2A/6234/INTERNAL SWEEP/OD-991", debit="50000.00", method="IMPS"),
        _tx("T3", "2026-08-01T12:00:00Z", "PAYMENT FROM DECCAN HARDWARES", credit="100000.00"),
        _tx("T4", "2026-08-01T13:00:00Z", "MISC VENDOR 9981", debit="1000.00"),
    ]
    invs = [
        CanonicalInvoice(
            invoice_id="I1",
            counterparty_raw="Deccan Hardware Co.",
            invoice_date="2026-08-01",
            amount=Decimal("100000.00"),
            source="GSTR1",
        )
    ]
    resolved, pcts = await resolve_entities(
        company_name="Apex Traders", transactions=txns, invoices=invs
    )
    assert resolved[0].resolved_entity == "Bharat Petroleum Corporation Ltd"
    assert resolved[1].is_internal_transfer is True
    assert resolved[1].resolution_status == "Internal Transfer"
    assert resolved[2].resolved_entity == "Deccan Hardware Co."
    assert resolved[3].resolution_method == "Unresolved"
    assert pcts["tier0_regex_pct"] >= 25.0


@pytest.mark.asyncio
async def test_circular_graph_detects_3_hop_within_72h() -> None:
    txns = [
        _tx("T1", "2026-08-14T10:00:00Z", "RTGS/HDFC1/SHREE LOGISTICS/ADV", debit="1000000.00", method="RTGS"),
        _tx("T2", "2026-08-14T12:00:00Z", "RTGS/ICIC2/SHREE TO KAVERI IMPEX/LOT", debit="980000.00", method="RTGS", account_id="TRAIL"),
        _tx("T3", "2026-08-14T15:00:00Z", "NEFT/UTIB3/KAVERI IMPEX/RET", credit="975000.00"),
    ]
    resolved, _ = await resolve_entities(company_name="Apex Traders", transactions=txns, invoices=[])
    loops, nodes, edges, circ_ids = detect_circular_flows(
        company_name="Apex Traders", resolved_txns=resolved, currency="INR"
    )
    assert len(loops) == 1
    assert circ_ids == {"T1", "T2", "T3"}
    assert any(e.classification == "circular" for e in edges)
    assert any(n.risk_tag == "Circular" for n in nodes)


@pytest.mark.asyncio
async def test_circular_graph_rejects_73h_non_cycle() -> None:
    txns = [
        _tx("T1", "2026-08-10T10:00:00Z", "RTGS/HDFC1/SHREE LOGISTICS/ADV", debit="1000000.00", method="RTGS"),
        _tx("T2", "2026-08-13T11:30:00Z", "NEFT/UTIB3/SHREE LOGISTICS/REFUND", credit="1000000.00"),
    ]
    resolved, _ = await resolve_entities(company_name="Apex Traders", transactions=txns, invoices=[])
    loops, _, _, circ_ids = detect_circular_flows(
        company_name="Apex Traders", resolved_txns=resolved, currency="INR"
    )
    assert len(loops) == 0
    assert len(circ_ids) == 0


@pytest.mark.asyncio
async def test_circular_graph_rejects_amount_decay_below_85_pct() -> None:
    txns = [
        _tx("T1", "2026-08-14T10:00:00Z", "RTGS/HDFC1/VENDOR X/ADV", debit="1000000.00", method="RTGS"),
        _tx("T2", "2026-08-14T14:00:00Z", "NEFT/UTIB3/VENDOR X/RET", credit="700000.00"),
    ]
    resolved, _ = await resolve_entities(company_name="Apex Traders", transactions=txns, invoices=[])
    loops, _, _, _ = detect_circular_flows(
        company_name="Apex Traders", resolved_txns=resolved, currency="INR"
    )
    assert len(loops) == 0


@pytest.mark.asyncio
async def test_circular_graph_ignores_below_materiality() -> None:
    txns = [
        _tx("T1", "2026-08-14T10:00:00Z", "UPI/111/VENDOR Y/SMALL", debit="15000.00", method="UPI"),
        _tx("T2", "2026-08-14T12:00:00Z", "UPI/222/VENDOR Y/RET", credit="15000.00", method="UPI"),
    ]
    resolved, _ = await resolve_entities(company_name="Apex Traders", transactions=txns, invoices=[])
    loops, _, _, _ = detect_circular_flows(
        company_name="Apex Traders", resolved_txns=resolved, currency="INR"
    )
    assert len(loops) == 0


@pytest.mark.asyncio
async def test_reconciliation_tds_10_pct_and_2_pct_and_stripe_fee() -> None:
    txns = [
        _tx("T1", "2026-08-10T10:00:00Z", "NEFT/HDFC1/ALPHA CORP/INV1", credit="90000.00"),
        _tx("T2", "2026-08-12T10:00:00Z", "NEFT/HDFC2/BETA LTD/INV2", credit="98000.00"),
        _tx("T3", "2026-08-15T10:00:00Z", "STRIPE TRANSFER ST-111 PAYOUT", credit="9709.70", method="Stripe Settlement", currency="USD"),
    ]
    invs = [
        CanonicalInvoice(invoice_id="I1", counterparty_raw="Alpha Corp", invoice_date="2026-08-08", amount=Decimal("100000.00"), source="GSTR1"),
        CanonicalInvoice(invoice_id="I2", counterparty_raw="Beta Ltd", invoice_date="2026-08-10", amount=Decimal("100000.00"), source="GSTR1"),
        CanonicalInvoice(invoice_id="I3", counterparty_raw="Stripe Settlements", invoice_date="2026-08-12", amount=Decimal("10000.00"), source="STRIPE", currency="USD"),
    ]
    resolved, _ = await resolve_entities(company_name="Test Co", transactions=txns, invoices=invs)
    recons, _ = reconcile_invoices(
        investigation_id="test",
        invoices=invs,
        resolved_txns=resolved,
        circular_txn_ids=set(),
    )
    assert recons[0].status == "Matched"
    assert recons[0].adjustment_reason == "TDS_10_PCT"
    assert recons[1].status == "Matched"
    assert recons[1].adjustment_reason == "TDS_2_PCT"
    assert recons[2].status == "Matched"
    assert recons[2].adjustment_reason == "STRIPE_FEE_2_9_PCT"


@pytest.mark.asyncio
async def test_reconciliation_many_to_one_subset_and_gst_crosscheck() -> None:
    txns = [
        _tx("T1", "2026-08-10T10:00:00Z", "NEFT/HDFC1/GAMMA CO/PART1", credit="400000.00"),
        _tx("T2", "2026-08-15T10:00:00Z", "NEFT/HDFC2/GAMMA CO/PART2", credit="600000.00"),
    ]
    invs = [
        CanonicalInvoice(invoice_id="I1", counterparty_raw="Gamma Co", invoice_date="2026-08-05", amount=Decimal("1000000.00"), source="GSTR1"),
    ]
    resolved, _ = await resolve_entities(company_name="Test Co", transactions=txns, invoices=invs)
    recons, gst_notes = reconcile_invoices(
        investigation_id="test",
        invoices=invs,
        resolved_txns=resolved,
        circular_txn_ids=set(),
        gstr3b_outward_total=Decimal("800000.00"),
        gstr2b_itc_total=Decimal("50000.00"),
        gstr3b_itc_claimed=Decimal("90000.00"),
    )
    assert recons[0].status == "Matched"
    assert set(recons[0].linked_transaction_ids) == {"T1", "T2"}
    assert len(gst_notes) == 2


@pytest.mark.asyncio
async def test_behavioral_balance_tampering_and_bounces() -> None:
    txns = [
        _tx("T1", "2026-08-01T10:00:00Z", "NEFT/HDFC1/CLIENT A/INV1", credit="100000.00", bal="200000.00"),
        # Expected bal = 200,000 - 20,000 = 180,000; observed = 195,000 -> 15,000 break
        _tx("T2", "2026-08-02T10:00:00Z", "NACH/DR/BAJAJFIN/LN1/NACH RTN BOUNCE", debit="20000.00", bal="195000.00", method="NACH"),
    ]
    resolved, _ = await resolve_entities(company_name="Tamper Co", transactions=txns, invoices=[])
    signals, meta = detect_behavioral_signals(
        investigation_id="tamper",
        resolved_txns=resolved,
        reconciliation=[],
        currency="INR",
    )
    cats = {s.category for s in signals}
    assert "Balance Continuity" in cats
    assert "NACH / EMI Bounce" in cats
    assert meta["balance_discontinuity_gap"] == Decimal("15000.00")
    assert meta["bounce_count"] == Decimal("1")


@pytest.mark.asyncio
async def test_metrics_headline_vs_adjusted_dscr() -> None:
    txns = [
        _tx("T1", "2026-08-01T10:00:00Z", "NEFT/HDFC1/GENUINE CUST/INV1", credit="500000.00", bal="500000.00"),
        _tx("T2", "2026-08-02T10:00:00Z", "RTGS/HDFC2/RING B/ADV", debit="400000.00", bal="100000.00", method="RTGS"),
        _tx("T3", "2026-08-02T14:00:00Z", "NEFT/ICIC1/RING B/RET", credit="400000.00", bal="500000.00"),
    ]
    invs = [
        CanonicalInvoice(invoice_id="I1", counterparty_raw="Genuine Cust", invoice_date="2026-08-01", amount=Decimal("500000.00"), source="GSTR1")
    ]
    resolved, _ = await resolve_entities(company_name="DSCR Co", transactions=txns, invoices=invs)
    loops, _, _, circ_ids = detect_circular_flows(
        company_name="DSCR Co", resolved_txns=resolved, currency="INR"
    )
    recons, _ = reconcile_invoices(
        investigation_id="dscr", invoices=invs, resolved_txns=resolved, circular_txn_ids=circ_ids
    )
    metrics, _ = compute_financial_metrics(
        resolved_txns=resolved,
        invoices=invs,
        reconciliation=recons,
        circular_loops=loops,
        circular_txn_ids=circ_ids,
        monthly_debt_service=Decimal("100000.00"),
        findings_count=1,
    )
    assert metrics.verified_bank_inflows == 500000.0
    assert metrics.flagged_volume == 800000.0
    assert metrics.headline_dscr == 5.0
    assert metrics.adjusted_dscr == 5.0
