# Panelist B — Detector Registry + `bugspec check` (instruction 199)

## 1. Charter recap

Verify the 20-detector failure-detector registry loads cleanly with realistic
fixtures + cross-rejection coverage, that `bugspec check` is wired end-to-end
through the `gh` CLI with proper SIGINT/timeout handling on `--watch`, and
that the v0.1.0 substrate (`bugspec/subprocess_runner.py`) is byte-frozen.

Repo at HEAD `175fdea` (squashed v0.3.1 main, not yet pushed). Full test
suite green: **411 passed** (`pytest -q`), detector subset 85 passed,
`tests/test_check_command.py` 20 passed.

---

## 2. Detector registry verdict

`ALL_DETECTORS` contains exactly 20 entries (verified by
`test_registry_has_20_detectors`), names are unique, and the registry
correctly returns `[]` for empty / unrecognized logs without raising
(four registry-shell tests cover this).

| # | name | trigger pattern check | confidence | fixture quality | cross-rejection passes |
|---|---|---|---|---|---|
| 1 | spotless | `spotless-maven-plugin`, `spotlessCheck`, `google-java-format` — anchored | high | _failure_1 is real Gson Maven output (recognizable `Bug001RegressionTest` excerpt) | yes (rejects rubocop log) |
| 2 | checkstyle | `maven-checkstyle-plugin`, `checkstyleMain` — anchored | high | matches documented `[ERROR] file.java:line:col` shape | yes (rejects ruff log) |
| 3 | prettier | `Code style issues found in`, `Forgot to run Prettier` — verbatim Prettier strings | high | `[warn]` path lines + summary realistic | yes (rejects spotless log) |
| 4 | eslint | `problems (N errors, M warnings)`, `Rule 'X' is` — eslint-specific | high | _failure_1 reads as authentic CRA/eslint output (`@typescript-eslint/...`) | yes (rejects spotless log) |
| 5 | black | `would reformat`, `Oh no!.*black`, `black --check` | high | exact black `--check` output shape, including the canonical `Oh no!` line | yes (rejects gofmt log) |
| 6 | ruff | `Found N errors`, `ruff check`, `[*] N fixable` | high | matches ruff documented output (`[*]` fixable marker) | yes (rejects checkstyle log) |
| 7 | flake8 | `flake8`, `:LL:CC: EXXX/WXXX/FXXX` — anchored | high | classic `file:line:col: code` lines | yes (rejects cargo-fmt log) |
| 8 | gofmt | `gofmt`, `goimports`, `diff -u ...go.orig` | high | bare path list, matches `gofmt -l .` output | yes (rejects prettier log) |
| 9 | rubocop | `N files inspected, M offenses detected`, `RuboCop` — anchored | high | matches `rubocop` plain output shape | yes (rejects cargo-fmt log) |
| 10 | dotnet-format | `dotnet format`, `Formatted code file`, `--verify-no-changes` | **medium** (kept) | _failure_1 contains a fishy `'\\s\\s'` escape that smells synthesized; _failure_2 has `2 files need to be formatted` which doesn't precisely match real CLI output. Format is roughly right; minor blemishes. See narrative §5. | yes (rejects rubocop log) |
| 11 | scalafmt | `scalafmt`, `scalafmtCheck`, `scalafmt --check` | **medium** (kept) | _failure_1 reads as authentic sbt output (correct sbt scope `(Compile / scalafmtCheck)`); _failure_2 is documented `--check` diff form | yes (rejects black log) |
| 12 | cargo-fmt | `cargo fmt`, `Diff in *.rs at line`, `rustfmt` | high | matches `cargo fmt --check` documented diff header | yes (rejects flake8 log) |
| 13 | junit-test | `Tests run: N, Failures: [1-9]`, `[ERROR] Failures:` | high | _failure_1 is real Gson Surefire output, recognizable test class | yes (rejects pytest log) |
| 14 | pytest-test | `=+ FAILURES =+`, `=+ short test summary info =+`, `FAILED file::test` | high | exact pytest output shape, traceback formatting + summary | yes (rejects junit-maven log) |
| 15 | jest-test | `FAIL file.test.tsx`, `Tests: N failed`, `Test Suites: N failed` | high | matches Jest stock reporter output | yes (rejects cargo-test log) |
| 16 | go-test | `--- FAIL:`, `FAIL pkg`, `FAIL$` | high | matches `go test` output shape | yes (rejects pytest log) |
| 17 | cargo-test | `test result: FAILED`, `---- name stdout ----`, `failures:` | high | matches `cargo test` documented summary lines | yes (rejects jest log) |
| 18 | rspec-test | `N examples, [1-9]N failures`, `^Failures:$` | high | matches rspec stock formatter | yes (rejects go-test log) |
| 19 | xunit-test | `Failed! - Failed: [1-9]`, `[FAIL] X`, `Tests Failed: [1-9]` | **medium** (kept) | _failure_1 matches xunit console-logger documented form precisely (`[xUnit.net HH:MM:SS.FF]` prefix + `Failed!  - Failed: N, ...` summary); _failure_2 is closer to NUnit/MSTest. Both look documentation-derived but consistent with real tool output. | yes (rejects pytest log) |
| 20 | javac-error | `\.java:NN: error:`, `COMPILATION ERROR`, `compileJava FAILED` | high | trigger correctly avoids matching ruff's "Found 1 error" (anchored on `.java:N: error:`) | yes (rejects ruff log) |

