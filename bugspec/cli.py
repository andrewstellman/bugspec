"""click-based CLI for bugspec.

v0.3.1 surface:

  process <spec>      [--dry-run] [--force]
  process-dir <dir>   [--dry-run] [--force] [--only IDS] [--skip IDS]
  abort <spec>
  validate <spec>
  show <spec>
  check <spec>        [--watch] [--interval N] [--timeout N]   ← v0.3.1
  --version

Six subcommands total. `bugspec check` is the post-pass-2 verb: it
queries `gh pr checks` for the open PR, optionally watches via Rich
`Live` until all checks terminate, and on failure generates a
self-contained markdown fix-prompt package (`ci_fix_prompt_<ts>.md`
under the spec's logs dir) the operator can hand to any AI coding
assistant.
"""

from __future__ import annotations

import pathlib
import sys
import time

import click
import yaml
from pydantic import ValidationError
from rich.console import Console

from . import __version__
from .evidence import render_annotated_tree
from .outcome import write_pass1_outcome, write_pass2_outcome
from .progress import Progress
from .spec import BugSpec
from .subprocess_runner import SubprocessRunner
from .workflow import (
    abort_spec,
    process_spec,
    verdicts_from_workflow,
    _spec_log_dir,
)


def _iso_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


# --- Helpers -----------------------------------------------------------------


def _load_spec(spec_path: pathlib.Path) -> BugSpec:
    try:
        return BugSpec.from_yaml(spec_path)
    except (ValidationError, ValueError, FileNotFoundError) as exc:
        click.echo(f"Spec load failed: {exc}", err=True)
        sys.exit(1)


def _log_dir_for(spec: BugSpec, spec_path: pathlib.Path) -> pathlib.Path:
    return _spec_log_dir(spec, spec_path)


# --- Group + version ---------------------------------------------------------


@click.group()
@click.version_option(version=__version__, prog_name="bugspec")
def cli() -> None:
    """Automate the file-an-upstream-PR workflow from a YAML bug spec."""


# --- process -----------------------------------------------------------------


@cli.command()
@click.argument(
    "spec_path", type=click.Path(exists=True, path_type=pathlib.Path)
)
@click.option(
    "--dry-run", is_flag=True, help="Print every command without executing."
)
@click.option(
    "--force",
    is_flag=True,
    help="Wipe any halted/mismatched state and re-run pass 1 from scratch.",
)
def process(
    spec_path: pathlib.Path,
    dry_run: bool,
    force: bool,
) -> None:
    """Process a single spec end-to-end (two-pass)."""
    spec = _load_spec(spec_path)
    log_dir = _log_dir_for(spec, spec_path)
    runner = SubprocessRunner(log_dir=log_dir)
    console = Console()
    progress = Progress(console=console, total_steps=15)
    started_at = _iso_now()

    state, result, outcome_data = process_spec(
        spec,
        runner=runner,
        spec_path=spec_path,
        dry_run=dry_run,
        force=force,
        progress=progress,
    )

    # Refusal cases: PASS1_HALTED / BRANCH_MISMATCH (and no --force).
    if state == "PASS1_HALTED":
        pass1 = (outcome_data or {}).get("pass1") or {}
        progress.halt_explanation(
            pass1.get("halt_step"),
            pass1.get("halt_reason"),
            (pass1.get("green_test") or {}).get("log_path")
            or (pass1.get("red_test") or {}).get("log_path"),
            spec_path,
        )
        sys.exit(1)
    if state == "BRANCH_MISMATCH":
        pass1 = (outcome_data or {}).get("pass1") or {}
        progress.branch_mismatch_explanation(
            spec.branch,
            None,
            pass1.get("head_sha"),
            spec_path,
        )
        sys.exit(1)

    # FRESH / ABORTED → pass 1 ran; PASS1_COMPLETE → pass 2 ran.
    if state in ("FRESH", "ABORTED"):
        verdicts = verdicts_from_workflow(result)
        progress.pass1_complete_banner(verdicts, spec_path)
        render_annotated_tree(spec, result, log_dir, console=console)
        progress.pass1_footer(
            spec.branch,
            commit_count_red=1 if result.red_commit_sha else 0,
            commit_count_green=len(result.green_commit_shas),
            spec_path=spec_path,
        )
        if not dry_run:
            write_pass1_outcome(
                spec,
                result,
                log_dir,
                spec_path=spec_path,
                started_at=started_at,
            )
        sys.exit(0 if result.status in ("SHIPPED", "SKIPPED") else 1)

    # PASS1_COMPLETE: just ran pass 2.
    pr_url = result.pr.get("url") if result.pr else None
    if not dry_run:
        out_path = write_pass2_outcome(
            spec_path,
            bug_id=spec.bug_id,
            pr_url=pr_url,
            ended_at=_iso_now(),
            status="SUCCESS" if result.status == "SHIPPED" else "FAILED",
        )
        if pr_url:
            console.print(f"\nPR opened: {pr_url}")
        console.print(f"Outcome recorded: {out_path}")
        # v0.3.1: post-pass-2 message explaining CI-check follow-up.
        if result.status == "SHIPPED" and pr_url:
            progress.post_pass2_ci_check_message(
                target_owner=spec.upstream.owner,
                target_repo=spec.upstream.repo,
                spec_path=spec_path,
            )
    sys.exit(0 if result.status in ("SHIPPED", "SKIPPED") else 1)


