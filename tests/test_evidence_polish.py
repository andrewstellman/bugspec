"""Tests for the v0.3.0 UX polish in bugspec.evidence.

Two fixes covered:
  - Fix 2a: empty stderr (and rarely-empty stdout) renders `(empty)` in
    muted text. Already partially landed in v0.2.0; v0.3.0 tightens to
    every stderr counterpart of red/green/sanity logs.
  - Fix 2b: when both `expected_stdout_match_regex` and
    `expected_stdout_match` are absent from a step's RESOLVED config,
    the tree row carries `(exit-only — no tests-ran check)` and the
    pass-1 verdict banner reports `WARN (exit-only)` for that step.

v0.3.2 follow-ons:
  - Pre_test_check tree row no longer doubles "OK" / "FAIL" — `{mark}`
    already conveys the verdict in color.
  - `_file_is_empty` now honors its docstring contract: 0-byte AND
    whitespace-only files (≤ 4 KB) both render `(empty)`.
"""

from __future__ import annotations

import io
import pathlib

import pytest
import yaml
from rich.console import Console

from bugspec.evidence import (
    _file_is_empty,
    render_annotated_tree,
)
from bugspec.spec import BugSpec
from bugspec.test_runners import VerificationResult
from bugspec.workflow import StepOutcome, WorkflowResult, verdicts_from_workflow


def _spec_data(*, red_has_regex: bool, green_has_regex: bool) -> dict:
    red_test = {
        "command": "echo r",
        "expected_exit": "nonzero",
    }
    if red_has_regex:
        red_test["expected_stdout_match_regex"] = r"Tests run: [1-9]"
    green_test = {
        "command": "echo g",
        "expected_exit": "zero",
    }
    if green_has_regex:
        green_test["expected_stdout_match_regex"] = r"Tests run: [1-9]"
    return {
        "bug_id": "BUG-X",
        "title": "polish test",
        "upstream": {"owner": "g", "repo": "r", "base_branch": "main"},
        "fork": {"owner": "as", "repo": "r"},
        "artifacts": {
            "red_patch": "r.patch",
            "green_patches": ["g.patch"],
            "pr_body": "b.md",
        },
        "branch": "qpb/x",
        "red_commit": {"message": "test"},
        "green_commits": [{"message": "fix"}],
        "red_test": red_test,
        "green_test": green_test,
        "pr": {"title": "fix"},
    }


def _write_spec(tmp_path: pathlib.Path, data: dict) -> BugSpec:
    (tmp_path / "r.patch").write_text("r")
    (tmp_path / "g.patch").write_text("g")
    (tmp_path / "b.md").write_text("body")
    spec_path = tmp_path / "spec.yaml"
    spec_path.write_text(yaml.safe_dump(data))
    return BugSpec.from_yaml(spec_path)


def _vr(exit_code: int) -> VerificationResult:
    return VerificationResult(
        command="echo x",
        exit_code=exit_code,
        duration_seconds=0.0,
        expected_exit_passed=True,
        stdout_match_passed=None,
        stderr_match_passed=None,
    )


def _render(spec: BugSpec, log_dir: pathlib.Path, result: WorkflowResult) -> str:
    buf = io.StringIO()
    console = Console(file=buf, width=200, no_color=True)
    render_annotated_tree(spec, result, log_dir, console=console)
    return buf.getvalue()


# --- Fix 2a: empty stderr ----------------------------------------------------


def test_empty_stderr_renders_empty_token(tmp_path: pathlib.Path) -> None:
    spec = _write_spec(
        tmp_path, _spec_data(red_has_regex=True, green_has_regex=True)
    )
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    # Red: stdout has the matching line, stderr is empty.
    (log_dir / "step11.red-test.stdout.log").write_text(
        "Tests run: 1, Failures: 1\n"
    )
    (log_dir / "step11.red-test.stderr.log").write_text("")
    # Green: same shape.
    (log_dir / "step14.green-test.stdout.log").write_text(
        "Tests run: 1, Failures: 0\n"
    )
    (log_dir / "step14.green-test.stderr.log").write_text("")

    result = WorkflowResult(
        bug_id=spec.bug_id, status="SHIPPED",
        test_results={"red": _vr(1), "green": _vr(0)},
    )
    out = _render(spec, log_dir, result)
    # Both stderr entries report (empty).
    assert out.count("(empty)") >= 2


def test_empty_stdout_also_renders_empty(tmp_path: pathlib.Path) -> None:
    # Rare but possible — a `--quiet` runner can produce empty stdout.
    # Verify the renderer doesn't crash + the stderr branch still fires.
    spec = _write_spec(
        tmp_path, _spec_data(red_has_regex=False, green_has_regex=False)
    )
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    (log_dir / "step11.red-test.stdout.log").write_text("")
    (log_dir / "step11.red-test.stderr.log").write_text("")
    (log_dir / "step14.green-test.stdout.log").write_text("")
    (log_dir / "step14.green-test.stderr.log").write_text("")

    result = WorkflowResult(
        bug_id=spec.bug_id, status="SHIPPED",
        test_results={"red": _vr(1), "green": _vr(0)},
    )
    out = _render(spec, log_dir, result)
    assert "(empty)" in out


