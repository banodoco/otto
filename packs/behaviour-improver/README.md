---
description: Provisional behaviour-improver pack: a 24-hour audit that grounds and grades every live Lead and Orchestrator, makes at most three metric-pre-registered interventions and verifies them durably at plus three hours.
---

# Behaviour improver (provisional pack)

**Status: provisional.** This is a real, working loop — the procedure below is
the one our own runs have used — but it is not yet a formal Otto pack, and it
will not be selectable until the `interoperable-packs` project ships the pack
contract. Treat the folder as an authored artefact with a manifest and a test,
not as an installed capability.

## What it is for

An organisation running for days on end grades its roles by feel. The roles that
write the most fluent `STATUS` posts look productive, the roles that quietly
unblock a lane look quiet, and the roles that stall a release outright are
invisible until the release misses. Nobody can say which of the eighteen live
roles is carrying the delivery and which is narrating it.

This pack owns that job end to end:

1. ground every live role's documents and the exact prompt it received,
2. harvest and grade it against machine evidence, on a 24-hour cadence,
3. split each miss into a behaviour cause or an environment cause,
4. make **at most three** interventions, each pre-registering one mechanical
   GitHub product metric and its baseline,
5. verify those interventions on a durable `+3h or N role actions` trigger, and
6. record what happened, including the runs where nothing moved.

The procedure is three workstreams:
[harvest and grade roles](workstreams/harvest-and-grade-roles.md),
[root cause and intervene](workstreams/root-cause-and-intervene.md) and
[verify impact after 3h](workstreams/verify-impact-after-3h.md). The scale, the
intervention vocabulary and the four soft signals live in
[references/rubric-and-taxonomy.md](references/rubric-and-taxonomy.md). A record
is [references/run-record-schema.json](references/run-record-schema.json), and
a live instance is [examples/2026-12-20-run-001.md](examples/2026-12-20-run-001.md).

## How it relates to Otto's improve guidance

This pack **composes on** Otto's own improve workstreams and does not duplicate
them. Before any grade or edit, it runs the five checks of
[diagnose role behaviour](../../guidance/workstreams/improve/diagnose-role-behaviour.md)
— rendered prompt, loaded documents, visible data, host and tooling boundaries,
route strength — and for a recurring multi-host sweep it uses the three-input,
six-box procedure of
[audit fleet behaviour](../../guidance/workstreams/improve/audit-fleet-behaviour.md).
Those files own *how to reproduce what a role actually saw*; this pack owns the
missing scale, the bounded intervention set and the mechanical verification that
neither of them specifies. Every fix it makes is applied under
[improve](../../guidance/workstreams/improve.md)'s one-authoritative-home rule,
and every fix's proof is recorded in the layer that owns it.

## Layer 1: the principles it grades

