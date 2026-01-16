from __future__ import annotations

import datetime as dt
from typing import Any, Optional

from pydantic import BaseModel, Field, HttpUrl


class TargetCreate(BaseModel):
    name: Optional[str] = Field(default=None, max_length=200)
    url: HttpUrl
    method: str = Field(default="GET", max_length=16)
    headers: dict[str, Any] = Field(default_factory=dict)
    body_template: Optional[str] = None
    timeout_seconds: int = Field(default=10, ge=1, le=300)


class TargetOut(BaseModel):
    id: int
    name: Optional[str]
    url: str
    method: str
    headers: dict[str, Any]
    body_template: Optional[str]
    timeout_seconds: int
    created_at: dt.datetime

    class Config:
        from_attributes = True


class ScheduleCreate(BaseModel):
    target_id: int
    interval_seconds: int = Field(ge=1, le=86400)
    window_seconds: Optional[int] = Field(default=None, ge=1, le=86400)
    start_at: Optional[dt.datetime] = None


class ScheduleOut(BaseModel):
    id: int
    target_id: int
    interval_seconds: int
    window_seconds: Optional[int]
    status: str
    anchor_at: dt.datetime
    next_run_at: dt.datetime
    window_started_at: Optional[dt.datetime]
    lease_owner: Optional[str]
    lease_until: Optional[dt.datetime]
    created_at: dt.datetime
    updated_at: dt.datetime

    class Config:
        from_attributes = True


class RunOut(BaseModel):
    id: int
    schedule_id: int
    target_id: int
    scheduled_for: dt.datetime
    status: str
    started_at: Optional[dt.datetime]
    finished_at: Optional[dt.datetime]
    created_at: dt.datetime

    class Config:
        from_attributes = True


class AttemptOut(BaseModel):
    id: int
    run_id: int
    attempt_number: int
    started_at: dt.datetime
    finished_at: Optional[dt.datetime]
    status_code: Optional[int]
    latency_ms: Optional[int]
    response_size_bytes: Optional[int]
    response_json: Optional[Any] = None
    response_text: Optional[str] = None
    error_class: Optional[str]
    error_message: Optional[str]
    created_at: dt.datetime

    class Config:
        from_attributes = True


class RunWithAttemptsOut(RunOut):
    attempts: list[AttemptOut] = Field(default_factory=list)


class MetricsOut(BaseModel):
    runs_last_1h: int
    runs_last_24h: int
    success_last_24h: int
    failure_last_24h: int
    avg_latency_ms_last_24h: Optional[float]
    error_breakdown_last_24h: dict[str, int]

