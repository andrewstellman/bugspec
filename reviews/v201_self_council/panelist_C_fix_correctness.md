# Panelist C — Fix Correctness Review (gson PRs #3035 + #3036)

QPB instruction 201 self-Council Protocol 1. Read-only review.

- Upstream HEAD verified: `004e7a4949e08b430e3c8996998ee5a17ff9423a` ("Fix: peekNumber rejects some numerals like 2^64 + "0" (#3034)") — matches BUG-001 spec `expected_head_sha: 004e7a49`.
- Both fix patches checked against `upstream/main` via `git apply --check` AND stacked-application order (001 then 002) — clean in both cases.
- gson-fork state restored to `qpb/bug-002-map-duplicate-keys-write` after review; no writes outside this file.

---

## PR #3035 — JsonTreeWriter BigDecimal/BigInteger finiteness

| Check | Result | Evidence |
|---|---|---|
| Patch applies cleanly to `upstream/main@004e7a49` | YES | `git apply --check` exit 0. Hunks at JsonTreeWriter.java lines 25-29 (imports) and 218-226 (value(Number) guard) — line numbers in patch match current main exactly. |
| Fix matches PR-body "Root cause" | YES | PR body: *"`doubleValue()` is the wrong oracle for `BigDecimal`/`BigInteger` finiteness — those types can represent values outside `double`'s range."* — patch exactly bypasses `value.doubleValue()` for `instanceof BigDecimal`/`BigInteger`. PR cites `JsonWriter.java:730-741` as the precedent; verified — current main has `alwaysCreatesValidJsonNumber` at lines 730-741 listing those two classes plus 6 others. |
| Fix matches PR-body "Fix" description | YES | PR body: *"skip the `doubleValue()` finiteness check when the value is a `BigDecimal` or `BigInteger`"* and *"The new condition is `if (!isLenient() && !(value instanceof BigDecimal) && !(value instanceof BigInteger))`"* — patch is literally that line. PR explicitly justifies omitting `AtomicInteger`/`AtomicLong` (*"their `doubleValue()` is exact and finite by construction"*) — defensible (int→double and long→double are always finite, though long→double is lossy for magnitudes > 2^53; doubleValue() is still finite, so the NaN/Infinity check still trivially passes). |
| Regression on other gson surfaces | LOW RISK — see below | Single-file, single-method change; surface is `JsonTreeWriter.value(Number)`. |

### Regression analysis — BUG-001

Surfaces examined that could see behavior change:

1. **`JsonTreeWriter.value(float)` / `value(double)` / `value(long)`** — UNCHANGED. Different methods; not touched.
2. **`JsonTreeWriter.value(Number)` for Float/Double/Integer/Long/Short/Byte/AtomicInteger/AtomicLong/LazilyParsedNumber/custom Number subclasses** — UNCHANGED. The new `&& !(value instanceof BigDecimal) && !(value instanceof BigInteger)` test fails for all of these, so they still run the doubleValue() oracle. `Float(NaN)`, `Double.POSITIVE_INFINITY`, `LazilyParsedNumber("1E400")` continue to throw in STRICT mode as before.
3. **`JsonTreeWriter.value(Number)` for finite BigDecimal/BigInteger** — CHANGED: accepted (previously rejected if doubleValue() overflowed). This is the targeted behavior change.
4. **Downstream tree-flush via `Streams.write` → `JsonWriter.value(Number)`** — UNCHANGED. JsonWriter already takes the `alwaysCreatesValidJsonNumber` short-circuit for BigDecimal/BigInteger (verified `JsonWriter.java:642` + 730-741). The fix simply removes the asymmetric upstream reject in the tree path; the final serialization step was already permissive.
5. **`JsonPrimitive(Number)` storage** — UNCHANGED. The put() path at JsonTreeWriter:80-97 stores the JsonElement without re-validating.
6. **Lenient mode** — UNCHANGED. The `isLenient()` short-circuit fires first.

Subclass subtlety (minor, NOT a regression): the patch uses `instanceof BigDecimal` (matches subclasses); `JsonWriter.alwaysCreatesValidJsonNumber` uses `c == BigDecimal.class` (exact class only). So a malformed `BigDecimal` subclass with a broken `toString()` would skip the doubleValue oracle in JsonTreeWriter but would still be caught downstream by JsonWriter's `VALID_JSON_NUMBER_PATTERN` check at flush time. Net effect: the malformed subclass is still rejected, just at flush rather than at tree-build. Acceptable.

