"""Unit tests for bugspec.outcome (v0.2.0 two-pass schema).

Coverage floor: ≥85%.
"""

from __future__ import annotations

import pathlib

import pytest
import yaml

from bugspec.outcome import (
    is_v01_schema,
    mark_aborted,
    read_outcome,
    write_pass1_outcome,
    write_pass2_outcome,
)
from bugspec.spec import BugSpec
from bugspec.test_runners import VerificationResult
from bugspec.workflow import StepOutcome, WorkflowResult


def _spec_data() -> dict:
    return {
        "bug_id": "BUG-OUT",
        "title": "outcome test",
        "upstream": {
            "owner": "google", "repo": "gson", "base_branch": "main",
            "expected_head_sha": "abc1234",
        },
        "fork": {"owner": "as", "repo": "gson"},
        "artifacts": {
            "red_patch": "r.patch",
            "green_patches": ["g.patch"],
            "pr_body": "b.md",
        },
        "branch": "qpb/bug-out",
        "red_commit": {"message": "test: red"},
        "green_commits": [{"message": "fix: green"}],
        "red_test": {"command": "echo r", "expected_exit": "nonzero"},
        "green_test": {
            "command": "echo g",
            "expected_exit": "zero",
            "expected_stdout_match_regex": "Tests run: [1-9]",
        },
        "pr": {"title": "fix: x"},
        "sanity_tests": [
            {"name": "S1", "command": "echo s", "expected_exit": "zero"}
        ],
    }


@pytest.fixture
def spec(tmp_path: pathlib.Path) -> BugSpec:
    (tmp_path / "r.patch").write_text("r")
    (tmp_path / "g.patch").write_text("g")
    (tmp_path / "b.md").write_text("body")
    yaml_path = tmp_path / "spec.yaml"
    yaml_path.write_text(yaml.safe_dump(_spec_data()))
    return BugSpec.from_yaml(yaml_path)


def _tv(exit_code: int = 0) -> VerificationResult:
    return VerificationResult(
        command="echo x",
        exit_code=exit_code,
        duration_seconds=1.5,
        expected_exit_passed=True,
        stdout_match_passed=True,
        stderr_match_passed=None,
        log_path=pathlib.Path("/tmp/x.log"),
    )


# --- Pass-1 outcome ----------------------------------------------------------


def test_write_pass1_complete(tmp_path: pathlib.Path, spec: BugSpec) -> None:
    wr = WorkflowResult(
        bug_id=spec.bug_id,
        status="SHIPPED",
        red_commit_sha="r123456",
        green_commit_shas=["g123456"],
        upstream_head_sha_at_start="abc1234",
        test_results={
            "red": _tv(1),
            "green": _tv(0),
            "sanity": [_tv(0)],
        },
        started_at="2026-06-05T01:23:45Z",
        ended_at="2026-06-05T01:35:12Z",
    )
    spec_path = tmp_path / "spec.yaml"
    log_dir = tmp_path / "logs"
    out = write_pass1_outcome(
        spec, wr, log_dir,
        spec_path=spec_path,
        started_at="2026-06-05T01:23:45Z",
    )
    assert out.name == "BUG-OUT.outcome.yaml"
    payload = yaml.safe_load(out.read_text())
    assert payload["bug_id"] == "BUG-OUT"
    assert payload["pass1"]["status"] == "PASS1_COMPLETE"
    assert payload["pass1"]["branch"] == "qpb/bug-out"
    assert payload["pass1"]["red_commit_sha"] == "r123456"
    assert payload["pass1"]["green_commit_shas"] == ["g123456"]
    assert payload["pass1"]["head_sha"] == "g123456"
    assert payload["pass1"]["red_test"]["verdict"] == "VERIFIED_RED"
    assert payload["pass1"]["green_test"]["verdict"] == "VERIFIED_GREEN"
    assert payload["pass1"]["sanity_tests"][0]["name"] == "S1"
    assert payload["pass1"]["sanity_tests"][0]["verdict"] == "PASS"
    assert payload["pass2"]["status"] == "PENDING"
    assert payload["pass2"]["pr_url"] is None


