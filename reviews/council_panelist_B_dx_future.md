# Council Panelist B — Developer Experience + Future-Proofing

**Charter:** DX + future-proofing for the Upstream PR Tool design
**Document reviewed:** `~/Documents/AI-Driven Development/Upstream PR Tool/design/Upstream_PR_Tool_Design.md`
**Date:** 2026-06-04

---

## Summary verdict

**Overall: FIX-REQUIRED.**

The design is well thought through for the v1 happy path — the spec format is expressive enough for the gson case, the step sequence is mechanically correct, the evidence display has the right intent. But there are real DX gaps in three areas that will bite within the first ten PRs:

1. **Footguns the design doesn't refuse.** `--skip-tests --skip-approval --continue-on-failure` together means "fire 10 PRs at google/gson with no verification and no human in the loop." The design should refuse that combination, not just document it as "DANGEROUS."
2. **Batch mode is too rigid.** Alphabetical-order, all-or-nothing, no spec selection. The "retry just the failed ones" workflow is critical (because patch apply will fail on stale SHAs all the time) and the design doesn't support it.
3. **Evidence display is missing the diff.** 80 lines of writeup + 30 lines of test output is not enough for a maintainer-quality approval decision. The actual fix — the green commit's diff — isn't shown.

The future-proofing concerns are softer (most of the out-of-scope items genuinely are out of scope for v1) but the `gh` coupling and the spec format's lack of provenance metadata for QPB v1.6.x are worth fixing before shipping rather than after.

---

## 1. CLI surface ergonomics

### Verbs

**Verdict: SHIP.**

`process`, `process-dir`, `validate`, `show` are intuitive. `process` is the right verb (not `run`, not `submit`, not `file`). `validate` and `show` as no-side-effect inspection commands match the convention for tools where the main command is destructive. `process-dir` is slightly awkward as a name — `batch` would be shorter — but `process-dir` makes the relationship to `process` explicit, which is the right tradeoff.

Minor: consider also adding `status <spec.yaml>` that reads the `<spec>.outcome.yaml` and reports "PR open at <url>, last sanity test green" without re-running anything. The design captures outcome state but provides no way to query it after the fact.

### Flag completeness

**Verdict: FIX-REQUIRED.**

Missing flags for realistic operator workflows:

- **`--only <bug_id>[,<bug_id>...]`** — in batch mode, process only these specs. Without it, you cannot retry just BUG-003 after BUG-001 and BUG-002 already shipped. The workaround (move files out of the directory, run, move them back) is exactly the kind of thing the tool exists to prevent.
- **`--skip <bug_id>[,<bug_id>...]`** — the inverse. In batch mode, skip these specs. Useful when one spec is known-broken and the operator wants to ship the rest.
- **`--resume-from <bug_id>`** — in batch mode, start at this spec and continue alphabetically. Useful after a recovery / restart.
- **`--evidence-lines N`** — the design mentions this in passing in the evidence display section but doesn't list it under "Global options." Make it a first-class flag.
- **`--branch-prefix STRING`** — optional override to prepend to all branch names in batch mode. Some maintainers want `qpb/` branches; some want unprefixed; some want `bugfix/`. Today the branch is per-spec, which is fine, but a batch-level override saves editing every spec.
- **`--evidence-format {compact,full,diff-only}`** — controls what the approval gate shows. See section 2 below; today the design only has one shape.
- **`--reuse-existing-branch`** — if the branch already exists locally (because the operator started, hit a problem, fixed it manually, wants to push), allow the tool to push without re-running the whole apply-patches sequence. Today's "Branch already exists" prompt offers (s)kip / (r)ecreate / (a)bort but no "reuse what's there."

### Unsafe flag combinations

**Verdict: FIX-REQUIRED.**

The design names three flags that are individually risky and labels `--skip-approval` as "DANGEROUS." But it does not refuse the combinations that turn risky-individually into catastrophic-together.

The specific combinations that should be hard-refused (exit before any work begins):

