"""Render the AI-actionable fix-prompt markdown package (v0.3.1).

The output is a single self-contained markdown document the operator
can pipe to `claude --max-turns 30`, paste into Cursor / Codex / Aider,
or just `cat` and read. It bundles:

  * The bug spec + red/green patches + PR body (so the AI has full
    context on the local fix).
  * Target-repo conventions: CONTRIBUTING.md excerpt + style-enforcer
    config snippets (best-effort, fail-open on missing).
  * The PR's CI check status table.
  * Per-failure analyses: detector-reported pattern, affected files,
    violation excerpt, and a suggested-fix command with profile-var
    substitution applied.
  * A "Required outcome" section spelling out the two recovery paths
    (force-push amended commit vs. update patch source + re-run bugspec).

This module deliberately does NOT make decisions for the operator. It
collects context, calls the detectors, and renders. The AI assistant
proposes the fix.
"""

from __future__ import annotations

import pathlib
import time
from dataclasses import dataclass, field
from typing import Any

from .detectors import ParsedFailure


@dataclass
class TargetRepoContext:
    """Best-effort context from the target repo (gh api fetches)."""

    contributing_excerpt: str = ""
    style_configs: dict[str, str] = field(default_factory=dict)
    detected_enforcers: list[str] = field(default_factory=list)


@dataclass
class BugspecPaths:
    """Filesystem paths for the spec, patches, and log dir."""

    spec_path: pathlib.Path
    red_patch_path: pathlib.Path
    green_patch_paths: list[pathlib.Path]
    log_dir: pathlib.Path
    fork_clone_dir: pathlib.Path | None = None
    bugspec_root: pathlib.Path | None = None


@dataclass
class CheckSummary:
    """Minimal check info needed by the renderer (mirrors CheckResult)."""

    name: str
    state: str
    conclusion: str | None
    details_url: str | None
    elapsed: str = ""


# --- Helpers -----------------------------------------------------------------


def _read_file_safe(path: pathlib.Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, FileNotFoundError):
        return ""


def _substitute_vars(template: str, vars_dict: dict[str, Any]) -> str:
    """Substitute `{var}` placeholders using a forgiving format-map.

    Missing keys render as empty strings; format errors degrade to the
    raw template. Same semantics as the profile resolver, so suggested
    fix commands stay consistent across bugspec rendering paths.
    """

    class _SafeDict(dict):
        def __missing__(self, key: str) -> str:
            return ""

    safe = _SafeDict(vars_dict)
    try:
        return template.format_map(safe)
    except (KeyError, IndexError, ValueError):
        return template


def _last_n_lines(text: str, n: int) -> str:
    lines = text.splitlines()
    if len(lines) <= n:
        return text
    return "\n".join(lines[-n:])


def _iso_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _iso_timestamp_for_filename() -> str:
    """ISO timestamp safe for filenames (colons → hyphens)."""
    return time.strftime("%Y-%m-%dT%H-%M-%SZ", time.gmtime())


def fix_prompt_filename() -> str:
    """Canonical filename for a fix-prompt package."""
    return f"ci_fix_prompt_{_iso_timestamp_for_filename()}.md"


# --- Renderer ----------------------------------------------------------------


def render_fix_prompt(
    *,
    spec: Any,  # BugSpec — avoid circular import by typing loosely
    pr_url: str,
    pr_owner: str,
    pr_repo: str,
    base_branch: str,
    fork_clone_dir: pathlib.Path | None,
    ci_checks: list[CheckSummary],
    failed_logs: dict[str, str],
    detected_failures: dict[str, list[ParsedFailure]],
    target_repo_context: TargetRepoContext,
    bugspec_paths: BugspecPaths,
) -> str:
    """Render the complete markdown fix-prompt package.

    All fields except `spec` and `pr_url` are optional in the sense that
    empty / None values render as sensible "(not provided)" placeholders
    rather than blowing up. The output is one big string the caller
    writes to `<log_dir>/ci_fix_prompt_<ts>.md`.
    """
    sections: list[str] = []

    # --- Header ---------------------------------------------------------------
    sections.append(_render_header(spec, pr_url))

    # --- Goal -----------------------------------------------------------------
    sections.append(_render_goal_block(pr_url))

    # --- Context — the bug ----------------------------------------------------
    sections.append(
        _render_bug_context(spec, bugspec_paths)
    )

    # --- Context — target repo conventions ------------------------------------
    sections.append(
        _render_target_repo_context(
            pr_owner=pr_owner,
            pr_repo=pr_repo,
            base_branch=base_branch,
            fork_clone_dir=fork_clone_dir,
            target_repo_context=target_repo_context,
        )
    )

    # --- CI status table ------------------------------------------------------
    sections.append(_render_ci_status(ci_checks))

    # --- Failure analyses (the meat) ------------------------------------------
    sections.append(
        _render_failure_analyses(
            ci_checks=ci_checks,
            failed_logs=failed_logs,
            detected_failures=detected_failures,
            spec=spec,
            bugspec_paths=bugspec_paths,
        )
    )

    # --- Required outcome -----------------------------------------------------
    sections.append(
        _render_required_outcome(
            pr_url=pr_url,
            spec=spec,
            bugspec_paths=bugspec_paths,
            fork_clone_dir=fork_clone_dir,
        )
    )

    # --- File locations -------------------------------------------------------
    sections.append(_render_file_locations(bugspec_paths))

    return "\n\n".join(s for s in sections if s).rstrip() + "\n"


