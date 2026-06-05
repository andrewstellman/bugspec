# Council Panelist A — YAML spec format correctness + workflow safety

**Charter:** spec format completeness, per-step workflow safety, test verification semantics, HEAD-SHA mismatch handling, patch application reality.

**Document under review:** `~/Documents/AI-Driven Development/Upstream PR Tool/design/Upstream_PR_Tool_Design.md` (391 lines, dated 2026-06-05).

**Grounding sources consulted:**

- The existing `gson_prs/WORKFLOW.md` (the prose recipe the design generalizes).
- `gson_prs/create_gson_prs.sh` (the working bash prototype this tool effectively re-implements in Python with a YAML driver).
- Sample patch files (`BUG-002-fix.patch`, `BUG-002-regression-test.patch`) to verify the schema's file-list field maps to real patch shapes.

I treat the bash prototype as the ground truth for "what the workflow actually does on a real bug" — any place the YAML/Python design diverges is either an intentional improvement or a regression to flag.

---

## 1. Spec format completeness

### 1a. Can a real bug spec be expressed entirely in this schema?

Yes for the four gson bugs — I walked the schema against `WORKFLOW.md` BUG-001..004 and `create_gson_prs.sh` lines 38–161 (parallel-array bug metadata) and confirmed every field used by the prototype has a YAML home:

| Prototype concept | Schema home | Status |
|---|---|---|
| `SLUG` | `branch` (design line 66) | OK |
| `TEST` class name | implicit via `red_test.command` (line 89) | OK — test class is just an embedded `-Dtest=` arg |
| `ADJACENT_TESTS` | `sanity_tests[].command` (line 100) | OK |
| `FIX_FILE` | `green_commit.files[]` (line 84–85) | OK |
| `RED_MSG`, `GREEN_MSG` | `red_commit.message`, `green_commit.message` (lines 69, 82) | OK |
| `PR_TITLE` | `pr.title` (line 106) | OK |
| `RED_PATCH`, `GREEN_PATCH` | `artifacts.red_patch`, `artifacts.green_patch` (line 60–61) | OK |
| `PR_BODY` | `artifacts.pr_body` (line 62) | OK |
| `TEST_FILE` (red file path) | `red_commit.files[]` (line 77–78) | OK |
| `EXPECTED_HEAD` | `upstream.expected_head_sha` (line 56) | OK |
| `FORK_OWNER` env | implicit via `gh` auth identity | OK but worth a CONCERN, see below |

So the schema clears the bar of "expressible." But there are five concrete gaps where the operator (or QPB) would have to hand-edit something the tool should have generated.

### 1b. Gaps and edge cases

**Gap 1 — Fork owner is invisible.** `create_gson_prs.sh` line 32 sets `FORK_OWNER` from env; the design's process-step 16 (line 165) constructs `--head <fork_owner>:<branch>` with `fork_owner` materialized from somewhere unstated. The schema has no `fork_owner` field. Two readings:

