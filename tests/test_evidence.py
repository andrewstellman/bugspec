"""Unit tests for bugspec.evidence.

Coverage target per design acceptance criterion #7: >=70% line coverage.
"""

from __future__ import annotations

import io
import pathlib

import pytest
import yaml
from rich.console import Console

from bugspec.evidence import (
    APPROVAL_HELP,
    _read_head,
    _tail_lines,
    approval_gate,
    render_evidence,
)
from bugspec.spec import BugSpec
from bugspec.test_runners import VerificationResult
from bugspec.workflow import WorkflowResult


def _spec_data() -> dict:
    return {
        "bug_id": "BUG-T",
        "title": "test",
        "upstream": {"owner": "google", "repo": "gson", "base_branch": "main"},
        "fork": {"owner": "as", "repo": "gson"},
        "artifacts": {
            "red_patch": "r.patch",
            "green_patches": ["g.patch"],
            "pr_body": "b.md",
            "writeup": "w.md",
        },
        "branch": "qpb/bug-t",
        "red_commit": {"message": "test: red\nbody"},
        "green_commits": [{"message": "fix: green\nbody"}],
        "red_test": {"command": "echo r", "expected_exit": "nonzero"},
        "green_test": {"command": "echo g", "expected_exit": "zero"},
        "pr": {"title": "fix: x"},
        "sanity_tests": [
            {"name": "S1", "command": "echo s", "expected_exit": "zero"}
        ],
    }


@pytest.fixture
def spec(tmp_path: pathlib.Path) -> BugSpec:
    (tmp_path / "r.patch").write_text("r")
    (tmp_path / "g.patch").write_text("g")
    (tmp_path / "b.md").write_text("pr body content\nline2\n")
    (tmp_path / "w.md").write_text("writeup content\nline2\n")
    yaml_path = tmp_path / "spec.yaml"
    yaml_path.write_text(yaml.safe_dump(_spec_data()))
    return BugSpec.from_yaml(yaml_path)


def _pass_tv(tail: list[str] | None = None) -> VerificationResult:
    return VerificationResult(
        command="x",
        exit_code=0,
        duration_seconds=0.1,
        expected_exit_passed=True,
        stdout_match_passed=True,
        stderr_match_passed=None,
        stdout_tail=tail or ["line a", "line b", "line c"],
        stderr_tail=[],
    )


def test_read_head_returns_first_n_lines(tmp_path: pathlib.Path) -> None:
    f = tmp_path / "long.md"
    f.write_text("\n".join(f"line{i}" for i in range(200)))
    head = _read_head(f, n=5)
    assert head.splitlines() == ["line0", "line1", "line2", "line3", "line4"]


def test_read_head_handles_none() -> None:
    assert "no file" in _read_head(None)


def test_read_head_handles_missing(tmp_path: pathlib.Path) -> None:
    out = _read_head(tmp_path / "nope.md")
    assert "could not read" in out


def test_tail_lines_empty() -> None:
    assert _tail_lines([], 5) == "(no output)"


def test_tail_lines_caps_at_n() -> None:
    assert _tail_lines(["a", "b", "c", "d"], 2) == "c\nd"


def test_render_evidence_smoke(spec) -> None:
    """Render runs without error and includes key strings."""
    wr = WorkflowResult(
        bug_id=spec.bug_id,
        status="FAILED",
        red_commit_sha="rrrrrr",
        green_commit_shas=["gggggg"],
        test_results={
            "red": _pass_tv(["red tail 1", "red tail 2"]),
            "green": _pass_tv(["green tail 1"]),
            "sanity": [_pass_tv(["sanity tail"])],
        },
    )
    buf = io.StringIO()
    console = Console(file=buf, force_terminal=False, width=120)
    render_evidence(
        spec, {"workflow_result": wr}, evidence_lines=30, console=console
    )
    output = buf.getvalue()
    assert "BUG-T" in output
    assert "Branch:" in output
    assert "Commit chain" in output
    assert "rrrrrr" in output
    assert "gggggg" in output
    assert "Red test" in output
    assert "Green test" in output
    assert "Sanity tests" in output
    assert "S1" in output
    assert "writeup content" in output
    assert "pr body content" in output
    assert "Approve and push?" in output


def test_render_evidence_no_workflow_result(spec) -> None:
    """Gracefully handles empty state."""
    buf = io.StringIO()
    console = Console(file=buf, force_terminal=False, width=120)
    render_evidence(spec, {}, console=console)
    output = buf.getvalue()
    assert "BUG-T" in output
    assert "no red test result" in output


def test_approval_gate_non_tty_returns_n(spec) -> None:
    buf = io.StringIO()
    console = Console(file=buf, force_terminal=False, width=120)
    out = approval_gate(spec, {}, console=console, is_tty=False)
    assert out == "n"


def test_approval_gate_y(spec) -> None:
    buf = io.StringIO()
    console = Console(file=buf, force_terminal=False, width=120)
    wr = WorkflowResult(bug_id=spec.bug_id, status="FAILED")
    out = approval_gate(
        spec,
        {"workflow_result": wr},
        console=console,
        is_tty=True,
        input_fn=lambda _: "y",
    )
    assert out == "y"