# --- Section renderers -------------------------------------------------------


def _render_header(spec: Any, pr_url: str) -> str:
    bug_id = getattr(spec, "bug_id", "<bug>")
    return (
        f"# CI Fix Prompt — {bug_id}\n\n"
        f"> Generated {_iso_now()} by bugspec v0.3.1\n"
        f"> PR: {pr_url}"
    )


def _render_goal_block(pr_url: str) -> str:
    return (
        "## Goal\n"
        f"Fix the failing CI checks on {pr_url} so the PR can be merged. "
        "The bug fix itself is verified locally (red→green via TDD); only "
        "the upstream CI checks are blocking. Most failures here are "
        "style / format / lint issues, not behavioral changes — the bug "
        "fix should remain intact."
    )


def _render_bug_context(spec: Any, bugspec_paths: BugspecPaths) -> str:
    bug_id = getattr(spec, "bug_id", "<bug>")
    title = getattr(spec, "title", "")
    spec_text = _read_file_safe(bugspec_paths.spec_path)
    red_text = _read_file_safe(bugspec_paths.red_patch_path)
    green_blocks: list[str] = []
    for i, p in enumerate(bugspec_paths.green_patch_paths):
        body = _read_file_safe(p)
        green_blocks.append(
            f"### Green patch {i + 1} (fix)\n\n"
            f"```diff\n{body}\n```"
        )
    pr_body_path = getattr(
        getattr(spec, "artifacts", None), "pr_body", None
    )
    pr_body_text = ""
    if pr_body_path:
        pr_body_text = _read_file_safe(pathlib.Path(pr_body_path))
    return (
        "## Context — the bug\n"
        f"{bug_id}: {title}\n\n"
        "### Spec\n\n"
        f"```yaml\n{spec_text}\n```\n\n"
        "### Red patch (regression test)\n\n"
        f"```diff\n{red_text}\n```\n\n"
        + "\n\n".join(green_blocks)
        + "\n\n### PR body (as submitted)\n\n"
        f"{pr_body_text or '(pr_body file not found)'}"
    )


def _render_target_repo_context(
    *,
    pr_owner: str,
    pr_repo: str,
    base_branch: str,
    fork_clone_dir: pathlib.Path | None,
    target_repo_context: TargetRepoContext,
) -> str:
    fork_str = str(fork_clone_dir) if fork_clone_dir else "(not configured)"
    contrib = target_repo_context.contributing_excerpt
    if not contrib:
        contrib = "Not found in repo root"
    enforcers = (
        ", ".join(target_repo_context.detected_enforcers)
        if target_repo_context.detected_enforcers
        else "(none detected by bugspec)"
    )
    style_blocks: list[str] = []
    for name, body in target_repo_context.style_configs.items():
        style_blocks.append(
            f"#### `{name}`\n\n```\n{body}\n```"
        )
    style_section = (
        "\n\n".join(style_blocks)
        if style_blocks
        else "(no style config snippets fetched)"
    )
    return (
        "## Context — target repo conventions\n"
        f"Target: {pr_owner}/{pr_repo}\n"
        f"Default branch: {base_branch}\n"
        f"Local fork: {fork_str}\n\n"
        f"### CONTRIBUTING.md (excerpt)\n\n{contrib}\n\n"
        f"### Detected style enforcers\n\n{enforcers}\n\n"
        f"### Repo style config snippets\n\n{style_section}"
    )


def _render_ci_status(ci_checks: list[CheckSummary]) -> str:
    if not ci_checks:
        return "## CI status — 0 checks\n\n(No checks reported by `gh pr checks`.)"
    header = f"## CI status — {len(ci_checks)} checks\n\n"
    rows = ["| Check | State | Conclusion | Run URL |", "|---|---|---|---|"]
    for c in ci_checks:
        rows.append(
            f"| {c.name} | {c.state or '—'} | "
            f"{c.conclusion or '—'} | "
            f"{c.details_url or '—'} |"
        )
    return header + "\n".join(rows)


def _render_failure_analyses(
    *,
    ci_checks: list[CheckSummary],
    failed_logs: dict[str, str],
    detected_failures: dict[str, list[ParsedFailure]],
    spec: Any,
    bugspec_paths: BugspecPaths,
) -> str:
    failures = [c for c in ci_checks if c.conclusion == "failure"]
    if not failures:
        return "## Failure analyses\n\n(No failing checks at this time.)"

    vars_dict: dict[str, Any] = {}
    if getattr(spec, "vars", None):
        vars_dict.update(spec.vars)

    blocks: list[str] = []
    for i, check in enumerate(failures, start=1):
        log = failed_logs.get(check.name, "")
        parsed_list = detected_failures.get(check.name) or []
        block = _render_one_failure(
            index=i,
            check=check,
            log=log,
            parsed_list=parsed_list,
            vars_dict=vars_dict,
            bugspec_paths=bugspec_paths,
        )
        blocks.append(block)
    return "## Failure analyses\n\n" + "\n\n".join(blocks)


