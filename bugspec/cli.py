"""click-based CLI for upstream-pr-tool.

Surface per the design v2 "CLI surface" section. Four subcommands:

  process       — Process a single spec end-to-end (default: with approval gate)
  process-dir   — Process every spec in <dir>/specs/, alphabetical order
  validate      — Validate spec schema + artifact file existence
  show          — Show spec parsed + evidence preview (no side effects)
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
from .evidence import approval_gate
from .outcome import write_outcome
from .progress import Progress
from .spec import BugSpec
from .subprocess_runner import SubprocessRunner
from .workflow import process_spec


def _iso_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


# --- Helpers -----------------------------------------------------------------


def _default_log_dir(spec_path: pathlib.Path) -> pathlib.Path:
    return spec_path.parent / "logs"


def _refuse_unsafe(skip_tests: bool, auto_approve: bool) -> None:
    """Enforce the unsafe-combination policy (design v2 'Safety')."""
    if skip_tests and auto_approve:
        click.echo(
            "Refusing: would file PR with no test verification and no "
            "human approval (--skip-tests + --auto-approve)",
            err=True,
        )
        sys.exit(2)


def _load_spec(spec_path: pathlib.Path) -> BugSpec:
    try:
        return BugSpec.from_yaml(spec_path)
    except (ValidationError, ValueError, FileNotFoundError) as exc:
        click.echo(f"Spec load failed: {exc}", err=True)
        sys.exit(1)


# --- Group + version ---------------------------------------------------------


@click.group()
@click.version_option(version=__version__, prog_name="upstream-pr-tool")
def cli() -> None:
    """Automate the file-an-upstream-PR workflow from a YAML bug spec."""


# --- process -----------------------------------------------------------------


@cli.command()
@click.argument(
    "spec_path", type=click.Path(exists=True, path_type=pathlib.Path)
)
@click.option("--dry-run", is_flag=True, help="Print every command without executing.")
@click.option("--skip-tests", is_flag=True, help="Skip test runs.")
@click.option("--auto-approve", is_flag=True, help="Auto-approve at the gate.")
@click.option("--no-fork", is_flag=True, help="Assume fork exists; skip gh repo fork.")
@click.option(
    "--log-dir",
    type=click.Path(path_type=pathlib.Path),
    default=None,
    help="Where to write per-bug logs (default: <spec-dir>/logs/).",
)
@click.option(
    "--evidence-lines",
    type=int,
    default=30,
    help="Number of tail lines in the evidence display.",
)
@click.option("--gh-host", default="github.com", help="GitHub host (for GHE).")
@click.option("-v", "--verbose", is_flag=True, help="More output.")
@click.option(
    "--quiet",
    is_flag=True,
    help="Suppress per-step progress output (final status still printed).",
)
def process(
    spec_path: pathlib.Path,
    dry_run: bool,
    skip_tests: bool,
    auto_approve: bool,
    no_fork: bool,
    log_dir: pathlib.Path | None,
    evidence_lines: int,
    gh_host: str,
    verbose: bool,
    quiet: bool,
) -> None:
    """Process a single spec end-to-end."""
    _refuse_unsafe(skip_tests, auto_approve)
    spec = _load_spec(spec_path)
    log_dir = log_dir or _default_log_dir(spec_path)
    runner = SubprocessRunner(log_dir=log_dir)
    console = Console()
    progress = Progress(console=console, quiet=quiet)

    def _approval(spec: BugSpec, state: dict) -> str:
        return approval_gate(spec, state, console=console)

    result = process_spec(
        spec,
        runner=runner,
        dry_run=dry_run,
        skip_tests=skip_tests,
        auto_approve=auto_approve,
        no_fork=no_fork,
        gh_host=gh_host,
        evidence_lines=evidence_lines,
        approval_callback=_approval if not auto_approve else None,
        progress=progress,
    )

    if dry_run:
        # workflow.py already emitted Progress dry_run_step lines in
        # the same format as the real run; no need to re-render here.
        progress.spec_complete(result.status)
        return

    out_path = write_outcome(
        spec,
        result,
        spec_path=spec_path,
        tool_version=__version__,
    )
    next_steps: list[str] = []
    if result.pr:
        next_steps.append(f"PR: {result.pr.get('url')}")
    next_steps.append(f"Outcome file: {out_path}")
    progress.spec_complete(result.status, next_steps=next_steps)
    sys.exit(0 if result.status in ("SHIPPED", "SKIPPED") else 1)


# --- process-dir -------------------------------------------------------------


@cli.command(name="process-dir")
@click.argument(
    "dir_path", type=click.Path(exists=True, path_type=pathlib.Path)
)
@click.option("--only", help="Comma-separated bug_ids to include.")
@click.option("--skip", help="Comma-separated bug_ids to exclude.")
@click.option("--resume-from", help="Skip until this bug_id (alphabetical).")
@click.option("--limit", type=int, default=1, help="Cap auto-approval at N specs.")
@click.option("--continue-on-failure", is_flag=True, help="Continue on per-spec failure.")
@click.option("--halt-on-failure", is_flag=True, help="Halt on first failure (default).")
@click.option("--dry-run", is_flag=True)
@click.option("--skip-tests", is_flag=True)
@click.option("--auto-approve", is_flag=True)
@click.option("--no-fork", is_flag=True)
@click.option(
    "--log-dir",
    type=click.Path(path_type=pathlib.Path),
    default=None,
)
@click.option("--evidence-lines", type=int, default=30)
@click.option("--gh-host", default="github.com")
@click.option("-v", "--verbose", is_flag=True)
@click.option(
    "--quiet",
    is_flag=True,
    help="Suppress per-step progress output (batch summary still printed).",
)
def process_dir(
    dir_path: pathlib.Path,
    only: str | None,
    skip: str | None,
    resume_from: str | None,
    limit: int,
    continue_on_failure: bool,
    halt_on_failure: bool,
    dry_run: bool,
    skip_tests: bool,
    auto_approve: bool,
    no_fork: bool,
    log_dir: pathlib.Path | None,
    evidence_lines: int,
    gh_host: str,
    verbose: bool,
    quiet: bool,
) -> None:
    """Process every spec in <dir>/specs/ in alphabetical order."""
    _refuse_unsafe(skip_tests, auto_approve)
    specs_dir = dir_path if dir_path.name == "specs" else (dir_path / "specs")
    if not specs_dir.is_dir():
        click.echo(f"No specs directory at {specs_dir}", err=True)
        sys.exit(1)

    only_set = {s.strip() for s in only.split(",")} if only else None
    skip_set = {s.strip() for s in skip.split(",")} if skip else set()

    spec_files = sorted(specs_dir.glob("*.yaml"))
    statuses: list[tuple[str, str, str | None]] = []
    # Records for batch_outcome.yaml — one dict per *processed* spec.
    spec_records: list[dict] = []
    auto_approved_count = 0
    batch_started_at = _iso_now()

    console = Console()
    progress = Progress(console=console, quiet=quiet)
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
            if not continue_on_failure:
                break
            continue

        if only_set is not None and spec.bug_id not in only_set:
            continue
        if spec.bug_id in skip_set:
            continue
        if resume_from is not None and spec.bug_id < resume_from:
            continue

        this_auto = auto_approve and auto_approved_count < limit
        runner = SubprocessRunner(
            log_dir=log_dir or _default_log_dir(sp)
        )

        def _approval(s: BugSpec, state: dict) -> str:
            return approval_gate(s, state, console=console)

        result = process_spec(
            spec,
            runner=runner,
            dry_run=dry_run,
            skip_tests=skip_tests,
            auto_approve=this_auto,
            no_fork=no_fork,
            gh_host=gh_host,
            evidence_lines=evidence_lines,
            approval_callback=_approval if not this_auto else None,
            progress=progress,
        )
        if this_auto:
            auto_approved_count += 1

        outcome_path: pathlib.Path | None = None
        if not dry_run:
            outcome_path = write_outcome(
                spec, result, spec_path=sp, tool_version=__version__
            )
        url = result.pr.get("url") if result.pr else None
        statuses.append((spec.bug_id, result.status, url))
        spec_records.append(
            {
                "bug_id": spec.bug_id,
                "status": result.status,
                "outcome_path": str(outcome_path) if outcome_path else None,
                "pr_url": url,
                "error": result.error,
            }
        )

        if result.status == "FAILED" and not continue_on_failure:
            break

    # Summary
    shipped = [s for s in statuses if s[1] == "SHIPPED"]
    failed = [s for s in statuses if s[1] == "FAILED"]
    skipped = [s for s in statuses if s[1] == "SKIPPED"]
    aborted = [s for s in statuses if s[1] == "ABORTED"]
    # Route the batch summary line through Progress so the format lives in
    # one place (progress.py). batch_summary is documented as always-emit,
    # so --quiet still prints it. The SHIPPED/SKIPPED detail lines below
    # remain in cli.py because they're an operator-facing breakdown, not
    # part of the always-emit summary contract.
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

    # Write batch_outcome.yaml at the batch directory (always, even in
    # dry-run mode and even if the batch was empty — programmatic
    # consumers expect a deterministic landing pad).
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


# --- validate ----------------------------------------------------------------


@cli.command()
@click.argument(
    "spec_paths",
    nargs=-1,
    required=True,
    type=click.Path(exists=True, path_type=pathlib.Path),
)
def validate(spec_paths: tuple[pathlib.Path, ...]) -> None:
    """Validate spec schema + artifact file existence for 1+ paths.

    Emits one OK/FAIL line per spec; exits 0 if every spec is valid,
    or 2 if any fails.
    """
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


@cli.command()
@click.argument(
    "spec_path", type=click.Path(exists=True, path_type=pathlib.Path)
)
def show(spec_path: pathlib.Path) -> None:
    """Show the parsed spec + a preview of what the workflow would do."""
    spec = _load_spec(spec_path)
    click.echo(f"bug_id: {spec.bug_id}")
    click.echo(f"title: {spec.title}")
    click.echo(f"upstream: {spec.upstream.owner}/{spec.upstream.repo}:{spec.upstream.base_branch}")
    click.echo(f"fork: {spec.fork.owner}/{spec.fork.repo}")
    click.echo(f"branch: {spec.branch}")
    click.echo(f"red_patch: {spec.artifacts.red_patch}")
    for i, gp in enumerate(spec.artifacts.green_patches):
        click.echo(f"green_patch[{i}]: {gp}")
    click.echo(f"red_test: {spec.red_test.command}")
    click.echo(f"green_test: {spec.green_test.command}")
    for st in spec.sanity_tests:
        click.echo(f"sanity '{st.name}': {st.command}")
    click.echo(f"pr title: {spec.pr.title}")


def main() -> None:
    cli()


if __name__ == "__main__":
    main()
