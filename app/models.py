from __future__ import annotations

import datetime as dt
from typing import Any, Optional

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


class Target(Base):
    __tablename__ = "targets"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)

    url: Mapped[str] = mapped_column(Text, nullable=False)
    method: Mapped[str] = mapped_column(String(16), nullable=False, default="GET")
    headers: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    body_template: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    timeout_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=10)

    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    schedules: Mapped[list["Schedule"]] = relationship(
        back_populates="target", cascade="all, delete-orphan", passive_deletes=True
    )


class Schedule(Base):
    __tablename__ = "schedules"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    target_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("targets.id", ondelete="CASCADE"), nullable=False, index=True
    )

    interval_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    window_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # active | paused | completed
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active", index=True)

    # Driftless anchor: next_run_at always advances by exact interval from anchor_at.
    anchor_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    next_run_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)

    # Window scheduling: run for M seconds from window_started_at, then mark completed.
    window_started_at: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Crash-safe leasing (scheduler claims schedules by taking a lease)
    lease_owner: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, index=True)
    lease_until: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True), nullable=True, index=True)

    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    target: Mapped["Target"] = relationship(back_populates="schedules")
    runs: Mapped[list["Run"]] = relationship(
        back_populates="schedule", cascade="all, delete-orphan", passive_deletes=True
    )

    __table_args__ = (
        CheckConstraint("interval_seconds > 0", name="ck_schedules_interval_seconds_positive"),
        CheckConstraint(
            "(window_seconds IS NULL) OR (window_seconds > 0)",
            name="ck_schedules_window_seconds_positive",
        ),
    )


class Run(Base):
    __tablename__ = "runs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    schedule_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("schedules.id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("targets.id", ondelete="CASCADE"), nullable=False, index=True
    )

    scheduled_for: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)

    # pending | running | success | failure
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending", index=True)

    started_at: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    schedule: Mapped["Schedule"] = relationship(back_populates="runs")
    attempts: Mapped[list["Attempt"]] = relationship(
        back_populates="run", cascade="all, delete-orphan", passive_deletes=True, order_by="Attempt.attempt_number"
    )

    __table_args__ = (
        UniqueConstraint("schedule_id", "scheduled_for", name="uq_runs_schedule_id_scheduled_for"),
        Index("ix_runs_schedule_status_scheduled_for", "schedule_id", "status", "scheduled_for"),
    )


class Attempt(Base):
    __tablename__ = "attempts"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("runs.id", ondelete="CASCADE"), nullable=False, index=True
    )

    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    started_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    status_code: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    latency_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    response_size_bytes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    response_json: Mapped[Optional[Any]] = mapped_column(JSONB, nullable=True)
    response_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # timeout | dns | connection | http_4xx | http_5xx | unknown
    error_class: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    run: Mapped["Run"] = relationship(back_populates="attempts")

