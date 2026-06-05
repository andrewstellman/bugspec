# bugspec — Design Document

*v1 created 2026-06-05; v2 same day after Protocol 1 Council review (Panelists A/B/C all FIX-REQUIRED on v1). This v2 incorporates 21 numbered fixes from the synthesis at `reviews/council_synthesis.md` plus decisions on 8 open questions. The Council's structural verdict on v1: design shape is sound, every fix is a tightening pass not a redesign.*

*v0.2.0 (post-instruction-197 redesign): two-pass UX collapse. Original
v1/v2 sections below are kept as historical record; the v0.2.0 section
immediately following supersedes the CLI surface + approval-gate +
outcome-schema sections of v2.*

---

## v0.2.0 redesign (instruction 197)

**Why.** Andrew's BUG-001 dry-run on a Java spec surfaced two UX gaps that v0.1.0 couldn't paper over:

1. **Too many options.** `process` shipped with 8+ flags (`--dry-run`, `--skip-tests`, `--auto-approve`, `--log-dir`, `--evidence-lines`, `--quiet`, `--editor`, `--pager`). Most were escape hatches nobody should reach for. The cognitive overhead obscured the one thing operators cared about: "did red→green→sanity actually verify, like we expected?"

2. **Evidence was buried in a 30-line stdout tail.** A non-Java dev couldn't tell at a glance whether `BUILD SUCCESS` vs `BUILD FAILURE` was in the output — and the same problem existed for every runner (pytest's color codes, Jest's mid-stream "Tests:" line, Go's `--- FAIL`). The tool already KNEW whether the regex matched, what line it was on, and what the verdict was — but didn't surface those as first-class evidence.

**The redesign** collapses the CLI to 4 verbs + 2 flags, replaces the in-process approval gate with a two-pass model, and prints an annotated log tree at the end of pass 1.

### CLI surface (v0.2.0)

```
bugspec process <spec>      [--dry-run] [--force]
bugspec process-dir <dir>   [--dry-run] [--force] [--only IDS] [--skip IDS]
bugspec abort <spec>
bugspec validate <spec>
bugspec show <spec>
bugspec --version
```

Every v0.1.0 flag not listed above is gone. `--force` is the only new flag.

### Two-pass execution

Pass 1 (steps 1-14): validate → auth → dirty-tree → fork-or-locate → fetch + SHA → sync base → create branch → apply red → commit red → red test → apply greens → commit greens → green test → sanity tests. Ends with the annotated log tree + a footer telling the operator the exact command to re-run for pass 2.

Pass 2 (steps 15-17): push branch → open PR → record outcome. Re-verifies `outcome.yaml.pass1.head_sha` against the live branch HEAD before pushing (defensive against operator force-pushes between passes).

The act of re-running `bugspec process <spec>` IS the approval. No prompts, no keypresses, no in-process gate.

### State machine

`detect_state` reads `outcome.yaml` + checks the local branch and returns one of:

| State | Detection | Action |
|---|---|---|
| `FRESH` | No outcome.yaml | Run pass 1 |
| `PASS1_COMPLETE` | `pass1.status == PASS1_COMPLETE` + branch HEAD matches `head_sha` | Run pass 2 |
| `PASS1_HALTED` | `pass1.status == PASS1_FAILED` | Refuse; suggest `abort` / `--force` |
| `BRANCH_MISMATCH` | Branch missing OR HEAD doesn't match recorded `head_sha` | Refuse; suggest `abort` / `--force` |
| `ABORTED` | `pass1.status == ABORTED` | Treat as `FRESH` |

`--force` bypasses state detection: delete the branch, wipe the logs dir, run pass 1.

### Annotated tree rendering

At the end of pass 1 (and in dry-run), `evidence.render_annotated_tree` prints one row per stdout/stderr log file with the verdict + matched line inline:

```
Logs saved to <log-dir>:

  step10.red-test.stdout.log     ← Red test: exit=1 ✓ VERIFIED_RED
                                    matched on line 247:
                                    "[ERROR] Tests run: 1, Failures: 1, ..."
  step10.red-test.stderr.log     (empty)
  step13.green-test.stdout.log   ← Green test: exit=0 ✓ VERIFIED_GREEN
                                    matched on line 251:
                                    "[INFO] Tests run: 1, Failures: 0, ..."
```

The matched line + line number are extracted by re-scanning the stdout log with the spec's `expected_stdout_match_regex`. The verdict is `VERIFIED_RED` / `VERIFIED_GREEN` if exit + match both verify, `FAILED` otherwise. Truncation cap: 100 chars.

### outcome.yaml schema (BREAKING)

v0.2.0 splits the outcome into `pass1` and `pass2` sub-blocks; the load-bearing field is `pass1.head_sha`, used by pass 2 to detect mid-pass branch tampering. v0.1.0 outcomes are detected by `is_v01_schema` and logged-as-warning + treated as FRESH.

### What's NOT touched

`subprocess_runner.py` is byte-identical to v0.1.0. The streaming-to-disk + ring-buffer + env-hardening discipline is the substrate the redesign rests on. `spec.py` (the YAML schema) and `git_ops.py` (patch apply/commit) are unchanged.

---

