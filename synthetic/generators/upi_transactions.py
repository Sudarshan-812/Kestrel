from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from backend.schemas.kestrel import CanonicalTransaction


def make_upi_narration(utr: str, merchant: str, purpose: str) -> str:
    return f"UPI/{utr}/{merchant.upper()}/{purpose.upper()}"


def make_upi_expense(
    *,
    txn_id: str,
    ts: datetime,
    utr: str,
    merchant: str,
    purpose: str,
    amount: Decimal,
    running_balance: Decimal,
) -> CanonicalTransaction:
    return CanonicalTransaction(
        txn_id=txn_id,
        timestamp=ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
        raw_narration=make_upi_narration(utr, merchant, purpose),
        payment_method="UPI",
        debit=amount,
        credit=Decimal("0.00"),
        running_balance=running_balance,
        currency="INR",
    )
