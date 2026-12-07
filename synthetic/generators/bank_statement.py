from __future__ import annotations

import random
from datetime import datetime, timedelta
from decimal import Decimal

from backend.schemas.kestrel import CanonicalInvoice, CanonicalLedger, CanonicalTransaction
from synthetic.generators.business import generate_business_profile


def build_clean_bank_ledger(
    idx: int, rng: random.Random, *, seasonal: bool = False
) -> tuple[CanonicalLedger, list[CanonicalInvoice]]:
    profile = generate_business_profile(idx, rng, seasonal=seasonal)
    base_dt = datetime(2026, 4, 1, 10, 0, 0)
    bal = Decimal("500000.00")
    txns: list[CanonicalTransaction] = []
    invoices: list[CanonicalInvoice] = []
    tds_rate = Decimal("0.02") if seasonal else Decimal("0.01")

    for m in range(6):
        dt = base_dt + timedelta(days=30 * m + rng.randint(1, 10))
        if seasonal and m in (2, 3):
            inv_amt = Decimal(rng.randint(18, 25)) * Decimal("100000.00")
        elif seasonal:
            inv_amt = Decimal(rng.randint(3, 5)) * Decimal("100000.00")
        else:
            inv_amt = Decimal(rng.randint(8, 14)) * Decimal("100000.00")

        net_paid = (inv_amt * (Decimal("1.00") - tds_rate)).quantize(Decimal("0.01"))
        party = f"Customer {idx}-{m + 1} Enterprises"
        inv_id = f"INV-{idx:02d}{m + 1:02d}"
        invoices.append(
            CanonicalInvoice(
                invoice_id=inv_id,
                counterparty_raw=party,
                invoice_date=dt.strftime("%Y-%m-%d"),
                amount=inv_amt,
                source="GSTR1",
            )
        )
        pay_dt = dt + timedelta(days=rng.randint(2, 7))
        bal += net_paid
        txns.append(
            CanonicalTransaction(
                txn_id=f"TXN-{idx:02d}{m + 1:02d}",
                timestamp=pay_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                raw_narration=f"NEFT/HDFC000100{m}/{party.upper()}/{inv_id} NET TDS",
                payment_method="NEFT",
                debit=Decimal("0.00"),
                credit=net_paid,
                running_balance=bal,
                currency="INR",
            )
        )
        exp = (net_paid * Decimal("0.65")).quantize(Decimal("0.01"))
        bal -= exp
        txns.append(
            CanonicalTransaction(
                txn_id=f"TXN-{idx:02d}{m + 1:02d}D",
                timestamp=(pay_dt + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                raw_narration=f"RTGS/ICIC000200{m}/SUPPLIER {idx} CORP/PO-{m}",
                payment_method="RTGS",
                debit=exp,
                credit=Decimal("0.00"),
                running_balance=bal,
                currency="INR",
            )
        )

    ledger = CanonicalLedger(
        company_name=profile.company_name,
        country=profile.country,
        sector=profile.sector,
        dataset_pack="India Pack",
        currency="INR",
        period_label="Apr 2026 – Sep 2026",
        transactions=txns,
        invoices=invoices,
        monthly_debt_service=Decimal("80000.00"),
    )
    return ledger, invoices
