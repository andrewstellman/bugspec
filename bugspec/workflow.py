"""Per-step workflow orchestration — v0.2.0 two-pass model.

v0.3.1 update: pass 1 is now 15 steps (was 14) and pass 2 is now 18 total
(was 17). The new step 10 — `pre_test_check` — runs after `commit_red` and
before `red_test`. It executes `spec.pre_test_command` (a style/format
check the upstream CI enforces, e.g. `mvn -pl gson spotless:check`) and
halts pass 1 with a copy-pasteable `pre_test_suggested_fix` message if
the check fails. When the spec doesn't set `pre_test_command`, step 10
prints SKIPPED and pass 1 continues.

  Pass 1 (steps 1-15):
    1. Validate spec
    2. Auth check
    3. Dirty-tree check
    4. Fork or locate
    5. Fetch upstream + verify SHA
    6. Sync base branch
    7. Create branch
    8. Apply red patch
    9. Commit red
    10. Pre-test check         ← NEW in v0.3.1
    11. Run red test
    12. Apply green patches
    13. Commit greens
    14. Run green test
    15. Run sanity tests

  Pass 2 (steps 16-18):
    16. Push branch
    17. Open PR
    18. Record outcome

State dispatch lives in `detect_state` + `process_spec`. The five states:

  FRESH           — no outcome.yaml + no matching branch  → run pass 1
  PASS1_COMPLETE  — outcome.pass1.status == PASS1_COMPLETE → run pass 2
  PASS1_HALTED    — outcome.pass1.status == PASS1_FAILED  → refuse
  BRANCH_MISMATCH — branch HEAD != outcome.head_sha        → refuse
  ABORTED         — outcome.pass1.status == ABORTED        → treat as FRESH

With `--force`, every non-FRESH state is treated as FRESH (delete branch +
wipe logs + re-run pass 1).

Subprocess work goes through `git_ops` / `gh_ops` / `test_runners`. This
module never invokes `subprocess` directly — that's the v0.1.0 substrate
discipline, preserved.
"""

from __future__ import annotations

import os
import pathlib
import shutil
import time
from dataclasses import dataclass, field
from typing import Any, Literal

from . import gh_ops, git_ops, outcome as outcome_mod, test_runners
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
    """Result of running pass 1 (or pass 2) on a spec.

    `status` mirrors v0.1.0 conventions:
      SHIPPED — pass 1 reached the end successfully (or pass 2 opened PR)
      FAILED  — verification halted partway
      SKIPPED — soft skip (e.g. dry-run, SHA mismatch in non-TTY)
      ABORTED — operator-requested or `--force`-triggered abort

    The state machine in `process_spec` maps SHIPPED-from-pass-1 onto the
    outcome.yaml `pass1.status: PASS1_COMPLETE` value.
    """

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


def _resolve_clone_dir(
    spec: BugSpec, default_root: pathlib.Path
) -> pathlib.Path:
    if spec.fork.clone_dir:
        return pathlib.Path(
            os.path.expanduser(spec.fork.clone_dir)
        ).resolve()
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


def _spec_log_dir(spec: BugSpec, spec_path: pathlib.Path) -> pathlib.Path:
    """Default log directory for `spec`: `<spec_dir>/logs/<bug_id>/`."""
    return pathlib.Path(spec_path).parent / "logs" / spec.bug_id


# --- State detection ---------------------------------------------------------


StateLiteral = Literal[
    "FRESH",
    "PASS1_COMPLETE",
    "PASS1_HALTED",
    "BRANCH_MISMATCH",
    "ABORTED",
]


