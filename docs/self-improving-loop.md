# The self-improving loop

**North Star — zero time on bureaucracy and needless orchestration** ([§4A of Otto's Technical Philosophy](https://github.com/banodoco/otto/blob/main/dev/technical-philosophy.md#4a-operational-accountability-the-golden-path-custody-verification--escalation)). Subtract before adding: the fix that deletes a gate outranks the tooling that automates it, and orchestration earns its place only where it parallelizes real work or guards a real irreversible boundary.

Otto does not only watch a fleet; it checks that each fix to the fleet **worked**. A stall is detected, the system that missed it is repaired by its owner, and an independent judge later grades the repair against what the records show. One finding becomes one repair becomes one verdict.

**The score is paired:** certified product pull requests landed without the owner, beside the new failures found after merge, on the same declared repositories, target branches and cohort. Read each workspace on its own; neither clears the other, and the one passed over gets the next discretionary repair slot while eligible. Reports, findings, control pull requests and installs earn no credit, and an unread or unknown measurement is `UNKNOWN`, never success.

The loop is a **reusable default**: it names roles, never a particular workspace. A workspace's own bindings override these defaults until its owner migrates them. This page is the map; each rule has one home, linked below.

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
| `6h` | Why was a stall not unblocked? Raw evidence first; opens the `SYSTEM-FINDING` and routes one corrective request to its repair owner. | [Unblocking deep dive](../guidance/workstreams/reliability-audit.md) |
| `12h` | Why is moving work slower than it should be? Raw wall-clock, custody, permit and concurrency facts first; opens the `SYSTEM-FINDING`; bounded engineering only under the custody check. | [Speed and throughput audit](../guidance/workstreams/backstop-throughput.md) |
| `24h` | Did each mature adopted fix work? Is one detector, sampled from outside, still catching its class? | [The `24h` verdict](../guidance/workstreams/backstop-system-fix.md#the-24h-verdict) |
| `7d` | The daily pass, then: has the system grown complexity no verdict justifies? | [The Monday synthesis](../guidance/workstreams/backstop-system-fix.md#the-monday-synthesis) |

The `24h` grade is evidence, not opinion: an independent judge, never the builder, adopter, requester or gatherer, grades each mature remedy read-only; missing coverage is never a pass. The Monday synthesis writes at most one structural recommendation or says none is warranted ([the verdict and the synthesis](../guidance/workstreams/backstop-system-fix.md#the-24h-verdict)).

## Who does what

**[Mr. Backstop](../guidance/roles/mr-backstop.md)** observes, diagnoses and audits across the five horizons, writes the `SYSTEM-FINDING`, publishes the independent judge's `VERDICT`, and deploys nothing or grades none of its own fixes. **The [Chairman](../guidance/roles/chairman.md)** is the system lead and single deployer of shared machinery; a lane's accountable Lead or Orchestrator adopts a local fix. A fix is a `REMEDY` only **after adoption**, written by the adopting owner, naming the immutable `builder`, `adopter` and `requester`. Each role's rules live in its [role document](../guidance/operating-contract.md#authority-and-permission); a workspace's own standing permissions and bindings live in its declaration, never here.

## Staying small

Six anti-bloat rules bound the loop ([the six rules](../guidance/workstreams/backstop-system-fix.md#anti-bloat)): at most eight active thresholds, each bound to a decision it changes, and a signal that changed no decision on four consecutive Mondays retires. The architecture it serves is [Operational Accountability](https://github.com/banodoco/otto/blob/main/dev/technical-philosophy.md#4a-operational-accountability-the-golden-path-custody-verification--escalation) (§4A of Otto's Technical Philosophy).
