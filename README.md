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

# Dry-run (prints every command without executing)
bugspec process examples/gson_bugs/specs/001-BUG-001.yaml --dry-run

# File the PR (runs tests, gates on human approval before pushing)
bugspec process examples/gson_bugs/specs/001-BUG-001.yaml
```

## What a bugspec looks like

A complete worked example for a Java/Maven bug is at [`examples/gson_bugs/specs/001-BUG-001.yaml`](examples/gson_bugs/specs/001-BUG-001.yaml). The shape:

```yaml
bug_id: BUG-001
title: "JsonTreeWriter accepts finite BigDecimal/BigInteger like JsonWriter"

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

red_test:
  command: "mvn -pl gson test -Dtest=Bug001RegressionTest -B"
  expected_exit: nonzero
  expected_stdout_match_regex: "Tests run: [1-9]"

green_test:
  command: "mvn -pl gson test -Dtest=Bug001RegressionTest -B"
  expected_exit: zero
  expected_stdout_match_regex: "Tests run: [1-9]"

sanity_tests:
  - command: "mvn -pl gson test -Dtest=JsonTreeWriterTest,ToNumberPolicyTest -B"
    expected_exit: zero
    name: "JsonTreeWriter + ToNumberPolicy"

pr:
  title: "fix: JsonTreeWriter accepts finite BigDecimal/BigInteger like JsonWriter"
```

The full schema, including the optional `provenance` block (for tools that emit bugspecs from their own bug-discovery runs) and the per-command stdout/stderr matchers (for when exit codes lie), is documented in [`design/Upstream_PR_Tool_Design.md`](design/Upstream_PR_Tool_Design.md).

## How the workflow runs

For each spec, in order:

1. Validate the spec structure
2. Check `gh` auth + git config
3. Verify the fork's working tree is clean
4. Fork the upstream repo if needed, or use an existing fork
5. Fetch upstream and verify the spec's `expected_head_sha` (skipped if absent)
6. Sync the fork's base branch to upstream
7. Create the feature branch
8. Apply the regression-test patch and commit (the "red commit")
9. Run the regression test — it must fail (and the "tests actually ran" check must match)
10. Apply the fix patch(es) and commit (the "green commit(s)")
11. Run the regression test again — it must pass
12. Run sanity tests against adjacent suites — they must all pass
13. Show the operator the evidence (commit diff, test output, writeup, PR body)
14. Wait for approval. Options: `y` (push + open PR), `n` (abort), `f` (full output in pager), `d` (full diff in pager), `s` (skip in batch mode), `e` (edit PR body), `r` (re-run sanity tests)
15. On `y`: push the branch and open the PR via `gh`

If any test verification fails, the workflow halts immediately and records the failure in a per-bug `<bug_id>.outcome.yaml` file. Branches stay local; nothing is pushed without explicit approval.

## Batch mode

Process a directory of specs in alphabetical order:

```bash
bugspec process-dir examples/gson_bugs/
```

Approval gate runs per spec. `--only BUG-001,BUG-003` and `--skip BUG-002` flags let you cherry-pick. The batch writes a `batch_outcome.yaml` summary at the directory root.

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

## Safety

`--skip-tests --auto-approve` together is refused (exit 2). You cannot file a PR with neither test verification nor human approval.

Test output streams to per-step log files under `<log-dir>/` regardless of progress verbosity. Run with `--quiet` to suppress per-step terminal output for CI integration; the final status and PR URL are still printed.

## Subcommands

- `process <spec>` — Process a single spec end-to-end (default: with approval gate)
- `process-dir <dir>` — Process every spec in `<dir>/specs/` in alphabetical order
- `validate <spec>` — Validate spec schema + artifact file existence (no side effects)
- `show <spec>` — Print the parsed spec without executing

## Design

The full design lives at [`design/Upstream_PR_Tool_Design.md`](design/Upstream_PR_Tool_Design.md). It was Council-reviewed during the initial build (Protocol 1, three panelists, all FIX-REQUIRED in the first pass, all SHIP after 21 numbered fixes landed in v2). Council artifacts are in `reviews/`.

## Why this exists

Bug fix workflows are tediously repetitive. You have a bug, a test that proves it, a patch that fixes it, and a story to tell the upstream maintainer — and yet you still have to fork, clone, branch, commit, test, retest, push, and open the PR by hand for each one. The mechanical steps lend themselves to automation, but the discipline of red→green TDD and the human-approval gate before submission do not. `bugspec` automates the mechanical work, enforces the discipline, and leaves the operator in control of the moment that matters: confirming the change is worth filing.

Originally extracted from the [Quality Playbook](https://github.com/andrewstellman/quality-playbook) project, which generates the per-bug artifacts (patches + writeups) that bugspecs reference. QPB v1.5.9+ emits bugspec YAML directly as a post-Phase-6 step. The format is independent of QPB — anyone with a regression test patch and a fix patch can author a bugspec by hand and use the CLI.

## License

Apache 2.0
