# bugspec — Toolkit

How to develop on this repo: running tests, adding profiles, adding runners, the two-pass model from the implementer's side, the substrate-immutability rule, and the release process.

## Running the test suite

```bash
# Install with dev dependencies (pytest + pytest-cov).
pip install -e ".[test]"

# Full test suite + per-module coverage.
pytest tests/ --cov=bugspec --cov-report=term-missing
```

Expected: ~270 tests passing on v0.3.0, total line coverage ≥85%. Each test file is named after the module it covers (`test_spec.py` covers `bugspec/spec.py`, etc.) with `tests/profiles/test_<name>.py` covering each built-in profile and `tests/test_resolution.py` covering the cross-cutting resolution algorithm.

To run just one module's tests:

```bash
pytest tests/test_spec.py -v
pytest tests/profiles/ -v
pytest tests/test_resolution.py -v
```

## Coverage floors and why each one is set where it is

| Module | Floor | Why |
|---|---|---|
| `bugspec/spec.py` | ≥90% | Load-bearing parser. A bug here corrupts every spec the tool processes. |
| `bugspec/subprocess_runner.py` | ≥80% | **Substrate.** Byte-frozen as of v0.1.0; high stability requirement. Floor is set lower than spec.py only because the streaming + ring-buffer paths have OS-specific branches that are hard to cover from unit tests. |
| `bugspec/evidence.py` | ≥75% | UX presentation. The annotated tree is rendered text — partial regressions are visible but not catastrophic. |
| `bugspec/workflow.py` | ≥65% | Orchestration with many branches per step (dry-run / real-run / halt-mid-step paths). Floor reflects the cost of mocking out every subprocess for unit-test coverage of every branch. |
| `bugspec/outcome.py` | ≥85% | Load-bearing for state detection. A bug here means the state machine misdispatches. |
| `bugspec/progress.py` | ≥80% | UX presentation, but with subtle line-buffering interactions. |
| `bugspec/cli.py` | ≥60% | Thin wrapper over the rest. Most coverage comes from the click-runner tests in `test_cli.py`. |
| `bugspec/profiles/__init__.py` | ≥85% | NEW v0.3.0 module. Load-bearing for every profile-based spec; tests are cheap. |
| `bugspec/ci_check.py` | ≥80% | NEW v0.3.1 module. PR-status query + watch-mode polling — mocked-gh tests cover the hot path. |
| `bugspec/fix_prompt.py` | ≥80% | NEW v0.3.1 module. Markdown renderer; each scenario (detector-fired, fallback) has a unit test. |
| `bugspec/detectors/__init__.py` | ≥90% | NEW v0.3.1 registry; thin module — registry list + `run_all_detectors`. |
| `bugspec/detectors/*.py` (each) | ≥75% | NEW v0.3.1. Each detector tested via fixture-pair (failure-matches + unrelated-rejects). |
| **TOTAL** | ≥85% | Composite floor — the per-module floors aren't strict union; the total catches regression in any single module. |

If a change causes a per-module floor to fail, either (a) add tests for the new branches, or (b) justify lowering the floor in the PR description with reference to the specific lines that are now uncovered.

## How to add a new profile

1. Create `bugspec/profiles/<name>.yaml` per the schema in existing profiles (e.g., `maven.yaml`). Sections: `name`, `description`, `required_vars`, `optional_vars`, `templates.command`, `defaults.{red_test,green_test,sanity_test}`.
2. Create `tests/fixtures/profiles/<name>_red.txt` and `<name>_green.txt`. The fixtures MUST look like real runner output, not just regex-matching synthetic strings. Cite the source of the fixture in a comment at the top of the profile YAML's `description` if you copied from runner docs.
3. Create `tests/profiles/test_<name>.py` (model after `test_maven.py`). Required tests:
   - (a) Loads from YAML
   - (b) `render_command` produces the expected output for sample vars
   - (c) Red regex matches the red fixture
   - (d) Green regex matches the green fixture
   - (e) Required-var validation fires when a var is missing
   - If red and green regexes are distinct, also: red regex does NOT match green fixture; green regex does NOT match red fixture. (If the regexes are identical — as with maven — skip the swap assertions; exit-code distinguishes red from green for those runners.)
4. Update the README's profile table.
5. Add the profile to the `test_list_builtin_profiles_returns_all_ten` assertion in `tests/test_resolution.py` (bumping the count and adding the name).

## How to add a new test runner that doesn't fit existing profiles

Decision tree:

- **(a) Is the runner a variant of an existing profile?** (Example: a Maven Failsafe integration-test variant.) → Add an `experimental: true` sub-profile under the same base name, or extend the existing profile's `optional_vars` to handle the variant.
- **(b) Is it genuinely new?** → Full new profile per the steps above. Document the choice criterion ("when do you pick THIS profile vs the existing dotnet-xunit?") in the profile's `description` field.

The 10 built-in profiles cover the obvious cases. A new runner usually means a credibly large user base; don't add a profile for a runner you've used twice.

## How to add a new failure detector (v0.3.1)

`bugspec check` runs a registry of failure detectors against the failed CI run's log. Each detector recognizes one runner (Spotless, prettier, pytest, etc.) and emits a `ParsedFailure` the fix-prompt renderer turns into a "Failure N" block. The registry ships 20 detectors covering the common style/format and test-runner failures. Add a new one when an upstream CI you care about emits a failure shape no current detector catches.

Steps:

