from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

from backend.schemas.kestrel import CanonicalLedger, CanonicalTransaction


def inject_cash_stuffing(ledger: CanonicalLedger, idx: int) -> CanonicalLedger:
    """Inject unexplained pre-application cash-stuffing inflows and/or balance tamper."""
    last = ledger.transactions[-1]
    t0 = datetime.fromisoformat(last.timestamp.replace("Z", "")) + timedelta(days=1)
    ledger.transactions.append(
        CanonicalTransaction(
            txn_id=f"TXN-{idx:02d}TAMPER",
            timestamp=(t0 + timedelta(hours=4)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            raw_narration=f"NEFT/HDFC000441/CLIENT {idx}/FINAL",
            payment_method="NEFT",
            debit=Decimal("0.00"),
            credit=Decimal("100000.00"),
            # Deliberate 50,000 arithmetic break
            running_balance=last.running_balance + Decimal("150000.00"),
            currency="INR",
        )
    )
    return ledger
