# Inputs — Managed worker startup

[Plan](plan.md) · [Tasks](tasks.md) · [Release](../../releases/managed-workers.md)

## Planning evidence

**Scope decision:** On 15 December 2026 the owner requested one dedicated Otto lane for Astrid Dev first, including AWS setup, managed startup, parent and child log backup and economical cleanup using worker and log evidence. [Release scope](../../releases/managed-workers.md#scope-and-cut-line) records that instruction. Implementation details and live activation are separate.

**Prior art:** [Admission](../../../otto/dispatch_admission.py) expects an intended worker. The [OMP controller](../../../otto/hosts/omp_controller.py) owns a private 17.4.0 process and requires a stopped predecessor for resume. [Workspace environments](../workspace-environments/plan.md) owns the readiness comparison once a shell exists.

**Approach:** Add an explicit fresh-start path if the selected adapter lacks one. Keep controller resume strict. Start with a Linux process driver and a fake provider. Reconcile worker profiles and capacity rules with the lane before adding settings. A workload receives scoped, expiring access to its assignment. Keep personal sign-ins and provider master credentials outside the image.

**Challenge:** Planning review, 15 December 2026. Inspect Astrid’s working brief renderer before adapting it. Use Otto’s dispatch and approved profile contracts. A fresh worker has no predecessor. Accepted the recommendation to test this separately and to track active provider operations until exit is confirmed.

**Proof and limits:** Demonstrate one launch under duplicate requests, no unauthorized start, no copied login and no second launch after a lost reply. Track outstanding operations until cleanup is confirmed. The joined result remains unproved.

**Review rounds:** One independent RS1 round before identity consumers depend on it, and one independent final R round for cleanup. Use a fresh read-only `completion_reviewer` for each verdict; the N row is evidence collection only. Allocation authorized by the owner's [standing direction](https://github.com/banodoco/otto/issues/174#issuecomment-7758921957); a reservation and the normal readiness checks are still required.

**Run start:** Pending — No lane appointment or live change. Record the authorized scope, holder, review limits and actual base at start.

## Owner decisions

- [ ] WS — Limit the first driver to private Linux processes or build a cloud driver immediately. Recommend Linux first, then one provider in qualification.

## Source identities

Planning baselines are [Otto ea2ed3c](https://github.com/banodoco/otto/tree/ea2ed3cc86107d5e76532da15b7ffbea8be7b52e) with dev pin v0.5.0 at 31249c4, and [Astrid 41cf5e5](https://github.com/banodoco/astrid-dev/tree/41cf5e5eeb796aeaaeba413f92ebfb6995484539) with Otto pin bea16be4. The issue-channel prototype builds on [4f1acd5](https://github.com/iamwrm/issue-channel/tree/4f1acd552d6be32dc7891b7d6ed3bdce29f9ec62). Record a portable diff and digest before relying on it. Refresh each consumed revision, package, host and open proposal at dispatch. External changes remain with their repository owner.

## References

[Component reuse](../../releases/managed-workers/reuse.md) · [Lane prerequisites and related proposals](../../releases/managed-workers/briefs/fleet-operations.md#existing-work-that-stays-with-its-owners) · [Qualification ladder](../../releases/managed-workers.md#what-counts-as-working) · [Consumer decisions](../../releases/README.md#consumer-decisions)
