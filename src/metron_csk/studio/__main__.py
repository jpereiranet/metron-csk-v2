"""Command line of metron-studio: ``python -m metron_csk.studio <command>``."""

from __future__ import annotations

import argparse
import datetime
import json
import os
import subprocess
import sys
from collections.abc import Sequence
from copy import deepcopy
from pathlib import Path
from typing import Any

import httpx
import psycopg
import yaml
from dotenv import load_dotenv

from metron_csk.capabilities.contract import load_contracts
from metron_csk.capabilities.identity import REGISTRY_NAME, ingest_app_manifest, load_registry
from metron_csk.capabilities.vocab_loader import load_vocabulary_yaml
from metron_csk.deliberation_knowledge import add_deliberation_knowledge
from metron_csk.distill.ingest import ClaimIdRegistry
from metron_csk.distill.publishable import build_bundle
from metron_csk.engine import InMemoryBundleBackend
from metron_csk.logic.vocabulary import StateVocabulary
from metron_csk.mining import (
    build_candidate,
    ingest_trace_events,
    load_decision_point_specs,
    mine_candidate_method,
    operation_coverage,
    operation_map_from_capabilities,
    segment_episodes,
)
from metron_csk.mining.goals import load_goal_aliases, map_episode_goals
from metron_csk.mining.gui_trace import fact_alignment, load_confirmed_aliases
from metron_csk.mining.lineage import chain_runs, find_packages
from metron_csk.procedure_knowledge import add_procedure_knowledge, check_procedures
from metron_csk.rule_gating import apply_rule_gating
from metron_csk.store import apply_migrations, publish_release
from metron_csk.store.validator import validate_release_bundle
from metron_csk.studio import docs as docs_mod
from metron_csk.studio import mining_review

ROOT = Path(__file__).resolve().parents[3]
STAGING = ROOT / "staging"
CORPUS = STAGING / "distill_corpus.yaml"
DISTILL_ROOT = STAGING / "distill_v2"
MINING_DIR = STAGING / "mining"
DOCS_MANIFEST = STAGING / "studio" / "docs_manifest.json"
BASE_BUNDLE = ROOT / "knowledge" / "releases" / "m9_multiapp_bundle.json"
CLAIM_REGISTRY = ROOT / "knowledge" / "registries" / "claim_ids.json"
VOCAB = ROOT / "knowledge" / "vocabularies" / "camera_calibration.state_vars.yaml"
APP_MANIFEST = ROOT / "knowledge" / "contracts" / "camera_calibration.manifest.json"
CAPABILITY_IDS = ROOT / "knowledge" / "contracts" / REGISTRY_NAME
DELIBERATION_DIR = ROOT / "knowledge" / "deliberation"
TRACE_ALIASES = ROOT / "knowledge" / "vocabularies" / "camera_calibration.trace_aliases.yaml"
CANDIDATES_DIR = MINING_DIR / "candidates"


def _config() -> dict[str, Any]:
    return dict(yaml.safe_load((ROOT / "config" / "studio.yaml").read_text(encoding="utf-8")))


def _corpus() -> list[dict[str, Any]]:
    return list(yaml.safe_load(CORPUS.read_text(encoding="utf-8"))["sources"])


def _dsn() -> str:
    dsn = os.environ.get("DATABASE_URL", "").strip()
    if not dsn:
        raise SystemExit("DATABASE_URL is required (.env or environment)")
    return dsn


