"""Idempotent PostgreSQL bootstrap CLI: migrations, release publication, and default clients."""

from __future__ import annotations

import argparse
import json
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import psycopg
from dotenv import load_dotenv

from metron_csk.api.cli_users import provision_user_and_client
from metron_csk.store.migrate import DEFAULT_MIGRATIONS_DIR, apply_migrations
from metron_csk.store.publisher import publish_release

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RELEASE_PATH = REPO_ROOT / "knowledge" / "releases" / "m9_multiapp_bundle.json"
DEFAULT_SCHEMAS_DIR = REPO_ROOT / "schemas"

DEFAULT_VISIBILITIES: tuple[str, ...] = ("public", "licensed")
DEFAULT_MODULES: tuple[str, ...] = (
    "core_science",
    "pro_calibration",
    "heritage_compliance_kaas",
    "imageqa_pro",
    "multicapture_pol",
    "profile_forensics_kaas",
)
DEFAULT_CLIENTS: tuple[tuple[str, str, str, str], ...] = (
    ("lab-operator", "Lab Operator", "admin", "camera_calibration-mcp"),
    ("lab-operator", "Lab Operator", "admin", "imageqa_evo-mcp"),
    ("lab-operator", "Lab Operator", "admin", "scientific_raw-mcp"),
)


def bootstrap_database(
    dsn: str,
    *,
    release_path: Path | None = DEFAULT_RELEASE_PATH,
    migrations_dir: Path = DEFAULT_MIGRATIONS_DIR,
    schemas_dir: Path = DEFAULT_SCHEMAS_DIR,
    provision_defaults: bool = True,
) -> dict[str, Any]:
    """Run migrations, publish ``release_path`` if not already present, and provision clients."""
    summary: dict[str, Any] = {
        "migrations_applied": [],
        "release_id": None,
        "release_status": "skipped",
        "provisioned_clients": [],
    }

    with psycopg.connect(dsn) as conn:
        applied = apply_migrations(conn, migrations_dir=migrations_dir)
        summary["migrations_applied"] = applied

        if release_path is not None:
            bundle = json.loads(release_path.read_text(encoding="utf-8"))
            release_id = str(bundle["release_id"])
            channel = str(bundle["channel"])
            summary["release_id"] = release_id

            with conn.cursor() as cur:
                existing = cur.execute(
                    "SELECT 1 FROM csk_core.releases WHERE release_id = %s",
                    (release_id,),
                ).fetchone()

            if existing is not None:
                with conn.transaction(), conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO csk_core.channel_pointers (channel, release_id, updated_at)
                        VALUES (%s, %s, now())
                        ON CONFLICT (channel) DO UPDATE SET
                          release_id = EXCLUDED.release_id,
                          updated_at = now()
                        """,
                        (channel, release_id),
                    )
                summary["release_status"] = "already_published"
            else:
                published_id = publish_release(conn, bundle, schemas_dir=schemas_dir)
                summary["release_id"] = published_id
                summary["release_status"] = "published"

    if provision_defaults:
        for subject, display_name, role, client_id in DEFAULT_CLIENTS:
            provision_user_and_client(
                dsn,
                subject=subject,
                display_name=display_name,
                role=role,
                client_id=client_id,
                client_description=f"Laboratory MCP client ({client_id})",
                visibilities=DEFAULT_VISIBILITIES,
                modules=DEFAULT_MODULES,
            )
            summary["provisioned_clients"].append(client_id)

    return summary


def main(argv: Sequence[str] | None = None) -> int:
    load_dotenv(REPO_ROOT / ".env")
    parser = argparse.ArgumentParser(prog="python scripts/bootstrap_db.py")
    parser.add_argument(
        "--release",
        type=Path,
        default=DEFAULT_RELEASE_PATH,
        help="Path to release JSON bundle (default: knowledge/releases/m9_multiapp_bundle.json)",
    )
    parser.add_argument(
        "--skip-publish",
        action="store_true",
        help="Only run migrations (and client provisioning unless --skip-clients).",
    )
    parser.add_argument(
        "--skip-clients",
        action="store_true",
        help="Skip provisioning default lab-operator user and MCP clients.",
    )
    args = parser.parse_args(argv)

    dsn = os.environ.get("DATABASE_URL", "").strip()
    if not dsn:
        raise SystemExit("DATABASE_URL is required (set in .env or environment).")

    release_path: Path | None = None if args.skip_publish else args.release
    result = bootstrap_database(
        dsn,
        release_path=release_path,
        provision_defaults=not args.skip_clients,
    )
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
