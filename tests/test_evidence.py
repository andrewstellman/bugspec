"""Unit tests for bugspec.evidence (v0.2.0 annotated tree).

Coverage floor: ≥75%.

Tests cover the regex-match finder + verdict logic that drives the
end-of-pass-1 log tree. The 4-runner fixture suite (`test_annotated_tree.py`)
covers the broader rendering across Maven / pytest / Jest / go.
"""

from __future__ import annotations

import io
import pathlib

import pytest
import yaml
from rich.console import Console

from bugspec.evidence import (
    find_regex_match_in_log,
    render_annotated_tree,
)
from bugspec.spec import BugSpec
from bugspec.test_runners import VerificationResult
from bugspec.workflow import WorkflowResult


def _spec_data() -> dict:
    return {
        "bug_id": "BUG-T",
        "title": "evidence test",
        "upstream": {"owner": "google", "repo": "gson", "base_branch": "main"},
        "fork": {"owner": "as", "repo": "gson"},
        "artifacts": {
            "red_patch": "r.patch",
            "green_patches": ["g.patch"],
            "pr_body": "b.md",
        },
        "branch": "qpb/bug-t",
        "red_commit": {"message": "test: red"},
        "green_commits": [{"message": "fix: green"}],
        "red_test": {
            "command": "echo r",
            "expected_exit": "nonzero",
            "expected_stdout_match_regex": r"Tests run: \d+, Failures: \d+",
        },
        "green_test": {
            "command": "echo g",
            "expected_exit": "zero",
            "expected_stdout_match_regex": r"Tests run: [1-9]",
        },
        "pr": {"title": "fix: x"},
    }


@pytest.fixture
def spec(tmp_path: pathlib.Path) -> BugSpec:
    (tmp_path / "r.patch").write_text("r")
    (tmp_path / "g.patch").write_text("g")
    (tmp_path / "b.md").write_text("body")
    yaml_path = tmp_path / "spec.yaml"
    yaml_path.write_text(yaml.safe_dump(_spec_data()))
    return BugSpec.from_yaml(yaml_path)


def _pass_tv(exit_code: int = 0) -> VerificationResult:
    return VerificationResult(
        command="x",
        exit_code=exit_code,
        duration_seconds=0.1,
        expected_exit_passed=True,
        stdout_match_passed=True,
        stderr_match_passed=None,
        stdout_tail=["pass"],
        stderr_tail=[],
    )


# --- find_regex_match_in_log -------------------------------------------------


def test_find_regex_returns_line_and_truncated_content(
    tmp_path: pathlib.Path,
) -> None:
    log = tmp_path / "out.log"
    log.write_text(
        "line one\nline two\n[ERROR] Tests run: 1, Failures: 1, Errors: 0\n"
    )
    out = find_regex_match_in_log(log, r"Tests run: \d+, Failures: \d+")
    assert out is not None
    line_no, content = out
    assert line_no == 3
    assert "Tests run: 1, Failures: 1" in content


def test_find_regex_returns_none_when_no_match(
    tmp_path: pathlib.Path,
) -> None:
    log = tmp_path / "out.log"
    log.write_text("nothing interesting\n")
    assert find_regex_match_in_log(log, r"WILL_NOT_MATCH") is None


def test_find_regex_returns_none_when_pattern_none(
    tmp_path: pathlib.Path,
) -> None:
    log = tmp_path / "out.log"
    log.write_text("anything\n")
    assert find_regex_match_in_log(log, None) is None


def test_find_regex_returns_none_when_log_missing(
    tmp_path: pathlib.Path,
) -> None:
    assert find_regex_match_in_log(tmp_path / "no.log", r".") is None


def test_find_regex_truncates_long_lines(tmp_path: pathlib.Path) -> None:
    log = tmp_path / "out.log"
    long = "x" * 200 + " Tests run: 1, Failures: 1"
    log.write_text(long + "\n")
    out = find_regex_match_in_log(log, r"Tests run: 1")
    assert out is not None
    _, content = out
    assert len(content) <= 100
    assert content.endswith("...")


def test_find_regex_falls_back_to_literal(
    tmp_path: pathlib.Path,
) -> None:
    log = tmp_path / "out.log"
    log.write_text("line\nBUILD FAILURE\nother\n")
    out = find_regex_match_in_log(log, None, literal="BUILD FAILURE")
    assert out is not None
    line_no, _ = out
    assert line_no == 2


# --- render_annotated_tree ---------------------------------------------------


def _make_log(path: pathlib.Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)