# --- Fix 2b: no-regex warning in the tree ------------------------------------


def test_no_regex_step_renders_exit_only_warning(
    tmp_path: pathlib.Path,
) -> None:
    spec = _write_spec(
        tmp_path, _spec_data(red_has_regex=False, green_has_regex=True)
    )
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    (log_dir / "step11.red-test.stdout.log").write_text("some output\n")
    (log_dir / "step11.red-test.stderr.log").write_text("")
    (log_dir / "step14.green-test.stdout.log").write_text(
        "Tests run: 1, Failures: 0\n"
    )
    (log_dir / "step14.green-test.stderr.log").write_text("")

    result = WorkflowResult(
        bug_id=spec.bug_id, status="SHIPPED",
        test_results={"red": _vr(1), "green": _vr(0)},
    )
    out = _render(spec, log_dir, result)
    # Red row shows exit-only warning, green row does NOT.
    assert "exit-only" in out
    # Green row's bracket doesn't include the warning text.
    green_lines = [ln for ln in out.splitlines() if "Green test" in ln]
    assert green_lines
    for ln in green_lines:
        assert "exit-only" not in ln


def test_step_with_regex_does_not_render_exit_only_warning(
    tmp_path: pathlib.Path,
) -> None:
    spec = _write_spec(
        tmp_path, _spec_data(red_has_regex=True, green_has_regex=True)
    )
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    (log_dir / "step11.red-test.stdout.log").write_text(
        "Tests run: 1, Failures: 1\n"
    )
    (log_dir / "step11.red-test.stderr.log").write_text("")
    (log_dir / "step14.green-test.stdout.log").write_text(
        "Tests run: 1, Failures: 0\n"
    )
    (log_dir / "step14.green-test.stderr.log").write_text("")

    result = WorkflowResult(
        bug_id=spec.bug_id, status="SHIPPED",
        test_results={"red": _vr(1), "green": _vr(0)},
    )
    out = _render(spec, log_dir, result)
    assert "exit-only" not in out


# --- Fix 2b: verdict banner --------------------------------------------------


def test_verdicts_from_workflow_marks_step_without_regex_as_ok_exit_only(
    tmp_path: pathlib.Path,
) -> None:
    spec = _write_spec(
        tmp_path, _spec_data(red_has_regex=False, green_has_regex=True)
    )
    result = WorkflowResult(
        bug_id=spec.bug_id, status="SHIPPED",
        test_results={"red": _vr(1), "green": _vr(0)},
    )
    verdicts = verdicts_from_workflow(result, spec)
    assert verdicts["red"] == "ok-exit-only"
    assert verdicts["green"] == "ok"


def test_verdicts_from_workflow_without_spec_collapses_to_ok(
    tmp_path: pathlib.Path,
) -> None:
    """Backwards-compatible call signature: verdicts_from_workflow(result)."""
    spec = _write_spec(
        tmp_path, _spec_data(red_has_regex=False, green_has_regex=True)
    )
    result = WorkflowResult(
        bug_id=spec.bug_id, status="SHIPPED",
        test_results={"red": _vr(1), "green": _vr(0)},
    )
    verdicts = verdicts_from_workflow(result)
    # No spec passed → exit-only state cannot be detected, so collapses to ok.
    assert verdicts["red"] == "ok"


def test_pass1_banner_renders_warn_exit_only(tmp_path: pathlib.Path) -> None:
    from bugspec.progress import Progress

    buf = io.StringIO()
    console = Console(file=buf, width=200, no_color=True)
    progress = Progress(console=console, total_steps=14)
    progress.pass1_complete_banner(
        {"red": "ok-exit-only", "green": "ok", "sanity": "ok"},
        tmp_path / "spec.yaml",
    )
    out = buf.getvalue()
    assert "red WARN (exit-only)" in out
    assert "green OK" in out


# --- v0.3.2: pre_test_check row no longer doubles OK / FAIL ------------------


def _spec_with_pre_test(red_has_regex: bool = True) -> dict:
    data = _spec_data(red_has_regex=red_has_regex, green_has_regex=True)
    data["pre_test_command"] = "true"
    return data