## v1/v2 (historical) below
---

## Purpose

Automate the file-an-upstream-PR workflow that QPB (and humans) keep repeating:

1. Fork the target repo (or use an existing fork)
2. Create a feature branch off `upstream/<base>`
3. Apply a regression-test patch and commit ("red commit")
4. Run the test to verify it FAILS on clean HEAD
5. Apply fix patches and commit (one or more "green commits")
6. Run the test to verify it PASSES after fix
7. Run adjacent test suites to verify no regression
8. Show the human evidence (test output + writeup + diff) for approval
9. On approval, push the branch and open the PR via `gh`

Every step is mechanical given a complete bug spec. The tool reads the spec, executes the workflow, surfaces evidence (including the diff), gates on human approval before push, and opens the PR.

Each PR is INDEPENDENT — maintainer can accept some and reject others without affecting siblings. The tool processes one bug at a time (with a batch-of-specs convenience wrapper).

## Non-goals

This tool does NOT:

- Discover bugs (that's QPB's job)
- Decide which bugs are worth filing (that's the operator's judgment)
- Write the fix patch or the regression test (those come from QPB or a human)
- Author the PR description (the operator writes it; the tool just attaches it)
- Merge PRs, respond to maintainer feedback, or close stale PRs (those are operator follow-ups)
- Track upstream PR status over time (use `gh pr status` separately)
- Run on Windows initially (Mac/Linux target; Windows compat is a follow-on)
- Support non-GitHub upstreams (GitLab/Bitbucket) in v1 — the `gh_ops` boundary is named so this can be added later without rewriting `workflow.py`

## Spec format

YAML. One spec file per bug. File reference for patches, PR body, writeup (not inline).

### Schema

```yaml
# Required: identity
bug_id: BUG-001
title: "JsonTreeWriter accepts finite BigDecimal/BigInteger like JsonWriter"

# Required: upstream + fork identity
upstream:
  owner: google
  repo: gson
  base_branch: main                # PR's base branch (default: main)
  expected_head_sha: "004e7a49"    # OPTIONAL — short SHA the patches were generated against
                                    # If present: verify and fail-closed-in-batch / prompt-in-tty if differs
                                    # If absent: skip the SHA check (human-authored specs against moving targets)

fork:
  owner: andrewstellman             # GitHub owner of the fork (not necessarily same as upstream)
  repo: gson                        # fork repo name (often same as upstream.repo; can differ)
  # If the fork doesn't exist, the tool will `gh repo fork upstream/repo --remote --clone`
  # under the upstream.owner/upstream.repo identity, then verify it landed at fork.owner/fork.repo.
  clone_dir: ~/Documents/gson-fork  # OPTIONAL — where the fork is cloned locally
                                    # If absent: defaults to <log-dir>/clones/<upstream.owner>-<upstream.repo>/

# Required: paths to artifacts (relative to spec file's directory)
artifacts:
  red_patch: patches/BUG-001-regression-test.patch
  green_patches:                    # LIST — supports refactor-then-fix shapes
    - patches/BUG-001-fix.patch
  pr_body: pr_descriptions/BUG-001.md
  writeup: writeups/BUG-001.md      # optional but recommended

# Required: branch
branch: qpb/bug-001-jsontreewriter-bigdecimal-overflow

# Required: commit metadata
red_commit:
  message: |
    test: add failing test for JsonTreeWriter BigDecimal overflow

    JsonTreeWriter.value(Number) rejects a finite BigDecimal value that
    JsonWriter.value(Number) accepts in STRICT mode...

# green_commits is a LIST, parallel to artifacts.green_patches.
# Single-fix bugs have a 1-element list; refactor-then-fix has 2+.
green_commits:
  - message: |
      fix: JsonTreeWriter accepts finite BigDecimal/BigInteger like JsonWriter

      The tree writer's finiteness check used doubleValue()...

# Required: test verification
red_test:
  command: "mvn -pl gson test -Dtest=Bug001RegressionTest -q -B"
  expected_exit: nonzero            # 'zero', 'nonzero', or integer (exact match)
  # OPTIONAL: stdout/stderr matching for cases where exit code lies
  # expected_stdout_match: "Tests run:"             # literal substring on stdout
  # expected_stdout_match_regex: "Tests run: [1-9]" # regex on stdout
  # expected_stderr_match: "..."                    # literal substring on stderr
  # expected_stderr_match_regex: "..."              # regex on stderr
  # Default: combined stdout+stderr is what the tool captures; matchers above target specific streams.
  timeout_seconds: 1800             # OPTIONAL — default 1800 (30 min) for test commands

green_test:
  command: "mvn -pl gson test -Dtest=Bug001RegressionTest -q -B"
  expected_exit: zero
  # Canonical "tests actually ran" idiom — prevents the "zero tests matched filter" footgun:
  expected_stdout_match_regex: "Tests run: [1-9]"
  timeout_seconds: 1800

# Optional: adjacent suites — run after green to verify no regression
sanity_tests:
  - command: "mvn -pl gson test -Dtest=JsonTreeWriterTest,ToNumberPolicyTest -q -B"
    expected_exit: zero
    name: "JsonTreeWriter + ToNumberPolicy"
    timeout_seconds: 1800

# Required: PR opening
pr:
  title: "fix: JsonTreeWriter accepts finite BigDecimal/BigInteger like JsonWriter"
  draft: false
  labels: []

# Optional: provenance — shown in evidence display
provenance:
  discovered_by: "QPB v1.5.8"
  run_directory: "~/Documents/QPB/harness_runs/20260604T220125Z/run-00"
  related_prs:
    - "fix: MapTypeAdapterFactory rejects duplicate keys on write (BUG-002 — pending PR)"
  # Reserved subkey for QPB v1.6.x structured fields — schema accepts any keys here
  # without complaint, so QPB can add metadata without breaking the schema:
  qpb:
    bug_class: "code-spec divergence"
    confidence: "high"
    qpb_commit_sha: "a33befa"
    discovered_at: "2026-06-04T22:56Z"
```

