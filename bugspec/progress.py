"""Terminal step-marker output for upstream-pr-tool.

This module is orthogonal to `subprocess_runner` — the subprocess discipline
(streaming-to-disk + ring buffer + env hardening + timeouts) is unchanged.
Progress lives on the terminal; full subprocess output still lands on disk.
Operators see *what step is running and how long it took* in real time;
they still consult the per-step `.stdout.log` / `.stderr.log` for deep
failure diagnosis.

Design: one `Progress` instance per `process_spec` invocation (or per batch).
The workflow calls `step_start` immediately before each step does work, then
`step_ok` / `step_fail` / `step_skipped` immediately after. For long-running
steps (mvn, clone, fetch) a background daemon thread calls `step_tick`
every ~30s so the operator sees the run is still alive — see
`progress_ticker` in this module.

Quiet mode (`quiet=True`) silences every progress method *except* the final
`spec_complete` / `batch_summary` lines. CI integrations that only care
about pass/fail use `--quiet`.
"""

from __future__ import annotations

import contextlib
import threading
import time
from typing import Iterator

from rich.console import Console


# Width of the dotted-leader band between step name and status. Tuned so
# typical step names ("apply_red_patch", "sync_base_branch") leave room
# for ~10-15 characters of dot leader before the status column.
_LEADER_WIDTH = 60


def _dots(name_len: int) -> str:
    """Return a dot-leader string padding to `_LEADER_WIDTH`.

    Always returns at least 3 dots so even very long step names get
    visible separation from the status column.
    """
    pad = max(3, _LEADER_WIDTH - name_len)
    return "." * pad


