"""Extract (Pass 1 only) every ready corpus source that has no distillation record yet.

The per-item gate, symbol repair and per-item audit replace the legacy document-level P2/P2b/P3 and the
P1 retry, so this runner only produces ``dr.json``. It is resumable (sources with ``dr.json`` are
skipped) and stops launching new sources once ``--budget`` USD have been spent in this run.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

from metron_csk.distill.openrouter import (
    DistillationConfig,
    LlmTransport,
    _build_openrouter_payload,
    _invoke_with_cache,
    call_openrouter_structured,
    check_openrouter_catalog,
)
from metron_csk.distill.prepare import PreparedDocument, prepare_pdf
from metron_csk.distill.prompts import build_p1_messages
from metron_csk.distill.salvage import salvage_record
from metron_csk.distill.schemas import get_module_json_schema

REPO_ROOT = Path(__file__).resolve().parents[1]


def extract_record(
    prepared: PreparedDocument,
    config: DistillationConfig,
    transport: LlmTransport,
    source: Mapping[str, Any],
    *,
    supports_temperature: bool,
    cache_dir: Path | None,
    run_log_path: Path | None,
    fallback_model: str | None = None,
) -> tuple[dict[str, Any], float]:
    """Run P1 modules A-E and return ``(distillation record, cost in USD)``.

    A module whose output cannot be parsed (the extractor can loop until it hits the token limit) is
    asked once more from ``fallback_model``, when one is given.
    """
    modules: dict[str, Any] = {}
    cost = 0.0
    for mod in "ABCDE":
        messages = build_p1_messages(
            prepared,
            mod,
            kind_hint=str(source.get("kind_hint") or "journal_article"),
            year=source.get("year") or "unknown",
            original_language="en",
            prior_modules=modules if mod == "E" else None,
        )
        candidates = [(config.extractor_model, supports_temperature)]
        if fallback_model:
            candidates.append((fallback_model, False))
        for attempt, (model, temperature) in enumerate(candidates, start=1):
            payload = _build_openrouter_payload(
                model=model,
                messages=messages,
                schema_name=f"dr_module_{mod.lower()}",
                json_schema=get_module_json_schema(mod),
                max_tokens=config.max_tokens,
                restricted_license=config.restricted_license,
                supports_temperature=temperature,
                reasoning_effort=config.p1_reasoning_effort,
            )
            try:
                parsed, rec = _invoke_with_cache(
                    source_id=prepared.source_id,
                    pass_name="P1",
                    module=mod,
                    payload=payload,
                    input_sha256=prepared.input_sha256,
                    attempt=attempt,
                    transport=transport,
                    cache_dir=cache_dir,
                    run_log_path=run_log_path,
                )
            except ValueError:  # includes json.JSONDecodeError
                if attempt == len(candidates):
                    raise
                continue
            modules[f"module_{mod.lower()}"] = parsed
            cost += rec.cost_usd
            break
    return {"schema_version": "1.0", "source_id": prepared.source_id, **modules}, cost


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--staging", type=Path, default=REPO_ROOT / "staging/distill_v2")
    ap.add_argument("--corpus", type=Path, default=REPO_ROOT / "staging/distill_corpus.yaml")
    ap.add_argument("--config", type=Path, default=REPO_ROOT / "config/distill_models.yaml")
    ap.add_argument("--fallback-config", type=Path, default=REPO_ROOT / "config/distill_models.fallback.yaml")
    ap.add_argument("--source", action="append", dest="sources")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--budget", type=float, required=True, help="Stop starting sources after this USD")
    args = ap.parse_args(argv)
    load_dotenv(REPO_ROOT / ".env")

    corpus = yaml.safe_load(args.corpus.read_text(encoding="utf-8"))
    todo = [
        s
        for s in corpus["sources"]
        if s.get("status") == "ready"
        and s.get("pdf")
        and Path(s["pdf"]).exists()
        and not (args.staging / s["src_id"] / "dr.json").exists()
        and (not args.sources or s["src_id"] in args.sources)
    ]
    if args.limit:
        todo = todo[: args.limit]
    print(f"sources to extract: {len(todo)}; budget ${args.budget:.2f}", flush=True)

    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        raise SystemExit("OPENROUTER_API_KEY is required (set in .env or environment).")
    cfg = DistillationConfig.from_yaml(args.config)
    caps = check_openrouter_catalog(cfg)
    fallback_model = DistillationConfig.from_yaml(args.fallback_config).extractor_model
    temp = caps[cfg.extractor_model].supports_temperature if cfg.extractor_model in caps else False

    def transport(payload: Mapping[str, Any]) -> dict[str, Any]:
        return call_openrouter_structured(api_key=api_key, payload=payload, timeout=cfg.timeout_seconds)

    lock, pdf_lock = threading.Lock(), threading.Lock()
    spent = 0.0

    def work(source: Mapping[str, Any]) -> None:
        nonlocal spent
        sid = source["src_id"]
        with lock:
            if spent >= args.budget:
                print(f"{sid}: not started (budget reached)", flush=True)
                return
        sdir = args.staging / sid
        sdir.mkdir(parents=True, exist_ok=True)
        try:
            with pdf_lock:  # PyMuPDF is not thread-safe
                prepared = prepare_pdf(Path(source["pdf"]), source_id=sid, render_dir=None)
            dr, cost = extract_record(
                prepared,
                cfg,
                transport,
                source,
                supports_temperature=temp,
                cache_dir=args.staging / ".cache",
                run_log_path=args.staging / "distillation_runs.jsonl",
                fallback_model=fallback_model,
            )
        except Exception as exc:  # one bad source must not stop the batch
            err = f"{type(exc).__name__}: {str(exc)[:300]}"
            (sdir / "failed.json").write_text(
                json.dumps({"source_id": sid, "status": "failed", "error": err}, indent=2), encoding="utf-8"
            )
            print(f"{sid}: FAILED {err[:160]}", flush=True)
            return
        salvaged, _ = salvage_record(dr)
        (sdir / "dr.json").write_text(json.dumps(salvaged or dr, indent=2), encoding="utf-8")
        (sdir / "failed.json").unlink(missing_ok=True)
        with lock:
            spent += cost
            print(f"{sid}: ok cost=${cost:.4f} spent=${spent:.2f}", flush=True)

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        list(pool.map(work, todo))
    print(f"finished; spent ${spent:.4f} on successful sources", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
