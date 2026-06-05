"""Tests for the `abort` verb (v0.2.0 explicit cleanup)."""

from __future__ import annotations

import pathlib
from unittest.mock import patch

import pytest
import yaml

from bugspec.spec import BugSpec
from bugspec.subprocess_runner import SubprocessRunner
from bugspec.workflow import abort_spec


def _spec_data() -> dict:
    return {
        "bug_id": "BUG-AB",
        "title": "abort test",
        "upstream": {"owner": "g", "repo": "r", "base_branch": "main"},
        "fork": {"owner": "a", "repo": "r"},
        "artifacts": {
            "red_patch": "r.patch",
            "green_patches": ["g.patch"],
            "pr_body": "b.md",
        },
        "branch": "qpb/bug-ab",
        "red_commit": {"message": "test: red"},
        "green_commits": [{"message": "fix: green"}],
        "red_test": {"command": "x", "expected_exit": "nonzero"},
        "green_test": {"command": "x", "expected_exit": "zero"},
        "pr": {"title": "fix: x"},
    }


@pytest.fixture
def spec_path(tmp_path: pathlib.Path) -> pathlib.Path:
    (tmp_path / "r.patch").write_text("r")
    (tmp_path / "g.patch").write_text("g")
    (tmp_path / "b.md").write_text("body")
    p = tmp_path / "spec.yaml"
    p.write_text(yaml.safe_dump(_spec_data()))
    return p


@pytest.fixture
def spec(spec_path) -> BugSpec:
    return BugSpec.from_yaml(spec_path)


@pytest.fixture
def runner(tmp_path: pathlib.Path) -> SubprocessRunner:
    return SubprocessRunner(log_dir=tmp_path / "logs")


def test_abort_deletes_branch_and_marks_outcome(
    spec, spec_path, runner, tmp_path
) -> None:
    """abort on PASS1_COMPLETE → branch deleted + outcome ABORTED."""
    # Seed a pass-1-complete outcome.
    out = spec_path.parent / f"{spec.bug_id}.outcome.yaml"
    out.write_text(
        yaml.safe_dump(
            {
                "bug_id": spec.bug_id,
                "pass1": {"status": "PASS1_COMPLETE", "branch": spec.branch},
                "pass2": {"status": "PENDING"},
            }
        )
    )

    log_dir = tmp_path / "logs"
    log_dir.mkdir(exist_ok=True)
    (log_dir / "step11.red-test.stdout.log").write_text("kept")

    with patch("bugspec.workflow.git_ops") as g, \
         patch("pathlib.Path.exists", return_value=True):
        g.branch_exists.return_value = True
        result = abort_spec(
            spec, spec_path=spec_path, runner=runner, log_dir=log_dir
        )

    assert result.status == "ABORTED"
    assert g.branch_delete.called

    # outcome.yaml updated in place.
    payload = yaml.safe_load(out.read_text())
    assert payload["pass1"]["status"] == "ABORTED"


def test_abort_when_no_outcome_creates_stub(spec, spec_path, runner) -> None:
    """abort with no outcome.yaml present → stub created with ABORTED."""
    with patch("bugspec.workflow.git_ops") as g, \
         patch("pathlib.Path.exists", return_value=False):
        g.branch_exists.return_value = False
        result = abort_spec(
            spec,
            spec_path=spec_path,
            runner=runner,
            log_dir=spec_path.parent / "logs",
        )

    assert result.status == "ABORTED"
    out = spec_path.parent / f"{spec.bug_id}.outcome.yaml"
    assert out.exists()
    payload = yaml.safe_load(out.read_text())
    assert payload["pass1"]["status"] == "ABORTED"


def test_abort_preserves_logs(spec, spec_path, runner, tmp_path) -> None:
    """Logs dir must NOT be wiped by abort — only by --force."""
    log_dir = tmp_path / "logs"
    log_dir.mkdir(exist_ok=True)
    artifact = log_dir / "preserved.log"
    artifact.write_text("evidence")
    with patch("bugspec.workflow.git_ops") as g, \
         patch("pathlib.Path.exists", return_value=True):
        g.branch_exists.return_value = False
        abort_spec(
            spec, spec_path=spec_path, runner=runner, log_dir=log_dir
        )
    assert artifact.exists()
    assert artifact.read_text() == "evidence"
