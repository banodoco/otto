# GitHub identity consolidation

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-github-identity-consolidation; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** github-identity-consolidation

**Goal:** Any Otto workspace separates a bot that authors a change from a bot that independently approves and merges it using **two small, standard capabilities per administrative trust domain** and one shared, versioned broker codebase — with server-side worker custody, per-domain private merge authority, verified principals and a fenced single-writer migration — while the one local direct-push exception stays isolated.

**Status:** queued

**Owner:** Unassigned

**Estimate:** TBD

**Waiting on:** Registration only has been requested (GI-D1). Placement, review allocation and run start remain separate owner decisions, and no card may start until they are recorded. Every live-evidence claim in this plan is a *proposed* gate, not a measurement: the trusted-base registration amendment ([the review-stops policy pull request](https://github.com/banodoco/otto/pulls)) must land ahead of this records change, and the security boundaries below must be established **before** any managed writer is enabled.

## Outcome and scope

Otto workspaces automate both halves of a pull request: an identity pushes a branch and opens a pull request, and an identity approves and merges it. GitHub does not let an app approve or merge its own pull request, so authorship and approval cannot be the same identity wherever an approval is required. Today that separation is spread across a handful of apps and two unversioned broker services, and the separation is *claimed* in prose rather than *enforced* by custody.

This project delivers the smallest sound end state:

- **Two standard capabilities per administrative trust domain — Author and Merge** — not one global App count and not two new Apps per workspace. The reusable unit is the *capability pair*, registered once per administrative trust domain that needs it.
- **One shared, versioned broker codebase** carrying two functions, each able to use **only its own capability's signing authority**, with the Author function able to return a scoped one-repository token and the Merge function **never returning a token**.
- **Server-side worker custody:** no untrusted worker is handed an unrestricted same-repository write token. Permitted publication happens through the broker, and the broker — not a display string — is the authority.
- **Verified principals, trusted receipts and current-generation custody** replace login-string and display-text trust.
- **A fenced single-writer migration** in dependency order, with per-repository protections and caller readiness established *before* managed writers are enabled, and a bounded rollback.

**Included:** the capability/custody/attribution contract; the shared validation and Merge broker; the versioned Author boundary; the principal-bound attribution contract and its readers; the pinned workflow principals and the planning safe-off disposition; the workspace-neutral setup preview and the account capability matrix; and the security-review, scratch-proof, protection, cutover and retirement sequence that proves and retires them.

**Deliberately not included:** a third Chairman broker stack built by default (see below); the AWS transport and relay boundary owned by `p4-headless-runtime-and-relay-boundary`; the permission *rules* owned by `standing-permissions`; the host/job-generation authority owned by `stateless-role-jobs` (`RJ-6`); and peripheral deletion owned by `p5-peripheral-disposition-and-deletion`. Ownership of the AWS provider *location* is reconciled with `p5`, not duplicated.

**No lane or release membership.** This pack is queued and unallocated; it is not placed on a lane and belongs to no release.

## Existing work and decision

The direction is the reconciliation of two independent reads recorded in [inputs.md](inputs.md#planning-evidence):

- **Opus 5.6's design** proposed the two-app architecture and a single shared broker codebase, but it treated "a worker needs an approval" as "a worker cannot merge", scheduled live access before its security boundaries existed, and put its migration order backwards.
- **Astra 6.3's sense-check** returned **HOLD**: keep the two-role architecture, reject the pack unchanged, and re-issue it as a queued, unallocated, planning-only project with amendments. All seventeen findings are folded in here and numbered in [inputs.md](inputs.md#planning-evidence); the task scope and the gate ordering are Astra's amended table, not the design's.

**Why this is the smallest sound approach.** The forcing function is not "we want fewer Apps"; it is that **GitHub will not let a bot approve its own pull request** wherever one approval is required. Two capabilities — an author that pushes and opens pull requests, and a separate merge authority that approves and merges — are the minimum that satisfies an independent-approval requirement without a human in every loop. A third App is required *only* where a bot must push straight to a protected branch, which is exactly the one existing, explicitly local exception. A single shared broker codebase is desirable; a second Chairman broker stack adds names, not security. The alternatives — one App with a human approver, or a third App as the standard — are recorded and rejected in [inputs.md](inputs.md#planning-evidence).

**Reuse over reinvention.** The existing delivery-pack contract (`otto/packs/delivery/broker.py`, with `otto/broker.py` only a compatibility re-export), the standing-permissions ledger as policy authority, the contribution-setup validation (`otto/packs/delivery/contribution_setup.py`), the shared pin-bump workflow (`deploy/aws/github_lead_broker/`, `.github/workflows/otto-pin-bump.yml`) and the per-Lead isolation in `stateless-role-jobs` are all consumed and extended rather than replaced. The pack defines no permission of its own and no second launcher.

## The architecture: two capabilities per trust domain

| Alternative | Judgment |
| --- | --- |
| One App | Reject as the standard for independently approved, bot-authored changes. Viable only with an independent human reviewer or another eligible identity. |
| **Two standard capabilities: Author + Merge** | **Recommend.** Smallest clean standard for this fleet's automated authorship plus independent approval. |
| Three standard Apps | Reject absent an additional, independently enforced privilege or attribution boundary. A third name alone adds no security. |
| Generated-refresh App (`astrid-dev-automation`) | **Retain as an explicitly isolated, local exception** while direct protected-branch refresh remains necessary. |
| Dedicated Chairman App | **Do not build by default.** Consolidation is allowed only after the owner accepts the attribution change and trusted readers verify principal-level evidence (GI-D2/GI-D3), never on display-only prose. |
| Existing planning App | Retain until its responsibilities have a separately approved, proven replacement. Retirement is conditional, not guaranteed. |

The reusable unit is **two capabilities per administrative trust domain**, not exactly two registrations worldwide, and not two new Apps per workspace. One codebase and one deployment may host both capabilities **only inside an explicitly shared deployment trust boundary**; where the owner requires independent compromise containment, the deployment boundary splits.

### What stays, what moves

- **Keep the existing capability registrations and their bot logins** (`astrid-worker-c954b8f9` as Author, `banodoco-otto-lead` as Merge), because trust lists and rulesets depend on them; the fix is custody and rulesets, not new names.
- **Bring the worker broker into the shared, versioned codebase.** The current worker broker is out of tree and matches callers by repository name; callers must be identified by their **verified IAM role**, as the Lead broker already does.
- **Retain `astrid-dev-automation` as an isolated local bypass** for direct protected-branch refresh, exactly as the existing exception is scoped. Its retirement is a conditional owner decision, not a guaranteed outcome.
- **Do not build a third Chairman broker stack by default.** The Chairman gets its own IAM role, policy entry, quota, kill switch and audit prefix inside the shared broker — but shared GitHub-visible attribution is acceptable **only** if the owner accepts the change (GI-D2) and trusted readers verify a principal-level receipt (GI-D3). Prose is not a substitute.

### Preserved owner boundary: no shared auto-merge cancellation

The owner's accepted **`RS1-F1` safe-off** stands: shared planning automation may neither enable nor cancel requests until the required guarantees are independently established, and this project must not supersede it. Concretely, GitHub exposes no durable arming-role on an auto-merge request and its disable mutation carries no expected head, so a "record which role armed the request and cancel on mismatch" design **cannot** be made atomic on GitHub's side. The pack therefore replaces that idea with **safe planning custody**: Otto keeps its inspection-only boundary, a broker-owned pending intent **re-evaluates eligibility immediately before an exact-head direct merge** (no GitHub-side automatic cancellation), and unsupported merge-queue and stacked-PR cases are **held** rather than approximated.

## Security requirements the architecture must clear

Each requirement below is a *condition of the end state*, cleared by the named task, and none is satisfied by a display string. The ten questions are Astra's sense-check findings.

1. **A worker's `contents:write` token is not merge-proof (GI-1/GI-3/GI-7).** Requiring one approval prevents an *unapproved* merge; it does not stop a worker completing an already-approved, green pull request. Do not give untrusted workers a bare same-repository write token if exclusive custody is promised. Keep a **writer-restriction ruleset separate from the review/check ruleset**, so Merge never gains a bypass over the independent review/check rule. Inventory default, release, project, generated, tag and coordination refs (including `refs/otto/tasks/*`) — GitHub branch and tag rulesets are **not** evidence of protection for arbitrary refs. Prove a worker cannot merge **even after approval and green checks**, and cannot create, update, replace or delete protected refs, while permitted branch publication and draft pull-request creation still work. If an account cannot enforce the promised boundary, **refuse managed write activation** rather than labelling it secure.
2. **Installation pinning does not isolate a public App's key (GI-1/GI-6/GI-7).** A public App's signing authority can mint tokens across its installations; repository and installation pins constrain a *correct* broker, not a compromised signer. **Default to a private merge registration per administrative trust domain.** A single shared public merge App is viable **only** when the owner explicitly chooses one shared trust domain and accepts the cross-account signing risk. Pin numeric App, installation, account, repository and bot-user identities; require selected repositories, exact requested *and returned* grants, non-suspension and correct expiry; refuse unexpected installations, transfers, reinstalls and identity drift; and **test a second, unauthorized installation**.
3. **Two functions isolate runtime permissions, not deployment authority (GI-2/GI-3/RS1).** One codebase is fine; one stack is acceptable only within a shared deployment boundary. Require **distinct execution roles, keys, IAM grants, function entrypoints, policy scopes and audit-write permissions**; deny cross-signing, role assumption, unauthorized role passing, direct invocation and code/configuration modification by runtime principals; review *effective* invocation permissions outside the generated template; and split deployment boundaries if the owner requires independent containment. Prove **GitHub-issued key import and compatible RS256 signing, rotation and rollback** — KMS-native key generation alone is not a GitHub App registration mechanism.
4. **"Acting role: Chairman" is display text, not authorization (GI-1/GI-4).** Require a **trusted broker receipt** binding principal, role, job/generation, operation, repository ID, target, GitHub object ID, content digest and freshness. The visible role line is **informational only**; authoritative readers verify the receipt independently and reject missing, altered, replayed or mismatched evidence. Migrate role parsing, the canonical host digest, the handshake, relay deployment, schedule bindings, board trust, issue-channel readers, the runbook and the tests **together**, and remove the Chairman host's legacy worker-broker entitlement where inappropriate. Verify Chairman and Lead cross-role refusals in both directions. Because this changes a hard governance rule, it requires an owner decision (GI-D3), not a schema edit.
5. **OIDC authenticates trusted workflow execution, not pull-request eligibility (GI-5/GI-7).** A `pull_request_target` run executes with the base repository's trust and can be triggered by an untrusted pull request. Trust **only** GitHub's OIDC provider, exact `aud = sts.amazonaws.com`, the exact `sub`, immutable repository and owner IDs (`repository_id`, `repository_owner_id`) and the expected protected `ref`/`environment`. Prefer a reusable privileged workflow pinned to an immutable SHA and enforce its exact `job_workflow_ref`. AWS's condition-key table supports `repository_id`, `repository_owner_id`, `job_workflow_ref`, `ref` and `environment`; it does **not** list a standalone `event_name` condition, so event eligibility is enforced **inside** the trusted workflow or a verified customized subject — **never** via a fictitious IAM key. Grant `id-token: write` only to the isolated privileged job and never run pull-request code, dependencies, interpolated scripts or untrusted artifacts there. Re-read pull-request identity, immutable head, base, allowed changes and current policy **server-side**; the planning principal must not be a generic Lead merge principal. Test fork, same-repo untrusted branch, wrong workflow/ref/environment, retarget, replay and unsafe events. Pin the pin-bump publication checkout (currently a mutable `main`) independently of caller inputs.
6. **The arming-role marker cannot solve GitHub's cancellation race (GI-5).** Replaced by safe planning custody above. Preserve Otto's inspection-only boundary; keep an isolated local planning App until the owner approves and proves an equivalent replacement; reconcile outstanding requests manually; and hold unsupported merge-queue and stacked-PR cases.
7. **App approval counts on Otto; universality is unproven (GI-6/GI-7).** Otto pull requests already show bot authorship with one recorded approval by `banodoco-otto-lead[bot]` and a merge by the same Lead App, and live `main` requires one approval, last-push approval, stale-review dismissal, CODEOWNERS and the source-bound checks — stronger evidence than a single fixture. It does **not** establish eligibility on every repository, plan, CODEOWNERS path or review configuration; `.github/CODEOWNERS` covers `dev/otto.toml`, workflows and the AWS deployment paths specifically. Record a **capability matrix by account, visibility, plan and rule profile**, prove ordinary bot-authored pull requests, denied self-approval, last-pusher refusal, stale approvals, human-owned paths, missing checks, multiple required approvals and a human-authored pull request, and verify **draft** pull-request availability separately. Where prerequisites are missing, use an explicitly **human-controlled mode** or refuse activation.
8. **Workflow-changing pull requests are human-only by default (GI-2/GI-7).** Classify additions, edits, renames and deletions under `.github/workflows/**` from complete trusted diff evidence and route them to a human by default. Test the actual supported merge methods on scratch before considering a separately authorized verb. Never silently retry with elevated scopes, and remove the standing `workflows` permission only through a separately authorized, evidence-backed change.
9. **Active-active migration duplicates authority and resets controls (GI-2/GI-7/GI-8/GI-9).** Keep **one authoritative writer per capability/repository/principal**; shadow comparison is read-only. Share or safely transfer quota state, kill authority, the current ownership epoch and immutable audit continuity, and preserve budgets across role changes. Reserve a durable effect identity before mutation and reconcile unknown results against GitHub rather than replaying blindly. Hand off deployment resources, profiles, URLs, IAM grants and host configuration explicitly. **Stop and drain the old path, fence it, then enable the new path** — reversing the sequence for rollback, and never restoring an insecure legacy grant merely to regain availability. Prove concurrent requests, partial failure, in-flight retries, quota exhaustion, rollback and old-endpoint refusal.
10. **Replaced hosts can retain authority until actual credential expiry (GI-2/GI-3/GI-7).** Bind the verified instance/session to the current trusted role/**job generation** and reject stale generations before each consequential effect. **Reconcile with `stateless-role-jobs`' `RJ-6`** rather than creating a second host-generation authority. Restrict profile association and `iam:PassRole`, and preserve exclusive Lead hosts. Record residual GitHub-token exposure and revoke outstanding tokens where possible. Test a replaced host **while its old AWS credentials are still unexpired**. Document emergency role-session revocation, its role-wide impact and its propagation limits. The required result is **immediate broker-side refusal after handoff**, not a promise that AWS credentials expire quickly.

### Contract and migration requirements

- **The real delivery-pack contract is the target, not the alias (GI-1).** `otto/broker.py` is a compatibility re-export; the contract lives in `otto/packs/delivery/broker.py`, today knowing only Worker/Lead and four custody actions. `GI-1` must own that contract and a **cross-language conformance corpus**, map principals explicitly to permitted custody actions without inventing blanket roles, and `GI-2` must demonstrate equivalent decisions against the same fixtures, sourcing live facts independently of request bodies. Preserve the standing-permissions ledger as policy authority.
- **Workflow and setup migration must not drop existing contracts (GI-5/GI-6).** `otto/packs/delivery/contribution_setup.py` validates the dedicated actor, single-repository installation, no-bypass status and credential names while disabling writes, and `tests/test_contribution_setup.py` exercises those refusals. The reusable pin-bump also uses one identity for publication, pull-request handling, merge and branch cleanup. Migrate the **entire** contract — distinct Author publication/cleanup and broker-only approval/merge — and preserve the read-only inspection workflow, the built-in-token caller mode and its explicit check dispatch, without downgrade on incomplete App configuration. Update real consumers and tests together, and give the presently unproven direct-push workflow in `VibeComfy` an explicit disposition before tightening its rules.
- **The migration order is forwards, not backwards (GI-1 → GI-7 → GI-8 → GI-9 → GI-10).** Inventory first; offline contracts and implementation next; a separately approved, **isolated scratch trust domain** next; then establish per-repository protections and new caller readiness **before** enabling managed writers. Preserve a safe human recovery path. Drain existing planning requests before changing identities. Delete only after a bounded observation period and evidence of zero remaining consumers. A scratch repository using production App keys is **not** an isolated trust domain: its proof must constrain repository access and account explicitly, and must never give a scratch execution path unrestricted production signing authority.

## Sequence and readiness

The shortest path is Astra's amended gate ordering: freeze the contract (`GI-1`), build the shared validation and Merge broker offline (`GI-2`), version the Author boundary (`GI-3`), then the two independent interface cards (`GI-4` principal-bound attribution, `GI-6` workspace-neutral setup), then the pinned workflow principals and planning safe-off (`GI-5`). Only after all five does the first independent **security review** run (`RS1`), and only after a separately authorized, isolated **scratch proof** covers all ten questions (`GI-7`) does a second review (`RS2`) allow repository protections to be established (`GI-8`), a single-writer cutover to run (`GI-9`), a third review (`RS3`) to name what is safe to retire, and owner-authorized retirement to proceed (`GI-10`).

```
GI-1 (N)
 ├── GI-2 (X) ── GI-3 (X) ── GI-5 (X)   GI-4 (N)   GI-6 (N)
 └──────────────────────────────┴──► RS1 (review) ── GI-7 (X)
                                            └── RS2 (review) ── GI-8 (X)
                                                     └── GI-9 (X) ── RS3 (review) ── GI-10 (X)
```

The graph matches [tasks.md](tasks.md): **critical path `GI-1 → GI-2 → GI-3 → GI-5 → RS1 → GI-7 → RS2 → GI-8 → GI-9 → RS3 → GI-10`**, with **`GI-4` and `GI-6` proceeding independently after `GI-1` against frozen interfaces**. One writer per shared implementation surface: `GI-1` freezes the contract every later card reads, `GI-2` owns the shared broker core and the Merge function, `GI-3` owns the Author function and the relay/host migration, and `GI-5` owns the workflow and planning surfaces. `RS1`, `RS2` and `RS3` are read-only.

**Readiness — draft, do not start.** Nothing here authorizes implementation, a credential, a live App, a ruleset change or a deployment:

- **Registration only** has been requested (GI-D1). Placement, review allocation and run start are separate owner decisions.
- The **trusted-base registration amendment must land ahead of this records change** (the two-PR sequence in [inputs.md](inputs.md#source-identities)).
- Every live-evidence claim is a **proposed gate**, not a measurement; live evidence belongs behind `RS1` and `GI-7`, not in this planning change.
- Environment and budget constraints (scratch venues, eligible accounts, plan purchase or repository relocation, AWS permissions and credential custody) are unset and are ruled at GI-D5.

## Interfaces and handoff

**Consumes (re-verified in the installed pin before each `GO`):**

- `otto/packs/delivery/broker.py` — the delivery-pack custody contract (`otto/broker.py` is only a compatibility re-export); the contract `GI-1` freezes and `GI-2`/`GI-3` implement.
- `dev/projects/standing-permissions/plan.md` — the standing-permission ledger, which reserves security/IAM/secrets/rulesets, billing and irreversible deletion to the owner; this pack **references** it and defines no permission of its own.
- `otto/packs/delivery/contribution_setup.py` and its checks — the setup validation `GI-5`/`GI-6` migrate without dropping the read-only inspection controls.
- `.github/workflows/otto-pin-bump.yml` and `deploy/aws/github_lead_broker/` — the publication/handling/merge/cleanup identity `GI-5` separates, and the shared broker codebase `GI-2` extends.
- `dev/projects/stateless-role-jobs/tasks.md` (`RJ-6`) — the host/job-generation fence this pack **reconciles with** rather than duplicating.
- `dev/projects/p5-peripheral-disposition-and-deletion/tasks.md` — the AWS provider *location* reconciliation; this pack adds no second provider.

**Produces:**

- A frozen capability, custody, attribution and migration contract with a **cross-language conformance corpus** and an explicit principal → permitted-custody-action map (`GI-1`).
- A shared validation and **Merge** broker with exact grant checks, verified principals, current-generation custody, durable effect identity, quota, audit and kill controls; missing or stale evidence refuses (`GI-2`).
- A **versioned Author boundary** and the migrated relay/host path, with no general worker write capability outside custody — draft-only pull requests, scoped publication and the approved-pull-request merge refusal proved (`GI-3`).
- A **principal-bound attribution contract**, trusted receipts and the migrated trusted readers, with forgery, replay, altered content and cross-role refusal proved (`GI-4`).
- **Pinned workflow principals**, separated pin-bump duties, local refresh isolation and the safe planning disposition — with no shared auto-merge activation by implication (`GI-5`).
- A **workspace-neutral setup preview and manifests**, an account capability matrix, selected-installation enforcement, human-only mode and immutable-identity refusal, preserving the inspection-only controls (`GI-6`).
- Three read-only review verdicts (`RS1`, `RS2`, `RS3`), a bounded scratch proof matrix (`GI-7`), established per-repository protections (`GI-8`), a fenced single-writer cutover (`GI-9`) and owner-authorized retirement (`GI-10`).

## Completion

The chosen outcome works when, on the approved scope:

1. **Custody is real, not claimed.** A worker cannot merge **even after** independent approval and green checks, and cannot create, update, replace or delete protected refs, while permitted branch publication and draft pull-request creation still work; the writer-restriction ruleset is separate from the review/check ruleset (the negative case for requirement 1).
2. **Authorship and approval are separately keyed.** Each capability's function can use only its own signing authority, cross-signing is denied, GitHub-issued key import and compatible RS256 signing/rotation/rollback are proved, and Merge never returns a token (requirements 2–3).
3. **Attribution is a verified receipt.** Authoritative readers reject missing, altered, replayed or mismatched receipts and refuse cross-role use, and the visible role line is informational only (requirement 4).
4. **Workflow principals are pinned and eligibility is re-read server-side.** Exact `sub`/`repository_id`/`job_workflow_ref` are enforced with no `event_name` IAM key, untrusted pull-request code never runs in the privileged job, and the planning principal is not a generic merge principal (requirements 5–6).
5. **The capability matrix is recorded and negative access is proved.** Every denied case (self-approval, last-pusher, stale review, human-owned path, missing checks, multiple approvals, second unauthorized installation, replaced host with unexpired credentials, old-endpoint refusal) is exercised, and unsupported cases fall back to an explicit human-controlled mode or refuse activation (requirements 7–10).
6. **The migration is fenced and reversible.** One authoritative writer per capability/repository/principal at a time, quota and audit continuity preserved across the cutover, and a bounded rollback that never restores an insecure legacy grant. A controlling capability that cannot be proved leaves the affected legacy path in its approved state, or disables automation — the consolidation is **not** declared complete.
7. **Retirement is owner-authorized and evidence-backed.** Old identities, endpoints, keys and workflows are denied only after `RS3` names exactly what is safe to retire, and the intentionally retained exceptions (the isolated local refresh App, and any unproved planning replacement) are documented.

**Limits of that proof.** This pack proves a capability/custody/attribution contract and its migration; it does not own the AWS transport (`p4`), the permission rules (`standing-permissions`), the host/job-generation authority (`stateless-role-jobs`' `RJ-6`) or peripheral deletion (`p5`). Live evidence is produced only behind `RS1` and `GI-7` on an isolated scratch trust domain, and no card here authorizes a live credential, a ruleset change or a deployment. Every live-evidence statement in this plan is a *proposed* gate, not a measurement.

**Integration boundary.** The observable result is two separately keyed capabilities per administrative trust domain over one shared, versioned broker codebase, with server-side custody, verified principals, a fenced single-writer cutover and an owner-authorized retirement — proved behind `RS1`/`RS2`/`RS3` on an isolated scratch domain, not in this planning change.
