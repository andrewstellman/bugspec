# Panelist A — Profile System + Backwards Compat (198)

## Verdict

**SHIP**

The profile schema, loader, resolution algorithm, and backwards-compatibility layer all meet the instruction's design contract. All 10 profiles load and conform to the documented schema. The 4 resolution cases pass under hand-verification AND under the dedicated test suite (`tests/test_resolution.py`: 16/16 pass; `tests/profiles/`: 66/66 pass). A v0.2.0 spec with no `profile` field still loads, validates, and dry-runs. The migrated BUG-001 spec produces a resolved configuration byte-equivalent to a hand-written v0.2.0 equivalent (with the previously-missing red regex now correctly supplied from the profile default — the exact gap that motivated this instruction).

## 10 profile YAMLs load

`list_builtin_profiles()` returns the expected 10 names:

```
cargo-test, dotnet-mstest, dotnet-nunit, dotnet-xunit, go-test, jest, maven,
pytest, rspec, sbt
```

Per-profile load + schema check (all 10 OK — each has `name`, `required_vars`, `optional_vars`, `templates.command`, and `defaults.{red_test,green_test,sanity_test}`):

| Profile | required_vars | optional_vars | template | defaults present |
|---|---|---|---|---|
| `maven` | `['module','test_class']` | `[]` | `mvn -pl {module} test -Dtest={test_class} -B` | red/green/sanity OK |
| `pytest` | `['test_path']` | `['test_class','test_method']` | `pytest {test_path}::{test_class}::{test_method} -v` | red/green/sanity OK |
| `jest` | `['test_path']` | `['test_name']` | `npx jest {test_path} -t "{test_name}"` | red/green/sanity OK |
| `go-test` | `['package','test_name']` | `[]` | `go test {package} -run {test_name} -v` | red/green/sanity OK |
| `cargo-test` | `['test_target']` | `['test_name']` | `cargo test --test {test_target} {test_name} -- --nocapture` | red/green/sanity OK |
| `dotnet-xunit` | `['project','test_class']` | `[]` | `dotnet test {project} --filter "FullyQualifiedName~{test_class}" --logger "console;verbosity=normal"` | red/green/sanity OK |
| `dotnet-nunit` | `['project','test_class']` | `[]` | (same shape as xunit) | red/green/sanity OK |
| `dotnet-mstest` | `['project','test_class']` | `[]` | (same shape as xunit) | red/green/sanity OK |
| `rspec` | `['test_path']` | `['test_name']` | `bundle exec rspec {test_path} -e "{test_name}"` | red/green/sanity OK |
| `sbt` | `['project','test_class']` | `[]` | `sbt "{project}/testOnly {test_class}"` | red/green/sanity OK |

The Profile pydantic model has `extra="forbid"` and validated every YAML file cleanly. Each `defaults.{red,green,sanity}_test` block carries `expected_exit`, `expected_stdout_match_regex`, and `timeout_seconds` per the instruction's authoritative table.

