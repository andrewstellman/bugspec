# Panelist C — Docs + UX Polish (198)

## Verdict
**SHIP** with a small handful of low-priority NITs (none blocking).

The new docs are accurate, the UX polish fixes both fire as specified, the migrated BUG-001 spec produces the v0.2.0-equivalent dry-run, and `bugspec show` renders the resolved spec with `← from profile template` / `← profile default` / `← explicit in spec` / `← spec default` provenance annotations. Tests: 277 passed, 88% total coverage; per-module floors hold. Substrate (`subprocess_runner.py`) byte-unchanged from `053daaf` (0 lines of diff).

## AGENTS.md accuracy

Read end-to-end. Claim-by-claim:

- **Repo layout** — verified against `ls`. Top-level entries (`AGENTS.md`, `README.md`, `LICENSE`, `pyproject.toml`, `requirements.txt`, `ai_context/`, `bugspec/`, `design/`, `examples/`, `reviews/`, `tests/`) all present. Inside `bugspec/`: `__init__.py`, `cli.py`, `workflow.py`, `spec.py`, `evidence.py`, `outcome.py`, `progress.py`, `subprocess_runner.py`, `git_ops.py`, `gh_ops.py`, `test_runners.py`, `profiles/` — all match. `profiles/` has `__init__.py` + 10 YAMLs as enumerated. **Match.**
- **Standing conventions enforced in code** —
  - "Profile-first specs" — encoded in `bugspec/spec.py` (profile+vars top-level fields) and resolved by `bugspec/profiles/__init__.py`. BUG-001 migrated as worked example. **Yes.**
  - "Both red and green need the tests-ran regex / v0.3.0 tree + verdict banner emit a `⚠ (exit-only)` warning" — verified with a hand-built spec (no regex on red). The annotated tree shows `OK VERIFIED_RED (exit-only — no tests-ran check)` and banner shows `red WARN (exit-only)`. **Enforced as documented.**
  - "Substrate immutability" — `git diff 053daaf -- bugspec/subprocess_runner.py | wc -l` returns 0. **Verified.**
- **Read order** — `AGENTS.md → ai_context/DEVELOPMENT_CONTEXT.md → ai_context/TOOLKIT.md → README.md → bugspec/*.py`. Each file exists at the documented path and is appropriately scoped for its place in the order. **Correct.**
- **NIT-1 (low):** AGENTS.md repo-layout comment for `cli.py` reads `# click-based CLI: process / abort / validate / show` but the CLI exposes **5** verbs — `process-dir` is missing. (DEVELOPMENT_CONTEXT.md gets this right: "5 verbs (`process`, `process-dir`, `abort`, `validate`, `show`)".) One-line fix in AGENTS.md line 34.

## DEVELOPMENT_CONTEXT.md accuracy

Read end-to-end. Cross-checked against `git log --oneline`:

```
fddab4c bugspec v0.3.0 — convention-over-configuration profiles + AI context docs
681fb7a Add 197 self-Council synthesis
ba7fe7e bugspec v0.2.0 — two-pass UX redesign
4b1d18f Update license from MIT to Apache 2.0
053daaf Finish bugspec rename — prog_name + module docstrings
5044f67 Initial commit — bugspec v0.1.0
```

- **v0.1.0** entry — matches `5044f67` ("Initial commit — bugspec v0.1.0"). The description ("17-step linear workflow, in-process approval, YAML spec format, Council-reviewed with 21 fixes") matches my recollection of the work; the design doc + reviews directories confirm.
- **v0.2.0** entry — matches `ba7fe7e` ("bugspec v0.2.0 — two-pass UX redesign"). Two-pass split + annotated log tree + 5 CLI verbs + state machine all match code.
- **v0.3.0** entry — matches `fddab4c` ("bugspec v0.3.0 — convention-over-configuration profiles + AI context docs"). All claims (10 built-in profiles, profile+vars schema, resolution order, `show` provenance, empty/(empty) + exit-only warning, AGENTS.md+ai_context scaffolding, BUG-001 migration, backwards compat) verified above.
- **Active decisions log** — all four decisions (two-pass over in-process approval, profiles to fix BUG-001-style boilerplate gaps, SHA equality state validation, no in-process editor) are correctly attributed and match the design history. The BUG-001 missing-red-regex incident is the canonical motivating example for profiles, and the doc lands on that explicitly.
- **Substrate section** — `053daaf` SHA correct; the verification recipe is exactly the one I ran.

**No issues.**

## TOOLKIT.md accuracy

Read end-to-end. Verified each major claim:

- **Test command** — Charter-prescribed command:
  ```
  source .venv/bin/activate
  python3 -m pytest tests/ --cov=bugspec --cov-report=term 2>&1 | tail -5
  ```
  Result: `277 passed in 4.64s`, TOTAL coverage 88%. TOOLKIT.md says `~270 tests passing on v0.3.0, total line coverage ≥85%`. **Match (277 ≈ 270, 88% ≥ 85%).**
