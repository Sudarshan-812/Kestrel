from __future__ import annotations

import uuid

from backend.adapters.base import parse_decimal
from backend.adapters.global_pack import GlobalPackAdapter
from backend.adapters.india_pack import IndiaPackAdapter
from backend.db.database import get_db
from backend.db.models import (
    BehavioralSignalORM,
    CreditMemoORM,
    EvidenceORM,
    InvestigationORM,
    InvoiceReconciliationORM,
    TransactionORM,
)
from backend.db.seed import persist_investigation_case
from backend.engine.pipeline import run_forensic_pipeline
from backend.memo.generator import generate_credit_memo
from backend.schemas.kestrel import (
    BehavioralSignalSchema,
    CreditMemoSchema,
    EvidenceRecordSchema,
    InvestigationCaseSchema,
    InvestigationMetricsSchema,
    InvestigationSummarySchema,
    InvoiceReconciliationSchema,
    MemoSectionSchema,
    MemoVerificationSummarySchema,
    MonthlyCashflowPointSchema,
    NetworkEdgeSchema,
    NetworkGraphResponse,
    NetworkNodeSchema,
    PaginatedTransactionsResponse,
    TransactionRecordSchema,
)
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/investigations", tags=["investigations"])


def _to_tx_schema(t: TransactionORM) -> TransactionRecordSchema:
    return TransactionRecordSchema(
        id=t.id,
        investigation_id=t.investigation_id,
        timestamp=t.timestamp,
        counterparty=t.counterparty,
        narration=t.narration,
        payment_method=t.payment_method,  # type: ignore[arg-type]
        debit=t.debit,
        credit=t.credit,
        running_balance=t.running_balance,
        currency=t.currency,  # type: ignore[arg-type]
        resolution_status=t.resolution_status,  # type: ignore[arg-type]
        resolved_entity=t.resolved_entity,
        resolution_method=t.resolution_method,  # type: ignore[arg-type]
        resolution_confidence=t.resolution_confidence,
        evidence_ids=t.evidence_ids_json,
        related_transaction_ids=t.related_transaction_ids_json,
        is_circular=t.is_circular,
        is_internal_transfer=t.is_internal_transfer,
    )


def _to_recon_schema(r: InvoiceReconciliationORM) -> InvoiceReconciliationSchema:
    return InvoiceReconciliationSchema(
        id=r.id,
        investigation_id=r.investigation_id,
        counterparty=r.counterparty,
        invoice_date=r.invoice_date,
        invoice_amount=r.invoice_amount,
        bank_matched_amount=r.bank_matched_amount,
        difference=r.difference,
        currency=r.currency,  # type: ignore[arg-type]
        status=r.status,  # type: ignore[arg-type]
        linked_transaction_ids=r.linked_transaction_ids_json,
        notes=r.notes,
        gst_or_tax_ref=r.gst_or_tax_ref,
        adjustment_reason=r.adjustment_reason,
    )


def _to_signal_schema(s: BehavioralSignalORM) -> BehavioralSignalSchema:
    return BehavioralSignalSchema(
        id=s.id,
        investigation_id=s.investigation_id,
        name=s.name,
        category=s.category,  # type: ignore[arg-type]
        severity=s.severity,  # type: ignore[arg-type]
        calculated_value=s.calculated_value,
        methodology=s.methodology,
        affected_transaction_ids=s.affected_transaction_ids_json,
        evidence_ids=s.evidence_ids_json,
        review_status=s.review_status,  # type: ignore[arg-type]
        explanation=s.explanation,
    )


