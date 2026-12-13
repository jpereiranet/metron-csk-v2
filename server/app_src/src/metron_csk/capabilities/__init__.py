"""MCP manifest ingestion, coverage checks, versioning, and state vocabulary (milestone M3)."""

from metron_csk.capabilities.coverage import (
    CoverageReport,
    SignatureMismatch,
    check_app_version_compatibility,
    check_manifest_coverage,
)
from metron_csk.capabilities.manifest import (
    build_manifest_from_descriptors,
    compute_capability_digest,
    ingest_manifest,
    validate_manifest,
)
from metron_csk.capabilities.versioning import SemVer, is_version_compatible, parse_semver
from metron_csk.capabilities.vocab_loader import load_vocabulary_yaml

__all__ = [
    "CoverageReport",
    "SemVer",
    "SignatureMismatch",
    "build_manifest_from_descriptors",
    "check_app_version_compatibility",
    "check_manifest_coverage",
    "compute_capability_digest",
    "ingest_manifest",
    "is_version_compatible",
    "load_vocabulary_yaml",
    "parse_semver",
    "validate_manifest",
]
