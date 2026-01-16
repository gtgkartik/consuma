from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import Target
from app.schemas import TargetCreate, TargetOut


router = APIRouter(prefix="/targets", tags=["targets"])


@router.post("", response_model=TargetOut, status_code=status.HTTP_201_CREATED)
async def create_target(payload: TargetCreate, session: AsyncSession = Depends(get_session)) -> TargetOut:
    target = Target(
        name=payload.name,
        url=str(payload.url),
        method=payload.method.upper(),
        headers=payload.headers,
        body_template=payload.body_template,
        timeout_seconds=payload.timeout_seconds,
    )
    session.add(target)
    await session.commit()
    await session.refresh(target)
    return TargetOut.model_validate(target)


@router.get("", response_model=list[TargetOut])
async def list_targets(session: AsyncSession = Depends(get_session)) -> list[TargetOut]:
    res = await session.execute(select(Target).order_by(Target.id.asc()))
    targets = res.scalars().all()
    return [TargetOut.model_validate(t) for t in targets]


@router.delete(
    "/{target_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def delete_target(target_id: int, session: AsyncSession = Depends(get_session)) -> Response:
    target = await session.get(Target, target_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Target not found")
    await session.delete(target)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

