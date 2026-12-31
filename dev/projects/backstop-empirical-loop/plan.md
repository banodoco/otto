# Backstop empirical loop

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-backstop-empirical-loop; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** Backstop empirical loop

**Goal:**
- **Make the backstop's observation behave like evidence, on five horizons.** Mr. Backstop already observes running lanes and already diagnoses what it sees; what is missing is the loop that turns an observation into a recorded `SYSTEM-FINDING`, a `REMEDY` with an owner, and a `VERDICT` read on the revision that actually deployed it. This pack ships that loop at the horizons the role already works at — **3h, 6h, 12h, 24h and 7d** — so a stall is answered in hours and a pattern is answered in days, and nothing is closed on a holder's own word.
- **One home documents the whole loop, and every workstream links to it.** `docs/self-improving-loop.md` states the five horizons, who acts at each, what evidence each leaves and what closes a finding, and it is cross-linked from `docs/pulse.md`, `README.md`, `dev/technical-philosophy.md` §4A and `guidance/roles/mr-backstop.md`, so a reader who arrives from any of the four lands on one account rather than four partial ones.
- **The record is semantic; the snapshot is thin and immutable.** `peteromallet/otto-hub#37` carries `SYSTEM-FINDING → REMEDY → VERDICT` (with the optional `evidence_ref`, `baseline` and `deployed_at` fields that make a verdict checkable). Beside it, and derived from it, a private S3 object per slot per day (`backstop/v1/YYYY/MM/DD/<slot>.json`) holds only allowlisted numeric and reference fields, is capped at **3072 bytes**, is created conditionally (`IfNoneMatch: "*"`) and read back by `SHA256`, is never rewritten in place, and expires after 90 days.
- **Authority stays split, and no observer grades itself.** Mr. Backstop is the **Observer, Diagnostician and Auditor**; the **Chairman** is the single deployer for shared machinery (Otto core adoption, `otto-controller`, the AWS Lambdas and fleet pins); release and lane leads and the Behaviour Improver keep their own local domain fixes. A finding is re-checked by someone who did not write the remedy: the `VERDICT` is judged read-only by a fresh Astra `:high` that is none of the `builder`, `adopter`, `requester` or `facts_gatherer`, and is published by the authorized Backstop publisher, never by the judge.
- **The loop is bounded, and it ends by itself.** Six permanent anti-bloat rules cap what the loop may add: at most **eight** active allowlisted thresholds (a ninth is refused), each bound to a decision it changes, and a **history-derived four-Monday sunset** that retires any signal or metric that changed no decision on four consecutive Mondays. The weekly synthesis itself stays; unused metrics retire. Two Monday ratios — repeated attempts on unchanged work and exceptional human rescues — are the only numbers the snapshot keeps besides the counts they are computed from.

**Status:** active

**Owner:** `chairman`, the **System Lead and single deployer** for shared machinery (Otto core adoption, `otto-controller`, the AWS Lambdas and fleet pins), on the owner's activation of this pack; **Mr. Backstop** holds the observation, diagnosis and audit duties across the five horizons, and release, lane and Behaviour Improver holders keep their own local domain fixes.

**Estimate:** TBD — **five cards** (`BL-1`, `BL-2`, `BL-3`, `BL-4`, `BL-5`) plus **one review stop** (`RS1`) and **one conditional challenge** on the 7-day lens (`T`, Opus 5.6 `:high`, uncounted — fired only on a real structural recommendation or an evidence contradiction or low-confidence split). `BL-1`, `BL-2` and `BL-3` are independent and small enough to run in parallel under their own owners; `BL-4` and `BL-5` are the serial tail, because a schedule that cannot run is not evidence and a canary on an unregistered schedule proves nothing. These are planning estimates, not measured elapsed work.

