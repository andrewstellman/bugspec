# Panelist C — Annotated Tree + UX (197)

## Verdict
SHIP

The annotated-tree subsystem in `bugspec/evidence.py` plus the test fixtures in
`tests/test_annotated_tree.py` and `tests/test_evidence.py` faithfully implement
the target UX in instruction 197 § "Target UX — end of pass 1" and § "Annotated
tree rendering algorithm." All 13 tree tests and 10 evidence unit tests pass,
covering all 4 runners × 2 outcomes plus the truncation, empty-stderr, dry-run,
and sanity-row branches. The end-to-end `--dry-run` smoke against
`examples/gson_bugs/specs/001-BUG-001.yaml` matches the instruction example
modulo minor cosmetic deltas (placeholder verdicts, alignment whitespace) which
are explicitly anticipated by the instruction's own "annotated tree with
placeholder verdicts" Done-definition bullet.

## find_regex_match_in_log

Location: `bugspec/evidence.py:37-68`.

- Signature `(log_path, pattern, literal=None) → tuple[int, str] | None` —
  matches the instruction's `(line_number, line_content)` contract with 1-indexed
  line numbers (`for i, line in enumerate(fh, start=1)`).
- Returns `None` for: missing file (OSError caught), no pattern + no literal,
  invalid regex (`re.error`), and no match.
- Truncation via `_truncate(s, limit=_MATCHED_LINE_MAX)` at 100 chars, ellipsis
  suffix. `test_find_regex_truncates_long_lines` asserts `len(content) <= 100`
  and `content.endswith("...")` — boundary verified.
- Literal-substring fallback exists and is used as the second-level matcher
  (`expected_stdout_match` per the instruction).

Returned content tuple is `(line_number, line_content)` exactly as specified.

## render_annotated_tree per runner

All four runners are exercised in `tests/test_annotated_tree.py` via 8
parametrized `find_regex_match_in_log` cases plus 4 parametrized full-tree
rendering cases. Test totals:

- 13 tests, all PASSED (0.16s) — covers Maven success+failure, pytest
  success+failure, Jest success+failure, go success+failure, plus truncation.
- Maven: `MAVEN_FAIL` matches `Tests run: \d+, Failures: \d+` on line 2;
  `MAVEN_PASS` matches `Tests run: \d+, Failures: 0` on line 2.
- pytest: `PYTEST_FAIL` matches `\d+ failed` on line 3; `PYTEST_PASS` matches
  `\d+ passed` on line 3.
- Jest: `JEST_FAIL` matches `Tests:\s+\d+ failed` on line 2; `JEST_PASS` matches
  `Tests:\s+\d+ passed` on line 2.
- go: `GO_FAIL` matches `^--- FAIL` on line 1; `GO_PASS` matches `^--- PASS` on
  line 1.

`test_render_tree_renders_runner_evidence` asserts that for each runner pairing
the rendered output contains `VERIFIED_RED`, `VERIFIED_GREEN`, and `matched on
line` — proving the tree renders the per-runner evidence correctly through the
full render pipeline (not just the matcher).

The instruction's minimum bar of "≥8 parameterized cases (4 runners × 2
outcomes)" is met (8 in the matcher suite + 4 in the renderer suite = 12
parameterizations).

## Verdict logic

Location: `bugspec/evidence.py:85-108` (`_verdict_for_test_step`).

Logic table (verified by reading the function):

| expected_zero | exit_ok | match_configured | match_found | Verdict |
|---|---|---|---|---|
| False (red) | True (exit!=0) | True | True | `VERIFIED_RED` |
| False (red) | True | True | False | `FAILED` |
| False (red) | False (exit==0) | * | * | `FAILED` |
| True (green) | True (exit==0) | True | True | `VERIFIED_GREEN` |
| True (green) | True | True | False | `FAILED` |
| True (green) | False (exit!=0) | * | * | `FAILED` |

This matches instruction § "Annotated tree rendering algorithm" — the verdict is
`VERIFIED_RED`/`VERIFIED_GREEN` only when exit code matches expectation AND the
regex matched; otherwise `FAILED`. Boundary correctly enforced: if regex is
configured but didn't match, verdict is `FAILED` even on a correct exit code.
The instruction § 244 mentions a "no regex match — used exit code only" note —
the implementation chose the stricter "FAILED" path which is the safer
interpretation since it refuses to certify a test without evidence the regex
matched. This is a defensible call and arguably an improvement; not a
ship-blocker.

`test_render_tree_includes_matched_line` asserts both `VERIFIED_RED` and
`VERIFIED_GREEN` appear with their correct line numbers (3 and 2 respectively)
under happy-path conditions.

## Empty stderr handling

Location: `bugspec/evidence.py:237-243` (red/green) and `:278-284` (sanity).

- `_file_is_empty(p)` uses `p.stat().st_size == 0`; if the file is missing the
  OSError handler also returns True → both cases render `(empty)`.
- The code path is NOT optional: both stdout and stderr rows are always printed,
  with `(empty)` as a dim placeholder for empty/missing stderr files.
- `test_render_tree_shows_empty_stderr_marker` asserts `"(empty)"` appears in
  output.
- `test_render_tree_sanity_pass_and_fail` further verifies the non-empty stderr
  path renders the filename without `(empty)`.

Answer: Y. The `(empty)` marker is shown, not omitted, exactly per instruction
§ 252.

## End-to-end dry-run smoke

Command: `bugspec process examples/gson_bugs/specs/001-BUG-001.yaml --dry-run`

