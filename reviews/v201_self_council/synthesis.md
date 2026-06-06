# Synthesis — 201 Worker self-Council (3-panelist)

**Verdict reaffirmed: FIX-REQUIRED** — but the FIX-REQUIRED locus is the gson-fork branches + live PRs (rename+tighten never force-pushed) + the bugspec source tests' Section-D weaknesses. The fix patches themselves are SHIP.

## Panel summary

| Panelist | Charter | Verdict | Key contribution |
|----------|---------|---------|------------------|
| A | Test quality (independent adversarial critique) | **FIX-REQUIRED on review's Section D** | 2 substantive missed scenarios (type-token dispatch + Map complex-path); added to RECOMMENDATIONS as #11 + #12 |
| B | Cross-state alignment | **FIX-REQUIRED on underlying state, not on review** | All 8 drift items reproduced + sharper diagnosis of BUG-002 amend (committer-date-only); nothing missed; 2 prose NITs |
| C | Fix correctness against gson source | **SHIP** | Both fix patches sound against upstream/main@004e7a49; one narrow caveat already covered by PR body |

## Panelist A verdict — Section D missed scenarios

Panelist A performed the adversarial critique INDEPENDENTLY before reading the main review's Section D, then compared. The main review caught 5 of A's 8 BUG-001 scenarios and the 2 dominant BUG-002 items, but missed:

**BUG-001:**
- `Number.class` type-token dispatch routing may differ from `BigDecimal.class` — test could green on a fix that addresses only the Number-typed path
- Literal string `"null"` satisfies `assertThat(s).isNotNull()` — value-shape oracle missing
- toJson/toJsonTree AGREEMENT assertion (the bug's defining contract) under-foregrounded

**BUG-002:**
- `Map<Object, String>` may route through Gson's complex-key dispatch (array-form) rather than object-form — test may not exercise the bug's locus at all
- `indexOf("\"k\":")` brittle to pretty-printing/strictness changes that the test never pins

**Cross-cutting**: both tests share an unstated assumption that the type tokens dispatch through the bug's actual code path under current Gson defaults. Neither test pins the dispatch. This is the most likely future regression vector and was not raised systematically in the main review.

**Action**: Added as Recommendations #11 + #12 in the main review; added to Operator next-steps as items #10 + #11.

## Panelist B verdict — Underlying state FIX-REQUIRED, review itself accurate

B re-ran every command from Sections A + B + C and reproduced all 8 drift items the main review reports:

| # | Drift | Source-of-truth | Out-of-sync location |
|---|-------|-----------------|---------------------|
| D1 | BUG-001 test file content | bugspec source post-rename | fork branch has OLD `Bug001RegressionTest.java` |
| D2 | BUG-002 test file content | bugspec source post-rename | fork branch has OLD `Bug002RegressionTest.java` |
| D3 | PR #3035 headRefOid | should match latest local | matches pre-rename SHA `347dd913` |
| D4 | PR #3036 headRefOid | should match latest local | matches pre-rename origin SHA `950fcb5e` |
| D5 | PR #3035 body | should reference new class name | still says `Bug001RegressionTest` |
| D6 | PR #3036 body | should reference new class name | still says `Bug002RegressionTest` |
| D7 | BUG-001 spec `green_commits[0].message` body | should match renamed class | still says `Bug001RegressionTest now passes` |
| D8 | BUG-002 local-vs-origin | should agree | local `29ce79db` vs origin `950fcb5e` — identical trees, committer-date-only diff (4h11m) → unambiguous `--amend` signature |

**Found NOTHING the main review missed.** Per instruction's literal rule, verdict on review-itself is not FIX-REQUIRED. But underlying state IS FIX-REQUIRED — operator must force-push renamed+tightened tests + update PR bodies before BUG-003/004 ship.

**Panelist B's 2 prose-accuracy NITs:**
1. Marcono1234 inline-comment timestamp in main review is `23:29:53Z`; actual GitHub timestamps are `23:19:27Z` (L16) and `23:24:11Z` (L24).
2. BUG-002 amend characterization could be sharpened to "committer-date only (4h11m later), author-date identical → unambiguous `git commit --amend` signature".

(Not propagated into the main review report's prose since they're non-verdict-changing and the synthesis section captures the corrections.)

## Panelist C verdict — Fix patches SHIP

C verified both fix patches against `google/gson@main` (upstream `004e7a49`, matches spec's `expected_head_sha`):

### #3035 (BUG-001, JsonTreeWriter BigDecimal/BigInteger)
- Patch applies cleanly
- PR-body root-cause + fix descriptions accurate against patch
- `JsonWriter.alwaysCreatesValidJsonNumber` precedent confirmed at `JsonWriter.java:730-741` exactly as cited
- No regression on `float`/`double`/`long`/`Integer`/`Float`/`Double`/`LazilyParsedNumber` paths — all still hit `doubleValue()` oracle
- Minor stylistic: patch uses `instanceof BigDecimal` (catches subclasses) vs `JsonWriter`'s `c == BigDecimal.class` (exact); harmless because malformed subclasses still get caught downstream

### #3036 (BUG-002, MapTypeAdapterFactory dup-key write)
- Patch applies cleanly
- Both write paths (non-complex object + complex-array-fallback object) get HashSet check; complex-key array path correctly left alone
- Read-side line cites verified exact; write-side cites have ~1-line drift but region accurate
- **Narrow regression caveat** (NOT a blocker): `serializeNulls=false` (default) + non-String key + colliding `toString()` + null value combo. Pre-fix produced valid `{"k":"v2"}` (null+name silently dropped); post-fix throws `JsonSyntaxException` even though output would have been valid. Genuinely narrow; PR body's backwards-compat note already covers the spirit.

### Cross-PR
- Patches touch disjoint files; stacked-apply clean
- Positive composed scenario: `Map<Number,V>` with BigDecimal + Integer both stringifying to "1" now goes BigDecimal-accepted (BUG-001) → Integer-name-collision-throws (BUG-002), end-to-end correct.

## Key panel agreements

1. **5-way drift is real** (bugspec source ↔ fork branch ↔ PR head SHA ↔ PR body ↔ spec green_commits message). Confirmed by both the main review and Panelist B.
2. **Fix patches will land cleanly** once the test code reaches the PRs (Panelist C).
3. **Section D has gaps** the main review missed — both around type-token dispatch (the same root issue for BUG-001 and BUG-002) (Panelist A).
4. **PR #3035 has live maintainer feedback** (Marcono1234) on the EXACT weak pattern the rename was supposed to fix — those tightening edits exist only in bugspec source, not on the PR.
5. **Until force-push lands**: BUG-003 / BUG-004 should NOT ship.

## Final recommendation

**FIX-REQUIRED.** Operator action required (12 items now, ordered in main review's Operator next-steps section). The fix patches themselves are sound; what's needed is the rename+tighten propagation to the gson-fork branches + live PRs, with Panelist A's 2 additional tightenings incorporated before the force-push.
