# Synthesis — 198 Worker self-Council (3-panelist)

**SHIP recommendation: YES**, after applying Panelist B's Option A regex tightening + Panelist C's NIT-1 (AGENTS.md `process-dir`). All applied in same build pass via amend before push.

## Panel summary

| Panelist | Charter | Initial verdict | After fixes |
|----------|---------|-----------------|-------------|
| A | Profile schema + backwards compat | **SHIP** | **SHIP** |
| B | Regex correctness + substrate | **CONCERN** (4 non-discriminating regex pairs) | **SHIP** |
| C | Docs + UX polish | **SHIP** (3 NITs) | **SHIP** (NIT-1 addressed) |

## Panelist B's CONCERN — 4 non-discriminating regex pairs (fixed)

B independently cross-matched all 10 profiles' red/green regex pairs against their fixtures. Found 4 profiles where regexes failed to discriminate:

- **maven**: identical red/green regexes `Tests run: [1-9]` — matched both red and green fixtures
- **pytest**: green `[1-9][0-9]* passed` matched red footer `1 failed, 2 passed`
- **jest**: green `Tests:.*\d+ passed` matched red `Tests: 1 failed, 3 passed`
- **go-test**: green `^(?:--- PASS|PASS\b|ok\s)` matched red's per-test `--- PASS` rows

Verdicts were still correct (exit code discriminated), but the regex was supposed to provide the second guard and didn't. B explicitly recommended **Option A** (tighten regexes + add real cross-rejection tests).

### Fix applied — Option A tightenings

| Profile | New red regex | New green regex |
|---------|---------------|-----------------|
| maven | `Tests run: [1-9]\d*,.*(?:Failures\|Errors): [1-9]` | `Tests run: [1-9]\d*, Failures: 0, Errors: 0` |
| pytest | `[1-9]\d* failed` | `=+ \d+ passed(?:, \d+ skipped)? in ` |
| jest | `Tests:.*\d+ failed` | `Tests:(?!.*\d+ failed).*\d+ passed` |
| go-test green | (red unchanged) | `^(?:ok\s\|PASS$)` |

Cross-rejection tests added for all 10 profiles (previously absent on maven/pytest/dotnet-nunit; surrogate-only on jest/go-test). Carve-out `(when distinct)` removed from `tests/profiles/conftest.py` — assertions now unconditional.

**Chain-reaction catch**: BUG-002/003/004 explicit-field specs still hardcoded the old non-discriminating `"Tests run: [1-9]"` regex. Updated those to the new discriminating form in the same commit + refreshed comments.

### Post-fix verification

```
$ python3 << 'EOF'
import re, yaml
from pathlib import Path
for name in ('maven', 'pytest', 'jest', 'go-test'):
    prof = yaml.safe_load(Path(f'bugspec/profiles/{name}.yaml').read_text())
    red_re = prof['defaults']['red_test']['expected_stdout_match_regex']
    green_re = prof['defaults']['green_test']['expected_stdout_match_regex']
    red_fx = Path(f'tests/fixtures/profiles/{name}_red.txt').read_text()
    green_fx = Path(f'tests/fixtures/profiles/{name}_green.txt').read_text()
    # All 4 must be: red→red=True, red→green=False, green→green=True, green→red=False
    assert re.search(red_re, red_fx, re.M) and not re.search(red_re, green_fx, re.M)
    assert re.search(green_re, green_fx, re.M) and not re.search(green_re, red_fx, re.M)
print("All 4 profiles discriminating.")
EOF
All 4 profiles discriminating.
```

## Panelist A verdict — Profile system clean

- All 10 profile YAMLs load + conform to schema
- Resolution algorithm verified across 4 cases (explicit > local vars > top-level vars > profile default)
- Missing required var fails at load time with clear error; unknown vars warn
- v0.2.0 spec without `profile` field still loads + validates + dry-runs
- Migrated BUG-001 spec produces resolved configuration byte-equivalent to fixed v0.2.0 spec (with the previously-missing red regex now correctly supplied from profile default — exactly the gap that motivated 198)
- BugSpec model has `profile: str | None = None` and `vars: dict | None = None` — backwards compatible

## Panelist C verdict — Docs + UX polish clean