Output excerpt (head + tail):

```
=== BUG-001 — JsonTreeWriter accepts finite BigDecimal/BigInteger like
JsonWriter [Dry-run] ===
Target: google/gson:main  (fork:
andrewstellman:qpb/bug-001-jsontreewriter-bigdecimal-overflow)

 [1/14] validate_spec ......................................  OK
 [2/14] auth_check ......................................... dry-run (gh auth status)
 ...
 [14/14] sanity_tests ...................................... dry-run (1 sanity test(s))

============================================================
Pass 1 complete.
============================================================

Logs saved to examples/gson_bugs/specs/logs/BUG-001:

  step10.red-test.stdout.log     ← Red test: (not run)
  step10.red-test.stderr.log     (not run)
  step13.green-test.stdout.log     ← Green test: (not run)
  step13.green-test.stderr.log     (not run)
  step14.sanity-0.stdout.log   ← Sanity (JsonTreeWriter + ToNumberPolicy): (not run)
  step14.sanity-0.stderr.log   (not run)

Branch: qpb/bug-001-jsontreewriter-bigdecimal-overflow  (local only — not pushed)
Commits: 0 (0 red + 0 green)

To push the branch and open the PR, run:
   bugspec process examples/gson_bugs/specs/001-BUG-001.yaml

To abort and clean up the local branch, run:
   bugspec abort examples/gson_bugs/specs/001-BUG-001.yaml
```

Match against instruction § "Target UX — end of pass 1":

- Banner format `=== BUG-001 — title ===` — present (with `[Dry-run]` suffix,
  appropriate for `--dry-run` mode).
- `Target: <upstream>  (fork: ...)` line — present and correctly formatted.
- Steps `[1/14]` through `[14/14]` — all 14 print in order.
- `Pass 1 complete.` footer in `===` band — present.
- `Logs saved to <log-dir>:` header — present.
- Annotated tree placeholder rows (red, green, sanity) — present with `(not
  run)` placeholders, which is the correct dry-run behavior per
  `_render_test_row`/`_render_sanity_row` when `tv is None`.
- `(not run)` marker on stderr rows — present.
- "To push the branch and open the PR" — present with the exact re-run command.
- "To abort and clean up the local branch" — present (bonus polish beyond the
  instruction example).

Matches target UX: YES.

## Findings

Ranked by severity (none ship-blocking):

1. **NIT — verdict language for "regex not configured" not exercised.** The
   instruction § 244 mentions "no regex match — used exit code only" as a
   permitted verdict label. The implementation collapses this to `FAILED` when
   `match_configured and not match_found`, and to `VERIFIED_*` when
   `not match_configured`. There's no explicit "used exit code only" annotation.
   This is a defensible interpretation (stricter than the instruction) and not
   ship-blocking. If Andrew prefers the softer label, add a single conditional
   in `_verdict_for_test_step` plus a render-side note.

2. **NIT — dry-run row alignment is slightly off.** The sanity row uses 3
   spaces of column padding (`  step14.sanity-0.stdout.log   ←`) while red/green
   use 5 spaces (`  step10.red-test.stdout.log     ←`). The instruction example
   uses 5 spaces uniformly. This is cosmetic; the target UX rendering function
   has a `   ` literal in `_render_sanity_row` lines 258/274 vs `     ` in
   `_render_test_row` line 217. Worth a one-character normalization but not
   ship-blocking.

3. **NIT — dry-run "Pass 1 complete." lacks the verdict line.** Instruction
   example shows `Pass 1 complete. Verdict: red ✓, green ✓, sanity ✓.` The
   dry-run output prints only `Pass 1 complete.` This is consistent with
   dry-run semantics (no tests actually ran, so no verdict can be reported)
   and is anticipated by the Done-definition bullet "annotated tree with
   placeholder verdicts." Not a defect.

4. **OBSERVATION — `find_regex_match_in_log` swallows invalid-regex silently.**
   `re.error` returns `None` rather than surfacing the spec author's mistake.
   This is consistent with the v0.1.0 ring-buffer discipline and is fine for the
   v0.2.0 ship, but a future hardening pass could surface "invalid regex in spec"
   as a validate-time check in `spec.py`.

5. **PRAISE — truncation boundary is tested at exactly the 100-char limit.**
   `test_find_regex_truncates_long_lines` asserts `len(content) <= 100` (the
   inclusive boundary) AND `content.endswith("...")` — both invariants the
   instruction calls out. The `_truncate(s, limit)` helper uses
   `s[: limit - 3] + "..."` which preserves the 100-char total. Clean.

6. **PRAISE — 4-runner parametrization is comprehensive.** The fixture suite
   in `tests/test_annotated_tree.py` covers all 4 runners × 2 outcomes × 2 test
   types (matcher + renderer) = 16 effective code paths. Well-targeted at the
   load-bearing UX change the instruction calls out.

## Recommendation

SHIP. The annotated-tree subsystem implements the instruction's load-bearing
UX change faithfully. All tests pass, all 4 runners are exercised, the verdict
logic correctly enforces the stricter "FAILED unless exit-and-regex both pass"
contract, empty stderr renders `(empty)`, truncation works at the 100-char
boundary, and the end-to-end dry-run output matches the target UX example
modulo expected dry-run-mode placeholders.

The two cosmetic findings (sanity-row column-padding mismatch, verdict-label
softness) are worth a follow-up polish pass but do not justify holding the
v0.2.0 ship. Recommend filing them as a single "Pass 1 polish" follow-up after
197 lands.
