"""Tests for the v0.3.1 Progress + Evidence renderers' pre_test paths.

Covers:
  - Progress.pre_test_check_failed prints the suggested fix block.
  - Progress.pre_test_check_ok / pre_test_check_skipped wrappers.
  - Progress.post_pass2_ci_check_message renders the explainer block
    with the operator's spec_path embedded verbatim.
  - evidence._render_pre_test_row handles the OK / FAILED / SKIPPED
    branches of the workflow_result.

These tests fill the coverage gaps for the progress/evidence modules
that the existing test suite doesn't hit (since the v0.3.1 renderers
are new).
"""

from __future__ import annotations

import io
import pathlib

from rich.console import Console

from bugspec.evidence import render_annotated_tree
from bugspec.progress import Progress
from bugspec.workflow import StepOutcome, WorkflowResult


def _console() -> Console:
    return Console(file=io.StringIO(), width=200, force_terminal=False)


def _output(c: Console) -> str:
    return c.file.getvalue()


# --- Progress: pre_test_check banners ---------------------------------------


def test_pre_test_check_failed_emits_suggested_fix() -> None:
    c = _console()
    p = Progress(console=c)
    p.step_start(10, "pre_test_check")
    p.pre_test_check_failed(
        command="mvn -pl gson spotless:check",
        exit_code=1,
        log_path="/tmp/step10.pre-test-check.stdout.log",
        suggested_fix="mvn -pl gson spotless:apply",
        spec_path=pathlib.Path("/repo/specs/001.yaml"),
    )
    out = _output(c)
    assert "FAILED" in out
    assert "mvn -pl gson spotless:check" in out
    assert "mvn -pl gson spotless:apply" in out
    assert "bugspec abort /repo/specs/001.yaml" in out
    assert "bugspec process /repo/specs/001.yaml" in out


def test_pre_test_check_failed_without_spec_path_omits_rerun_block() -> None:
    c = _console()
    p = Progress(console=c)
    p.step_start(10, "pre_test_check")
    p.pre_test_check_failed(
        command="foo --check",
        exit_code=2,
        log_path="/tmp/log",
        suggested_fix="foo --fix",
    )
    out = _output(c)
    assert "FAILED" in out
    assert "foo --check" in out
    # When spec_path is absent the renderer skips the abort+process block.
    assert "bugspec abort" not in out


def test_pre_test_check_ok_emits_exit_code() -> None:
    c = _console()
    p = Progress(console=c)
    p.step_start(10, "pre_test_check")
    p.pre_test_check_ok(exit_code=0)
    assert "OK" in _output(c)


def test_pre_test_check_skipped_emits_reason() -> None:
    c = _console()
    p = Progress(console=c)
    p.step_start(10, "pre_test_check")
    p.pre_test_check_skipped()
    out = _output(c)
    assert "SKIPPED" in out
    assert "pre_test_command" in out


# --- Progress: post-pass-2 CI check message --------------------------------


def test_post_pass2_ci_check_message_embeds_spec_path_verbatim() -> None:
    c = _console()
    p = Progress(console=c)
    p.post_pass2_ci_check_message(
        target_owner="google",
        target_repo="gson",
        spec_path="examples/gson_bugs/specs/001-BUG-001.yaml",
    )
    out = _output(c)
    # The exact spec_path the operator passed must appear copy-pasteable.
    assert (
        "bugspec check examples/gson_bugs/specs/001-BUG-001.yaml --watch"
    ) in out
    assert "bugspec check examples/gson_bugs/specs/001-BUG-001.yaml" in out
    assert "google/gson" in out
    assert "fix-prompt package" in out


def test_post_pass2_ci_check_message_quiet_mode_silenced() -> None:
    """In quiet mode, the post-pass-2 explainer is suppressed."""
    c = _console()
    p = Progress(console=c, quiet=True)
    p.post_pass2_ci_check_message(
        target_owner="g", target_repo="r",
        spec_path="x.yaml",
    )
    assert _output(c) == ""


# --- Evidence: pre_test_check row -------------------------------------------


