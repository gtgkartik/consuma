from __future__ import annotations

import datetime as dt
import math


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def align_next_run(anchor_at: dt.datetime, interval_seconds: int, after: dt.datetime) -> dt.datetime:
    """
    Returns the smallest time T such that:
      - T >= after
      - T is aligned to the schedule's anchor: T = anchor_at + k*interval

    This prevents drift across long executions or downtime.
    """
    if interval_seconds <= 0:
        raise ValueError("interval_seconds must be > 0")
    if after <= anchor_at:
        return anchor_at

    delta = (after - anchor_at).total_seconds()
    k = math.ceil(delta / interval_seconds)
    return anchor_at + dt.timedelta(seconds=k * interval_seconds)