def test_approval_gate_n(spec) -> None:
    buf = io.StringIO()
    console = Console(file=buf, force_terminal=False, width=120)
    wr = WorkflowResult(bug_id=spec.bug_id, status="FAILED")
    out = approval_gate(
        spec,
        {"workflow_result": wr},
        console=console,
        is_tty=True,
        input_fn=lambda _: "n",
    )
    assert out == "n"


def test_approval_gate_s_skips(spec) -> None:
    buf = io.StringIO()
    console = Console(file=buf, force_terminal=False, width=120)
    wr = WorkflowResult(bug_id=spec.bug_id, status="FAILED")
    out = approval_gate(
        spec,
        {"workflow_result": wr},
        console=console,
        is_tty=True,
        input_fn=lambda _: "s",
    )
    assert out == "s"


def test_approval_gate_help_then_y(spec) -> None:
    buf = io.StringIO()
    console = Console(file=buf, force_terminal=False, width=120)
    wr = WorkflowResult(bug_id=spec.bug_id, status="FAILED")
    answers = iter(["?", "y"])
    out = approval_gate(
        spec,
        {"workflow_result": wr},
        console=console,
        is_tty=True,
        input_fn=lambda _: next(answers),
    )
    assert out == "y"
    assert APPROVAL_HELP[:10] in buf.getvalue()


def test_approval_gate_invalid_reprompts(spec) -> None:
    buf = io.StringIO()
    console = Console(file=buf, force_terminal=False, width=120)
    wr = WorkflowResult(bug_id=spec.bug_id, status="FAILED")
    answers = iter(["q", "n"])
    out = approval_gate(
        spec,
        {"workflow_result": wr},
        console=console,
        is_tty=True,
        input_fn=lambda _: next(answers),
    )
    assert out == "n"
    assert "Unrecognized" in buf.getvalue()


def test_approval_gate_eof_returns_n(spec) -> None:
    buf = io.StringIO()
    console = Console(file=buf, force_terminal=False, width=120)
    wr = WorkflowResult(bug_id=spec.bug_id, status="FAILED")

    def _eof(_):
        raise EOFError

    out = approval_gate(
        spec,
        {"workflow_result": wr},
        console=console,
        is_tty=True,
        input_fn=_eof,
    )
    assert out == "n"


def test_approval_gate_f_invokes_pager_then_y(spec) -> None:
    """`f` triggers pager (mocked) and then accepts `y`."""
    from unittest.mock import patch as _patch

    buf = io.StringIO()
    console = Console(file=buf, force_terminal=False, width=120)
    wr = WorkflowResult(
        bug_id=spec.bug_id,
        status="FAILED",
        test_results={"red": _pass_tv(), "green": _pass_tv()},
    )
    answers = iter(["f", "y"])
    with _patch("bugspec.evidence._open_pager") as op:
        out = approval_gate(
            spec,
            {"workflow_result": wr},
            console=console,
            is_tty=True,
            input_fn=lambda _: next(answers),
        )
    assert out == "y"
    assert op.called


def test_approval_gate_d_no_commits_message(spec) -> None:
    buf = io.StringIO()
    console = Console(file=buf, force_terminal=False, width=120)
    wr = WorkflowResult(bug_id=spec.bug_id, status="FAILED")
    answers = iter(["d", "n"])
    out = approval_gate(
        spec,
        {"workflow_result": wr},
        console=console,
        is_tty=True,
        input_fn=lambda _: next(answers),
    )
    assert out == "n"
    assert "no green commits" in buf.getvalue()


def test_approval_gate_d_with_commits_calls_pager(spec) -> None:
    from unittest.mock import patch as _patch
    buf = io.StringIO()
    console = Console(file=buf, force_terminal=False, width=120)
    wr = WorkflowResult(
        bug_id=spec.bug_id,
        status="FAILED",
        green_commit_shas=["abc1234"],
    )
    answers = iter(["d", "n"])
    with _patch("bugspec.evidence._open_pager") as op:
        out = approval_gate(
            spec,
            {"workflow_result": wr},
            console=console,
            is_tty=True,
            input_fn=lambda _: next(answers),
        )
    assert out == "n"
    assert op.called


def test_approval_gate_e_invokes_editor(spec) -> None:
    from unittest.mock import patch as _patch
    buf = io.StringIO()
    console = Console(file=buf, force_terminal=False, width=120)
    wr = WorkflowResult(bug_id=spec.bug_id, status="FAILED")
    answers = iter(["e", "n"])
    with _patch("bugspec.evidence._open_editor") as oe:
        out = approval_gate(
            spec,
            {"workflow_result": wr},
            console=console,
            is_tty=True,
            input_fn=lambda _: next(answers),
        )
    assert out == "n"
    assert oe.called


def test_open_pager_fallback_to_print(monkeypatch, capsys) -> None:
    """If pager binary is missing, falls back to print."""
    from bugspec.evidence import _open_pager
    _open_pager("hello-pager", pager="/no/such/binary/zzz")
    captured = capsys.readouterr()
    assert "hello-pager" in captured.out


def test_open_editor_fallback_message(capsys) -> None:
    from bugspec.evidence import _open_editor
    _open_editor("/tmp/x.md", editor="/no/such/editor/zzz")
    captured = capsys.readouterr()
    assert "not found" in captured.out