- **`--skip-approval` + `--skip-tests`** — open PRs without running tests and without human review. This is "I want to upload garbage to upstream maintainers as fast as possible." There is no legitimate workflow that wants this; even bulk re-runs want at least one of those gates intact.
- **`--skip-approval` + `--continue-on-failure`** in `process-dir` — if a patch apply fails on spec 3, the operator never sees it but the tool continues and could ship a malformed PR for spec 4. At minimum require `--skip-approval` to be incompatible with `--continue-on-failure` unless a third explicit flag like `--yes-really-batch-fire-without-review` is set.
- **`--skip-tests` alone in batch mode** — should require explicit confirmation. Acceptable for a single re-run of a spec the operator just verified manually; dangerous as a batch default.

Recommendation: reframe `--skip-approval` as `--auto-approve` and require it to be paired with either a single `<spec.yaml>` argument OR a `--limit N` (where N is the explicit count of PRs the operator authorizes). That makes the operator say "I am auto-approving exactly 4 PRs" rather than "I am auto-approving whatever happens to be in the directory."

Also: **the design should prompt before push, not just before PR open.** Currently step 14 is the gate, step 15 is push, step 16 is PR open. Both 15 and 16 are externally visible side effects (the push creates a branch on the operator's fork that maintainers can see; if it's wrong, deleting it leaves a refs/heads trace in the GitHub UI). The gate should be before step 15.

---

## 2. Evidence display + approval gate

**Verdict: FIX-REQUIRED.** This is the load-bearing UX moment and the design under-invests in it.

### Shape of the prompt

`y/n/f` is the right minimal shape. Missing options:

- **`d`** — show the actual diff for the green commit. See below; this is the most important missing piece.
- **`s` (skip)** — in batch mode, skip this PR but keep going. Today `n` aborts the whole spec; there's no "this PR's evidence looks wrong, move on."
- **`e` (edit)** — open the PR body file in `$EDITOR` so the operator can fix a typo before pushing. Open question #5 mentions amending commits but the more common case is the PR description, not the commit message.
- **`r` (re-run sanity tests)** — useful when an operator sees a flaky sanity test result and wants confirmation before approving.

Recommendation: the prompt should be `(y/n/d/f/s/e/r/?)` with `?` printing a one-line key.

### The diff is missing

**This is the biggest gap.** The maintainer who receives the PR will see the green commit's diff. The operator approving the PR should see the same thing. Today the design shows:

- 30 lines tail of red test output
- 30 lines tail of green test output
- First 80 lines of writeup
- First 80 lines of PR body

That is everything *about* the fix but not the fix itself. A typo in the patch, an unintended file modification, a stray debug print — none of those surface in 30 lines of test tail or 80 lines of prose writeup.

The evidence display should include `git show --stat HEAD` (so the operator sees which files changed and how many lines each) and `git show HEAD` should be available behind `d` (full diff in `less`). For small green patches (most of them), inline the diff in the default display.

### 80 lines is not enough writeup

For someone who hasn't seen the bug, 80 lines is enough to know what the bug is *called* but probably not enough to know *whether the fix is correct*. The gson BUG-002 writeup, for example, has the symptom in the first 80 lines but the root-cause analysis lower down. Truncating cuts the part that matters for approval.

Two fixes:
- Default to "full writeup" rather than "first 80 lines." If the writeup is huge, page through `less`. Writeups are bounded in practice (a few hundred lines tops); the truncation isn't saving meaningful screen.
- OR: show first 30 lines + last 30 lines with `[... N lines omitted, press f for full ...]` between them. The conclusion of the writeup usually matters more than the middle.

### Reject → fix → re-run path

When a maintainer rejects, the operator wants to: revise the spec or patches, then re-run the tool against the same spec. The design doesn't explicitly support this:

- Step 4 syncs the fork's base branch with `upstream/<base>` and `git reset --hard`. Does this nuke the existing branch? If yes, the operator loses any local fixes they made. The design should specify that branch sync touches only `<base_branch>`, not the feature branch.
- "Branch already exists" prompt offers (s)kip / (r)ecreate / (a)bort. The DX-friendly default after a reject is "recreate" (clean re-run with revised patches). But this also force-pushes over the existing branch, which can confuse a maintainer who's already started reviewing. The prompt should clarify: "(r)ecreate will require `git push --force-with-lease` on a branch that may already be visible to upstream — proceed?"
- After re-running, the tool should detect "PR already open for this branch" and treat that as "update the existing PR (force-push the branch)" rather than "skip the open step." The current design just records the existing PR URL, which means the new commits never get pushed.

