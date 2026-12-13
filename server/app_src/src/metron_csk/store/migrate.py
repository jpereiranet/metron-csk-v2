"""Idempotent numbered SQL migration runner for PostgreSQL 17 (milestone M2)."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import psycopg

DEFAULT_MIGRATIONS_DIR = Path(__file__).resolve().parents[3] / "db" / "migrations"


class MigrationChecksumError(RuntimeError):
    """Raised when an already-applied migration file was modified on disk."""


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def discover_migrations(migrations_dir: Path | None = None) -> list[Path]:
    """Return sorted numbered *.sql migration files."""
    directory = migrations_dir or DEFAULT_MIGRATIONS_DIR
    return sorted(p for p in directory.iterdir() if p.is_file() and p.suffix == ".sql")


def apply_migrations(
    conn: psycopg.Connection[Any],
    migrations_dir: Path | None = None,
) -> list[str]:
    """Apply pending SQL migrations idempotently and return applied filenames."""
    files = discover_migrations(migrations_dir)
    applied_now: list[str] = []

    with conn.transaction():
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS public.csk_schema_migrations (
                  filename   text PRIMARY KEY,
                  sha256     text NOT NULL,
                  applied_at timestamptz NOT NULL DEFAULT now()
                )
                """
            )
            rows = cur.execute(
                "SELECT filename, sha256 FROM public.csk_schema_migrations"
            ).fetchall()
            recorded: dict[str, str] = {str(row[0]): str(row[1]) for row in rows}

        for sql_path in files:
            checksum = _file_sha256(sql_path)
            if sql_path.name in recorded:
                if recorded[sql_path.name] != checksum:
                    raise MigrationChecksumError(
                        f"Migration '{sql_path.name}' checksum changed after being applied"
                    )
                continue

            sql_text = sql_path.read_text(encoding="utf-8")
            with conn.cursor() as cur:
                cur.execute(sql_text)
                cur.execute(
                    "INSERT INTO public.csk_schema_migrations (filename, sha256) VALUES (%s, %s)",
                    (sql_path.name, checksum),
                )
            applied_now.append(sql_path.name)

    return applied_now


def reset_database_schemas(conn: psycopg.Connection[Any]) -> None:
    """Drop all Metron CSK schemas and migration tracking (for isolated test databases only)."""
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("DROP SCHEMA IF EXISTS csk_runtime CASCADE")
        cur.execute("DROP SCHEMA IF EXISTS csk_logic CASCADE")
        cur.execute("DROP SCHEMA IF EXISTS csk_core CASCADE")
        cur.execute("DROP SCHEMA IF EXISTS csk_gov CASCADE")
        cur.execute("DROP TABLE IF EXISTS public.csk_schema_migrations")
