"""Annotated tree rendering across 4 test runners.

Verifies `evidence.render_annotated_tree` produces the right matched-line
+ verdict for the characteristic "tests ran" idioms in Maven, pytest,
Jest, and `go test` output.
"""

from __future__ import annotations

import io
import pathlib

import pytest
import yaml
from rich.console import Console

from bugspec.evidence import find_regex_match_in_log, render_annotated_tree
from bugspec.spec import BugSpec
from bugspec.test_runners import VerificationResult
from bugspec.workflow import WorkflowResult


# --- Runner fixtures ---------------------------------------------------------


MAVEN_FAIL = """\
[INFO] Running com.foo.BarTest
[ERROR] Tests run: 1, Failures: 1, Errors: 0, Skipped: 0
[INFO] BUILD FAILURE
"""

MAVEN_PASS = """\
[INFO] Running com.foo.BarTest
[INFO] Tests run: 1, Failures: 0, Errors: 0, Skipped: 0
[INFO] BUILD SUCCESS
"""

PYTEST_FAIL = """\
============================= test session starts ==============================
test_foo.py F                                                            [100%]
========================= 1 failed in 0.05s ===================================
"""

PYTEST_PASS = """\
============================= test session starts ==============================
test_foo.py .                                                            [100%]
========================== 1 passed in 0.05s ==================================
"""

JEST_FAIL = """\
 FAIL  src/foo.test.js
Tests:       1 failed, 0 passed, 1 total
"""

JEST_PASS = """\
 PASS  src/foo.test.js
Tests:       1 passed, 1 total
"""

GO_FAIL = """\
--- FAIL: TestFoo (0.00s)
FAIL    foo    0.001s
"""

GO_PASS = """\
--- PASS: TestFoo (0.00s)
PASS
ok      foo    0.001s
"""


def _make_spec(
    tmp_path: pathlib.Path,
    red_regex: str,
    green_regex: str,
) -> BugSpec:
    (tmp_path / "r.patch").write_text("r")
    (tmp_path / "g.patch").write_text("g")
    (tmp_path / "b.md").write_text("body")
    data = {
        "bug_id": "BUG-RUNNER",
        "title": "runner test",
        "upstream": {"owner": "g", "repo": "r", "base_branch": "main"},
        "fork": {"owner": "a", "repo": "r"},
        "artifacts": {
            "red_patch": "r.patch",
            "green_patches": ["g.patch"],
            "pr_body": "b.md",
        },
        "branch": "qpb/x",
        "red_commit": {"message": "test: red"},
        "green_commits": [{"message": "fix: green"}],
        "red_test": {
            "command": "x",
            "expected_exit": "nonzero",
            "expected_stdout_match_regex": red_regex,
        },
        "green_test": {
            "command": "x",
            "expected_exit": "zero",
            "expected_stdout_match_regex": green_regex,
        },
        "pr": {"title": "fix: x"},
    }
    p = tmp_path / "spec.yaml"
    p.write_text(yaml.safe_dump(data))
    return BugSpec.from_yaml(p)


def _make_log(p: pathlib.Path, content: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content)


def _pass_tv(exit_code: int) -> VerificationResult:
    return VerificationResult(
        command="x",
        exit_code=exit_code,
        duration_seconds=0.1,
        expected_exit_passed=True,
        stdout_match_passed=True,
        stderr_match_passed=None,
        stdout_tail=[],
        stderr_tail=[],
    )


# --- find_regex_match_in_log per runner --------------------------------------


@pytest.mark.parametrize(
    "content,pattern,expect_line",
    [
        (MAVEN_FAIL, r"Tests run: \d+, Failures: \d+", 2),
        (MAVEN_PASS, r"Tests run: \d+, Failures: 0", 2),
        (PYTEST_FAIL, r"\d+ failed", 3),
        (PYTEST_PASS, r"\d+ passed", 3),
        (JEST_FAIL, r"Tests:\s+\d+ failed", 2),
        (JEST_PASS, r"Tests:\s+\d+ passed", 2),
        (GO_FAIL, r"^--- FAIL", 1),
        (GO_PASS, r"^--- PASS", 1),
    ],
)
def test_regex_match_per_runner(
    tmp_path: pathlib.Path, content: str, pattern: str, expect_line: int
) -> None:
    log = tmp_path / "out.log"
    log.write_text(content)
    out = find_regex_match_in_log(log, pattern)
    assert out is not None, f"pattern {pattern!r} didn't match in {content!r}"
    line_no, _ = out
    assert line_no == expect_line


# --- Full tree rendering per runner ------------------------------------------


@pytest.mark.parametrize(
    "red_content,green_content,red_regex,green_regex",
    [
        (MAVEN_FAIL, MAVEN_PASS,
         r"Tests run: \d+, Failures: \d+", r"Tests run: \d+, Failures: 0"),
        (PYTEST_FAIL, PYTEST_PASS, r"\d+ failed", r"\d+ passed"),
        (JEST_FAIL, JEST_PASS,
         r"Tests:\s+\d+ failed", r"Tests:\s+\d+ passed"),
        (GO_FAIL, GO_PASS, r"^--- FAIL", r"^--- PASS"),
    ],
)
def test_render_tree_renders_runner_evidence(
    tmp_path: pathlib.Path,
    red_content: str,
    green_content: str,
    red_regex: str,
    green_regex: str,
) -> None:
    spec = _make_spec(tmp_path, red_regex, green_regex)
    log_dir = tmp_path / "logs"
    _make_log(log_dir / "step10.red-test.stdout.log", red_content)
    _make_log(log_dir / "step10.red-test.stderr.log", "")
    _make_log(log_dir / "step13.green-test.stdout.log", green_content)
    _make_log(log_dir / "step13.green-test.stderr.log", "")

    wr = WorkflowResult(
        bug_id="BUG-RUNNER", status="SHIPPED",
        test_results={
            "red": _pass_tv(1),
            "green": _pass_tv(0),
        },
    )
    buf = io.StringIO()
    console = Console(file=buf, force_terminal=False, width=200)
    render_annotated_tree(spec, wr, log_dir, console=console)
    output = buf.getvalue()
    assert "VERIFIED_RED" in output
    assert "VERIFIED_GREEN" in output
    assert "matched on line" in output


# --- Truncation -------------------------------------------------------------


def test_render_tree_truncates_long_lines(tmp_path: pathlib.Path) -> None:
    spec = _make_spec(tmp_path, r"FOOBAR", r"FOOBAR")
    log_dir = tmp_path / "logs"
    huge = "X" * 500 + " FOOBAR"
    _make_log(log_dir / "step10.red-test.stdout.log", huge + "\n")
    _make_log(log_dir / "step10.red-test.stderr.log", "")
    _make_log(log_dir / "step13.green-test.stdout.log", "FOOBAR\n")
    _make_log(log_dir / "step13.green-test.stderr.log", "")
    wr = WorkflowResult(
        bug_id="BUG-RUNNER", status="SHIPPED",
        test_results={"red": _pass_tv(1), "green": _pass_tv(0)},
    )
    buf = io.StringIO()
    console = Console(file=buf, force_terminal=False, width=400)
    render_annotated_tree(spec, wr, log_dir, console=console)
    output = buf.getvalue()
    # No single matched line in output should be >150 chars (100 limit
    # plus surrounding indentation).
    for ln in output.splitlines():
        if "X" * 60 in ln:
            assert len(ln) < 200