Recommendation: add an explicit `process --re-run` flag that means "I know there's a prior PR; force-push the updated branch and let the existing PR pick up the new commits."

---

## 3. Multi-spec batch mode

**Verdict: FIX-REQUIRED.**

### Sequential vs parallel

Sequential is the right default. The design correctly identifies the parallelism risk (`gh` rate limits, plus the cognitive load of approving 10 PRs concurrently). Parallel batch mode is correctly deferred.

### Spec selection

**This is missing and is critical.** The "operator wants to process specs 1, 3, 5 but skip 2 and 4" case is not hypothetical — it's the default state after the first batch run. Specs 2 and 4 had patch-apply failures because upstream moved; the operator fixed them and wants to retry just those two. The current design forces:

- Either move 2 and 4 to a different directory and run `process-dir` there (manual file shuffling defeats the purpose of batch mode)
- Or run `process` four times individually (also defeats the purpose)

Add `--only`, `--skip`, and `--resume-from` as described in section 1.

### `--continue-on-failure` default

**Verdict: SHIP for the design's current default (opt-in).**

Halt-on-failure is the right default for batch mode. The reasoning: if BUG-001's patch fails to apply, that's a real signal — upstream probably moved and BUG-002, BUG-003, BUG-004 likely have the same problem (their patches were generated against the same SHA). Continuing wastes the operator's approval attention on PRs that will likely also fail.

That said: the flag NAME could be better. `--continue-on-failure` reads as a general "don't be strict" knob; the more accurate name is `--continue-on-spec-failure` or `--continue-past-failed-specs`. Operators will reach for `--continue-on-failure` thinking "continue if a test flakes" and be surprised when it doesn't apply to in-spec failures.

### Outcome reporting

Batch mode writes `<dir>/batch_outcome.yaml`. Good. Missing: a human-readable summary at the end of the batch run. Something like:

```
================ Batch summary ================
Specs processed: 4
PRs opened: 3 (BUG-001, BUG-002, BUG-004)
Skipped (operator rejected): 1 (BUG-003)
Failed: 0
Total time: 12m 34s

Outcome file: <dir>/batch_outcome.yaml
================
```

Today the design has per-step logging but no batch-level "tell me what happened" view. Operators running `process-dir` overnight need this.

---

## 4. Future-proofing

### Windows support

**Verdict: CONCERN-WORTH-DISCUSSING.**

QPB's current floor is Python 3.10 and QPB does aspire to Windows support eventually (the cross-repo benchmark work was Mac/Linux but QPB the skill itself runs anywhere `gh` and `git` run). If QPB v1.6.x writes specs and Windows operators want to consume them, this tool needs Windows compat.

The Mac/Linux assumptions baked in to the current design:
- `subprocess` with shell-quoted strings (path separators, quoting differ)
- Default log directory `<spec-dir>/logs/` — works on Windows but the path display will be mixed
- `less` for `f` in the approval gate — not available on Windows by default; `more` is the equivalent but the design assumes `less`
- Patch application via `git apply` — same on Windows, no concern there

Recommendation: don't add Windows support to v1 scope, but DO design the subprocess and pager abstractions to be replaceable. A `evidence.py` that hard-codes `less` is harder to retrofit than one that uses `os.environ.get("PAGER", "less")`.

### Multi-commit fixes

**Verdict: FIX-REQUIRED.**

Open question #6 says "Defer — single-fix is the common case." The gson BUG-002 work explicitly considered a refactor-then-fix two-commit shape (per the design doc's own intro mentioning gson BUG-002 in the originating workflow). If the answer is "actually BUG-002 fits in 1 green commit," document that — but if it actually wanted 2 commits and was forced into 1 for the tool, the tool is shaping the work rather than serving it.

More importantly: the v1.6.x story has QPB writing specs from harness runs. Some real fixes will genuinely need 2+ commits (a fix + a docstring update; a refactor + the fix; a fix + a deprecation warning). Forcing those into 1 commit creates a class of bug where QPB has the fix but can't express it in the spec format and resorts to manual workarounds.

