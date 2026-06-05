"""Unit tests for bugspec.test_runners."""

from __future__ import annotations

import pathlib

import pytest

from bugspec.spec import CommandSpec
from bugspec.subprocess_runner import SubprocessRunner
from bugspec.test_runners import (
    VerificationResult,
    _verify_expected_exit,
    _verify_match,
    run_test,
)


@pytest.fixture
def runner(tmp_path: pathlib.Path) -> SubprocessRunner:
    return SubprocessRunner(log_dir=tmp_path / "logs")


def test_verify_expected_exit_zero() -> None:
    assert _verify_expected_exit("zero", 0) is True
    assert _verify_expected_exit("zero", 1) is False


def test_verify_expected_exit_nonzero() -> None:
    assert _verify_expected_exit("nonzero", 7) is True
    assert _verify_expected_exit("nonzero", 0) is False


def test_verify_expected_exit_int() -> None:
    assert _verify_expected_exit(137, 137) is True
    assert _verify_expected_exit(137, 1) is False


def test_verify_match_returns_none_when_no_matchers() -> None:
    assert _verify_match("any", None, None) is None


def test_verify_match_literal_pass() -> None:
    assert _verify_match("Tests run: 5", "Tests run", None) is True


def test_verify_match_literal_fail() -> None:
    assert _verify_match("Build OK", "Tests run", None) is False


def test_verify_match_regex_pass() -> None:
    assert _verify_match("Tests run: 5", None, r"Tests run: [1-9]") is True


def test_verify_match_regex_fail() -> None:
    assert _verify_match("Tests run: 0", None, r"Tests run: [1-9]") is False


def test_verify_match_both_must_pass() -> None:
    # literal passes, regex fails
    assert (
        _verify_match("Tests run: 0", "Tests run", r"Tests run: [1-9]")
        is False
    )


def test_run_test_happy_path_zero(runner, tmp_path) -> None:
    spec = CommandSpec(
        command="echo hello",
        expected_exit="zero",
        timeout_seconds=10,
    )
    tv = run_test(runner, spec, cwd=str(tmp_path), log_basename="t-rt-1")
    assert tv.passed is True
    assert tv.expected_exit_passed is True
    assert tv.stdout_match_passed is None
    assert tv.stderr_match_passed is None
    assert tv.exit_code == 0


def test_run_test_nonzero_expected_passes_on_failure(runner, tmp_path) -> None:
    spec = CommandSpec(
        command="exit 3",
        expected_exit="nonzero",
        timeout_seconds=10,
    )
    tv = run_test(runner, spec, cwd=str(tmp_path), log_basename="t-rt-2")
    assert tv.passed is True
    assert tv.exit_code == 3


def test_run_test_matcher_failure_marks_failed(runner, tmp_path) -> None:
    spec = CommandSpec(
        command="echo no-tests-here",
        expected_exit="zero",
        expected_stdout_match="Tests run: 1",
        timeout_seconds=10,
    )
    tv = run_test(runner, spec, cwd=str(tmp_path), log_basename="t-rt-3")
    assert tv.expected_exit_passed is True
    assert tv.stdout_match_passed is False
    assert tv.passed is False


def test_run_test_regex_matcher_pass(runner, tmp_path) -> None:
    spec = CommandSpec(
        command="echo 'Tests run: 7'",
        expected_exit="zero",
        expected_stdout_match_regex=r"Tests run: [1-9]",
        timeout_seconds=10,
    )
    tv = run_test(runner, spec, cwd=str(tmp_path), log_basename="t-rt-4")
    assert tv.passed is True
    assert tv.stdout_match_passed is True


def test_run_test_timeout_marks_failed(runner, tmp_path) -> None:
    spec = CommandSpec(
        command="sleep 10",
        expected_exit="zero",
        timeout_seconds=1,
    )
    tv = run_test(runner, spec, cwd=str(tmp_path), log_basename="t-rt-5")
    assert tv.timed_out is True
    assert tv.passed is False


def test_test_verification_result_passed_property() -> None:
    tv = VerificationResult(
        command="x",
        exit_code=0,
        duration_seconds=0.1,
        expected_exit_passed=True,
        stdout_match_passed=True,
        stderr_match_passed=True,
    )
    assert tv.passed is True
    tv2 = VerificationResult(
        command="x",
        exit_code=0,
        duration_seconds=0.1,
        expected_exit_passed=True,
        stdout_match_passed=False,
        stderr_match_passed=None,
    )
    assert tv2.passed is False