**Triggers + parse hardening.** `_any_trigger_matches` swallows `re.error`
and `parse()` exceptions in `run_all_detectors`, so a single buggy detector
cannot sink the whole pipeline. Good defensive shape.

**Cross-rejection coverage.** Every detector's `unrelated.txt` is borrowed
from a DIFFERENT runner's output. Tests assert the registry does NOT emit
that detector's `ParsedFailure` for the cross-pollinated log. All 20
cross-rejection tests pass. Strong design — this is the test most likely to
catch a trigger pattern that's too greedy, and it does.

Two minor cross-rejection concerns worth surfacing (neither blocking):

- `gofmt` trigger `\bgofmt\b` is broad enough that any log mentioning
  "gofmt" in passing (e.g., a CONTRIBUTING.md excerpt rendered into a CI
  log) would fire. The `parse()` would still return a `ParsedFailure` with
  empty `file_paths`. Not a registry break, but the downstream markdown
  package could end up rendering a no-op detector hit. NIT only.
- `rubocop` trigger `\bRuboCop\b` will fire on the "no offenses detected"
  unrelated fixture content (`bundle exec rubocop`) — except it doesn't,
  because the unrelated.txt for rubocop uses cargo-fmt output. Sanity
  check: the same `rubocop` trigger applied to dotnet-format's unrelated
  fixture (`$ bundle exec rubocop / Inspecting 5 files / no offenses
  detected`) WOULD parse, but the cross-rejection test on rubocop uses
  cargo-fmt's output instead. Worth a future regression test (a rubocop
  no-offenses log → no rubocop ParsedFailure), but not a v0.3.1 blocker.

**Verdict (section 2):** registry is structurally sound and well-tested.

---

## 3. `bugspec check` subcommand verdict

`bugspec check --help` output:

```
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
```

All four documented flags (`--watch`, `--interval`, `--timeout`, `--help`)
present + sensible defaults (30s poll, 30min timeout). Exit-code semantics
match instruction 199 §Behavior: 0=all-success, 1=any-failure, 2=any-pending,
130=SIGINT.

**Mocked gh test coverage** (`tests/test_check_command.py`, 20 tests, all
pass):

- `_parse_pr_url` — 3 tests including the `https://` and bare-host shapes
  and a ValueError negative.
- `extract_run_id` — 2 tests.
- `resolve_outcome` — 3 tests (missing file, no pr_url, success).
- `gh_pr_checks` JSON parse — 3 tests including the `gh` exit=8 case (gh
  emits exit=8 when some checks fail but still returns valid JSON; the
  code correctly only raises when stdout is empty).
- `check_pr_status` exit codes — 3 tests (failure→1, pending→2, success→0).
- `watch_pr_checks` — 3 tests (terminal → break; timeout → break with
  warning; SIGINT-via-sleep-mock → KeyboardInterrupt propagates).
- CLI integration — 3 tests including the end-to-end "failing check writes
  `ci_fix_prompt_*.md` to logs/ dir" test, which exercises the registry +
  fix_prompt renderer assembly.

**Mocked `gh` API correctness.** Every mock uses
`patch.object(ci_check.subprocess, "run", ...)` with a fake `Popen`-shaped
object exposing `returncode`, `stdout`, `stderr` — matches the real
`subprocess.run(... capture_output=True, text=True)` return shape. JSON
payloads use the exact field names `gh pr checks --json
name,state,conclusion,startedAt,completedAt,detailsUrl,workflow` produces
(snake_case names with `startedAt` etc.). The `_gh_check_row` helper
mirrors `gh`'s real output schema.

