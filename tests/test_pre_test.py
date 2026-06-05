"""Tests for the v0.3.1 `pre_test_command` feature.

Covers:
  - Schema additions (top-level + per-step).
  - Profile-var substitution in effective_pre_test_command().
  - Workflow integration: SKIPPED (no command), OK (command passes),
    FAILED (command exits nonzero → halt + outcome.yaml halt_step).
  - Backwards compat: a v0.3.0 spec without pre_test_command still
    proceeds normally.
"""

from __future__ import annotations

import pathlib
from dataclasses import dataclass
from typing import Any

import pytest
import yaml

from bugspec.outcome import write_pass1_outcome
from bugspec.spec import BugSpec
from bugspec.workflow import WorkflowResult, _run_pass1


# --- Schema tests -----------------------------------------------------------


def _minimal_spec_dict(
    *,
    with_pre_test: bool = False,
    pre_test_command: str | None = None,
    pre_test_suggested_fix: str | None = None,
) -> dict[str, Any]:
    """Build a minimal spec dict ready for from_yaml round-trip."""
    spec = {
        "bug_id": "BUG-T1",
        "title": "Tiny test bug",
        "upstream": {
            "owner": "octo",
            "repo": "foo",
            "base_branch": "main",
        },
        "fork": {"owner": "me", "repo": "foo"},
        "artifacts": {
            "red_patch": "red.patch",
            "green_patches": ["green.patch"],
            "pr_body": "pr.md",
        },
        "branch": "test/bug-t1",
        "red_commit": {"message": "test: add"},
        "green_commits": [{"message": "fix: add"}],
        "red_test": {
            "command": "echo red",
            "expected_exit": "nonzero",
        },
        "green_test": {
            "command": "echo green",
            "expected_exit": "zero",
        },
        "pr": {"title": "fix: T1"},
    }
    if with_pre_test:
        if pre_test_command is not None:
            spec["pre_test_command"] = pre_test_command
        if pre_test_suggested_fix is not None:
            spec["pre_test_suggested_fix"] = pre_test_suggested_fix
    return spec


def _write_spec_files(
    tmp_path: pathlib.Path, spec_data: dict[str, Any]
) -> pathlib.Path:
    """Write a spec + the dummy patch + pr_body files to tmp_path."""
    spec_path = tmp_path / "spec.yaml"
    spec_path.write_text(yaml.safe_dump(spec_data))
    (tmp_path / "red.patch").write_text("dummy red\n")
    (tmp_path / "green.patch").write_text("dummy green\n")
    (tmp_path / "pr.md").write_text("PR body\n")
    return spec_path


def test_backwards_compat_no_pre_test_field(tmp_path: pathlib.Path) -> None:
    """A v0.3.0 spec (no pre_test_command) loads + resolves to None."""
    spec_path = _write_spec_files(tmp_path, _minimal_spec_dict())
    spec = BugSpec.from_yaml(spec_path)
    assert spec.pre_test_command is None
    assert spec.pre_test_suggested_fix is None
    assert spec.effective_pre_test_command() is None
    assert spec.effective_pre_test_suggested_fix() is None


def test_top_level_pre_test_command_loads(tmp_path: pathlib.Path) -> None:
    """Top-level pre_test_command persists through from_yaml."""
    spec_data = _minimal_spec_dict(
        with_pre_test=True,
        pre_test_command="mvn -pl {module} spotless:check",
        pre_test_suggested_fix="mvn -pl {module} spotless:apply",
    )
    spec_data["vars"] = {"module": "gson"}
    spec_path = _write_spec_files(tmp_path, spec_data)
    spec = BugSpec.from_yaml(spec_path)
    assert spec.pre_test_command == "mvn -pl {module} spotless:check"
    # effective_* substitutes vars.
    assert (
        spec.effective_pre_test_command()
        == "mvn -pl gson spotless:check"
    )
    assert (
        spec.effective_pre_test_suggested_fix()
        == "mvn -pl gson spotless:apply"
    )


def test_per_step_pre_test_overrides_top_level(
    tmp_path: pathlib.Path,
) -> None:
    """A per-step pre_test_command beats the top-level value."""
    spec_data = _minimal_spec_dict(
        with_pre_test=True,
        pre_test_command="top",
        pre_test_suggested_fix="top-fix",
    )
    spec_data["red_test"]["pre_test_command"] = "per-step"
    spec_data["red_test"]["pre_test_suggested_fix"] = "per-step-fix"
    spec_path = _write_spec_files(tmp_path, spec_data)
    spec = BugSpec.from_yaml(spec_path)
    assert spec.effective_pre_test_command() == "per-step"
    assert spec.effective_pre_test_suggested_fix() == "per-step-fix"