### Schema notes (changes vs v1)

- **`fork.owner` / `fork.repo` / `fork.clone_dir`** — required so the tool knows where to `gh pr create --head <fork>:<branch>` from.
- **`green_commits` is a list** — single-fix is `[ {message: ...} ]`; refactor-then-fix is `[ {message: refactor...}, {message: fix...} ]`. Parallel to `artifacts.green_patches` (same length).
- **`expected_head_sha` is OPTIONAL** — present means "verify and fail-closed-in-batch / prompt-in-tty if differs"; absent means skip the check.
- **`red_commit.files` / `green_commit.files` fields are REMOVED.** The tool runs `git diff --name-only HEAD` after `git apply` to discover what's been modified, then `git add` those exact paths. No spec-level file enumeration needed.
- **`expected_stdout_match` is literal substring; `expected_stdout_match_regex` is regex.** Separate fields, both can be set. Same shape for stderr. Combined stdout+stderr is captured by default; matchers target specific streams.
- **`timeout_seconds`** is per-command, default 1800 (30 min) for test commands. Halt with "timed out after N seconds" if exceeded.
- **`provenance.qpb.*`** is a reserved subkey — pydantic schema accepts any keys under it without complaint, so QPB v1.6.x can populate it freely.

## CLI surface

```
upstream-pr-tool <command> [options]

Commands:
  process <spec.yaml>             Process a single spec end-to-end (default: with approval gate)
  process-dir <dir>               Process every spec in <dir>/specs/, in alphabetical order
  validate <spec.yaml>            Validate spec schema and artifact file existence; no side effects
  show <spec.yaml>                Show the spec parsed + evidence preview without executing
  
Global options:
  --dry-run                       Print every command that would run without executing
  --skip-tests                    Skip test runs (faster, lower confidence)
  --auto-approve                  Auto-approve at the approval gate (replaces --skip-approval)
  --limit N                       In --auto-approve batch mode, cap auto-approval at N specs (default: 1)
  --continue-on-failure           In batch mode, continue to next spec on per-spec failure
  --halt-on-failure               Opposite — halt entire batch on first failure (default in batch)
  --log-dir DIR                   Write per-bug logs here (default: <spec-dir>/logs/)
  --evidence-lines N              Number of tail lines in evidence display (default: 30)
  --no-fork                       Assume fork exists at expected location; do not call `gh repo fork`
  --gh-host HOST                  For GitHub Enterprise (default: github.com)
  -v, --verbose                   More output

Spec selection (for process-dir):
  --only ID,ID,...                Process only specs matching these bug_id values
  --skip ID,ID,...                Skip these bug_ids
  --resume-from ID                Skip everything before this bug_id (alphabetical order)

Safety:
  --skip-tests + --auto-approve   REFUSED — exit 2 with "unsafe combination"
                                  (you cannot ship a PR with neither test verification nor human approval)
```

### Unsafe-combination policy

The tool hard-refuses combinations that would file a PR with neither verification:

- `--skip-tests --auto-approve` together → exit 2 with "Refusing: would file PR with no test verification and no human approval"
- `--skip-tests --auto-approve --skip-approval` (legacy alias) → same refusal
- `--auto-approve` alone without `--limit` → defaults to `--limit 1` (one auto-approval at a time is safe-ish)

## Per-step workflow

### Process step sequence (revised — step ordering fixed)

1. **Validate spec** — schema check (pydantic), artifact file existence, command shape sanity
2. **Auth check** — `gh auth status` reports authenticated; exit if not. Verify `repo` scope.
3. **Dirty-tree check** — if `fork.clone_dir` exists, verify `git status --porcelain` is empty. If not, halt with "uncommitted changes in <dir>; resolve before continuing." Skip if clone_dir doesn't exist yet (fresh clone next).
4. **Fork or locate** — if `--no-fork` not set, check for fork via `gh api repos/<fork.owner>/<fork.repo>`. If missing, `gh repo fork <upstream.owner>/<upstream.repo> --remote --clone` (note: `--remote`, NOT `--remote=true`). If present and `fork.clone_dir` doesn't exist, `gh repo clone <fork.owner>/<fork.repo> <clone_dir>`.
5. **Fetch upstream + verify SHA** (REORDERED — happens BEFORE any local destructive op):
   - `git fetch upstream <base_branch>`
   - If `upstream.expected_head_sha` is set: `git rev-parse --short upstream/<base_branch>` and compare. If differs:
     - In TTY mode: prompt the operator (y/n)
     - In non-TTY / batch mode: fail closed (skip this spec, log warning)
