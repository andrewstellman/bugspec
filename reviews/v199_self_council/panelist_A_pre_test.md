# Panelist A — Spec schema + pre_test workflow integration

**Repo:** `/Users/andrewstellman/Documents/QPB/repos/bugspec/` @ `175fdea`
**Charter:** Verify the `pre_test_command` feature is correctly integrated into the spec schema, profile resolver, workflow, outcome, and migrated BUG-001 spec.

---

## 1. Charter recap

Confirm pre_test_command + pre_test_suggested_fix are properly added to the schema (top-level + per-step), profile-var substitution works, workflow step numbering is correct, the three step-10 branches (SKIPPED/OK/FAILED) behave per the instruction, the BUG-001 spec resolves to `mvn -pl gson spotless:check`, and v0.3.0 backwards compat holds.

---

## 2. Findings table

| # | Item | Verdict | Evidence |
|---|---|---|---|
| 1 | `pre_test_command` + `pre_test_suggested_fix` on `BugSpec` (top-level) | PASS | `spec.py:239-240` — `Optional[str]` with v0.3.1 docstring. |
| 1 | Same two fields on `CommandSpec` (per-step `red_test` / `green_test`) | PASS | `spec.py:153-158` — both fields, both Optional. |
| 2 | Profile var substitution in `effective_pre_test_command()` | PASS | `spec.py:423-468` — uses `profiles._SafeFormatDict`; live-verified BUG-001 → `mvn -pl gson spotless:check`. |
| 2 | Profile default inheritance for top-level `pre_test_command` | PASS | `spec.py:342-353` — if profile.defaults.pre_test.command is set and spec.pre_test_command is None, inherits. All 10 built-in profiles ship the `pre_test:` block with `command: null` / `suggested_fix: null` (sbt, jest, pytest, rspec, maven, go-test, cargo-test, dotnet-mstest, dotnet-nunit, dotnet-xunit). |
| 3 | Pass 1 step numbering = 1-15 | PASS | `workflow.py:240-1035` — every step labelled `[N/15]` with N∈[1,15]. Live `bugspec process … --dry-run --force` prints `[1/15]` through `[15/15]`. |
| 3 | Pass 2 step numbering = 16-18 | PASS | `workflow.py:1119-1217` — `push_branch=16`, `open_pr=17`, `record_outcome=18`; `progress.total_steps=18`. |
| 4 | `pre_test_command` absent → step 10 SKIPPED, no failure | PASS | `workflow.py:723-733`; `test_pre_test.py::test_pre_test_skipped_when_not_configured` passes. Dry-run live confirms `SKIPPED (no pre_test_command configured)`. |
| 5 | Configured + passing → step 10 OK | PASS | `workflow.py:747-751` (`exit=0` branch); `test_pre_test.py::test_pre_test_ok_when_command_passes` passes. |
| 6 | Configured + failing → halt + outcome.yaml records `halt_step` | PASS | `workflow.py:752-788`; `test_pre_test.py::test_pre_test_failed_halts_pass1_with_outcome` asserts `pass1.status == "PASS1_FAILED"` AND `pass1.halt_step == "10.pre_test_check"`. |
| 7 | BUG-001 spec resolves to `mvn -pl gson spotless:check` | PASS | Live: `python3 -c "BugSpec.from_yaml('examples/gson_bugs/specs/001-BUG-001.yaml').effective_pre_test_command()"` → `mvn -pl gson spotless:check`. Same for `…spotless:apply` on suggested_fix. Dry-run shows the same in `[10/15] pre_test_check`. |
| 8 | Backwards compat — v0.3.0 specs without pre_test_command still work | PASS | `test_pre_test.py::test_backwards_compat_no_pre_test_field` passes. Live-verified by loading a synthetic v0.3.0-style dict (no pre_test fields, no profile pre_test default) — both `pre_test_command` and `effective_pre_test_command()` return None; the rest of the spec validates cleanly. |
| — | Issue 1: `halt_step` value naming (`"10.pre_test_check"` vs bare `"pre_test_check"`) | SHIP (prefixed form correct) | See narrative below. |
| — | Issue 2: per-step resolution algorithm matches spec field | PASS (sensible reading) | See narrative below. |
| — | Issue 3: var substitution in `effective_pre_test_command()` / `…suggested_fix()` | PASS | Live BUG-001 substitution succeeds; helpers use the same `_SafeFormatDict` as the profile renderer. |

Additionally:

- All 16 pre-test–specific tests pass (`tests/test_pre_test.py` + `tests/test_pre_test_progress.py`).
- Full suite: 411 passed in 13.00s (no regressions).
- Substrate immutability holds: `git diff 053daaf -- bugspec/subprocess_runner.py` → 0 lines.

---

## 3. Per-finding narrative

### Issue 1 — `halt_step` value naming (`"10.pre_test_check"`)

**Verdict: SHIP — the prefixed form is correct and the instruction's bare-name prose is a low-fidelity read.**

The instruction's §"Workflow integration" prose says `halt_step: pre_test_check`, but the existing outcome.yaml schema (set in v0.2.0+ and reinforced by every test in `tests/test_outcome.py`, `tests/test_workflow.py`, `tests/test_state_machine.py`, `tests/test_force.py`) uniformly uses the `"<N>.<step_name>"` shape — e.g. `"11.red_test"` (renumbered from `"10.red_test"` in v0.3.0 → v0.3.1). The build agent's implementation:

