# Pack integration

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-lane-pack-integration; sources: release, lane and project records. Do not edit. -->
[Strategy](../../../strategy.md) · [Extend an organisation with packs](../../extensions.md) (active) · [Interoperable packs and Semantic PRs](../../../projects/interoperable-packs/plan.md)
<!-- block:delivery-links:end -->

**Lane:** pack-integration

**Release:** [extensions](../../extensions.md)

**Status:** active

**State:** Authorized on 22 December 2026 in `otto-organisations-2026-12`; lane board open, first work started.

**Go:** Authorized (owner 2026-12-22, [#174#issuecomment-7961773642](https://github.com/banodoco/otto/issues/174#issuecomment-7961773642)).

**Orchestrator:** not yet assigned

**Dispatcher:** not yet assigned

**Board:** [#863](https://github.com/banodoco/otto/issues/863)

## Run start and limits

Use the [pack plan](../../../projects/interoperable-packs/plan.md) and its [task order](../../../projects/interoperable-packs/tasks.md). Open only after the owner allocates the lane and Templates supplies the corrected selection and manifest contract. Check the installed reader before relying on a workspace feature.

Authorized lanes run now: **`PK-1` → `RS1`** and the **`PK-0` glossary draft** may start immediately. **Hold the `PK-0` merge until `T1-SW` publishes**, because it edits shipped guidance; **`RS1` does not wait for `T1-SW`**. Everything downstream is gated — **`PK` code** (`PK-2`, `PK-3`, `PK-6`, `PK-11a`) waits for **`RS1` ACCEPT and both `SW R1` and `TM R1` closed**, **`PK-5b`** waits on `PK-4a` + `P1 R`, **`PK-4b-core`** waits on `P2 R`, and **`P3-2`** waits on `P2 R` + `PK-S`. No card here may delay `T1-SW` or `SW-8/9/10`, and Stage B (**`PK-4b-semantic`**, `PK-12`, `PK-13b`, `PK-14`, `PK-15`/`PK-16`) waits on the Stage-A `RA` review. Publication, live Hub adoption, billing credentials, timers and `PK-16` in `astrid-dev` are **not** granted by this authorization.

## Projects and order

1. Start with the PK-0 glossary. At PK-1, challenge the contract with both the default Desloppify example and the Accountant's scheduled duties. Keep trusted host binding separate from pack selection. Stop for RS1 before building the readers.
2. Follow the project graph through composition, trusted execution, adaptation and removal. Coordinate edits to the loader and CLI with Templates and the [accounting lane](accounting.md). Agree who lands the shared entry point before either branch changes it.
3. PK-17 can run after PK-13 and RT1 using synthetic receipts. It does not need CA-9, cloud access or a paid timer. For the other proof, PK-15 in Otto Dev precedes PK-16 in Astrid Dev. Exercise two overlapping packs and reverse the change. Final review requires both.

## Handoff

Give the release Lead the pinned candidate and evidence that selecting, upgrading and removing the Accountant preserves unrelated roles and open findings. A workspace selecting only receipt capture must never schedule a second Accountant.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| includes-project | project:interoperable-packs | included |
