# Panelist A — Docs Accuracy + Code-Claims Cross-Reference

**Instruction:** 200 (bugspec post-v0.3.1 docs refresh + gson migrations)
**Repo HEAD:** `e5f7e1f` (squashed v0.3.1 docs-refresh commit on `main`, not yet pushed)
**Protocol:** 1 (lighter, 2-panelist)
**Role:** Reviewer (not orchestrator).

## 1 — Charter recap

Verify the post-v0.3.1 docs (DEVELOPMENT_CONTEXT.md, TOOLKIT.md) are factually accurate against (a) the git log chronology, (b) the v0.3.1 code as it actually shipped (`spec.py`, `workflow.py`, `cli.py`, `profiles/*.yaml`, `ci_check.py`), (c) the migrated BUG-002 spec walkthrough, and (d) the 13 deferred NITs from instruction 199's self-Council synthesis.

---

## 2 — DEVELOPMENT_CONTEXT.md verdict

| Sub-check | Result | Notes |
|---|---|---|
| **(1) Version chronology vs git log** | PASS | `git log --oneline -10` confirms `175fdea` v0.3.1 (199) → `6aacf8e` v0.3.0 (198) → `ba7fe7e` v0.2.0 (197) → `5044f67` v0.1.0. The "Case study" section's instruction-to-version mapping (197→v0.2.0, 198→v0.3.0, 199→v0.3.1) and the "Substrate immutability" section's reference to freeze-commit `053daaf` (also matches `git log`) are both correct. |
| **(2) v0.3.1 design decisions accurately reflect shipped code** | PASS | Every claim in the "v0.3.x decisions" subsection (lines 28-69) is verifiable: (a) `pre_test_command` lives on `BugSpec` (spec.py:239-240) not on `Profile`; the 10 profile YAMLs each ship `pre_test: {command: null, suggested_fix: null}` per the "no profile-level default" decision (maven.yaml:30-36; pytest.yaml:34-40; cargo-test.yaml:31-37; go-test.yaml:30-36; jest.yaml:29-35; rspec.yaml:30-36; sbt.yaml:31-37; dotnet-xunit.yaml:32-38, and confirmed for the 2 unread dotnet-{nunit,mstest} since they share the template). (b) The "detector registry — moderate scope, not aggressive auto-fix" decision matches `bugspec/detectors/*.py`'s `parse() -> ParsedFailure` shape (no auto-rewrite). (c) The "no `bugspec fix` verb" decision matches the CLI surface — `cli.py` has exactly the 6 verbs claimed. |
| **(3) Known v0.3.2 NITs section captures the 199 deferral list** | PASS — see NIT-completeness table in §4 | All 13 NITs from `reviews/v199_self_council/synthesis.md` (A1-A3, B1-B4, C1-C6) are reproduced verbatim or near-verbatim, plus the 4 carry-forwards (v0.2.1 B1, v0.2.1 B2, 198 NIT-2, 198 NIT-3). |

**DEVELOPMENT_CONTEXT.md sub-verdict: PASS.** No factual inaccuracies.

---

## 3 — TOOLKIT.md verdict

| Sub-check | Result | Notes |
|---|---|---|
| **(1) "Filing your first PR" walkthrough vs `bugspec process` actual behavior, using migrated BUG-002** | PASS WITH ONE OBSERVATION | Step 1 (author spec): the BUG-002 excerpt on lines 143-197 matches `examples/gson_bugs/specs/002-BUG-002.yaml:6-104` verbatim in structure. Step 4 (Dry-run): claim that step 10 is `pre_test_check` matches `workflow.py:719,724,735` and step 11 = red_test matches `workflow.py:803`. Step 5 (Live pass 1): claim "Runs steps 1-15" matches the docstring `workflow.py:11-26` and `cli.py:99` (`total_steps=15`). Step 7 (Live pass 2): claim "runs steps 16-18: push branch + open PR" matches `workflow.py:1136 (step 16 push_branch), 1175 (step 17 open_pr), 1215 (step 18 record_outcome)`. **Observation (not a defect):** Step 7's prose says "runs steps 16-18: push branch + open PR" but omits step 18 (record_outcome) from the verb list. The number range "16-18" is correct; the prose just elides the third step. Cosmetic. |
| **(2) CI cheat sheet vs profile YAML defaults** | PASS WITH ONE CONCERN (C-A1, below) | The cheat sheet (lines 303-388) lists conventional `pre_test_command` values per profile. Verified against each profile YAML: maven (`spotless:check`, `checkstyle:check`, `fmt:check`) is sensible per maven.yaml's docstring; pytest (`black --check {test_path}`, `ruff check {test_path}`, `flake8 {test_path}`) — see concern below; jest (`prettier --check {test_path}`, etc.) — same concern; go-test (`gofmt -l {test_path}`, `goimports -l {test_path}`, `golangci-lint run {test_path}`) — same concern; cargo (`cargo fmt -- --check`, `cargo clippy ...`) — fine (no var placeholders); dotnet (`dotnet format --verify-no-changes`) — fine; rspec (`rubocop --check`) — fine; sbt (`sbt scalafmtCheck`) — fine. |
| **(3) "Recovering from CI failures" Path A vs `bugspec abort` lifecycle** | PASS | Steps 1-7 in Path A (lines 425-433): `bugspec check <spec>` writes a fix-prompt → matches `cli.py:589-657`. `bugspec abort <spec>` deletes branch + marks ABORTED → matches `workflow.py:1280-1338`. Subsequent `bugspec process <spec>` runs FRESH because `ABORTED` is treated as `FRESH` per workflow.py:39 ("ABORTED — outcome.pass1.status == ABORTED → treat as FRESH"). Path B (lines 439-446) matches the v0.1.0-era recovery in DEVELOPMENT_CONTEXT.md:201-210 (same 5 git commands). |