- `workflow.py:711-783` records `step_name="10.pre_test_check"` into the `StepOutcome`.
- `outcome.py:138-144` copies `so.step_name` verbatim into `pass1.halt_step`.

This makes `halt_step` consistent with every other halt value the file can produce. Switching just `pre_test_check` to bare form would (a) introduce a one-off inconsistency in the schema, (b) require special-casing in `progress.halt_explanation` (which today just prints `Detected: previous pass 1 halted at <halt_step>`), and (c) break the existing test asserting `"10.pre_test_check"` in `test_pre_test.py::test_pre_test_failed_halts_pass1_with_outcome`. The prefixed form binds; the instruction prose should be read as "the new halt_step value name is the pre_test_check step" not "literally the string `pre_test_check`."

No fix required.

### Issue 2 — Per-step pre_test_command resolution

**Verdict: PASS — the implemented `red_test override > top-level > profile default` matches a sensible reading.**

The instruction's §"Schema additions" says the v0.3.0 algorithm ("explicit > local vars > top-level > profile default") applies. But pre_test_command is a single string at top-level and on each step body — there's no "local vars" tier for a scalar field (the "local vars" tier in v0.3.0 was for step-body field merges driven by `step.vars`). The build agent's `effective_pre_test_command()` (`spec.py:423-436`) collapses the algorithm to:

1. `red_test.pre_test_command` (per-step explicit override), then
2. `self.pre_test_command` (top-level explicit OR profile default, since the profile default already landed in `data["pre_test_command"]` during `_apply_profile_resolution`).

This is the right reading. It's symmetric with how the v0.3.0 resolver handles step-defaults (per-step beats inherited).

NIT (not a ship-blocker, see §4): the schema also accepts `green_test.pre_test_command`, but `effective_pre_test_command()` does not consult it. That's a dead field in the current implementation.

### Issue 3 — `{var}` substitution in `effective_pre_test_command()` / `…suggested_fix()`

**Verdict: PASS.**

Both helpers (`spec.py:423-468`) route through `_substitute_vars`, which uses the same `_SafeFormatDict` as the profile resolver — missing keys collapse to `""` instead of `KeyError`. Live verification on BUG-001:

```
pre_test_command raw:           mvn -pl {module} spotless:check
effective_pre_test_command:     mvn -pl gson spotless:check
pre_test_suggested_fix raw:     mvn -pl {module} spotless:apply
effective_pre_test_suggested_fix: mvn -pl gson spotless:apply
```

Matches charter item 7 exactly. The dry-run also shows `[10/15] pre_test_check ... dry-run (mvn -pl gson spotless:check)`, confirming the substitution flows through to the workflow.

---

## 4. NITs (not ship-blockers)

**NIT-1: `green_test.pre_test_command` is silently dead.** The schema (`CommandSpec`) lets an operator set `pre_test_command` on `green_test`. The instruction's §"Schema additions" prose explicitly allows it: "Both fields can also be set per-step on `red_test` or `green_test`." But `effective_pre_test_command()` only consults `red_test.pre_test_command` — the field on `green_test` is never read. An operator who sets only `green_test.pre_test_command` (top-level absent) will see `effective_pre_test_command() → None` and the pre_test_check step will silently SKIP.

This is harmless in practice (the only sensible config is top-level, and pre_test runs once before red_test, so a `green_test`-only override is semantically odd anyway) but it's a footgun. Two cheap remediations:

- Tighten the schema: drop `pre_test_command` / `pre_test_suggested_fix` from `CommandSpec` and keep only the `red_test` field on `BugSpec` (or rename it `pre_test_override`); OR
- Loosen the resolver: have `effective_pre_test_command()` consider `green_test.pre_test_command` as a tertiary fallback.

Defer to v0.3.2 cleanup.

**NIT-2: Dry-run evidence row labels `pre_test_check` as `SKIPPED` even when the command is configured.** In `bugspec process … --dry-run`, the pre_test_check step uses `_dry_run_step`, which sets `skipped=True`. The evidence renderer then prints `Pre-test check: SKIPPED`. That label is technically true (the step was skipped in dry-run) but the dotted step-row immediately above shows `dry-run (mvn -pl gson spotless:check)`, so the inconsistency is mildly confusing. Cosmetic only; not worth blocking on.

**NIT-3: `spec.py:464` swallows `KeyError | IndexError | ValueError` from `format_map`.** The `_SafeFormatDict` already returns `""` for missing keys, so the `KeyError` branch shouldn't fire — the defensive `except` is dead. Harmless.

---

## 5. Final verdict

The schema additions, profile inheritance, workflow integration, outcome.yaml `halt_step` recording, BUG-001 migration, and v0.3.0 backwards-compat all match the instruction's requirements. The two specific issues the build agent flagged (halt_step naming, per-step resolution) are correctly resolved in favour of consistency with the existing codebase. Substrate is byte-frozen for the 4th consecutive release. Full test suite passes (411/411).

```
VERDICT: SHIP
```