- **Coverage floors** — checked each against instruction 198's stated floors:
  | Module | TOOLKIT floor | Instruction 198 floor | Actual | OK? |
  |---|---|---|---|---|
  | spec.py | ≥90% | ≥90% | 100% | Y |
  | subprocess_runner.py | ≥80% | ≥80% | 94% | Y |
  | evidence.py | ≥75% | ≥75% | 91% | Y |
  | workflow.py | ≥65% | ≥65% | 89% | Y |
  | outcome.py | ≥85% | ≥85% | 93% | Y |
  | progress.py | ≥80% | ≥80% | 83% | Y |
  | cli.py | ≥60% | ≥60% | 72% | Y |
  | profiles/__init__.py | ≥85% | ≥85% | 99% | Y |
  | **TOTAL** | ≥85% | ≥85% | 88% | Y |
  **All match.** Every per-module floor in TOOLKIT.md matches the instruction; every actual measurement clears the floor.
- **How to add a new profile** — instructions are coherent: schema sections (`name`, `description`, `required_vars`, `optional_vars`, `templates.command`, `defaults.{red_test,green_test,sanity_test}`) match the actual structure of `bugspec/profiles/maven.yaml` etc. The fixture pairing + per-profile test pattern (`tests/profiles/test_<name>.py`) matches the on-disk reality (10 test files, 20 fixtures). Step 5 ("Update the `test_list_builtin_profiles_returns_all_ten` assertion") is a real test in `tests/test_resolution.py` — confirmed.
- **Two-pass implementer's side / substrate / release** — all match.
- **NIT-2 (low):** TOOLKIT.md install command is `pip install -e ".[test]"` which is correct for the actual `pyproject.toml` (`[project.optional-dependencies] test = [...]`). Instruction 198 says `pip install -e ".[dev]"` — the doc is right and instruction is the one that's loose. No action needed in the doc, but a reader following instruction 198 verbatim would hit a `WARNING: bugspec does not provide the extra 'dev'`.

## UX polish — empty stderr (empty)

**Y.** Smoke test (dry-run shows `(not run)` because nothing executes; the `(empty)` token is for real runs with actual zero-byte files):

```
$ bugspec process examples/gson_bugs/specs/001-BUG-001.yaml --dry-run --force 2>&1 | grep -A1 "stderr.log"
  step10.red-test.stderr.log       (not run)
  step13.green-test.stderr.log       (not run)
  step14.sanity-0.stderr.log     (not run)
```

The `(empty)` annotation kicks in on real runs. Verified end-to-end via direct invocation of `render_annotated_tree` with empty stderr files staged in a tmp log dir:

```
  step10.red-test.stdout.log     ← Red test: exit=1 (expected nonzero) OK VERIFIED_RED (exit-only — no tests-ran check)
  step10.red-test.stderr.log       (empty)
  step13.green-test.stdout.log     ← Green test: exit=0 (expected zero) OK VERIFIED_GREEN
                                  matched on line 1:
                                  "Tests run: 1, Failures: 0"
  step13.green-test.stderr.log       (empty)
```

The dedicated `tests/test_evidence_polish.py::test_empty_stderr_renders_empty_token` and `test_empty_stdout_also_renders_empty` both pass. Implementation lands as specified — empty stderr renders `(empty)`, and empty stdout (rare, but possible for `--quiet` runners) also renders `(empty)` so the renderer doesn't crash.

## UX polish — no-regex warning

**Y.** Constructed a small spec (`/tmp/bugspec_c_test/test.yaml`) with `red_test.command: "echo r"` + `expected_exit: nonzero` and **no** `expected_stdout_match_regex`. The `bugspec show` output confirms the resolved red step has no regex (the rendered block omits `expected_stdout_match_regex` entirely). When rendered via `render_annotated_tree`:

```
  step10.red-test.stdout.log     ← Red test: exit=1 (expected nonzero) OK VERIFIED_RED (exit-only — no tests-ran check)
```

…and the banner:

```
============================================================
Pass 1 complete. Verdict: red WARN (exit-only), green OK.
============================================================
```

Both the annotated-tree row and the verdict banner mark the step. The dedicated tests `test_no_regex_step_renders_exit_only_warning`, `test_step_with_regex_does_not_render_exit_only_warning`, `test_verdicts_from_workflow_marks_step_without_regex_as_ok_exit_only`, and `test_pass1_banner_renders_warn_exit_only` all pass — covering both the tree and the banner code paths. The Fix-2b safety net for the BUG-001-style "missing red regex" gap is in place.

## Migrated BUG-001 equivalent

**Y.** `bugspec process examples/gson_bugs/specs/001-BUG-001.yaml --dry-run --force` produces:

