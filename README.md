# bugspec

A language-agnostic standard for documenting TDD-reproducible bug fixes (red test + fix patch + writeup), with a reference CLI that files them as upstream GitHub PRs.

## What it is

`bugspec` is two things:

1. **A standard.** A structured format for describing a bug such that it can be reproduced via TDD (a regression test that fails on the upstream HEAD, then passes after a fix patch), accompanied by everything needed to file an upstream PR: branch name, commit messages, the PR title and body, and adjacent test suites to confirm the fix doesn't break nearby behavior.
2. **A reference CLI.** A Python tool that reads a bugspec, executes the workflow (fork → branch → red commit → run test → green commit → run test → sanity tests → human approval → push → open PR), and surfaces evidence at each step.

The spec is language-agnostic. Bug fixes in Java, Python, Go, JavaScript, Rust, C#, or anything else with a test runner work the same way — only the `command:` field varies.

## Quick start

```bash
# Install
git clone https://github.com/andrewstellman/bugspec
cd bugspec
python -m venv .venv && source .venv/bin/activate
pip install -e .

# Prerequisites
gh auth status                   # must be authenticated with `repo` scope
git config --get user.name       # required; commits need a name + email
git config --get user.email

# Validate a spec
bugspec validate examples/gson_bugs/specs/001-BUG-001.yaml

# Dry-run (prints every command without executing, ends with the annotated tree)
bugspec process examples/gson_bugs/specs/001-BUG-001.yaml --dry-run

# Pass 1 — runs through sanity tests and prints the annotated log tree
bugspec process examples/gson_bugs/specs/001-BUG-001.yaml

# Pass 2 — same command. Re-running after pass 1 pushes the branch + opens the PR.
bugspec process examples/gson_bugs/specs/001-BUG-001.yaml

# Watch CI checks on the open PR (recommended after pass 2)
bugspec check examples/gson_bugs/specs/001-BUG-001.yaml --watch

# Abort and delete the local branch (logs preserved for post-mortem)
bugspec abort examples/gson_bugs/specs/001-BUG-001.yaml
```

## What a bugspec looks like

A complete worked example for a Java/Maven bug is at [`examples/gson_bugs/specs/001-BUG-001.yaml`](examples/gson_bugs/specs/001-BUG-001.yaml). The v0.3.0 shape uses a profile + vars to avoid restating runner boilerplate on every step:

```yaml
bug_id: BUG-001
title: "JsonTreeWriter accepts finite BigDecimal/BigInteger like JsonWriter"

# Profile fills in command + regex + exit + timeout for every test step.
profile: maven
vars:
  module: gson
  test_class: Bug001RegressionTest

upstream:
  owner: google
  repo: gson
  base_branch: main
  expected_head_sha: "004e7a49"

fork:
  owner: andrewstellman
  repo: gson
  clone_dir: ~/Documents/gson-fork

artifacts:
  red_patch: patches/BUG-001-regression-test.patch
  green_patches:
    - patches/BUG-001-fix.patch
  pr_body: pr_descriptions/BUG-001.md
  writeup: writeups/BUG-001.md

branch: bugspec/bug-001-jsontreewriter-bigdecimal-overflow

red_commit:
  message: |
    test: add failing regression test for ...

green_commits:
  - message: |
      fix: ...

# Empty test blocks — every field comes from the maven profile defaults.
red_test: {}
green_test: {}

sanity_tests:
  - name: "JsonTreeWriter + ToNumberPolicy"
    vars:
      # Local override: the sanity step targets two classes, not Bug001.
      test_class: "JsonTreeWriterTest,ToNumberPolicyTest"

pr:
  title: "fix: JsonTreeWriter accepts finite BigDecimal/BigInteger like JsonWriter"
```

The full schema, including the optional `provenance` block (for tools that emit bugspecs from their own bug-discovery runs) and the per-command stdout/stderr matchers (for when exit codes lie), is documented in [`design/bugspec_Design.md`](design/bugspec_Design.md).

### Pre-test commands (v0.3.1)

Most upstream projects enforce a style / format check in CI (Spotless + google-java-format, `prettier --check`, `black --check`, `cargo fmt --check`, …). When the bugspec patch doesn't match that style, pass 1 still succeeds locally — but the PR fails CI as soon as it's opened, wasting a maintainer round-trip.

