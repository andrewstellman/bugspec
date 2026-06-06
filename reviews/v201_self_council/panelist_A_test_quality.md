# Panelist A — Test Quality Independent Verification (v201)

**Role:** Reviewer for QPB instruction 201 self-Council Protocol 1. READ-ONLY.
**Charter:** Independently construct degenerate-pass scenarios for both BUG-001 + BUG-002 regression tests (against bugspec source post-rename), then compare to main review's Section D. Anything I find that the main review missed = FIX-REQUIRED on the review.
**Date:** 2026-06-06.

---

## Part 1 — Independent scenarios (constructed BEFORE reading main review's Section D)

### BUG-001 — `JsonTreeWriterFiniteBigDecimalTest`

Test body under critique (verbatim from `examples/gson_bugs/patches/BUG-001-regression-test.patch`):

```java
Gson gson = new GsonBuilder().setStrictness(Strictness.STRICT).create();
BigDecimal finiteHuge = new BigDecimal("1E400");
assertThat(gson.toJson(finiteHuge, Number.class)).isNotNull();
assertThat(gson.toJsonTree(finiteHuge, Number.class)).isNotNull();
```

Stated bug: `toJsonTree` rejects finite BigDecimal in STRICT mode while `toJson` accepts it (drift between stream and tree writers). Fix should make both agree.

**My independent degenerate-pass scenarios:**

1. **`isNotNull()` is value-agnostic — `JsonNull` passes.** A buggy fix that makes `toJsonTree(finiteHuge, Number.class)` return `JsonNull.INSTANCE` (or any non-null `JsonPrimitive`, including `JsonPrimitive("error")`) satisfies `isNotNull()`. The test never asserts the returned tree is structurally a number, nor that it represents `1E400`.

2. **`toJson` and `toJsonTree` are never compared.** The whole point of the bug is that the two surfaces should AGREE. The test never asserts `toJson(...)` matches `toJsonTree(...).toString()` (or any value-shape equivalence). A fix that makes `toJsonTree` return `"0"` while `toJson` still returns `"1E+400"` passes the test even though it cements the divergence.

3. **`STRICT` mode is never verified to be active.** If a regression silently downgrades STRICT to LENIENT (e.g., builder API change, enum drift, defaulted-back logic), the test passes trivially because LENIENT was always accepting these values. No observable signal that STRICT was honored.

4. **`Number.class` dispatch may not exercise the bug's locus.** The bug is in `JsonTreeWriter` / BigDecimal-finiteness handling. Passing `Number.class` causes Gson to route through its Number adapter rather than the BigDecimal adapter; if the fix only touched one path, the test may not cover the other. The test name advertises "FiniteBigDecimal" but the type token is `Number.class`.

5. **`toJson(...)` could return the literal String `"null"`.** A fix that swallows the underlying error and returns the String literal `"null"` satisfies `isNotNull()` because the String `"null"` is a non-null reference. The test does not assert `!equals("null")`.

6. **Value-shape oracle missing.** The test does not assert the serialized form contains `1E+400` / `1E400` / a power-of-ten mantissa. A regression that clamps to `Double.MAX_VALUE` and emits `"1.7976931348623157E308"` would pass.

7. **Negative-exponent / tiny-finite BigDecimal not covered.** If a fix special-cases only large positive exponents, a `new BigDecimal("1E-400")` could still fail. Narrow coverage.

8. **No LENIENT-mode parallel.** If the fix is over-broad and breaks LENIENT BigDecimal handling, this test doesn't catch it because it only exercises STRICT.

### BUG-002 — `MapTypeAdapterDuplicateKeyTest`

Test body under critique (verbatim from `examples/gson_bugs/patches/BUG-002-regression-test.patch`):