# --- Workflow integration ---------------------------------------------------


@dataclass
class _FakeRunResult:
    exit_code: int


class _FakeRunner:
    """Stand-in SubprocessRunner used to gate _run_pass1 to step 10.

    Pass 1 runs steps 1..15 in sequence. To test the pre_test_check
    branch in isolation we patch the workflow's `runner.run` so step 10
    sees the result we want, and we short-circuit later steps by
    raising in earlier ones — but the cleanest path is to call
    `_run_pass1` in dry_run mode for SKIPPED, and patch a single step
    for the OK/FAILED branches.
    """

    def __init__(
        self,
        log_dir: pathlib.Path,
        *,
        pre_test_exit: int = 0,
    ) -> None:
        self.log_dir = log_dir
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.pre_test_exit = pre_test_exit
        self.calls: list[tuple] = []

    def run(self, command, *, cwd, timeout_seconds, log_basename, **kw):
        """Capture every command; return a fake result keyed on log_basename."""
        self.calls.append((tuple(command), cwd, log_basename))
        # Stub out stdout/stderr files so the workflow's `step_fail` path
        # has something to point at.
        (self.log_dir / f"{log_basename}.stdout.log").write_text("")
        (self.log_dir / f"{log_basename}.stderr.log").write_text("")
        if log_basename == "step10.pre-test-check":
            return _FakeRunResult(exit_code=self.pre_test_exit)
        # Default: succeed (we never expect this in pre_test isolation
        # tests because we raise after step 10).
        return _FakeRunResult(exit_code=0)


def _make_spec(
    tmp_path: pathlib.Path,
    *,
    pre_test_command: str | None,
    pre_test_suggested_fix: str | None = "FIXME",
) -> tuple[BugSpec, pathlib.Path]:
    data = _minimal_spec_dict()
    if pre_test_command is not None:
        data["pre_test_command"] = pre_test_command
        data["pre_test_suggested_fix"] = pre_test_suggested_fix
    spec_path = _write_spec_files(tmp_path, data)
    return BugSpec.from_yaml(spec_path), spec_path


