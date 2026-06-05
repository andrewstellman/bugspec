# gson bug suite

This directory holds the four gson bug specs (BUG-001 through BUG-004), their
regression-test patches, fix patches, PR descriptions, and writeups. The suite
exists as the canonical worked example for bugspec — each bug is a real,
upstream-reproducible defect that the tool drives end-to-end from spec to
opened PR.

## Layout

```
examples/gson_bugs/
├── specs/                # YAML specs (one per bug; profile-based v0.3.0+)
│   ├── 001-BUG-001.yaml
│   ├── 002-BUG-002.yaml
│   ├── 003-BUG-003.yaml
│   └── 004-BUG-004.yaml
├── patches/              # red (regression-test) + green (fix) patches
│   ├── BUG-001-regression-test.patch
│   ├── BUG-001-fix.patch
│   ├── ...
├── pr_descriptions/      # PR body markdown (passed to `gh pr create --body-file`)
├── writeups/             # long-form root-cause analyses
└── README.md             # this file
```

## Spec convention — profile: maven + pre_test_command

All four specs use `profile: maven` (v0.3.0+) plus a `pre_test_command` hook
(v0.3.1+). The hook runs `mvn -pl {module} spotless:check` between
`apply_red_patch` and `red_test`, catching google-java-format violations
locally before they surface as a CI failure on the opened PR.

The conventional pair for any gson spec:

```yaml
pre_test_command: "mvn -pl {module} spotless:check"
pre_test_suggested_fix: "mvn -pl {module} spotless:apply"
```

If `pre_test_check` fails (step 10/15), pass 1 halts and prints the suggested
fix command. The operator runs that, then either `bugspec abort` + re-runs
clean, or updates the patch source to be style-compliant from the start (the
preferred path — see below).

## Patch convention — verify against Spotless before checking in

gson's CI runs `mvn verify` which includes `spotless:check` against
google-java-format (GOOGLE style). Local test runs (`mvn -pl gson test`) do
NOT trigger Spotless. This is the trap that bit BUG-001 the first time it
shipped: pass 1 + pass 2 ran clean locally, PR opened, CI failed within 46
seconds on Spotless violations.

The fix is to pre-verify any new patch against Spotless before checking it
into this directory:

```zsh
cd ~/Documents/gson-fork
git checkout main && git fetch upstream main
git checkout -b /tmp/spotless-check-BUG-00N upstream/main
git apply ~/Documents/QPB/repos/bugspec/examples/gson_bugs/patches/BUG-00N-regression-test.patch
mvn -pl gson spotless:apply -q
# If anything changed: copy the reformatted file back into the .patch
git diff
# Verify spotless now passes:
mvn -pl gson spotless:check -q
# Cleanup:
git checkout main && git branch -D /tmp/spotless-check-BUG-00N
```

Typical Spotless reformatting patterns observed on gson regression tests:

- **Single-line `try { ... } catch (...) { ... }`** → reformatted to multi-line
  with the `}` and `catch` on separate lines.
- **Single-line anonymous-class `new Object() { @Override public String
  toString() { return "k"; } }`** → reformatted to multi-line with each
  `@Override` and method body indented on their own lines.
- **One-line Javadoc `/** Regression test for ... */` >100 chars** → reflowed
  to multi-line `/**\n * ...\n */`.
- **Long fluent-builder chains** kept on a single line if they fit in 100
  columns; broken up only when they don't.

bugspec's `pre_test_command` hook is a safety net for the case where this
pre-verification step is skipped or a future Spotless version tightens its
rules. The patches in this directory are pre-formatted to pass
`spotless:check` as of upstream gson `004e7a49` (2026-06-05).

## Suite status (as of bugspec v0.3.1)

| Bug | Status | Notes |
|---|---|---|
| BUG-001 | PR #3035 opened (https://github.com/google/gson/pull/3035) | First PR landed; one CI recovery cycle (Spotless), then green. |
| BUG-002 | spec + patches ready | Ready for operator to `bugspec process examples/gson_bugs/specs/002-BUG-002.yaml`. |
| BUG-003 | spec + patches ready | Same. |
| BUG-004 | spec + patches ready | Same. |

See `ai_context/DEVELOPMENT_CONTEXT.md` § "Case study: BUG-001's path to merge"
for the full institutional knowledge from the BUG-001 trajectory.

## How to file 002 / 003 / 004 (operator next steps)

```zsh
cd ~/Documents/QPB/repos/bugspec
bugspec process examples/gson_bugs/specs/002-BUG-002.yaml --dry-run  # sanity-check
bugspec process examples/gson_bugs/specs/002-BUG-002.yaml            # pass 1
# (inspect annotated tree, read logs)
bugspec process examples/gson_bugs/specs/002-BUG-002.yaml            # pass 2 → opens PR
bugspec check   examples/gson_bugs/specs/002-BUG-002.yaml --watch    # watch CI
```

If pre_test_check fails at step 10, see `ai_context/TOOLKIT.md` § "Recovering
from CI failures" for the two-path recovery flow.