```java
Gson gson = new Gson();
Object k1 = new Object() { @Override public String toString() { return "k"; } };
Object k2 = new Object() { @Override public String toString() { return "k"; } };
Map<Object, String> map = new LinkedHashMap<>();
map.put(k1, "a");
map.put(k2, "b");

String json;
try {
  json = gson.toJson(map, new TypeToken<Map<Object, String>>() {}.getType());
} catch (JsonSyntaxException expected) {
  assertThat(expected).hasMessageThat().contains("duplicate key");
  assertThat(expected).hasMessageThat().contains("k");
  return;
}

int first = json.indexOf("\"k\":");
assertThat(first).isAtLeast(0);
int second = json.indexOf("\"k\":", first + 1);
assertThat(second).isEqualTo(-1);
```

Stated bug: `MapTypeAdapter` silently emits duplicate JSON member names when two non-equal map keys produce the same `toString()`.

**My independent degenerate-pass scenarios:**

1. **`contains("k")` is satisfied by the word `"key"` inside `"duplicate key"`.** The single character `"k"` appears in the literal substring `"duplicate key"` that the first assertion already requires. The second assertion is therefore *vacuous* — any message that satisfies `contains("duplicate key")` automatically satisfies `contains("k")` regardless of whether the dup key name appears. A generic exception message `"duplicate key encountered"` (no specific key name) passes the test. Tighten to `contains("duplicate key: k")` or `containsMatch("duplicate key:\\s*k(?:\\W|$)")`.

2. **`Map<Object,String>` may route through the complex-map path, not `MapTypeAdapter`'s string-key emission path.** Gson's `MapTypeAdapterFactory` dispatches based on the declared key type. `Object` keys with `enableComplexMapKeySerialization` (default OFF) may fall back to `String.valueOf(key)` — which IS the bug's locus — but the test does not assert which path was taken. If a future Gson change reroutes `Object`-keyed maps to the complex path (emitting `[[k1,"a"],[k2,"b"]]`), the test's `indexOf("\"k\":")` returns `-1` and the test fails for the WRONG reason (path mismatch, not bug presence). Test should also include a `Map<String,String>` variant with two distinct String keys whose computed values collide (or pin the path explicitly).

3. **Map dedup before Gson sees two entries.** The test relies on `LinkedHashMap` storing two entries because anonymous `Object` instances default to identity equals/hashCode. This is guaranteed by Java semantics today, but the test never asserts `map.size() == 2`. A future refactor that changes the key type to a class with overridden `equals/hashCode` would silently dedup the map and the test would pass for the wrong reason. Add `assertThat(map).hasSize(2);` after the puts.

4. **Acceptable-fallback over-permissiveness — any `JsonSyntaxException` passes.** If a regression in `MapTypeAdapter` throws `JsonSyntaxException("duplicate key in user input — see docs")` for an UNRELATED reason (e.g., non-string-key serialization mode misconfiguration), the test passes. The catch is not gated on the specific dup-key scenario; it only checks the message contains generic words.

5. **Silent-overwrite acceptance is a value judgment.** The post-try branch accepts a fix that silently emits `{"k":"a"}` or `{"k":"b"}` — silent data loss. The spec lists "dedup / overwrite" as acceptable. If the operator would not accept a silent-overwrite PR, the test should reject it; currently it does not. (Spec-intent question, but the test contractually allows it.)

6. **Search-string `"\"k\":"` is brittle to whitespace.** If a future Gson formatter inserts a space after the colon (`"k": `), `indexOf("\"k\":")` still works because the substring is just `"k":`. But `pretty-printing` could insert a newline between `"k"` and `:`, making the substring miss. Default `new Gson()` does NOT pretty-print, so this is theoretical — but the test does not pin `disableHtmlEscaping`/`setPrettyPrinting(false)` explicitly. Minor.

7. **No assertion that emitted JSON is a JSON OBJECT.** If a regression emits a JSON ARRAY `["k","a","k","b"]`, `indexOf("\"k\":")` returns `-1`, and `assertThat(first).isAtLeast(0)` fails — which is a false-FAIL, not a false-PASS, so this is fine. (Mentioned for completeness; not a degenerate-pass concern.)

