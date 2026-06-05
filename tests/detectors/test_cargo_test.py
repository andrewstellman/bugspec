"""Tests for the cargo-test failure detector."""

from __future__ import annotations

from .conftest import find_parsed, load_fixture

NAME = "cargo-test"
FIXTURE_STEM = "cargo_test"


def test_matches_failure_1() -> None:
    log = load_fixture(f"{FIXTURE_STEM}_failure_1")
    parsed = find_parsed(log, NAME)
    assert parsed is not None


def test_matches_failure_2() -> None:
    log = load_fixture(f"{FIXTURE_STEM}_failure_2")
    parsed = find_parsed(log, NAME)
    assert parsed is not None


def test_rejects_unrelated_log() -> None:
    log = load_fixture(f"{FIXTURE_STEM}_unrelated")
    parsed = find_parsed(log, NAME)
    assert parsed is None


def test_suggested_fix_mentions_runner() -> None:
    log = load_fixture(f"{FIXTURE_STEM}_failure_1")
    parsed = find_parsed(log, NAME)
    assert parsed is not None
    assert 'cargo test' in parsed.suggested_fix_command.lower()
