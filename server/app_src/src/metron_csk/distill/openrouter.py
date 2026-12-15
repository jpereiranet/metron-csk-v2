"""OpenRouter strict-schema client, catalog verifier, cache, and distillation runner (design §18.9.6)."""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import httpx
import yaml

from metron_csk.distill.gates import Gate1Report, Gate2Report, run_gate1, run_gate2
from metron_csk.distill.prepare import PreparedDocument
from metron_csk.distill.prompts import (
    TEMPLATE_VERSION,
    build_p1_messages,
    build_p2_messages,
    build_p2b_messages,
    build_p3_messages,
)
from metron_csk.distill.schemas import (
    get_arbitrator_json_schema,
    get_module_json_schema,
    load_audit_schema,
)

OPENROUTER_CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"
OPENROUTER_MODELS_URL = "https://openrouter.ai/api/v1/models"


def model_family(model_id: str) -> str:
    """Return provider/family prefix of an OpenRouter model identifier."""
    return model_id.split("/", 1)[0].strip().casefold()


def is_alias_model(model_id: str) -> bool:
    """Return True for unpinned OpenRouter aliases (~vendor/model-latest, :free, etc.)."""
    low = model_id.strip().casefold()
    return low.startswith("~") or low.endswith("-latest") or low.endswith(":free")


@dataclass(frozen=True, slots=True)
class DistillationConfig:
    """External configuration for distillation models and execution policy (AGENTS §7)."""

    extractor_model: str
    auditor_model: str
    arbitrator_model: str | None = None
    synthesis_model: str | None = None
    max_tokens: int = 16384
    timeout_seconds: float = 180.0
    max_retries: int = 2
    restricted_license: bool = False
    production_mode: bool = True
    p1_reasoning_effort: str | None = "medium"
    p2_reasoning_effort: str | None = "high"
    expected_prices_per_m: Mapping[str, tuple[float, float]] | None = None
    max_price_drift_ratio: float = 0.25

    def __post_init__(self) -> None:
        if model_family(self.extractor_model) == model_family(self.auditor_model):
            raise ValueError(
                f"Extractor ({self.extractor_model}) and auditor ({self.auditor_model}) "
                "must belong to different model families (AGENTS §7)"
            )
        if self.production_mode:
            for m in (
                self.extractor_model,
                self.auditor_model,
                self.arbitrator_model,
                self.synthesis_model,
            ):
                if m is not None and is_alias_model(m):
                    raise ValueError(f"Unpinned alias model '{m}' is forbidden in production runs")

    @classmethod
    def from_yaml(cls, path: Path) -> DistillationConfig:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        prices = raw.get("expected_prices_per_m")
        parsed_prices: dict[str, tuple[float, float]] | None = None
        if isinstance(prices, Mapping):
            parsed_prices = {str(k): (float(v[0]), float(v[1])) for k, v in prices.items()}
        return cls(
            extractor_model=str(raw["extractor_model"]),
            auditor_model=str(raw["auditor_model"]),
            arbitrator_model=raw.get("arbitrator_model"),
            synthesis_model=raw.get("synthesis_model"),
            max_tokens=int(raw.get("max_tokens", 16384)),
            timeout_seconds=float(raw.get("timeout_seconds", 180.0)),
            max_retries=int(raw.get("max_retries", 2)),
            restricted_license=bool(raw.get("restricted_license", False)),
            production_mode=bool(raw.get("production_mode", True)),
            p1_reasoning_effort=raw.get("p1_reasoning_effort", "medium"),
            p2_reasoning_effort=raw.get("p2_reasoning_effort", "high"),
            expected_prices_per_m=parsed_prices,
            max_price_drift_ratio=float(raw.get("max_price_drift_ratio", 0.25)),
        )


@dataclass(frozen=True, slots=True)
class OpenRouterModelCapabilities:
    """Verified live catalog capabilities for a configured OpenRouter model."""

    model_id: str
    supports_structured_outputs: bool
    supports_temperature: bool
    supports_reasoning: bool
    context_length: int
    prompt_price_per_m: float
    completion_price_per_m: float
    expiration_date: str | None = None


