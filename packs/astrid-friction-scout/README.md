---
description: Provisional Astrid friction-scout pack: the six-step pipeline from live capture to a sense-checked, single-home routed backlog, plus the brief template and parallel-run procedure that produce it.
---

# Astrid friction scout (provisional pack)

**Status: provisional.** This is a real, working pack — the procedure below is the one our own release runs have used — but it is not yet a formal Otto pack, and it will not be selectable until the `interoperable-packs` project ships the pack contract. Treat the folder as an authored artefact with a manifest and a test, not as an installed capability.

## What it is for

A long Astrid release run produces more frictions than the plans that own them can absorb: a broken installer, an unpriced deployment, a stale label, a missing audio tool, a worker that leaks credentials. Filing them one at a time by hand loses half of them; filing them all at once duplicates a third.

This pack owns that job end to end:

1. capture frictions while the run is live and harvest the log on a schedule,
2. ground every entry against the real repositories, releases, plans and quarantines,
3. route each cross-release entry to the single front door, and every other entry to exactly one home in four ordered buckets,
4. sense-check the routing twice independently,
5. execute the routed work in parallel with red-first proof,
6. hand the run back through the single front door (`banodoco/astrid-dev#5476`).

The procedure is [workstreams/scout-friction.md](workstreams/scout-friction.md). The runs that produce the frictions are supervised by [workstreams/supervise-battle-test.md](workstreams/supervise-battle-test.md), which owns segment caps, the four-step escalation ladder every deployed agent works, on-disk provider hand-off, milestone uploads, four-or-five-way parallel supervision with a cross-project friction rollup, and the rule that a workaround built to survive the run is promoted into its real pack. The brief handed to each deployed agent comes from [references/battle-test-brief-template.md](references/battle-test-brief-template.md). The log format is [references/friction-log.md](references/friction-log.md). The routing guardrails are [references/routing-matrix.md](references/routing-matrix.md). A full worked pass over one real run is [examples/minkhole-r18-walkthrough.md](examples/minkhole-r18-walkthrough.md).

## Why this folder is at the repository root

Otto's pack layout is fixed by the [interoperable packs plan](../../dev/projects/interoperable-packs/plan.md) and [its tasks](../../dev/projects/interoperable-packs/tasks.md). Two of those decisions force this location:

- **PK-3 creates `otto/packs.py`.** The pure pack data layer (`PackManifest`, `load_pack`, `pack_digest`, `otto packs check`) is a module inside the `otto` package. A directory named `otto/packs/` beside it would shadow the module for every importer, so pack *content* can never live in `otto/packs/`.
- **PK-14 and PK-17 already use repository-root `packs/`.** The flagship `packs/desloppify/` and the accounting example `packs/cost-accounting/` are both authored at the repository root. This pack matches them, so one reader finds all packs in one place.

`tests/test_astrid_friction_scout_pack.py` asserts that `otto/packs/` does not exist, so the collision cannot be reintroduced by accident.

## Why it is not yet a proper pack

`pack.toml` here carries only the keys the contract has already decided — `version`, `applies_to`, `requires.capabilities` — because the rest of the v1 schema is PK-1's to fix, and inventing keys now would create a second convention for the loader to reconcile later. The same test enforces that closed key set.

## Graduation checklist

This pack becomes an ordinary Otto pack, and later an Astrid pack, when the projects that own each surface have shipped it:

| Step | Owner | What it gives this pack |
| --- | --- | --- |
| Manifest completion | PK-1 (`pack.toml` v1 contract, `contract.md`) | The remaining ratified keys and the refusal behaviour for unknown ones |
| Rules, tools and checks | PK-6 (declared transitions), PK-7 (`otto tool` + trust), PK-8 (pack checks) | The harvest scheduled as a declared obligation, an isolated runner for its commands, and a check that fails once the ledger goes stale |
| Semantic PRs | PK-12 (`semantic-prs/`) | Perspective-driven adaptation of this procedure per organisation instead of a copied file |
| Example parity | PK-13, RT1 (native workstreams, taste review) | The naming and wording rules the native workstreams settle, applied here |
| Hosting | PK-14, PK-17 (`.otto/` adoption, vendor and pin) | The pack is vendored, pinned and selected rather than read from this checkout |

Moving into the Astrid product repository is a separate, later decision; this pack composes on Astrid's own guidance and boards, so it stays with Otto until those projects publish.

## Proof

`python3 -m unittest discover -s tests -p "test_astrid_friction_scout_pack.py"` checks that the manifest parses with only the decided keys, that both workstreams and every other Markdown file in the folder — including the battle-test brief template — are valid Otto agent documents under the real `otto.skills.documents` parser, that the brief template carries the escalation ladder and the on-disk hand-off the workstream names, that no workstream can be added without being declared in the test, and that every relative link resolves.

## Contents

| Path | What it holds |
| --- | --- |
| [pack.toml](pack.toml) | The provisional v1 manifest, with the reason for each key |
| [workstreams/scout-friction.md](workstreams/scout-friction.md) | The six-step procedure, in Otto's workstream format |
| [workstreams/supervise-battle-test.md](workstreams/supervise-battle-test.md) | The live-run procedure: segment caps, the four-step escalation ladder every deployed agent works, on-disk provider hand-off, `$OMP_OUT` checkpoints, the 30-minute harvest, four-or-five-way parallel supervision and the pack-promotion rule |
| [references/friction-log.md](references/friction-log.md) | Entry schema, non-bug tags, deduplication and alias discipline |
| [references/routing-matrix.md](references/routing-matrix.md) | Custody splits, quarantines, forward joins and refutation discipline |
| [references/battle-test-brief-template.md](references/battle-test-brief-template.md) | The reusable brief: the four-step escalation ladder, the `~/work/<project>/STATE.md` hand-off, the programmatic-first check and the fill-in skeleton |
| [examples/minkhole-r18-walkthrough.md](examples/minkhole-r18-walkthrough.md) | A real pass: 32 observations to filed issues, plus the batch still awaiting its harvest |
| [tests/test_astrid_friction_scout_pack.py](../../tests/test_astrid_friction_scout_pack.py) | The contract test for the manifest, the documents and the layout |
