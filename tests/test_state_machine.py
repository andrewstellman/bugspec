"""Tests for the v0.2.0 state machine in `bugspec.workflow.detect_state`.

Five states must be detected + dispatched correctly:

  FRESH           — no outcome.yaml → run pass 1
  PASS1_COMPLETE  — pass1.status PASS1_COMPLETE + branch HEAD matches
                    → run pass 2
  PASS1_HALTED    — pass1.status PASS1_FAILED → refuse
  BRANCH_MISMATCH — branch missing or HEAD != recorded head_sha → refuse
  ABORTED         — pass1.status ABORTED → treat as FRESH
"""

from __future__ import annotations

import pathlib
from unittest.mock import patch

import pytest
import yaml

from bugspec.spec import BugSpec
from bugspec.subprocess_runner import SubprocessRunner
from bugspec.workflow import detect_state


def _spec_data() -> dict:
    return {
        "bug_id": "BUG-S",
        "title": "state",
        "upstream": {"owner": "g", "repo": "r", "base_branch": "main"},
        "fork": {"owner": "as", "repo": "r"},
        "artifacts": {
            "red_patch": "r.patch",
            "green_patches": ["g.patch"],
            "pr_body": "b.md",
        },
        "branch": "qpb/bug-s",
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
    p = tmp_path / "spec.yaml"
    p.write_text(yaml.safe_dump(_spec_data()))
    return p


@pytest.fixture
def spec(spec_path) -> BugSpec:
    return BugSpec.from_yaml(spec_path)


@pytest.fixture
def runner(tmp_path: pathlib.Path) -> SubprocessRunner:
    return SubprocessRunner(log_dir=tmp_path / "logs")


def _write_outcome(spec_path: pathlib.Path, bug_id: str, payload: dict) -> None:
    out = spec_path.parent / f"{bug_id}.outcome.yaml"
    out.write_text(yaml.safe_dump(payload))


# --- FRESH ------------------------------------------------------------------


def test_state_fresh_when_no_outcome(spec, spec_path, runner) -> None:
    state, data = detect_state(spec, spec_path=spec_path, runner=runner)
    assert state == "FRESH"
    assert data is None


def test_state_fresh_when_v01_outcome_present(spec, spec_path, runner) -> None:
    """v0.1.0 schema is logged-as-warning and treated as FRESH."""
    legacy = {
        "bug_id": spec.bug_id,
        "status": "SHIPPED",
        "tests": {"red": {}, "green": {}, "sanity": []},
        "git": {"branch": spec.branch},
    }
    _write_outcome(spec_path, spec.bug_id, legacy)
    state, data = detect_state(spec, spec_path=spec_path, runner=runner)
    assert state == "FRESH"


# --- ABORTED ----------------------------------------------------------------


def test_state_aborted(spec, spec_path, runner) -> None:
    _write_outcome(
        spec_path, spec.bug_id,
        {"pass1": {"status": "ABORTED"}, "pass2": {"status": "PENDING"}},
    )
    state, data = detect_state(spec, spec_path=spec_path, runner=runner)
    assert state == "ABORTED"


# --- PASS1_HALTED -----------------------------------------------------------


def test_state_halted_when_pass1_failed(spec, spec_path, runner) -> None:
    _write_outcome(
        spec_path, spec.bug_id,
        {
            "pass1": {
                "status": "PASS1_FAILED",
                "halt_step": "11.red_test",
                "halt_reason": "red test passed unexpectedly",
            },
            "pass2": {"status": "PENDING"},
        },
    )
    state, data = detect_state(spec, spec_path=spec_path, runner=runner)
    assert state == "PASS1_HALTED"


# --- PASS1_COMPLETE + BRANCH_MISMATCH ---------------------------------------


def test_state_pass1_complete_when_head_matches(
    spec, spec_path, runner, tmp_path
) -> None:
    _write_outcome(
        spec_path, spec.bug_id,
        {
            "pass1": {
                "status": "PASS1_COMPLETE",
                "branch": spec.branch,
                "head_sha": "abcd1234",
            },
            "pass2": {"status": "PENDING"},
        },
    )
    clone_dir = tmp_path / "clone"
    clone_dir.mkdir()
    with patch("bugspec.workflow.git_ops") as g:
        g.branch_exists.return_value = True
        g.rev_parse_short.return_value = "abcd1234"
        state, data = detect_state(
            spec, spec_path=spec_path, runner=runner, clone_dir=clone_dir
        )
    assert state == "PASS1_COMPLETE"


def test_state_branch_mismatch_when_branch_missing(
    spec, spec_path, runner, tmp_path
) -> None:
    _write_outcome(
        spec_path, spec.bug_id,
        {
            "pass1": {
                "status": "PASS1_COMPLETE",
                "branch": spec.branch,
                "head_sha": "abcd1234",
            },
            "pass2": {"status": "PENDING"},
        },
    )
    clone_dir = tmp_path / "clone"
    clone_dir.mkdir()
    with patch("bugspec.workflow.git_ops") as g:
        g.branch_exists.return_value = False
        state, data = detect_state(
            spec, spec_path=spec_path, runner=runner, clone_dir=clone_dir
        )
    assert state == "BRANCH_MISMATCH"


def test_state_branch_mismatch_when_head_differs(
    spec, spec_path, runner, tmp_path
) -> None:
    _write_outcome(
        spec_path, spec.bug_id,
        {
            "pass1": {
                "status": "PASS1_COMPLETE",
                "branch": spec.branch,
                "head_sha": "abcd1234",
            },
            "pass2": {"status": "PENDING"},
        },
    )
    clone_dir = tmp_path / "clone"
    clone_dir.mkdir()
    with patch("bugspec.workflow.git_ops") as g:
        g.branch_exists.return_value = True
        g.rev_parse_short.return_value = "DEADBEE0"
        state, data = detect_state(
            spec, spec_path=spec_path, runner=runner, clone_dir=clone_dir
        )
    assert state == "BRANCH_MISMATCH"
