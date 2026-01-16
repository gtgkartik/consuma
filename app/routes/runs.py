from __future__ import annotations

import datetime as dt
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import Select, and_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db import get_session
from app.models import Run
from app.schemas import RunOut, RunWithAttemptsOut


router = APIRouter(prefix="/runs", tags=["runs"])


@router.get("", response_model=list[RunOut])
async def list_runs(
    schedule_id: Optional[int] = None,
    status: Optional[str] = None,
    start: Optional[dt.datetime] = None,
    end: Optional[dt.datetime] = None,
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> list[RunOut]:
    stmt: Select[tuple[Run]] = select(Run).order_by(Run.scheduled_for.desc()).limit(limit).offset(offset)
    filters = []
    if schedule_id is not None:
        filters.append(Run.schedule_id == schedule_id)
    if status is not None:
        filters.append(Run.status == status)
    if start is not None:
        if start.tzinfo is None:
            start = start.replace(tzinfo=dt.timezone.utc)
        filters.append(Run.scheduled_for >= start)
    if end is not None:
        if end.tzinfo is None:
            end = end.replace(tzinfo=dt.timezone.utc)
        filters.append(Run.scheduled_for <= end)
    if filters:
        stmt = stmt.where(and_(*filters))

    res = await session.execute(stmt)
    runs = res.scalars().all()
    return [RunOut.model_validate(r) for r in runs]


@router.get("/{run_id}", response_model=RunWithAttemptsOut)
async def get_run(run_id: int, session: AsyncSession = Depends(get_session)) -> RunWithAttemptsOut:
    stmt = select(Run).where(Run.id == run_id).options(selectinload(Run.attempts))
    res = await session.execute(stmt)
    run = res.scalar_one_or_none()
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return RunWithAttemptsOut.model_validate(run)

