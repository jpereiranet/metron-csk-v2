"""CLI to provision users, clients, and module entitlements in csk_gov (PostgreSQL)."""

from __future__ import annotations

import argparse
import getpass
import os
from collections.abc import Sequence

import psycopg
from dotenv import load_dotenv

from metron_csk.api.auth import hash_password


def provision_user_and_client(
    dsn: str,
    *,
    subject: str,
    display_name: str,
    role: str,
    client_id: str,
    client_description: str,
    visibilities: Sequence[str],
    modules: Sequence[str],
    password: str | None = None,
) -> None:
    """Upsert user, client, and product_module entitlements in ``csk_gov``."""
    with psycopg.connect(dsn) as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO csk_gov.users (subject, display_name, role, active)
            VALUES (%s, %s, %s, true)
            ON CONFLICT (subject) DO UPDATE
              SET display_name = EXCLUDED.display_name,
                  role = EXCLUDED.role,
                  active = true
            """,
            (subject, display_name, role),
        )
        if password:
            cur.execute(
                "UPDATE csk_gov.users SET password_hash = %s WHERE subject = %s",
                (hash_password(password), subject),
            )
        cur.execute(
            """
            INSERT INTO csk_gov.clients (client_id, description, allowed_visibility, active)
            VALUES (%s, %s, %s, true)
            ON CONFLICT (client_id) DO UPDATE
              SET description = EXCLUDED.description,
                  allowed_visibility = EXCLUDED.allowed_visibility,
                  active = true
            """,
            (client_id, client_description, list(visibilities)),
        )
        for mod in modules:
            cur.execute(
                """
                INSERT INTO csk_gov.entitlements (client_id, product_module)
                VALUES (%s, %s)
                ON CONFLICT (client_id, product_module) DO NOTHING
                """,
                (client_id, mod),
            )


def main(argv: Sequence[str] | None = None) -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(prog="python -m metron_csk.api.cli_users")
    parser.add_argument("--subject", required=True)
    parser.add_argument("--display-name", required=True)
    parser.add_argument(
        "--role", default="agent", choices=("agent", "curator", "publisher", "admin")
    )
    parser.add_argument("--client-id", required=True)
    parser.add_argument("--client-description", default="Laboratory client")
    parser.add_argument("--visibilities", default="public,licensed")
    parser.add_argument(
        "--modules", default="core_science,pro_calibration,heritage_compliance_kaas,imageqa_pro"
    )
    parser.add_argument(
        "--set-password", action="store_true", help="Prompt for the user's login password"
    )
    args = parser.parse_args(argv)
    password: str | None = None
    if args.set_password:
        password = getpass.getpass("Password: ")
        if len(password) < 10 or password != getpass.getpass("Repeat: "):
            raise SystemExit("Passwords must match and have at least 10 characters")

    dsn = os.environ.get("DATABASE_URL", "").strip()
    if not dsn:
        raise SystemExit("DATABASE_URL is required")
    vis = [v.strip() for v in args.visibilities.split(",") if v.strip()]
    mods = [m.strip() for m in args.modules.split(",") if m.strip()]
    provision_user_and_client(
        dsn,
        subject=args.subject,
        display_name=args.display_name,
        role=args.role,
        client_id=args.client_id,
        client_description=args.client_description,
        visibilities=vis,
        modules=mods,
        password=password,
    )
    print(f"Provisioned user={args.subject!r} client={args.client_id!r} modules={mods}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
