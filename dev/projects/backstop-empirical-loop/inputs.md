# Inputs — Backstop empirical loop

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision.** The backstop role, its cadences and the pulse already exist; the **empirical loop that connects them** does not. This pack is the smallest program that finishes it: one account of the five horizons (`3h`, `6h`, `12h`, `24h`, `7d`), one semantic record (`peteromallet/otto-hub#37`: `SYSTEM-FINDING → REMEDY → VERDICT`), one thin immutable snapshot per slot per day, one publisher with a guard, one live schedule, and one canary pass on three seeded remedies. Five cards (`BL-1`…`BL-5`) and **one declared review stop** (`RS1`) carry it. Nothing broader is claimed: the loop measures and routes work, it does not run lanes, and no card here moves a pin this pack does not own.

**Prior art (read at `banodoco/otto@main` and `peteromallet/otto-hub`, 30 December 2026).**

- **The role and the cadences are already declared.** `guidance/roles/mr-backstop.md` names the stewardship role; `dev/schedules/backstop-6h.md`, `dev/schedules/chairman-6h.md` and `dev/schedules/backstop-24h.md` name the observation points. What they do not state is **what each horizon leaves behind and what closes it**, and `BL-2` adds exactly that.
- **§4A already asks for this.** `dev/technical-philosophy.md` §4A states the Golden Path invariants — one clock, durable and reconcilable effects, proof before closure, and no subsystem as its own sole witness (`OA-4`…`OA-7`). An observation loop that closes on a holder's word would violate `OA-6` and `OA-7`, which is why the audit is a separate horizon from the fix.
- **The pulse already reports custody and time.** `docs/pulse.md` is the live reading; the loop is the record beside it, so `BL-1` **links** rather than copies, and no second rendering of a lane's state is created.
- **The semantic record is specified, not shipped.** `peteromallet/otto-hub#37` carries the `SYSTEM-FINDING → REMEDY → VERDICT` body with its optional `evidence_ref`, `baseline` and `deployed_at` fields; `ORG-STRUCTURE.md` §4.3 is the Hub section that must state the same protocol. `BL-2` syncs the two and `BL-3` publishes against them.
- **Routing and cadence are declared and are wrong in two places.** The super-hard 24h/7d read has no declared `:high` Astra route in `dev/model-routing.yaml`, and the Option C pin-bump cadence is looser than the observation interval it is read against — so an observation can be judged against a pin the fleet has already left behind. `BL-2` fixes both (Astra `:high`; 2h).
- **The Hub is the right home for the publisher.** `otto-hub` already owns the workspace-side records and schedules; `BL-3` puts `scripts/backstop_records.py` and `tests/test_backstop_records.py` beside them, so the guard and the record it guards ship together.
- **The AWS surface is owned and protected.** The private bucket, its lifecycle and the publisher role are infra changes, and the live schedule lives on `otto-controller`; both are the **Chairman's** deployment authority, which is why `BL-4` follows the review rather than preceding it.

**Approach.** Three independent artifacts first — the documentation (`BL-1`), the protocol and cadence (`BL-2`), the publisher and its guard (`BL-3`) — then one independent read of all three (`RS1`), then the infra and live schedule (`BL-4`), then a single end-to-end canary on three seeded remedies (`BL-5`). Each card proves its own falsifier, prefers subtraction to addition, and states what would make it read `unproven` rather than `done`.

**Challenge.** Four alternatives were weighed and rejected. **A second evidence database beside `#37`** would make a derived trend authoritative over the semantic record and give the loop two homes; the snapshot is instead derived, thin, allowlisted and expiring. **A 7d taste read on every finding** would spend a conditional read where there is no proposal to have an opinion about, so `T` is conditional on a real proposal and consumes no round. **A backstop that deploys its own remedies** would collapse observer and deployer and make `deployed_at` unverifiable, so the Chairman stays the single deployer of shared machinery and lane holders keep their local fixes. **Registering the live schedule before the protocol and publisher exist** would produce a running loop whose findings nothing can label — the exact ordering failure `RS1` is placed to catch.

**Taste / UX check.** Conditional and uncounted: **only on a real proposal**, one `T` read (Opus 5.6 `:high`) judges the 7-day lens output as a person would read it — whether the two Monday ratios and the anti-bloat rules say something a reader can act on, and whether the page reads as one loop rather than five reports. It consumes no round, grants no launch, and its absence is not a failure.

**Proof and limits.** Each card proves its own falsifier on a bounded window, and the boundary is one of **ownership, not of deployment**: nothing here publishes a package or moves a pin this pack does not own, and no card writes another holder's surface without that holder. `BL-3`'s refusals (immature finding, missing lineage, self-grading author, duplicate slot, unallowlisted field, seventh-Monday threshold) are proved by fixtures in `tests/test_backstop_records.py`; `BL-4`'s prefix, lifecycle, IAM and live schedule are real changes on a reversible rollout; `BL-5`'s canary is three real remedies on `2026-12-31 19:00Z`, with premature, duplicate and replay negatives. **Where the evidence is not produced, the honest outcome is `unproven`.**

