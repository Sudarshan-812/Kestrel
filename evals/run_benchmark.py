from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from backend.engine.pipeline import run_forensic_pipeline
from backend.schemas.kestrel import EvaluationReportSchema
from evals.metrics.scoring import compute_detector_metrics
from synthetic.generators.scenarios import (
    export_flagship_artifacts,
    generate_benchmark_suite,
)


async def run_benchmark() -> EvaluationReportSchema:
    cases = generate_benchmark_suite(seed=42)
    export_flagship_artifacts()

    latencies_ms: list[float] = []
    tier0_list: list[float] = []
    tier1_list: list[float] = []
    tier2_list: list[float] = []

    counts = {
        "Circular Flow": {"tp": 0, "fp": 0, "fn": 0, "tn": 0},
        "Reconciliation Mismatch": {"tp": 0, "fp": 0, "fn": 0, "tn": 0},
        "Balance Discontinuity": {"tp": 0, "fp": 0, "fn": 0, "tn": 0},
        "NACH / ACH Bounce": {"tp": 0, "fp": 0, "fn": 0, "tn": 0},
    }

    clean_seasonal_total = 0
    clean_seasonal_fp = 0
    total_refs = 0
    verified_refs = 0

    for item in cases:
        t0 = time.perf_counter()
        result, tier_pcts = await run_forensic_pipeline(
            ledger=item.ledger,
            investigation_id=item.case_id,
            is_negative_control=item.is_seasonal_control,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        latencies_ms.append(elapsed_ms)
        tier0_list.append(tier_pcts["tier0_regex_pct"])
        tier1_list.append(tier_pcts["tier1_fuzzy_pct"])
        tier2_list.append(tier_pcts["tier2_llm_pct"])

        ev_types = {e.type for e in result.evidence if e.review_status != "Cleared"}

        for label_flag, det_name in (
            (item.planted_circular, "Circular Flow"),
            (item.planted_recon_mismatch, "Reconciliation Mismatch"),
            (item.planted_balance_tamper, "Balance Discontinuity"),
            (item.planted_bounce, "NACH / ACH Bounce"),
        ):
            pred = det_name in ev_types
            if label_flag and pred:
                counts[det_name]["tp"] += 1
            elif not label_flag and pred:
                counts[det_name]["fp"] += 1
            elif label_flag and not pred:
                counts[det_name]["fn"] += 1
            else:
                counts[det_name]["tn"] += 1

        if item.is_seasonal_control:
            clean_seasonal_total += 1
            if result.status != "Cleared":
                clean_seasonal_fp += 1

        ver = result.credit_memo.verification
        verified_refs += ver.verified_references
        total_refs += ver.verified_references + ver.invalid_references

    latencies_ms.sort()
    n = len(latencies_ms)
    p50 = latencies_ms[int(0.50 * (n - 1))]
    p95 = latencies_ms[int(0.95 * (n - 1))]
    p99 = latencies_ms[int(0.99 * (n - 1))]

    detectors = [
        compute_detector_metrics(v["tp"], v["fp"], v["fn"], v["tn"], k)
        for k, v in counts.items()
    ]

    report = EvaluationReportSchema(
        run_id=f"eval-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}",
        generated_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        total_cases=len(cases),
        clean_cases=sum(1 for c in cases if c.is_clean),
        seasonal_negative_controls=clean_seasonal_total,
        planted_anomaly_cases=sum(1 for c in cases if not c.is_clean),
        clean_seasonal_fpr=round(
            (clean_seasonal_fp / clean_seasonal_total * 100.0) if clean_seasonal_total else 0.0,
            2,
        ),
        citation_faithfulness_rate=round(
            (verified_refs / total_refs * 100.0) if total_refs else 100.0,
            2,
        ),
        p50_latency_ms=round(p50, 2),
        p95_latency_ms=round(p95, 2),
        p99_latency_ms=round(p99, 2),
        tier0_regex_pct=round(sum(tier0_list) / n, 1),
        tier1_fuzzy_pct=round(sum(tier1_list) / n, 1),
        tier2_llm_pct=round(sum(tier2_list) / n, 1),
        avg_llm_cost_usd_per_file=0.0,
        detectors=detectors,
    )

    _write_reports(report)
    return report


def _write_reports(report: EvaluationReportSchema) -> None:
    root = Path(__file__).resolve().parents[1]
    docs_dir = root / "docs"
    reports_dir = root / "evals" / "reports"
    datasets_dir = root / "evals" / "datasets"
    for d in (docs_dir, reports_dir, datasets_dir):
        d.mkdir(parents=True, exist_ok=True)

    lines = [
        "# Kestrel 60-Case Deterministic Benchmark Report",
        "",
        f"- **Run ID:** `{report.run_id}`",
        f"- **Generated At:** `{report.generated_at}`",
        f"- **Total Cases:** {report.total_cases} ({report.clean_cases} clean incl. {report.seasonal_negative_controls} seasonal negative controls, {report.planted_anomaly_cases} planted anomalies)",
        f"- **False Positive Rate (Clean Seasonal Controls):** `{report.clean_seasonal_fpr}%` (Target < 5%)",
        f"- **Citation Faithfulness Rate:** `{report.citation_faithfulness_rate}%` (Target > 99%)",
        f"- **Latency (p50 / p95 / p99):** `{report.p50_latency_ms} ms` / `{report.p95_latency_ms} ms` / `{report.p99_latency_ms} ms`",
        f"- **Entity Resolution Tier Mix:** Tier 0 Regex `{report.tier0_regex_pct}%` · Tier 1 Fuzzy `{report.tier1_fuzzy_pct}%` · Tier 2 LLM `{report.tier2_llm_pct}%`",
        f"- **Avg LLM Cost / File (Zero-Key Deterministic Mode):** `${report.avg_llm_cost_usd_per_file:.4f}`",
        "",
        "## Detector Performance",
        "",
        "| Detector | TP | FP | FN | TN | Precision | Recall | F1 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for d in report.detectors:
        lines.append(
            f"| {d.detector} | {d.true_positives} | {d.false_positives} | {d.false_negatives} | {d.true_negatives} | {d.precision:.4f} | {d.recall:.4f} | {d.f1:.4f} |"
        )

    md_text = "\n".join(lines) + "\n"
    json_text = json.dumps(report.model_dump(by_alias=True), indent=2)

    (docs_dir / "BENCHMARK.md").write_text(md_text, encoding="utf-8")
    (reports_dir / "latest.md").write_text(md_text, encoding="utf-8")
    (reports_dir / "latest.json").write_text(json_text, encoding="utf-8")
    (datasets_dir / "manifest.json").write_text(
        json.dumps(
            {
                "seed": 42,
                "total_cases": report.total_cases,
                "clean_cases": report.clean_cases,
                "seasonal_negative_controls": report.seasonal_negative_controls,
                "planted_anomaly_cases": report.planted_anomaly_cases,
            },
            indent=2,
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    res = asyncio.run(run_benchmark())
    print(json.dumps(res.model_dump(by_alias=True), indent=2))