The optional `pre_test_command` field runs that style check BEFORE the red test, after `apply_red_patch` has applied the regression test to the working tree. If it exits nonzero, pass 1 halts with a copy-pasteable suggested fix command instead of pushing a doomed PR:

```yaml
# Top-level — applies to both red and green test runs (the same patch is
# in the working tree during both).
pre_test_command: "mvn -pl {module} spotless:check"
pre_test_suggested_fix: "mvn -pl {module} spotless:apply"
```

Profile-var substitution applies: `{module}` is filled in from `vars`. When the spec doesn't set `pre_test_command`, the new `[10/15] pre_test_check` step prints `SKIPPED (no pre_test_command configured)` and pass 1 continues unchanged. v0.3.0 specs without these fields keep working — the feature is fully additive.

## Working with CI failures (v0.3.1)

After pass 2 opens the PR, run:

```bash
bugspec check examples/gson_bugs/specs/001-BUG-001.yaml --watch
```

This polls `gh pr checks` every 30 seconds (configurable with `--interval`), renders a live-updating table of every CI check's status via Rich's `Live`, and stops when every check reaches a terminal state (success / failure / cancelled / skipped) — or `--timeout` (default 30 min) elapses, or you hit Ctrl-C.

When at least one check fails, `bugspec check` does three things:

1. Fetches the failed run's log via `gh run view --log-failed`.
2. Runs a 20-detector failure registry (Spotless, Prettier, ESLint, black, ruff, pytest, JUnit, etc.) across each failed log to identify the runner that produced the failure.
3. Generates a self-contained markdown package at `<log_dir>/ci_fix_prompt_<iso_ts>.md` containing: the spec, the patches, the PR body, the target repo's CONTRIBUTING.md excerpt and style-enforcer config snippets, the CI status table, and one "Failure N" block per failing check with the detected runner, the violation excerpt, and a suggested fix command. Hand it to any AI coding assistant:

```bash
claude --max-turns 30 < ci_fix_prompt_2026-06-05T16-45-00Z.md
codex run < ci_fix_prompt_2026-06-05T16-45-00Z.md
aider --message-file ci_fix_prompt_2026-06-05T16-45-00Z.md
# Or just `cat` it and paste into the AI's UI.
```

Run without `--watch` for a one-shot snapshot:

```bash
bugspec check examples/gson_bugs/specs/001-BUG-001.yaml
```

Exit codes: `0` if all checks succeeded, `1` if any failed (and the fix-prompt package was written), `2` if any are still pending/running.

## How the workflow runs

`bugspec` splits the workflow into **two passes**:

### Pass 1 (steps 1–15)

1. Validate the spec structure
2. Check `gh` auth
3. Verify the fork's working tree is clean
4. Fork the upstream repo if needed, or use an existing fork
5. Fetch upstream and verify the spec's `expected_head_sha` (skipped if absent)
6. Sync the fork's base branch to upstream
7. Create the feature branch
8. Apply the regression-test patch
9. Commit (the "red commit")
10. **Pre-test check** — run `spec.pre_test_command` (e.g. `mvn spotless:check`) before the red test; halt with the suggested fix on failure. *(v0.3.1, SKIPPED when not configured)*
11. Run the regression test — it must fail (and the "tests actually ran" regex must match)
12. Apply the fix patch(es)
13. Commit (the "green commit(s)")
14. Run the regression test again — it must pass
15. Run sanity tests against adjacent suites — they must all pass

Pass 1 ends with the **annotated log tree** — one row per stdout/stderr file with the verdict (`VERIFIED_RED` / `VERIFIED_GREEN` / `PASS` / `FAIL`) and the matched line printed inline. The branch stays local; nothing is pushed. The exact command to re-run for pass 2 is printed in the footer.

### Pass 2 (steps 16–18)

Running `bugspec process <spec>` again after a successful pass 1 detects the on-disk `<bug_id>.outcome.yaml`, re-verifies the branch HEAD against the recorded `head_sha` (defensive against operator force-pushes between passes), then:

