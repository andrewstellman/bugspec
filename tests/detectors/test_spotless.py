"""Tests for the spotless failure detector."""

from __future__ import annotations

from .conftest import find_parsed, load_fixture

NAME = "spotless"


def test_matches_failure_1() -> None:
    log = load_fixture(f"{NAME}_failure_1")
    parsed = find_parsed(log, NAME)
    assert parsed is not None
    assert any(".java" in p for p in parsed.file_paths)


def test_matches_failure_2() -> None:
    log = load_fixture(f"{NAME}_failure_2")
    parsed = find_parsed(log, NAME)
    assert parsed is not None


def test_rejects_unrelated_log() -> None:
    log = load_fixture(f"{NAME}_unrelated")
    parsed = find_parsed(log, NAME)
    assert parsed is None


def test_suggested_fix_mentions_spotless() -> None:
    log = load_fixture(f"{NAME}_failure_1")
    parsed = find_parsed(log, NAME)
    assert parsed is not None
    assert "spotless" in parsed.suggested_fix_command.lower()