def cmd_status(_: argparse.Namespace) -> int:
    sources = _corpus()
    have = lambda name: sum((DISTILL_ROOT / s["src_id"] / name).exists() for s in sources)  # noqa: E731
    print(f"corpus        {len(sources)} sources")
    print(f"  extracted   {have('dr.json')}")
    print(f"  audited     {have('audit_items.json')}")
    print(f"  verified    {have('items.json')}")
    changes = docs_mod.scan(ROOT, _config()["watch"], docs_mod.load_manifest(DOCS_MANIFEST))
    pending = [c for c in changes if c.state != "unchanged"]
    print(f"documentation {len(changes)} watched, {len(pending)} with unpublished changes")
    print(f"mined methods {len(list(MINING_DIR.glob('MTH-*.json')))} candidates")
    with psycopg.connect(_dsn(), connect_timeout=10) as conn:
        conn.read_only = True
        for channel, release in conn.execute(
            "SELECT channel, release_id FROM csk_core.channel_pointers ORDER BY channel"
        ).fetchall():
            print(f"channel {channel:<11} -> {release}")
        row = conn.execute(
            "SELECT (SELECT count(*) FROM csk_core.documents), (SELECT count(*) FROM csk_core.chunks), "
            "(SELECT count(*) FROM csk_core.claims)"
        ).fetchone()
        assert row is not None
        print(f"postgres      {row[0]} documents, {row[1]} chunks, {row[2]} claims")
    return 0


def cmd_docs(_: argparse.Namespace) -> int:
    changes = docs_mod.scan(ROOT, _config()["watch"], docs_mod.load_manifest(DOCS_MANIFEST))
    for c in changes:
        if c.state != "unchanged":
            print(f"{c.state:<8} {c.document_id} (revision {c.revision})")
    n = sum(c.state == "unchanged" for c in changes)
    print(f"{len(changes) - n} change(s), {n} unchanged. `publish` sends new and changed documents.")
    return 0


def cmd_biblio(_: argparse.Namespace) -> int:
    cfg = _config()["zotero"]
    known = {str(s.get("zotero_key")) for s in _corpus()}
    found: list[dict[str, Any]] = []
    start = 0
    try:
        while True:
            resp = httpx.get(
                f"{cfg['api_url']}/items/top",
                params={"tag": cfg["tag"], "format": "json", "limit": 100, "start": start},
                headers={"Zotero-API-Version": "3"},
                timeout=15,
            )
            resp.raise_for_status()
            page = resp.json()
            found.extend(page)
            if len(page) < 100:
                break
            start += 100
    except httpx.HTTPError as exc:
        print(f"Cannot read Zotero ({type(exc).__name__}). Open Zotero and enable its local API.")
        return 1
    new = [i for i in found if i["key"] not in known]
    for item in new:
        print(f"{item['key']}  {item['data'].get('date', '')[:4]:<4}  {item['data'].get('title', '')}")
    print(f"{len(found)} item(s) tagged {cfg['tag']}, {len(new)} not in the distillation corpus.")
    missing = [s["src_id"] for s in _corpus() if s.get("status") != "ready"]
    print(f"{len(missing)} corpus source(s) are blocked (missing PDF or oversize).")
    return 0


def cmd_distill(args: argparse.Namespace) -> int:
    steps = [
        ["distill_remaining.py", "--budget", str(args.budget)],
        ["repair_symbols.py"],
        ["audit_items.py"],
        ["regate_staging.py", "--dr-name", "dr.repaired.json", "--write-items"],
    ]
    for step in steps:
        print(f"== {step[0]}", flush=True)
        code = subprocess.call([sys.executable, str(ROOT / "scripts" / step[0]), *step[1:]], cwd=ROOT)
        if code:
            return code
    return 0


def _app_capabilities(vocab: StateVocabulary) -> list[dict[str, Any]]:
    manifest = json.loads(APP_MANIFEST.read_text(encoding="utf-8"))
    return ingest_app_manifest(manifest, vocab, load_registry(CAPABILITY_IDS))