# --- process-dir -------------------------------------------------------------


@cli.command(name="process-dir")
@click.argument(
    "dir_path", type=click.Path(exists=True, path_type=pathlib.Path)
)
@click.option(
    "--dry-run", is_flag=True, help="Print every command without executing."
)
@click.option(
    "--force",
    is_flag=True,
    help="Overwrite local branch + logs and re-run pass 1 even if a "
    "halted or mismatched state exists.",
)
@click.option("--only", help="Comma-separated bug_ids to include.")
@click.option("--skip", help="Comma-separated bug_ids to exclude.")
def process_dir(
    dir_path: pathlib.Path,
    dry_run: bool,
    force: bool,
    only: str | None,
    skip: str | None,
) -> None:
    """Process every spec in <dir>/specs/ in alphabetical order."""
    specs_dir = (
        dir_path if dir_path.name == "specs" else (dir_path / "specs")
    )
    if not specs_dir.is_dir():
        click.echo(f"No specs directory at {specs_dir}", err=True)
        sys.exit(1)

    only_set = {s.strip() for s in only.split(",")} if only else None
    skip_set = {s.strip() for s in skip.split(",")} if skip else set()

    spec_files = sorted(specs_dir.glob("*.yaml"))
    statuses: list[tuple[str, str, str | None]] = []
    spec_records: list[dict] = []
    batch_started_at = _iso_now()

    console = Console()
    progress = Progress(console=console, total_steps=15)
    progress.batch_header(len(spec_files))
    for sp in spec_files:
        try:
            spec = BugSpec.from_yaml(sp)
        except Exception as exc:
            click.echo(f"{sp.name}: load failed: {exc}", err=True)
            statuses.append((sp.name, "FAILED", None))
            spec_records.append(
                {
                    "bug_id": sp.name,
                    "status": "FAILED",
                    "outcome_path": None,
                    "pr_url": None,
                    "error": f"load failed: {exc}",
                }
            )
            continue

        if only_set is not None and spec.bug_id not in only_set:
            continue
        if spec.bug_id in skip_set:
            continue

        log_dir = _log_dir_for(spec, sp)
        runner = SubprocessRunner(log_dir=log_dir)
        started_at = _iso_now()
        state, result, outcome_data = process_spec(
            spec,
            runner=runner,
            spec_path=sp,
            dry_run=dry_run,
            force=force,
            progress=progress,
        )

        outcome_path: pathlib.Path | None = None
        pr_url: str | None = None
        if state in ("FRESH", "ABORTED"):
            verdicts = verdicts_from_workflow(result, spec)
            progress.pass1_complete_banner(verdicts, sp)
            render_annotated_tree(spec, result, log_dir, console=console)
            progress.pass1_footer(
                spec.branch,
                commit_count_red=1 if result.red_commit_sha else 0,
                commit_count_green=len(result.green_commit_shas),
                spec_path=sp,
            )
            if not dry_run:
                outcome_path = write_pass1_outcome(
                    spec,
                    result,
                    log_dir,
                    spec_path=sp,
                    started_at=started_at,
                )
        elif state == "PASS1_COMPLETE":
            pr_url = result.pr.get("url") if result.pr else None
            if not dry_run:
                outcome_path = write_pass2_outcome(
                    sp,
                    bug_id=spec.bug_id,
                    pr_url=pr_url,
                    ended_at=_iso_now(),
                    status="SUCCESS"
                    if result.status == "SHIPPED"
                    else "FAILED",
                )
        elif state == "PASS1_HALTED":
            pass1 = (outcome_data or {}).get("pass1") or {}
            progress.halt_explanation(
                pass1.get("halt_step"),
                pass1.get("halt_reason"),
                (pass1.get("green_test") or {}).get("log_path"),
                sp,
            )
        elif state == "BRANCH_MISMATCH":
            pass1 = (outcome_data or {}).get("pass1") or {}
            progress.branch_mismatch_explanation(
                spec.branch, None, pass1.get("head_sha"), sp
            )

        statuses.append((spec.bug_id, result.status, pr_url))
        spec_records.append(
            {
                "bug_id": spec.bug_id,
                "status": result.status,
                "outcome_path": str(outcome_path) if outcome_path else None,
                "pr_url": pr_url,
                "error": result.error,
            }
        )

    # Summary
    shipped = [s for s in statuses if s[1] == "SHIPPED"]
    failed = [s for s in statuses if s[1] == "FAILED"]
    skipped = [s for s in statuses if s[1] == "SKIPPED"]
    aborted = [s for s in statuses if s[1] == "ABORTED"]
    progress.batch_summary(
        {
            "total": len(statuses),
            "shipped": len(shipped),
            "failed": len(failed),
            "skipped": len(skipped),
            "aborted": len(aborted),
        }
    )
    if shipped:
        click.echo("\nSHIPPED:")
        for bid, _, url in shipped:
            click.echo(f"  {bid} → {url or '(no url)'}")
    if skipped:
        click.echo("\nSKIPPED:")
        for bid, _, _ in skipped:
            click.echo(f"  {bid}")

    batch_outcome = {
        "tool_version": __version__,
        "started_at": batch_started_at,
        "ended_at": _iso_now(),
        "total": len(statuses),
        "shipped": len(shipped),
        "failed": len(failed),
        "skipped": len(skipped),
        "aborted": len(aborted),
        "specs": spec_records,
    }
    batch_outcome_path = dir_path / "batch_outcome.yaml"
    with batch_outcome_path.open("w", encoding="utf-8") as fh:
        yaml.safe_dump(
            batch_outcome, fh, sort_keys=False, default_flow_style=False
        )
    click.echo(f"\nBatch outcome: {batch_outcome_path}")


