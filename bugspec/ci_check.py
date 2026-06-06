"""`bugspec check <spec>` implementation — query GitHub for PR check status.

Surfaces what `gh pr checks` would tell the operator, but in a tabular
Rich-rendered form, and on failure assembles the failure-detector +
fix-prompt pipeline into a self-contained markdown package the operator
can hand to an AI coding assistant.

This module talks to the `gh` CLI via `subprocess.run` directly — these
are short-lived (a few seconds at most) JSON-emitting queries, not the
long-running test commands that go through `subprocess_runner` (the
v0.1.0 substrate, which is byte-frozen). The two-tier subprocess model
matches `bugspec/git_ops.py` + `bugspec/gh_ops.py` precedent: hardened
runner for code under test, plain subprocess for tooling queries.
"""

from __future__ import annotations

import json
import pathlib
import signal
import subprocess
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

import yaml
from rich.console import Console
from rich.live import Live
from rich.table import Table


# Bucket / state categorization (per gh pr checks --json schema). The real gh
# CLI groups every check into one of {pass, fail, pending, cancel, skipping,
# stale} via the `bucket` field. Terminal buckets halt the watch loop;
# `pending` keeps polling.
#
# v0.3.1 used the wrong field names (`conclusion` + values like "success") —
# real `gh pr checks --json conclusion` rejects them with "Unknown JSON field"
# and `bugspec check` was fully broken against any live PR. v0.3.2 switches to
# the documented schema; the mapping from old conclusion → new bucket is:
#   success   → pass
#   failure   → fail
#   cancelled → cancel
#   skipped   → skipping
#   (new)     → stale  (check is from a prior commit)
TERMINAL_BUCKETS = {"pass", "fail", "cancel", "skipping", "stale"}
PENDING_STATES = {"queued", "pending"}
RUNNING_STATES = {"in_progress"}

# Map gh bucket values to bugspec's category vocabulary. The category names
# stay stable for renderer / fix-prompt code paths that key off them.
_BUCKET_TO_CATEGORY = {
    "pass": "success",
    "fail": "failure",
    "cancel": "cancelled",
    "skipping": "skipped",
    "stale": "stale",
}


@dataclass
class CheckResult:
    """One row from `gh pr checks --json ...`."""

    name: str
    state: str
    bucket: str | None
    started_at: str | None
    completed_at: str | None
    details_url: str | None
    workflow: str | None

    @property
    def category(self) -> str:
        """Reduce to one of: success/failure/cancelled/skipped/stale/pending/running."""
        if self.bucket in TERMINAL_BUCKETS:
            return _BUCKET_TO_CATEGORY.get(self.bucket, self.bucket or "unknown")
        if self.bucket == "pending":
            return "pending"
        if self.state in PENDING_STATES:
            return "pending"
        if self.state in RUNNING_STATES:
            return "running"
        return self.state or "unknown"

    @property
    def is_failure(self) -> bool:
        return self.category == "failure"

    @property
    def is_terminal(self) -> bool:
        return self.bucket in TERMINAL_BUCKETS


@dataclass
class CheckPollResult:
    """Result of one `check_pr_status()` call."""

    pr_url: str
    pr_owner: str
    pr_repo: str
    pr_number: int
    checks: list[CheckResult] = field(default_factory=list)

    @property
    def failures(self) -> list[CheckResult]:
        return [c for c in self.checks if c.is_failure]

    @property
    def any_pending_or_running(self) -> bool:
        return any(c.category in ("pending", "running") for c in self.checks)

    @property
    def all_terminal(self) -> bool:
        return all(c.is_terminal for c in self.checks)

    def exit_code(self) -> int:
        """0 = all success, 1 = any failure, 2 = any pending/running."""
        if any(c.is_failure for c in self.checks):
            return 1
        if self.any_pending_or_running:
            return 2
        return 0


# --- Outcome.yaml resolution -------------------------------------------------


@dataclass
class OutcomeResolution:
    """Resolved PR URL + owner/repo/number from outcome.yaml."""

    pr_url: str
    owner: str
    repo: str
    number: int
    log_dir: pathlib.Path


class CheckPreconditionError(RuntimeError):
    """Raised when `bugspec check` can't proceed (no outcome, no PR, etc.)."""


def _parse_pr_url(pr_url: str) -> tuple[str, str, int]:
    """Extract (owner, repo, number) from a github.com PR URL.

    Accepts both `https://github.com/foo/bar/pull/123` and
    `github.com/foo/bar/pull/123` shapes. Raises ValueError on malformed.
    """
    if not pr_url:
        raise ValueError("PR URL is empty")
    if "://" not in pr_url:
        pr_url = "https://" + pr_url
    parsed = urlparse(pr_url)
    parts = [p for p in parsed.path.split("/") if p]
    # Expected: [owner, repo, "pull", number]
    if len(parts) < 4 or parts[2] != "pull":
        raise ValueError(
            f"Not a github PR URL shape: {pr_url} "
            f"(expected /<owner>/<repo>/pull/<number>)"
        )
    owner, repo, _, number_str = parts[:4]
    try:
        number = int(number_str)
    except ValueError as exc:
        raise ValueError(
            f"PR number in {pr_url} is not an integer"
        ) from exc
    return owner, repo, number


