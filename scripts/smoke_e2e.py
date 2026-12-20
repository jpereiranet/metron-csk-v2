"""End-to-end smoke test of the development loop, using the real camera-calibrations code.

1. camera-calibrations' trace recorder writes a trace of a calibration run.
2. The trace is mined into a candidate method, which must pass the agent-executable gate.
3. The HTTP API is started on localhost against the staging channel in PostgreSQL.
4. camera-calibrations' own knowledge client and federated ``csk_*`` MCP tools log in and acquire
   knowledge: procedures, literature passages, a playbook section and a plan.

No credentials are needed: a throwaway local account is created in memory for the run.
Usage: ``python scripts/smoke_e2e.py --app-python F:\\anaconda3\\envs\\camcal\\python.exe``
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import psycopg
import uvicorn
from dotenv import load_dotenv

from metron_csk.api.auth import AuthManager
from metron_csk.api.http_app import create_http_app
from metron_csk.capabilities.manifest import ingest_manifest
from metron_csk.capabilities.vocab_loader import load_vocabulary_yaml
from metron_csk.engine import MetronEngine, PostgresBackend
from metron_csk.mining import mine_candidate_method

ROOT = Path(__file__).resolve().parents[1]
CLIENT_ID = "camera_calibration-mcp"

_RECORD = r"""
import sys
from metron_trace import TraceRecorder
rec = TraceRecorder(application_id="camera_calibration", application_version="smoke")
rec.start_session(output_directory=sys.argv[1], objective="metron-csk smoke test")
for op, module in [
    ("raw.load", "raw_target"), ("target.detect", "raw_target"), ("target.confirm", "raw_target"),
    ("cgats.load", "cgats_sample"), ("cfa.sample", "cgats_sample"), ("uniformity.diagnose", "uniformity"),
    ("dataset.prepare", "radio_color"), ("model.fit", "models"), ("validation.compare", "analysis"),
    ("profile.export", "profiles"),
]:
    with rec.operation(operation_id="camera_calibration." + op, module_id=module):
        pass
rec.stop_session()
"""

_AGENT = r"""
import json, os, sys, tempfile
from pathlib import Path
from camera_calibration.auth.knowledge_client import RemoteKnowledgeMcpClient
from camera_calibration.auth.manager import KnowledgeAuthManager
from camera_calibration.mcp.csk_tools import register_csk_tools

url = sys.argv[1]
store = Path(tempfile.mkdtemp()) / "auth.json"
auth = KnowledgeAuthManager(server_url=url, store_path=store, auto_load=False)
auth.login("smoke", os.environ["SMOKE_PASSWORD"], persist_token=False)

class Registry:
    tools = {}
    def register_tool(self, *, name, handler, **_):
        self.tools[name] = handler

reg = Registry()
client = RemoteKnowledgeMcpClient(auth)
register_csk_tools(reg, client, app_id="camera_calibration", identity_provider=lambda: ("smoke", ""))
call = lambda name, **kw: reg.tools[name](kw)
out = {"tools": len(reg.tools)}
out["session"] = bool(call("csk_open_session").get("session_id"))
found = call("csk_lookup", query="veiling glare dynamic range", limit=5)
out["literature"] = [p["document_id"] for p in found.get("passages", [])]
docs = [d for d in out["literature"] if d.startswith("DOC-SRC-")]
if docs:
    out["document_sections"] = len(call("csk_get", entity_id=docs[0])["document"]["sections"])