def check_openrouter_catalog(
    config: DistillationConfig,
    *,
    catalog_payload: Mapping[str, Any] | None = None,
    timeout: float = 15.0,
) -> dict[str, OpenRouterModelCapabilities]:
    """Verify configured models exist in live OpenRouter /models and support strict schemas."""
    if catalog_payload is None:
        with httpx.Client(timeout=timeout) as client:
            resp = client.get(OPENROUTER_MODELS_URL)
            resp.raise_for_status()
            payload = resp.json()
    else:
        payload = dict(catalog_payload)

    by_id: dict[str, Mapping[str, Any]] = {
        str(item["id"]): item for item in payload.get("data", []) if "id" in item
    }

    required_models = [config.extractor_model, config.auditor_model]
    if config.arbitrator_model:
        required_models.append(config.arbitrator_model)
    if config.synthesis_model:
        required_models.append(config.synthesis_model)

    verified: dict[str, OpenRouterModelCapabilities] = {}
    for mid in required_models:
        entry = by_id.get(mid)
        if entry is None:
            raise ValueError(f"Configured model '{mid}' not found in OpenRouter catalog")

        params = set(str(p) for p in entry.get("supported_parameters", []))
        if "structured_outputs" not in params:
            raise ValueError(f"Model '{mid}' does not declare 'structured_outputs' support")

        pricing = entry.get("pricing", {}) or {}
        prompt_pm = float(pricing.get("prompt", 0.0)) * 1_000_000.0
        comp_pm = float(pricing.get("completion", 0.0)) * 1_000_000.0
        if config.expected_prices_per_m and mid in config.expected_prices_per_m:
            exp_in, exp_out = config.expected_prices_per_m[mid]
            if exp_in > 0 and abs(prompt_pm - exp_in) / exp_in > config.max_price_drift_ratio:
                raise ValueError(
                    f"Model '{mid}' prompt price drifted: expected ${exp_in}/M, got ${prompt_pm:.2f}/M"
                )
            if exp_out > 0 and abs(comp_pm - exp_out) / exp_out > config.max_price_drift_ratio:
                raise ValueError(
                    f"Model '{mid}' completion price drifted: expected ${exp_out}/M, got ${comp_pm:.2f}/M"
                )

        verified[mid] = OpenRouterModelCapabilities(
            model_id=mid,
            supports_structured_outputs=True,
            supports_temperature="temperature" in params,
            supports_reasoning="reasoning" in params or "include_reasoning" in params,
            context_length=int(entry.get("context_length", 0)),
            prompt_price_per_m=prompt_pm,
            completion_price_per_m=comp_pm,
            expiration_date=entry.get("expiration_date"),
        )
    return verified


@dataclass(frozen=True, slots=True)
class DistillationRunRecord:
    """Trace record persisted for every LLM distillation call (AGENTS §7, §18.9.6)."""

    source_id: str
    pass_name: str
    module: str
    requested_model: str
    returned_model: str
    effective_params: dict[str, Any]
    template_version: str
    input_sha256: str
    prompt_tokens: int
    completion_tokens: int
    reasoning_tokens: int
    cached_tokens: int
    cost_usd: float
    latency_ms: float
    cache_hit: bool
    attempt: int


def _append_run_log(log_path: Path, record: DistillationRunRecord) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(asdict(record), ensure_ascii=False) + "\n")


def _build_openrouter_payload(
    *,
    model: str,
    messages: list[dict[str, Any]],
    schema_name: str,
    json_schema: dict[str, Any],
    max_tokens: int,
    restricted_license: bool,
    supports_temperature: bool,
    reasoning_effort: str | None,
) -> dict[str, Any]:
    provider: dict[str, Any] = {"require_parameters": True}
    if restricted_license:
        provider["data_collection"] = "deny"

    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        "provider": provider,
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": schema_name,
                "strict": True,
                "schema": json_schema,
            },
        },
    }
    if supports_temperature:
        payload["temperature"] = 0.0
    if reasoning_effort:
        payload["reasoning"] = {"effort": reasoning_effort}
    return payload


