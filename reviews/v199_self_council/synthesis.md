# Synthesis — 199 Worker self-Council (3-panelist)

**SHIP recommendation: YES.** All three panelists converge on SHIP without escalation. Substantive coverage of each charter; no FIX-REQUIRED items; all flagged build-agent judgments resolved as sound. 13 NITs total (3 + 4 + 6) deferred to v0.3.2 polish backlog.

## Panel summary

| Panelist | Charter | Verdict | Notes |
|----------|---------|---------|-------|
| A | Spec schema + pre_test workflow integration | **SHIP** | All 8 charter items pass. Confirmed `[1/15]..[15/15]` step rendering on BUG-001 dry-run; substrate frozen; 411/411 tests; halt_step naming + per-step resolution + var substitution all sound. 3 NITs. |
| B | Detector registry + `bugspec check` + substrate | **SHIP** | All 20 detectors load + tested + cross-rejection passes; substrate diff = 0 lines/files vs `053daaf`; SIGINT + timeout enforcement correct; gh subprocess calls safe (list-form, no shell); medium-confidence labels honest. 4 NITs. |
| C | Fix prompt + post-pass-2 + docs | **SHIP** | Every Deliverable-4 section present; synthetic spotless scenario actually rendered + judged AI-actionable; post-pass-2 banner + docs all accurate against code. 6 NITs. |

## Panelist A verdict — pre_test workflow + schema clean

- **Schema additions**: `pre_test_command` + `pre_test_suggested_fix` on `BugSpec` (top-level) and `CommandSpec` (per-step) ✓
- **Profile var substitution**: `effective_pre_test_command()` / `effective_pre_test_suggested_fix()` use `_SafeFormatDict` — BUG-001 resolves to `mvn -pl gson spotless:check` ✓
- **Step numbering**: Pass 1 = [1/15]..[15/15], Pass 2 = [16/18]..[18/18]; live dry-run confirmed ✓
- **Branch coverage**: SKIPPED (no command configured) / OK (command + exit=0) / FAILED (command + exit≠0 → halt + outcome.yaml write) ✓
- **Backwards compat**: v0.3.0 specs without `pre_test_command` still work — `red_test`/`green_test` resolution unchanged ✓
- **Profile defaults shape**: All 10 profile YAMLs ship `pre_test: {command: null, suggested_fix: null}` ✓

### Resolution of build-agent flagged Issues 1-3

1. **`halt_step` naming `"10.pre_test_check"` (with prefix)** — SOUND. Matches existing convention (`"11.red_test"`, `"14.green_test"`); the bare-name reading from instruction prose would introduce a one-off inconsistency that 4 test files would have to special-case. Instruction itself is internally ambiguous (line 93 bare vs line 547 prose).
2. **Per-step resolution `red_test.pre_test_command > top-level (incl. profile default) > None`** — SOUND. There's no "local vars" tier for a scalar string field; v0.3.0's algorithm collapses to two tiers here.
3. **Var substitution** — confirmed working via `_SafeFormatDict` reuse.

### Panelist A's 3 NITs (deferred)

- A1: `green_test.pre_test_command` is silently dead (schema allows it; resolver ignores). Either constrain the schema or wire green-side override.
- A2: Dry-run evidence row labels pre_test_check `SKIPPED` even when command IS configured (cosmetic — actual step output shows correctly).
- A3: `_substitute_vars` defensive `except` is dead code.

## Panelist B verdict — Detector registry + check + substrate clean

