from __future__ import annotations

import asyncio
import datetime as dt
import os
import socket
import uuid
from typing import Any, Optional

import httpx
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import SessionLocal, init_db
from app.models import Attempt, Run, Schedule, Target
from app.utils.http import classify_httpx_error, render_body_template
from app.utils.time import align_next_run, utcnow


def scheduler_identity() -> str:
    # Stable-enough identifier for leases; changes across container restarts (fine).
    host = socket.gethostname()
    pid = os.getpid()
    rand = uuid.uuid4().hex[:10]
    return f"{host}:{pid}:{rand}"


async def claim_due_schedules(session: AsyncSession, *, owner: str, now: dt.datetime) -> list[Schedule]:
    """
    Atomically claim a batch of due schedules using:
      - SELECT ... FOR UPDATE SKIP LOCKED (prevents concurrent schedulers double-claiming)
      - lease_owner/lease_until (restart/crash-safe reclamation)
    """
    # ORM-native row locking. SKIP LOCKED ensures other schedulers can make progress.
    stmt = (
        select(Schedule)
        .where(
            Schedule.status == "active",
            Schedule.next_run_at <= now,
            (Schedule.lease_until.is_(None)) | (Schedule.lease_until <= now),
        )
        .order_by(Schedule.next_run_at.asc())
        .limit(settings.scheduler_batch_size)
        .with_for_update(skip_locked=True)
    )
    res = await session.execute(stmt)
    schedules = list(res.scalars().all())
    if not schedules:
        return []

    lease_until = now + dt.timedelta(seconds=settings.scheduler_lease_seconds)
    # Update the lease while rows are locked.
    for s in schedules:
        s.lease_owner = owner
        s.lease_until = lease_until
    return schedules


async def create_run_idempotent(
    session: AsyncSession,
    *,
    schedule: Schedule,
    now: dt.datetime,
) -> Run:
    """
    Create the Run row once per (schedule_id, scheduled_for).

    Correctness guard:
      - runs has UNIQUE(schedule_id, scheduled_for)
      - we attempt an ORM insert; on IntegrityError we SELECT the existing row
    """
    scheduled_for = schedule.next_run_at

    run = Run(
        schedule_id=schedule.id,
        target_id=schedule.target_id,
        scheduled_for=scheduled_for,
        status="pending",
        started_at=None,
        finished_at=None,
    )
    session.add(run)
    try:
        await session.commit()
        await session.refresh(run)
        return run
    except IntegrityError:
        # Another worker created it concurrently.
        await session.rollback()
        res = await session.execute(
            select(Run).where(Run.schedule_id == schedule.id, Run.scheduled_for == scheduled_for)
        )
        return res.scalar_one()


async def mark_schedule_advanced(session: AsyncSession, schedule: Schedule, *, after: dt.datetime) -> None:
    """
    Advance next_run_at driftlessly and handle window completion.
    Must only touch DB state; scheduler can restart any time.
    """
    # Window completion check
    if schedule.window_seconds is not None and schedule.window_started_at is not None:
        window_end = schedule.window_started_at + dt.timedelta(seconds=schedule.window_seconds)
        if after >= window_end:
            schedule.status = "completed"
            schedule.lease_owner = None
            schedule.lease_until = None
            return

    schedule.next_run_at = align_next_run(schedule.anchor_at, schedule.interval_seconds, after)
    # Keep the lease; it'll be refreshed per-claim cycle. Clearing also ok, but leaving is fine.


async def execute_once(
    session: AsyncSession,
    *,
    client: httpx.AsyncClient,
    schedule: Schedule,
    target: Target,
    run: Run,
) -> None:
    """
    Performs a single HTTP attempt for the run and updates Attempt + Run status.
    """
    now = utcnow()
    run.status = "running"
    run.started_at = now
    await session.commit()

    attempt = Attempt(
        run_id=run.id,
        attempt_number=1,
        started_at=now,
        finished_at=None,
        status_code=None,
        latency_ms=None,
        response_size_bytes=None,
        response_json=None,
        response_text=None,
        error_class=None,
        error_message=None,
    )
    session.add(attempt)
    await session.commit()
    await session.refresh(attempt)

    req_headers = dict(target.headers or {})
    content: Optional[bytes] = None
    if target.body_template:
        body = render_body_template(
            target.body_template,
            {"run_id": run.id, "scheduled_for": run.scheduled_for, "now": utcnow()},
        )
        content = body.encode("utf-8")
        # Basic default if user didn't specify:
        req_headers.setdefault("content-type", "application/json")

    timeout = httpx.Timeout(float(target.timeout_seconds), connect=float(target.timeout_seconds))
    start = utcnow()
    try:
        resp = await client.request(
            target.method.upper(),
            target.url,
            headers=req_headers,
            content=content,
            timeout=timeout,
        )
        end = utcnow()
        latency_ms = int((end - start).total_seconds() * 1000)
        response_bytes = resp.content
        attempt.finished_at = end
        attempt.status_code = int(resp.status_code)
        attempt.latency_ms = latency_ms
        attempt.response_size_bytes = int(len(response_bytes) if response_bytes is not None else 0)
        # Store response body for observability:
        # - Prefer structured JSON (response_json) when possible.
        # - For HTTP error responses (4xx/5xx), also store a bounded text body (response_text)
        #   so debugging doesn't require log scraping.
        try:
            content_type = (resp.headers.get("content-type") or "").lower()
            is_json = ("application/json" in content_type or content_type.endswith("+json"))
            if (
                response_bytes is not None
                and len(response_bytes) <= settings.scheduler_response_json_max_bytes
                and is_json
            ):
                attempt.response_json = resp.json()
        except Exception:
            # If JSON parsing fails, keep response_json as NULL and fall back to text for errors.
            pass

        # Capture error response bodies even when non-JSON (or JSON parsing failed).
        if resp.status_code >= 400 and attempt.response_json is None and response_bytes is not None:
            truncated = response_bytes[: settings.scheduler_response_text_max_bytes]
            attempt.response_text = truncated.decode("utf-8", errors="replace")

        if 200 <= resp.status_code < 400:
            run.status = "success"
        elif 400 <= resp.status_code < 500:
            attempt.error_class = "http_4xx"
            run.status = "failure"
        elif 500 <= resp.status_code < 600:
            attempt.error_class = "http_5xx"
            run.status = "failure"
        else:
            attempt.error_class = "unknown"
            run.status = "failure"
    except Exception as exc:  # noqa: BLE001 (explicit classification)
        end = utcnow()
        latency_ms = int((end - start).total_seconds() * 1000)
        attempt.finished_at = end
        attempt.latency_ms = latency_ms
        attempt.error_class = classify_httpx_error(exc)
        attempt.error_message = str(exc)
        run.status = "failure"
    finally:
        run.finished_at = utcnow()
        await session.commit()