16. Push the branch
17. Open the PR via `gh`
18. Update `outcome.yaml.pass2` with the PR URL — and print the post-pass-2 message pointing to `bugspec check <spec> --watch` for CI follow-up. *(v0.3.1)*

No prompts. The act of re-running the command IS the approval.

### State machine

| State | Detection | Action |
|---|---|---|
| `FRESH` | No outcome.yaml | Run pass 1 |
| `PASS1_COMPLETE` | Pass 1 verdict + branch HEAD matches | Run pass 2 |
| `PASS1_HALTED` | Pass 1 halted mid-flight | Refuse; suggest `abort` or `--force` |
| `BRANCH_MISMATCH` | Branch missing or SHA drifted | Refuse; suggest `abort` or `--force` |
| `ABORTED` | Previous run was aborted | Treat as `FRESH` |

`bugspec abort <spec>` deletes the local branch and marks the outcome `ABORTED`. Logs are preserved for post-mortem inspection.

`bugspec process <spec> --force` wipes the local branch + logs and re-runs pass 1 from scratch (the escape hatch for stuck states).

## Batch mode

Process a directory of specs in alphabetical order:

```bash
bugspec process-dir examples/gson_bugs/
```

`--only BUG-001,BUG-003` and `--skip BUG-002` cherry-pick which specs to process. The batch writes a `batch_outcome.yaml` summary at the directory root.

## Language coverage

`bugspec` is shell-command-agnostic — the test runner is whatever you write in `command:`. The "tests actually ran" check (`expected_stdout_match_regex`) varies per runner; canonical patterns:

| Runner | `expected_stdout_match_regex` |
|---|---|
| Maven (Java) | `Tests run: [1-9]` |
| pytest (Python) | `[0-9]+ passed` |
| Jest (JavaScript/TypeScript) | `Tests:\s+[1-9][0-9]* passed` |
| `dotnet test` (C#) | `Passed!\s+- Failed:\s+0` |
| `go test` (Go) | `PASS\b` |
| `cargo test` (Rust) | `test result: ok` |

The pattern only matters if the test runner can succeed (exit 0) without actually running any tests — many can, when the test selector doesn't match anything. The regex catches that footgun.

## Profiles

Each spec for a given language/runner ends up restating ~7 fields of nearly-identical boilerplate (command shape, exit code, regex, timeout × red/green/sanity). The only thing varying per spec is the test class name. When operators hand-author the boilerplate per spec, they get it slightly wrong — and the "tests actually ran" regex silently doesn't fire.

v0.3.0 introduces **profiles**: declare `profile: maven` (or `pytest`, `jest`, etc.) plus a `vars:` block with the per-spec inputs (module, test_class), and the tool fills in command + regex + exit + timeout from the profile's defaults. Explicit fields still override.

### Before (v0.2.0)

```yaml
red_test:
  command: "mvn -pl gson test -Dtest=Bug001RegressionTest -B"
  expected_exit: nonzero
  expected_stdout_match_regex: "Tests run: [1-9]"
  timeout_seconds: 1800
green_test:
  command: "mvn -pl gson test -Dtest=Bug001RegressionTest -B"
  expected_exit: zero
  expected_stdout_match_regex: "Tests run: [1-9]"
  timeout_seconds: 1800
sanity_tests:
  - name: "JsonTreeWriter + ToNumberPolicy"
    command: "mvn -pl gson test -Dtest=JsonTreeWriterTest,ToNumberPolicyTest -B"
    expected_exit: zero
    expected_stdout_match_regex: "Tests run: [1-9]"
    timeout_seconds: 1800
```

### After (v0.3.0)

```yaml
profile: maven
vars:
  module: gson
  test_class: Bug001RegressionTest

red_test: {}
green_test: {}
sanity_tests:
  - name: "JsonTreeWriter + ToNumberPolicy"
    vars:
      test_class: "JsonTreeWriterTest,ToNumberPolicyTest"
```

Both produce the same resolved configuration — verify with `bugspec show <spec>`, which now prints the resolved spec with `← from profile template` / `← profile default` provenance annotations on each field.

### Built-in profiles (10)

| Profile | Runs | Required vars | Optional vars |
|---|---|---|---|
| `maven` | Java / JUnit via Maven Surefire | `module`, `test_class` | — |
| `pytest` | Python pytest | `test_path` | `test_class`, `test_method` |
| `jest` | JavaScript / TypeScript Jest | `test_path` | `test_name` |
| `go-test` | Go's `go test` | `package`, `test_name` | — |
| `cargo-test` | Rust's `cargo test` | `test_target` | `test_name` |
| `dotnet-xunit` | .NET xunit via `dotnet test` | `project`, `test_class` | — |
| `dotnet-nunit` | .NET NUnit via `dotnet test` | `project`, `test_class` | — |
| `dotnet-mstest` | .NET MSTest via `dotnet test` | `project`, `test_class` | — |
| `rspec` | Ruby RSpec | `test_path` | `test_name` |
| `sbt` | Scala sbt testOnly | `project`, `test_class` | — |

The dotnet triplet (`xunit`/`nunit`/`mstest`) shares the same command template — declare which one your test SDK uses so the regex matches the right console-logger output. Source YAMLs live in [`bugspec/profiles/`](bugspec/profiles/); each has a `description` block and a fixture-verified regex for both red and green outcomes.

### Resolution semantics

For each test step, fields resolve in this order:

1. Explicit value on the step → wins
2. Local `vars` block on the step → wins over top-level vars (for template substitution)
3. Top-level `vars` block → wins over profile defaults (for template substitution)
4. Profile defaults (`profile.defaults.<step_type>`) → fill in any field still unset

Result: a fully-resolved step config that the workflow executes — indistinguishable from one specified explicitly.

Missing required vars fail at load time with a clear error. Unknown vars emit a `UserWarning` so future profile evolutions don't break old specs.

Backwards-compatible: any v0.2.0 spec without a `profile:` field continues to work unchanged.

## Safety

Tests cannot be skipped. Approval cannot be bypassed. The two-pass model IS the approval gate — pass 1 verifies, pass 2 (a second invocation of the same command) pushes. The `--force` flag re-runs pass 1 from scratch but never short-circuits verification.

Test output streams to per-step log files under `<spec-dir>/logs/<bug_id>/` regardless of terminal verbosity. The annotated tree at the end of pass 1 shows verdict + matched-line evidence inline; the full log is on disk.

## Subcommands

- `process <spec>` — Run pass 1 (verify) or pass 2 (push + PR), depending on detected state. Flags: `--dry-run`, `--force`.
- `process-dir <dir>` — Process every spec in `<dir>/specs/` in alphabetical order. Flags: `--dry-run`, `--force`, `--only`, `--skip`.
- `abort <spec>` — Delete the local branch and mark outcome `ABORTED`. Logs preserved.
- `validate <spec>` — Validate spec schema + artifact file existence (no side effects).
- `show <spec>` — Print the parsed spec without executing.
- `check <spec>` — Query `gh pr checks` for the open PR. Flags: `--watch`, `--interval`, `--timeout`. Writes a fix-prompt markdown package when any check fails. *(v0.3.1)*

## Design

The full design lives at [`design/bugspec_Design.md`](design/bugspec_Design.md). v0.1.0 was Council-reviewed during the initial build (Protocol 1, three panelists, all FIX-REQUIRED in the first pass, all SHIP after 21 numbered fixes landed in v2). v0.2.0's two-pass redesign is documented at the top of the design doc. Council artifacts are in `reviews/`.

## Why this exists

Bug fix workflows are tediously repetitive. You have a bug, a test that proves it, a patch that fixes it, and a story to tell the upstream maintainer — and yet you still have to fork, clone, branch, commit, test, retest, push, and open the PR by hand for each one. The mechanical steps lend themselves to automation, but the discipline of red→green TDD and the human-approval gate before submission do not. `bugspec` automates the mechanical work, enforces the discipline, and leaves the operator in control of the moment that matters: confirming the change is worth filing.

Originally extracted from the [Quality Playbook](https://github.com/andrewstellman/quality-playbook) project, which generates the per-bug artifacts (patches + writeups) that bugspecs reference. QPB v1.5.9+ emits bugspec YAML directly as a post-Phase-6 step. The format is independent of QPB — anyone with a regression test patch and a fix patch can author a bugspec by hand and use the CLI.

## License

Apache 2.0