def cmd_mine(args: argparse.Namespace) -> int:
    vocab, _ = load_vocabulary_yaml(VOCAB)
    entities = _app_capabilities(vocab)
    cap_by_tool = {e["body"]["tool_name"]: e["entity_id"] for e in entities if e["kind"] == "capability"}
    traces: list[Path] = []
    for raw in args.paths:
        p = Path(raw)
        traces.extend(sorted(p.rglob("events.jsonl")) if p.is_dir() else [p])
    if not traces:
        print("No events.jsonl found.")
        return 1
    MINING_DIR.mkdir(parents=True, exist_ok=True)
    existing = {
        tuple(s["step_id"] for s in json.loads(f.read_text(encoding="utf-8"))["body"]["steps"]): f.stem
        for f in MINING_DIR.glob("MTH-*.json")
    }
    # Retired methods keep their id: published ids are immutable and must not be reused.
    used = [*MINING_DIR.glob("MTH-*.json"), *(MINING_DIR / "retired").glob("MTH-*.json")]
    number = max([900000, *(int(f.stem.split("-")[1]) for f in used)])
    for trace in traces:
        method_id = f"MTH-{number + 1:06d}"
        method, verdict = mine_candidate_method(
            trace,
            cap_by_tool=cap_by_tool,
            vocab=vocab,
            method_id=method_id,
            slug=f"mined_calibration_{number + 1}",
            label_en=f"Mined calibration method {number + 1}",
        )
        steps = tuple(s["step_id"] for s in method["body"]["steps"])
        if not verdict.passed:
            print(f"REJECTED  {trace}: {'; '.join(verdict.reasons)}")
        elif steps in existing:
            print(f"DUPLICATE {trace}: same steps as {existing[steps]}")
        else:
            out = MINING_DIR / f"{method_id}.json"
            out.write_text(json.dumps(method, indent=2) + "\n", encoding="utf-8")
            existing[steps] = method_id
            number += 1
            print(f"MINED     {method_id}: {len(steps)} steps from {trace}")
    return 0


def _trace_files(paths: Sequence[str]) -> list[Path]:
    """What to ingest: a recorder session *directory* as such, any other ``events.jsonl`` as a file.

    A session directory has to go through the adapter (``mining/gui_trace.py``), which rebuilds the state
    from ``projections/states.json``; reading its ``events.jsonl`` alone yields steps with no state.
    """
    found: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if not p.is_dir():
            found.append(p)
            continue
        for events in sorted(p.rglob("events.jsonl")):
            session = events.parent.parent
            is_session = events.parent.name == "canonical" and (session / "projections").is_dir()
            found.append(session if is_session else events)
    return sorted(dict.fromkeys(found))


def cmd_mine_corpus(args: argparse.Namespace) -> int:
    """Mine ONE candidate from many sessions. It goes to ``candidates/`` for review, never to publication."""
    vocab, _ = load_vocabulary_yaml(VOCAB)
    entities = _app_capabilities(vocab)
    cap_by_tool = {e["body"]["tool_name"]: e["entity_id"] for e in entities if e["kind"] == "capability"}
    files = _trace_files(args.paths)
    if not files:
        print("No trace files found.")
        return 1
    events = [ev for f in files for ev in ingest_trace_events(f)]
    bad = sum(len(ev.deliberation_issues) for ev in events)
    if bad:
        print(f"WARNING   {bad} malformed deliberation record(s) were reported and ignored")
    episodes = segment_episodes(
        events, known_tools=cap_by_tool, operation_map=operation_map_from_capabilities(entities)
    )
    episodes = map_episode_goals(episodes, load_goal_aliases(TRACE_ALIASES))
    out = Path(args.out)
    number = mining_review.next_method_number([out, out.parent, out.parent / "retired"]) + 1
    method_id = f"MTH-{number:06d}"
    cand = build_candidate(
        episodes,
        cap_by_tool=cap_by_tool,
        vocab=vocab,
        goal_id=args.goal,
        method_id=method_id,
        slug=f"mined_{args.goal.lower().replace('-', '_')}_{number}",
        label_en=f"Mined method for {args.goal}",
        applicability={"op": "eq", "var": "workflow_mode", "value": args.workflow_mode},
        decision_specs=load_decision_point_specs(DELIBERATION_DIR),
        accepted_args={
            e["body"]["tool_name"]: frozenset(e["body"]["input_schema"].get("properties", {}))
            for e in entities
            if e["kind"] == "capability"
        },
        min_sessions=args.min_sessions,
    )
    mining_review.save_candidate(cand, out)
    ev = cand.evidence
    print(
        f"{method_id}: {len(cand.entity['body']['steps'])} steps from {len(episodes)} episodes; "
        f"evidence {ev.status}; gate {'passed' if cand.verdict.passed else 'FAILED'}; "
        f"{'promotable' if cand.promotable else 'NOT promotable'}"
    )
    for reason in (*ev.reasons, *cand.verdict.reasons):
        print(f"  - {reason}")
    return 0