(NIT: the instruction's spec table shows the dotnet-xunit red regex as `Failed!.*Failed: [1-9]` but the YAML uses `Failed!.*Failed:\s+[1-9]` — i.e., implementation requires whitespace between `Failed:` and the digit. Real `dotnet test` output renders `Failed:     1` with multiple spaces, so the implementation's `\s+` is strictly correct; this is a defensible drift from the instruction table. Same applies to nunit/mstest patterns. Not a blocker — Panelist B's fixture check covers regex correctness.)

## Resolution algorithm

Hand-verified all 4 cases per instruction §"Resolution algorithm". The logic lives at `bugspec/profiles/__init__.py:resolve_step_dict` and matches the spec.

| Case | Setup | Result | Pass |
|---|---|---|---|
| **(1) Explicit command beats profile template** | step `command: "echo overridden"` + maven profile | `command == "echo overridden"` (template ignored) | YES |
| **(2) Local step vars beat top-level vars** | top `test_class=TopLevel`, step `vars: {test_class: OverrideClass}` | command renders `...-Dtest=OverrideClass -B` | YES |
| **(3) Top-level vars used when no local override** | top `test_class=TopLevel`, no step vars | command renders `...-Dtest=TopLevel -B` | YES |
| **(4) Missing required var fails at load** | top `vars: {module: gson}` (test_class missing) | `ValueError: Profile 'maven' requires var(s) test_class but they are not provided for step 'red_test'.` | YES |
| **(5) Unknown var emits UserWarning (not error)** | top `vars: {module, test_class, bogus}` | `UserWarning: Profile 'maven' (step 'red_test'): unknown var(s) bogus. Declared vars: ['module', 'test_class'].` | YES |
| **(6) Explicit expected_exit beats profile default** | step `expected_exit: 42` + maven profile | resolved.expected_exit == 42 (default `nonzero` ignored) | YES |

Test suite confirms the same:

```
tests/test_resolution.py — 16/16 PASSED in 0.09s
  test_explicit_command_overrides_profile_template
  test_explicit_expected_exit_overrides_profile_default
  test_local_vars_override_top_level_vars
  test_top_level_vars_used_when_no_local_override
  test_profile_defaults_fill_in_missing_fields
  test_missing_required_var_raises_at_resolution
  test_unknown_var_emits_warning_not_error
  test_no_profile_no_command_raises
  test_no_profile_with_explicit_command_passes_through
  (+ 7 provenance / loader tests)
```

Error message for missing required var matches the instruction's prescribed text shape ("Profile 'maven' requires var ... add to top-level `vars:` block or to the step's `vars:` block"). Operator-friendly.

## v0.2.0 spec still works (backwards compat)

`examples/gson_bugs/specs/002-BUG-002.yaml` has NO `profile` field and uses explicit per-step `command`/`expected_exit`/etc. fields — i.e., a pre-v0.3.0-shape spec. End-to-end behaviour:

- `bugspec validate examples/gson_bugs/specs/002-BUG-002.yaml`:
  `OK: examples/gson_bugs/specs/002-BUG-002.yaml: BUG-002 (...)` — clean load.
- `bugspec show examples/gson_bugs/specs/002-BUG-002.yaml`:
  Each step's fields are annotated `← explicit in spec` (no profile substitution occurred).
- `bugspec process examples/gson_bugs/specs/002-BUG-002.yaml --dry-run`:
  Validates + emits the full 14-step dry-run plan with the v0.2.0 explicit commands inlined.

Backwards compat verified.

## Migrated BUG-001 produces correct resolved config

`bugspec show examples/gson_bugs/specs/001-BUG-001.yaml` (head):

```
bug_id: BUG-001
profile: maven (resolved)
vars: {module: gson, test_class: Bug001RegressionTest}

  red_test:
    command: 'mvn -pl gson test -Dtest=Bug001RegressionTest -B'  ← from profile template
    expected_exit: 'nonzero'                                     ← profile default
    expected_stdout_match_regex: 'Tests run: [1-9]'              ← profile default
    timeout_seconds: 1800                                        ← profile default

  green_test:
    command: 'mvn -pl gson test -Dtest=Bug001RegressionTest -B'  ← from profile template
    expected_exit: 'zero'                                        ← profile default
    expected_stdout_match_regex: 'Tests run: [1-9]'              ← profile default
    timeout_seconds: 1800                                        ← profile default

  sanity_tests:
    - name: JsonTreeWriter + ToNumberPolicy
      command: 'mvn -pl gson test -Dtest=JsonTreeWriterTest,ToNumberPolicyTest -B'  ← from profile template
      expected_exit: 'zero'                                      ← profile default
      expected_stdout_match_regex: 'Tests run: [1-9]'            ← profile default
      timeout_seconds: 1800                                      ← profile default
```

Three things to verify here, all green:

1. **Sanity-test local-vars override correctly produces `JsonTreeWriterTest,ToNumberPolicyTest`** (NOT `Bug001RegressionTest`). Confirmed — the per-step `vars: {test_class: "JsonTreeWriterTest,ToNumberPolicyTest"}` block on `sanity_tests[0]` overrides the top-level `test_class` and the template re-renders against the local var.
2. **The previously-missing red regex is now present.** `red_test.expected_stdout_match_regex: 'Tests run: [1-9]'` — the canonical "tests-ran" check that was missing in the original v0.2.0 BUG-001 spec and that motivated this instruction. The profile default fills it in automatically.
3. **Byte-equivalence to a hand-written v0.2.0 equivalent.** Synthesized an equivalent v0.2.0-shaped spec (stripping `profile`+`vars`, inlining all the resolved fields explicitly with the red regex added) and compared resolved values field-by-field:

   ```
   red_test.command:                       EQUAL
   red_test.expected_exit:                 EQUAL ('nonzero')
   red_test.expected_stdout_match_regex:   EQUAL ('Tests run: [1-9]')
   red_test.timeout_seconds:               EQUAL (1800)
   green_test.command:                     EQUAL
   green_test.expected_exit:               EQUAL ('zero')
   green_test.expected_stdout_match_regex: EQUAL
   green_test.timeout_seconds:             EQUAL
   sanity[0].name:                         EQUAL
   sanity[0].command:                      EQUAL
   sanity[0].expected_exit:                EQUAL
   sanity[0].expected_stdout_match_regex:  EQUAL
   sanity[0].timeout_seconds:              EQUAL
   ```

   13/13 fields byte-equivalent. The profile substitution produces an indistinguishable result from the explicit-field version — exactly what the instruction's "Done definition" requires.

(NIT, not a finding: `bugspec process examples/gson_bugs/specs/001-BUG-001.yaml --dry-run` fails with a SHA mismatch ("recorded head_sha is 7b6bab43") because the BUG-001 outcome.yaml from this morning's pass-1 run is still on disk. That's the leftover state the instruction's operator next-steps call out (`bugspec abort` to clear). Not a 198 defect.)

## Backwards compatibility (model)

`bugspec/spec.py` adds the two new top-level fields as Optional per instruction §"Spec schema additions":

```python
# bugspec/spec.py:223
profile: str | None = None
vars: dict[str, Any] | None = None
```

Pydantic confirms:

```
profile: required=False, default=None, annotation=str | None
vars:    required=False, default=None, annotation=dict[str, typing.Any] | None
```

A spec without these fields loads cleanly (BUG-002 demonstrates). The implementation chose to handle per-step `vars` by popping it from the raw step dict in `_apply_profile_resolution` BEFORE pydantic validates, rather than adding `vars` as a field on `CommandSpec`/`SanityTestSpec`. As a result:

- `CommandSpec.model_fields` does NOT contain `vars`.
- `SanityTestSpec.model_fields` does NOT contain `vars`.
- But: YAML specs CAN write `vars:` blocks on each step entry (BUG-001's sanity_test demonstrates), because the resolver pops it before pydantic sees the dict.

This is a defensible design choice — `vars` is a resolver-only concept and never reaches the workflow consumer. The trade-off: if someone tries to construct a `CommandSpec` directly in Python and passes `vars=...`, they'll get a pydantic `extra="forbid"` error rather than a silent ignore. That's the correct behaviour (vars should only flow through YAML → resolver → pydantic).

## Findings

Ranked by severity:

1. **NONE blocking.** The core profile system + backwards compat is sound.
2. **NIT (low):** Per-step `vars` is not modeled on `CommandSpec`/`SanityTestSpec` pydantic schema; it lives only in the YAML → resolver pipeline. The instruction text in §"Spec schema additions" says "Per-step entries gain an optional `vars` block" — this could be read either way (field on model OR field on YAML), and the implementation chose the YAML-only path. Worth a one-line comment in `bugspec/spec.py:CommandSpec` docstring (already partially present at line 136-139) or in `ai_context/TOOLKIT.md` to make the design choice explicit so future spec-evolution doesn't accidentally add `vars` as a real field and break the pop-before-validate dance.
3. **NIT (low):** Several profiles' default regexes drift slightly from the instruction's table — e.g., dotnet-xunit YAML has `Failed!.*Failed:\s+[1-9]` vs instruction-table `Failed!.*Failed: [1-9]`. The implementation's `\s+` is more robust against real `dotnet test` output spacing, but Panelist B should confirm the fixture authenticity. Not a blocker for this charter.
4. **NIT (low, not a 198 defect):** The local BUG-001 outcome.yaml from this morning's pass-1 run blocks `bugspec process --dry-run` for BUG-001. The instruction's operator next-steps explicitly call this out (`bugspec abort` to clear). Out of scope for self-Council.

## Recommendation

**SHIP.** The profile schema + resolution algorithm + backwards-compatibility layer ship cleanly. All 10 profiles load and conform to the documented schema. The 4-case resolution algorithm passes hand-verification and the 16-test suite. v0.2.0 specs continue to load + validate + dry-run unchanged. The migrated BUG-001 spec produces a resolved configuration byte-equivalent to a hand-written v0.2.0 equivalent — and importantly, fills in the previously-missing red regex that motivated this instruction.

The two NITs (per-step vars not on pydantic model; minor regex drift from instruction table) are documentation/Panelist-B concerns rather than defects in this charter's scope. Recommend no rework before push.