def call_openrouter_structured(
    *,
    api_key: str,
    payload: Mapping[str, Any],
    timeout: float = 180.0,
) -> dict[str, Any]:
    """Execute a strict structured-output OpenRouter chat completion call."""
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://metron-csk.local",
        "X-Title": "Metron CSK v2 Distiller",
    }
    last_err = ""
    for attempt in range(6):
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(OPENROUTER_CHAT_URL, json=dict(payload), headers=headers)
        if resp.status_code in (429, 502, 503, 504):
            last_err = f"HTTP {resp.status_code}: {resp.text[:300]}"
            retry_after = resp.headers.get("Retry-After")
            if retry_after and retry_after.isdigit():
                delay = min(60.0, float(retry_after))
            else:
                delay = min(60.0, 3.0 * (2**attempt))
            time.sleep(delay)
            continue
        if resp.status_code >= 400:
            raise RuntimeError(f"OpenRouter HTTP {resp.status_code}: {resp.text[:400]}")
        return dict(resp.json())
    raise RuntimeError(f"OpenRouter transient failure after retries: {last_err}")


LlmTransport = Callable[[Mapping[str, Any]], dict[str, Any]]


def _invoke_with_cache(
    *,
    source_id: str,
    pass_name: str,
    module: str,
    payload: Mapping[str, Any],
    input_sha256: str,
    attempt: int,
    transport: LlmTransport,
    cache_dir: Path | None,
    run_log_path: Path | None,
) -> tuple[dict[str, Any], DistillationRunRecord]:
    cache_key = hashlib.sha256(
        json.dumps(
            {"template": TEMPLATE_VERSION, "payload": payload},
            sort_keys=True,
            ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()

    cache_file = (cache_dir / f"{cache_key}.json") if cache_dir is not None else None
    def _parse_choice_json(resp: Mapping[str, Any]) -> dict[str, Any]:
        choices = resp.get("choices")
        if not choices:
            raise ValueError(f"Missing choices in response: {str(resp)[:200]}")
        c = choices[0]
        cnt = (c.get("message") or {}).get("content")
        if cnt is None:
            raise ValueError(f"Empty content (finish_reason={c.get('finish_reason')!r})")
        parsed = json.loads(cnt) if isinstance(cnt, str) else cnt
        if not isinstance(parsed, Mapping):
            raise ValueError(f"Expected JSON object, got {type(parsed).__name__}")
        return dict(parsed)

    t0 = time.monotonic()
    cache_hit = False
    if cache_file is not None and cache_file.is_file():
        raw_resp = dict(json.loads(cache_file.read_text(encoding="utf-8")))
        cache_hit = True
        parsed_json = _parse_choice_json(raw_resp)
    else:
        raw_resp = transport(payload)
        try:
            parsed_json = _parse_choice_json(raw_resp)
        except (ValueError, json.JSONDecodeError):
            bumped_payload = dict(payload)
            bumped_payload["max_tokens"] = min(int(payload.get("max_tokens", 16384)) * 2, 65536)
            raw_resp = transport(bumped_payload)
            parsed_json = _parse_choice_json(raw_resp)
    latency_ms = (time.monotonic() - t0) * 1000.0

    if not cache_hit and cache_file is not None:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(raw_resp, ensure_ascii=False), encoding="utf-8")

    usage = raw_resp.get("usage", {}) or {}
    comp_details = usage.get("completion_tokens_details", {}) or {}
    prompt_details = usage.get("prompt_tokens_details", {}) or {}

    eff_params = {
        k: payload[k]
        for k in ("temperature", "max_tokens", "reasoning", "provider")
        if k in payload
    }
    rec = DistillationRunRecord(
        source_id=source_id,
        pass_name=pass_name,
        module=module,
        requested_model=str(payload["model"]),
        returned_model=str(raw_resp.get("model") or payload["model"]),
        effective_params=eff_params,
        template_version=TEMPLATE_VERSION,
        input_sha256=input_sha256,
        prompt_tokens=int(usage.get("prompt_tokens", 0)),
        completion_tokens=int(usage.get("completion_tokens", 0)),
        reasoning_tokens=int(comp_details.get("reasoning_tokens", 0)),
        cached_tokens=int(prompt_details.get("cached_tokens", 0)),
        cost_usd=float(usage.get("cost", 0.0)),
        latency_ms=latency_ms,
        cache_hit=cache_hit,
        attempt=attempt,
    )
    if run_log_path is not None:
        _append_run_log(run_log_path, rec)
    return parsed_json, rec


@dataclass(frozen=True, slots=True)
class DistillationPipelineResult:
    """Complete output of running P1 -> Gate 1 -> P2 -> Gate 2 -> P3."""

    record: dict[str, Any]
    gate1: Gate1Report
    audit_verdict: dict[str, Any]
    gate2: Gate2Report
    runs: tuple[DistillationRunRecord, ...]


def distill_document(
    prepared: PreparedDocument,
    config: DistillationConfig,
    *,
    api_key: str | None = None,
    transport: LlmTransport | None = None,
    catalog_caps: Mapping[str, OpenRouterModelCapabilities] | None = None,
    closed_vocabulary: Sequence[Mapping[str, Any]] = (),
    cache_dir: Path | None = None,
    run_log_path: Path | None = None,
    kind_hint: str = "journal_article",
    year: int | str = "unknown",
    original_language: str = "en",
) -> DistillationPipelineResult:
    """Execute P1 (A-E) -> Gate 1 (+ targeted retry) -> P2 -> Gate 2 (+ P2b) -> P3."""
    if transport is None:
        if not api_key:
            raise ValueError("api_key is required when no custom transport is supplied")

        def _live_transport(p: Mapping[str, Any]) -> dict[str, Any]:
            return call_openrouter_structured(
                api_key=api_key, payload=p, timeout=config.timeout_seconds
            )

        active_transport: LlmTransport = _live_transport
    else:
        active_transport = transport

    caps = catalog_caps or {}
    runs: list[DistillationRunRecord] = []

    def _supports_temp(mid: str) -> bool:
        return caps[mid].supports_temperature if mid in caps else False

    def _reasoning_for(mid: str, effort: str | None) -> str | None:
        if mid in caps and not caps[mid].supports_reasoning:
            return None
        return effort

    # Pass 1: Modules A..D, then E (receiving A..D)
    modules_data: dict[str, Any] = {}
    for mod in ("A", "B", "C", "D", "E"):
        msgs = build_p1_messages(
            prepared,
            mod,
            kind_hint=kind_hint,
            year=year,
            original_language=original_language,
            prior_modules=modules_data if mod == "E" else None,
        )
        payload = _build_openrouter_payload(
            model=config.extractor_model,
            messages=msgs,
            schema_name=f"dr_module_{mod.lower()}",
            json_schema=get_module_json_schema(mod),
            max_tokens=config.max_tokens,
            restricted_license=config.restricted_license,
            supports_temperature=_supports_temp(config.extractor_model),
            reasoning_effort=_reasoning_for(config.extractor_model, config.p1_reasoning_effort),
        )
        parsed, rec = _invoke_with_cache(
            source_id=prepared.source_id,
            pass_name="P1",
            module=mod,
            payload=payload,
            input_sha256=prepared.input_sha256,
            attempt=1,
            transport=active_transport,
            cache_dir=cache_dir,
            run_log_path=run_log_path,
        )
        modules_data[f"module_{mod.lower()}"] = parsed
        runs.append(rec)

    dr: dict[str, Any] = {
        "schema_version": "1.0",
        "source_id": prepared.source_id,
        **modules_data,
    }
    gate1 = run_gate1(dr, prepared)

    # Targeted retry for failed modules (up to config.max_retries)
    retry_num = 0
    while not gate1.passed and retry_num < config.max_retries and gate1.failed_modules:
        retry_num += 1
        for mod in gate1.failed_modules:
            mod_prefix = f"module_{mod.lower()}"
            mod_msgs = [
                f"{iss.item_ref}: [{iss.code}] {iss.message}"
                for iss in gate1.issues
                if iss.item_ref.startswith(mod_prefix) or (mod == "D" and iss.code == "table_coverage_low")
            ]
            msgs = build_p1_messages(
                prepared,
                mod,
                kind_hint=kind_hint,
                year=year,
                original_language=original_language,
                prior_modules=modules_data if mod == "E" else None,
                retry_feedback=mod_msgs or ["Fix schema or quote verification errors"],
            )
            payload = _build_openrouter_payload(
                model=config.extractor_model,
                messages=msgs,
                schema_name=f"dr_module_{mod.lower()}",
                json_schema=get_module_json_schema(mod),
                max_tokens=config.max_tokens,
                restricted_license=config.restricted_license,
                supports_temperature=_supports_temp(config.extractor_model),
                reasoning_effort=config.p1_reasoning_effort,
            )
            parsed, rec = _invoke_with_cache(
                source_id=prepared.source_id,
                pass_name="P1_retry",
                module=mod,
                payload=payload,
                input_sha256=prepared.input_sha256,
                attempt=1 + retry_num,
                transport=active_transport,
                cache_dir=cache_dir,
                run_log_path=run_log_path,
            )
            modules_data[mod_prefix] = parsed
            dr[mod_prefix] = parsed
            runs.append(rec)
        gate1 = run_gate1(dr, prepared)

    # Pass 2: Independent Auditor (different model family)
    p2_msgs = build_p2_messages(prepared, dr)
    p2_payload = _build_openrouter_payload(
        model=config.auditor_model,
        messages=p2_msgs,
        schema_name="distillation_audit",
        json_schema=load_audit_schema(),
        max_tokens=config.max_tokens,
        restricted_license=config.restricted_license,
        supports_temperature=_supports_temp(config.auditor_model),
        reasoning_effort=config.p2_reasoning_effort,
    )
    audit_verdict, p2_rec = _invoke_with_cache(
        source_id=prepared.source_id,
        pass_name="P2",
        module="AUDIT",
        payload=p2_payload,
        input_sha256=prepared.input_sha256,
        attempt=1,
        transport=active_transport,
        cache_dir=cache_dir,
        run_log_path=run_log_path,
    )
    runs.append(p2_rec)

    gate2 = run_gate2(audit_verdict)
    if gate2.arbitration_needed_refs and config.arbitrator_model:
        disputed_set = set(gate2.arbitration_needed_refs)
        disputed_payload = [
            iv for iv in audit_verdict["item_verdicts"] if iv["item_ref"] in disputed_set
        ]
        p2b_msgs = build_p2b_messages(prepared, disputed_payload)
        p2b_payload = _build_openrouter_payload(
            model=config.arbitrator_model,
            messages=p2b_msgs,
            schema_name="distillation_arbitrator",
            json_schema=get_arbitrator_json_schema(),
            max_tokens=config.max_tokens,
            restricted_license=config.restricted_license,
            supports_temperature=_supports_temp(config.arbitrator_model),
            reasoning_effort=_reasoning_for(config.arbitrator_model, config.p2_reasoning_effort),
        )
        arb_verdict, p2b_rec = _invoke_with_cache(
            source_id=prepared.source_id,
            pass_name="P2b",
            module="ARBITRATE",
            payload=p2b_payload,
            input_sha256=prepared.input_sha256,
            attempt=1,
            transport=active_transport,
            cache_dir=cache_dir,
            run_log_path=run_log_path,
        )
        runs.append(p2b_rec)
        gate2 = run_gate2(audit_verdict, arbitrator_verdict=arb_verdict)

    # Pass 3: Synthesis Module F (only over DR, no PDF)
    synth_model = config.synthesis_model or config.extractor_model
    p3_msgs = build_p3_messages(dr, closed_vocabulary)
    p3_payload = _build_openrouter_payload(
        model=synth_model,
        messages=p3_msgs,
        schema_name="dr_module_f",
        json_schema=get_module_json_schema("F"),
        max_tokens=config.max_tokens,
        restricted_license=config.restricted_license,
        supports_temperature=_supports_temp(synth_model),
        reasoning_effort=_reasoning_for(synth_model, config.p1_reasoning_effort),
    )
    mod_f, p3_rec = _invoke_with_cache(
        source_id=prepared.source_id,
        pass_name="P3",
        module="F",
        payload=p3_payload,
        input_sha256=prepared.input_sha256,
        attempt=1,
        transport=active_transport,
        cache_dir=cache_dir,
        run_log_path=run_log_path,
    )
    runs.append(p3_rec)
    dr["module_f"] = mod_f

    return DistillationPipelineResult(
        record=dr,
        gate1=gate1,
        audit_verdict=audit_verdict,
        gate2=gate2,
        runs=tuple(runs),
    )