def test_pre_test_check_ok_row_has_no_duplicate_ok(
    tmp_path: pathlib.Path,
) -> None:
    """OK row renders `← Pre-test check: OK` — not `OK OK`.

    v0.3.1 emitted `{mark} {verdict}` where `{mark}` was the colored "OK"
    glyph and `{verdict}` was the literal string "OK". v0.3.2 drops the
    redundant verdict; the color-marked glyph carries the signal alone.
    """
    spec = _write_spec(tmp_path, _spec_with_pre_test())
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    (log_dir / "step10.pre-test-check.stdout.log").write_text("ok\n")
    (log_dir / "step10.pre-test-check.stderr.log").write_text("")
    (log_dir / "step11.red-test.stdout.log").write_text(
        "Tests run: 1, Failures: 1\n"
    )
    (log_dir / "step11.red-test.stderr.log").write_text("")
    (log_dir / "step14.green-test.stdout.log").write_text(
        "Tests run: 1, Failures: 0\n"
    )
    (log_dir / "step14.green-test.stderr.log").write_text("")

    result = WorkflowResult(
        bug_id=spec.bug_id,
        status="SHIPPED",
        test_results={"red": _vr(1), "green": _vr(0)},
        steps_executed=[
            StepOutcome(step_name="10.pre_test_check"),
        ],
    )
    out = _render(spec, log_dir, result)
    pre_lines = [ln for ln in out.splitlines() if "Pre-test check" in ln]
    assert pre_lines, "no pre-test-check row rendered"
    for ln in pre_lines:
        # The line must contain exactly one OK glyph, not the literal
        # "OK OK" pair from the v0.3.1 bug.
        assert "OK OK" not in ln
        assert ln.count("OK") == 1


def test_pre_test_check_fail_row_has_no_duplicate_fail(
    tmp_path: pathlib.Path,
) -> None:
    """FAIL row renders `← Pre-test check: FAIL` — not `FAIL FAILED`."""
    spec = _write_spec(tmp_path, _spec_with_pre_test())
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    (log_dir / "step10.pre-test-check.stdout.log").write_text(
        "spotless violation\n"
    )
    (log_dir / "step10.pre-test-check.stderr.log").write_text("")

    result = WorkflowResult(
        bug_id=spec.bug_id,
        status="FAILED",
        test_results={},
        steps_executed=[
            StepOutcome(
                step_name="10.pre_test_check",
                halted=True,
                halt_reason="pre-test check failed",
            ),
        ],
    )
    out = _render(spec, log_dir, result)
    pre_lines = [ln for ln in out.splitlines() if "Pre-test check" in ln]
    assert pre_lines, "no pre-test-check row rendered"
    for ln in pre_lines:
        assert "FAIL FAILED" not in ln
        # Exactly one FAIL glyph, no trailing FAILED word.
        assert ln.count("FAIL") == 1


def test_pre_test_check_skipped_row_still_renders(
    tmp_path: pathlib.Path,
) -> None:
    """SKIPPED branch unchanged — still renders the verdict label."""
    spec = _write_spec(tmp_path, _spec_with_pre_test())
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    (log_dir / "step10.pre-test-check.stdout.log").write_text("")
    (log_dir / "step10.pre-test-check.stderr.log").write_text("")
    (log_dir / "step11.red-test.stdout.log").write_text(
        "Tests run: 1, Failures: 1\n"
    )
    (log_dir / "step11.red-test.stderr.log").write_text("")
    (log_dir / "step14.green-test.stdout.log").write_text(
        "Tests run: 1, Failures: 0\n"
    )
    (log_dir / "step14.green-test.stderr.log").write_text("")

    result = WorkflowResult(
        bug_id=spec.bug_id,
        status="SHIPPED",
        test_results={"red": _vr(1), "green": _vr(0)},
        steps_executed=[
            StepOutcome(step_name="10.pre_test_check", skipped=True),
        ],
    )
    out = _render(spec, log_dir, result)
    pre_lines = [ln for ln in out.splitlines() if "Pre-test check" in ln]
    assert pre_lines, "no pre-test-check row rendered"
    assert any("SKIPPED" in ln for ln in pre_lines)


# --- v0.3.2: _file_is_empty whitespace-only contract -------------------------


def test_file_is_empty_zero_bytes(tmp_path: pathlib.Path) -> None:
    p = tmp_path / "empty.log"
    p.write_bytes(b"")
    assert _file_is_empty(p) is True


def test_file_is_empty_single_newline(tmp_path: pathlib.Path) -> None:
    """Subprocess stderr files often have a trailing newline; treat as empty."""
    p = tmp_path / "newline.log"
    p.write_text("\n")
    assert _file_is_empty(p) is True


def test_file_is_empty_whitespace_only(tmp_path: pathlib.Path) -> None:
    p = tmp_path / "ws.log"
    p.write_text("   \n  \t\n")
    assert _file_is_empty(p) is True


def test_file_is_empty_with_real_content_is_false(
    tmp_path: pathlib.Path,
) -> None:
    p = tmp_path / "real.log"
    p.write_text("real content\n")
    assert _file_is_empty(p) is False


def test_file_is_empty_nonexistent_path_is_true(
    tmp_path: pathlib.Path,
) -> None:
    """OSError on stat (no such file) is treated as empty."""
    p = tmp_path / "does-not-exist.log"
    assert _file_is_empty(p) is True


def test_file_is_empty_large_file_short_circuits_to_false(
    tmp_path: pathlib.Path,
) -> None:
    """Files > 4 KB skip the read+strip step and return False eagerly."""
    p = tmp_path / "big.log"
    # 5 KB of spaces would be "whitespace-only" semantically, but we
    # short-circuit to avoid reading large files into memory — anything
    # bigger than the threshold is treated as non-empty.
    p.write_text(" " * 5000)
    assert _file_is_empty(p) is False