8. **`first + 1` offset does not anchor on field boundary.** `json.indexOf("\"k\":", first + 1)` advances by one character, not by the length of the full `"k":"a"` member. If the FIRST `"k":` occurs at position 1 (typical: `{"k":"a","k":"b"}`), advancing by 1 lands inside the first member, which is fine for finding a SECOND `"k":` — but if some future formatting puts a non-`"k":` substring containing `"k":` literally inside a *value* (e.g., value is the string `"\"k\":"`), the test would false-FAIL or false-PASS depending on placement. Here values are `"a"` and `"b"`, so safe. Minor.

---

## Part 2 — Comparison: my scenarios vs main review's Section D findings

### BUG-001 comparison

| # | My scenario | Main review Section D | Match? |
|---|-------------|----------------------|--------|
| 1 | `isNotNull()` value-agnostic; `JsonNull` passes | D #6: "defective fix that returned `JsonNull` for BigDecimal/BigInteger would pass `isNotNull()`" with tightening suggestion `getAsString().isEqualTo("1E+400")` | **MATCH** |
| 2 | `toJson` and `toJsonTree` never compared for agreement | Not explicitly raised. Main review's tightening suggestion in #6 is a *string oracle* against `toJson`, not a cross-surface comparison. Implicit but not called out. | **PARTIAL MISS** (main review hints at value-shape oracle but does not explicitly flag the missing cross-surface agreement check, which is THE point of the bug) |
| 3 | STRICT mode never verified to be active | D #3: extensive discussion of STRICT-silently-ignored as "single non-trivial weakness" with three concrete mitigations including `getStrictness()` verification and LENIENT parallel test | **MATCH** (main review covers this thoroughly) |
| 4 | `Number.class` dispatch may not hit bug's locus | Not raised. Main review accepts the type token as written. | **MAIN REVIEW MISSED** |
| 5 | String literal `"null"` could satisfy `isNotNull()` | Not explicitly raised. Adjacent to D #6 but distinct (literal-string vs. JsonNull). | **MAIN REVIEW MISSED** (minor) |
| 6 | Value-shape oracle for `1E400` representation | D #6 tightening suggestion: `getAsString().isEqualTo("1E+400")` | **MATCH** |
| 7 | Negative-exponent / tiny-finite BigDecimal not covered | D #5: "if a future codepath special-cased only positive exponents, a negative-exponent finite-but-tiny BigDecimal might still fail" | **MATCH** |
| 8 | No LENIENT-mode parallel coverage | D #4: "the fix accidentally regresses LENIENT BigDecimal handling … this test doesn't catch that because it only exercises STRICT" + D #3 mitigation (b) | **MATCH** |

**BUG-001 net:** Main review covers 5/8 of my scenarios fully, 1 partial miss (cross-surface agreement assertion), 2 outright misses (`Number.class` dispatch / String literal `"null"`).

### BUG-002 comparison

