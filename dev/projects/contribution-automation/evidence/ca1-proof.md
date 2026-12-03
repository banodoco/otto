# CA-1 — Baseline and focused proof receipt

[Contract](ca1-contract.md) · [Exact source/test map](ca1-source-test-map.md) · [Machine-readable baseline](ca1-baseline.json)

## Identity and scope

Task base: `banodoco/otto@67502ac087263b859605f64278458abacc9cab20`, tree `ce7f76df23d1ff32bc49806fb515e46c53161757`. Destination: `task/contribution-automation/CA-1`; the final full commit/tree is recorded in READY-PROOF on [manager board #59](https://github.com/banodoco/otto/issues/59). Only `dev/projects/contribution-automation/inputs.md` and the four `evidence/ca1-*` files change. Adjacent edits: none.

The author verified all three repositories through the GitHub connector, confirmed Otto push permission, created the exact task branch and reread it at the base. [STATUS receipt](https://github.com/banodoco/otto/issues/59#issuecomment-7365052200). Board reporting and the assigned branch are the only remote writes; no PR, merge, CI dispatch, bot activation, settings, credential or permission change.

For source checks, the author used a complete connector-materialized Otto snapshot: all **196 tracked blobs / 1,675,937 bytes** matched their Git blob SHA and size, all modes were `100644`, and reconstructed `git write-tree` matched the source tree above. The local baseline commit is synthetic and used only to compare bytes; it is not represented as the upstream commit. Python/version and actual inner command exits are recorded below. This is source proof, not wheel/install/released-package proof. The manager still owns the required task-head and merged-project-head proof in its own checkout.

## What the baseline means

| Evidence | Actual result | Limit |
| --- | --- | --- |
| Dev static test census at `ca595a399688a834c97cbd755d135dcea7ced882` | 123 unique source methods; file counts 33/5/34/28/23; every method, embedded probe and original blob accounted for | No unittest/pytest import, collection or execution; zero passing tests claimed |
| Relevant Otto source controls | 32 exact test IDs across 12 existing seams, AST-resolved source ranges | Not run; these are reuse controls for later cards |
| Three workspace examples | Exact Dev numeric project, nested Otto slug project and Marketing piece paths/configuration inspected | Proposed policy examples, not enabled automation or runtime fixture proof |
| Dev drift check | Contribution source/workflow/test/config/guidance/case bytes unchanged at observed main `6464a139fd06a934c14b259eb8ab82e642512bde`; all 27 changed blobs are project/release records | Snapshot observation, not future-head freshness or transport proof |
| Six behavioral cases | Historical R8 run sheet retained: planning holds PASS; eligible-small FAIL; owner-boundary FAIL; requests-changes FAIL; meta-friction PASS; green-meta PASS | Candidate/control identities and sample counts in source map; no current actor/judge proof, actor-run authority pending |
| Policy and API cases | P01–P10, I01–I04, R01–R10, O01 explicitly name positive, refusal and race outcomes, existing controls and gaps | Requirements, not tests run; strict requester-swap cancellation remains unsupported without accepted control |
| Optional mechanisms | Claim and generated-refresh source/test safeguards mapped and recommended for local retention | No claim that extraction, activation or live equivalence occurred |

## Source documentation commands

The baseline commands below ran in order on the exact source tree before evidence edits. The same block also ran on the authored evidence, with the actual inner process exits shown below. No Astrid command or contribution test runs as part of this block.

| Exact command from Otto root | Base exit | Candidate exit |
| --- | ---: | ---: |
| `python3 -m otto.cli --root dev skills build` | 0 | 0 |
| `python3 -m otto.cli --root dev views generate` | 0 | 0 |
| `python3 -m otto.cli --root dev check` | 0 | 0 |
| `python3 -m otto.cli --root dev pipeline show delivery release:workspace-delivery` | 0 | 0 |
| `git diff --check` | 0 | 0 |

Baseline observations: skills build created the two expected local skill packages; views generation left tracked files unchanged; check returned no diagnostics; pipeline show resolved the one release/lane to all five existing projects; diff check was clean. The candidate block also exited zero throughout, produced no check diagnostics or generated tracked-file changes, and resolved the same five projects: astrid-dev-adoption, change-aware-validation, complete-workspace-foundation, contribution-automation and release-lane-delivery. These checks verify structure and links, not design acceptance or live authority.

Author venue: the byte-verified source snapshot in this task's workspace, using Python `3.12.16 (main, Oct 26 2026, 14:08:45) [Clang 23.1.3 ]`. Commands execute the root Otto source through `python3 -m otto.cli`, not an installed distribution. The final receipt content is checked again by the same block before the connector push. The remote parent must be the exact task base above, never the synthetic local comparison commit.

## Mechanical evidence audit

Static audit **PASS**: all **137 inventoried source blobs** match their pinned Git blob identities; all **123 unique Dev methods** match the original source-method SHA-256 values with file counts **33/5/34/28/23**; the complete original-file Git blob identities and separately specified embedded-probe digests are reproducible source oracles. A supplemental assertion-digest column exists in the JSON but its extraction/serialization schema is not published; it is diagnostic only and is not an independent verification claim. All **32 unique Otto test IDs** and their source ranges resolve; the machine baseline parses; and the original CA-1 diff was exactly the five permitted project evidence/decision paths. Existing implementation, tests and assertions are byte-unchanged. The Otto documentation check resolves the local evidence links.

During the source audit, 66 temporary research copies had one extra terminal newline introduced while materializing text. Each was corrected only when removing that single newline reproduced the entire pinned Git blob SHA; the final source audit has zero unresolved mismatches. These were temporary read copies, not changes to repository implementation or tests. This audit reads source with Python AST/hash functions; it never imports the tested modules or substitutes for the existing tests. No audit runner or second test framework is shipped.

## Claims left and receiver

- **Manager:** task-head and merged-head source checks in the named local venue; project integration/progress and the existing independent RS1. Task pushes trigger no proof workflow, so there is no hosted run ID.
- **RS1/D1:** the report and manager's disposition proposals are integrated; exact policy/fixture compatibility and any acceptance of the planning-write safe-off boundary still require the accountable owner's decision. Optional claim/refresh retention does not satisfy Completion until accepted. No second review round was commissioned.
- **CA-2/3/4/6:** real implementation, exact old/new test IDs and results, new guards and fake API fault/race cases, package/wheel/upgrade proof and affected joins. Existing source assertions remain untouched.
- **CA-5/6:** inherited guidance behavior on the current candidate through the existing runner; actor-run authority pending, and historical failures remain failures.
- **Owner D2 / CA-6 / AD-3:** authorized scratch venue, repository-scoped identities/settings, actual protection and transport proof, immutable release/adoption/rollback and live enablement. Static source/API schema is not live security evidence; atomic requester ownership and immediate revocation are not proven.

CA-1 stops at this evidence handoff. No merge, tasks.md tick, PR or next task belongs to the author.
