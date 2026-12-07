from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

from backend.schemas.kestrel import CanonicalLedger, CanonicalTransaction


def inject_circular_trading(ledger: CanonicalLedger, idx: int) -> CanonicalLedger:
    """Inject a 3-hop circular trading ring into a clean ledger."""
    last = ledger.transactions[-1]
    bal = last.running_balance
    t0 = datetime.fromisoformat(last.timestamp.replace("Z", "")) + timedelta(days=1)
    amt = Decimal("1200000.00")

    bal -= amt
    ledger.transactions.extend(
        [
            CanonicalTransaction(
                txn_id=f"TXN-{idx:02d}C1",
                timestamp=t0.strftime("%Y-%m-%dT%H:%M:%SZ"),
                raw_narration=f"RTGS/HDFC000991/SHELL LOGISTICS {idx}/ADV",
                payment_method="RTGS",
                debit=amt,
                credit=Decimal("0.00"),
                running_balance=bal,
                currency="INR",
            ),
            CanonicalTransaction(
                txn_id=f"TXN-{idx:02d}C2",
                timestamp=(t0 + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                raw_narration=f"RTGS/ICIC000882/SHELL LOGISTICS {idx} TO RING IMPEX {idx}/LOT",
                payment_method="RTGS",
                debit=amt,
                credit=Decimal("0.00"),
                running_balance=bal,
                currency="INR",
                account_id="INTERMEDIARY_TRAIL",
            ),
            CanonicalTransaction(
                txn_id=f"TXN-{idx:02d}C3",
                timestamp=(t0 + timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                raw_narration=f"NEFT/UTIB000773/RING IMPEX {idx}/INV-RING",
                payment_method="NEFT",
                debit=Decimal("0.00"),
                credit=amt,
                running_balance=bal + amt,
                currency="INR",
            ),
        ]
    )
    return ledger
