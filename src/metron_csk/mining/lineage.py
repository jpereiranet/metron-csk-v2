"""Chain evidence packages of several tools into one process by the SHA-256 of their files.

Two runs are linked when one wrote a file and the other read, later, a file with the same content. Names
and folders play no part: a copied or renamed file still links, a file edited in between does not.
The runs of one flow may overlap (two applications open at once), so the steps are ordered by their own
start time, not run by run. The comparison of times assumes the runs were recorded with the same clock.

Pure apart from reading files: no clock, no network.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from metron_csk.mining.evidence import (
    CONSOLE,
    EvidenceError,
    EvidencePackage,
    read_evidence_package,
)

# The content every empty file has: it says nothing about where a file came from.
_EMPTY_SHA256 = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


@dataclass(frozen=True, slots=True)
class FileLink:
    """``consumer`` read the file ``producer`` wrote."""

    sha256: str
    name: str
    producer: str
    consumer: str


@dataclass(frozen=True, slots=True)
class ProcessFlow:
    flow_id: str
    runs: tuple[EvidencePackage, ...]
    links: tuple[FileLink, ...]

    @property
    def applications(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(run.application for run in self.runs))

    @property
    def verified(self) -> bool:
        return all(run.verified for run in self.runs)

    def events(self) -> list[dict[str, Any]]:
        """The steps of every run as one session, in the form ``ingest_trace_events`` reads."""
        steps = [(run, event) for run in self.runs for event in run.events]
        steps.sort(key=lambda s: (s[1]["extensions"]["csk_m7"]["timestamp"], int(s[1]["sequence"])))
        merged: list[dict[str, Any]] = []
        for sequence, (run, event) in enumerate(steps, 1):
            extensions = dict(event["extensions"]["csk_m7"])
            extensions.update(run_id=run.run_id, application=run.application)
            merged.append(
                {
                    **event,
                    "sequence": sequence,
                    "session_id": self.flow_id,
                    "extensions": {"csk_m7": extensions},
                }
            )
        return merged


def find_packages(paths: Iterable[Path]) -> tuple[list[EvidencePackage], list[str]]:
    """Read every package at or under ``paths``; return them and what could not be read.

    An application keeps both the run folder and the packages exported from it. One run is read once,
    from its verified copy when there is one, and from the most complete otherwise.
    """
    directories: dict[Path, None] = {}
    issues: list[str] = []
    for path in paths:
        found = sorted(p.parent.resolve() for p in path.rglob(CONSOLE))
        if not found:
            issues.append(f"{path}: no evidence package here")
        directories.update(dict.fromkeys(found))

    runs: dict[str, EvidencePackage] = {}
    for directory in directories:
        try:
            package = read_evidence_package(directory)
        except (EvidenceError, OSError, UnicodeDecodeError) as exc:
            issues.append(f"{directory}: {exc}")
            continue
        known = runs.get(package.run_id)
        if known is None or _completeness(package) > _completeness(known):
            runs[package.run_id] = package
    return list(runs.values()), issues


def _completeness(package: EvidencePackage) -> tuple[bool, int, int]:
    return package.verified, len(package.files), len(package.events)


def _links(runs: Sequence[EvidencePackage]) -> list[FileLink]:
    written: dict[str, list[tuple[int, str]]] = {}
    for run in runs:
        for file in run.files:
            if file["role"] == "output" and file["sha256"] != _EMPTY_SHA256:
                written.setdefault(file["sha256"], []).append((file["time_ns"], run.run_id))

    links: dict[tuple[str, str, str], FileLink] = {}
    for run in runs:
        for file in run.files:
            if file["role"] != "input":
                continue
            # The same content written twice: the reader got the latest one there was.
            earlier = [
                (time, producer)
                for time, producer in written.get(file["sha256"], [])
                if time <= file["time_ns"]
            ]
            if not earlier:
                continue
            producer = max(earlier)[1]
            if producer == run.run_id:
                continue
            key = (producer, run.run_id, file["sha256"])
            links.setdefault(key, FileLink(file["sha256"], file["name"], producer, run.run_id))
    return list(links.values())


def chain_runs(packages: Sequence[EvidencePackage]) -> list[ProcessFlow]:
    """Group the runs that share a produced file; a run linked to none is a flow of its own."""
    runs = sorted(packages, key=lambda p: (p.started_ns, p.run_id))
    links = _links(runs)
    group = {run.run_id: run.run_id for run in runs}

    def root(run_id: str) -> str:
        while group[run_id] != run_id:
            run_id = group[run_id]
        return run_id

    for link in links:
        group[root(link.consumer)] = root(link.producer)

    members: dict[str, list[EvidencePackage]] = {}
    for run in runs:
        members.setdefault(root(run.run_id), []).append(run)

    flows = []
    for group_runs in members.values():
        ids = {run.run_id for run in group_runs}
        flows.append(
            ProcessFlow(
                # Named after its earliest run, so adding later runs does not rename it.
                flow_id=f"flow:{group_runs[0].run_id}",
                runs=tuple(group_runs),
                links=tuple(link for link in links if link.producer in ids),
            )
        )
    return flows
