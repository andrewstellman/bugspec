"""Integration tests for bugspec.workflow (v0.2.0 two-pass model).

Coverage target: ≥65% line coverage on workflow.py.

These tests drive the per-pass entry points (`_run_pass1`, `_run_pass2`)
and the state-dispatch glue in `process_spec`, mocking git_ops / gh_ops /
test_runners so the workflow can be exercised without external state.
"""

from __future__ import annotations

import pathlib
import time
from unittest.mock import patch

import pytest
import yaml

from bugspec.progress import Progress
from bugspec.spec import BugSpec, SanityTestSpec
from bugspec.subprocess_runner import SubprocessRunner
from bugspec.test_runners import VerificationResult
from bugspec.workflow import (
    _run_pass1,
    _run_pass2,
    process_spec,
)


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
        },
        "branch": "qpb/bug-t",
        "red_commit": {"message": "test: red"},
        "green_commits": [{"message": "fix: green"}],
        "red_test": {"command": "echo r", "expected_exit": "nonzero"},
        "green_test": {"command": "echo g", "expected_exit": "zero"},
        "pr": {"title": "fix: x"},
    }


@pytest.fixture
def spec_path(tmp_path: pathlib.Path) -> pathlib.Path:
    (tmp_path / "r.patch").write_text("r")
    (tmp_path / "g.patch").write_text("g")
    (tmp_path / "b.md").write_text("body")
    yaml_path = tmp_path / "spec.yaml"
    yaml_path.write_text(yaml.safe_dump(_spec_data()))
    return yaml_path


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


def _fail_tv() -> VerificationResult:
    return VerificationResult(
        command="x",
        exit_code=0,
        duration_seconds=0.1,
        expected_exit_passed=False,
        stdout_match_passed=None,
        stderr_match_passed=None,
        stdout_tail=["fail"],
        stderr_tail=[],
    )


# --- Pass 1 -----------------------------------------------------------------


def test_pass1_dry_run_no_subprocesses(spec, runner) -> None:
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr:
        result = _run_pass1(spec, runner=runner, dry_run=True)
    assert result.status == "SKIPPED"
    assert not g.mock_calls
    assert not gh.mock_calls
    assert not tr.mock_calls


def test_pass1_happy_path_ships(spec, runner) -> None:
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr, \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        g.status_porcelain.return_value = ""
        g.branch_exists.return_value = False
        g.rev_parse_short.side_effect = [
            "abcd1234",  # step 5 upstream
            "red0000",   # step 9 red HEAD
            "green000",  # step 12 green HEAD
        ]
        g.diff_name_only.return_value = ["src/file.py"]
        tr.run_test.return_value = _pass_tv()
        result = _run_pass1(spec, runner=runner)
    assert result.status == "SHIPPED", result.error
    assert result.red_commit_sha == "red0000"
    assert result.green_commit_shas == ["green000"]


def test_pass1_auth_fail_halts(spec, runner) -> None:
    with patch("bugspec.workflow.git_ops"), \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners"):
        gh.auth_status.return_value = False
        result = _run_pass1(spec, runner=runner)
    assert result.status == "FAILED"
    assert "not authenticated" in (result.error or "")


def test_pass1_dirty_tree_halts(spec, runner) -> None:
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners"), \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        g.status_porcelain.return_value = " M somefile.py"
        result = _run_pass1(spec, runner=runner)
    assert result.status == "FAILED"
    assert "uncommitted" in (result.error or "")


def test_pass1_red_test_failure_halts(spec, runner) -> None:
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr, \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        g.status_porcelain.return_value = ""
        g.branch_exists.return_value = False
        g.rev_parse_short.return_value = "abc1234"
        g.diff_name_only.return_value = ["x.py"]
        tr.run_test.return_value = _fail_tv()
        result = _run_pass1(spec, runner=runner)
    assert result.status == "FAILED"
    assert "red test" in (result.error or "")


def test_pass1_green_test_failure_halts(spec, runner) -> None:
    """Green test fails (return value 1) → workflow halts at step 13."""
    # The first 3 run_test calls = red, green, sanity; we need 1 pass + 1 fail.
    pass_then_fail = iter([_pass_tv(), _fail_tv()])

    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr, \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        g.status_porcelain.return_value = ""
        g.branch_exists.return_value = False
        g.rev_parse_short.side_effect = ["abcd1234", "red0", "grn0"]
        g.diff_name_only.return_value = ["x.py"]
        tr.run_test.side_effect = lambda *a, **k: next(pass_then_fail)
        result = _run_pass1(spec, runner=runner)
    assert result.status == "FAILED"
    assert "green test" in (result.error or "")


def test_pass1_sanity_failure_halts(spec, runner) -> None:
    spec.sanity_tests = [
        SanityTestSpec(command="echo s", expected_exit="zero", name="s1")
    ]
    # red pass, green pass, sanity fail.
    seq = iter([_pass_tv(), _pass_tv(), _fail_tv()])
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr, \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        g.status_porcelain.return_value = ""
        g.branch_exists.return_value = False
        g.rev_parse_short.side_effect = ["abcd1234", "red0", "grn0"]
        g.diff_name_only.return_value = ["x.py"]
        tr.run_test.side_effect = lambda *a, **k: next(seq)
        result = _run_pass1(spec, runner=runner)
    assert result.status == "FAILED"
    assert "sanity test 's1' failed" in (result.error or "")


def test_pass1_missing_artifacts_halt_at_step1(tmp_path, runner) -> None:
    yaml_path = tmp_path / "spec.yaml"
    yaml_path.write_text(yaml.safe_dump(_spec_data()))
    spec = BugSpec.from_yaml(yaml_path)
    result = _run_pass1(spec, runner=runner)
    assert result.status == "FAILED"
    assert "missing artifacts" in (result.error or "")


