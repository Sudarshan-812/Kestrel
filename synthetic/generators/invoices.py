from __future__ import annotations

from decimal import Decimal

from backend.schemas.kestrel import CanonicalInvoice


def make_outward_invoice(
    *,
    invoice_id: str,
    counterparty: str,
    invoice_date: str,
    amount: Decimal,
    source: str = "GSTR1",
    currency: str = "INR",
    gst_or_tax_ref: str | None = None,
) -> CanonicalInvoice:
    return CanonicalInvoice(
        invoice_id=invoice_id,
        counterparty_raw=counterparty,
        invoice_date=invoice_date,
        amount=amount,
        source=source,  # type: ignore[arg-type]
        direction="OUTWARD",
        currency=currency,  # type: ignore[arg-type]
        gst_or_tax_ref=gst_or_tax_ref,
    )
