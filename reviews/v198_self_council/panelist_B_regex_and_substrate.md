# Panelist B — Regex Correctness + Substrate (198)

## Verdict
CONCERN

(Not FIX-REQUIRED: outcome judging combines exit-code + regex, so non-discriminating
regexes do not cause silent miscolouring on a healthy runner. Not SHIP: four of ten
profiles ship a red/green regex pair that cannot tell pass from fail; the test suite
papers over this by omitting cross-rejection assertions or by replacing them with
text-not-in-fixture surrogate invariants. The conftest itself encodes the
weakness as a `(when distinct)` carve-out. This needs to be either fixed or
explicitly documented as a known limitation before SHIP.)

## Substrate preservation
`git diff 053daaf -- bugspec/subprocess_runner.py | wc -l` → **0 lines**.

`subprocess_runner.py` is byte-identical to the pre-198 baseline. PASS.

## Per-profile regex + fixture verification

Cross-matched all 10 profiles by running each profile's `red`/`green`
`expected_stdout_match_regex` against BOTH fixtures with `re.MULTILINE` (same
flag the test conftest uses). `M` = match, `—` = no match.

| profile        | fixture authentic? | red_re → red | red_re → green | green_re → green | green_re → red | overall                  |
|----------------|--------------------|--------------|----------------|------------------|----------------|--------------------------|
| maven          | yes                | M            | **M**          | M                | **M**          | **NON-DISCRIMINATING**   |
| pytest         | yes                | M            | **M**          | M                | **M**          | **NON-DISCRIMINATING**   |
| jest           | yes                | M            | **M**          | M                | **M**          | **NON-DISCRIMINATING**   |
| go-test        | yes                | M            | —              | M                | **M**          | **GREEN-RE MATCHES RED** |
| cargo-test     | yes                | M            | —              | M                | —              | DISCRIMINATING           |
| dotnet-xunit   | yes                | M            | —              | M                | —              | DISCRIMINATING           |
| dotnet-nunit   | yes (plausible)    | M            | —              | M                | —              | DISCRIMINATING           |
| dotnet-mstest  | yes (plausible)    | M            | —              | M                | —              | DISCRIMINATING           |
| rspec          | yes                | M            | —              | M                | —              | DISCRIMINATING           |
| sbt            | yes                | M            | —              | M                | —              | DISCRIMINATING           |

Bolded cells are the failures: the listed regex matches a fixture it should
reject. Six profiles are clean; four are not.

## Profile tests pass
`python3 -m pytest tests/profiles/ -v` → **66 passed in 0.13s**.

But the suite passes only because the offending profiles either (a) ship NO
cross-rejection tests at all (maven, pytest, dotnet-nunit, dotnet-mstest) or
(b) replace them with surrogate invariants that hold for the fixture but
don't actually exercise the regex (jest, go-test).

- `tests/profiles/test_maven.py` — no `test_*_does_not_match_*` cases.
- `tests/profiles/test_pytest.py` — no `test_*_does_not_match_*` cases.
- `tests/profiles/test_dotnet_nunit.py` — no `test_*_does_not_match_*` cases.
- `tests/profiles/test_dotnet_mstest.py` — no `test_*_does_not_match_*` cases.
- `tests/profiles/test_jest.py::test_red_regex_does_not_match_green_fixture_failed_branch`
  — asserts `"failed" not in green_text`, NOT that the regex rejects. The
  docstring openly says the red regex matches green via the `passed`
  alternation.
- `tests/profiles/test_go_test.py::test_green_regex_does_not_match_red_fixture_failure_line`
  — asserts no line starts with `ok\t`, NOT that the green regex rejects red.
  The docstring openly acknowledges the green regex also matches the `--- PASS`
  rows that appear inside a mixed-result red run.

`tests/profiles/conftest.py` itself acknowledges this with `"(when distinct)"`
in its module docstring — i.e., the design is aware the regexes aren't
universally distinct, and the test suite quietly opts out of the negative
side wherever it can't make the assertion hold.

## Authenticity concerns
No profile is unambiguously inauthentic. The fixtures look like real runner
output, not synthetic regex-bait, and were credible at the level of detail I
can verify from my own knowledge:

- maven 3.x with surefire 3.2.5 — `T E S T S` banner, `[INFO]/[ERROR]` prefixes,
  `Tests run: N, Failures: N, Errors: N, Skipped: N` summary. Canonical.
- pytest 7.x — `============= test session starts =============`, per-test
  `PASSED`/`FAILED` with progress percentages, `=== FAILURES ===` block,
  `N failed, M passed in T s` footer. Canonical.
- jest — `PASS  src/...`, `FAIL  src/...`, `Test Suites:`, `Tests:`,
  `Snapshots:`, `Time:` block. Canonical.
- go-test (`go test -v`) — `=== RUN`, `--- PASS/FAIL`, `FAIL\t<pkg>` /
  `ok\t<pkg>` footer. Canonical.
- cargo-test — `running N tests`, `test foo ... ok/FAILED`, `failures:`
  block, `test result: ok./FAILED.` line. Canonical.
- `dotnet test` (xunit/nunit/mstest) — `Test run for ...dll`, xUnit-prefixed
  test lines for xunit, `Passed!`/`Failed!` summary with `Failed/Passed/
  Skipped/Total/Duration` counts. Canonical for the `dotnet test` console
  logger.
- rspec — `Failures:` header, numbered failure block, `Finished in T seconds`,
  `N examples, M failures` footer. Canonical.
