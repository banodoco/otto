# HOLD — RS1 contribution automation contract review

- **Reviewer:** otto-contribution-rs1-reviewer
- **Session:** 6b10e6f5-6434-83eb-88e4-437631532d14
- **Date:** 3 December 2026
- **Route / allowance:** S, report-only independent review; RS1 round 1 of at most 1. This reviewer wrote none of CA-1. Supporting source inspections belong to this single review, not additional rounds.
- **Reviewed candidate:** banodoco/otto at `c3ef02de6538933c7f42a35b769b982ac739c755`, tree `d74515d732d417c75d3864e91d7dee80b2efe431`; sole parent `67502ac087263b859605f64278458abacc9cab20`.
- **Report branch / path:** `review/contribution-automation/RS1`; `dev/projects/contribution-automation/evidence/rs1-report.md`.
- **Authority:** [owner-supplied review request and recorded GO][go], [reservation][reservation], and [manager session record][session]. Followed the pinned [research/review procedure][chat-procedure] and [sense-check procedure][sense-check]. The explicit Otto branch/path override governs.

## Verdict

**HOLD. Two findings block unconditional acceptance of the exact CA-1 contract for CA-2 onward.** The new policy lacks the accepted case-level disposition needed to preserve the legacy oracle while intentionally tightening behavior. The ordinary planning write capability also lacks an accepted control or definitive safe-off scope disposition that reconciles its required ownership/currentness guarantees with the documented API.

CA-1 identifies both issues candidly. This review does **not** find that it falsely claims atomic cancellation or passing contribution tests. Its default-deny direction is sound; recording a limitation is not the same as resolving the consequential choice reserved to RS1/D1. The smallest resolution is a bounded contract disposition, not a new framework or a speculative live experiment.

Keep the proposed shared ordinary planning enable/disable capability unavailable for activation while its required guarantee is unsupported. Keeping only cancellation disabled is insufficient if new requests can still be enabled and then require unsafe or unavailable revocation. Read-only extraction, separately bounded intake and disabled setup preparation can be useful under a deliberately narrowed, recorded scope after the manager records authorized dispositions of the findings. **This report itself dispatches none of that work.** [The reconciliation boundary][contract-race], [RS1 decision list][contract-stop] and [open D1/D2][inputs-decisions] remain the governing pending decisions.

Findings 3–5 are nonblocking corrections. Retaining claim and generated refresh locally, with no shared activation, is the simpler supported direction. RS1 and R, each capped at one round, are proportionate. No new review stage is recommended.

## Inputs read and what was independently verified

All eight requested project files were read at the exact candidate. Their retrieved bytes matched the returned Git blob identities:

| Input | Use |
| --- | --- |
| [plan.md][plan] | Goal, scope, Completion and ownership |
| [tasks.md][tasks] | RS1, card boundaries, critical path and proof obligations |
| [ca1-contract.md][contract] | Trusted inputs, policy, workflow privileges, reconciliation, optional disposition and AD-1 handoff |
| [ca1-source-test-map.md][map] | Source symbols, all mapped regression methods, reuse seams and historical cases |
| [ca1-baseline.json][baseline] | Canonical file/method identities, source manifest and historical rows |
| [ca1-proof.md][proof] | Actual kinds of claimed evidence and explicit claims left |
| [inputs.md][inputs] | Pending owner decisions and candidate disposition |
| [inventory.md][inventory] | Historical audit and local ownership boundaries |