- **Registry**: 20 detectors load via `ALL_DETECTORS`; name uniqueness asserted; registry tests pass ✓
- **Per-detector tests**: 85 detector tests (5 registry + 80 individual = 4 × 20) all pass; cross-rejection enforced (each detector's `_unrelated.txt` fixture comes from a DIFFERENT runner) ✓
- **`bugspec check --help`**: shows `--watch`, `--interval [default: 30]`, `--timeout [default: 1800]`, exit-code legend (0/1/2/130) ✓
- **Mocked gh calls**: `subprocess.run` return shape correct; exact `gh pr checks --json` field names match; gh's exit=8 quirk handled ✓
- **SIGINT + timeout**: handler installed pre-`Live`, restored in `finally`; only main-thread caller is `cli.py`; SIGINT test mocks `time.sleep` → raise + assert propagation ✓
- **gh subprocess safety**: list-form `cmd` (no shell injection), `check=False` + `capture_output=True`, fail-open `gh api` for CONTRIBUTING.md / style config fetches ✓

### Substrate diff verdict

```
$ git diff 053daaf -- bugspec/subprocess_runner.py | wc -l
       0
$ git diff 053daaf --stat -- bugspec/subprocess_runner.py
(empty)
```

**4-release invariant holds**: `subprocess_runner.py` byte-unchanged from v0.1.0 → v0.2.0 → v0.3.0 → v0.3.1.

### Judgment on medium-confidence detectors

Build agent flagged 3 detectors at `confidence="medium"`: dotnet-format, scalafmt, xunit-test. Panelist B's per-fixture judgment:

| Detector | Fixture assessment | Verdict |
|----------|-------------------|---------|
| dotnet-format | Synthesis fingerprints (literal `\\s\\s`, paraphrased count line); regex + fix-command sound | Medium is honest |
| scalafmt | Near-real (correct sbt scope notation, GHA runner paths) | Medium is conservative |
| xunit-test | Matches canonical xunit console-logger output precisely | Medium is conservative |

**No downgrade to "low" required.** The 17 high-confidence detectors are based on canonical observed runner output; the 3 medium are correctly labeled.

### Panelist B's 4 NITs (deferred)

- B1: `gh` subprocess calls have no per-call `timeout=`. Bound by `--timeout` at the loop level only.
- B2: Two cross-rejection tests use the SAME unrelated source fixture across detectors (rspec_test's unrelated.txt mirrors pytest_test's). Acceptable; cleaner would be distinct unrelated sources per detector.
- B3: `parse()` methods generally exit on first match (skip subsequent independent failures in same log); rare for CI but possible.
- B4: ParsedFailure's `confidence` field rendered into the fix-prompt but not used as a sort/filter signal.

## Panelist C verdict — Fix prompt + UX + docs clean

- **Structural verdict**: Every Deliverable-4 section present (verified renderer-by-section against `fix_prompt.py`)
- **Synthetic scenario actually rendered**: `.venv/bin/python` + spotless_failure_1 fixture + duck-typed BUG-001 spec → output is AI-actionable. Assistant given ONLY this markdown can:
  - Identify violation (multi-line vs single-line try-catch shown inline via `+`/`-` diff)
  - Locate patch (3 independent pointers in the file_locations + per-failure sections)
  - Run auto-fix (`mvn -pl gson spotless:apply`, `{module}` correctly substituted from spec vars)
- **Post-pass-2 banner**: live-rendered; copy-pasteable spec path verbatim; conditional on `SHIPPED + pr_url` (cli.py:167)
- **Docs cross-checked** (file:reference matches code): README "Working with CI failures" + "Pre-test commands" + Subcommands list; AGENTS.md "Standing conventions"; DEVELOPMENT_CONTEXT.md v0.3.1 row; TOOLKIT.md "Adding a new failure detector" + coverage-floor table

### Resolution of build-agent flagged Issues 1-2

1. **Annotated-tree pre-test row omission when no `pre_test_command`** — SOUND. No log file is written when SKIPPED; emitting a row pointing at nonexistent files would be more confusing than helpful. SKIPPED status already surfaced in step-marker output + `outcome.yaml.steps_executed`.
2. **`halt_step "10.pre_test_check"` (already cleared by A)** — no operator-visible surprise. Prefixed form gives a useful step-number anchor in the `halt_explanation` block.

### Panelist C's 6 NITs (deferred)

- C1: `CheckSummary.elapsed` field exists but isn't rendered in CI status table (instruction mentioned "elapsed" column).
- C2: "After the fix, update the patch source" callout only references red patch, not green patches.
- C3: `fix_prompt_filename()` called twice with potential ≤1s clock drift between CLI write-path and `_render_file_locations`.
- C4: Minor wording reflow in post-pass-2 banner.
- C5: `bugspec --help` truncates `check` summary with ellipsis (Click width default).
- C6: README abbreviates the 20-detector list as "Spotless, Prettier, ... etc."

## Key panel agreements

1. **All 3 panelists converge on SHIP without escalation.** Zero FIX-REQUIRED items.
2. **Substrate preserved byte-for-byte 4-release invariant.** `git diff 053daaf -- bugspec/subprocess_runner.py | wc -l = 0`.
3. **All 20 detectors load + tested + cross-rejected.** Medium-confidence labels for dotnet-format / scalafmt / xunit-test are honest; no downgrade to "low" needed.
4. **Workflow step numbering correct** for pass 1 (1-15) and pass 2 (16-18), with `pre_test_check` at position 10.
5. **`bugspec check` subcommand** works end-to-end with mocked gh calls; SIGINT + timeout + exit-code semantics all sound.
6. **Fix-prompt markdown is AI-actionable** — Panelist C empirically validated by rendering a synthetic spotless scenario.
7. **411 tests / 0 failures / 90% total coverage.** All per-module floors hold.
8. **Build-agent flagged judgments** (halt_step naming, gh-bypasses-substrate, SIGINT main-thread-only) all resolved as sound by relevant panelist.

## Charter coverage post-synthesis

| Concern | Status |
|---------|--------|
| `pre_test_command` + `pre_test_suggested_fix` on BugSpec + CommandSpec | ✓ |
| Profile-var substitution in pre_test fields | ✓ |
| Workflow step numbering [1/15]..[15/15], [16/18]..[18/18] | ✓ |
| Pre-test SKIPPED / OK / FAILED branches | ✓ |
| `halt_step` write on pre_test_check failure | ✓ |
| 10 profile YAMLs gain `pre_test: {command: null, suggested_fix: null}` defaults | ✓ |
| BUG-001 spec migrated to `pre_test_command: mvn -pl {module} spotless:check` | ✓ |
| BUG-001 regression-test patch spotless-compliant (multi-line try-catch + reflowed Javadoc) | ✓ |
| `bugspec check` subcommand with `--watch / --interval / --timeout` | ✓ |
| 20-detector registry: spotless/checkstyle/prettier/eslint/black/ruff/flake8/gofmt/rubocop/dotnet-format/scalafmt/cargo-fmt/junit-test/pytest-test/jest-test/go-test/cargo-test/rspec-test/xunit-test/javac-error | ✓ |
| Fix-prompt generator produces well-structured AI-actionable markdown | ✓ |
| Post-pass-2 CI-check message renders with copy-pasteable spec path | ✓ |
| README + AGENTS + DEVELOPMENT_CONTEXT + TOOLKIT updated | ✓ |
| `subprocess_runner.py` byte-unchanged from v0.1.0 (4th release) | ✓ |
| 411 tests pass / 0 failures | ✓ |
| Total coverage ≥ 85% (achieved 90%) | ✓ |
| All per-module floors hold | ✓ |
| `bugspec --version` → 0.3.1 | ✓ |
| `bugspec --help` shows 6 subcommands | ✓ |
| Single squashed commit on main (`175fdea`) | ✓ |
| Pushed to origin/main | (pending — orchestrator next step) |

## v0.3.2 polish backlog

13 deferred NITs from this Council pass:

**From Panelist A (3):**
1. A1 — `green_test.pre_test_command` silently dead (constrain schema or wire green-side override)
2. A2 — Dry-run evidence row labels pre_test_check `SKIPPED` even when command IS configured (cosmetic)
3. A3 — `_substitute_vars` defensive `except` is dead code

**From Panelist B (4):**
4. B1 — `gh` subprocess calls have no per-call `timeout=`
5. B2 — Two cross-rejection tests share the same unrelated source fixture across detectors
6. B3 — `parse()` methods exit on first match (skip subsequent independent failures in same log)
7. B4 — ParsedFailure's `confidence` field rendered into fix-prompt but not used as sort/filter signal

**From Panelist C (6):**
8. C1 — `CheckSummary.elapsed` field exists but isn't rendered in CI status table
9. C2 — "After the fix, update the patch source" callout only references red patch
10. C3 — `fix_prompt_filename()` called twice with potential ≤1s clock drift
11. C4 — Minor wording reflow in post-pass-2 banner
12. C5 — `bugspec --help` truncates `check` summary with ellipsis (Click width)
13. C6 — README abbreviates the 20-detector list as "Spotless, Prettier, ... etc."

**Plus from v0.3.1 carry-forward (from 198 backlog):**
- Panelist C NIT-2 from 198: `pyproject.toml` license field MIT/Apache 2.0 discrepancy (one-line fix)
- Panelist C NIT-3 from 198: `show` provenance annotation alignment cosmetic

## Recommendation

**SHIP.** All three panelists converge on SHIP without iteration. All build-agent flagged judgments resolved as sound. Test suite is green (411/411), coverage exceeds all floors (90% total), substrate preserved byte-for-byte across 4 releases, CLI matches spec (6 subcommands), workflow step numbering correct, fix-prompt empirically AI-actionable, docs cross-checked against code.

Push to origin/main authorized per instruction's "## Push exception" clause.

The v0.3.1 redesign meets the instruction's load-bearing UX goal: style violations in patches are caught BEFORE upstream CI runs (via `pre_test_command`), and when CI does fail post-PR, the operator gets a self-contained markdown fix-prompt they can hand to any AI assistant — turning a multi-step debugging slog into a single copy-paste.
