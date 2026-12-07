from __future__ import annotations

import json
from decimal import Decimal

from backend.schemas.kestrel import CanonicalInvoice


def export_gstr1_json(
    invoices: list[CanonicalInvoice],
    *,
    gstr3b_outward_total: Decimal | None = None,
) -> str:
    payload = {
        "invoices": [
            {
                "invoice_id": inv.invoice_id,
                "counterparty": inv.counterparty_raw,
                "invoice_date": inv.invoice_date,
                "amount": str(inv.amount),
                "source": inv.source,
                "gst_or_tax_ref": inv.gst_or_tax_ref,
            }
            for inv in invoices
        ],
        "gstr3b_outward_total": str(
            gstr3b_outward_total
            if gstr3b_outward_total is not None
            else sum((i.amount for i in invoices), Decimal("0.00"))
        ),
    }
    return json.dumps(payload, indent=2)