6. **Sync fork's base branch with upstream** (only after step 5 passes):
   - `git checkout <base_branch>`
   - `git reset --hard upstream/<base_branch>`
   - `git push origin <base_branch>`
7. **Create branch** — `git checkout -b <branch> upstream/<base_branch>`
8. **Apply red patch** — `git apply --whitespace=nowarn --ignore-whitespace --3way <red_patch>`. If conflict markers result, halt with "patch has conflict markers; resolve manually and re-run with --skip-red-apply."
9. **Stage + commit (red)** — `git diff --name-only HEAD` to discover modified files; `git add <those-files>`; `git commit -m <red_commit.message>`
10. **Run red test** — execute `red_test.command` with timeout; verify `expected_exit` and any `_match` / `_match_regex` conditions. Halt on red test passing unexpectedly (default behavior, opt-out via `--allow-empty-red`).
11. **Apply green patches** — for each patch in `artifacts.green_patches`: `git apply --whitespace=nowarn --ignore-whitespace --3way`; halt on first conflict.
12. **Stage + commit (green commits)** — for each green patch, after apply: discover modified files via `git diff --name-only HEAD`, `git add` them, `git commit -m <green_commits[i].message>`. Result: one commit per element of `green_commits`.
13. **Run green test** — verify `green_test.expected_exit` AND any `_match` conditions (this is where the "tests actually ran" idiom catches the zero-tests-matched footgun).
14. **Run sanity tests** — each `sanity_tests[i]` in order with its own timeout; halt on first failure. **Sanity failure recovery policy:** halt with explicit message: "Branch <name> has the green commit but sanity test <name> failed. Either `git reset --hard upstream/<base>` to discard, or fix and re-run with --skip-tests after addressing." Do not auto-clean the branch.
15. **Evidence display + approval gate** — see evidence section
16. **Push branch** — `git push -u origin <branch>`
17. **Open PR** — `gh pr create --repo <upstream.owner>/<upstream.repo> --base <base_branch> --head <fork.owner>:<branch> --title <pr.title> --body-file <artifacts.pr_body>` (+ `--draft` and `--label` flags)
18. **Record outcome** — write `<spec>.outcome.yaml` (format below)

## Test verification semantics

Default: **exit-code-driven** with optional stdout/stderr matching.

- `expected_exit: zero` → success means `subprocess.returncode == 0`
- `expected_exit: nonzero` → success means `subprocess.returncode != 0`
- `expected_exit: 1` → success means `subprocess.returncode == 1` (exact match)

Optional matchers (any combination — ALL must match for verification to pass):
- `expected_stdout_match: <literal-substring>` — case-sensitive substring on stdout
- `expected_stdout_match_regex: <pattern>` — `re.search`-style regex on stdout
- `expected_stderr_match: <literal-substring>` — same for stderr
- `expected_stderr_match_regex: <pattern>` — same for stderr

The tool always captures stdout and stderr separately. The combined stream is shown in evidence display.

### The "tests actually ran" idiom

The most common failure mode of a regression test PR is "the test runner ran zero tests because the filter didn't match" — exit code 0, build succeeds, but the PR claims a test that was never executed. The recommended pattern for `green_test`:

```yaml
green_test:
  command: "mvn -pl gson test -Dtest=Bug001RegressionTest -q -B"
  expected_exit: zero
  expected_stdout_match_regex: "Tests run: [1-9]"
```

For pytest:

```yaml
expected_stdout_match_regex: "[0-9]+ passed"
```

For pnpm/jest:

```yaml
expected_stdout_match_regex: "Tests:\\s+[1-9][0-9]* passed"
```

QPB v1.6.x spec generation should populate this field automatically based on the test runner detected.

### Red-test failure-mode policy

Default: red test passing unexpectedly is a HALT condition. The two common causes:

1. **Zero tests matched** — the test runner couldn't find the regression test. The spec's `red_test.command` filter is wrong, or the patch didn't actually create the test file. Halt.
2. **Test exists but doesn't exercise the bug** — the patch authored a stub. The spec is structurally valid but semantically empty. Halt.

Either way, the spec needs operator attention before this PR ships.

Opt-out: `--allow-empty-red` skips the halt and continues. Reserve for cases where the operator knows the red phase will pass (e.g., re-running a PR that was previously verified).

## Patch application

Default: `git apply --whitespace=nowarn --ignore-whitespace --3way <patch>`