class Progress:
    """Terminal step-marker output.

    `total_steps` defaults to 17, matching the per-step workflow in
    `workflow.process_spec`. The class is deliberately stateful only in
    the small ways needed for tick-line redraws — every public method
    short-circuits to no-op when `quiet=True` (with the exception of
    `spec_complete` / `batch_summary`, which still emit a final outcome
    line so CI logs aren't empty).
    """

    def __init__(
        self,
        console: Console | None = None,
        *,
        quiet: bool = False,
        total_steps: int = 17,
    ) -> None:
        self.console = console or Console()
        self.quiet = quiet
        self.total_steps = total_steps
        # Cached step info for tick + completion lines.
        self._current_step_n: int | None = None
        self._current_step_name: str = ""
        self._tick_emitted: bool = False

    # --- Per-step lifecycle --------------------------------------------------

    def step_start(self, n: int, name: str, detail: str = "") -> None:
        """Announce the start of step `n` of `total_steps`.

        Prints ` [N/T] step_name ............... ` without a newline so
        the status (OK / FAIL / SKIPPED / running tick) can be appended
        on the same line by subsequent calls. If the calling code never
        reaches `step_ok` / `step_fail`, the line is still informative
        (the operator sees which step started).
        """
        self._current_step_n = n
        self._current_step_name = name
        self._tick_emitted = False
        if self.quiet:
            return
        label = f" [{n}/{self.total_steps}] {name} "
        dots = _dots(len(label))
        line = f"{label}{dots} "
        # No newline — status column appended later.
        if detail:
            self.console.print(f"{line}({detail})", end="", highlight=False)
        else:
            self.console.print(line, end="", highlight=False)

    def step_tick(self, elapsed_seconds: float) -> None:
        """Emit an elapsed-time tick during a long-running step.

        Called from a daemon ticker thread. We append the elapsed-time
        marker on the current line (e.g. " [running 30s]"). If we've
        already emitted a tick, we add a comma-separated continuation.
        """
        if self.quiet:
            return
        # Round to whole seconds — sub-second precision is noise here.
        seconds = int(elapsed_seconds)
        if not self._tick_emitted:
            marker = f"[running {seconds}s"
            self._tick_emitted = True
        else:
            marker = f", {seconds}s"
        self.console.print(marker, end="", highlight=False)

    def step_ok(self, summary: str = "") -> None:
        """Mark the current step OK and finish the line.

        If a tick was emitted, close the bracket first.
        """
        if self.quiet:
            return
        prefix = "]" if self._tick_emitted else ""
        if summary:
            self.console.print(
                f"{prefix} [green]OK[/green] ({summary})", highlight=False
            )
        else:
            self.console.print(f"{prefix} [green]OK[/green]", highlight=False)
        self._tick_emitted = False

    def step_fail(self, reason: str, log_path: str | None = None) -> None:
        """Mark the current step FAILED and finish the line.

        Always emits — even in quiet mode — because operators need to
        know what broke. Includes the log path so the operator can
        immediately go to the right log file.
        """
        prefix = "]" if self._tick_emitted else ""
        self.console.print(
            f"{prefix} [red]FAIL[/red] {reason}", highlight=False
        )
        if log_path:
            self.console.print(f"   log: {log_path}", highlight=False)
        self._tick_emitted = False

    def step_skipped(self, reason: str) -> None:
        """Mark the current step SKIPPED and finish the line."""
        if self.quiet:
            return
        prefix = "]" if self._tick_emitted else ""
        self.console.print(
            f"{prefix} [yellow]SKIPPED[/yellow] ({reason})", highlight=False
        )
        self._tick_emitted = False

    # --- Per-spec headers / footers ------------------------------------------

    def spec_header(
        self,
        bug_id: str,
        title: str,
        target: str,
        *,
        dry_run: bool = False,
    ) -> None:
        """Print the spec banner: ID, title, and target/fork info.

        `dry_run=True` includes a "Dry-run" tag in the banner so operators
        and downstream log scrapers can immediately tell real runs apart
        from dry runs.
        """
        if self.quiet:
            return
        bar = "=" * 3
        tag = " [Dry-run]" if dry_run else ""
        self.console.print()
        self.console.print(
            f"[bold cyan]{bar} {bug_id} — {title}{tag} {bar}[/bold cyan]",
            highlight=False,
        )
        self.console.print(f"Target: {target}", highlight=False)
        self.console.print()

    def spec_complete(
        self, status: str, next_steps: list[str] | None = None
    ) -> None:
        """Print the spec's terminal outcome line + any next-steps paths.

        Always emits, even in quiet mode — the final status is the one
        thing CI logs must contain.
        """
        color = {
            "SHIPPED": "green",
            "SKIPPED": "yellow",
            "ABORTED": "yellow",
            "FAILED": "red",
        }.get(status, "white")
        self.console.print(
            f"\n[{color}]Status: {status}[/{color}]", highlight=False
        )
        if next_steps:
            for path in next_steps:
                self.console.print(f"  {path}", highlight=False)

    # --- Batch headers / footers ---------------------------------------------

    def batch_header(self, spec_count: int) -> None:
        """Print the batch banner before processing begins."""
        if self.quiet:
            return
        self.console.print()
        self.console.print(
            f"[bold]Processing {spec_count} spec(s)[/bold]", highlight=False
        )

    def batch_summary(self, totals: dict[str, int]) -> None:
        """Print the batch's terminal outcome line.

        Always emits, even in quiet mode.
        """
        shipped = totals.get("shipped", 0)
        failed = totals.get("failed", 0)
        skipped = totals.get("skipped", 0)
        aborted = totals.get("aborted", 0)
        total = totals.get("total", shipped + failed + skipped + aborted)
        self.console.print(
            f"\nBatch complete. {total} specs processed, "
            f"{shipped} SHIPPED, {failed} FAILED, "
            f"{skipped} SKIPPED, {aborted} ABORTED.",
            highlight=False,
        )

    # --- Dry-run support -----------------------------------------------------

    def dry_run_step(self, n: int, name: str, detail: str) -> None:
        """Render a step line in dry-run mode.

        Same step-marker format as a real run but with a "dry-run" status
        column and the underlying command (or descriptor) as the detail.
        Using the same `Progress` layer guarantees the dry-run output is
        format-consistent with the real-run output — operators learn one
        layout, not two.
        """
        if self.quiet:
            return
        label = f" [{n}/{self.total_steps}] {name} "
        dots = _dots(len(label))
        self.console.print(
            f"{label}{dots} [dim]dry-run[/dim] ({detail})", highlight=False
        )


# --- Ticker helper -----------------------------------------------------------


@contextlib.contextmanager
def progress_ticker(
    progress: Progress, interval_seconds: float = 30.0
) -> Iterator[None]:
    """Background ticker that calls `progress.step_tick(elapsed)` periodically.

    Used as a context manager around the long-running portion of a step:

        with progress_ticker(progress):
            run_test(...)   # this can take minutes

    The ticker is a daemon thread; if the main thread exits abnormally the
    ticker will not block process shutdown. The ticker is silent until
    `interval_seconds` has elapsed at least once, so fast steps emit no
    tick.
    """
    stop_event = threading.Event()
    start_time = time.monotonic()

    def _tick_loop() -> None:
        while not stop_event.wait(interval_seconds):
            elapsed = time.monotonic() - start_time
            try:
                progress.step_tick(elapsed)
            except Exception:
                # Ticker must never crash the workflow. Swallow.
                return

    thread = threading.Thread(target=_tick_loop, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop_event.set()
        thread.join(timeout=interval_seconds + 1.0)