# --- abort -------------------------------------------------------------------


@cli.command()
@click.argument(
    "spec_path", type=click.Path(exists=True, path_type=pathlib.Path)
)
def abort(spec_path: pathlib.Path) -> None:
    """Delete the local branch and mark outcome ABORTED."""
    spec = _load_spec(spec_path)
    log_dir = _log_dir_for(spec, spec_path)
    runner = SubprocessRunner(log_dir=log_dir)
    console = Console()
    progress = Progress(console=console, total_steps=15)
    abort_spec(
        spec,
        spec_path=spec_path,
        runner=runner,
        log_dir=log_dir,
        progress=progress,
    )
    sys.exit(0)


# --- validate ----------------------------------------------------------------


@cli.command()
@click.argument(
    "spec_paths",
    nargs=-1,
    required=True,
    type=click.Path(exists=True, path_type=pathlib.Path),
)
def validate(spec_paths: tuple[pathlib.Path, ...]) -> None:
    """Validate spec schema + artifact file existence for 1+ paths."""
    any_failed = False
    for spec_path in spec_paths:
        try:
            spec = BugSpec.from_yaml(spec_path)
        except (ValidationError, ValueError) as exc:
            click.echo(f"FAIL: {spec_path}: {exc}", err=True)
            any_failed = True
            continue
        missing = spec.validate_artifacts_exist()
        if missing:
            click.echo(
                f"FAIL: {spec_path}: missing artifacts: {missing}",
                err=True,
            )
            any_failed = True
            continue
        click.echo(f"OK: {spec_path}: {spec.bug_id} ({spec.title})")
    sys.exit(2 if any_failed else 0)


