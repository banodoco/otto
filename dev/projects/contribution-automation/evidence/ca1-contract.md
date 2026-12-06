# CA-1 — Contribution automation contract candidate

[Plan](../plan.md) · [Inputs and decisions](../inputs.md) · [Exact source/test map](ca1-source-test-map.md) · [Baseline and proof](ca1-proof.md)

## Status and boundary

This is CA-1's bounded design and source evidence, prepared on `task/contribution-automation/CA-1` from Otto `67502ac087263b859605f64278458abacc9cab20`. It is a candidate for the existing RS1/D1 stop, not acceptance of D1, implementation, consumer adoption, or permission to enable a bot. The [fresh GO](https://github.com/banodoco/otto/issues/59#issuecomment-7364900270), [reservation](https://github.com/banodoco/otto/issues/59#issuecomment-7364941785), [lane brief](../../../releases/workspace-delivery/briefs/workspace-delivery.md) and [AD-1 input](https://github.com/banodoco/otto/issues/56#issuecomment-7362999538) bound the work. Only this project's evidence and decisions change. Existing implementation, tests, assertions, tasks, other project records and GitHub settings remain source evidence.

**Recommended extraction:** one deterministic contribution policy and repository-scoped GitHub boundary in Otto, reusing its declaration, records, IDs, effects, checks, templates and guidance. Start with read-only per-repository inspection, then low-permission intake, then separately qualified planning auto-merge. Keep optional privileged claims and generated refresh local and default-off in the shared setup; neither warrants extraction in this candidate. This is an optional-extraction disposition for RS1/D1, not a deletion of their existing guarantees or a change to project Completion.

The contract separates three claims: deterministic decisions on supplied data; actual API/credential behavior; and GitHub's enforcement at merge time. Passing the first never establishes the other two. The precise unresolved cancellation race below is part of the candidate, not an accepted relaxation of “no foreign cancellation.”

## Sources and baseline

| Identity | Exact source and use |
| --- | --- |
| Otto task base | `67502ac087263b859605f64278458abacc9cab20`, tree `ce7f76df23d1ff32bc49806fb515e46c53161757`; package/source/tests at root, workspace at `dev/` |
| Dev consumer baseline | `ca595a399688a834c97cbd755d135dcea7ced882`, the exact AD-1 input; implementation and all 123 regression-method IDs are mapped in the companion evidence |
| Dev current-head comparison | `6464a139fd06a934c14b259eb8ab82e642512bde`, tree `e5a78ad0fe1d4036ae6bdab2d79dd4435c5dd874`; the contribution sources, five regressions, workflows, declarations, relevant guidance and behavioral case/run files are unchanged from the baseline |
| Marketing example | `c05b6c73394e83f2993bcbc033a0951e8de84b35`; real `piece` and `project` kinds, production/campaign pipelines and mixed record/code tree |
| Operating procedure pin | Astrid Dev `7d7fea983e689240a2d9abc9c1770a98e358024f`, through the Otto execution bootstrap; distinct from the consumer baseline |
| Installed package declarations | All three inspected workspaces declare `v0.3.0` / `2c444949cf8a691431345c2199ca7df08ca8b65c`; this is source configuration, not a verified installation or CA release |

The [source map](ca1-source-test-map.md) supplies pinned links, symbols, line ranges, blob identities, all 123 Dev methods, 32 relevant Otto controls, six behavioral cases and their historical results. No contribution test or actor/judge ran in CA-1. The source Otto documentation/proof block did run on the byte-verified base and candidate; see the proof receipt.

Three corrections to the earlier audit matter. Otto's task base already has a root `AGENTS.md`; CA-5 must use foundation's pointer. Dev now declares v0.3.0. Marketing's `projects/` holds JavaScript, Python, shell launchers and assets as well as records, so directory membership cannot establish planning eligibility. These are source observations, not live settings findings.

## One owner for each mechanism