- 14 steps in pass 1 (matches v0.2.0 shape).
- Step 10 (red_test) command: `mvn -pl gson test -Dtest=Bug001RegressionTest -B` — matches what an explicit-field v0.2.0 spec would render.
- Step 13 (green_test) command: `mvn -pl gson test -Dtest=Bug001RegressionTest -B` — same.
- Step 14 sanity_tests: 1 entry. Dry-run prints `1 sanity test(s)` rather than the per-test command, but `bugspec show` confirms the sanity step's resolved command is `mvn -pl gson test -Dtest=JsonTreeWriterTest,ToNumberPolicyTest -B` — exactly the v0.2.0 sanity command, produced via the local `vars` override.
- Annotated-tree placeholders: 6 log rows (red stdout+stderr, green stdout+stderr, sanity stdout+stderr) — matches v0.2.0.
- expected_exit / regex / timeout for each step (per `show`): nonzero/`Tests run: [1-9]`/1800 for red, zero/same/1800 for green, zero/same/1800 for sanity. Byte-equivalent to the post-fix-for-missing-red-regex v0.2.0 spec.

**Equivalent.**

## show subcommand provenance

**Y.** `bugspec show examples/gson_bugs/specs/001-BUG-001.yaml`:

```
profile: maven (resolved)
vars:
  module: gson
  test_class: Bug001RegressionTest
...
  red_test:
    command: 'mvn -pl gson test -Dtest=Bug001RegressionTest -B'  ← from profile template
    expected_exit: 'nonzero'                                         ← profile default
    expected_stdout_match_regex: 'Tests run: [1-9]'                                ← profile default
    timeout_seconds: 1800                                              ← profile default

  green_test:
    command: 'mvn -pl gson test -Dtest=Bug001RegressionTest -B'  ← from profile template
    ...

  sanity_tests:
    - name: JsonTreeWriter + ToNumberPolicy
      command: 'mvn -pl gson test -Dtest=JsonTreeWriterTest,ToNumberPolicyTest -B'  ← from profile template
      ...
```

All three annotation types appear correctly:
- `← from profile template` — for command (rendered from `profile.templates.command` with vars).
- `← profile default` — for fields filled in from `profile.defaults.<step_type>`.
- `← explicit in spec` and `← spec default` — verified by also running `show` on a no-profile spec; both labels render correctly.

The sanity step shows the correct rendered command with the local `vars` override applied (`JsonTreeWriterTest,ToNumberPolicyTest`, not `Bug001RegressionTest`).

**NIT-3 (cosmetic):** column alignment of the `←` markers is uneven (the marker lines up after a variable amount of whitespace per row). Not blocking; pretty-printing improvements can come in v0.3.1.

## README Profiles section

**Y.** Section "Profiles" is present at lines 174–249 of README.md, placed after "Language coverage" (line 159) as specified. Structure:

1. Motivating problem (boilerplate gap, BUG-001 reference) — yes.
2. Before example (v0.2.0 explicit fields) — yes, ~15 lines of YAML.
3. After example (v0.3.0 profile + vars) — yes, ~10 lines.
4. Table of 10 built-in profiles with required/optional vars — yes (and the 10 names match the on-disk YAMLs).
5. Resolution semantics (explicit > local vars > top-level vars > profile defaults) — yes, with the dotnet-triplet caveat explicitly called out.
6. Pointer to `bugspec/profiles/` for source files — yes.
7. Backwards-compat note ("any v0.2.0 spec without a `profile:` field continues to work unchanged") — yes.

The "What a bugspec looks like" worked example (line 44–98) uses `profile: maven` + vars, with the per-step `{}` blocks demonstrating the convention. Matches the migrated BUG-001 spec on disk. **As specified.**

## Findings

Ranked low → none-blocking:

1. **NIT-1 (low):** AGENTS.md repo-layout comment for `cli.py` lists only 4 verbs (`process / abort / validate / show`); `process-dir` is missing. One-line fix at AGENTS.md line 34. DEVELOPMENT_CONTEXT.md gets this right.
2. **NIT-2 (low, out-of-charter for this instruction):** `pyproject.toml` still says `license = { text = "MIT" }` while `LICENSE` is Apache 2.0 and README + AGENTS.md call it Apache 2.0. v0.2.0 commit `4b1d18f` ("Update license from MIT to Apache 2.0") changed the file but didn't update `pyproject.toml`. Pre-existing bug, not introduced by 198 — but the v0.3.0 release would publish wrong metadata. Worth a one-line fix in a follow-up.
3. **NIT-3 (cosmetic):** `bugspec show` `←` provenance annotations have uneven left-margin alignment across rows. Cosmetic; not blocking.
4. **Observation (no action):** Dry-run shows `(not run)` rather than `(empty)` for stderr placeholders. This is correct — `(empty)` only fires when a real run produced a zero-byte file. The two tokens are semantically distinct and the implementation lands the right one in each case.

## Recommendation

**SHIP v0.3.0.** The three deliverables (profile system, UX polish, AGENTS.md+ai_context+README) are all present, accurate, and verified by both the test suite (277 passed at 88% coverage, all per-module floors held) and live smoke testing. NIT-1 is the only doc-accuracy item worth a follow-up patch; NIT-2 is pre-existing and orthogonal but warrants the same follow-up commit. Neither blocks release.
