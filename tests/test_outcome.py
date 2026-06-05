"""Unit tests for bugspec.outcome."""

from __future__ import annotations

import pathlib

import pytest
import yaml

from bugspec.outcome import write_outcome
from bugspec.spec import BugSpec
from bugspec.test_runners import VerificationResult
from bugspec.workflow import WorkflowResult


def _spec_data() -> dict:
    return {
        "bug_id": "BUG-OUT",
        "title": "outcome test",
        "upstream": {"owner": "google", "repo": "gson", "base_branch": "main",
                     "expected_head_sha": "abc1234"},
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


def test_write_outcome_shipped(tmp_path: pathlib.Path, spec: BugSpec) -> None:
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
        pr={
            "url": "https://github.com/google/gson/pull/3050",
            "number": 3050,
            "state": "open",
            "created_at": "2026-06-05T01:35:10Z",
        },
        started_at="2026-06-05T01:23:45Z",
        ended_at="2026-06-05T01:35:12Z",
    )
    spec_path = tmp_path / "spec.yaml"
    out = write_outcome(
        spec, wr, spec_path=spec_path, tool_version="0.1.0"
    )
    assert out.name == "BUG-OUT.outcome.yaml"
    payload = yaml.safe_load(out.read_text())
    assert payload["bug_id"] == "BUG-OUT"
    assert payload["status"] == "SHIPPED"
    assert payload["tool_version"] == "0.1.0"
    assert payload["git"]["red_commit_sha"] == "r123456"
    assert payload["git"]["green_commit_shas"] == ["g123456"]
    assert payload["git"]["upstream_head_sha_at_start"] == "abc1234"
    assert payload["tests"]["red"]["expected"] == "nonzero"
    assert payload["tests"]["green"]["expected"] == "zero"
    assert payload["tests"]["green"]["stdout_match_regex"] == "Tests run: [1-9]"
    assert payload["tests"]["sanity"][0]["name"] == "S1"
    assert payload["pr"]["number"] == 3050
    assert payload["errors"] == []


def test_write_outcome_failed_includes_error(tmp_path, spec) -> None:
    wr = WorkflowResult(
        bug_id=spec.bug_id,
        status="FAILED",
        error="red test passed unexpectedly",
    )
    spec_path = tmp_path / "spec.yaml"
    out = write_outcome(
        spec, wr, spec_path=spec_path, tool_version="0.1.0"
    )
    payload = yaml.safe_load(out.read_text())
    assert payload["status"] == "FAILED"
    assert payload["errors"] == ["red test passed unexpectedly"]
    assert payload["tests"]["red"] is None
    assert payload["tests"]["green"] is None
    assert payload["tests"]["sanity"] == []
    assert payload["pr"] is None