| Concern | Existing seam and bounded addition | Owner/join |
| --- | --- | --- |
| Declaration and record identity | `otto.config` declaration parser; `otto.records`; `otto.ids.RecordRef` and `IdResolver`. Add only the optional contribution data and a declaration-only public seam needed to avoid adapter execution. No new record grammar. | CA-2 with the F-3 owner reserving shared functions |
| Policy decisions | Port Dev `eligibility_reason`, `with_verified_author`, review/issue classification and their refusals; supply explicit validated workspace/target inputs instead of Dev globals. | CA-2/CA-3 |
| GitHub transport | Extend/rebind the existing `otto.effects._api` seam for the bounded PR, files, permission and GraphQL operations. Preserve complete pagination and strict plain-file decoding from `contribution_api`. Do not add a competing provider engine. | CA-2/CA-4; remaining Dev callers retain their owners |
| Effects and receipts | Reuse `Guard`, `Effect`, `Receipt` and dry-run semantics where they fit. Remote reconciliation still needs domain checks; a generic effect or comment marker is not authority. | CA-3/CA-4 |
| Required checks | Keep current full required checks. Consume the existing check registry; selective routing belongs to CI, and no contribution policy manufactures a green result. | CA/CI join |
| Startup and forms | Contribution supplies pinned callers, local policy and preflight requirements through F-3; templates through F-4. It does not create another installer, importer or root pointer. | CA-4/CA-5 after foundation gates |
| Guidance | Reconcile existing merge/review/land/green/intake procedures; add only the missing read-only queue sweep. Publish through F-2's accepted inventory and operating-layer shape. No new run-contract text. | CA-5 with F-2/F-3/F-6 and RD-3 |
| Release/lane authority | Consume canonical records and the accepted RD-1/RD-4 protected-field contract. No separate lifecycle or inference of run/publication authority. | Delivery owns the semantics |

`otto.effects._has_marker` only tests body-marker presence; it does not authenticate the poster. `load_workspace(..., validate_registrations=False)` still imports and executes an adapter. Neither is a security shortcut. The exact source and tests proving these current boundaries are in the map.

## Trusted identity and data contract

The following are logical fields and invariants, not a shipped CLI or accepted TOML spelling. Otto's current schema is closed and has no contribution section. CA-2 must extend that parser once, with F-3 coordination, rather than invent a second policy file/parser.

| Input group | Required identity and invariant | Refusal |
| --- | --- | --- |
| Executing implementation | Immutable Otto source/release commit and distribution identity; reusable workflow and actions pinned to reviewed immutable source. The installed policy version and workflow contract must agree. | Missing/moving pin, mismatched package/workflow identity, unavailable schema capability |
| Trusted workspace source | Repository ID/name, trusted source ref resolved to a full commit/tree, workspace-relative root, declaration blob, record/adapter source identity if used. Source selection is controlled by the trusted caller, never PR prose or a candidate pin. | Candidate-selected source, unresolved root, missing plain source, source movement before write |
| Destination | Explicit GitHub repository ID and canonical full name plus an exact permitted base branch. Initial examples select only `main`; no wildcard or implied release branch. Compare trusted caller repository context with API base repository and branch. | Same branch name in another repo, same SHA on another branch, retargeting, malformed or missing identity |
| Candidate | Positive integer PR number, node ID, API-author ID/login/type, head repository ID/name/SHA, base repository ID/name/ref/SHA, state/draft, labels/body, changed count, file/rename inventory and current auto-merge request identity. | Partial/malformed response, inconsistent node/number/repository, unavailable head/base, changing relevant fields |
| Local opt-in policy | Enabled capabilities, eligible record/file types and bounded document paths, protected fields/sections, intake vocabulary/review owner and optional explicit cross-repository canonical-record relation. Defaults grant no write capability. | Unknown policy keys/types, unresolved review ownership, cross-repository reference inferred only from text |
| Authorization/protection evidence | Current permission response for the same author ID/login and exact destination; configured required checks/reviews and no-bypass planning identity. Secret names and required scopes may be recorded, credential values may not. | Read/none/unknown permission, revoked or mismatched author, unknown protections, missing required result, unverified write setup |

