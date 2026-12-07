from __future__ import annotations

from backend.db.models import (
    BehavioralSignalORM,
    CreditMemoORM,
    EvalRunORM,
    EvidenceORM,
    InvestigationORM,
    InvoiceReconciliationORM,
    TransactionORM,
)
from backend.engine.pipeline import run_forensic_pipeline
from backend.schemas.kestrel import InvestigationCaseSchema
from evals.run_benchmark import run_benchmark
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from synthetic.scenarios.flagship_cases import (
    build_apex_traders_ledger,
    build_monsoon_agro_ledger,
    build_northstar_saas_ledger,
)


async def persist_investigation_case(
    session: AsyncSession, case: InvestigationCaseSchema
) -> None:
    """Persist a complete InvestigationCaseSchema into SQLAlchemy ORM tables."""
    existing = await session.get(InvestigationORM, case.id)
    if existing:
        await session.delete(existing)
        await session.flush()

    inv_orm = InvestigationORM(
        id=case.id,
        company_name=case.company_name,
        country=case.country,
        sector=case.sector,
        dataset_pack=case.dataset_pack,
        currency=case.currency,
        period_label=case.period_label,
        status=case.status,
        last_analyzed=case.last_analyzed,
        summary_tag=case.summary_tag,
        is_negative_control=case.is_negative_control,
        metrics_json=case.metrics.model_dump(by_alias=True),
        monthly_cashflows_json=[m.model_dump(by_alias=True) for m in case.monthly_cashflows],
        network_nodes_json=[n.model_dump(by_alias=True) for n in case.network_nodes],
        network_edges_json=[e.model_dump(by_alias=True) for e in case.network_edges],
    )
    session.add(inv_orm)

    for t in case.transactions:
        session.add(
            TransactionORM(
                id=t.id,
                investigation_id=case.id,
                timestamp=t.timestamp,
                counterparty=t.counterparty,
                narration=t.narration,
                payment_method=t.payment_method,
                debit=t.debit,
                credit=t.credit,
                running_balance=t.running_balance,
                currency=t.currency,
                resolution_status=t.resolution_status,
                resolved_entity=t.resolved_entity,
                resolution_method=t.resolution_method,
                resolution_confidence=t.resolution_confidence,
                evidence_ids_json=t.evidence_ids,
                related_transaction_ids_json=t.related_transaction_ids,
                is_circular=t.is_circular,
                is_internal_transfer=t.is_internal_transfer,
            )
        )

    for r in case.reconciliation:
        session.add(
            InvoiceReconciliationORM(
                id=r.id,
                investigation_id=case.id,
                counterparty=r.counterparty,
                invoice_date=r.invoice_date,
                invoice_amount=r.invoice_amount,
                bank_matched_amount=r.bank_matched_amount,
                difference=r.difference,
                currency=r.currency,
                status=r.status,
                linked_transaction_ids_json=r.linked_transaction_ids,
                notes=r.notes,
                gst_or_tax_ref=r.gst_or_tax_ref,
                adjustment_reason=r.adjustment_reason,
            )
        )

    for s in case.behavioral_signals:
        session.add(
            BehavioralSignalORM(
                id=s.id,
                investigation_id=case.id,
                name=s.name,
                category=s.category,
                severity=s.severity,
                calculated_value=s.calculated_value,
                methodology=s.methodology,
                affected_transaction_ids_json=s.affected_transaction_ids,
                evidence_ids_json=s.evidence_ids,
                review_status=s.review_status,
                explanation=s.explanation,
            )
        )

    for e in case.evidence:
        session.add(
            EvidenceORM(
                id=e.id,
                investigation_id=case.id,
                company_name=e.company_name,
                type=e.type,
                severity=e.severity,
                related_transaction_ids_json=e.related_transaction_ids,
                related_invoice_ids_json=e.related_invoice_ids,
                calculated_amount=e.calculated_amount,
                currency=e.currency,
                methodology=e.methodology,
                parameters_json=e.parameters,
                detected_at=e.detected_at,
                review_status=e.review_status,
                summary=e.summary,
                analyst_note=e.analyst_note,
                reviewed_by=e.reviewed_by,
                reviewed_at=e.reviewed_at,
            )
        )

    memo = case.credit_memo
    session.add(
        CreditMemoORM(
            investigation_id=case.id,
            prepared_at=memo.prepared_at,
            analyst_name=memo.analyst_name,
            recommendation=memo.recommendation,
            verification_json=memo.verification.model_dump(by_alias=True),
            sections_json=[sec.model_dump(by_alias=True) for sec in memo.sections],
            analyst_notes=memo.analyst_notes,
        )
    )

    await session.commit()


async def seed_flagship_cases(session: AsyncSession) -> None:
    """Seed the 3 flagship demo investigations and initial benchmark if DB is empty."""
    existing = (await session.execute(select(InvestigationORM.id))).scalars().all()
    if not existing:
        specs = [
            ("apex-traders", build_apex_traders_ledger(), False),
            ("monsoon-agro-inputs", build_monsoon_agro_ledger(), True),
            ("northstar-saas-llc", build_northstar_saas_ledger(), False),
        ]
        for inv_id, ledger, is_neg in specs:
            case, _ = await run_forensic_pipeline(
                ledger=ledger,
                investigation_id=inv_id,
                is_negative_control=is_neg,
            )
            await persist_investigation_case(session, case)

    eval_existing = (await session.execute(select(EvalRunORM.id))).scalars().first()
    if eval_existing is None:
        report = await run_benchmark()
        session.add(
            EvalRunORM(
                run_id=report.run_id,
                generated_at=report.generated_at,
                report_json=report.model_dump(by_alias=True),
            )
        )
        await session.commit()
