# Panelist B — State Machine + Substrate (197)

## Verdict
SHIP

## State detection (5 states)

`detect_state` lives at `bugspec/workflow.py:152-227`; dispatch lives in
`process_spec` at `bugspec/workflow.py:1301-1379`.

| State | Detection logic (file:line) | Dispatch action | Matches design? |
|---|---|---|---|
| `FRESH` | `read_outcome` returns `None` OR `is_v01_schema(data)` is True (workflow.py:171-178). Unknown/missing `pass1.status` also degrades to FRESH (workflow.py:187-190). | `_run_pass1` (workflow.py:1347-1356) | Yes — exactly matches the design rule "no outcome AND no matching branch". The legacy-schema degrade ALSO triggers FRESH, per instruction §"outcome.yaml schema" ("if old-schema outcome.yaml exists, log a warning and treat as FRESH"). |
| `PASS1_COMPLETE` | `pass1.status == "PASS1_COMPLETE"` AND `branch_exists` returns True AND `rev_parse_short(refs/heads/<branch>)` prefix-matches `pass1.head_sha` (workflow.py:192-227). Bi-directional prefix match (workflow.py:222-226) handles short/long SHA forms. | `_run_pass2` (workflow.py:1358-1368) | Yes — instruction §"State machine" specifies "HEAD matches green_commits[-1].message first line"; implementation uses the stronger `head_sha` check stored in `outcome.yaml.pass1.head_sha`, which the instruction itself elevates to the load-bearing pass-2 verification field (§"outcome.yaml schema": "pass1.head_sha is the load-bearing field for pass-2 state verification"). Stronger than the design spec — a clean improvement. |
| `PASS1_HALTED` | `pass1.status == "PASS1_FAILED"` (workflow.py:185-186) | Returns SKIPPED `WorkflowResult` with `error="refused: state=PASS1_HALTED"`; CLI prints refusal block (cli.py:107-onward). | Yes — matches the design. |
| `BRANCH_MISMATCH` | `pass1.status == "PASS1_COMPLETE"` but either `branch_exists` returns False, `branch_exists` throws, OR `rev_parse_short` throws/mismatches (workflow.py:198-226). | Refusal block — same SKIPPED path as PASS1_HALTED. | Yes — design says "Branch exists but HEAD commit message doesn't match spec"; implementation extends to cover "branch deleted out from under us" (which is a stricter, safer interpretation). |
| `ABORTED` | `pass1.status == "ABORTED"` (workflow.py:183-184). | `_run_pass1` (treated as FRESH at workflow.py:1347). | Yes — matches the design ("Treat as FRESH"). Branch-existence is NOT re-checked, which matches the design comment "operator already cleaned up" via `abort_spec`. |

All five states are detected by distinct, non-overlapping logic; dispatch routes to the action required by the instruction's state-machine table. Priority ordering (ABORTED checked before PASS1_FAILED, both before PASS1_COMPLETE) is documented in the docstring at `workflow.py:163-170` and matches the implementation.

## --force semantic

Verified. `process_spec` (workflow.py:1322-1338): when `force=True`, calls `_force_reset` BEFORE any state detection, then unconditionally runs `_run_pass1`. `_force_reset` (workflow.py:1134-1178):

- Deletes the local branch (checks out base first to avoid the "can't delete current branch" failure mode — workflow.py:1156-1165).
- `shutil.rmtree`s the logs dir (workflow.py:1174-1178).
- Best-effort: missing branch / missing logs dir are silently ignored (workflow.py:1147-1173). This matches the instruction ("delete the local branch (if any), wipe the logs dir, re-run pass 1").
- Returned state is `"FRESH"` so the CLI's outcome-writing path treats the result as a fresh pass-1 (workflow.py:1338).

The instruction's refusal-case examples both name `--force` as the escape hatch; the refusal copy that the CLI prints matches that contract. `--force` works regardless of input state (PASS1_HALTED, BRANCH_MISMATCH, PASS1_COMPLETE, even FRESH).

## State-related tests pass

```
22 passed, 166 deselected in 0.28s
```

Full breakdown:

- `tests/test_state_machine.py`: 7 passed (FRESH-when-no-outcome, FRESH-when-v01-schema, ABORTED, HALTED-when-pass1-failed, PASS1_COMPLETE-when-head-matches, BRANCH_MISMATCH-when-branch-missing, BRANCH_MISMATCH-when-head-differs). One test per state plus the v0.1-schema degrade case and the two distinct BRANCH_MISMATCH sub-causes.
- `tests/test_force.py`: 3 passed (force_reset wipes branch+logs; force on PASS1_HALTED re-runs pass 1; force on BRANCH_MISMATCH re-runs pass 1).
- `tests/test_abort.py`: 3 passed (deletes branch+marks outcome, creates stub when no outcome, preserves logs).
- `tests/test_pass2_head_sha_verification.py`: 3 passed (proceeds on match, refuses on changed HEAD, prefix-match proceeds).
- `tests/test_workflow.py`: 2 passed (pass2 HEAD-SHA mismatch refuses, process_spec --force wipes and runs pass 1).
- `tests/test_cli.py`: 2 passed (process help lists only --dry-run/--force; process-dir help only --dry-run/--force/--only/--skip).
- `tests/test_outcome.py`: 2 passed (mark_aborted flips existing, mark_aborted creates stub when missing).

The state-machine behaviour is exercised at three layers: pure `detect_state` (test_state_machine), `process_spec` dispatch (test_workflow, test_force), and CLI integration (test_cli, test_abort). The pass-2 HEAD-SHA defensive re-verify (workflow.py:993-1018) has its own dedicated suite.

