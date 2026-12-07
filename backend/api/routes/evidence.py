from __future__ import annotations

from datetime import datetime, timezone

from backend.db.database import get_db
from backend.db.models import AuditLogORM, BehavioralSignalORM, EvidenceORM, InvestigationORM
from backend.schemas.kestrel import EvidenceRecordSchema, EvidenceReviewPatch
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/evidence", tags=["evidence"])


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


@router.get("", response_model=list[EvidenceRecordSchema])
async def list_evidence(
    q: str = Query(default=""),
    review_status: str = Query(default="All"),
    db: AsyncSession = Depends(get_db),
) -> list[EvidenceRecordSchema]:
    rows = (await db.execute(select(EvidenceORM))).scalars().all()
    q_low = q.strip().lower()
    out = []
    for e in rows:
        if q_low and (
            q_low not in e.id.lower()
            and q_low not in e.company_name.lower()
            and q_low not in e.type.lower()
        ):
            continue
        if review_status != "All" and e.review_status != review_status:
            continue
        out.append(_to_evidence_schema(e))
    return out


@router.patch("/{evidence_id}/review", response_model=EvidenceRecordSchema)
async def review_evidence(
    evidence_id: str,
    payload: EvidenceReviewPatch,
    db: AsyncSession = Depends(get_db),
) -> EvidenceRecordSchema:
    ev = (
        await db.execute(select(EvidenceORM).where(EvidenceORM.id == evidence_id))
    ).scalars().first()
    if not ev:
        raise HTTPException(status_code=404, detail="Evidence record not found")

    prev_status = ev.review_status
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    ev.review_status = payload.review_status
    if payload.analyst_note is not None:
        ev.analyst_note = payload.analyst_note
    ev.reviewed_by = payload.reviewed_by
    ev.reviewed_at = now_iso

    # Sync linked behavioral signal review status if present
    sigs = (
        await db.execute(
            select(BehavioralSignalORM).where(
                BehavioralSignalORM.investigation_id == ev.investigation_id
            )
        )
    ).scalars().all()
    for s in sigs:
        if evidence_id in s.evidence_ids_json:
            s.review_status = payload.review_status

    # Immutable AuditLog entry
    db.add(
        AuditLogORM(
            entity_type="Evidence",
            entity_id=ev.id,
            investigation_id=ev.investigation_id,
            action="REVIEW_STATUS_UPDATE",
            previous_value=prev_status,
            new_value=payload.review_status,
            actor=payload.reviewed_by,
            note=payload.analyst_note,
        )
    )

    # Recompute parent investigation status if all evidence items are cleared
    all_ev = (
        await db.execute(
            select(EvidenceORM).where(EvidenceORM.investigation_id == ev.investigation_id)
        )
    ).scalars().all()
    inv = await db.get(InvestigationORM, ev.investigation_id)
    if inv and all(item.review_status == "Cleared" for item in all_ev):
        inv.status = "Cleared"

    await db.commit()
    await db.refresh(ev)
    return _to_evidence_schema(ev)