- `--whitespace=nowarn` suppresses warnings about whitespace errors in the patch
- `--ignore-whitespace` tolerates whitespace drift (lines whose whitespace differs from the patch's expected lines)
- `--3way` enables merge-conflict-marker fallback when 2-way apply fails. Operator can resolve markers manually and re-run with `--skip-red-apply` / `--skip-green-apply`.

Failure modes:
- Patch file not found → halt
- 3-way apply produces conflict markers → halt with "patch has conflict markers in <files>; resolve manually"
- Patch applies successfully but `git diff` shows no changes → halt (patch was already applied, unexpected state)

## Evidence display + approval gate

Triggered after all tests pass, before push.

### Display structure

```
================ BUG-001 evidence ================
Branch: qpb/bug-001-jsontreewriter-bigdecimal-overflow
PR title: fix: JsonTreeWriter accepts finite BigDecimal/BigInteger like JsonWriter
Target: google/gson:main  (from andrewstellman:qpb/bug-001-...)

--- Commit chain ---
  abc1234  test: add failing test for JsonTreeWriter BigDecimal overflow
  def5678  fix: JsonTreeWriter accepts finite BigDecimal/BigInteger like JsonWriter

--- Diff stat (green commits) ---
[git show --stat for each green commit]

--- Red test (verified RED, exit=1) ---
[last 30 lines of red test output]

--- Green test (verified GREEN, exit=0, "Tests run: 1") ---
[last 30 lines of green test output]

--- Sanity tests (all PASSED) ---
- JsonTreeWriter + ToNumberPolicy: PASSED ("Tests run: 124, Failures: 0")

--- Writeup head (first 80 lines) ---
[writeup head]

--- PR body head (first 80 lines) ---
[PR body head]

================
Approve and push? [y/n/f/d/s/e/r/?]
```

### Approval gate options

- `y` — approve: push branch, open PR
- `n` — abort: do not push; branch stays local for inspection
- `f` — full evidence in `$PAGER` (or `less`): all test outputs + complete writeup + complete PR body
- `d` — full diff in `$PAGER`: `git show <green-commits>` for each green commit
- `s` — skip this spec (batch mode only): record SKIPPED in outcome, continue to next spec
- `e` — edit PR body in `$EDITOR`: opens `artifacts.pr_body` for in-place edit, then re-renders evidence display
- `r` — re-run sanity tests: useful if you suspect a flaky test cleared by retry
- `?` — show help

Defaults:
- `$PAGER` env var → falls back to `less` → falls back to dumping to stdout
- `$EDITOR` env var → falls back to `nano` → halts if neither found

## Progress output

Terminal progress output and subprocess capture are two orthogonal concerns
with two different right answers:

- **Subprocess capture** must stream stdout/stderr to per-step log files
  (`subprocess_runner.py`, six disciplines). Real test runs emit GB-scale
  output; capturing into memory OOMs the tool.
- **Terminal progress** must print step boundary markers, status updates,
  and elapsed-time ticks as work proceeds, so the operator can see what
  the tool is doing in real time.

The first real-fork run (gson, 2026-06-05) revealed that conflating these
produces a silent-by-default UX: streaming-to-disk was correct, but the
operator saw nothing on stdout between launch and the final summary and
had to diagnose from outside the tool (`ls`, `ps aux`) to confirm it
wasn't hung.

The `Progress` class (`upstream_pr_tool/progress.py`) lives on the terminal
side of that split. It uses `rich.console` for styled output. Every step
boundary in `workflow.py` is wrapped in `progress.step_start(N, name)`
before work + `progress.step_ok(...)` / `progress.step_fail(...)` /
`progress.step_skipped(...)` after. Long-running steps (red_test,
green_test, sanity_tests, fork, clone, fetch) wrap their subprocess call
in `progress_ticker(progress)` — a daemon thread that calls
`progress.step_tick(elapsed)` every ~30s while the subprocess runs.

Output format:

```
=== BUG-001 — <title> ===
Target: google/gson:main  (fork: andrewstellman:qpb/bug-001-...)

 [1/17] validate_spec ........................................... OK
 [2/17] auth_check ............................................... OK (logged in as andrewstellman)
 [3/17] dirty_tree_check ......................................... OK (clean)
 ...
 [10/17] red_test ................................................ [running 30s, 58s] OK (exit=1)
 ...
```

Dry-run mode renders the same step lines via `progress.dry_run_step(N, name, detail)`,
so dry-run output and real-run output share one layout — operators learn
one format. The banner gets a `[Dry-run]` tag so log scrapers can tell
them apart at a glance.

`--quiet` short-circuits every per-step method (and the spec/batch
headers) to a no-op while still emitting the final `Status: <outcome>`
and batch summary. CI integrations that only care about pass/fail use
`--quiet`; the per-step log files remain on disk for failure diagnosis.

## Per-bug outcome file format

Written after each spec completes (regardless of success/failure). Path: alongside the spec file as `<bug_id>.outcome.yaml`.

```yaml
bug_id: BUG-001
spec_path: /path/to/spec.yaml
status: SHIPPED | ABORTED | FAILED | SKIPPED
started_at: "2026-06-05T01:23:45Z"
ended_at: "2026-06-05T01:35:12Z"
tool_version: "0.1.0"

git:
  upstream_head_sha_at_start: "004e7a49"
  branch: qpb/bug-001-...
  red_commit_sha: "abc1234"
  green_commit_shas:
    - "def5678"

tests:
  red:
    command: "mvn -pl gson test -Dtest=Bug001RegressionTest -q -B"
    exit_code: 1
    expected: nonzero
    passed: true
    duration_seconds: 47
    log_path: logs/BUG-001.red.log
  green:
    command: "mvn -pl gson test -Dtest=Bug001RegressionTest -q -B"
    exit_code: 0
    expected: zero
    stdout_match_regex: "Tests run: [1-9]"
    stdout_match_passed: true
    passed: true
    duration_seconds: 43
    log_path: logs/BUG-001.green.log
  sanity:
    - name: "JsonTreeWriter + ToNumberPolicy"
      command: "mvn -pl gson test -Dtest=..."
      exit_code: 0
      passed: true
      duration_seconds: 89
      log_path: logs/BUG-001.sanity-0.log

pr:
  url: "https://github.com/google/gson/pull/3050"
  number: 3050
  state: open
  created_at: "2026-06-05T01:35:10Z"
  
errors: []  # populated if status != SHIPPED
```

## Subprocess management

Critical implementation discipline. The bash predecessor (`gson_prs/create_gson_prs.sh`) gets away with simple `subprocess.run(capture_output=True)`-style patterns because gson is small. Real test suites can emit GB-scale output. The Python tool MUST handle this correctly.

### Required disciplines

1. **Streaming-to-disk + ring buffer.**
   - Subprocess stdout/stderr stream to a log file via `subprocess.Popen` with `stdout=open(log_path, 'wb')`, `stderr=...`.
   - After `proc.wait()` returns, the tool reads from those files (or pipes) and keeps a ring buffer of the last N lines for evidence display (default N=200).
   - Never `capture_output=True` for test commands — OOMs on real output volumes.

2. **Per-command timeouts.**
   - `timeout_seconds` field on every command in the spec. Default 1800 (30 min) for test commands, 60 for git ops.
   - Uses `subprocess.Popen` + `threading.Timer` (or `asyncio.wait_for` if asyncio is adopted) to kill on timeout. Halt with "timed out after N seconds" error.

3. **Env hardening for non-TTY.**
   - All subprocess calls receive a hardened env:
     - `GH_PROMPT_DISABLED=1`
     - `GIT_TERMINAL_PROMPT=0`
     - `GIT_ASKPASS=/bin/false`
     - `SSH_ASKPASS=/bin/false`
     - `stdin=DEVNULL`
   - Without these, a `gh` or `git` prompt hangs the tool indefinitely in batch / CI / non-TTY contexts.

4. **Stderr captured separately.**
   - `stderr=subprocess.PIPE` (not `subprocess.STDOUT`). Some test runners (Maven, dotnet) write critical info only to stderr; merging loses it.
   - Both streams are logged separately; evidence display shows combined unless `--show-stderr-separately` is set.

5. **Working directory discipline.**
   - Every subprocess call sets `cwd=<fork.clone_dir>` explicitly. Never rely on `os.chdir`; concurrent specs would interfere.

6. **Exit code interpretation.**
   - Capture `process.returncode` after `wait()`.
   - Negative exit codes (e.g., `-9` for SIGKILL from our timeout) are surfaced as timeout errors, not as "nonzero exit success."

7. **Test commands shelled via `/bin/sh -c`.**
   - **Test commands are executed via `/bin/sh -c`** (not `shlex.split` into an argv list). Rationale: spec author = operator = trust boundary per this tool's "operator-level counterpart" framing. Re-parsing via `shlex.split` would break Maven's `-Dtest=Foo,Bar` properties and `&&`-chained commands. Git and gh subprocess calls use argv lists (the usual subprocess pattern); only the operator-supplied test command strings get shell treatment.

### Layout reflection

These disciplines warrant a dedicated module:

- `subprocess_runner.py` — the central abstraction
- `git_ops.py` and `gh_ops.py` — use it for their commands
- `test_runners.py` — uses it for test commands (renamed from `tests.py` to avoid clash with `tests/` directory)

## Multi-spec batch mode

`upstream-pr-tool process-dir <dir>` processes every `<dir>/specs/*.yaml` file in alphabetical order. Approval gate runs per spec — operator approves each PR individually unless `--auto-approve --limit N` is set.

### Selection flags

- `--only BUG-001,BUG-002` — process only these specs
- `--skip BUG-003` — skip these specs
- `--resume-from BUG-002` — alphabetical skip until this bug_id (resume after a partial run)

### Failure-handling defaults

- Default: halt batch on first per-spec failure (`--halt-on-failure` is implicit default)
- `--continue-on-failure`: explicit opt-in to skip failed specs and continue. Failed-spec status recorded in `batch_outcome.yaml`.

### End-of-run summary

After the batch completes, the tool prints a human-readable summary to stdout:

```
Batch complete. 4 specs processed, 3 SHIPPED, 0 FAILED, 1 SKIPPED, 0 ABORTED.

SHIPPED:
  BUG-001 → https://github.com/google/gson/pull/3050
  BUG-002 → https://github.com/google/gson/pull/3051
  BUG-004 → https://github.com/google/gson/pull/3052

SKIPPED:
  BUG-003 (operator pressed 's' at approval gate)

See logs in <log-dir>/ for full per-spec records.
```

Plus a `batch_outcome.yaml` at the batch directory for programmatic consumers.

### Non-TTY / batch fallbacks

When the tool detects it's running in a non-TTY context (e.g. `isatty(stdin) == False`):

- All `input()` prompts default-to-safe (HEAD-SHA mismatch → skip spec; existing-branch → skip; approval → require `--auto-approve` or skip)
- `--auto-approve --limit N` is the only way to ship PRs in non-TTY batch mode
- No `$EDITOR` fallback if needed for `e` command — that operation just isn't available in non-TTY

## Authentication

- **`gh` CLI must be authenticated** with `repo` scope (verified at startup via `gh auth status --show-token` and scope parsing). Public-repo-only scope fails the check with explicit error.
- **`git` must have a configured `user.name` + `user.email`.**
- **Fork creation requires `repo` scope** on the auth token.

The tool DOES NOT cache or store credentials. All auth flows through existing `gh` and `git` CLI state.

## Dependencies

Python **3.10+**. The QPB floor is 3.10; this tool inherits that constraint for shared-context consistency with operator's other tooling. Pattern matching is used for spec command interpretation.

`requirements.txt`:
```
PyYAML>=6.0,<7.0
click>=8.1,<9.0
pydantic>=2.5,<3.0
rich>=13.0,<14.0
```

Plus standard library: `subprocess`, `pathlib`, `logging`, `json`, `re`, `tempfile`, `shutil`, `dataclasses`.

External tools required at runtime:
- `git` (any modern version)
- `gh` (GitHub CLI ≥ 2.30 with `gh repo fork --remote` and `gh pr create --body-file`)
- Whatever the project's test runner is (`mvn`, `pytest`, `pnpm`, `dotnet`, etc.) — varies per spec

## Layout

```
~/Documents/AI-Driven Development/Upstream PR Tool/
├── design/
│   ├── Upstream_PR_Tool_Design.md  ← this doc
│   └── changelog.md                ← design-doc revision history
├── reviews/
│   ├── council_panelist_A_schema_workflow.md
│   ├── council_panelist_B_dx_future.md
│   ├── council_panelist_C_implementation.md
│   └── council_synthesis.md
├── upstream_pr_tool/                ← the Python package
│   ├── __init__.py
│   ├── cli.py                       ← entry point + click CLI definition
│   ├── spec.py                      ← pydantic models + YAML loading + validation
│   ├── workflow.py                  ← per-step orchestration; no subprocess directly
│   ├── subprocess_runner.py         ← streaming-to-disk + ring buffer + timeout + env hardening
│   ├── git_ops.py                   ← git subprocess wrappers
│   ├── gh_ops.py                    ← gh subprocess wrappers
│   ├── test_runners.py              ← test command abstraction (was tests.py)
│   ├── evidence.py                  ← rich-based terminal display + approval gate
│   └── outcome.py                   ← outcome file writer (consolidated, not in logging_helper.py)
├── tests/                           ← pytest tests for the tool itself
├── examples/
│   └── gson_bugs/                   ← worked example: 4 BUG specs + artifacts
│       ├── specs/
│       ├── patches/
│       ├── pr_descriptions/
│       └── writeups/
├── requirements.txt
├── pyproject.toml                   ← setuptools; entry point `upstream-pr-tool`
└── README.md
```

The tool is installable via `pip install -e .` for local development.

## Migration of the existing 4 gson specs

As initial validation, convert `~/Documents/AI-Driven Development/Quality Playbook/gson_prs/` artifacts into the YAML spec format:

```
examples/gson_bugs/
├── specs/
│   ├── 001-BUG-001.yaml
│   ├── 002-BUG-002.yaml
│   ├── 003-BUG-003.yaml
│   └── 004-BUG-004.yaml
├── patches/             ← copied from gson_prs/patches/
├── pr_descriptions/     ← copied from gson_prs/pr_descriptions/
└── writeups/            ← copied from gson_prs/writeups/
```

Verifies the spec format is expressive enough for the realistic case. The tool's `validate` command runs against all 4 specs and reports zero errors before the tool is considered done.

## Connection to QPB and the v1.6.x proposal

QPB v1.6.x has an existing proposal at `~/Documents/QPB/docs/design/QPB_v1.6.x_Bug_Report_PR_Automation_Proposal.md` that conceives of bug-report PR automation as a QPB feature. This tool is the *operator-level* counterpart: standalone, takes specs as input, runs the workflow.

The relationship:

- **Standalone tool ships first.** Operator uses it manually with hand-written or QPB-output-derived specs.
- **QPB v1.6.x adds a Phase 7 step that writes specs.** Post-Phase-6, when bugs are confirmed and TDD-verified, QPB optionally writes `<run-id>/upstream_pr_specs/<bug-id>.yaml` files using its existing artifact data. Operator then runs `upstream-pr-tool process-dir <run-id>/upstream_pr_specs/`.
- **The `provenance.qpb.*` reserved subkey** is the integration point. QPB can write `bug_class`, `confidence`, `qpb_commit_sha`, `discovered_at`, etc. without breaking the schema.

This tool does NOT depend on QPB. QPB users get value from it; non-QPB users (anyone with a regression test + fix patch) can use it for their own bugs.

## Decisions on Open Questions (resolved)

The v1 draft had 8 open questions. Decisions (from Council synthesis):

| OQ | Decision | Rationale |
|---|---|---|
| 1. click vs typer | **click** | 4-subcommand + ~15-flag shape fits click's idiom better |
| 2. pydantic vs hand-rolled | **pydantic v2, used lightly** | Validation error messages are load-bearing UX |
| 3. `expected_stdout_match` semantics | **Both literal + regex (separate fields)** | Operator picks per-test; regex when needed, literal when safer |
| 4. `rich` for terminal output | **rich** | Evidence display is the load-bearing UX moment |
| 5. Amending commits before push | **Defer to v1.1** | Keep v1 flow simple |
| 6. Multi-commit fixes | **Addressed via `green_commits` list** | Fixed in schema |
| 7. spec-from-qpb-run helper | **Defer (lives in QPB v1.6.x)** | Not this tool's scope |
| 8. Non-GitHub upstreams | **Defer + named `gh_ops` boundary** | v1 is GitHub-only; architecture supports future siblings |

## Acceptance criteria

The tool is "done" when:

### Tool-validation criteria (verifiable by operator without external dependencies)

1. **All 4 gson specs validate.** `upstream-pr-tool validate examples/gson_bugs/specs/*.yaml` reports zero errors.
2. **Dry-run is correct.** `upstream-pr-tool process examples/gson_bugs/specs/001-BUG-001.yaml --dry-run` prints the full command sequence for steps 1-17. Operator can read it and confirm correctness.
3. **End-to-end against test fork.** `upstream-pr-tool process examples/gson_bugs/specs/001-BUG-001.yaml --skip-tests` runs against a real fork of gson (Andrew's), halts at the approval gate, and on `y` opens a real PR. Validated against a private test fork first; on `n` the branch stays local.
4. **Batch mode end-to-end.** `process-dir examples/gson_bugs/` processes all 4 specs sequentially, with approval gate per spec. Final batch summary prints to stdout with all 4 statuses.

### Test coverage criteria

5. **`spec.py`** unit tests at ≥ **90%** line coverage. Validation logic is testable in isolation.
6. **`subprocess_runner.py`** unit tests at ≥ **80%** line coverage. Uses mocked subprocesses for timeout, env-hardening, ring-buffer behavior.
7. **`evidence.py`** unit tests at ≥ **70%** line coverage. Rendering hard to test fully; cover the data-shape paths.
8. **`workflow.py`** integration tests at ≥ **60%** line coverage. Test the orchestration with mocked subprocess + filesystem.

### Documentation criteria

9. **README has a 10-line "quick start"** that gets a user from `pip install -e .` to first dry-run.
10. **Each example spec is annotated** with comments explaining what each section does.

### Project-milestone (NOT acceptance — observable progress)

The 4 gson PRs being filed via the tool is the practical validation that the tool works in real use. It is NOT a tool-acceptance criterion because the merge step depends on Google's gson maintainers, which is uncontrollable. Filed/open is sufficient evidence.

## Out of scope / future work

- **QPB v1.6.x spec generation** — separate work item in QPB
- **Windows support** — Mac/Linux only initially; `host_ops` abstraction named for future Windows-port lifting
- **Non-GitHub upstreams** — `gh_ops` boundary named so GitLab/Bitbucket can be added later without rewriting `workflow.py`
- **PR templating per-repo** — operators may want jinja2 interpolation with `pr.body_template` + `pr.body_context`. Defer to v1.1.
- **Maintainer-reply automation** — operator handles manually
- **Multi-spec parallelism** — sequential is the right default; rate limits are unpredictable
- **Spec composition / inheritance** — flat specs only; no `extends` or `includes`
- **Amend before push** — see Open Question #5

## Council review trail

This v2 incorporates feedback from a Protocol 1 self-Council pass on the v1 draft. Three panelists were spawned in parallel via the Cowork Task tool:

- **Panelist A — YAML schema + workflow safety.** Verdict on v1: FIX-REQUIRED. 13 findings; all addressed in v2.
- **Panelist B — DX + future-proofing.** Verdict on v1: FIX-REQUIRED. 7 substantive items; all addressed in v2.
- **Panelist C — Implementation feasibility + dependency hygiene + acceptance criteria.** Verdict on v1: FIX-REQUIRED. 8 items including the subprocess-management discipline (now its own section); all addressed in v2.

Full Council artifacts: `reviews/council_panelist_A_schema_workflow.md`, `reviews/council_panelist_B_dx_future.md`, `reviews/council_panelist_C_implementation.md`, synthesis at `reviews/council_synthesis.md`.

### Items rejected after Council consideration

- **Multi-spec parallelism with rate limiting** (Panelist B suggestion) — rejected; sequential gives clear per-PR evidence.
- **Maintainer-reply automation** (Panelist B item) — confirmed out of v1 scope.

## Confidence

The v2 design has been Council-reviewed and tightened. The shape matches the working bash predecessor (`gson_prs/create_gson_prs.sh`); the additions are the operator-grade discipline (subprocess management, evidence including diff, batch selection, outcome files, refused-unsafe-combinations) that the bash version couldn't reasonably support.

Implementation is estimated at 600-900 lines of Python (including tests + examples), 1-2 days of focused worker time, low risk of scope sprawl given the tight non-goals.

Ready for worker instruction.
