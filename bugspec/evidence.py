"""Annotated log-tree rendering for bugspec v0.2.0.

Replaces the v0.1.0 in-process approval gate. Pass 1 ends with a single
console-printed tree listing every test step's stdout/stderr log file,
annotated with the tool's verdict + the matched line that produced it.
The operator inspects logs at their leisure and runs `bugspec process`
again to trigger pass 2 (push + open PR) — re-running the command IS
the approval.

Target UX (from instruction 197):

  Logs saved to <log-dir>:

    step10.red-test.stdout.log     ← Red test: exit=1 ✓ VERIFIED RED
                                      matched on line 247:
                                      "[ERROR] Tests run: 1, Failures: 1, ..."
    step10.red-test.stderr.log     (empty)
    ...
"""

from __future__ import annotations

import pathlib
import re
from typing import Any

from rich.console import Console

from .spec import BugSpec


# Truncate matched-line content at this width when printing under the tree.
# Long Maven/Jest lines blow out terminal width otherwise.
_MATCHED_LINE_MAX = 100


def find_regex_match_in_log(
    log_path: pathlib.Path,
    pattern: str | None,
    literal: str | None = None,
) -> tuple[int, str] | None:
    """Find the first line in `log_path` matching `pattern` or `literal`.

    Returns `(line_number, line_content)` with `line_number` 1-indexed and
    `line_content` truncated to `_MATCHED_LINE_MAX` chars. Returns None if:
      - the log file doesn't exist or can't be read
      - neither pattern nor literal is configured
      - no line matches
    """
    if pattern is None and literal is None:
        return None
    try:
        compiled = re.compile(pattern) if pattern else None
    except re.error:
        return None
    try:
        # Iterate line by line so large logs don't blow up memory; this is
        # the v0.1.0 ring-buffer discipline carried over.
        with log_path.open("r", encoding="utf-8", errors="replace") as fh:
            for i, line in enumerate(fh, start=1):
                stripped = line.rstrip("\n")
                if compiled is not None and compiled.search(stripped):
                    return (i, _truncate(stripped))
                if literal is not None and literal in stripped:
                    return (i, _truncate(stripped))
    except OSError:
        return None
    return None


def _truncate(s: str, limit: int = _MATCHED_LINE_MAX) -> str:
    if len(s) <= limit:
        return s
    return s[: limit - 3] + "..."


def _file_is_empty(p: pathlib.Path) -> bool:
    """True if the path exists and has zero (or whitespace-only) content."""
    try:
        return p.stat().st_size == 0
    except OSError:
        return True


def _verdict_for_test_step(
    *,
    expected_zero: bool,
    exit_code: int,
    match_found: bool,
    match_configured: bool,
) -> tuple[str, str, bool]:
    """Return (verdict_label, indicator, exit_only_warning) for a row.

    Indicator is "OK" / "FAIL" — the renderer uses a check/cross prefix.

    `expected_zero=True` is the green-test case (we expect exit 0 + a
    matched line). `expected_zero=False` is the red-test case (exit
    nonzero). Sanity tests use a simpler pass/fail.

    The third return value, `exit_only_warning`, is True iff the spec
    didn't configure a match regex/literal at all — in that case we
    can't prove the test actually ran, so we annotate the verdict as
    "exit-only" per instruction 198 Fix 2b.
    """
    exit_ok = (exit_code == 0) if expected_zero else (exit_code != 0)
    if not exit_ok:
        return ("FAILED", "FAIL", False)
    if match_configured and not match_found:
        # Exit code's right but the regex didn't match — verdict is FAILED
        # because we can't prove the test actually ran.
        return ("FAILED", "FAIL", False)
    label = "VERIFIED_GREEN" if expected_zero else "VERIFIED_RED"
    # Exit-only warning fires when the operator never asked for a regex.
    return (label, "OK", not match_configured)


