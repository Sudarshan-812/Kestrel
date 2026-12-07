from __future__ import annotations

from decimal import Decimal

import pytest

from backend.adapters.base import parse_decimal
from backend.adapters.global_pack import infer_global_payment_method, parse_global_timestamp
from backend.adapters.india_pack import infer_indian_payment_method, parse_indian_timestamp
from backend.engine.circular_graph import detect_circular_flows
from backend.engine.entity_resolution import resolve_entities
from backend.engine.reconciliation import reconcile_invoices
from backend.schemas.kestrel import CanonicalInvoice, CanonicalTransaction


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("₹1,80,00,000", Decimal("18000000.00")),
        ("₹42,00,000.00", Decimal("4200000.00")),
        ("$1,240,000.50", Decimal("1240000.50")),
        ("0.00", Decimal("0.00")),
        ("NA", Decimal("0.00")),
        ("-", Decimal("0.00")),
        (1234.5, Decimal("1234.50")),
    ],
)
def test_parse_decimal_variants(raw, expected: Decimal) -> None:
    assert parse_decimal(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("14-08-2026", "2026-08-14T00:00:00Z"),
        ("14/08/2026 11:45", "2026-08-14T11:45:00Z"),
        ("14/08/26", "2026-08-14T00:00:00Z"),
        ("2026-08-14", "2026-08-14T00:00:00Z"),
    ],
)
def test_indian_date_variants(raw: str, expected: str) -> None:
    assert parse_indian_timestamp(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2026-08-11", "2026-08-11T00:00:00Z"),
        ("08/11/2026", "2026-08-11T00:00:00Z"),
        ("2026-08-11T15:10:00Z", "2026-08-11T15:10:00Z"),
    ],
)
def test_global_date_variants(raw: str, expected: str) -> None:
    assert parse_global_timestamp(raw) == expected


@pytest.mark.parametrize(
    ("narr", "expected"),
    [
        ("UPI/423198/BPCL/FUEL", "UPI"),
        ("RTGS/HDFC001/SHREE/ADV", "RTGS"),
        ("NEFT/ICIC002/KAVERI/INV", "NEFT"),
        ("IMPS/P2A/6234/SWEEP", "IMPS"),
        ("NACH/DR/BAJAJFIN/LN1", "NACH"),
    ],
)
def test_indian_payment_method_inference(narr: str, expected: str) -> None:
    assert infer_indian_payment_method(narr) == expected


@pytest.mark.parametrize(
    ("narr", "expected"),
    [
        ("STRIPE TRANSFER ST-9920", "Stripe Settlement"),
        ("WIRE / MERIDIAN / Q3", "Wire"),
        ("ACH DEBIT / AWS", "ACH"),
        ("POS CARD PURCHASE", "Card"),
    ],
)
def test_global_payment_method_inference(narr: str, expected: str) -> None:
    assert infer_global_payment_method(narr) == expected


@pytest.mark.parametrize(
    ("hours_apart", "return_amt", "should_detect"),
    [
        (2, "1000000.00", True),     # 2h, 100% -> cycle
        (71, "860000.00", True),     # 71h, 86% -> cycle
        (73, "1000000.00", False),   # >72h -> excluded
        (10, "800000.00", False),    # <85% -> excluded
        (10, "1050000.00", False),   # >102% -> excluded
    ],
)
@pytest.mark.asyncio
async def test_circular_boundary_conditions(
    hours_apart: int, return_amt: str, should_detect: bool
) -> None:
    from datetime import datetime, timedelta

    t0 = datetime(2026, 8, 10, 10, 0, 0)
    t1 = t0 + timedelta(hours=hours_apart)
    txns = [
        CanonicalTransaction(
            txn_id="T1",
            timestamp=t0.strftime("%Y-%m-%dT%H:%M:%SZ"),
            raw_narration="RTGS/HDFC1/LOOP PARTNER/ADV",
            payment_method="RTGS",
            debit=Decimal("1000000.00"),
            credit=Decimal("0.00"),
            running_balance=Decimal("500000.00"),
            currency="INR",
        ),
        CanonicalTransaction(
            txn_id="T2",
            timestamp=t1.strftime("%Y-%m-%dT%H:%M:%SZ"),
            raw_narration="NEFT/ICIC1/LOOP PARTNER/RET",
            payment_method="NEFT",
            debit=Decimal("0.00"),
            credit=Decimal(return_amt),
            running_balance=Decimal("500000.00") + Decimal(return_amt),
            currency="INR",
        ),
    ]
    resolved, _ = await resolve_entities(
        company_name="Boundary Co", transactions=txns, invoices=[]
    )
    loops, _, _, _ = detect_circular_flows(
        company_name="Boundary Co", resolved_txns=resolved, currency="INR"
    )
    assert (len(loops) > 0) is should_detect


@pytest.mark.parametrize(
    ("day_offset", "paid_amt", "expected_status"),
    [
        (0, "100000.00", "Matched"),
        (5, "99000.00", "Matched"),     # 1% TDS
        (10, "98000.00", "Matched"),    # 2% TDS
        (15, "90000.00", "Matched"),    # 10% TDS
        (10, "50000.00", "Partial"),    # Partial
        (35, "100000.00", "Unmatched"), # Outside +30d window
        (-5, "100000.00", "Unmatched"), # Outside -3d window
    ],
)
@pytest.mark.asyncio
async def test_reconciliation_window_and_tds_boundaries(
    day_offset: int, paid_amt: str, expected_status: str
) -> None:
    from datetime import datetime, timedelta

    inv_dt = datetime(2026, 8, 15, 10, 0, 0)
    pay_dt = inv_dt + timedelta(days=day_offset)
    txns = [
        CanonicalTransaction(
            txn_id="T1",
            timestamp=pay_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            raw_narration="NEFT/HDFC1/RECON PARTY/INV",
            payment_method="NEFT",
            debit=Decimal("0.00"),
            credit=Decimal(paid_amt),
            running_balance=Decimal(paid_amt),
            currency="INR",
        )
    ]
    invs = [
        CanonicalInvoice(
            invoice_id="INV-1",
            counterparty_raw="Recon Party",
            invoice_date="2026-08-15",
            amount=Decimal("100000.00"),
            source="GSTR1",
        )
    ]
    resolved, _ = await resolve_entities(
        company_name="Test Co", transactions=txns, invoices=invs
    )
    recons, _ = reconcile_invoices(
        investigation_id="test",
        invoices=invs,
        resolved_txns=resolved,
        circular_txn_ids=set(),
    )
    assert recons[0].status == expected_status
