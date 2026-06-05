"""Thin git subprocess wrappers built on `SubprocessRunner`.

Each function returns the underlying `RunResult` (or a parsed scalar where
the design's per-step workflow needs one) and raises `GitOpsError` on a
non-zero exit. Callers should NOT swallow the error to retry; the
workflow's design treats every git failure as a halt.
"""

from __future__ import annotations

from .subprocess_runner import RunResult, SubprocessRunner


class GitOpsError(Exception):
    """Raised when a git subprocess returns a non-zero exit code."""

    def __init__(self, message: str, result: RunResult | None = None) -> None:
        super().__init__(message)
        self.result = result


def _check(result: RunResult, what: str) -> RunResult:
    if result.exit_code != 0:
        tail = "\n".join(result.stderr_tail[-10:]) or "(no stderr)"
        raise GitOpsError(
            f"{what} failed (exit={result.exit_code}): {tail}",
            result=result,
        )
    return result


def status_porcelain(
    runner: SubprocessRunner,
    cwd: str,
    *,
    timeout: int = 60,
    log_basename: str = "git.status",
) -> str:
    """Return the `git status --porcelain` output (empty string == clean)."""
    result = runner.run(
        ["git", "status", "--porcelain"],
        cwd=cwd,
        timeout_seconds=timeout,
        log_basename=log_basename,
    )
    _check(result, "git status --porcelain")
    return "\n".join(result.stdout_tail).strip()


def fetch(
    runner: SubprocessRunner,
    cwd: str,
    remote: str,
    branch: str,
    *,
    timeout: int = 60,
    log_basename: str = "git.fetch",
) -> RunResult:
    """`git fetch <remote> <branch>`."""
    result = runner.run(
        ["git", "fetch", remote, branch],
        cwd=cwd,
        timeout_seconds=timeout,
        log_basename=log_basename,
    )
    return _check(result, f"git fetch {remote} {branch}")


def rev_parse_short(
    runner: SubprocessRunner,
    cwd: str,
    ref: str,
    *,
    timeout: int = 60,
    log_basename: str = "git.rev-parse",
) -> str:
    """Return the short SHA for `ref` (`git rev-parse --short <ref>`)."""
    result = runner.run(
        ["git", "rev-parse", "--short", ref],
        cwd=cwd,
        timeout_seconds=timeout,
        log_basename=log_basename,
    )
    _check(result, f"git rev-parse --short {ref}")
    return "\n".join(result.stdout_tail).strip()


def checkout(
    runner: SubprocessRunner,
    cwd: str,
    branch: str,
    *,
    create: bool = False,
    base: str | None = None,
    timeout: int = 60,
    log_basename: str = "git.checkout",
) -> RunResult:
    """`git checkout [-b] <branch> [<base>]`."""
    cmd: list[str] = ["git", "checkout"]
    if create:
        cmd.append("-b")
    cmd.append(branch)
    if base is not None:
        cmd.append(base)
    result = runner.run(
        cmd,
        cwd=cwd,
        timeout_seconds=timeout,
        log_basename=log_basename,
    )
    return _check(result, " ".join(cmd))


def branch_exists(
    runner: SubprocessRunner,
    cwd: str,
    name: str,
    *,
    timeout: int = 60,
    log_basename: str = "git.branch-exists",
) -> bool:
    """Return True if a local branch named `name` exists.

    Uses `git rev-parse --verify refs/heads/<name>`: exit 0 means the
    branch exists; non-zero means it does not. This is the standard
    porcelain-safe way to test branch existence without parsing
    `git branch` output.
    """
    result = runner.run(
        ["git", "rev-parse", "--verify", f"refs/heads/{name}"],
        cwd=cwd,
        timeout_seconds=timeout,
        log_basename=log_basename,
    )
    return result.exit_code == 0


