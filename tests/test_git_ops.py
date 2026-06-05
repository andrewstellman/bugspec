"""Light tests for bugspec.git_ops.

Thin wrapper module; per design these only need ~50% coverage. We run real
`git` commands against a tempdir-init'd repo to exercise the happy paths +
one error path.
"""

from __future__ import annotations

import pathlib
import shutil
import subprocess

import pytest

from bugspec import git_ops
from bugspec.subprocess_runner import SubprocessRunner


pytestmark = pytest.mark.skipif(
    shutil.which("git") is None, reason="git not available"
)


@pytest.fixture
def repo(tmp_path: pathlib.Path) -> pathlib.Path:
    """Init a fresh git repo with one commit."""
    r = tmp_path / "repo"
    r.mkdir()
    subprocess.check_call(["git", "init", "-q", "-b", "main"], cwd=r)
    subprocess.check_call(
        ["git", "config", "user.email", "test@example.com"], cwd=r
    )
    subprocess.check_call(["git", "config", "user.name", "Test"], cwd=r)
    (r / "README.md").write_text("hi\n")
    subprocess.check_call(["git", "add", "README.md"], cwd=r)
    subprocess.check_call(["git", "commit", "-q", "-m", "init"], cwd=r)
    return r


@pytest.fixture
def runner(tmp_path: pathlib.Path) -> SubprocessRunner:
    return SubprocessRunner(log_dir=tmp_path / "logs")


def test_status_porcelain_clean(repo, runner):
    out = git_ops.status_porcelain(runner, str(repo))
    assert out == ""


def test_status_porcelain_dirty(repo, runner):
    (repo / "README.md").write_text("changed\n")
    out = git_ops.status_porcelain(runner, str(repo))
    assert "README.md" in out


def test_rev_parse_short(repo, runner):
    sha = git_ops.rev_parse_short(runner, str(repo), "HEAD")
    assert len(sha) >= 7  # short SHA


def test_checkout_create_branch(repo, runner):
    git_ops.checkout(runner, str(repo), "feature-x", create=True)
    # Verify we're on the new branch
    out = subprocess.check_output(
        ["git", "branch", "--show-current"], cwd=repo, text=True
    ).strip()
    assert out == "feature-x"


def test_add_and_commit(repo, runner):
    (repo / "newfile.txt").write_text("body\n")
    git_ops.add(runner, str(repo), ["newfile.txt"])
    git_ops.commit(runner, str(repo), "test: add newfile")
    out = subprocess.check_output(
        ["git", "log", "--oneline"], cwd=repo, text=True
    )
    assert "add newfile" in out


def test_diff_name_only_empty(repo, runner):
    out = git_ops.diff_name_only(runner, str(repo))
    assert out == []


def test_show_stat(repo, runner):
    out = git_ops.show_stat(runner, str(repo), "HEAD")
    assert "README.md" in out


def test_git_ops_error_on_nonexistent_ref(repo, runner):
    with pytest.raises(git_ops.GitOpsError):
        git_ops.rev_parse_short(runner, str(repo), "does-not-exist")


def test_add_empty_paths_raises(repo, runner):
    with pytest.raises(git_ops.GitOpsError):
        git_ops.add(runner, str(repo), [])


def test_branch_exists_returns_true_false(repo, runner):
    """branch_exists returns True for the seeded `main` branch and a
    freshly created `feature-x`, and False for a missing branch name."""
    # `main` exists (created at init -b main).
    assert git_ops.branch_exists(runner, str(repo), "main") is True
    # A nonexistent branch returns False (no exception raised).
    assert git_ops.branch_exists(runner, str(repo), "no-such-branch") is False
    # Create a new branch and verify it now exists.
    subprocess.check_call(["git", "branch", "feature-x"], cwd=repo)
    assert git_ops.branch_exists(runner, str(repo), "feature-x") is True


def test_branch_delete_removes_branch(repo, runner):
    """branch_delete force-deletes a local branch."""
    subprocess.check_call(["git", "branch", "to-delete"], cwd=repo)
    assert git_ops.branch_exists(runner, str(repo), "to-delete") is True
    git_ops.branch_delete(runner, str(repo), "to-delete")
    assert git_ops.branch_exists(runner, str(repo), "to-delete") is False
