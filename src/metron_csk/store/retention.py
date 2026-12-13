"""Access log monthly partitioning and retention helpers (M8)."""

from __future__ import annotations

from datetime import date
from typing import Any

import psycopg


def partition_name_for_month(target_date: date) -> str:
    """Return canonical ``access_log_YYYY_MM`` partition name for ``target_date``."""
    return f"access_log_{target_date.year:04d}_{target_date.month:02d}"


def ensure_access_log_partition(conn: psycopg.Connection[Any], target_date: date) -> str:
    """Ensure the monthly partition for ``target_date`` exists on ``csk_gov.access_log``."""
    with conn.transaction(), conn.cursor() as cur:
        row = cur.execute(
            "SELECT csk_gov.ensure_access_log_partition(%s::date)",
            (target_date.replace(day=1).isoformat(),),
        ).fetchone()
        assert row is not None
        return str(row[0])


def drop_expired_access_log_partitions(
    conn: psycopg.Connection[Any], retain_months: int = 12
) -> list[str]:
    """Drop ``csk_gov.access_log`` partitions older than ``retain_months``."""
    if retain_months < 1:
        raise ValueError(f"retain_months must be >= 1, got {retain_months}")
    with conn.transaction(), conn.cursor() as cur:
        row = cur.execute(
            "SELECT csk_gov.drop_expired_access_log_partitions(%s)",
            (retain_months,),
        ).fetchone()
        assert row is not None
        return [str(name) for name in (row[0] or [])]
