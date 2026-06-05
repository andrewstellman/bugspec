"""Tests for bugspec.progress.

Coverage floor: 80% (per design v2 update for v195).

These tests capture rich console output via `record=True` and inspect
the rendered text. They cover:

  - Per-step lifecycle (start / tick / ok / fail / skipped)
  - Spec headers + completion lines (with and without dry-run tag)
  - Batch headers + summary
  - Dry-run step rendering uses the same Progress layer as real-run
  - Quiet mode suppresses progress (but preserves final outcome)
  - The progress_ticker context manager fires ticks on slow work
"""

from __future__ import annotations

import io
import time

import pytest
from rich.console import Console

from bugspec.progress import Progress, progress_ticker


def _console() -> Console:
    """Return a Console that captures output to an in-memory buffer."""
    return Console(file=io.StringIO(), width=200, force_terminal=False)


def _output(console: Console) -> str:
    """Return whatever has been written to the console's StringIO file."""
    return console.file.getvalue()


# --- Per-step lifecycle ------------------------------------------------------


def test_step_start_prints_step_marker() -> None:
    """`step_start` emits `[N/total] name` with a dot leader."""
    c = _console()
    p = Progress(console=c, total_steps=17)
    p.step_start(1, "validate_spec")
    out = _output(c)
    assert "[1/17]" in out
    assert "validate_spec" in out
    assert "." in out  # dot leader


def test_step_ok_prints_summary() -> None:
    """`step_ok(summary)` ends the line with OK + parenthesized summary."""
    c = _console()
    p = Progress(console=c)
    p.step_start(2, "auth_check")
    p.step_ok("logged in as andrewstellman")
    out = _output(c)
    assert "OK" in out
    assert "logged in as andrewstellman" in out


def test_step_ok_without_summary_still_prints_ok() -> None:
    """`step_ok()` with no summary still emits OK."""
    c = _console()
    p = Progress(console=c)
    p.step_start(3, "sync_base_branch")
    p.step_ok()
    out = _output(c)
    assert "OK" in out


def test_step_fail_prints_log_path() -> None:
    """`step_fail(reason, log_path)` emits reason + a log: <path> line."""
    c = _console()
    p = Progress(console=c)
    p.step_start(10, "red_test")
    p.step_fail("verification failed", log_path="/tmp/step10.stdout.log")
    out = _output(c)
    assert "FAIL" in out
    assert "verification failed" in out
    assert "/tmp/step10.stdout.log" in out


def test_step_fail_without_log_path_omits_log_line() -> None:
    """When log_path is None, no extra `log:` line is emitted."""
    c = _console()
    p = Progress(console=c)
    p.step_start(2, "auth_check")
    p.step_fail("not authenticated")
    out = _output(c)
    assert "FAIL" in out
    assert "not authenticated" in out
    assert "log:" not in out


def test_step_skipped_prints_reason() -> None:
    """`step_skipped(reason)` emits SKIPPED + the reason."""
    c = _console()
    p = Progress(console=c)
    p.step_start(4, "fork_or_locate")
    p.step_skipped("--no-fork")
    out = _output(c)
    assert "SKIPPED" in out
    assert "--no-fork" in out


def test_step_tick_during_long_step() -> None:
    """`step_tick(elapsed)` emits a running marker between start and ok."""
    c = _console()
    p = Progress(console=c)
    p.step_start(10, "red_test")
    p.step_tick(30.0)
    p.step_tick(58.0)
    p.step_ok("exit=1")
    out = _output(c)
    assert "running" in out
    assert "30s" in out
    assert "58s" in out
    assert "OK" in out


def test_step_tick_first_call_opens_bracket() -> None:
    """First tick opens the [running ...] bracket; ok/fail closes it."""
    c = _console()
    p = Progress(console=c)
    p.step_start(13, "green_test")
    p.step_tick(30.0)
    p.step_ok()
    out = _output(c)
    # Bracket opens then closes — `]` should appear after `running`.
    running_idx = out.index("running")
    close_idx = out.index("]", running_idx)
    assert close_idx > running_idx


# --- Spec headers / completion ----------------------------------------------


def test_spec_header_with_target_info() -> None:
    """`spec_header` prints bug_id, title, and target on separate lines."""
    c = _console()
    p = Progress(console=c)
    p.spec_header(
        "BUG-001",
        "JsonTreeWriter accepts BigDecimal",
        "google/gson:main  (fork: andrewstellman:qpb/bug-001-...)",
    )
    out = _output(c)
    assert "BUG-001" in out
    assert "JsonTreeWriter" in out
    assert "google/gson:main" in out
    assert "andrewstellman" in out


def test_spec_header_dry_run_tag() -> None:
    """`dry_run=True` adds a `[Dry-run]` tag in the banner."""
    c = _console()
    p = Progress(console=c)
    p.spec_header("BUG-001", "Title", "g/r:main", dry_run=True)
    out = _output(c)
    assert "BUG-001" in out
    assert "Dry-run" in out


def test_spec_complete_prints_status() -> None:
    """`spec_complete` prints `Status: <status>` and next-steps paths."""
    c = _console()
    p = Progress(console=c)
    p.spec_complete(
        "SHIPPED",
        next_steps=["PR: https://github.com/g/r/pull/1"],
    )
    out = _output(c)
    assert "SHIPPED" in out
    assert "https://github.com/g/r/pull/1" in out


