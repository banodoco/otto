# Fast, change-aware workspace checks

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-change-aware-validation; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Complete workspace delivery](../../releases/workspace-delivery.md) (done) → [Workspace delivery](../../releases/workspace-delivery/briefs/workspace-delivery.md) (done)
<!-- block:delivery-links:end -->

**Project:** Fast, change-aware workspace checks

**Goal:** A workspace PR runs the smallest set of checks and tests that can prove its changed behavior, with an explainable selection, a safe full-suite fallback, and a much shorter merge gate.

**Status:** queued

**Owner:** POM; manager slot `otto-validation-manager` (launch pending)

**Estimate:** Proposed 4–5 engineering days: 1–2 for measurement and conservative CI concurrency, 2–3 for the common selection seam, Dev adoption and proof; re-estimate from the measured floor.

**Waiting on:** [Lane launch preflight](../../releases/workspace-delivery/briefs/workspace-delivery.md#launch-preflight), measured scope/budget and selector contract decisions; coordinate the Dev CLI, configured paths and Otto pin with Plans 114 and 117 before touching their surfaces.

## Outcome and scope

Make the proof proportional to the change, not proportional to the size of the repository. A new plan should validate its structure and the records it affects; a change to the validator should test the validator.

- **Otto owns the mechanism:** use its existing check registry, configured records, view inputs and agent-case coverage. Add a small dependency-aware selection and explanation seam where needed; retain the full runner. No parallel test framework or general-purpose dependency language.
- **Otto's development workspace owns this project and its common architecture.** Astrid Dev is the first production consumer, with its local adoption tracked by [astrid-dev#2597](https://github.com/banodoco/astrid-dev/issues/2597). The common project alone defines scope, sequence and acceptance. Marketing and other workspaces receive the released mechanism by pinning it; a different-shaped fixture proves there are no hidden Dev assumptions.
- **Dev owns the policy:** its domain invariants, test groups and inputs, real-tree fixtures, and App consumer contract. A group that reads live documents is affected by those documents even if its Python code is unchanged.
- **Otto owns reusable execution and reporting mechanics:** use the existing registry and runner; factor a small generic selection, shard inventory and receipt mechanism only where both workspaces benefit. **GitHub Actions orchestrates:** independent jobs start concurrently; a stable required aggregate gate checks that every selected group ran and passed. Keep existing branch protections, assertion semantics, expected test inventory, accepted skips and authority boundaries.

| Changed input | Minimum proof, subject to measured dependencies |
| --- | --- |
| Plan or task record | Cheap complete workspace validation, applicable planning/closure/relationship rules, affected live-tree tests and generated views. |
| Role, workstream, shared policy or case | Guidance structure, skill/index consistency, affected deterministic tests and selected behavioral cases under existing actor/judge rules. |
| Pipeline, template or generated-view source | Its conformance and consumers, including affected records and derived output. |
| Python implementation or test | Affected unit and integration groups, changed tests and prerequisite groups; full if dependencies are unknown. |
| App-facing vision export | Consumer contract when semantic input changes or equivalence cannot be proved. |
| Otto pin, routing rules, CI config, unknown impact, missing baseline | Full applicable proof; never trust a candidate declaration to exempt itself. |

Mixed changes take the union. Renames and deletions consider both old and new paths; global invariants and reverse links cannot be silently bypassed. Begin with the existing cheap whole-workspace checks and narrow only expensive work whose independence is demonstrated. Model-based agent evaluation is a separate proof layer; selecting a case does not run or authorize an actor.

Out of scope: changes to Astrid product tests, paid/GPU runs, branch-protection changes, unrelated Otto upgrades, automatic actor execution, rewriting case expectations or removal of existing test guarantees.

## Existing work and decision

[Issue #2597](https://github.com/banodoco/astrid-dev/issues/2597) records the symptom and evidence. The successful [PR #2592 CI run](https://github.com/banodoco/astrid-dev/actions/runs/46787002502) discovered 1,031 unit tests (11 existing skips) in 416.951 seconds; documentation took 449 seconds and the dependent App consumer job 61 seconds. The cheap workspace checks took about 20 seconds combined. The expensive suite dominates; the App consumer need not wait for independent unit tests.

[Plan 114 DD-8](https://github.com/banodoco/astrid-dev/blob/4d9a9781e595c21fc56c5b54db427986c0756b85/plans/114-dev-declares-its-structure-once/tasks.md) already owns adopting Otto's agent-test runner. [Plan 117 WF-4](https://github.com/banodoco/astrid-dev/blob/4d9a9781e595c21fc56c5b54db427986c0756b85/plans/117-workflow-cli/tasks.md) owns the ongoing Otto pin/CLI transition. Reuse these contracts rather than making a third runner. Source findings, alternatives and unconfirmed decisions are in [inputs.md](inputs.md#planning-evidence).

## Sequence and readiness

The [workspace delivery lane](../../releases/workspace-delivery/briefs/workspace-delivery.md#order-and-joins) owns cross-project starts and joins. Measurement and shadow-mode selection can proceed beside foundation and contribution work; enforcement refreshes the test/dependency census on the actual integrated candidate. Contribution automation can retain full required checks without waiting for selection. The new [release/lane delivery](../release-lane-delivery/plan.md) owns its structural/readiness checks; include their actual inputs in the census when they land, rather than expecting selection to define them. The [release master](../../releases/workspace-delivery.md#package-milestones) provides prerequisite package M1 before CI-4 and integrated M2 before delivery RD-7; final organizational closure waits for actual adoption, avoiding a single-terminal-tag cycle.

Measure first. Introduce a non-authoritative selection report and establish exact test IDs, dependency inputs and timings. Parallelize genuinely independent jobs without changing the existing required result. Review the small Otto selector contract before it can govern CI. Prove the generic mechanism on Dev and a second workspace fixture, then adopt the pinned mechanism in Dev after the overlapping workspace/CLI changes are reconciled. Use [tasks.md](tasks.md) and the [measurement record](costs.md) to measure and repair remaining costs.

Proposed targets: planning-only merge gate at most 45 seconds; a representative affected-code gate at most 90 seconds where runner capacity permits. Count from first required job start to last required result; report queue time, cold/warm runs and total runner minutes separately. The actual targets and review budget require agreement before dispatch. Planning does not authorize implementation, a release or publication.

## Portable check inputs

Use the [effective requirements](../workspace-operating-practices/checks.md#declare-the-requirement-once) to explain why each check applies. Take the union of affected consumers on both sides of the change, including deleted sources, renamed roots, reverse users and previously active obligations. Account for the declaration, its provider, effective replacements, approved tool bytes and inputs, workflow and trusted policy. A change to a source reaches unchanged dependants. A change to the validator, pack selection, required gate or its routing triggers full applicable proof. The candidate cannot exclude itself.

Use ordinary full structural validation first. Preserve existing status identities and the trusted focused product test path. Supply a verified base and event where history is required. If history is unavailable, run full current-state checks and withhold the required comparison. Never infer a pass from missing proof. Keep advice out of pass decisions and test selection. When comparing execution plans, map each applicable check to its inputs, reason and actual result on that candidate. An explicit, justified non-applicable result differs from a skipped or missing required result.

WOP-2d owns present-day CI correctness and its [negative controls](../workspace-operating-practices/checks.md#run-the-same-checks-everywhere). Keep the [additional comparison cases](tasks.md#representative-proof-matrix) with CI-5S and CI-5T for the next authorised rehearsal. Compare the same verified candidate against full execution before any savings are enabled. No routing switch or closed-release change here.

## Interfaces and handoff

**Navigation and project templates.** [Workspace operating practices](../workspace-operating-practices/plan.md) owns the [new findings and trigger rules](../workspace-operating-practices/checks.md#trigger-rules) and the publisher's ordinary CI wiring. Feed the resolved inputs and reverse dependencies into the existing impact analysis. Use the [additional cases](tasks.md#representative-proof-matrix) in the next authorised routing rehearsal. Keep the full required control. CI-5S and CI-5T remain separate, unlaunched prerequisites for any switch. This handoff changes neither the closed release nor its accepted evidence.

Consumes Otto's check registry and workspace configuration, agent-case `covers` and `after` metadata, declared view sources, and the exact verified base/candidate tree pair. Produces a deterministic selection receipt with selected and not-applicable groups, reasons, dependencies, input identities and actual test results. A missing or ambiguous receipt is not a pass. The full command remains available locally and in CI. Dev's local entry point and the common entry point must agree where they govern the same checks; the proposed CLI spelling is not an accepted API.

Any new Otto pin is adopted through the existing pin discipline, with its own source identity and review. Before switching required gates, record a full-proof control on the same candidate and a second-workspace fixture with different vocabulary. No work starts until the source, authority and branch destination are recorded.

## Completion

- Selected and full runs on the same candidate agree on all affected checks and failures across the representative change matrix in [tasks.md](tasks.md); injected relevant failures are caught, including renames/deletions and changed shared dependencies.
- A change cannot self-exempt by altering the selector, mapping, workflow or test inventory. A missing selection, missing job result, unknown input, invalid base or incomplete discovery fails closed or runs the full applicable suite; missing proof never appears green.
- Parallel full discovery has the same exact test IDs and existing skip/expected-failure semantics as the serial control. No assertions, proof requirements or required branch protections are weakened.
- Two consecutive measured rounds meet the accepted planning gate budget on the fixed fixture, with the representative implementation and full controls recorded; or the measured irreducible floor and remaining costs are brought to the owner, using the [measurement record](costs.md).
- Dev and a differently shaped Otto workspace use the same common mechanism. The full path remains available, and periodic selected-versus-full comparisons surface mapping drift. A change in model instructions still follows the separate affected-agent-case review/proof policy.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:full-suite-on-every-change | primary |
