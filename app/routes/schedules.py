from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import Schedule, Target
from app.schemas import ScheduleCreate, ScheduleOut
from app.utils.time import align_next_run, utcnow


router = APIRouter(prefix="/schedules", tags=["schedules"])


@router.post("", response_model=ScheduleOut, status_code=status.HTTP_201_CREATED)
async def create_schedule(payload: ScheduleCreate, session: AsyncSession = Depends(get_session)) -> ScheduleOut:
    target = await session.get(Target, payload.target_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Target not found")

    start_at = payload.start_at or utcnow()
    if start_at.tzinfo is None:
        # Be strict: store everything as UTC-aware timestamps.
        start_at = start_at.replace(tzinfo=dt.timezone.utc)

    schedule = Schedule(
        target_id=payload.target_id,
        interval_seconds=payload.interval_seconds,
        window_seconds=payload.window_seconds,
        status="active",
        anchor_at=start_at,
        next_run_at=start_at,
        window_started_at=start_at if payload.window_seconds is not None else None,
        lease_owner=None,
        lease_until=None,
    )
    session.add(schedule)
    await session.commit()
    await session.refresh(schedule)
    return ScheduleOut.model_validate(schedule)


@router.get("", response_model=list[ScheduleOut])
async def list_schedules(session: AsyncSession = Depends(get_session)) -> list[ScheduleOut]:
    res = await session.execute(select(Schedule).order_by(Schedule.id.asc()))
    schedules = res.scalars().all()
    return [ScheduleOut.model_validate(s) for s in schedules]


@router.post("/{schedule_id}/pause", response_model=ScheduleOut)
async def pause_schedule(schedule_id: int, session: AsyncSession = Depends(get_session)) -> ScheduleOut:
    schedule = await session.get(Schedule, schedule_id)
    if schedule is None:
        raise HTTPException(status_code=404, detail="Schedule not found")
    if schedule.status != "completed":
        schedule.status = "paused"
        schedule.lease_owner = None
        schedule.lease_until = None
    await session.commit()
    await session.refresh(schedule)
    return ScheduleOut.model_validate(schedule)


@router.post("/{schedule_id}/resume", response_model=ScheduleOut)
async def resume_schedule(schedule_id: int, session: AsyncSession = Depends(get_session)) -> ScheduleOut:
    now = utcnow()

    schedule = await session.get(Schedule, schedule_id)
    if schedule is None:
        raise HTTPException(status_code=404, detail="Schedule not found")
    if schedule.status == "completed":
        raise HTTPException(status_code=409, detail="Schedule is completed and cannot be resumed")

    next_run = align_next_run(schedule.anchor_at, schedule.interval_seconds, now)
    schedule.status = "active"
    schedule.next_run_at = next_run
    schedule.lease_owner = None
    schedule.lease_until = None
    await session.commit()
    await session.refresh(schedule)
    return ScheduleOut.model_validate(schedule)


@router.delete(
    "/{schedule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def delete_schedule(schedule_id: int, session: AsyncSession = Depends(get_session)) -> Response:
    schedule = await session.get(Schedule, schedule_id)
    if schedule is None:
        raise HTTPException(status_code=404, detail="Schedule not found")
    await session.delete(schedule)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