## subprocess_runner.py preservation

```
$ git diff 053daaf HEAD -- bugspec/subprocess_runner.py
(empty)

$ git diff HEAD~1 HEAD -- bugspec/subprocess_runner.py
(empty)
```

Byte-identical to the v0.1.0 substrate commit (053daaf). NOT in the 1880-line diff stat for HEAD~1..HEAD. Streaming-to-disk + ring-buffer + env-hardening discipline preserved exactly as instructed in §"Critical: subprocess_runner.py is untouched".

## spec.py + git_ops.py preservation

`spec.py`:

```
$ git diff HEAD~1 HEAD -- bugspec/spec.py
@@ -1,6 +1,6 @@
 """Pydantic v2 models for the bugspec YAML spec format.

-Schema source of truth: design/Upstream_PR_Tool_Design.md (v2 post-Council),
+Schema source of truth: design/bugspec_Design.md (v2 post-Council),
 "Spec format / Schema" section. Every field in the design's example YAML is
 modelled here, including OPTIONAL fields.
```

Two lines changed — the docstring pointer to the renamed design doc (`Upstream_PR_Tool_Design.md` → `bugspec_Design.md`). Zero schema fields changed. Matches instruction §"Out of scope": "Don't change the spec format (.yaml schema in spec.py stays exactly as it is)".

`git_ops.py`:

```
$ git diff HEAD~1 HEAD -- bugspec/git_ops.py
(empty)

$ git diff 053daaf HEAD -- bugspec/git_ops.py
(empty)
```

Byte-identical to v0.1.0. Note: my charter document predicted `branch_exists`/`branch_delete` "may have been added in 194 (v0.1.0)" — verified via `git show 053daaf:bugspec/git_ops.py | grep 'def (branch_exists|branch_delete)'`; both functions were already present in the v0.1.0 baseline at 053daaf. Apply/commit/diff_name_only/add/checkout/reset_hard/push/fetch/rev_parse_short all unchanged. Matches instruction §"Out of scope": "Don't change the patch-application logic (git_ops.py apply / commit functions stay)".

## Findings

Ranked, all non-blocking:

1. **NIT — `_force_reset` swallows all branch-delete errors silently** (workflow.py:1172-1173). If `git_ops.branch_delete` throws (e.g. permission, locked ref), the operator gets no warning before pass 1 then fails at step 7 ("branch already exists"). The post-condition contract for `--force` is "after this, a fresh branch will be created", and silent failure here violates that contract subtly. Suggest: at least log to the runner's log_dir. Non-blocking because v0.1.0 substrate already routes git errors to log files, and step 7's existing skip-with-`--force`-hint is a reasonable fallback.

2. **NIT — `_force_reset` does not delete `outcome.yaml`** (workflow.py:1134-1178). It wipes the logs directory, but if `outcome.yaml` is OUTSIDE `_spec_log_dir` (which it currently is — it lives in `<spec_dir>/logs/<bug_id>/<bug_id>.outcome.yaml`, i.e. inside the wiped dir), this is fine. Verified `outcome_mod.read_outcome` resolves the same dir as `_spec_log_dir`, so they're aligned. If outcome.yaml ever moves, `--force` semantics break. Recommend a comment in `_force_reset` noting the assumed colocation, or have `_force_reset` explicitly call `outcome_mod.delete` if such a helper existed. Non-blocking; the current behaviour is correct for the current layout.

3. **OBSERVATION — `detect_state` allows `runner=None, clone_dir=None`** and returns PASS1_COMPLETE without branch verification in that case (workflow.py:193-196). The docstring documents this ("Caller didn't supply git context — trust the outcome and return PASS1_COMPLETE; pass 2 will verify before pushing"), and `_run_pass2` does re-verify (workflow.py:993-1018). This is a defensible defense-in-depth choice. No action needed.

4. **OBSERVATION — Bi-directional prefix match for SHA comparison** (workflow.py:222-226 and 1007-1010). `actual_head.startswith(recorded_head) or recorded_head.startswith(actual_head)` correctly handles `7-char vs 40-char` SHA formats without forcing the caller to remember which is stored. Clean. No action needed.

5. **OBSERVATION — ABORTED state does NOT re-check branch presence before dispatching to pass 1.** Per the instruction, ABORTED means "outcome.yaml status == ABORTED AND no local branch". If for some reason the branch was re-created after abort (unusual but possible), the state machine returns ABORTED → runs pass 1 → step 7 sees the branch exists → SKIPS with "re-run with --force" message. This is graceful, but technically the state machine could detect a "phantom" ABORTED+branch combination and route it to BRANCH_MISMATCH. Minor; current behaviour fails safely.

No FIX-REQUIRED findings. All charter items pass.

## Recommendation

SHIP. State detection is correct and complete across all 5 states; dispatch routes to the correct action for each; `--force` semantics are clean and idempotent; the v0.1.0 substrate (`subprocess_runner.py`, `git_ops.py`) is preserved byte-for-byte; `spec.py` schema is untouched (only a docstring pointer updated); 22/22 state-related tests pass. The implementation actually goes one step beyond the instruction by using `pass1.head_sha` for state validation (which the instruction itself nominates as load-bearing for pass 2) rather than `green_commits[-1].message` first-line matching — a strictly safer choice.

Carry the two NIT items (silent branch-delete failures, outcome.yaml/log-dir colocation assumption) as v0.2.1 polish but they do not block 197.
