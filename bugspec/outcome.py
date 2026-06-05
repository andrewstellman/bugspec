"""Per-bug outcome file writer (v0.2.0 two-pass schema).

Schema source: instruction 197 "outcome.yaml schema" section. Path:
alongside the spec file as `<bug_id>.outcome.yaml`.

The schema has two sub-blocks — `pass1` (pass-1 lifecycle: red/green/sanity
verdicts, commit SHAs, halt info) and `pass2` (push + PR). On pass 1 we
write the file with `pass2.status: PENDING`; pass 2 reads it, verifies
`pass1.head_sha` against the live branch, then updates the `pass2` sub-block
in place.

`pass1.head_sha` is LOAD-BEARING: it's the fingerprint pass 2 uses to
detect "operator force-pushed a different SHA in between runs."

v0.1.0 schemas (top-level `status` / `tests` / `git` blocks) are detected
by `is_v01_schema` and logged-then-treated as FRESH by the state machine.
"""

from __future__ import annotations

import pathlib
from typing import Any

import yaml

from .spec import BugSpec


# --- v0.2.0 schema helpers ---------------------------------------------------


def _serialize_test_block(tv, log_dir: pathlib.Path, log_basename: str) -> dict:
    """Build a `red_test` / `green_test` outcome block from a VerificationResult."""
    exit_code = tv.exit_code
    verdict = _verdict_for_test(tv)
    matched_line = None
    matched_line_number = None
    # The annotated-tree renderer is the source of truth for matched-line
    # extraction; outcome.py replicates the lightweight version so the
    # outcome.yaml carries the evidence even if the operator never sees the
    # tree (e.g. a quiet CI run).
    log_path = log_dir / f"{log_basename}.stdout.log"
    return {
        "exit_code": exit_code,
        "verdict": verdict,
        "matched_line": matched_line,
        "matched_line_number": matched_line_number,
        "log_path": str(log_path),
    }


def _verdict_for_test(tv) -> str:
    """Map a VerificationResult onto VERIFIED_RED / VERIFIED_GREEN / FAILED."""
    if not tv.expected_exit_passed:
        return "FAILED"
    if tv.stdout_match_passed is False or tv.stderr_match_passed is False:
        return "FAILED"
    # Distinguish red from green by the exit-code expectation: nonzero ==
    # red verdict, zero == green verdict. The instruction's tree-renderer
    # uses the same rule.
    if tv.exit_code == 0:
        return "VERIFIED_GREEN"
    return "VERIFIED_RED"