# --- show --------------------------------------------------------------------


_PROVENANCE_TAG = {
    "explicit": "explicit in spec",
    "from profile template": "from profile template",
    "profile default": "profile default",
    "default": "spec default",
}


def _annotate(field_name: str, value: object, prov: str) -> str:
    """Format a single resolved-field line with a provenance arrow."""
    tag = _PROVENANCE_TAG.get(prov, prov)
    return f"    {field_name}: {value!r:48}  ← {tag}"


def _print_step(
    label: str,
    step: object,
    prov: dict[str, str] | None,
) -> None:
    """Print a resolved test step with one row per field + provenance."""
    click.echo(f"  {label}:")
    fields = [
        "command",
        "expected_exit",
        "expected_stdout_match",
        "expected_stdout_match_regex",
        "expected_stderr_match",
        "expected_stderr_match_regex",
        "timeout_seconds",
    ]
    for f in fields:
        value = getattr(step, f, None)
        if value is None:
            # Skip None-valued matchers — they're absent by design.
            if f in ("expected_stdout_match", "expected_stdout_match_regex",
                     "expected_stderr_match", "expected_stderr_match_regex"):
                continue
        p = (prov or {}).get(f, "default")
        click.echo(_annotate(f, value, p))


@cli.command()
@click.argument(
    "spec_path", type=click.Path(exists=True, path_type=pathlib.Path)
)
def show(spec_path: pathlib.Path) -> None:
    """Show the RESOLVED spec with per-field provenance annotations.

    Each `red_test`, `green_test`, and `sanity_tests[i]` row reports
    where each field came from: explicit YAML, profile template,
    profile default, or spec-level default. Use this to verify a
    profile-based spec resolves to the commands you expect before
    invoking `process`.
    """
    spec = _load_spec(spec_path)
    prov_map = spec.provenance_map or {}

    click.echo(f"bug_id: {spec.bug_id}")
    click.echo(f"title: {spec.title}")
    if spec.profile:
        click.echo(f"profile: {spec.profile} (resolved)")
    if spec.vars:
        click.echo("vars:")
        for k, v in spec.vars.items():
            click.echo(f"  {k}: {v}")
    click.echo(
        f"upstream: {spec.upstream.owner}/{spec.upstream.repo}:"
        f"{spec.upstream.base_branch}"
    )
    click.echo(f"fork: {spec.fork.owner}/{spec.fork.repo}")
    click.echo(f"branch: {spec.branch}")
    click.echo(f"red_patch: {spec.artifacts.red_patch}")
    for i, gp in enumerate(spec.artifacts.green_patches):
        click.echo(f"green_patch[{i}]: {gp}")

    click.echo("")
    _print_step("red_test", spec.red_test, prov_map.get("red_test"))
    click.echo("")
    _print_step("green_test", spec.green_test, prov_map.get("green_test"))

    sanity_prov_list = prov_map.get("sanity_tests") or []
    if spec.sanity_tests:
        click.echo("")
        click.echo("  sanity_tests:")
        for i, st in enumerate(spec.sanity_tests):
            sp = sanity_prov_list[i] if i < len(sanity_prov_list) else None
            click.echo(f"    - name: {st.name}")
            # Re-use _print_step's field iteration with deeper indent.
            for f in [
                "command",
                "expected_exit",
                "expected_stdout_match",
                "expected_stdout_match_regex",
                "expected_stderr_match",
                "expected_stderr_match_regex",
                "timeout_seconds",
            ]:
                value = getattr(st, f, None)
                if value is None and f.startswith("expected_"):
                    continue
                p = (sp or {}).get(f, "default")
                tag = _PROVENANCE_TAG.get(p, p)
                click.echo(
                    f"      {f}: {value!r:46}  ← {tag}"
                )

    click.echo("")
    click.echo(f"pr title: {spec.pr.title}")


