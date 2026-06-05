"""Thin `gh` CLI subprocess wrappers built on `SubprocessRunner`.

Boundary intentionally named `gh_ops` so a future GitLab/Bitbucket sibling
can sit next to it without rewriting `workflow.py` (per design v2's
"Out of scope / future work").
"""

from __future__ import annotations

import re

from .subprocess_runner import RunResult, SubprocessRunner


class GhOpsError(Exception):
    """Raised when a `gh` subprocess returns a non-zero exit code."""

    def __init__(self, message: str, result: RunResult | None = None) -> None:
        super().__init__(message)
        self.result = result


def auth_status(
    runner: SubprocessRunner,
    *,
    cwd: str,
    timeout: int = 30,
    log_basename: str = "gh.auth-status",
) -> bool:
    """Return True if `gh auth status` reports authenticated with `repo` scope.

    `gh auth status` writes to stderr (not stdout) — so we inspect the
    stderr tail. Exit 0 with a `repo` scope present anywhere is the
    success condition.
    """
    result = runner.run(
        ["gh", "auth", "status"],
        cwd=cwd,
        timeout_seconds=timeout,
        log_basename=log_basename,
    )
    if result.exit_code != 0:
        return False
    combined = "\n".join(result.stdout_tail + result.stderr_tail)
    # `gh auth status` prints something like "Token scopes: 'repo', 'gist'".
    # Accept the `repo` scope OR any scope superseding it (`repo:*`).
    return bool(re.search(r"\brepo\b", combined))


def repo_exists(
    runner: SubprocessRunner,
    owner: str,
    repo: str,
    *,
    cwd: str,
    timeout: int = 30,
    log_basename: str = "gh.repo-exists",
) -> bool:
    """Return True iff `gh api repos/<owner>/<repo>` exits 0."""
    result = runner.run(
        ["gh", "api", f"repos/{owner}/{repo}"],
        cwd=cwd,
        timeout_seconds=timeout,
        log_basename=log_basename,
    )
    return result.exit_code == 0


def fork(
    runner: SubprocessRunner,
    upstream_owner: str,
    upstream_repo: str,
    *,
    cwd: str,
    remote: bool = True,
    clone: bool = True,
    timeout: int = 120,
    log_basename: str = "gh.fork",
) -> RunResult:
    """`gh repo fork <owner>/<repo> [--remote] [--clone]`.

    Note: `--remote`, NOT `--remote=true`. The bash form `--remote=true` is
    accepted by some `gh` versions but breaks on others; the bare `--remote`
    flag is the safe form (per design v2's "Per-step workflow" step 4).
    """
    cmd = ["gh", "repo", "fork", f"{upstream_owner}/{upstream_repo}"]
    if remote:
        cmd.append("--remote")
    if clone:
        cmd.append("--clone")
    result = runner.run(
        cmd,
        cwd=cwd,
        timeout_seconds=timeout,
        log_basename=log_basename,
    )
    if result.exit_code != 0:
        tail = "\n".join(result.stderr_tail[-10:]) or "(no stderr)"
        raise GhOpsError(
            f"gh repo fork failed (exit={result.exit_code}): {tail}",
            result=result,
        )
    return result


def clone(
    runner: SubprocessRunner,
    owner: str,
    repo: str,
    dest: str,
    *,
    cwd: str,
    timeout: int = 300,
    log_basename: str = "gh.clone",
) -> RunResult:
    """`gh repo clone <owner>/<repo> <dest>`."""
    cmd = ["gh", "repo", "clone", f"{owner}/{repo}", dest]
    result = runner.run(
        cmd,
        cwd=cwd,
        timeout_seconds=timeout,
        log_basename=log_basename,
    )
    if result.exit_code != 0:
        tail = "\n".join(result.stderr_tail[-10:]) or "(no stderr)"
        raise GhOpsError(
            f"gh repo clone failed (exit={result.exit_code}): {tail}",
            result=result,
        )
    return result


_PR_URL_RE = re.compile(r"https?://[^\s]+/pull/(\d+)")


def pr_create(
    runner: SubprocessRunner,
    upstream_owner: str,
    upstream_repo: str,
    *,
    cwd: str,
    base: str,
    head: str,
    title: str,
    body_file: str,
    draft: bool = False,
    labels: list[str] | None = None,
    host: str = "github.com",
    timeout: int = 120,
    log_basename: str = "gh.pr-create",
) -> dict:
    """`gh pr create ...` — returns {url, number} parsed from stdout.

    The `--repo` flag is host-agnostic; the `host` parameter is reserved
    for future GH-Enterprise plumbing but not exercised in v1 since the
    user's existing `gh auth login --hostname <host>` already binds the
    CLI to the right server.
    """
    cmd = [
        "gh",
        "pr",
        "create",
        "--repo",
        f"{upstream_owner}/{upstream_repo}",
        "--base",
        base,
        "--head",
        head,
        "--title",
        title,
        "--body-file",
        body_file,
    ]
    if draft:
        cmd.append("--draft")
    for label in labels or []:
        cmd.extend(["--label", label])
    extra_env = {"GH_HOST": host} if host and host != "github.com" else None
    result = runner.run(
        cmd,
        cwd=cwd,
        timeout_seconds=timeout,
        log_basename=log_basename,
        extra_env=extra_env,
    )
    if result.exit_code != 0:
        tail = "\n".join(result.stderr_tail[-10:]) or "(no stderr)"
        raise GhOpsError(
            f"gh pr create failed (exit={result.exit_code}): {tail}",
            result=result,
        )
    combined = "\n".join(result.stdout_tail + result.stderr_tail)
    m = _PR_URL_RE.search(combined)
    url = m.group(0) if m else ""
    number = int(m.group(1)) if m else None
    return {"url": url, "number": number, "raw": combined}
