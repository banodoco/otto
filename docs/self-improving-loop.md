# The self-improving loop

**North Star — zero time on bureaucracy and needless orchestration.** The goal is **0 time spent on bureaucracy and needless orchestration**, and the loop's measure of success is **shrinking overhead toward zero** so that agent wall-clock goes to product delivery rather than coordination theater. A handoff wait, a repeated status ceremony, a manual permit refresh or a prose gate that prevents no real harm is not the cost of doing the work — it is waste, and the loop is winning only while it is being **subtracted**. Subtraction beats new machinery: the fix that deletes a gate outranks the tooling that automates it, and orchestration earns its place only where it parallelizes real work or guards a real irreversible boundary ([§4A of Otto's Technical Philosophy](https://github.com/banodoco/otto/blob/main/dev/technical-philosophy.md#4a-operational-accountability-the-golden-path-custody-verification--escalation), [the throughput audit](../guidance/workstreams/backstop-throughput.md)).

Otto does not only watch a fleet; it checks that each fix to the fleet **worked**. A stall is detected, the system that missed it is repaired by its owner, and an independent judge later grades the repair against what the records show. One finding becomes one repair becomes one verdict — and the whole loop is built to stay smaller than the faults it removes.

The loop is a **reusable default**: it names roles, never a particular workspace. A workspace's own bindings — its hosts, channels, identities and schedule rows — live in that workspace's declaration and override these defaults until its owner migrates them.

This page is the map. Each rule has one home, linked below; nothing here restates a procedure.

## The shape

```text
  otto pulse ─► INTERVENTION ─► Backstop Board ─────────────────────────────┐
  (read-only)   (an action      SYSTEM-FINDING ─► REMEDY ─► VERDICT        │
                 on a stall)     the gap          adopted     graded         │
                                                  fix         independently  │
                                                                             ▼
        5 horizons: 3h report · 6h unblock · 12h speed · 24h verdict · 7d Monday ─► thin S3 snapshots (≤ 3 KB)
```

- **`otto pulse`** is the read-only heartbeat. It shows a stall and what is being done about it; it writes nothing ([Read the pulse](pulse.md#stalls-and-what-is-being-done-about-them)).
- **`INTERVENTION`** records an action taken on one stall and that stall's own state ([the record](pulse.md#stalls-and-what-is-being-done-about-them)). Those states describe a stall; they are **not** board verdicts.
- **The Backstop Board** carries the system-level chain: **`SYSTEM-FINDING`** (the gap and its evidence), **`REMEDY`** (the adopted fix) and **`VERDICT`** (the independent grade), with optional `evidence_ref`, `baseline` and `deployed_at` ([the empirical loop](../guidance/workstreams/backstop-system-fix.md#the-empirical-loop)). A `VERDICT` is exactly one of four outcomes — `CONFIRMED-CLOSED`, `REOPEN-NO-EFFECT`, `REOPEN-REGRESSION` or `INCONCLUSIVE-EXTEND` ([the outcomes](../guidance/workstreams/backstop-system-fix.md#the-four-verdict-outcomes)).
- **Thin immutable S3 snapshots** hold counts and ratios, never prose, and no more than 3072 bytes each. Two are read each Monday: repeated attempts on unchanged work, and exceptional human rescues ([the Monday synthesis](../guidance/workstreams/backstop-system-fix.md#the-monday-synthesis)).

## The five horizons

One declared tick, taken at five multiples ([the cadences](../guidance/settings.md#backstop-cadences)). Each horizon asks one question and writes one thing.

| Horizon | Question | Home |
| --- | --- | --- |
| `3h` | Did the fleet move? Observe and report only; no board write. | [Owner report](../guidance/workstreams/backstop-report.md) |
| `6h` | Why was a stall not unblocked? Raw evidence first; opens the `SYSTEM-FINDING` and routes one corrective request. | [Unblocking deep dive](../guidance/workstreams/reliability-audit.md) |
| `12h` | Why is moving work slower than it should be? Parallel `N` scouts gather the raw wall-clock, custody, permit and concurrency facts first, a `plan_judgment` seat turns them into the structural speedups and sequencing wins and pushes its own fact-finding back to `N`; opens the `SYSTEM-FINDING`; bounded engineering only under the custody check. | [Speed and throughput audit](../guidance/workstreams/backstop-throughput.md) |
| `24h` | Did each mature adopted fix work? Is one detector, sampled from outside, still catching its class? | [The `24h` verdict](../guidance/workstreams/backstop-system-fix.md#the-24h-verdict) |
| `7d` | The daily pass, then: has the system grown complexity no verdict justifies? | [The Monday synthesis](../guidance/workstreams/backstop-system-fix.md#the-monday-synthesis) |

The `24h` grade is evidence, not opinion: a Neon manager selects the mature remedies (`now >= verify_after`), an unfiltered DeepSeek gatherer assembles the raw facts *and* the counterevidence without recommending anything, and a fresh independent Astra `:high` judge — never the builder, adopter, requester or gatherer — decides, read-only; the authorized Backstop publisher posts the verdict. Missing coverage is never a pass: the first inconclusive grade extends `verify_after` once (`INCONCLUSIVE-EXTEND`), and a second reopens the finding and escalates it. The same pass takes one outside-in blindspot sample and reports an unflagged miss to the `6h` pass without opening a competing remedy. The Monday synthesis writes at most one structural recommendation, or says explicitly that none is warranted, and a fresh Opus 5.6 `:high` challenge runs only on a real structural recommendation or an evidence contradiction or low-confidence split.

## Who does what

**[Mr. Backstop](../guidance/roles/mr-backstop.md)** observes, diagnoses and audits across the five horizons. It writes the `SYSTEM-FINDING`, publishes the independent judge's `VERDICT`, deploys nothing and grades none of its own fixes.

**The [Chairman](../guidance/roles/chairman.md)** is the system lead and the single deployer of shared machinery — Otto core adoption, `otto-controller`, the AWS Lambdas and fleet pins. A fix is a `REMEDY` only **after adoption**, written by the adopting owner: the Chairman for shared machinery, the accountable Lead or Orchestrator for a local workspace fix (or Mr. Backstop recording an independently verified adoption receipt where that owner holds no Backstop Board write). Local adoption is not shared deployment, and the record names the immutable `builder`, `adopter` and `requester`.

## Who owns what

The loop sits on the ladder that lets almost everything resolve below the owner: each rung acts inside its own authority, and a problem moves up only when it is not that rung's to settle. Backstop watches the ladder from outside; it is not on it.

| Rung | Does | In the loop |
| --- | --- | --- |
| [Worker](../guidance/roles/worker.md) | executes bounded work and returns focused proof | its stall is evidence, never the fix |
| [Project manager](../guidance/roles/manager.md) *(optional — often omitted)* | drives one project to completion | local fixes, graded like any other |
| [Lane orchestrator](../guidance/roles/orchestrator.md) | runs parallel jobs through the dispatcher, unblocks what it can, escalates deeper issues to its Lead | lane `INTERVENTION`s |
| [Release Lead](../guidance/roles/leader.md) *(when the repo uses releases)* | manages one release end to end across lanes: sequencing, cross-lane unblocks, `$0` reversible calls | release-scoped remedies |
| [Initiative Lead](../guidance/roles/initiative-lead.md) | keeps the whole repo moving as fast as possible — across all releases where it has them, across all contributions where it does not | takes the Monday recommendation that is about direction |
| [Chairman](../guidance/roles/chairman.md) *(system lead and single deployer)* | manages how the whole system works together across repos: shared machinery, controller, fleet, cross-organisation operational calls | deploys shared remedies and records the `REMEDY` |
| [Mr. Backstop](../guidance/roles/mr-backstop.md) *(independent system improver)* | looks across the whole system on `3h` / `6h` / `12h` / `24h` / `7d` to measure the truth, audit whether detection and remediation worked, and keep improving how the system operates | writes `SYSTEM-FINDING` and publishes the judge's `VERDICT`, routing each to its owner; never takes a lane or deploys shared machinery |
| Owner *(rare by design)* | only the reserved irreversible boundaries — spend, public publication or release, IAM or security, destructive deletion, external direction — and approval of structural deletions or redesigns | receives only what no rung below may decide |

Standing permissions that belong to one workspace live in that workspace's or Hub's declaration, never here; the rules each rung follows live in its role document ([authority and permission](../guidance/operating-contract.md#authority-and-permission)).

## Staying small

Six anti-bloat rules bound the loop ([the six rules](../guidance/workstreams/backstop-system-fix.md#anti-bloat)): at most eight active, allowlisted thresholds, each bound to a decision it changes; and a signal or metric that changed no decision on four consecutive Mondays retires automatically, derived from the historical snapshots rather than a supplied start date (the weekly synthesis itself stays). The architecture it serves — observe honestly, verify independently, escalate durably — is [Operational Accountability](https://github.com/banodoco/otto/blob/main/dev/technical-philosophy.md#4a-operational-accountability-the-golden-path-custody-verification--escalation) (§4A of Otto's Technical Philosophy).
