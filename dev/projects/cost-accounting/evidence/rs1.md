# RS1 — independent contract review of `cost-accounting` `CA-1a.0`

**Verdict: `HOLD`** — one blocking finding (`F1`). Criteria **1, 2 and 5 pass**; criterion **3 fails** the "fixtures exist for `CE` to share" sub-condition and criterion **4 fails** the "no overlap/gap ambiguity" sub-condition. The patch is structurally sound — 35/35 tests pass, the v1 freeze holds against the live implementation, no leased file is touched, and the built wheel ships the template — but the identity join the card claims to own provably does not hold, and the append-only pricing lint enforces a different ordering than the selector uses.

**Candidate:** `banodoco/otto` `main@d7efab390dd3f0f65876580b94052013019b3eba` (`d7efab39`).
**CA-1a.0 reviewed:** [PR #868](https://github.com/banodoco/otto/pull/868), commit `7085b76` (`7085b76510d9439ab4436db608b17c3610d45e23`, 6 files, no leased surface).
**Stop / allowance:** `scripts/review-stops.toml` → `"cost-accounting" = { stops = ["RS1", "R1", "RS2", "R2"], routes = ["S", "S", "S", "S"], counters = false }` (policy amendment [#988](https://github.com/banodoco/otto/pull/988)); this is the mandatory read-only contract review the owner's [2026-12-27 aggressive-throughput ruling](https://github.com/banodoco/otto/issues/174) reordered to review `CA-1a.0` **alone**, breaking the `CA-1a.0 ↔ RS1` deadlock.
**Board:** [#863](https://github.com/banodoco/otto/issues/863).
**Read-only:** local Phase 1 only — no AWS call, no billing, no GitHub write, no repo edit. Reviewed against `dev/projects/cost-accounting/tasks.md:19-21`, `chunks/CA-1a.md`, `plan.md`, `inputs.md`, and the consumers/peers it must stay compatible with: `otto/usage.py` (HB-5 v1, `invocation_id` at `usage.py:37`), `otto/config.py`, `otto/hosts/session_index.py`, and the CE identity contract `otto/executor_manifest.py`. `tests/accounting/test_schema.py` is the only suite run.

**Gate:** `CA-1a` (and every later card) **stays gated** until the blocking findings below are closed and a re-check of the frozen contract returns `ACCEPT`. A `HOLD` requires remediation before progression; this stop is not `[x]`.

---

## Findings

### F1 [blocking] — the canonical `invocation_id` is not the identity the executor receipt emits, and no fixture is exposed for `CE` to share

`tasks.md:19` states the card "**owns the canonical `invocation_id` origin-lineage
semantics** … and exposes **canonical identity fixtures to `CE`** so the executor
receipt and the release gate **share one identity**". Neither half holds at the
value level:

* `otto/accounting/schema.py:161-175` —
  `canonical_invocation_id(root_session_id, entry_id, session_timestamp)`
  `= sha256(canonical_json({"root_session_id","entry_id","session_timestamp"}))`.
* `otto/executor_manifest.py:812-834` (CE, commit `8a59a826`, 63 s *after*
  `7085b76` and not an ancestor of it) —
  `canonical_invocation_id(pack_id, root_session_id, entry_id, timestamp)`
  `= "inv-" + sha256(canonical_json({"pack_id","root_session_id","entry_id","timestamp"}))`.

Measured for the same origin-lineage triple `root-1 / entry-1 / 2026-12-01T00:00:00Z`:

```
CA-1a.0 schema.canonical_invocation_id    : eb9f6853bec7ba26313c02758ebf83ad7cccf965a8159bd1d63a51114773d24e
CE executor_manifest.canonical_invocation_id: inv-da2b25aa3ddb91d8c9c1d16fb5b054674e508a1cec48e0563916b332700383d5
equal? False
```

The payloads differ in three ways at once — the key name (`session_timestamp` vs
`timestamp`), the extra `pack_id` salt, and the `inv-` prefix — so neither id can be
recomputed from the other without the pack id. The cards that rely on the join are
`dev/projects/cost-accounting/tasks.md:29` (`CA-4a`: "the envelope identity joins
`CA-1a.0`'s canonical `invocation_id`"), `dev/projects/pluggable-cli-executors/tasks.md:16`
(`CE-2` "Emits the canonical `invocation_id`") and `…/pluggable-cli-executors/inputs.md:12`
("`CA-1a.0` owns its origin lineage"), and `…/pluggable-cli-executors/evidence/rs1.md`
never mentions the identity at all, so it was not reconciled on the CE side either.

Second half: the patch exposes **no fixture artifact**. The only fixtures are inline
in a test module (`tests/accounting/test_schema.py:24-33` (`V1_FIXTURE_LINE` + its recorded
SHA-256), `:49-61` (`v2_row()`)), and `otto/accounting/__init__.py:6-9` documents only
`schema.py`. There is nothing a sibling lane can import as "the canonical identity
fixture".

*Proposed disposition.* Publish the identity once and record the reconciliation in
`dev/projects/cost-accounting/inputs.md` (RS1's own proof line) before `CA-1a`/`CA-2`
start: either have `otto/executor_manifest.py` import
`otto.accounting.schema.canonical_invocation_id` and namespace it, or export the
shared fixture from `otto/accounting/` and point `CE-1`/`CE-2` at it. Mitigating
fact: `7085b76` landed 63 s *before* CE's contract commit, so the closure may
legitimately be a recorded reconciliation plus a one-line import rather than a
rewrite of this patch — but it must be closed, because `CA-1a` (behind this stop)
wires the leased consumers to this id and `CA-2` dedupes on it.

### F2 [non-blocking] — the pricing lint orders and de-duplicates `effective_from` as raw strings, but `rate_for` selects by parsed datetime

`schema.py:696-700` validates ordering and uniqueness on the *strings*
(`moments = [entry.effective_from …]`), while `rate_for` (`schema.py:584-604`)
selects `eligible[-1]` on the parsed, tz-normalised `RateEntry.effective_at`
(`schema.py:554-558`). Two consequences, both reproduced:

* **Chronologically-reversed document accepted.** Entries
  `2025-12-31T20:00:00-05:00` (= `2026-01-01T01:00Z`, `input: 1.0`) then
  `2026-01-01T00:00:00Z` (`input: 9.0`) are string-ascending so the lint passes, yet
  they are chronologically descending; `rate_for("m", at="2026-06-01T00:00:00Z")`
  returns `{'input': 9.0}` — **not** the latest effective entry.
* **One instant, two spellings, both accepted.** `2026-01-01` and
  `2026-01-01T00:00:00Z` are the same instant (`fromisoformat` agrees), so the
  "duplicate `effective_from`" check does not fire; which entry is "in force"
  depends on document order.

This is exactly the "overlap/gap ambiguity" criterion 4 asks about, in a money path,
and it fails silently. The exact-duplicate case *is* refused, and the seeded
template/`seed_pricing` always emit the `…Z` form, so the seeded path is safe.

*Proposed disposition.* Compare parsed instants in both checks.

```suggestion
        moments = [entry.effective_at for entry in parsed]
        if moments != sorted(moments):
            raise PricingError(f"models.{model}: entries must be ordered by effective_from")
        if len(set(moments)) != len(moments):
            raise PricingError(f"models.{model}: duplicate effective_from entry")
```

### F3 [non-blocking] — `make_v2_row` silently discards unknown fields, so the write path is not closed while the read path is

`schema.py:358-374` forwards the caller's `**fields` straight to `_normalise_v2`
(`schema.py:328-356`), which reads only known names through `.get()` and never calls
`_closed`. Reproduced: `make_v2_row(…, job_id="j-1")`, `…, projet="typo"`,
`…, cost_usd=1.5` all succeed with the extra key absent from the returned row, while
`validate_v2_row` on the same stored row refuses `job_id`
(`v2 leaf row: unknown field(s): job_id`, via `_closed` at `schema.py:257-266`,
called at `schema.py:319`). The v1 sibling is closed on both paths: `usage.make_record`
rejects an unknown keyword with `TypeError`, and `usage.validate_record` refuses
unknown fields.

A typo of a *required* field still fails closed (the required field goes missing), so
the exposure is extra/optional fields — e.g. a `job_id` a `CA-4b`-aware caller adds
believing it is stored — being dropped without a word. This is the one place the
module's stated closed-schema invariant is not enforced.

*Proposed disposition.* Refuse unknown keys before normalising.

```suggestion
    unknown = sorted(set(fields) - set(V2_LEAF_EVENT_FIELDS) - {"invocation_id"})
    if unknown:
        raise SchemaError(f"v2 leaf row: unknown field(s): {', '.join(unknown)}")
    identity = {name: fields.get(name) for name in V2_IDENTITY_FIELDS}
```

### F4 [non-blocking] — the "fail-closed" reader accepts anchors, aliases and tags as opaque scalars, contrary to its documented refusal set

`schema.py:403-408` documents the subset as refusing "tabs, duplicate keys,
inconsistent indentation, inline flow collections (`[a, b]` / `{a: b}`), **anchors,
aliases** and multi-line scalars", but `_scalar` (`schema.py:410-437`) has no
`&`/`*`/`!` branch. Reproduced:

```
parse_pricing_yaml('… effective_from: &a "2026-01-01T00:00:00Z" … rates:\n input: *a')
  -> {'effective_from': '&a "2026-01-01T00:00:00Z"', 'rates': {'input': '*a'}}
parse_pricing_yaml('schema: !!int 1\n')  -> {'schema': '!!int 1'}
```

Practical exposure is limited because the schema layer re-validates values
(`_timestamp`/`_amount` reject `*a` and `&a "…"`), so the poison values are refused —
the residual risk is a leading-`&`/`*` string landing in a field that is only
length/shape-checked, e.g. the `unpriced` reason. The delivered contract (the
documented refusal set) and the behaviour disagree.

*Proposed disposition.* Refuse a leading `&`, `*` or `!` in `_scalar`, or correct the
documented subset.

### F5 [non-blocking] — non-finite floats are accepted as rates on the mapping path

`schema.py:230-237` (`_amount`) rejects `bool` and `< 0` but not `nan`/`inf`.
`validate_pricing({"schema": 1, "models": {"m": [{"effective_from":
"2026-01-01T00:00:00Z", "basis": "per_token", "rates": {"input": float("nan")}}]}})`
returns `{'input': nan}` (and `inf` likewise). Reachable through
`load_pricing(mapping)` / `validate_pricing(mapping)` / `check_no_past_edits(previous,
current)` — i.e. the in-Python path `seed_pricing` output and `CA-5`'s engine use.
The YAML-text path cannot produce these (the float regex at `schema.py:432-433`
requires digits), so this is a hardening gap rather than a live defect, but "unknown
is never zero" does not cover "not a number".

*Proposed disposition.* Reject non-finite amounts in `_amount`.

### F6 [non-blocking] — the card's own negative-test checklist is only partly pinned

* `tests/accounting/test_schema.py:113-116` asserts only that two copies share one
  identity; **nothing pins "distinct attempts stay distinct"** (a different `entry_id`
  or `session_timestamp` must yield a different `invocation_id`). CE's own suite does
  pin it (`tests/test_executor_manifest.py:366-377`); the CA-1a.0 suite is the card's
  designated proof file, and this is the one checklist line it misses.
* `tests/accounting/test_schema.py:135-140` (`test_observed_at_defaults_to_now_when_omitted`)
  asserts only `assertIn("observed_at", rebuilt)`; it cannot distinguish a real
  default from a copied value, so it would not fail if `make_v2_row` stopped
  defaulting.
* The packaging registration this patch adds (`pyproject.toml:20,36-38`) is not
  exercised by the card's proof file. I built a wheel and confirmed the template does
  ship (see commands), so there is no defect — only no in-card proof, unlike the
  sibling card's wheel test (`tests/test_c7b_software_adoption.py:76-99`).

*Proposed disposition.* Add the distinct-attempts assertion and tighten the
`observed_at` assertion; add the wheel assertion if the packaging claim is to be
proved inside this card.

---

## Criteria 1–5

| # | Criterion | Verdict | Evidence |
| --- | --- | --- | --- |
| 1 | v2 leaf-usage schema: complete, closed, versioned, unambiguous | **PASS** (`F3` noted) | Field sets (`schema.py:79-86`) match `chunks/CA-1a.md`'s list (token detail, placement, identity triple) and extend the frozen v1 set; `_closed` (`:257-266`) + `validate_v2_row` (`:314-326`) refuse unknown keys — `job_id` refused (adversarial F); unknown token keys refused (`_tokens` `:239-248`); `detect_schema` (`:377-385`) refuses `None/0/3/True/"1"`; `read_row` (`:387-393`) refuses both cross-version directions. The only unclosed surface is the builder (`F3`). |
| 2 | HB-5 v1 byte-freeze provably unchanged, with a pinning test | **PASS** | `git show --stat 7085b76` lists 6 files; `otto/usage.py` (`invocation_id` at `:37`), `otto/config.py` and `otto/hosts/session_index.py` are **not** among them. `tests/accounting/test_schema.py:24-33` pins the exact stored line and its SHA-256 (`ab119ae8…`) rebuilt through the **live** `usage.make_record`, and `:77-84` pins every v1 field set/token key/basis to `usage.*`. 35/35 tests pass, including the tampered-row refusal. Freeze rests on one fixture row plus field-set equality — adequate for the serialisation contract. |
| 3 | Origin-lineage canonical `invocation_id` | **FAIL** | *Passes:* distinct from `job_id` — a v2 row has no such field and one is refused (adversarial F); same-attempt replay dedupes and copies/forks collapse (`lineage_key` `:177-184`, test `:113-116`); empty/blank/`None` lineage fails closed (adversarial D); whitespace-padded identity normalises to the same id (adversarial E). *Fails:* "fixtures exist for `CE` to share" — no fixture artifact is exposed and the concurrently landed CE function computes a **different digest** for the same triple (`F1`). |
| 4 | Three-basis pricing with `effective…` dating: no overlap/gap ambiguity, fails closed, no real credentials | **FAIL** | *Passes:* the three bases with closed rate sets (`:98-110`), `capacity_endpoint` requires `idle_capacity_usd` and `host_interval` requires `hour_usd` (`_rate_payload` `:606-627`); missing price fails closed (`rate_for` `:584-604` raises for an unknown model and for no-eligible-entry); append-only lint (`check_no_past_edits` `:720-747`) refuses past edits and dropped past entries; `unpriced: <reason>` is first-class and never `$0` (`_entry` `:629-642`, `seed_pricing` `:749-763`); scan of `pricing.template.yaml` for 12-digit runs, `arn:`, `AKIA/ASIA`, `ghp_`, `sk-`, account ids, passwords and secrets returned **none**; the template covers this workspace's `dev/model-routing.yaml` **10/10** (all aliases named). *Fails:* no overlap/gap ambiguity — `F2`. *Note (not a defect):* `pricing.template.yaml:52` carries a real EC2 instance id in a comment (`i-0dca88d476ef46dfc`); it is already public throughout `dev/projects/**` and is neither a credential nor an account id, but it does now ship inside the installed package (`otto.accounting = ["*.yaml"]`). The broader id list in `chunks/CA-1a.md` (`grok`, `Kimi`, `Qwen`, `Asari`, `…-1017`) is re-scoped to `CA-5` by `chunks/CA-5.md:24`. |
| 5 | Privacy defaults; no leased surface touched | **PASS** | `git show --stat 7085b76` = `otto/accounting/{__init__,schema}.py`, `otto/accounting/pricing.template.yaml`, `pyproject.toml`, `tests/accounting/{__init__,test_schema}.py` — none of `otto/config.py`, `otto/usage.py`, `otto/hosts/session_index.py` (checked individually per file). `schema.py` imports stdlib only (`dataclasses`, `datetime`, `hashlib`, `json`, `re`, `typing`; `:30-37`) and performs no I/O; the template is inert until copied (`pricing.template.yaml:3-5`) and carries no credentials or account ids. Nothing sensitive is persisted by default: the patch writes no store, and the only file read is the source-tree template. |

---

## Adversarial inputs tried (5+, all run against the schema in a throwaway worktree)

| # | Input | Result |
| --- | --- | --- |
| A | Mixed-offset `effective_from` that is string-ascending but chronologically descending | **ACCEPTED**, and `rate_for` returned the non-latest entry (`{'input': 9.0}`) — `F2` |
| B | Same instant spelled two ways (`2026-01-01` / `2026-01-01T00:00:00Z`) | **ACCEPTED** as two entries; winner = document order — `F2` |
| C | Exactly-identical `effective_from` twice | **REFUSED** (`duplicate effective_from entry`) — correct |
| D | v2 lineage `""`, `"   "`, `None` on each identity field | **REFUSED** in all 7 cases — correct |
| E | Whitespace-padded identity (`" root-1 "`) | **ACCEPTED** with the same id as the unpadded triple — correct (normalisation is consistent) |
| F | v2 row carrying `job_id` | **REFUSED** by the reader (`unknown field(s): job_id`) — identity is distinct from `job_id`, and the agent-facing schema is closed |
| G | `per_token` rates `{reasoning: 1.0}`; `unpriced:` plus a stray `basis` | Accepted (reasoning is documented as a recorded split, never a second charge); the stray `basis` is silently dropped on an `unpriced` entry — cosmetic |
| H | `nan` / `inf` rate via a mapping document | **ACCEPTED** (`{'input': nan}`) — `F5` |
| I | `tokens.input` as float / bool / negative / string | **REFUSED** in all four cases — correct |
| J | Bare value containing ` # ` (`unpriced: pending # not confirmed`) | Truncated to `pending`; a *quoted* value in the same position raises "unterminated string" — inconsistent, benign (reason text only) |
| K | YAML anchor + alias, and a `!!int` tag | **ACCEPTED** as literal scalars, contrary to the documented refusal set — `F4` |

---

## Commands run

```
$ git show --stat 7085b76
6 files changed, 1229 insertions(+), 1 deletion(-)   # otto/accounting/{__init__,schema}.py,
                                                     # pricing.template.yaml, pyproject.toml,
                                                     # tests/accounting/{__init__,test_schema}.py
$ for f in otto/config.py otto/usage.py otto/hosts/session_index.py; do git show 7085b76 --name-only --format="" | grep -qx "$f" ...
otto/config.py: unchanged    otto/usage.py: unchanged    otto/hosts/session_index.py: unchanged
$ python3 -m unittest tests.accounting.test_schema -v
Ran 35 tests in 0.007s
OK
$ python3 /tmp/adv/adv.py     # adversarial A–K
A ACCEPTED wrong-rate; B ACCEPTED same-instant; C/D/F/I REFUSED; H nan ACCEPTED; K anchors ACCEPTED
$ python3 /tmp/adv/adv2.py    # builder vs reader
make_v2_row(job_id=…) -> ACCEPTED, key dropped; validate_v2_row(same row) -> REFUSED;
usage.make_record(bogus=1) -> TypeError (v1 is closed on both paths)
$ python3 -c "…build wheel from a staged copy…"
accounting entries in wheel: otto/accounting/__init__.py, otto/accounting/pricing.template.yaml, otto/accounting/schema.py
$ python3 -c "…CA-1a.0 vs CE canonical id…"
equal? False
$ grep -nEi "arn:|AKIA|ASIA|ghp_|sk-|account[_ -]?id|acct|password|secret|credential" otto/accounting/pricing.template.yaml
none
```

## Route and provenance

Route: **read-only independent contract review** (the `RS1` stop's declared route `S`, `review — read-only independent route`), run as a reviewer subagent with no repository writes. Model family: **DeepSeek-V4.1** (`modal-deepseek-nf/deepseek-ai/DeepSeek-V4.1-1216`). Deviations, disclosed: the review was local Phase 1 only; all adversarial probes were authored under `/tmp` (none in the repository), and no repository file was modified by the verification.

## Limits

Read-only and local: no AWS, billing API or GitHub write was performed or authorized;
`tests/accounting/test_schema.py` is the only suite run (35 tests, all green) and no
other repo test was executed. Findings rest on `origin/main` at `d7efab39` and on
`otto/executor_manifest.py` as it stands there; the F1 disposition deliberately
allows the reconciliation to be recorded rather than coded, since `7085b76` predates
CE's `8a59a826` by 63 s.

**Disposition of this stop.** `HOLD` — `CA-1a.0` is not `ACCEPT`ed. `CA-1a` stays gated until `F1` (blocking) is closed and a re-check of the frozen contract returns `ACCEPT`; `F2`–`F6` are carried as recorded non-blocking findings for the card owner.
