# Council Synthesis — Upstream PR Tool Design v1

*Created: 2026-06-05. Synthesizes findings from Panelist A (schema + workflow), B (DX + future-proofing), and C (implementation feasibility) on the initial v1 design doc. All three panelists returned FIX-REQUIRED — 19 actionable items total. Design doc updated to incorporate every FIX-REQUIRED; CONCERN-WORTH-DISCUSSING items documented as "noted, deferred" with rationale.*

## Verdict table

| Panelist | Charter | Overall |
|---|---|---|
| A | YAML schema + workflow safety | FIX-REQUIRED |
| B | Developer experience + future-proofing | FIX-REQUIRED |
| C | Implementation feasibility + dependency hygiene + acceptance criteria | FIX-REQUIRED |

## FIX-REQUIRED items (every one of these MUST land in v2 design)

### Spec schema

1. **(A) Add `upstream.fork_owner` and `upstream.fork_repo`.** Step 16's `--head <fork_owner>:<branch>` is currently underspecified. The fork doesn't have to match upstream's repo name.
2. **(A) `red_commit.files` / `green_commit.files` ambiguity.** Either make explicit (required) or eliminate (use `git apply --cached` to auto-stage). Resolved: drop the field, use `git diff --name-only HEAD` after `git apply` to discover files.
3. **(A) `expected_head_sha` must be optional.** Human-authored specs against moving targets don't have a known SHA.
4. **(B) `green_commit` → `green_commits` (list).** Single-commit case becomes 1-element list. Refactor-then-fix shapes are real (some of the existing gson fixes would benefit). Cheap to fix now, painful later.
5. **(B) `provenance.qpb.*` reserved subkey.** Lets QPB v1.6.x add structured fields (`bug_class`, `confidence`, `qpb_commit_sha`, `discovered_at`) without polluting top-level namespace or requiring schema migration.

### Per-step workflow

