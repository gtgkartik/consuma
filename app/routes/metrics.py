from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import Attempt, Run
from app.schemas import MetricsOut
from app.utils.time import utcnow


router = APIRouter(prefix="/metrics", tags=["metrics"])


@router.get("", response_model=MetricsOut)
async def get_metrics(session: AsyncSession = Depends(get_session)) -> MetricsOut:
    now = utcnow()
    last_1h = now - dt.timedelta(hours=1)
    last_24h = now - dt.timedelta(hours=24)

    runs_last_1h = await session.scalar(select(func.count()).select_from(Run).where(Run.created_at >= last_1h))
    runs_last_24h = await session.scalar(select(func.count()).select_from(Run).where(Run.created_at >= last_24h))

    success_last_24h = await session.scalar(
        select(func.count()).select_from(Run).where(Run.created_at >= last_24h, Run.status == "success")
    )
    failure_last_24h = await session.scalar(
        select(func.count()).select_from(Run).where(Run.created_at >= last_24h, Run.status == "failure")
    )

    avg_latency_ms_last_24h = await session.scalar(
        select(func.avg(Attempt.latency_ms))
        .select_from(Attempt)
        .join(Run, Attempt.run_id == Run.id)
        .where(Run.created_at >= last_24h, Attempt.latency_ms.is_not(None))
    )

    breakdown_rows = (
        await session.execute(
            select(Attempt.error_class, func.count())
            .select_from(Attempt)
            .join(Run, Attempt.run_id == Run.id)
            .where(Run.created_at >= last_24h, Attempt.error_class.is_not(None))
            .group_by(Attempt.error_class)
        )
    ).all()
    error_breakdown = {row[0]: int(row[1]) for row in breakdown_rows if row[0]}

    return MetricsOut(
        runs_last_1h=int(runs_last_1h or 0),
        runs_last_24h=int(runs_last_24h or 0),
        success_last_24h=int(success_last_24h or 0),
        failure_last_24h=int(failure_last_24h or 0),
        avg_latency_ms_last_24h=float(avg_latency_ms_last_24h) if avg_latency_ms_last_24h is not None else None,
        error_breakdown_last_24h=error_breakdown,
    )

