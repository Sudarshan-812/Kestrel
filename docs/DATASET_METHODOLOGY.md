# Synthetic Dataset Methodology (`docs/DATASET_METHODOLOGY.md`)

## Overview
All datasets in Kestrel's demonstration and benchmark suite are deterministically generated with fixed seeds (`seed=42`) under `synthetic/`. No real customer PII, bank accounts, or GSTINs are used.

## Generators (`synthetic/generators/`)
- `business.py`: Generates synthetic Indian and Global SME profiles across distribution, agro-inputs, engineering, and SaaS sectors.
- `bank_statement.py` & `upi_transactions.py`: Produces chronologically ordered bank statements with `Decimal`-accurate running balances and realistic `UPI`, `NEFT`, `IMPS`, `RTGS`, and `NACH` narrations.
- `invoices.py` & `gst_records.py`: Generates outward `GSTR-1`, `STRIPE`, and `QUICKBOOKS` invoice ledgers, including statutory TDS (`1%`, `2%`, `10%`) and gateway fee variances.

## Planted Scenarios (`synthetic/scenarios/`)
1. **Circular Trading (`circular_trading.py`)**: 2–4 hop round-tripping within 72 hours (`0.85x–1.02x` amount preservation).
2. **Cash Stuffing & Balance Tampering (`cash_stuffing.py`)**: Pre-application inflow spikes and deliberate running-balance arithmetic breaks.
3. **Seasonal Negative Control (`seasonal_business.py`)**: Legitimate June–August Kharif peaks with 100% invoice backing and TDS deductions.
4. **EMI / NACH Bounce (`emi_bounce.py`)**: `NACH RTN` / `NSF FEE` obligation return markers.
5. **Phantom Revenue (`phantom_revenue.py`)**: Uncollected outward invoices with no corresponding bank settlement.

## Ground Truth & Exports
- `synthetic/ground_truth/` stores JSON label manifests for all 3 flagship cases and the 60-case benchmark suite.
- `synthetic/exports/` stores CSV and JSON extracts ready for upload testing.
