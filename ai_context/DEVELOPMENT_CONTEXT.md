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
| **v0.3.2** | **`bugspec check` field-name fix + evidence-tree polish.** v0.3.1's `bugspec check` was fully broken against the real `gh` CLI: the JSON request used `conclusion` + `detailsUrl`, but the documented `gh pr checks` schema is `bucket` + `link`. The wrong names came from instruction 199, and the v0.3.1 self-Council missed the bug because the test mocks used the SAME wrong names as the production code — three layers agreed with each other while disagreeing with reality. v0.3.2 switches `ci_check.py` to the documented schema, renames `CheckResult.conclusion` → `CheckResult.bucket`, replaces `TERMINAL_CONCLUSIONS` with `TERMINAL_BUCKETS = {pass, fail, cancel, skipping, stale}`, and adds `description` + `event` for richer fix-prompt context. The new Panelist A charter mandates live `gh pr checks` verification against a real PR before signoff — mock-only verification is no longer sufficient for any code path that talks to an external CLI. Cosmetic polish: pre_test_check tree row now renders single `← Pre-test check: OK` / `FAIL` instead of `OK OK` / `FAIL FAILED`; `_file_is_empty` finally honors its whitespace-only docstring contract (most subprocess stderr files end with a single trailing newline and now correctly render `(empty)` in the annotated tree). Substrate (`subprocess_runner.py`) byte-frozen for 5th consecutive release. Backwards-compatible: no spec/CLI surface changes. |

## Active decisions log

- **Two-pass over in-process approval.** v0.1.0 prompted the operator mid-run after the sanity tests (synchronous `input()`). v0.2.0 replaced the prompt with the annotated log tree at end-of-pass-1 + re-run-to-approve. Rationale: the in-process prompt forced the operator to commit while the terminal was warm; asynchronous inspection (open the log files, scroll, walk away, come back) is more honest. Also: the re-run-to-approve idiom composes cleanly with `--force` (which short-circuits the approval gate but never the test verification).
- **Profiles over per-spec boilerplate.** Pre-v0.3.0, every Maven spec had to repeat 7 fields (command, exit, regex, timeout × red/green/sanity). The BUG-001 spec shipped with a MISSING `expected_stdout_match_regex` on the red step because the author copy-pasted the boilerplate and missed one — and the tool silently let it pass with "exit-only" verification. v0.3.0's profile system pulls the boilerplate into `bugspec/profiles/<runner>.yaml` and makes the per-spec authoring narrow: declare `profile:` + `vars:`, override the diff. The Fix-2b warning in the tree + banner provides a fail-loud signal for any future gap.
- **State detection via SHA equality, not commit-message-string matching.** v0.2.0's state machine compares the recorded `pass1.head_sha` against the live branch HEAD to decide PASS1_COMPLETE vs BRANCH_MISMATCH. An earlier draft tried to match commit messages but that's brittle (operator amends, runs `git commit --fixup`, etc.). SHA equality is exact and the operator's `git push --force-with-lease` is the only path to a mismatch — which is the case we want to detect.
- **No in-process editor.** Several v0.2.0 design alternatives proposed launching `$EDITOR` on the spec mid-run when something looked wrong. Decision: don't. The operator's own choice of editor + the post-pass-1 edit-and-rerun cycle is simpler. The tool's job is to RUN the spec and report; the operator owns the spec.
- **Substrate immutability.** `bugspec/subprocess_runner.py` (~190 LOC; streams subprocess output to disk with a ring buffer, hardens env, applies timeouts) was Council-verified in v0.1.0 and frozen as of commit `053daaf`. Cross-platform behaviour (macOS / Linux / Windows / git-bash) is delicate and the cost of regressions is high. Changes to that file go through a separate substrate-update protocol with cross-platform verification and an opt-in version bump.

### v0.3.x decisions

**Profile system at the SPEC level, not the substrate level.** Profiles
encapsulate "this is a maven/JUnit project" — the test command shape, the
default regex, the exit code expectation. They do NOT encapsulate "this
project uses Spotless with google-java-format" — that's per-project, not
per-language. The profile layer stays focused on test runner mechanics.

**Pre_test_command at the SPEC level, not the profile level.** Considered
adding `pre_test_command` as a profile default (e.g., maven → `mvn spotless:check`),
but rejected because: (a) not all maven projects use Spotless; (b) the wrong
default that fires on every maven spec causes more friction than it saves; (c)
the spec author already knows what the target repo enforces. The conventional
values live in TOOLKIT.md's cheat sheet, not in profiles.

**Considered and rejected — auto-detect formatters.** A heuristic could scan
the target repo for `<spotless>` in pom.xml, `.prettierrc`, `pyproject.toml`,
etc., and infer the right pre_test_command. Rejected because: heuristics fail
in surprising ways (multiple formatters configured; non-default plugin id;
formatter conditional on a profile); operators learning "what bugspec does
automatically" is harder than "what bugspec asks you to declare"; explicit
declarations also act as documentation of repo conventions.