Every grade is set by six **Layer-1 general role-behaviour principles** first
and by the role's own boxes second, and a role that satisfies its boxes while
breaking one of them grades no higher than a `C`. They are: product movement
over records theatre; self-unblock everything inside your authority before
escalating; escalate cleanly, once, to the right role; fail loud and
falsifiably, never passively wait; respect your altitude; and leave the board
quieter and clearer than you found it. The wording lives in
[`guidance/roles/leader.md`](../../guidance/roles/leader.md) and
[`guidance/roles/orchestrator.md`](../../guidance/roles/orchestrator.md);
[references/rubric-and-taxonomy.md](references/rubric-and-taxonomy.md#layer-1-general-role-behaviour-principles)
owns their machine test. Each grade also records whether the role's behaviour
advanced its lane's **North Star**, the one outcome the lane's accepted brief
names.

## The loop, and why it is bounded

One turn of the loop is a 24-hour audit: ground, grade, root-cause, intervene,
verify. Two bounds keep it honest.

- **At most three interventions per run.** A run that fixes thirty things fixes
  none of them, and the record cannot tell which change moved the metric. A
  fourth cause is recorded as deferred, with its reason.
- **One mechanical metric per intervention, pre-registered.** Every
  intervention names a single GitHub-observed product metric — merged pull
  requests, gates passed, stall hours, bare `CLAIM` counts — and its baseline,
  **before** anything changes. It is never an LLM grade. The
  [verification](workstreams/verify-impact-after-3h.md) judges the mechanical
  delta **first**, so a grade rise with a flat product is recorded `no-effect`.

Verification runs on a **durable** scheduler — `otto schedule`, `launchd` or
`personal-relay` — at `+3h or N role actions, whichever is later`. A
session-only timer is not a verification trigger: when the session ends the
timer dies with it, and a skipped verification is recorded `verify-missed` as a
failed state rather than a neutral one.

## The two-wave pattern is a harness fact, not doctrine

The current harness runs the audit in two waves: a cheap DeepSeek scout wave
reads raw role traces read-only, and a stronger Neon wave grades them against
the rubric. This is a **current harness environment fact to re-check**, never
permanent doctrine — it is a property of which routes the organisation can pay
for today, and the workstreams will run with one wave, three waves or a single
route that does both. The record names the pattern it used and the date it was
true.

## Why this folder is at the repository root

Otto's pack layout is fixed by the
[interoperable packs plan](../../dev/projects/interoperable-packs/plan.md) and
[its tasks](../../dev/projects/interoperable-packs/tasks.md). Two of those
decisions force this location:

- **PK-3 creates `otto/packs.py`.** The pure pack data layer (`PackManifest`,
  `load_pack`, `pack_digest`, `otto packs check`) is a module inside the `otto`
  package. A directory named `otto/packs/` beside it would shadow the module for
  every importer, so pack *content* can never live in `otto/packs/`.
- **PK-14 and PK-17 already use repository-root `packs/`.** The flagship
  `packs/desloppify/` and the accounting example `packs/cost-accounting/` are
  both authored at the repository root. This pack matches them, so one reader
  finds all packs in one place.

`tests/test_behaviour_improver_pack.py` asserts that `otto/packs/` does not
exist, so the collision cannot be reintroduced by accident.

## Why it is not yet a proper pack

`pack.toml` here carries only the keys the contract has already decided —
`version`, `applies_to` and `requires.capabilities` — because the rest of the v1
schema is PK-1's to fix, and inventing keys now would create a second convention
for the loader to reconcile later. The same test enforces that closed key set.

## Graduation checklist

This pack becomes an ordinary Otto pack, and later a workspace pack, when the
projects that own each surface have shipped it:

| Step | Owner | What it gives this pack |
| --- | --- | --- |
| Manifest completion | PK-1 (`pack.toml` v1 contract, `contract.md`) | The remaining ratified keys and the refusal behaviour for unknown ones |
| Rules, tools and checks | PK-6 (declared transitions), PK-7 (`otto tool` + trust), PK-8 (pack checks) | The 24-hour audit as a declared obligation, an isolated runner for its commands, and a check that fails once the ledger goes stale |
| Semantic PRs | PK-12 (`semantic-prs/`) | Perspective-driven adaptation of the loop per organisation instead of a copied file |
| Example parity | PK-13, RT1 (native workstreams, taste review) | The naming and wording rules the native workstreams settle, applied here |
| Hosting | PK-14, PK-17 (`.otto/` adoption, vendor and pin) | The pack is vendored, pinned and selected rather than read from this checkout |

Moving into a workspace product repository is a separate, later decision; this
pack composes on that workspace's own guidance and boards, so it stays with Otto
until those projects publish.

## Proof

`python3 -m unittest discover -s tests -p "test_behaviour_improver_pack.py"`
checks that the manifest parses with only the decided keys, that all three
workstreams are valid Otto agent documents under the real
`otto.skills.documents` parser, that the Run #1 example and the schema are valid
JSON, that no workstream can be added without being declared in the test, that
the three-intervention cap and the pre-registered mechanical metric fields hold
on the example, and that every relative link resolves.

## Contents

| Path | What it holds |
| --- | --- |
| [pack.toml](pack.toml) | The provisional v1 manifest, with the reason for each key |
| [workstreams/harvest-and-grade-roles.md](workstreams/harvest-and-grade-roles.md) | Ground, then harvest and grade the live roles on a 24-hour cadence |
| [workstreams/root-cause-and-intervene.md](workstreams/root-cause-and-intervene.md) | The decision tree, the three-intervention cap and the mechanical-metric gate |
| [workstreams/verify-impact-after-3h.md](workstreams/verify-impact-after-3h.md) | The durable `+3h or N role actions` verification and its five outcomes |
| [references/rubric-and-taxonomy.md](references/rubric-and-taxonomy.md) | The A-F rubric, the Root-Cause x Intervention matrix and the four soft signals |
| [references/run-record-schema.json](references/run-record-schema.json) | The provisional Run record schema, `additionalProperties` still true |
| [examples/2026-12-20-run-001.md](examples/2026-12-20-run-001.md) | Run #1: eighteen roles graded, three interventions, verification verified `improved` at `+3h` |
| [examples/2026-12-20-run-001.json](examples/2026-12-20-run-001.json) | The same run as a machine-readable record |
| [tests/test_behaviour_improver_pack.py](../../tests/test_behaviour_improver_pack.py) | The contract test for the manifest, the documents, the examples and the layout |