def write_pass1_outcome(
    spec: BugSpec,
    workflow_result,
    log_dir: pathlib.Path,
    *,
    spec_path: pathlib.Path,
    started_at: str,
) -> pathlib.Path:
    """Write the v0.2.0 outcome.yaml at the end of pass 1.

    Status mapping:
      WorkflowResult.status == "SHIPPED" → pass1.status = PASS1_COMPLETE
      WorkflowResult.status == "FAILED"  → pass1.status = PASS1_FAILED
      WorkflowResult.status == "ABORTED" → pass1.status = ABORTED
      WorkflowResult.status == "SKIPPED" → pass1.status = PASS1_FAILED
                                            (skipped before evidence ⇒
                                             not green-verified)
    """
    spec_path = pathlib.Path(spec_path)
    out_path = spec_path.parent / f"{spec.bug_id}.outcome.yaml"

    tests = workflow_result.test_results or {}
    red_block = None
    if "red" in tests:
        # v0.3.1: red-test log basename is now step11 (was step10; step 10
        # is now pre_test_check).
        red_block = _serialize_test_block(
            tests["red"], log_dir, "step11.red-test"
        )
    green_block = None
    if "green" in tests:
        # v0.3.1: green-test log basename is now step14 (was step13).
        green_block = _serialize_test_block(
            tests["green"], log_dir, "step14.green-test"
        )

    sanity_list: list[dict] = []
    for i, (st_spec, st_tv) in enumerate(
        zip(spec.sanity_tests, tests.get("sanity", []) or [])
    ):
        sanity_list.append(
            {
                "name": st_spec.name,
                "exit_code": st_tv.exit_code,
                "verdict": "PASS" if st_tv.passed else "FAIL",
                # v0.3.1: sanity log basename is now step15 (was step14).
                "log_path": str(log_dir / f"step15.sanity-{i}.stdout.log"),
            }
        )

    # Status mapping. PASS1_COMPLETE only if SHIPPED (all 14 steps passed)
    # — anything else (FAILED/ABORTED/SKIPPED) is non-shippable state.
    if workflow_result.status == "SHIPPED":
        pass1_status = "PASS1_COMPLETE"
    elif workflow_result.status == "ABORTED":
        pass1_status = "ABORTED"
    else:
        pass1_status = "PASS1_FAILED"

    # head_sha defaults to the last green commit; it's the load-bearing
    # field for pass-2 verification ("did the operator force-push a
    # different SHA between passes?").
    head_sha = None
    if workflow_result.green_commit_shas:
        head_sha = workflow_result.green_commit_shas[-1]

    # Halt diagnosis: pick the first step in steps_executed flagged
    # `halted=True`. If none, leave halt_step / halt_reason null.
    # v0.3.1: pre_test_check is now a valid halt_step value (the new
    # step 10) — surfaces in outcome.yaml as "10.pre_test_check"
    # following the existing "<n>.<step_name>" convention so consumers
    # (bugspec check, halt_explanation, etc.) see a consistent shape.
    halt_step = None
    halt_reason = None
    for so in workflow_result.steps_executed:
        if so.halted:
            halt_step = so.step_name
            halt_reason = so.halt_reason
            break
    if halt_reason is None and workflow_result.error:
        halt_reason = workflow_result.error

    payload = {
        "bug_id": spec.bug_id,
        "spec_path": str(spec_path),
        "started_at": started_at,
        "pass1": {
            "status": pass1_status,
            "ended_at": workflow_result.ended_at,
            "branch": spec.branch,
            "red_commit_sha": workflow_result.red_commit_sha,
            "green_commit_shas": list(workflow_result.green_commit_shas),
            "head_sha": head_sha,
            "red_test": red_block,
            "green_test": green_block,
            "sanity_tests": sanity_list,
            "halt_step": halt_step,
            "halt_reason": halt_reason,
        },
        "pass2": {
            "status": "PENDING",
            "ended_at": None,
            "pr_url": None,
        },
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as fh:
        yaml.safe_dump(payload, fh, sort_keys=False, default_flow_style=False)
    return out_path


def write_pass2_outcome(
    spec_path: pathlib.Path,
    *,
    bug_id: str,
    pr_url: str | None,
    ended_at: str,
    status: str = "SUCCESS",
) -> pathlib.Path:
    """Update the `pass2` sub-block of an existing outcome.yaml in place."""
    spec_path = pathlib.Path(spec_path)
    out_path = spec_path.parent / f"{bug_id}.outcome.yaml"
    if not out_path.exists():
        raise FileNotFoundError(
            f"Cannot write pass-2 outcome: {out_path} not present "
            "(pass 1 must run first)"
        )
    data = yaml.safe_load(out_path.read_text()) or {}
    pass2 = data.setdefault("pass2", {})
    pass2["status"] = status
    pass2["ended_at"] = ended_at
    pass2["pr_url"] = pr_url
    with out_path.open("w", encoding="utf-8") as fh:
        yaml.safe_dump(data, fh, sort_keys=False, default_flow_style=False)
    return out_path


def mark_aborted(spec_path: pathlib.Path, *, bug_id: str, ended_at: str) -> pathlib.Path:
    """Flip an existing outcome.yaml's pass1.status to ABORTED.

    Used by `abort_spec` after the branch has been deleted. If no
    outcome.yaml exists yet (operator aborted before pass 1 ran),
    writes a minimal stub.
    """
    spec_path = pathlib.Path(spec_path)
    out_path = spec_path.parent / f"{bug_id}.outcome.yaml"
    if out_path.exists():
        data = yaml.safe_load(out_path.read_text()) or {}
        pass1 = data.setdefault("pass1", {})
        pass1["status"] = "ABORTED"
        pass1["ended_at"] = ended_at
    else:
        data = {
            "bug_id": bug_id,
            "spec_path": str(spec_path),
            "started_at": ended_at,
            "pass1": {
                "status": "ABORTED",
                "ended_at": ended_at,
                "branch": None,
                "red_commit_sha": None,
                "green_commit_shas": [],
                "head_sha": None,
                "red_test": None,
                "green_test": None,
                "sanity_tests": [],
                "halt_step": None,
                "halt_reason": "operator aborted before pass 1 ran",
            },
            "pass2": {"status": "PENDING", "ended_at": None, "pr_url": None},
        }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as fh:
        yaml.safe_dump(data, fh, sort_keys=False, default_flow_style=False)
    return out_path


def read_outcome(spec_path: pathlib.Path, bug_id: str) -> dict[str, Any] | None:
    """Read `<spec_dir>/<bug_id>.outcome.yaml` or return None if absent.

    We use a try/except on the open call rather than `exists()` so this
    function is robust under test-mode `pathlib.Path.exists` patches
    (workflow tests patch it globally to short-circuit the dirty-tree
    check; we mustn't be fooled by that).
    """
    spec_path = pathlib.Path(spec_path)
    out_path = spec_path.parent / f"{bug_id}.outcome.yaml"
    try:
        text = out_path.read_text()
    except (OSError, FileNotFoundError):
        return None
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        return None
    if not isinstance(data, dict):
        return None
    return data


def is_v01_schema(data: dict[str, Any] | None) -> bool:
    """Detect a v0.1.0-shape outcome (top-level `status` + `git` + `tests`).

    v0.2.0 outcomes have `pass1` and `pass2` sub-blocks instead. We treat
    anything matching the v0.1.0 shape as legacy and let the caller log a
    warning + treat as FRESH per the instruction.
    """
    if not isinstance(data, dict):
        return False
    if "pass1" in data or "pass2" in data:
        return False
    # Heuristic: v0.1.0 had top-level status + tests + git.
    return (
        "status" in data
        and "tests" in data
        and "git" in data
    )