**Waiting on:** nothing running is blocked. The pack is **activated by its own registration**: [`scripts/review-stops.toml`](../../../scripts/review-stops.toml) declares its one read-only `RS1` stop in [`otto#1311`](https://github.com/banodoco/otto/pull/1311), **ahead of these records**, which is what lets this pack exist at all without a second authority. Before `BL-5` can run, `BL-4` must have landed a live `backstop-24h` schedule on `otto-controller` and the private prefix must exist; the owner's GO, the exact base, the fleet pin and the three decisions are recorded in [inputs.md](inputs.md#run-start). `RS1` round 1 returned `HOLD` on the first heads of `banodoco/otto#1313` and `peteromallet/otto-hub#40`; both stay drafts until the same stop re-verifies `ACCEPT`, and `BL-4` does not start before then.

## Outcome and scope

The loop has five horizons, three artifacts and one deliberate subtraction, and the pack is the smallest set of changes that lands them.

### The five horizons

| Horizon | Multiple | Who acts | What is left behind |
| --- | --- | --- | --- |
| `3h` | `1×` | Mr. Backstop, observer (`backstop-report`) | an owner report: what moved, what is silent, what is stuck. **Observe and report only — zero board writes.** |
| `6h` | `2×` | Mr. Backstop (`reliability-audit` + `backstop-system-fix`) | an unblocking deep dive from raw evidence first; a `SYSTEM-FINDING` naming the system, not the session, and one corrective request to the accountable owner |
| `12h` | `4×` | Mr. Backstop (`backstop-throughput`) | a speed and cycle-time audit of moving lanes; a `SYSTEM-FINDING`, and bounded engineering only after the custody check clears |
| `24h` | `8×` | a Neon manager, a DeepSeek unfiltered raw-facts gatherer and a fresh independent Astra `:high` judge; the authorized Backstop publisher posts | one `VERDICT` per mature `REMEDY` (`now >= verify_after`), one outside-in blindspot sample (an unflagged miss goes to `6h`, no competing remedy), and a meta-finding only on recurrence (≥2 distinct findings or ≥2 reopened remedies) |
| `7d` | `56×`, Monday | the same daily pass, then a zoomed-out synthesis | at most **one** structural recommendation (delete, replace, or add one abstraction) or an explicit "no structural change", over the accumulated board records and weekly snapshots |

**The four board verdicts, and nothing else.** A `VERDICT` is `CONFIRMED-CLOSED`, `REOPEN-NO-EFFECT`, `REOPEN-REGRESSION` or `INCONCLUSIVE-EXTEND`. `CONFIRMED-CLOSED` requires a complete baseline, coverage of the whole `[deployed_at, verify_after]` window, a trusted observation time, independent deployment proof and confirmed recovery; missing, stale, partial or future evidence can never close a finding. `REOPEN-NO-EFFECT` and `REOPEN-REGRESSION` return the same finding (same `finding_id`, same generation) to its accountable owner for a changed next attempt. `INCONCLUSIVE-EXTEND` extends `verify_after` **once**, on the first attempt only; a second inconclusive verdict for the same remedy attempt is not extended again — it reopens and escalates to the accountable supervisor or owner. `WORKED`, `MISSED` and `UNKNOWN` are never board verdicts; `UNKNOWN` names only missing or unread coverage inside the evidence.

**One conditional challenge.** A fresh Opus 5.6 `:high` challenge (`T`) fires only when the Monday synthesis proposes a real structural recommendation, or when the `24h` or `7d` evidence surfaces a contradiction or a low-confidence split. It consumes no round, grants no launch, and its absence is not a failure.

The horizons are read together, never separately: a finding with no `VERDICT` is `open`, and a verdict whose revision is not the deployed one is `unverified`.

### Authority, and why the split is load-bearing

- **Mr. Backstop never deploys.** Observation, diagnosis and audit are one role's job at 3h, 6h, 12h, 24h and 7d, and grading one's own remedy is exactly what the split prevents.
- **The Chairman deploys shared machinery** — Otto core adoption, `otto-controller`, the AWS Lambdas and fleet pins — because one deployer for shared surfaces is what makes `deployed_at` mean one thing.
- **Release and lane leads, and the Behaviour Improver, keep their local domain fixes.** A finding that lands inside one lane's own surface is fixed by that lane's holder; the backstop verifies it and does not perform it. Local adoption is not shared deployment.
- **One accountable writer per record.** `SYSTEM-FINDING` is written by Mr. Backstop (`6h` or `12h`; the `24h` pass only a verified meta-finding after recurrence). `REMEDY` is written **after adoption** (`deployed_at`, `deployed_to`, `pr_or_commit`, `generation`) by the adopting owner — the Chairman for shared machinery, fleet and Otto core; the accountable Lead or Orchestrator for a local workspace fix, or Mr. Backstop recording an independently verified adoption receipt where that owner holds no Backstop Board write, naming the immutable `builder`, `adopter` and `requester`. `VERDICT` is judged read-only and published by the authorized Backstop publisher (Mr. Backstop's Neon orchestrator).

### The evidence layer, and its two homes

`#37` is the **semantic** home: a finding is a statement about the system with a remedy and a verdict attached, and it is readable by a person. The S3 object is the **numeric** home: one thin, immutable JSON snapshot per slot per day, derived from the record, carrying only allowlisted numeric and reference fields — so the trend line survives without the loop becoming a second, unbounded database. The snapshot keeps exactly **two ratios** (repeated attempts on unchanged work, and exceptional human rescues) and the counts behind them.

### What is deliberately not built

- **No second semantic store.** `#37` is the only place a finding, remedy and verdict live; the snapshot is derived and cannot be edited into a rival record.
- **No observer-deployer.** Nothing here gives Mr. Backstop a deploy path, and nothing gives the Chairman the audit pen.
- **No unbounded retention.** Private, allowlisted fields only, a 3072-byte cap per snapshot, a 90-day life, at most eight active thresholds, and a signal that changed no decision on four consecutive Mondays retires by itself.
- **No self-reported closure.** A remedy is closed by an independent verdict on the deployed revision, never by the holder's summary.

## Existing work and decision

The pack reuses what is already there and adds three artifacts.

- **The role and its cadences already exist.** `guidance/roles/mr-backstop.md` in Core and the Hub's `schedules/backstop-6h.md`, `schedules/chairman-6h-meta-audit.md` and `schedules/backstop-24h.md` state who observes and how often; `BL-2` adds the pickup conditions they were missing rather than restating them.
- **The pulse already reports custody and time.** `docs/pulse.md` is the live reading a person consults; `BL-1` links it to the loop instead of copying it.
- **The philosophical seam is approved as a target.** `dev/technical-philosophy.md` §4A states the Golden Path — one clock, durable effects, proof before closure, and no subsystem as its own sole witness — and `BL-1` extends §4A with the empirical loop that measures it.
- **The semantic record is specified, not shipped.** `peteromallet/otto-hub#37` carries the `SYSTEM-FINDING → REMEDY → VERDICT` body, and `BL-2` syncs the protocol and `BL-3` publishes it.
- **Routing and pin cadence are workspace-owned, and `BL-2` corrects two values in the Hub.** `peteromallet/otto-hub`'s `model-routing.yaml` gains the `backstop_judge` route (Neon manager, DeepSeek gatherer, independent Astra `:high` judge, conditional Opus 5.6 `:high` challenge) and its pin workflow tightens the Option C pin-bump cadence to **2h**, so an observation is not read against a pin the fleet left behind. Core's `dev/model-routing.yaml` is **not** edited: the routing policy has one home, the Hub.
- **The Hub already owns the workspace protocol.** `ORG-STRUCTURE.md` §4.3 is the section `BL-2` amends, and `otto-hub` is where `BL-3`'s publisher and its test live beside the records it writes.

**Decision and why this is the smallest sound approach.** Land the documentation, the protocol and the publisher independently (`BL-1`, `BL-2`, `BL-3`), read them once (`RS1`), then make the infrastructure real enough to run (`BL-4`) and prove it on three seeded remedies (`BL-5`). The alternatives were weighed and rejected in [inputs.md](inputs.md#planning-evidence): a **second evidence database** would compete with `#37` and make a trend line authoritative over the record; **running the Opus challenge on every verdict** would spend a conditional read where there is nothing to contest; a **backstop that deploys** would collapse observer and deployer and make `deployed_at` unverifiable; and **registering the schedule before the protocol exists** would produce a live loop whose findings nothing can label.

## Sequence and readiness

```text
BL-1 (X) Core guidance, docs/self-improving-loop.md, cross-links, agent test
BL-2 (N) Hub protocols, #37 sync, schedules, routing, 2h pin cadence
BL-3 (X) backstop_records.py publisher + immutable snapshot guard + tests
  └── RS1 (review) independent pre-activation read across BL-1...BL-3
        └── BL-4 (N) private S3 prefix, 90d lifecycle, scoped IAM, live schedule
              └── BL-5 (S) live canary on the 3 seeded #37 remedies + negatives
```

`BL-1`, `BL-2` and `BL-3` touch disjoint surfaces — Otto's documentation and agent test, the Hub's protocols and the workspace schedules, and the Hub's publisher with its test — and may run in parallel under their own owners. `RS1` reads all three as one artifact before anything is activated, because a publisher written against an unsynced protocol is the failure this order prevents. `BL-4` then makes the run real, and `BL-5` proves it end to end. Task details are in [tasks.md](tasks.md); recording this plan authorizes no card.

**Review route.** The single declared stop is `RS1`, route `review`, **one read-only round** on the frozen `BL-1`–`BL-3` artifact, registered in [`scripts/review-stops.toml`](../../../scripts/review-stops.toml) by [`otto#1311`](https://github.com/banodoco/otto/pull/1311), ahead of these records. The conditional `T` challenge consumes no round; it is not a stop and is not registered.

## Interfaces and handoff

**Consumes:**

- [`guidance/roles/mr-backstop.md`](../../../guidance/roles/mr-backstop.md) — the stewardship role the five horizons hang on.
- [`docs/pulse.md`](../../../docs/pulse.md) — the live reading the loop is measured beside.
- [`dev/technical-philosophy.md` §4A](../../technical-philosophy.md#4a-operational-accountability-the-golden-path-custody-verification--escalation) — the Golden Path invariants (`OA-1`…`OA-7`) the loop measures.
- [`peteromallet/otto-hub#37`](https://github.com/peteromallet/otto-hub/issues/37) — the `SYSTEM-FINDING → REMEDY → VERDICT` record and its optional fields.
- The Hub's `model-routing.yaml` (`backstop_judge`), `schedules/backstop-24h.md`, `schedules/backstop-6h.md`, `schedules/chairman-6h-meta-audit.md` and the live `otto-controller` schedule surface — the cadence and routing this pack corrects and registers against; none of them is a Core file.

**Produces:**

- `docs/self-improving-loop.md` — the one account of the five horizons, cross-linked from four readers.
- Synced Hub protocols (`ORG-STRUCTURE.md` §4.3, the `#37` body) and the corrected routing (`Astra :high`) and pin cadence (2h).
- `otto-hub` `scripts/backstop_records.py` with `tests/test_backstop_records.py` — the semantic publisher and the immutable-snapshot guard.
- A private `backstop/v1/` prefix with a 90-day lifecycle, a scoped publisher IAM role, and a live `backstop-24h` schedule on `otto-controller`.
- The canary evidence for three seeded remedies, with premature, duplicate and replay refusals.

## Completion

1. **Documentation (`BL-1`).** One page states the five horizons, their owners, their artifacts and their closures; `docs/pulse.md`, `README.md`, `dev/technical-philosophy.md` §4A and `guidance/roles/mr-backstop.md` each link to it; the catalogue and parity witnesses agree; and a fresh actor given only those links answers who acts at 24h and what closes a finding.
2. **Protocol and cadence (`BL-2`).** `ORG-STRUCTURE.md` §4.3 and the `#37` body state the same protocol; `backstop-24h.md` carries the Monday 7d lens; `backstop-6h`/`chairman-6h` state their pickup conditions; the Hub's `model-routing.yaml` routes the `backstop_judge` read to Astra `:high`; and the Option C pin-bump cadence reads 2h from the declaration.
3. **Publisher and guard (`BL-3`).** A finding publishes only when it is mature, carries lineage, is not graded by its builder, adopter, requester or gatherer and is not a duplicate, and only one of the four verdict outcomes is accepted; the snapshot is at most 3072 bytes, created conditionally and read back by `SHA256`, with a replay refused; the two Monday ratios are computed from counts; and the eight-threshold bound, the history-derived four-Monday sunset and the six anti-bloat rules are enforced, with the test file proving each refusal.
4. **Infrastructure and live schedule (`BL-4`).** The private prefix exists with its 90-day lifecycle, the publisher's IAM is scoped to it, and `otto-controller` carries a registered `backstop-24h` schedule whose slot writes one object.
5. **Live canary (`BL-5`).** The three seeded `#37` remedies pass end to end — the two Astrid remedies graded at the `2026-12-31 19:00Z` slot once mature, and the Otto remedy (`otto#1239`, adopted `2026-12-30T19:32:26Z`) graded only at or after `2026-12-31T19:32:26Z`, with the `19:00Z` slot as its premature negative: finding → remedy → deploy → verdict, with the Chairman's pickup recorded; a premature publication, a duplicate slot and a replayed snapshot are each refused; and a run without any of that reads `unproven`, not success.

**Limits of that proof.** The canary is bounded to three remedies on a reversible rollout, and it proves the loop, not the fleet: nothing here moves a consumer pin this pack does not own, and no card writes another holder's surface without that holder. The conditional `T` challenge grants no round and no launch.