def _make_spec_with_pre_test(pre_test_cmd: str | None):
    """Lightweight fake spec compatible with render_annotated_tree."""

    class _FakeCmd:
        command = "echo"
        expected_exit = "zero"
        expected_stdout_match = None
        expected_stdout_match_regex = None
        expected_stderr_match = None
        expected_stderr_match_regex = None
        timeout_seconds = 60
        pre_test_command = None
        pre_test_suggested_fix = None

    class _FakeSpec:
        sanity_tests = []
        red_test = _FakeCmd()
        green_test = _FakeCmd()

        def __init__(self, pt_cmd: str | None) -> None:
            self._pt = pt_cmd

        def effective_pre_test_command(self) -> str | None:
            return self._pt

        def effective_pre_test_suggested_fix(self) -> str | None:
            return None

    return _FakeSpec(pre_test_cmd)


def test_evidence_renders_pre_test_check_ok(tmp_path: pathlib.Path) -> None:
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    (log_dir / "step10.pre-test-check.stdout.log").write_text("ok\n")
    (log_dir / "step10.pre-test-check.stderr.log").write_text("")
    (log_dir / "step11.red-test.stdout.log").write_text("")
    (log_dir / "step11.red-test.stderr.log").write_text("")
    (log_dir / "step14.green-test.stdout.log").write_text("")
    (log_dir / "step14.green-test.stderr.log").write_text("")
    spec = _make_spec_with_pre_test("mvn spotless:check")
    wr = WorkflowResult(
        bug_id="x", status="SHIPPED",
        steps_executed=[
            StepOutcome(step_name="10.pre_test_check"),
        ],
    )
    c = _console()
    render_annotated_tree(spec, wr, log_dir, console=c)
    out = _output(c)
    assert "step10.pre-test-check.stdout.log" in out
    assert "Pre-test check" in out


def test_evidence_renders_pre_test_check_failed(
    tmp_path: pathlib.Path,
) -> None:
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    for basename in (
        "step10.pre-test-check",
        "step11.red-test",
        "step14.green-test",
    ):
        (log_dir / f"{basename}.stdout.log").write_text("x\n")
        (log_dir / f"{basename}.stderr.log").write_text("")
    spec = _make_spec_with_pre_test("mvn spotless:check")
    wr = WorkflowResult(
        bug_id="x", status="FAILED",
        steps_executed=[
            StepOutcome(
                step_name="10.pre_test_check",
                halted=True,
                halt_reason="exit=1",
            ),
        ],
    )
    c = _console()
    render_annotated_tree(spec, wr, log_dir, console=c)
    out = _output(c)
    # v0.3.2: the literal "FAILED" verdict string was dropped from the row
    # because the colored `FAIL` mark already conveys the status. The row
    # still emits "FAIL" exactly once.
    assert "Pre-test check" in out
    pre_lines = [ln for ln in out.splitlines() if "Pre-test check" in ln]
    assert pre_lines
    assert any("FAIL" in ln for ln in pre_lines)
    for ln in pre_lines:
        assert "FAIL FAILED" not in ln


def test_evidence_skips_pre_test_row_when_command_absent(
    tmp_path: pathlib.Path,
) -> None:
    """No pre_test_command → no row emitted (instead of redundant SKIPPED)."""
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    for basename in (
        "step11.red-test", "step14.green-test",
    ):
        (log_dir / f"{basename}.stdout.log").write_text("")
        (log_dir / f"{basename}.stderr.log").write_text("")
    spec = _make_spec_with_pre_test(None)
    wr = WorkflowResult(
        bug_id="x", status="SHIPPED", steps_executed=[],
    )
    c = _console()
    render_annotated_tree(spec, wr, log_dir, console=c)
    out = _output(c)
    assert "Pre-test check" not in out


def test_evidence_renders_pre_test_check_not_run(
    tmp_path: pathlib.Path,
) -> None:
    """No matching step_executed entry → row labelled (not run)."""
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    for basename in (
        "step10.pre-test-check", "step11.red-test", "step14.green-test",
    ):
        (log_dir / f"{basename}.stdout.log").write_text("")
        (log_dir / f"{basename}.stderr.log").write_text("")
    spec = _make_spec_with_pre_test("foo --check")
    wr = WorkflowResult(
        bug_id="x", status="FAILED", steps_executed=[],
    )
    c = _console()
    render_annotated_tree(spec, wr, log_dir, console=c)
    out = _output(c)
    assert "(not run)" in out