def detect_state(
    spec: BugSpec,
    *,
    spec_path: pathlib.Path,
    runner: SubprocessRunner | None = None,
    clone_dir: pathlib.Path | None = None,
) -> tuple[StateLiteral, dict[str, Any] | None]:
    """Inspect outcome.yaml + the local branch and return the dispatch state.

    Returns `(state, outcome_data)` where `outcome_data` is the parsed
    outcome.yaml (or None if absent / unreadable / v0.1.0 schema).

    State priority:
      1. ABORTED outcome → ABORTED (re-runs treat as FRESH)
      2. No outcome → FRESH
      3. PASS1_FAILED outcome → PASS1_HALTED
      4. PASS1_COMPLETE outcome → check branch HEAD vs head_sha:
           match → PASS1_COMPLETE; mismatch (or branch missing) → BRANCH_MISMATCH
    """
    data = outcome_mod.read_outcome(spec_path, spec.bug_id)

    if data is None:
        return ("FRESH", None)

    if outcome_mod.is_v01_schema(data):
        # Legacy outcome — caller logs warning + treats as FRESH.
        return ("FRESH", None)

    pass1 = data.get("pass1") or {}
    status = pass1.get("status")

    if status == "ABORTED":
        return ("ABORTED", data)
    if status == "PASS1_FAILED":
        return ("PASS1_HALTED", data)
    if status != "PASS1_COMPLETE":
        # Unknown / missing — degrade to FRESH so the operator isn't
        # blocked by a malformed outcome.
        return ("FRESH", None)

    # PASS1_COMPLETE — verify the branch still exists and HEAD matches.
    if runner is None or clone_dir is None:
        # Caller didn't supply git context — trust the outcome and return
        # PASS1_COMPLETE; pass 2 will verify before pushing.
        return ("PASS1_COMPLETE", data)

    try:
        exists = git_ops.branch_exists(
            runner,
            str(clone_dir),
            spec.branch,
            log_basename="state.branch-exists",
        )
    except Exception:
        return ("BRANCH_MISMATCH", data)
    if not exists:
        return ("BRANCH_MISMATCH", data)

    recorded_head = pass1.get("head_sha")
    if not recorded_head:
        return ("PASS1_COMPLETE", data)
    try:
        actual_head = git_ops.rev_parse_short(
            runner,
            str(clone_dir),
            f"refs/heads/{spec.branch}",
            log_basename="state.rev-parse-head",
        )
    except Exception:
        return ("BRANCH_MISMATCH", data)
    if not (
        actual_head.startswith(recorded_head)
        or recorded_head.startswith(actual_head)
    ):
        return ("BRANCH_MISMATCH", data)
    return ("PASS1_COMPLETE", data)


# --- Pass 1 ------------------------------------------------------------------