Negative-space check (does the fix narrow rejection that should still happen?): NO. A BigDecimal/BigInteger by definition cannot represent NaN/Infinity — the values they represent are mathematically finite, and the doubleValue() result being infinite is an artifact of double's range, not the BigDecimal value. Removing the rejection for these two types removes only false-positive rejections.

### Per-PR verdict — #3035: **SHIP**

---

## PR #3036 — MapTypeAdapterFactory duplicate-key write-side rejection

| Check | Result | Evidence |
|---|---|---|
| Patch applies cleanly to `upstream/main@004e7a49` | YES | `git apply --check` exit 0. Imports hunk and two write-path hunks — line context matches current main. |
| Fix matches PR-body "Root cause" | YES | PR body: *"non-complex map serialization path iterates `map.entrySet()` and emits `out.name(String.valueOf(entry.getKey()))` without tracking what's been emitted (`MapTypeAdapterFactory.java:221-228`). The read path already enforces uniqueness."* — verified: read-path uniqueness check at lines 191-193 (array path) and 204-206 (object path) of current main; write-path emission with no tracking at lines 221-228 (matches cite). |
| Fix matches PR-body "Fix" description | YES | PR body: *"both write paths (non-complex and complex-array-fallback) now track emitted names in a local `HashSet<String>` and throw `JsonSyntaxException(\"duplicate key: \" + name)` on the second occurrence"* — patch does exactly this in both the `!complexMapKeySerialization` branch and the `hasComplexKeys==false` fallback inside the `complexMapKeySerialization=true` branch. Line cite ":222-228 and :259-266" is approximately right (current main: 221-229 + 252-259; minor cite drift, region accurate). |
| Regression on other gson surfaces | SEE BELOW — one narrow corner case worth flagging | Surface boundary clean; one subtle interaction with `serializeNulls=false`. |

### Regression analysis — BUG-002

Surfaces examined:

1. **Complex-key array path (`hasComplexKeys=true`, lines 242-250)** — UNCHANGED. No new dup-check added there. Correct: array path emits `[key, value]` tuples; JSON-object-member-uniqueness contract doesn't apply.
2. **Read path (lines 175-212)** — UNCHANGED.
3. **Non-complex object path (`!complexMapKeySerialization`)** — NEW dup-check. Behavioral change: maps with key-stringify-collisions now throw `JsonSyntaxException` instead of silently emitting duplicate JSON member names.
4. **Complex-key object fallback (`hasComplexKeys=false` inside the `complexMapKeySerialization=true` branch)** — NEW dup-check. Same semantic change, applied symmetrically.
5. **`Map<String, V>` typical case (distinct equal-by-equals String keys)** — UNCHANGED. Distinct keys with same `String.valueOf` cannot coexist in a normal Map; the HashSet.add always succeeds.
6. **Thread safety** — NOT AFFECTED. HashSet is method-local.
7. **Performance** — One HashSet allocation + N hashCode/equals calls per map serialization. Negligible.
8. **Exception type contract** — `JsonSyntaxException extends JsonParseException extends RuntimeException`. Thrown from `write(...)` which is declared `throws IOException`. A caller catching only `IOException` won't catch it. This matches the existing read-side which throws `JsonSyntaxException` from the same factory class — symmetric and consistent.

**Narrow regression — worth flagging as MINOR CONCERN, not blocking**:

Interaction with `JsonWriter.setSerializeNulls(false)` (default). When `serializeNulls=false`, `JsonWriter.nullValue()` *drops* the most recently buffered (deferred) name without ever emitting it. Consider a `Map<Object, V>` with two distinct keys whose `toString()` collide (call both result "k"), where the first key's value is null:

- Pre-fix: `out.name("k")` buffers the name; `valueTypeAdapter.write(null)` calls `nullValue()`, which drops the deferred "k" (no emission). Then `out.name("k")` for the second entry, value emitted. Final JSON: `{"k":"<v2>"}` — VALID single-occurrence JSON.
- Post-fix: `emittedNames.add("k")` returns true; `out.name("k")`; null dropped. Second iteration: `emittedNames.add("k")` returns false → `throw JsonSyntaxException("duplicate key: k")`. **Previously-valid output now throws.**

