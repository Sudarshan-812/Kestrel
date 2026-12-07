from __future__ import annotations

from backend.db.database import get_db
from backend.db.models import EvidenceORM, InvestigationORM, InvoiceReconciliationORM
from backend.schemas.kestrel import (
    EvidenceRecordSchema,
    FindingsDistributionPointSchema,
    InvestigationMetricsSchema,
    InvestigationSummarySchema,
    OverviewResponse,
    WorkspaceActivityPointSchema,
    WorkspaceSummarySchema,
)
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/overview", tags=["overview"])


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


@router.get("", response_model=OverviewResponse)
async def get_overview(db: AsyncSession = Depends(get_db)) -> OverviewResponse:
    invs = (await db.execute(select(InvestigationORM))).scalars().all()
    evidences = (await db.execute(select(EvidenceORM))).scalars().all()
    invoices = (await db.execute(select(InvoiceReconciliationORM))).scalars().all()

    summaries = [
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
        for inv in invs
    ]

    tx_processed = sum(s.metrics.transaction_count for s in summaries)
    findings_review = sum(1 for e in evidences if e.review_status != "Cleared")
    recon_exceptions = sum(1 for r in invoices if r.status != "Matched")

    # Findings distribution by category
    cat_counts = {
        "Circular activity": sum(1 for e in evidences if e.type == "Circular Flow"),
        "Reconciliation mismatch": sum(
            1 for e in evidences if e.type == "Reconciliation Mismatch"
        ),
        "Balance discontinuity": sum(
            1 for e in evidences if e.type == "Balance Discontinuity"
        ),
        "Liquidity anomalies": sum(
            1
            for e in evidences
            if e.type in {"Liquidity Anomaly", "NACH / ACH Bounce"}
        ),
    }

    dist = [
        FindingsDistributionPointSchema(
            category="Circular activity", count=cat_counts["Circular activity"], color="#B94A48"
        ),
        FindingsDistributionPointSchema(
            category="Reconciliation mismatch",
            count=cat_counts["Reconciliation mismatch"],
            color="#C58A3A",
        ),
        FindingsDistributionPointSchema(
            category="Balance discontinuity",
            count=cat_counts["Balance discontinuity"],
            color="#123B32",
        ),
        FindingsDistributionPointSchema(
            category="Liquidity anomalies",
            count=cat_counts["Liquidity anomalies"],
            color="#34745D",
        ),
    ]

    activity = [
        WorkspaceActivityPointSchema(date="Nov 02", transactions_analyzed=12, findings_flagged=1),
        WorkspaceActivityPointSchema(date="Nov 09", transactions_analyzed=18, findings_flagged=2),
        WorkspaceActivityPointSchema(date="Nov 16", transactions_analyzed=15, findings_flagged=1),
        WorkspaceActivityPointSchema(date="Nov 23", transactions_analyzed=24, findings_flagged=3),
        WorkspaceActivityPointSchema(date="Nov 30", transactions_analyzed=21, findings_flagged=1),
        WorkspaceActivityPointSchema(
            date="Dec 07",
            transactions_analyzed=max(10, tx_processed),
            findings_flagged=findings_review,
        ),
    ]

    return OverviewResponse(
        summary=WorkspaceSummarySchema(
            companies_analyzed=len(summaries),
            transactions_processed=tx_processed,
            findings_requiring_review=findings_review,
            reconciliation_exceptions=recon_exceptions,
        ),
        activity_series=activity,
        findings_distribution=dist,
        recent_investigations=summaries[:10],
        recent_evidence=[_to_evidence_schema(e) for e in evidences[:6]],
    )
