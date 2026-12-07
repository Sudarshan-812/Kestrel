from __future__ import annotations

from decimal import Decimal

import pytest

from backend.engine.pipeline import run_forensic_pipeline
from backend.memo.citation_verifier import verify_memo_citations
from backend.schemas.kestrel import (
    CanonicalInvoice,
    CanonicalLedger,
    CanonicalTransaction,
    CreditMemoSchema,
    MemoSectionSchema,
    MemoVerificationSummarySchema,
)


@pytest.mark.asyncio
async def test_adversarial_hallucinated_memo_citation_is_rejected() -> None:
    ledger = CanonicalLedger(
        company_name="Adv Test Co",
        country="India",
        sector="Trading",
        dataset_pack="India Pack",
        currency="INR",
        period_label="Aug 2026",
        transactions=[
            CanonicalTransaction(
                txn_id="TXN-A1",
                timestamp="2026-08-10T10:00:00Z",
                raw_narration="NEFT/HDFC1/LEGIT PARTY/INV-1",
                payment_method="NEFT",
                credit=Decimal("100000.00"),
                running_balance=Decimal("100000.00"),
                currency="INR",
            )
        ],
        invoices=[
            CanonicalInvoice(
                invoice_id="INV-1",
                counterparty_raw="Legit Party",
                invoice_date="2026-08-09",
                amount=Decimal("100000.00"),
                source="GSTR1",
            )
        ],
    )
    case, _ = await run_forensic_pipeline(ledger=ledger, investigation_id="adv-test")
    spoofed = CreditMemoSchema(
        investigation_id="adv-test",
        prepared_at="2026-12-07T00:00:00Z",
        analyst_name="Spoof",
        recommendation="Proceed",
        verification=MemoVerificationSummarySchema(
            verified_references=0, invalid_references=0, unsupported_claims=0, pending_human_review=0
        ),
        sections=[
            MemoSectionSchema(
                id="s1",
                title="Adversarial",
                paragraphs=["Fabricated [TXN-9999] and [INV-8888] references."],
            )
        ],
        analyst_notes="",
    )
    ver = verify_memo_citations(
        memo=spoofed,
        transactions=case.transactions,
        invoices=case.reconciliation,
        evidence=case.evidence,
    )
    assert ver.invalid_references == 2
    assert ver.verification_status == "FAILED"
