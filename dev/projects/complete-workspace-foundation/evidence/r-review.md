# R — Independent final review and release handoff

**Verdict: HOLD.** Three blocking findings and three nonblocking findings below. This is the single authorized R round (1/1 consumed); bounded correction tasks and their focused verification belong to this same slot, not a second review. The green deterministic suite is valuable evidence, not sufficient evidence for safe populated-workspace upgrade and all of the completion promises.

## Identity, authority and method

- Repository: banodoco/otto. Reviewed project branch: `project/complete-workspace-foundation`.
- Baseline: `67502ac087263b859605f64278458abacc9cab20` (recorded baseline tree `ce7f76df23d1ff32bc49806fb515e46c53161757`).
- Exact integrated head: `b2e3e9c972162e219c9b8fad1aa2bf1725915722`; Git tree `71694f44a0f0b11281c8afc8b9852c3a9c2941b5`. Verified remote project ref, Git commit/tree identity and [exact comparison](https://github.com/banodoco/otto/compare/67502ac087263b859605f64278458abacc9cab20...b2e3e9c972162e219c9b8fad1aa2bf1725915722): 51 commits ahead, zero behind, 82 changed paths. No moving-main substitution for that source.
- Reviewer: fresh independent, no project authorship. Reserved holder `otto-foundation-r-final-review`; actual launched chat `otto-foundation-r-review`, [session](https://chatgpt.com/c/6b122f45-ff7c-83eb-915f-48f8f22ad95e), as recorded in [launch receipt #57/7399816833](https://github.com/banodoco/otto/issues/57#issuecomment-7399816833). Route S judgment, **actual ChatGPT mode Extra High** because the Pro limit is hit and the standing owner rule requires Extra High (GO). No separate helper verdict.
- Read the [pinned review procedure](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/roles/manager/review.md) first; then the [lane brief](../../../../releases/workspace-delivery/briefs/workspace-delivery.md), [GO R](https://github.com/banodoco/otto/issues/57#issuecomment-7399247786), [reservation](https://github.com/banodoco/otto/issues/57#issuecomment-7399722141), plan, tasks, inputs, F-1 inventory, operating-layer decision/review, RS1 report/dispositions, F-5 acceptance evidence, board task/proof/merge receipts, and release/adoption/transfer records. Main progress receipts are separate from the fixed project code tree; checked both rather than treating an old checkbox on the project branch as current execution state.
- Read-only GitHub source/diff and board review, including the integrated per-file patches and relevant original/current implementations and tests. The one large F-1 evidence patch unavailable in the comparison was read directly as the full file. No native test, Git shell, install, actor, judge, live handoff or costly operation executed by this reviewer. All actual test exits below are attributed to the manager or recorded proof owner; I did not independently obtain the full native logs or a wheel binary. The failure paths in findings 1–4 are static counterexamples, not measured failures. No changes to product, consumer pins, release, project branch or task state; only this report and addressed board handoff.

## Review evidence and scope

The historical RS1 report was HOLD, not a retrospective ACCEPT. The four blocking design findings were dispositioned under the same 1/1 slot; the manager's [RELEASE RS1](https://github.com/banodoco/otto/issues/57#issuecomment-7370764449) identifies closure head `0d61200fe69f7bcd424469ab446b71146eebb7b9`, tree `0b34fa41e0520cb1f73f22e8f12e7c24a920c868`, and exact lane checks exit 0. Read [RS1 report](rs1-review.md) and [inputs](../inputs.md) together: (1) shared preview/apply and selected current-state contract accepted by delivery, no custody or enrollment inferred; (2) finite AD-1 starter disposition with named adoption, contribution and delivery joins, not carte blanche for their implementations; (3) sole route-family home settings, accountability separate; (4) qualified parent resolves the selected effective source through one explicitly accepted replacement while ordinary links preserve their actual origin. Findings 5–6 were accepted bounded limitations/source locator corrections. The closure records the accepted joins (#72/7369958265, #59/7370232553, #61/7369702018); it does not authorize implementation, actor execution or publication. D1 remains an explicit open decision. Separate task GOs and subsequent merge receipts, not RS1 alone, establish the implementation boundary.

| Task | Exact recorded integration/proof | Independent source/evidence assessment |
| --- | --- | --- |
| F-1 | [MERGED #57/7363483033](https://github.com/banodoco/otto/issues/57#issuecomment-7363483033), task `6ffc43f1482e2cd82ee93bd09a2bf49200e35fb6`, merged `dae8de72557f2c698b6d7c6ddda703ca7e272c4b`. Five lane commands passed; empty local workstream search and unknown manager role refusal reproduced; no test/actor run. | [Inventory](f1-inventory.md) records package/tag/source and actual Dev/Marketing identities, canonical origins, local policy and overlaps, decision-to-home and live-link maps, setup/upgrade semantics and negative cases. RS1 corrections above constrain implementation. F-1 explicitly recorded four baselines NOT RUN before migration; that is the permitted pending-authority path in its task, not a behavioral baseline pass. |
| F-2 | [MERGED #57/7375715136](https://github.com/banodoco/otto/issues/57#issuecomment-7375715136): task `077e43b8a898d158c972b9a7aeb0efa05c01b338`; joined `180af1232c4698fcf7fe497e605fc76640728031`; 648 candidate / 653 integrated tests passed and lane proof passed. | `otto/skills/documents.py`, `otto/workstreams.py`, CLI, builder/installer, config and views implement one origin-qualified reader, explicit replacement and parent graph, anchored applicability, local and package identities, full source reads, effective role selector and generated regions. Read `tests/skills/test_inherited_guidance.py`: actual default inventory, invalid replacement, missing/unsafe/ambiguous source/anchor, foreign ownership and real wheel controls rather than only local fixture lists. Content hashes and actual package version are separate from declared pin; no claim of verified installed release provenance from version alone. Exact-body copy refusal is not semantic duplicate detection. Existing installation ownership is conservatively checked; see finding 4. |
| F-4 | [MERGED #57/7375714589](https://github.com/banodoco/otto/issues/57#issuecomment-7375714589), integrated task `c472d16e5b2f13a20f129642686d9342931bd41f`; [focused proof #57/7375691987](https://github.com/banodoco/otto/issues/57#issuecomment-7375691987) 99 passed. | `otto/templates.py` selects current package manifests and renders new standard/loop instances; explicit workspace common-pack customization is whole and local, not silent fallback; exclusive creation preserves existing projects. Loop requires rounds and seeds its referenced task. Vision subjects/aspirations, typed gap relation and summary are included by default; fresh off omits them. F-3 registers the view. Domain-map deferral, conditional speed/sweep (no new common template justified), CA-owned form content and RD-owned delivery composition remain bounded. **New automatic summary target has an authored-file collision hole (finding 2).** |
| F-3 | [MERGED #57/7390904567](https://github.com/banodoco/otto/issues/57#issuecomment-7390904567); accepted remote holder head b7aeef7d per [custody ruling](https://github.com/banodoco/otto/issues/57#issuecomment-7381892160), bounded task repair `a3a2d25eaf594d0bc4db2c580655f39424a2d3f1`, joined `d7bc4464c7a493e1e30fed5fbc9313c63d5320b5). Full 663 and five lane checks on task and integrated head. | `otto/cli.py` provides one preview/apply with explicit roots, exact source/index, candidate vs installed provenance, owner/intake/context, before/after, conservative refusal, reviewed updates, observed partial effects and repeat no-op. No atomic rollback or authenticated remote custody promise. Root .github wiring verifies advertised tag/commit and independently installs exact pinned source in optional CI; test uses mocked tag, not a real release. `start-session.md` and `hand-over.md` retain authority refusal, connector-only proof receiver, stopped prior writer, exact branch and manual wake boundary. **Directly read repair commit:** the macOS /var alias is accepted only when system alias and exact resolved prefix match; all other symlink traversal still refuses, new negative test added. Required Outcome inserted in workspace-setup; exact inventory constant grows by three real documents, not omission. Manager records base and repaired macOS pass. No unsupported adjacent edits. Findings 1 and 3 concern unproved paths, not reversal of that repair. |
| F-6 | [MERGED #57/7396526433](https://github.com/banodoco/otto/issues/57#issuecomment-7396526433), author `71ddf41e66922b163392790cd87d50dc4c54d769`, integration `ae89f1c6344a4b690b576185c466bfc6dc5bd05f`; 663 passed and lane proof green. | Candidate no longer contains `guidance/run-contract.md`. Precedence, laws and authority table in operating-contract; settings and route table in settings; coordination, check-in, hand-over, green/proof, review, owner-unavailable ledger, host references and role links have distinct homes. F-1 crosswalk and current changed links support the move. No redirect or stub observed. See exact live-caller analysis below and finding 1 for a previously created external workspace. |
| F-5 | [READY-PROOF #57/7398111610](https://github.com/banodoco/otto/issues/57#issuecomment-7398111610), [MERGED #57/7398132645](https://github.com/banodoco/otto/issues/57#issuecomment-7398132645). Four commits, eight paths from `ae89f1c6344a4b690b576185c466bfc6dc5bd05f` to reviewed head/tree. | [Author evidence](f5-acceptance.md) candidly records DNS exit 128 and pending native proof; it is superseded for that candidate by manager native result, not an author-executed pass. Actual changed scope: one existing agent-tests module and additive test, four case fixtures, new acceptance test and evidence. Existing source CI unchanged; no second runner, consumer pin, actor/judge or change-aware selection work. Inherited case status correctly refuses to treat workspace Git identity as artifact proof. See coverage analysis below. |

### F-6 retirement: current callers versus source evidence

The exact recursive tree and removed-file diff establish absence of the old candidate page. Reviewed added/changed guidance, starter and docs patches against the F-1 caller map, read the current starter, operating/settings/role-linked procedures and docs, and inspected the manager's recorded native caller search. No live reference to the removed candidate page found in these surfaces. `otto/starter/agent/start.md` now names operating-contract and settings and inherited guidance; the live relative lane reference at `dev/releases/workspace-delivery/references/astrid-execution.md:53` was changed to `guidance/workstreams/review.md#select-review-stop` by manager commit ae89f1c, exactly as [orchestrator ruling #57/7394578889](https://github.com/banodoco/otto/issues/57#issuecomment-7394578889) permits. The target exists. This is not a consumer pin change.

The candidate's `guidance/workstreams/start-session.md` source trace to Astrid-dev's pinned shared run contract is a different immutable source, not a live Otto target. Historical permalinks in contribution inventory, operating-layer review and F-1 inventory intentionally point at older commits; retain them, do not rewrite history. The protected replacement-name literal in `otto/skills/documents.py:420` is a rejection guard, not a reader, redirect or stub. `dev/agent/start.md:24–36` is an actual still-live caller of its *installed prior pin* (dev's declaration remains unchanged); F-6 explicitly exempts this one while the old pin is installed. RD-7 must replace that local pointer during real adoption. No claim that all existing external workspaces have been migrated. I did not execute a separate native grep; the conclusion concerns the exact source review and manager's recorded search, not an independently run shell scan. The generic previously created starter path is a separate defect, finding 1.

### F-5 acceptance: what ran, what is proved

Manager reports clean detached native checkout at this exact head/tree and the following commands/results: `python3 -m unittest discover -s tests -p test_foundation_acceptance.py -v` 1 passed; `python3 -m unittest discover -s tests -p test_agent_tests.py -v` 60 passed; `python3 -m unittest discover -s tests` 665 passed in 111.5 seconds. `python3 -m otto.cli --root dev skills build`, `views generate`, `check`, `pipeline show delivery release:workspace-delivery`, `git diff --check` and candidate-range diff check all exit 0. Reported candidate wheel SHA-256 `df31f34b5ae892c1f0fe5e550cc60991b2cfefdf69ceada2f57ea4038c560881`. No task-push CI run; main tasks-only PR #93's checks are not a full implementation proof for this project SHA.

Read the actual `tests/test_foundation_acceptance.py:86–413` assertions, not merely its summary:
- Candidate assembled from a Git archive of HEAD and compared with source identities, installed by hash into a disposable venv; actual installed module and resource origins verified. Clean engineering and nested studio workspaces, archived real Otto dev and a synthetic Marketing workspace use the same commands and contrasting vocabulary. Local authored snapshot unchanged by discovery, dev's declaration/pin unchanged. Real inherited/local inventory, content digest, full roles and selection compared with source; scratch install and ownership checks. Missing/ambiguous identity, unknown role/template, missing required file, foreign skill link, existing destination and bad inherited source/anchor have explicit negative controls.
- Populated upgrade compares frozen snapshots before and immediately after wheel switch; local bytes after build; old and current common guidance and template distinguish the artifacts; stale generated output detected and then converges; owned destination links remain; historical standard unchanged. **Only the same-venv synthetic older wheel is proved**. At lines 124–150 the old tree differs from candidate inputs in three paths (version, stand-up text, plan template); both already have the new starter/operating layout. This is not a real predecessor-pin transition or a cross-environment upgrade. Findings 1 and 4 explain why that distinction matters.
- Cold first-handoff checks at 306–327 are source phrase checks, board/parser round trip and case inventory/status/coverage parity. No actual fresh agent, judged decision, session/owner action or handoff. The four fixtures are not observed verdicts. `otto/agent_tests.py:487–515` intentionally sets inherited verdicts stale absent artifact identity (the added regression retains existing local verdict behavior). That closes the false-current classification, not the artifact-bound receipt mechanism.

### Preservation of checks and scope

Examined integrated compare's 19 modified pre-existing test-file patches (no removed test file), additions, and author/manager rulings. Old exact-list/empty local fixture assertions retain their bytes. F-2's explicit empty package setup and the seven subprocess substitutions in `tests/skills/test_skill_builder.py` isolate the prior local-only intent; real inherited default and wheel tests are separately present. Rulings #56/7372641552, #57/7374094882 and #57/7374684136 restrict the change to that class. The F-4 repair inserted the creation marker to the fixture rather than weakening a check. F-3 exact inventory extends expected actual source IDs; negative symlink assertion remains. F-6's approved [fixture ruling](https://github.com/banodoco/otto/issues/57#issuecomment-7395890453) adds minimal operating/settings identities to the deliberately isolated legacy `test_existing_workspace_changes_only_installed_pin`; the original real-resource locator and snapshot assertions are preserved. In `test_starter_wheel.py` the real locator list substitutes the two new files for the intentionally deleted run-contract file, preserving byte comparison. F-5 modifies the existing agent-test suite only by adding its regression. No disabled test, removed assertion, skip, xfail or unauthorized expectation relaxation found in these patches. This does not imply unchanged behavioral breadth: the legacy isolated test and F-5 synthetic older wheel leave finding 1 uncovered.

Integrated implementation surfaces match the six cards and recorded shared seams; the only adjacent lane reference correction is expressly authorized. No new test framework, scheduler, product adapter, release workflow engine, consumer change or broadened publication action found. The project branch progress rows predate the separate main receipts; main has F-1–F-6 MERGED links and the documented F-2/F-3/F-6 rulings. See finding 6 for canonical RS1 progress/authority reconciliation.

## Completion against plan

| Completion item | R disposition |
| --- | --- |
| Clean root/nested installed wheel; roles/shared/local filtering, full guidance, skill build/check/install scratch, provenance, refusal | Bounded deterministic evidence supports this on the tested exact candidate. Package identity is candidate/wheel, not released tag, and scratch installation is not real consumer installation. |
| Fresh agent starts, bounded worker handoff, no authority or host capability refusal, replacement and evidence routing | Cold/read-only procedure and deterministic parser/refusal controls only; actual fresh agent/host/handoff and owner claims open, not complete. |
| Standard and loop valid/invalid creation, missing file, generic extras justified | Supported by installed and focused tests; no generic speed/sweep claimed. |
| Upgrade populated workspace preserving authored bytes and evidence, common updates, generation convergence and installations protected | **HOLD**: same-venv synthetic update proved but actual prior starter and new summary collision are missing; setup credential path also unsafe. Findings 1–3. |
| Run contract retired, correct role/setting paths, four installed actor cases | Source retirement supported within expressly scoped candidate and dev-pin exception; no actor/judge verdict, no artifact-bound verdict and no actual cutover inferred. Prior starter still problematic (finding 1). |
| Otto dev and contrasting Dev/Marketing fixtures; deterministic/installed proof and behavior limits | Source/installed synthetic and archived dev evidence supported; no dependency on Astrid checkout in tested implementation. No real Dev/Marketing adoption or behavioral proof; adoption remains separate. |

## R1.1 — A real pre-retirement starter cannot follow its existing front door after the pin changes

**Outcome:** An already-created generic workspace can reach the new operating layer on the candidate through an explicitly reviewed, preservation-safe upgrade path, without recreating the workspace, a compatibility stub, or silently rewriting local rules.

**Route:** X

**Scope:** F-3/F-6 starter upgrade and F-5 acceptance fixture, existing preview/apply and documented owner-reviewed migration only. No actual consumer changes, live install or new importer.

**Depends on:** F-3, F-6 and F-5; same R slot.

**Evidence / failure:** At the [baseline starter, lines 22–36](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/otto/starter/agent/start.md#L22-L36), a workspace generated before F-6 tells a fresh agent to locate the installed package and read `run-contract.md`, and falsely describes search as local-only after the new pin. The candidate removes that file and changes the *new* starter, but existing workspace files do not change with installation. `otto/cli.py:589–625` populated setup proposes the root intake and optional CI, not a reviewed migration of that front door. The baseline wording uses a literal code path, not a live relative Markdown link to the package, so check need not flag the missing old instruction. The F-5 older fixture at `tests/test_foundation_acceptance.py:124–150,379–413` starts with candidate-era starter text, then varies version, stand-up and plan; it cannot expose this break. The older isolated pin test also creates from current source, not the retired front door. RD-7's explicit exemption for the current Otto dev pointer does not cover every generic workspace. This is a concrete gap in *foundation* upgrade/first-handoff proof, not a request for real prior-release or Dev adoption now.

**Focused proof:** Retain existing tests. Create a populated disposable fixture with the actual pre-retirement starter bytes from the fixed baseline, including an independently authored local rule and historical project; use candidate reader and existing setup path to show the stale instruction at the reviewed head, then on repaired head propose the minimal explicit front-door delta, show reviewed before/after and refusal for unreviewed/edited or foreign files, preserve unrelated bytes, repeat no-op and verify a fresh cold read reaches actual operating-contract/settings/workstreams with no old-page dependency. A documented, explicit manual reviewed edit using existing boundary may suffice; do not make a blanket rewrite or promise actor behavior. Use manager-authorized scratch proof only; no real consumer pin, install or actor run requested in this review.

**Blocking:** yes.

## R1.2 — Automatically registered vision summary can overwrite an authored destination

**Outcome:** Adding the common vision summary never overwrites a pre-existing non-generated local file or silently claims its ownership on upgrade; new opted-in workspace generation still converges.

**Route:** X

**Scope:** F-4 vision view registration/target ownership, the existing F-3 view join and focused view/starter/upgrade tests. No general view overhaul or record migration.

**Depends on:** F-3/F-4 integrated view seam.

**Evidence / failure:** `otto/templates.py:1156–1170` activates a new whole-file view at `vision/summary.md` whenever the already-declarable relation name `gap-pillar` and four kinds exist. It does not require a separate explicit selection or check for an existing authored destination. `otto/views.py:440–465` unconditionally joins this view to builtins, and `views.py:169–185` writes differing contents to the target after a path/symlink guard. That guard does not establish ownership of an ordinary file. On a populated pre-existing workspace with the matching declaration and an authored `vision/summary.md`, `views generate` can replace those bytes with generated content. This is a realistic static counterexample (not evidence it happened on an actual consumer). Fresh F-4/F-5 fixtures start with no foreign summary; the F-5 older fixture already knows the new view. An explicit declaration of a relation is not proof of consent to overwrite an existing file newly taken by a generator.

**Focused proof:** Under a valid structured vision declaration, seed an authored summary with distinguishing bytes before generating. On base/reviewed head demonstrate the collision with an isolated fixture or static reproducer; on fix prove refusal/unchanged bytes and no partial mutation before detecting it. Verify absent target creation, legitimately owned generated summary updates on changed pillar/aspiration, check detects drift, repeat no-op, off remains omitted, preserve authored direction and projects. Require explicit reviewed ownership/selection if converting an existing file; no inferred ownership by basename or matching bytes.

**Blocking:** yes.

## R1.3 — Setup preservation observation reads forbidden credential-file contents

**Outcome:** The generic populated preview/apply can preserve a workspace without opening forbidden credential or token files; any unobservable protected content is explicitly accounted for rather than treated as verified.

**Route:** X

**Scope:** F-3 setup path observation and reporting, focused scratch setup tests and procedure. No real secret inspection, new credential store, provider calls, or expansion of setup authority.

**Depends on:** F-3 setup boundary and F-6 operating-contract law.

**Evidence / failure:** The new `guidance/operating-contract.md#credentials-and-spend` explicitly forbids reading or printing .env, Codex or credential/token files. `otto/cli.py:207–228` enumerates **all** tracked and non-ignored untracked paths; `_setup_observe` at 154–181 opens and reads the entire contents of every regular file and returns its SHA-256. A populated repo with an unignored or tracked .env (or declared credential path) therefore causes even a preview to read it; the same observation occurs during apply. The guard against symlinks and the redaction of arbitrary remote URLs do not address file contents. No raw secret output or actual leak established; hashing still entails reading and records a content-derived value. This is a conflict between common setup and a common non-negotiable law, not a speculative attack on concurrent custody.

**Focused proof:** Add a scratch fake .env and explicitly protected credential path, instrument observation to show no open/read, refuse a proposal targeting protected content and preserve all bytes, and show that omitted/unobservable content is reported without a false digest/custody claim; ordinary non-secret files retain before/after, stale-refusal and repeat-no-op behavior. Choose the narrowest safe exclusion/refusal and documented caller responsibility for other sensitive paths; do not claim perfect secret detection. Never read a real credential as proof.

**Blocking:** yes.

## R1.4 — Same-venv upgrade is not relocation or cross-environment upgrade

**Outcome:** Adoption receivers have an explicit safe recovery/preflight route when owned generated inherited packages still point to the earlier package resource root.

**Route:** X

**Scope:** F-2/F-5 documentation or narrow ownership-safe regeneration of generated output, scratch proof only. Do not relax foreign-link checks or introduce a package cache.

**Depends on:** F-2 installer/builder ownership and F-5 acceptance; relevant when a receiver changes interpreter/resource root.

**Evidence / failure:** `otto/skills/builder.py:388–432` makes inherited repo links absolute to the current installed package resource root and requires every existing package's link to equal it, even for obsolete packages. If the same workspace is upgraded through a different venv or from checkout resources to an installed wheel, its old legitimately generated inherited repo symlink may no longer equal the current root; build/check safely refuse instead of converging. F-5 explicitly reuses one venv and equal resource path (line 379 onward). This does protect foreign ownership; I do not recommend guessing ownership or automatically deleting old output. It does not establish relocation compatibility.

**Focused proof:** If receiver's route changes roots, use two scratch resource roots and a populated generated package/installation; demonstrate current refusal and prove either a documented reviewed regeneration of only owned outputs or narrow authorized recovery, with foreign/unmanaged packages untouched, exact new links and repeat convergence. If an accepted receiver remains in the same root, explicitly record that assumption and stop on mismatches. Do not require a new released package or change live pins to establish the limit.

**Blocking:** no for the same-environment candidate contract; receiver must resolve before a different-root adoption can be qualified.

## R1.5 — Exact input digest and raw proof receipt retention

**Outcome:** The artifact/proof receiver can recover the exact acceptance test's source-input identity and raw result without deriving it from the version string or a green wrapper.

**Route:** N

**Scope:** Foundation acceptance evidence/manager receipt only, not a new test harness or artifact ledger.

**Depends on:** F-5 manager proof already recorded.

**Evidence:** The F-5 evidence asks for HEAD/tree, source input digest, wheel digest and actual inner outcomes; the board provides SHA/tree, wheel hash, command counts, venue and exits, but not the printed source input digest/raw log. The test itself compares candidate/older inputs and prints digests. Native receipt is sufficient to support the bounded assertions as recorded; not evidence of artifact-bound actor verdicts.

**Focused proof:** Link retained exact-head native log or record its printed source/input digest, environment and wheel hash together; if not recoverable say so and preserve the existing receipt. No new costly run or re-labeling of a successor hash as this artifact.

**Blocking:** no.

## R1.6 — Reconcile canonical review and authority records without rewriting history

**Outcome:** A receiving manager/lead can distinguish historical planning status, completed implementation proof, consumed review allowances and outstanding owner decisions.

**Route:** N

**Scope:** Manager-owned canonical project progress and inputs disposition only, in existing records after this report; no new review round and no fictitious owner decision.

**Depends on:** RS1 closure #57/7370764449, this report and same-slot dispositions.

**Evidence:** The fixed branch task rows intentionally lag the separately merged main Progress receipts. On main, the six F rows now link their actual MERGED receipts, but the RS1 row remains unchecked while the integrated inputs and board explicitly record all four blockers closed, 1/1 consumed, RELEASE RS1. The earlier review-round/launch wording is historical, not a fresh zero budget; D1 is still unchecked. Do not interpret that mismatch as either an open design review slot or an owner authorization. The GO R supplies the specific review authority.

**Focused proof:** Link the at-limit RS1 closure in canonical progress and preserve original HOLD/dispositions; record R 1/1, Extra High reason, this report/remaining findings and the actual owner-decision status in the existing records. Validate the documentation and confirm no progress reset or claim that D1 or behavioral proof has been authorized.

**Blocking:** no (the board and integrated dispositions already disambiguate authority for this review).

## Remaining claims and handoff to release/adoption

Carry forward explicitly to the manager and orchestrator for the owner: Lead check-in, worker hand-off, owner-GO refusal and review-stop selection actor **and** judge runs were not authorized, at baseline or candidate. No actual artifact-bound verdict record, real handoff or owner review performed. Cold-read/source tests and a green deterministic run are not those outcomes. Do not mark the project complete on these claims. The manager must carry the three blockers to the orchestrator under the R 1/1 slot, obtain the appropriate bounded fix authority and verify each against its named oracle; no additional independent round. Only the owner through the orchestrator can authorize the behavioral/owner gate or an explicit disposition of remaining scope; not this reviewer.

Read the release master, delivery adoption contract and transfer checklist, and Astrid-dev adoption plan on Otto main. These define the next receiver boundary:
- R is a foundation review, not tag creation, M2 or release promotion. Candidate identity is not a published release. Resolve findings and explicitly disposition the outstanding qualification claims; release lead needs the accepted common candidate and other joined project/rehearsal gates before exact immutable package publication.
- AD-2 requires accepted foundation R and an immutable released package containing that work. M2 requires joined candidate reviews/rehearsal and release authority. RD-7 does the actual populated Otto transfer: record fresh old/new pins and verified tag/commit, clean-clone rehearsal and source/custody, preserve local law/settings/vocabulary, release/lane/project identities, active task rows, review budgets, holds, boards/cursors, branches and writers. Verify inherited runtime/handoff before removing bootstrap, repeat for no-op. It is not replaced by this clean-wheel fixture. Resolve findings 1–4 before relevant adoption, not by adding an unreviewed local copy or silently deleting authored content.
- Dev uses AD-2/AD-4/AD-5 after their named gates; AD-4 waits for RD-7, final integration uses M2. Marketing owner receives the accepted immutable package and coordinates its own explicit pin update. Preserve local policy and explicit replacements; no tag movement, branch-pin substitute, re-copy of generic guidance, or simultaneous uncoordinated migration. The existing pinned dev front door remains valid only for the old installed pin pending RD-7.
- Retain the exact source proof and its limits, not the fiction that one scratch wheel proves the real released artifact, unattended liveness or consumer state. D1 and any outstanding owner choice remain visible.

**Final verdict HOLD**, bounded findings R1.1–R1.3 blocking; R1.4–R1.6 nonblocking as stated. No project completion, publication, consumer-pin permission or new review round is issued. Manager owns landing the report, dispositions and further proof.

Signed: otto-foundation-r-review
