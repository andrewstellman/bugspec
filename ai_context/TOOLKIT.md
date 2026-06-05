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

## Filing your first PR end-to-end

This walkthrough assumes you have:
- A target repo (e.g., google/gson) and a regression test that reproduces a
  real bug
- A fix patch that makes the regression test pass
- A fork of the target repo (or willingness to let bugspec create one)
- `gh` CLI installed and authenticated with `repo` scope
- `git config user.name` and `user.email` set

### Step 1: Author the spec

Create `examples/<repo>_bugs/specs/00N-BUG-00N.yaml`. A complete profile-based
spec for a maven target with Spotless looks like (excerpted from
`examples/gson_bugs/specs/002-BUG-002.yaml`):

```yaml
bug_id: BUG-002
title: "MapTypeAdapterFactory rejects duplicate keys on write (mirror of #3006 read-side)"

profile: maven
vars:
  module: gson
  test_class: Bug002RegressionTest

pre_test_command: "mvn -pl {module} spotless:check"
pre_test_suggested_fix: "mvn -pl {module} spotless:apply"

upstream:
  owner: google
  repo: gson
  base_branch: main

fork:
  owner: andrewstellman
  repo: gson
  clone_dir: ~/Documents/gson-fork

artifacts:
  red_patch: ../patches/BUG-002-regression-test.patch
  green_patches:
    - ../patches/BUG-002-fix.patch
  pr_body: ../pr_descriptions/BUG-002.md
  writeup: ../writeups/BUG-002.md

branch: qpb/bug-002-map-duplicate-keys-write

red_commit:
  message: |
    test: add failing test for Map serialization duplicate-key emission

    ...
green_commits:
  - message: |
      fix: MapTypeAdapterFactory rejects duplicate keys on write

      ...

red_test: {}
green_test: {}

sanity_tests:
  - name: "Map + JsonTreeWriter"
    vars:
      test_class: "MapTest,JsonTreeWriterTest"

pr:
  title: "fix: MapTypeAdapterFactory rejects duplicate keys on write (mirror of #3006 read-side)"
  draft: false
  labels: []
```

Key fields:
- `profile: maven` — picks up command + regex + exit defaults
- `vars: {module: ..., test_class: ...}` — the per-bug substitutions
- `pre_test_command: "mvn -pl {module} spotless:check"` — catches style violations
  before pass 1 ships commits
- `red_test: {}` and `green_test: {}` — empty blocks mean "use profile defaults"
- `sanity_tests[*].vars.test_class` — local override for adjacent suite

### Step 2: Place the patches

- `examples/<repo>_bugs/patches/BUG-00N-regression-test.patch` — the red patch
- `examples/<repo>_bugs/patches/BUG-00N-fix.patch` — the green patch
- (Both should already be style-compliant per the target repo's conventions —
  see "Patch authoring conventions" below.)

### Step 3: Lint the spec

```
bugspec validate examples/<repo>_bugs/specs/00N-BUG-00N.yaml
bugspec show examples/<repo>_bugs/specs/00N-BUG-00N.yaml
```

`show` prints the resolved spec with `← from profile template` provenance
annotations. Verify the rendered commands match what you'd expect.

### Step 4: Dry-run

```
bugspec process examples/<repo>_bugs/specs/00N-BUG-00N.yaml --dry-run
```

This prints the 15-step plan without executing. Verify:
- Step 10 (pre_test_check) shows the right `spotless:check` command
- Step 11 (red_test) and step 14 (green_test) show the right mvn invocations
- The `gh pr create` line at the end (step 17) targets the right repo + branch

### Step 5: Live pass 1

```
bugspec process examples/<repo>_bugs/specs/00N-BUG-00N.yaml
```

Runs steps 1-15. Expected outcome:
- Pre_test_check passes (no style violations)
- Red test fails as expected (your regression test catches the bug)
- Green test passes (your fix resolves it)
- Sanity tests pass (no regression)
- Annotated tree shows verdict + matched lines + log paths
- Footer prints the pass-2 command for copy-paste

If pre_test_check FAILS, the workflow halts with a suggested fix command. Run
that command, then either `bugspec abort` + re-run, or update the patch source
to be style-compliant from the start.

### Step 6: Inspect the logs

```
ls examples/<repo>_bugs/specs/logs/BUG-00N/
cat examples/<repo>_bugs/specs/logs/BUG-00N/step11.red-test.stdout.log
```

The red-test log should show the failing assertion. The green-test log should
show passing.

### Step 7: Live pass 2

When you're confident:
```
bugspec process examples/<repo>_bugs/specs/00N-BUG-00N.yaml
```

This detects PASS1_COMPLETE state and runs steps 16-18: push branch + open PR.

The output prints the PR URL and an explanation of CI plus the `bugspec check
--watch` command. Copy-paste that command.

### Step 8: Watch CI

```
bugspec check examples/<repo>_bugs/specs/00N-BUG-00N.yaml --watch
```

Live-updating table of CI check status. Most projects take 3-10 min. Watch
until terminal (all checks pass/fail/cancel).

### Step 9: Handle CI failures (if any)

If `bugspec check --watch` exits with failures, it auto-generates a fix-prompt
markdown package. Hand it to your AI assistant of choice:

```
claude --max-turns 30 < examples/<repo>_bugs/specs/logs/BUG-00N/ci_fix_prompt_<timestamp>.md
```

The AI proposes fixes. Apply them either by:
- Editing the patch source in bugspec, then `bugspec abort` + `bugspec process` (clean)
- Or manually `mvn spotless:apply` + amend + force-push in the fork (fast)

### Step 10: PR review + merge

Once CI is green, the PR is in the maintainer's queue. bugspec's job is done.
Periodic `bugspec check` (no `--watch`) snapshot is useful if maintainers
request changes — though responding to review comments is a manual operation.

