"""Sync runtime package, vocabularies, releases, schemas, and migrations into server/app_src/."""

from __future__ import annotations

import shutil
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
APP_SRC = REPO_ROOT / "server" / "app_src"


def _copy_tree(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(
        src,
        dst,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".mypy_cache", ".pytest_cache"),
    )


def sync_server_context() -> None:
    if APP_SRC.exists():
        shutil.rmtree(APP_SRC)
    APP_SRC.mkdir(parents=True, exist_ok=True)

    _copy_tree(REPO_ROOT / "src", APP_SRC / "src")
    _copy_tree(REPO_ROOT / "db", APP_SRC / "db")
    _copy_tree(REPO_ROOT / "schemas", APP_SRC / "schemas")
    _copy_tree(REPO_ROOT / "knowledge" / "vocabularies", APP_SRC / "knowledge" / "vocabularies")
    _copy_tree(REPO_ROOT / "knowledge" / "releases", APP_SRC / "knowledge" / "releases")
    shutil.copy2(REPO_ROOT / "pyproject.toml", APP_SRC / "pyproject.toml")
    print(f"Synced self-contained Coolify context to {APP_SRC}")


if __name__ == "__main__":
    sync_server_context()