def _to_evidence_schema(e: EvidenceORM) -> EvidenceRecordSchema:
    return EvidenceRecordSchema(
        id=e.id,
        investigation_id=e.investigation_id,
        company_name=e.company_name,
        type=e.type,  # type: ignore[arg-type]
        severity=e.severity,  # type: ignore[arg-type]
        related_transaction_ids=e.related_transaction_ids_json,
        related_invoice_ids=e.related_invoice_ids_json,
        calculated_amount=e.calculated_amount,
        currency=e.currency,  # type: ignore[arg-type]
        methodology=e.methodology,
        parameters=e.parameters_json,
        detected_at=e.detected_at,
        review_status=e.review_status,  # type: ignore[arg-type]
        summary=e.summary,
        analyst_note=e.analyst_note,
        reviewed_by=e.reviewed_by,
        reviewed_at=e.reviewed_at,
    )


def _to_memo_schema(m: CreditMemoORM) -> CreditMemoSchema:
    return CreditMemoSchema(
        investigation_id=m.investigation_id,
        prepared_at=m.prepared_at,
        analyst_name=m.analyst_name,
        recommendation=m.recommendation,
        verification=MemoVerificationSummarySchema.model_validate(m.verification_json),
        sections=[MemoSectionSchema.model_validate(s) for s in m.sections_json],
        analyst_notes=m.analyst_notes,
    )


@router.get("", response_model=list[InvestigationSummarySchema])
async def list_investigations(
    q: str = Query(default=""),
    sector: str = Query(default="All"),
    dataset_pack: str = Query(default="All"),
    status: str = Query(default="All"),
    sort: str = Query(default="desc"),
    db: AsyncSession = Depends(get_db),
) -> list[InvestigationSummarySchema]:
    invs = (await db.execute(select(InvestigationORM))).scalars().all()
    q_low = q.strip().lower()
    filtered = []
    for inv in invs:
        if q_low and (
            q_low not in inv.company_name.lower()
            and q_low not in inv.id.lower()
            and q_low not in inv.sector.lower()
        ):
            continue
        if sector != "All" and inv.sector != sector:
            continue
        if dataset_pack != "All" and inv.dataset_pack != dataset_pack:
            continue
        if status != "All" and inv.status != status:
            continue
        filtered.append(
            InvestigationSummarySchema(
                id=inv.id,
                company_name=inv.company_name,
                country=inv.country,
                sector=inv.sector,
                dataset_pack=inv.dataset_pack,  # type: ignore[arg-type]
                currency=inv.currency,  # type: ignore[arg-type]
                period_label=inv.period_label,
                status=inv.status,  # type: ignore[arg-type]
                last_analyzed=inv.last_analyzed,
                summary_tag=inv.summary_tag,
                is_negative_control=inv.is_negative_control,
                metrics=InvestigationMetricsSchema.model_validate(inv.metrics_json),
            )
        )
    filtered.sort(key=lambda x: x.last_analyzed, reverse=(sort != "asc"))
    return filtered


@router.post("/analyze", response_model=InvestigationSummarySchema, status_code=201)
async def analyze_investigation(
    company_name: str = Form(...),
    sector: str = Form(...),
    country: str = Form(default="India"),
    dataset_pack: str = Form(default="India Pack"),
    monthly_debt_service: str = Form(default="0"),
    bank_file: UploadFile = File(...),
    invoice_file: UploadFile | None = File(default=None),
    db: AsyncSession = Depends(get_db),
) -> InvestigationSummarySchema:
    bank_bytes = await bank_file.read()
    invoice_bytes = await invoice_file.read() if invoice_file else None

    adapter = (
        GlobalPackAdapter() if dataset_pack == "Global Pack" else IndiaPackAdapter()
    )
    ledger = adapter.parse(
        company_name=company_name,
        country=country,
        sector=sector,
        bank_bytes=bank_bytes,
        bank_filename=bank_file.filename or "statement.csv",
        invoice_bytes=invoice_bytes,
        invoice_filename=invoice_file.filename if invoice_file else None,
        monthly_debt_service=parse_decimal(monthly_debt_service),
    )

    if not ledger.transactions:
        raise HTTPException(
            status_code=400,
            detail="No transactions could be parsed from the uploaded bank statement.",
        )

    slug = f"{company_name.lower().replace(' ', '-')[:24]}-{uuid.uuid4().hex[:6]}"
    case, _ = await run_forensic_pipeline(ledger=ledger, investigation_id=slug)
    await persist_investigation_case(db, case)

    return InvestigationSummarySchema(**case.model_dump())


