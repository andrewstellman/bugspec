"""Per-bug outcome file writer.

Schema: design v2 "Per-bug outcome file format". Path: alongside the spec
file as `<bug_id>.outcome.yaml`.
"""

from __future__ import annotations

import pathlib

import yaml

from .spec import BugSpec
from .workflow import WorkflowResult


def _tv_to_dict(tv) -> dict:
    """Serialize a VerificationResult to YAML-safe dict."""
    return {
        "command": tv.command,
        "exit_code": tv.exit_code,
        "duration_seconds": round(tv.duration_seconds, 3),
        "passed": tv.passed,
        "expected_exit_passed": tv.expected_exit_passed,
        "stdout_match_passed": tv.stdout_match_passed,
        "stderr_match_passed": tv.stderr_match_passed,
        "log_path": str(tv.log_path) if tv.log_path else None,
        "timed_out": tv.timed_out,
    }


def write_outcome(
    spec: BugSpec,
    workflow_result: WorkflowResult,
    *,
    spec_path: pathlib.Path,
    tool_version: str,
) -> pathlib.Path:
    """Write `<spec_dir>/<bug_id>.outcome.yaml` and return its path."""
    spec_path = pathlib.Path(spec_path)
    out_path = spec_path.parent / f"{spec.bug_id}.outcome.yaml"

    tests = workflow_result.test_results or {}
    red_dict = _tv_to_dict(tests["red"]) if "red" in tests else None
    if red_dict is not None:
        red_dict["expected"] = spec.red_test.expected_exit
    green_dict = _tv_to_dict(tests["green"]) if "green" in tests else None
    if green_dict is not None:
        green_dict["expected"] = spec.green_test.expected_exit
        if spec.green_test.expected_stdout_match_regex:
            green_dict["stdout_match_regex"] = (
                spec.green_test.expected_stdout_match_regex
            )
    sanity_list = []
    for spec_st, tv in zip(spec.sanity_tests, tests.get("sanity", []) or []):
        d = _tv_to_dict(tv)
        d["name"] = spec_st.name
        sanity_list.append(d)

    payload = {
        "bug_id": spec.bug_id,
        "spec_path": str(spec_path),
        "status": workflow_result.status,
        "started_at": workflow_result.started_at,
        "ended_at": workflow_result.ended_at,
        "tool_version": tool_version,
        "git": {
            "upstream_head_sha_at_start": workflow_result.upstream_head_sha_at_start,
            "branch": spec.branch,
            "red_commit_sha": workflow_result.red_commit_sha,
            "green_commit_shas": workflow_result.green_commit_shas,
        },
        "tests": {
            "red": red_dict,
            "green": green_dict,
            "sanity": sanity_list,
        },
        "pr": workflow_result.pr,
        "errors": [workflow_result.error] if workflow_result.error else [],
    }

    with out_path.open("w", encoding="utf-8") as fh:
        yaml.safe_dump(payload, fh, sort_keys=False, default_flow_style=False)
    return out_path