**Considered and rejected — per-spec-directory `bugspec_conventions.yaml`.**
A second-layer config file that all specs in a directory inherit. Rejected for
v0.3.1 because the inheritance machinery (which fields cascade, which override)
is its own surface area, and the per-spec duplication for 4-spec bug suites
isn't actually painful. May reconsider if bug suites grow to 20+ specs.

**Considered and rejected — `bugspec fix` verb that pipes to AI.** A subcommand
that takes the fix-prompt package and invokes `claude` / `codex` / etc.
directly. Rejected because the operator's tool of choice is opaque to bugspec,
the AI tool's CLI signature changes, and a fragile coupling buys little over
`claude < fix_prompt.md`. The package is the deliverable; the AI tool choice
is the operator's.

**Detector registry — moderate scope, not aggressive auto-fix.** The 20
detectors extract file paths + violation excerpt + suggested fix command,
but don't attempt to auto-generate the corrected file. That's deliberately
the AI assistant's job (it has more context about the bug + the target repo
than bugspec's pattern matcher can ever credibly synthesize). Detectors stay
focused on diagnosis, not remediation.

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

## Known v0.3.2 polish NITs

Populated from v0.3.1's self-Council deferral list (13 items from instruction
199's `reviews/v199_self_council/synthesis.md`). All non-blocking; bundled for
the next polish pass.

**From Panelist A (pre_test + schema):**

- **A1** — `green_test.pre_test_command` is silently dead. The schema allows
  it (CommandSpec accepts the field) but the resolver only reads the top-level
  / red_test override. Either constrain the schema to reject the dead field or
  wire the green-side override through `effective_pre_test_command()`.
- **A2** — Dry-run evidence row labels pre_test_check as `SKIPPED` even when
  the command IS configured. The actual step output renders correctly; the
  evidence-row label is cosmetic.
- **A3** — `_substitute_vars` defensive `except` clause is dead code (the
  inner `format()` call's exceptions are already caught upstream by the
  `_SafeFormatDict` `__missing__` handler).

**From Panelist B (detectors + check + substrate):**

- **B1** — `gh` subprocess calls in `ci_check.py` have no per-call `timeout=`
  parameter. The watch-mode `--timeout` flag bounds the whole loop but a
  single hung gh call could still wedge for the full duration.
- **B2** — Two cross-rejection tests use the SAME unrelated source fixture
  across detectors (rspec_test's `_unrelated.txt` mirrors pytest_test's).
  Acceptable; cleaner would be distinct unrelated sources per detector to
  catch accidental cross-match.
- **B3** — `parse()` methods generally exit on first match, skipping
  subsequent independent failures in the same log. Rare for CI but possible
  (a single mvn run could emit Spotless AND junit failures; only the first
  would be detected).
- **B4** — `ParsedFailure.confidence` field is rendered into the fix-prompt
  but not used as a sort/filter signal. Medium-confidence detectors could be
  pushed below high-confidence ones, or filterable via a `--min-confidence`
  flag.

**From Panelist C (fix prompt + UX + docs):**

- **C1** — `CheckSummary.elapsed` field exists but isn't rendered in the CI
  status table. Instruction 199 mentioned an "elapsed" column; the field
  populates but the renderer skips it.
- **C2** — The "After the fix, update the patch source" callout in the
  fix-prompt only references the red patch, not the green patches. Multi-fix
  specs would need a multi-pointer callout.
