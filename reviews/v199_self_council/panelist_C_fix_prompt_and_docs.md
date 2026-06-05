# Panelist C — Fix Prompt + Post-Pass-2 Message + Docs

Repo: `~/Documents/QPB/repos/bugspec/` at HEAD `175fdea` (squashed v0.3.1 on `main`, not yet pushed).
Test suite: `411 passed in 13.84s` against the panel-C scope (see Section 6).

## 1. Charter recap

Verify the operator-facing UX is clear and useful: fix-prompt structure, synthetic-scenario AI-actionability, post-pass-2 banner, README/AGENTS/DEVELOPMENT_CONTEXT/TOOLKIT accuracy, and `bugspec check --help` cleanliness.

## 2. Fix-prompt structural verdict

Section-presence audit (instruction 199 § Deliverable 4 vs. live render of `bugspec/fix_prompt.py`).

| Instruction section | Present? | Renderer source | Notes |
|---|---|---|---|
| `# CI Fix Prompt — <bug_id>` header | YES | `_render_header` (`fix_prompt.py:196-202`) | Includes `Generated <iso>` + `PR:` lines per spec. |
| `## Goal` block | YES | `_render_goal_block` (`fix_prompt.py:205-213`) | Wording matches instruction prose verbatim. |
| `## Context — the bug` | YES | `_render_bug_context` (`fix_prompt.py:216-244`) | bug_id + title + spec YAML + red patch + green patches + PR body. |
| `### Spec` | YES | embedded in `_render_bug_context` | Full spec file dumped in `yaml` fence. |
| `### Red patch (regression test)` | YES | embedded | `diff` fence. |
| `### Green patch N (fix)` | YES | embedded (loops over `green_patch_paths`) | Numbered when >1 patch — slight wording variation from the instruction's bare "Green patch", but legible. (NIT below.) |
| `### PR body (as submitted)` | YES | embedded | Falls back to `(pr_body file not found)` when missing. |
| `## Context — target repo conventions` | YES | `_render_target_repo_context` (`fix_prompt.py:247-282`) | Target / default branch / local fork lines all present. |
| `### CONTRIBUTING.md (excerpt)` | YES | embedded | "Not found in repo root" fallback wording matches instruction. |
| `### Detected style enforcers` | YES | embedded | Comma-joined; `(none detected by bugspec)` fallback. |
| `### Repo style config snippets` | YES | embedded | Per-file fenced block; `(no style config snippets fetched)` fallback. |
| `## CI status — <N> checks` table | YES | `_render_ci_status` (`fix_prompt.py:285-296`) | Markdown table: Check / State / Conclusion / Run URL. Instruction also mentioned "elapsed" — that column is **absent** (NIT-1). |
| `## Failure analyses` heading | YES | `_render_failure_analyses` (`fix_prompt.py:299-328`) | Iterates `c.conclusion == "failure"` checks. |
| `### Failure N: <check_name>` + Run URL | YES | `_render_one_failure` (`fix_prompt.py:331-390`) | |
| `**Detected pattern**` / `**Rationale**` | YES | embedded | |
| `**Affected files**` bulleted list | YES | embedded | `- (none extracted)` fallback. |
| `**Violation excerpt (from CI log)**` fenced block | YES | embedded | Capped at 3000 chars to keep package readable. |
| `**Suggested fix command**` fenced `zsh` block | YES | embedded | `cd <fork>` line + the substituted command. |
| Suggested-fix rationale paragraph | YES | embedded | Detector's `suggested_fix_rationale` field. |
| "After the fix, update the patch source" callout | YES | embedded | Points at `bugspec_paths.red_patch_path`. Note: only the red patch is referenced; green patches are not enumerated here (NIT-2). |
| Fallback "No specific failure pattern detected by bugspec" | YES | `_render_one_failure` (lines 344-354) | Last 200 lines per instruction §Fallback. |
| `## Required outcome` — Option A + Option B | YES | `_render_required_outcome` (`fix_prompt.py:393-420`) | Both paths spelled out with copy-pasteable steps. |
| `## File locations` | YES | `_render_file_locations` (`fix_prompt.py:423-436`) | All five lines present (spec, red, green N, fork, this package). |

**Structural verdict: every required section is present.** Two minor wording / column gaps captured as NITs below.