**Verdict (section 3):** `bugspec check` is end-to-end functional, exit
codes match spec, all flags present, fix-prompt assembly path covered.

---

## 4. Substrate diff verdict

Literal command + result:

```
$ git diff 053daaf -- bugspec/subprocess_runner.py
$ echo "exit=$?"
exit=0
$ git diff --stat 053daaf -- bugspec/subprocess_runner.py
$ echo "exit=$?"
exit=0
```

Zero lines of diff, zero files in `--stat` output. The v0.1.0 substrate is
**byte-frozen** between `053daaf` and `175fdea`. ✓

---

## 5. Per-finding narrative (CONCERNs)

### CONCERN-1 (Issue 1, build-agent flagged): dotnet-format fixtures show synthesis tells

The fixtures match the documented format but have a couple of
fingerprints suggesting hand-written rather than captured:

- `tests/fixtures/detectors/dotnet_format_failure_1.txt` line 4:
  `Replace 4 characters with '\\s\\s'` — the literal double-backslash
  escape is unusual; real `dotnet format --verbosity diagnostic` emits
  whitespace characters or `\s` (one backslash). Reads like the fixture
  author transcribed an escaped form from documentation rather than
  pasting actual tool stdout.
- `_failure_2.txt` line 5: `2 files need to be formatted` is not the
  precise string `dotnet format` prints; the SDK emits messages like
  `Format complete in <ms>ms.` and reports counts differently. The line
  `Run \`dotnet format\` to fix.` is plausibly real but the count line
  reads like a paraphrase.

**Judgment:** the detector correctly downgrades its emitted `ParsedFailure`
to `confidence="medium"`. The detector logic itself is sound — it parses
the `file.cs(line,col): error|warning` shape which IS the real format. The
fix command (`dotnet format`) is correct. Building the detector at
"medium" is the right call; the AI operator gets a heads-up to verify.

I would **NOT** push to `"low"` — the file/line regex is real and the fix
command is right. Medium is the honest label.

### CONCERN-2 (Issue 1, build-agent flagged): scalafmt fixtures look mostly real

`scalafmt_failure_1.txt` reads as authentic sbt output:
`[info] Welcome to sbt 1.9.7`, the sbt task scope notation
`[error] (Compile / scalafmtCheck) Scalafmt check failed:`, and the path
shape `/home/runner/work/myapp/...` matches GH Actions runner paths.
Either captured-from-real or expertly-mimicked. `_failure_2.txt` is the
direct `scalafmt --check` CLI form with the unified-diff prefix lines —
also matches documented behavior.

**Judgment:** medium is fine. No drop to low needed; if anything, this is
borderline-high. Keep as medium for honesty about fixture provenance.

### CONCERN-3 (Issue 1, build-agent flagged): xunit-test fixtures match documented form

`xunit_test_failure_1.txt` has the canonical xunit console-logger prefix
`[xUnit.net 00:00:00.32]` (note the bracketed timestamp), the `[FAIL]`
marker, AND the full `Failed!  - Failed:     1, Passed:     4, Skipped:
0, Total:     5` summary line that xunit3 emits — these are precise
strings the runner produces. `_failure_2.txt` looks closer to NUnit/MSTest
("Test execution started", `Tests Failed: 1`). Both are
documentation-aligned.

**Judgment:** medium is appropriate. The triggers and parse logic are
correct; the only honesty caveat is that the fixtures may not have been
captured live. No FIX-REQUIRED here.

### CONCERN-4 (Issue 2, build-agent flagged): `gh` bypasses subprocess_runner — verified safe

(a) Substrate untouched: confirmed (§4 above, 0-line diff).

(b) `gh` invocation safety in `bugspec/ci_check.py`:

- All three call sites (`gh_pr_checks`, `gh_run_view_log_failed`,
  `gh_api_get`) pass `cmd` as a `list` to `subprocess.run` — no shell, no
  `shell=True`. **No shell injection risk.**
- All three use `check=False` + `capture_output=True` + `text=True` —
  correct shape for parsing JSON output without raising on nonzero exit.