def test_spec_complete_failed_status_in_red() -> None:
    """FAILED status is rendered (substring check only — color is style)."""
    c = _console()
    p = Progress(console=c)
    p.spec_complete("FAILED")
    out = _output(c)
    assert "FAILED" in out


# --- Batch headers / summary -------------------------------------------------


def test_batch_header_with_spec_count() -> None:
    """`batch_header(N)` mentions the spec count."""
    c = _console()
    p = Progress(console=c)
    p.batch_header(4)
    out = _output(c)
    assert "4" in out


def test_batch_summary_with_totals() -> None:
    """`batch_summary` prints SHIPPED/FAILED/SKIPPED/ABORTED counts."""
    c = _console()
    p = Progress(console=c)
    p.batch_summary(
        {"total": 4, "shipped": 2, "failed": 1, "skipped": 1, "aborted": 0}
    )
    out = _output(c)
    assert "2 SHIPPED" in out
    assert "1 FAILED" in out
    assert "1 SKIPPED" in out
    assert "0 ABORTED" in out


def test_batch_summary_infers_total_from_components() -> None:
    """`batch_summary` derives total when caller omits it."""
    c = _console()
    p = Progress(console=c)
    p.batch_summary({"shipped": 3, "failed": 0, "skipped": 1, "aborted": 0})
    out = _output(c)
    assert "4 specs processed" in out


# --- Quiet mode --------------------------------------------------------------


def test_quiet_flag_suppresses_progress() -> None:
    """In quiet mode, step/spec/batch headers + step_ok are silenced."""
    c = _console()
    p = Progress(console=c, quiet=True)
    p.spec_header("BUG-1", "t", "g/r:main")
    p.step_start(1, "validate_spec")
    p.step_ok("clean")
    p.step_tick(30.0)
    p.step_skipped("--no-fork")
    p.batch_header(2)
    out = _output(c)
    assert out == ""


def test_quiet_flag_still_emits_spec_complete() -> None:
    """Even in quiet mode, the final status line is emitted."""
    c = _console()
    p = Progress(console=c, quiet=True)
    p.spec_complete("SHIPPED")
    out = _output(c)
    assert "SHIPPED" in out


def test_quiet_flag_still_emits_batch_summary() -> None:
    """Even in quiet mode, the final batch summary is emitted."""
    c = _console()
    p = Progress(console=c, quiet=True)
    p.batch_summary(
        {"total": 2, "shipped": 2, "failed": 0, "skipped": 0, "aborted": 0}
    )
    out = _output(c)
    assert "Batch complete" in out


def test_quiet_flag_still_emits_step_fail() -> None:
    """step_fail emits even in quiet mode — operators need to see failures."""
    c = _console()
    p = Progress(console=c, quiet=True)
    p.step_start(10, "red_test")
    p.step_fail("verification failed", log_path="/tmp/x.log")
    out = _output(c)
    assert "FAIL" in out
    assert "/tmp/x.log" in out


# --- Dry-run rendering -------------------------------------------------------


def test_dry_run_uses_progress_layer_consistently() -> None:
    """Dry-run step lines share the same `[N/T] name ...` shape as real runs."""
    c = _console()
    p = Progress(console=c)
    p.step_start(1, "validate_spec")
    p.step_ok()
    p.dry_run_step(2, "auth_check", "gh auth status")
    out = _output(c)
    # Same [N/17] step marker layout for both real and dry-run lines.
    assert "[1/15] validate_spec" in out
    assert "[2/15] auth_check" in out
    assert "dry-run" in out
    assert "gh auth status" in out


def test_dry_run_step_uses_total_step_count() -> None:
    """Custom total_steps is honored in dry_run_step output."""
    c = _console()
    p = Progress(console=c, total_steps=10)
    p.dry_run_step(5, "foo", "bar")
    out = _output(c)
    assert "[5/10]" in out


# --- Ticker helper -----------------------------------------------------------


def test_progress_ticker_emits_at_interval() -> None:
    """`progress_ticker` fires `step_tick` on the configured interval."""
    c = _console()
    p = Progress(console=c)
    p.step_start(10, "red_test")
    with progress_ticker(p, interval_seconds=0.05):
        time.sleep(0.20)  # should fire at least 2-3 times
    p.step_ok()
    out = _output(c)
    # We can't know the exact count (sleep precision), but at least one
    # tick should have been recorded.
    assert "running" in out


def test_progress_ticker_no_tick_for_fast_work() -> None:
    """If work finishes before the interval, no tick is emitted."""
    c = _console()
    p = Progress(console=c)
    p.step_start(8, "apply_red_patch")
    with progress_ticker(p, interval_seconds=5.0):
        pass  # immediate exit
    p.step_ok()
    out = _output(c)
    assert "running" not in out


def test_progress_ticker_swallows_step_tick_exceptions() -> None:
    """A buggy step_tick must not crash the workflow."""

    class BuggyProgress(Progress):
        def step_tick(self, elapsed_seconds: float) -> None:
            raise RuntimeError("boom")

    c = _console()
    p = BuggyProgress(console=c)
    # If the ticker re-raised, this would propagate out of the with block.
    with progress_ticker(p, interval_seconds=0.02):
        time.sleep(0.05)
    # If we got here, the ticker swallowed the exception as designed.
    assert True