def cmd_lineage(args: argparse.Namespace) -> int:
    """Which recorded runs, of one tool or several, belong to the same process."""
    packages, issues = find_packages(Path(p) for p in args.paths)
    for issue in issues:
        print(f"WARNING   {issue}")
    if not packages:
        print("No evidence packages found.")
        return 1
    flows = chain_runs(packages)
    shown = [f for f in flows if args.all or f.links]
    print(f"{len(packages)} runs, {len(flows)} flows, {sum(bool(f.links) for f in flows)} with linked runs")
    for flow in shown:
        checked = "verified" if flow.verified else "NOT VERIFIED"
        print(f"\n{flow.flow_id}  {' + '.join(flow.applications)}  ({checked})")
        for run in flow.runs:
            print(f"  run   {run.run_id}  {run.application} {run.application_version}")
        for link in flow.links:
            print(f"  file  {link.name} [{link.sha256[:12]}]  {link.producer[:8]} -> {link.consumer[:8]}")
        for event in flow.events():
            app = event["extensions"]["csk_m7"]["application"]
            print(f"  {event['sequence']:>4}  {app}  {event['operation_id']}  {event['event_type']}")
    return 0


def _method_variables() -> set[str]:
    """Variables the curated methods rely on: what a trace must provide for their contracts to be minable."""
    bundle = json.loads(BASE_BUNDLE.read_text(encoding="utf-8"))
    found: set[str] = set()
    stack: list[Any] = [
        s
        for e in bundle["entities"]
        if e["kind"] == "method" and "camera_calibration" in e.get("app_ids", [])
        for s in e["body"]["steps"]
    ]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            if isinstance(cur.get("var"), str):
                found.add(cur["var"])
            stack.extend(cur.values())
        elif isinstance(cur, list):
            stack.extend(cur)
    return found


def cmd_trace_report(args: argparse.Namespace) -> int:
    """What a real session directory gives the miner, and what is missing for it to be useful."""
    directory = Path(args.path)
    vocab, _ = load_vocabulary_yaml(VOCAB)
    entities = _app_capabilities(vocab)
    cap_by_tool = {e["body"]["tool_name"]: e["entity_id"] for e in entities if e["kind"] == "capability"}
    opmap = operation_map_from_capabilities(entities)
    aliases = load_confirmed_aliases(TRACE_ALIASES)
    events = ingest_trace_events(directory)
    steps = [e for e in events if e.event_type == "operation.completed"]
    episodes = segment_episodes(events, known_tools=cap_by_tool, operation_map=opmap)
    cov = operation_coverage(events, opmap)
    align = fact_alignment(directory, vocab, aliases=aliases, expected=_method_variables())

    print(f"session      {directory.name}: {len(events)} events, {len(steps)} completed operations")
    print(f"episodes     {len(episodes)}; outcomes declared: {sorted({e.outcome for e in episodes})}")
    print(f"steps        {' -> '.join(episodes[0].tools) if episodes else '(none)'}")
    print(
        f"operations   {len(cov.from_manifest)} declared by the manifest, {len(cov.legacy_only)} only by the "
        f"legacy table, {len(cov.unresolved)} unresolved"
    )
    print(
        f"facts        {len(align.aligned)} aligned by name, {len(align.aliased)} through confirmed aliases, "
        f"{len(align.unaligned)} without a Metron variable (coverage {align.coverage:.0%})"
    )
    print(f"never seen   {', '.join(align.never_observed) or '-'}")
    decisions = [d for e in steps for d in e.app_decisions]
    kinds = sorted({d.decision_type for d in decisions})
    print(f"decisions    {len(decisions)} recorded by the application: {kinds}")
    if args.verbose:
        print("unaligned    " + ", ".join(align.unaligned))
    return 0