Repository root and workspace root are distinct. A repository-relative file is formed from the trusted workspace-relative root plus its canonical workspace record path; normalize neither attacker traversal nor case differences into permission. Dev's local `repository_identity` helper rejects a nested workspace root that differs from the Git root and accepts explicit overrides: it is not sufficient independent target evidence for Otto `dev/`.

**Execution boundary.** Candidate code, adapter, workflow, config and package pin are never executed or installed with a write token. Read candidate Markdown/blobs only as bounded data. Use the existing declaration parser without adapter import; the existing `load_skill_config` demonstrates that separation but is not a contribution API. Candidate record content is interpreted with trusted schema/reader semantics, never by loading its `otto.toml` or importing from its checkout. For an adapter-backed workspace, resolve required authoritative records in a separate read-only process/job from the exact trusted source, with no write credential available; otherwise report that record shape unsupported. The writer uses only pinned shared code and a strictly validated data projection, revalidating its source identity and required API facts. It must not import workspace modules or trust a candidate-supplied artifact as that projection.

An inspect receipt reports source identities, exact target/candidate, capability, decision (`eligible`, `held`, `unsupported` or `error`), reasons, reviewed/proof evidence actually found, observed request owner and accountable next action. These are proposed result semantics, not an approval store. Do not retain tokens, execute receipt text, or treat a receipt from an older head/source as permission. A read-only aggregate returns distinct repository results and explicit failures; one failed repository does not disappear or borrow another repository's configuration or token.

## Conservative planning policy

Retain the existing verified-author, draft, exact `hold` label, exact body phrase, complete pagination, rename-source, canonical-path and release-patch refusals. The permission response, not PR association alone, establishes write/admin access. Missing, mismatched, boolean, unknown or revoked identity is not authorization. Labels and bodies are untrusted data and never shell text.

Add the missing **exact destination** and **file/record-type** gates. Eligible files must be ordinary text blobs with verified Git mode, belong to a trusted declared record/document class and have a complete interpretable diff. A `.md` suffix alone is insufficient. New or removed authority-bearing records, renames of those records, executable modes, symlinks, submodules, unknown assets, arbitrary nested files, code, adapters, workflows, declarations, pins, templates, skills and generated-output ownership cannot qualify by being beneath a planning directory. If API patches are absent or cannot establish coverage, hold or fetch exact plain base/head blobs and compare conservatively; do not silently accept omitted content. Do not execute candidate renderers to interpret it.

Protected content includes accepted scope and completion, owner/run-go/start, role/merge/publication authority, review budget/consumption and acceptance, release/lane membership, canonical branch/landing policy, holds and permission/pin changes. Retain Dev's release `Kind`, `State` and Included plans protections. The concrete field/section selectors come from trusted local policy and the accepted delivery contract, using Otto's existing Markdown/record readers. Duplicate/ambiguous headers, unknown lifecycle format or changes that cross a protected selector are held. Until RD-4 supplies agreed selectors, unresolved authority-bearing record classes remain held rather than guessed. Marketing publication/contact/spend approval, destination handles and Posts approval/status cells are protected local content; a contribution action can never publish them.

Unresolved questions written as **pending** in an already queued project are data, not automatically a PR-wide hold. A PR that would accept scope, assign authority or approve publication is held. This preserves the purpose of `planning-pr-holds` while distinguishing recording a pending decision from resolving it. Parsing cannot prove the intent of arbitrary prose; full required review and local authority remain necessary even when known structured fields are unchanged.

### Explicit policy-delta boundary

The original `test_allowed_associations_and_paths` accepts broad example paths such as `plans/a.md`; `test_release_branches_and_issues_changes_are_eligible` accepts branch/issue table edits; `test_state_in_non_brief_release_files_is_eligible` accepts State edits in a lane brief and decisions file. These positive assertions are real compatibility evidence. A narrower record-type gate and protected lane fields can disagree with them at a new combined API.

CA-1 changes none of those tests. Keep all original IDs and assertions as the old-policy baseline, and add separate proposed-policy positive/negative controls. RS1/D1 must distinguish benign existing branch/issue evidence from authority-changing edits and record any intentional old/new behavior difference. A later author may not silently change fixtures, omit a legacy positive, call a failure “preserved,” or build a compatibility framework solely to hide that difference. Assertion/fixture changes still require the lane's explicit disposition. Until that is settled, broad legacy eligibility is not permission for the new write path.