Triggering this requires (a) non-String key type whose `toString()` collides for two distinct entries, (b) one of the affected entries has a null value, (c) `serializeNulls=false` (the default). It is genuinely narrow but is a real behavior change the PR body does not call out. The cleaner formulation would track only post-emission names (e.g., by checking what JsonWriter actually committed), but that requires JsonWriter API changes — disproportionate to the bug.

Assessment: this corner is so narrow that the practical-correctness gain of the fix outweighs the risk. The PR body's "backwards compatibility note" already acknowledges *"Code that intentionally relied on the silent duplicate emission would break"*; this corner-case is in the same spirit. Recommend the maintainers note it in review but I would not block the merge on it.

Negative-space check (does the fix over-reject?): The fix throws on the SECOND occurrence regardless of whether the values are equal. So `Map<NumberKey1=1, "v">` + `Map<NumberKey2=1, "v">` (same key by toString, same value) now also throws — even though semantically the map collapses to one entry. Pre-fix: silent dup `{"1":"v","1":"v"}` — invalid JSON. Post-fix: throws. Correct in spirit; the user should fix the map.

### Per-PR verdict — #3036: **SHIP** (with one narrow caveat noted above; not a blocker)

---

## Cross-PR interaction

The two patches touch completely disjoint files (`JsonTreeWriter.java` vs `MapTypeAdapterFactory.java`). I verified they stack cleanly: applied 001, then `git apply --check` of 002 returned exit 0.

One conceptual interaction worth noting:

- The BUG-001 fix makes `JsonTreeWriter.value(Number)` accept finite BigDecimal/BigInteger keys.
- The BUG-002 fix introduces dup-key rejection on the write path.

Composed scenario: `Map<BigDecimal, String>` with two distinct BigDecimal keys whose `toString()` collide (e.g., `new BigDecimal("1E400")` and `new BigDecimal("1E400")` — but those are `.equals()` and can't both be in a normal map). A more plausible case: `Map<Number, String>` containing `new BigDecimal("1")` and `Integer.valueOf(1)` — distinct keys (different classes), `String.valueOf` is "1" for both. Post-both-fixes: the BigDecimal goes through `value(Number)` and is accepted (BUG-001 fix); then on the *next* iteration, the Integer's name "1" collides → `JsonSyntaxException` (BUG-002 fix). This is correct end-to-end: the BigDecimal/BigInteger value isn't rejected for its magnitude (BUG-001 win), and the genuinely-duplicate JSON name is caught at the write boundary (BUG-002 win). No bad interaction.

Note: in the `complexMapKeySerialization=true` + non-complex-key path, the keys go through `keyTypeAdapter.toJsonTree(...)` first, which routes through JsonTreeWriter. BUG-001's relaxation means a BigDecimal key with magnitude >= 1E309 (overflows double) is now tree-buildable; previously it would have thrown IllegalArgumentException at `keyTypeAdapter.toJsonTree`. This actually *enables* a previously-impossible BigDecimal-key-with-extreme-magnitude write path for complex-map-key serialization — net positive, no contract change.

---

## Other observations

- PR #3035 cites file-line ranges (`JsonWriter.java:730-741`, `internal/bind/JsonTreeWriter.java:218-226`) — both verified accurate against current `upstream/main`.
- PR #3036 cites `MapTypeAdapterFactory.java:191-193,204-206` (read-side) and `:221-228` / `:259-266` (write-side) — read-side cites exact; write-side cites have ~1-line drift (current main: 221-229 + 252-259). Not a correctness issue.
- Both PRs reference [#3006](https://github.com/google/gson/pull/3006) as a related precedent and frame themselves as parallel-implementation hazard fixes. The framing is accurate.
- Both regression-test patches (`BUG-00{1,2}-regression-test.patch`) are independent of the fix patches and demonstrate red→green behavior at the asserted contract. Test for BUG-002 is permissive (accepts either dup-rejection-via-exception or dedup-via-output) — good engineering hygiene.

---

```
VERDICT: SHIP
```