- **AGENTS.md** — repo layout / standing conventions / read order all accurate (after NIT-1 fix added `process-dir` to cli.py verb list)
- **ai_context/DEVELOPMENT_CONTEXT.md** — version history matches git log; active decisions correctly attributed
- **ai_context/TOOLKIT.md** — test command works; coverage floors match instruction; add-a-profile instructions coherent
- **Empty stderr renders `(empty)`** — verified via smoke
- **No-regex warning** fires in tree + verdict banner when both `expected_stdout_match_regex` AND `expected_stdout_match` absent from resolved config
- **Migrated BUG-001 dry-run** equivalent to v0.2.0 explicit-field version
- **`bugspec show`** prints resolved spec with `← from profile template` / `← profile default` provenance annotations
- **README** has new "Profiles" section after "Language coverage" with motivating problem + BEFORE/AFTER + 10-profile table + resolution semantics

### Panelist C deferred NITs (v0.3.1 backlog)

- NIT-2: `pyproject.toml` license still says MIT while LICENSE + README + AGENTS.md call it Apache 2.0. Pre-existing v0.2.0 bug (commit `4b1d18f` updated LICENSE but not pyproject). One-line fix in follow-up.
- NIT-3: provenance annotation alignment uneven across rows. Cosmetic.

## Substrate preservation

Panelist B confirmed: `git diff 053daaf -- bugspec/subprocess_runner.py | wc -l` returns **0**. `subprocess_runner.py` byte-unchanged from v0.1.0 (commit `053daaf`).

## Test results post-fix

| Metric | Value |
|--------|-------|
| Tests passing | **284** (was 277 before B fixes; +7 new cross-rejection tests) |
| Failures | 0 |
| Total coverage | **88%** (held; floor ≥85%) |
| spec.py | 100% (≥90) |
| subprocess_runner.py | 94% (≥80) |
| evidence.py | 91% (≥75) |
| workflow.py | 89% (≥65) |
| outcome.py | 93% (≥85) |
| progress.py | 83% (≥80) |
| cli.py | 72% (≥60) |
| profiles/__init__.py | 99% (≥85) |

## Charter coverage

| Concern | Status |
|---------|--------|
| 10 profile YAMLs load + schema correct | ✓ |
| Resolution algorithm (4 cases) | ✓ |
| BugSpec backwards-compat (no profile field still works) | ✓ |
| BUG-001 migrated; produces equivalent resolved config | ✓ |
| All 10 red/green regex pairs DISCRIMINATING (post-fix) | ✓ |
| Cross-rejection tests for all 10 profiles | ✓ |
| Fixtures authentic (per B's review of canonical runner output) | ✓ |
| subprocess_runner.py byte-unchanged from v0.1.0 | ✓ |
| Empty stderr renders `(empty)` | ✓ |
| No-regex warning in tree + verdict banner | ✓ |
| `bugspec show` with provenance annotations | ✓ |
| AGENTS.md + ai_context/DEVELOPMENT_CONTEXT.md + ai_context/TOOLKIT.md present + accurate | ✓ |
| README Profiles section | ✓ |
| pyproject.toml version 0.3.0 | ✓ |
| 284 tests pass / 0 failures | ✓ |
| All per-module coverage floors hold | ✓ |
| Total coverage ≥85% (achieved 88%) | ✓ |
| Single squashed commit on main | ✓ (`6aacf8e`) |
| Pushed to origin/main | ✓ |

## v0.3.1 polish backlog

Three deferred NITs from this Council pass:

1. **Panelist C NIT-2**: `pyproject.toml` license field still says MIT (LICENSE + README + AGENTS.md correctly say Apache 2.0). One-line fix.
2. **Panelist C NIT-3**: provenance annotation alignment cosmetic.
3. **From v0.2.1 backlog (carried forward)**: `_force_reset` error logging + colocation comment + soft "used exit code only" verdict label.

## Recommendation

**SHIP.** All three panelists converge after Option A regex tightening + NIT-1 fix amended in. Substrate preserved (byte-equal `subprocess_runner.py`). 4 previously non-discriminating regex pairs now correctly distinguish red from green fixtures, with real cross-rejection tests covering all 10 profiles. BUG-001 migrated cleanly + the explicit-field BUG-002/003/004 specs updated to discriminating regexes as a chain-reaction catch.

The v0.3.0 redesign delivers convention-over-configuration: operator declares `profile: maven` + `vars` and the boilerplate drops away. The "missing red regex" gap that BUG-001's live run exposed is now structurally impossible — the profile supplies it by default.

284 tests / 0 failures / 88% coverage / pushed to `origin/main` at `6aacf8e`.