def test_render_tree_includes_matched_line(
    spec, tmp_path: pathlib.Path
) -> None:
    log_dir = tmp_path / "logs"
    _make_log(
        log_dir / "step10.red-test.stdout.log",
        "line1\nline2\n[ERROR] Tests run: 1, Failures: 1, Errors: 0\n",
    )
    _make_log(log_dir / "step10.red-test.stderr.log", "")
    _make_log(
        log_dir / "step13.green-test.stdout.log",
        "line1\n[INFO] Tests run: 1, Failures: 0, Errors: 0\n",
    )
    _make_log(log_dir / "step13.green-test.stderr.log", "")

    wr = WorkflowResult(
        bug_id="BUG-T", status="SHIPPED",
        test_results={
            "red": _pass_tv(exit_code=1),
            "green": _pass_tv(exit_code=0),
        },
    )
    buf = io.StringIO()
    console = Console(file=buf, force_terminal=False, width=200)
    render_annotated_tree(spec, wr, log_dir, console=console)
    output = buf.getvalue()
    assert "step10.red-test.stdout.log" in output
    assert "VERIFIED_RED" in output
    assert "matched on line 3" in output
    assert "VERIFIED_GREEN" in output
    assert "matched on line 2" in output


def test_render_tree_shows_empty_stderr_marker(
    spec, tmp_path: pathlib.Path
) -> None:
    log_dir = tmp_path / "logs"
    _make_log(log_dir / "step10.red-test.stdout.log", "x\n")
    _make_log(log_dir / "step10.red-test.stderr.log", "")
    _make_log(log_dir / "step13.green-test.stdout.log", "Tests run: 1\n")
    _make_log(log_dir / "step13.green-test.stderr.log", "")

    wr = WorkflowResult(
        bug_id="BUG-T", status="SHIPPED",
        test_results={
            "red": _pass_tv(exit_code=1),
            "green": _pass_tv(exit_code=0),
        },
    )
    buf = io.StringIO()
    console = Console(file=buf, force_terminal=False, width=200)
    render_annotated_tree(spec, wr, log_dir, console=console)
    assert "(empty)" in buf.getvalue()


def test_render_tree_dry_run_placeholder(
    spec, tmp_path: pathlib.Path
) -> None:
    """Workflow result with no test_results (dry-run) prints (not run)."""
    wr = WorkflowResult(bug_id="BUG-T", status="SKIPPED")
    buf = io.StringIO()
    console = Console(file=buf, force_terminal=False, width=200)
    render_annotated_tree(spec, wr, tmp_path / "logs", console=console)
    output = buf.getvalue()
    assert "(not run)" in output


def test_render_tree_sanity_pass_and_fail(
    tmp_path: pathlib.Path,
) -> None:
    """Sanity rows render PASS for tv.passed=True and FAIL otherwise."""
    # Build a spec with two sanity tests.
    (tmp_path / "r.patch").write_text("r")
    (tmp_path / "g.patch").write_text("g")
    (tmp_path / "b.md").write_text("body")
    data = _spec_data()
    data["sanity_tests"] = [
        {"name": "S-good", "command": "echo s", "expected_exit": "zero"},
        {"name": "S-bad", "command": "echo b", "expected_exit": "zero"},
    ]
    yaml_path = tmp_path / "spec.yaml"
    yaml_path.write_text(yaml.safe_dump(data))
    spec = BugSpec.from_yaml(yaml_path)

    log_dir = tmp_path / "logs"
    # Pre-create stdout files; stderr left non-empty for one, empty for other.
    for i in range(2):
        (log_dir).mkdir(parents=True, exist_ok=True)
        (log_dir / f"step14.sanity-{i}.stdout.log").write_text("Tests run: 1\n")
        (log_dir / f"step10.red-test.stdout.log").write_text("Tests run: 1, Failures: 1\n")
        (log_dir / "step13.green-test.stdout.log").write_text("Tests run: 1\n")
        (log_dir / "step10.red-test.stderr.log").write_text("")
        (log_dir / "step13.green-test.stderr.log").write_text("")
    # Sanity 0 has empty stderr; sanity 1 has non-empty stderr.
    (log_dir / "step14.sanity-0.stderr.log").write_text("")
    (log_dir / "step14.sanity-1.stderr.log").write_text("non-empty diagnostic")

    pass_tv = VerificationResult(
        command="x", exit_code=0, duration_seconds=0.1,
        expected_exit_passed=True, stdout_match_passed=None,
        stderr_match_passed=None,
        stdout_tail=[], stderr_tail=[],
    )
    fail_tv = VerificationResult(
        command="x", exit_code=1, duration_seconds=0.1,
        expected_exit_passed=False, stdout_match_passed=None,
        stderr_match_passed=None,
        stdout_tail=[], stderr_tail=[],
    )
    wr = WorkflowResult(
        bug_id="BUG-T", status="SHIPPED",
        test_results={
            "red": pass_tv, "green": pass_tv,
            "sanity": [pass_tv, fail_tv],
        },
    )
    buf = io.StringIO()
    console = Console(file=buf, force_terminal=False, width=200)
    render_annotated_tree(spec, wr, log_dir, console=console)
    out = buf.getvalue()
    assert "S-good" in out
    assert "S-bad" in out
    assert "PASS" in out
    assert "FAIL" in out
    # The non-empty stderr branch printed the filename without "(empty)".
    assert "step14.sanity-1.stderr.log" in out
