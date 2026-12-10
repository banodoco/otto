# DT-1 — Dispatch inventory and evidence

**Author:** transitions-dispatch-DT-1, for transitions-dispatch-manager. **Run:** `otto-organisations-2026-12`. **Task:** inventory and contract, read-only on code. **Output:** this file and [contract.md](../contract.md). **Branch base:** `737ceadf7a0b139d3eed51942d23de548d83f7f8`. No PR, code change, task tick, merge, consumer pin, live normalization or publication is part of this task.

## 1. Dispatch sources and evidence labels

**Observed code** below means a connector read at the full immutable pin, not a local execution or a live proof. **Upstream disposition/report** means a source ledger, issue/PR or board receipt, not a rerun here. **Recorded owner decision** means the project's cited input/brief wording. **Specification** means the DT-1 proposal. **Unverified external claim** is never promoted into a proven capability.

### Re-pinning the planning sources

| Source | Planning identity in inputs.md | Dispatch observation on 10 December 2026 | Difference |
| --- | --- | --- | --- |
| Otto main | `3d1bf1661732c0a8d096a7fe901f6a864df3a434` | `72bb074507fc07faac59c135bf8312bc2aa12484` | Advanced. All current Otto source/line citations here use the dispatch pin. Task base remains the separately authorized `737ceadf7a0b139d3eed51942d23de548d83f7f8`. |
| Otto v0.3.0 tag | `2c444949cf8a691431345c2199ca7df08ca8b65c` | Git tag ref resolves directly to that same commit | Re-verified, unchanged; a tag identity does not prove a new candidate installed. |
| astrid-dev main | `c1561bea6874c411f541755097db4526bc131465` | `379d61682c0dcaa710fa494f2bd4dafb3a8e419a` | Advanced; 13 registered commands and 231 observed transition test methods, not the planning 11/25. |
| Plan 117 branch | `04016c34f7433c825e9065dd571d73e182cc4f4e`, then unlanded | `project/117-workflow-cli` now 404; old commit still resolves. PR #2665 merged at `03c0903fb3b892e47d83d04a2fc92f0dc934dc4a`, source head `7745312aef2c48612ff55897dee738e50dda88a8` | Landed. Compare landing to dispatch main: ahead 1086, behind 0, landing is merge base. Old branch is not invented or recreated. |
| Astrid Marketing main | `c9a62f9a1add8f298c00b090d0a94fab8f43eb87` | `ff9a8107951c5619404c9fd6dac80c02191f2b08` | Advanced; adapter 369 lines rather than 351 and package Posts has independent Deliverable rows. |
| 7 December Dev amendment example | short `6ca8dd6b`, `fix/accept-two-repository-cards` | Historical commit resolves to `6ca8dd6bc6991c617ffe99a019260641b2cf24a5`; branch now 404 | Historical measurement only; not the source frozen for this inventory. |
| 7 December Otto engine example | short `e06be5e` | Historical commit resolves to `e06be5ea5c5af62314684e897e667752d3cb26ce` | Historical example only; current engine read at dispatch main. |
| Consumer package pins | Not a new candidate | Dev otto.toml:3–5 pins v0.3.1 / `c9769e72a1339ca8dcfd9b360374b27e7bab82f9`; tag ref re-verified. Marketing otto.toml:5–7 still pins v0.3.0 / `2c444949cf8a691431345c2199ca7df08ca8b65c` | Neither consumer is claimed to run the proposed declarations. |

The worker procedure stays at the dispatch-authorized `16146226611552b125b227b1c8d9b9d4ae3624bc`; it is not silently replaced by current astrid-dev main. Otto's bootstrap/brief/task/inputs were read at `72bb074507fc07faac59c135bf8312bc2aa12484`. The project branch and newly created task branch both matched the specified base before work.

### Source keys used by every table

These keys supply repository, full commit and path; a range such as `D:2394–2413` means positive one-based source lines at exactly that pin, not a moving main link. References to other paths inherit the same repository pin stated in their table. Links can be opened at the source and the cited line range.