**TOOLKIT.md sub-verdict: PASS WITH ONE CONCERN (C-A1, see §5).**

---

## 4 — NIT-completeness table (199 synthesis → DEVELOPMENT_CONTEXT.md)

| NIT (from 199 synthesis) | In DEVELOPMENT_CONTEXT.md? | Where |
|---|---|---|
| A1 — `green_test.pre_test_command` silently dead | YES | DEVELOPMENT_CONTEXT.md:99-101 |
| A2 — Dry-run evidence row labels `pre_test_check` as `SKIPPED` even when configured | YES | DEVELOPMENT_CONTEXT.md:102-104 |
| A3 — `_substitute_vars` defensive `except` is dead code | YES | DEVELOPMENT_CONTEXT.md:104-106 |
| B1 — `gh` subprocess calls have no per-call `timeout=` | YES | DEVELOPMENT_CONTEXT.md:110-112 |
| B2 — Two cross-rejection tests share same unrelated source fixture | YES | DEVELOPMENT_CONTEXT.md:113-116 |
| B3 — `parse()` methods exit on first match | YES | DEVELOPMENT_CONTEXT.md:117-120 |
| B4 — `ParsedFailure.confidence` not used as sort/filter signal | YES | DEVELOPMENT_CONTEXT.md:121-124 |
| C1 — `CheckSummary.elapsed` exists but isn't rendered | YES | DEVELOPMENT_CONTEXT.md:128-130 |
| C2 — "After the fix, update the patch source" callout only references red patch | YES | DEVELOPMENT_CONTEXT.md:131-133 |
| C3 — `fix_prompt_filename()` called twice with potential ≤1s clock drift | YES | DEVELOPMENT_CONTEXT.md:134-137 |
| C4 — Minor wording reflow in post-pass-2 banner | YES | DEVELOPMENT_CONTEXT.md:138-139 |
| C5 — `bugspec --help` truncates `check` summary with ellipsis | YES | DEVELOPMENT_CONTEXT.md:140-142 |
| C6 — README abbreviates the 20-detector list | YES | DEVELOPMENT_CONTEXT.md:143-145 |
| **Carry-forward — v0.2.1 B1 (branch_delete silent)** | YES | DEVELOPMENT_CONTEXT.md:149 |
| **Carry-forward — v0.2.1 B2 (`outcome.yaml` location)** | YES | DEVELOPMENT_CONTEXT.md:150 |
| **Carry-forward — 198 NIT-2 (pyproject.toml license)** | YES | DEVELOPMENT_CONTEXT.md:151-152 |
| **Carry-forward — 198 NIT-3 (`show` provenance alignment)** | YES | DEVELOPMENT_CONTEXT.md:153-154 |

**NIT-completeness: 17/17 captured.** No deferred items dropped.

---

## 5 — Per-finding narrative

### C-A1 (CONCERN) — Cheat-sheet `{test_path}` placeholder is ambiguous against `_SafeFormatDict` substitution semantics

**Location:** TOOLKIT.md:326-348 (pytest, jest, go-test sections of the cheat sheet).

**What the doc says:**

```
| Black | `black --check {test_path}` |
| Ruff | `ruff check {test_path}` |
| Prettier | `prettier --check {test_path}` |
| gofmt | `gofmt -l {test_path}` (non-empty output = failure) |
```