**Review rounds:** One read-only route `review` stop — `RS1`, the independent pre-activation read of the frozen `BL-1`–`BL-3` artifact — **one round, uncounted**, registered in [`scripts/review-stops.toml`](../../../scripts/review-stops.toml) as `"backstop-empirical-loop" = { stops = ["RS1"], routes = ["review"], counters = false }` by the policy amendment [`otto#1311`](https://github.com/banodoco/otto/pull/1311), which lands **ahead of these records**. A `HOLD` requires remediation before progression, and no stop may be reset or replaced once consumed. The conditional `T` taste read is not a stop and consumes no round. Registration grants no run or spend.

**Run start.** Pending — no card is authorized by this record. Next: the holder named in [plan.md](plan.md) records the authorized scope, the actual base revision, the fleet pin the observations will be read against, and the review limits above.

## Owner decisions

- [ ] **BL-D1 — Activation, holder and order.** Options: **activate as recorded** — `BL-1`, `BL-2` and `BL-3` start in parallel under their own holders, `RS1` then reads the three as one artifact, and `BL-4`/`BL-5` run serially behind it (recommended: the three surfaces are disjoint and the review is the gate that makes activation meaningful), or hold the pack until the `24h` and `7d` reads have a settled routing entry, or run the cards serially under one holder. Recommendation: activate as recorded.
- [ ] **BL-D2 — The seven-day second opinion.** Options: keep the `T` read **conditional on a real proposal** and uncounted (recommended — a taste read with nothing to read is ceremony), or attach it to every seven-day verdict, or drop it. Recommendation: conditional and uncounted.
- [ ] **BL-D3 — Benchmark and retreat.** Options: read the loop against the **two Monday ratios** — repeated attempts on unchanged work, and exceptional human rescues — for **four Mondays**, then retire or replace the measurement (recommended: the rule caps itself), or keep the ratios indefinitely, or measure nothing and rely on the verdict record alone. Recommendation: the four-Monday sunset, with the six anti-bloat rules fixed at the same time.

## Source identities

- **Otto `main`:** this planning record is cut from [`origin/main`](https://github.com/banodoco/otto) at the activation revision recorded at run start; the intended integration destination is `banodoco/otto` `main` through the holder's own lane.
- **Hub `main`:** `peteromallet/otto-hub` carries `scripts/backstop_records.py`, its test, `ORG-STRUCTURE.md` §4.3 and the `#37` record body; `BL-2` and `BL-3` state the revision they were written against before either lands.
- **Installed pin:** [`dev/otto.toml`](../../otto.toml) pins Otto at the fallback commit, and every observation the loop reads names the pin it was read against — a verdict against a superseded pin is `unverified`, not closed.
- **Consumer surfaces read by this program, each owned elsewhere:** the private snapshot bucket and the publisher role (Chairman), the live `otto-controller` schedule surface (Chairman), and the pulse documents (Otto dev). A card writes one of them only under that surface's own holder.
- **Policy:** [`scripts/review-stops.toml`](../../../scripts/review-stops.toml) is trusted base policy and the guard reads it from the merge's trusted first parent. The sequence is single — (**1**) the amendment registering `RS1`, [`otto#1311`](https://github.com/banodoco/otto/pull/1311), lands **first**; (**2**) this records pull request declares no other stop; (**3**) a later amendment allocates the holders and the start, ahead of execution.

## References

- [Mr. Backstop](../../../guidance/roles/mr-backstop.md) — the role that observes, diagnoses and audits across the five horizons.
- [Pulse](../../../docs/pulse.md) — the live reading the loop is measured beside.
- [Technical Philosophy §4A](../../technical-philosophy.md#4a-operational-accountability-the-golden-path-custody-verification--escalation) — the Golden Path invariants the loop measures (`OA-4`…`OA-7`).
- [`peteromallet/otto-hub#37`](https://github.com/peteromallet/otto-hub/issues/37) — the `SYSTEM-FINDING → REMEDY → VERDICT` record and its optional fields.
- `dev/schedules/backstop-24h.md`, `dev/schedules/backstop-6h.md`, `dev/schedules/chairman-6h.md` — the observation points `BL-2` completes with pickup conditions and the Monday 7d lens.
- `dev/model-routing.yaml` — the routing declaration `BL-2` corrects with the Astra `:high` super-hard route; `dev/schedules` and `dev/otto.toml` — the pin cadence `BL-2` tightens to 2h.
- Gaps bridged: none claimed here; the pack measures §4A rather than opening a new gap.