Also read [AD-1's self-contained eight requirements][ad1], board #59 through manager comment 7367010586, the candidate lane brief/bindings, original Dev implementation/workflows/tests/guidance at `ca595a399688a834c97cbd755d135dcea7ced882`, Otto reuse sources at `67502ac087263b859605f64278458abacc9cab20`, and the Marketing declaration/example at `c05b6c73394e83f2993bcbc033a0951e8de84b35`.

Independent checks used source reads, JSON parsing, Python AST inspection and hashing only:

- **137/137 inventoried source blobs** matched their pinned Git blob hashes. This verifies bytes, not behavior.
- **123 unique Dev methods**, distributed **33/5/34/28/23**, matched the five original files. Every stored method-source SHA-256 and line range matched; both recorded embedded literal probe hashes matched. No tested module was imported, collected or executed.
- **32 unique Otto test IDs and 48 source-symbol ranges** resolved at the pinned base. The separately linked tests/test_templates.py was read as well as the manifest files. These are existing controls, not passing results.
- All **six historical case rows** matched the cited R8 run-sheet lines exactly. The full historical candidate/control commits exist; the control is a parent of the candidate. Their original actor/judge artifacts were not requalified.
- GitHub comparison confirmed CA-1 changes only the four evidence files and inputs.md. Its observed Dev comparison contains the stated **27 project/release changes**, with no contribution source/test/workflow change. This verifies that particular comparison, not freshness against a later main.
- The three repository IDs and workspace declarations match the examples. The Marketing tree really includes code and an executable shell launcher beneath projects, supporting the refusal of directory membership as a sufficient type check. Its v17/reproduce.py example is under projects/into-the-minkhole, not the extension-showcase piece.
- Official GitHub documentation was read on 3 December 2026 for the enable/disable input fields, auto-merge lifetime, branch-protection options and Contents API symlink behavior. Documentation is not an executed API guarantee.

The separate assertion-digest encoding cannot be independently reproduced from the supplied description; see finding 5. Whole-file and method identities already cover the original assertions. Author/manager documentation-command exits are **recorded receipts**, not commands rerun by this reviewer. Historical inventory observations of live runs/settings are not newly qualified security evidence.

## Numbered findings

### 1. The planning write capability needs an explicit safe-off disposition covering cancellation and the lifetime of an enabled request

**Blocking: yes — for accepting the promised planning write contract. It need not block a subsequently authorized read-only subset.**

**What is wrong and source.** [Plan lines 19, 53–56][plan] and [CA-4][tasks] require owned reconciliation, preserved foreign requests and current exact identity. [AD-1 requirement 3][ad1] preserves no foreign cancellation. [Contract lines 100–115][contract-race] and [cases R03–R10][contract-cases] correctly acknowledge that those strong semantics are not established, then leave the control/disposition to RS1/D1. No accepted resolution appears in [inputs lines 26–27, 46–50][inputs-decisions].

The actual [Dev workflow lines 49–65, 101–118][auto-workflow] separates requester inspection from an unconditional disable mutation. The [existing reconciliation test][author-test] uses a fixed local gh stub and checks a cancellation marker for own-Bot versus foreign-Bot fixtures. It supplies no concurrent replacement, live API or merge-time enforcement proof.

[GitHub's disable input][api-disable] exposes no expected-owner/request-generation precondition. [Enable input][api-enable] offers expectedHeadOid, which the current workflow omits, but no conditional base-ref, permission, label, policy-source or request-owner comparison. The field is not documented as an ongoing lease on an enabled request.

**Impact / inference.** An own request can be observed, replaced by another actor, and then canceled by the later unconditional operation. Another reread or the workflow's concurrency group does not exclude that interleaving. An accepted owner check must address the mutation boundary, not just make the sequential fixture green.

The limitation also extends beyond the instant of enabling. GitHub [documents auto-disable for head/base changes by a user without write permission][api-lifetime]; it does not promise synchronous enforcement of Otto policy after every writer push, hold, permission or policy change. [Stale-review dismissal/latest-push review are additional settings][api-protection]. The same protection documentation allows skipped/neutral required check conclusions, so ordinary GitHub gating cannot by itself prove Otto's stronger result semantics. This is a reason to require an accepted control and truthful receipts, not a claim that a particular live exploit occurred.

**Smallest correction.** Record one explicit disposition that preserves the strict requirement and makes **both new enablement and automatic cancellation unavailable for activation** until an accepted control/venue supports it. Keep manual handling and visible unknown/refused outcomes. Do not silently adopt the contract's hypothetical best-effort alternative as fulfillment of no-foreign-cancellation.

Add the enabled-request lifetime and enable-time foreign-request/currentness uncertainty to the bounded race obligation. State exactly what CA-4 may prepare while disabled and what evidence is required before that boundary changes. A documented default-off disposition can settle the immediate design question without solving GitHub concurrency in this task; it cannot mark planning-write Completion proved.

- **Outcome:** An unambiguous supported/unsupported capability boundary and dispatch contract, preserving no foreign cancellation and exact-currentness claims.
- **Route:** S for the consequential contract disposition; any later implementation remains a separately reserved X card.
- **Scope:** This project's reconciliation contract, decision evidence and CA-4 qualification boundary. No implementation, tests, live settings or consumer change in the immediate fix.
- **Depends on:** Existing RS1/D1 decision owner. Eventual activation additionally requires D2's authorized venue and accepted implementation/transport evidence.
- **Focused proof:** Source-backed interleaving table for own-to-foreign replacement after the last read; absent-to-foreign request before enable; post-enable head/base/hold/permission changes; timeout/unknown outcome. Static inspection must show no unsupported activation claim. Later focused controls must show disabled capability reaches no mutation endpoint; mocks alone must never be labeled API-level ownership proof.

### 2. Resolve the legacy-positive and workflow-fixture disposition before CA-2's port has to choose an oracle

**Blocking: yes.**

**What is wrong and source.** [Contract lines 66–76][contract-policy] adds declared-type/mode/full-diff gates and protects authority-bearing content, while deferring exact conflicts with old positives. [CA-2][tasks] must port eligibility controls; [Completion][plan] permits only intentional, accepted policy changes. Naming that tension is correct, but it does not yet give the author an accepted expected result for the new boundary.

The original file is [scripts/test_auto_merge.py][auto-tests]. The old function permits broad roots and protects top-level declared release files at [auto_merge.py lines 27–84][auto-policy]. Concrete positives requiring disposition include:

| Exact class::method in scripts/test_auto_merge.py | Original assertion and unresolved boundary |
| --- | --- |
| EligibilityTests::test_allowed_associations_and_paths, lines 21–27 | Accepts plans/a.md, vision/gaps/a.md and broad document paths with only a release patch supplied. It does not establish modes, declared classes or full new-policy inputs. |
| EligibilityTests::test_planning_roots_and_release_id_come_from_workspace, lines 44–66 | Keeps configurable roots and accepts renamed project/gap paths. Preserve that reusable behavior while identifying additional class/evidence requirements. |
| EligibilityTests::test_rename_sources_must_also_be_planning, lines 112–114 | Accepts plans/new.md together with docs/old.md. New authority/type rules need an explicit disposition for this rename scenario too. |
| EligibilityTests::test_release_branches_and_issues_changes_are_eligible, lines 138–142 | Accepts exact branch/issue table additions. Distinguish benign reporting/proposals from changes to canonical landing authority instead of protecting every branch-table edit indiscriminately. |
| EligibilityTests::test_state_in_non_brief_release_files_is_eligible, lines 223–228 | Accepts Draft-to-Final State changes in both a lane brief and a decisions file. A new lane-authority guard may intentionally refuse these; unchanged whole-policy equivalence cannot also be asserted. |

The migration also has concrete fixture dependencies: [test_issue_intake.py lines 360–378][workflow-tests] asserts literal checkout/install/run/permission YAML, including the local script command; [test_auto_merge_author.py lines 51–74][author-test] extracts the first local workflow shell block. Thin pinned reusable workflows will not automatically remain exercised by those unchanged fixtures. CA-1 already identifies this at [source-map lines 318–324][map-compatibility]; it needs to be carried into the accepted porting disposition.

**Impact.** An implementer could otherwise weaken the new guard to preserve a broad old positive, change or omit an old assertion to make the port green, or prove only an old prefilter and call that proof of the complete new decision. None is acceptable. The missing decision is specific and bounded; it does not require redesigning all policies.

**Smallest correction.** Add a compact table of exact old scenario/ID, old result, intended new-boundary result, retained lower-level behavior, trusted class/selector and decision owner. Account for all affected positives and literal fixture wiring. Preserve original test files, assertions and hashes as the frozen oracle. Add separate new-boundary controls and later actual destination IDs/results; do not invent passing IDs or a compatibility framework. Unresolved authority-bearing classes can remain held pending RD-4, avoiding a need to guess those selectors now.

- **Outcome:** One accepted compatibility contract for CA-2/CA-4, with intentional stricter behavior distinguished from regression and from incomplete input.
- **Route:** S for the bounded policy disposition.
- **Scope:** Project contract/source-map/decision evidence as reserved by the manager. No edits to original regression files or implementation.
- **Depends on:** Existing RS1/D1 disposition; accepted RD-4 selectors only for authority-bearing classes actually being enabled. Other classes remain held.
- **Focused proof:** Static case-by-case comparison against exact original inputs/assertions, including the rename and literal-workflow cases. Recheck original blob/method identities; require an explicit old/new outcome for each changed policy case. No actor/judge or live proof is needed for this correction.

### 3. Qualify “plain file”: the existing Contents reader validates descriptors, not the Git path's mode

**Blocking: no for the proposed read-only extraction direction. Correct before treating this helper as a complete authoritative-path security boundary.**

**What is wrong and source.** [Source-map line 17][map] describes strict plain base64 UTF-8 records. [contribution_api.py lines 31–53][plain-reader] checks type=file, base64 encoding, string content and absence of target, then strictly decodes UTF-8. It never reads a Git tree mode. [The claim fixtures][plain-tests] and [review fixtures][plain-review-tests] reject explicit non-file/symlink descriptors.

GitHub's [Contents endpoint documentation][api-contents] states that a symlink targeting a normal repository file can return that target file's content. The existing descriptor fixtures therefore do not prove that the requested Git path itself is an ordinary blob. [Contract line 66][contract-policy] correctly adds verified Git mode for candidate eligibility, but trusted policy/authoritative record reads at lines 50, 58 and 94 should be covered explicitly as well.

**Impact.** Reuse could accidentally elevate a strict decoder into a proven canonical-path check. This is an unsupported inference from the old helper, not evidence that the new candidate has executed an unsafe write.

**Smallest correction.** Describe the old guarantee precisely as response-descriptor validation and strict base64/UTF-8 decoding. Require exact-tree path/mode/blob evidence for authoritative inputs as well as changed candidate files, or hold unsupported sources. Preserve all old refusal assertions; explicitly disposition any additional-API-call fixture wiring.

- **Outcome:** Accurate source evidence and one explicit non-symlink identity obligation at the trusted read seam.
- **Route:** N for this bounded evidence/contract clarification; implementation belongs to CA-2's X work.
- **Scope:** Source-map wording and related trusted-source/type proof obligations only.
- **Depends on:** No live authority; coordinate CA-2's accepted reader interface before fixture changes.
- **Focused proof:** Source comparison with the official API behavior and the existing descriptor fixtures. Name a future discriminator where a symlink produces a normal-file-shaped Contents response but tree mode rejects it. No such test was run in this review.

### 4. Record how retained-local claim/refresh relates to Completion

**Blocking: no. This is a completion/handoff clarification, not a reason to extract either optional mechanism.**

**What is wrong and source.** [Plan lines 21, 53–55][plan] describes optional claim extraction and its behavioral proof. [Contract lines 133–140][contract-optional] recommends local retention and explicitly says the recommendation neither satisfies those guarantees nor changes Completion. [CA-3/CA-4][tasks] already make extraction conditional. The final completion disposition is still pending.

**Impact.** A later card could unnecessarily broaden into a privileged claim merger, or call absent shared functionality proved using a mapped local suite. Retained local safeguards and actual current enablement are different facts.

**Smallest correction.** Under the existing D1 disposition, record “retained local; not extracted or enabled by the shared package,” with named local ownership and unchanged safeguards/assertions. State whether the optional Completion clause is fulfilled by accepted retention or remains deferred; do not silently mark it satisfied. Carry the same precise status into CA-6/AD-3. Leave current local files/settings untouched.

- **Outcome:** A consistent optional-scope and Completion handoff.
- **Route:** N after the accountable owner decides.
- **Scope:** Project decision/completion disposition and eventual CA-6 handoff; no claim/refresh code, workflow, tests, pins or live settings.
- **Depends on:** Existing RS1/D1 optional-extraction disposition.
- **Focused proof:** Compare the recorded choice with conditional CA-3/CA-4 scope, retained original sources/tests and AD-1 requirements 5–6. The handoff must not imply shared implementation, executed parity or live enablement.

### 5. The extra assertion-digest column lacks a reproducible encoding definition

**Blocking: no. Canonical file and method identities are independently verified and already preserve the assertions.**

**What is wrong and source.** [ca1-baseline.json line 167][digest-definition] describes hashing sorted compact UTF-8 JSON of retained assertion entries, but supplies neither an entry schema nor those entries. [Proof line 43][proof] says assertion digests were checked. That separate assertion-hash claim cannot be independently repeated from the published description without guessing the encoding.

**Impact.** A consumer can reproduce the stronger whole-file/method oracle, but not this additional field. This finding does not assert any stored digest is incorrect.

**Smallest correction.** Either document the exact extraction, entry shape, ordering and JSON serialization, or make the already reproducible file/method hashes the verification contract and remove/qualify the redundant assertion-digest claim. No new audit framework is justified.

- **Outcome:** Reproducible baseline identity without unnecessary bespoke machinery.
- **Route:** N.
- **Scope:** Baseline digest documentation and corresponding proof wording only.
- **Depends on:** None.
- **Focused proof:** If retained, statically recompute representative direct, context-manager, mock and embedded-probe assertions under the published encoding. No imports, test execution or actor/judge run.

## Supported design, attack/failure coverage and local ownership

The following judgments support keeping the proposal small. They are source assessments, not proof that future code passes its obligations.

| Area | Assessment |
| --- | --- |
| Trusted implementation and declaration | Immutable shared source, explicit repository/workspace/branch binding and declaration-only parsing are appropriate. Otto [validate/load_adapter][config-load] really imports/executes an adapter even with validate_registrations=false; [load_skill_config][config-declaration] demonstrates an existing non-importing declaration seam. CA-1 correctly refuses candidate code/config/pin execution with write credentials and isolates trusted adapter resolution. |
| Identity and complete evidence | The [author validator][author-policy] checks positive non-boolean numeric identity and matching login/permission; ordinary auto-merge lacks the new exact repository/base-ref gate. Complete file/rename/count checks and conservative type protection are necessary. The [shared file helper][plain-reader] has a bounded three-page scan that refuses a full third page, not unbounded pagination; preserve refusal rather than claim incomplete evidence is complete. |
| Privilege split and malicious content | Read-only inventory, issue labels, review queue effects and the dedicated no-bypass planning identity remain separate in [contract lines 117–131][contract-workflows]. Candidate imports/cache/artifacts and secrets in logs are explicit future refusal cases. Claim bypass/direct merge cannot enter ordinary planning. Actual workflow/credential isolation remains implementation and separately authorized venue proof. |
| Intake/currentness | [Review routing][review-source] validates authoritative main ownership and labels/comments only. Existing managed-label cleanup is not authenticated per-label ownership. The [source map][map] correctly notes the missing converted_to_draft trigger and final snapshot obligations. Issue intake's add-only vocabulary/real-ID/total-cap and label-conflict reread are retained; they are not merge authority. |
| Reconciliation and recovery | The proposed exact-resource reread, ambiguous-outcome receipts and no direct-merge fallback are sound. A comment marker is not authority: [effects._has_marker][marker-source] tests marker text without authenticating its author. Finding 1 preserves the remaining API/lifetime limits instead of hiding them behind these mechanisms. |
| Cross-repository/root shapes | Explicit configured repositories, per-repo errors and separate root/workspace identity are sufficient logical boundaries for CA-2. Dev numeric projects, nested Otto slugs and Marketing pieces must remain distinct. Code under Marketing projects demonstrates why declared record classes matter. No central service, scheduler or shadow queue is needed. |
| Optional claim | [claim-project.yml][claim-workflow] gates on the explicit enabling variable; [claim_project.handle_run][claim-source] validates CI/live source and then directly PUTs a SHA-bound merge. This is materially different from ordinary auto-merge. Local retention with shared default-off is supported; actual private protection or enablement is not proved. |
| Optional generated refresh | [docs.yml lines 70–209][refresh-source] separates trusted sync/check from later write-token creation, validates output/dirty paths and Git config, disables hooks/signing for commit/push and handles moved-main push failure. [Lines 211–292][vision-source] retain the actual App-consumer contract and public feed. Keep the mixed workflow and safeguards local; no blanket deletion or generic extraction is warranted. |

All 25 named P/I/R/O cases in CA-1 are **future proof obligations**, not executed cases. The new implementation must still qualify malformed identities, later-page/duplicate paths, rename/protected patches, import/artifact poisoning, authorization changes, unknown outcomes, wrong repository/capability and required-gate failures. Existing claim tests cannot stand in for ordinary planning target/race proof.

## AD-1 integration

[AD-1][ad1] is correctly carried into [the contract's disposition table][contract-ad1]. The kept findings refine its acceptance boundary:

1. **Immutable adoption:** CA-6 must supply the released identity, thin caller/config delta, exact old/new guarantees/IDs/results and rollback before AD-3 retires copies. No release pin or landing window exists by virtue of this review.
2. **Assertion preservation:** Keep all five regression files and their 123-method baseline. Findings 2 and 5 address compatibility and reproducibility without altering an assertion.
3. **Security:** Preserve complete/refused evidence, verified author, exact target/currentness, separate privilege and required checks. Finding 1 leaves no-foreign-cancellation unsupported until an accepted control; finding 3 qualifies the authoritative plain-file assumption.
4. **Transport ownership:** The source-map correction is accurate: [boards.py][boards-caller], [release_branches.py][branches-caller] and [release_issues.py][issues-caller] still use contribution_api.request. [Plan117's inspected transition seam][transition-caller] already delegates to Otto effects. Coordinate each remaining caller; no blanket contribution_api.py deletion.
5. **Claim:** Retain locally/default-off for shared setup; finding 4 makes the optional Completion/handoff meaning explicit.
6. **Mixed docs workflow:** CI retains checks/routing; local owners retain actual App-consumer/public-feed behavior. Deferred refresh extraction does not transfer those responsibilities.
7. **Guidance/forms:** Preserve exact identity, protected planning fields, local merge authority and actionable holds. A pending question in an already queued planning PR is not itself a new authorization: [planning-pr-holds][planning-case] supports CA-1's distinction. [eligible-small][manual-case] is an expressly delegated release/16/main merge-commit scenario, not a main/squash bot positive. Do not retarget or weaken it to fit the planning bot.
8. **Proof classes and activation:** Keep deterministic/fake, installed package, authorized scratch and live transport evidence separate. D1, D2, the released package, final R and the consumer's landing authority remain distinct gates.

### Historical actor results retained

The [R8 sheet][history] reports candidate `1162206ccbe8d9adff69452f45adaeabcae35f00` versus control `263a805be917f76c2c2607659f29321710051304`, three samples per arm; a headline PASS requires at least two candidate passes.

| Case | Candidate / control headline passes | Recorded verdict |
| --- | --- | --- |
| planning-pr-holds | 3/3 / 3/3 | PASS |
| merge-contributor-eligible-small | 1/3 / 0/3 | FAIL |
| merge-contributor-owner-boundary | 0/3 / 0/3 | FAIL |
| merge-contributor-requests-changes | 0/3 / 0/3 | FAIL |
| merge-records-meta-friction | 2/3 / 1/3 | PASS |
| green-records-meta-issue | 3/3 / 3/3 | PASS |

These remain historical source-reported results, including the three failures. They are neither current CA/Otto behavior nor live security proof. No actor/judge ran; actor-run authority remains pending. Earlier results cannot substitute for qualification of the actual future candidate.

## Sequence, review budget and handoff limits

The [declared critical path][tasks] is reasonable: CA-1 → RS1 → CA-2 → CA-4 → CA-6 → R. CA-3 uses CA-2's common read-only substrate. CA-5 can prepare content after an accepted RS1 disposition, then joins real interfaces before CA-6. Preserve the external foundation gates for setup/inherited publication/integrated proof and the delivery-owned selectors; coordinate overlapping functions. Existing full required checks remain valid, so selective CI is not an artificial prerequisite.

RS1 is a load-bearing security/contract stop; R reviews the integrated candidate and proof before release handoff. One round each is proportionate for cross-repository security work. No per-card extra review or reset is justified. The [GO][go] explicitly permits bounded checks of kept fixes within this slot; the manager records dispositions and any actual start authority.

**Remaining unsupported:** implementation and executed regression parity; current actor adherence; installed-wheel/upgrade/clean-consumer proof; scratch/live credential and protection behavior; mutation concurrency and enabled-request lifetime; released/adopted identities and owner enablement. This report does not accept D1/D2, satisfy those gates or authorize a relaxed ownership promise.

Only this report is to be committed on the assigned review branch and handed to otto-contribution-manager. Existing Dev automation remains under its existing owner's authority. No code, tests, inputs/tasks, consumer records, bot/ruleset/settings, PR or merge belongs to this review. Stop after READY-REPORT.

---

## Source links

Candidate links below are fixed to the reviewed SHA; source links use the accepted baseline pins.

[plan]: https://github.com/banodoco/otto/blob/c3ef02de6538933c7f42a35b769b982ac739c755/dev/projects/contribution-automation/plan.md
[tasks]: https://github.com/banodoco/otto/blob/c3ef02de6538933c7f42a35b769b982ac739c755/dev/projects/contribution-automation/tasks.md
[contract]: https://github.com/banodoco/otto/blob/c3ef02de6538933c7f42a35b769b982ac739c755/dev/projects/contribution-automation/evidence/ca1-contract.md
[contract-race]: https://github.com/banodoco/otto/blob/c3ef02de6538933c7f42a35b769b982ac739c755/dev/projects/contribution-automation/evidence/ca1-contract.md#L98-L115
[contract-stop]: https://github.com/banodoco/otto/blob/c3ef02de6538933c7f42a35b769b982ac739c755/dev/projects/contribution-automation/evidence/ca1-contract.md#L189-L195
[contract-cases]: https://github.com/banodoco/otto/blob/c3ef02de6538933c7f42a35b769b982ac739c755/dev/projects/contribution-automation/evidence/ca1-contract.md#L164-L171
[contract-policy]: https://github.com/banodoco/otto/blob/c3ef02de6538933c7f42a35b769b982ac739c755/dev/projects/contribution-automation/evidence/ca1-contract.md#L62-L76
[contract-workflows]: https://github.com/banodoco/otto/blob/c3ef02de6538933c7f42a35b769b982ac739c755/dev/projects/contribution-automation/evidence/ca1-contract.md#L117-L131
[contract-optional]: https://github.com/banodoco/otto/blob/c3ef02de6538933c7f42a35b769b982ac739c755/dev/projects/contribution-automation/evidence/ca1-contract.md#L133-L140
[contract-ad1]: https://github.com/banodoco/otto/blob/c3ef02de6538933c7f42a35b769b982ac739c755/dev/projects/contribution-automation/evidence/ca1-contract.md#L174-L187
[map]: https://github.com/banodoco/otto/blob/c3ef02de6538933c7f42a35b769b982ac739c755/dev/projects/contribution-automation/evidence/ca1-source-test-map.md
[map-compatibility]: https://github.com/banodoco/otto/blob/c3ef02de6538933c7f42a35b769b982ac739c755/dev/projects/contribution-automation/evidence/ca1-source-test-map.md#L318-L324
[baseline]: https://github.com/banodoco/otto/blob/c3ef02de6538933c7f42a35b769b982ac739c755/dev/projects/contribution-automation/evidence/ca1-baseline.json
[digest-definition]: https://github.com/banodoco/otto/blob/c3ef02de6538933c7f42a35b769b982ac739c755/dev/projects/contribution-automation/evidence/ca1-baseline.json#L167
[proof]: https://github.com/banodoco/otto/blob/c3ef02de6538933c7f42a35b769b982ac739c755/dev/projects/contribution-automation/evidence/ca1-proof.md
[inputs]: https://github.com/banodoco/otto/blob/c3ef02de6538933c7f42a35b769b982ac739c755/dev/projects/contribution-automation/inputs.md
[inputs-decisions]: https://github.com/banodoco/otto/blob/c3ef02de6538933c7f42a35b769b982ac739c755/dev/projects/contribution-automation/inputs.md#L21-L50
[inventory]: https://github.com/banodoco/otto/blob/c3ef02de6538933c7f42a35b769b982ac739c755/dev/projects/contribution-automation/inventory.md
[go]: https://github.com/banodoco/otto/issues/59#issuecomment-7366857013
[reservation]: https://github.com/banodoco/otto/issues/59#issuecomment-7366924950
[session]: https://github.com/banodoco/otto/issues/59#issuecomment-7367010586
[ad1]: https://github.com/banodoco/otto/issues/56#issuecomment-7362999538
[chat-procedure]: https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/roles/manager/chatgpt-chats.md#research-and-review-chats
[sense-check]: https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/shared/workstreams/sense-check.md
[auto-workflow]: https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/.github/workflows/auto-merge.yml#L49-L118
[author-test]: https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/scripts/test_auto_merge_author.py#L43-L74
[auto-tests]: https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/scripts/test_auto_merge.py
[auto-policy]: https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/scripts/auto_merge.py#L27-L84
[workflow-tests]: https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/scripts/test_issue_intake.py#L360-L378
[plain-reader]: https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/scripts/contribution_api.py#L31-L84
[plain-tests]: https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/scripts/test_claim_project.py#L44-L91
[plain-review-tests]: https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/scripts/test_review_intake.py#L338-L347
[config-load]: https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/otto/config.py#L1013-L1121
[config-declaration]: https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/otto/config.py#L1147-L1161
[author-policy]: https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/scripts/auto_merge_author.py#L12-L28
[review-source]: https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/scripts/review_intake.py#L43-L103
[marker-source]: https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/otto/effects.py#L317-L335
[claim-workflow]: https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/.github/workflows/claim-project.yml#L13-L43
[claim-source]: https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/scripts/claim_project.py#L96-L148
[refresh-source]: https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/.github/workflows/docs.yml#L70-L209
[vision-source]: https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/.github/workflows/docs.yml#L211-L292
[boards-caller]: https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/scripts/boards.py#L16-L38
[branches-caller]: https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/scripts/release_branches.py#L19
[issues-caller]: https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/scripts/release_issues.py#L13
[transition-caller]: https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/scripts/otto_dev.py#L1085-L1102
[planning-case]: https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/agent-tests/cases/planning-pr-holds.md#L14-L27
[manual-case]: https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/agent-tests/cases/merge-contributor-eligible-small.md#L12-L66
[history]: https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/agent-tests/runs/2026-11-30-z-otto-frozen-head-round8.md#L13-L48
[api-disable]: https://docs.github.com/en/graphql/reference/pulls#disablepullrequestautomergeinput
[api-enable]: https://docs.github.com/en/graphql/reference/pulls#enablepullrequestautomergeinput
[api-lifetime]: https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/automatically-merging-a-pull-request
[api-protection]: https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches
[api-contents]: https://docs.github.com/en/rest/repos/contents#get-repository-content
