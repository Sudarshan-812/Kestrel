from __future__ import annotations

import json
from decimal import Decimal

from backend.adapters.base import parse_decimal
from backend.adapters.global_pack import GlobalPackAdapter
from backend.adapters.india_pack import IndiaPackAdapter, parse_indian_timestamp


def test_parse_decimal_indian_commas_and_symbols() -> None:
    assert parse_decimal("₹14,00,000.50") == Decimal("1400000.50")
    assert parse_decimal("$1,250.00") == Decimal("1250.00")
    assert parse_decimal("—") == Decimal("0.00")
    assert parse_decimal(None) == Decimal("0.00")


def test_parse_indian_timestamp_formats() -> None:
    assert parse_indian_timestamp("14-08-2026 10:12") == "2026-08-14T10:12:00Z"
    assert parse_indian_timestamp("14/08/26") == "2026-08-14T00:00:00Z"
    assert parse_indian_timestamp("2026-08-14T14:20:00Z") == "2026-08-14T14:20:00Z"


def test_india_pack_csv_and_gstr_json() -> None:
    csv_bytes = (
        "txn_id,date,narration,debit,credit,running_balance\n"
        'TXN-01,14-08-2026 10:12,"RTGS/HDFC0001/SHREE LOGISTICS/ADV","14,00,000.00","0.00","8,42,500.00"\n'
        'TXN-02,15-08-2026 11:00,"UPI/123456/BPCL FLEET/FUEL","4,500.00","0.00","8,38,000.00"\n'
    ).encode("utf-8")
    inv_bytes = json.dumps(
        {
            "invoices": [
                {
                    "invoice_id": "INV-01",
                    "counterparty": "Shree Logistics",
                    "invoice_date": "12-08-2026",
                    "amount": "14,00,000.00",
                }
            ],
            "gstr3b_outward_total": "14,00,000.00",
        }
    ).encode("utf-8")

    ledger = IndiaPackAdapter().parse(
        company_name="Test India Co",
        country="India",
        sector="Logistics",
        bank_bytes=csv_bytes,
        bank_filename="bank.csv",
        invoice_bytes=inv_bytes,
        invoice_filename="gstr.json",
    )
    assert ledger.currency == "INR"
    assert len(ledger.transactions) == 2
    assert ledger.transactions[0].payment_method == "RTGS"
    assert ledger.transactions[0].debit == Decimal("1400000.00")
    assert ledger.transactions[1].payment_method == "UPI"
    assert len(ledger.invoices) == 1
    assert ledger.invoices[0].amount == Decimal("1400000.00")


def _minimal_pdf_with_lines(lines: list[str]) -> bytes:
    """Construct a valid minimal 1-page PDF containing plain text lines."""
    stream_cmds = ["BT", "/F1 10 Tf", "50 750 Td"]
    for idx, line in enumerate(lines):
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        if idx > 0:
            stream_cmds.append("0 -14 Td")
        stream_cmds.append(f"({escaped}) Tj")
    stream_cmds.append("ET")
    stream_data = "\n".join(stream_cmds).encode("latin-1")

    objs = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n",
        f"4 0 obj\n<< /Length {len(stream_data)} >>\nstream\n".encode("latin-1")
        + stream_data
        + b"\nendstream\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for o in objs:
        offsets.append(len(out))
        out.extend(o)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(
        f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "latin-1"
        )
    )
    return bytes(out)


def test_india_pack_pdf_parser() -> None:
    pdf_bytes = _minimal_pdf_with_lines(
        [
            "14-08-2026 RTGS/HDFC001/SHREE LOGISTICS/ADV 1,40,000.00 DR 8,60,000.00",
            "15-08-2026 NEFT/ICIC002/DECCAN HARDWARE/INV 2,50,000.00 CR 11,10,000.00",
        ]
    )

    ledger = IndiaPackAdapter().parse(
        company_name="PDF Co",
        country="India",
        sector="Trading",
        bank_bytes=pdf_bytes,
        bank_filename="statement.pdf",
    )
    assert len(ledger.transactions) == 2
    assert ledger.transactions[0].debit == Decimal("140000.00")
    assert ledger.transactions[1].credit == Decimal("250000.00")


def test_global_pack_plaid_json_and_quickbooks_csv() -> None:
    plaid_bytes = json.dumps(
        {
            "transactions": [
                {
                    "transaction_id": "TXN-G1",
                    "date": "2026-08-11",
                    "name": "STRIPE TRANSFER ST-991 PAYOUT",
                    "amount": -68500.00,
                    "running_balance": 112400.00,
                }
            ]
        }
    ).encode("utf-8")
    qb_csv = (
        "invoice_id,customer,date,amount\n"
        "INV-G1,Stripe Settlements,2026-08-05,70545.80\n"
    ).encode("utf-8")

    ledger = GlobalPackAdapter().parse(
        company_name="Global Co",
        country="United States",
        sector="SaaS",
        bank_bytes=plaid_bytes,
        bank_filename="plaid.json",
        invoice_bytes=qb_csv,
        invoice_filename="qb.csv",
    )
    assert ledger.currency == "USD"
    assert ledger.transactions[0].credit == Decimal("68500.00")
    assert ledger.transactions[0].payment_method == "Stripe Settlement"
    assert ledger.invoices[0].amount == Decimal("70545.80")
