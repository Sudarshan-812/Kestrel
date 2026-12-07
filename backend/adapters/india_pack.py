from __future__ import annotations

import csv
import io
import json
import re
from datetime import datetime
from decimal import Decimal

import pdfplumber
from backend.adapters.base import IngestionAdapter, parse_decimal
from backend.schemas.kestrel import (
    CanonicalInvoice,
    CanonicalLedger,
    CanonicalTransaction,
    PaymentMethod,
)


def parse_indian_timestamp(raw: str) -> str:
    """Normalize DD-MM-YYYY, DD/MM/YY, or ISO timestamps to ISO-8601 UTC string."""
    val = raw.strip()
    if not val:
        return "2026-08-01T00:00:00Z"
    if re.match(r"^\d{4}-\d{2}-\d{2}T", val):
        return val if val.endswith("Z") or "+" in val else f"{val}Z"
    for fmt in (
        "%d-%m-%Y %H:%M:%S",
        "%d-%m-%Y %H:%M",
        "%d-%m-%Y",
        "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M",
        "%d/%m/%Y",
        "%d/%m/%y %H:%M",
        "%d/%m/%y",
        "%Y-%m-%d",
    ):
        try:
            dt = datetime.strptime(val, fmt)
            return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            continue
    return "2026-08-01T00:00:00Z"


def infer_indian_payment_method(narration: str, explicit: str | None = None) -> PaymentMethod:
    if explicit:
        up = explicit.strip().upper()
        if up in {"UPI", "NEFT", "IMPS", "RTGS", "NACH", "CARD"}:
            return "Card" if up == "CARD" else up  # type: ignore[return-value]
    up_narr = narration.upper()
    for method in ("RTGS", "NEFT", "IMPS", "UPI", "NACH"):
        if method in up_narr:
            return method  # type: ignore[return-value]
    if "ECS" in up_narr or "CHQ" in up_narr:
        return "NACH"
    return "NEFT"


