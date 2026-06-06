# Panelist B — bugspec v0.3.2 (199-followup-1) — Polish + Docs

## 1. Charter recap

Validate the two cosmetic polish fixes (pre_test_check row no longer doubles
"OK"/"FAIL"; `_file_is_empty` honors its whitespace-only contract) and the
DEVELOPMENT_CONTEXT.md v0.3.2 entry + NIT-section integrity (no duplicates of
fixed bugs; 13 v0.3.1-deferred NITs + 4 carry-forwards still present; 3 new
v0.3.2 NITs from 200's review added).

## 2. Deliverable 2 verdict — pre_test_check row polish — SHIP

Renderer at `bugspec/evidence.py:278-333` emits `← Pre-test check: {mark}`
(single token) for OK and FAIL branches; the dim SKIPPED branch interpolates
the literal verdict word. Captured output (rich, no-color, width=200):

```
[OK]      '  step10.pre-test-check.stdout.log     ← Pre-test check: OK'
[SKIPPED] '  step10.pre-test-check.stdout.log     ← Pre-test check: SKIPPED'
[FAIL]    '  step10.pre-test-check.stdout.log     ← Pre-test check: FAIL'
```

Real `bugspec process examples/gson_bugs/specs/001-BUG-001.yaml --dry-run --force`
also rendered the SKIPPED branch as `← Pre-test check: SKIPPED` (single token).
No `OK OK`, no `FAIL FAILED`, no `SKIPPED SKIPPED` anywhere in the dry-run or
the unit-test rendered output.

Three new test_evidence_polish.py cases (`test_pre_test_check_ok_row_has_no_duplicate_ok`,
`test_pre_test_check_fail_row_has_no_duplicate_fail`,
`test_pre_test_check_skipped_row_still_renders`) all PASS. The rewritten
`tests/test_pre_test_progress.py::test_evidence_renders_pre_test_check_failed`
asserts both `"FAIL"` appears AND `"FAIL FAILED"` does NOT appear — also PASS.

Progress banner code path (`bugspec/progress.py:428` —
`Progress.pre_test_check_failed` emits `[red]FAILED[/red] (exit=N)`) is
untouched and still emits the literal `FAILED` word, which is correct —
that's a banner, not a tree row, and the build agent's note about scoping is
accurate.

## 3. Deliverable 3 verdict — `_file_is_empty` whitespace contract — SHIP

Implementation at `bugspec/evidence.py:77-89`: stat→0 returns True; size>4KB
short-circuits to False (defensive against large logs); otherwise reads and
strips. OSError (nonexistent path) → True.

Charter-mandated five cases:

| Input | Expected | Actual | Status |
|---|---|---|---|
| 0-byte file | True | True | PASS |
| `"\n"` (single newline) | True | True | PASS |
| `"   \n  \t\n"` (whitespace only) | True | True | PASS |
| `"real content\n"` | False | False | PASS |
| nonexistent path | True | True | PASS |

Bonus 6th case `test_file_is_empty_large_file_short_circuits_to_false` (5KB of
spaces → False, by design to avoid reading huge logs into memory) also passes
and is correctly documented in the test docstring as an intentional carve-out
from the "whitespace-only is empty" contract. The 4096-byte threshold is a
reasonable trade-off for a stderr-emptiness heuristic.

Full polish suite: 16/16 pass. Full repo suite: 420/420 pass.

## 4. Documentation verdict — CONCERN

### v0.3.2 history entry (DEVELOPMENT_CONTEXT.md:19) — accurate

The single-row entry covers all three fixes:

- **gh fields:** `conclusion`/`detailsUrl` → `bucket`/`link`,
  `CheckResult.conclusion` → `CheckResult.bucket`, `TERMINAL_CONCLUSIONS` →
  `TERMINAL_BUCKETS = {pass, fail, cancel, skipping, stale}`, plus added
  `description` + `event` for fix-prompt context. Accurate vs `ci_check.py`.
- **OK-OK / FAIL-FAILED:** "pre_test_check tree row now renders single
  `← Pre-test check: OK` / `FAIL` instead of `OK OK` / `FAIL FAILED`". Accurate.
- **`_file_is_empty`:** "finally honors its whitespace-only docstring contract
  (most subprocess stderr files end with a single trailing newline and now
  correctly render `(empty)` in the annotated tree)". Accurate.

### Mock-reality divergence lesson — captured

The entry explicitly diagnoses the failure mode: "the v0.3.1 self-Council
missed the bug because the test mocks used the SAME wrong names as the
production code — three layers agreed with each other while disagreeing with
reality." It also documents the remediation: "The new Panelist A charter
mandates live `gh pr checks` verification against a real PR before signoff —
mock-only verification is no longer sufficient for any code path that talks
to an external CLI." This is exactly the structural lesson the charter
required.

### NIT section integrity — INCOMPLETE (CONCERN, not FIX-REQUIRED)

- **Duplication check:** None of the 17 listed NITs duplicate the three bugs
  this instruction fixes (no `OK OK`, no `_file_is_empty`/whitespace, no
  `conclusion`/`bucket` mention in the NIT block). Clean.
- **13 v0.3.1-deferred NITs:** All present — A1/A2/A3 (3), B1/B2/B3/B4 (4),
  C1/C2/C3/C4/C5/C6 (6) = 13. ✓
- **4 carry-forwards:** v0.2.1 B1, v0.2.1 B2, 198 NIT-2 (license field
  discrepancy), 198 NIT-3 (`bugspec show` annotation alignment) = 4. ✓
- **3 v0.3.2 NITs from 200's review:** MISSING. Per
  `reviews/v200_self_council/synthesis.md:52-56` + the "Deferred to v0.3.2"
  block at lines 70-72, instruction 200 deferred three NITs that were
  supposed to land in DEVELOPMENT_CONTEXT.md's "Known v0.3.2 polish NITs"
  section as part of this v0.3.2 release:
    - B-NIT1: `examples/gson_bugs/README.md` profile-default red-regex
      tightening doc gap.
    - B-NIT2: synthetic `1111111` patch index hashes work with `git apply`
      but break `git am`.
    - B-NIT3: scratch branch `/tmp/spotless-check-BUG-00N` in
      `examples/gson_bugs/README.md` workflow is invalid — git branch names
      cannot contain slashes that look like a path with a directory prefix
      that isn't a namespace; `git checkout -b /tmp/...` fails outright.
  Searched for "B-NIT", "1111111", "spotless-check-BUG", "profile-default",
  "patch index", "gson_bugs/README" in DEVELOPMENT_CONTEXT.md — zero hits.
  These are documentation NITs (no code consequence), and v0.3.2's identity
  as a polish + docs release is exactly the moment to record them.

## 5. Per-finding narrative

### CONCERN-1 — 3 NITs from instruction 200's review not transcribed into the "Known v0.3.2 polish NITs" section

**Severity:** CONCERN, not FIX-REQUIRED.

**Why CONCERN, not SHIP:** The charter (item 4, bullet 3) explicitly mandates
"3 v0.3.2 NITs from 200's review … are present." They are not. The author
correctly carried forward the 13 v0.3.1-Council NITs and the 4 older
carry-forwards but missed the most recent batch — the three deferred at
`reviews/v200_self_council/synthesis.md:52-56` and re-listed at lines 70-72
of that same file under "Deferred to v0.3.2."

**Why not FIX-REQUIRED:** These are all documentation NITs (a regex-doc gap,
synthetic patch-index hashes that still work with `git apply`, a scratch
branch name that the operator would notice and adjust). None affects code
behavior. v0.3.2 ships a correct `bugspec check` + correct evidence
rendering — the polish charter's primary deliverables are clean. The fix is
a four-line edit to DEVELOPMENT_CONTEXT.md to append a new subsection.

**Suggested remediation** (after this Council closes, or as a v0.3.2
post-ship docs follow-up):

Append to `ai_context/DEVELOPMENT_CONTEXT.md` after line 146 (end of the
Panelist C subsection), before "Carried forward from earlier deferrals":

```markdown
**From instruction 200's self-Council (gson migration polish):**

- **200-B1** — `examples/gson_bugs/README.md` does not document the
  profile-default red-regex tightening that v0.3.0's profile rework
  introduced. New gson spec authors copy-pasting from the README may emit
  weaker regexes than the profile would have supplied.
- **200-B2** — Patch files under `examples/gson_bugs/patches/` use synthetic
  `1111111` index hashes. These work with `git apply --3way` (the path the
  bugspec workflow uses) but would fail `git am` if a user tried to import
  the patch via a different route.
- **200-B3** — `examples/gson_bugs/README.md` workflow snippet recommends
  `/tmp/spotless-check-BUG-00N` as a scratch branch name; git rejects branch
  names beginning with `/`. Operators following the documented workflow
  verbatim would hit `fatal: 'spotless-check-BUG-001' is not a valid branch
  name` (or similar) at `git checkout -b`.
```

## 6. Optional NITs

- **NIT-1 (style):** The v0.3.2 history-table row is a single 290-word
  paragraph. v0.3.0 and v0.3.1 are similarly dense, so this is consistent
  with the established style, but for the third consecutive dense entry
  consider whether the table format is still the right container or whether
  a "Recent releases" subsection with one bullet list per release would scan
  better. No action requested for v0.3.2.
- **NIT-2 (test docs):** `test_evidence_polish.py` docstring (lines 1-17)
  is well-maintained and explains what each fix covers, including the
  v0.3.2 follow-ons. Good. (Not a finding — calling it out as a positive.)
- **NIT-3 (test coverage gap, optional):** No explicit unit test asserts
  that the OK / FAIL rows render in the *colored* form (i.e., that the
  ANSI green/red wrappers actually wrap the single glyph and not e.g. an
  empty string). The current tests use `no_color=True` so they verify the
  text. A future test could enable color and assert
  `"\x1b[32mOK\x1b[0m"` (or however rich emits it) appears. Low value
  given how unlikely the regression is.

## 7. Final block

```
VERDICT: CONCERN
```

Rationale: code fixes (pre_test_check row de-duplication, `_file_is_empty`
whitespace contract) ship clean — all charter-mandated cases verified, 16/16
polish tests pass, 420/420 repo tests pass, real dry-run confirms the
SKIPPED branch renders correctly, synthesized OK/FAIL renders confirm no
duplication, and the rewritten test_pre_test_progress test correctly scopes
the change. v0.3.2 history entry is accurate and captures the mock-reality
lesson per charter. The single gap is the 3 NITs from instruction 200's
self-Council that should have been transcribed into the "Known v0.3.2
polish NITs" section but weren't — a documentation omission, no code
consequence, four-line fix. CONCERN rather than FIX-REQUIRED because the
gap is purely paperwork and the user can patch DEVELOPMENT_CONTEXT.md in
the same commit before pushing, or defer to a v0.3.2.x docs follow-up
without holding the release.
