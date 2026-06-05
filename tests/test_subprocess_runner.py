"""Unit tests for bugspec.subprocess_runner.

Coverage target per design acceptance criterion #6: >=80% line coverage.

These tests use REAL subprocesses against `python3 -c '<inline>'` commands —
that's cleaner than mock-patching `subprocess.Popen` and exercises the actual
streaming / timeout / env-hardening / DEVNULL / ring-buffer behavior.
"""

from __future__ import annotations

import pathlib
import sys

import pytest

from bugspec.subprocess_runner import (
    HARDENED_ENV,
    RunResult,
    SubprocessRunner,
    SubprocessTimeoutError,
    _tail_file,
)


PYTHON = sys.executable


@pytest.fixture
def runner(tmp_path: pathlib.Path) -> SubprocessRunner:
    return SubprocessRunner(log_dir=tmp_path / "logs", ring_buffer_lines=200)


def test_run_success_captures_stdout_stderr_separately(
    runner: SubprocessRunner, tmp_path: pathlib.Path
) -> None:
    result = runner.run(
        [
            PYTHON,
            "-c",
            "import sys; sys.stdout.write('hello-out\\n'); sys.stderr.write('hello-err\\n')",
        ],
        cwd=str(tmp_path),
        timeout_seconds=10,
        log_basename="t1",
    )
    assert result.exit_code == 0
    assert result.timed_out is False
    assert "hello-out" in "\n".join(result.stdout_tail)
    assert "hello-err" in "\n".join(result.stderr_tail)
    # Logs are separate files
    assert result.stdout_log_path.exists()
    assert result.stderr_log_path.exists()
    assert result.stdout_log_path != result.stderr_log_path
    assert "hello-out" in result.stdout_log_path.read_text()
    assert "hello-err" in result.stderr_log_path.read_text()


def test_run_failed_command_surfaces_nonzero_exit(
    runner: SubprocessRunner, tmp_path: pathlib.Path
) -> None:
    result = runner.run(
        [PYTHON, "-c", "import sys; sys.exit(7)"],
        cwd=str(tmp_path),
        timeout_seconds=10,
        log_basename="t2",
    )
    assert result.exit_code == 7
    assert result.timed_out is False


def test_run_timeout_raises_timeout_error(
    runner: SubprocessRunner, tmp_path: pathlib.Path
) -> None:
    with pytest.raises(SubprocessTimeoutError) as exc_info:
        runner.run(
            [PYTHON, "-c", "import time; time.sleep(10)"],
            cwd=str(tmp_path),
            timeout_seconds=1,
            log_basename="t3",
        )
    assert "timed out after 1 seconds" in str(exc_info.value)


def test_env_hardening_visible_to_subprocess(
    runner: SubprocessRunner, tmp_path: pathlib.Path
) -> None:
    """Spawned process MUST see all four hardened env vars."""
    snippet = (
        "import os; "
        "print(os.environ.get('GH_PROMPT_DISABLED', 'MISSING')); "
        "print(os.environ.get('GIT_TERMINAL_PROMPT', 'MISSING')); "
        "print(os.environ.get('GIT_ASKPASS', 'MISSING')); "
        "print(os.environ.get('SSH_ASKPASS', 'MISSING'))"
    )
    result = runner.run(
        [PYTHON, "-c", snippet],
        cwd=str(tmp_path),
        timeout_seconds=10,
        log_basename="t-env",
    )
    assert result.exit_code == 0
    out = "\n".join(result.stdout_tail)
    assert "1" in out  # GH_PROMPT_DISABLED=1
    assert "0" in out  # GIT_TERMINAL_PROMPT=0
    assert "/bin/false" in out  # ASKPASS pair
    # All four hardened vars are documented in HARDENED_ENV
    assert set(HARDENED_ENV.keys()) == {
        "GH_PROMPT_DISABLED",
        "GIT_TERMINAL_PROMPT",
        "GIT_ASKPASS",
        "SSH_ASKPASS",
    }


def test_extra_env_overrides_and_extends(
    runner: SubprocessRunner, tmp_path: pathlib.Path
) -> None:
    snippet = "import os; print(os.environ.get('CUSTOM_VAR', 'MISSING'))"
    result = runner.run(
        [PYTHON, "-c", snippet],
        cwd=str(tmp_path),
        timeout_seconds=10,
        log_basename="t-extra-env",
        extra_env={"CUSTOM_VAR": "custom-value"},
    )
    assert result.exit_code == 0
    assert "custom-value" in "\n".join(result.stdout_tail)


def test_stdin_is_devnull(
    runner: SubprocessRunner, tmp_path: pathlib.Path
) -> None:
    """Spawning a process that reads stdin should NOT hang — gets empty input."""
    snippet = "import sys; data = sys.stdin.read(); print(f'got:{data!r}')"
    result = runner.run(
        [PYTHON, "-c", snippet],
        cwd=str(tmp_path),
        timeout_seconds=5,
        log_basename="t-stdin",
    )
    assert result.exit_code == 0
    assert "got:''" in "\n".join(result.stdout_tail)


def test_ring_buffer_keeps_only_last_n_lines(tmp_path: pathlib.Path) -> None:
    """The ring buffer caps stdout_tail at ring_buffer_lines."""
    r = SubprocessRunner(log_dir=tmp_path / "logs", ring_buffer_lines=10)
    snippet = "import sys\nfor i in range(100):\n    print(f'line-{i}')\n"
    result = r.run(
        [PYTHON, "-c", snippet],
        cwd=str(tmp_path),
        timeout_seconds=10,
        log_basename="t-ring",
    )
    assert result.exit_code == 0
    assert len(result.stdout_tail) == 10
    # last 10 lines are line-90 .. line-99
    assert result.stdout_tail[0] == "line-90"
    assert result.stdout_tail[-1] == "line-99"
    # But the full log file is on disk
    full = result.stdout_log_path.read_text().splitlines()
    assert len(full) == 100


def test_working_directory_is_explicit(
    runner: SubprocessRunner, tmp_path: pathlib.Path
) -> None:
    """The cwd= argument is honored: subprocess.Popen-level discipline."""
    (tmp_path / "marker.txt").write_text("here")
    snippet = "import os; print(os.path.isfile('marker.txt'))"
    result = runner.run(
        [PYTHON, "-c", snippet],
        cwd=str(tmp_path),
        timeout_seconds=10,
        log_basename="t-cwd",
    )
    assert result.exit_code == 0
    assert "True" in "\n".join(result.stdout_tail)


def test_log_dir_is_created_if_missing(tmp_path: pathlib.Path) -> None:
    nested = tmp_path / "deep" / "nested" / "logs"
    assert not nested.exists()
    r = SubprocessRunner(log_dir=nested)
    assert nested.exists()


def test_tail_file_returns_empty_for_missing_file(tmp_path: pathlib.Path) -> None:
    assert _tail_file(tmp_path / "nonexistent", 10) == []


def test_run_result_dataclass_round_trip() -> None:
    r = RunResult(
        command=["echo"],
        cwd="/tmp",
        exit_code=0,
        duration_seconds=0.1,
        stdout_log_path=pathlib.Path("/tmp/x.out"),
        stderr_log_path=pathlib.Path("/tmp/x.err"),
    )
    assert r.stdout_tail == []
    assert r.timed_out is False
