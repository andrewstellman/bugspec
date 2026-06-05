"""Rich-based terminal evidence display + approval gate.

The display structure follows the design's "Evidence display + approval
gate" section verbatim — bordered box, commit chain, diff stat, red/green
test tails, sanity tests, writeup head, PR body head.

The approval gate accepts y/n/f/d/s/e/r/? per design v2 and re-prompts on
unrecognized input. In non-TTY mode, the gate defaults to `n` (safe).
"""

from __future__ import annotations

import os
import subprocess
import sys
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from .spec import BugSpec


APPROVAL_HELP = """\
  y  approve: push branch, open PR
  n  abort: do not push; branch stays local for inspection
  f  full evidence in $PAGER (or less)
  d  full diff in $PAGER (git show <green-commits>)
  s  skip this spec (batch mode only)
  e  edit PR body in $EDITOR
  r  re-run sanity tests
  ?  show this help"""


def _read_head(path, n: int = 80) -> str:
    """Return the first `n` lines of a text file, or an explanatory note."""
    if path is None:
        return "(no file)"
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            lines = []
            for i, line in enumerate(fh):
                if i >= n:
                    break
                lines.append(line.rstrip("\n"))
            return "\n".join(lines)
    except (OSError, FileNotFoundError):
        return f"(could not read {path})"


def _tail_lines(lines: list[str], n: int) -> str:
    return "\n".join(lines[-n:]) if lines else "(no output)"


def render_evidence(
    spec: BugSpec,
    workflow_state: dict[str, Any],
    *,
    evidence_lines: int = 30,
    console: Console | None = None,
) -> None:
    """Render the structured evidence display per design v2."""
    if console is None:
        console = Console()

    head = Text()
    head.append(f"================ {spec.bug_id} evidence ================\n", style="bold")
    head.append(f"Branch: {spec.branch}\n")
    head.append(f"PR title: {spec.pr.title}\n")
    head.append(
        f"Target: {spec.upstream.owner}/{spec.upstream.repo}:{spec.upstream.base_branch}  "
        f"(from {spec.fork.owner}:{spec.branch})\n"
    )
    console.print(head)

    # Commit chain
    console.print("--- Commit chain ---", style="bold cyan")
    workflow_result = workflow_state.get("workflow_result")
    if workflow_result is not None:
        red_sha = workflow_result.red_commit_sha or "?"
        red_first = spec.red_commit.message.splitlines()[0]
        console.print(f"  {red_sha}  {red_first}")
        for sha, gc in zip(
            workflow_result.green_commit_shas, spec.green_commits
        ):
            console.print(f"  {sha}  {gc.message.splitlines()[0]}")

    # Diff stat
    console.print("\n--- Diff stat (green commits) ---", style="bold cyan")
    diff_stats = workflow_state.get("diff_stats", [])
    if diff_stats:
        for ds in diff_stats:
            console.print(ds)
    else:
        console.print("(diff stat not collected)")

    # Red test
    console.print("\n--- Red test ---", style="bold cyan")
    if workflow_result is not None and "red" in workflow_result.test_results:
        red_tv = workflow_result.test_results["red"]
        console.print(
            f"verified RED, exit={red_tv.exit_code}, "
            f"expected={spec.red_test.expected_exit}"
        )
        console.print(_tail_lines(red_tv.stdout_tail, evidence_lines))
    else:
        console.print("(no red test result)")

    # Green test
    console.print("\n--- Green test ---", style="bold cyan")
    if workflow_result is not None and "green" in workflow_result.test_results:
        green_tv = workflow_result.test_results["green"]
        console.print(
            f"verified GREEN, exit={green_tv.exit_code}, "
            f"expected={spec.green_test.expected_exit}"
        )
        console.print(_tail_lines(green_tv.stdout_tail, evidence_lines))
    else:
        console.print("(no green test result)")

    # Sanity tests
    console.print("\n--- Sanity tests ---", style="bold cyan")
    sanity = (
        workflow_result.test_results.get("sanity", [])
        if workflow_result is not None
        else []
    )
    if not sanity:
        console.print("(no sanity tests configured)")
    else:
        for spec_st, stv in zip(spec.sanity_tests, sanity):
            status = "PASSED" if stv.passed else "FAILED"
            console.print(f"- {spec_st.name}: {status} (exit={stv.exit_code})")

    # Writeup head
    console.print("\n--- Writeup head (first 80 lines) ---", style="bold cyan")
    console.print(_read_head(spec.artifacts.writeup, 80))

    # PR body head
    console.print("\n--- PR body head (first 80 lines) ---", style="bold cyan")
    console.print(_read_head(spec.artifacts.pr_body, 80))

    console.print(Panel("Approve and push? [y/n/f/d/s/e/r/?]", style="bold yellow"))