def _run_pass1(
    spec: BugSpec,
    *,
    runner: SubprocessRunner,
    dry_run: bool = False,
    no_fork: bool = False,
    gh_host: str = "github.com",
    progress: Progress | None = None,
    spec_path: pathlib.Path | None = None,
) -> WorkflowResult:
    """Run pass 1 (steps 1-15) of the v0.3.1 workflow on `spec`."""
    if progress is None:
        progress = Progress(total_steps=15)
    # v0.3.1: ensure caller-supplied Progress instances reflect the new
    # 15-step pass-1 total (callers from v0.3.0 will pass total_steps=14).
    progress.total_steps = 15
    target = (
        f"{spec.upstream.owner}/{spec.upstream.repo}:"
        f"{spec.upstream.base_branch}  "
        f"(fork: {spec.fork.owner}:{spec.branch})"
    )
    progress.spec_header(
        spec.bug_id, spec.title, target, dry_run=dry_run
    )
    result = WorkflowResult(
        bug_id=spec.bug_id,
        status="FAILED",
        started_at=_now_iso(),
    )
    clone_dir = _resolve_clone_dir(spec, runner.log_dir)

    try:
        # --- Step 1: Validate spec ------------------------------------------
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

        # --- Step 2: Auth check ---------------------------------------------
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

        # --- Step 3: Dirty-tree check ---------------------------------------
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

        # --- Step 4: Fork or locate -----------------------------------------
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

        # --- Step 5: Fetch upstream + verify SHA ----------------------------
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
            if (
                expected
                and not sha.startswith(expected)
                and not expected.startswith(sha)
            ):
                # v0.2.0 simplification: SHA mismatch always SKIPs (we no
                # longer prompt mid-run since pass 1 is now the inspect
                # phase). Operator can re-run with `--force` if they want.
                progress.step_skipped(
                    f"upstream HEAD {sha} != expected {expected}"
                )
                result.steps_executed.append(
                    _record(
                        "5.fetch_and_verify_sha",
                        t0,
                        halted=True,
                        halt_reason=(
                            f"upstream HEAD {sha} != expected {expected}"
                        ),
                    )
                )
                result.status = "SKIPPED"
                result.error = (
                    f"upstream HEAD {sha} != expected {expected}"
                )
                result.ended_at = _now_iso()
                return result
            progress.step_ok(f"HEAD={sha}")
            result.steps_executed.append(
                _record("5.fetch_and_verify_sha", t0)
            )

        # --- Step 6: Sync fork's base branch --------------------------------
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

        # --- Step 7: Create branch ------------------------------------------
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
            already_exists = git_ops.branch_exists(
                runner,
                str(clone_dir),
                spec.branch,
                log_basename="step7.git-branch-exists",
            )
            if already_exists:
                # v0.2.0: the state machine handled the "branch exists" case
                # before we got here. If we still see it here, refuse and
                # tell the operator to use --force.
                progress.step_skipped(
                    f"branch '{spec.branch}' already exists; "
                    "re-run with --force"
                )
                result.steps_executed.append(
                    _record(
                        "7.create_branch",
                        t0,
                        skipped=True,
                        halt_reason=(
                            f"branch '{spec.branch}' already exists; "
                            "re-run with --force"
                        ),
                    )
                )
                result.status = "SKIPPED"
                result.error = (
                    f"branch '{spec.branch}' already exists; "
                    "re-run with --force"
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

        # --- Step 8: Apply red patch ----------------------------------------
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

        # --- Step 9: Commit red ---------------------------------------------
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
                        f"git commit -m "
                        f"'{spec.red_commit.message.splitlines()[0]}'"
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

        # --- Step 10: Pre-test check (v0.3.1) ------------------------------
        # Runs the spec's `pre_test_command` (e.g. `mvn -pl gson
        # spotless:check`) before the red test. Catches style/format
        # violations that the target repo's upstream CI would otherwise
        # surface only after the PR is open. When `pre_test_command` is
        # absent, this step is a no-op skip.
        t0 = time.monotonic()
        pre_test_cmd = spec.effective_pre_test_command()
        if dry_run:
            descriptor = (
                pre_test_cmd
                if pre_test_cmd
                else "no pre_test_command configured (SKIPPED)"
            )
            progress.dry_run_step(10, "pre_test_check", descriptor)
            result.steps_executed.append(
                _dry_run_step("10.pre_test_check", t0, descriptor)
            )
        elif pre_test_cmd is None:
            progress.step_start(10, "pre_test_check")
            progress.step_skipped("no pre_test_command configured")
            result.steps_executed.append(
                _record(
                    "10.pre_test_check",
                    t0,
                    skipped=True,
                    halt_reason="no pre_test_command configured",
                )
            )
        else:
            progress.step_start(10, "pre_test_check")
            with progress_ticker(progress):
                try:
                    pre_result = runner.run(
                        ["/bin/sh", "-c", pre_test_cmd],
                        cwd=str(clone_dir),
                        log_basename="step10.pre-test-check",
                        timeout_seconds=spec.red_test.timeout_seconds,
                    )
                except Exception as pre_exc:  # subprocess error / timeout
                    pre_result = None
                    pre_exc_msg = f"{type(pre_exc).__name__}: {pre_exc}"
            if pre_result is not None and pre_result.exit_code == 0:
                progress.step_ok(f"exit={pre_result.exit_code}")
                result.steps_executed.append(
                    _record("10.pre_test_check", t0)
                )
            else:
                log_path = str(
                    runner.log_dir / "step10.pre-test-check.stdout.log"
                )
                suggested_fix = (
                    spec.effective_pre_test_suggested_fix()
                    or "(no suggested_fix configured)"
                )
                if pre_result is None:
                    exit_code: int | str = "?"
                    fail_summary = (
                        f"pre_test_check failed ({pre_exc_msg})"
                    )
                else:
                    exit_code = pre_result.exit_code
                    fail_summary = (
                        f"pre_test_check failed (exit={exit_code})"
                    )
                progress.pre_test_check_failed(
                    command=pre_test_cmd,
                    exit_code=exit_code,
                    log_path=log_path,
                    suggested_fix=suggested_fix,
                    spec_path=spec_path,
                )
                result.steps_executed.append(
                    _record(
                        "10.pre_test_check",
                        t0,
                        halted=True,
                        halt_reason=fail_summary,
                    )
                )
                result.status = "FAILED"
                result.error = fail_summary
                result.ended_at = _now_iso()
                return result

        # --- Step 11: Run red test ------------------------------------------
        t0 = time.monotonic()
        if dry_run:
            progress.dry_run_step(11, "red_test", spec.red_test.command)
            result.steps_executed.append(
                _record(
                    "11.red_test",
                    t0,
                    skipped=True,
                    halt_reason="dry-run",
                )
            )
        else:
            progress.step_start(11, "red_test")
            with progress_ticker(progress):
                red_tv = test_runners.run_test(
                    runner,
                    spec.red_test,
                    cwd=str(clone_dir),
                    log_basename="step11.red-test",
                )
            result.test_results["red"] = red_tv
            if not red_tv.passed:
                log_path = str(
                    runner.log_dir / "step11.red-test.stdout.log"
                )
                progress.step_fail(
                    f"red test verification failed "
                    f"(exit={red_tv.exit_code}, "
                    f"expected={spec.red_test.expected_exit})",
                    log_path=log_path,
                )
                result.steps_executed.append(
                    _record(
                        "11.red_test",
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
            result.steps_executed.append(_record("11.red_test", t0))

        # --- Step 12: Apply green patches -----------------------------------
        # --- Step 13: Commit greens -----------------------------------------
        if dry_run:
            for i, gp in enumerate(spec.artifacts.green_patches):
                t0 = time.monotonic()
                msg0 = spec.green_commits[i].message.splitlines()[0]
                progress.dry_run_step(
                    12,
                    f"apply_green_patch[{i}]",
                    f"git apply --3way {gp}",
                )
                result.steps_executed.append(
                    _dry_run_step(
                        f"12.apply_green_patch[{i}]",
                        t0,
                        f"git apply --3way {gp}",
                    )
                )
                t0 = time.monotonic()
                progress.dry_run_step(
                    13,
                    f"commit_green[{i}]",
                    f"git commit -m '{msg0}'",
                )
                result.steps_executed.append(
                    _dry_run_step(
                        f"13.commit_green[{i}]",
                        t0,
                        f"git commit -m '{msg0}'",
                    )
                )
        else:
            t0 = time.monotonic()
            progress.step_start(12, "apply_green_patches")
            for i, (gp, gc) in enumerate(
                zip(spec.artifacts.green_patches, spec.green_commits)
            ):
                git_ops.apply_patch(
                    runner,
                    str(clone_dir),
                    str(gp),
                    log_basename=f"step12.git-apply-green-{i}",
                )
                files = git_ops.diff_name_only(
                    runner,
                    str(clone_dir),
                    log_basename=f"step13.git-diff-{i}",
                )
                if files:
                    git_ops.add(
                        runner, str(clone_dir), files,
                        log_basename=f"step13.git-add-{i}",
                    )
                git_ops.commit(
                    runner,
                    str(clone_dir),
                    gc.message,
                    log_basename=f"step13.git-commit-green-{i}",
                )
                green_sha = git_ops.rev_parse_short(
                    runner, str(clone_dir), "HEAD",
                    log_basename=f"step13.git-rev-parse-{i}",
                )
                result.green_commit_shas.append(green_sha)
            progress.step_ok(
                f"{len(result.green_commit_shas)} applied"
            )
            result.steps_executed.append(
                _record("12.apply_green_patches", t0)
            )

            t0 = time.monotonic()
            progress.step_start(13, "commit_green")
            progress.step_ok(", ".join(result.green_commit_shas))
            result.steps_executed.append(_record("13.commit_green", t0))

        # --- Step 14: Run green test ----------------------------------------
        t0 = time.monotonic()
        if dry_run:
            progress.dry_run_step(14, "green_test", spec.green_test.command)
            result.steps_executed.append(
                _record(
                    "14.green_test",
                    t0,
                    skipped=True,
                    halt_reason="dry-run",
                )
            )
        else:
            progress.step_start(14, "green_test")
            with progress_ticker(progress):
                green_tv = test_runners.run_test(
                    runner,
                    spec.green_test,
                    cwd=str(clone_dir),
                    log_basename="step14.green-test",
                )
            result.test_results["green"] = green_tv
            if not green_tv.passed:
                log_path = str(
                    runner.log_dir / "step14.green-test.stdout.log"
                )
                progress.step_fail(
                    f"green test verification failed "
                    f"(exit={green_tv.exit_code})",
                    log_path=log_path,
                )
                result.steps_executed.append(
                    _record(
                        "14.green_test",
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
            result.steps_executed.append(_record("14.green_test", t0))

        # --- Step 15: Run sanity tests --------------------------------------
        t0 = time.monotonic()
        result.test_results["sanity"] = []
        if dry_run:
            progress.dry_run_step(
                15,
                "sanity_tests",
                f"{len(spec.sanity_tests)} sanity test(s)",
            )
            result.steps_executed.append(
                _record(
                    "15.sanity_tests",
                    t0,
                    skipped=True,
                    halt_reason="dry-run",
                )
            )
        else:
            progress.step_start(
                15,
                "sanity_tests",
                detail=f"{len(spec.sanity_tests)} test(s)",
            )
            sanity_failed = False
            with progress_ticker(progress):
                for i, st in enumerate(spec.sanity_tests):
                    stv = test_runners.run_test(
                        runner,
                        st,
                        cwd=str(clone_dir),
                        log_basename=f"step15.sanity-{i}",
                    )
                    result.test_results["sanity"].append(stv)
                    if not stv.passed:
                        log_path = str(
                            runner.log_dir
                            / f"step15.sanity-{i}.stdout.log"
                        )
                        progress.step_fail(
                            f"sanity test '{st.name}' failed",
                            log_path=log_path,
                        )
                        result.steps_executed.append(
                            _record(
                                "15.sanity_tests",
                                t0,
                                halted=True,
                                halt_reason=(
                                    f"sanity test '{st.name}' failed"
                                ),
                            )
                        )
                        result.status = "FAILED"
                        result.error = (
                            f"sanity test '{st.name}' failed"
                        )
                        sanity_failed = True
                        break
            if sanity_failed:
                result.ended_at = _now_iso()
                return result
            progress.step_ok(
                f"{len(spec.sanity_tests)} passed"
            )
            result.steps_executed.append(_record("15.sanity_tests", t0))

        # End of pass 1 — mark SHIPPED if real run, SKIPPED if dry-run.
        result.status = "SHIPPED" if not dry_run else "SKIPPED"
        result.ended_at = _now_iso()
        return result

    except Exception as exc:
        result.status = "FAILED"
        result.error = f"{type(exc).__name__}: {exc}"
        result.ended_at = _now_iso()
        return result


# --- Pass 2 ------------------------------------------------------------------


def _run_pass2(
    spec: BugSpec,
    outcome_data: dict[str, Any],
    *,
    runner: SubprocessRunner,
    dry_run: bool = False,
    gh_host: str = "github.com",
    progress: Progress | None = None,
) -> WorkflowResult:
    """Run pass 2 (steps 16-18): push branch + open PR + record outcome.

    Re-verifies `pass1.head_sha` against the live branch HEAD before
    pushing, to detect mid-pass branch mutation by the operator.

    v0.3.1: step numbers shifted by one (15→16, 16→17, 17→18) to make
    room for the new pre_test_check step in pass 1.
    """
    if progress is None:
        progress = Progress(total_steps=18)
    # Pass 2 uses total_steps=18 so step numbers 16-18 read correctly.
    progress.total_steps = 18

    target = (
        f"{spec.upstream.owner}/{spec.upstream.repo}:"
        f"{spec.upstream.base_branch}  "
        f"(fork: {spec.fork.owner}:{spec.branch})"
    )
    progress.spec_header(
        spec.bug_id, spec.title, target, dry_run=dry_run
    )
    pass1 = outcome_data.get("pass1") or {}
    verdicts = _verdicts_from_pass1(pass1)
    progress.pass2_start_banner(verdicts)

    result = WorkflowResult(
        bug_id=spec.bug_id,
        status="FAILED",
        started_at=_now_iso(),
        red_commit_sha=pass1.get("red_commit_sha"),
        green_commit_shas=list(pass1.get("green_commit_shas") or []),
    )

    clone_dir = _resolve_clone_dir(spec, runner.log_dir)
    recorded_head = pass1.get("head_sha")

    # Defensive: re-verify HEAD before pushing.
    if not dry_run and recorded_head:
        try:
            actual_head = git_ops.rev_parse_short(
                runner,
                str(clone_dir),
                f"refs/heads/{spec.branch}",
                log_basename="step16.verify-head",
            )
        except Exception as exc:
            result.status = "FAILED"
            result.error = f"pass-2 head verify failed: {exc}"
            result.ended_at = _now_iso()
            return result
        if not (
            actual_head.startswith(recorded_head)
            or recorded_head.startswith(actual_head)
        ):
            result.status = "FAILED"
            result.error = (
                f"branch HEAD {actual_head} no longer matches "
                f"recorded pass-1 head_sha {recorded_head}; "
                "refusing to push"
            )
            result.ended_at = _now_iso()
            return result

    try:
        # --- Step 16: Push branch ------------------------------------------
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

        # --- Step 17: Open PR ----------------------------------------------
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
                        f"{spec.upstream.repo} --base "
                        f"{spec.upstream.base_branch} "
                        f"--head {spec.fork.owner}:{spec.branch} "
                        f"--title '{spec.pr.title}'"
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

        # --- Step 18: Record outcome ---------------------------------------
        # The actual write happens in the CLI after this returns; the step
        # marker prints here so the operator sees the 18/18.
        t0 = time.monotonic()
        if dry_run:
            progress.dry_run_step(
                18, "record_outcome", "update outcome.yaml.pass2"
            )
            result.steps_executed.append(
                _dry_run_step(
                    "18.record_outcome",
                    t0,
                    "update outcome.yaml.pass2",
                )
            )
        else:
            progress.step_start(18, "record_outcome")
            progress.step_ok()
            result.steps_executed.append(_record("18.record_outcome", t0))

        result.status = "SHIPPED" if not dry_run else "SKIPPED"
        result.ended_at = _now_iso()
        return result

    except Exception as exc:
        result.status = "FAILED"
        result.error = f"{type(exc).__name__}: {exc}"
        result.ended_at = _now_iso()
        return result


# --- Force reset + abort -----------------------------------------------------


def _force_reset(
    spec: BugSpec,
    *,
    runner: SubprocessRunner,
    log_dir: pathlib.Path,
    clone_dir: pathlib.Path,
) -> None:
    """Delete the local branch (if present) and wipe the logs dir.

    Called when the operator passes `--force` to escape from a halted /
    mismatched / completed state. Best-effort: missing branch / missing
    log dir are not errors.
    """
    if clone_dir.exists():
        try:
            if git_ops.branch_exists(
                runner,
                str(clone_dir),
                spec.branch,
                log_basename="force.branch-exists",
            ):
                # Try checking out base branch first so we don't fail
                # deleting the currently-checked-out branch.
                try:
                    git_ops.checkout(
                        runner,
                        str(clone_dir),
                        spec.upstream.base_branch,
                        log_basename="force.checkout-base",
                    )
                except Exception:
                    pass
                git_ops.branch_delete(
                    runner,
                    str(clone_dir),
                    spec.branch,
                    log_basename="force.branch-delete",
                )
        except Exception:
            pass
    if log_dir.exists():
        try:
            shutil.rmtree(log_dir)
        except OSError:
            pass


def abort_spec(
    spec: BugSpec,
    *,
    spec_path: pathlib.Path,
    runner: SubprocessRunner,
    log_dir: pathlib.Path,
    progress: Progress | None = None,
) -> WorkflowResult:
    """Delete the local branch, mark outcome ABORTED, preserve logs.

    Per the instruction's "Target UX — abort" section, logs are preserved
    for post-mortem inspection. Returns a WorkflowResult so the CLI can
    integrate with the existing exit-code wiring.
    """
    if progress is None:
        progress = Progress(total_steps=15)
    target = (
        f"{spec.upstream.owner}/{spec.upstream.repo}:"
        f"{spec.upstream.base_branch}  "
        f"(fork: {spec.fork.owner}:{spec.branch})"
    )
    progress.spec_header(spec.bug_id, spec.title, target)

    result = WorkflowResult(
        bug_id=spec.bug_id,
        status="ABORTED",
        started_at=_now_iso(),
    )
    clone_dir = _resolve_clone_dir(spec, runner.log_dir)
    branch_deleted = False
    if clone_dir.exists():
        try:
            if git_ops.branch_exists(
                runner,
                str(clone_dir),
                spec.branch,
                log_basename="abort.branch-exists",
            ):
                try:
                    git_ops.checkout(
                        runner,
                        str(clone_dir),
                        spec.upstream.base_branch,
                        log_basename="abort.checkout-base",
                    )
                except Exception:
                    pass
                git_ops.branch_delete(
                    runner,
                    str(clone_dir),
                    spec.branch,
                    log_basename="abort.branch-delete",
                )
                branch_deleted = True
        except Exception as exc:
            result.error = f"branch delete failed: {exc}"

    # Mark outcome ABORTED (creating a stub if pass 1 never ran).
    try:
        outcome_mod.mark_aborted(
            spec_path, bug_id=spec.bug_id, ended_at=_now_iso()
        )
    except Exception as exc:
        result.error = f"mark-aborted failed: {exc}"

    progress.abort_banner(
        spec.branch if branch_deleted else None,
        log_dir,
        spec_path,
    )
    result.ended_at = _now_iso()
    return result


# --- v0.2.0 verdicts helper --------------------------------------------------


def _verdicts_from_pass1(pass1: dict[str, Any]) -> dict[str, str]:
    """Distill `pass1` test verdicts into {"red": "ok"|"fail", ...}."""
    verdicts: dict[str, str] = {}
    red = pass1.get("red_test") or {}
    if red:
        verdicts["red"] = (
            "ok" if red.get("verdict") == "VERIFIED_RED" else "fail"
        )
    green = pass1.get("green_test") or {}
    if green:
        verdicts["green"] = (
            "ok" if green.get("verdict") == "VERIFIED_GREEN" else "fail"
        )
    sanity = pass1.get("sanity_tests") or []
    if sanity:
        all_pass = all(s.get("verdict") == "PASS" for s in sanity)
        verdicts["sanity"] = "ok" if all_pass else "fail"
    return verdicts


def verdicts_from_workflow(
    result: WorkflowResult,
    spec: BugSpec | None = None,
) -> dict[str, str]:
    """Distill workflow test_results into {"red": "ok"|"fail"|"ok-exit-only", ...}.

    Used by the CLI to render the pass-1 banner from in-memory state
    (before outcome.yaml has been written).

    When `spec` is supplied, steps that passed but had NO regex/literal
    matcher configured on the resolved step are reported as
    `"ok-exit-only"` so the banner can flag the gap (instruction 198
    Fix 2b). When `spec` is None, the older OK/FAIL distinction is
    preserved.
    """

    def _matcher_configured(step) -> bool:
        return (
            getattr(step, "expected_stdout_match", None) is not None
            or getattr(step, "expected_stdout_match_regex", None) is not None
        )

    verdicts: dict[str, str] = {}
    tests = result.test_results or {}
    if "red" in tests:
        if not tests["red"].passed:
            verdicts["red"] = "fail"
        elif spec is not None and not _matcher_configured(spec.red_test):
            verdicts["red"] = "ok-exit-only"
        else:
            verdicts["red"] = "ok"
    if "green" in tests:
        if not tests["green"].passed:
            verdicts["green"] = "fail"
        elif spec is not None and not _matcher_configured(spec.green_test):
            verdicts["green"] = "ok-exit-only"
        else:
            verdicts["green"] = "ok"
    sanity = tests.get("sanity") or []
    if sanity:
        verdicts["sanity"] = (
            "ok" if all(s.passed for s in sanity) else "fail"
        )
    return verdicts


# --- State-dispatch entry point ----------------------------------------------


def process_spec(
    spec: BugSpec,
    *,
    runner: SubprocessRunner,
    spec_path: pathlib.Path,
    dry_run: bool = False,
    force: bool = False,
    no_fork: bool = False,
    gh_host: str = "github.com",
    progress: Progress | None = None,
) -> tuple[StateLiteral, WorkflowResult, dict[str, Any] | None]:
    """Dispatch on state and run pass 1 or pass 2 accordingly.

    Returns `(state, workflow_result, outcome_data_after)`. The CLI uses
    `state` to choose between writing pass-1 outcome (state was FRESH or
    ABORTED), updating pass-2 outcome (state was PASS1_COMPLETE), or
    printing a refusal (state was PASS1_HALTED / BRANCH_MISMATCH).
    """
    clone_dir = _resolve_clone_dir(spec, runner.log_dir)

    # If --force, wipe and treat as FRESH regardless of current state.
    if force:
        log_dir = _spec_log_dir(spec, spec_path)
        _force_reset(
            spec,
            runner=runner,
            log_dir=log_dir,
            clone_dir=clone_dir,
        )
        result = _run_pass1(
            spec,
            runner=runner,
            dry_run=dry_run,
            no_fork=no_fork,
            gh_host=gh_host,
            progress=progress,
            spec_path=spec_path,
        )
        return ("FRESH", result, None)

    state, outcome_data = detect_state(
        spec,
        spec_path=spec_path,
        runner=runner,
        clone_dir=clone_dir,
    )

    if state in ("FRESH", "ABORTED"):
        result = _run_pass1(
            spec,
            runner=runner,
            dry_run=dry_run,
            no_fork=no_fork,
            gh_host=gh_host,
            progress=progress,
            spec_path=spec_path,
        )
        return (state, result, outcome_data)

    if state == "PASS1_COMPLETE":
        assert outcome_data is not None
        result = _run_pass2(
            spec,
            outcome_data,
            runner=runner,
            dry_run=dry_run,
            gh_host=gh_host,
            progress=progress,
        )
        return (state, result, outcome_data)

    # PASS1_HALTED or BRANCH_MISMATCH — return a SKIPPED result; the CLI
    # prints the refusal block.
    result = WorkflowResult(
        bug_id=spec.bug_id,
        status="SKIPPED",
        started_at=_now_iso(),
        ended_at=_now_iso(),
        error=f"refused: state={state}",
    )
    return (state, result, outcome_data)