| Key | Immutable source |
| --- | --- |
| D | [astrid-dev scripts/otto_dev.py](https://github.com/banodoco/astrid-dev/blob/379d61682c0dcaa710fa494f2bd4dafb3a8e419a/scripts/otto_dev.py) |
| DT | [astrid-dev scripts/test_dev_transitions.py](https://github.com/banodoco/astrid-dev/blob/379d61682c0dcaa710fa494f2bd4dafb3a8e419a/scripts/test_dev_transitions.py) |
| DF | [astrid-dev templates/submit-formats.json](https://github.com/banodoco/astrid-dev/blob/379d61682c0dcaa710fa494f2bd4dafb3a8e419a/templates/submit-formats.json) |
| H | [Historical landed Plan 117 scripts/otto_dev.py](https://github.com/banodoco/astrid-dev/blob/03c0903fb3b892e47d83d04a2fc92f0dc934dc4a/scripts/otto_dev.py) |
| O | [Otto source tree](https://github.com/banodoco/otto/tree/72bb074507fc07faac59c135bf8312bc2aa12484); each Otto entry names its file |
| M | [Marketing source tree](https://github.com/banodoco/astrid-marketing/tree/ff9a8107951c5619404c9fd6dac80c02191f2b08); default source is scripts/workspace.py unless another path is named |
| P117 | [Plan 117 tasks](https://github.com/banodoco/astrid-dev/blob/379d61682c0dcaa710fa494f2bd4dafb3a8e419a/plans/117-workflow-cli/tasks.md) |
| TASK | [DT-1 task criterion](https://github.com/banodoco/otto/blob/72bb074507fc07faac59c135bf8312bc2aa12484/dev/projects/declared-transitions/tasks.md#L18) |

Recorded owner decisions: inputs.md Owner decisions D1–D4 and the 7 December amendment at the Otto dispatch pin. Read-only prior-art issues #40, #44, #45, #46 and #48 were re-read in full: all remained open. They support, respectively, relationship/view friction, starter discovery, field/table checks, pin/CI reuse and transition/authority friction; their proposed solutions are not accepted implementation requirements. [Otto #71](https://github.com/banodoco/otto/issues/71) was also read, remains open and supplies a concrete duplicate-send failure. X tier/access, actual credentials and a live Discord channel remain unverified. No external service claim is required for this documentation card.

## 2. Evidence-rule divergence and the dispatcher ruling

The [BLOCKED source report](https://github.com/banodoco/otto/issues/131#issuecomment-7572142628) identified a conflict between the strict DT-1 criterion and current Dev tests. The [dispatcher RULING](https://github.com/banodoco/otto/issues/131#issuecomment-7572193488) selects option (1): specify the strict criterion, record current simplified outcomes as named divergences in **both** documents, and make no test/outcome change here. It flags the ruling for the orchestrator's review. RS1 reviews the result before DT-2. An authorized later assertion change belongs to **DT-5's trial owner**, not this author.

| ID | Normative strict rule | Observed dispatch source and test | Historical source / disposition |
| --- | --- | --- | --- |
| DIV-1 | Holder READY-PROOF AND separate merge proof; either missing refuses | D:4038–4041 only validates READY URL if supplied; D:4060 writes `none`; ordinary unclaimed card allowed. DT:1261–1276,1765–1774 require those simplified outcomes. | H:1592–1605 binds holder/board/run/branch; H:1812 and 1825 require both items. |
| DIV-2 | Focused proof identifies exact merge/candidate and real passing outcome, or a named authorized exception | D:3880–3927 accepts exact or descendant head and warns on incomplete/non-success. Accept D:4484–4534 checks metadata plus narrow alternatives. DT:1298–1335 tests warning behavior. | H:1634–1658 has Actions OR board receipt for the second item; H:1665–1796 validates focused scope/results. |
| DIV-3 | Reread Actions id/status/conclusion/head/attempt after jobs/logs | Current D has no run-attempt/jobs/logs validator for close/accept. String/source inspection, not a live run. | H:1797–1801 rechecks run after the detailed read; changed attempt refuses. |
| DIV-4 | Repository origin, fetched plan/task refs and exact ancestry are preserved | Close uses live REST refs (D:4042–4055); `--checkout` is accepted-not-used (D:5037–5041). `_dev_branch_tip` remains for other consumers (D:3665–3669). | H:1548–1559 checkout identity, H:1576–1580 fetched ref, H:1821–1824 ancestry. A different venue needs reviewed equivalence. |
| DIV-5 | Canonical recorded closer actor, applicable cleanup attestations, ACCEPT/tree match or explicit review-not-needed | D:3976–3990 warns on unrecorded session. D:4059–4067 copies free review text and records branch state without checking cleanup. DT:2416–2438 accepts unknown cleanup prose. | H:1826–1831 cleanup flags/task ref absence; H:1832–1854 ACCEPT or explicit not-needed. Branch-retained standing rules remain local and require exact contained tip/evidence, never a false deletion claim. |
| Retained | Immutable PR source head per required repository | D:5846–5946, especially 5909–5930 | H:2473–2546, especially 2525–2546. Squash/rebase merge SHA must not replace the source `head.sha`. |

Merged [Dev PR #3045](https://github.com/banodoco/astrid-dev/pull/3045), merge `afad36d3109c718c9ca1b5b54d14ac361e86f57d`, explicitly lists these KEEP/WARN/DROP changes. Current `agent/shared/workstreams/close-task.md:51–57,79` agrees. That is an **observed upstream change**, not newly read owner wording. The current task and ruling require a stricter future specification. Neither document claims unchanged parity or that the required historical checks currently run.

## 3. Complete astrid-dev callback inventory

The source section begins at D:388. Direct registrations are D:6260–6353: **13 rows**, including the `manager-launch` alias; `task-release` and `task-accept` were added since the planning inventory. The following table inventories the actual command registrations, not an assumed list of eleven.

| Command | Registration | Arguments | Guards | Effects |
|---|---|---|---|---|
| `plan-new` | 6263–6266 | `_dev_new_args` (717–718) | slug-free: `_dev_slug_free` (668–670) | `_dev_new_effects` (704–710) |
| `plan-ready` | 6267–6268 | `_dev_plan_args` (713–714) | readiness: `_dev_readiness` (518–574) | `_dev_ready_effects` (592–617) |
| `plan-claim` | 6269–6277 | `_dev_claim_args` (5004–5009) | recorded-role: `_dev_role_guard` (975–983), `_dev_claim_role` (1002–1003); readiness: `_dev_claim_ready` (2100–2124); review-limits: `_dev_review_limits_at_claim` (2127–2151) | `_dev_claim_effects` (2289–2348) |
| `manager-launch` | 6278–6286 | `_dev_claim_args` (5004–5009) | recorded-role: `_dev_role_guard` (975–983), `_dev_claim_role` (1002–1003); readiness: `_dev_claim_ready` (2100–2124); review-limits: `_dev_review_limits_at_claim` (2127–2151) | `_dev_claim_effects` (2289–2348) |
| `task-claim` | 6287–6294 | `_dev_task_claim_args` (5017–5019) | recorded-role: `_dev_role_guard` (975–983), `_dev_task_claim_role` (990–999); dependencies-and-holder: `_dev_task_claim_guard` (2394–2413) | `_dev_task_claim_effects` (3353–3397) |
| `task-close` | 6295–6298 | `_dev_task_close_args` (5022–5041) | close-task: `_dev_task_close_guard` (4184–4186) | `_dev_task_close_effects` (4189–4212) |
| `task-release` | 6299–6304 | `_dev_task_release_args` (3551–3555) | recorded-role: `_dev_task_release_role_guard` (3431–3438); holder-and-reservation: `_dev_task_release_guard` (3451–3486) | `_dev_task_release_effects` (3513–3548) |
| `task-accept` | 6305–6310 | `_dev_task_accept_args` (4979–4996) | recorded-role: `_dev_role_guard` (975–983), `_dev_accept_role` (4254–4258); accept-checks: `_dev_task_accept_guard` (4852–4853) | `_dev_task_accept_effects` (4890–4951) |
| `review-start` | 6311–6318 | `_dev_review_start_args` (5685–5693) | recorded-role: `_dev_role_guard` (975–983); review-round-and-authorship: `_dev_review_start_guard` (5297–5299) | `_dev_review_start_effects` (5302–5307) |
| `review-verdict` | 6319–6323 | `_dev_review_verdict_args` (5696–5699) | started-round-and-verdict-format: `_dev_review_verdict_guard` (5555–5562) | `_dev_review_verdict_effects` (5565–5598) |
| `submit` | 6324–6329 | `_dev_submit_args` (5702–5712) | recorded-role-and-format: `_dev_submit_guard` (5671–5675) | `_dev_submit_effects` (5678–5682) |
| `plan-complete` | 6330–6336 | `_dev_complete_args` (6213–6218) | recorded-role: `_dev_role_guard` (975–983), `_dev_accountable_role` (986–987); land-and-review: `_dev_complete_guard` (5948–5950) | `_dev_complete_effects` (5953–5979) |
| `plan-move` | 6337–6341 | `_dev_move_args` (6221–6226) | recorded-lead-owner-ruling-release-carry: `_dev_move_guard` (6184–6186) | `_dev_move_effects` (6189–6210) |


### Callback dispositions

Each responsibility below is assigned one of the four required destinations. `retained local` keeps policy in a named reader/rule/effect; `reused existing Otto` removes only repetitive invocation glue around an already available mechanism; `moved to a built-in` is a new bounded generic facility admitted by a failure/second use; `deleted` removes obsolete callback/registry glue after its declaration replaces it. These are migration destinations, not code deleted in DT-1. DT-5 only migrates its three commands; DT-8 owns the rest. No exposed command/alias is deleted.

| Callback(s), source D lines | Destination | What remains / why |
| --- | --- | --- |
| `_dev_new_args` 717–718; `_dev_plan_args` 713–714 | deleted | Exact positional argument data moves into each declaration; new-target/numbering policy stays local. |
| `_dev_actor_args` 4999–5001; `_dev_card_args` 5012–5014; `_dev_claim_args` 5004–5009 | deleted | Preserve session requirement, `--manager`, `--as` choices and exact argument destination names in data. |
| `_dev_task_claim_args` 5017–5019; `_dev_task_close_args` 5022–5041; `_dev_task_accept_args` 4979–4996; `_dev_task_release_args` 3551–3555 | deleted | Preserve options, required/optional/repeat/default behavior. Strict closure guard changes remain named DIV work, not an unacknowledged parser rewrite. |
| `_dev_review_start_args` 5685–5693; `_dev_review_verdict_args` 5696–5699; `_dev_submit_args` 5702–5712; `_dev_complete_args` 6213–6218; `_dev_move_args` 6221–6226 | deleted | Exact flags/choices and repeated `--range`/`--pr` remain when their own family migrates. |
| `_dev_slug_free` 668–670 | retained local | Astrid plan slug/number/template selection is not a core lifecycle rule. |
| `_dev_readiness` 518–574 | retained local | Existing three-document readiness, evidence quality boundaries and digest policy. |
| `_dev_role_guard` 975–983 (membership part), `_dev_require_role` 966–972 (comparison part) | moved to a built-in | `actor-allowed` compares canonical role/session against local resolved authority; second use is Marketing permitted poster (M agent/start.md:43–44, channels/*:13–15). Role resolution stays below. |
| `_dev_claim_role` 1002–1003; `_dev_task_claim_role` 990–999; `_dev_accountable_role` 986–987; `_dev_accept_role` 4254–4258 | retained local | Lane/standalone/deployer/holder policy resolves allowed actor identities once. No role parsing or Astrid mailbox convention enters Otto. |
| `_dev_claim_ready` 2100–2124; `_dev_review_limits_at_claim` 2127–2151 | retained local | Existing readiness, owner go and review budgets; no new reviews inferred. |
| `_dev_task_claim_guard` 2394–2413 | retained local | Split into typed named predicates over shared state; keep all dependency, holder, board and continuation policy. |
| `_dev_task_close_guard` 4184–4186; `_dev_task_accept_guard` 4852–4853 | deleted | Thin recomputation/error wrappers become declarative references to retained local state/predicates. Neither evidence policy is deleted. |
| `_dev_task_release_role_guard` 3431–3438; `_dev_task_release_guard` 3451–3486 | retained local | Recorded releaser, exact holder/reservation and reason; no implicit grant to release someone else's work. |
| `_dev_review_start_guard` 5297–5299; `_dev_complete_guard` 5948–5950; `_dev_move_guard` 6184–6186 | deleted | Thin wrappers go; `_dev_review_start_state`, `_dev_complete_state`, `_dev_move_changes` remain local and retain every rule. |
| `_dev_review_verdict_guard` 5555–5562 | retained local | Exact reviewer, verdict and whole finding-batch validation before a post. |
| `_dev_submit_guard` 5671–5675 | retained local | One authored format source and specialized READY-PROOF/verdict readers. |
| `_dev_new_effects` 704–710 | reused existing Otto | Existing `record_from_template` and registered view machinery; `_dev_new_target` remains local and supplies the authorized scaffold. |
| `_dev_ready_effects` 592–617 | retained local | Dated readiness/digest projection, using existing Otto exact-content writer. |
| `_dev_claim_effects` 2289–2348 | reused existing Otto | Existing issue/create and record effects, plus the separately admitted confirmed-result binding. Local claim/board identity and template wording remain policy. |
| `_dev_task_claim_effects` 3353–3397 | reused existing Otto | Existing record writer/board effect; local continuation serialization, reclaim identity and note preservation become state/rules, not core. |
| `_dev_task_close_effects` 4189–4212 | reused existing Otto | Existing row update and comment; shared state supplies closed-line/projection. No second `_dev_close_evidence` computation. |
| `_dev_task_release_effects` 3513–3548 | reused existing Otto | Existing exact-record write/comment; release policy and record-only branch/head observation stay local. |
| `_dev_task_accept_effects` 4890–4951 | retained local | Non-forced multi-repository fast-forward is a local Effect factory; ordinary row/post glue uses existing Otto. Do not admit a shell/Git built-in without reuse evidence. |
| `_dev_review_start_effects` 5302–5307 | reused existing Otto | Existing keyed-row writer receives local round/reviewer projection. |
| `_dev_review_verdict_effects` 5565–5598 | retained local | Verdict-specific ordering and post-to-finding record policy; use existing board writer and the admitted result/append-row mechanisms. |
| `_dev_submit_effects` 5678–5682 | retained local | Selects verdict/READY-PROOF/ordinary document effect through local authored formats. |
| `_dev_complete_effects` 5953–5979 | retained local | Completion projection and board-close ordering remain local: confirm the closing STATUS before PATCHing the issue closed and verify the returned closed state (5964–5979). Reuse existing record/view mechanics. |
| `_dev_move_effects` 6189–6210 | retained local | Owner whole-plan release move and carry edits remain Astrid policy; reuse record writer but do not generalize release semantics. |
| `_dev_link_guard` 6231–6250; `_dev_agent_rule` 6253–6257 | deleted | Declaration/rule source metadata and workspace-rooted source resolution replace repetitive error-link wrappers. |
| `_dev_transitions` 6260–6342; `register_dev_transitions` 6345–6353 | deleted | Retire registration rows only as each family actually migrates. Keep unrelated legacy rows working; preserve exposed `manager-launch` alias. |

### Supporting readers, effect internals and data

This table makes the retained policy boundaries explicit, so “declaration” does not mean merely relocating a 15-line registration around repeated state derivation.

| Source D lines / other path | Destination | Responsibility and admission evidence |
| --- | --- | --- |
| `_dev_context` 814–871; `_dev_closed` 1139–1144; record/table readers 399–473,1013–1025 | retained local | Astrid addressing, canonical run context and compatible closed shapes. Generic record/row handles bind their resolved identities. |
| `_dev_accountable_record`, `_dev_name_has_role`, `_dev_named_identities`, `_dev_release_leads`, `_dev_deployer`, `_dev_deployer_plan`, `_dev_role_ids` 874–963; `_dev_accept_roles` 4249–4251; `_dev_author` 3744–3754 | retained local | Resolve recorded authority and canonical actor `(role, session)` once; do not compare a mailbox with a session. |
| Dependency family 1177–1809; reservation family 2416–2510; board projections/admission 2704–3331 | retained local | Actual closed/held/dependency state, cross-plan links, review findings, exact legacy bridges and current markers. Read-only task ready/flow are not implicit DT-5 migration scope. |
| `_dev_reads_once` 1812–1910 | retained local | GET-cache plumbing may be reused inside the new reader; not itself an invocation state contract. |
| Board/context evidence 1931–2084; branch/carry 3558–3670; READY/close 3679–4181; accept/ruling 4249–4849 | retained local | All evidence interpretation, source/ref identity, canonical board, ruling scope and source-specific output. DIV-1–5 remain explicit. |
| Review state/finding rules 5044–5791; completion 5794–5945; carry 5982–6181 | retained local | Review independence/budgets/verdicts, PR source `head.sha` per repo, release carry. |
| `_dev_replace_field` 457–462; `_dev_progress_record` 3334–3350 (ordinary write part) | moved to a built-in | Field/row writer/binding only; Dev fields and Marketing status/Posts cells are independent uses. Malformed/ambiguous targets fail; no policy parsing generalized. |
| `_dev_verdict_record` 5504–5544 (row insertion/collision part) | moved to a built-in | `append-row` with stable key/identical-retry/conflict behavior. Second authored use: M templates/piece/README.md:42–47 and package template:33–38. Review verdict/finding interpretation stays local. |
| `_dev_catalog_effect` 673–701 (render/refresh invocation) | reused existing Otto | Registered view refresh; Dev catalog plus Marketing views justify the declarative effect wrapper. Keep temporary projected-input preflight behavior. |
| `_dev_comment` 2030–2044; `_dev_edit_comment` 2047–2065 | retained local | Envelope/routing/replacement policy over existing comment transport. Exact marker/content collision retained; unconfirmed PATCH is unknown, not a blind retry. |
| `_dev_board_pending_effect` 2193–2224 / `_dev_board_record_effect` 2227–2286; created-number capture 2317–2346 | moved to a built-in | Generic result-to-stable-record binding and safe-send uncertainty; failure #71 and Marketing confirmed post URL are witnesses. Local choice of board record home stays local. |
| `_dev_git_push_ref` 4873–4887; nested non-forced fast-forward 4903–4925 | retained local | Existing REST force=false then non-forced push fallback, with exact refs; no shell fragment in TOML. |
| `load_dev_records` 281–287; `register_dev_checks` 299–344; `register_dev_views` 347–384 | retained local | These are persistent record/check/view registrations, not transition scaffolding to delete. |
| `scripts/astrid_dev.py:30–51` | retained local | Two-word spellings and wrapper exit/render behavior; manager launch maps to plan-claim. |
| `templates/submit-formats.json:1–179`; D:5644–5682 | retained local | Sole authored ordinary-body format source. Keep 17 field descriptors, 4 formats, role/type filters, full-match patterns, duplicate/empty/placeholder rejection and source/example diagnostics. READY-PROOF/verdict remain specialized. |

The new shared reader plus typed findings is an engine binding, not a copy of these policy families into core. The report at DT-5 must separately measure declaration bytes, local transition-only Python, reader size and new Otto code, and prove that the retired registration cannot provide the result. No line-savings target substitutes for behavior.

## 4. Every current claim, close and accept refusal

**Observed:** callbacks currently return strings/raise ValueError; `_DevProblem` D:1159–1167 attaches a role/step string but has no gate/decision type. **Specification:** classify the reason below, not its punctuation. G = gate; D = decision with role/step; F = a deterministic ordinary fix effect, never a refusing result. Every table source is D at the dispatch pin. A source range may contain several sibling branches; all share the stated classification unless the cell explicitly distinguishes a conditional case.

Raw source analysis found 129 candidate diagnostic/raise sites reachable from claim, 84 from close and 95 from accept, including shared sites, catch wrappers and effect-time failures. The coverage check compares every extracted line-site with the tables below. These are **static coverage counts, not executed tests or a claim that every exception is a policy refusal**. Execution failures and inherited wrapper outcomes are labelled separately. A guard that cannot evaluate because a prerequisite failed reports that cause, while unrelated checks still run.

### Shared binding / evidence failures

These apply wherever reached by claim, close or accept. `G` = gate; `D` = decision (role and step named); `F` = deterministic fix effect. A malformed input does not become an effect that guesses missing proof, authority, identity or a repository.

| Source branch lines | Normative kind | Reason / clearing action |
|---|---|---|
| 412, 417, 428 | G | Unsafe/out-of-root/symlink/non-directory binding. Refuse before local or remote write. |
| 443, 470, 472, 1024 | G | Plan/card missing or ambiguous; malformed/duplicate rows. Uniquely bind record and row before changing them. |
| 804 | G | Identifier cannot identify one actor/session; supply the recorded identifier. |
| 827, 836, 843, 848, 860, 866 | G | Repository, Run start, lane membership, release placement missing/ambiguous. Record resolution cannot choose authority from missing data. |
| 969–971, 980 | G | Actor not registered for selected role or wrong `--as`; use the recorded actor/role. Role assignment changes remain a separately authorized decision. |
| 1057, 1076, 1085, 1095, 1101, 1103, 1111, 1117 | G | Plan-38 legacy continuation shape, immutable authorization, ref or canonical holder evidence fails. Keep bounded legacy policy local; do not generalize it into a bypass. |
| 1373 | G | Ancestry inputs lack exact SHA. |
| 1921, 1928 | G | Host evidence page malformed/pagination incomplete; fail closed on unreadable evidence. |
| 1951, 1958–1959, 1962, 1964, 1966, 2182 | G | Canonical board identity/open state missing, inconsistent or ambiguous. |
| 1985, 2071, 2078–2079, 2082–2083 | G | Board envelope/session identity or source comment identity/link absent/ambiguous/wrong board. |
| 2043 | G | Exact operation marker already names different content or duplicated records. No blind resend/overwrite. |
| 2062 | execution failure / unknown send | A PATCH returned no confirmed URL after applying. Safe-send marks unknown and reconciles; this is not a discretionary guard refusal and never an automatic retry. |
| 3336, 3342 | G except F for proven presentation-only overflow | Reject malformed row binding; where actual authoritative text merely exceeds the cell limit, move full text to linked durable record, preview it, then use a bounded projection. |
| 3617, 3623, 3626 | G | Branch ambiguous, wrong release/plan or not explicitly recorded. Never infer from task branch. |
| 3797–3798, 3800–3801 | G | Merge absent from recorded repo or ambiguous across repos. Supply exact repo-specific run/binding. |
| 3810–3811, 3817 | G | Comment URL syntax/repository/existence/issue mismatch. |
| 3826–3827, 3829, 3833, 3835, 3840, 3850–3851 | G | Prior landing must be an exact commit in a recorded repo and on a release explicitly carrying this card; authoritative ancestry cannot be supplied by a formatting repair. |
| 3860 | G | Empty prior-landing receipt. |
| 3869–3870, 3875–3876 | D, Release Lead | Record a DECISION authorizing this exact card's record-only close against this exact prior landing. A malformed/wrong-actor purported decision remains a gate failure of the evidence. |
| 3888, 3896, 3899–3900, 3903–3904, 3906, 3915–3917 | G | Proof URL malformed, receipt lacks exact merged SHA, wrong repo, or run lacks exact/authorized-contained tree. Actions and board receipt are distinct successful proof routes. |
| 5990, 6000 | G | Release Branches section/table is missing or malformed, so landing cannot be resolved. |

### Claim-specific refusals

| Source branch lines | Normative kind | Reason / role and step |
|---|---|---|
| 481; 5047, 5051 | G | Required review maximum/counter/row type absent or invalid; do not invent review budget. |
| 1214, 1221, 1222, 1228, 1231 | G | Cross-plan dependency read/identity/closed status or whole-plan done status unavailable/false. A unique open cross-plan card remains WAITING, not a fictional local row. |
| 1262–1263 | G | Dependency ID names two plans; require explicit selector instead of guessing. |
| 1314–1316, 1328, 1335, 1340, 1347, 1351, 1355 | G | An Otto-release dependency needs an authored release identity matching the remote tag and source; no inferred release authorization. |
| 1365, 1396 | G | Dependency evidence type/envelope or unique MERGED marker missing. |
| 1405, 1415, 1431, 1456, 1466, 1495 | G | Claimed close/proof-only/prior-landing/multi-repository record does not match its own board evidence. |
| 1500, 1505, 1507, 1513, 1515, 1519 | G | Dependency branch or proof cannot be resolved/verified in each recorded repository. |
| 1531, 1536, 1547, 1555, 1566, 1581, 1584 | G | Plan-38-01 legacy bridge is outside its exact scope, altered, lacks immutable Lead approval/receipt, or ancestry fails. No broad legacy exception. |
| 1613, 1622, 1626, 1631, 1634–1635 | G | A record-correction finding needs merged canonical PR, ancestry, complete file list and exact bounded plan-record scope. |
| 1649, 1661, 1665, 1670, 1676, 1683, 1687, 1693, 1696, 5377 | G | Review dependency must carry its authorized round/verdict, required finding dispositions, correct review identity, and any by-hand ACCEPT receipt; an unclosed blocker remains a real dependency. |
| 1733, 1769–1770 | G | Legacy closed prose names no verified ancestor on a recorded branch; it is not evidence merely because `[x]` exists. |
| 1782–1783, 1808–1809 | G | Aggregate local/dependency evidence failures (propagate the underlying reason and source). |
| 2358, 2401, 2405–2406 | G | Card is closed or a review row. If board shows closed but table is stale, a projection refresh may be F, while claiming the truly closed card remains refused. |
| 2360, 2368, 2508–2509 | G | Another holder/open RESERVATION owns the card. Recorded RELEASE/MERGED evidence clears it; don't silently replace it. |
| 2363, 3365, 3369 | G | Canonical continuation snapshot changed or conflicts. Restart invocation from a new snapshot; don't re-read only one guard/effect. |
| 2371–2372 | D, recorded hold's owning role | Explicit hold remains until its owner records the clearing decision/prerequisite. A form normalization cannot erase a genuine hold. |
| 2380 | F only for unambiguous presentation; otherwise G | A historical open note missing a dash or stale projection can be normalized from board state. Unknown/ambiguous state is not a fix. |
| 2398 | D, Lead/authorized plan activator | Record authorized activation; do not claim outside the active plan. |
| 3419 | G | Released holder's record has no unambiguous open form. Preserve evidence and resolve state rather than drop text. |
| 3380–3385 (existing successful behavior) | F | Oversized notes are preserved whole on RESERVATION; short cell points to them. Already an ordinary effect, never a permission gate. |

### Close-specific refusals

| Source branch lines | Normative kind | Reason / role and step |
|---|---|---|
| 3952, 3954, 3969–3971, 3972–3973 | G | Missing/invalid task SHA or no verified task commit contained in merge. No task branch/READY-PROOF can be replaced only by explicit `--task-sha` plus real ancestry under observed code; required DT-1 holder proof is a separate stricter gate. |
| 4010 | D, Lead/authorized plan activator | Record authorized active plan. |
| 4013 | G | Review closes through review verdict. |
| 4018, 4023, 4025, 4027–4028 | G | Conflicting close modes, invalid SHA or missing proof argument; no inference of missing evidence. |
| 4032–4035 | F only if exact authoritative state is known; otherwise G | Hand-edited tick is projection damage. Regenerate from complete valid evidence without rewriting factual history; missing evidence still refuses. |
| 4037, 4106, 4139 | G | Already closed to different evidence. Exact same close is replay/idempotence, not a refusal. |
| 4040–4041, 4109–4110, 4142–4143 | G | Supplied READY-PROOF must be a correctly scoped comment URL. Missing proof is currently allowed (drift above). |
| 4045, 4051–4052 | G | Plan branch unresolved or does not contain merge; allowed release landing must verify the plan tip. |
| 4073 | G | Authorized continuation lacks a recorded holder. |
| 4080, 4125, 4157 | F | Preserve complete claims/evidence in linked authoritative record; render a bounded cell rather than ask human to shorten or drop claims. If a valid target cannot be established, report binding failure, not a fix refusal. |
| 4088, 4091, 4094, 4097 | G except D for absent approval | `--landed` must apply to a carried card and valid exact repo/SHA, use receipt not run, and provide receipt. Valid missing Lead authorization is D through 3869/3875; invalid input remains G. |
| 4132–4133, 4136, 4146 | G | Proof-only path applies only when row explicitly says nothing pushed and real nonempty accepted receipt exists. |
| 4167 | D, lane authority/Lead | Record delegated orchestrator merge authority before that actor closes; a wrong actor identity remains G. |

### Accept-specific refusals

| Source branch lines | Normative kind | Reason / role and step |
|---|---|---|
| 3702, 3710–3713, 3723–3726, 3729–3730, 3739–3740 | G | READY-PROOF envelope, required evidence fields, branch/card/author mismatch. Known whitespace/short repo/case variants are already normalized at 3698–3714 and 1015–1018; no need to re-post solely for them. |
| 4290, 4292, 4306, 4308 | inherited kind, not new refusal | Wrappers aggregate existing reasons. A generic exception labeled `Lead: fix tool fault` is an operational gate with source, not a new discretionary owner approval. |
| 4317, 4325, 4327–4330 | G | Wrong/unreadable plan/card or a continuation/review with its own close path. |
| 4319–4321 | D, Lead | Reactivate the plan under the recorded authority, then rerun. |
| 4345–4347, 4355–4356 | G | Proof repository not recorded or card closed to other evidence. Exact same accepted identity is replay. |
| 4381–4384 | G | RELEASE outranks stale Progress holder. New claim or authorized earlier-holder acknowledgment is needed. |
| 4401–4403 | D, Lead | Reconcile genuinely conflicting holder authorities; a demonstrably stale table projection can instead be F from the board's current reservation. |
| 4405–4407 | G | No holder: have the actual author claim first. |
| 4411–4415 | D, current holder or orchestrator | Accept the earlier holder's proof by current-holder ACK or orchestrator RULING, each replying to this proof (or orchestrator invokes accept itself under existing policy). |
| 4417–4420 | G | Unrelated/wrong holder proof. An earlier-holder rule cannot authorize an arbitrary author. |
| 4424–4426 | G | Open review stop: await its actual verdict; no new review round created. |
| 4451–4456 | D, orchestrator | Non-none/unlisted claims left need a RULING tied to this exact READY-PROOF. Listed accepted phrases remain data in lane brief (4261–4265), not Otto policy. |
| 4472–4473 | G | Forward run without forward merge; supply matched arguments. |
| 4499–4502, 4505–4506, 4509–4510, 4516–4517, 4521–4523 | G | Task tip, run existence/repository, proof-tree identity fail. Existing proof-only child must be explicitly named, exactly one commit ahead and change only workflow files (4598–4613). |
| 4525–4533 | G with D alternative, orchestrator | Incomplete run stays G. A completed failing run may be satisfied only by named RULING: compare by test ID with named base (`0 new failures by id`, 4542–4552), or named repaired forward merge (4585–4595) with verified forward proof. No generic approval bypass. |
| 4621–4622 | G | Recorded plan branch missing. Restoring evidence is operational repair; a role label alone does not make it a decision. |
| 4626–4633 | G | Task fails to contain moved plan head. Worker merges and re-proves, or authorized forward-merge route proves exact two-parent join. |
| 4648–4649, 4654–4656, 4659–4661 | G | Invalid/missing forward merge/run/repository arguments. |
| 4670–4671, 4673–4676, 4679–4683, 4685–4690 | G | Forward merge missing, wrong parent count, wrong proved-tip second parent or wrong current-plan first parent. |
| 4696–4697, 4700–4703 | G | Forward proof missing or wrong merge SHA. |
| 4713–4717 | G with D alternative, orchestrator | Wrong workflow is permitted only by a RULING naming this forward run as covering the proof (4570–4579). |
| 4721–4724 | G with D alternative, orchestrator | Forward proof not completed success. A completed failure may use explicit comparison of this forward run with a named different base (4555–4567). |
| 4743–4745, 4755–4757, 4760–4761, 4765–4767, 4780–4783 | G | Other-repository forward syntax, missing/duplicate repo proof, inconsistent author, or forward with no matching proof. Verify each repository separately. |
| 4836–4837, 4840–4842, 4844–4848 | G on supplied evidence; D if actual approval absent | `--approved` must identify a valid RULING replying by message or comment ID to this proof, from a recorded orchestrator session. Repost/correct only the malformed evidence; never infer authority. |
| 4896 | inherited kind, not new refusal | Effects factory repeats guard checks today; the new once-per-invocation reader eliminates this duplicate derivation. |
| 4944 | F | Existing truncation-to-evidence-pointer at 4936–4942 is the precedent; never lose full approved claims when compacting the projection. |
| 4963 | G unless F reconstructable from confirmed record | Closed projection missing its proof/claims cannot fabricate them. If durable confirmed result exists, repair projection; otherwise refuse ambiguity. |
| 4886–4887, 4921–4922 | execution failure | Non-forced ref write failed; effect retry/reconciliation preserves idempotence. Do not call a post-write failure a policy decision. |


## 5. Every Marketing rule

All rows below use Marketing `ff9a8107951c5619404c9fd6dac80c02191f2b08`. Its complete recursive tree has 1,805 entries, `truncated=false`. `scripts/workspace.py` has 369 source lines. There is one header-link reader, three checks, five generated view families, **no transition registration**, no send/provider implementation and no `piece post` to retire. The existing readers/checks/views remain required after launch is added. The destinations below are DT-1's classifications, not repository edits.

| Entry | Source lines | Observed responsibility | Destination |
| --- | --- | --- | --- |
| M01 Header link vocabulary | scripts/workspace.py:33-46 | Piece -> Series, Channels, Campaign; project -> Campaign; series -> Default channels | retained local: marketing field vocabulary and adapter |
| M02 Record kind lookup/loading | scripts/workspace.py:69-81; otto.toml:15-42 | Generic records are read by Otto read_record, sorted by stable id | reused existing Otto: retain existing Otto record API; helper stays with adapter |
| M03 Header scanning | scripts/workspace.py:84-90 | Only live lines from title to first H2 | retained local: local authored representation |
| M04 Header duplicate, slug and repeated-id errors | scripts/workspace.py:93-113 | Duplicate field rejected; lower-case comma-separated ids or NONE sentinel; repeated slug rejected | retained local: preserve as located reader errors |
| M05 Relationship export | scripts/workspace.py:116-125 | Adapter emits edges only as RecordBatch | retained local: adapter; existing Otto record/relationship APIs remain its mechanism |
| M06 Relation existence/type/cardinality | otto.toml:44-79 | in-series at most one; on-channel many; in-campaign at most one; defaults-to many; typed sources and targets | reused existing Otto: existing relations/pipeline checks |
| M07 Exactly one Posts section | scripts/workspace.py:128-142 | Requires exactly one H2 Posts, bounded by next H2 | retained local Posts reader |
| M08 Ordinary vs package header | scripts/workspace.py:57-63,143-147 | 5 ordinary columns; 6 with Deliverable for made-with-astrid | retained local Posts reader; generic unique-row binding consumes it |
| M09 Exact cell count | scripts/workspace.py:149-153 | Reject malformed width | retained local Posts reader |
| M10 Deliverable values | scripts/workspace.py:59-60,155-157 | creative-work, making-of, combined only | retained local: editorial schema |
| M11 Channel membership | scripts/workspace.py:173-186 | Posts Channel must occur in piece Channels header | retained local marketing-posts |
| M12 Planned shape | scripts/workspace.py:62,187-188 | YYYY-MM-DD regex or TBD; not actual calendar validity and not a Friday rule | retained local marketing-posts |
| M13 Post lifecycle enum | scripts/workspace.py:61,189-190 | draft, approved, posted | retained local marketing-posts |
| M14 Draft approval empty | scripts/workspace.py:162-163,191-192 | Draft Approved by must be one of NONE | retained local marketing-posts |
| M15 Approved/posted approver required | scripts/workspace.py:193-194 | Name nonempty and not TBD; does NOT establish actual consent | retained local marketing-posts |
| M16 Posted public link required | scripts/workspace.py:63,195-196 | HTTP(S) URL or Markdown URL regex | retained local marketing-posts |
| M17 Required piece fields | scripts/workspace.py:49-50,200-207 | Status required | retained local marketing-fields; generic field guard can consume already-read field |
| M18 Required series fields | scripts/workspace.py:51,200-207 | Format, Length, Voice, Tone, Default channels | retained local marketing-fields |
| M19 Required channel fields | scripts/workspace.py:52,200-207 | Platform, Owner, Handle, Aspect ratio, Max length, Who may post | retained local marketing-fields |
| M20 Required campaign fields | scripts/workspace.py:53,200-207 | Status, Dates, Owner | retained local marketing-fields |
| M21 Channel Owner enum | scripts/workspace.py:55,208-212 | Astrid or POM | retained local marketing-fields |
| M22 Exclusive project folder shape | scripts/workspace.py:216-220 | A folder has a piece README or project plan, never both | retained local marketing-project-folders |
| M23 Three registered checks | scripts/workspace.py:223-234; otto.toml:86-87 | marketing-posts, marketing-fields, marketing-project-folders, each always | reused existing Otto: named check reference, retaining all local callback policy |
| M24 Production statuses/stages | pipelines/production.toml:8-22 | series and channel optional; piece statuses queued active blocked paused done cancelled | reused existing Otto: pipeline validation with local declared vocabulary |
| M25 Production links | pipelines/production.toml:24-36 | in-series at-most-one, on-channel any | reused existing Otto: pipeline validation |
| M26 Campaign stages/statuses | pipelines/campaigns.toml:8-16 | campaign optional; proposed active done cancelled; work piece/project | reused existing Otto: pipeline validation |
| M27 Campaign links | pipelines/campaigns.toml:18-23 | in-campaign at most one per work | reused existing Otto: pipeline validation |
| M28 View formatting | scripts/workspace.py:240-286 | Escape table cells, relative links, graph from authored edges, deliverable labels, block markers enforced, empty text | retained local: registered renderer helpers; no new generic policy |
| M29 Pieces view | scripts/workspace.py:293-301,362 | README Piece/Status/Series/Channels/Campaign | retained local: renderer over existing Otto views |
| M30 Series view | scripts/workspace.py:303-312,364-368 | Matching pieces from upward graph, no hand-maintained inverse list | retained local: renderer over existing Otto views |
| M31 Channel view | scripts/workspace.py:314-328,364-368 | Includes each matching post summary with deliverable label | retained local: renderer over existing Otto views |
| M32 Campaign view | scripts/workspace.py:330-337,364-368 | Work/Kind/Status linked from upward graph | retained local: renderer over existing Otto views |
| M33 Calendar view | scripts/workspace.py:339-360,363 | All post rows, sort TBD last then date/channel/piece, no consent implied | retained local: renderer over existing Otto views |
| M34 View refresh command | agent/start.md:35,70; README.md:57-67 | Refresh generated views after records change and check | reused existing Otto: existing registered-view machinery; new declaration simply invokes it |
| M35 Draft-by-default exact-item owner authority | strategy.md:21-22; agent/start.md:43 | Approval separate for exact post+channel/message+person/spend; merged Markdown/status/campaign/check does not approve | retained local: named consent reader/predicate; generic send recheck consumes result |
| M36 Authority record places | agent/start.md:43; projects/README.md:24; agent/roles/producer/review-content.md:26 | Posts approver; direction exact version/copy/channel/date; exact item, not package | retained local: binding/consent policy |
| M37 Personal-account poster restriction | agent/start.md:44; channels/pom-x.md:13-15 and all other pom-* files:13-15 | POM only on personal accounts | retained local: named poster predicate, never core POM policy |
| M38 Astrid-account poster restriction | channels/astrid-x.md:13-15 and other astrid-* files:13-15 | POM after exact approval; delegation may be recorded later | retained local: named poster predicate |
| M39 Placeholder destination refusal | agent/start.md:47; channels/README.md:7; all 8 channel files:7 | Every live handle remains placeholder | retained local: named destination predicate; generic send may require resolved target |
| M40 Per-channel specs | channels/README.md:3; all 8 files:3-15 | Platform/account/specs are local record content, working defaults | retained local; no new platform constants in Otto |
| M41 Confirm before marking posted | agent/roles/producer/review-content.md:26 | Explicit publication authority and actual confirmed result precede posted/public link | retained local: consumer policy over new confirmed-result binding + safe-send |
| M42 Privacy/secret/large-media rules | strategy.md:23-24; agent/start.md:45-46; channels/README.md:20; campaigns/README.md:11 | No secrets/private contact data in Git; link large media | retained local: workspace policy; shared helper must redact secrets but doesn't replace policy |
| M43 Campaign ownership is not item approval | campaigns/README.md:3-11 | Campaign owns dates/goal; piece owns status/tasks; active is not consent | retained local: campaign/item authority policy; the status field uses existing record machinery |
| M44 Actual creative proof | agent/start.md:67,70; agent/roles/producer/review-content.md:22-26 | Inspect actual output against brief/specs; structure check cannot prove artistic or publication truth | retained local: review procedure |
| M45 Local orchestration/role boundary | agent/studio.md:8-22,38-42; agent/roles/producer.md:14-23 | Producer prepares; Studio Lead coordinates; owner approves; no duplicate ledger or extra role layer | retained local: guidance, not a built-in |
| M46 Editorial package identity | projects/README.md:20-24; templates/made-with-astrid/README.md:33-38 | Independent deliverables and approvals even same channel/day | retained local: source shape; generic unique-row binding justified by second use and ambiguity failure |
| M47 Pinned install/check path | otto.toml:5-7; .github/workflows/otto-check.yml:25-55 | Verify tag resolves pin, install published tag, six package tests, build skills, check | retained local: consumer CI; trial must install exact unpublished candidate separately |
| M48 Creative principles and source preservation | strategy.md:3-17,24; templates/piece/README.md:51-58; agent/roles/producer/review-content.md:22-25 | Real examples, exact source/version, truthful evidence, reusable recipes | retained local: editorial guidance; no core policy move |


The generic row/field/result mechanisms admitted in the contract are separate from retaining Marketing's policy. In particular, M:128–159 parses a leading Deliverable for packages; M:173–196 checks row structure. Neither establishes globally unique `(Channel, Planned)` keys or real consent. A live duplicate key refuses; the worked declaration uses existing six-column disposable rows and an explicitly unique frozen triple `(Deliverable, Channel, Planned)` without adding an ID column. Tests M `tests/test_made_with_astrid_posts.py:56–68` demonstrate separate same-day/same-channel deliverables.

### Launch-only specifications, separately labelled

| New proposed rule/facility | Destination | Evidence and boundary |
| --- | --- | --- |
| Friday/window, injected clock and explicit timezone | retained local | Owner's worked example in inputs.md; only one use found. Recheck before each new send, including a clock crossing local midnight. No generic weekday/date-window built-in admitted. |
| Exact-item consent, poster/account/destination binding and revocation | retained local | M agent/start.md:43–44, producer/review-content.md:26; structural Approved by is insufficient. New predicate verifies real recorded approval and send-time identity; it does not invent consent. |
| Discord and X transports | retained local | D3: Marketing owns provider adapters on Otto Effect/safe-send. None exists at the dispatch pin. |
| Stable row/field/result binding | moved to a built-in | Dev task rows and Marketing independently approved Posts are the two uses; M package shape supplies a concrete wrong-row risk. Confirmed result recovery is also justified by Otto #71. |
| Safe-send operation conflict, protected writer, confirmation and unknown outcome | moved to a built-in | Generic helper under DT-3b; #71 duplicate retry plus Marketing interrupted two-channel launch. No automatic resend from unknown, no cross-clone guarantee from a local lock. |
| Existing Marketing code to delete | none | No command/provider exists. All current checks/readers/views remain needed. |

All eight current channel handles are placeholders (each `channels/astrid-{youtube,x,reddit,instagram}.md:7` and `channels/pom-{youtube,x,reddit,instagram}.md:7`); no Discord channel file occurs in the complete tree. This establishes no live target, account access or credential. Readiness for the proposed fake/disposable trial is distinct from a later exact owner-approved scratch live send. Existing CI verifies a published tag and installs by tag (`.github/workflows/otto-check.yml:25–40`), runs six package tests (`42–43`), builds skills and checks (`44–55`). DT-6 therefore needs its own exact-candidate artifact install, not a fictitious pre-publication tag.

## 6. Existing Otto reuse and precise admissions

All Otto paths below use `72bb074507fc07faac59c135bf8312bc2aa12484`.

| Surface | Destination | Lines and use |
| --- | --- | --- |
| Guard.from_check and check Context | reused existing Otto | `otto/transitions.py:49–84`, `otto/checks.py:15–28`: explicit named registry and required PR context; missing context never silently skips. |
| Transition/Effect/Receipt, guard aggregation and preflight | reused existing Otto | `otto/transitions.py:87–170,211–279`: immutable returned receipt, all guards before effect construction, all probes before writes, dry-run, partial failure; no rollback/durable runner ledger. |
| Legacy/local/common registry | reused existing Otto | `otto/transitions.py:173–208,282–298`: exact token names, duplicate local refusal, package-delivery/local override and argument parsing. Preserve it; selected declaration collisions refuse. |
| Closed config and one trusted module | reused existing Otto | `otto/config.py:292–313,380–390,775–780,1028–1042`. Important: validate_registrations=false still imports the module. New structural inspection must be separate. |
| Record model and table source identity | reused existing Otto | `otto/records.py:15–59,221–241,319–338`; `otto/effects.py:174–252`. New binding shares these parsers/identities; no parallel record language. |
| File writer/atomic publish/expected bytes | reused existing Otto | `otto/effects.py:27–122,125–165`. No symlink/out-of-root writes, idempotent exact-content behavior. No claim of whole-checkout concurrency. |
| Update/tick and issue/comment effects | reused existing Otto | `otto/effects.py:236–274,317–384`. Board marker list probe has known eventual-consistency limit; safe-send must not claim it already solves that. |
| Registered view engine | reused existing Otto | `otto/views.py:153–229,497–550`. Existing target ownership and preflight survive declarative refresh. |
| Pipeline declaration mechanism | reused existing Otto | `otto/pipelines.py:248–341`; declaration precedent, not a command body/executor. |
| Existing delivery guards | reused existing Otto | `otto/delivery_guards.py:436–511,656–721`. Retain existing optional preflights; no assumed RD-4 dependency or takeover. |
| New declaration bodies / named rules / state/result bindings / typed refusals | moved to a built-in | DT-2 seam, earned by two consumer examples and Dev's repeated state derivation/first-error failures in inputs amendment; policy stays local. |
| field-in / field-present / set-field, unique row / append-row, actor-allowed | moved to a built-in | Each witness is in contract §2; exact source/failure or second-use pairs, not speculative vocabulary growth. |
| Safe-send | moved to a built-in | DT-3b, concrete #71 lost/list-delayed result failure and Marketing two-call recovery; provider implementations stay local. |

`docs/contract.md:16` still excludes execution/transitions; §3 omits the current transitions table; §4:231–262 describes trusted registrations; §12:717 retains broad old exclusions. The exact amendment is specified in contract §10 for **DT-2**. DT-1 edits none of those public surfaces.

## 7. Every Plan 117 finding and upstream owner

This is an **upstream disposition ledger**, not a new DT-1 review or a claim that historical tests passed here. At the dispatch pin `plans/117-workflow-cli/plan.md:7–13` says done and names accountable **r17-p117-manager**, under **workspaces-orchestrator**. That is each row's upstream owner unless an executor is explicitly named. The source branch is gone; immutable landed code remains available as H. Board #2498 was read through all 236 comments and is closed completed.

| Finding | P117 line | Upstream disposition | Evidence / limits / owner |
| --- | --- | --- | --- |
| RS1.1 selected-check prerequisite validation | 14 | closed | Otto d6651772ae4a380ef83a4ed26567e4674e7cda85; [#2498/7321466290](https://github.com/banodoco/astrid-dev/issues/2498#issuecomment-7321466290); owner r17-p117-manager; focused none left. |
| RS1.2 advertised agent-tests check usable as guard | 15 | closed | Otto 64617b83401cdab079139ad4b7b7f6adc627532e; [#2498/7322866009](https://github.com/banodoco/astrid-dev/issues/2498#issuecomment-7322866009); owner r17-p117-manager. Receipt explicitly says author READY-PROOF absent and orchestrator authorized merge on its exact-head receipt; do not infer universal historical compliance. |
| R1.1 Actions focused scope | 21 | closed | merge 9956c960; [#2498/7338281321](https://github.com/banodoco/astrid-dev/issues/2498#issuecomment-7338281321); owner r17-p117-manager. Hosted Actions/live REST unproved; board receipt for unsupported/ambiguous recipes. Later #3045 deliberately removes this code; see drift below. |
| R1.2 reviewed tree vs merge | 22 | closed | cc270a069a79bbb8482b4fa140b9e4a603fadf27; [#2498/7338870780](https://github.com/banodoco/astrid-dev/issues/2498#issuecomment-7338870780); manager. Hosted Actions/live REST unproved. Later #3045 removes close enforcement. |
| R1.3 real dependency merge, not bare tick | 23 | closed | 5648ed1ffcac21b5a1d9f79c520a399e5082a89b; [#2498/7339565604](https://github.com/banodoco/astrid-dev/issues/2498#issuecomment-7339565604); manager. Live refs/compare/auth + legacy/manual forms unproved; R1.16 separate. |
| R1.4 PR contains reviewed/fixed work | 24 | closed | 049f6f27cb76d2c7664cc8a24665d2190942e8be; [#2498/7340547838](https://github.com/banodoco/astrid-dev/issues/2498#issuecomment-7340547838); manager. Live REST/Actions/rebase/legacy unproved; fixture head.sha=second_merge authorized. |
| R1.5 final review and every finding reconciled | 25 | closed | c9c41b7cf8c6644469fc2bbeb49a535ab03fbfec; [#2498/7341647678](https://github.com/banodoco/astrid-dev/issues/2498#issuecomment-7341647678); manager. Hosted/live/auth/legacy unproved. |
| R1.6 stale prepared effect overwrites record | 26 | declined-for-scope | workspaces-orchestrator ruling [#2498/7335632862](https://github.com/banodoco/astrid-dev/issues/2498#issuecomment-7335632862); deferred issue #2619 is OPEN, unassigned. Same-checkout concurrency excluded; separate clones/PRs. |
| R1.7 concurrent plan-number allocation | 27 | declined-for-scope | same ruling and OPEN #2619, unassigned; duplicate-number check/merge conflict catches separate-clone collisions. |
| R1.8 readiness checklist all docs | 28 | closed | 3d7d947d33b2dcb5918b7c5750b7dbf869717fa9; [#2498/7338281321](https://github.com/banodoco/astrid-dev/issues/2498#issuecomment-7338281321); manager. Does not judge research quality; hosted not run. |
| R1.9 every submitted format validated | 29 | closed | 4009e0b8b1910d2448c849eafccea2cf68b829e8; [#2498/7342243322](https://github.com/banodoco/astrid-dev/issues/2498#issuecomment-7342243322); manager. Field validation is not truth/lifecycle attestation; hosted/live/auth unproved. |
| R1.10 behavioral agent tests | 30 | closed at owner limit, incomplete proof | Owner decision inputs.md L23; run sheet agent-tests/runs/2026-12-02-plan-117-r1-10.md L3–21; execution owner workspaces-orchestrator, accountable manager. 9/38 passing incl 6/10 workflow; 29 failures claims left. Three rounds/two fixes, do not claim green. |
| R1.11 live scratch posting | 31 | closed | [#2498/7355246725](https://github.com/banodoco/astrid-dev/issues/2498#issuecomment-7355246725) on d7c9bcf27643a22a4052cfe97226f6203c830260; executor workspaces-orchestrator, accountable manager. Only plan-claim issue creation at one Marketing scratch destination; comments not exercised; venue readback limits; hosted not run. |
| R1.12 relocated worker reference | 32 | closed | 04016c34f7433c825e9065dd571d73e182cc4f4e; [#2498/7345387994](https://github.com/banodoco/astrid-dev/issues/2498#issuecomment-7345387994); manager. Hosted not run; actor/judge separate. |
| R1.13 governing-rule links | 33 | closed | da4a438fe7e0f66e171dffa321c14ce4f90ef879; [#2498/7348605811](https://github.com/banodoco/astrid-dev/issues/2498#issuecomment-7348605811); manager. Hosted/live/auth unproved; pinned rule links must track changed docs. |
| R1.14 fresh reviewer across rows | 34 | closed | 34183201e4dab46783ef095de3285bab5c5c48fa; [#2498/7352073996](https://github.com/banodoco/astrid-dev/issues/2498#issuecomment-7352073996); manager. Hosted/live/auth unproved. |
| R1.15 finding dependency cycles | 35 | closed | 959920afa85ae70b77f711c49b55680132bb280f; [#2498/7351456089](https://github.com/banodoco/astrid-dev/issues/2498#issuecomment-7351456089); manager. Hosted/live/auth unproved. |
| R1.16 external prerequisites | 36 | closed | edac8ca71ee68148947ef48466e8374e926e3ef8; [#2498/7349133851](https://github.com/banodoco/astrid-dev/issues/2498#issuecomment-7349133851); manager. Only documented Otto-release external clause proved; other forms out of scope, hosted/live/auth unproved. |
| R1.17 issue-list lag and board record | 37 | closed | d7c9bcf27643a22a4052cfe97226f6203c830260; [#2498/7355194525](https://github.com/banodoco/astrid-dev/issues/2498#issuecomment-7355194525); executor workspaces-orchestrator after owner directed merge. Crash between post and durable record still needs a person, Otto #71 OPEN/unassigned. |


There are **19 finding rows**: RS1.1–RS1.2 and R1.1–R1.17. None is open in Plan 117's ledger. R1.6/R1.7 are **declined**, with open unassigned [astrid-dev #2619](https://github.com/banodoco/astrid-dev/issues/2619), not stealth additions to this project. R1.10 is closed **at the owner limit with 9/38 passing, 29 failures left**, not green. Its exact source is `agent-tests/runs/2026-12-02-plan-117-r1-10.md:3–21` and `plans/117-workflow-cli/inputs.md:23`. R1.11's live claim is only one scratch issue-creation flow, not comment posting or generalized exactly-once behavior.

R1.17's original failure [#2498/7353233195](https://github.com/banodoco/astrid-dev/issues/2498#issuecomment-7353233195) reports duplicate issues after delayed list visibility. The [repair receipt](https://github.com/banodoco/astrid-dev/issues/2498#issuecomment-7355246725) reports persistence of the returned identity/direct GET and retry no-op; the post-before-record crash remained manual reconciliation. Otto #71 remains open, unassigned. These are upstream reports, not a re-executed live test in DT-1.

## 8. Proof matrix for this document card

| Criterion | Artifact/evidence | Exact scope of claim |
| --- | --- | --- |
| Every Dev transition callback classified with source | §3: 13 registration rows, individual argument/guard/effect callbacks and supporting policy boundaries | Static pinned-source inventory; no old callback is reported removed in a repository. |
| Every Marketing rule classified | §5: all reader/check/view/config/guidance entries; new launch behavior separately labelled | Existing three checks and all views preserved; no nonexistent piece-post deletion claimed. |
| Four worked declarations expressible without expressions | Contract §3–8: task claim, close, accept and campaign-launch; fixed ValueRefs and named registrations | TOML syntax and reference/shape inspection only. Candidate engine execution is later DT-2/5/6 work. |
| All current claim/close/accept refusal sites classified | §4 grouped line-site tables and static coverage audit | Includes shared helpers, duplicate catches and execution failures without mislabelling them as new decisions. |
| Strict evidence rules preserved in specification | Contract §8.2/§9; §2 here; dispatcher ruling | Both holder READY and merge proof required; Actions/board alternative only for latter, attempt reread, refs/cleanup/review route, PR source head. DIV-1–5 explicitly prevent a false current-parity claim. |
| Single authored submission format | DF and §3 supporting map; contract §9 | No copied field/role/type/regex schema in the new declarations. |
| Safe-send/consent, restart and Saturday boundary | Contract §7 and §8.4 | Normative contract and future fixture obligations; no credentials/send invoked. |
| Public docs amendment assigned | Contract §10 | Specified for DT-2; root docs/contract.md unchanged. |
| Required Otto validation | Dispatcher on task head and merged head | `otto check` pinned/source in dev/ not executed here; no hosted Proof trailer exists for Otto. |

## 9. Commands, connector searches and limits

### Connector operations

- `get_repo` for banodoco/otto, banodoco/astrid-dev and banodoco/astrid-marketing: success. Permissions reported Otto pull/push true and both input repositories pull true. Branch creation later confirms an actual authorized Otto write.
- `fetch` GET `/repos/banodoco/{otto,astrid-dev,astrid-marketing}/branches/main`: success; full dispatch SHAs in §1. Subsequent file reads use those SHAs, not moving branches.
- `fetch` GET Otto `git/ref/heads/project/declared-transitions`: success at required base; task ref initially 404 (absent); `create_branch task/declared-transitions/DT-1` at the exact base: success. STATUS posted as [7572086114](https://github.com/banodoco/otto/issues/131#issuecomment-7572086114).
- `fetch_issue` / `fetch_issue_comments` Otto #131: success, including corrected GO, RESERVE, source-conflict RULING and final pre-handoff check. The original wrong-route/wrong-scope GO was not used.
- Pinned Otto file reads: root AGENTS; operating contract, worker, principles; dispatch release/brief; organisations bootstrap; project plan/inputs/tasks and both prior sense-check reports; public docs/contract; config/transitions/effects/checks/records/views/pipelines/cli/delivery/delivery_guards; relevant transition/effect test sources; dev/otto.toml and dev agent/start. Success. Full recursive Otto tree succeeded with truncated=false.
- Pinned Dev reads: scripts/otto_dev.py, scripts/test_dev_transitions.py, scripts/astrid_dev.py, docs/workflow-transitions.md, templates/submit-formats.json, otto.toml; Plan 117 tasks/plan/inputs, R1.10 run sheet, current close-task guidance. Worker/run-contract/pipeline/manager procedure reads used the separately dispatched procedure pin. Success.
- Historical Dev reads: old Plan 117 commit and landed transition source; PR #2665, completion PR #2681, simplify-close PR #3045 and comments; landing-to-main comparison; board #2498 all pages; #2619. Success. `project/117-workflow-cli` and `fix/accept-two-repository-cards` refs returned 404; no old branch is claimed current. Exploratory `scripts/submit_formats.py` returned 404; its actual implementation was found in otto_dev.py.
- Marketing full recursive tree and 29 pinned files: workspace/config/README/strategy; studio/lead/producer/start/review-content/run-production; eight channel records and channel index; campaign index/example; two pipelines; piece/package templates; project/series indexes; CI and package Posts test. All successful; truncated=false. No creative media or credential source read was needed.
- Otto issue bodies #40/#44/#45/#46/#48/#71 and v0.3.0/v0.3.1 tag refs: success. Historical short amendment commits resolved to the full SHAs in §1.
- GitHub content/tree/commit/ref operations publish only the two authorized document paths, with the specified base as parent and a non-forced task-ref update. Final READY-PROOF supplies the resulting full head and final verification receipt; the document cannot contain its own commit hash.

### Local source/document-only commands

No astrid-dev command, imported consumer module, product test, provider/send, package install or network clone was run. Local files are downloaded source copies and authored documents, not an executing consumer checkout.

| Command or exact command family | Exit / result |
| --- | --- |
| `pwd` | 0; workspace `/workspace/scratch/6cb5a0a86cf7`. |
| `rg --files research/plan117 research/astrid-dev` | 0; located downloaded sources and extraction notes. |
| `rg -n ...`, `nl -ba ...`, `sed -n ...`, `head -n ...`, `cat ...` over the named source copies | 0, except the explicitly recorded wrong-path read below. Read-only source/line inspection. |
| `rg -n ... research/astrid-dev/submit-formats.json` | 2; wrong local copy name. Correct copy `templates__submit-formats.json` was then read successfully. No source was missing. |
| Python `ast.parse` over Dev source/tests (no import/execution) | 0; 13 registration rows and 231 test methods observed; raw helper reachability/diagnostic sites extracted. |
| Python here-document checking candidate source-site ranges against refusal tables | 0; all 129/84/95 candidate site occurrences covered, including inherited catches/effect errors. This is coverage of inventory, not runtime proof. |
| `python3 research/build_dt1_evidence.py` | 0. Constructs this authored document from inspected source notes. |
| `python3 research/validate_dt1.py` | 0. Six TOML blocks parse, including all four declarations; 71 fixed ValueRefs resolve; arguments, binding identities, registry names and effect dependencies pass the static audit. All 13 Dev registrations/45 direct callback names, 129/84/95 candidate diagnostic sites, 48 Marketing entries, 19 Plan 117 findings, full dispatch pins, ruling and DIV-1–5 are present. Only two deliverable paths exist. No Otto or Dev code is executed. |
| `command -v otto` | 1, no output. No installed Otto executable is available in this sandbox. |

The two `research/` scripts and downloaded source copies are temporary author-side audit material, not additional files on the task branch. Their results are source/document checks, not a substitute for the dispatcher's checkout validation. Syntax acceptance here proves that the examples are TOML with internally resolved fixed references; execution against the future declaration engine remains later-card proof.

The dispatcher owns `otto check` from dev/ against the pinned package and source on the final task head and again on the merged project head. Those checks, later candidate execution, RS1 and every live claim remain outside this author's evidence. The dispatcher has already resolved the specification stance; **authorization and implementation of DIV-1–5's later assertion changes remain with DT-5**, not an unreported pass or a new DT-1 edit.