## 3. Synthetic-scenario walkthrough

I composed a `ParsedFailure` for a spotless violation on `gson/src/test/java/com/google/gson/regression/Bug001RegressionTest.java` (the exact path in `tests/fixtures/detectors/spotless_failure_1.txt`), built a duck-typed `_FakeSpec` mirroring BUG-001's profile + vars, ran `run_all_detectors(log)` on the fixture, and called `render_fix_prompt(...)`. The detector fired (`spotless`, confidence `high`), one affected-file extracted, and the rendered package is ~9KB. Highlights as actually produced:

- **What's wrong** — clearly stated:
  > **Detected pattern**: spotless (confidence: high)
  > **Rationale**: Spotless reports the file(s) do not match the project's configured formatter (commonly google-java-format).
  > **Affected files**:
  > - gson/src/test/java/com/google/gson/regression/Bug001RegressionTest.java
- **Violation excerpt** — 30 lines of the actual `[ERROR]` block with the single-line try-catch `-`/`+` diff inline. A fresh assistant can read the `+` lines and see *exactly* what google-java-format expects (multi-line try-catch + brace placement).
- **Source location** — three independent pointers: (a) the `Red patch (regression test)` diff fenced inline so the assistant doesn't need filesystem access, (b) the `After the fix, update the patch source in bugspec` callout citing the absolute red-patch path, (c) the `## File locations` section repeating all paths.
- **Command to run** — copy-pasteable, with profile vars resolved:
  > ```zsh
  > cd /home/me/gson-fork
  > mvn -pl gson spotless:apply
  > ```
  `{module}` was substituted to `gson` from `spec.vars["module"]` (verified by `test_substitute_vars_in_suggested_fix`).
- **Two recovery paths** — Option A (amend + force-push) and Option B (edit patch source + abort/re-process) both numbered and copy-pasteable, with the actual branch name (`bugspec/bug-001-jsontreewriter-bigdecimal-overflow`) and spec path substituted in.

**Assessment: a fresh AI assistant given ONLY this markdown can (a) understand what's wrong** (spotless / google-java-format violation, specific lines shown in the unified diff), **(b) know where the source patch lives** (absolute path in two sections), **(c) know what command to run to auto-fix** (`mvn -pl gson spotless:apply`, with rationale) AND has a self-contained alternative path (Option A vs B). The package is AI-actionable.

One small caveat: the assistant only sees the *path* to the red patch, not its *contents-after-the-fix*. For pure-style fixes (this scenario), this is fine — `mvn spotless:apply` will rewrite it. For semantic fixes (a future scenario), the assistant would also need to know what shape to write. But that's not what this Deliverable claims to handle, and the fix-prompt prose correctly emphasizes "Most failures here are style / format / lint issues, not behavioral changes."

## 4. Post-pass-2 message verdict

Rendered live via `Progress.post_pass2_ci_check_message(target_owner='google', target_repo='gson', spec_path='examples/gson_bugs/specs/001-BUG-001.yaml')` (`progress.py:493-566`). Output:

```
=============================================================================

Most upstream projects run CI checks on pull requests — style/format checks,
build matrix tests, linters, security scans. For google/gson,
typical CI runtime is a few minutes.

To watch CI status as it runs (recommended):

   bugspec check examples/gson_bugs/specs/001-BUG-001.yaml --watch

To check status once without watching:

   bugspec check examples/gson_bugs/specs/001-BUG-001.yaml

If any check fails, bugspec check generates a self-contained fix-prompt package
you can hand to Claude Code, Cursor, Codex, Aider, or any other AI assistant.
The package includes the spec, the patches, the PR body, the target repo's
contributing/style conventions, the CI failure logs, and detected failure
patterns with suggested fix commands.

=============================================================================
```