def resolve_outcome(
    spec_path: pathlib.Path, bug_id: str
) -> OutcomeResolution:
    """Read outcome.yaml + extract the PR URL the operator can poll.

    Raises CheckPreconditionError if pass 2 hasn't run yet (the operator
    needs to run `bugspec process <spec>` first).
    """
    spec_path = pathlib.Path(spec_path)
    out_path = spec_path.parent / f"{bug_id}.outcome.yaml"
    try:
        text = out_path.read_text(encoding="utf-8")
    except (OSError, FileNotFoundError) as exc:
        raise CheckPreconditionError(
            f"No outcome.yaml at {out_path}. Run `bugspec process "
            f"{spec_path}` first."
        ) from exc
    data = yaml.safe_load(text) or {}
    pass2 = data.get("pass2") or {}
    pr_url = pass2.get("pr_url")
    if not pr_url:
        raise CheckPreconditionError(
            "Pass 2 hasn't run yet. PR has not been opened. "
            f"Run 'bugspec process {spec_path}' to open the PR first."
        )
    try:
        owner, repo, number = _parse_pr_url(pr_url)
    except ValueError as exc:
        raise CheckPreconditionError(
            f"outcome.yaml's pass2.pr_url is malformed: {exc}"
        ) from exc
    log_dir = spec_path.parent / "logs" / bug_id
    return OutcomeResolution(
        pr_url=pr_url,
        owner=owner,
        repo=repo,
        number=number,
        log_dir=log_dir,
    )


# --- gh wrappers -------------------------------------------------------------


_GH_JSON_FIELDS = (
    "name,state,bucket,startedAt,completedAt,link,workflow,description,event"
)


def gh_pr_checks(
    owner: str, repo: str, number: int
) -> list[CheckResult]:
    """Call `gh pr checks <num> --repo <owner>/<repo> --json ...` and parse.

    Returns a list of CheckResult instances. Raises RuntimeError if gh
    exits nonzero or emits unparseable JSON; the caller decides what to
    do (in `bugspec check` we report and exit 1).
    """
    cmd = [
        "gh", "pr", "checks", str(number),
        "--repo", f"{owner}/{repo}",
        "--json", _GH_JSON_FIELDS,
    ]
    proc = subprocess.run(
        cmd, capture_output=True, text=True, check=False
    )
    if proc.returncode != 0 and not proc.stdout.strip():
        # gh emits exit=8 when *some* checks failed but stdout still
        # has the JSON — only fail-fast when stdout is empty.
        raise RuntimeError(
            f"`gh pr checks` failed: exit={proc.returncode} "
            f"stderr={proc.stderr.strip()}"
        )
    try:
        rows = json.loads(proc.stdout or "[]")
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"`gh pr checks` returned non-JSON output: {proc.stdout[:200]}"
        ) from exc
    if not isinstance(rows, list):
        raise RuntimeError(
            f"`gh pr checks` returned non-list payload: {type(rows).__name__}"
        )
    return [
        CheckResult(
            name=row.get("name") or "(no name)",
            state=row.get("state") or "",
            bucket=row.get("bucket") or None,
            started_at=row.get("startedAt") or None,
            completed_at=row.get("completedAt") or None,
            details_url=row.get("link") or None,
            workflow=row.get("workflow") or None,
        )
        for row in rows
    ]


def gh_run_view_log_failed(
    owner: str, repo: str, run_id: str
) -> str:
    """Call `gh run view <run_id> --repo <o>/<r> --log-failed`.

    Returns the captured stdout. Best-effort: on failure returns "" so
    the caller can fall back to "(log unavailable)" rendering.
    """
    cmd = [
        "gh", "run", "view", str(run_id),
        "--repo", f"{owner}/{repo}",
        "--log-failed",
    ]
    proc = subprocess.run(
        cmd, capture_output=True, text=True, check=False
    )
    return proc.stdout or ""


def gh_api_get(path: str) -> dict[str, Any] | None:
    """Best-effort `gh api <path>` returning the JSON payload or None.

    Used for fetching CONTRIBUTING.md / style configs from the target
    repo. Never raises — returns None on any error.
    """
    cmd = ["gh", "api", path]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, check=False
        )
    except FileNotFoundError:
        return None
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None


# --- Non-watch entry point ---------------------------------------------------


def check_pr_status(
    spec_path: pathlib.Path,
    *,
    bug_id: str,
) -> CheckPollResult:
    """Read outcome.yaml, call `gh pr checks`, return a snapshot.

    Raises CheckPreconditionError if pass 2 hasn't run yet.
    Raises RuntimeError if the gh call itself blows up.
    """
    resolution = resolve_outcome(spec_path, bug_id)
    checks = gh_pr_checks(
        resolution.owner, resolution.repo, resolution.number
    )
    return CheckPollResult(
        pr_url=resolution.pr_url,
        pr_owner=resolution.owner,
        pr_repo=resolution.repo,
        pr_number=resolution.number,
        checks=checks,
    )


# --- Watch-mode loop ---------------------------------------------------------