# --- check (v0.3.1) ---------------------------------------------------------


@cli.command()
@click.argument(
    "spec_path", type=click.Path(exists=True, path_type=pathlib.Path)
)
@click.option(
    "--watch",
    is_flag=True,
    help="Poll until all checks reach a terminal state (or --timeout).",
)
@click.option(
    "--interval",
    type=int,
    default=30,
    show_default=True,
    help="Seconds between polls in --watch mode.",
)
@click.option(
    "--timeout",
    type=int,
    default=1800,
    show_default=True,
    help="Max total wait time for --watch (seconds).",
)
def check(
    spec_path: pathlib.Path,
    watch: bool,
    interval: int,
    timeout: int,
) -> None:
    """Query the PR's CI checks; on failure write a fix-prompt package.

    Exit codes: 0 = all checks success, 1 = any failure, 2 = any
    pending/running. SIGINT in --watch mode exits 130.
    """
    from . import ci_check, fix_prompt as fix_prompt_mod
    from .detectors import run_all_detectors

    spec = _load_spec(spec_path)
    console = Console()

    try:
        if watch:
            try:
                poll = ci_check.watch_pr_checks(
                    spec_path,
                    bug_id=spec.bug_id,
                    interval_seconds=interval,
                    timeout_seconds=timeout,
                    console=console,
                )
            except KeyboardInterrupt:
                sys.exit(130)
        else:
            poll = ci_check.check_pr_status(
                spec_path, bug_id=spec.bug_id
            )
            ci_check.render_snapshot(poll, console)
    except ci_check.CheckPreconditionError as exc:
        click.echo(str(exc), err=True)
        sys.exit(1)
    except RuntimeError as exc:
        click.echo(f"gh query failed: {exc}", err=True)
        sys.exit(1)

    failures = poll.failures
    if failures:
        # Fetch logs for each failure via gh run view --log-failed and
        # run the detector registry across each. Best-effort: a missing
        # log → "" → fallback markdown.
        failed_logs: dict[str, str] = {}
        detected: dict[str, list] = {}
        for f in failures:
            run_id = ci_check.extract_run_id(f.details_url) or ""
            log = ci_check.gh_run_view_log_failed(
                poll.pr_owner, poll.pr_repo, run_id
            ) if run_id else ""
            failed_logs[f.name] = log
            detected[f.name] = run_all_detectors(log) if log else []

        # Target-repo context fetch — best-effort, fail-open.
        target_ctx = _fetch_target_repo_context(
            poll.pr_owner, poll.pr_repo
        )

        ci_summaries = [
            fix_prompt_mod.CheckSummary(
                name=c.name,
                state=c.state,
                conclusion=c.conclusion,
                details_url=c.details_url,
            )
            for c in poll.checks
        ]
        log_dir = spec_path.parent / "logs" / spec.bug_id
        log_dir.mkdir(parents=True, exist_ok=True)
        fork_clone_dir = None
        if spec.fork.clone_dir:
            fork_clone_dir = pathlib.Path(spec.fork.clone_dir).expanduser()
        paths = fix_prompt_mod.BugspecPaths(
            spec_path=spec_path,
            red_patch_path=spec.artifacts.red_patch,
            green_patch_paths=list(spec.artifacts.green_patches),
            log_dir=log_dir,
            fork_clone_dir=fork_clone_dir,
        )
        markdown = fix_prompt_mod.render_fix_prompt(
            spec=spec,
            pr_url=poll.pr_url,
            pr_owner=poll.pr_owner,
            pr_repo=poll.pr_repo,
            base_branch=spec.upstream.base_branch,
            fork_clone_dir=fork_clone_dir,
            ci_checks=ci_summaries,
            failed_logs=failed_logs,
            detected_failures=detected,
            target_repo_context=target_ctx,
            bugspec_paths=paths,
        )
        out_filename = fix_prompt_mod.fix_prompt_filename()
        out_path = log_dir / out_filename
        out_path.write_text(markdown, encoding="utf-8")

        click.echo(f"\nFix prompt written to: {out_path}")
        click.echo("\nHand it to any AI coding assistant:")
        click.echo(f"   Claude Code:   claude --max-turns 30 < {out_path}")
        click.echo(
            f"   Cursor:        open the file in Cursor and prompt "
            f"\"fix per the package\""
        )
        click.echo(f"   Codex:         codex run < {out_path}")
        click.echo(f"   Aider:         aider --message-file {out_path}")
        click.echo(f"   Other:         cat {out_path}  (then paste)")

    sys.exit(poll.exit_code())


