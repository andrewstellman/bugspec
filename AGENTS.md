# bugspec — Agent Guide

This file helps AI coding agents (and humans) get oriented in this repo. Read it first when entering a fresh session.

## What this is

`bugspec` is two things in one repo:

1. **A standard.** A language-agnostic YAML format for describing a TDD-reproducible bug fix: a regression test that fails on upstream HEAD, a fix patch that makes it pass, the commit messages, the PR title and body, and adjacent test suites to confirm no nearby regression. Any language with a test runner works the same way; only the `command:` field varies. As of v0.3.0, the runner-specific boilerplate (command shape, "tests actually ran" regex, exit code, timeout) is encoded in **profiles** so a spec author writes only `profile: maven` + a `vars` block.
2. **A reference CLI.** A Python tool that reads a bugspec, executes the workflow (fork → branch → red commit → run test → green commit → run test → sanity tests → annotated log tree → push → open PR), and surfaces evidence at each step. The CLI runs in **two passes**: pass 1 verifies (steps 1–14, ends with the annotated log tree); pass 2 (same command again, after operator inspection) pushes the branch and opens the PR. The act of re-running the command IS the approval.

## Read order for fresh sessions

1. `AGENTS.md` (this file) — orientation
2. `ai_context/DEVELOPMENT_CONTEXT.md` — origin, version history, active decisions, what's out of scope
3. `ai_context/TOOLKIT.md` — how to run tests, add a profile, add a runner, do a release
4. `README.md` — the user-facing pitch + worked example
5. The relevant `bugspec/*.py` module for the work you're doing

## Repo layout

```
bugspec/                       # repo root
├── AGENTS.md                  # this file — orientation for agents
├── README.md                  # user-facing standard + CLI pitch
├── LICENSE                    # Apache 2.0
├── pyproject.toml             # package metadata + dependencies
├── requirements.txt           # pinned dev requirements
├── ai_context/                # agent / maintainer documentation
│   ├── DEVELOPMENT_CONTEXT.md # origin, history, decisions, scope
│   └── TOOLKIT.md             # how to develop on this repo
├── bugspec/                   # the Python package
│   ├── __init__.py            # version + module docstring
│   ├── cli.py                 # click-based CLI: process / process-dir / abort / validate / show
│   ├── workflow.py            # two-pass state machine + per-step orchestration
│   ├── spec.py                # pydantic BugSpec model + from_yaml resolution
│   ├── evidence.py            # annotated log tree (end-of-pass-1 UX)
│   ├── outcome.py             # outcome.yaml writer + state detection
│   ├── progress.py            # terminal step-marker output
│   ├── subprocess_runner.py   # SUBSTRATE — byte-frozen since v0.1.0 (don't touch)
│   ├── git_ops.py             # git command wrappers
│   ├── gh_ops.py              # gh CLI wrappers (fork / pr-create / auth)
│   ├── test_runners.py        # generic shell command runner with verification
│   └── profiles/              # v0.3.0 built-in runner profiles
│       ├── __init__.py        # load_profile + resolve_step_dict + provenance
│       ├── maven.yaml         # Java / Maven (JUnit-style)
│       ├── pytest.yaml        # Python / pytest
│       ├── jest.yaml          # JavaScript / Jest
│       ├── go-test.yaml       # Go / `go test`
│       ├── cargo-test.yaml    # Rust / `cargo test`
│       ├── dotnet-xunit.yaml  # .NET / xunit via `dotnet test`
│       ├── dotnet-nunit.yaml  # .NET / NUnit via `dotnet test`
│       ├── dotnet-mstest.yaml # .NET / MSTest via `dotnet test`
│       ├── rspec.yaml         # Ruby / RSpec
│       └── sbt.yaml           # Scala / sbt testOnly
├── design/                    # architecture + Council notes
│   └── bugspec_Design.md      # full schema reference + design rationale
├── examples/                  # worked example: 4 gson bug fixes
│   └── gson_bugs/             # patches + writeups + specs for BUG-001..004
├── reviews/                   # Council artifacts from prior instructions
└── tests/                     # ~270 tests; >85% total coverage
    ├── profiles/              # 10 per-profile test files (NEW v0.3.0)
    ├── fixtures/profiles/     # 20 fixture files (red+green per profile)
    └── test_resolution.py     # cross-cutting resolution algorithm tests
```

## Standing conventions

- **Profile-first specs.** New specs should declare `profile: maven` (or `pytest`, etc.) + a `vars:` block, not explicit `command:` / `expected_exit:` / `expected_stdout_match_regex:` on every step. The profile fills those in; the spec is much smaller. Only override individual fields when the spec genuinely needs different behaviour.
- **Both red and green need the tests-ran regex.** Every test step's `expected_stdout_match_regex` (or `expected_stdout_match`) MUST be set — either explicitly on the step or via the profile defaults. Without it, the test passes when the runner reports "Tests run: 0" or "no tests collected" — defeating the verification. The v0.3.0 tree + verdict banner emit a `⚠ (exit-only)` warning for any step lacking a matcher; v0.3.1 may upgrade this to a hard failure.
- **Branch naming.** New bugspec-discovered bugs use `bugspec/<bug-id>-<short-description>`. QPB-discovered bugs (legacy) still use `qpb/<bug-id>-<short-description>` for historical reasons — see BUG-001..004 in `examples/`.
- **Use `pre_test_command` for style/format gates.** When the target repo's CI enforces Spotless / prettier / black / etc., set `pre_test_command` (and the paired `pre_test_suggested_fix`) at the top level of the spec so style violations halt pass 1 BEFORE they reach upstream CI. The hook runs as step 10 of pass 1; profile-var substitution applies. *(v0.3.1)*
- **Use `bugspec check` after pass 2.** Once the PR is open, run `bugspec check <spec> --watch` to surface and recover from CI failures. On failure the subcommand assembles a self-contained fix-prompt markdown package (with detector-identified runner, violation excerpt, and suggested fix command) the operator can hand to any AI coding assistant. *(v0.3.1)*
- **Substrate immutability.** `bugspec/subprocess_runner.py` was byte-frozen as of v0.1.0 (Council Panelist B verification at commit `053daaf`). Preserved through v0.2.0, v0.3.0, and v0.3.1 — verify any release with `git diff 053daaf -- bugspec/subprocess_runner.py | wc -l` (expects 0). Any change to it requires a separate substrate-update protocol with cross-platform verification and an opt-in version bump. Don't touch it for normal work.

## Pointers

- For the active decisions log and out-of-scope list, see [`ai_context/DEVELOPMENT_CONTEXT.md`](ai_context/DEVELOPMENT_CONTEXT.md).
- For how to run tests, add a profile, add a runner, and do a release, see [`ai_context/TOOLKIT.md`](ai_context/TOOLKIT.md).
- For the full bugspec YAML schema, see [`design/bugspec_Design.md`](design/bugspec_Design.md).
- For the Council protocols used in this repo's instruction-driven changes, see QPB's [`DEVELOPMENT_PROCESS.md`](https://github.com/andrewstellman/quality-playbook/blob/main/ai_context/DEVELOPMENT_PROCESS.md).