- sbt — `[info]` log lines, `*** FAILED ***`, `Tests: succeeded N, failed N`,
  `[error] Failed: Total N, Failed N, ...` footer. Canonical ScalaTest output
  inside sbt.

The two `dotnet test` framework variants (nunit, mstest) I'd grade as
"plausible" rather than "I've memorised every byte" — the summary line is
`dotnet test`'s console logger and is the same shape across frameworks; the
per-test failure messages (`Expected:`/`But was:` for nunit, `Assert.AreEqual
failed. Expected:<>. Actual:<>.` for mstest) are the right shape for each
framework's assert library. Nothing flags.

## Findings (ranked)

### F1 (CONCERN) — maven red and green regexes are identical and match both fixtures
`bugspec/profiles/maven.yaml` ships:
```
red_test:   expected_stdout_match_regex: "Tests run: [1-9]"
green_test: expected_stdout_match_regex: "Tests run: [1-9]"
```
Both fixtures contain `Tests run: 1, Failures: 0, …` (green) or
`Tests run: 1, Failures: 1, …` (red), so the regex matches both. Outcome
judging will still discriminate via exit code (red expects nonzero, green
expects zero), but the regex contributes zero discrimination and the
"prove the test ran" half of the comment in `_verdict_for_test_step` is
weaker than the other profiles. A surefire regex like
`Tests run: [1-9]\d*, Failures: [1-9]\d*` (red) and
`Tests run: [1-9]\d*, Failures: 0,` (green) would actually discriminate.

### F2 (CONCERN) — pytest, jest, go-test green regexes match red fixtures
- pytest green `[1-9][0-9]* passed` matches red footer `1 failed, 2 passed`.
- jest green `Tests:.*\d+ passed` matches red `Tests: 1 failed, 3 passed, 4 total`.
- go-test green `^(?:--- PASS|PASS\b|ok\s)` matches red's per-test
  `--- PASS: TestEncodeZero` rows.

Same caveat as F1: exit code still discriminates. The risk is a flake where
a green-passing build with a transiently nonzero exit (post-test teardown
crash, harness wrapper exit-code mangling) would be quietly verdict'd
`VERIFIED_RED` because the green regex matches its own green stdout. Low
probability, but the whole point of the regex was to be a second guard.

### F3 (CONCERN) — pytest/jest/dotnet-nunit/dotnet-mstest tests omit cross-rejection cases
This is a testing-gap finding rather than a regex finding, but it's how F1/F2
hide: the four files have no `test_*_does_not_match_*` cases at all. The
jest and go-test files have cross-rejection cases that test surrogates
(`"failed" not in text`, `not line.startswith("ok\t")`), not the regex
itself. A reader scanning the green test-list sees "66 passed" and assumes
the regexes discriminate; they don't.

### F4 (NIT) — `(when distinct)` carve-out in conftest is honest but unstated to consumers
`tests/profiles/conftest.py`:
```
Each profile test verifies:
  …
  (c) red regex matches red fixture, NOT green fixture (when distinct)
  (d) green regex matches green fixture, NOT red fixture (when distinct)
```
This is honest, but consumers reading the YAML never see this caveat. If
F1/F2 are accepted as known limitations rather than fixed, the profile YAMLs
should call out which regex pairs are non-discriminating and rely on exit
code alone.

### F5 (PASS) — substrate preservation
`bugspec/subprocess_runner.py` unchanged from `053daaf` (0-line diff). The
198 instruction's red-line on substrate is honoured.

### F6 (PASS) — fixtures are authentic
None of the 20 fixtures looks like a regex-bait synthetic string. All match
canonical runner output to my knowledge. The two `dotnet test` framework
variants (nunit, mstest) are credible at the framework-specific assert-message
level.

## Recommendation
This is a CONCERN, not a FIX-REQUIRED, because:
- substrate is preserved (the hard constraint from 198),
- profile tests all pass,
- outcome judging still discriminates via exit code on every profile, and
- the fixtures are authentic — this is a regex-quality issue, not a
  fixture-fraud issue.

But before shipping I'd want one of:

**Option A (preferred) — tighten the four non-discriminating regex pairs:**
- maven red: `Tests run: [1-9]\d*, Failures: [1-9]` (or `, Errors: [1-9]`)
- maven green: `Tests run: [1-9]\d*, Failures: 0, Errors: 0`
- pytest red: `[1-9]\d* failed`
- pytest green: `=+ \d+ passed(?:, \d+ skipped)? in `
- jest red: `Tests:.*\d+ failed`
- jest green: `Tests:(?!.*\d+ failed).*\d+ passed` (or
  `Test Suites:.*\d+ passed, \d+ total\n.*Tests:\s*\d+ passed, \d+ total`)
- go-test green: anchor on the `^ok\s` footer, not the per-test `--- PASS`
  rows — `^(?:ok\s|PASS$)` — i.e. drop the `--- PASS` alternation.

Then add real `test_red_regex_does_not_match_green_fixture` and
`test_green_regex_does_not_match_red_fixture` cases for all 10 profiles and
delete the `(when distinct)` carve-out from the conftest docstring.

**Option B (acceptable) — document the limitation:**
Add a `discriminates_via: exit_code_only` (or equivalent) note in the four
YAMLs whose regex pairs don't discriminate, and update the conftest comment
to reference that note. The release-notes section of 198 should call this
out so downstream users don't assume the regex is a complete guard.

Either path closes the gap; Option A is materially better because the four
profiles in question (maven, pytest, jest, go-test) cover ~80% of bugspec's
likely real-world use.