## Three concrete workspace examples

These are source-backed read-only examples and proposed policy outcomes, not enabled bots or executed test cases.

| Workspace and exact target | Canonical identity/path | Positive inspection example | Negative control |
| --- | --- | --- | --- |
| Dev; `banodoco/astrid-dev`, repo `1446259613`, workspace `.`, base `main` | `project:117` → `plans/117-workflow-cli/plan.md`; numeric ID and folder locator are different | A verified writer corrects non-authority prose in an explicitly allowed document; resolve project references using the existing ID policy, report eligibility only after all guards | Same bytes to `release/17/main`, `scripts/*.py`, a renamed out-of-bound source, or changed release State/Included plans: hold |
| Nested Otto; `banodoco/otto`, repo `1471075158`, workspace `dev`, base `main` | `project:contribution-automation` → workspace `projects/contribution-automation/plan.md` → repository `dev/projects/contribution-automation/plan.md` | Read a project evidence-only correction under an explicitly declared text class, keep its board and identity, report the exact target and next action | Root `projects/...`, package `otto/...`, a changed `dev/otto.toml`, or altered lane Go/membership: hold; never accidentally strip `dev/` |
| Marketing; `banodoco/astrid-marketing`, repo `1472041076`, workspace `.`, base `main` | `piece:astrid-extension-showcase` → `projects/astrid-extension-showcase/README.md`; it is not a project pack | Read-only queue inspection can identify the piece, owner, production/campaign links and an editorial correction. Write policy stays disabled until that record class and local protected fields are accepted | `src/director.js`, `importable/local.sh`, `v17/reproduce.py`, a Posts approval change, or a request to publish/contact: hold; no conversion from piece to project |

All three use their own declaration and exact repository context. A PR mentioning another repository may supply a link for a reviewer; it does not change the target or authorize a cross-repository action. Marketing's production and campaigns pipelines remain domain structure, not merge authority.

## Intake, review and the read-only queue

Issue intake retains its current restricted effects: read the live issue, ignore PRs and bots, recognize the configured title vocabulary, derive only real declared IDs from About, add at most five total plan/gap labels under the Dev policy and never post/edit/close/remove. Preserve the duplicate-label 422 reread and transport-error distinction. Other workspaces map their declared kinds explicitly; do not hardcode `Plan NN` as the generic identity model.

Review intake keeps scope, implementation and completion routes. Resolve the authoritative project at an exact trusted source; candidate owner text does not confer ownership. A new scope request needs the real pack files, implementation/completion needs the recorded owner, and completion needs the matching assessment and modified plan. Add/remove only the configured automation-managed review label under accepted reconciliation policy and post the bounded queue acknowledgement. “Queued” is not approval, reviewer assignment, successful checks or merge. Unknown/malformed records or an unresolved reviewer produce an actionable hold. Never approve a PR through intake. Current `needs-review` cleanup uses a declared managed label, not a per-label actor attestation; do not portray it as a stronger ownership primitive.

A queue sweep only lists explicitly configured repositories and complete paginated PR inventory, preserving exact repository/number/head/base, source policy, project/piece identity, CI/review evidence, owner and next action. Held, failed, draft, stale, superseded and missing-setup items remain visible. A stale assessment is not current proof. Age or a title match never closes a PR, deletes a branch or supersedes custody. Existing GitHub issues/PRs/boards remain the state; no service, scheduler, model-driven eligibility engine, new role or shadow queue database is needed.

## Reconciliation and the actual race boundary

For a future accepted planning write path, inspect the exact repository/PR, all file pages, author permission and trusted policy. Reread relevant PR metadata, head/base repository/ref/SHA, author and auto-merge owner after pagination; reread authorization and trusted source. Any mismatch invalidates that decision. Immediately before a permitted mutation, recheck current ownership/state. Use one concurrency key per repository/PR/capability, but do not claim that workflow concurrency serializes other Apps or people.

