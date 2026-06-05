# Panelist B — Spec/Patch Migration Correctness (instruction 200)

## 1. Charter recap

Verify that the v0.3.0/v0.3.1 migration of `examples/gson_bugs/specs/002,003,004` resolves byte-equivalent to the pre-migration explicit-field form, and that the rewritten Spotless-compliant `BUG-00N-regression-test.patch` files apply cleanly against upstream gson `004e7a49` and pass `mvn -pl gson spotless:check`.

## 2. Spec migration table

| Spec | `bugspec validate` | `bugspec show` resolved `red`/`green`/`sanity` commands | Equivalent to v0.3.0 explicit form (`673ec12`)? |
|---|---|---|---|
| `examples/gson_bugs/specs/002-BUG-002.yaml` | OK exit 0 — "BUG-002 (MapTypeAdapterFactory rejects duplicate keys on write …)" | red/green = `mvn -pl gson test -Dtest=Bug002RegressionTest -B`; sanity = `mvn -pl gson test -Dtest=MapTest,JsonTreeWriterTest -B`; all `timeout_seconds: 1800`; red `expected_exit: nonzero`, green/sanity `expected_exit: zero` with green regex `Tests run: [1-9]\d*, Failures: 0, Errors: 0` | YES — command strings byte-identical to 673ec12. Profile additionally adds an `expected_stdout_match_regex` to `red_test` (`Tests run: [1-9]\d*,.*(?:Failures|Errors): [1-9]`) that pre-migration spec lacked — strict **strengthening** of red discrimination, not a regression. |
| `examples/gson_bugs/specs/003-BUG-003.yaml` | OK exit 0 — "BUG-003 (ToNumberPolicy.LONG_OR_DOUBLE returns Long for integer exponent literals (e.g. 1e3))" | red/green = `mvn -pl gson test -Dtest=Bug003RegressionTest -B`; sanity = `mvn -pl gson test -Dtest=ToNumberPolicyTest,ToNumberPolicyFunctionalTest -B`; timeouts/exits/regexes as above | YES — byte-identical commands; same strengthening of red regex via profile default. |
| `examples/gson_bugs/specs/004-BUG-004.yaml` | OK exit 0 — "BUG-004 (strict FloatAdapter rejects finite reads that overflow to non-finite float)" | red/green = `mvn -pl gson test -Dtest=Bug004RegressionTest -B`; sanity = `mvn -pl gson test -Dtest=PrimitiveTest,TypeAdaptersTest -B`; timeouts/exits/regexes as above | YES — byte-identical commands; same strengthening of red regex via profile default. |

All three specs additionally carry the v0.3.1 `pre_test_command: "mvn -pl {module} spotless:check"` + `pre_test_suggested_fix: "mvn -pl {module} spotless:apply"` — net addition, not a regression.

## 3. Patch verification table

Empirical environment: `~/Documents/gson-fork` on upstream/main `004e7a49`; mvn 3.9.9 at `/opt/homebrew/bin/mvn`; Java 21.0.2 (Microsoft).

| Patch (form tested) | `git apply` red + `git apply --check` fix + `git apply` fix | `mvn -pl gson spotless:check` | Behaviorally equivalent to source intent? |
|---|---|---|---|
| `BUG-002-regression-test.patch` **(HEAD form — `e5f7e1f:examples/gson_bugs/patches/BUG-002-regression-test.patch`, 45 added lines, single-line Javadoc)** | clean | **PASS** (exit 0, empty stderr) | YES — `mapWriteDoesNotEmitDuplicateNames`: two distinct `Object` keys whose `toString()` collide on `"k"`, write a `Map<Object,String>` via `gson.toJson`, assert no second `"\"k\":"` occurrence; accepts `JsonSyntaxException` as alternate-pass. Faithful to red-side dup-key write detection. |
| `BUG-002-regression-test.patch` **(working-tree uncommitted form, 47 added lines, multi-line Javadoc)** | clean | **FAIL** — `src/test/java/com/google/gson/regression/Bug002RegressionTest.java` violates google-java-format; Spotless wants the Javadoc collapsed back to single line: `/** Regression test for BUG-002: map write must not silently emit duplicate member names. */` (92 chars — under 100 col limit, so multi-line form is non-canonical) | n/a (Spotless fails). |
| `BUG-003-regression-test.patch` | clean | **PASS** (exit 0, empty stderr) | YES — `longOrDoubleReturnsLongForExponentInteger`: round-trips `"1000"` and `"1e3"` through `LONG_OR_DOUBLE`, asserts both are `Long`. Faithful to spec's "exponent-form integer must route to Long" claim. |
| `BUG-004-regression-test.patch` | clean | **PASS** (exit 0, empty stderr) | YES — `finiteJsonDoesNotYieldInfiniteFloat`: round-trips `"1.5"` → `1.5f`, then `"1e40"` and asserts the resulting `Float` is not infinite; accepts `JsonSyntaxException` as alternate-pass. Faithful to "finite JSON, non-finite Float" claim. |