1. **Decide the detector name.** Short, runner-specific (`spotless`, `cargo-fmt`, `xunit-test`). The name appears in the rendered markdown and in test fixtures.
2. **Create `bugspec/detectors/<runner>.py`.** Inherit from `FailureDetector`, set `name` + `trigger_patterns` (a list of substrings or regexes that suggest "this log came from MY runner" — false positives are fine, the registry calls `parse()` next), and implement `parse(log) -> ParsedFailure | None`. Aim for 30–50 lines.
3. **Set conservative `confidence`.** Use `"high"` when the fixtures are real captured logs from a verified run; `"medium"` when you're working from documented output format; `"low"` when fixture sourcing is uncertain (the fix-prompt renderer surfaces confidence to the operator).
4. **Add fixture pair.** Three files in `tests/fixtures/detectors/`: `<name>_failure_1.txt` + `<name>_failure_2.txt` (the detector MUST match both) + `<name>_unrelated.txt` (a log from a DIFFERENT runner — pick one whose triggers don't overlap, e.g. for `spotless` use prettier output). Don't fabricate fixtures — Panelist B flags those.
5. **Register the detector.** Import the class in `bugspec/detectors/__init__.py` and add it to the `ALL_DETECTORS` list. The registry runs detectors in list order; order is purely cosmetic (it determines rendered output order when multiple detectors fire on one log).
6. **Add the unit test.** `tests/detectors/test_<name>.py` — mirror the existing test files. Use `tests/detectors/conftest.py::find_parsed` to assert the detector fires on both failure fixtures and rejects the unrelated fixture, and that `suggested_fix_command` contains the expected runner identifier.
7. **Bump the registry count test** if applicable (`tests/detectors/test_registry.py::test_registry_has_20_detectors`).

## The two-pass model from the implementer's side

`workflow.process_spec` is the dispatcher. State detection lives in `workflow.detect_state`, which:

1. Reads `<spec_dir>/<bug_id>.outcome.yaml` (or returns `FRESH` if absent / unparseable / v0.1.0-shape).
2. Maps the `pass1.status` field to one of `FRESH` / `PASS1_COMPLETE` / `PASS1_HALTED` / `BRANCH_MISMATCH` / `ABORTED`.
3. For `PASS1_COMPLETE`, additionally verifies the local branch HEAD matches `pass1.head_sha` (a load-bearing SHA fingerprint). Any mismatch → `BRANCH_MISMATCH`.

Pass 1 runs in `_run_pass1` (steps 1–14). Pass 2 runs in `_run_pass2` (steps 15–17, plus a defensive pre-push `head_sha` re-check in case the operator force-pushed between detection and push).

`--force` clears state: `_force_reset` deletes the local branch (if present) and wipes the per-bug log directory, then `_run_pass1` runs as FRESH. The state machine is intentionally lossy here — the operator's choice to `--force` is the consent to overwrite.

The `PASS1_HALTED` vs `BRANCH_MISMATCH` distinction matters for the refusal block printed by the CLI: `PASS1_HALTED` ("pass 1 didn't finish — re-run or abort") vs `BRANCH_MISMATCH` ("the branch SHA drifted from what pass 1 recorded — re-run with `--force` or abort"). Both refuse to proceed to pass 2; the difference is the operator-facing diagnosis.

`outcome.yaml` lives at `<spec_dir>/<bug_id>.outcome.yaml`. The path is computed by `_spec_log_dir` plus `<bug_id>.outcome.yaml`. If the operator moves the spec mid-flight, state detection breaks (documented as v0.2.1 B2 in `DEVELOPMENT_CONTEXT.md`).

## Substrate immutability

`bugspec/subprocess_runner.py` is byte-frozen as of commit `053daaf` (the v0.1.0 freeze). The discipline:

```bash
# At any time:
git diff 053daaf -- bugspec/subprocess_runner.py | wc -l
# expected: 0
```

If you need to touch it: see `ai_context/DEVELOPMENT_CONTEXT.md` § "Substrate immutability" for the protocol. tl;dr: open a discussion first, cross-platform-verify, get a Council review, minor-version bump.

The byte-equality test is not enforced by CI yet (single-developer project as of 2026-06-05). Each instruction-driven change does the check manually via the self-Council Panelist B charter.

## Release process

1. Bump `__version__` in `bugspec/__init__.py` AND `version` in `pyproject.toml` (they must match — `test_version_flag` in `tests/test_cli.py` cross-checks them).
2. Update the README's "Quick start" and "What a bugspec looks like" worked example to reference the new version's features if applicable.
3. Run `pytest tests/ --cov=bugspec` — must pass with all per-module coverage floors held.
4. Verify substrate: `git diff 053daaf -- bugspec/subprocess_runner.py | wc -l` returns 0 (unless this is a substrate-update release).
5. Squash-merge the feature branch into `main` (commit message format: see `reviews/v<NNN>_self_council/synthesis.md` or instruction.md for the canonical shape).
6. Tag: `git tag v<X.Y.Z> && git push origin v<X.Y.Z>`.
7. Cut a GitHub Release from the tag with the commit log as the body.
8. **No PyPI publish yet.** Installation is via `pip install -e .` against the repo until the standard stabilizes and there's an outside-installer audience.

## Council protocols

This repo uses the worker-self-Council Protocol 1 from QPB's `DEVELOPMENT_PROCESS.md`. Each instruction-driven change spawns three panelists in parallel via the `Task` tool, gets their independent verdicts, and synthesizes them in `reviews/v<NNN>_self_council/synthesis.md` before filing the review-request. See QPB's [`DEVELOPMENT_PROCESS.md`](https://github.com/andrewstellman/quality-playbook/blob/main/ai_context/DEVELOPMENT_PROCESS.md) for the full Protocol 1 spec.
