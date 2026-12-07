from __future__ import annotations

import csv
import json
import random
from dataclasses import asdict, dataclass
from pathlib import Path

from backend.schemas.kestrel import CanonicalLedger
from synthetic.generators.bank_statement import build_clean_bank_ledger
from synthetic.generators.gst_records import export_gstr1_json
from synthetic.scenarios.cash_stuffing import inject_cash_stuffing
from synthetic.scenarios.circular_trading import inject_circular_trading
from synthetic.scenarios.emi_bounce import inject_emi_bounce
from synthetic.scenarios.flagship_cases import (
    build_apex_traders_ledger,
    build_monsoon_agro_ledger,
    build_northstar_saas_ledger,
)
from synthetic.scenarios.phantom_revenue import inject_phantom_revenue
from synthetic.scenarios.seasonal_business import generate_seasonal_business_ledger


@dataclass
class LabeledSyntheticCase:
    case_id: str
    ledger: CanonicalLedger
    is_clean: bool
    is_seasonal_control: bool
    planted_circular: bool
    planted_recon_mismatch: bool
    planted_balance_tamper: bool
    planted_bounce: bool


def generate_benchmark_suite(seed: int = 42) -> list[LabeledSyntheticCase]:
    """
    Generate 60 deterministic labeled synthetic company files:
      - 35 clean cases (23 standard + 12 seasonal/TDS-heavy negative controls)
      - 25 planted anomaly cases (circular rings, phantom invoices, bounces, balance tampering)
    """
    rng = random.Random(seed)
    cases: list[LabeledSyntheticCase] = []

    for i in range(1, 24):
        ledger, _ = build_clean_bank_ledger(i, rng, seasonal=False)
        cases.append(
            LabeledSyntheticCase(
                case_id=f"syn-clean-{i:02d}",
                ledger=ledger,
                is_clean=True,
                is_seasonal_control=False,
                planted_circular=False,
                planted_recon_mismatch=False,
                planted_balance_tamper=False,
                planted_bounce=False,
            )
        )

    for i in range(24, 36):
        ledger = generate_seasonal_business_ledger(i, rng)
        cases.append(
            LabeledSyntheticCase(
                case_id=f"syn-seasonal-{i:02d}",
                ledger=ledger,
                is_clean=True,
                is_seasonal_control=True,
                planted_circular=False,
                planted_recon_mismatch=False,
                planted_balance_tamper=False,
                planted_bounce=False,
            )
        )

    for i in range(36, 61):
        ledger, _ = build_clean_bank_ledger(i, rng, seasonal=False)
        mode = (i - 36) % 4
        if mode == 0:
            inject_circular_trading(ledger, i)
            ledger.company_name = f"Synthetic Circular Co {i}"
            cases.append(
                LabeledSyntheticCase(
                    case_id=f"syn-circ-{i:02d}",
                    ledger=ledger,
                    is_clean=False,
                    is_seasonal_control=False,
                    planted_circular=True,
                    planted_recon_mismatch=False,
                    planted_balance_tamper=False,
                    planted_bounce=False,
                )
            )
        elif mode == 1:
            inject_phantom_revenue(ledger, i)
            ledger.company_name = f"Synthetic Phantom Co {i}"
            cases.append(
                LabeledSyntheticCase(
                    case_id=f"syn-phantom-{i:02d}",
                    ledger=ledger,
                    is_clean=False,
                    is_seasonal_control=False,
                    planted_circular=False,
                    planted_recon_mismatch=True,
                    planted_balance_tamper=False,
                    planted_bounce=False,
                )
            )
        elif mode == 2:
            inject_cash_stuffing(ledger, i)
            ledger.company_name = f"Synthetic Tamper Co {i}"
            cases.append(
                LabeledSyntheticCase(
                    case_id=f"syn-tamper-{i:02d}",
                    ledger=ledger,
                    is_clean=False,
                    is_seasonal_control=False,
                    planted_circular=False,
                    planted_recon_mismatch=False,
                    planted_balance_tamper=True,
                    planted_bounce=False,
                )
            )
        else:
            inject_emi_bounce(ledger, i)
            ledger.company_name = f"Synthetic Bounce Co {i}"
            cases.append(
                LabeledSyntheticCase(
                    case_id=f"syn-bounce-{i:02d}",
                    ledger=ledger,
                    is_clean=False,
                    is_seasonal_control=False,
                    planted_circular=False,
                    planted_recon_mismatch=False,
                    planted_balance_tamper=False,
                    planted_bounce=True,
                )
            )

    return cases


def export_flagship_artifacts() -> None:
    """Export flagship CSV, JSON, and ground-truth manifests under synthetic/exports and synthetic/ground_truth."""
    root = Path(__file__).resolve().parents[1]
    csv_dir = root / "exports" / "csv"
    json_dir = root / "exports" / "json"
    pdf_dir = root / "exports" / "pdf"
    gt_dir = root / "ground_truth"
    for d in (csv_dir, json_dir, pdf_dir, gt_dir):
        d.mkdir(parents=True, exist_ok=True)

    flagships = [
        ("apex-traders", build_apex_traders_ledger(), {"circular": True, "bounce": True}),
        ("monsoon-agro-inputs", build_monsoon_agro_ledger(), {"clean": True, "seasonal": True}),
        ("northstar-saas-llc", build_northstar_saas_ledger(), {"balance_tamper": True, "bounce": True}),
    ]

    for slug, ledger, labels in flagships:
        with (csv_dir / f"{slug}-bank.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["txn_id", "timestamp", "raw_narration", "payment_method", "debit", "credit", "running_balance", "currency"])
            for t in ledger.transactions:
                writer.writerow([t.txn_id, t.timestamp, t.raw_narration, t.payment_method, t.debit, t.credit, t.running_balance, t.currency])

        (json_dir / f"{slug}-invoices.json").write_text(
            export_gstr1_json(ledger.invoices), encoding="utf-8"
        )
        (gt_dir / f"{slug}-labels.json").write_text(
            json.dumps({"case_id": slug, "company": ledger.company_name, "labels": labels}, indent=2),
            encoding="utf-8",
        )

    # Also export 60-case ground truth manifest
    suite = generate_benchmark_suite(seed=42)
    gt_manifest = [
        {
            "case_id": c.case_id,
            "company": c.ledger.company_name,
            "is_clean": c.is_clean,
            "is_seasonal_control": c.is_seasonal_control,
            "planted_circular": c.planted_circular,
            "planted_recon_mismatch": c.planted_recon_mismatch,
            "planted_balance_tamper": c.planted_balance_tamper,
            "planted_bounce": c.planted_bounce,
        }
        for c in suite
    ]
    (gt_dir / "benchmark-60-labels.json").write_text(
        json.dumps(gt_manifest, indent=2), encoding="utf-8"
    )
    # Keep asdict referenced cleanly
    _ = asdict