## Common CI failure modes per profile — cheat sheet

When authoring a spec for a target repo, check what the repo's CI enforces.
Look at `.github/workflows/*.yml`, the package manifest (pom.xml, package.json,
Cargo.toml, etc.), and any `CONTRIBUTING.md` style section. Set
`pre_test_command` to the corresponding check.

### maven

| Target repo uses... | pre_test_command |
|---|---|
| Spotless + google-java-format | `mvn -pl {module} spotless:check` |
| Checkstyle | `mvn -pl {module} checkstyle:check` |
| fmt-maven-plugin | `mvn -pl {module} fmt:check` |
| nothing | leave unset |

Typical violations:
- Spotless: single-line try-catch must be multi-line; one-line Javadoc must
  be reflowed; import ordering; AnnotationPosition
- Checkstyle: import order; line length; specific tag requirements

### pytest

| Target repo uses... | pre_test_command |
|---|---|
| Black | `black --check {test_path}` |
| Ruff | `ruff check {test_path}` |
| flake8 | `flake8 {test_path}` |
| nothing | leave unset |

### jest

| Target repo uses... | pre_test_command |
|---|---|
| Prettier | `prettier --check {test_path}` |
| ESLint | `eslint {test_path}` |
| Combined lint script | `npm run lint` |
| nothing | leave unset |

### go-test

(go-test profile vars are `package` + `test_name`; substitute the package directory selector.)

| Target repo uses... | pre_test_command |
|---|---|
| gofmt | `gofmt -l {package}` (non-empty output = failure) |
| goimports | `goimports -l {package}` |
| golangci-lint | `golangci-lint run {package}` |
| nothing | leave unset |

### cargo-test

| Target repo uses... | pre_test_command |
|---|---|
| rustfmt | `cargo fmt -- --check` |
| clippy | `cargo clippy -- -D warnings` |
| nothing | leave unset |

### dotnet-xunit / dotnet-nunit / dotnet-mstest

| Target repo uses... | pre_test_command |
|---|---|
| dotnet format | `dotnet format --verify-no-changes` |
| StyleCop | `dotnet build -warnaserror` (covers SA-rule violations) |
| nothing | leave unset |

### rspec

| Target repo uses... | pre_test_command |
|---|---|
| RuboCop | `rubocop --check` (or `bundle exec rubocop`) |
| StandardRB | `standardrb` |
| nothing | leave unset |

### sbt

| Target repo uses... | pre_test_command |
|---|---|
| scalafmt | `sbt scalafmtCheck` |
| scalafix | `sbt "scalafixAll --check"` |
| WartRemover (warn-as-error) | covered by `sbt compile` (no separate hook) |
| nothing | leave unset |

When in doubt, run the target repo's CI command for the corresponding job
locally with a small no-op edit, see what fires, and use the most surgical
check command that catches it. The pre_test_command is meant to be the
quickest check that simulates what CI will run — not a full `mvn verify`
which can take 10+ minutes.

## Patch authoring conventions

bugspec's patches in `examples/<repo>_bugs/patches/*.patch` should be
style-compliant against the target repo's conventions from the start. The
pre_test_command hook is a safety net, not a substitute for clean patches.

### Generated patches (QPB-discovered bugs)

When QPB v1.5.9+ generates a regression-test patch as part of its Phase 7
output, the patch should:
- Start with the target repo's standard license header (Apache 2.0 for most
  Google repos; check existing files in the target tree)
- Match the target repo's formatter style (run the formatter on the generated
  file before saving)
- Use the target repo's existing test conventions (test framework, assertion
  library — e.g., Truth for gson, not raw JUnit asserts; pytest fixtures, not
  setup/teardown methods)

### Authored-by-hand patches

For patches authored without QPB, the same conventions apply. After authoring,
verify by applying the patch to a clean fork checkout and running the target
repo's format/lint command. If it fails, update the patch.

### When the target repo's style is not the spec author's style

Don't compromise. The patch will land in the target repo and live there
forever. Match the target's conventions even when they conflict with your
personal preferences — and especially when they're enforced by CI.

## Recovering from CI failures

When the PR's CI fails (often a style/format violation that didn't surface in
local tests), bugspec offers two recovery paths.

### Path A — bugspec abort + re-run (cleaner)

1. Run `bugspec check <spec>` to generate the fix-prompt package
2. Hand the package to an AI assistant to propose patch updates
3. Apply the fixes to the patch source in bugspec
4. `bugspec abort <spec>` — deletes the local branch + marks outcome ABORTED
5. `bugspec process <spec>` — fresh pass 1 with the corrected patches
6. Inspect logs, verify pre_test_check now passes
7. `bugspec process <spec>` — pass 2 force-pushes to update the PR

Pros: patch source stays clean for future re-runs; ties the recovery into
bugspec's normal flow. Cons: more steps; longer waiting through the test runs.

### Path B — manual force-push (faster)

1. cd to the fork's clone dir
2. git checkout the PR branch
3. Run the suggested fix command directly (e.g., `mvn spotless:apply -pl gson`)
4. git diff — verify only formatting changed
5. git commit -a --amend --no-edit — fold the fix into the existing commit
6. git push -f origin <branch> — updates the PR

Pros: ~2 minutes. Cons: patch source in bugspec is still wrong; next re-run
will repeat the failure unless you also sync the fix back to the patch file.

### When to use which

- Use Path B for one-off urgent fixes when patch source isn't yet a concern
  (e.g., first-PR validation when the suite is still small)
- Use Path A when the patch source is a long-lived artifact you'll re-run
  against, or when multiple specs share the same style issue and the patch
  source needs a consistent fix
- Either way, eventually update the patch source so the lesson is preserved
  for future operators
