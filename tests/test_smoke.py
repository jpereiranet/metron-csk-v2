"""Smoke test: the package imports and every planned subpackage exists."""

import importlib

import pytest

import metron_csk

SUBPACKAGES = ["logic", "store", "capabilities", "distill", "mining", "i18n", "engine", "api", "mcp"]


def test_version_is_defined() -> None:
    assert metron_csk.__version__


@pytest.mark.parametrize("name", SUBPACKAGES)
def test_subpackage_imports(name: str) -> None:
    assert importlib.import_module(f"metron_csk.{name}")