async def process_schedule(
    *,
    schedule_id: int,
    owner: str,
    client: httpx.AsyncClient,
) -> None:
    """
    Process exactly one claimed schedule in an isolated DB session.
    Isolation here keeps the scheduler robust: one bad schedule won't poison a shared session.
    """
    async with SessionLocal() as session:
        # Load + verify we still hold the lease (another scheduler could reclaim if lease expired).
        schedule = await session.get(Schedule, schedule_id)
        if schedule is None:
            return
        now = utcnow()
        if schedule.lease_owner != owner or (schedule.lease_until is not None and schedule.lease_until < now):
            return
        if schedule.status != "active":
            return

        # Window scheduling safety: never execute beyond the window end.
        if schedule.window_seconds is not None and schedule.window_started_at is not None:
            window_end = schedule.window_started_at + dt.timedelta(seconds=schedule.window_seconds)
            if now >= window_end:
                schedule.status = "completed"
                schedule.lease_owner = None
                schedule.lease_until = None
                await session.commit()
                return

        # Load target (required)
        target = await session.get(Target, schedule.target_id)
        if target is None:
            # Dangling ref shouldn't happen; mark schedule completed to stop spam.
            schedule.status = "completed"
            schedule.lease_owner = None
            schedule.lease_until = None
            await session.commit()
            return

        # Create run (idempotent on unique constraint)
        run = await create_run_idempotent(session, schedule=schedule, now=now)

        # Restart safety: if this (schedule_id, scheduled_for) already has an Attempt row,
        # we do NOT fire another outbound HTTP call.
        # This prevents duplicate external side effects after a scheduler crash/restart.
        existing_attempt_id = await session.scalar(select(func.min(Attempt.id)).where(Attempt.run_id == run.id))
        if existing_attempt_id is None:
            await execute_once(session, client=client, schedule=schedule, target=target, run=run)
        else:
            # If we crashed mid-execution, we may have a dangling running/pending run or unfinished attempt.
            # Mark unfinished attempts as unknown failure and close the run.
            dangling_attempts = (
                await session.execute(
                    select(Attempt).where(Attempt.run_id == run.id, Attempt.finished_at.is_(None))
                )
            ).scalars().all()
            if dangling_attempts:
                for a in dangling_attempts:
                    a.finished_at = utcnow()
                    a.error_class = a.error_class or "unknown"
                    a.error_message = a.error_message or "scheduler restarted before attempt finished"
                run.status = "failure"
                run.finished_at = utcnow()
                await session.commit()

        # Advance next_run_at WITHOUT drift, and handle window completion
        await mark_schedule_advanced(session, schedule, after=utcnow())

        # Release lease early so other scheduler instances can pick it up sooner (optional).
        schedule.lease_owner = None
        schedule.lease_until = None
        await session.commit()


async def scheduler_loop() -> None:
    await init_db()

    owner = scheduler_identity()

    limits = httpx.Limits(
        max_keepalive_connections=settings.http_max_keepalive_connections,
        max_connections=settings.http_max_connections,
    )
    # TCP-level safety: httpx.Timeout enforced per request; also cap concurrency at task level.
    async with httpx.AsyncClient(limits=limits, follow_redirects=True) as client:
        sem = asyncio.Semaphore(settings.scheduler_max_concurrency)

        while True:
            now = utcnow()
            async with SessionLocal() as session:
                schedules = await claim_due_schedules(session, owner=owner, now=now)
                # Commit the lease updates so other schedulers see our claims.
                await session.commit()

            if not schedules:
                await asyncio.sleep(settings.scheduler_poll_interval_seconds)
                continue

            async def _bounded(schedule_id: int) -> None:
                async with sem:
                    await process_schedule(schedule_id=schedule_id, owner=owner, client=client)

            tasks = [asyncio.create_task(_bounded(s.id)) for s in schedules]
            await asyncio.gather(*tasks)


def main() -> None:
    asyncio.run(scheduler_loop())


if __name__ == "__main__":
    main()

