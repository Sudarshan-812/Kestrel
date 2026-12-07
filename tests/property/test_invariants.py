from __future__ import annotations

import pytest

from backend.engine.pipeline import run_forensic_pipeline
from synthetic.generators.scenarios import generate_benchmark_suite


@pytest.mark.asyncio
async def test_pipeline_financial_invariants_across_synthetic_sample() -> None:
    suite = generate_benchmark_suite(seed=42)[:10]
    for item in suite:
        case, tier_pcts = await run_forensic_pipeline(
            ledger=item.ledger,
            investigation_id=item.case_id,
            is_negative_control=item.is_seasonal_control,
        )
        assert 0.0 <= case.metrics.reconciliation_coverage <= 100.0
        assert case.metrics.verified_bank_inflows >= 0.0
        assert case.metrics.flagged_volume >= 0.0
        assert case.credit_memo.verification.invalid_references == 0
        total_pct = (
            tier_pcts["tier0_regex_pct"]
            + tier_pcts["tier1_fuzzy_pct"]
            + tier_pcts["tier2_llm_pct"]
        )
        assert total_pct <= 100.1
