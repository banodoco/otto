# Inputs — Pulse recovery and verified outcomes

[Plan](plan.md) · [Task cards](tasks.md) · [Shared test design](programme.md)

## Planning evidence

**Scope decision:** Accepted — on 29 December 2026 the owner requested execution of the three reliability projects under one orchestrator. The [decision](#owner-decisions) covers development, review and verification.

**Prior art:** At [Otto a158415d](https://github.com/banodoco/otto/commit/a158415d8c011aa0d09846fdb6545f272f4a03a9), [worker recovery](../../../otto/hosts/worker_recovery.py) separates a same-attempt restart and fresh admitted replacement. The [review collector](../../../otto/pulse_review_sources.py) rebuilds delivered specs but returns no custody rows. [Review reconciliation](../../../otto/pulse_reviews.py) evaluates misses against current evidence. [The checked writer](../../../otto/packs/boards/reviews.py) can confirm locally. The [GI-4 project](../github-identity-consolidation/tasks.md) owns portable identity. [#1175](https://github.com/banodoco/otto/pull/1175) proposes a default-off broker. Its deployment and use by this reader need independent proof.

**Approach:** Join an attempt-specific observation to the existing review source path. Keep a compact, verifiable history of unanswered obligations and prior decisions on the existing board. Distinguish actor attribution, read coverage, accepted response and task result. Reconstruct open work on an empty machine. Use one exception per obligation and a separate technical gap for unavailable proof.

**Challenge:** Reviewed — the [design review notes](programme.md#design-decisions) narrow fencing to the attempt and require a second task to become eligible after the first admission. A new lane lock could starve that task. A bot login or a human-readable response count cannot prove an individual answered the matching revision.

**Proof and limits:** The earlier mocked CLI reproduced exception loss after changing just a source reference on both `05ebd45e` and `091db5db`. The 41 existing review tests passed on the latter. Repeat on the chosen base. These observations establish a regression case only. They do not prove any individual neglected a task.

**Review rounds:** One independent RS1 on the contract and one independent R on the integrated candidate. Record findings with bounded remediation and evidence per the [review policy](../../../scripts/review-stops.toml). The design critique is separate.

**Run start:** Started 29 December 2026. Manager and session `reliability-20261229` own direct development on `codex/reliability-20261229` from `4069a08d6576d69288ea1a786a6686b78f3a3899` under the [recorded start](https://github.com/banodoco/otto/commit/d53096348e2749f7e48bf349aeb1ce8032491394). Use [lane board #1243](https://github.com/banodoco/otto/issues/1243) and isolated fixtures with GitHub CI for the paired Astrid candidate. The same coordinator assigns helpers and integrates the results.

**Check-ins:** Use the assigned board, session and slot. Record the loaded candidate, adapter version, observation coverage, remaining gate and next decision. Never invent a sender, owner or operational authority.

## Owner decisions

The owner directly assigned the coordinating Codex session to take this programme through implementation, the registered reviews and verification on 29 December 2026. [#1215](https://github.com/banodoco/otto/pull/1215) registered one RS1 and one R review per project. This run uses that ceiling and the [shared writer order](../pulse-recovery/programme.md#coordination-and-approval). It grants no additional credential access or service deployment. Existing release holders keep their roles. The [reliability brief](../../releases/reliability/briefs/reliability.md) records the manual assignment. Live dispatch requires its own transfer and proof.

The owner asked to cover both supervision and GitHub efficiency. Keep distinct delivery tracks, shared acceptance evidence and one operational outcome. Reuse existing comments and tools. Only independent evidence of the intended result settles recovery. Changes to live host identity, permissions and fleet state remain with the designated operator.

## Source identities

- Astrid Dev [12b8939c](https://github.com/banodoco/astrid-dev/commit/12b8939c1bf90478115c1e25baa3a6696cb637c0) pinned [05ebd45e](https://github.com/banodoco/otto/commit/05ebd45eb2e822d5b8368d4fb05974a5aa821e56). Compare [091db5db](https://github.com/banodoco/otto/commit/091db5db6153f002b93d3524a5d673faaf6d62f4) and the candidate. Verify workspace pin, installed package, interpreter and template digest separately.
- [Steerable Motion 16:48](https://github.com/banodoco/astrid-dev/issues/4869#issuecomment-8192958876) had four findings, three required and zero attached. Two were unknown without deadlines. [17:18](https://github.com/banodoco/astrid-dev/issues/4869#issuecomment-8194129200) carried one response to an earlier revision. Four current rows required answers and all four had unknown evidence. Neither count alone establishes misconduct.
- [Otto Lead's sender report](https://github.com/peteromallet/2nd-Renaissance-Man/issues/22#issuecomment-8193296736) distinguishes a ready Lead sender and an unavailable subordinate sender. Route missing provisioning to operations.

- [Steerable Motion release](https://github.com/banodoco/astrid-dev/issues/4871#issuecomment-8195015788) and [limiting check](https://github.com/banodoco/astrid-dev/issues/4871#issuecomment-8198243301) document the missed handoff, the renewed permit selecting 142/R1.12 first at 19:54:57 UTC, a retained RECONCILE receipt and archival at 20:03:45. Neither the 20:12 / 20:16 retry estimate nor activity on 107/R1.6 proves recovery. Label any simulated retry evidence explicitly.

## References

[Existing Hub Chat witness](../../../tests/test_pulse_recovery.py) · [Fleet qualification FQ-2](../fleet-qualification/tasks.md) · [Operating contract](../../../guidance/operating-contract.md) · [Original Pulse project](https://github.com/banodoco/otto/pull/1157)