def branch_delete(
    runner: SubprocessRunner,
    cwd: str,
    name: str,
    *,
    timeout: int = 60,
    log_basename: str = "git.branch-delete",
) -> RunResult:
    """`git branch -D <name>` (force-delete a local branch)."""
    result = runner.run(
        ["git", "branch", "-D", name],
        cwd=cwd,
        timeout_seconds=timeout,
        log_basename=log_basename,
    )
    return _check(result, f"git branch -D {name}")


def reset_hard(
    runner: SubprocessRunner,
    cwd: str,
    ref: str,
    *,
    timeout: int = 60,
    log_basename: str = "git.reset",
) -> RunResult:
    """`git reset --hard <ref>`."""
    result = runner.run(
        ["git", "reset", "--hard", ref],
        cwd=cwd,
        timeout_seconds=timeout,
        log_basename=log_basename,
    )
    return _check(result, f"git reset --hard {ref}")


def push(
    runner: SubprocessRunner,
    cwd: str,
    remote: str,
    branch: str,
    *,
    set_upstream: bool = False,
    timeout: int = 120,
    log_basename: str = "git.push",
) -> RunResult:
    """`git push [-u] <remote> <branch>`."""
    cmd = ["git", "push"]
    if set_upstream:
        cmd.append("-u")
    cmd.extend([remote, branch])
    result = runner.run(
        cmd,
        cwd=cwd,
        timeout_seconds=timeout,
        log_basename=log_basename,
    )
    return _check(result, " ".join(cmd))


def apply_patch(
    runner: SubprocessRunner,
    cwd: str,
    patch_path: str,
    *,
    three_way: bool = True,
    ignore_whitespace: bool = True,
    timeout: int = 60,
    log_basename: str = "git.apply",
) -> RunResult:
    """`git apply --whitespace=nowarn [--ignore-whitespace] [--3way] <patch>`."""
    cmd = ["git", "apply", "--whitespace=nowarn"]
    if ignore_whitespace:
        cmd.append("--ignore-whitespace")
    if three_way:
        cmd.append("--3way")
    cmd.append(patch_path)
    result = runner.run(
        cmd,
        cwd=cwd,
        timeout_seconds=timeout,
        log_basename=log_basename,
    )
    return _check(result, f"git apply {patch_path}")


def add(
    runner: SubprocessRunner,
    cwd: str,
    paths: list[str],
    *,
    timeout: int = 60,
    log_basename: str = "git.add",
) -> RunResult:
    """`git add <paths...>`."""
    if not paths:
        raise GitOpsError("git add called with empty paths list")
    result = runner.run(
        ["git", "add", "--", *paths],
        cwd=cwd,
        timeout_seconds=timeout,
        log_basename=log_basename,
    )
    return _check(result, "git add")


def diff_name_only(
    runner: SubprocessRunner,
    cwd: str,
    ref: str = "HEAD",
    *,
    timeout: int = 60,
    log_basename: str = "git.diff-name-only",
) -> list[str]:
    """Return `git diff --name-only <ref>` as a list of paths."""
    result = runner.run(
        ["git", "diff", "--name-only", ref],
        cwd=cwd,
        timeout_seconds=timeout,
        log_basename=log_basename,
    )
    _check(result, f"git diff --name-only {ref}")
    return [line for line in result.stdout_tail if line.strip()]


def commit(
    runner: SubprocessRunner,
    cwd: str,
    message: str,
    *,
    timeout: int = 60,
    log_basename: str = "git.commit",
) -> RunResult:
    """`git commit -m <message>`."""
    result = runner.run(
        ["git", "commit", "-m", message],
        cwd=cwd,
        timeout_seconds=timeout,
        log_basename=log_basename,
    )
    return _check(result, "git commit")


def show_stat(
    runner: SubprocessRunner,
    cwd: str,
    ref: str,
    *,
    timeout: int = 60,
    log_basename: str = "git.show-stat",
) -> str:
    """`git show --stat <ref>` → returns the stdout tail as a single string."""
    result = runner.run(
        ["git", "show", "--stat", ref],
        cwd=cwd,
        timeout_seconds=timeout,
        log_basename=log_basename,
    )
    _check(result, f"git show --stat {ref}")
    return "\n".join(result.stdout_tail)
