# Panelist A — CLI Surface (197)

## Verdict
SHIP

## Verbs
Top-level `bugspec --help` lists exactly five commands + `--version`:

- `abort`        — Delete the local branch and mark outcome ABORTED.
- `process`      — Process a single spec end-to-end (two-pass).
- `process-dir`  — Process every spec in `<dir>/specs/` in alphabetical order.
- `show`         — Show the parsed spec + a preview of what the workflow would do.
- `validate`     — Validate spec schema + artifact file existence for 1+ paths.

Options: `--version`, `--help`. **Matches expected surface exactly.** No extras.

## process flags
`bugspec process --help` shows:

- `--dry-run` — Print every command without executing.
- `--force`   — Wipe any halted/mismatched state and re-run pass 1 from scratch.
- `--help`

**Matches expected (`--dry-run`, `--force`).** No extras.

## process-dir flags
`bugspec process-dir --help` shows:

- `--dry-run`
- `--force`
- `--only TEXT` — Comma-separated bug_ids to include.
- `--skip TEXT` — Comma-separated bug_ids to exclude.
- `--help`

**Matches expected (`--dry-run`, `--force`, `--only`, `--skip`).** No extras.

Minor stylistic note: `--dry-run` and `--force` have no short help strings (unlike on `process`, where both do). Cosmetic only — does not block ship.

## Dropped flags grep

`grep -nE "skip-tests|auto-approve|--log-dir|--evidence-lines|--quiet|--editor|--pager" bugspec/cli.py`:

```
12:Everything else (`--skip-tests`, `--auto-approve`, `--log-dir`, etc.) is
```

Single hit — module **docstring** (lines 3–14) documenting which v0.1.0 flags were removed. No live code path. Benign.

`grep -rnE ... tests/ --include="*.py"`:

```
tests/test_cli.py:74-80   (negative-assertion list inside test_process_help_lists_only_dry_run_and_force)
tests/test_cli.py:94-97   (negative-assertion list inside test_process_dir_help_only_dry_run_force_only_skip)
```

All 11 hits are inside `for gone in (...)` tuples that **assert the flag is absent** from `--help` output. These are test guards enforcing the removal contract, not fixtures invoking the flags. Benign — in fact desirable: they regression-lock the v0.1.0 → v0.2.0 surface contraction.

**No live references to dropped flags anywhere.**

## Help text per command
| command | short desc | options listed |
|---|---|---|
| `process` | "Process a single spec end-to-end (two-pass)." | `--dry-run`, `--force`, `--help` (each with help string) |
| `process-dir` | "Process every spec in `<dir>/specs/` in alphabetical order." | `--dry-run`, `--force`, `--only`, `--skip`, `--help` (only `--only`/`--skip` have help strings) |
| `abort` | "Delete the local branch and mark outcome ABORTED." | `--help` only |
| `validate` | "Validate spec schema + artifact file existence for 1+ paths." | `--help` only |
| `show` | "Show the parsed spec + a preview of what the workflow would do." | `--help` only |

All five have meaningful one-line descriptions. Surface is **clean and consistent.** Only cosmetic gap: `process-dir`'s `--dry-run`/`--force` lack the descriptive help strings their twins on `process` have. Non-blocking.

## Version output
```
bugspec, version 0.2.0
```
**Matches expected (`bugspec, version 0.2.0`) exactly.**

## Findings
Ranked by severity:

1. **(Cosmetic, non-blocking)** `process-dir --dry-run` and `process-dir --force` show no descriptive help string, while the same flags on `process` do. Consider copying the `process` help strings for surface symmetry. Does not affect correctness.
2. **(Informational)** The cli.py docstring at lines 3–14 documents the removed-flag list in prose. This is good DX — keep it.
3. **(Informational)** `tests/test_cli.py` lines 73–82 and 93–101 contain negative assertions guarding against regression of the removed flags. These are the *correct* pattern, not a lingering reference. Recommend retaining permanently.

No unsafe-combination guard remains:

```
grep -nE "skip_tests.*auto_approve|auto_approve.*skip_tests|_refuse_unsafe" bugspec/cli.py
EXIT=1   (no hits)
```

The v0.1.0 `--skip-tests`/`--auto-approve` mutual-exclusion check is fully gone, as required.

## Recommendation
**SHIP.** The CLI surface matches instruction 197's "Final CLI surface" section exactly:

- 5 verbs + `--version` — match.
- `process` flags = `{--dry-run, --force}` — match.
- `process-dir` flags = `{--dry-run, --force, --only, --skip}` — match.
- All seven dropped v0.1.0 flags absent from live code; the two grep hits in cli.py and tests/ are documentation/regression-guards respectively.
- Version reports `0.2.0`.
- Unsafe-combo guard cleanly removed alongside the flags it protected.

Optional polish (do not block 197): add short help strings to `process-dir --dry-run` / `--force` for symmetry with `process`.
