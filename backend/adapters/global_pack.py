from __future__ import annotations

import csv
import io
import json
from datetime import datetime
from decimal import Decimal

from backend.adapters.base import IngestionAdapter, parse_decimal
from backend.schemas.kestrel import (
    CanonicalInvoice,
    CanonicalLedger,
    CanonicalTransaction,
    PaymentMethod,
)


def parse_global_timestamp(raw: str) -> str:
    val = raw.strip()
    if not val:
        return "2026-08-01T00:00:00Z"
    if "T" in val:
        return val if val.endswith("Z") or "+" in val else f"{val}Z"
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%m/%d/%Y %H:%M", "%m/%d/%Y"):
        try:
            return datetime.strptime(val, fmt).strftime("%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            continue
    return "2026-08-01T00:00:00Z"


def infer_global_payment_method(narration: str, explicit: str | None = None) -> PaymentMethod:
    if explicit:
        up = explicit.strip().upper()
        if up == "ACH":
            return "ACH"
        if up == "WIRE":
            return "Wire"
        if up in {"STRIPE", "STRIPE SETTLEMENT"}:
            return "Stripe Settlement"
        if up == "CARD":
            return "Card"
    up_narr = narration.upper()
    if "STRIPE" in up_narr:
        return "Stripe Settlement"
    if "WIRE" in up_narr:
        return "Wire"
    if "CARD" in up_narr or "POS" in up_narr:
        return "Card"
    return "ACH"


class GlobalPackAdapter(IngestionAdapter):
    """Parses Bank CSV / Plaid-style JSON and Stripe / QuickBooks invoices."""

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
        if bank_filename.lower().endswith(".json"):
            transactions = self._parse_plaid_json(bank_bytes)
        else:
            transactions = self._parse_csv(bank_bytes)

        invoices = self._parse_invoices(invoice_bytes, invoice_filename)
        period_label = self._derive_period(transactions)

        return CanonicalLedger(
            company_name=company_name,
            country=country or "United States",
            sector=sector,
            dataset_pack="Global Pack",
            currency="USD",
            period_label=period_label,
            transactions=transactions,
            invoices=invoices,
            monthly_debt_service=monthly_debt_service,
        )

    def _parse_csv(self, bank_bytes: bytes) -> list[CanonicalTransaction]:
        text = bank_bytes.decode("utf-8-sig", errors="replace")
        reader = csv.DictReader(io.StringIO(text))
        txns: list[CanonicalTransaction] = []
        for idx, row in enumerate(reader, start=1):
            norm = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
            txn_id = norm.get("txn_id") or norm.get("id") or f"TXN-{idx:03d}"
            narration = norm.get("narration") or norm.get("description") or norm.get("name") or ""
            debit = parse_decimal(norm.get("debit"))
            credit = parse_decimal(norm.get("credit"))
            if debit == 0 and credit == 0 and norm.get("amount"):
                amt = parse_decimal(norm.get("amount"))
                if amt < 0:
                    debit = abs(amt)
                else:
                    credit = amt
            balance = parse_decimal(norm.get("running_balance") or norm.get("balance"))
            txns.append(
                CanonicalTransaction(
                    txn_id=txn_id,
                    timestamp=parse_global_timestamp(norm.get("timestamp") or norm.get("date") or ""),
                    raw_narration=narration,
                    payment_method=infer_global_payment_method(narration, norm.get("payment_method")),
                    debit=debit,
                    credit=credit,
                    running_balance=balance,
                    currency="USD",
                    account_id=norm.get("account_id") or "PRIMARY",
                )
            )
        return txns

    def _parse_plaid_json(self, bank_bytes: bytes) -> list[CanonicalTransaction]:
        data = json.loads(bank_bytes.decode("utf-8", errors="replace"))
        raw_txns = data if isinstance(data, list) else data.get("transactions", [])
        txns: list[CanonicalTransaction] = []
        for idx, item in enumerate(raw_txns, start=1):
            amt = parse_decimal(item.get("amount"))
            debit = parse_decimal(item.get("debit"))
            credit = parse_decimal(item.get("credit"))
            if debit == 0 and credit == 0 and amt != 0:
                if amt > 0:
                    debit = amt
                else:
                    credit = abs(amt)
            narration = str(item.get("raw_narration") or item.get("name") or item.get("narration") or "")
            txns.append(
                CanonicalTransaction(
                    txn_id=str(item.get("txn_id") or item.get("transaction_id") or f"TXN-{idx:03d}"),
                    timestamp=parse_global_timestamp(str(item.get("timestamp") or item.get("date") or "")),
                    raw_narration=narration,
                    payment_method=infer_global_payment_method(narration, item.get("payment_method")),
                    debit=debit,
                    credit=credit,
                    running_balance=parse_decimal(item.get("running_balance") or item.get("balance")),
                    currency="USD",
                    account_id=str(item.get("account_id") or "PRIMARY"),
                )
            )
        return txns

    def _parse_invoices(
        self, invoice_bytes: bytes | None, invoice_filename: str | None
    ) -> list[CanonicalInvoice]:
        if not invoice_bytes:
            return []
        if invoice_filename and invoice_filename.lower().endswith(".csv"):
            text = invoice_bytes.decode("utf-8-sig", errors="replace")
            reader = csv.DictReader(io.StringIO(text))
            invoices: list[CanonicalInvoice] = []
            for idx, row in enumerate(reader, start=1):
                norm = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
                invoices.append(
                    CanonicalInvoice(
                        invoice_id=norm.get("invoice_id") or norm.get("id") or f"INV-{idx:03d}",
                        counterparty_raw=norm.get("counterparty") or norm.get("customer") or "Unknown",
                        invoice_date=parse_global_timestamp(norm.get("invoice_date") or norm.get("date") or "")[:10],
                        amount=parse_decimal(norm.get("amount") or norm.get("invoice_amount")),
                        tax_amount=parse_decimal(norm.get("tax_amount")),
                        source="QUICKBOOKS",
                        direction="OUTWARD",
                        currency="USD",
                        gst_or_tax_ref=norm.get("gst_or_tax_ref") or norm.get("qb_ref"),
                    )
                )
            return invoices

        data = json.loads(invoice_bytes.decode("utf-8", errors="replace"))
        raw_list = data if isinstance(data, list) else data.get("invoices", [])
        return [
            CanonicalInvoice(
                invoice_id=str(item.get("invoice_id") or item.get("id") or f"INV-{idx:03d}"),
                counterparty_raw=str(item.get("counterparty") or item.get("counterparty_raw") or "Unknown"),
                invoice_date=parse_global_timestamp(str(item.get("invoice_date") or ""))[:10],
                amount=parse_decimal(item.get("amount") or item.get("invoice_amount")),
                tax_amount=parse_decimal(item.get("tax_amount")),
                source=item.get("source", "QUICKBOOKS"),
                direction=item.get("direction", "OUTWARD"),
                currency="USD",
                gst_or_tax_ref=item.get("gst_or_tax_ref"),
            )
            for idx, item in enumerate(raw_list, start=1)
        ]

    @staticmethod
    def _derive_period(transactions: list[CanonicalTransaction]) -> str:
        if not transactions:
            return "N/A"
        dates = sorted(t.timestamp[:10] for t in transactions)
        start = datetime.strptime(dates[0], "%Y-%m-%d").strftime("%b %Y")
        end = datetime.strptime(dates[-1], "%Y-%m-%d").strftime("%b %Y")
        return start if start == end else f"{start} – {end}"