The schema extension is small: `green_commits` (plural) with a list of `{message, files}` entries. Single-commit case becomes a 1-element list, no migration needed. Either keep `green_commit` (singular) for backward compat OR rename now while there are zero existing specs.

Recommendation: change `green_commit` to `green_commits: [...]` (list) in the v1 schema. The migration cost is zero (no specs exist yet) and the future-proofing cost is high (every existing spec needs revision once multi-commit lands later).

### GitLab/Bitbucket

**Verdict: CONCERN-WORTH-DISCUSSING.**

The design says `gh` is hard-coded and acknowledges multi-platform is future work. The architectural question is whether the *layering* makes this easy to add later.

Looking at the layout: `gh_ops.py` is a thin wrapper over `gh` subprocess. That's the right shape — when GitLab support comes, you add `glab_ops.py` and a `host_ops.py` selector. The risk is whether `workflow.py` calls into `gh_ops` directly (hard to replace) or through a shared interface (easy to replace).

The design isn't explicit about this. Recommendation: add one line to the layout note saying "`workflow.py` calls into a `host_ops` abstraction; `gh_ops.py` is the GitHub implementation. Adding GitLab means writing `glab_ops.py` and registering it under the same interface." Even if the interface isn't built out, naming the boundary is half the work.

### PR templating

**Verdict: CONCERN-WORTH-DISCUSSING, leaning SHIP.**

The design says no Jinja/Mustache. I agree for v1 — operators write PR bodies as markdown. But there's a small concession worth considering:

Operators DO want to vary PR descriptions per repo. A line like "Discovered by Andrew Stellman running QPB v1.5.8 against google/gson" is boilerplate that:
- Is the same shape every time
- Varies only in the repo name and the QPB version
- Is awkward to copy-paste correctly across 4 PR descriptions

Option 1: Keep markdown, no templating. Operators copy-paste. Acceptable but slightly tedious.

Option 2: Allow `{provenance.discovered_by}` and `{upstream.owner}/{upstream.repo}` substitution in the PR body — limited to fields already in the spec. This is *interpolation*, not templating; no Jinja, no logic. Substitution at the field-name level only.

Option 3: Full Jinja. Overkill.

I lean Option 2 IF v1.6.x QPB integration is in the picture — QPB will want to write provenance into a structured field and have the PR body pick it up. Without Option 2, QPB has to render the PR body server-side. With Option 2, QPB writes the spec and the rendering is one place (this tool).

Recommendation: defer Option 2 to v1.1 but call out in the design that the substitution boundary is per-field-name only and is the planned extension shape.

---

## 5. The QPB connection

**Verdict: CONCERN-WORTH-DISCUSSING.**

### Relationship cleanliness

The "standalone-tool-first, QPB-integration-second" framing is exactly right. The tool depends on no QPB internals; QPB v1.6.x adds a `Phase 7` step that writes specs to a directory the tool consumes. Clean separation.

The risk: spec format changes between v1 of this tool and v1.6.x QPB. If the tool ships with `green_commit` (singular) and v1.6.x QPB needs `green_commits` (plural), every spec QPB writes needs translation. See section 4 — fix this now.

### Provenance metadata

The schema has `provenance.discovered_by`, `provenance.run_directory`, `provenance.related_prs`. Good start but probably not enough for QPB to fill it in faithfully:

Missing fields that QPB would want to write:
- **`provenance.bug_class`** — the categorization the bug fell into (`MISSING-FEATURE`, `WRONG-BEHAVIOR`, `CRASH`, etc.). QPB classifies bugs; the PR description sometimes wants to reference this.
- **`provenance.confidence`** — QPB outputs a confidence score per bug; the operator may want to thread this through to the PR ("high-confidence bug; regression test included").
- **`provenance.test_runs`** — how many times the red test ran and how many times it failed (statistical-significance signal). Defer if too granular.
- **`provenance.discovered_at`** — ISO timestamp. Trivial to add now, awkward to backfill.
- **`provenance.qpb_commit_sha`** — exact QPB SHA that produced the bug report. Useful when QPB itself is being refined.

Recommendation: keep `provenance` as the bag-of-strings shape but document a `provenance.qpb` subkey reserved for QPB-specific structured data, so QPB can write `provenance.qpb.bug_class`, `provenance.qpb.confidence`, etc. without polluting the top-level namespace and without requiring schema migration when QPB adds fields.