pb = call("csk_lookup", query="uniformidad iluminacion carta", kind="passage", limit=5)
out["playbooks"] = [p["document_id"] for p in pb.get("passages", []) if "playbooks" in p["document_id"]]
out["mined_method"] = call("csk_get", entity_id=os.environ["SMOKE_METHOD_ID"])["entity"]["label"]
plan = call("csk_plan", target_id=os.environ["SMOKE_METHOD_ID"])
out["plan_keys"] = sorted(plan)[:12]
call("csk_close_session")
print(json.dumps(out))
"""


def check(ok: bool, label: str, detail: object = "") -> bool:
    print(f"  [{'ok' if ok else 'FAIL'}] {label}" + (f"  ({detail})" if detail != "" else ""), flush=True)
    return ok


def _latest_mined_method() -> str:
    mined = Path(__file__).resolve().parents[1] / "staging" / "mining"
    return max(f.stem for f in mined.glob("MTH-*.json"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--app-python", required=True, help="Python interpreter of camera-calibrations")
    ap.add_argument("--app-root", type=Path, default=ROOT.parent / "camera-calibrations")
    args = ap.parse_args()
    load_dotenv(ROOT / ".env")
    dsn = os.environ["DATABASE_URL"]
    app_env = {**os.environ, "PYTHONPATH": str(args.app_root / "src"), "PYTHONIOENCODING": "utf-8"}
    for key in ("DATABASE_URL", "OPENROUTER_API_KEY"):  # the app side has no business with these
        app_env.pop(key, None)
    ok = True

    print("1. trace recorded by camera-calibrations")
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([args.app_python, "-c", _RECORD, tmp], env=app_env, check=True, cwd=tmp)
        traces = list(Path(tmp).rglob("events.jsonl"))
        ok &= check(len(traces) == 1, "events.jsonl written")

        print("2. process mining")
        vocab, _ = load_vocabulary_yaml(ROOT / "knowledge/vocabularies/camera_calibration.state_vars.yaml")
        manifest = json.loads(
            (ROOT / "knowledge/contracts/camera_calibration.manifest.json").read_text("utf-8")
        )
        caps = {
            e["body"]["tool_name"]: e["entity_id"]
            for e in ingest_manifest(manifest, vocab)
            if e["kind"] == "capability"
        }
        method, verdict = mine_candidate_method(traces[0], cap_by_tool=caps, vocab=vocab)
        steps = [s["step_id"].split("_", 2)[2] for s in method["body"]["steps"]]
        ok &= check(len(steps) >= 8, f"{len(steps)} steps mined", " -> ".join(steps))
        ok &= check(verdict.passed, "agent-executable gate", "; ".join(verdict.reasons))

    print("3. API on localhost against the staging channel")
    with psycopg.connect(dsn) as conn:
        row = conn.execute("SELECT user_id::text FROM csk_gov.users WHERE active LIMIT 1").fetchone()
        modules = tuple(
            r[0]
            for r in conn.execute(
                "SELECT product_module FROM csk_gov.entitlements WHERE client_id = %s", (CLIENT_ID,)
            ).fetchall()
        )
    assert row is not None, "csk_gov.users is empty"
    password = secrets.token_urlsafe(24)
    auth = AuthManager(channel="staging")
    auth.register_local_account(
        user_subject="smoke",
        password=password,
        role="agent",
        client_id=CLIENT_ID,
        allowed_modules=modules,
        user_id=row[0],
    )
    backend = PostgresBackend(
        dsn, ROOT / "knowledge/vocabularies/camera_calibration.state_vars.yaml", "staging"
    )
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(create_http_app(MetronEngine(backend), auth), port=port, log_level="error")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.1)
    ok &= check(server.started, "server started", backend.release_id)

    print("4. knowledge acquisition through camera-calibrations' MCP tools")
    try:
        res = subprocess.run(
            [args.app_python, "-c", _AGENT, f"http://127.0.0.1:{port}"],
            env={**app_env, "SMOKE_PASSWORD": password, "SMOKE_METHOD_ID": _latest_mined_method()},
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=240,
        )
        if res.returncode != 0:
            ok = check(False, "agent run", res.stderr[-1500:])
        else:
            out = json.loads(res.stdout.strip().splitlines()[-1])
            ok &= check(out["tools"] == 16, "16 csk_* tools registered")
            ok &= check(out["session"], "session opened")
            ok &= check(
                bool(out["literature"]), "literature passages found", ", ".join(out["literature"][:3])
            )
            ok &= check(out.get("document_sections", 0) > 0, "document read", out.get("document_sections"))
            ok &= check(bool(out["playbooks"]), "playbook passages found", ", ".join(out["playbooks"][:2]))
            ok &= check(bool(out["mined_method"]), "mined method served", out["mined_method"])
            ok &= check(bool(out["plan_keys"]), "plan built from the mined method")
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        backend.close()

    print("\nSMOKE TEST PASSED" if ok else "\nSMOKE TEST FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
