# GI-1 sanitized inventory

Baseline `a2ffcba3c07ca758d9d8d2928fb4ec2b5c3c9ff5` with the development workspace fallback pinned at `18c4375e98ed2b1497e2ebf74ceebf7994f8527a`. The table records the pre-migration code. The [operator guide](../../../docs/github-identity.md) covers the candidate and outstanding deployment work. The workspace remains on the existing live path.

The read-only Otto inventory observed an active pull-request rule on main requiring one approval, code owners, last-push approval and stale dismissal. Four source-bound checks were required. Organization installation enumeration and classic branch protection returned HTTP 403. No installation or registration is cleared for removal. No live permissions, identities, infrastructure or credentials were changed.

## Contract and current action map

The contract home is [`otto/packs/delivery/broker.py`](../../../otto/packs/delivery/broker.py); [`otto/broker.py`](../../../otto/broker.py) is a backwards-compatible re-export. Its schema is v1 and its current vocabulary is `worker` / `lead` and `push` / `open-pull-request` / `request-merge` / `merge`. The pure verifier consumes caller-supplied facts and does not independently fetch GitHub or AWS state.

| Principal in current contract | Current permitted custody actions | Constraints in source |
| --- | --- | --- |
| `worker` | `push`; `open-pull-request` only with `draft=true` | Refuses non-draft PR, request-merge and merge. |
| `lead` | `push`, `open-pull-request`, `request-merge`, `merge` | Merge requires allowlisted base, green checks, review gate on the exact commit, held lane/job lease and current lease epoch. |
| Unknown role | None | Schema enum refuses. The legacy actor string alone does not authenticate a principal. |
| Broker | Decision authority only (`decided_by="broker"`) | A client-produced decision is refused. |

This is the existing contract, not the final two-capability principal map: the current `lead` role includes worker-like publication plus approval/merge requests, and does not distinguish Author from Merge capability. The candidate adds `verify_capability` and [shared fixtures](../../../tests/fixtures/github_identity.json). Worker publication is Author-only. Lead and Chairman actions require the matching capability. Pin Author and pin Merge cannot switch duties. Board posts require a separate exact issue and body grant. Existing action names do not prove GitHub-side ref protection or custody.

## Local implementation, caller and reader inventory

| Surface | Local evidence / observed role | GI-1 disposition |
| --- | --- | --- |
| `deploy/aws/github_lead_broker/index.mjs`, `template.yaml`, `gh_lead_overlay.sh`, `README.md` | One in-tree Lead broker; README documents a GitHub App-backed broker and deployment interface. Template creates role-specific invocation paths. | Existing Merge-side implementation candidate; actual deployed revision, effective IAM, key custody and reachable callers are **open evidence**. |
| `tests/aws/test_github_lead_broker.py`, `deploy/aws/github_lead_broker/test_lead_broker.mjs` | Python wrapper and Node tests for the Lead broker. | Existing offline regression suites; not live proof. |
| `otto/effects.py`, `otto/gh.py`, `otto/packs/boards/boards.py` | Fleet `gh` transport is described as broker-hosted, read-only; board/contribution readers use that transport. | Read-capability consumers; installed wrapper version and all host deployments are **open evidence**. No local worker broker implementation was found in the enumerated in-tree paths. |
| `otto/cli/broker.py`, `otto/cli/__init__.py`, `otto/bootstrap/command_tree.py` | Exposes schema and offline custody decision verification. | Contract reader; not a production broker caller. |
| `otto/packs/delivery/contribution_setup.py`, `otto/contribution_setup.py`, `tests/test_contribution_setup.py` | Generates/validates contribution setup and workflow references. | Setup caller/consumer; current GitHub installations, plan eligibility and actual PR behavior are **open evidence**. |
| `.github/workflows/otto-pin-bump.yml`, `scripts/bump_workspace_pin.py`, `tests/test_bump_workspace_pin.py` | Reusable two-job pin-bump workflow: prepare job reads; publish job writes; optional App token path. Action references include mutable major tags (`actions/checkout@v4`, `setup-python@v5`, upload/download artifact `@v4`, create app token `@v2`). Otto checkout uses `banodoco/otto` `main`. | Pin-bump caller/source pins require GI-5 disposition. Workflow principal claims, deployed caller list, and whether App or built-in token mode is used in each workspace are **open evidence**. |
| `.github/workflows/otto-contribution-auto-merge.yml` | Separate workflow exists; checkout action is SHA-pinned in the matches found. | Planning/auto-merge path and current safe-off runtime state are **open evidence**. Preserve RS1-F1; no activation/cancellation fact is inferred from source. |
| `otto/runtime/role_spec.py`, `tests/test_role_spec.py` | Chairman host parser requires an explicit `github_app` and rejects shared names `banodoco-otto-lead` and `astrid-worker`. Handshake checks controller exit, instance, comment author and challenge fields. | Trusted identity reader with display/login-level assumptions; it does not consume a principal-bound broker receipt. GI-D3 approval is pending. |
| `otto/runtime/lead_digest.py`, pulse modules and `tests/fixtures/pulse_v2*_sample.json` | Pulse records represent author/merger as App/login strings; fixtures show worker authorship and Lead merge attribution. | Attribution readers/fixtures; string attribution is not verified principal evidence. Migration surface to inventory and update under GI-4. |
| `integrations/issue-channel/adapters/omp/src/config.mjs`, `src/filter.mjs`, `test/config.test.mjs`, `test/filter.test.mjs`, `test/channel.test.mjs` | OMP channel config and filtering trust configured bot login strings; tests name `astrid-worker-c954b8f9[bot]`. | Trusted issue-channel reader; does not verify a broker receipt. GI-4 migration surface. |
| `dev/pulse-reviews.toml`, `dev/releases/dispatch-mechanism/**`, `tests/test_brief_schedules.py` | Review/schedule trust lists include worker login strings. | Board/schedule trust reader surfaces; principal provenance and completeness across workspaces are **open evidence**. |
| `otto/permissions.py` and standing-permissions consumers | Owner-only policy paths describe broker custody and explicitly state shared GitHub login alone is insufficient for owner authentication. | Policy authority remains standing-permissions; its compatibility with a receipt contract is a GI-4 integration item. |

