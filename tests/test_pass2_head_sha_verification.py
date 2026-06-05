"""Tests for the pass-2 head_sha verification gate (v0.2.0).

The instruction calls this LOAD-BEARING: without it, the operator could
silently force-push a different SHA in between passes and the tool would
happily push that to upstream.
"""

from __future__ import annotations

import pathlib
from unittest.mock import patch

import pytest
import yaml

from bugspec.spec import BugSpec
from bugspec.subprocess_runner import SubprocessRunner
from bugspec.workflow import _run_pass2


def _spec_data() -> dict:
    return {
        "bug_id": "BUG-V",
        "title": "verify",
        "upstream": {"owner": "g", "repo": "r", "base_branch": "main"},
        "fork": {"owner": "a", "repo": "r"},
        "artifacts": {
            "red_patch": "r.patch",
            "green_patches": ["g.patch"],
            "pr_body": "b.md",
        },
        "branch": "qpb/bug-v",
        "red_commit": {"message": "test: red"},
        "green_commits": [{"message": "fix: green"}],
        "red_test": {"command": "x", "expected_exit": "nonzero"},
        "green_test": {"command": "x", "expected_exit": "zero"},
        "pr": {"title": "fix: x"},
    }


@pytest.fixture
def spec(tmp_path: pathlib.Path) -> BugSpec:
    (tmp_path / "r.patch").write_text("r")
    (tmp_path / "g.patch").write_text("g")
    (tmp_path / "b.md").write_text("body")
    p = tmp_path / "spec.yaml"
    p.write_text(yaml.safe_dump(_spec_data()))
    return BugSpec.from_yaml(p)


@pytest.fixture
def runner(tmp_path: pathlib.Path) -> SubprocessRunner:
    return SubprocessRunner(log_dir=tmp_path / "logs")


def _outcome(head_sha: str) -> dict:
    return {
        "bug_id": "BUG-V",
        "pass1": {
            "status": "PASS1_COMPLETE",
            "branch": "qpb/bug-v",
            "red_commit_sha": "red0",
            "green_commit_shas": [head_sha],
            "head_sha": head_sha,
            "red_test": {"verdict": "VERIFIED_RED"},
            "green_test": {"verdict": "VERIFIED_GREEN"},
            "sanity_tests": [],
        },
        "pass2": {"status": "PENDING"},
    }


def test_pass2_proceeds_when_head_matches(spec, runner) -> None:
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("pathlib.Path.exists", return_value=True):
        g.rev_parse_short.return_value = "green0"
        gh.pr_create.return_value = {
            "url": "https://github.com/g/r/pull/9", "number": 9,
        }
        result = _run_pass2(spec, _outcome("green0"), runner=runner)
    assert result.status == "SHIPPED"
    assert g.push.called
    assert gh.pr_create.called


def test_pass2_refuses_when_head_changed(spec, runner) -> None:
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("pathlib.Path.exists", return_value=True):
        # Operator force-pushed something else after pass 1.
        g.rev_parse_short.return_value = "TAMPERED"
        result = _run_pass2(spec, _outcome("green0"), runner=runner)
    assert result.status == "FAILED"
    assert "no longer matches" in (result.error or "")
    assert not g.push.called
    assert not gh.pr_create.called


def test_pass2_prefix_match_proceeds(spec, runner) -> None:
    """rev-parse --short can return a different-length prefix; the
    matcher accepts either-side prefix matches."""
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("pathlib.Path.exists", return_value=True):
        # outcome.head_sha is "green0"; actual is the same prefix.
        g.rev_parse_short.return_value = "green0abc"
        gh.pr_create.return_value = {
            "url": "https://github.com/g/r/pull/1", "number": 1,
        }
        result = _run_pass2(spec, _outcome("green0"), runner=runner)
    assert result.status == "SHIPPED"
