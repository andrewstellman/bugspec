"""Light tests for bugspec.gh_ops with mocked subprocess runner.

Thin wrapper module — we don't need to exercise real `gh` binaries. We
mock `SubprocessRunner.run` to return canned RunResults.
"""

from __future__ import annotations

import pathlib
from unittest.mock import MagicMock

import pytest

from bugspec import gh_ops
from bugspec.subprocess_runner import RunResult


def _mk_runner(exit_code: int, stdout: list[str] | None = None, stderr: list[str] | None = None):
    runner = MagicMock()
    runner.log_dir = pathlib.Path("/tmp")
    runner.run.return_value = RunResult(
        command=[],
        cwd="/tmp",
        exit_code=exit_code,
        duration_seconds=0.01,
        stdout_log_path=pathlib.Path("/tmp/x.out"),
        stderr_log_path=pathlib.Path("/tmp/x.err"),
        stdout_tail=stdout or [],
        stderr_tail=stderr or [],
    )
    return runner


def test_auth_status_true_when_repo_scope_present() -> None:
    runner = _mk_runner(
        0,
        stderr=[
            "Logged in to github.com as andrewstellman",
            "Token scopes: 'repo', 'gist', 'workflow'",
        ],
    )
    assert gh_ops.auth_status(runner, cwd="/tmp") is True


def test_auth_status_false_when_exit_nonzero() -> None:
    runner = _mk_runner(1, stderr=["not authenticated"])
    assert gh_ops.auth_status(runner, cwd="/tmp") is False


def test_auth_status_false_when_no_repo_scope() -> None:
    runner = _mk_runner(0, stderr=["Token scopes: 'public_repo'"])
    assert gh_ops.auth_status(runner, cwd="/tmp") is False


def test_repo_exists_true_on_zero_exit() -> None:
    runner = _mk_runner(0)
    assert gh_ops.repo_exists(runner, "google", "gson", cwd="/tmp") is True


def test_repo_exists_false_on_nonzero_exit() -> None:
    runner = _mk_runner(1)
    assert gh_ops.repo_exists(runner, "google", "no-such", cwd="/tmp") is False


def test_fork_success() -> None:
    runner = _mk_runner(0, stdout=["forked"])
    result = gh_ops.fork(runner, "google", "gson", cwd="/tmp")
    assert result.exit_code == 0
    # Verify the constructed command uses `--remote` not `--remote=true`
    cmd = runner.run.call_args.args[0]
    assert "--remote" in cmd
    assert "--remote=true" not in cmd


def test_fork_failure_raises() -> None:
    runner = _mk_runner(1, stderr=["permission denied"])
    with pytest.raises(gh_ops.GhOpsError):
        gh_ops.fork(runner, "google", "gson", cwd="/tmp")


def test_clone_success() -> None:
    runner = _mk_runner(0)
    result = gh_ops.clone(runner, "andrewstellman", "gson", "/tmp/dest", cwd="/tmp")
    assert result.exit_code == 0


def test_clone_failure_raises() -> None:
    runner = _mk_runner(1, stderr=["nope"])
    with pytest.raises(gh_ops.GhOpsError):
        gh_ops.clone(runner, "x", "y", "/tmp/dest", cwd="/tmp")


def test_pr_create_parses_url_and_number() -> None:
    runner = _mk_runner(
        0,
        stdout=["https://github.com/google/gson/pull/3050"],
    )
    info = gh_ops.pr_create(
        runner,
        "google",
        "gson",
        cwd="/tmp",
        base="main",
        head="andrewstellman:qpb/bug-001",
        title="fix: x",
        body_file="/tmp/body.md",
    )
    assert info["url"] == "https://github.com/google/gson/pull/3050"
    assert info["number"] == 3050


def test_pr_create_with_draft_and_labels() -> None:
    runner = _mk_runner(0, stdout=["https://github.com/x/y/pull/1"])
    gh_ops.pr_create(
        runner,
        "x",
        "y",
        cwd="/tmp",
        base="main",
        head="z:b",
        title="t",
        body_file="/tmp/b.md",
        draft=True,
        labels=["bug", "test"],
    )
    cmd = runner.run.call_args.args[0]
    assert "--draft" in cmd
    assert cmd.count("--label") == 2


def test_pr_create_failure_raises() -> None:
    runner = _mk_runner(1, stderr=["api error"])
    with pytest.raises(gh_ops.GhOpsError):
        gh_ops.pr_create(
            runner, "x", "y", cwd="/tmp", base="m", head="h", title="t",
            body_file="/tmp/b.md",
        )