def test_pass1_no_fork_skips_step4(spec, runner) -> None:
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr, \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        g.status_porcelain.return_value = ""
        g.branch_exists.return_value = False
        g.rev_parse_short.side_effect = ["sha1", "sha2", "sha3"]
        g.diff_name_only.return_value = ["x.py"]
        tr.run_test.return_value = _pass_tv()
        result = _run_pass1(spec, runner=runner, no_fork=True)
    assert result.status == "SHIPPED"
    assert not gh.repo_exists.called
    assert not gh.fork.called


def test_pass1_sha_mismatch_skips(tmp_path, runner) -> None:
    data = _spec_data()
    data["upstream"]["expected_head_sha"] = "deadbee"
    (tmp_path / "r.patch").write_text("r")
    (tmp_path / "g.patch").write_text("g")
    (tmp_path / "b.md").write_text("body")
    yaml_path = tmp_path / "spec.yaml"
    yaml_path.write_text(yaml.safe_dump(data))
    spec = BugSpec.from_yaml(yaml_path)
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners"), \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        g.status_porcelain.return_value = ""
        g.rev_parse_short.return_value = "abc1234"
        result = _run_pass1(spec, runner=runner)
    assert result.status == "SKIPPED"
    assert "expected" in (result.error or "")


def test_pass1_branch_exists_refuses(spec, runner) -> None:
    """When a stale branch is present and the state machine didn't catch
    it (e.g. the operator deleted the outcome.yaml but kept the branch),
    pass 1's step 7 refuses with a "use --force" message."""
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners"), \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        g.status_porcelain.return_value = ""
        g.branch_exists.return_value = True
        g.rev_parse_short.return_value = "abc1234"
        result = _run_pass1(spec, runner=runner)
    assert result.status == "SKIPPED"
    assert "--force" in (result.error or "")


# --- Pass 2 -----------------------------------------------------------------


def _outcome_complete(head_sha: str = "green0") -> dict:
    return {
        "bug_id": "BUG-T",
        "spec_path": "/tmp/spec.yaml",
        "pass1": {
            "status": "PASS1_COMPLETE",
            "branch": "qpb/bug-t",
            "red_commit_sha": "red0",
            "green_commit_shas": [head_sha],
            "head_sha": head_sha,
            "red_test": {
                "exit_code": 1, "verdict": "VERIFIED_RED",
                "matched_line": None, "matched_line_number": None,
                "log_path": "",
            },
            "green_test": {
                "exit_code": 0, "verdict": "VERIFIED_GREEN",
                "matched_line": None, "matched_line_number": None,
                "log_path": "",
            },
            "sanity_tests": [],
        },
        "pass2": {"status": "PENDING", "pr_url": None},
    }


def test_pass2_pushes_and_opens_pr(spec, runner) -> None:
    outcome = _outcome_complete(head_sha="green0")
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("pathlib.Path.exists", return_value=True):
        g.rev_parse_short.return_value = "green0"
        gh.pr_create.return_value = {
            "url": "https://github.com/g/r/pull/9", "number": 9,
        }
        result = _run_pass2(spec, outcome, runner=runner)
    assert result.status == "SHIPPED"
    assert result.pr["url"].endswith("/pull/9")
    assert gh.pr_create.called
    assert g.push.called


def test_pass2_head_sha_mismatch_refuses(spec, runner) -> None:
    """Branch HEAD doesn't match recorded head_sha → refuse + don't push."""
    outcome = _outcome_complete(head_sha="green0")
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("pathlib.Path.exists", return_value=True):
        g.rev_parse_short.return_value = "DIFFERENT"
        result = _run_pass2(spec, outcome, runner=runner)
    assert result.status == "FAILED"
    assert "no longer matches" in (result.error or "")
    assert not gh.pr_create.called
    assert not g.push.called


def test_pass2_dry_run_no_subprocesses(spec, runner) -> None:
    outcome = _outcome_complete()
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh:
        result = _run_pass2(spec, outcome, runner=runner, dry_run=True)
    assert result.status == "SKIPPED"
    assert not g.push.called
    assert not gh.pr_create.called


# --- process_spec state dispatch --------------------------------------------


def test_process_spec_fresh_runs_pass1(spec, spec_path, runner) -> None:
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr, \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        g.status_porcelain.return_value = ""
        g.branch_exists.return_value = False
        g.rev_parse_short.side_effect = ["abcd1234", "red0", "grn0"]
        g.diff_name_only.return_value = ["x.py"]
        tr.run_test.return_value = _pass_tv()
        state, result, _ = process_spec(
            spec, runner=runner, spec_path=spec_path
        )
    assert state == "FRESH"
    assert result.status == "SHIPPED"


def test_process_spec_force_wipes_and_runs_pass1(
    spec, spec_path, runner, tmp_path
) -> None:
    # Place a halted outcome on disk, then call with force=True.
    outcome_path = spec_path.parent / f"{spec.bug_id}.outcome.yaml"
    outcome_path.write_text(
        yaml.safe_dump(
            {
                "bug_id": spec.bug_id,
                "pass1": {
                    "status": "PASS1_FAILED",
                    "halt_step": "11.red_test",
                    "halt_reason": "red passed unexpectedly",
                    "branch": spec.branch,
                    "head_sha": None,
                    "green_commit_shas": [],
                },
                "pass2": {"status": "PENDING", "pr_url": None},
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
        # Branch-exists is queried twice: by _force_reset and by step 7.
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
    assert state == "FRESH"  # force bypasses state detection
    assert result.status == "SHIPPED"
    assert g.branch_delete.called  # force reset deleted the stale branch
