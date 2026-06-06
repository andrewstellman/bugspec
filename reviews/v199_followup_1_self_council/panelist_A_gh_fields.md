# Panelist A — v199 follow-up 1 Self-Council (bugspec v0.3.2 gh field-name fix)

## 1. Charter recap

Verify, against the LIVE `gh pr checks` CLI (not mocks), that bugspec v0.3.2's
switch from `conclusion`/`detailsUrl` to `bucket`/`link` is real, complete, and
behaves end-to-end against PR `google/gson#3036`.

Repo: `/Users/andrewstellman/Documents/QPB/repos/bugspec/` @ `bcb6448` (confirmed).

---

## 2. LIVE GH VERDICT

### Step 1 — New field names succeed (LOAD-BEARING)

Command:
```
gh pr checks 3036 --repo google/gson --json name,state,bucket,startedAt,completedAt,link,workflow,description,event
```

Excerpt (first row):
```json
{"bucket":"pass","completedAt":"2026-06-05T23:42:03Z","description":"","event":"",
 "link":"https://github.com/google/gson/runs/79831668255","name":"ClusterFuzzLite/CIFuzz",
 "startedAt":"2026-06-05T23:42:02Z","state":"SUCCESS","workflow":""}
```

- Exit: 0
- 20 rows returned
- `bucket` and `link` keys present in payload
- No "Unknown JSON field" error

**PASS.**

### Step 2 — Old field names fail (regression guard)

```
$ gh pr checks 3036 --repo google/gson --json conclusion 2>&1 | head -3
Unknown JSON field: "conclusion"
Available fields:
  bucket
```

```
$ gh pr checks 3036 --repo google/gson --json detailsUrl 2>&1 | head -3
Unknown JSON field: "detailsUrl"
Available fields:
  bucket
```

Both old field names are explicitly rejected by `gh`. Confirms the v0.3.1 bug is
not theoretical and the v0.3.2 fix is necessary. **PASS.**

---

## 3. Code verification table (steps 3 - 6)

| # | Item | Location | Result |
|---|------|----------|--------|
| 3a | `_GH_JSON_FIELDS` matches required field list | `bugspec/ci_check.py:217-219` | PASS — `"name,state,bucket,startedAt,completedAt,link,workflow,description,event"` byte-identical to charter |
| 3b | Field extraction reads from `bucket` + `link` | `bugspec/ci_check.py:256-267` | PASS — `bucket=row.get("bucket")`, `details_url=row.get("link")` |
| 3c | `TERMINAL_BUCKETS` set | `bugspec/ci_check.py:47` | PASS — `{"pass", "fail", "cancel", "skipping", "stale"}` (exact match) |
| 3d | Success/failure detection via bucket | `bugspec/ci_check.py:74-93`, `bugspec/fix_prompt.py:307` | PASS — `category` derived from `bucket`; `is_failure` is `category == "failure"`; fix_prompt failure filter is `c.bucket == "fail"` (not conclusion) |
| 3e | No remaining `conclusion`/`detailsUrl` refs in `bugspec/**` | `grep -rn 'conclusion\|detailsUrl' bugspec/` | PASS (with note) — only matches are in changelog docstrings (`ci_check.py:38-46` migration comment + `__init__.py:6` release-notes). All live code paths cleaned. |
| 4 | Live `bugspec check` non-watch | `bugspec check examples/gson_bugs/specs/002-BUG-002.yaml` | PASS — no error; 20-row Rich snapshot table renders (17 success, 3 skipped); exit code = 0; matches build agent's report (20 terminal checks) |
| 5 | Live `bugspec check --watch` (single poll) | same spec, `--watch` | PASS — Live table renders one frame ("watching (0s / 1800s)"); loop exits cleanly because `all_terminal` is true on first poll; exit code = 0; no Ctrl-C needed |
| 6a | Test mock function uses `bucket=` kwarg + `link` + real-shape values | `tests/test_check_command.py:78-93` | PASS (with NIT) — helper is named `_gh_check_row` (not `_make_check_row` as charter states); signature `bucket: str | None`, payload key `"link"`, payload key `"bucket"`. Bucket values used across the file: `pass`, `fail`, `pending` (real gh shape). `cancel` / `skipping` / `stale` are not exercised in unit tests but are covered by `TERMINAL_BUCKETS` + the live PR run (3 `skipping` rows rendered). Failure-path test (`test_cli_check_writes_fix_prompt_on_failure`, line 399) uses `bucket="fail"` — confirms the renderer wires up correctly even though live PR has no failures. |
| 6b | `pytest tests/test_check_command.py` passes | venv pytest | PASS — `20 passed in 0.18s` |
| 6c | Full test suite passes | `pytest` | PASS — `420 passed in 4.38s` |