def render_annotated_tree(
    spec: BugSpec,
    workflow_result: Any,
    log_dir: pathlib.Path,
    *,
    console: Console | None = None,
) -> None:
    """Print the annotated log tree to `console`.

    Renders one entry per test-step log file (red stdout/stderr + green
    stdout/stderr + each sanity stdout/stderr) with the verdict + matched
    line on the stdout entries.
    """
    if console is None:
        console = Console()
    log_dir = pathlib.Path(log_dir)

    console.print(f"\nLogs saved to {log_dir}:\n", highlight=False)

    # Cached test results — workflow_result.test_results is populated as
    # the workflow runs; in dry-run or pre-test halt cases some entries
    # are absent.
    tests = getattr(workflow_result, "test_results", {}) or {}

    # --- Red test row ---------------------------------------------------------
    red_tv = tests.get("red")
    _render_test_row(
        console,
        log_dir=log_dir,
        basename="step10.red-test",
        label="Red test",
        tv=red_tv,
        expected_zero=False,
        match_literal=spec.red_test.expected_stdout_match,
        match_regex=spec.red_test.expected_stdout_match_regex,
    )

    # --- Green test row -------------------------------------------------------
    green_tv = tests.get("green")
    _render_test_row(
        console,
        log_dir=log_dir,
        basename="step13.green-test",
        label="Green test",
        tv=green_tv,
        expected_zero=True,
        match_literal=spec.green_test.expected_stdout_match,
        match_regex=spec.green_test.expected_stdout_match_regex,
    )

    # --- Sanity rows ----------------------------------------------------------
    for i, st_spec in enumerate(spec.sanity_tests):
        st_tv = None
        sanity_results = tests.get("sanity") or []
        if i < len(sanity_results):
            st_tv = sanity_results[i]
        _render_sanity_row(
            console,
            log_dir=log_dir,
            index=i,
            spec_name=st_spec.name,
            tv=st_tv,
        )


def _render_test_row(
    console: Console,
    *,
    log_dir: pathlib.Path,
    basename: str,
    label: str,
    tv: Any,
    expected_zero: bool,
    match_literal: str | None,
    match_regex: str | None,
) -> None:
    stdout_path = log_dir / f"{basename}.stdout.log"
    stderr_path = log_dir / f"{basename}.stderr.log"

    if tv is None:
        # Pre-test halt or dry-run — show placeholder verdict so dry-run
        # output is still legible per the target UX.
        console.print(
            f"  {stdout_path.name}     "
            f"[dim]← {label}: (not run)[/dim]",
            highlight=False,
        )
        console.print(
            f"  {stderr_path.name}       [dim](not run)[/dim]",
            highlight=False,
        )
        return

    match_configured = match_literal is not None or match_regex is not None
    matched = find_regex_match_in_log(stdout_path, match_regex, match_literal)
    match_found = matched is not None
    verdict, indicator, exit_only_warning = _verdict_for_test_step(
        expected_zero=expected_zero,
        exit_code=tv.exit_code,
        match_found=match_found,
        match_configured=match_configured,
    )
    mark = "[green]OK[/green]" if indicator == "OK" else "[red]FAIL[/red]"
    expected_desc = "expected zero" if expected_zero else "expected nonzero"
    warning_suffix = (
        " [yellow](exit-only — no tests-ran check)[/yellow]"
        if exit_only_warning
        else ""
    )

    console.print(
        f"  {stdout_path.name}     "
        f"← {label}: exit={tv.exit_code} ({expected_desc}) {mark} "
        f"{verdict}{warning_suffix}",
        highlight=False,
    )
    if matched is not None:
        line_no, content = matched
        console.print(
            f"                                  matched on line {line_no}:",
            highlight=False,
        )
        console.print(
            f"                                  \"{content}\"",
            highlight=False,
        )
    elif match_configured:
        console.print(
            "                                  [yellow](no regex match in stdout)[/yellow]",
            highlight=False,
        )

    if _file_is_empty(stderr_path) or not stderr_path.exists():
        console.print(
            f"  {stderr_path.name}       [dim](empty)[/dim]",
            highlight=False,
        )
    else:
        console.print(f"  {stderr_path.name}", highlight=False)


def _render_sanity_row(
    console: Console,
    *,
    log_dir: pathlib.Path,
    index: int,
    spec_name: str,
    tv: Any,
) -> None:
    stdout_path = log_dir / f"step14.sanity-{index}.stdout.log"
    stderr_path = log_dir / f"step14.sanity-{index}.stderr.log"
    if tv is None:
        console.print(
            f"  {stdout_path.name}     "
            f"[dim]← Sanity ({spec_name}): (not run)[/dim]",
            highlight=False,
        )
        console.print(
            f"  {stderr_path.name}     [dim](not run)[/dim]",
            highlight=False,
        )
        return
    if tv.passed:
        mark = "[green]OK[/green]"
        verdict = "PASS"
    else:
        mark = "[red]FAIL[/red]"
        verdict = "FAIL"
    console.print(
        f"  {stdout_path.name}     "
        f"← Sanity ({spec_name}): exit={tv.exit_code} {mark} {verdict}",
        highlight=False,
    )
    if _file_is_empty(stderr_path) or not stderr_path.exists():
        console.print(
            f"  {stderr_path.name}     [dim](empty)[/dim]",
            highlight=False,
        )
    else:
        console.print(f"  {stderr_path.name}", highlight=False)
