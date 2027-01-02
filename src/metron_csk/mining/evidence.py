"""Read a process evidence package (OpenTelemetry JSON Lines inside an RO-Crate) as trace events.

The package is what the laboratory applications export: ``console.jsonl`` (one OTLP log record per line),
``ro-crate-metadata.json`` and ``checksums.sha256``. Operations are related by ``metron.operation.name``,
the same ``operation_id`` the trace recorder emits.

An evidence package records what was done and what came out, **not** the state facts of the session, so
``state_before`` and ``state_after`` stay empty: nothing is inferred that the application did not record.

Pure apart from reading files: no clock, no network.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

CONSOLE = "console.jsonl"
CHECKSUMS = "checksums.sha256"

_OUTCOMES = {
    "success": ("operation.completed", "completed"),
    "failure": ("operation.failed", "failed"),
    "cancelled": ("operation.cancelled", "cancelled"),
}
_ACTORS = {"gui": "human", "mcp": "agent"}


class EvidenceError(ValueError):
    """The package is damaged or is not an evidence package."""


@dataclass(frozen=True, slots=True)
class EvidencePackage:
    run_id: str
    application: str
    application_version: str
    events: list[dict[str, Any]]
    results: list[dict[str, Any]]
    # ``{"role", "name", "sha256", "time_ns"}`` of every file read or written: what links runs of
    # different tools (``mining.lineage``).
    files: list[dict[str, Any]]
    # True only when every listed file matched its digest. A bare console file is not verified.
    verified: bool
    started_ns: int = 0


def is_evidence_directory(path: Path) -> bool:
    return (path / CONSOLE).is_file()


def _value(any_value: Mapping[str, Any]) -> Any:
    if "stringValue" in any_value:
        return any_value["stringValue"]
    if "intValue" in any_value:
        return int(any_value["intValue"])
    if "doubleValue" in any_value:
        return float(any_value["doubleValue"])
    if "boolValue" in any_value:
        return bool(any_value["boolValue"])
    if "arrayValue" in any_value:
        return [_value(v) for v in any_value["arrayValue"].get("values", [])]
    if "kvlistValue" in any_value:
        return _attributes(any_value["kvlistValue"].get("values", []))
    return None


def _attributes(pairs: list[Mapping[str, Any]]) -> dict[str, Any]:
    return {str(p["key"]): _value(p.get("value", {})) for p in pairs}


def _verify(directory: Path) -> bool:
    listing = directory / CHECKSUMS
    if not listing.is_file():
        return False
    root = directory.resolve()
    listed: set[str] = set()
    for line in listing.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        digest, _, name = line.partition("  ")
        path = (root / name).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise EvidenceError(f"listed file '{name}' is not in the package")
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise EvidenceError(f"'{name}' does not match its checksum")
        listed.add(name)
    if CONSOLE not in listed:
        raise EvidenceError(f"{CHECKSUMS} does not cover {CONSOLE}")
    return True


def _records(console: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    resource: dict[str, Any] = {}
    records: list[dict[str, Any]] = []
    for number, line in enumerate(console.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            for block in json.loads(line)["resourceLogs"]:
                resource.update(_attributes(block.get("resource", {}).get("attributes", [])))
                for scope in block["scopeLogs"]:
                    for record in scope["logRecords"]:
                        records.append(
                            {
                                "name": str(record.get("eventName", "")),
                                "time": int(record["timeUnixNano"]),
                                "attributes": _attributes(record.get("attributes", [])),
                            }
                        )
        except (KeyError, TypeError, json.JSONDecodeError) as exc:
            raise EvidenceError(f"line {number} of {console.name} is not an OTLP log record") from exc
    if not records:
        raise EvidenceError(f"{console.name} holds no records")
    return resource, sorted(records, key=lambda r: int(r["attributes"].get("metron.record.seq", 0)))


def _timestamp(unix_nano: int) -> str:
    return datetime.fromtimestamp(unix_nano / 1e9, tz=UTC).isoformat(timespec="milliseconds")


def _validation_metrics(results: list[dict[str, Any]]) -> dict[str, float]:
    """``validation.delta_e00.<statistic>.<model>`` from the latest validation of each model."""
    metrics: dict[str, float] = {}
    for result in results:
        if result.get("kind") != "validation":
            continue
        for key, value in result.get("values", {}).items():
            # Packages written before the common data names have no ``validation.`` prefix.
            name = key.removeprefix("validation.")
            if name.startswith("delta_e00.") and isinstance(value, (int, float)):
                metrics[f"validation.{name}.{result.get('name', '')}"] = float(value)
    return metrics


def read_evidence_package(directory: Path) -> EvidencePackage:
    """Verify the package and return its operations as the dicts ``ingest_trace_events`` reads."""
    verified = _verify(directory)
    resource, records = _records(directory / CONSOLE)
    run_id = str(records[0]["attributes"].get("metron.run.id", directory.name))

    events: list[dict[str, Any]] = []
    results: list[dict[str, Any]] = []
    files: list[dict[str, str]] = []
    # Operations of one name close in the reverse order they were opened.
    open_operations: dict[str, list[dict[str, Any]]] = {}
    for record in records:
        attributes = record["attributes"]
        name = record["name"]
        if "metron.file.sha256" in attributes:
            files.append(
                {
                    "role": str(attributes.get("metron.file.role", "")),
                    "name": str(attributes.get("metron.file.name", "")),
                    "sha256": str(attributes["metron.file.sha256"]),
                    "time_ns": record["time"],
                }
            )
        if document := attributes.get("metron.result.data"):
            results.append(json.loads(document))
        operation = attributes.get("metron.operation.name")
        # Agent tool wrappers are not workflow operations: the operations they run are recorded too.
        if not operation or str(operation).startswith("agent."):
            continue
        if name.endswith(f"{operation}.started") or name == operation + ".started":
            open_operations.setdefault(str(operation), []).append(record)
        elif name.endswith(".finished") and open_operations.get(str(operation)):
            start = open_operations[str(operation)].pop()
            # ``continued`` closes a run, not the operation: the next run reports how it ended.
            mapped = _OUTCOMES.get(str(attributes.get("metron.operation.outcome")))
            if mapped is None:
                continue
            event_type, status = mapped
            arguments = {
                key.removeprefix("metron.param."): value
                for key, value in start["attributes"].items()
                if key.startswith("metron.param.")
            }
            origin = str(start["attributes"].get("metron.origin", ""))
            events.append(
                {
                    "sequence": int(start["attributes"].get("metron.record.seq", len(events) + 1)),
                    "session_id": run_id,
                    "event_type": event_type,
                    "operation_id": str(operation),
                    "outcome": {"execution_status": status},
                    "arguments": arguments,
                    "extensions": {
                        "csk_m7": {
                            "origin": origin,
                            "actor_type": _ACTORS.get(origin),
                            "timestamp": _timestamp(start["time"]),
                        }
                    },
                }
            )
    events.sort(key=lambda e: int(e["sequence"]))
    if metrics := _validation_metrics(results):
        validations = [e for e in events if e["operation_id"].split(".")[1] == "validation"]
        if validations:
            validations[-1]["extensions"]["csk_m7"]["metrics"] = metrics
    return EvidencePackage(
        run_id=run_id,
        application=str(resource.get("service.name", "unknown")),
        application_version=str(resource.get("service.version", "unknown")),
        events=events,
        results=results,
        files=files,
        verified=verified,
        started_ns=min(int(r["time"]) for r in records),
    )