### Spec format future-resilience

Beyond provenance, the spec format has these risks for future evolution:

- **`expected_exit: nonzero | zero | <int>`** — fine for tests that exit on assertion failure. Doesn't handle the "exit code is meaningless, parse stdout instead" case cleanly (covered by `expected_stdout_match` but that's a regex). For QPB-generated specs, having a `expected_exit: any` option (don't check exit code; rely entirely on `expected_stdout_match`) would help. Today the design doesn't permit "ignore exit code."
- **`artifacts.pr_body` as a file reference, not inline** — correct decision. QPB will write the file; the spec points at it.
- **`sanity_tests` is a list** — good, extensible.
- **`pr.labels` is a list of strings** — works for v1, but real maintainers want labels-with-fallback ("apply 'bug' if it exists; else 'enhancement'; else nothing"). Defer but worth flagging.

---

## Item-by-item verdicts

| Area | Verdict |
| --- | --- |
| CLI verbs (`process`, `process-dir`, `validate`, `show`) | SHIP |
| Flag completeness | FIX-REQUIRED (missing `--only`, `--skip`, `--resume-from`, `--evidence-format`, `--branch-prefix`, `--reuse-existing-branch`, plus elevate `--evidence-lines` to global) |
| Unsafe flag combinations | FIX-REQUIRED (refuse `--skip-approval` + `--skip-tests`; reframe `--skip-approval` as `--auto-approve` with explicit `--limit N`) |
| Evidence display shape | FIX-REQUIRED (add `d`/`s`/`e`/`r` options) |
| Evidence display content | FIX-REQUIRED (include `git show --stat`; full diff behind `d`; longer writeup default) |
| Reject → fix → re-run path | FIX-REQUIRED (explicit `--re-run` flag; clarify force-push UX; PR-already-open behavior) |
| Batch mode sequential default | SHIP |
| Batch mode spec selection | FIX-REQUIRED (`--only`, `--skip`, `--resume-from`) |
| `--continue-on-failure` default | SHIP (rename to `--continue-on-spec-failure`) |
| Batch outcome summary | CONCERN-WORTH-DISCUSSING (add human-readable end-of-run summary) |
| Windows support | CONCERN-WORTH-DISCUSSING (out of v1 scope but design replaceable subprocess/pager abstractions) |
| Multi-commit fixes | FIX-REQUIRED (rename `green_commit` to `green_commits` as a list NOW while no specs exist) |
| GitLab/Bitbucket extensibility | CONCERN-WORTH-DISCUSSING (name the `host_ops` boundary explicitly in the layout) |
| PR templating | CONCERN-WORTH-DISCUSSING (defer full templating; flag per-field interpolation as v1.1 extension shape) |
| QPB relationship cleanliness | SHIP |
| Provenance metadata | FIX-REQUIRED (add `provenance.qpb.*` reserved subkey; add `discovered_at`, `qpb_commit_sha`, `bug_class`, `confidence`) |
| Spec format future-resilience | CONCERN-WORTH-DISCUSSING (add `expected_exit: any` option) |

---

## Overall verdict

**FIX-REQUIRED.**

Three of the FIX-REQUIRED items are pre-ship blockers because they bake decisions into the spec format that are costly to change later:

1. **`green_commit` → `green_commits` (list).** Schema change; zero migration cost now, painful later.
2. **`provenance.qpb.*` reserved subkey.** Namespace decision; lets QPB add fields without breaking the spec format.
3. **Unsafe flag combination refusal.** Code-level guard; can't be added later without breaking workflows that depend on the lax behavior.

The rest of the FIX-REQUIREDs are DX improvements that could land in a v1.1 if the design author wants to ship v1 as-spec'd. But they're real gaps and the earlier they land the better — operators running 4 PRs will hit `--only` / re-run / diff-display friction on the second batch.

The CONCERN-WORTH-DISCUSSING items are mostly fine to defer. Windows and GitLab are correctly out of v1 scope; the design just needs to name the abstraction boundaries so adding them doesn't require a rewrite.

The design has the right *shape*. The fix list is mostly about making the spec format future-resilient and making the approval gate carry its weight.

---

*Panelist B — DX + Future-Proofing*
