# Inputs — Workspace environments

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Proposed on 15 December 2026 after the owner asked where shared machine preparation and the Astrid migration belong. Keep the existing release order. Revisit allocation with the Templates lane evidence. Recording the proposal gives no implementation authority.

**Prior art:** [Workspace delivery](../../releases/workspace-delivery.md) shipped repository setup, inherited guidance and skill tooling. The [host and board tasks](../agent-hosts-and-boards/tasks.md) cover adapter capabilities, health and run checks. [Dispatch](../task-dispatch-and-flow/tasks.md) covers admission and custody. Neither a valid run record nor a responsive session proves that dependencies resolve from the intended checkout.

**Approach:** Compare these witnesses before adding anything. Reuse an existing mechanism when it passes. Keep host connection recovery with the host, reusable workflow choices in templates and product setup in the workspace.

| Evidence to read | What to reuse | Question left for WE-1 |
| --- | --- | --- |
| [HB-3, HB-4 and HB-6](../agent-hosts-and-boards/tasks.md), [handover proposal](https://github.com/banodoco/otto/issues/337) | Capability, liveness, source and custody observations | Which dependencies have actually been verified on this machine for this assignment? |
| [TM-4 and TM-5](../organisation-templates/tasks.md), [skill installation](../../../otto/skills/installer.py), [bare checkout issue](https://github.com/banodoco/otto/issues/26) | Effective guidance, ownership checks and upgrade preview | Can two pinned workspaces share a destination without competing for the same inherited names? |
| [SW-7, SW-8 and SW-10](../software-development-template/tasks.md) | Common instructions, Otto dev rehearsal and installed clean-room run | Can a returning agent recover after partial provisioning without changing the selected sources? |
| [TM-7 and TM-8](../organisation-templates/tasks.md) | Marketing's distinct requirements where evidence exists | Does a minimal publishing fixture work without development tools? Keep the fixture independent of Marketing's schedule. |

**Challenge:** A compatibility test alone may suffice. Making environment preparation a prerequisite for T1 would add a dependency to an agreed release. Instead, first compare existing results and close this proposal if other owners cover every general case or only Astrid policy remains. Only independently useful gaps meeting the [layer rule](../../../guidance/workstreams/building-on-otto.md) justify shared code.

**Proof and limits:** The [Astrid installer](https://github.com/banodoco/astrid-dev/pull/4801) recovered from a failed attempt in an isolated rehearsal, then passed all 32 local checks twice. That did not verify automatic provisioning by a Cloud provider. A workspace can have generated skills on disk while the session cannot discover them. A missing receipt alone cannot establish that the hook never ran.

**Review rounds:** Pending — recommend one independent review of ownership, recovery and installed proof if WE-1 identifies a shared change. Confirm the allowance before dispatch.

**Run start:** Pending — no owner, lane, package or release allocated. Check the latest [release map](../../releases/README.md) at the next authorised planning pass.

## Owner decisions

None required for current releases. The owner chooses whether to allocate any remaining work after the comparison.

## Source identities

Planning baselines are [Otto af373cc](https://github.com/banodoco/otto/tree/af373cc3b80f2a203cffab0395aa11b9b544c154) and [Astrid a23c7318](https://github.com/banodoco/astrid-dev/tree/a23c731832b4e007f82c386b97073b233210c92d). Otto dev declares v0.4.0 at `6587318b`. Astrid declares `bea16be4`. Refresh both, the actual installed versions and destination ownership before any comparison.

On 15 December, a dry run against the same directory accepted Astrid's existing links and refused Otto dev's attempt at the foreign `otto-find-workstream` link. The trees also share `otto-stand-up`. This was Astrid's pinned wrapper and an editable Otto source checkout. It was not a comparison of two released wheels. Reproduce in temporary roots before proposing changes. The refusal protects an existing owner.

## References

[Shared machine prompt](https://github.com/banodoco/astrid-dev/blob/a23c731832b4e007f82c386b97073b233210c92d/env/launch.md) · [Astrid migration inventory](https://github.com/banodoco/astrid-dev/pull/4805) · [Software template](../software-development-template/plan.md)