def cmd_review(args: argparse.Namespace) -> int:
    cdir = Path(args.candidates)
    if args.accept:
        if not args.reviewer:
            print("--reviewer is required to accept a candidate")
            return 2
        vocab, _ = load_vocabulary_yaml(VOCAB)
        entities = _app_capabilities(vocab)
        try:
            path = mining_review.accept_candidate(
                args.accept,
                reviewer=args.reviewer,
                reviewed_on=datetime.date.today().isoformat(),
                candidates_dir=cdir,
                accepted_dir=Path(args.accepted),
                known_cap_ids={e["entity_id"] for e in entities if e["kind"] == "capability"},
                vocab=vocab,
            )
        except mining_review.ReviewRefused as exc:
            print(f"REFUSED   {exc}")
            return 1
        print(f"ACCEPTED  {args.accept} -> {path}")
        return 0
    reports = mining_review.list_candidates(cdir)
    if not reports:
        print("No candidates to review.")
    for r in reports:
        print(
            f"{r['method_id']}  evidence={r['evidence']['status']:<12} "
            f"{'promotable' if r['promotable'] else 'not promotable'}  "
            f"rules={len(r['branch_rules'])} unexplained={len(r['unexplained_choice_points'])}"
        )
    return 0


def add_missing_state_variables(bundle: dict[str, Any], variables: Sequence[dict[str, Any]]) -> int:
    """Add the vocabulary variables the base release does not carry yet; those it has are left alone.

    A mined method may use a variable added to the vocabulary after the base release was built.
    """
    present = {str(e["entity_id"]) for e in bundle["entities"]}
    missing = [v for v in variables if str(v["entity_id"]) not in present]
    bundle["entities"].extend(missing)
    return len(missing)