| # | My scenario | Main review Section D | Match? |
|---|-------------|----------------------|--------|
| 1 | `contains("k")` satisfied by `"key"` inside `"duplicate key"` — second assertion vacuous | D #4: "real weakness — `hasMessageThat().contains("k")` is satisfied by the word 'key' in any 'duplicate key:' message even if the actual key name was something else" with tightening suggestion `contains("duplicate key: k")` or regex | **MATCH** |
| 2 | `Map<Object,String>` may route through complex-map path, not the bug's string-key path | D #7 touches `String.valueOf(entry.getKey())` dispatch as "what's tested" but does NOT raise the complex-map-path divergence as a degenerate-pass risk. Main review treats the path dispatch as a green ✓. | **MAIN REVIEW MISSED** |
| 3 | `map.size() == 2` never asserted; vulnerable to future key-type refactor | D #1: "future refactor … could silently degrade the test. RECOMMENDATION: add `assertThat(map).hasSize(2);` immediately after the `map.put` calls" | **MATCH** |
| 4 | Any `JsonSyntaxException` from an unrelated cause whose message contains "duplicate key" passes | D #2: "very narrow surface; only the dup-key path produces that exact phrase. ✓" — main review marks this as **NOT** a concern. I argue it IS a concern: nothing prevents an unrelated `MapTypeAdapter` codepath (or a future feature like non-string-key validation) from throwing with that phrase. | **DISAGREEMENT** (main review dismissed; I flag as residual risk — borderline) |
| 5 | Silent-overwrite acceptance is a value judgment / silent data loss accepted | D #3: covered as "NIT: the spec/test accepting silent overwrite as 'OK' is a value judgment that probably deserves operator review" | **MATCH** |
| 6 | `"\"k\":"` brittle to whitespace / pretty-printing | Not raised. Default `new Gson()` doesn't pretty-print, so this is theoretical, but the test doesn't pin formatting explicitly. | **MAIN REVIEW MISSED** (minor) |
| 7 | No assertion that emitted JSON is an object (not array) | Not raised, but a false-FAIL not false-PASS, so not a degenerate-pass. | N/A (no concern either way) |
| 8 | `first + 1` offset brittleness inside values | Not raised. With values `"a"` and `"b"` safe today. | N/A (no concern in current form) |

