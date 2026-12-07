from __future__ import annotations

from decimal import Decimal

from backend.schemas.kestrel import CanonicalInvoice, CanonicalLedger


def inject_phantom_revenue(ledger: CanonicalLedger, idx: int) -> CanonicalLedger:
    """Inject an uncollected/phantom outward invoice with no bank settlement."""
    ledger.invoices.append(
        CanonicalInvoice(
            invoice_id=f"INV-{idx:02d}99",
            counterparty_raw=f"Phantom Buyer {idx} Pvt Ltd",
            invoice_date="2026-08-20",
            amount=Decimal("1850000.00"),
            source="GSTR1",
        )
    )
    return ledger
