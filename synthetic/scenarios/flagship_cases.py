from __future__ import annotations

from decimal import Decimal

from backend.schemas.kestrel import CanonicalInvoice, CanonicalLedger, CanonicalTransaction


def build_apex_traders_ledger() -> CanonicalLedger:
    """
    Case 1: Apex Traders (India Pack)
    ₹1.80 Cr reported turnover, 3-hop circular ring (Apex -> Shree Logistics -> Kaveri Impex -> Apex)
    rotating ₹42.00 L across a 4h 08m cycle (₹14.00 L per hop), plus NACH bounce & OD sweep.
    """
    txns = [
        CanonicalTransaction(
            txn_id="TXN-000",
            timestamp="2026-04-12T10:00:00Z",
            raw_narration="NEFT/HDFC0000101/MAHARASHTRA STEEL/INV-201",
            payment_method="NEFT",
            debit=Decimal("0.00"),
            credit=Decimal("3200000.00"),
            running_balance=Decimal("4200000.00"),
            currency="INR",
        ),
        CanonicalTransaction(
            txn_id="TXN-000B",
            timestamp="2026-05-15T11:30:00Z",
            raw_narration="RTGS/ICIC0000202/WESTERN ALLOYS/INV-202",
            payment_method="RTGS",
            debit=Decimal("0.00"),
            credit=Decimal("4500000.00"),
            running_balance=Decimal("8700000.00"),
            currency="INR",
        ),
        CanonicalTransaction(
            txn_id="TXN-000C",
            timestamp="2026-06-18T14:15:00Z",
            raw_narration="RTGS/SBIN0000303/PRECISION CASTINGS/INV-203",
            payment_method="RTGS",
            debit=Decimal("0.00"),
            credit=Decimal("4480000.00"),
            running_balance=Decimal("13180000.00"),
            currency="INR",
        ),
        CanonicalTransaction(
            txn_id="TXN-000D",
            timestamp="2026-07-20T16:00:00Z",
            raw_narration="NEFT/KKBK0001822/HINDUSTAN TOOLS/PO-889",
            payment_method="NEFT",
            debit=Decimal("10937500.00"),
            credit=Decimal("0.00"),
            running_balance=Decimal("2242500.00"),
            currency="INR",
        ),
        CanonicalTransaction(
            txn_id="TXN-001",
            timestamp="2026-08-14T10:12:00Z",
            raw_narration="RTGS/HDFC0001284/SHREE LOGISTICS/FREIGHT ADV 882",
            payment_method="RTGS",
            debit=Decimal("1400000.00"),
            credit=Decimal("0.00"),
            running_balance=Decimal("842500.00"),
            currency="INR",
        ),
        CanonicalTransaction(
            txn_id="TXN-002",
            timestamp="2026-08-14T11:45:00Z",
            raw_narration="RTGS/ICIC0000412/SHREE TO KAVERI IMPEX/LOT 44B",
            payment_method="RTGS",
            debit=Decimal("1400000.00"),
            credit=Decimal("0.00"),
            running_balance=Decimal("842500.00"),
            currency="INR",
            account_id="INTERMEDIARY_TRAIL",
        ),
        CanonicalTransaction(
            txn_id="TXN-003",
            timestamp="2026-08-14T14:20:00Z",
            raw_narration="NEFT/UTIB0000918/KAVERI IMPEX/INV-204 SETTLEMENT",
            payment_method="NEFT",
            debit=Decimal("0.00"),
            credit=Decimal("1400000.00"),
            running_balance=Decimal("2242500.00"),
            currency="INR",
        ),
        CanonicalTransaction(
            txn_id="TXN-004",
            timestamp="2026-08-18T09:30:00Z",
            raw_narration="NEFT/SBIN0004412/DECCAN HARDWARE/INV-205 PARTIAL",
            payment_method="NEFT",
            debit=Decimal("0.00"),
            credit=Decimal("640000.00"),
            running_balance=Decimal("2882500.00"),
            currency="INR",
        ),
        CanonicalTransaction(
            txn_id="TXN-005",
            timestamp="2026-08-21T16:05:00Z",
            raw_narration="UPI/423198402192/BPCL FLEET/DIESEL",
            payment_method="UPI",
            debit=Decimal("48500.00"),
            credit=Decimal("0.00"),
            running_balance=Decimal("2834000.00"),
            currency="INR",
        ),
        CanonicalTransaction(
            txn_id="TXN-006",
            timestamp="2026-08-25T11:10:00Z",
            raw_narration="IMPS/P2A/6234910281/INTERNAL SWEEP/OD-991",
            payment_method="IMPS",
            debit=Decimal("500000.00"),
            credit=Decimal("0.00"),
            running_balance=Decimal("2334000.00"),
            currency="INR",
        ),
        CanonicalTransaction(
            txn_id="TXN-007",
            timestamp="2026-08-29T17:42:00Z",
            raw_narration="IMPS/P2A/6238841190/OD RETURN SWEEP",
            payment_method="IMPS",
            debit=Decimal("0.00"),
            credit=Decimal("500000.00"),
            running_balance=Decimal("2834000.00"),
            currency="INR",
        ),
        CanonicalTransaction(
            txn_id="TXN-008",
            timestamp="2026-09-02T10:02:00Z",
            raw_narration="NEFT/KKBK0001822/HINDUSTAN TOOLS/PO-901",
            payment_method="NEFT",
            debit=Decimal("420000.00"),
            credit=Decimal("0.00"),
            running_balance=Decimal("2414000.00"),
            currency="INR",
        ),
        CanonicalTransaction(
            txn_id="TXN-009",
            timestamp="2026-09-05T13:18:00Z",
            raw_narration="RTGS/HDFC0000219/VANGUARD INFRA/INV-206",
            payment_method="RTGS",
            debit=Decimal("0.00"),
            credit=Decimal("980000.00"),
            running_balance=Decimal("3394000.00"),
            currency="INR",
        ),
        CanonicalTransaction(
            txn_id="TXN-010",
            timestamp="2026-09-10T15:50:00Z",
            raw_narration="NACH/DR/BAJAJFIN/LN-882910/BOUNCE-INSUFF",
            payment_method="NACH",
            debit=Decimal("0.00"),
            credit=Decimal("0.00"),
            running_balance=Decimal("3394000.00"),
            currency="INR",
        ),
    ]

    invoices = [
        CanonicalInvoice(
            invoice_id="INV-201",
            counterparty_raw="Maharashtra Steel",
            invoice_date="2026-04-08",
            amount=Decimal("3200000.00"),
            source="GSTR1",
            gst_or_tax_ref="GSTR-1 / 2604-0101",
        ),
        CanonicalInvoice(
            invoice_id="INV-202",
            counterparty_raw="Western Alloys",
            invoice_date="2026-05-10",
            amount=Decimal("4500000.00"),
            source="GSTR1",
            gst_or_tax_ref="GSTR-1 / 2605-0211",
        ),
        CanonicalInvoice(
            invoice_id="INV-203",
            counterparty_raw="Precision Castings",
            invoice_date="2026-06-12",
            amount=Decimal("6460000.00"),
            source="GSTR1",
            gst_or_tax_ref="GSTR-1 / 2606-0309",
        ),
        CanonicalInvoice(
            invoice_id="INV-204",
            counterparty_raw="Kaveri Impex LLP",
            invoice_date="2026-08-12",
            amount=Decimal("1400000.00"),
            source="GSTR1",
            gst_or_tax_ref="GSTR-1 / 2608-4410",
        ),
        CanonicalInvoice(
            invoice_id="INV-205",
            counterparty_raw="Deccan Hardware Co.",
            invoice_date="2026-08-15",
            amount=Decimal("920000.00"),
            source="GSTR1",
            gst_or_tax_ref="GSTR-1 / 2608-4489",
        ),
        CanonicalInvoice(
            invoice_id="INV-206",
            counterparty_raw="Vanguard Infra Materials",
            invoice_date="2026-09-01",
            amount=Decimal("980000.00"),
            source="GSTR1",
            gst_or_tax_ref="GSTR-1 / 2609-1022",
        ),
        CanonicalInvoice(
            invoice_id="INV-207",
            counterparty_raw="Mehta Electricals",
            invoice_date="2026-09-08",
            amount=Decimal("540000.00"),
            source="GSTR1",
            gst_or_tax_ref="GSTR-1 / 2609-1190",
        ),
    ]

    return CanonicalLedger(
        company_name="Apex Traders",
        country="India",
        sector="Wholesale & Industrial Distribution",
        dataset_pack="India Pack",
        currency="INR",
        period_label="Apr 2026 – Sep 2026",
        transactions=txns,
        invoices=invoices,
        monthly_debt_service=Decimal("150000.00"),
    )


