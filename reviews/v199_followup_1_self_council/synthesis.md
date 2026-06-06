# Synthesis — 199-followup-1 Worker self-Council (2-panelist)

**SHIP recommendation: YES** — after applying B's CONCERN remediation (3 NITs from 200 synthesis transcribed into v0.3.2 polish NITs section). A's verdict SHIP unconditional.

## Panel summary

| Panelist | Charter | Initial verdict | After remediation |
|----------|---------|----------------|-------------------|
| A | Live gh field-name verification | **SHIP** | (unchanged) |
| B | Cosmetic polish + docs accuracy | **CONCERN** (NIT-list gap) | **SHIP** (3 NITs transcribed) |

## Panelist A verdict — Live gh verification PASS

The whole point of this instruction's new Panelist A charter was to verify against the LIVE gh CLI, not against mocks. The original 199 self-Council passed because production code + test mocks + Panelist B all agreed with the wrong instruction; reality (`gh pr checks`) was the only voice in disagreement. Panelist A's review confirms reality now agrees.

### Step 1 — Live gh sanity (load-bearing test)
```bash
gh pr checks 3036 --repo google/gson \
  --json name,state,bucket,startedAt,completedAt,link,workflow,description,event
```
**Result**: 20 rows returned with `bucket`/`link` keys; exit 0; no "Unknown JSON field" error.

### Step 2 — Old field names DO fail
```bash
gh pr checks 3036 --repo google/gson --json conclusion 2>&1 | head -3
# Unknown JSON field: "conclusion"

gh pr checks 3036 --repo google/gson --json detailsUrl 2>&1 | head -3
# Unknown JSON field: "detailsUrl"
```
**Result**: Both error as expected. **The v0.3.1 bug is real and the v0.3.2 fix is correct.**

### Step 3 — Code review
| Check | Result |
|---|---|
| `_GH_JSON_FIELDS` byte-identical to charter | ✓ |
| `TERMINAL_BUCKETS = {"pass","fail","cancel","skipping","stale"}` | ✓ |
| Row extraction reads `bucket` and `link` | ✓ |
| `fix_prompt.py:307` failure filter `c.bucket == "fail"` | ✓ |
| Remaining `conclusion`/`detailsUrl` mentions | only in changelog docstrings (legitimate historical reference) |

### Step 4 — Live `bugspec check` (non-watch)
**Result**: 20-row Rich table renders (17 success + 3 skipped); exit 0.

### Step 5 — Live `bugspec check --watch`
**Result**: Single frame (all_terminal), clean exit; exit 0.

### Step 6 — Test mocks use real field names
- `tests/test_check_command.py:_gh_check_row` uses `bucket=` kwarg + `link` field + real-shape values (`"pass"`, `"fail"`, `"cancel"`, `"skipping"`)
- `pytest tests/test_check_command.py` → 20/20 pass
- Full suite → 420/420 pass

### Step 7 — Substrate
```bash
git diff 053daaf -- bugspec/subprocess_runner.py | wc -l
       0
```
**5th release frozen** (v0.1.0 → v0.2.0 → v0.3.0 → v0.3.1 → v0.3.2).

### Bucket-value mapping verification
Live PR #3036 emits `{pass: 17, skipping: 3}`. Both correctly categorized through `bucket_to_category()`. `cancel` and `stale` not exercised on this PR; covered structurally by uniform dict dispatch + unit tests.

### Panelist A NITs (non-blocking)
- A-NIT1: Charter referenced helper as `_make_check_row`; actual name is `_gh_check_row` (cosmetic).
- A-NIT2: Unit tests cover `pass`/`fail`/`pending`; live PR exercises `skipping`; `cancel`/`stale` have no dedicated unit test (uniform dispatch, low risk).
- A-NIT3: Watch loop on already-terminal PR exits immediately on first frame (intended behavior).

## Panelist B verdict — Polish + docs clean (with NIT-list gap)