_STATUS_ICON = {
    "success": "[green]✓[/green]",
    "failure": "[red]✗[/red]",
    "cancelled": "[yellow]⊘[/yellow]",
    "skipped": "[dim]−[/dim]",
    "pending": "[yellow]…[/yellow]",
    "running": "[cyan]●[/cyan]",
}


def _render_table(
    poll: CheckPollResult,
    *,
    elapsed_seconds: float,
    timeout_seconds: int,
) -> Table:
    """Build a Rich Table for one snapshot. Used by both watch + non-watch."""
    table = Table(
        title=(
            f"PR #{poll.pr_number} ({poll.pr_owner}/{poll.pr_repo}) — "
            f"watching ({int(elapsed_seconds)}s / {timeout_seconds}s)"
        )
    )
    table.add_column("Check", overflow="fold")
    table.add_column("Status", justify="center")
    table.add_column("Category")
    table.add_column("Run URL", overflow="fold")
    for c in poll.checks:
        icon = _STATUS_ICON.get(c.category, "?")
        table.add_row(
            c.name,
            icon,
            c.category,
            c.details_url or "—",
        )
    return table


def watch_pr_checks(
    spec_path: pathlib.Path,
    *,
    bug_id: str,
    interval_seconds: int = 30,
    timeout_seconds: int = 1800,
    console: Console | None = None,
) -> CheckPollResult:
    """Poll `gh pr checks` until all terminal, timeout elapses, or SIGINT.

    Renders a Live-updating Rich Table that redraws in place. Returns
    the final CheckPollResult.

    SIGINT (Ctrl-C) is intercepted to print "Interrupted; exiting check
    mode" and propagate KeyboardInterrupt — the CLI maps this to exit
    code 130 per the instruction.
    """
    if console is None:
        console = Console()

    # Initial resolution: surfaces any precondition error before opening
    # the Live console so error rendering isn't garbled.
    resolution = resolve_outcome(spec_path, bug_id)
    start = time.monotonic()

    # SIGINT handler — instead of letting Live's redraw catch it, we
    # raise KeyboardInterrupt so the cleanup path runs.
    original_sigint = signal.getsignal(signal.SIGINT)

    def _sigint_handler(signum, frame):  # noqa: ANN001 — signal API
        raise KeyboardInterrupt()

    signal.signal(signal.SIGINT, _sigint_handler)
    last_poll: CheckPollResult | None = None
    try:
        with Live(
            console=console, refresh_per_second=2, screen=False
        ) as live:
            while True:
                try:
                    checks = gh_pr_checks(
                        resolution.owner,
                        resolution.repo,
                        resolution.number,
                    )
                except Exception as exc:
                    # Transient gh failure — render the error in the
                    # table region and keep polling.
                    console.print(
                        f"[yellow]gh pr checks failed: {exc} — "
                        "retrying after interval[/yellow]"
                    )
                    checks = []

                last_poll = CheckPollResult(
                    pr_url=resolution.pr_url,
                    pr_owner=resolution.owner,
                    pr_repo=resolution.repo,
                    pr_number=resolution.number,
                    checks=checks,
                )
                elapsed = time.monotonic() - start
                live.update(
                    _render_table(
                        last_poll,
                        elapsed_seconds=elapsed,
                        timeout_seconds=timeout_seconds,
                    )
                )
                if checks and last_poll.all_terminal:
                    break
                if elapsed > timeout_seconds:
                    console.print(
                        f"[yellow]timed out after "
                        f"{int(elapsed / 60)} minutes; some checks "
                        "still running.[/yellow]"
                    )
                    break
                time.sleep(interval_seconds)
    except KeyboardInterrupt:
        console.print(
            "\n[yellow]Interrupted; exiting check mode[/yellow]"
        )
        raise
    finally:
        signal.signal(signal.SIGINT, original_sigint)

    assert last_poll is not None
    return last_poll


# --- Helpers for the CLI -----------------------------------------------------


def render_snapshot(poll: CheckPollResult, console: Console) -> None:
    """Print the one-shot snapshot table for the non-watch path."""
    table = Table(
        title=(
            f"PR #{poll.pr_number} ({poll.pr_owner}/{poll.pr_repo}) "
            "— snapshot"
        )
    )
    table.add_column("Check", overflow="fold")
    table.add_column("Status", justify="center")
    table.add_column("Category")
    table.add_column("Run URL", overflow="fold")
    for c in poll.checks:
        icon = _STATUS_ICON.get(c.category, "?")
        table.add_row(c.name, icon, c.category, c.details_url or "—")
    console.print(table)


def extract_run_id(details_url: str | None) -> str | None:
    """Pull the GitHub Actions run ID out of a check's details URL.

    `https://github.com/foo/bar/actions/runs/<id>/job/<job_id>` is the
    canonical shape; we return the `<id>` segment so `gh run view` can
    fetch logs.
    """
    if not details_url:
        return None
    parts = [p for p in details_url.split("/") if p]
    try:
        i = parts.index("runs")
    except ValueError:
        return None
    if i + 1 >= len(parts):
        return None
    return parts[i + 1]