---

## 4. Substrate diff (step 7)

```
$ git diff 053daaf -- bugspec/subprocess_runner.py | wc -l
       0
```

Substrate is byte-frozen for the 5th consecutive release (also asserted in
`bugspec/__init__.py` v0.3.2 docstring). **PASS.**

---

## 5. Bucket-value mapping verification

Live `gh pr checks 3036 --repo google/gson --json bucket` returned 20 rows.
Counter: `{'pass': 17, 'skipping': 3}` (total 20). Matches build agent's report.

Code-vs-reality mapping table:

| Bucket value emitted by `gh` | Present in `TERMINAL_BUCKETS`? | Mapped to category | Used by failure detector? |
|------------------------------|-------------------------------|--------------------|---------------------------|
| `pass`                       | Yes                           | `success`          | No (not failure)          |
| `fail`                       | Yes                           | `failure`          | Yes (`fix_prompt.py:307`) |
| `cancel`                     | Yes                           | `cancelled`        | No                        |
| `skipping`                   | Yes                           | `skipped`          | No                        |
| `stale`                      | Yes                           | `stale`            | No                        |
| `pending` (non-terminal)     | No (correct — keeps polling)  | `pending`          | No                        |

All 5 documented terminal bucket strings (`pass`, `fail`, `cancel`, `skipping`,
`stale`) are present in `TERMINAL_BUCKETS`. The 2 bucket values actually emitted
by PR #3036 (`pass`, `skipping`) are both correctly recognized and rendered
("success", "skipped"). The non-terminal `pending` bucket is correctly excluded
from `TERMINAL_BUCKETS` (gates the watch loop). **PASS.**

---

## 6. Per-finding narrative

No CONCERN or FIX-REQUIRED items. All seven verification steps passed:

- Live `gh` accepts the new field list and rejects the old ones.
- `_GH_JSON_FIELDS` is byte-identical to the charter spec.
- `TERMINAL_BUCKETS` covers all 5 documented terminal values.
- Failure detection in both `ci_check.py` and `fix_prompt.py` keys off `bucket`,
  not `conclusion`.
- Live `bugspec check` (both non-watch and watch) renders correctly against
  PR #3036 with proper categorization (17 success / 3 skipped); exit code = 0.
- 20 check-command tests pass; full 420-test suite passes.
- Substrate diff is 0 bytes.
- No live-code references to the old field names remain (only changelog
  comments in `ci_check.py:38-46` and `__init__.py:6` — these document the
  migration and should stay).

---

## 7. Optional NITs

1. **Helper name mismatch in charter vs reality.** The charter (step 6) refers
   to `tests/test_check_command.py:_make_check_row`. The actual helper is
   `_gh_check_row` (line 78). Cosmetic; behavior matches charter intent.
2. **Test coverage for `cancel` / `stale` buckets.** Unit tests exercise
   `pass`, `fail`, `pending`. `skipping` is covered by the live PR. `cancel`
   and `stale` are wired in `TERMINAL_BUCKETS` and `_BUCKET_TO_CATEGORY` but
   have no dedicated unit test asserting their categorization. Low-risk because
   the dispatch is uniform (dict lookup), but a future test with
   `bucket="cancel"` and `bucket="stale"` would close the loop. Not a blocker.
3. **Watch loop on already-terminal PR.** The watch path renders one Live
   frame and exits cleanly without sleeping the full `interval_seconds`,
   because `all_terminal` is checked immediately after the first poll. This is
   the intended behavior per build agent's note, but operators running watch
   on a "done" PR will see the table flash briefly. Cosmetic.

---

## 8. Final verdict

```
VERDICT: SHIP
```