- The implementer reads it from `gh api user` (the authenticated viewer's login) at runtime. Cleanest, but fails if the operator authenticates as one user and pushes to a fork owned by an org/another account.
- The implementer parses it out of the existing fork's `origin` remote. Also workable but only post-step-3.

Either way, the design doesn't say which, and the schema doesn't let the operator override. Flag as **FIX-REQUIRED** for the schema: add an optional `upstream.fork_owner` (default: auto-detect from `gh auth status` viewer; explicit override wins). Without it, the design is ambiguous about which arm of step 16 produces the head reference, and any operator with multiple GitHub identities (org fork vs personal) gets a wrong `--head`.

**Gap 2 — Fork repo name can differ.** `gh repo fork google/gson` produces `<viewer>/gson`. But operators sometimes rename forks (e.g., `gson-andrew`) or fork into an org with a renamed mirror. Step 3 (design line 152) assumes the fork is at `repos/<viewer>/<repo>`. There's no schema field to override the fork's repo name. Combined with Gap 1: the `--head <fork_owner>:<branch>` in step 16 has two free variables and the schema lets you set zero of them. Roll into Gap 1's fix — add `upstream.fork_owner` AND `upstream.fork_repo` (default: same as `upstream.repo`).

**Gap 3 — Multi-file patches and the `files:` list ambiguity.** Lines 75–78 say:

> The files the patch creates/modifies — used by `git add`
> If the patch only creates new files, this can be omitted (use `git add -A`
> restricted to patch-touched files via `git apply --stat`)

This is ambiguous and partly wrong. Real reasoning:

- `git apply` writes changes to the working tree but does NOT stage them. You must then `git add` what was applied.
- If `files:` is omitted, the design says "use `git add -A` restricted to patch-touched files via `git apply --stat`." But `git apply --stat` prints a diffstat to stdout — it does not stage anything; you'd have to parse the output, then `git add` each line, which is brittle (filenames with spaces, renames in unified diff format, mode-change-only entries).

The cleaner pattern, which the design should commit to: **always run `git apply --cached <patch>`** (or equivalently `git apply` then `git add` the files listed in the patch's `diff --git a/X b/X` headers, which the tool already has to parse for the log anyway). `git apply --cached` stages without touching the working tree; combined with a `git checkout-index -a -f` pre-step it would even be reproducible. Or simpler still: use `git am <patch>` if the patches were generated with `git format-patch`. The BUG-002 patches I read are raw `git diff` output (line 1: `diff --git a/...`), so `git am` won't work — but `git apply --cached` will, and removes the need for the `files:` field entirely.

Verdict on the `files:` field: as designed, it's **either redundant or a source of operator mistakes**. If the implementer goes with `git apply --cached`, drop `files:` from the schema. If the implementer goes with `git apply` + `git add`, then `files:` should be REQUIRED, not optional with a fragile fallback. The current "optional, with `git apply --stat` fallback" is the worst of both — **FIX-REQUIRED**.

**Gap 4 — `expected_stdout_match` is mentioned but not specified.** Line 92 shows it commented-out as a fallback, line 121 promises it as a "fallback for cases where exit codes are ambiguous," line 209 says it AND the exit-code condition are required when set, and Open Question #3 (line 359) says regex-vs-literal is undecided. The schema doc on line 121 is **inconsistent with line 209**: line 121 says it's a fallback (use one OR the other when exit codes are ambiguous); line 209 says BOTH conditions must hold. Pick one. Implementer will pick wrong half the time.

Also missing from the schema entirely:
- Is the regex matched against stdout, stderr, or combined?
- Multiline? `re.MULTILINE`? `re.DOTALL`?
- Anchored or `re.search`?
- A "must NOT contain" inverse form is mentioned in line 209 ("or non-match for 'must NOT contain'") but has no field. There needs to be `expected_stdout_no_match` or a `negate: true` flag.

Flag **FIX-REQUIRED**: tighten line 121 ↔ 209 contradiction, specify what the regex runs against, add the negation form, and pick regex-or-literal (don't ship undecided).

**Gap 5 — `sanity_tests[].name` is optional in the example (line 102) but the schema notes don't say what happens when it's omitted.** Cosmetic, but the evidence display (line 184–185) prints `- <name>: PASSED`. If `name` is missing, what does the display fall back to? The `command` string truncated? An auto-generated index like `sanity_test_1`? Specify it. **CONCERN-WORTH-DISCUSSING**.

### 1c. Required vs optional partitioning

`expected_head_sha` is documented as required (line 56) and used at step 5 (line 154). I think this is **wrong as a default**:

- For QPB-generated specs (the canonical case), the spec is written milliseconds after the patches against a known SHA — required makes sense.
- For human-authored specs against a moving target ("file a PR against the current main, my patches are fresh"), requiring the operator to fill in a SHA they don't care about is friction. The natural answer is "skip the check."

Either make it **optional** with `null`/missing meaning "skip the verification," OR keep it required but add an `expected_head_sha: any` sentinel. The current "required" forces the operator to either look up the SHA they don't care about or fake it, and either choice degrades the audit trail. **FIX-REQUIRED.**

Other partitioning notes:

- `red_commit.files` and `green_commit.files`: see Gap 3. Probably should be required-or-removed, not optional-with-fallback.
- `pr.draft`: defaults to false (line 108). Fine for a brand-new tool, but for a tool that's meant to drive batches of 18+ PRs into upstream repos, a `--draft-by-default` global flag would let an operator stage everything for self-review before un-drafting in the web UI. CONCERN only — not a schema issue, more a CLI ergonomics observation.
- `pr.labels` defaults to empty list (line 109). The Notes section (line 109 comment) says "must exist in upstream repo" — but what does the tool do if a label doesn't exist? Halt? Drop it with a warning? The error-handling section (lines 232–241) is silent on this. **CONCERN-WORTH-DISCUSSING** — the design should specify the behavior, or the implementer will pick one.

### 1d. Ambiguous field names

A few that an implementer could misinterpret:

- `branch` (line 66) — head branch on the fork, NOT the base branch of the PR (which is `upstream.base_branch`). The naming-pair invites confusion. Consider `head_branch` to mirror `base_branch`. **CONCERN.**
- `red_commit.files` / `green_commit.files` — see Gap 3. An implementer could reasonably read this as "files included in the diff" (informational) rather than "files to stage" (load-bearing). At minimum, comment in the schema example should say `# files to stage with git add after patch apply`. **CONCERN.**
- `sanity_tests[].name` vs `pr.title` — both are display strings, but the convention for what goes in `name` (test suite description vs. test class names) is unclear. Pick one and document.

### 1 — Sub-verdict

**FIX-REQUIRED.** The four FIX-REQUIRED items (fork owner, files-list mechanism, expected_stdout_match contradiction + missing fields, expected_head_sha required-vs-optional) are all real and will bite during implementation or first use. None require a redesign; all are tightening passes on existing fields.

---

## 2. Per-step workflow safety (the 17-step sequence, lines 148–166)

I walked each step against `create_gson_prs.sh` and the gson workflow file.

**Step 1 — Validate spec.** Fine. Should also validate that referenced patch files exist (referenced as a separate sub-bullet: line 134 mentions `validate <spec.yaml>` does this; redundant but harmless to repeat in step 1).

**Step 2 — Auth check.** Fine. One nit: the design says `gh auth status reports authenticated; exit if not.` Good. But the auth check should ALSO verify the scopes (`repo`/`public_repo`/`workflow` per line 275). `gh auth status` shows scopes but doesn't fail on missing scopes — the tool needs to parse and verify. **CONCERN-WORTH-DISCUSSING** — implementer will reach for `gh auth status` and call it done; the design should say "parse scopes from `gh auth status` output and verify the required set."

**Step 3 — Fork or locate.** Two issues:

- **Race condition / pre-existing local clone.** If the operator has a local clone of their fork already, step 3's `gh repo fork --clone` will refuse (clone-target exists). The bash prototype assumes `GSON_DIR` exists and is the local clone (lines 31, 197); the design doesn't say how the tool decides between "we're inside a clone already" vs "we need to clone fresh" vs "the clone is somewhere else on disk." This is a meaningful divergence from the prototype's working model. **FIX-REQUIRED** — the design needs to specify either (a) the tool always operates in a tool-managed scratch dir (path TBD), (b) the spec declares a `local_clone_dir`, or (c) `--no-fork` implies "use cwd as the clone." Without one of these, step 3 collides with reality.
- **No fork = how do we know which fork to use?** Combined with Gap 1: if `--no-fork` is set, the tool assumes a fork exists at "expected location." Where? Whose? The schema needs `upstream.fork_owner` (see Gap 1). **FIX-REQUIRED**, same as above.

**Step 4 — Sync fork's base branch with upstream.** Three concerns:

- `git reset --hard upstream/<base>` followed by `git push origin <base>` is a **force-push of the fork's main branch**. If the operator has unrelated work on their fork's main (their own commits, local fixes, etc.), this destroys it without warning. The bash prototype does the same thing (line 215) but at least the operator who wrote it knew. A general-purpose tool needs to either (a) detect divergence and prompt, (b) refuse to force-push and tell the operator to sync manually, or (c) require an explicit `--allow-sync` flag. **FIX-REQUIRED** — silent force-push of the fork's main branch is a footgun.
- The fetch is `git fetch upstream <base>`. If the local clone has no `upstream` remote, this fails. Step 3 doesn't guarantee one was added — the bash prototype adds it conditionally at line 208–211. The design should make step 3 (or a new step 3a) explicitly add the `upstream` remote.
- `git push origin <base>` requires write access to the fork. That's nearly always fine but if it fails the error needs to be specific (not just "git push failed").

**Step 5 — Verify HEAD SHA.** See Section 4 below for the prompt-vs-fail-closed debate. The step itself is fine if the policy is right.

**Step 6 — Create branch.** `git checkout -b <branch> upstream/<base>`. Two safety issues:

- If the branch already exists locally, this fails. The error-handling section (line 236) says "Branch already exists: prompt (s)kip / (r)ecreate / (a)bort." Good. But the prompt happens during step 6 mid-step. Move the existence check to step 1 (validation), so the operator finds out before any patches start applying. **CONCERN-WORTH-DISCUSSING.**
- If the operator already pushed a branch with this name to origin but deleted it locally, `git checkout -b` succeeds locally but `git push -u origin <branch>` at step 15 will refuse fast-forward. Add a `git ls-remote origin <branch>` check at step 1 too, paired with the same prompt.

**Step 7 — Apply red patch.** `git apply --whitespace=nowarn`. See Section 5 below — `--3way` should be supported.

**Step 8 — Stage + commit (red).** See Gap 3 — `files` field ambiguity. Also: if the patch creates new files in directories that don't exist yet, `git apply` handles that fine, but if `files` is explicitly set and the implementer uses `git add <files>` literally, deleted-file patches break (you'd need `git add -A`, not `git add <path>` for a deletion). The design doesn't mention deletes. CONCERN.

**Step 9 — Run red test.** Fine in principle. The 30-line tail in the evidence display might miss the actual failure message — Maven failures sometimes print the assertion error pages before reaching the final "BUILD FAILURE" line. **CONCERN-WORTH-DISCUSSING** — make `--evidence-lines` per-test instead of global, or use a smarter tail (search backward for the failure marker).

**Step 10 — Apply green patch.** Same as step 7.

**Step 11 — Stage + commit (green).** Same as step 8.

**Step 12 — Run green test.** Note: same `red_test.command` and `green_test.command` in the example (lines 89, 95) — only the expected exit differs. This is correct and the design implicitly handles it, but the duplication in the spec is a minor smell. Implementer might be tempted to "DRY" it by merging the two — don't, because the per-step expected_exit needs to differ. CONCERN — explicit note in design saying "the two test commands MAY be identical and usually are; don't merge them" would prevent a future refactor.

**Step 13 — Run sanity tests.** Halt on first failure (line 162). Reasonable. But: if the green commit broke a sanity test, the operator now has a green-committed branch with a broken state. The tool should either (a) `git reset --hard` back to upstream/<base>, (b) leave the branch in place with a clear "your branch has a fix that broke X — investigate" message and a checkout instruction, or (c) prompt. **FIX-REQUIRED** — pick a recovery policy and document it. Without one, the operator is in a weird state and the next `process` of the same spec hits the "branch exists" prompt for the wrong reason.

**Step 14 — Evidence display + approval gate.** Good design. One missing case: what if the operator hits `n`? Line 197 says "branch stays local, no push" — but is the branch left checked out, or does the tool return the repo to main? Document. CONCERN. And: in batch mode (`process-dir`), does `n` halt the batch or skip to next? The error-handling section says per-spec failures continue if `--continue-on-failure` is set, but **operator-initiated `n`** isn't a failure — it's an explicit "not this one." Specify. **CONCERN-WORTH-DISCUSSING.**

**Step 15 — Push branch.** `git push -u origin <branch>`. What if the same branch was pushed before, the prior PR was closed/merged, and now we're re-running the spec? The push will refuse (non-fast-forward) or, if `--force` is added, would clobber. The error-handling section line 237 covers "PR already open for this branch" but not "branch on origin but no open PR." Add it. CONCERN.

**Step 16 — Open PR.** Looks fine. Note: `gh pr create` exits non-zero if a PR is already open for the head branch — that's the case line 237 handles. Good. But `gh pr create --label <name>` fails the entire PR creation if the label doesn't exist (gh CLI bug-or-feature). Decide whether `pr.labels` is best-effort (drop missing labels with a warning) or strict (halt). Per Gap 5 above.

**Step 17 — Record outcome.** Good. One omission: the outcome file should include the **SHA of the last commit on the pushed branch** so the operator can verify, weeks later, that the PR reflects exactly what was reviewed. The "Per-bug log file" section (line 222–224) mentions "HEAD SHA before/after each commit" in the log; mirror that in the outcome.yaml. CONCERN.

**Ordering hazards not surfaced by the design:**

- Step 4 (force-sync main) executes BEFORE step 5 (SHA verify). If the operator's local main was already at a different SHA, step 4 force-resets it BEFORE we get to ask "wait, the SHA doesn't match." The SHA check should happen AGAINST `upstream/<base>` after fetch, BEFORE we touch the local main branch. Reorder: 3 → 4a (fetch upstream/<base> only) → 5 (SHA check) → 4b (reset + push to origin). Currently the design destroys local state before the SHA check. **FIX-REQUIRED.**

- Steps 4 and 6 both branch off `upstream/<base>`. If step 6 runs without step 4 having succeeded (the implementer might gate step 4 behind a flag), step 6 could branch off a stale fetch. Step 6 should re-fetch or explicitly depend on step 4 having completed.

### 2 — Sub-verdict

**FIX-REQUIRED.** Multiple real workflow hazards: silent force-push of fork's main, step ordering that destroys local state before the SHA check, missing recovery policy on sanity-test failure mid-workflow, unspecified fork-clone-location semantics in step 3. None are show-stoppers — all are tightening passes — but each one is a real bug waiting to happen on first run against a non-trivial operator setup.

---

## 3. Test verification semantics

### 3a. Real-world test runners that lie

The design's Open Question #3 and line 121 anticipate this (Maven and "tools that wrap exit codes inconsistently"). Concrete cases:

- **`mvn -DfailIfNoTests=false`** — if the test class name has a typo and matches nothing, the build succeeds (exit 0) with "No tests were executed." A red test that doesn't exist looks GREEN to the design's default. The example specs use `-Dtest=Bug001RegressionTest -q -B` (line 89) — if the patch lands the test file in a different package or under a different class name, the build is green and the tool reports "RED expected, GREEN observed → warn." But the cause isn't "the bug isn't real" — it's "Maven didn't find the test." The two cases need different diagnoses.

  **Mitigation:** the design's `expected_stdout_match` could be used: `expected_stdout_match: "Tests run: [1-9]"` (at least one test ran). But the design doesn't suggest this idiom anywhere, and the failure mode is silent. **CONCERN-WORTH-DISCUSSING** — the design should call out the "test runner ran zero tests" case as a known footgun and recommend the `Tests run:` regex as the canonical guard.

- **`npm test` / package.json scripts that swallow exit codes.** A script like `"test": "jest || true"` (yes, this exists in the wild) returns exit 0 regardless. `pnpm test`, `yarn test` inherit the script's exit. The design's `expected_exit` is right but the operator may not realize the script lies. **CONCERN.**

- **`dotnet test --logger=trx`** — exits 0 on test failure if the trx logger swallows it (specific older .NET versions). Modern dotnet test correctly propagates, but legacy projects bite. **CONCERN.**

- **`pytest` with `--maxfail=N`** — actually behaves correctly; pytest exits non-zero on first failure regardless. But `pytest -x` combined with `set +e` in a shell wrapper can lose the exit code. The schema's `command:` is a single string passed to `subprocess.run(..., shell=True)` (implied — the design doesn't say); shell quirks may bite. **CONCERN.**

- **Gradle wrapper (`./gradlew test`)** — generally fine, but `--continue` can mask failures across modules. Reasonable to assume the operator doesn't use `--continue` for a regression-test command.

**The single biggest mitigation:** the design should add an `expected_stdout_match` example for "at least one test ran" alongside the existing example. It would prevent the most common silent-failure mode and is a one-line schema doc tweak.

### 3b. Is `nonzero`/`zero`/explicit-integer expressive enough?

For the four gson bugs and likely the next 18, yes. But there's one missing form:

- `expected_exit: not 1` or `expected_exit: !=2` for "any non-zero except this specific case." Niche. **Not a blocker** — extensible later if needed.

The `nonzero`/`zero` strings (lines 90, 96) are stringly-typed where booleans or a tagged union would be more YAML-native. Consider `expected_exit: nonzero` vs `expected_exit_nonzero: true`. Minor stylistic call; both work. **CONCERN only, design's choice is defensible.**

One real issue: the line 121 note says `expected_stdout_match` is fallback "for cases where exit codes are ambiguous"; line 209 says BOTH conditions must hold. **Pick one.** See Gap 4 above.

### 3c. "Red test passes unexpectedly: warn but don't halt" — right or wrong?

Lines 213: "Red test passes unexpectedly — warn but don't halt (the test might not actually exercise the bug; let the operator decide)."

The bash prototype does the same thing (line 296–301):

```bash
if run mvn ... 2>&1 | tail -10; then
  echo "WARNING: regression test PASSED without fix — unexpected." >&2
  echo "This usually means the test doesn't actually verify the bug." >&2
else
  log "RED confirmed (test fails as expected)"
fi
```

I think this is **wrong as a default for the tool, but right as a `--lenient` option**. Reasoning:

1. The whole point of TDD-style PR filing is the **RED → GREEN proof.** If the test passes on clean HEAD, the entire epistemological foundation of the PR is gone. The PR's claim "this test would have caught the bug" is unverified.
2. The most common cause of unexpected RED→PASS is the one mentioned in 3a above: the test runner didn't actually run the test (zero tests matched), and exit code 0 with no tests run looks identical to "test passed." The "warn but continue" rule means the tool will quietly proceed to the green commit and the GREEN test will look like it passed for the same reason — zero tests ran. The operator gets a perfectly clean evidence display for a PR that proves nothing.
3. The bash prototype was a single-operator quick-and-dirty script. A reusable tool that's pitched as the QPB→PR loop closure (line 351) needs stricter defaults.

**Recommendation:** halt by default, with `--allow-red-test-pass` to continue with explicit operator acknowledgement. Document the "this usually means zero tests ran" failure mode. **FIX-REQUIRED.**

### 3 — Sub-verdict

**FIX-REQUIRED**, on two grounds: (a) the line 121 vs 209 contradiction on `expected_stdout_match` AND/OR/FALLBACK semantics, (b) the "warn but don't halt" default for red-test-passes-unexpectedly is wrong for a reusable tool — it makes silent zero-tests-ran into the most common failure mode. Add the `Tests run:` idiom to the design as a sample mitigation, fix the contradiction, switch the default to halt.

---

## 4. HEAD-SHA mismatch handling (step 5, lines 154, 235)

Design says line 154: "Verify HEAD SHA — match against `expected_head_sha`; prompt if differs." Line 235: "HEAD SHA mismatch: prompt the operator. Default is 'fail closed' — exit unless operator confirms."

Those two are slightly contradictory: line 154 says "prompt"; line 235 says "fail closed unless operator confirms." The intent is clear (interactive prompt with a default of "no, abort"), but the wording is loose. **CONCERN.**

The real question: should this be **fail-closed in batch mode**? My take: **yes.**

- In interactive `process <spec>`: prompt is fine. Operator is right there.
- In `process-dir <dir>` batch mode: prompt 18 times for 18 specs against the same upstream SHA-of-the-week is dreadful UX, AND a prompt that the operator habituates to clicking through defeats the safety check. Either:
  - Fail-closed in batch mode (`--continue-on-failure` advances to next spec); operator runs `validate` first to surface all SHA mismatches, fixes them in bulk, then re-runs.
  - Add a `--allow-sha-drift` global flag that the operator must explicitly pass to bypass.

The current design implies prompt-always, which is wrong in batch. **FIX-REQUIRED** — specify batch-mode behavior explicitly.

Secondary question: what does "match" mean for short vs full SHA? The example uses `004e7a49` (8 chars). `git rev-parse --short HEAD` defaults to 7. The implementer needs to know: is the match `startswith`? Exact-length? Full-SHA comparison after `git rev-parse expected_head_sha`? **CONCERN-WORTH-DISCUSSING** — spec a comparison strategy. Recommended: `git rev-parse <expected_head_sha>^{commit}` resolves both to full SHA, then compare exact. Catches abbreviated-prefix collisions and works for any abbreviation length.

### 4 — Sub-verdict

**FIX-REQUIRED.** The fail-closed-in-batch policy needs to be explicit; the prompt-vs-fail-closed wording at lines 154 and 235 contradicts; the SHA-comparison semantics (prefix vs canonical) need specifying.

---

## 5. Patch application reality check — `git apply --whitespace=nowarn` vs `--3way`

Design uses `git apply --whitespace=nowarn` exclusively (steps 7, 10, lines 156, 159). This works for the gson case where:

- The patches are recent (generated 2026-06-04, used 2026-06-05).
- The expected_head_sha is enforced.
- Upstream has had no commits to the affected files between patch generation and apply.

For the broader use case the design pitches (QPB v1.6.x writes specs into a directory; operator runs the tool weeks or months later; upstream has moved on), `--whitespace=nowarn` is **insufficient**:

- A whitespace-only drift upstream invalidates the patch; `git apply` rejects.
- A neighboring-line change (line that's CONTEXT in your patch was modified upstream) invalidates the patch; `git apply` rejects with `Hunk #N FAILED`.
- A reorder of imports in the touched file invalidates context; rejects.

`git apply --3way` is the standard remedy:

- Falls back to a 3-way merge when context lines don't match exactly.
- Resolves cleanly when upstream changes are non-overlapping with the patch.
- Surfaces conflict markers when they DO overlap, letting the operator decide.

**The bash prototype's WORKFLOW.md line 35 explicitly says** "If your HEAD differs, the patches might need 3-way merge" — so the author has already encountered this need. The design dropping `--3way` to "patch applies cleanly or fails" is a regression from the prototype's own documented mitigation.

**Recommendation:**

1. Default to `git apply --whitespace=nowarn --3way`. The `--3way` fallback is essentially free when the patch applies cleanly (only invoked on context mismatch).
2. On 3-way merge that produces conflict markers (apply succeeds but tree has `<<<<<<<`), halt with a clear "patches drifted, conflict markers in <file>" message. Detect via post-apply `git diff --check` or `git ls-files -u`.
3. Optionally, expose `git am --3way` as an alternative for patches generated via `git format-patch` (the gson patches aren't this form, but QPB-generated ones might be).
4. The `--no-3way` flag for operators who want strict-only.

Also: `git apply --whitespace=nowarn` does NOT mean "ignore whitespace drift" — it means "suppress whitespace WARNINGS." Whitespace differences still cause patch FAILURE. For real whitespace tolerance, the flag is `--ignore-whitespace`. The design (and prototype) probably wants both: `--ignore-whitespace --whitespace=nowarn`. **CONCERN** — verify the implementer reads `git-apply(1)` instead of cargo-culting the flag.

### 5 — Sub-verdict

**FIX-REQUIRED.** `--3way` is the standard remedy for the "patches drifted" case the design's own scope statement (line 227: "why did patch apply fail two weeks later") explicitly anticipates. Defaulting to strict-only patch apply guarantees a high false-rejection rate as soon as upstream moves. The fix is one-line in the design (add `--3way` to steps 7, 10) plus a brief discussion of the post-apply conflict-marker detection.

---

## Cross-cutting observations (not in charter but worth flagging)

- **Per-bug log file (line 218–227)** — design says one log per bug. In batch mode, where do step 1–2 (pre-bug, shared) log entries go? Either prefix the per-bug log with the pre-flight, or have a batch-level log. **CONCERN.**

- **The `gson_prs/create_gson_prs.sh` already exists and works.** The design doesn't say whether the Python tool needs to be backward-compatible with this script's environment variables (`GSON_DIR`, `FORK_OWNER`) — probably not, but a note on "the bash prototype was a one-off; the YAML spec is the canonical form going forward" would help the implementer not accidentally try to support both.

- **The "Migration of the existing 4 gson specs" section (lines 326–341)** treats schema-expressiveness verification as a step that happens AFTER the tool is built. It should happen FIRST: write the 4 YAML files by hand against the design's schema, find the schema gaps, fix the design, THEN build. Otherwise the implementer builds against an underspecified schema and discovers Gap 1–5 above the hard way. **CONCERN** — promote this to a pre-implementation step in the acceptance criteria.

---

## Overall verdict for charter scope

**FIX-REQUIRED.**

Five concrete schema fixes:

1. Add `upstream.fork_owner` and `upstream.fork_repo` (Gap 1, 2). Without these, step 16's `--head <fork_owner>:<branch>` is underspecified.
2. Resolve the `red_commit.files` / `green_commit.files` ambiguity (Gap 3): either drop the field and use `git apply --cached`, or make it required (with a clear `# files to stage` comment) and remove the `git apply --stat` fallback.
3. Fix the line 121 ↔ 209 contradiction on `expected_stdout_match` AND/OR/FALLBACK semantics (Gap 4) and specify what it matches against (stdout/stderr/combined, multiline, anchored).
4. Make `expected_head_sha` optional with explicit "skip the check" semantics (Gap 5 / Section 1c).
5. Decide and document the regex-vs-literal call for `expected_stdout_match` (Open Question #3) before the implementer ships.

Four concrete workflow fixes:

6. Reorder steps 4 and 5: SHA verify BEFORE force-reset of local main (Section 2, "ordering hazards").
7. Specify the recovery policy when sanity tests fail mid-workflow (step 13). Currently the operator is left in a half-committed, broken state with no path forward.
8. Specify fork-clone-location semantics (step 3). Tool-managed scratch dir, spec-declared dir, or cwd-implied dir — pick one.
9. Force-push of fork's `<base>` branch in step 4 needs detection-and-prompt OR an explicit `--allow-sync` flag. Silent force-push is a footgun.

Two test-semantics fixes:

10. Change "red test passes unexpectedly: warn but don't halt" to halt-by-default with a `--allow-red-test-pass` flag. Document the "zero tests ran" failure mode.
11. Add a sample `expected_stdout_match: "Tests run: [1-9]"` idiom to the design as the canonical mitigation for "test runner ran zero tests."

One patch-apply fix:

12. Use `git apply --whitespace=nowarn --ignore-whitespace --3way` as the default; document conflict-marker detection on the 3-way merge path.

One batch-mode fix:

13. Specify the HEAD-SHA-mismatch behavior in batch mode (`process-dir`): fail-closed-and-skip-spec by default; `--allow-sha-drift` to override.

None of these require a redesign — every fix is a tightening pass on existing text. But each one is a real bug or ambiguity that will bite either the implementer (during build) or the operator (during first non-trivial use).

The design is structurally sound. The 17-step flow correctly maps to what the bash prototype already does. The schema covers the right concepts. What's needed is one more pass that resolves the contradictions, fills the gaps, and tightens the safety policies before the worker instruction is drafted.

I recommend the worker brief explicitly enumerate these 13 items (or a subset Andrew confirms) so the implementation lands them in v1 rather than discovering them in v2.
