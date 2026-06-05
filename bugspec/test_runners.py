"""Test command abstraction.

Converts a `CommandSpec` (from `bugspec.spec`) plus a runtime
`SubprocessRunner` into a `VerificationResult` carrying both the raw
process result and the four boolean verification predicates (expected_exit,
literal/regex × stdout/stderr).

`run_test` shells the command via `/bin/sh -c <command-string>` so the
spec's `command: "mvn -pl gson test -Dtest=Foo -q -B"` shape works as
written. This is the only place the tool uses a shell — everything else
goes through `subprocess_runner` with argv lists.
"""

from __future__ import annotations

import pathlib
import re
from dataclasses import dataclass, field

from .spec import CommandSpec
from .subprocess_runner import RunResult, SubprocessRunner


@dataclass
class VerificationResult:
    """Result of running and verifying one test command."""

    command: str
    exit_code: int
    duration_seconds: float
    expected_exit_passed: bool
    stdout_match_passed: bool | None
    stderr_match_passed: bool | None
    stdout_tail: list[str] = field(default_factory=list)
    stderr_tail: list[str] = field(default_factory=list)
    log_path: pathlib.Path | None = None
    timed_out: bool = False

    @property
    def passed(self) -> bool:
        """Overall verification: expected_exit AND every configured matcher."""
        if not self.expected_exit_passed:
            return False
        if self.stdout_match_passed is False:
            return False
        if self.stderr_match_passed is False:
            return False
        return True


def _verify_expected_exit(expected: str | int, returncode: int) -> bool:
    if isinstance(expected, int) and not isinstance(expected, bool):
        return returncode == expected
    if expected == "zero":
        return returncode == 0
    if expected == "nonzero":
        return returncode != 0
    # spec validation should make this unreachable
    return False


def _verify_match(
    text: str,
    literal: str | None,
    regex: str | None,
) -> bool | None:
    """Return True/False if any matcher is configured, else None."""
    if literal is None and regex is None:
        return None
    if literal is not None and literal not in text:
        return False
    if regex is not None and not re.search(regex, text):
        return False
    return True


def run_test(
    runner: SubprocessRunner,
    test_spec: CommandSpec,
    *,
    cwd: str,
    log_basename: str,
) -> VerificationResult:
    """Execute `test_spec.command` and verify exit code + matchers."""
    cmd = ["/bin/sh", "-c", test_spec.command]
    try:
        run_result: RunResult = runner.run(
            cmd,
            cwd=cwd,
            timeout_seconds=test_spec.timeout_seconds,
            log_basename=log_basename,
        )
        timed_out = False
    except Exception:
        # SubprocessTimeoutError or other — synthesize a failure result.
        timed_out = True
        return VerificationResult(
            command=test_spec.command,
            exit_code=-1,
            duration_seconds=float(test_spec.timeout_seconds),
            expected_exit_passed=False,
            stdout_match_passed=None,
            stderr_match_passed=None,
            stdout_tail=[],
            stderr_tail=[f"timed out after {test_spec.timeout_seconds} seconds"],
            log_path=None,
            timed_out=True,
        )

    stdout_text = "\n".join(run_result.stdout_tail)
    stderr_text = "\n".join(run_result.stderr_tail)
    return VerificationResult(
        command=test_spec.command,
        exit_code=run_result.exit_code,
        duration_seconds=run_result.duration_seconds,
        expected_exit_passed=_verify_expected_exit(
            test_spec.expected_exit, run_result.exit_code
        ),
        stdout_match_passed=_verify_match(
            stdout_text,
            test_spec.expected_stdout_match,
            test_spec.expected_stdout_match_regex,
        ),
        stderr_match_passed=_verify_match(
            stderr_text,
            test_spec.expected_stderr_match,
            test_spec.expected_stderr_match_regex,
        ),
        stdout_tail=run_result.stdout_tail,
        stderr_tail=run_result.stderr_tail,
        log_path=run_result.stdout_log_path,
        timed_out=timed_out,
    )