class IndiaPackAdapter(IngestionAdapter):
    """Parses Indian bank CSV/PDF statements and GSTR-1/2B/3B JSON or invoice CSVs."""

    def parse(
        self,
        *,
        company_name: str,
        country: str,
        sector: str,
        bank_bytes: bytes,
        bank_filename: str,
        invoice_bytes: bytes | None = None,
        invoice_filename: str | None = None,
        monthly_debt_service: Decimal = Decimal("0.00"),
    ) -> CanonicalLedger:
        if bank_filename.lower().endswith(".pdf"):
            transactions = self._parse_pdf(bank_bytes)
        else:
            transactions = self._parse_csv(bank_bytes)

        invoices, gstr3b_outward, gstr2b_itc, gstr3b_itc = self._parse_invoices(
            invoice_bytes, invoice_filename
        )

        period_label = self._derive_period(transactions)

        return CanonicalLedger(
            company_name=company_name,
            country=country or "India",
            sector=sector,
            dataset_pack="India Pack",
            currency="INR",
            period_label=period_label,
            transactions=transactions,
            invoices=invoices,
            monthly_debt_service=monthly_debt_service,
            gstr3b_outward_total=gstr3b_outward,
            gstr2b_itc_total=gstr2b_itc,
            gstr3b_itc_claimed=gstr3b_itc,
        )

    def _parse_csv(self, bank_bytes: bytes) -> list[CanonicalTransaction]:
        text = bank_bytes.decode("utf-8-sig", errors="replace")
        reader = csv.DictReader(io.StringIO(text))
        txns: list[CanonicalTransaction] = []
        for idx, row in enumerate(reader, start=1):
            norm = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
            txn_id = norm.get("txn_id") or norm.get("id") or f"TXN-{idx:03d}"
            ts_raw = (
                norm.get("timestamp")
                or norm.get("date")
                or norm.get("txn_date")
                or norm.get("value_date")
                or ""
            )
            narration = (
                norm.get("narration")
                or norm.get("raw_narration")
                or norm.get("description")
                or norm.get("particulars")
                or ""
            )
            debit = parse_decimal(norm.get("debit") or norm.get("withdrawal"))
            credit = parse_decimal(norm.get("credit") or norm.get("deposit"))
            balance = parse_decimal(
                norm.get("running_balance") or norm.get("balance") or norm.get("closing_balance")
            )
            method = infer_indian_payment_method(narration, norm.get("payment_method") or norm.get("mode"))
            account_id = norm.get("account_id") or "PRIMARY"
            txns.append(
                CanonicalTransaction(
                    txn_id=txn_id,
                    timestamp=parse_indian_timestamp(ts_raw),
                    raw_narration=narration,
                    payment_method=method,
                    debit=debit,
                    credit=credit,
                    running_balance=balance,
                    currency="INR",
                    account_id=account_id,
                )
            )
        return txns

    def _parse_pdf(self, bank_bytes: bytes) -> list[CanonicalTransaction]:
        lines: list[str] = []
        with pdfplumber.open(io.BytesIO(bank_bytes)) as pdf:
            for page in pdf.pages:
                text = page.extract_text() or ""
                lines.extend(text.splitlines())

        txns: list[CanonicalTransaction] = []
        # Match lines starting with DD-MM-YYYY or DD/MM/YYYY
        row_pattern = re.compile(
            r"^(?P<date>\d{2}[-/]\d{2}[-/]\d{2,4})\s+(?P<narr>.+?)\s+(?P<amt>[\d,]+\.\d{2})\s+(?P<dc>DR|CR)\s+(?P<bal>[\d,]+\.\d{2})$",
            re.IGNORECASE,
        )
        for idx, line in enumerate(lines, start=1):
            m = row_pattern.match(line.strip())
            if not m:
                continue
            amt = parse_decimal(m.group("amt"))
            dc = m.group("dc").upper()
            narration = m.group("narr").strip()
            txns.append(
                CanonicalTransaction(
                    txn_id=f"TXN-{len(txns) + 1:03d}",
                    timestamp=parse_indian_timestamp(m.group("date")),
                    raw_narration=narration,
                    payment_method=infer_indian_payment_method(narration),
                    debit=amt if dc == "DR" else Decimal("0.00"),
                    credit=amt if dc == "CR" else Decimal("0.00"),
                    running_balance=parse_decimal(m.group("bal")),
                    currency="INR",
                    account_id="PRIMARY",
                )
            )
        return txns

    def _parse_invoices(
        self, invoice_bytes: bytes | None, invoice_filename: str | None
    ) -> tuple[list[CanonicalInvoice], Decimal | None, Decimal | None, Decimal | None]:
        if not invoice_bytes:
            return [], None, None, None

        if invoice_filename and invoice_filename.lower().endswith(".csv"):
            text = invoice_bytes.decode("utf-8-sig", errors="replace")
            reader = csv.DictReader(io.StringIO(text))
            invoices: list[CanonicalInvoice] = []
            for idx, row in enumerate(reader, start=1):
                norm = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
                invoices.append(
                    CanonicalInvoice(
                        invoice_id=norm.get("invoice_id") or norm.get("id") or f"INV-{idx:03d}",
                        counterparty_raw=norm.get("counterparty") or norm.get("party_name") or "Unknown",
                        invoice_date=parse_indian_timestamp(norm.get("invoice_date") or norm.get("date") or "")[:10],
                        amount=parse_decimal(norm.get("amount") or norm.get("invoice_amount")),
                        tax_amount=parse_decimal(norm.get("tax_amount") or norm.get("gst")),
                        source="GSTR1",
                        direction="OUTWARD",
                        currency="INR",
                        gst_or_tax_ref=norm.get("gst_ref") or norm.get("gst_or_tax_ref"),
                    )
                )
            return invoices, None, None, None

        data = json.loads(invoice_bytes.decode("utf-8", errors="replace"))
        raw_list = data if isinstance(data, list) else data.get("invoices", [])
        invoices = []
        for idx, item in enumerate(raw_list, start=1):
            invoices.append(
                CanonicalInvoice(
                    invoice_id=str(item.get("invoice_id") or item.get("id") or f"INV-{idx:03d}"),
                    counterparty_raw=str(item.get("counterparty") or item.get("counterparty_raw") or "Unknown"),
                    invoice_date=parse_indian_timestamp(str(item.get("invoice_date") or ""))[:10],
                    amount=parse_decimal(item.get("amount") or item.get("invoice_amount")),
                    tax_amount=parse_decimal(item.get("tax_amount")),
                    source=item.get("source", "GSTR1"),
                    direction=item.get("direction", "OUTWARD"),
                    currency="INR",
                    gst_or_tax_ref=item.get("gst_or_tax_ref"),
                )
            )
        gstr3b_outward = (
            parse_decimal(data.get("gstr3b_outward_total"))
            if isinstance(data, dict) and data.get("gstr3b_outward_total") is not None
            else None
        )
        gstr2b_itc = (
            parse_decimal(data.get("gstr2b_itc_total"))
            if isinstance(data, dict) and data.get("gstr2b_itc_total") is not None
            else None
        )
        gstr3b_itc = (
            parse_decimal(data.get("gstr3b_itc_claimed"))
            if isinstance(data, dict) and data.get("gstr3b_itc_claimed") is not None
            else None
        )
        return invoices, gstr3b_outward, gstr2b_itc, gstr3b_itc

    @staticmethod
    def _derive_period(transactions: list[CanonicalTransaction]) -> str:
        if not transactions:
            return "N/A"
        dates = sorted(t.timestamp[:10] for t in transactions)
        start = datetime.strptime(dates[0], "%Y-%m-%d").strftime("%b %Y")
        end = datetime.strptime(dates[-1], "%Y-%m-%d").strftime("%b %Y")
        return start if start == end else f"{start} – {end}"
