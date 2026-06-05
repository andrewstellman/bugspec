# bugspec — Development Context

Project context, version history, active decisions, and what's deliberately out of scope. Read this after [`AGENTS.md`](../AGENTS.md) and before touching code.

## Origin

`bugspec` was extracted from the [Quality Playbook](https://github.com/andrewstellman/quality-playbook) project on **2026-06-05** during the QPB cowork session that closed QPB instruction 196. Before 196, the codebase lived inside QPB under `AI-Driven Development/Upstream PR Tool/`; 196 split it out into its own repo (`andrewstellman/bugspec`) so it could be installed and evolved independently of QPB. QPB v1.6.x will emit bugspec YAML files directly as a post-Phase-6 step — that integration is the upstream consumer that justifies the split.

The standard + reference CLI design predate the rename: design v1 was authored inside QPB; design v2 incorporated Council feedback during the v0.1.0 build. The repo's git history starts at `5044f67` (initial bugspec v0.1.0 commit, post-rename from "Upstream PR Tool").

## Version history

| Version | Highlights |
|---|---|
| **v0.1.0** | Initial build. 17-step linear workflow. In-process approval gate (operator typed `y` after sanity tests, before push). YAML spec format with explicit per-step `command:` / `expected_exit:` / `expected_stdout_match_regex:` fields. Council-reviewed (Protocol 1, three panelists, all FIX-REQUIRED in pass 1, all SHIP after 21 numbered fixes). |
| **v0.2.0** | **Two-pass redesign.** Split the 17-step workflow into pass 1 (steps 1–14, ends with the annotated log tree) + pass 2 (steps 15–17, push + open PR). Replaced the in-process approval prompt with the **annotated log tree** (Rich-rendered): one row per stdout/stderr file with verdict + matched-line evidence inline. The act of re-running `bugspec process` IS the approval — no prompts. CLI cut to 5 verbs (`process`, `process-dir`, `abort`, `validate`, `show`) and 2 flags (`--dry-run`, `--force`). State machine added: `FRESH` / `PASS1_COMPLETE` / `PASS1_HALTED` / `BRANCH_MISMATCH` / `ABORTED`. Self-Council artifacts in `reviews/v197_self_council/`. |
| **v0.3.0** | **Profiles + AI context docs.** Convention-over-configuration profile system with 10 built-in profiles (maven, pytest, jest, go-test, cargo-test, dotnet-{xunit,nunit,mstest}, rspec, sbt). Specs declare `profile: maven` + a `vars` block; the tool fills in command + regex + exit + timeout defaults from the profile. Per-field override at any layer (explicit > local vars > top-level vars > profile default). `bugspec show` now prints the resolved spec with `← from profile` provenance annotations. UX polish: empty log files render `(empty)`; steps with no `expected_stdout_match_regex` show a `⚠ (exit-only)` warning in both the annotated tree and the verdict banner. `AGENTS.md` + `ai_context/DEVELOPMENT_CONTEXT.md` + `ai_context/TOOLKIT.md` added for agent / maintainer orientation. BUG-001 spec migrated to `profile: maven` as the worked example. Backwards-compatible: v0.2.0 specs without a `profile` field continue to work unchanged. |
| **v0.3.1** | **CI failure recovery + pre-test hooks.** `pre_test_command` spec field catches style/format violations before pass 1 ships — runs between `apply_red_patch` and `red_test` as the new step 10; halts with a copy-pasteable `pre_test_suggested_fix` message on failure. Pass 1 grows from 14 → 15 steps; pass 2 shifts to 16–18. New `bugspec check <spec>` subcommand (with `--watch`) queries `gh pr checks` for the open PR; on any failure it runs a 20-detector failure registry (spotless, checkstyle, prettier, eslint, black, ruff, flake8, gofmt, rubocop, dotnet-format, scalafmt, cargo fmt, junit, pytest, jest, go test, cargo test, rspec, xunit, javac) across the captured logs and generates a self-contained markdown fix-prompt package (`ci_fix_prompt_<ts>.md`) the operator can hand to any AI coding assistant. CLI grows from 5 → 6 verbs. Post-pass-2 message points to `bugspec check --watch` for copy-paste. BUG-001 spec + regression-test patch migrated to be spotless-compliant from the start. Substrate (`subprocess_runner.py`) byte-frozen for 4th consecutive release. Backwards-compatible: v0.3.0 specs without `pre_test_command` keep working unchanged. |

## Active decisions log

- **Two-pass over in-process approval.** v0.1.0 prompted the operator mid-run after the sanity tests (synchronous `input()`). v0.2.0 replaced the prompt with the annotated log tree at end-of-pass-1 + re-run-to-approve. Rationale: the in-process prompt forced the operator to commit while the terminal was warm; asynchronous inspection (open the log files, scroll, walk away, come back) is more honest. Also: the re-run-to-approve idiom composes cleanly with `--force` (which short-circuits the approval gate but never the test verification).
- **Profiles over per-spec boilerplate.** Pre-v0.3.0, every Maven spec had to repeat 7 fields (command, exit, regex, timeout × red/green/sanity). The BUG-001 spec shipped with a MISSING `expected_stdout_match_regex` on the red step because the author copy-pasted the boilerplate and missed one — and the tool silently let it pass with "exit-only" verification. v0.3.0's profile system pulls the boilerplate into `bugspec/profiles/<runner>.yaml` and makes the per-spec authoring narrow: declare `profile:` + `vars:`, override the diff. The Fix-2b warning in the tree + banner provides a fail-loud signal for any future gap.
- **State detection via SHA equality, not commit-message-string matching.** v0.2.0's state machine compares the recorded `pass1.head_sha` against the live branch HEAD to decide PASS1_COMPLETE vs BRANCH_MISMATCH. An earlier draft tried to match commit messages but that's brittle (operator amends, runs `git commit --fixup`, etc.). SHA equality is exact and the operator's `git push --force-with-lease` is the only path to a mismatch — which is the case we want to detect.
- **No in-process editor.** Several v0.2.0 design alternatives proposed launching `$EDITOR` on the spec mid-run when something looked wrong. Decision: don't. The operator's own choice of editor + the post-pass-1 edit-and-rerun cycle is simpler. The tool's job is to RUN the spec and report; the operator owns the spec.
- **Substrate immutability.** `bugspec/subprocess_runner.py` (~190 LOC; streams subprocess output to disk with a ring buffer, hardens env, applies timeouts) was Council-verified in v0.1.0 and frozen as of commit `053daaf`. Cross-platform behaviour (macOS / Linux / Windows / git-bash) is delicate and the cost of regressions is high. Changes to that file go through a separate substrate-update protocol with cross-platform verification and an opt-in version bump.

## Out of scope / deferred

These were considered for inclusion and deliberately deferred. Don't build them as part of a normal instruction unless explicitly told to.

- **JSON output mode.** A `--json` flag on `process` would emit structured outcomes for CI consumption. Useful, but the rendered tree + `outcome.yaml` cover the current use cases. Defer until an actual CI integration asks for it.
- **Real-time tail of subprocess output.** The progress markers + post-step logs are sufficient. Animated tails of `mvn` output would push us toward TUI complexity we don't want.
- **Animated spinners.** Same; the progress dots and ticker lines are intentionally simple.
- **PR templating per repo.** Each spec carries its own `pr_body` artifact. No per-repo template lookup.
- **Amend before push.** Pass 2 pushes exactly what pass 1 committed. If the operator wants to amend, they can — and the SHA check will flag BRANCH_MISMATCH so they re-run pass 1 from scratch.
- **`bugspec migrate <spec> --to-profile <name>` helper.** Would auto-rewrite a v0.2.0 explicit-fields spec to a v0.3.0 profile-based spec. The 4 gson specs will be hand-migrated. Defer until there's enough installed-base to justify the tool.
- **User-supplied profile directories.** `--profile-dir` or `~/.config/bugspec/profiles/` would let users add custom profiles. Defer to v0.3.1+ once the public API for `Profile` is settled.
- **Scheduled-poll for upstream PR status.** Pass 2 opens the PR and stops. Don't wait, don't poll. The operator's PR review workflow takes over from there.

## Known polish NITs

- **v0.2.1 B1** — Silently-swallowed `git branch -D` errors. `_force_reset` and `abort_spec` both wrap the `branch_delete` call in `try / except: pass` for "branch already gone" robustness, but the catch is overly broad — a `git`-permission failure would swallow silently. Tracked for a future polish pass.
- **v0.2.1 B2** — `outcome.yaml` location assumption. The state machine assumes `<spec_dir>/<bug_id>.outcome.yaml`; if the operator moves the spec mid-flight, state-detection breaks. Document at the top of `outcome.py` and accept (operators don't move specs mid-flight in practice).
- **v0.3.1 NITs to be added here as identified.**

## Substrate immutability

`bugspec/subprocess_runner.py` is byte-frozen as of commit `053daaf` (the v0.1.0 freeze). Verify at any time with:

```bash
git diff 053daaf -- bugspec/subprocess_runner.py | wc -l
# expected: 0
```

If you need to change it (cross-platform issue, new env-hardening requirement, etc.):

1. Open a discussion / issue first — substrate changes are slow on purpose.
2. Run the full test suite on macOS + Linux + Windows (or document why one platform doesn't apply).
3. Get a Council-of-three review with at least one panelist focused on the substrate change.
4. Bump the minor version (e.g., 0.3.x → 0.4.0) — substrate touches are not bugfix releases.

The byte-equality check is the canonical regression guard. It's not enforced by CI yet (single-developer project as of 2026-06-05) but the v0.3.0 self-Council Protocol 1 (Panelist B's charter) is the manual checkpoint.