def test_pre_test_skipped_when_not_configured(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No pre_test_command → step 10 prints SKIPPED with `skipped=True`."""
    spec, spec_path = _make_spec(tmp_path, pre_test_command=None)

    # Patch earlier steps to a no-op so _run_pass1 reaches step 10 cleanly.
    # We do this by running dry-run (every step short-circuits with skipped=True).
    runner = _FakeRunner(log_dir=tmp_path / "logs")
    result = _run_pass1(
        spec,
        runner=runner,  # type: ignore[arg-type]
        dry_run=True,
        spec_path=spec_path,
    )

    pre_test_step = next(
        so for so in result.steps_executed
        if so.step_name == "10.pre_test_check"
    )
    # Dry-run records a _dry_run_step; reason mentions "no pre_test_command".
    assert pre_test_step.skipped is True
    assert "no pre_test_command" in (pre_test_step.halt_reason or "").lower()


def test_pre_test_ok_when_command_passes(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Pre-test command exits 0 → step 10 OK, pass 1 continues."""
    spec, spec_path = _make_spec(
        tmp_path, pre_test_command="echo ok"
    )

    # Patch step 1..9 so they don't try to do real git/gh work.
    from bugspec import gh_ops, git_ops, test_runners

    monkeypatch.setattr(
        BugSpec, "validate_artifacts_exist", lambda self: []
    )
    monkeypatch.setattr(
        gh_ops, "auth_status", lambda *a, **kw: True
    )
    monkeypatch.setattr(
        git_ops, "status_porcelain", lambda *a, **kw: ""
    )
    monkeypatch.setattr(
        gh_ops, "repo_exists", lambda *a, **kw: True
    )
    monkeypatch.setattr(gh_ops, "fork", lambda *a, **kw: None)
    monkeypatch.setattr(gh_ops, "clone", lambda *a, **kw: None)
    monkeypatch.setattr(git_ops, "fetch", lambda *a, **kw: None)
    monkeypatch.setattr(
        git_ops, "rev_parse_short", lambda *a, **kw: "abc123"
    )
    monkeypatch.setattr(git_ops, "checkout", lambda *a, **kw: None)
    monkeypatch.setattr(git_ops, "reset_hard", lambda *a, **kw: None)
    monkeypatch.setattr(git_ops, "push", lambda *a, **kw: None)
    monkeypatch.setattr(
        git_ops, "branch_exists", lambda *a, **kw: False
    )
    monkeypatch.setattr(git_ops, "apply_patch", lambda *a, **kw: None)
    monkeypatch.setattr(
        git_ops, "diff_name_only", lambda *a, **kw: ["file.txt"]
    )
    monkeypatch.setattr(git_ops, "add", lambda *a, **kw: None)
    monkeypatch.setattr(git_ops, "commit", lambda *a, **kw: None)

    # Stub red_test, green_test, sanity to PASS so the run completes.
    class _OK:
        passed = True
        exit_code = 0
        stdout_match_passed = True
        stderr_match_passed = True
        expected_exit_passed = True
        stdout_tail: list[str] = []
        stderr_tail: list[str] = []
        timed_out = False
        duration_seconds = 0.0
        command = ""
        log_path = None

    monkeypatch.setattr(
        test_runners, "run_test", lambda *a, **kw: _OK()
    )

    # The clone_dir defaults to <log_dir>/clones/octo-foo if fork.clone_dir
    # is not set; create it so the dirty-tree check doesn't error.
    (tmp_path / "logs" / "clones" / "octo-foo").mkdir(parents=True)

    runner = _FakeRunner(
        log_dir=tmp_path / "logs", pre_test_exit=0
    )
    result = _run_pass1(
        spec,
        runner=runner,  # type: ignore[arg-type]
        dry_run=False,
        spec_path=spec_path,
    )
    pre_test_step = next(
        so for so in result.steps_executed
        if so.step_name == "10.pre_test_check"
    )
    assert pre_test_step.halted is False
    assert pre_test_step.skipped is False
    # And the runner was actually invoked with the pre_test_check basename.
    assert any(
        c[2] == "step10.pre-test-check" for c in runner.calls
    )


def test_pre_test_failed_halts_pass1_with_outcome(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Pre-test command exits 1 → pass 1 halts with halt_step=10.pre_test_check."""
    spec, spec_path = _make_spec(
        tmp_path,
        pre_test_command="false",
        pre_test_suggested_fix="run the suggested fix",
    )

    from bugspec import gh_ops, git_ops

    monkeypatch.setattr(
        BugSpec, "validate_artifacts_exist", lambda self: []
    )
    monkeypatch.setattr(
        gh_ops, "auth_status", lambda *a, **kw: True
    )
    monkeypatch.setattr(
        git_ops, "status_porcelain", lambda *a, **kw: ""
    )
    monkeypatch.setattr(
        gh_ops, "repo_exists", lambda *a, **kw: True
    )
    monkeypatch.setattr(gh_ops, "fork", lambda *a, **kw: None)
    monkeypatch.setattr(gh_ops, "clone", lambda *a, **kw: None)
    monkeypatch.setattr(git_ops, "fetch", lambda *a, **kw: None)
    monkeypatch.setattr(
        git_ops, "rev_parse_short", lambda *a, **kw: "abc123"
    )
    monkeypatch.setattr(git_ops, "checkout", lambda *a, **kw: None)
    monkeypatch.setattr(git_ops, "reset_hard", lambda *a, **kw: None)
    monkeypatch.setattr(git_ops, "push", lambda *a, **kw: None)
    monkeypatch.setattr(
        git_ops, "branch_exists", lambda *a, **kw: False
    )
    monkeypatch.setattr(git_ops, "apply_patch", lambda *a, **kw: None)
    monkeypatch.setattr(
        git_ops, "diff_name_only", lambda *a, **kw: ["file.txt"]
    )
    monkeypatch.setattr(git_ops, "add", lambda *a, **kw: None)
    monkeypatch.setattr(git_ops, "commit", lambda *a, **kw: None)

    (tmp_path / "logs" / "clones" / "octo-foo").mkdir(parents=True)
    runner = _FakeRunner(
        log_dir=tmp_path / "logs", pre_test_exit=1
    )
    result = _run_pass1(
        spec,
        runner=runner,  # type: ignore[arg-type]
        dry_run=False,
        spec_path=spec_path,
    )
    assert result.status == "FAILED"
    pre_test_step = next(
        so for so in result.steps_executed
        if so.step_name == "10.pre_test_check"
    )
    assert pre_test_step.halted is True
    assert "pre_test_check failed" in (
        pre_test_step.halt_reason or ""
    ).lower()

    # Outcome.yaml must record halt_step="10.pre_test_check" and
    # pass1.status="PASS1_FAILED".
    log_dir = tmp_path / "logs"
    write_pass1_outcome(
        spec, result, log_dir,
        spec_path=spec_path,
        started_at="2026-06-05T00:00:00Z",
    )
    outcome_path = spec_path.parent / "BUG-T1.outcome.yaml"
    outcome_data = yaml.safe_load(outcome_path.read_text())
    assert outcome_data["pass1"]["status"] == "PASS1_FAILED"
    assert outcome_data["pass1"]["halt_step"] == "10.pre_test_check"