- Wording matches instruction §"Post-pass-2 message" almost verbatim (one small reflow: instruction's `For <target_owner>/<target_repo>,` is on the same physical line as `linters, security scans.` — live output splits across two lines because of terminal width. Semantically identical.)
- The `bugspec check <spec_path> --watch` and `bugspec check <spec_path>` lines are **copy-pasteable verbatim** — `spec_path` is passed through unchanged (no `pathlib` normalization), confirmed by `cli.py:170` calling `progress.post_pass2_ci_check_message(spec_path=spec_path)` directly. If the operator typed `bugspec process examples/gson_bugs/specs/001-BUG-001.yaml`, the suggested command in the banner is `bugspec check examples/gson_bugs/specs/001-BUG-001.yaml --watch` — exactly what they'd want to paste back. Pass.
- The banner is only emitted on `result.status == "SHIPPED" and pr_url` (`cli.py:167`), so a pass-2 failure correctly suppresses the "go run check" advice. Good.

**Post-pass-2 verdict: clean, copy-pasteable, conditional on success. Ship.**

## 5. Docs verdict

Per-doc accuracy table (against the code at HEAD `175fdea`).

| Doc | Accurate? | Spot-checks |
|---|---|---|
| `README.md` § "Working with CI failures (v0.3.1)" (lines 120-149) | YES | (a) `--watch` polls "every 30 seconds (configurable with `--interval`)" — matches `cli.py:537` `--interval default=30`. (b) "or `--timeout` (default 30 min) elapses" — matches `cli.py:544` `default=1800`. (c) "20-detector failure registry" — matches `ALL_DETECTORS` length in `bugspec/detectors/__init__.py` (verified via the registry-count test). (d) Output path pattern `ci_fix_prompt_<iso_ts>.md` — matches `fix_prompt_filename()` (`fix_prompt.py:110-112`). (e) Exit codes `0/1/2` — matches `cli.py:556-558` docstring + `ci_check.PollResult.exit_code()` semantics. |
| `README.md` § "Pre-test commands (v0.3.1)" (lines 105-118) | YES | YAML fragment compiles + matches the BUG-001 spec lines 27-28. The `[10/15]` step number matches the inserted `pre_test_check` slot. SKIPPED wording ("(no pre_test_command configured)") matches `progress.py:491`. |
| `README.md` § "Quick start" (lines 14-45) | YES | Includes the new line `bugspec check examples/gson_bugs/specs/001-BUG-001.yaml --watch` (line 41) after the pass-2 line — consistent with the workflow narrative. |
| `README.md` § "How the workflow runs" (lines 152-183) | YES | Pass 1 listed as steps 1-15 with step 10 = `Pre-test check` annotated `(v0.3.1, SKIPPED when not configured)`. Pass 2 listed as steps 16-18. Matches `cli.py:99` (`total_steps=15`) and `workflow.py` step numbering. |
| `README.md` § "Subcommands" (lines 307-314) | YES | All six verbs listed including `check <spec>` with the three flags. |
| `AGENTS.md` § "Standing conventions" (lines 67-74) | YES | Adds two new bullets for `pre_test_command` and `bugspec check`. Correctly describes pre-test as "step 10 of pass 1" and the fix-prompt package as "self-contained" handed to "any AI coding assistant." |
| `AGENTS.md` substrate bullet (line 74) | YES | Claims "Preserved through v0.2.0, v0.3.0, and v0.3.1" — consistent with `subprocess_runner.py` having no v0.3.1 changes (Panelist B's substrate check is the authoritative source). |
| `ai_context/DEVELOPMENT_CONTEXT.md` v0.3.1 entry (line 18) | YES | All four claims verified: (a) `pre_test_command` as step 10 ✓ (b) pass 1 grew 14→15, pass 2 = 16-18 ✓ (c) new `bugspec check` subcommand with `--watch` ✓ (d) 20-detector list — all 20 names match `ALL_DETECTORS` import block ✓ |
| `ai_context/TOOLKIT.md` "Adding a new failure detector (v0.3.1)" (lines 68-80) | YES | Seven-step guide is procedurally accurate: file location, ABC + `trigger_patterns` + `parse()`, confidence convention, fixture-pair (`_failure_1.txt` + `_failure_2.txt` + `_unrelated.txt`), register in `ALL_DETECTORS`, unit test in `tests/detectors/`. Mentions `conftest.py::find_parsed` and `test_registry_has_20_detectors` — both present in `tests/detectors/`. |
| `ai_context/TOOLKIT.md` coverage-floor table (lines 27-41) | YES | New rows for `ci_check.py` (≥80%), `fix_prompt.py` (≥80%), `detectors/__init__.py` (≥90%), `detectors/*.py` (≥75%) match instruction §Coverage floors. |

**Docs verdict: ship-grade across all four files.** No factual drift between docs and code.

## 6. `--help` output sample

```
$ bugspec --help
Usage: bugspec [OPTIONS] COMMAND [ARGS]...

  Automate the file-an-upstream-PR workflow from a YAML bug spec.

Options:
  --version  Show the version and exit.
  --help     Show this message and exit.

Commands:
  abort        Delete the local branch and mark outcome ABORTED.
  check        Query the PR's CI checks; on failure write a fix-prompt...
  process      Process a single spec end-to-end (two-pass).
  process-dir  Process every spec in <dir>/specs/ in alphabetical order.
  show         Show the RESOLVED spec with per-field provenance annotations.
  validate     Validate spec schema + artifact file existence for 1+ paths.

$ bugspec check --help
Usage: bugspec check [OPTIONS] SPEC_PATH

  Query the PR's CI checks; on failure write a fix-prompt package.

  Exit codes: 0 = all checks success, 1 = any failure, 2 = any
  pending/running. SIGINT in --watch mode exits 130.

Options:
  --watch             Poll until all checks reach a terminal state (or
                      --timeout).
  --interval INTEGER  Seconds between polls in --watch mode.  [default: 30]
  --timeout INTEGER   Max total wait time for --watch (seconds).  [default:
                      1800]
  --help              Show this message and exit.

$ bugspec --version
bugspec, version 0.3.1
```

All three of the documented flags (`--watch`, `--interval`, `--timeout`) appear with their documented defaults (30s, 1800s). The summary line is clean. The exit-code legend (0 / 1 / 2 / 130) is embedded in the help text — operator doesn't need to consult the README to interpret a nonzero exit. **`--help` is clean.**

## 7. Per-finding narrative

### Build-agent Issue 1 — annotated tree omits pre-test row when no `pre_test_command` is configured

**My judgment: the omission is the right call. No concern.**

- The tree's purpose is to surface log-file evidence per test step. When no `pre_test_command` is configured, there *is no log file* (`step10.pre-test-check.stdout.log` never gets written by the workflow — `workflow.py:723-733` records the SKIPPED step but does not invoke `runner.run`, so no log files exist). Emitting a row that points at non-existent files would be more confusing than helpful.
- The operator already saw `[10/15] pre_test_check ......... SKIPPED (no pre_test_command configured)` during pass-1 execution (`progress.py:486-491`). The tree doesn't need to re-state it.
- The current behavior (`evidence.py:144`) is gated by `spec.effective_pre_test_command() is not None`. This is the principled gate: render only when there's something to render.
- Cross-check: the green-test row and red-test row are *always* emitted because those steps always run; the pre-test row is conditional because that step is conditional. Consistent with the rest of the tree's logic.

No surprise risk that I can identify. If an operator wonders "where's pre_test_check status?", the answer is in their pass-1 stdout (the step-marker line) and in `outcome.yaml.pass1.steps_executed` (where the SKIPPED entry is recorded with `halt_reason: "no pre_test_command configured"`). Tree omission is the cleaner UX.

### Build-agent Issue 2 — `halt_step` stored as `"10.pre_test_check"` (not bare `"pre_test_check"`)

**My judgment: no operator-visible surprise. Acceptable.**

This was flagged for Panelist A's schema judgment, but here's the UX angle:

The prefixed form surfaces in two places:

1. `outcome.yaml.pass1.halt_step` — programmatic; consumers read it. Format `"10.pre_test_check"` matches the existing convention (`outcome.py:134-137` comment block confirms this is intentional: *"following the existing `<n>.<step_name>` convention so consumers (bugspec check, halt_explanation, etc.) see a consistent shape"*). Other halt-step values in the codebase (e.g. `"11.red_test"`, `"14.green_test"`) use the same shape, so this is consistent, not surprising.
2. CLI `halt_explanation` output. I rendered it live:
   ```
   Detected: previous pass 1 halted at 10.pre_test_check.
      pre_test_check failed (exit=1)
      See: examples/gson_bugs/specs/logs/BUG-001/step10.pre-test-check.stdout.log
   ```
   The numeric prefix gives the operator a step-number anchor that ties directly back to the `[10/15] pre_test_check ......... FAILED` line they just saw in pass-1 output. That's *helpful* context, not noise.

The instruction prose suggests `"pre_test_check"` bare (line 93), but the file-by-file table in the instruction (line 547) only says "On pre_test_check failure, write outcome.yaml with `halt_step: pre_test_check`" — ambiguous, since the existing convention uses prefixed names. The build agent's choice of `"10.pre_test_check"` preserves existing structure. Not a UX problem.

If Panelist A wants strict adherence to the instruction's bare-name suggestion, that's a one-line fix in `outcome.py` (strip the `<n>.` prefix before writing). But from the operator-UX angle, the prefixed form is mildly better, not worse.

## 8. NITs (clearly labeled)

1. **NIT — CI status table has no "elapsed" column.** Instruction §Deliverable 4 markdown structure says `<rendered table: name | status | conclusion | elapsed | run URL>` but `_render_ci_status` (`fix_prompt.py:289`) emits `| Check | State | Conclusion | Run URL |` — four columns, no elapsed. The `CheckSummary` dataclass even has an `elapsed: str = ""` field (`fix_prompt.py:62`) but it's never read by the renderer. Either drop the field from the dataclass for tidiness, or wire it into the table. Low-impact; the run URL is the primary actionable link.

2. **NIT — "After the fix, update the patch source" callout only references the red patch.** `_render_one_failure` (`fix_prompt.py:387-388`) prints `- \`{bugspec_paths.red_patch_path}\`` but if the violation is in a green patch (e.g. spotless flagged the fix file, not the regression test), the operator needs to edit a different patch source. Suggest iterating `bugspec_paths.red_patch_path` + `green_patch_paths` here. (For the BUG-001 scenario this is fine because the spotless violation that drove instruction 199 was in the regression-test patch, but it's not always the red patch.)

3. **NIT — `_iso_timestamp_for_filename()` is called twice with slight clock drift.** `cli.py:643` calls `fix_prompt_filename()` to get the on-disk filename; `fix_prompt.py:434` (inside `_render_file_locations`) calls `fix_prompt_filename()` *again* to print "This package:" inside the markdown. If the two calls land in different seconds (rare but possible at second-boundary), the printed-inside-markdown filename will not match the actual on-disk filename. Suggest passing the resolved filename through to the renderer instead of re-deriving it. Cosmetic; the discrepancy would be ≤1 second.

4. **NIT — minor wording drift, "Most upstream projects run CI checks ... For <owner>/<repo>,".** Instruction has the `For <target_owner>/<target_repo>,` on the same logical line as `linters, security scans.`; `progress.py:516-521` splits it across two `console.print` calls. The rendered output is fine, but a tiny readability gain if the two pieces were joined. Cosmetic.

5. **NIT — `bugspec --help` Commands list ellipsizes `check`'s summary.** Click truncates `Query the PR's CI checks; on failure write a fix-prompt package.` to `Query the PR's CI checks; on failure write a fix-prompt...` because the full one-line summary exceeds Click's default width. Either shorten the docstring or accept the ellipsis. Cosmetic.

6. **NIT — README `Working with CI failures` "20-detector failure registry" repeats a partial list ("Spotless, Prettier, ESLint, black, ruff, pytest, JUnit, etc.").** That's 7 named, 13 implied by "etc." Comparing against `DEVELOPMENT_CONTEXT.md` v0.3.1 entry which names all 20, the README is intentionally summary-form — fine, but consider linking to the full list for operators who want to know what's covered.

## 9. Final block

```
VERDICT: SHIP
```

Reasoning: every Deliverable-4 section is rendered with the documented structure; the synthetic spotless-on-Bug001 scenario produces an AI-actionable package (a fresh assistant can identify the violation, locate the patch, and run the auto-fix command); the post-pass-2 banner emits copy-pasteable `bugspec check` lines conditional on `SHIPPED + pr_url`; all four docs (README, AGENTS, DEVELOPMENT_CONTEXT, TOOLKIT) are accurate against the code; `--help` for both `bugspec` and `bugspec check` is clean and includes the documented flags + defaults + exit-code legend; the 411-test suite passes. Both build-agent flagged judgment calls (annotated-tree pre-test row omission; `"10.pre_test_check"` prefixed halt_step value) read as the right calls for UX-facing operator behavior. The six NITs above are cosmetic / low-impact and do not block the release.
