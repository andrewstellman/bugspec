# Synthesis — 200 Worker self-Council (2-panelist, lighter)

**SHIP recommendation: YES** — after applying B's FIX-REQUIRED + A's CONCERN pre-push.

## Panel summary

| Panelist | Charter | Initial verdict | After remediation |
|----------|---------|----------------|-------------------|
| A | Docs accuracy + code-claims cross-reference | **CONCERN** (one foot-gun) | **SHIP** (cheat-sheet fix applied) |
| B | Spec/patch migration correctness | **FIX-REQUIRED** (uncommitted patch drift) | **SHIP** (drift reverted from working tree) |

## Panelist A verdict — docs accuracy clean

- **DEVELOPMENT_CONTEXT.md** — PASS.
  - Version chronology (197→v0.2.0, 198→v0.3.0, 199→v0.3.1) matches `git log --oneline -10`.
  - v0.3.x design decisions verifiable against `spec.py` (pre_test_command at BugSpec level, line 239-240) and 10 profile YAMLs (all ship `pre_test: {command: null, suggested_fix: null}`).
- **TOOLKIT.md** — PASS with one foot-gun.
  - BUG-002 walkthrough matches `examples/gson_bugs/specs/002-BUG-002.yaml` exactly.
  - Step numbering verified against `workflow.py` (pass 1 = 1-15 with pre_test_check at step 10; pass 2 = 16/push_branch, 17/open_pr, 18/record_outcome).
  - Path A recovery matches `workflow.py:1280-1338` (`abort_spec`) and FRESH/ABORTED state-equivalence on line 39.
- **NIT-completeness** — 17/17. All 13 v0.3.2 NITs from 199's synthesis (A1-A3, B1-B4, C1-C6) plus 4 carry-forwards (v0.2.1 B1/B2, 198 NIT-2/NIT-3) reproduced in DEVELOPMENT_CONTEXT.md:97-154.
- **Substrate** — `git diff 053daaf -- bugspec/subprocess_runner.py | wc -l = 0` (4-release invariant holds).

### Panelist A CONCERN (C-A1) — RESOLVED PRE-PUSH

**Issue**: TOOLKIT.md cheat sheet (lines 342-349) uses `{test_path}` as placeholder in go-test row, but go-test profile's actual vars are `package` + `test_name`. On copy-paste with substitution, `_SafeFormatDict.__missing__` silently returns empty string → `gofmt -l ` (silent foot-gun).

**Resolution**: Edited the 3 go-test cheat sheet rows in TOOLKIT.md to use `{package}` instead of `{test_path}`. Added preamble parenthetical noting the profile's actual vars. Amended into `e5f7e1f` (local-only commit, safe pre-push).

pytest, jest, rspec cheat-sheet rows are correct (those profiles do have `test_path` as a required var). cargo-test, dotnet-*, sbt rows don't use var substitution. Only go-test had the mismatch.

## Panelist B verdict — spec/patch migrations clean

- **Spec migrations (002/003/004)** all pass cleanly:
  - `bugspec validate` exit 0 for all three.
  - `bugspec show` resolves to byte-identical commands vs pre-migration `673ec12` form (`mvn -pl gson test -Dtest=Bug00NRegressionTest -B`, timeouts 1800, sanity targets unchanged).
  - Profile defaults add `expected_stdout_match_regex` to `red_test` that pre-migration form lacked — strict strengthening, not regression.
- **Patch empirical verification** via `~/Documents/gson-fork` at upstream `004e7a49` with mvn 3.9.9 / Java 21:
  - BUG-002 HEAD form: applies clean, **spotless:check PASS**.
  - BUG-003: applies clean, **spotless:check PASS**.
  - BUG-004: applies clean, **spotless:check PASS**.
  - All three `BUG-00N-fix.patch` apply --check clean.

### Panelist B FIX-REQUIRED (R-B1) — RESOLVED PRE-PUSH

**Issue**: `git status` at HEAD `e5f7e1f` showed an uncommitted local modification to `examples/gson_bugs/patches/BUG-002-regression-test.patch` (45 → 47 lines) that reflowed the 92-char inline `/** Regression test for BUG-002: map write must not silently emit duplicate member names. */` Javadoc into multi-line form. The working-tree form FAILS `mvn -pl gson spotless:check` because google-java-format prefers INLINE Javadoc when content fits in one line (≤100 cols).

**Root cause analysis**: The committed `e5f7e1f` form (45 lines, inline Javadoc) is the verified-Spotless-passing version per B's empirical run. The drift was stray (post-commit), not instruction work — no plausible interpretation favors the multi-line form for sub-100-col content.

**Resolution**: Restored working-tree form to HEAD via `git show HEAD:<path> > <path>` (NOT `git checkout --` per [[feedback_mutation_bite_pycache]] memory). Verified: `git diff HEAD -- <path> | wc -l = 0`. Council artifacts (untracked `reviews/v200_self_council/`) preserved.

### Panelist B NITs (deferred to v0.3.2)

- B-NIT1: Profile-default red regex tightening undocumented in `examples/gson_bugs/README.md`.
- B-NIT2: Patch index hashes are synthetic `1111111` (fine for `git apply`, would break `git am`).
- B-NIT3: README workflow recommends `/tmp/spotless-check-BUG-00N` as branch name — slashes invalid in git branch names; documented workflow would fail `git checkout -b`.

## Key panel agreements

1. **All 3 spec migrations** resolve to byte-identical commands vs pre-migration form (B confirmed via `git show 673ec12:…` diff).
2. **All 3 patches** pass `mvn -pl gson spotless:check` empirically on real gson-fork at upstream `004e7a49`.
3. **All 13 v0.3.2 NITs** from 199 synthesis reproduced in DEVELOPMENT_CONTEXT.md (A confirmed line-by-line).
4. **Version chronology + design decisions** accurate vs git log + code (A confirmed).
5. **Substrate byte-equal** vs `053daaf` (5-release invariant — v0.1.0 → v0.2.0 → v0.3.0 → v0.3.1 → v0.3.1+docs).
6. **All 411 tests** still pass (no code changes, expected).

## v0.3.2 polish backlog additions from this Council

From Panelist B (3 new):
- B-NIT1: profile-default red regex tightening doc gap in `examples/gson_bugs/README.md`
- B-NIT2: patch index hashes are synthetic `1111111` (breaks `git am`)
- B-NIT3: README scratch branch name `/tmp/spotless-check-BUG-00N` invalid in git

(Panelist A's foot-gun handled pre-push, so it doesn't appear in this list.)

## Recommendation

**SHIP** — after applying B's FIX-REQUIRED (revert working-tree drift on BUG-002 patch) and A's CONCERN (go-test cheat sheet vars). Both done pre-push.

The committed `e5f7e1f` itself was correct; B's FIX-REQUIRED was about uncommitted post-commit drift that B then verified would break Spotless. Reverting working tree to HEAD form solves it cleanly. A's CONCERN was a single 3-line cheat-sheet edit and amends into the same commit (local-only amend, safe).

Push to origin/main authorized per instruction's "## Push exception" clause.

The 200 docs-refresh meets the institutional-knowledge goal: a fresh agent reading `ai_context/DEVELOPMENT_CONTEXT.md` + `ai_context/TOOLKIT.md` can now follow the BUG-001 case study end-to-end, understand the v0.3.x design rationale (including rejected options), file a PR from scratch with the operator walkthrough, and know which cheat-sheet `pre_test_command` corresponds to which target-repo style enforcer.