All three `BUG-00N-fix.patch` files were also confirmed to apply cleanly (`git apply --check` returned 0) under the same upstream HEAD.

## 4. Findings

### FIX-REQUIRED — F1. Uncommitted working-tree edit to `BUG-002-regression-test.patch` introduces a Spotless violation

`git status` on `/Users/andrewstellman/Documents/QPB/repos/bugspec` at HEAD `e5f7e1f` shows:

```
Changes not staged for commit:
  modified:   examples/gson_bugs/patches/BUG-002-regression-test.patch
```

The diff reflows the Javadoc from a single-line form to a multi-line form and grows the hunk header from `+1,45` to `+1,47`:

```
-+/** Regression test for BUG-002: map write must not silently emit duplicate member names. */
++/**
++ * Regression test for BUG-002: map write must not silently emit duplicate member names.
++ */
```

Empirical verification: I applied the working-tree form to a clean `verify-BUG-002` branch off `upstream/main` (`004e7a49`) in `~/Documents/gson-fork`, then ran `mvn -pl gson spotless:check` — Spotless **fails** with:

```
[ERROR] Failed to execute goal com.diffplug.spotless:spotless-maven-plugin:3.5.1:check
[ERROR]     src/test/java/com/google/gson/regression/Bug002RegressionTest.java
[ERROR]         @@ -11,9 +11,7 @@
[ERROR]         -/**
[ERROR]         - * Regression test for BUG-002: map write must not silently emit duplicate member names.
[ERROR]         - */
[ERROR]         +/** Regression test for BUG-002: map write must not silently emit duplicate member names. */
```

The HEAD (`e5f7e1f`) form passes Spotless cleanly under the same procedure. The working-tree edit must be reverted (`git checkout -- examples/gson_bugs/patches/BUG-002-regression-test.patch`) before any push, OR the squashed commit `e5f7e1f` itself is fine — it's only the local working-tree drift that breaks Spotless.

Why the multi-line form is wrong: the Javadoc body is 92 chars, under the 100-col limit, so google-java-format wants the inline `/** … */` form. The 4-line form is non-canonical and Spotless's `removeUnnecessaryJavadocLineWraps`-equivalent rule rejects it.

**Resolution:** revert the working-tree edit. Build agent's narrative "BUG-002 patch grew 33→45 lines" describes the HEAD form, which is correct. The 47-line variant in the working tree is a separate, post-commit drift and must not be shipped.

Per instruction 200's charter "If any patch fails Spotless or fails to apply, that's FIX-REQUIRED" — the working-tree form fails Spotless, so this is **FIX-REQUIRED** strictly per charter, even though the committed form is clean.

## 5. NITs

- **NIT-1.** The `red_test` profile default now sets `expected_stdout_match_regex: 'Tests run: [1-9]\d*,.*(?:Failures|Errors): [1-9]'` which the pre-migration explicit form lacked. This is a strict tightening — red now must look like a failed JUnit run, not just any nonzero exit — and is desirable, but worth calling out as a *deliberate* divergence from the bit-for-bit semantics of the pre-migration form. The README documents profiles at v0.3.0 but doesn't call out this implicit red-regex addition in the migration's diff. Mentioning it in `examples/gson_bugs/README.md` would help future migrators understand the migration is not lossless in the strict sense.
- **NIT-2.** The patch hunk headers `index 0000000..1111111` are synthetic (`1111111` is a placeholder, not a real blob hash). `git apply` doesn't care, but `git am` would refuse. Since the workflow uses `git apply` only this is fine — but if a future flow switches to `git am`, all six `BUG-00N-*.patch` files will need real hashes. Existing condition, not introduced by this instruction.
- **NIT-3.** `examples/gson_bugs/README.md` line 60 still references `git checkout -b /tmp/spotless-check-BUG-00N upstream/main` — slashes are not valid in git branch names (I confirmed this empirically; `fatal: '/tmp/verify-BUG-002' is not a valid branch name`). Suggest `verify-BUG-00N` or `spotless-check-BUG-00N` (no slash). Minor doc-only issue.

## 6. Verdict

The three migrated specs validate cleanly and resolve to commands byte-equivalent to the pre-migration explicit form (with a deliberate red-regex tightening from the profile defaults). All three regression-test patches in their HEAD (`e5f7e1f`) form apply cleanly to upstream/main `004e7a49` and pass `mvn -pl gson spotless:check`. All three fix patches `git apply --check` clean against the same base.

However, the working tree of `/Users/andrewstellman/Documents/QPB/repos/bugspec` carries an uncommitted modification to `examples/gson_bugs/patches/BUG-002-regression-test.patch` that, if shipped, **fails** `mvn -pl gson spotless:check`. Per charter ("If any patch fails Spotless or fails to apply, that's FIX-REQUIRED"), this is FIX-REQUIRED. The fix is mechanical: `git checkout -- examples/gson_bugs/patches/BUG-002-regression-test.patch` to revert to the verified HEAD form, then re-verify.

```
VERDICT: FIX-REQUIRED
```
