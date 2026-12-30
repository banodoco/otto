# Release — Reliability

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-release-reliability; sources: release, lane and project records. Do not edit. -->
[Strategy](../strategy.md) · [Reliability](reliability/briefs/reliability.md)
<!-- block:delivery-links:end -->

**Release:** reliability

**Status:** active

**State:** Active development under the owner's 29 December 2026 [recorded start](https://github.com/banodoco/otto/commit/d53096348e2749f7e48bf349aeb1ce8032491394). The owner requested continued manual assignment while automatic dispatch is unavailable.

**Owner:** POM

**Release lead:** `reliability-20261229` combines coordination of this development release and its one lane. The [Otto Lead](https://github.com/banodoco/otto/issues/174) retains the existing workspace responsibilities and protected landing route.

**Board:** [#1243](https://github.com/banodoco/otto/issues/1243)

## Outcome

Make a stalled task visible even when no worker starts. Preserve the responsible person's obligation across check-ins. Demonstrate that recovery moves the exact task, and that faster GitHub reads preserve the same evidence.

## Lanes

| Lane | Projects | Brief | Board | Orchestrator |
| --- | --- | --- | --- | --- |
| reliability | Pulse recovery and shared GitHub reads | [Reliability](reliability/briefs/reliability.md) | [#1243](https://github.com/banodoco/otto/issues/1243) | `reliability-20261229` |

## Integration

Use the existing [Otto candidate](https://github.com/banodoco/otto/pull/1239) for the two projects and their shared tests. The same coordinator owns the [Astrid Plan 154 candidate](https://github.com/banodoco/astrid-dev/pull/6630) through Astrid's standalone development route. That workspace owns its task records and safe recovery. Pulse only observes. The join is a versioned observation from DH-5, consumed by PRC-7 and checked again by DH-6 on the exact pair.

## Qualification

- Follow the [programme tests](../projects/pulse-recovery/programme.md#acceptance-tests). Require matching work evidence for a recovery and full versus incremental parity at the same cutoff for read optimization.
- Each project has spent its first review round. Preserve the findings and prove the fixes on the candidate before the one remaining independent final review per project.
- Keep host rollout, live sender verification, independent supervisor readback and production recovery gated on their own evidence. A records change conveys no extra spend, credentials, permission to merge or new host authority.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| has-lane | lane:reliability | delivery |
