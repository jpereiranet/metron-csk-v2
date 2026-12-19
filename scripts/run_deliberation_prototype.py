"""Local, in-memory Metron server for trying decision points (ADR 0008). Development only.

Serves the ``finding.*`` vocabulary plus every decision point under ``knowledge/deliberation/``.
Nothing is read from or written to PostgreSQL. Knowledge is loaded at start-up: add or edit a
YAML file, restart, and the new decision point is live.

The login password is read from ``METRON_PROTOTYPE_PASSWORD``; if unset, one is generated and
printed to the console.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
from pathlib import Path
from typing import Any

import uvicorn

from metron_csk.api.auth import AuthManager
from metron_csk.api.http_app import create_http_app
from metron_csk.deliberation_knowledge import add_deliberation_knowledge
from metron_csk.engine import InMemoryBundleBackend, MetronEngine
from metron_csk.logic.deliberation import validate_deliberation
from metron_csk.logic.method_compiler import compile_domain
from metron_csk.procedure_knowledge import add_procedure_knowledge

ROOT = Path(__file__).resolve().parents[1]


def build_backend(knowledge_dir: Path) -> InMemoryBundleBackend:
    base = ROOT / "knowledge" / "releases" / "m9_multiapp_bundle.json"
    bundle: dict[str, Any] = json.loads(base.read_text(encoding="utf-8"))
    bundle["release_id"] = "deliberation-prototype"
    summary = add_deliberation_knowledge(bundle, ROOT / "knowledge", points_dir=knowledge_dir)
    goals = add_procedure_knowledge(bundle, ROOT / "knowledge")
    backend = InMemoryBundleBackend(bundle)
    # Fail at start-up, not in the middle of a run.
    for ent in bundle["entities"]:
        if ent["entity_id"] in goals[:1]:
            compile_domain(bundle["entities"], backend.vocabulary, app_id=ent["app_ids"][0], goal=ent["slug"])
            print(f"  goal {ent['slug']}  ({ent['app_ids'][0]})")

    broken = False
    for ent in bundle["entities"]:
        if ent["entity_id"] not in summary.decision_points:
            continue
        spec = ent["body"]["deliberation"]
        issues = validate_deliberation(spec, backend.vocabulary)
        for issue in issues:
            print(f"  INVALID {ent['entity_id']} {issue.path}: {issue.message}")
        broken = broken or bool(issues)
        if not issues:
            print(f"  {ent['entity_id']}  {ent['label']}  (before: {', '.join(spec['before'])})")
    if broken:
        sys.exit("Fix the decision points above and start again.")
    return backend


def build_auth(user: str, password: str) -> AuthManager:
    auth = AuthManager(secret_key=secrets.token_hex(32), token_ttl_seconds=12 * 3600)
    # The desktop app logs in without a client id, so the server assigns this default.
    client_id = os.environ.get("METRON_CSK_DEFAULT_CLIENT_ID", "camera_calibration-mcp")
    auth.register_local_account(user_subject=user, password=password, role="admin", client_id=client_id)
    return auth


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", type=int, default=8899)
    ap.add_argument("--user", default="prototype")
    ap.add_argument("--knowledge", type=Path, default=ROOT / "knowledge/deliberation")
    args = ap.parse_args()

    print("Decision points:")
    backend = build_backend(args.knowledge)
    password = os.environ.get("METRON_PROTOTYPE_PASSWORD") or secrets.token_urlsafe(6)
    auth = build_auth(args.user, password)
    print(f"\nServer   http://127.0.0.1:{args.port}\nUser     {args.user}")
    if "METRON_PROTOTYPE_PASSWORD" not in os.environ:
        print(f"Password {password}")
    sys.stdout.flush()
    app = create_http_app(MetronEngine(backend), auth)
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