def test_write_pass1_halt(tmp_path, spec) -> None:
    wr = WorkflowResult(
        bug_id=spec.bug_id,
        status="FAILED",
        error="red test verification failed",
        steps_executed=[
            StepOutcome(
                step_name="11.red_test",
                halted=True,
                halt_reason="red test verification failed",
            )
        ],
        started_at="t0",
        ended_at="t1",
    )
    spec_path = tmp_path / "spec.yaml"
    log_dir = tmp_path / "logs"
    out = write_pass1_outcome(
        spec, wr, log_dir, spec_path=spec_path, started_at="t0"
    )
    payload = yaml.safe_load(out.read_text())
    assert payload["pass1"]["status"] == "PASS1_FAILED"
    assert payload["pass1"]["halt_step"] == "11.red_test"
    assert "red test" in payload["pass1"]["halt_reason"]


def test_write_pass2_updates_in_place(tmp_path, spec) -> None:
    spec_path = tmp_path / "spec.yaml"
    wr = WorkflowResult(
        bug_id=spec.bug_id,
        status="SHIPPED",
        red_commit_sha="r1",
        green_commit_shas=["g1"],
        test_results={"red": _tv(1), "green": _tv(0)},
        started_at="t0",
        ended_at="t1",
    )
    write_pass1_outcome(
        spec, wr, tmp_path / "logs",
        spec_path=spec_path, started_at="t0",
    )
    out = write_pass2_outcome(
        spec_path,
        bug_id=spec.bug_id,
        pr_url="https://github.com/g/r/pull/1",
        ended_at="t2",
    )
    payload = yaml.safe_load(out.read_text())
    assert payload["pass2"]["status"] == "SUCCESS"
    assert payload["pass2"]["pr_url"] == "https://github.com/g/r/pull/1"
    # pass1 block untouched
    assert payload["pass1"]["status"] == "PASS1_COMPLETE"


def test_write_pass2_raises_if_outcome_missing(tmp_path) -> None:
    spec_path = tmp_path / "spec.yaml"
    with pytest.raises(FileNotFoundError):
        write_pass2_outcome(
            spec_path, bug_id="BUG-X", pr_url=None, ended_at="t0"
        )


# --- read_outcome + is_v01_schema --------------------------------------------


def test_read_outcome_returns_none_when_missing(tmp_path) -> None:
    spec_path = tmp_path / "spec.yaml"
    assert read_outcome(spec_path, "BUG-MISSING") is None


def test_read_outcome_returns_data(tmp_path) -> None:
    spec_path = tmp_path / "spec.yaml"
    (tmp_path / "BUG-X.outcome.yaml").write_text(
        yaml.safe_dump({"bug_id": "BUG-X", "pass1": {"status": "ABORTED"}})
    )
    data = read_outcome(spec_path, "BUG-X")
    assert data is not None
    assert data["pass1"]["status"] == "ABORTED"


def test_is_v01_schema_detects_legacy() -> None:
    legacy = {
        "bug_id": "BUG-OLD",
        "status": "SHIPPED",
        "tests": {"red": {}, "green": {}, "sanity": []},
        "git": {"branch": "x"},
    }
    assert is_v01_schema(legacy) is True


def test_is_v01_schema_rejects_v020() -> None:
    new = {"bug_id": "B", "pass1": {}, "pass2": {}}
    assert is_v01_schema(new) is False


def test_is_v01_schema_handles_none() -> None:
    assert is_v01_schema(None) is False


# --- mark_aborted ------------------------------------------------------------


def test_mark_aborted_flips_existing(tmp_path, spec) -> None:
    spec_path = tmp_path / "spec.yaml"
    wr = WorkflowResult(
        bug_id=spec.bug_id, status="SHIPPED",
        red_commit_sha="r", green_commit_shas=["g"],
        test_results={"red": _tv(1), "green": _tv(0)},
    )
    write_pass1_outcome(
        spec, wr, tmp_path / "logs",
        spec_path=spec_path, started_at="t0",
    )
    out = mark_aborted(spec_path, bug_id=spec.bug_id, ended_at="t2")
    payload = yaml.safe_load(out.read_text())
    assert payload["pass1"]["status"] == "ABORTED"


def test_mark_aborted_creates_stub_when_missing(tmp_path) -> None:
    spec_path = tmp_path / "spec.yaml"
    out = mark_aborted(spec_path, bug_id="BUG-NEW", ended_at="t0")
    payload = yaml.safe_load(out.read_text())
    assert payload["pass1"]["status"] == "ABORTED"
    assert payload["bug_id"] == "BUG-NEW"
