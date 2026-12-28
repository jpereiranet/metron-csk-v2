"""Build the base releases from the authored knowledge in ``knowledge/catalog``.

``knowledge/catalog/<app_id>/`` holds what people write: claims, standards, rules, diagnostics, report
templates, goals and methods, with their translations. Documents enter only once reviewed: see
``metron_csk.authored_documents``. Capabilities and variables are generated from each
application's manifest and state vocabulary. A step names its capability as ``capability:<tool name>``.

A translation keeps the hash of the English text it was made from: after editing that text the translation is
stale until it is reviewed. A published version is immutable, so a change of content needs a new ``version``.

Usage: ``python -m metron_csk.catalog_knowledge`` rewrites both bundles under ``knowledge/releases``.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from metron_csk.authored_documents import release_rows
from metron_csk.capabilities.identity import REGISTRY_NAME, ingest_app_manifest, load_registry
from metron_csk.capabilities.manifest import ingest_manifest
from metron_csk.capabilities.vocab_loader import load_vocabulary_yaml
from metron_csk.i18n.glossary import default_m9_glossary
from metron_csk.logic import StateVocabulary

REPO_ROOT = Path(__file__).resolve().parents[2]
CATALOG_DIR = REPO_ROOT / "knowledge" / "catalog"
CONTRACT_DIR = REPO_ROOT / "knowledge" / "contracts"
# Applications that have not synced a contract yet keep the manifest imported into staging.
MANIFEST_DIR = REPO_ROOT / "staging" / "manifests"
VOCAB_DIR = REPO_ROOT / "knowledge" / "vocabularies"
RELEASE_DIR = REPO_ROOT / "knowledge" / "releases"

# The order of the files is the order of the entities in the release.
ENTITY_FILES = ("standards", "rules", "diagnostics", "report_templates", "procedures")
CAPABILITY_PREFIX = "capability:"


@dataclass(frozen=True, slots=True)
class _Application:
    app_id: str
    capability_offset: int  # capability ids are numbered per application


APPLICATIONS = (
    _Application("camera_calibration", 0),
    _Application("imageqa_evo", 100_000),
    _Application("scientific_raw", 200_000),
)


@dataclass(slots=True)
class _Part:
    app_id: str
    entities: list[dict[str, Any]]
    relations: list[dict[str, Any]]
    claims: list[dict[str, Any]]
    translations: list[dict[str, Any]]
    manifest: dict[str, Any]
    vocab: StateVocabulary


def _resolve(value: Any, capabilities: Mapping[str, str]) -> Any:
    if isinstance(value, dict):
        return {key: _resolve(item, capabilities) for key, item in value.items()}
    if isinstance(value, list):
        return [_resolve(item, capabilities) for item in value]
    if isinstance(value, str) and value.startswith(CAPABILITY_PREFIX):
        tool = value.removeprefix(CAPABILITY_PREFIX)
        if tool not in capabilities:
            raise ValueError(f"The application manifest has no tool {tool!r}")
        return capabilities[tool]
    return value


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return dict(yaml.safe_load(path.read_text(encoding="utf-8")) or {})


def _relation(src_id: str, rel_type: str, dst_id: str) -> dict[str, Any]:
    return {"src_id": src_id, "rel_type": rel_type, "dst_id": dst_id, "attrs": {}}


def _load_application(app: _Application) -> _Part:
    contract = CONTRACT_DIR / f"{app.app_id}.manifest.json"
    source = contract if contract.exists() else MANIFEST_DIR / contract.name
    manifest = json.loads(source.read_text(encoding="utf-8"))
    vocab, variables = load_vocabulary_yaml(VOCAB_DIR / f"{app.app_id}.state_vars.yaml")
    if contract.exists():  # registered ids, the same as a publication uses
        registry = load_registry(CONTRACT_DIR / REGISTRY_NAME)
        capabilities = ingest_app_manifest(manifest, vocab, registry)
    else:
        capabilities = ingest_manifest(manifest, vocab)
        for capability in capabilities:
            number = int(str(capability["entity_id"]).split("-")[1])
            capability["entity_id"] = f"CAP-{app.capability_offset + number:06d}"
    by_tool = {str(c["body"]["tool_name"]): str(c["entity_id"]) for c in capabilities}

    folder = CATALOG_DIR / app.app_id
    authored: list[dict[str, Any]] = []
    translations: list[dict[str, Any]] = []
    for name in ENTITY_FILES:
        content = _resolve(_read(folder / f"{name}.yaml"), by_tool)
        authored += content.get("entities", [])
        translations += content.get("translations", [])

    relations = [
        _relation(e["entity_id"], "enforces_standard", e["body"]["std_entity"])
        for e in authored
        if e["kind"] == "rule" and e["body"].get("std_entity")
    ]
    relations += [
        _relation(e["entity_id"], "implements_goal", e["body"]["goal_entity"])
        for e in authored
        if e["kind"] == "method"
    ]
    return _Part(
        app_id=app.app_id,
        entities=[*variables, *capabilities, *authored],
        relations=relations,
        claims=list(_read(folder / "claims.yaml").get("claims", [])),
        translations=translations,
        manifest=manifest,
        vocab=vocab,
    )


def _bundle(release_id: str, parts: list[_Part]) -> dict[str, Any]:
    bundle: dict[str, Any] = {
        "release_id": release_id,
        "channel": "production",
        "capability_digest": parts[0].manifest["capability_digest"],
        "required_user_langs": ["es"],
        "entities": [e for part in parts for e in part.entities],
        "relations": [r for part in parts for r in part.relations],
        "claims": [c for part in parts for c in part.claims],
        "translations": [t for part in parts for t in part.translations],
    }
    documents, chunks = release_rows([part.app_id for part in parts])
    if documents:
        bundle["documents"], bundle["chunks"] = documents, chunks
    return bundle


def build_reference_bundle() -> tuple[dict[str, Any], dict[str, Any], StateVocabulary]:
    """The camera calibration reference release, its manifest and its vocabulary."""
    part = _load_application(APPLICATIONS[0])
    return _bundle("2026.12.13-m5-reference", [part]), part.manifest, part.vocab


def build_multiapp_bundle() -> tuple[dict[str, Any], StateVocabulary]:
    """The release of every application and their combined vocabulary."""
    parts = [_load_application(app) for app in APPLICATIONS]
    bundle = _bundle("2026.12.13-m9-multiapp", parts)
    bundle["glossary"] = default_m9_glossary().to_bundle_rows()
    vocab = StateVocabulary([part.vocab.require(name) for part in parts for name in part.vocab.names()])
    return bundle, vocab


def render(bundle: Mapping[str, Any]) -> str:
    return json.dumps(bundle, indent=2, ensure_ascii=False) + "\n"


def main() -> int:
    for name, bundle in (
        ("m5_reference_case", build_reference_bundle()[0]),
        ("m9_multiapp_bundle", build_multiapp_bundle()[0]),
    ):
        path = RELEASE_DIR / f"{name}.json"
        path.write_text(render(bundle), encoding="utf-8")
        print(f"Exported {path.name} ({len(bundle['entities'])} entities, {len(bundle['claims'])} claims)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
