"""Tests for `process --force` escape hatch (v0.2.0)."""

from __future__ import annotations

import pathlib
from unittest.mock import patch

import pytest
import yaml

from bugspec.spec import BugSpec
from bugspec.subprocess_runner import SubprocessRunner
from bugspec.test_runners import VerificationResult
from bugspec.workflow import _force_reset, process_spec


def _spec_data() -> dict:
    return {
        "bug_id": "BUG-F",
        "title": "force",
        "upstream": {"owner": "g", "repo": "r", "base_branch": "main"},
        "fork": {"owner": "a", "repo": "r"},
        "artifacts": {
            "red_patch": "r.patch",
            "green_patches": ["g.patch"],
            "pr_body": "b.md",
        },
        "branch": "qpb/bug-f",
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


def test_force_reset_deletes_branch_and_wipes_logs(
    spec, runner, tmp_path
) -> None:
    log_dir = tmp_path / "logs" / spec.bug_id
    log_dir.mkdir(parents=True)
    (log_dir / "evidence.log").write_text("old")
    clone_dir = tmp_path / "clone"
    clone_dir.mkdir()

    with patch("bugspec.workflow.git_ops") as g:
        g.branch_exists.return_value = True
        _force_reset(spec, runner=runner, log_dir=log_dir, clone_dir=clone_dir)

    assert g.branch_delete.called
    assert not log_dir.exists()


def test_force_on_pass1_halted_runs_pass1_again(
    spec, spec_path, runner, tmp_path
) -> None:
    # Seed PASS1_FAILED outcome.
    out = spec_path.parent / f"{spec.bug_id}.outcome.yaml"
    out.write_text(
        yaml.safe_dump(
            {
                "pass1": {
                    "status": "PASS1_FAILED",
                    "halt_step": "10.red_test",
                },
                "pass2": {"status": "PENDING"},
            }
        )
    )

    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr, \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        g.status_porcelain.return_value = ""
        # First call from _force_reset finds it; second from step 7 doesn't.
        g.branch_exists.side_effect = [True, False]
        g.rev_parse_short.side_effect = ["abcd1234", "red0", "grn0"]
        g.diff_name_only.return_value = ["x.py"]
        tr.run_test.return_value = _pass_tv()
        state, result, _ = process_spec(
            spec,
            runner=runner,
            spec_path=spec_path,
            force=True,
        )

    assert state == "FRESH"
    assert result.status == "SHIPPED"
    assert g.branch_delete.called


def test_force_on_branch_mismatch_runs_pass1(
    spec, spec_path, runner, tmp_path
) -> None:
    out = spec_path.parent / f"{spec.bug_id}.outcome.yaml"
    out.write_text(
        yaml.safe_dump(
            {
                "pass1": {
                    "status": "PASS1_COMPLETE",
                    "branch": spec.branch,
                    "head_sha": "STALEHEAD",
                },
                "pass2": {"status": "PENDING"},
            }
        )
    )
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr, \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        g.status_porcelain.return_value = ""
        g.branch_exists.side_effect = [True, False]
        g.rev_parse_short.side_effect = ["abcd1234", "red0", "grn0"]
        g.diff_name_only.return_value = ["x.py"]
        tr.run_test.return_value = _pass_tv()
        state, result, _ = process_spec(
            spec, runner=runner, spec_path=spec_path, force=True
        )
    assert state == "FRESH"
    assert result.status == "SHIPPED"
