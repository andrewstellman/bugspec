"""Central subprocess abstraction for upstream-pr-tool.

Implements all six disciplines from the design's "Subprocess management"
section:

  1. Streaming-to-disk + ring buffer (never `capture_output=True`)
  2. Per-command timeouts (Popen + threading.Timer)
  3. Env hardening for non-TTY (GH_PROMPT_DISABLED, GIT_TERMINAL_PROMPT,
     GIT_ASKPASS, SSH_ASKPASS, stdin=DEVNULL)
  4. Stderr captured separately (NOT subprocess.STDOUT)
  5. Working-directory discipline (every call sets cwd=<explicit>)
  6. Negative exit codes surfaced as timeout errors

All git/gh/test-runner wrappers go through `SubprocessRunner.run`.
"""

from __future__ import annotations

import os
import pathlib
import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass, field


# Env vars added to every subprocess to prevent interactive prompts that
# would hang batch / CI / non-TTY contexts.
HARDENED_ENV: dict[str, str] = {
    "GH_PROMPT_DISABLED": "1",
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_ASKPASS": "/bin/false",
    "SSH_ASKPASS": "/bin/false",
}


class SubprocessTimeoutError(Exception):
    """Raised when a subprocess exceeds its timeout."""


@dataclass
class RunResult:
    """Result of one `SubprocessRunner.run` call."""

    command: list[str]
    cwd: str
    exit_code: int
    duration_seconds: float
    stdout_log_path: pathlib.Path
    stderr_log_path: pathlib.Path
    stdout_tail: list[str] = field(default_factory=list)
    stderr_tail: list[str] = field(default_factory=list)
    timed_out: bool = False


def _tail_file(path: pathlib.Path, n: int) -> list[str]:
    """Return up to the last N non-empty-stripped lines of a text file.

    Used to populate the ring-buffer-style tail in `RunResult` after the
    subprocess completes. Streaming-to-disk + tail-at-end is simpler than
    threading two readers while the process runs, and gives the same answer
    for "last N lines" by construction.
    """
    if not path.is_file():
        return []
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            buf: deque[str] = deque(maxlen=n)
            for line in fh:
                buf.append(line.rstrip("\n"))
            return list(buf)
    except OSError:
        return []


class SubprocessRunner:
    """Hardened, log-capturing subprocess runner.

    Each call to `run` spawns a subprocess via `subprocess.Popen` with
    stdout and stderr redirected to separate log files in `log_dir`.
    A `threading.Timer` enforces the per-call timeout; on fire the
    process is killed and `timed_out=True` is recorded.
    """

    def __init__(
        self,
        log_dir: pathlib.Path,
        ring_buffer_lines: int = 200,
    ) -> None:
        self.log_dir = pathlib.Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.ring_buffer_lines = ring_buffer_lines

    def _build_env(self, extra_env: dict[str, str] | None) -> dict[str, str]:
        env = os.environ.copy()
        env.update(HARDENED_ENV)
        if extra_env:
            env.update(extra_env)
        return env

    def run(
        self,
        command: list[str],
        *,
        cwd: str,
        timeout_seconds: int,
        log_basename: str,
        extra_env: dict[str, str] | None = None,
    ) -> RunResult:
        """Run `command` in `cwd` with a hardened env and per-call timeout.

        - stdout/stderr stream to separate log files under `self.log_dir`,
          named `<log_basename>.stdout.log` / `<log_basename>.stderr.log`.
        - stdin is `DEVNULL` (no interactive input possible).
        - On timeout: the process is killed; `timed_out=True` and the
          exit code (negative SIGKILL or whatever Popen returns) is
          surfaced via the result (see "Exit code interpretation" below).
        """
        stdout_path = self.log_dir / f"{log_basename}.stdout.log"
        stderr_path = self.log_dir / f"{log_basename}.stderr.log"
        env = self._build_env(extra_env)
        timed_out = False

        start = time.monotonic()
        with stdout_path.open("wb") as out_fh, stderr_path.open("wb") as err_fh:
            proc = subprocess.Popen(
                command,
                cwd=cwd,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=out_fh,
                stderr=err_fh,
            )

            def _kill_on_timeout() -> None:
                nonlocal timed_out
                timed_out = True
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass

            timer = threading.Timer(timeout_seconds, _kill_on_timeout)
            timer.daemon = True
            timer.start()
            try:
                returncode = proc.wait()
            finally:
                timer.cancel()
        duration = time.monotonic() - start

        # Exit-code interpretation: negative codes (SIGKILL from our timer,
        # or any other signal-induced termination) get classified as timeouts
        # ONLY when we actually fired the timer. Otherwise, surface the raw
        # negative code for the caller to inspect.
        if timed_out:
            stdout_tail = _tail_file(stdout_path, self.ring_buffer_lines)
            stderr_tail = _tail_file(stderr_path, self.ring_buffer_lines)
            result = RunResult(
                command=command,
                cwd=cwd,
                exit_code=returncode,
                duration_seconds=duration,
                stdout_log_path=stdout_path,
                stderr_log_path=stderr_path,
                stdout_tail=stdout_tail,
                stderr_tail=stderr_tail,
                timed_out=True,
            )
            raise SubprocessTimeoutError(
                f"timed out after {timeout_seconds} seconds: "
                f"{' '.join(command)}"
            )

        stdout_tail = _tail_file(stdout_path, self.ring_buffer_lines)
        stderr_tail = _tail_file(stderr_path, self.ring_buffer_lines)
        return RunResult(
            command=command,
            cwd=cwd,
            exit_code=returncode,
            duration_seconds=duration,
            stdout_log_path=stdout_path,
            stderr_log_path=stderr_path,
            stdout_tail=stdout_tail,
            stderr_tail=stderr_tail,
            timed_out=False,
        )