def _fetch_target_repo_context(owner: str, repo: str):
    """Best-effort fetch of CONTRIBUTING.md + style enforcer hints.

    Imports here to keep the top-of-module import block clean for the
    common case where `bugspec check` is never invoked.
    """
    from . import ci_check, fix_prompt as fix_prompt_mod
    import base64

    ctx = fix_prompt_mod.TargetRepoContext()
    payload = ci_check.gh_api_get(
        f"/repos/{owner}/{repo}/contents/CONTRIBUTING.md"
    )
    if payload and isinstance(payload, dict) and payload.get("content"):
        try:
            decoded = base64.b64decode(payload["content"]).decode(
                "utf-8", errors="replace"
            )
            ctx.contributing_excerpt = "\n".join(decoded.splitlines()[:80])
        except (ValueError, TypeError):
            pass
    # Detect common style-enforcer files (best-effort).
    style_files = (
        ("pom.xml", "Spotless / Checkstyle (Java)"),
        (".prettierrc", "Prettier"),
        (".prettierrc.json", "Prettier"),
        ("pyproject.toml", "ruff / black / flake8 (Python)"),
        (".rubocop.yml", "RuboCop (Ruby)"),
        (".editorconfig", "EditorConfig"),
        (".eslintrc.json", "ESLint"),
        (".scalafmt.conf", "Scalafmt"),
        ("rustfmt.toml", "rustfmt"),
    )
    for path, label in style_files:
        payload = ci_check.gh_api_get(
            f"/repos/{owner}/{repo}/contents/{path}"
        )
        if payload and isinstance(payload, dict) and payload.get("content"):
            try:
                decoded = base64.b64decode(payload["content"]).decode(
                    "utf-8", errors="replace"
                )
                # Cap at 60 lines so the package stays readable.
                ctx.style_configs[path] = "\n".join(
                    decoded.splitlines()[:60]
                )
                if label not in ctx.detected_enforcers:
                    ctx.detected_enforcers.append(label)
            except (ValueError, TypeError):
                continue
    return ctx


# --- entry point ------------------------------------------------------------


def main() -> None:
    cli()


if __name__ == "__main__":
    main()
