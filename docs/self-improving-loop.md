# The self-improving loop

Otto does not only watch a fleet; it checks that each fix to the fleet **worked**. A stall is detected, the system that missed it is repaired by its owner, and an independent judge later grades the repair against what the records show. One finding becomes one repair becomes one verdict — and the whole loop is built to stay smaller than the faults it removes.

This page is the map. Each rule has one home, linked below; nothing here restates a procedure.

## The shape

```text
  otto pulse ─► INTERVENTION ─► Backstop Board ─────────────────────────────┐
  (read-only)   (an action      SYSTEM-FINDING ─► REMEDY ─► VERDICT        │
                 on a stall)     the gap          adopted     graded         │
                                                  fix         independently  │
                                                                             ▼
        5 horizons: 3h report · 6h unblock · 12h speed · 24h verdict · 7d Monday ─► thin S3 snapshots
```

- **`otto pulse`** is the read-only heartbeat. It shows a stall and what is being done about it; it writes nothing ([Read the pulse](pulse.md#stalls-and-what-is-being-done-about-them)).
- **`INTERVENTION`** records an action taken on a stall and its state — `ACTING`, `MISSED`, `WORKED` or `UNKNOWN` — so a fix that landed while the stall holds is still `MISSED` ([the record](pulse.md#stalls-and-what-is-being-done-about-them)).
- **The Backstop Board** carries the system-level chain: **`SYSTEM-FINDING`** (the gap and its evidence), **`REMEDY`** (the adopted fix) and **`VERDICT`** (the independent grade), with optional `evidence_ref`, `baseline` and `deployed_at` ([the empirical loop](../guidance/workstreams/backstop-system-fix.md#the-empirical-loop)).
- **Thin immutable S3 snapshots** hold counts and ratios, never prose. Two are read each Monday: repeated attempts on unchanged work, and exceptional human rescues ([the Monday synthesis](../guidance/workstreams/backstop-system-fix.md#the-monday-synthesis)).

## The five horizons

One declared tick, taken at five multiples ([the cadences](../guidance/settings.md#backstop-cadences)). Each horizon asks one question and writes one thing.

| Horizon | Question | Home |
| --- | --- | --- |
| `3h` | Did the fleet move? Report only. | [Owner report](../guidance/workstreams/backstop-report.md) |
| `6h` | Why was a stall not unblocked? | [Unblocking deep dive](../guidance/workstreams/reliability-audit.md) |
| `12h` | Why is progress slower than it should be? | [Speed and throughput audit](../guidance/workstreams/backstop-throughput.md) |
| `24h` | Did each adopted fix work? Is one detector, sampled from outside, still catching its class? | [The `24h` verdict](../guidance/workstreams/backstop-system-fix.md#the-24h-verdict) |
| `7d` | Has the system grown complexity no verdict justifies? | [The Monday synthesis](../guidance/workstreams/backstop-system-fix.md#the-monday-synthesis) |

The `24h` grade is evidence, not opinion: raw records are read, an independent gatherer assembles the facts *and* the counterevidence without recommending anything, and a fresh judge decides. Missing coverage is `UNKNOWN`, never a pass. The Monday synthesis writes at most one recommendation, and asks for a challenge only when that recommendation is a real structural change.

## Who does what

**[Mr. Backstop](../guidance/roles/mr-backstop.md)** observes, diagnoses and audits across the five horizons. It deploys nothing and grades none of its own fixes.

**The [Chairman](../guidance/roles/chairman.md)** is the system lead and the single deployer of shared machinery — Otto core adoption, `otto-controller`, the AWS Lambdas and fleet pins. A fix is a `REMEDY` only once the Chairman has adopted it. Release and Lane Leads and the Behaviour Improver keep their local fixes and are graded the same way.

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
| [Mr. Backstop](../guidance/roles/mr-backstop.md) *(independent system improver)* | looks across the whole system on `3h` / `6h` / `12h` / `24h` / `7d` to measure the truth, audit whether detection and remediation worked, and keep improving how the system operates | writes `SYSTEM-FINDING` and `VERDICT` and routes each to its owner; never takes a lane or deploys shared machinery |
| Owner *(rare by design)* | only the reserved irreversible boundaries — spend, public publication or release, IAM or security, destructive deletion, external direction — and approval of structural deletions or redesigns | receives only what no rung below may decide |

Standing permissions that belong to one workspace live in that workspace's or Hub's declaration, never here; the rules each rung follows live in its role document ([authority and permission](../guidance/operating-contract.md#authority-and-permission)).

## Staying small

Six anti-bloat rules bound the loop, among them the Monday sunset of any metric that changed no decision for four weeks ([the six rules](../guidance/workstreams/backstop-system-fix.md#anti-bloat)). The architecture it serves — observe honestly, verify independently, escalate durably — is [Operational Accountability](../dev/technical-philosophy.md#4a-operational-accountability-the-golden-path-custody-verification--escalation).