@router.get("/{investigation_id}", response_model=InvestigationCaseSchema)
async def get_investigation(
    investigation_id: str, db: AsyncSession = Depends(get_db)
) -> InvestigationCaseSchema:
    inv = await db.get(InvestigationORM, investigation_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Investigation not found")

    txns = (
        await db.execute(
            select(TransactionORM).where(TransactionORM.investigation_id == investigation_id)
        )
    ).scalars().all()
    recons = (
        await db.execute(
            select(InvoiceReconciliationORM).where(
                InvoiceReconciliationORM.investigation_id == investigation_id
            )
        )
    ).scalars().all()
    sigs = (
        await db.execute(
            select(BehavioralSignalORM).where(
                BehavioralSignalORM.investigation_id == investigation_id
            )
        )
    ).scalars().all()
    evds = (
        await db.execute(
            select(EvidenceORM).where(EvidenceORM.investigation_id == investigation_id)
        )
    ).scalars().all()
    memo = (
        await db.execute(
            select(CreditMemoORM).where(CreditMemoORM.investigation_id == investigation_id)
        )
    ).scalars().first()
    if not memo:
        raise HTTPException(status_code=404, detail="Credit memo not found")

    return InvestigationCaseSchema(
        id=inv.id,
        company_name=inv.company_name,
        country=inv.country,
        sector=inv.sector,
        dataset_pack=inv.dataset_pack,  # type: ignore[arg-type]
        currency=inv.currency,  # type: ignore[arg-type]
        period_label=inv.period_label,
        status=inv.status,  # type: ignore[arg-type]
        last_analyzed=inv.last_analyzed,
        summary_tag=inv.summary_tag,
        is_negative_control=inv.is_negative_control,
        metrics=InvestigationMetricsSchema.model_validate(inv.metrics_json),
        monthly_cashflows=[
            MonthlyCashflowPointSchema.model_validate(m) for m in inv.monthly_cashflows_json
        ],
        transactions=[_to_tx_schema(t) for t in txns],
        network_nodes=[NetworkNodeSchema.model_validate(n) for n in inv.network_nodes_json],
        network_edges=[NetworkEdgeSchema.model_validate(e) for e in inv.network_edges_json],
        reconciliation=[_to_recon_schema(r) for r in recons],
        behavioral_signals=[_to_signal_schema(s) for s in sigs],
        evidence=[_to_evidence_schema(e) for e in evds],
        credit_memo=_to_memo_schema(memo),
    )


@router.get("/{investigation_id}/transactions", response_model=PaginatedTransactionsResponse)
async def get_transactions(
    investigation_id: str,
    q: str = Query(default=""),
    payment_method: str = Query(default="All"),
    date_from: str = Query(default=""),
    date_to: str = Query(default=""),
    sort_amount: str = Query(default="none"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> PaginatedTransactionsResponse:
    txns = (
        await db.execute(
            select(TransactionORM).where(TransactionORM.investigation_id == investigation_id)
        )
    ).scalars().all()

    q_low = q.strip().lower()
    filtered = []
    for t in txns:
        if q_low and (
            q_low not in t.id.lower()
            and q_low not in t.counterparty.lower()
            and q_low not in t.narration.lower()
        ):
            continue
        if payment_method != "All" and t.payment_method != payment_method:
            continue
        d = t.timestamp[:10]
        if date_from and d < date_from:
            continue
        if date_to and d > date_to:
            continue
        filtered.append(_to_tx_schema(t))

    if sort_amount in {"asc", "desc"}:
        filtered.sort(
            key=lambda x: max(x.debit, x.credit),
            reverse=(sort_amount == "desc"),
        )

    total = len(filtered)
    total_pages = max(1, (total + page_size - 1) // page_size)
    start = (page - 1) * page_size
    items = filtered[start : start + page_size]

    return PaginatedTransactionsResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/{investigation_id}/network", response_model=NetworkGraphResponse)
async def get_network(
    investigation_id: str, db: AsyncSession = Depends(get_db)
) -> NetworkGraphResponse:
    inv = await db.get(InvestigationORM, investigation_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Investigation not found")
    return NetworkGraphResponse(
        investigation_id=inv.id,
        nodes=[NetworkNodeSchema.model_validate(n) for n in inv.network_nodes_json],
        edges=[NetworkEdgeSchema.model_validate(e) for e in inv.network_edges_json],
    )


@router.get("/{investigation_id}/reconciliation", response_model=list[InvoiceReconciliationSchema])
async def get_reconciliation(
    investigation_id: str, db: AsyncSession = Depends(get_db)
) -> list[InvoiceReconciliationSchema]:
    rows = (
        await db.execute(
            select(InvoiceReconciliationORM).where(
                InvoiceReconciliationORM.investigation_id == investigation_id
            )
        )
    ).scalars().all()
    return [_to_recon_schema(r) for r in rows]


@router.get("/{investigation_id}/signals", response_model=list[BehavioralSignalSchema])
async def get_signals(
    investigation_id: str, db: AsyncSession = Depends(get_db)
) -> list[BehavioralSignalSchema]:
    rows = (
        await db.execute(
            select(BehavioralSignalORM).where(
                BehavioralSignalORM.investigation_id == investigation_id
            )
        )
    ).scalars().all()
    return [_to_signal_schema(s) for s in rows]


@router.get("/{investigation_id}/evidence", response_model=list[EvidenceRecordSchema])
async def get_investigation_evidence(
    investigation_id: str, db: AsyncSession = Depends(get_db)
) -> list[EvidenceRecordSchema]:
    rows = (
        await db.execute(
            select(EvidenceORM).where(EvidenceORM.investigation_id == investigation_id)
        )
    ).scalars().all()
    return [_to_evidence_schema(e) for e in rows]


@router.get("/{investigation_id}/memo", response_model=CreditMemoSchema)
async def get_memo(
    investigation_id: str, db: AsyncSession = Depends(get_db)
) -> CreditMemoSchema:
    memo = (
        await db.execute(
            select(CreditMemoORM).where(CreditMemoORM.investigation_id == investigation_id)
        )
    ).scalars().first()
    if not memo:
        raise HTTPException(status_code=404, detail="Credit memo not found")
    return _to_memo_schema(memo)


@router.post("/{investigation_id}/memo/regenerate", response_model=CreditMemoSchema)
async def regenerate_memo(
    investigation_id: str, db: AsyncSession = Depends(get_db)
) -> CreditMemoSchema:
    case = await get_investigation(investigation_id, db)
    new_memo = await generate_credit_memo(
        investigation_id=case.id,
        company_name=case.company_name,
        period_label=case.period_label,
        currency=case.currency,
        metrics=case.metrics,
        transactions=case.transactions,
        reconciliation=case.reconciliation,
        signals=case.behavioral_signals,
        evidence=case.evidence,
        is_negative_control=case.is_negative_control,
    )
    memo_orm = (
        await db.execute(
            select(CreditMemoORM).where(CreditMemoORM.investigation_id == investigation_id)
        )
    ).scalars().first()
    if memo_orm:
        memo_orm.prepared_at = new_memo.prepared_at
        memo_orm.analyst_name = new_memo.analyst_name
        memo_orm.recommendation = new_memo.recommendation
        memo_orm.verification_json = new_memo.verification.model_dump(by_alias=True)
        memo_orm.sections_json = [s.model_dump(by_alias=True) for s in new_memo.sections]
        memo_orm.analyst_notes = new_memo.analyst_notes
        await db.commit()
    return new_memo