def cmd_publish(args: argparse.Namespace) -> int:
    registry = ClaimIdRegistry.load(CLAIM_REGISTRY)
    base = json.loads(BASE_BUNDLE.read_text(encoding="utf-8"))
    bundle, rep = build_bundle(base, DISTILL_ROOT, registry, _corpus(), release_id=args.release_id)

    changes = docs_mod.scan(ROOT, _config()["watch"], docs_mod.load_manifest(DOCS_MANIFEST))
    n_docs = 0
    for change in changes:
        if change.state == "removed":
            continue
        document, chunks = docs_mod.to_rows(change)
        bundle["documents"].append(document)
        bundle["chunks"].extend(chunks)
        n_docs += 1

    vocab, variables = load_vocabulary_yaml(VOCAB)
    add_missing_state_variables(bundle, variables)
    gated = apply_rule_gating(bundle, ROOT / "knowledge" / "rules", vocab)

    n_methods = 0
    for path in sorted(MINING_DIR.glob("MTH-*.json")):
        method = json.loads(path.read_text(encoding="utf-8"))
        method["status"] = "reviewed"
        bundle["entities"].append(method)
        n_methods += 1

    deliberation = add_deliberation_knowledge(bundle, ROOT / "knowledge")
    goals = add_procedure_knowledge(bundle, ROOT / "knowledge")
    walkable = InMemoryBundleBackend(deepcopy(bundle)).vocabulary
    broken = check_procedures(bundle, walkable, goals[:1])
    contracts = load_contracts(ROOT / "knowledge" / "contracts")
    unchecked = sorted(
        {a for e in bundle["entities"] if "deliberation" in e["body"] for a in e.get("app_ids", ())}
        - set(contracts)
    )

    print(
        f"release {args.release_id} -> channel staging\n"
        f"  decisions:  {len(deliberation.decision_points)} decision points, "
        f"{deliberation.variables} finding variables, "
        f"checked against the tools of {sorted(contracts) or 'no application'}\n"
        f"  literature: {rep.documents} documents, {rep.claims} claims, "
        f"{rep.accepted_items}/{rep.total_items} items accepted, {len(rep.skipped)} sources skipped\n"
        f"  playbooks:  {n_docs} documents\n"
        f"  methods:    {n_methods} mined\n"
        f"  rules:      {len(gated)} scoped to the steps they gate\n"
        f"  procedures: {len(goals)} executable goals, auto-approved and not reviewed (ADR 0006)\n"
        f"  total:      {len(bundle['documents'])} documents, {len(bundle['chunks'])} chunks"
    )
    for app in unchecked:
        print(f"  NOTE no tool contract for {app}: its decision points' tools and arguments")
        print("       were not checked.")
    issues = validate_release_bundle(bundle, schemas_dir=ROOT / "schemas", contracts=contracts)
    if broken:
        print("\n".join(f"  ISSUE procedure {issue}" for issue in broken))
        print("procedures cannot be walked; nothing published.")
        return 1
    if issues:
        for issue in issues[:20]:
            print(f"  ISSUE {issue.code} {issue.path}: {issue.message}")
        print(f"{len(issues)} validation issue(s); nothing published.")
        return 1
    if args.dry_run:
        print("dry-run: nothing written.")
        return 0
    with psycopg.connect(_dsn(), autocommit=True) as conn:
        apply_migrations(conn)
        publish_release(conn, bundle, schemas_dir=ROOT / "schemas", contracts=contracts)
    registry.save(CLAIM_REGISTRY)
    DOCS_MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    DOCS_MANIFEST.write_text(json.dumps(docs_mod.manifest_after(changes), indent=2) + "\n", encoding="utf-8")
    print("published. The production channel was not modified.")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    load_dotenv(ROOT / ".env")
    ap = argparse.ArgumentParser(prog="metron-studio", description=__doc__)
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="Corpus, documentation and database state").set_defaults(fn=cmd_status)
    sub.add_parser("docs", help="Show new or changed watched documentation").set_defaults(fn=cmd_docs)
    sub.add_parser("biblio", help="List Zotero items not yet in the corpus").set_defaults(fn=cmd_biblio)
    p = sub.add_parser("distill", help="Extract, repair, audit and verify pending sources (spends money)")
    p.add_argument("--budget", type=float, required=True, help="Extraction budget in USD")
    p.set_defaults(fn=cmd_distill)
    p = sub.add_parser("mine", help="Mine candidate methods from trace files or folders")
    p.add_argument("paths", nargs="+")
    p.set_defaults(fn=cmd_mine)
    p = sub.add_parser("mine-corpus", help="Mine one candidate from many sessions, for review")
    p.add_argument("paths", nargs="+")
    p.add_argument("--goal", default="GOL-000001")
    p.add_argument("--workflow-mode", default="RAW_TO_DCP")
    p.add_argument("--min-sessions", type=int, default=5)
    p.add_argument("--out", default=str(CANDIDATES_DIR))
    p.set_defaults(fn=cmd_mine_corpus)
    p = sub.add_parser("lineage", help="Chain evidence packages of several tools by their files")
    p.add_argument("paths", nargs="+", help="Package folders, or folders that contain them")
    p.add_argument("--all", action="store_true", help="Also show the runs linked to no other")
    p.set_defaults(fn=cmd_lineage)
    p = sub.add_parser("trace-report", help="What a recorded session gives the miner and what it lacks")
    p.add_argument("path", help="Session directory (the one that contains canonical/events.jsonl)")
    p.add_argument("--verbose", action="store_true")
    p.set_defaults(fn=cmd_trace_report)
    p = sub.add_parser("review", help="List mined candidates, or accept one into staging/mining")
    p.add_argument("--candidates", default=str(CANDIDATES_DIR))
    p.add_argument("--accepted", default=str(MINING_DIR))
    p.add_argument("--accept", metavar="MTH-ID")
    p.add_argument("--reviewer")
    p.set_defaults(fn=cmd_review)
    p = sub.add_parser("publish", help="Publish everything verified to the staging channel")
    p.add_argument("--release-id", required=True)
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(fn=cmd_publish)
    args = ap.parse_args(argv)
    return int(args.fn(args))


if __name__ == "__main__":
    raise SystemExit(main())