def _render_one_failure(
    *,
    index: int,
    check: CheckSummary,
    log: str,
    parsed_list: list[ParsedFailure],
    vars_dict: dict[str, Any],
    bugspec_paths: BugspecPaths,
) -> str:
    header = (
        f"### Failure {index}: {check.name}\n"
        f"Run URL: {check.details_url or '(no URL)'}"
    )
    if not parsed_list:
        # Fallback per instruction §"Fallback behavior".
        tail = _last_n_lines(log, 200) if log else "(no log captured)"
        return (
            header
            + "\n\n**No specific failure pattern detected by bugspec.** "
            "Raw log dump (last 200 lines):\n\n"
            f"```\n{tail}\n```\n\n"
            "The AI assistant should read the log and propose appropriate "
            "fixes."
        )

    parsed = parsed_list[0]  # primary; trailing detectors append below
    file_paths = "\n".join(f"- {p}" for p in parsed.file_paths) or "- (none extracted)"
    suggested_fix = _substitute_vars(
        parsed.suggested_fix_command, vars_dict
    )
    fork = bugspec_paths.fork_clone_dir or pathlib.Path("(fork.clone_dir)")
    extra_detectors_block = ""
    if len(parsed_list) > 1:
        extra_lines = [
            f"- {p.detector_name} (confidence: {p.confidence}) — "
            f"{p.rationale}"
            for p in parsed_list[1:]
        ]
        extra_detectors_block = (
            "\n\n**Additional detectors that also fired**:\n"
            + "\n".join(extra_lines)
        )
    return (
        header
        + "\n\n"
        f"**Detected pattern**: {parsed.detector_name} "
        f"(confidence: {parsed.confidence})\n"
        f"**Rationale**: {parsed.rationale}\n\n"
        "**Affected files**:\n"
        f"{file_paths}\n\n"
        "**Violation excerpt (from CI log)**:\n\n"
        f"```\n{parsed.violation_excerpt[:3000]}\n```\n\n"
        "**Suggested fix command** (run in the local fork):\n\n"
        f"```zsh\ncd {fork}\n{suggested_fix}\n```\n"
        f"{parsed.suggested_fix_rationale}\n\n"
        "After the fix, update the patch source in bugspec so the issue "
        "doesn't recur:\n"
        f"- `{bugspec_paths.red_patch_path}`"
        + extra_detectors_block
    )


def _render_required_outcome(
    *,
    pr_url: str,
    spec: Any,
    bugspec_paths: BugspecPaths,
    fork_clone_dir: pathlib.Path | None,
) -> str:
    branch = getattr(spec, "branch", "<branch>")
    fork = str(fork_clone_dir) if fork_clone_dir else "<fork.clone_dir>"
    return (
        "## Required outcome\n"
        f"The PR's branch is already open at {pr_url}. To fix:\n\n"
        "**Option A — fix in-place and force-push (fastest)**:\n"
        f"1. cd {fork}\n"
        f"2. git checkout {branch}\n"
        "3. Run the suggested fix commands above\n"
        "4. git diff (verify changes are formatting-only, no behavioral "
        "change)\n"
        "5. git commit -a --amend --no-edit\n"
        f"6. git push -f origin {branch}\n\n"
        "**Option B — fix patch source and re-run bugspec (cleaner "
        "history)**:\n"
        f"1. Edit {bugspec_paths.red_patch_path} (and/or the green "
        "patches under the same directory)\n"
        f"2. bugspec abort {bugspec_paths.spec_path}\n"
        f"3. bugspec process {bugspec_paths.spec_path}\n"
        f"4. bugspec process {bugspec_paths.spec_path}  # pass 2"
    )


def _render_file_locations(bugspec_paths: BugspecPaths) -> str:
    fork = bugspec_paths.fork_clone_dir or "(not configured)"
    return (
        "## File locations\n"
        f"- Bugspec spec:    {bugspec_paths.spec_path}\n"
        f"- Red patch:       {bugspec_paths.red_patch_path}\n"
        + "\n".join(
            f"- Green patch {i + 1}:   {p}"
            for i, p in enumerate(bugspec_paths.green_patch_paths)
        )
        + f"\n- Fork clone:      {fork}\n"
        f"- This package:    {bugspec_paths.log_dir} / "
        f"{fix_prompt_filename()}"
    )


__all__ = [
    "BugspecPaths",
    "CheckSummary",
    "TargetRepoContext",
    "fix_prompt_filename",
    "render_fix_prompt",
]
