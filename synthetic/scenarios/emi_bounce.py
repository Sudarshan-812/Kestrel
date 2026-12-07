from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

from backend.schemas.kestrel import CanonicalLedger, CanonicalTransaction


def inject_emi_bounce(ledger: CanonicalLedger, idx: int) -> CanonicalLedger:
    """Inject a NACH / EMI bounce marker."""
    last = ledger.transactions[-1]
    t0 = datetime.fromisoformat(last.timestamp.replace("Z", "")) + timedelta(days=1)
    ledger.transactions.append(
        CanonicalTransaction(
            txn_id=f"TXN-{idx:02d}BNC",
            timestamp=t0.strftime("%Y-%m-%dT%H:%M:%SZ"),
            raw_narration="NACH/DR/BAJAJFIN/LN-4410/NACH RTN BOUNCE-INSUFF",
            payment_method="NACH",
            debit=Decimal("0.00"),
            credit=Decimal("0.00"),
            running_balance=last.running_balance,
            currency="INR",
        )
    )
    return ledger