- `gh_pr_checks` handles gh's idiosyncratic exit=8 (some-checks-failed
  but JSON still on stdout) — only raises `RuntimeError` when stdout is
  empty. Good.
- `gh_api_get` is fail-open (returns `None` on FileNotFoundError, nonzero
  exit, empty stdout, or JSON decode failure) — appropriate for the
  best-effort CONTRIBUTING.md / style-config fetch.
- None of the three set an explicit `timeout=`. For short-lived JSON
  queries this is acceptable (`gh` itself has internal timeouts). The
  watch loop's outer cadence + outer-timeout-budget compensates for any
  hung single call. **NIT, not a halt.**

Same precedent as `bugspec/gh_ops.py` (also bypasses substrate by design
for short-lived gh-CLI calls). Consistent with v0.1.0 / v0.2.0 / v0.3.0
posture.

### CONCERN-5 (Issue 3, build-agent flagged): SIGINT main-thread constraint — adequately covered

`signal.signal(SIGINT, ...)` can only be set from the main thread. Build
agent acknowledges this.

(a) Production call-site review (`grep -rn watch_pr_checks bugspec/`):

- `bugspec/cli.py:568` is the only production invocation. It runs from
  the `check` click command body, which runs on the main thread under
  click's normal invocation. **No background-thread caller exists.** ✓

(b) Unit test coverage of SIGINT path:

- `test_watch_sigint_raises_keyboardinterrupt` patches
  `ci_check.time.sleep` to raise `KeyboardInterrupt`, then asserts the
  exception propagates out of `watch_pr_checks`. This is the right
  approach — it tests the `try/except KeyboardInterrupt` block (the
  console message + re-raise) and the `finally` (signal handler
  restoration) without needing to actually deliver a real signal. The
  Click CLI maps the propagated `KeyboardInterrupt` to `sys.exit(130)`
  (`cli.py:575-576`). ✓

The SIGINT handler is installed BEFORE the `Live` context manager opens
and restored in `finally` regardless of how the loop exits. Live's own
signal handling is therefore shadowed by ours, which is what we want.

**Judgment:** no FIX-REQUIRED. Design is correct + tested.

---

## 6. Optional NITs

- **NIT-1** (gofmt + rubocop trigger breadth): `\bgofmt\b` / `\bRuboCop\b`
  are broad enough to fire on incidental mentions in non-failure logs.
  Parse will return an empty-files `ParsedFailure`. Consider tightening to
  e.g. `\bgofmt\s+-[ld]\b` or anchoring on a marker that only appears in
  failure output. Not blocking — registry handles empty results gracefully.

- **NIT-2** (no `timeout=` on `subprocess.run` to `gh`): a hung `gh` call
  in `watch_pr_checks` would block until something kills it. The `--timeout`
  flag bounds total elapsed wall-clock, but a single `gh` call that
  wedges in `connect()` would still hold the loop. Adding `timeout=60`
  to the three `subprocess.run` calls would harden the watch loop without
  changing behavior on the happy path.

- **NIT-3** (dotnet-format fixture quality): replace `'\\s\\s'` with the
  actual whitespace characters or `\s` (one backslash) to make the
  fixture indistinguishable from a captured run. Tiny polish.

- **NIT-4** (rubocop cross-rejection): consider adding a "rubocop no
  offenses" fixture as the cross-rejection target for rubocop itself —
  the current rubocop_unrelated.txt is cargo-fmt output, which means the
  more interesting "rubocop ran but found nothing" case isn't covered.

None of these block v0.3.1 ship.

---

## 7. Final verdict

The detector registry loads cleanly with 20 entries, every detector has
trigger + parse + cross-rejection tests passing, the three medium-
confidence flags are honestly applied (dotnet-format fixture has the
weakest provenance but is still functionally correct), `bugspec check`
end-to-end works through mocked `gh` calls with correct exit-code
semantics + SIGINT/timeout handling, and the v0.1.0 substrate is
byte-frozen (0-line diff vs `053daaf`). The `gh`-bypass-substrate
precedent matches v0.2.0 + v0.3.0 posture and the `gh` subprocess calls
are safe (list-form cmd, no shell, fail-open `gh api`).

The three medium-confidence detectors are **correctly labeled medium**
and should NOT be downgraded to low — their fix commands and regex
extractors are sound; only the fixtures' captured-vs-synthesized
provenance is the open question, and the `"medium"` flag already
communicates that to the operator.

```
VERDICT: SHIP
```
