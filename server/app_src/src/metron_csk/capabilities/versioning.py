"""SemVer parsing and app_version_range compatibility checks (milestone M3)."""

from __future__ import annotations

import re
from dataclasses import dataclass

_SEMVER_RE = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$"
)
_CLAUSE_RE = re.compile(r"^(==|!=|>=|<=|>|<|\^|~=|~)?\s*(.+)$")


@dataclass(frozen=True, order=True, slots=True)
class SemVer:
    """Semantic version tuple with pre-release ordering."""

    major: int
    minor: int
    patch: int
    is_stable: bool = True
    pre: tuple[tuple[int, int | str], ...] = ()

    @property
    def core(self) -> tuple[int, int, int]:
        return (self.major, self.minor, self.patch)


def parse_semver(raw: str) -> SemVer:
    """Parse a strict X.Y.Z[-pre][+build] semantic version string."""
    match = _SEMVER_RE.match(raw.strip())
    if match is None:
        raise ValueError(f"Invalid semantic version {raw!r}")
    major, minor, patch = int(match.group(1)), int(match.group(2)), int(match.group(3))
    pre_raw = match.group(4)
    if not pre_raw:
        return SemVer(major=major, minor=minor, patch=patch, is_stable=True, pre=())
    parts: list[tuple[int, int | str]] = []
    for tok in pre_raw.split("."):
        if tok.isdigit():
            parts.append((0, int(tok)))
        else:
            parts.append((1, tok))
    return SemVer(major=major, minor=minor, patch=patch, is_stable=False, pre=tuple(parts))


def _caret_bounds(base: SemVer) -> tuple[SemVer, SemVer]:
    if base.major > 0:
        upper = SemVer(base.major + 1, 0, 0)
    elif base.minor > 0:
        upper = SemVer(0, base.minor + 1, 0)
    else:
        upper = SemVer(0, 0, base.patch + 1)
    return base, upper


def _tilde_bounds(base: SemVer) -> tuple[SemVer, SemVer]:
    return base, SemVer(base.major, base.minor + 1, 0)


def is_version_compatible(app_version: str, app_version_range: str) -> bool:
    """Return True if app_version satisfies every constraint in app_version_range."""
    target = parse_semver(app_version)
    raw_range = app_version_range.strip()
    if not raw_range:
        raise ValueError("app_version_range cannot be empty")
    if raw_range == "*":
        return True

    clauses = [c.strip() for c in re.split(r"[\s,]+", raw_range) if c.strip()]
    for clause in clauses:
        if clause == "*":
            continue
        match = _CLAUSE_RE.match(clause)
        if match is None:
            raise ValueError(f"Malformed version constraint {clause!r}")
        op = match.group(1) or "=="
        bound = parse_semver(match.group(2))

        if op == "==":
            if target != bound:
                return False
        elif op == "!=":
            if target == bound:
                return False
        elif op == ">=":
            if target < bound:
                return False
        elif op == "<=":
            if target > bound:
                return False
        elif op == ">":
            if target <= bound:
                return False
        elif op == "<":
            if target >= bound:
                return False
        elif op == "^":
            lo, hi = _caret_bounds(bound)
            if not (lo <= target < hi):
                return False
        elif op in ("~", "~="):
            lo, hi = _tilde_bounds(bound)
            if not (lo <= target < hi):
                return False
        else:
            raise ValueError(f"Unsupported version operator {op!r}")
    return True