| Current observed request | Current decision | Allowed intended outcome after guards |
| --- | --- | --- |
| None | Eligible and separately enabled | Enable squash auto-merge for this exact PR/head; never directly merge |
| Own dedicated App | Eligible, unchanged identity | No-op; do not replace the request |
| Own dedicated App | Held, revoked, stale or failed inspection | Fresh exact-identity read, then only the reviewed owned-cancellation path; uncertainty remains visible |
| Foreign actor or unknown owner | Any | Preserve it; report hold/conflict when applicable; never cancel or replace based on PR author or a marker |
| Closed/merged PR | Any | No mutation; report actual state |
| Read/mutation result unavailable or ambiguous | Any | No new enable; do not report success or invent rollback. Read exact resource before any retry; if ownership/outcome cannot be established, stop and name the operator action |

**API facts checked on 3 December 2026:** [GitHub's enable input](https://docs.github.com/en/graphql/reference/pulls#enablepullrequestautomergeinput) exposes `expectedHeadOid`; the current Dev workflow does not send it. The shared enable request should supply the inspected head and refuse unsupported behavior rather than drop the guard. [The disable input](https://docs.github.com/en/graphql/reference/pulls#disablepullrequestautomergeinput) has no expected-owner/request-identity precondition. Stack-wide operation is outside this contract; keep `includeStack` false. These schema facts are documentation evidence, not an executed API guarantee.

**Inference and unresolved limit:** a final reread cannot make a later disable conditional on the owner observed by that reread. A person could replace the App's request in the intervening window. Likewise, expected head does not atomically bind base ref, permission, labels or policy source, and an outage may prevent canceling an already enabled request. Thus static sources and mocks cannot establish unconditional no-foreign-cancellation or immediate revocation. This is unsupported for strict concurrent-writer semantics and must be raised to RS1/D1 and the live gate; it is not silently accepted as “safe.” If the required guarantee cannot be met with an accepted venue/control, leave that automatic write path disabled and retain manual handling. Read-only and low-permission work can proceed within their own guarantees.

**Manager disposition after RS1 finding 1:** The owner accepted this safe-off as design on 3 December 2026 ([#59 owner decision](https://github.com/banodoco/otto/issues/59#issuecomment-7390264667)). Until an accepted control and venue establish the required guarantees, the entire shared planning auto-merge capability is unavailable: no workflow or other automation may enable a request, cancel a request, or claim to maintain policy over an already enabled request. This covers absent-to-foreign replacement before enable, own-to-foreign replacement after the last read, timeouts/unknown mutation outcomes, and post-enable head/base/hold/permission/policy changes. Existing local automation is not modified by this project. Any observed outstanding request is handled manually by its current owner/operator; a future shared implementation may prepare disabled setup and read-only reconciliation only. This is the accepted safe-off scope for CA-4, not proof of strict reconciliation, not approval of D2 or live setup. Reopening the write scope requires a further explicit owner decision plus evidence for the mutation boundary and enabled-request lifetime; an expected head alone is insufficient.

For accepted best-effort reconciliation, the receipt must distinguish observed own cancellation, observed foreign no-op, attempted-but-unconfirmed cancellation, enable refusal and unknown outcome. Do not collapse all into “success.” Permission changes are not currently a workflow trigger: the operator must inspect/reconcile outstanding requests on revocation through the accepted workflow/manual route. A future sweep is not atomic revocation. Required checks/reviews and an App without bypass remain independent constraints; no missing/skipped/failed required result becomes green and no direct-merge fallback is allowed when enable fails.

## Thin workflows and setup

The proposed integration uses a small pinned caller per existing responsibility: issue intake, review intake and planning reconciliation. A caller supplies trusted repository/workspace/target binding, event types, exact shared workflow identity, bounded permissions and named opt-in variables/secrets. Policy, pagination, classification, revalidation and reconciliation belong to the shared package, not copied YAML shell programs. Separate responsibilities keep credentials separate; sharing code does not share an App or bypass.

| Responsibility | Maximum intended scope | Execution restriction |
| --- | --- | --- |
| Read-only inventory/resolution | Contents/metadata/PR reads for explicitly selected repos | No mutation endpoint; exact per-repo errors; no write credential in adapter resolution |
| Issue intake | Contents read; issues write for that repository | Only known label read/create/add calls; no comment/edit/close/remove |
| Review intake | Contents read; issues write and current required PR-write scope | Only managed queue labeling/acknowledgement; no approval/merge; narrow identity and currentness checks |
| Planning auto-merge | **Unavailable for activation pending accepted owner control and venue** | No automated enable, cancel or enabled-request reconciliation. Only disabled setup preparation and read-only inspection; no direct merge, stack action or live change |
| Claim/generated identities | Not included in shared setup | Keep existing local paths and permissions unchanged |

Privileged jobs use trusted base/default-branch callers, immutable shared code, no candidate checkout/cache/artifact execution and `persist-credentials: false`. Dependency installation occurs without write credentials; write steps use an isolated directory/import path with only the pinned shared implementation. Read-only resolution artifacts are typed data bound to trusted workflow run/source, not arbitrary scripts or attacker-selected downloads. Source-policy/workflow changes are themselves ineligible planning changes. Minimal secret exposure and masked errors must be proved with fake faults and, separately, an authorized venue; ordinary logs or Git configuration must not retain credential values.

CA-4's foundation hook first previews the exact caller/config delta and reports prerequisites: pinned distribution/workflow agreement, actual repository/workspace root, target branch, required checks and independent reviews, auto-merge setting, no-bypass dedicated App identity, repository restriction, secret names and reviewer ownership. Unknown or absent prerequisites leave writes off. It reads no secret values and changes no live rules, installations or settings. Preserve foreign/local files and show rollback as disabling the local opt-in/caller and restoring the previous released pin through ordinary review, with outstanding owned requests inspected separately. Revoking a secret does not prove outstanding requests were canceled.

## Optional extraction decisions

| Candidate choice | Evidence and consequence | Required retention |
| --- | --- | --- |
| **Defer claim extraction; shared default disabled** | Dev `verify_claim`/`verify_live_claim` is useful, but its `handle_run` directly merges through a distinct protected-main/CI/App path and has narrower assumptions. No second consumer need or live equivalence has been proven. Ordinary planning must never inherit that bypass. | Keep `claim-project.yml`, `claim_project.py`, all 34 original claim-file tests and manual claim route. Generic plain-file reader controls in that test file remain relevant to CA-2/3. Any later extraction needs RS1 scope acceptance, exact CI/protection/currentness/race proof and owner enablement. |
| **Defer generated-refresh extraction; shared default disabled** | Dev `docs.yml:70–209` executes sync/check before minting the write token, verifies declared paths, entire dirty tree and Git config, disables hooks/signing for commit/push, and distinguishes a moved-main race from other push failure. It is not a small generic auto-merge effect. | Retain every existing safeguard and source check. CI owns documentation/test-routing portions; `vision-consumer-contract` and `publish-vision` stay Astrid-local. No blanket docs.yml deletion or public-feed change. |

Manager disposition for this candidate: retain claim and generated refresh locally, not extracted or enabled by the shared package. Preserve their local files, safeguards, permissions and every original assertion. The shared package must not satisfy a claim/refresh requirement by pointing to mapped source/tests alone. This is a proposed bounded D1 disposition; owner acceptance of the extraction boundary and whether this retention satisfies Completion remains open. Until accepted, CA-6/AD-3 must report the optional requirement as **deferred/unproved**, name the local owner and unchanged baseline, and must not mark it satisfied. No approval or deletion follows implicitly from package reuse.

## Named acceptance and race cases

These are proof obligations for CA-2 through CA-6, not tests run or invented passing IDs. Existing controls below are exact source-method families in the map; uncovered cases require new focused controls through the existing test framework.

| Case | Positive or negative discriminator and required result | Existing control / missing proof |
| --- | --- | --- |
| P01 planning positive | Verified writer, exact target, explicit safe text class, complete unchanged snapshot and gates → inspect eligible; enable only with separate opt-in | Auto-merge allowed paths, realistic paragraph and author write/admin controls; combined type/target proof missing |
| P02 explicit holds | Draft, exact hold label or Owner decision needed phrase → hold; pending project questions alone do not become a fabricated hold | `test_draft`, `test_hold_label_is_exact`, `test_body_phrase_is_exact_and_anywhere`; `planning-pr-holds` |
| P03 verified identity | Public read/none, mismatched ID/login, bool/missing identity or unknown role → no trust | Author tests; new revoked-access recheck control |
| P04 target isolation | Same head SHA but different repository/base branch, retargeted PR or fork owner mistaken for author → no write | Claim eligibility/fork-owner controls; ordinary target guard missing |
| P05 canonical path/type | Traversal, backslash, case lookalike, executable/symlink/non-plain entry or code under projects → hold | Existing path/plain-file refusals; new mode/type controls |
| P06 pagination | Disallowed later-page path/rename, duplicate filename, count mismatch or exhausted bounded listing → no eligible result | `JsonInputTests`; transport bound remains explicit |
| P07 patch/rename | Missing/empty/incomplete protected patch, unknown rename source, release rename or unusual line break → hold | Existing release/rename/line-break controls |
| P08 protected authority | Owner/go/budget/membership/pin/approval mutation, ambiguous header or candidate self-authorization → hold | Dev release-field controls; accepted new policy delta and local selectors needed |
| P09 code provenance | Candidate changes adapter/config/workflow or poisons import/cache/artifact → no candidate execution or write-token exposure | Source trust boundary only; isolated-process/workflow controls missing |
| P10 nested/other shapes | Dev numeric ID, Otto dev-relative slug and Marketing piece resolve distinctly; mixed code refuses | Existing configured-root/ID tests plus three concrete fixtures required |
| I01 scope and owner routing | New complete scope pack queues; exact live owner implementation/completion queues without approval | Review classification/event controls |
| I02 invalid/stale review | Unknown/malformed plan, body-owner decoy, wrong assessment or lost owner → refuse/remove only managed stale state | Review negative/stale-label controls; final snapshot race controls needed |
| I03 issue boundary | Known About IDs and vocabulary add labels only; unknown IDs, shell text, footer, bots/PRs, repeated edits do not widen effects or exceed cap | All issue-intake classes |
| I04 label-create race | Another actor creates the label between GET and POST → reread on conflict; never edit foreign label properties | `test_a_label_made_by_someone_else_in_the_meantime_is_not_an_error` |
| R01 unchanged repeat | Already eligible own request or already queued item → no duplicate effect; preserve current identity | Review already-labeled branch; new reconciliation idempotence controls |
| R02 lost eligibility | Own request with new draft/hold/revocation → revalidate ownership and follow accepted cancellation policy | Permission-failure shell control only; new ordinary/revoked controls |
| R03 foreign ownership | Manual/other-App/unknown request → no cancel/replace, including failure recovery | Existing shell own/foreign control; no live race proof |
| R04 snapshot movement | Change head/base repo/ref/SHA, labels/body/state/count/owner during pagination → discard decision | Current workflow reread and claim head/main tests; new complete-tuple fault cases |
| R05 permission movement | Access revoked or response errors between first lookup and final check → no enable; actual cancellation outcome recorded | Author validation and shell error control; deterministic time-of-change mock required |
| R06 mutation head race | Head changes after final read → enable uses expected head, failure never falls back to merge | API schema supports field; new fake/authorized transport proof required |
| R07 request-owner race | Foreign request replaces own after last read and before disable → strict no-foreign-cancel is unproved; block live path without accepted control/disposition | API lacks ownership precondition; explicit RS1/live limitation |
| R08 timeout/outage/retry | Lost response/403/429/5xx or failed cancellation → unknown/refused receipt, exact-resource reread before retry; no broad retry or fake success | Existing transport/effect error controls; qualified shared PR behavior missing |
| R09 cross-repo/capability | Reused PR number, token/config from repo A on B, wrong capability or stack request → refuse; independent aggregate error remains visible | New controls required; no broad multi-repo token assumed |
| R10 gates | Missing/failed/skipped required check, missing review/protection, already-mergeable enable failure → no invented pass/direct merge | Required-gate dependency and current no-direct-merge workflow; live protection proof pending |
| O01 disabled claim/refresh | Shared opt-ins absent → neither code path writes, even for apparently valid input | Existing local claim/refresher controls preserved; default-off integration control required |

## AD-1 disposition and handoff

| AD-1 requirement | CA-1 disposition | Receiver / unsupported part |
| --- | --- | --- |
| 1 — Immutable CA-6 handoff and old/new guarantees before removal | Exact current workflow/script homes mapped; future handoff must name released commit, caller/policy diff, test-ID comparison and rollback | CA-6 → AD-3; no release identity or landing window selected here |
| 2 — Preserve five regression files / 123 methods | Every method mapped; original blobs/assertions untouched; static baseline distinct from results | CA-2/3/4 and AD-3; no new passing baseline or future IDs claimed; literal workflow fixture rewiring requires disposition |
| 3 — Refusals, verified author, current target/snapshot, owned reconciliation, split privilege and checks | Retain baseline; add exact target/type/source guards and head-conditional enable | CA-2/4, RS1; absolute no-foreign-cancellation across the final API race and immediate revocation are unsupported, not waived |
| 4 — Other contribution_api callers | Keep file until boards/release_branches/release_issues have supported owners; Plan117 `_dev_api` already uses `otto.effects._api` | CA-2 transport owner and AD-3 coordinate function-by-function; no deletion assigned by CA-1 |
| 5 — Optional claim stays local/default-off | Recommend defer extraction; preserve all source assertions and separate privileged path | RS1/D1 disposition; no claim activation or owner approval inferred |
| 6 — Mixed docs.yml ownership | Recommend defer refresh; preserve CI routing, public vision feed and actual App-consumer check | CI owner and Astrid-local publication owner; no blanket workflow retirement |
| 7 — Guidance/forms and six actor cases | Existing authority/identity/holds mapped; historical three-pass/three-fail case summary retained without recategorizing failures | CA-5/6; actor-run authority pending; no fresh actor adherence claim |
| 8 — Thin callers, permissions, rollback and separately labeled proof | This contract defines the proposed handoff fields and privilege split | CA-6/AD-3 and owner D2; scratch venue, live credentials/settings/security and released-package proof not available here |

Report these unsupported items to otto-contribution-manager for relay to otto-adoption-manager; do not change another project's records. Foundation F-3/F-2 and delivery RD-4 still own their interfaces. The inspected F-1/RD-1 evidence is a candidate join, not accepted implementation authority; unresolved names or active-state semantics are not decided here.

## RS1 disposition and remaining owner decisions

The manager has recorded the strict safe-off boundary for the entire planning-write capability and a source-linked compatibility proposal in [inputs.md](../inputs.md#rs1-finding-dispositions). This keeps enable, cancellation and enabled-request lifetime out of shared activation until an accepted control/venue exists; it does not claim that the original planning-write design is proven. Read-only inspection and disabled setup preparation remain the only possible near-term scope.

The owner accepted the legacy-positive and workflow-fixture matrix, trusted class selectors and migration rule as design in [#59](https://github.com/banodoco/otto/issues/59#issuecomment-7390264667); delivery RD-4 owns protected fields, and those result classes remain held pending RD-4 acceptance. Original assertions remain intact. D1's extraction-boundary decision is closed; whether retained-local claim/refresh satisfies Completion is documented separately and no shared extraction is authorized. D2 continues to own any authorized live proof venue/identity/settings; no D2 authority is implied here. Static schema, sequential mocks and a dedicated App do not prove an atomic owner comparison.

The project may proceed only on a separately accepted read-only/intake subset after the accountably owned scope decisions are recorded. No decision here grants a CA-2 implementation GO, consumer pin, live bot/ruleset change, or release/adoption authority. Foundation, delivery and validation joins remain function-level gates; do not invent parallel engines or permissions.

This is the project's already declared RS1, not a commissioned extra review. CA-1 leaves no implementation reservation, makes no consumer pin, opens no PR and merges nothing. The [proof receipt](ca1-proof.md) records exactly what was shown and what the manager must still prove on the pushed and merged heads.