- **C3** — `fix_prompt_filename()` is called twice during render with a
  potential ≤1s clock drift between the CLI write-path and
  `_render_file_locations`. Cosmetic (the rendered timestamp may differ from
  the filename's timestamp by one second).
- **C4** — Minor wording reflow in the post-pass-2 banner (Panelist C found
  one sentence that reads awkwardly when truncated to terminal width).
- **C5** — `bugspec --help` truncates the `check` subcommand summary with an
  ellipsis at Click's default terminal width. Either set `max_content_width`
  on the Click group or shorten the summary.
- **C6** — README abbreviates the 20-detector list as "Spotless, Prettier,
  ... etc." Some operators looking for "is detector X in the list" want the
  full enumeration.

**From 200 self-Council (Panelist B):**

- **200 B-NIT1** — `examples/gson_bugs/README.md` doesn't document the profile-
  default red regex tightening (Panelist B 200 review). Operators authoring new
  bug-suite specs need to know that the discriminating regex comes from the
  profile default, not the explicit field.
- **200 B-NIT2** — Patch index hashes in `examples/gson_bugs/patches/*.patch`
  are synthetic `1111111` placeholders. Fine for `git apply`, but break
  `git am` which validates the index hash against the source blob.
- **200 B-NIT3** — `examples/gson_bugs/README.md`'s scratch-branch workflow
  recommends `/tmp/spotless-check-BUG-00N` as a branch name; slashes after
  the leading slash are valid but the leading `/` is not (git rejects
  `/tmp/...` as a branch ref). Use `tmp-spotless-check-BUG-00N` instead.

**Carried forward from earlier deferrals:**

- **v0.2.1 B1** (already listed above) — silently-swallowed `branch_delete` errors.
- **v0.2.1 B2** (already listed above) — `outcome.yaml` location assumption.
- **v0.3.0 (from 198 backlog)** — `pyproject.toml` license field MIT/Apache 2.0
  discrepancy (one-line fix; Panelist C NIT-2 from 198).
- **v0.3.0 (from 198 backlog)** — `bugspec show` provenance annotation
  alignment cosmetic (Panelist C NIT-3 from 198).

## Case study: BUG-001's path to merge

The first real bugspec-filed PR (https://github.com/google/gson/pull/3035) was also
the project's primary stress test. It went through every layer of the tool over
about 24 hours, surfaced two real design gaps, and shipped with one CI-failure
recovery cycle. The trajectory is worth documenting because it shows what the
tool is and isn't yet good at.

### Day 1: First dry-run + UX gaps (v0.1.0 era)

BUG-001's spec was authored against bugspec v0.1.0's explicit-field format. The
first dry-run revealed three issues:
- The approval gate was synchronous (in-process y/n prompt) which felt
  awkward — operators wanted to walk away during the test runs
- The annotated log tree only showed last-30-lines of stdout; not enough
  evidence for an operator to verify "did the test actually run?"
- The maven test commands used `-q` which suppresses the `Tests run:` line,
  defeating the regex-based "tests actually ran" check

Each gap drove an instruction:
- 197 (v0.2.0): two-pass UX redesign — replaced the in-process approval gate
  with a re-run-the-command pattern; annotated tree gained verdict + matched-
  line evidence; CLI cut to 4 verbs + 2 flags
- 198 (v0.3.0): profile system — `profile: maven` + `vars` block; removed the
  per-spec boilerplate that caused the `-q` flag to be inconsistent across
  red/green; added discriminating regexes that catch "tests-ran AND passed"
  vs "tests-ran AND failed"
- 199 (v0.3.1): pre_test_command + `bugspec check` (see next subsection)

### Day 1 evening: The Spotless surprise

After v0.3.0 landed, BUG-001 was re-run end-to-end with the migrated profile-
based spec. Pass 1: clean. Pass 2: clean. PR #3035 opened.

CI failed on 5 of 7 checks within a minute. Root cause: gson's `mvn verify` runs
Spotless (with google-java-format GOOGLE style) on JDK 17+, and the
regression-test patch had two violations:
- Single-line try-catch blocks (`try { ... } catch (...) { ... }`)
- One-line Javadoc (`/** Regression test for ... */`)

bugspec's local test runs (`mvn -pl gson test -Dtest=...`) don't trigger
Spotless. So the workflow successfully verified red→green→sanity AND opened
the PR AND CI rejected it within 46 seconds.

### Day 1 recovery: Manual force-push

The operator-side recovery path (no tooling) was straightforward but tedious:
```
cd ~/Documents/gson-fork
git checkout qpb/bug-001-jsontreewriter-bigdecimal-overflow
mvn spotless:apply -pl gson
git commit -a --amend --no-edit
git push -f origin qpb/bug-001-jsontreewriter-bigdecimal-overflow
```

CI re-ran clean (except OSS-Fuzz still running, normal). The PR is now in the
maintainer's queue.

### Day 2 morning: v0.3.1 closes the gap

The Spotless surprise was the trigger for v0.3.1 (instruction 199):
- `pre_test_command` spec field catches style violations BEFORE pass 1
  ships its commits to the fork. For maven projects with Spotless, the
  conventional setting is `mvn -pl {module} spotless:check`.
- `bugspec check <spec> [--watch]` subcommand queries `gh pr checks` for the
  open PR. When CI fails, a 20-detector registry parses the failed logs and
  generates a self-contained markdown fix-prompt the operator can hand to
  Claude Code / Cursor / Codex / Aider / any AI assistant.
- Post-pass-2 message explains CI checks and offers the `bugspec check --watch`
  command for copy-paste, so the operator's natural next move is observable
  instead of "wait and see."

If bugspec v0.3.1 had been live when BUG-001 first ran, the Spotless violation
would have surfaced at step 10 (pre_test_check) with the suggested
`mvn -pl gson spotless:apply` fix, and the PR would have opened green.

### What this taught us about the tool

- **Local test runs are necessary but not sufficient.** Upstream CI is the
  authoritative gate; the tool needs hooks to surface what CI will check.
- **Operator-facing UX is everything.** Synchronous approval gates lose to
  asynchronous inspect-then-re-run. Buried evidence (last 30 lines of stdout)
  loses to annotated trees (verdict + matched line + log path).
- **Failures should bundle their own context.** `bugspec check`'s fix-prompt
  package is the operator-experience version of: "don't make me hunt through
  logs and docs; show me what's wrong and what to do about it."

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