def build_monsoon_agro_ledger() -> CanonicalLedger:
    """
    Case 2: Monsoon Agro Inputs (India Pack — Negative Control)
    Seasonal June–August Kharif inflows with legitimate 1%/2% TDS deductions.
    """
    txns = [
        CanonicalTransaction(
            txn_id="TXN-100",
            timestamp="2026-04-10T10:00:00Z",
            raw_narration="NEFT/MAHB0000211/SAHYADRI FARMERS COOP/ADVANCE",
            payment_method="NEFT",
            debit=Decimal("0.00"),
            credit=Decimal("1176000.00"),
            running_balance=Decimal("1500000.00"),
            currency="INR",
        ),
        CanonicalTransaction(
            txn_id="TXN-101",
            timestamp="2026-06-15T11:05:00Z",
            raw_narration="RTGS/MAHB0000211/SAHYADRI FARMERS COOP/KHARIF SEED LOT",
            payment_method="RTGS",
            debit=Decimal("0.00"),
            credit=Decimal("4950000.00"),
            running_balance=Decimal("6450000.00"),
            currency="INR",
        ),
        CanonicalTransaction(
            txn_id="TXN-102",
            timestamp="2026-07-08T14:22:00Z",
            raw_narration="NEFT/BARB0NARMAD/NARMADA AGRI DISTRIBUTORS/INV-512 NET OF TDS",
            payment_method="NEFT",
            debit=Decimal("0.00"),
            credit=Decimal("4410000.00"),
            running_balance=Decimal("10860000.00"),
            currency="INR",
        ),
        CanonicalTransaction(
            txn_id="TXN-103",
            timestamp="2026-07-19T09:50:00Z",
            raw_narration="RTGS/HDFC0000512/COROMANDEL FERTILISERS/UREA STOCK",
            payment_method="RTGS",
            debit=Decimal("6800000.00"),
            credit=Decimal("0.00"),
            running_balance=Decimal("4060000.00"),
            currency="INR",
        ),
        CanonicalTransaction(
            txn_id="TXN-104",
            timestamp="2026-08-12T12:15:00Z",
            raw_narration="RTGS/SBIN0000811/VIDARBHA AGRO/INV-513 NET TDS",
            payment_method="RTGS",
            debit=Decimal("0.00"),
            credit=Decimal("3528000.00"),
            running_balance=Decimal("7588000.00"),
            currency="INR",
        ),
        CanonicalTransaction(
            txn_id="TXN-105",
            timestamp="2026-09-05T15:40:00Z",
            raw_narration="NEFT/HDFC0000512/COROMANDEL FERTILISERS/SETTLEMENT",
            payment_method="NEFT",
            debit=Decimal("4778000.00"),
            credit=Decimal("0.00"),
            running_balance=Decimal("2810000.00"),
            currency="INR",
        ),
    ]

    invoices = [
        CanonicalInvoice(
            invoice_id="INV-510",
            counterparty_raw="Sahyadri Farmers Co-op",
            invoice_date="2026-04-05",
            amount=Decimal("1200000.00"),
            source="GSTR1",
            gst_or_tax_ref="GSTR-1 / 2604-0811",
        ),
        CanonicalInvoice(
            invoice_id="INV-511",
            counterparty_raw="Sahyadri Farmers Co-op",
            invoice_date="2026-06-10",
            amount=Decimal("5000000.00"),
            source="GSTR1",
            gst_or_tax_ref="GSTR-1 / 2606-0912",
        ),
        CanonicalInvoice(
            invoice_id="INV-512",
            counterparty_raw="Narmada Agri Distributors",
            invoice_date="2026-07-04",
            amount=Decimal("4500000.00"),
            source="GSTR1",
            gst_or_tax_ref="GSTR-1 / 2607-0144",
        ),
        CanonicalInvoice(
            invoice_id="INV-513",
            counterparty_raw="Vidarbha Agro",
            invoice_date="2026-08-08",
            amount=Decimal("3600000.00"),
            source="GSTR1",
            gst_or_tax_ref="GSTR-1 / 2608-0301",
        ),
    ]

    return CanonicalLedger(
        company_name="Monsoon Agro Inputs",
        country="India",
        sector="Agricultural Inputs & Seed Distribution",
        dataset_pack="India Pack",
        currency="INR",
        period_label="Apr 2026 – Sep 2026",
        transactions=txns,
        invoices=invoices,
        monthly_debt_service=Decimal("180000.00"),
    )