**BUG-002 net:** Main review covers 3/8 cleanly, disagrees on 1 (#4 catch-block over-permissiveness — main review dismisses, I retain), 2 outright misses (`Map<Object,String>` path dispatch divergence; pretty-printing brittleness), 2 mine-only-N/A.

---

## Part 3 — Per-test verdict

### BUG-001 — JsonTreeWriterFiniteBigDecimalTest

Main review's Section D is THOROUGH on `isNotNull()` weakness (D #6), STRICT-silently-ignored (D #3), LENIENT regression coverage (D #4), and exponent-sign narrowness (D #5). It catches 5 of my 8 scenarios fully.

**Two genuine misses in the main review:**

- **MISS-1 (medium):** The `Number.class` type-token dispatch may route around the bug's actual locus (`JsonTreeWriter` BigDecimal handling vs. Number adapter). The test name advertises `FiniteBigDecimal` but the call site goes through the Number adapter. The main review did not interrogate the dispatch path; it tacitly accepts the type token as written. This is the same class of concern as BUG-002's `Map<Object,String>` complex-path risk. Worth a tightening recommendation: add a parallel call with `BigDecimal.class` to confirm both adapters agree.

- **MISS-2 (minor):** The literal String `"null"` (not `null`) satisfies `isNotNull()`. Adjacent to D #6 (JsonNull) but a distinct degenerate-pass surface. Negligible practical risk but technically a gap.

**One partial:** The main review's tightening suggestion is a string-oracle against the `toJson` output (`.isEqualTo("1E+400")`), which IS valuable, but the *core* bug is divergence between `toJson` and `toJsonTree`. The strongest test would assert AGREEMENT between the two surfaces: `assertThat(gson.toJsonTree(finiteHuge, Number.class).toString()).isEqualTo(gson.toJson(finiteHuge, Number.class));`. Main review hints in this direction but doesn't make it explicit as the primary tightening.

**Per-test verdict:** WEAK + tightening needed. Main review caught most weaknesses but missed the type-token dispatch risk and did not foreground cross-surface agreement as the primary tightening. **Add to main review:**

- Recommendation: "Tighten BUG-001 by adding `assertThat(gson.toJsonTree(finiteHuge, Number.class).toString()).isEqualTo(gson.toJson(finiteHuge, Number.class));` to assert the two surfaces actually agree — this is the bug's defining contract."
- Recommendation: "Cover the `BigDecimal.class` dispatch path explicitly, not just `Number.class`, since the bug's locus is the BigDecimal codepath."

### BUG-002 — MapTypeAdapterDuplicateKeyTest

Main review caught the dominant weakness (D #4: `contains("k")` vacuous, with concrete regex tightening) and the `hasSize(2)` self-documentation gap (D #1). Those are the two biggest items, and main review nailed both.

**Two genuine misses in the main review:**

- **MISS-3 (medium-high):** `Map<Object,String>` may not exercise `MapTypeAdapter`'s string-key emission path at all. Gson's complex-map dispatch is sensitive to the declared key type. The test as written depends on Gson's current behavior of falling back to `String.valueOf(key)` for non-string keys with `enableComplexMapKeySerialization` OFF — but the test does not pin this. A future Gson change rerouting `Object` keys to the complex path would emit `[[{...},"a"],[{...},"b"]]` (a JSON array of pairs), and `indexOf("\"k\":")` would return `-1`, failing the test for the WRONG reason (path mismatch, not bug presence). Stronger test: also include a `Map<String,String>` variant with distinct String keys that produce the same emitted name (e.g., custom-equals wrappers, or just put `"k"` and `"k"` — though that would dedup at the map level). Or pin the path with an explicit `gsonBuilder.disableComplexMapKeySerialization()`/equivalent.

- **MISS-4 (minor):** The `indexOf("\"k\":")` search is brittle to formatting. Default `new Gson()` does not pretty-print, so the substring is reliable today, but the test never pins formatting. A future user-facing change to default behavior would silently break the assertion. Minor.

**One disagreement:** Main review D #2 says `contains("duplicate key")` is "very narrow surface; only the dup-key path produces that exact phrase. ✓" — I disagree. The phrase is sufficiently generic that an unrelated code path or future feature could throw with a matching message. Combined with MISS-3 (path dispatch ambiguity), the catch block is more permissive than the main review credits. This is borderline — not a hard miss — but warrants noting.

**Per-test verdict:** WEAK + tightening needed. Main review caught the two biggest items but missed the path-dispatch risk that BOTH tests share (BUG-001 misses 1 ↔ BUG-002 misses 3 are the same class of concern: the test exercises the *advertised* path under current Gson defaults, but does not pin those defaults).

**Add to main review:**

- Recommendation: "BUG-002 test should pin the dispatch path, either by adding a parallel `Map<String,String>` test with colliding-toString values OR by asserting on the emitted JSON's top-level shape (`json.startsWith("{")`) to fail loudly if a future Gson change routes through the complex-map path."

---

## Part 4 — Combined cross-cutting finding

Both BUG-001 and BUG-002 tests share an unstated assumption: **the test type tokens dispatch through the *bug's actual code path* under current Gson defaults.** Neither test pins the dispatch, and the main review did not interrogate the dispatch path for either test. This is the class of concern that's most likely to bite us on a future Gson version bump: the tests pass green forever because Gson silently reroutes, even though the bug fix has regressed. Both tests should add a path-anchoring assertion (either an explicit type pin, or a structural assertion on the emitted output shape).

---

## Final per-instruction conclusion

Per instruction 201: "If you find anything the main review missed, that's FIX-REQUIRED on the review itself."

I found:

1. **BUG-001 MISS-1:** `Number.class` dispatch not interrogated (medium severity)
2. **BUG-001 MISS-2:** String literal `"null"` satisfies `isNotNull()` (minor)
3. **BUG-001 PARTIAL:** Cross-surface agreement assertion (`toJson` ↔ `toJsonTree`) not foregrounded as primary tightening
4. **BUG-002 MISS-3:** `Map<Object,String>` path-dispatch may bypass `MapTypeAdapter` (medium-high severity — same class as BUG-001 MISS-1)
5. **BUG-002 MISS-4:** Formatting brittleness (minor)
6. **Cross-cutting:** Neither test pins the dispatch path; main review did not raise this as a systemic gap

Items #1 and #4 are the substantive misses. They share a root cause (dispatch-path ambiguity). The main review's Section D is otherwise high-quality and captures the dominant weaknesses (`hasSize(2)`, `contains("k")` vacuity, STRICT-mode silent-default, value-shape oracle for BigDecimal). But the two misses are real and should be added to the review's RECOMMENDATIONS before the rename-and-tighten cycle is closed.

```
VERDICT: FIX-REQUIRED
```