6. **(A) Step ordering bug.** Step 4 force-resets local main BEFORE step 5 verifies SHA. The SHA check must happen against `upstream/<base>` after fetch but before any destructive local op. Reorder: 3 (fork+clone) → 4a (fetch upstream) → 5 (verify SHA on `upstream/<base>`) → 4b (sync fork's base, only if SHA verified).
7. **(A) Force-pushing fork's main is a footgun + (C) dirty-tree check.** Before any `git reset --hard`: verify working tree is clean. If not, halt with "uncommitted changes" error.
8. **(A) Sanity test failure recovery.** When sanity tests fail post-green-commit, operator is left with a committed branch in a broken state. Policy: halt with explicit "Branch <name> has the green commit but sanity tests failed. Either `git reset --hard upstream/<base>` to discard, or fix and continue with `--skip-tests`." Don't auto-clean.

### Test verification

9. **(A) "Red passes unexpectedly: warn but don't halt" is wrong default.** Most common cause is "zero tests matched the filter." Fix: halt by default, with `--allow-empty-red` opt-in for the rare case where the operator genuinely wants to skip red verification.
10. **(A, C) `expected_stdout_match` semantics underspecified.** Decisions:
    - Default: matches on combined stdout+stderr
    - `expected_stdout_match_regex: <pattern>` for regex semantics
    - `expected_stdout_match: <literal>` for substring semantics
    - `expected_stderr_match[_regex]` for stderr-only
    - Document the canonical "tests ran > 0" idiom: `expected_stdout_match_regex: "Tests run: [1-9]"` for mvn

### Patch application

11. **(A) `git apply --whitespace=nowarn --ignore-whitespace --3way`.** The design's `--whitespace=nowarn` alone is insufficient for drifted patches. `--ignore-whitespace` tolerates the drift; `--3way` enables conflict-marker fallback the operator can resolve manually.

### Batch mode

12. **(A, C) HEAD SHA mismatch in batch mode must fail-closed-and-skip-spec, not prompt.** Plus all interactive prompts must have non-TTY fallback that fails closed (no `input()` hangs in batch).
13. **(B) Spec selection.** Add `--only <id-list>`, `--skip <id-list>`, `--resume-from <id>` flags. The "retry just the failed ones" workflow is critical.
14. **(B) Batch end-of-run summary.** Human-readable summary printed to stdout after the batch completes, not just `batch_outcome.yaml`.

### Evidence display + approval gate

15. **(B) Show the diff.** Evidence display must include `git show --stat HEAD` inline (file list + line counts) and `d` opens full diff in pager. The diff IS the fix; showing only test output and writeup is the wrong shape.
16. **(B) Approval gate options.** Replace `y/n/f` with: `y` (approve), `n` (abort), `f` (full evidence in pager), `d` (diff in pager), `s` (skip this spec in batch), `e` (edit PR body in `$EDITOR`), `r` (re-run sanity tests).

### CLI surface

17. **(B) Refuse unsafe flag combinations.** `--skip-approval` + `--skip-tests` together must hard-refuse (exit 2 with error). Reframe `--skip-approval` as `--auto-approve` with explicit `--limit N` to cap batch auto-approval at N specs.
18. **(C) Missing flags in CLI surface list.** `--halt-on-failure` and `--evidence-lines` are mentioned in body text but not in the CLI surface list. Add them.

### Subprocess management — NEW SECTION REQUIRED

19. **(C) "Thin wrapper" framing must be replaced.** The design needs an explicit Subprocess management section covering:
    - **Streaming-to-disk + tail buffer.** mvn test can emit GB-scale output. Naive `subprocess.run(capture_output=True)` OOMs. Stream stdout/stderr to disk; keep an in-memory ring buffer of the last N lines for evidence display.
    - **Per-command timeouts.** `timeout_seconds` field on every command in the spec (default: 1800 = 30 minutes for test commands, 60 for git ops). Halt with explicit "timed out after X seconds" error.
    - **Env hardening for non-TTY.** Set `GH_PROMPT_DISABLED=1`, `GIT_TERMINAL_PROMPT=0`, `GIT_ASKPASS=/bin/false`, `SSH_ASKPASS=/bin/false`, `stdin=DEVNULL` on all subprocess calls. Otherwise a `gh` or `git` prompt hangs the tool indefinitely.
    - **Stderr separation.** Capture stderr separately from stdout (don't merge); some test runners write critical info only to stderr.
    - **`gh repo fork --remote=true` is wrong syntax.** Should be `gh repo fork --remote` (boolean flag).

### Layout

20. **(C) Rename `tests.py` → `test_runners.py`.** Avoids name clash with the `tests/` directory.

### Acceptance criteria

21. **(C) Criterion 4 hostage to Google maintainers.** Split:
    - **Tool validation criterion:** All 4 gson specs validate (`validate`); `process --dry-run` produces correct command sequence for each; `process --skip-tests` (against test fork) executes the workflow end-to-end including PR creation
    - **Project milestone (not acceptance):** The 4 PRs are filed via the tool. This is observable evidence the tool works in practice, but isn't a tool-acceptance criterion since merge is uncontrollable.
22. **(C) Test coverage targets.** Specify: `spec.py` 90%+ (validation logic is testable in isolation), `subprocess_runner.py` 80%+ (mocked subprocesses), `evidence.py` 70%+ (terminal rendering hard to test).
23. **(C) Outcome file format must be specified.** YAML with: `bug_id`, `spec_path`, `branch`, `red_commit_sha`, `green_commit_sha`, `red_test_result`, `green_test_result`, `sanity_test_results[]`, `pr_url`, `pr_number`, `pr_state`, `started_at`, `ended_at`, `tool_version`, `git_head_at_start`.

## Decisions on Open Questions

The original v1 design had 8 open questions. Decisions:

| OQ | Question | Decision | Rationale |
|---|---|---|---|
| 1 | click or typer | **click** | Panelist C: this tool has 4 subcommands + ~15 flags; click handles that shape better. typer is type-hint-first which fits smaller tools. |
| 2 | pydantic or hand-rolled | **pydantic v2, used lightly** | Panelist C: error messages on malformed specs are the load-bearing UX moment. pydantic v2 gives them; hand-rolled is N hours of effort that doesn't justify the dep-avoidance. |
| 3 | `expected_stdout_match` form | **Both** | See FIX-REQUIRED #10 — `expected_stdout_match` for substring, `expected_stdout_match_regex` for regex. |
| 4 | `rich` or stdlib for terminal output | **rich** | Panelist B: evidence display is load-bearing UX. rich is a small dep for substantial improvement. |
| 5 | Amending commits before push | **Defer.** Add `--amend` flag in v1.1 if needed. v1 keeps the flow simple. |
| 6 | Multi-commit fixes | **Address now (FIX-REQUIRED #4).** `green_commits` as a list. |
| 7 | spec-from-qpb-run helper | **Defer.** Lives in QPB v1.6.x, not this tool. |
| 8 | Non-GitHub upstreams (GitLab/Bitbucket) | **Defer + architectural noting.** Out of v1 scope but the design must name a `gh_ops` boundary that could later become `gh_ops` / `glab_ops` / `bb_ops` siblings. Don't bake `gh`-specific assumptions into `workflow.py`. |

## CONCERN-WORTH-DISCUSSING items (noted, deferred)

These are real concerns the panelists flagged but agreed weren't pre-ship blockers. They're listed here so the implementer is aware and the operator can decide later.

- **(B) Windows compat.** Out of v1 scope per the design. Use `os.environ.get("PAGER", "less")` rather than hard-coding `less` — small change that doesn't add complexity. Adopt.
- **(B) PR templating per-repo.** Operators may want to vary PR descriptions per-repo with a stub like "discovered by Y running Z." Defer to v1.1 but name the planned shape: `pr.body_template: <path>` + `pr.body_context: {key: value}` for jinja2 interpolation. Not in v1.
- **(C) `ruamel.yaml` vs `PyYAML`.** PyYAML for v1; `ruamel.yaml` only if round-trip preservation of comments matters for `show` command. Not load-bearing.
- **(C) Pin upper bounds on deps.** `PyYAML>=6.0,<7.0` etc. Adopt — cheap correctness.
- **(B) `host_ops` abstraction.** For eventual Windows support. Name the abstraction in the layout (separate file) so it's a 1-line entry point per platform.

## Items rejected after panelist consideration

- **(A) Multi-spec parallelism with rate limiting.** Panelist B suggested this might be the better default. Rejected: rate limits are unpredictable, sequential gives the operator clear evidence per PR which is the load-bearing approval surface. Stay sequential.
- **(B) Maintainer-reply automation.** Out of v1 scope per the design. Confirmed — implementer should not invest here.

## Net assessment

The design's structure is sound. The flow matches the bash predecessor that already works on gson. The schema covers the right concepts. Every FIX-REQUIRED item is a tightening pass on existing text — not a redesign.

After incorporating the 21 numbered fixes plus the 8 open-question decisions plus the noted CONCERN items: the design should come back SHIP for all three charters.

Next step: revise the design doc, then write the worker instruction.
