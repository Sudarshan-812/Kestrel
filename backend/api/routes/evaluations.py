from __future__ import annotations

from backend.db.database import get_db
from backend.db.models import EvalRunORM
from backend.schemas.kestrel import EvaluationReportSchema
from evals.run_benchmark import run_benchmark
from fastapi import APIRouter, Depends
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/evaluations", tags=["evaluations"])


@router.get("", response_model=EvaluationReportSchema)
async def get_latest_evaluation(
    db: AsyncSession = Depends(get_db),
) -> EvaluationReportSchema:
    latest = (
        await db.execute(select(EvalRunORM).order_by(desc(EvalRunORM.id)))
    ).scalars().first()
    if latest:
        return EvaluationReportSchema.model_validate(latest.report_json)

    report = await run_benchmark()
    db.add(
        EvalRunORM(
            run_id=report.run_id,
            generated_at=report.generated_at,
            report_json=report.model_dump(by_alias=True),
        )
    )
    await db.commit()
    return report