def _open_pager(text: str, pager: str | None = None) -> None:
    pager = pager or os.environ.get("PAGER") or "less"
    try:
        proc = subprocess.Popen(
            [pager], stdin=subprocess.PIPE, text=True
        )
        if proc.stdin is not None:
            proc.stdin.write(text)
            proc.stdin.close()
        proc.wait()
    except FileNotFoundError:
        # Fallback: just print
        print(text)


def _open_editor(path: str, editor: str | None = None) -> None:
    editor = editor or os.environ.get("EDITOR") or "nano"
    try:
        subprocess.call([editor, path])
    except FileNotFoundError:
        print(f"(editor '{editor}' not found; cannot open {path})")


def approval_gate(
    spec: BugSpec,
    workflow_state: dict[str, Any],
    *,
    console: Console | None = None,
    pager: str | None = None,
    editor: str | None = None,
    is_tty: bool | None = None,
    input_fn=input,
) -> str:
    """Prompt the operator and return one of y/n/s/r.

    Terminal returns (`y`, `n`, `s`, `r`) stop this prompt loop. The
    caller (workflow.process_spec) interprets `r` as "re-run sanity
    tests and re-prompt" (capped at 3 retries). Local-only options
    (`f`, `d`, `e`, `?`) re-prompt without returning. In non-TTY mode
    the default is `n` (the safest answer when nobody is watching).
    """
    if console is None:
        console = Console()
    if is_tty is None:
        try:
            is_tty = sys.stdin.isatty()
        except (AttributeError, ValueError):
            is_tty = False

    if not is_tty:
        console.print(
            "[yellow]Non-TTY mode: approval defaults to 'n' "
            "(use --auto-approve to bypass)[/yellow]"
        )
        return "n"

    while True:
        render_evidence(
            spec,
            workflow_state,
            evidence_lines=workflow_state.get("evidence_lines", 30),
            console=console,
        )
        try:
            raw = input_fn("Approve and push? [y/n/f/d/s/e/r/?] ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return "n"
        if raw in ("y", "n", "s", "r"):
            return raw
        if raw == "?":
            console.print(APPROVAL_HELP)
            continue
        if raw == "f":
            wf = workflow_state.get("workflow_result")
            chunks = []
            if wf is not None:
                for k in ("red", "green"):
                    tv = wf.test_results.get(k)
                    if tv is not None:
                        chunks.append(f"--- {k} test ---")
                        chunks.extend(tv.stdout_tail)
                        chunks.extend(tv.stderr_tail)
            chunks.append("--- writeup ---")
            chunks.append(_read_head(spec.artifacts.writeup, 9999))
            chunks.append("--- pr body ---")
            chunks.append(_read_head(spec.artifacts.pr_body, 9999))
            _open_pager("\n".join(chunks), pager=pager)
            continue
        if raw == "d":
            wf = workflow_state.get("workflow_result")
            if wf is not None and wf.green_commit_shas:
                _open_pager(
                    "git show " + " ".join(wf.green_commit_shas),
                    pager=pager,
                )
            else:
                console.print("(no green commits to show)")
            continue
        if raw == "e":
            _open_editor(str(spec.artifacts.pr_body), editor=editor)
            continue
        console.print(f"Unrecognized: {raw!r}. Type '?' for help.")
