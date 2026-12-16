"""Regression tests: publishing must work on Windows and without the ``distill`` extra."""

from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from metron_csk.store.migrate import MigrationChecksumError, apply_migrations

ROOT = Path(__file__).resolve().parents[1]


def test_studio_imports_without_the_distill_extra() -> None:
    # A None entry in sys.modules makes the import fail, whether or not the package is installed.
    code = (
        "import sys\n"
        f"sys.path.insert(0, {str(ROOT / 'src')!r})\n"
        "sys.modules['pint'] = None\n"
        "sys.modules['pymupdf'] = None\n"
        "import metron_csk.studio.__main__\n"
    )
    run = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True)
    assert run.returncode == 0, run.stderr


def _connection_recording(filename: str, checksum: str) -> Any:
    conn = MagicMock()
    cursor = conn.cursor.return_value.__enter__.return_value
    cursor.execute.return_value.fetchall.return_value = [(filename, checksum)]
    conn.transaction.return_value.__exit__.return_value = False
    conn.cursor.return_value.__exit__.return_value = False
    return conn


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


LF = b"SELECT 1;\nSELECT 2;\n"
CRLF = LF.replace(b"\n", b"\r\n")


@pytest.mark.parametrize("on_disk", [LF, CRLF], ids=["disk-lf", "disk-crlf"])
@pytest.mark.parametrize("applied_from", [LF, CRLF], ids=["recorded-lf", "recorded-crlf"])
def test_applied_migration_is_recognised_with_either_line_ending(
    tmp_path: Path, on_disk: bytes, applied_from: bytes
) -> None:
    (tmp_path / "001_x.sql").write_bytes(on_disk)
    conn = _connection_recording("001_x.sql", _sha256(applied_from))
    assert apply_migrations(conn, tmp_path) == []


def test_edited_migration_is_still_rejected(tmp_path: Path) -> None:
    (tmp_path / "001_x.sql").write_bytes(b"SELECT 1;\r\nSELECT 3;\r\n")
    conn = _connection_recording("001_x.sql", _sha256(LF))
    with pytest.raises(MigrationChecksumError):
        apply_migrations(conn, tmp_path)


def test_new_migration_is_recorded_independently_of_the_checkout(tmp_path: Path) -> None:
    (tmp_path / "002_y.sql").write_bytes(CRLF)
    conn = _connection_recording("001_x.sql", "unrelated")
    assert apply_migrations(conn, tmp_path) == ["002_y.sql"]
    cursor = conn.cursor.return_value.__enter__.return_value
    assert cursor.execute.call_args.args[1] == ("002_y.sql", _sha256(LF))