Inventory searches also surfaced static actor strings in test fixtures, examples, historical release records and docs. Those strings are not treated as active credential callers. GI-4 must classify active trusted readers separately from historical/sample data and use a complete source search at dispatch.

## Source identity and pin observations

- Contract source: `otto/packs/delivery/broker.py` (not the alias); deploy source: `deploy/aws/github_lead_broker/`.
- Workflow source: `.github/workflows/otto-pin-bump.yml`; caller identity/checkout inputs are workflow inputs and secrets, not fixed registration evidence.
- Found action references in the pin-bump workflow are major-tag refs, while `otto` source checkout follows `main`; this is mutable source selection, not an immutable source pin.
- `otto/packs/delivery/contribution_setup.py` renders a reusable workflow reference at a supplied commit. The exact deployed workflow pins used by workspaces were not discoverable as a complete current fleet set.
- No authoritative local ledger of current App installation membership, selected repositories, App numeric IDs, bot user IDs, account ownership, suspension, plans or repository visibility was found in the project source. The project inputs explicitly keep raw registration/install/account identifiers out of this record. Exact inventory belongs in the gated GI-1 ledger; these facts remain **open evidence**.

## Unproved live facts / evidence required

1. **Registrations and installations:** current App registrations, numeric App / installation / account / bot-user identities; installation membership and selected repositories; current grants and returned token grants; suspension, transfer, reinstall and identity drift; unauthorized second-installation behavior.
2. **Custody:** whether an untrusted worker ever receives a same-repository `contents:write` token; worker broker location and every endpoint/caller; whether writer restriction covers default, release, generated, task (`refs/otto/tasks/*`), tag and coordination refs; whether worker merge is refused after a PR is approved and checks are green. GitHub branch/tag rules do not establish protection for arbitrary refs.
3. **Merge authority:** deployed broker revision and endpoint, role-to-repository/base/action allowlists, effective invocation permissions, distinct runtime roles/keys/entrypoints/policies/audit permissions, cross-signing and role-passing denies, GitHub-issued key import and RS256 rotation/rollback, quota/kill/audit continuity, and actual token grant behavior.
4. **Repository capability matrix:** for each account/repository, visibility, plan and rule profile; ordinary bot-authored PR eligibility, self-approval refusal, last-pusher/stale-review behavior, CODEOWNERS and required checks, multiple approvals, human-authored PRs, and draft-PR support.
5. **Workflow trust:** each caller's immutable repository/owner IDs, exact OIDC `aud`, `sub`, protected ref/environment and reusable workflow identity; fork/same-repository untrusted branch and unsafe-event refusal; whether untrusted code or artifacts can reach privileged jobs. No standalone IAM `event_name` condition is evidenced. Pin-bump publication checkout and actions need immutable pin decisions.
6. **Attribution readers:** complete deployed inventory of role parser, host digest/handshake, relay, schedules, boards, issue-channel readers and runbook consumers; ability to receive and independently validate a fresh principal/job/generation/operation/repository/target/object/content-bound receipt; Chairman and Lead cross-role refusal.
7. **Migration and remaining apps:** one authoritative writer per capability/repository/principal, current-generation host fencing (coordinate with RJ-6), old worker endpoint and cached-token inventory, active planning App state, exact refresh App scope and all external consumers. No retirement or deployment state is proved by this checkout.
8. **Rules and protections:** current live review/check rules, separate writer restrictions, bypass actors and effective enforcement; whether Merge has any bypass over required review/check rules; protection of all relevant refs and account-plan prerequisites.

