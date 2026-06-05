"""Per-step workflow orchestration — the 18-step sequence from design v2.

Order (reordered per design v2 fix):
  1. Validate spec
  2. Auth check
  3. Dirty-tree check
  4. Fork or locate
  5. Fetch upstream + verify SHA (BEFORE destructive ops)
  6. Sync fork's base branch with upstream
  7. Create branch off upstream/base
  8. Apply red patch
  9. Stage + commit red
  10. Run red test
  11. Apply green patches
  12. Stage + commit greens (one per green_commits entry)
  13. Run green test
  14. Run sanity tests
  15. Evidence display + approval gate
  16. Push branch
  17. Open PR
  18. Record outcome (caller writes outcome file via outcome.write_outcome)

This module deliberately does NOT execute subprocesses directly — every
git/gh/test call goes through `git_ops` / `gh_ops` / `test_runners`. That
makes the module unit-testable with mock injection of those layers.
"""

from __future__ import annotations

import os
import pathlib
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Literal

from . import gh_ops, git_ops, test_runners
from .progress import Progress, progress_ticker
from .spec import BugSpec
from .subprocess_runner import SubprocessRunner


# --- Result dataclasses ------------------------------------------------------


@dataclass
class StepOutcome:
    step_name: str
    skipped: bool = False
    halted: bool = False
    halt_reason: str | None = None
    duration_seconds: float = 0.0


@dataclass
class WorkflowResult:
    bug_id: str
    status: Literal["SHIPPED", "ABORTED", "FAILED", "SKIPPED"]
    steps_executed: list[StepOutcome] = field(default_factory=list)
    red_commit_sha: str | None = None
    green_commit_shas: list[str] = field(default_factory=list)
    upstream_head_sha_at_start: str | None = None
    test_results: dict = field(default_factory=dict)
    pr: dict | None = None
    error: str | None = None
    started_at: str = ""
    ended_at: str = ""


# --- Helpers -----------------------------------------------------------------


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _resolve_clone_dir(spec: BugSpec, default_root: pathlib.Path) -> pathlib.Path:
    if spec.fork.clone_dir:
        return pathlib.Path(os.path.expanduser(spec.fork.clone_dir)).resolve()
    return (
        default_root
        / "clones"
        / f"{spec.upstream.owner}-{spec.upstream.repo}"
    ).resolve()


def _record(step: str, t0: float, **kwargs: Any) -> StepOutcome:
    return StepOutcome(
        step_name=step,
        duration_seconds=time.monotonic() - t0,
        **kwargs,
    )


def _dry_run_step(name: str, t0: float, command_desc: str) -> StepOutcome:
    return StepOutcome(
        step_name=name,
        skipped=True,
        halted=False,
        halt_reason=f"dry-run: {command_desc}",
        duration_seconds=time.monotonic() - t0,
    )


# --- Main entry point --------------------------------------------------------