def build_northstar_saas_ledger() -> CanonicalLedger:
    """
    Case 3: NorthStar SaaS LLC (Global Pack)
    Uncollected QuickBooks invoices, 2 ACH/NSF bounces, and a deliberate $15,500 balance discontinuity.
    """
    txns = [
        CanonicalTransaction(
            txn_id="TXN-301",
            timestamp="2026-08-11T15:10:00Z",
            raw_narration="STRIPE TRANSFER ST-9920144 PAYOUT",
            payment_method="Stripe Settlement",
            debit=Decimal("0.00"),
            credit=Decimal("68500.00"),
            running_balance=Decimal("112400.00"),
            currency="USD",
        ),
        CanonicalTransaction(
            txn_id="TXN-302",
            timestamp="2026-08-19T18:05:00Z",
            raw_narration="ACH DEBIT / AMAZON WEB SERVICES / NSF RETURN FEE",
            payment_method="ACH",
            debit=Decimal("34500.00"),
            credit=Decimal("0.00"),
            running_balance=Decimal("77900.00"),
            currency="USD",
        ),
        CanonicalTransaction(
            txn_id="TXN-302B",
            timestamp="2026-08-24T10:15:00Z",
            raw_narration="ACH DEBIT / DATADOG INC / ACH RETURN NSF FEE",
            payment_method="ACH",
            debit=Decimal("8200.00"),
            credit=Decimal("0.00"),
            running_balance=Decimal("69700.00"),
            currency="USD",
        ),
        CanonicalTransaction(
            txn_id="TXN-303",
            timestamp="2026-09-03T12:00:00Z",
            raw_narration="WIRE / MERIDIAN HEALTH / PARTIAL Q3",
            payment_method="Wire",
            debit=Decimal("0.00"),
            credit=Decimal("45000.00"),
            running_balance=Decimal("130200.00"),
            currency="USD",
        ),
    ]

    invoices = [
        CanonicalInvoice(
            invoice_id="INV-800",
            counterparty_raw="Stripe Settlements",
            invoice_date="2026-08-05",
            amount=Decimal("70545.80"),
            source="STRIPE",
            currency="USD",
            gst_or_tax_ref="ST-2026-800",
        ),
        CanonicalInvoice(
            invoice_id="INV-801",
            counterparty_raw="Meridian Health Group",
            invoice_date="2026-08-25",
            amount=Decimal("120000.00"),
            source="QUICKBOOKS",
            currency="USD",
            gst_or_tax_ref="QB-2026-801",
        ),
        CanonicalInvoice(
            invoice_id="INV-802",
            counterparty_raw="Pacific Logistics Corp",
            invoice_date="2026-08-29",
            amount=Decimal("185000.00"),
            source="QUICKBOOKS",
            currency="USD",
            gst_or_tax_ref="QB-2026-802",
        ),
    ]

    return CanonicalLedger(
        company_name="NorthStar SaaS LLC",
        country="United States",
        sector="B2B Cloud Software",
        dataset_pack="Global Pack",
        currency="USD",
        period_label="Apr 2026 – Sep 2026",
        transactions=txns,
        invoices=invoices,
        monthly_debt_service=Decimal("18000.00"),
    )