## Offline review disposition

Technical review of the working candidate returned **HOLD**. This read does not record an allocated review event. Keep live work blocked.

1. Direct invocation and impersonation. Added a member-account invocation guard preview. Effective IAM, resource policies and ownership remain unverified.
2. Stale job and lease state. Added separately keyed generation, writer and branch checks with transactional revision conditions. The live controller must populate the records and fence the former writer.
3. Installation drift and signing. Added a metadata-only membership audit, exact version selection and narrower publication permissions. GitHub key import, rotation and rollback remain unproved.
4. Trusted readers. Added authenticated session receipts, scoped board comments, CLI and OMP watcher integration. Current assignments, schedule and relay deployment remain open.
5. Lost wakes. Missing evidence now holds the cursor. The durable journal binds receipt admission before delivery.
6. Reusable permissions. Isolated OIDC in a separate reusable workflow. Real consumer pins and claims still need scratch proof.
7. Recovery. Added a conditional transaction preview. Drain, partial failure, quota continuity and rollback must be demonstrated in isolation.

No scratch domain, production canary or deletion target is inferred from this source change.

## Follow-up to the security and robustness review

The follow-up addresses the eight findings on `b247fa21` in the offline candidate. These are engineering checks. The review stops, deployment hold and dedicated Chairman rule remain in force.

| Finding | Source change | Evidence to collect before activation |
| --- | --- | --- |
| 1. Interrupted effects | Each attempt reserves durable coordinates and quota. Only a known pre-submission refusal or an independently confirmed non-write allows a new attempt. | Abrupt termination, concurrent retries and recovery with the deployed stores |
| 2. Delayed delivery | Refresh the exact native object, receipt and assignment before each known-unsent delivery. Reconcile unknown submissions separately. | Handoff and restart with the deployed journal and adapter |
| 3. Pin identity | Pick an explicit credential mode. Verify the App, private owner, installation, membership, token scope and expiry before publication and cleanup. | Real GitHub responses, isolated Author key custody and caller configuration |
| 4. Recovery ownership | Separate operator records from runtime writes. Bind the release to the disabled writer, state, attempt, input digest and lock. Enforce one principal per caller role. | Effective IAM including alternate access paths and immutable stores |
| 5. Reader coverage | Bind CLI, watch, wake, dispatch, delivery, communications, health and Pulse reads. Under receipt policy, Quick Chat and the Lead digest demote login-only worker asks to context. | Trusted controller, relay, schedules, recipient sessions and every deployed consumer |
| 6. Merge evidence | Match the reviewed base and head, explicit stack decision, required check names and sources, and the complete pin proof. | GitHub rulesets, check producers and base movement during the final request |
| 7. Pin scope | Check the complete diff against the same base and permit only the declaration, hold and individually listed generated files. | Approved output lists and protected workflows in each consumer |
| 8. Partial results | Distinguish approvals, dismissals and merges. Preserve redacted revocation warnings and hold the scan on temporary store failures. | Audit outage, log delivery, token expiry, interrupted reviews and receipt-store restoration |
