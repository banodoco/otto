# Inputs — Shared contribution automation

[Plan](plan.md) · [Tasks](tasks.md) · [Inventory](inventory.md)

## Planning evidence

**Scope decision:** On 2 December 2026 the owner asked whether the automatic PR manager could work across multiple repos, how to standardize setup and agent instructions, asked for a detailed audit of Otto and Astrid-dev, then directed “do it please and merge in the other” after the recommendation to create one `contribution-automation` project in Otto. The other project, [foundation PR #54](https://github.com/banodoco/otto/pull/54), was merged with green PR CI. Project creation and the foundation merge are authorized; specific implementation contracts, execution start, live bot permissions and publication have not been accepted.

**Prior art:** [Inventory](inventory.md) records exact observed trees, the four existing Dev contribution workflows, common Otto primitives, current guidance overlap, live workflow/merge observations, missing cross-repository coordination and regression inputs. Reuse Dev's tested deterministic mechanics; do not rebuild them from scratch. [PR #53](https://github.com/banodoco/otto/pull/53) merged common workstream navigation. No dedicated cross-repo PR manager found in the audited trees.

**Approach:** Recommend common deterministic decisions and minimal reusable GitHub workflows pinned to trusted source; workspace-specific declaration for permitted repositories, target branches, record/file types, authority-sensitive content, intake and review ownership. First provide read-only aggregate PR inventory and next-action workstream. Keep optional automatic claiming strictly isolated, off until authorized and proven. Use existing checks, identity, views, transitions/effects and agent-test runner only where they fit. Alternatives rejected in this draft: duplicate per-repo scripts (drift), one all-powerful GitHub App or always-on service (unneeded authority/cost), AI-only merge eligibility (no reliable deterministic boundary), and a parallel queue or workflow framework (duplicates sources).

**Challenge:** Pending independent security and simplification critique at RS1. Challenge scope, exact target and trusted policy identity, snapshot/currentness and permission races, App/bypass separation, workflow caller trust and nested root, queue ownership and safe refusal, test parity and whether optional claim/refresh extraction should remain deferred. Record dispositions before implementation. This session did not independently test live security or inspect private settings.

**Proof and limits:** Preserve old assertions and exact test inventories; use mocked API adversarial controls and current Otto deterministic/clean-wheel tests plus separate authorized scratch-repository proof. Review the real diff and original CI receipts; a queue label, passing wrapper or cold-read actor is not live authority/proof. Distinguish observed run metadata in inventory from actual new proof. No implementation tests run for this plan.

**Review rounds:** Proposed — one design/security round at RS1 and one final independent round at R, zero consumed. Record the actual accepted budget at launch under the [lane review rule](../../lanes/workspace-delivery.md#reviews-and-decisions). Production privileged-path enablement retains its own authorization and live proof.

**Run start:** Prepared, not launched — the owner's 2 December 2026 request establishes the [workspace delivery lane](../../lanes/workspace-delivery.md). Manager slot `otto-contribution-manager`, board [#59](https://github.com/banodoco/otto/issues/59), advisor `otto-workspace-orchestrator`, destination `project/contribution-automation`. First card CA-1, after the lane's preflight; record actual host/session, exact base, start authority, review budget and proof venue before dispatch. CA-4/5/6 use the lane's accepted foundation joins. No tag, paid/GPU work, live bot enablement, credentials or production ruleset changes authorized by setup.

## Owner decisions

- [x] D0 — Create the common contribution automation project in Otto, not a second Astrid-dev-only implementation; preserve the separate foundation and validation projects. Owner, 2 December 2026, direct conversation.
- [x] D-lane — Owner requested one lane for the three projects with Astrid-style skills, managers and an orchestrator, 2 December 2026. Lane setup and launch preparation are recorded in the [canonical brief](../../lanes/workspace-delivery.md); detailed extraction and live permissions remain separately recorded decisions.
- [ ] D1 — Confirm the extraction boundary and opt-in per-repository policy, with read-only cross-repository PR management first. Review the privilege and reconciliation contract before implementation.
- [ ] D2 — Confirm the live proof repositories, App separation and permissions before enabling any write automation. No production settings, credentials or bypass changes authorized by this plan.

## Source identities

Planning PR #55 merged as `3e3c628701a65457b578cfa9c8608b3c349f1200`; the lane is set up from that base. Actual project/task inputs are pinned after setup lands, before dispatch. The source audit below remains provenance, not a claim that every consumer has adopted the current Otto interfaces.

Planning base in Otto [bf00ae59](https://github.com/banodoco/otto/tree/bf00ae599b5026b8b455e2c32a0a05202de8378c) includes foundation PR #54 and merged #53 navigation. Source audit [Otto e19b0857](https://github.com/banodoco/otto/tree/e19b0857c89daa8685c691d54934dd97de8991c4) and [Dev 1de5373e](https://github.com/banodoco/astrid-dev/tree/1de5373e9c6c66deeed190cb174df60f79ba1539); the audited automation files and local policy are enumerated in [inventory.md](inventory.md). Dev main at audit pins Otto v0.2.0 at 3518cfada9c412b762cca59939adad81da3b2213; Otto dev pins v0.3.0 at 2c444949cf8a691431345c2199ca7df08ca8b65c. Reverify live references and active reservations before dispatch; observed revisions are not approved implementation bases.

## References

- [Inherited workspace foundation](../complete-workspace-foundation/plan.md) owns shared guidance resolution, session startup, workspace initialization, pinning and templates; this project contributes PR-specific hooks, templates and policy through that contract.
- [Change-aware validation](../change-aware-validation/plan.md) owns CI impact selection and required-gate integrity; no new parallel runner.
- [Plan 113](https://github.com/banodoco/astrid-dev/blob/1de5373e9c6c66deeed190cb174df60f79ba1539/plans/113-cloneable-workspace-template/plan.md) delivered the shared runner; [Plan 114](https://github.com/banodoco/astrid-dev/blob/1de5373e9c6c66deeed190cb174df60f79ba1539/plans/114-dev-declares-its-structure-once/tasks.md) owns Dev paths/runner adoption; [Plan 117](https://github.com/banodoco/astrid-dev/blob/1de5373e9c6c66deeed190cb174df60f79ba1539/plans/117-workflow-cli/plan.md) owns Dev transitions and pin/CLI adoption. [Plan 52](https://github.com/banodoco/astrid-dev/blob/1de5373e9c6c66deeed190cb174df60f79ba1539/plans/52-issue-intake/plan.md) retains Astrid-specific intake and redirects; do not take over residual product work.
- [Otto issue #46](https://github.com/banodoco/otto/issues/46) covers starter pin/CI; [#27](https://github.com/banodoco/otto/issues/27) guidance divergence; [#48](https://github.com/banodoco/otto/issues/48) state and authority transitions. Coordinate rather than broaden these scopes.
