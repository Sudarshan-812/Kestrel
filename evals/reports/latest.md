# Kestrel 60-Case Deterministic Benchmark Report

- **Run ID:** `eval-20261207-170359`
- **Generated At:** `2026-12-07T17:03:59Z`
- **Total Cases:** 60 (35 clean incl. 12 seasonal negative controls, 25 planted anomalies)
- **False Positive Rate (Clean Seasonal Controls):** `0.0%` (Target < 5%)
- **Citation Faithfulness Rate:** `100.0%` (Target > 99%)
- **Latency (p50 / p95 / p99):** `2.11 ms` / `3.06 ms` / `3.53 ms`
- **Entity Resolution Tier Mix:** Tier 0 Regex `99.2%` · Tier 1 Fuzzy `0.8%` · Tier 2 LLM `0.0%`
- **Avg LLM Cost / File (Zero-Key Deterministic Mode):** `$0.0000`

## Detector Performance

| Detector | TP | FP | FN | TN | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Circular Flow | 7 | 0 | 0 | 53 | 1.0000 | 1.0000 | 1.0000 |
| Reconciliation Mismatch | 6 | 0 | 0 | 54 | 1.0000 | 1.0000 | 1.0000 |
| Balance Discontinuity | 6 | 0 | 0 | 54 | 1.0000 | 1.0000 | 1.0000 |
| NACH / ACH Bounce | 6 | 0 | 0 | 54 | 1.0000 | 1.0000 | 1.0000 |