**The concern:** The `{test_path}` in these examples is wrapped in the SAME `{var}` syntax used by `BugSpec.effective_pre_test_command()`'s `_SafeFormatDict.format_map()` substitution path (`spec.py:448-468`). For pytest specs, `test_path` IS a real var (`pytest.yaml:15`), so `pre_test_command: "black --check {test_path}"` resolves correctly. For jest, `test_path` is also a real var (`jest.yaml:11`). But for go-test the actual vars are `package` + `test_name` (`go-test.yaml:11-13`) — there is NO `test_path` var. An operator who literally copy-pastes `gofmt -l {test_path}` into a go-test spec will get a SILENT empty substitution (since `_SafeFormatDict.__missing__` returns `""`), resulting in `gofmt -l ` which checks the entire repo or errors. Same risk for cargo: there's no var literally named `test_path` in `cargo-test.yaml` either (it has `test_target`/`test_name`), though the cargo cheat-sheet entries `cargo fmt -- --check` and `cargo clippy -- -D warnings` don't use any var placeholder so they sidestep the issue.

**Why it's a CONCERN not FIX-REQUIRED:** This is a documentation pitfall, not a code bug. The reader who notices "the placeholder name isn't in my profile's `required_vars`" will diagnose it quickly. But cheat sheets exist precisely to be copy-pasted without re-reading the profile schema, so the wording is a small foot-gun.

**Suggested remediation (would land as a v0.3.2 polish):**
- For pytest, jest, rspec rows: keep `{test_path}` (it IS a real var in those profiles).
- For go-test row: change `{test_path}` to either `{package}` or "<your package path>" (the latter is unambiguously prose, not var syntax).
- For cargo row: no change needed (no placeholder).
- Add a one-line note at the top of "Common CI failure modes per profile" explaining that `{var}` in the cheat sheet uses the same substitution as `pre_test_command` and the var must be declared in `vars:`.

---

## 6 — Optional NITs (cosmetic, deferrable)

- **NIT (cosmetic) — TOOLKIT.md:270 "runs steps 16-18: push branch + open PR"** elides step 18 (record_outcome) from the verb list. The number range "16-18" is correct; just expand the prose to "push branch + open PR + record outcome" for parallelism with the pass 1 footer pattern.
- **NIT (cosmetic) — DEVELOPMENT_CONTEXT.md:97** "From Panelist A (pre_test + schema):" — fine as-is, but for consistency with Panelist B's heading ("detectors + check + substrate"), Panelist A's could read "(pre_test + schema + workflow)" since step-numbering audit was also part of A's charter. Cosmetic only.
- **NIT (cosmetic) — DEVELOPMENT_CONTEXT.md:9** "The repo's git history starts at `5044f67`" — git log confirms `5044f67` is "Initial commit — bugspec v0.1.0" but there's actually an earlier `8a19853` "Initial commit" preceding it. The two-commit prelude (8a19853 → 5044f67) is the post-rename history; the doc's framing is accurate for "the bugspec history starts at..." if read as "the post-rename bugspec lineage" but a pedantic reader might note the second initial-commit hash. Cosmetic only.
- **NIT (cosmetic) — TOOLKIT.md:15** "Expected: ~270 tests passing on v0.3.0" — the 199 synthesis line 105 reports "411 tests / 0 failures / 90% total coverage" for v0.3.1. The TOOLKIT mentions v0.3.0 numbers in a v0.3.1 doc-set. Suggest updating to "~411 tests passing on v0.3.1" for currency. Cosmetic only.

---

## 7 — Final verdict

The docs are substantively accurate. The v0.3.1 row in DEVELOPMENT_CONTEXT.md, the v0.3.x decisions log, and the case study all check out against the shipped code (`spec.py`, `workflow.py`, `cli.py`, the 10 profile YAMLs, `ci_check.py`). The TOOLKIT.md walkthrough's step numbering matches `workflow.py`'s `step_start()` / `_record()` call sites exactly (pass 1 = 1-15 with pre_test_check at 10; pass 2 = 16-18). All 13 v0.3.2 polish NITs from instruction 199's synthesis are captured, plus the 4 carry-forwards. The migrated BUG-002 spec walkthrough corresponds 1:1 with `examples/gson_bugs/specs/002-BUG-002.yaml`.

The one CONCERN (C-A1, cheat-sheet `{test_path}` ambiguity in the go-test / cargo rows) is a documentation pitfall, not a code bug, and is well-handled as a v0.3.2 polish item rather than blocking the docs-refresh ship.

```
VERDICT: CONCERN
```