### Deliverable 2: pre_test_check OK/FAIL render
- `bugspec/evidence.py:278-333` — pre_test_check row now emits single `← Pre-test check: OK` / `SKIPPED` / `FAIL`.
- Verified empirically via real `bugspec process --dry-run` (SKIPPED branch) AND direct synthetic render (OK + FAIL branches).
- No `OK OK` / `FAIL FAILED` anywhere in rendered output.

### Deliverable 3: `_file_is_empty` whitespace contract
- `bugspec/evidence.py:77-89` — all 5 charter-mandated cases hold:
  - 0-byte file → True ✓
  - `"\n"` → True ✓
  - `"   \n  \t\n"` → True ✓
  - `"some real content"` → False ✓
  - Nonexistent path → True ✓
- Bonus: large-file (>4 KB) short-circuit returns False (defensive against reading large logs into memory).

### Test suite
- 16/16 polish tests pass; full repo 420/420.
- Rewritten `test_evidence_renders_pre_test_check_failed` correctly asserts "FAIL appears once + 'FAIL FAILED' does NOT".
- `Progress.pre_test_check_failed` (separate banner code path) still legitimately emits "FAILED" — untouched.

### Documentation
- v0.3.2 entry at line 19 accurately describes all 3 fixes.
- **Mock-reality divergence lesson explicitly captured**: "three layers agreed with each other while disagreeing with reality" + "mock-only verification is no longer sufficient for any code path that talks to an external CLI."
- 13 v0.3.1-deferred NITs (A1-A3, B1-B4, C1-C6) + 4 carry-forwards (v0.2.1 B1/B2, 198 NIT-2/3) all present.

### Panelist B CONCERN (B-C1) — RESOLVED PRE-PUSH

**Issue**: 3 NITs deferred to v0.3.2 in `reviews/v200_self_council/synthesis.md:52-56` (200 B-NIT1 README profile-default regex doc gap; 200 B-NIT2 synthetic `1111111` patch index hashes break `git am`; 200 B-NIT3 invalid `/tmp/spotless-check-BUG-00N` branch name) were NOT transcribed into DEVELOPMENT_CONTEXT.md's "Known v0.3.2 polish NITs" section. Charter item 4 required them.

**Resolution**: Appended a new "From 200 self-Council (Panelist B)" subsection to the v0.3.2 NITs list. ~10 lines markdown. Bundled into the follow-on Council-artifacts commit (NOT amended into `bcb6448` since separate commits give cleaner history).

## Key panel agreements

1. **gh field-name fix is correct and verified against the live `gh pr checks` CLI** — Panelist A ran the load-bearing test.
2. **OK-OK + FAIL-FAILED duplicates are gone** — Panelist B confirmed via real dry-run + synthetic render.
3. **`_file_is_empty` whitespace contract** holds for all 5 charter inputs.
4. **Substrate byte-equal** vs `053daaf` (5-release invariant).
5. **420/420 tests pass.**
6. **Mock-reality divergence lesson** captured in DEVELOPMENT_CONTEXT.md.

## Methodology lesson absorbed

The instruction itself documents the failure mode: "production code + test mocks + Panelist B all agreed with the wrong instruction; reality (`gh` CLI) was the only voice in disagreement." The remediation is now structural: the Panelist A charter for any code path that talks to an external CLI MUST include a live verification step. Mocks confirm structure; live calls confirm reality.

## Recommendation

**SHIP** — after applying B's CONCERN remediation (NIT-list transcription). A's verdict was SHIP unconditional.

Push to origin/main authorized per instruction's "## Push exception" clause.

The v0.3.2 release restores `bugspec check` to working order against real `gh pr checks` output, removes two cosmetic gaffes (duplicate OK / blank empty-file annotations), and most importantly: the new Panelist A charter shape (live external verification required for CLI-integration code) prevents this class of bug from recurring.