def process_spec(
    spec: BugSpec,
    *,
    runner: SubprocessRunner,
    dry_run: bool = False,
    skip_tests: bool = False,
    auto_approve: bool = False,
    no_fork: bool = False,
    gh_host: str = "github.com",
    evidence_lines: int = 30,
    approval_callback: Callable[[BugSpec, dict], str] | None = None,
    progress: Progress | None = None,
) -> WorkflowResult:
    """Run steps 1-17 of the per-step workflow on `spec`.

    Step 18 (outcome file) is the caller's responsibility (caller knows
    the spec path + tool version + log dir).

    `approval_callback(spec, state) -> str` is consulted at step 15 and
    must return one of {"y", "n", "s", "r"}. Returning "r" re-runs the
    sanity tests in place (capped at 3 retries) before re-prompting.

    `progress` is a `Progress` instance used to emit terminal step
    markers. If `None`, we default-construct one (verbose terminal output).
    Pass `Progress(quiet=True)` to suppress per-step lines.
    """
    if progress is None:
        progress = Progress()
    target = (
        f"{spec.upstream.owner}/{spec.upstream.repo}:"
        f"{spec.upstream.base_branch}  "
        f"(fork: {spec.fork.owner}:{spec.branch})"
    )
    # In dry-run mode workflow.py emits dry-run step lines via Progress
    # directly so the CLI's dry-run path no longer needs to re-render
    # the steps after the fact. The header tags dry-run runs explicitly
    # so log scrapers and operators can tell them apart at a glance.
    progress.spec_header(spec.bug_id, spec.title, target, dry_run=dry_run)
    result = WorkflowResult(
        bug_id=spec.bug_id,
        status="FAILED",
        started_at=_now_iso(),
    )
    clone_dir = _resolve_clone_dir(spec, runner.log_dir)

    try:
        # --- Step 1: Validate spec (already loaded; double-check artifacts) --
        t0 = time.monotonic()
        progress.step_start(1, "validate_spec")
        missing = spec.validate_artifacts_exist()
        if missing:
            progress.step_fail(f"missing artifacts: {missing}")
            result.steps_executed.append(
                _record(
                    "1.validate_spec",
                    t0,
                    halted=True,
                    halt_reason=f"missing artifacts: {missing}",
                )
            )
            result.status = "FAILED"
            result.error = f"missing artifacts: {missing}"
            result.ended_at = _now_iso()
            return result
        progress.step_ok()
        result.steps_executed.append(_record("1.validate_spec", t0))

        # --- Step 2: Auth check ----------------------------------------------
        t0 = time.monotonic()
        if dry_run:
            progress.dry_run_step(2, "auth_check", "gh auth status")
            result.steps_executed.append(
                _dry_run_step("2.auth_check", t0, "gh auth status")
            )
        else:
            progress.step_start(2, "auth_check")
            authed = gh_ops.auth_status(runner, cwd=str(runner.log_dir))
            if not authed:
                progress.step_fail("gh not authenticated with repo scope")
                result.steps_executed.append(
                    _record(
                        "2.auth_check",
                        t0,
                        halted=True,
                        halt_reason="gh not authenticated with repo scope",
                    )
                )
                result.status = "FAILED"
                result.error = "gh not authenticated with repo scope"
                result.ended_at = _now_iso()
                return result
            progress.step_ok()
            result.steps_executed.append(_record("2.auth_check", t0))

        # --- Step 3: Dirty-tree check ----------------------------------------
        t0 = time.monotonic()
        if dry_run:
            progress.dry_run_step(
                3,
                "dirty_tree_check",
                f"git -C {clone_dir} status --porcelain",
            )
            result.steps_executed.append(
                _dry_run_step(
                    "3.dirty_tree_check",
                    t0,
                    f"git -C {clone_dir} status --porcelain",
                )
            )
        elif clone_dir.exists():
            progress.step_start(3, "dirty_tree_check")
            dirty = git_ops.status_porcelain(
                runner, str(clone_dir), log_basename="step3.git-status"
            )
            if dirty:
                progress.step_fail(
                    f"uncommitted changes in {clone_dir}; resolve "
                    "before continuing."
                )
                result.steps_executed.append(
                    _record(
                        "3.dirty_tree_check",
                        t0,
                        halted=True,
                        halt_reason=(
                            f"uncommitted changes in {clone_dir}; "
                            "resolve before continuing."
                        ),
                    )
                )
                result.status = "FAILED"
                result.error = f"uncommitted changes in {clone_dir}"
                result.ended_at = _now_iso()
                return result
            progress.step_ok("clean")
            result.steps_executed.append(_record("3.dirty_tree_check", t0))
        else:
            progress.step_start(3, "dirty_tree_check")
            progress.step_skipped("clone_dir does not yet exist")
            result.steps_executed.append(
                _record(
                    "3.dirty_tree_check",
                    t0,
                    skipped=True,
                    halt_reason="clone_dir does not yet exist",
                )
            )

        # --- Step 4: Fork or locate ------------------------------------------
        t0 = time.monotonic()
        if no_fork:
            progress.step_start(4, "fork_or_locate")
            progress.step_skipped("--no-fork")
            result.steps_executed.append(
                _record(
                    "4.fork_or_locate",
                    t0,
                    skipped=True,
                    halt_reason="--no-fork",
                )
            )
        elif dry_run:
            progress.dry_run_step(
                4,
                "fork_or_locate",
                (
                    f"gh repo fork {spec.upstream.owner}/{spec.upstream.repo} "
                    f"--remote --clone (if missing) → {clone_dir}"
                ),
            )
            result.steps_executed.append(
                _dry_run_step(
                    "4.fork_or_locate",
                    t0,
                    (
                        f"gh repo fork {spec.upstream.owner}/{spec.upstream.repo} "
                        f"--remote --clone (if missing) → {clone_dir}"
                    ),
                )
            )
        else:
            progress.step_start(4, "fork_or_locate")
            with progress_ticker(progress):
                exists = gh_ops.repo_exists(
                    runner,
                    spec.fork.owner,
                    spec.fork.repo,
                    cwd=str(runner.log_dir),
                    log_basename="step4.repo-exists",
                )
                if not exists:
                    gh_ops.fork(
                        runner,
                        spec.upstream.owner,
                        spec.upstream.repo,
                        cwd=str(runner.log_dir),
                        log_basename="step4.gh-fork",
                    )
                    summary = "forked"
                elif not clone_dir.exists():
                    clone_dir.parent.mkdir(parents=True, exist_ok=True)
                    gh_ops.clone(
                        runner,
                        spec.fork.owner,
                        spec.fork.repo,
                        str(clone_dir),
                        cwd=str(runner.log_dir),
                        log_basename="step4.gh-clone",
                    )
                    summary = "cloned"
                else:
                    summary = "existing fork, clone present"
            progress.step_ok(summary)
            result.steps_executed.append(_record("4.fork_or_locate", t0))

        # --- Step 5: Fetch upstream + verify SHA (BEFORE destructive ops) ----
        t0 = time.monotonic()
        if dry_run:
            progress.dry_run_step(
                5,
                "fetch_and_verify_sha",
                (
                    f"git -C {clone_dir} fetch upstream "
                    f"{spec.upstream.base_branch}"
                ),
            )
            result.steps_executed.append(
                _dry_run_step(
                    "5.fetch_and_verify_sha",
                    t0,
                    (
                        f"git -C {clone_dir} fetch upstream "
                        f"{spec.upstream.base_branch}"
                    ),
                )
            )
        else:
            progress.step_start(5, "fetch_and_verify_sha")
            with progress_ticker(progress):
                git_ops.fetch(
                    runner,
                    str(clone_dir),
                    "upstream",
                    spec.upstream.base_branch,
                    log_basename="step5.git-fetch",
                )
                sha = git_ops.rev_parse_short(
                    runner,
                    str(clone_dir),
                    f"upstream/{spec.upstream.base_branch}",
                    log_basename="step5.git-rev-parse",
                )
            result.upstream_head_sha_at_start = sha
            expected = spec.upstream.expected_head_sha
            if expected and not sha.startswith(expected) and not expected.startswith(sha):
                is_tty = bool(os.isatty(0)) if hasattr(os, "isatty") else False
                if not is_tty:
                    # Non-TTY / batch mode: fail closed.
                    progress.step_skipped(
                        f"upstream HEAD {sha} != expected {expected}; "
                        "non-TTY"
                    )
                    result.steps_executed.append(
                        _record(
                            "5.fetch_and_verify_sha",
                            t0,
                            halted=True,
                            halt_reason=(
                                f"upstream HEAD {sha} != expected "
                                f"{expected}; skipping in non-TTY mode"
                            ),
                        )
                    )
                    result.status = "SKIPPED"
                    result.error = (
                        f"upstream HEAD {sha} != expected {expected}"
                    )
                    result.ended_at = _now_iso()
                    return result
                # TTY mode: prompt the operator y/n.
                prompt = (
                    f"Upstream HEAD is {sha} but spec expects "
                    f"{expected}. Continue anyway? (y/n) "
                )
                try:
                    choice = input(prompt).strip().lower()
                except EOFError:
                    choice = ""
                if choice != "y":
                    progress.step_skipped(
                        "HEAD SHA mismatch, operator declined"
                    )
                    result.steps_executed.append(
                        _record(
                            "5.fetch_and_verify_sha",
                            t0,
                            skipped=True,
                            halt_reason=(
                                "HEAD SHA mismatch, operator declined"
                            ),
                        )
                    )
                    result.status = "SKIPPED"
                    result.error = (
                        "HEAD SHA mismatch, operator declined"
                    )
                    result.ended_at = _now_iso()
                    return result
            progress.step_ok(f"HEAD={sha}")
            result.steps_executed.append(_record("5.fetch_and_verify_sha", t0))

        # --- Step 6: Sync fork's base branch with upstream -------------------
        t0 = time.monotonic()
        if dry_run:
            progress.dry_run_step(
                6,
                "sync_base_branch",
                (
                    f"git -C {clone_dir} checkout {spec.upstream.base_branch} && "
                    f"git reset --hard upstream/{spec.upstream.base_branch} && "
                    f"git push origin {spec.upstream.base_branch}"
                ),
            )
            result.steps_executed.append(
                _dry_run_step(
                    "6.sync_base_branch",
                    t0,
                    (
                        f"git -C {clone_dir} checkout {spec.upstream.base_branch} && "
                        f"git reset --hard upstream/{spec.upstream.base_branch} && "
                        f"git push origin {spec.upstream.base_branch}"
                    ),
                )
            )
        else:
            progress.step_start(6, "sync_base_branch")
            git_ops.checkout(
                runner,
                str(clone_dir),
                spec.upstream.base_branch,
                log_basename="step6.git-checkout-base",
            )
            git_ops.reset_hard(
                runner,
                str(clone_dir),
                f"upstream/{spec.upstream.base_branch}",
                log_basename="step6.git-reset-hard",
            )
            git_ops.push(
                runner,
                str(clone_dir),
                "origin",
                spec.upstream.base_branch,
                log_basename="step6.git-push-base",
            )
            progress.step_ok()
            result.steps_executed.append(_record("6.sync_base_branch", t0))

        # --- Step 7: Create branch off upstream/base -------------------------
        t0 = time.monotonic()
        if dry_run:
            progress.dry_run_step(
                7,
                "create_branch",
                (
                    f"git -C {clone_dir} checkout -b {spec.branch} "
                    f"upstream/{spec.upstream.base_branch}"
                ),
            )
            result.steps_executed.append(
                _dry_run_step(
                    "7.create_branch",
                    t0,
                    (
                        f"git -C {clone_dir} checkout -b {spec.branch} "
                        f"upstream/{spec.upstream.base_branch}"
                    ),
                )
            )
        else:
            progress.step_start(7, "create_branch")
            # Pre-check: branch already present from a prior partial run?
            # Design contract: prompt (s)kip / (r)ecreate / (a)bort in TTY mode;
            # fail-closed-and-skip in non-TTY mode.
            already_exists = git_ops.branch_exists(
                runner,
                str(clone_dir),
                spec.branch,
                log_basename="step7.git-branch-exists",
            )
            if already_exists:
                is_tty = bool(os.isatty(0)) if hasattr(os, "isatty") else False
                if is_tty:
                    prompt = (
                        f"Branch '{spec.branch}' already exists in "
                        f"{clone_dir}. (s)kip / (r)ecreate / (a)bort? "
                    )
                    try:
                        choice = input(prompt).strip().lower()
                    except EOFError:
                        choice = ""
                    if choice == "s":
                        progress.step_skipped(
                            f"branch '{spec.branch}' exists; operator skip"
                        )
                        result.steps_executed.append(
                            _record(
                                "7.create_branch",
                                t0,
                                skipped=True,
                                halt_reason=(
                                    f"branch '{spec.branch}' already "
                                    "exists; operator chose skip"
                                ),
                            )
                        )
                        result.status = "SKIPPED"
                        result.error = (
                            f"branch '{spec.branch}' already exists; "
                            "operator chose skip"
                        )
                        result.ended_at = _now_iso()
                        return result
                    elif choice == "r":
                        git_ops.branch_delete(
                            runner,
                            str(clone_dir),
                            spec.branch,
                            log_basename="step7.git-branch-delete",
                        )
                        # Fall through to checkout below.
                    elif choice == "a":
                        progress.step_fail(
                            f"branch '{spec.branch}' exists; operator abort"
                        )
                        result.steps_executed.append(
                            _record(
                                "7.create_branch",
                                t0,
                                halted=True,
                                halt_reason=(
                                    f"branch '{spec.branch}' already "
                                    "exists; operator chose abort"
                                ),
                            )
                        )
                        result.status = "ABORTED"
                        result.error = (
                            f"branch '{spec.branch}' already exists; "
                            "operator chose abort"
                        )
                        result.ended_at = _now_iso()
                        return result
                    else:
                        # Unrecognized response: treat as abort (safe default).
                        progress.step_fail(
                            f"branch '{spec.branch}' exists; "
                            f"unrecognized choice '{choice}'"
                        )
                        result.steps_executed.append(
                            _record(
                                "7.create_branch",
                                t0,
                                halted=True,
                                halt_reason=(
                                    f"branch '{spec.branch}' already "
                                    f"exists; unrecognized choice "
                                    f"'{choice}'"
                                ),
                            )
                        )
                        result.status = "ABORTED"
                        result.error = (
                            f"branch '{spec.branch}' already exists; "
                            f"unrecognized choice '{choice}'"
                        )
                        result.ended_at = _now_iso()
                        return result
                else:
                    # Non-TTY: fail closed and skip.
                    progress.step_skipped(
                        f"branch '{spec.branch}' exists; non-TTY skip"
                    )
                    result.steps_executed.append(
                        _record(
                            "7.create_branch",
                            t0,
                            skipped=True,
                            halt_reason=(
                                f"branch '{spec.branch}' already exists; "
                                "rerun with --force or delete branch "
                                "manually"
                            ),
                        )
                    )
                    result.status = "SKIPPED"
                    result.error = (
                        f"branch '{spec.branch}' already exists; rerun "
                        "with --force or delete branch manually"
                    )
                    result.ended_at = _now_iso()
                    return result

            git_ops.checkout(
                runner,
                str(clone_dir),
                spec.branch,
                create=True,
                base=f"upstream/{spec.upstream.base_branch}",
                log_basename="step7.git-checkout-branch",
            )
            progress.step_ok(spec.branch)
            result.steps_executed.append(_record("7.create_branch", t0))

        # --- Step 8: Apply red patch -----------------------------------------
        t0 = time.monotonic()
        if dry_run:
            progress.dry_run_step(
                8,
                "apply_red_patch",
                (
                    f"git -C {clone_dir} apply --3way "
                    f"{spec.artifacts.red_patch}"
                ),
            )
            result.steps_executed.append(
                _dry_run_step(
                    "8.apply_red_patch",
                    t0,
                    (
                        f"git -C {clone_dir} apply --3way "
                        f"{spec.artifacts.red_patch}"
                    ),
                )
            )
        else:
            progress.step_start(8, "apply_red_patch")
            git_ops.apply_patch(
                runner,
                str(clone_dir),
                str(spec.artifacts.red_patch),
                log_basename="step8.git-apply-red",
            )
            progress.step_ok()
            result.steps_executed.append(_record("8.apply_red_patch", t0))

        # --- Step 9: Stage + commit (red) ------------------------------------
        t0 = time.monotonic()
        if dry_run:
            progress.dry_run_step(
                9,
                "commit_red",
                (
                    f"git -C {clone_dir} add <changed> && "
                    f"git commit -m '{spec.red_commit.message.splitlines()[0]}'"
                ),
            )
            result.steps_executed.append(
                _dry_run_step(
                    "9.commit_red",
                    t0,
                    (
                        f"git -C {clone_dir} add <changed> && "
                        f"git commit -m '{spec.red_commit.message.splitlines()[0]}'"
                    ),
                )
            )
        else:
            progress.step_start(9, "commit_red")
            files = git_ops.diff_name_only(
                runner,
                str(clone_dir),
                log_basename="step9.git-diff-name-only",
            )
            if files:
                git_ops.add(
                    runner, str(clone_dir), files,
                    log_basename="step9.git-add",
                )
            git_ops.commit(
                runner,
                str(clone_dir),
                spec.red_commit.message,
                log_basename="step9.git-commit-red",
            )
            red_sha = git_ops.rev_parse_short(
                runner, str(clone_dir), "HEAD",
                log_basename="step9.git-rev-parse-head",
            )
            result.red_commit_sha = red_sha
            progress.step_ok(red_sha)
            result.steps_executed.append(_record("9.commit_red", t0))

        # --- Step 10: Run red test -------------------------------------------
        t0 = time.monotonic()
        if dry_run:
            progress.dry_run_step(10, "red_test", spec.red_test.command)
            result.steps_executed.append(
                _record(
                    "10.red_test",
                    t0,
                    skipped=True,
                    halt_reason="dry-run",
                )
            )
        elif skip_tests:
            progress.step_start(10, "red_test")
            progress.step_skipped("--skip-tests")
            result.steps_executed.append(
                _record(
                    "10.red_test",
                    t0,
                    skipped=True,
                    halt_reason="--skip-tests",
                )
            )
        else:
            progress.step_start(10, "red_test")
            with progress_ticker(progress):
                red_tv = test_runners.run_test(
                    runner,
                    spec.red_test,
                    cwd=str(clone_dir),
                    log_basename="step10.red-test",
                )
            result.test_results["red"] = red_tv
            if not red_tv.passed:
                # Red test passing unexpectedly (or matcher failure) → halt.
                log_path = str(
                    runner.log_dir / "step10.red-test.stdout.log"
                )
                progress.step_fail(
                    f"red test verification failed "
                    f"(exit={red_tv.exit_code}, "
                    f"expected={spec.red_test.expected_exit})",
                    log_path=log_path,
                )
                result.steps_executed.append(
                    _record(
                        "10.red_test",
                        t0,
                        halted=True,
                        halt_reason=(
                            f"red test verification failed "
                            f"(exit={red_tv.exit_code}, "
                            f"expected={spec.red_test.expected_exit})"
                        ),
                    )
                )
                result.status = "FAILED"
                result.error = "red test verification failed"
                result.ended_at = _now_iso()
                return result
            progress.step_ok(f"exit={red_tv.exit_code}")
            result.steps_executed.append(_record("10.red_test", t0))

        # --- Steps 11+12: Apply each green patch and commit it ---------------
        # Per design v2 step numbering, step 11 is "apply green patches" and
        # step 12 is "commit greens (one per green_commits entry)". We emit
        # the progress markers around the whole apply+commit loop so the
        # operator sees both step numbers in the dotted-leader band; the
        # underlying subprocess sequence is unchanged (apply-then-commit per
        # patch, so each patch is one commit).
        if dry_run:
            for i, gp in enumerate(spec.artifacts.green_patches):
                t0 = time.monotonic()
                msg0 = spec.green_commits[i].message.splitlines()[0]
                progress.dry_run_step(
                    11,
                    f"apply_green_patch[{i}]",
                    f"git apply --3way {gp}",
                )
                result.steps_executed.append(
                    _dry_run_step(
                        f"11.apply_green_patch[{i}]",
                        t0,
                        f"git apply --3way {gp}",
                    )
                )
                t0 = time.monotonic()
                progress.dry_run_step(
                    12,
                    f"commit_green[{i}]",
                    f"git commit -m '{msg0}'",
                )
                result.steps_executed.append(
                    _dry_run_step(
                        f"12.commit_green[{i}]",
                        t0,
                        f"git commit -m '{msg0}'",
                    )
                )
        else:
            t0 = time.monotonic()
            progress.step_start(11, "apply_green_patches")
            for i, (gp, gc) in enumerate(
                zip(spec.artifacts.green_patches, spec.green_commits)
            ):
                git_ops.apply_patch(
                    runner,
                    str(clone_dir),
                    str(gp),
                    log_basename=f"step11.git-apply-green-{i}",
                )
                files = git_ops.diff_name_only(
                    runner,
                    str(clone_dir),
                    log_basename=f"step12.git-diff-{i}",
                )
                if files:
                    git_ops.add(
                        runner, str(clone_dir), files,
                        log_basename=f"step12.git-add-{i}",
                    )
                git_ops.commit(
                    runner,
                    str(clone_dir),
                    gc.message,
                    log_basename=f"step12.git-commit-green-{i}",
                )
                green_sha = git_ops.rev_parse_short(
                    runner, str(clone_dir), "HEAD",
                    log_basename=f"step12.git-rev-parse-{i}",
                )
                result.green_commit_shas.append(green_sha)
            progress.step_ok(f"{len(result.green_commit_shas)} applied")
            result.steps_executed.append(_record("11.apply_green_patches", t0))

            # Step 12 marker: all commits already landed inside the loop
            # above; emit a paired step_start / step_ok so the visible
            # numbering shows [12/17] commit_green with the resulting SHAs.
            t0 = time.monotonic()
            progress.step_start(12, "commit_green")
            progress.step_ok(", ".join(result.green_commit_shas))
            result.steps_executed.append(_record("12.commit_green", t0))

        # --- Step 13: Run green test ----------------------------------------
        t0 = time.monotonic()
        if dry_run:
            progress.dry_run_step(13, "green_test", spec.green_test.command)
            result.steps_executed.append(
                _record(
                    "13.green_test",
                    t0,
                    skipped=True,
                    halt_reason="dry-run",
                )
            )
        elif skip_tests:
            progress.step_start(13, "green_test")
            progress.step_skipped("--skip-tests")
            result.steps_executed.append(
                _record(
                    "13.green_test",
                    t0,
                    skipped=True,
                    halt_reason="--skip-tests",
                )
            )
        else:
            progress.step_start(13, "green_test")
            with progress_ticker(progress):
                green_tv = test_runners.run_test(
                    runner,
                    spec.green_test,
                    cwd=str(clone_dir),
                    log_basename="step13.green-test",
                )
            result.test_results["green"] = green_tv
            if not green_tv.passed:
                log_path = str(
                    runner.log_dir / "step13.green-test.stdout.log"
                )
                progress.step_fail(
                    f"green test verification failed "
                    f"(exit={green_tv.exit_code})",
                    log_path=log_path,
                )
                result.steps_executed.append(
                    _record(
                        "13.green_test",
                        t0,
                        halted=True,
                        halt_reason=(
                            f"green test verification failed "
                            f"(exit={green_tv.exit_code})"
                        ),
                    )
                )
                result.status = "FAILED"
                result.error = "green test verification failed"
                result.ended_at = _now_iso()
                return result
            progress.step_ok(f"exit={green_tv.exit_code}")
            result.steps_executed.append(_record("13.green_test", t0))

        # --- Steps 14+15: Sanity tests + approval gate (loops on `r`) -------
        # Wrap steps 14 (sanity tests) + 15 (approval gate) in a re-run loop
        # so the operator can answer `r` to re-run sanity tests in place.
        # Capped at 3 retries to prevent an infinite loop.
        MAX_RERUNS = 3
        rerun_count = 0
        decision = "y"
        approval_recorded = False
        while True:
            # --- Step 14: Run sanity tests -----------------------------------
            t0 = time.monotonic()
            result.test_results["sanity"] = []
            if dry_run:
                progress.dry_run_step(
                    14,
                    "sanity_tests",
                    f"{len(spec.sanity_tests)} sanity test(s)",
                )
                result.steps_executed.append(
                    _record(
                        "14.sanity_tests",
                        t0,
                        skipped=True,
                        halt_reason="dry-run",
                    )
                )
            elif skip_tests:
                progress.step_start(14, "sanity_tests")
                progress.step_skipped("--skip-tests")
                result.steps_executed.append(
                    _record(
                        "14.sanity_tests",
                        t0,
                        skipped=True,
                        halt_reason="--skip-tests",
                    )
                )
            else:
                progress.step_start(
                    14,
                    "sanity_tests",
                    detail=f"{len(spec.sanity_tests)} test(s)",
                )
                sanity_failed = False
                with progress_ticker(progress):
                    for i, st in enumerate(spec.sanity_tests):
                        suffix = (
                            f".rerun{rerun_count}" if rerun_count else ""
                        )
                        stv = test_runners.run_test(
                            runner,
                            st,
                            cwd=str(clone_dir),
                            log_basename=f"step14.sanity-{i}{suffix}",
                        )
                        result.test_results["sanity"].append(stv)
                        if not stv.passed:
                            log_path = str(
                                runner.log_dir
                                / f"step14.sanity-{i}{suffix}.stdout.log"
                            )
                            progress.step_fail(
                                f"sanity test '{st.name}' failed",
                                log_path=log_path,
                            )
                            result.steps_executed.append(
                                _record(
                                    "14.sanity_tests",
                                    t0,
                                    halted=True,
                                    halt_reason=(
                                        f"sanity test '{st.name}' failed; "
                                        f"branch {spec.branch} retains green "
                                        f"commit. Either git reset --hard "
                                        f"upstream/{spec.upstream.base_branch} "
                                        "to discard, or fix and re-run with "
                                        "--skip-tests after addressing."
                                    ),
                                )
                            )
                            result.status = "FAILED"
                            result.error = f"sanity test '{st.name}' failed"
                            sanity_failed = True
                            break
                if sanity_failed:
                    result.ended_at = _now_iso()
                    return result
                progress.step_ok(
                    f"{len(spec.sanity_tests)} passed"
                )
                step_name = (
                    f"14.sanity_tests.rerun{rerun_count}"
                    if rerun_count
                    else "14.sanity_tests"
                )
                result.steps_executed.append(_record(step_name, t0))

            # --- Step 15: Evidence display + approval gate -------------------
            t0 = time.monotonic()
            if dry_run:
                if not approval_recorded:
                    progress.dry_run_step(
                        15, "approval_gate", "evidence + approval"
                    )
                    result.steps_executed.append(
                        _dry_run_step(
                            "15.approval_gate", t0, "evidence + approval"
                        )
                    )
                    approval_recorded = True
                decision = "y"
                break
            elif auto_approve:
                progress.step_start(15, "approval_gate")
                progress.step_ok("auto-approved")
                decision = "y"
                result.steps_executed.append(
                    _record("15.approval_gate", t0)
                )
                break
            elif approval_callback is not None:
                # Note: the approval_callback drives its own rich-based
                # evidence display + prompt; we do NOT call step_start
                # here because the callback paints its own panel.
                state = {
                    "spec": spec,
                    "workflow_result": result,
                    "evidence_lines": evidence_lines,
                    "clone_dir": clone_dir,
                }
                decision = approval_callback(spec, state)
                step_name = (
                    f"15.approval_gate.rerun{rerun_count}"
                    if rerun_count
                    else "15.approval_gate"
                )
                result.steps_executed.append(
                    _record(
                        step_name,
                        t0,
                        halt_reason=f"operator: {decision}",
                    )
                )
                if decision == "r":
                    rerun_count += 1
                    if rerun_count > MAX_RERUNS:
                        result.status = "ABORTED"
                        result.error = (
                            f"approval-gate retry limit ({MAX_RERUNS}) "
                            "reached"
                        )
                        result.ended_at = _now_iso()
                        return result
                    # Re-run step 14 + re-prompt
                    continue
                break
            else:
                # No callback + no auto-approve → default safe = abort.
                progress.step_start(15, "approval_gate")
                progress.step_skipped(
                    "no callback + no --auto-approve → default n"
                )
                decision = "n"
                result.steps_executed.append(
                    _record(
                        "15.approval_gate",
                        t0,
                        halt_reason=(
                            "no callback + no --auto-approve → default n"
                        ),
                    )
                )
                break

        if decision == "n":
            result.status = "ABORTED"
            result.error = "operator aborted at approval gate"
            result.ended_at = _now_iso()
            return result
        if decision == "s":
            result.status = "SKIPPED"
            result.error = "operator skipped at approval gate"
            result.ended_at = _now_iso()
            return result
        if decision != "y":
            # Treat any unrecognized terminal decision as abort.
            result.status = "ABORTED"
            result.error = f"unrecognized approval decision: {decision}"
            result.ended_at = _now_iso()
            return result

        # --- Step 16: Push branch -------------------------------------------
        t0 = time.monotonic()
        if dry_run:
            progress.dry_run_step(
                16,
                "push_branch",
                f"git -C {clone_dir} push -u origin {spec.branch}",
            )
            result.steps_executed.append(
                _dry_run_step(
                    "16.push_branch",
                    t0,
                    f"git -C {clone_dir} push -u origin {spec.branch}",
                )
            )
        else:
            progress.step_start(16, "push_branch")
            git_ops.push(
                runner,
                str(clone_dir),
                "origin",
                spec.branch,
                set_upstream=True,
                log_basename="step16.git-push-branch",
            )
            progress.step_ok(spec.branch)
            result.steps_executed.append(_record("16.push_branch", t0))

        # --- Step 17: Open PR -----------------------------------------------
        t0 = time.monotonic()
        if dry_run:
            progress.dry_run_step(
                17,
                "open_pr",
                (
                    f"gh pr create --repo {spec.upstream.owner}/"
                    f"{spec.upstream.repo} --base {spec.upstream.base_branch} "
                    f"--head {spec.fork.owner}:{spec.branch} "
                    f"--title '{spec.pr.title}'"
                ),
            )
            result.steps_executed.append(
                _dry_run_step(
                    "17.open_pr",
                    t0,
                    (
                        f"gh pr create --repo {spec.upstream.owner}/"
                        f"{spec.upstream.repo} --base {spec.upstream.base_branch} "
                        f"--head {spec.fork.owner}:{spec.branch} "
                        f"--title '{spec.pr.title}' --body-file "
                        f"{spec.artifacts.pr_body}"
                    ),
                )
            )
        else:
            progress.step_start(17, "open_pr")
            pr_info = gh_ops.pr_create(
                runner,
                spec.upstream.owner,
                spec.upstream.repo,
                cwd=str(clone_dir),
                base=spec.upstream.base_branch,
                head=f"{spec.fork.owner}:{spec.branch}",
                title=spec.pr.title,
                body_file=str(spec.artifacts.pr_body),
                draft=spec.pr.draft,
                labels=spec.pr.labels,
                host=gh_host,
                log_basename="step17.gh-pr-create",
            )
            result.pr = {
                "url": pr_info["url"],
                "number": pr_info["number"],
                "state": "open",
                "created_at": _now_iso(),
            }
            progress.step_ok(pr_info["url"])
            result.steps_executed.append(_record("17.open_pr", t0))

        result.status = "SHIPPED" if not dry_run else "SKIPPED"
        result.ended_at = _now_iso()
        return result

    except Exception as exc:
        result.status = "FAILED"
        result.error = f"{type(exc).__name__}: {exc}"
        result.ended_at = _now_iso()
        return result
