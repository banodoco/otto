# Shared contribution automation

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-contribution-automation; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Complete workspace delivery](../../releases/workspace-delivery.md) (done) → [Workspace delivery](../../releases/workspace-delivery/briefs/workspace-delivery.md) (done)
<!-- block:delivery-links:end -->

**Project:** Shared contribution automation

**Goal:** Any Otto workspace can opt into the same proven contribution automation, PR handling and agent instructions across explicitly configured repositories, without copying Astrid-dev's bots or maintaining a second policy engine.

**Status:** done

**Owner:** POM; manager slot `otto-contribution-manager` (launch pending)

**Estimate:** Proposed 7–9 engineering days for bounded extraction, setup, integration and proof; re-estimate at the design stop. Individual implementation cards aim for at most three days.

**Waiting on:** [Lane launch preflight](../../releases/workspace-delivery/briefs/workspace-delivery.md#launch-preflight), CA-1 and RS1 security/simplification decisions, then the accepted foundation interfaces for setup and inherited guidance.

## Outcome and scope

Generalize what already works in Astrid-dev, not a new central merge service. Otto owns the common deterministic contribution machinery; each workspace supplies its actual policy, paths, branch targets, project identities, review ownership and enabled capabilities. A PR-management agent can work across a declared repository set using inherited workstreams and a common read-only inventory. Neither the agent nor the package grants authority.

- **Planning auto-merge:** reuse the eligibility and verified-author checks, complete paginated file inventory (including rename sources), exact head/base and metadata revalidation, owned-request enable/disable and normal GitHub required checks. Require the exact permitted target repository and branch and conservative eligible record/file types. Protect owner-controlled fields/sections; policy changes, CI, code, templates, skills and ambiguous diffs cannot self-qualify. Read trusted base/default-branch policy, never candidate instructions. Preserve manual requests, refuse unknown/incomplete evidence, and reconcile outstanding owned requests when eligibility or author access changes. Distinguish enabling GitHub auto-merge from directly merging.
- **Intake and review routing:** reuse existing issue vocabulary, record identity and readers; label known issue types and actual record references. Validate scope, implementation and completion review requests against authoritative records and route to an accountable reviewer or name the assignment blocker. Labels and receipts are not approval. Preserve low-permission operation, stale-label semantics and independent exact-candidate review.
- **Optional project claims:** extract the existing narrow one-owner-line claim verification, only for queued, unassigned projects and the authenticated claimant. Ownership is not run authority. Keep any privileged merge path isolated from ordinary automation; default disabled, only under a separately accepted narrowly scoped ruleset/App. If the required protection, exact successful CI, live plan, head or permission cannot be established, leave it for manual review.
- **Multi-repository PR management:** use a read-only inventory of explicitly configured repos; identify each item by repository, PR number, exact head and base, applicable policy, CI and review evidence, relevant project, owner, hold or conflict, and accountable next action. Reuse GitHub as the queue; no shadow database. Provide a proportionate sweep procedure for stale drafts, superseded evidence, blocked checks and missing owners. Age alone never authorizes closing, merging, deleting a branch or superseding live work.
- **Setup:** integrate with the [workspace foundation](../complete-workspace-foundation/plan.md). Shared pinned reusable workflows or a comparably small common integration, trusted source/config resolution, root and nested workspace support, minimal repository callers, contribution templates and one agent front door. Provide a setup preflight with missing administrative prerequisites and dry-run or proposed changes. Separate tokens by responsibility and repository; do not copy credentials or introduce a broad PAT, organization bypass or credentialed execution of candidate code.
- **Instructions:** consolidate the reusable parts of Astrid-dev's landing, merge, CI recovery and PR cleanup guidance into Otto's existing review, run-contract and workstream system. Add a dedicated workstream only where an independently useful triggered procedure is missing. Derive or inspect actual executable policy instead of restating allowlists. The workspace front door and small host-specific root agent pointer identify the actual workspace, inherited pin, contribution routes and authority; no duplicated instruction tree.
- **Related automation:** inventory the post-merge generated-view refresh boundary and reuse Otto's declared view targets and checks; only extract common refresh/publication mechanics if the trusted inputs and proof justify it. Astrid's vision export, product release branches/membership and deployment policy remain local. The common release/lane contract and its readiness checks belong to [release/lane delivery](../release-lane-delivery/plan.md); consume its canonical identities and protected decision fields without defining another lifecycle.

Out of scope: centralized always-on service, autonomous model execution/scheduler, new approval database, replacement for GitHub branch protection, automatic merging of arbitrary implementation PRs, granting blanket merge rights, rewriting contribution history, general lifecycle redesign or new test runner. No paid/GPU runs, production permission changes, App installation, tag or product release without separate authority.

## Existing work and decision

The owner requested a common PR manager, standard setup and agent instructions across repositories, asked for a detailed audit of Otto and Astrid-dev, then asked to create this project on 2 December 2026. The audit is recorded in [inputs.md](inputs.md#planning-evidence) and [inventory.md](inventory.md).

Astrid-dev already operates separate planning auto-merge, review intake and issue intake workflows; its project claim bot exists but sampled runs were skipped. The implementation and adversarial tests are a valuable starting point. Otto already owns record IDs, records, check/view registries, issue and board vocabulary, transitions, effects, templates and the behavioral test runner. Its merge and review guidance already overlaps Dev's; consolidate, do not fork it. The exact local-only dependencies and API/security findings are in the inventory.

Prefer one shared implementation, explicit opt-in repository policy and pinned thin integration over copying scripts or introducing a centralized service. Do not equate reuse with granting all repos the same privilege or merge rules.

## Sequence and readiness

The [workspace delivery lane](../../releases/workspace-delivery/briefs/workspace-delivery.md#order-and-joins) owns the external gates: CA-4 setup consumes accepted F-3, CA-5 inherited publication consumes F-2/F-3, and CA-6 uses the integrated foundation. Early policy and content work can proceed independently on reserved surfaces. Existing full required checks remain valid; change-aware enforcement is not a prerequisite for this project.

Establish the source/test inventory and threat model first; independently challenge policy scope, identity, authorization, race/reconciliation and workflow trust before extraction. Reuse the current tests as controls. Extract the read-only policy and transport seam, then isolate ordinary automation, optional claims, setup and agent guidance as bounded tasks with exact reservations. Join them for a clean installed-wheel and multi-repository fixture proof; start adoption in Otto dev using a candidate and explicitly authorized scratch repositories, then propose coordinated pin adoption in Astrid-dev and Astrid Marketing. No new release or permission is inferred from this planning record.

Coordinate [foundation](../complete-workspace-foundation/plan.md) for inherited guidance, root pointer, pin and setup; [change-aware validation](../change-aware-validation/plan.md) for required-check selection and receipts; Astrid-dev Plans 114/117 for configured record roots, agent cases and transition integration. Do not create competing ownership of those surfaces. See [tasks.md](tasks.md).

## Interfaces and handoff

Consumes Otto's installed declaration, records and identity readers, board vocabulary, check/view and transition/effect seams, guidance inventory and agent-test runner; existing Dev automation and exact regression assertions are migration inputs. Produces a trusted deterministic policy/decision receipt, safe GitHub reconciliation, repository-scoped setup and agent-facing contribution workstreams, and a cross-repository read-only inventory with evidence-backed dispositions. CLI spelling and config schema are proposed, not accepted public API. Resolve them at RS1, reusing current seams rather than adding a second engine or general workflow language.

A release candidate must work without any Astrid-dev checkout. Each workspace owns its local configuration, policy and permission decisions. Consumer adoption is a coordinated pin and small local change; remove replaced generic copies only when equivalent guarantees are proven. Keep independent GitHub protection and local domain gates authoritative.

## Completion

- Existing Astrid-dev eligibility, permission, claim, review-intake and issue-intake regression expectations retain their guarantees. Record exact old-to-new test IDs and explain only intentional, accepted policy changes; no weakened tests.
- A clean Otto distribution and two differently shaped workspace fixtures (including nested Otto dev) resolve their own project paths/IDs, review routes and allowed branch/file policy. Trusted author and allowed planning changes may enable only the intended App's auto-merge request; draft/hold, untrusted or revoked author, wrong destination, unknown or incomplete inventory, rename across boundary, protected field, candidate self-authorization, changing head/base and foreign ownership refuse or safely reconcile. A failed or missing required check is never green.
- Low-permission intake queues valid requests and labels real references, rejects spoofed ownership and stale or malformed input, and never approves, merges or executes PR code. Optional claim behavior is separately disabled by default and proves exact one-line self-claim, exact CI and live-source checks, races, extra changes, wrong author and absent protection. Privileged live use requires a distinct explicit go.
- A clean setup dry-run and preflight identify all required workflow, pin, App, secret-name, rule and review-owner prerequisites without reading credential values or modifying foreign files. Two scoped scratch repositories demonstrate independent opt-in, repository-scoped credentials and no cross-repo action on the wrong identity. Where no authorized live venue exists, retain a precise blocker and do not claim live security proof.
- An inherited PR-management workstream and small agent front door let a fresh session inspect multiple repository queues and propose a precise next action for eligible, held, failing, stale and superseded PRs; no unauthorized merge/closure, no lost evidence and no duplicated records. Test actual cold-read cases via the existing runner, distinguishing behavioral and actual transport proof.
- Otto dev is the first acceptance consumer; Dev and Marketing migration proposals name the exact pin, removed local copies, remaining policy and proof. Full applicable deterministic and focused integration tests pass; review dispositions and evidence record all unproven claims before release.
