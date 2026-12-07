from __future__ import annotations

import pytest

from backend.engine.pipeline import run_forensic_pipeline
from backend.memo.citation_verifier import verify_memo_citations
from backend.schemas.kestrel import (
    CreditMemoSchema,
    EvidenceRecordSchema,
    InvoiceReconciliationSchema,
    MemoSectionSchema,
    MemoVerificationSummarySchema,
    TransactionRecordSchema,
)
from synthetic.scenarios.flagship_cases import (
    build_apex_traders_ledger,
    build_monsoon_agro_ledger,
    build_northstar_saas_ledger,
)


def _sample_records():
    txns = [
        TransactionRecordSchema(
            id="TXN-001",
            investigation_id="x",
            timestamp="2026-08-14T10:12:00Z",
            counterparty="Shree Logistics",
            narration="RTGS/SHREE",
            payment_method="RTGS",
            debit=1400000.0,
            credit=0.0,
            running_balance=842500.0,
            currency="INR",
            resolution_status="Needs Review",
            resolved_entity="Shree Logistics",
            resolution_method="Deterministic Rule",
        )
    ]
    invs = [
        InvoiceReconciliationSchema(
            id="INV-204",
            investigation_id="x",
            counterparty="Kaveri Impex",
            invoice_date="2026-08-12",
            invoice_amount=1400000.0,
            bank_matched_amount=1400000.0,
            difference=0.0,
            currency="INR",
            status="Needs Review",
            notes="test",
        )
    ]
    evds = [
        EvidenceRecordSchema(
            id="EVD-101",
            investigation_id="x",
            company_name="Apex",
            type="Circular Flow",
            severity="Critical",
            calculated_amount=4200000.0,
            currency="INR",
            methodology="DFS",
            detected_at="2026-12-06T16:38:00Z",
            review_status="Needs Review",
            summary="Circular flow",
        )
    ]
    return txns, invs, evds


def test_citation_verifier_valid_and_invalid_and_amount_mismatch() -> None:
    txns, invs, evds = _sample_records()

    # Valid citation + matching amount
    valid_memo = CreditMemoSchema(
        investigation_id="x",
        prepared_at="2026-12-06T16:40:00Z",
        analyst_name="Engine",
        recommendation="Hold",
        verification=MemoVerificationSummarySchema(
            verified_references=0, invalid_references=0, unsupported_claims=0, pending_human_review=0
        ),
        sections=[
            MemoSectionSchema(
                id="s1",
                title="Summary",
                paragraphs=[
                    "Sent ₹14,00,000.00 via [TXN-001] matching [INV-204] and flagged in [EVD-101]."
                ],
            )
        ],
        analyst_notes="",
    )
    ver_ok = verify_memo_citations(memo=valid_memo, transactions=txns, invoices=invs, evidence=evds)
    assert ver_ok.verified_references == 3
    assert ver_ok.invalid_references == 0
    assert ver_ok.unsupported_claims == 0
    assert ver_ok.verification_status == "PENDING_HUMAN_REVIEW"

    # Invalid citation ID
    bad_id_memo = valid_memo.model_copy(
        update={
            "sections": [
                MemoSectionSchema(
                    id="s1",
                    title="Summary",
                    paragraphs=["Hallucinated [TXN-999] reference."],
                )
            ]
        }
    )
    ver_bad = verify_memo_citations(memo=bad_id_memo, transactions=txns, invoices=invs, evidence=evds)
    assert ver_bad.invalid_references == 1
    assert ver_bad.verification_status == "FAILED"

    # Amount mismatch near valid citation
    bad_amt_memo = valid_memo.model_copy(
        update={
            "sections": [
                MemoSectionSchema(
                    id="s1",
                    title="Summary",
                    paragraphs=["Sent ₹99,00,000.00 via [TXN-001]."],
                )
            ]
        }
    )
    ver_amt = verify_memo_citations(memo=bad_amt_memo, transactions=txns, invoices=invs, evidence=evds)
    assert ver_amt.unsupported_claims == 1
    assert ver_amt.verification_status == "PARTIAL"


@pytest.mark.asyncio
async def test_flagship_apex_traders_pipeline() -> None:
    case, _ = await run_forensic_pipeline(
        ledger=build_apex_traders_ledger(), investigation_id="apex-traders"
    )
    assert case.company_name == "Apex Traders"
    assert case.metrics.reported_turnover == 18000000.0
    assert case.metrics.flagged_volume == 4200000.0
    assert case.status == "Review Required"
    assert any(e.type == "Circular Flow" for e in case.evidence)
    assert case.credit_memo.verification.invalid_references == 0


@pytest.mark.asyncio
async def test_flagship_monsoon_agro_negative_control() -> None:
    case, _ = await run_forensic_pipeline(
        ledger=build_monsoon_agro_ledger(),
        investigation_id="monsoon-agro-inputs",
        is_negative_control=True,
    )
    assert case.company_name == "Monsoon Agro Inputs"
    assert case.status == "Cleared"
    assert case.metrics.reconciliation_coverage >= 98.0
    assert case.metrics.flagged_volume == 0.0
    assert all(e.review_status == "Cleared" for e in case.evidence)


@pytest.mark.asyncio
async def test_flagship_northstar_saas_pipeline() -> None:
    case, _ = await run_forensic_pipeline(
        ledger=build_northstar_saas_ledger(), investigation_id="northstar-saas-llc"
    )
    assert case.company_name == "NorthStar SaaS LLC"
    assert case.currency == "USD"
    assert case.status == "Escalated"
    ev_types = {e.type for e in case.evidence}
    assert "Balance Discontinuity" in ev_types
    assert "NACH / ACH Bounce" in ev_types
    assert "Reconciliation Mismatch" in ev_types
