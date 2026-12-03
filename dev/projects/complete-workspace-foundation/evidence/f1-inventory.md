# F-1 — Inherited workspace identity and migration inventory

[Plan](../plan.md) · [Inputs](../inputs.md) · [Task](../tasks.md) · [Accepted operating layer](operating-layer.md)

## 1. Disposition, authority and evidence boundary

**RS1-F1 correction, 3 December 2026:** [§9.1.1](#911-rs1-f1-interface-disposition) records the bounded finding-1 input/result and current-custody proposal, its deciding owners and actual acceptance status. The source inventories and F-1 author-time receipts below remain their original observations; the current RS1 HOLD and consumed round are recorded in [inputs](../inputs.md#rs1--report-and-disposition). This correction is neither a fresh review nor implementation-start authority.

**RS1-F4 correction, 3 December 2026:** [§4.4.1](#441-rs1-f4-semantic-parent-resolution) settles the qualified-parent/replacement rule and names its prospective positive/refusal cases. [Inputs](../inputs.md#rs1-f4--semantic-parent-disposition) records this bounded candidate's authority and verification boundary. Its local documentation-check receipt is separate from the original F-1 author-time receipts below; no resolver behavior is implemented or proved here.

F-1 defines the shared identity contract and inventories its migration consumers. The [operating-layer decision](operating-layer.md) supplies the accepted shape; this document proposes the smallest concrete names, metadata and interfaces for foundation RS1. **No implementation or guidance migration is performed here.** Delivery content/rules remain RD-1/RD-2/RD-3 work, and F-3/F-4 interfaces remain draft until the F-1/RD-1 join and foundation RS1 accept them.

Author: `otto-foundation-f1-author`, one connector-only ChatGPT task under [GO F-1](https://github.com/banodoco/otto/issues/57#issuecomment-7361043743). Write scope is this evidence file and this project's inputs.md, from `67502ac087263b859605f64278458abacc9cab20` on `task/complete-workspace-foundation/F-1`. Implementations, tasks.md, other projects, consumer pins, publication settings and live/paid work remain untouched. Read-only research helpers supplied source inventories; they were not task authors, actor/judge runs or independent reviews. RS1 and R remain unconsumed.

**Author execution receipt:** no local commands, builds, tests, installation, actor scenarios or judge scenarios ran. Connector reads, source-text inventories and GitHub branch/commit operations are the author evidence. Expected command behavior below is a source-derived reproduction specification, never a measured exit. This inventory does not observe any user's local uncommitted files, installed skill directories or actual runtime installation.

**All four behavioral baselines are actor-run authority pending:** Lead check-in, worker hand-off, owner-go refusal and review-stop selection. No actor/judge verdict or migration equivalence is claimed. These baselines must be authorized and recorded before migration, as the F-1 card permits.

The [manager's Run start](https://github.com/banodoco/otto/issues/57#issuecomment-7362090766) names its own Otto checkout as the required proof venue. The early evidence commit `af62cc2b7730500fd24fd95a50e626642610e949`, tree `a32c8654f8153a3cee0df007df67ea19b80fb44e`, was posted in [the first handoff](https://github.com/banodoco/otto/issues/57#issuecomment-7362276402). The [orchestrator's cross-check](https://github.com/banodoco/otto/issues/56#issuecomment-7362342839) reports the five lane commands passing on that early head, with diff check clean. The [manager's first-handoff proof](https://github.com/banodoco/otto/issues/57#issuecomment-7362410632) subsequently records all five lane commands exiting 0 on that same early head in its own clean Otto checkout. Both reports are third-party receipts, not this author's execution, and neither proves the later final evidence head.

The later [owner start-order ruling](https://github.com/banodoco/otto/issues/56#issuecomment-7361940535) allowed RD-1 and AD-1 without waiting for F-1 proof. [RD-1 GO](https://github.com/banodoco/otto/issues/61#issuecomment-7361933788) requires agreement with F-1 and keeps the contract draft. The orchestrator relayed F-1's interface request on #56; [RD-1 replied](https://github.com/banodoco/otto/issues/56#issuecomment-7362464435), and [AD-1 supplied consumer requirements](https://github.com/banodoco/otto/issues/56#issuecomment-7362631112). F-1 [accepted RD-1's four behavioral obligations](https://github.com/banodoco/otto/issues/57#issuecomment-7362667858) for the joint review candidate and incorporated AD-1's requirements in §9.1. This supersedes the first slice's assumption that those GOs or requirements were still waiting. The [manager's relay](https://github.com/banodoco/otto/issues/56#issuecomment-7362727801) and [RD-1's explicit reconfirmation](https://github.com/banodoco/otto/issues/56#issuecomment-7362775722) complete the author-level join. Both RS1 dispositions remain gates; the agreement is not implementation approval.

## 2. Immutable source and workspace inventory

### 2.1 Snapshots and provenance

| Surface | Commit / tree / identity | What this observation establishes |
| --- | --- | --- |
| Otto main and project base at dispatch | commit `67502ac087263b859605f64278458abacc9cab20`; tree `ce7f76df23d1ff32bc49806fb515e46c53161757` | Exact task parent; both refs matched; task ref was absent before creation |
| Otto released tag | lightweight `v0.3.0` → `2c444949cf8a691431345c2199ca7df08ca8b65c`; tree `23e0e7b7f4d4e9cc6f990f9c56f2551dc9b14169` | Verified tag target by connector, separate from runtime installation |
| Otto source version | `otto/__init__.py` at the base still says `0.3.0` | Version text alone does not distinguish base source from the older tag |
| Otto dev declaration | `dev/otto.toml`, blob `3e9b860387b9feffdba9e2c5bcd2a454bd7d8adb`; declares v0.3.0 / 2c444949… | Workspace pin declaration; no installed-artifact claim |
| Astrid execution/comparison source | `7d7fea983e689240a2d9abc9c1770a98e358024f`; tree `d4f916aa0d302e4683e42c583bd345095f0f3673` | Pinned worker/pipeline/run-contract and Dev inventory; no Astrid command run |
| Dev main observed during inventory | `9fabaff341c52d63d15bd681a1cd9161b6c5dcfb`; tree `776a6e97c9e15b433dc38950905bee1eb6463ff3` | Later state evidence only; not this task's source base |
| Later AD-1 consumer snapshot | `ca595a399688a834c97cbd755d135dcea7ced882`; tree `1a216b0106bf6d6605a7a621e77d5749cedfbcf1` | Verified later snapshot, three commits ahead of comparison pin; same agent/ and config/setup/rule_homes sources, distinct newer transition/release records |
| Dev runtime package declaration at pinned source | v0.3.0 / `2c444949cf8a691431345c2199ca7df08ca8b65c` | Same declared release as Otto dev and Marketing |
| Dev guidance links at pinned source | 29 inline Otto run-contract links target `bbe784cb4bbfe2d482dd6fb349e39f7d01c3b82e` | Documentation pin differs from runtime package pin; do not silently conflate |
| Marketing main observed during inventory | `c05b6c73394e83f2993bcbc033a0951e8de84b35`; tree `ca27ff62eb269eaf6d0df037fc0fe563772dbc1c` | Read-only contrasting workspace snapshot |
| Marketing declaration | `otto.toml`, blob `7a2a897d8ab78be480595b12e2c25885f73c77ed`; v0.3.0 / 2c444949… | Pin and namespace declaration, not proof of installation |
| Navigation PR #53 | head `3c58dfd5c1c4d9e43a6e547334f1629296fdd74b`; merge `e19b0857c89daa8685c691d54934dd97de8991c4` | Already merged; accepted navigation mechanism is an input |
| Accepted operating layer | blob `e78ad48557ca8a4ed7c841347143990b0c9f6f34` | Organising decision retained byte-for-byte |
| Otto source/tag run contract | source blob `1aa6dc6c0abfce3a9f52ad4d1f6af87b432ae07c`; tag blob `c7822a17e4b688ed1bc79e3d139918ec0ebc54e9` | Actual policy drift to reconcile |
| Dev overlay | blob `e148cb8cbc89c3658d6cc7340bea6f857375c393` at pinned comparison source | Exact decision/link census input |

Primary sources: [Otto source tree](https://github.com/banodoco/otto/tree/67502ac087263b859605f64278458abacc9cab20), [tagged tree](https://github.com/banodoco/otto/tree/2c444949cf8a691431345c2199ca7df08ca8b65c), [Dev pinned declaration](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/otto.toml), [Dev overlay](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/shared/run-contract.md), [Marketing declaration](https://github.com/banodoco/astrid-marketing/blob/c05b6c73394e83f2993bcbc033a0951e8de84b35/otto.toml). GitHub's Otto releases endpoint returned an empty list; that does not erase the observed Git tag.

All three repositories were readable through the connector. Otto reported pull/push access; creating the task ref and pushing the first evidence commit verified write capability without changing another branch.

**Census coverage:** Otto base's complete recursive tree has 269 entries / 196 blobs; all 192 Markdown/Python/TOML/YAML/text blobs were fetched (the remaining four are three ignore files and LICENSE). The tag tree has 141 blobs. Marketing's complete tree has 411 entries / 360 blobs. Dev's complete pinned tree has 5,887 blobs; the link census read all 1,769 Markdown files plus 277 active non-Markdown source/config/fixture files, 2,046 distinct files with no read failures. These are connector inventories, not local searches or tests.


**Later AD-1 source delta.** The connector comparison of Dev `7d7fea98...` to `ca595a39...` contains the Plan117 completion/hand-opened-board repair (`c9daf49b970c798d92780b94c091154113bd24e9`), release-17 scope update (`9fabaff341c52d63d15bd681a1cd9161b6c5dcfb`) and generated navigation refresh (`ca595a399688a834c97cbd755d135dcea7ced882`). There are no changes under agent/ or to otto.toml, env/otto-setup.sh, scripts/rule_homes.py or Plan119's three canonical records. The newer scripts/otto_dev.py, transition/lane tests and release/project records must be retained at adoption; this appendix's line numbers remain fixed to its declared 7d7fea98 source.

Exact shared blobs across those revisions: config `406bfcc41519d8e41230e54e676abd19a96ef11e`; [setup](https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/env/otto-setup.sh) `b8fb59113f0080795a8abc5caaa5f26d6467a40f`; [rule-homes](https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/scripts/rule_homes.py) `69d049fbc0e7eb3f8ea63c3cde5ebee77c72e825`. The setup checks only a lowercase 40-hex commit before pip installation, not tag/release/artifact identity. Rule-homes checks layout, five route/review phrases, linked lane-protocol bullets and the README rule/home table; it does not implement a general local-text-versus-inherited-copy detector. Proposed stronger F-2/F-3 gates remain unimplemented/unproved in this source.

### 2.2 Common guidance: exact source/tag census

Paths below are relative to `guidance/`. The current reader classifies by location, independently of `skill: true`.

| Kind | Paths | Publication |
| --- | --- | --- |
| Four roles | roles/leader.md; roles/manager.md; roles/orchestrator.md; roles/worker.md | All four opted in |
| Eight workstreams | workstreams/boards.md; find-workstream.md; improve.md; iterate.md; merge.md; packet-dispatch.md; plan.md; review.md | find-workstream, improve, iterate, merge, plan opted in; boards, packet-dispatch, review not opted in |
| Reference documents | glossary.md; run-contract.md; stand-up.md; principles.md | Only stand-up opted in; principles exists in source, absent from v0.3.0 |

Thus the source has **16 documents / 10 publications**, and the tag **15 / 10**. All four roles and seven workstreams are byte-identical between tag and base. The changed workstream is improve.md; glossary.md, run-contract.md and stand-up.md also changed; principles.md is new. Source-derived common publication names retain `otto-`: leader, manager, orchestrator, worker, find-workstream, improve, iterate, merge, plan, stand-up. A bare source checkout still has no root otto.toml for that publication path; [#26](https://github.com/banodoco/otto/issues/26) is open. No common build was executed here.

| Implementation seam | Exact base blob | Tag comparison |
| --- | --- | --- |
| otto/skills/documents.py | `0fed368c84b2347ebf73557b80e063797f551d69` | Identical |
| otto/skills/builder.py | `7d3b3509ba280f084cc4c85d906ccb692d238236` | Identical |
| otto/skills/installer.py | `c5587580a6ee073298bf0b1d130fe0e501244ce1` | Identical |
| otto/workstreams.py | `b793f1075321902b6645930f0ebae1907e434dd5` | Identical |
| otto/views.py | `ce7c1d43cee8ec0c12b1ea2252a5c04c3648c3eb` | Tag: `a38a2bfdadb6869832bd699987cbacc585ab1383` |
| tests/test_workstreams.py | `a89cdd4b15ff5544166b2e55c8ebaafe924e9df9` | Identical |
| tests/test_workstream_indexes.py | `0442a5cb34cc83684fa8a3fc5efbd5c44bea9c95` | Added after tag by PR #53 |

Sources: [reader](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/otto/skills/documents.py), [search](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/otto/workstreams.py), [builder](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/otto/skills/builder.py), [installer](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/otto/skills/installer.py), [packaging](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/pyproject.toml). Current package-data globs cover guidance/*.md and guidance/*/*.md; deeper role workstreams/references need explicit installed-wheel coverage in F-2/F-6.

### 2.3 Workspace differences to preserve

| Surface | Otto dev | Dev at pinned source | Marketing at observed main |
| --- | --- | --- | --- |
| Workspace / local namespace | nested dev / otto-dev- | repository root / astrid-dev- | repository root / astrid-marketing- |
| Local roles / workstreams | 0 / 0 | 4 / 40 (16 role-owned, 24 shared) | 0 / 0 |
| Local agent front doors | start.md, stand-up.md, triage.md | full role/procedure/reference system | start.md, stand-up.md |
| Local publications | otto-dev-start, otto-dev-stand-up | 19 opted-in documents; explicit inventory below | astrid-marketing-start, astrid-marketing-stand-up |
| Common reading | installed PACKAGE_ROOT locator | local overlay plus exact Otto links | installed PACKAGE_ROOT locator |
| Record identities | project slugs; release/lane slugs | numeric-prefixed plan folders, local release IDs | slugs; pieces, common-pack loop projects, series, campaigns, channels |
| Local adaptation | nested-root/setup and lane bindings | scripts/otto_dev.py, explicit legacy skill settings and proof/publication policy | scripts/workspace.py and domain shape/check/view policy |
| Templates | starter copied common pack; standard/loop manifests packaged | standard/loop plus local speed/sweep; do not infer generic need from existence | authored loop additions and lightweight piece shape; no local template.toml |
| Installed-output ownership | ordinary namespace markers | explicit legacy_owned_dirs, retirement names and path-based compatibility | ordinary strict namespace markers |
| Lifecycle ownership | #56 release/lane; #57 foundation; existing project branches | workspaces board #2357, project owners and later adoption #2597 | no live manager board established; closed #7/#8/#9 are scratch transport history |

Otto dev and the starter each have exactly three reference-kind agent documents; only start and stand-up opt into publication. Marketing's two blobs are `agent/start.md@205c87580229655eb5a5828e0cef35fba1e8648e` and `agent/stand-up.md@ea23a69736a0b30136e2734bc7ea106120c3e097`. Its complete committed tree has no installed skill output/manifest, root AGENTS.md or package dependency file; ignored local files are not observable.

Marketing's producer/editor/publisher and produce-piece/launch-campaign in the accepted design are **generalization examples**, not existing local roles. Series, campaigns and channels remain records, not workstream parents. Marketing's local laws require exact publication/contact/spend approval, POM-only personal channels, real destination handles, private-data protection and stable media paths. Its structural checker does not authenticate approval or publish anything. Sources: [front door](https://github.com/banodoco/astrid-marketing/blob/c05b6c73394e83f2993bcbc033a0951e8de84b35/agent/start.md), [channel policy](https://github.com/banodoco/astrid-marketing/blob/c05b6c73394e83f2993bcbc033a0951e8de84b35/channels/pom-x.md), [checker](https://github.com/banodoco/astrid-marketing/blob/c05b6c73394e83f2993bcbc033a0951e8de84b35/scripts/workspace.py).

Marketing copies of loop inputs/tasks/rounds exactly match tagged Otto blobs `2bac83fbc31ae53fc0995d4739242c6c3e092c95`, `eb6652419c9bc84f087107f95d492e8b0a8d92ee`, `e78c022e29a87ed5c8413b43ea1ea6030ce654c3`. Its plan differs intentionally (Template: loop, Campaign, local instructions). [Marketing PR #5](https://github.com/banodoco/astrid-marketing/pull/5) records why pieces use README/script/direction instead of the common pack. F-4 must preserve both actual shapes and their history.

### 2.4 Dev's complete local guidance inventory

All paths below are under `agent/` at the pinned Dev source; the exact tree in §2.1 fixes every blob. Role blobs are leader `37cdebfde3ba80e0649d19f30d3ea0cbd1eeddfb`, manager `0f3d824c633bb66086a7bc60f8147cca41f2a8be`, orchestrator `55736764e6e55e4bcc188784d7457cd3457b4cf9`, worker `16c65ba22568e707da1bb3ce38be59573e595624`. Dev configuration blob: `406bfcc41519d8e41230e54e676abd19a96ef11e`.

| Owning folder | All direct workstreams |
| --- | --- |
| roles/leader | adherence.md; lane-orchestrators.md |
| roles/manager | ai-studio-packet.md; astra-reflection.md; chatgpt-chats.md; live-loop.md; review.md; speed.md; sweep.md; whole-project.md |
| roles/orchestrator | advise.md; codex-cloud-sessions.md; lane-orchestrator.md; start-project.md; supervise-check-in.md |
| roles/worker | chatgpt-task.md |
| shared/workstreams | bugfix.md; check-in.md; close-task.md; codex-app.md; codex-in-claude-cloud.md; flags.md; follow-up.md; gap.md; gpu-validate.md; green.md; hand-over.md; improve.md; iterate.md; land.md; measurement.md; merge.md; move-to-release.md; plan.md; release-qualification.md; release.md; scope-release.md; sense-check.md; start-session.md; triage.md |

There are 53 Markdown agent documents in total. Deeper `shared/workstreams/codex-in-claude-cloud/manager-brief.md` and `shared/workstreams/release/sources.md` are references. No new role is implied by a reviewer or Qualifier assignment.

The complete 19-document publication set is `start.md`; `roles/{leader,manager,orchestrator,worker}.md`; and `shared/workstreams/{bugfix,gap,gpu-validate,green,improve,iterate,land,merge,plan,release,scope-release,sense-check,start-session,triage}.md`. Names are `astrid-dev-<stem>`; the README's sample `skill: true` is not frontmatter. Preserve these names and opt-in flags during inheritance. Source: [Dev document contract](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/README.md).

## 3. Source-derived reproduction and manager proof

### 3.1 Why discovery/build are local-only

The canonical [reader](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/otto/skills/documents.py) traverses one SkillConfig.source_root. [search_workstreams](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/otto/workstreams.py) obtains roles and workstreams from that inventory. [expected_packages](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/otto/skills/builder.py) uses the same inventory and opts in only skill:true. The [CLI](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/otto/cli.py) uses load_skill_config for search without importing workspace adapters. No step adds distribution guidance. The current parser allows only description and skill; parent/applies_to are presently unsupported, not existing configuration.

The manager can reproduce the seam from its Otto source checkout at the final task head:

| Exact command | Expected baseline from source | Actual author result |
| --- | --- | --- |
| python3 -m otto.cli --root dev workstreams --json | Exit 0; empty workstreams array | NOT RUN; exit unavailable |
| python3 -m otto.cli --root dev workstreams --role manager --json | Exit 1; unknown role 'manager'; available: (none) | NOT RUN; this expected refusal is a reproduction control |
| python3 -m otto.cli --root dev skills build | Only otto-dev-start and otto-dev-stand-up as input publications; no inherited role/workstream packages | NOT RUN; build/platform outcome must be measured |
| python3 -m otto.cli --root dev skills check | Validates actual generated output after build; cannot establish inheritance merely by returning 0 | NOT RUN |

Use the same Otto CLI against immutable disposable Dev and Marketing snapshots if recording the contrasting executable census. For Marketing, workstreams --json has the same empty expected inventory; --role leader refuses; build selects only astrid-marketing-start/stand-up. For Dev, the source contains four roles and 40 workstreams; a manager query includes its eight plus the 24 shared workstreams by default, while --all includes other roles. Local authored publication is the 19-name set in §2.4. No Astrid command or consumer modification is required to inspect those snapshots. Record actual import environment and chosen package/source identity so a source run cannot masquerade as an installed-tag result.

Existing proof oracles are [WorkstreamTests](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/tests/test_workstreams.py): test_real_cli_and_no_writes; test_cli_unknown_role_and_empty_result; test_role_scope_and_broadening; test_xml_and_json_parity_and_escaping; test_existing_guidance_layout. Their assertions, read here without execution, establish unknown-role exit 1, empty-match exit 0, default own+shared scope and no-write discovery.

### 3.2 Required exact-head manager block

From the Otto source checkout root:

~~~sh
python3 -m otto.cli --root dev skills build
python3 -m otto.cli --root dev views generate
python3 -m otto.cli --root dev check
python3 -m otto.cli --root dev pipeline show delivery release:workspace-delivery
git diff --check
~~~

Capture each command's actual exit/output, candidate SHA/tree, Python/import identity and generated tracked delta. These commands do not execute actor/judge scenarios. The pipeline should resolve the same release/lane/project identities; generic structural success does not authenticate owner go, active custody or qualification. The manager proves the task head and later its merged project head.

The two existing focused suites are `python3 -m unittest discover -s tests -p test_workstreams.py` and `python3 -m unittest discover -s tests -p test_workstream_indexes.py`. They are named existing oracles for the F-2 handoff, not additional tests claimed run by F-1 or a request for a broad suite after a document edit. Preserve their meaning; new inherited-source controls belong to F-2.

**No task-push CI:** Otto workflows do not run on this branch push. No PR was opened, no dispatch was invented, and no Proof-trailer run is claimed. Final exact-head manager exits, local-only reproduction and any installed-wheel observations remain explicit claims until the manager records them.

## 4. Proposed shared identity contract for RS1

This section defines an implementation contract; none of its proposed new syntax is available in the base. RS1 may refine names without reopening the accepted operating-layer shape. It must not finalize F-3/F-4 ahead of RD-1.

### 4.1 One reader, two known source origins

Reuse AgentDocument and its canonical Markdown/frontmatter reader. A resolved inventory has exactly the package-owned guidance origin and the workspace's configured agent origin; it is not a plugin registry or a copied authored guidance tree.

| Field / decision | Contract |
| --- | --- |
| Canonical document identity | Origin plus normalized source-relative Markdown path without extension: e.g. `otto:roles/manager`, `otto:workstreams/plan`, `workspace:astrid-dev:roles/manager`. Preserve the source path and origin separately from title, skill name and role assignment. |
| Origin resolution | Package assets come from the installed distribution's owned resource root; source mode comes only from the verified Otto checkout path already used by PACKAGE_ROOT. Workspace content comes only from its configured contained agent root. Missing assets never fall back to CWD, an Astrid checkout or a similarly named directory. |
| Kind and owner | Preserve existing location rules: direct roles/<role>.md is a role; direct roles/<role>/*.md belongs to that role; shared/workstreams/*.md and Otto's existing workstreams/*.md are shared; deeper files are references. No rename is required to attach a parent. |
| Role selector | Role IDs are discovered filename stems, not display names or model labels. Duplicate effective role IDs refuse unless one inherited role is explicitly replaced. An unfamiliar producer/editor role requires no hard-coded registry edit. |
| Complete inventory | Discovery/read/role navigation/build/check consume the same resolved rows. Non-published documents remain discoverable/readable. Unreadable or ambiguous inputs fail closed before deriving removals. |
| Publication identity | Preserve inherited `otto-<stem>` and existing workspace namespace+stem names; do not rename a workspace's skills or flatten every origin into its namespace. Current 64-character and kebab-case limits remain. |
| Provenance | Each row identifies canonical ID, actual selected origin/path, kind/owner, publication flag/name, package version, declared pin, verified tag/commit when available, source/blob or content identity, and replacement edge if any. Unknown installed identity is reported as unknown, not inferred from __version__. |
| Compatibility | Existing short workstream stem IDs can remain presentation fields. A short read/parent lookup is accepted only when unique; the canonical qualified ID is the stable unambiguous key. Existing text/JSON/XML discovery semantics and no-write guarantees remain. |
| Trust | Discovery, document selection, replacement, a skill install, a record or a green structural check never assigns a role or grants execution/publication authority. |

This preserves the existing [resource locator](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/otto/templates.py), [lightweight config reader](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/otto/config.py), [search](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/otto/workstreams.py), [builder](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/otto/skills/builder.py) and [PR #53 navigation interface](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/otto/views.py). No parallel parser, role list or installer is justified.

### 4.2 Explicit local replacements and local policy

Proposed declaration shape (schema addition for F-2; **do not paste into today's config**):

~~~toml
[guidance.replacements]
"otto:roles/manager" = "workspace:astrid-dev:roles/manager"
~~~

The existing configuration loader should own this one mapping; no second declaration reader. A replacement must identify exactly one existing package document and one existing local document of the same kind, preserving role ownership/identity where applicable. Refuse missing targets, duplicate claims, wrong-kind/owner replacement, a local-to-local chain or a cycle. List both origin identities and the edge; never choose by traversal order or filename precedence.

Replacement removes the inherited row only from the *effective* selection/publication for that workspace. It does not erase the original provenance, turn local text into Otto-owned text, or authorize retirement of an installation owned elsewhere. Local publication keeps its existing namespace. A local wrapper such as Marketing's stand-up pointer need not replace the complete packaged stand-up: they may coexist as astrid-marketing-stand-up and otto-stand-up, with a qualified read removing ambiguity. If an implementation instead flattens both into astrid-marketing-stand-up, that is the concrete collision that must refuse.

Ordinary Markdown links retain their actual source origin. A replacement does not silently retarget a historical or explicitly pinned link. Where effective navigation selects the replacement, the output reports the selected source. Local responsibilities can replace a role page; they must not use that mechanism to weaken operating laws or keep a second authored copy of common policy.

Operating-contract overlays add local laws and link the common contract. They are not wholesale replacement documents. Settings override only a matching stable anchor and report both default and effective value. Actual accepted briefs may narrow or choose defaults within owner authority; permission, proof and preservation laws still bind. Conflict resolution belongs to recorded authority, not the resolver's ordering.

### 4.3 Full installed guidance read interface and links

Propose two small read-only CLI operations backed by the same inventory:

~~~text
otto guidance list --json
otto guidance show <canonical-id>
~~~

The second returns the **complete document**, not a search excerpt, with its source/provenance and portable targets. Structured output can carry those fields without inventing filesystem access. A missing or ambiguous ID, missing asset, unsafe relative target or absent fragment is an actionable failure. Reading an original source for provenance remains possible through its reported immutable source identity; this must not be confused with the selected effective role.

Reuse the current Markdown link parser/rebaser: inline, full/collapsed/shortcut reference links, code/fence exclusion, URL decoding and real heading validation. Resolve a relative link inside its actual workspace or package root. Generated local packages retain their repo-relative behavior; generated inherited packages must link to the same pinned package's resources. No absolute/file URL, path escape, dangling symlink or unrelated distribution fallback is accepted. A source tree passing is insufficient: clean-wheel full read and all linked deeper resources must work outside the checkout.

Generation is disposable output from canonical sources. Build/check must report source/version changes and stale output without writing into the installed distribution or replacing authored local documents. Installation retains all-destination preflight, exact ownership and honest partial-failure semantics. Two workspaces needing different Otto versions in one skill destination must get an ownership/version conflict with a separate-destination or accepted-upgrade next action; a common `otto-` prefix alone never allows a takeover. This contract does not add a package cache or a second install engine.

### 4.4 Parent, applies_to and stable anchors

Keep the existing single-line frontmatter subset; the minimal proposed syntax is:

~~~yaml
---
description: Resume the current assignment and report actual progress.
parent: otto:workstreams/coordination
applies_to: leader, orchestrator, manager
---
~~~

`parent` is optional and resolves one workstream/index identity through the effective inventory, using [§4.4.1](#441-rs1-f4-semantic-parent-resolution) when a qualified source is replaced. A short ID is legal only if unique. It adds grouping, not authority or path movement. The accepted tree is one level deep: a parent has no parent; reject self-parenting, missing/ambiguous targets, cycles and deeper nesting. An index's prose routes to children; it does not invent an execution procedure. A shared procedure with several callers remains independently callable.

`applies_to` is optional, a comma-separated nonempty set of discovered role IDs with whitespace trimmed. Reject duplicates, unknown roles, malformed entries and the token `all`. Ownership remains folder-derived; a role-owned workstream cannot use applies_to to impersonate shared ownership. If a second role actually runs it, promote it to shared in one reviewed change and update all consumers.

For a clause/setting, use the same annotation immediately below its stable heading:

~~~markdown
## Worker stop
<!-- applies_to: worker -->

Value: three attempts or 45 minutes without progress on one failure.
~~~

This is a proposed reader convention, not parsed in the base. Metadata applies only to that section, not the entire page. A clause with no targeted audience still binds everyone through the role's single authored operating-contract link; omission is not exemption. Conditions such as “in a lane”, “when hosting” and “on a qualification plan” remain in the owning text. A reviewer/Qualifier stays an assignment to an existing role.

Stable heading slugs are the anchors. Reject duplicate clause/setting anchors and broken links. Settings hold value, meaning and reason; only an actual consumer/check/guard can move a value into configuration, with its reader in the same change.

One selector feeds `otto workstreams --role` and generated role sections: **your workstreams** (own plus shared, grouped by parent), **also binds you** (targeted clauses/shared procedures), **settings you use**. All shared procedures remain discoverable under existing search semantics; applies_to adds role attention, not permission or hidden removal. Existing --all/--shared/--no-shared scope remains meaningful. Unknown role, stale generated sections and disagreement between navigation/search refuse. Preserve the four authored role sections and PR #53's marker preflight/byte preservation.

#### 4.4.1 RS1-F4 semantic parent resolution

**Rule:** a qualified `parent` names a source document whose *selected effective identity* is the graph target. Require that exact qualified source to exist in the complete provenance inventory, including replaced rows. If it has a valid explicit package-to-local replacement under §4.2, follow that one edge to the selected local workstream/index. Otherwise use the named source itself, which must be an effective workstream/index. A same-named local document never substitutes for an absent source or an undeclared replacement. Short IDs retain the existing unique-effective-target requirement; this rule adds no aliases or fallback lookup.

Validate the replacement mapping under every existing §4.2 constraint before resolving parent edges: exactly one existing package source and one existing local target of the same kind and preserved owner/identity where applicable; no missing target, duplicate claim, wrong kind/owner, local-to-local chain or cycle. An invalid mapping refuses; it cannot be ignored to recover the package parent or followed for a second hop. Original-source reading, namespace ownership, protected operating laws and settings overlays keep their existing contracts.

The parent graph contains only selected effective documents, keyed by their actual canonical source IDs. Each effective child contributes its selected document's own `parent` metadata; do not merge in metadata from a replaced source or retain that source as another graph node. Resolve every edge before checking self-parenting, missing/ambiguous targets, cycles and the one-parent-level limit. In particular, a local replacement that names its replaced package source as parent resolves to itself and refuses. A selected parent with its own parent still creates forbidden deeper nesting. Search grouping and generated parent/role lists use this same validated graph and report the selected source. Retain the declared qualified parent ID, selected target ID and replacement edge as provenance; no authored metadata or source ID is rewritten.

This is a semantic rule for `parent` metadata only. Ordinary Markdown links, including relative links in unchanged packaged children and historical or explicitly pinned links, still resolve at their actual source origin under §§4.2–4.3. Selecting a local parent does not retarget those links or excuse a missing original file/anchor. No general read-command redirection, new resolver, role assignment or execution authority follows.

**Discriminating contract cases.** These are prospective fixtures for F-2, not existing documents, executable test selectors or run receipts. Let `P = otto:workstreams/coordination`, `L = workspace:astrid-dev:shared/workstreams/coordination` and `C = otto:workstreams/check-in`. Unless a row says otherwise, these are existing same-kind shared workstream/index sources, `C` is effective with `parent: P`, `P` and `L` have no parent, and any declared `P → L` replacement passes §4.2. Additional `Q` and `M` below are distinct package and local shared sources of the same kind.

| Case / existing control | Input | Required result |
| --- | --- | --- |
| Unreplaced parent control | No replacement for `P` | The graph edge is `C → P`; the qualified source remains the effective parent. |
| Replaced parent positive | Valid `P → L`; the unchanged child still declares `parent: P` | The graph edge is `C → L`, exactly as for an explicit `parent: L`. Grouping reports `L`; provenance retains `P`, `L` and their edge. There is no second `P` graph node and no edit to the child's authored bytes. |
| F1-N3 invalid-replacement | `P → L` has a missing endpoint, duplicate claimant, wrong kind/owner, chain or cycle | Refuse before graph generation under §4.2; do not fall back to `P` or pick another same-named source. |
| F1-N6 bad-parent: missing identity | `P` is absent, while a same-named `L` exists without a valid replacement | Refuse the missing qualified parent; basename equality cannot repair it. Existing ambiguous short-parent refusal is unchanged. |
| F1-N6 bad-parent: effective self | Valid `P → L`, but `L` itself declares `parent: P` | Resolve `L → L` and refuse self-parenting even though the two authored qualified IDs differ. |
| F1-N6 bad-parent: effective cycle | Valid `P → L` and `Q → M`; `L` declares `parent: Q`, and `M` declares `parent: P` | Resolve `L → M → L` and refuse the cycle; removed package nodes cannot conceal it. |
| F1-N6 bad-parent: effective depth | Valid `P → L`; `L` declares an unreplaced effective parent `Q`, which has no parent | Resolve `C → L → Q` and refuse the extra level even though original `P` had no parent. |
| F1-N5 unsafe-cross-origin-link control | Valid `P → L`; `C` also has a relative Markdown link to `coordination.md` | The metadata edge selects `L`, but the ordinary link still targets package source `P` and its original anchor. A missing package file/anchor refuses under §4.3 even if `L` offers the same title/anchor. |

These cases preserve F1-N3/F1-N5/F1-N6/F1-N8 and the accepted shallow-parent operating layer. They settle the ambiguity identified by [RS1 finding 4](rs1-review.md#4-blocking-for-the-f-2-contract-handoff--qualified-parent-references-through-replacements-are-unspecified), within [the bounded request](https://github.com/banodoco/otto/issues/57#issuecomment-7365120108) and [GO RS1-F4](https://github.com/banodoco/otto/issues/57#issuecomment-7367960423). The base reader still rejects `parent` metadata; future implementation and source/installed proof remain F-2 work after its existing gates.

### 4.5 Templates, setup and upgrade semantics

Reuse discover_templates/select_template/common_shape and their package manifests. Standard uses plan/inputs/tasks; loop adds rounds with its required sections and standing-task reference. Built-in names remain reserved: a same-named local manifest refuses rather than overrides. Existing explicit pack_templates is a whole local common-pack customization, not implicit inheritance.

A new project selects the current installed manifest and records its template identity/source. Changing a package template affects newly created projects and appropriate generated views, **not historical authored project bytes**. Existing project selection, task IDs, progress, decisions, holds, review consumption, evidence and links survive upgrade. Preserve existing base-aware downgrade/missing-document checks; do not “upgrade” history into invented modern closure receipts. Marketing piece shapes and Dev's local speed/sweep are not silently converted to standard/loop. Additional generic templates need a second concrete use and discriminating proof.

F-3 provides one common creation/adoption entry path. F-4 provides the common template mechanism; RD-2 composes release/lane templates through it. The bounded semantic contract and named delegation of remaining CLI/format spelling are in [§9.1.1](#911-rs1-f1-interface-disposition), with acceptance recorded explicitly; no new import command is claimed to exist. Setup takes explicit repository/workspace roots, verified released identity or honestly labeled candidate identity, local names/owner/intake, selected generic structures, and existing custody. Root .github wiring belongs at the repository root even for nested dev. Existing destinations/foreign files require preview and preservation, not overwrite.

Vision/pillar/principle/aspiration/gap-summary structure is on by default and may be configured off as already decided. AD-1 supplies further generic structure candidates before F-4 finalizes. F-5 owns installed root/nested/populated-upgrade and first-handoff proof; RD-7 alone owns current populated Otto re-import, second-run no-op, live pointer switch and bootstrap retirement. An unchanged version string, a dry-run or a source build cannot claim released adoption.

## 5. Decision-to-home inventory

### 5.1 Destination vocabulary and clauses

These are proposed homes, not links to files claimed to exist. Existing filenames are retained where possible. New shared children use Otto's already-supported flat `guidance/workstreams/` layout; workspace equivalents may remain `agent/shared/workstreams/`. No old run-contract ID/anchor redirect or compatibility stub is proposed. Moving a decision updates its callers in the same cut, then removes its old text.

| Code | Sole clause home | Law retained / principle behind it |
| --- | --- | --- |
| OC1 | guidance/operating-contract.md#precedence | Owner authority and safety/proof/permission laws bind; accepted brief chooses defaults within go; current local laws can add constraints. Principles 2 and 7. |
| OC2 | guidance/operating-contract.md#authority-and-permission | Skill, issue, plan, template, relayed message or discovery cannot grant authority; honor actual start/go and permission refusals. Principle 7. |
| OC3 | guidance/operating-contract.md#who-decides-what | Author/manager in-card decisions, orchestrator adjacent/assertion/route decisions, Lead cross-project/order/proof-venue decisions, owner scope/spend/access/publication decisions, as actually delegated. Principles 5 and 7. |
| OC4 | guidance/operating-contract.md#accountability | Exactly one accountable agent per run; assignment, hosting and advice do not create another. Principle 5. |
| OC5 | guidance/operating-contract.md#exact-identity | Exact source/dependency/base/destination and actual binding identity; no guessed model, tag or installed provenance. Principles 4 and 6. |
| OC6 | guidance/operating-contract.md#exact-proof | Evidence supports only its named candidate/inputs and actual inner outcomes; missing/unrun results are not passes. Principle 6. |
| OC7 | guidance/operating-contract.md#preserve-checks | Never weaken an assertion/oracle/check to pass; retain meaning and obtain the actual deciding level's ruling for changes. Principles 6 and 7. |
| OC8 | guidance/operating-contract.md#preserve-custody | Preserve user work, existing run choices/state/evidence/budgets and sole-writer custody; stop dependent mutation on conflict. Principle 10. |
| OC9 | guidance/operating-contract.md#commits-only | Add history; no amend/rebase/force-push or contributor-branch rewrite. Principles 6 and 10. |
| OC10 | guidance/operating-contract.md#credentials-and-spend | No credential disclosure or accidental provider execution; isolate secrets, retain actual spend authority and resource custody. Principle 7. |
| OC11 | guidance/operating-contract.md#record-boundaries | Keep sensitive/raw runtime information in its proper private record; report unknown honestly and no model names in commits. Principles 2 and 6. |
| OC12 | guidance/operating-contract.md#one-authoritative-home | One authored home; links or checked generated copies elsewhere, never read generated output back as policy. Principle 2. |
| OC13 | guidance/operating-contract.md#review-and-promotion | Candidate, integration, independent review, promotion and publication are distinct; declared stops/budgets bind and advice grants none. Principles 3 and 7. |

The operating contract stays short: precedence, brief laws and one authority table, with links to their owning procedures/settings and [the named principles](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/guidance/principles.md). It does not import proof recipes, host mechanics or the entire old accountability/coordination narrative into another omnibus document.

### 5.2 Stable setting anchors

| Anchor in guidance/settings.md | Value/source distinction | Targeted audience / meaning |
| --- | --- | --- |
| route-model-families | One N/X/S/T family table from current accepted source; actual available IDs/efforts remain run bindings | All roles read through common contract; no applies_to: all |
| default-execution-route | N absent a harder accepted card or brief choice | manager, orchestrator |
| judgment-bindings | Separate completion_reviewer/plan_judgment/advisor capability bindings; Dev/this lane's Pro choice explicit | manager, orchestrator, leader; review is an assignment |
| chatgpt-session-modes | N High; X Extra High; S Pro; T by brief | manager, worker, orchestrator; applies only on that host |
| manager-model | Dev/this lane's accepted Luna/Terra, normal/extra-high override; not inferred from a route label | manager |
| manager-escalation | Two misses or 20 minutes without progress | manager; not the worker stop |
| worker-stop | Three attempts or 45 minutes on one failure | worker |
| same-signature-limit | Two same-signature failures require diagnosis/change before another unchanged run | manager, worker |
| check-in-cadence | Common hourly default; this lane's actual idle/running cadence is its explicit brief binding | leader, orchestrator, manager |
| status-size | At most 10 lines, no-change can be one | leader, orchestrator, manager |
| scheduler-offset | Current common avoid-:30 default; named lane schedule overrides explicitly | continuing roles with a supported timer |
| liveness-nudge-after | Dev 2-hour parent nudge value | manager, orchestrator, leader |
| liveness-resume-after | Dev 3-hour act/resume/reassign value, subject to sole-writer custody | manager, orchestrator, leader |
| board-quiet-after | Dev report's 2-hour quiet classification | board report consumer; distinct from intervention timing |
| board-stale-after | Dev report's 24-hour stale classification | board report consumer; not the 3-hour liveness action |
| review-round-guidance | Proportional recommendation 0 / 1 / 2–3 by risk; actual approved allowance lives in project inputs | manager, orchestrator |

These are separate decisions even where values coincide. Workspaces override matching anchors visibly; no new config option is added before a reader needs it. Stop/escalation/scheduler conditions remain in procedures. A value's existence is not proof of actual model or wake availability.

### 5.3 Every Otto run-contract decision, split by home

Source: [current contract](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/guidance/run-contract.md), blob in §2.1. All 12 section headings are covered. A row is a decision, not a whole-section copy.

| Old section | Decision retained | Single authoritative destination |
| --- | --- | --- |
| Routing and bindings | Capability bands, default and family choices | settings#route-model-families / #default-execution-route, separate entries |
| Routing and bindings | Separate judgment binding choice | settings#judgment-bindings |
| Routing and bindings | Resolve actual model/effort/availability; explicit unavailable result | workstreams/start-session.md#resolve-bindings, bound by OC5 |
| Routing and bindings | Verdict by judgment role; bounded-fix oracle/base-head evidence; facts without verdict; pure-sync tree equality; failure injection for meters/gates | workstreams/review.md#choose-review-evidence |
| Routing and bindings | Only one live family table; history exception | OC12; the table's sole home is settings |
| ChatGPT session modes | Mode values and T default exception | settings#chatgpt-session-modes |
| ChatGPT session modes | Hardest-card mode, verify availability, explicit next-mode/Lead handling | workstreams/start-session.md#check-session-mode |
| Cheapest model first | Judge difficulty, route selection, stated escalation, pass failed evidence, retain judgment, drop back after diagnosis | workstreams/iterate.md#select-and-escalate-route |
| Cheapest model first | Manager threshold versus worker threshold | settings#manager-escalation and #worker-stop, two distinct decisions |
| Cheapest model first | Accountable agent may execute, delegate only bounded work with retained judgment | workstreams/iterate.md#delegate-bounded-facts |
| Who answers for a run | Exactly one accountable agent | OC4 |
| Who answers for a run | Accountable holder for standalone/hosted/packet/single-agent forms | workstreams/start-session.md#bind-accountable-session |
| Who answers for a run | Run start fields and actual delegated limits/advisor | workstreams/start-session.md#record-run-start |
| Who answers for a run | Actual owner message/go; relay is data; permission-refusal boundary | OC2 |
| Who answers for a run | Ready-to-paste handoff when host cannot launch | workstreams/start-session.md#unsupported-host |
| Who answers for a run | T is bounded existing-surface refinement; exact before/after; structural work gets another scoped card | workstreams/iterate.md#taste-task |
| Who answers for a run | X/S authors and judgment reviewers delegate bounded facts and retain final judgment/change | workstreams/iterate.md#delegate-bounded-facts, linked by review |
| Actual route provenance | Report actual route/role/task/override, truthful Unknown, manual log not authentication | workstreams/hand-over.md#route-provenance |
| Actual route provenance | Runtime model IDs remain in their binding record, not published artifacts | OC11 |
| Scope, source identity, and state | Planning/skills do not start/resume/broaden/authorize tests or promotion; honor pauses | OC2 |
| Scope, source identity, and state | Source/dependency/ref/SHA, destination, dirty-state/custody and assignment fields | workstreams/start-session.md#verify-source-and-custody, bound by OC5/OC8 |
| Scope, source identity, and state | Minimal recovery fields; continue independent work; preserve accepted choices/evidence/budget/state | workstreams/hand-over.md#preserve-run-state, bound by OC8 |
| Scope, source identity, and state | Add-only history | OC9 |
| Scope, source identity, and state | Credential isolation, stubbed providers, paid/credentialed authority | OC10 |
| Scope, source identity, and state | Return rented resources and report before pause/end | workstreams/hand-over.md#release-owned-resources; concrete GPU mechanics remain local |
| Scope, source identity, and state | No model name in commit messages | OC11 |
| Decisions ledger when owner unavailable | Record override/guess/STOP proposal/improvement with evidence, candidate and revert; one ledger and owner disposition | workstreams/owner-unavailable.md (parent coordination) |
| Decisions ledger when owner unavailable | Ledger/trajectory/not-built form | workstreams/owner-unavailable/decisions-ledger.md reference |
| Decisions ledger when owner unavailable | A ledger never confers authority; STOP leaves only independent work | OC2, linked from owning procedure |
| Coordination: boards and check-ins | One addressed post, correct board, reply routing and chain | workstreams/coordination.md#message-routing |
| Coordination: boards and check-ins | Cursor and changed-ruling reads | workstreams/boards.md#read-by-cursor |
| Coordination: boards and check-ins | Continuing-role STATUS versus worker milestone-only behavior | workstreams/check-in.md#report-by-role |
| Coordination: boards and check-ins | Cadence, report size, offset | Distinct settings anchors in §5.2 |
| Coordination: boards and check-ins | Own supported timer, verify first firing, replacement/cancellation, fallback if unavailable | workstreams/check-in.md#prove-resume |
| Coordination: boards and check-ins | Actual tool/API/keepalive/doorbell mechanics | shared host reference home, named by the owning host workstream |
| Checks and failure repair | Exact candidate/inputs/inner outcome; no fabricated pass, wrapper success insufficient | OC6 |
| Checks and failure repair | Receipt fields and PASS/FAIL/RETRYING/NO-RESULT, runner-specific exits | workstreams/green/proof-receipt.md reference |
| Checks and failure repair | Focused local proof and authorized load-bearing hosted scope; planning validators do not authorize product tests | workstreams/green.md#choose-focused-proof |
| Checks and failure repair | Preserve original failure; same-check repair; distinguish infrastructure; two-signature diagnostic stop | workstreams/green.md#diagnose-and-repair (reads same-signature setting) |
| Checks and failure repair | Evidence carry-forward only for unchanged relevant bytes; protected exact candidate | workstreams/green.md#carry-forward-proof, bound by OC6 |
| Checks and failure repair | Never weaken tests/oracles; changed meaning needs the deciding authority; pinned defect goes to contract author/reviewer | OC7 with OC3 deciding level |
| Checks and failure repair | Qualification trigger/outcome/inputs, measurement, job inventory, expected omissions, raw logs, complete counts and missing-result refusal | workstreams/green.md#measure-and-reconcile-results |
| Checks and failure repair | NON-PROOF discriminators for hang/setup/first-failure/skipped step; same inventory and ordinary exact-candidate qualifying run | workstreams/green.md#diagnose-before-qualification |
| Checks and failure repair | Reporting-only baseline exception; other gate-owner ruling; one failed/missing-ID row and disposition | workstreams/green.md#baseline-and-regressions |
| Checks and failure repair | Narrow/parallel diagnosis, do useful independent work while runs proceed, spend review where it bears load | workstreams/green.md#diagnose-and-repair |
| Checks and failure repair | Diagnostic iteration is not qualification; retain raw logs, redact committed material, keep check/spend laws | workstreams/green.md#diagnose-before-qualification |
| When a test run is load-bearing | Starting baseline, focused task, shared handoff, integrated review/main/user moments; omit gratuitous repeats | workstreams/green.md#load-bearing-moments |
| When a test run is load-bearing | Cheap-whole-inventory exception and tasks.md inventory/join declarations | workstreams/plan.md#name-focused-proof-and-joins |
| When a test run is load-bearing | Regression requires actual baseline pass; absent is not regression; receiving-branch merge baseline and changed-module test scope | workstreams/green.md#baseline-and-regressions |
| When a test run is load-bearing | Same-commit flips retain both runs; no retry-to-green; frozen candidate needs usable required results | workstreams/green.md#flips-and-closure |
| Review and promotion boundaries | Review rows follow accepted plan, never route; later tasks wait for accepted stop | workstreams/review.md#select-review-stop |
| Review and promotion boundaries | Independent integrated review after scoped checks; finite rows/rounds/findings | workstreams/review.md#run-declared-round |
| Review and promotion boundaries | No unresolved blocker pass; last-round escalation; preserve scope/candidate/stage/consumption | workstreams/review.md#close-or-escalate-round |
| Review and promotion boundaries | Proportional review recommendation and sparing load-bearing stops | workstreams/plan.md#choose-review-stops (values in settings) |
| Review and promotion boundaries | Author returns feature candidate; integration/review/promotion/publication remain separately authorized | OC13 |
| Review and promotion boundaries | Failed integrated proof returns to same iterate repair | workstreams/hand-over.md#candidate-handoff |
| Run template | One actual binding source, illustrative labels, planning-only/no-reset boundary | workstreams/start-session/run-bindings.md reference, bound by OC2/OC8 |

Subsection-like prose inside Checks is included, not lost merely because it was not a Markdown heading. The old run-contract page entry becomes the operating-contract front door; its old mixed fragments require the semantic split above.

### 5.4 Dev overlay decisions and local homes

Source: [Dev overlay](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/shared/run-contract.md) at the pin. Shared decisions above are not authored twice; Dev's remaining cases map as follows.

| Dev-specific decision or refinement | Destination / disposition |
| --- | --- |
| Common owner, local precedence over *older* conflicting guidance, named-rule incorporation | OC1 plus a local operating-contract statement of actual extra laws; remove outdated overrides only at accepted released adoption |
| Actual run.yaml role/model/effort, separate completion/advisor binding, optional Pro | start-session binding procedure; local settings#judgment-bindings |
| Manager model/effort constraint | local settings#manager-model |
| Web-chat route/mode rather than codex exec binding | shared start-session host procedure and settings#chatgpt-session-modes |
| In-lane orchestrator accountability; manager bounded delegation; hosted/single-agent forms | shared start-session#bind-accountable-session; actual lane binding names holder |
| Four-level who-decides table, plan-scope definition, where each decision is recorded | OC3; vocabulary/record mapping local; no automatic extra escalation |
| Lane Run start pointer versus standalone fields, owner go before launch | shared start-session#record-run-start and owning record reference |
| Brief may change defaults, never safety/proof/permission | OC1 |
| Owner sends launch; hosted/chat starts bounded by actual brief; relayed Claude message is not go | OC2 and start-session procedure |
| Manager task merges, accountable progress PR, Lead release merges; no chat merge | shared delivery/close-task/land procedures with actual local landing bindings; resolve conflicting old manager wording in §6 |
| T exact surface/intent/rules/before-after and X/S helper behavior | Shared iterate taste/delegation homes in §5.3 |
| .otto/runs model-usage logs, manual Unknown reporting; no raw log publication | local reference form/tool invocation plus OC11; common hand-over provenance |
| Explicit owner-started dev-only plan without release | local operating-contract#dev-only-run, linked to shared start-session; no weakening of product/review/publication fences |
| Repo-specific product pauses, product execution/promotion | local operating-contract#product-execution, linked to OC2 |
| Actual run state and sources; never reset after guidance update | Shared start-session/hand-over + OC5/OC8 |
| GPU pod cleanup and provider credential isolation | Local gpu-validate procedure; shared resource/permission laws |
| Owner-unavailable ledger | Shared owner-unavailable procedure/reference; local record destination only |
| Board ownership, creator-board worker mailbox, addressed routing, peer chain | Shared coordination/boards/flags; local board type vocabulary/configuration |
| One ruling home; current-state format; delete superseded current ruling; link upward, never copy down | coordination#record-decisions and coordination/record-homes.md; OC12 |
| Hourly continuing STATUS, worker milestones, flags counts | Shared check-in#report-by-role; local flags procedure; settings values |
| Cursor, failed-read vs empty-inbox distinction; changed rulings | boards#read-by-cursor and its inbox reference |
| Timer creation/first wake/ownership/cancel/replacement; manual/fallback resume | check-in#prove-resume and start-session#unsupported-host |
| Nudge at 2h, act at 3h; no duplicate writer while old author may push | distinct liveness settings; hand-over#preserve-run-state and OC8 |
| Local feature-focused tests; hosted broad suite; docs checks are not product testing | local operating-contract#proof-venue and shared green procedure |
| Actual commands/inner exits/NO-RESULT; first failure/same check; proof carry-forward | Shared OC6 and green procedures; no local policy copy |
| Never weaken assertions; mechanical setup exception preserves assertion meaning | OC7/OC3; shared green repair procedure, with explicit before/after disposition |
| Four proof moments; receiving-branch baselines; missing/added tests; cheap checks | Shared green procedures; local failure-owner routes where needed |
| Dev scripts/astrid_dev.py check before commit/merge/PR | local operating-contract#repository-check; never copied as an Otto command |
| Explicit review stops, finite budget, no route-created round, preserve consumption on replacement | Shared review procedure; actual local plan allowance stays in inputs |
| Feature candidate is not integrated/promoted; advice grants nothing | OC13 |
| Run template labels are illustrative, one binding source, no reset/go | Shared start-session reference plus local execution fields |

### 5.5 Workstream parents and reference custody

The accepted coordination vertical slice is coordination → boards, start-session, check-in, flags, hand-over, follow-up, owner-unavailable. Release groups scope, move and qualify; delivery and improvement may be navigation-only parents. Parent grouping does not move files, force independently callable sense-check/green/gpu-validate/measurement/bugfix into a workflow, or turn a campaign record into a procedure.

Glossary, domains, pipeline overview, release provenance, board message form, run template and environment/tool mechanics remain references. Dev's current `agent/shared/run-contract/{decisions-ledger.md,inbox.py,run.yaml}` move beside their owner only during authorized consumer adoption. Exact blobs: ledger `0871522d9b6c19e052979590ba1d10240043abae`; inbox `4360416237366af9522c4a8620e353eed12bd0d0`; run template `42c6e83ec02596c8f74e6de70940cdc4d50c3283`.

Ordinary role pages link OC3 once instead of retaining generated authority-table copies. Whole offline packets may keep checked generated copies only where an authorized agent test demonstrates the need. Source-to-generated one-way ownership is preserved; no manually copied policy survives.

## 6. Conflicts and their dispositions

“Resolved for this run” below means the existing owner/brief binding governs F-1. It is not a claim that the old release or a consumer was upgraded. Shared wording proposals still go to RS1 and the named implementing card.

| Conflict / observed risk | Disposition and decision home |
| --- | --- |
| v0.3.0's per-S-card review versus current explicit review rows | [#66](https://github.com/banodoco/otto/issues/66) was fixed in [#67](https://github.com/banodoco/otto/pull/67), merge prefix 1ef45e46, as its [closure comment](https://github.com/banodoco/otto/issues/66#issuecomment-7349983554) records. Current source and lane agree: routes never create reviews; F-1 has no extra review. Preserve RS1/R 0/1 each; migrate the policy only through accepted release/adoption. |
| v0.3.0 exempts reviewers/advisors from bounded helpers; current owner ruling includes them | Also resolved in source by #66/#67; preserve reviewer judgment, distinguish read-only helpers from a review round. No actor/judge authorization follows. |
| Otto's old Lead/packet accountability versus Dev's in-lane orchestrator | This run uses the actual lane binding: orchestrator accountable, manager integrates bounded tasks, author owns one card. Common F-3/RD-3 startup must express conditional execution shapes through one authority/accountability source, not local lookup precedence. |
| Otto reads parent board / replies where posted versus Dev recipient-board routing | F-1 uses creator #57, addressed to its manager, per lane/assignment. Generic coordination adopts explicit recipient-board registry plus worker creator-board rule; no second board or duplicate broadcast. Historical receipt paths remain evidence. |
| “Every Claude role” timer versus worker milestone-only behavior | F-1 creates no timer. Generic check-in distinguishes continuing roles from workers and supported host capability; verify actual first wake, retain manual fallback. A scheduler setting is not a live wake claim. |
| Manager self-merges progress PR wording versus accountable agent in a lane | Dev whole-project and manager-brief retain older wording. Current Otto brief explicitly has managers integrate task branches and orchestrator merge progress PRs. Keep binding explicit in OC1/OC3 and delivery procedures; never infer merge rights from discovered role text. |
| Otto judgment-family text lacks ChatGPT Pro; Dev/this lane expressly use it | Actual accepted host/route binding wins for this run. Keep generic judgment assignment separate from execution routes; source/default reconciliation is RS1/settings work, no unverified model availability claim. |
| Process ledger versus Dev meta issues | [#27](https://github.com/banodoco/otto/issues/27) remains open. Current common improve accepts a process-ledger entry, issue or accepted card and assigns generic failures to Otto; Dev's intake choice stays local. Keep process-friction intake distinct from the temporary owner-unavailable decision ledger, which is not removed or made permission. |
| Runtime package pin versus Dev's older guidance URLs | Record both identities. At adoption, replace live generic links with the accepted installed guidance interface; retain immutable historical evidence. Do not equate bbe784cb… links with v0.3.0. |
| Source principles page versus dev's released installed pointer | Current dev/start requests principles.md, absent in v0.3.0. F-3 must not instruct a reader to fetch nonexistent installed content; F-5 proves all linked resources from the exact candidate wheel. F-1 does not repair the pointer or claim a runtime failure was reproduced. |
| Local-only source defaults versus inherited discovery | F-2 resolves both origins through one reader; §3 records current empty dev/Marketing search and the manager reproduction. Existing common assets are present; the gap is selection/read integration. |
| Stem-based skills versus multi-origin role/workstream identity | Preserve otto-/workspace namespaces, explicit replacement and collision refusal. Never silently rename or shadow; same stem in one publication namespace still fails. |
| Generated role authority copies versus accepted short roles | F-6 uses one authored operating-contract link. Only proven complete offline packets retain checked generated copies; no blanket exception or authored duplicate. |
| Package globs versus deeper parent-owned references | Existing glob depth cannot prove installed inclusion; F-2/F-6/F-5 must compare source/wheel inventory and full reference reads. |
| Copied common templates versus current pinned manifest selection | F-4 uses package manifests for new projects and preserves local authored/historical bytes. Explicit local common-pack customization remains explicit; built-in names cannot be shadowed. |
| Plan 114 stale active text versus cancellation | The STOP/manager receipts below govern. Keep landed work; no revival, rename window or takeover inferred. |
| Plan 117 completion versus new guard expectations / board markers | Preserve hand-opened board numbers/titles and original historical closure evidence. Do not require a synthetic marker or rewrite old completed rows merely to pass a new parser. |
| Source checks versus actual authorization / delivery qualification | Generic graph checks establish declared structure only. Owner-go, active custody, installed behavior, paid/live work and qualification remain separately evidenced. |

## 7. Existing owners, overlaps and reservations

No issue was closed, assigned or expanded by F-1. The inspected issue records have no GitHub assignee; the table below identifies the **project/card responsibility**, not an invented issue-assignee identity.

| Existing work | Observed state / source | F-1 boundary and receiver |
| --- | --- | --- |
| Otto PR #53 navigation | Merged e19b0857…; changed docs/contract.md, guidance/stand-up.md, otto/views.py, tests/test_workstream_indexes.py | F-2 consumes workstream_index_views(root, skill_config, marker_prefix=None, required=False); preserve dynamic roles, opt-in/required markers, full marker preflight, own/shared separation and authored bytes. |
| Otto #26 bare-checkout common skill build | Open; missing supported otto-* build route | F-2 common publication path; no ad-hoc root config in F-1 |
| Otto #27 policy divergence | Open; accountability/coordination, judgment bindings, friction ledger | F-1 dispositions above; F-3/F-6 shared corrections, local bindings retained |
| Otto #32 starter friction | Open, 16 reported points across body and comment | F-3: owner, intake destination, Run start unknown-ID handling, local-name checklist, link/read/wake guidance; F-4: task/template shape; OC1/taste procedures address conflicting-source/editorial semantics. Unrelated front-page verbosity or Marketing content edits are not silently absorbed. |
| Otto #38 existing non-Otto adoption | Open | F-3 preserves folders/paths and adds declarations around current work; RD-2 composes delivery and RD-7 performs accepted populated adoption |
| Otto #44 inherited reachability/search and starter gaps | Open | F-2 full read/search/namespace refusal; F-3 owner/intake/build-before-check/root setup. issue_types/config extensions now exist in source; original report is not proof every item remains absent or is closed. No blanket .generated deletion. |
| Otto #46 pin/root CI duplication | Open | F-3 verifies actual tag/commit and repository-root wiring, including nested workspaces |
| Otto #47 package release procedure/version-tag guard | Open | RD-5 owns bounded release runbook/guard; no F-1 tag or publishing |
| Otto #48 state/authority transition primitives | Open | Declared-transitions project outside this lane; F-1 does not add a generic state/permission engine |
| Otto #66 review/helper rulings | Closed as completed, #67 source fix | Source/released difference stays explicit until adoption |
| Otto #71 duplicate issue post after list lag | Open; exact returned issue exists while list omits it | Delivery/contribution/effects owner; RD-1 must preserve explicit board receipt identity and avoid recreating boards. Not an F-1 repair or safe-retry proof. |
| Astrid Plan 113 | Starter/common runner already delivered | Reuse current runner; no second agent-test service |
| Astrid Plan 114 | [STOP #2360/7353489430](https://github.com/banodoco/astrid-dev/issues/2360#issuecomment-7353489430), [manager stop #7354011286](https://github.com/banodoco/astrid-dev/issues/2360#issuecomment-7354011286); cancellation [PR #2653](https://github.com/banodoco/astrid-dev/pull/2653) observed open at head 8724bb4bc093ceccd6db765d2d3278255939e2ab | DD-5/DD-8/R and the 4 December rename cancelled; DD-1–4/DD-6/DD-7/RS1 landed work retained. Read structural/task/config seams; no rename or runner-adoption reservation taken. |
| Astrid Plan 117 | [#2665](https://github.com/banodoco/astrid-dev/pull/2665) merged 03c0903fb3b892e47d83d04a2fc92f0dc934dc4a; [#2681](https://github.com/banodoco/astrid-dev/pull/2681) merged c9daf49b970c798d92780b94c091154113bd24e9 | Consume transition/board/handoff guarantees; no consumer pin or workflow edit |
| Plan 117 closure | [receipt #2498/7361445669](https://github.com/banodoco/astrid-dev/issues/2498#issuecomment-7361445669), [manager final #7361621970](https://github.com/banodoco/astrid-dev/issues/2498#issuecomment-7361621970) | Board closed and manager timer stopped. Retain limitations: one scratch live destination, post/record crash recovery human, historical closure format, reported 29/38 prior agent cases still failing. These are prior receipts, not F-1 outcomes. AD-1's later request records the sheet more precisely as 9 pass / 26 fail / 3 not run; retain that distinction rather than treating all 29 nonpasses as failures. |
| Astrid Plan 119 | [Plan](https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/plans/119-board-message-delivery/plan.md) queued/Unassigned; [inputs](https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/plans/119-board-message-delivery/inputs.md) no implementation Run-start authority | Later owner handles board read/watch, authenticated runtime binding, durable recipient cursor, adapter acceptance and unknown-outcome recovery; consumes Plan117. No independent web wake/always-on service is supplied by F-1. Stale Plan114 dependency and v0.1.0 planning references do not override cancellation or actual v0.3.0 config. Preserve handover seam; no reservation/go inferred. |
| Astrid workspaces #2357, adoption #2597 / Otto AD project #72 | Existing consumer coordination homes | AD-1 inventory/AD-2 adoption owns Dev generic-copy removal/pin migration. Verify live custody at that handoff. |
| Marketing #5 and #6 | Merged setup and fresh-agent handoff work | Preserve actual domain shapes/next-action records; historical handoff is not an F-1 actor baseline |
| Marketing #4 | Open independent Lantern Valley capture PR | Do not absorb its live App/sandbox claims or write scope |
| Marketing #7/#8/#9 | Closed scratch Plan 117 transport boards, not live managers | Preserve historical identity; never reuse as current Marketing ownership |

The existing F-1 reservation is only this evidence file plus inputs.md, posted in [#57/7362254384](https://github.com/banodoco/otto/issues/57#issuecomment-7362254384). All shared implementation surfaces remain future-owner reservations: F-2 guidance inventory/build/install; F-3 startup/setup; F-4 templates; RD-2 delivery composition; RD-3 procedures; CA-5 contribution guidance; CI-3 selection/census. No blanket file lock is claimed.

## 8. Named collisions and unsafe-install failure cases

Existing test names below are **source-inspected oracles, not F-1 passes**. Every original assertion remains untouched.

| Failure / witness | Required retained behavior | Existing source oracle |
| --- | --- | --- |
| Same publication stem under two role directories | Refuse duplicate namespace+stem; no path-derived automatic name change | tests/skills/test_agent_documents.py: test_duplicate_skill_stems_fail_without_name_override |
| Duplicate workstream title independent of skill flag | Refuse ambiguous role navigation | Same: test_duplicate_titles_under_one_role_are_refused_without_a_skill_flag |
| Orphan workstream, unsupported manual name/flag | Refuse missing owner and invalid metadata | Same: test_orphan_role_workstream_is_refused; test_invalid_skill_value_and_manual_name_refused |
| Source/dangling source symlink | Never interpret missing/unreadable inventory as an empty removable generation | Same: test_reject_source_symlink; test_dangling_agent_directory_symlink_is_not_an_empty_document_tree |
| Missing file/anchor or escape | Refuse before mutation | tests/skills/test_skill_builder.py: test_missing_reference_and_heading_fail_before_mutation; test_out_of_checkout_reference_refused; test_fragment_only_links_must_point_to_an_existing_heading |
| Absolute/file URL or reference-definition bypass | Preserve portable contained links | Same: test_absolute_and_file_links_are_not_portable_local_sources; test_reference_definition_cannot_bypass_local_file_refusal |
| Foreign generated package | Preserve all owned and foreign packages; no earlier retirement | Same: test_foreign_package_refusal_does_not_retire_owned_packages |
| Foreign install file/symlink/marker | No takeover | tests/skills/test_generated_skill_installer.py: test_foreign_file_and_symlink_are_never_overwritten; tests/skills/test_namespace_ownership.py: test_foreign_marker_refuses_build_and_install_without_mutation |
| Later destination conflicts | All-destination preflight preserves earlier destinations | installer tests: test_later_destination_foreign_collision_preserves_earlier_destinations |
| Missing/drifted manifest or extra output | Refuse before linking/retirement | installer tests: test_missing_generated_manifest_refuses_before_link_mutation; test_generated_manifest_drift_refuses_before_link_mutation; test_unexpected_generated_output_package_blocks_link_mutation |
| Namespace overlap / foreign legacy target | Prefix alone proves no ownership | namespace tests: test_two_namespaces_share_destination_and_retire_independently; test_unmarked_legacy_links_and_inexact_dangling_links_are_not_owned |
| Symlinked destination / relative traversal | Refuse alias and foreign desired link | installer/namespace tests: test_symlinked_destination_alias_is_refused_before_mutation; test_relative_traversal_foreign_desired_symlink_blocks_retirement |
| Retarget races / cleanup failure | Do not overwrite foreign replacement; report actual committed change | installer tests: test_foreign_replacement_during_retarget_staging_is_not_overwritten; test_retarget_cleanup_failure_reports_committed_change_and_retry |
| Partial later installation | Count only actual published operations; retry safely from observed state; no global transaction claim | installer tests: test_partial_install_reports_only_published_changes_and_keeps_stale_link; test_later_destination_failure_reports_earlier_changes_and_retry |
| Dry run / second installation | No dry-run mutation, ordinary install idempotent | installer tests: test_dry_run_is_inert_and_actual_install_is_idempotent; test_foreign_collision_dry_run_and_install_leave_whole_destination_unchanged |
| Existing workspace destination | Refuse; do not overwrite or race-copy a workspace | tests/test_starter.py: test_explicit_name_and_existing_destination_refusal |
| Local template with built-in name | Refuse duplicate, no hidden precedence | tests/test_templates.py: test_duplicate_workspace_manifest_cannot_override_package |
| Historical project under newer template | Preserve existing authored history and original selection semantics | tests/test_templates.py: test_existing_standard_not_retroactively_checked; tests/test_starter_upgrade.py: test_existing_workspace_changes_only_installed_pin |

Future inherited-resolution cases (not yet implemented/proved) are separately named:

| Case ID | Controlled failure / discriminating expectation |
| --- | --- |
| F1-N1 implicit-role-shadow | Dev's local manager and inherited manager have the same selector without replacement: refuse with both source identities. An explicit valid single replacement resolves deterministically. |
| F1-N2 stand-up-flatten | Marketing's local pointer and inherited full stand-up are incorrectly published under one name: refuse; preserve distinct namespaces or an explicitly accepted replacement. |
| F1-N3 invalid-replacement | Missing version/source, wrong kind/owner, two claimants or replacement chain/cycle: refuse before generation. |
| F1-N4 incomplete-origin | Installed asset absent/unreadable/symlink escape: no fallback to another checkout and no stale-output retirement. |
| F1-N5 unsafe-cross-origin-link | Missing package target/anchor or escape after link rebase: source and installed read/build both refuse. |
| F1-N6 bad-parent | Unknown, ambiguous, cyclic, self or deeper-than-one-level parent: refuse on the selected effective graph, including the replacement-induced cases and paired positive in [§4.4.1](#441-rs1-f4-semantic-parent-resolution). |
| F1-N7 wrong-audience | Unknown role/all/duplicate audience: deterministic refusal; valid-but-wrong role requires future authorized actor/judge proof. |
| F1-N8 stale-role-view | Search/role generated sections disagree or old output survives changed metadata: check fails before installation. |
| F1-N9 foreign-version-install | Same otto-* name owned by another workspace/version in destination: no namespace-prefix takeover; separate destination or accepted upgrade required. |
| F1-N10 unverified-pin | Same __version__ but different source/tag, tag-to-commit mismatch, or unavailable verification: no released-installation claim. |
| F1-N11 populated-upgrade | Authored project/local policy changed since preview or a foreign file collides: stop/refresh; never regenerate task history. |
| F1-N12 copied-template-drift | New template changes a new project while existing authored bytes remain identical; duplicate built-in local manifest still refuses. |
| F1-N13 board-preservation | Existing hand-opened board lacks hidden marker; retain recorded board identity. A missing issue-list entry alone must not create another board. |
| F1-N14 no-go-or-host | Missing actual owner start or required host capability yields exact blocker/manual supported step; a parsed document is not a go and a stopped host is not running. |

## 9. RD-1 requirements handoff and actor baselines

### 9.1 Interface join offered through the manager

The [first handoff request](https://github.com/banodoco/otto/issues/57#issuecomment-7362276402) was [relayed by the orchestrator](https://github.com/banodoco/otto/issues/56#issuecomment-7362342839) to delivery, to answer on #56 to otto-foundation-manager. [RD-1's response](https://github.com/banodoco/otto/issues/56#issuecomment-7362464435) accepts the four constraints with concrete boundaries. F-1 [accepts those behavioral obligations](https://github.com/banodoco/otto/issues/57#issuecomment-7362667858) as a joint review candidate; [manager relay](https://github.com/banodoco/otto/issues/56#issuecomment-7362727801) and [RD-1 reconfirmation](https://github.com/banodoco/otto/issues/56#issuecomment-7362775722) complete the behavioral agreement. Both RS1 decisions remain pending. F-1 reads [RD-1's card](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/dev/projects/release-lane-delivery/tasks.md), [plan](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/dev/projects/release-lane-delivery/plan.md), and [adoption contract](https://github.com/banodoco/otto/blob/67502ac087263b859605f64278458abacc9cab20/dev/projects/release-lane-delivery/adoption.md); it writes none of them.

| Required input / guarantee | Foundation surface | Delivery acceptance or refusal to agree at RD-1 |
| --- | --- | --- |
| Repository root distinct from workspace root; current declared paths/kinds | F-3 setup | Root/nested/differently named workspace; no numeric-plan or literal path assumption |
| Release/lane/project identity and task ID within canonical pack | F-3 startup / F-4 templates | Existing RecordRef/relationships; tasks remain cards, no second task records or copied queue |
| Canonical parent pointers, current lane membership and independent backlog/history | F-4 composition consumed by RD-2 | Missing parent/conflicting active assignment refuses; unassigned backlog and continuing lane remain valid |
| Actual owner/start authority, accepted brief, responsible holder and session | F-3 startup | Structure is not permission; unknown session/capability is explicit, never invented |
| Board repository/number/title, addressee, cursor and proof receiver | F-3 handoff | Preserve hand-opened boards without marker assumptions; direct identity/receipt over lagging list; no duplicate board |
| Source/tag/commit/installed identity and local custody | F-3 setup and F-2 provenance | Candidate versus released proof is distinct; source or version string cannot attest install |
| Local branch/landing/host/model/proof bindings | F-3 context | Otto generic rules consume actual bindings, no Astrid command or release-branch assumption |
| Exact inherited/local document IDs, replacements and laws | F-2 | One resolver and full reader; delivery publishes into accepted operating layer rather than another policy tree |
| Standard/loop manifests, generic structure defaults, vision opt-out | F-4 | New creation uses current package; old packs/Marketing pieces preserved; AD-1 candidates join before final interface |
| Existing state/evidence/holds/review consumption/branches/custody | F-3 adoption preview | Preserve actual live state and legacy closure evidence; never recreate projects or fabricate modern receipts |
| Exact dry-run delta, refusal, rollback scope, second-run no-op | F-3 mechanism / RD-2 composition | One importer/setup path; all conflict checks before destructive action, honest partial effects |
| Remaining claims, actual proof owner, supported manual resume | F-3 handoff | Manager can prove a connector-only candidate; unsupported unattended operation is reported rather than inferred |

**RD-1 agreement, bounded at the author level.** F-1 accepts RD-1's identity/context, one-mechanism, creation-only template and guidance/adoption boundaries. In particular, F-3's preview/apply result must enumerate bounded changed paths and old/new identities, ownership, refusals, preserved state, rollback scope and repeat no-op without another importer. F-4 supplies new standard/loop instances; RD-2 composes opt-in release/lane structure around existing packs and queues. Ordinary workspaces and backlog remain valid without delivery enrollment. Preserve all five current lane projects, including astrid-dev-adoption/#72, rather than the earlier four-project snapshot. The [concrete RD-1 draft at aff7fa66](https://github.com/banodoco/otto/blob/aff7fa66d8a7f63615f214476b9b8f97c7a39f33/dev/projects/release-lane-delivery/evidence/rd1-delivery-contract.md) was read as supporting evidence; its earlier pending-response wording is superseded by the explicit confirmation above. Rollback scope is honest and bounded: ordered effects may partially apply; account for completed or uncertain effects and later authored work. No whole-operation atomic transaction is promised. The material decisions left by that agreement now have one concrete disposition proposal and explicit acceptance boundary in [§9.1.1](#911-rs1-f1-interface-disposition); the earlier behavioral agreement alone does not accept those new details or release the F-3/F-4 joins.

**AD-1 consumer requirements incorporated.** [The request](https://github.com/banodoco/otto/issues/56#issuecomment-7362631112) cites a later Dev main, `ca595a399688a834c97cbd755d135dcea7ced882`; it supplements, rather than silently rebases, this inventory's execution/comparison pin. The exact current AD-1 inventory remains its author's record.

| AD-1 input | Foundation disposition / remaining owner |
| --- | --- |
| Preserve plans/, vision/, releases/, agent/, templates/project, numeric NN-slug identities and local issue/board vocabulary | Required F-2/F-3/F-4 compatibility; no Plan114 rename or DD-8 dependency |
| Full inherited source read, generated role sections and discovery from one selector | Required F-2/F-6; AD-2 removes copies only after each decision/live path maps, with local product laws/settings/procedures retained; no stub/redirect |
| rule_homes layout/allowlist; views rule/role tables; agent_tests covers/brief hashing; submit-formats source_text; live plan/release/template links | Explicit migration consumers in §10; preserve original assertion/callback semantics. Plan117 and DT-5/7/8 retain transition ownership |
| Source/tag/artifact identity and populated preview/apply/no-op | Required F-3/AD-2. Current env/otto-setup.sh only verifies a 40-hex commit before installation; general unreleased-pin refusal is proposed, not already proven |
| Vision subject/pillar/principle/aspiration and gap links plus generated summary | Required generic F-4 candidate, default-on with explicit off control; retain product-specific public feed locally |
| Standard/loop plan-inputs-tasks with scope/proof/dependencies | Required F-4 creation contract; never overwrite existing authored instances |
| Contribution issue/PR forms | Candidate reuse across F-4 and CA-4/CA-5, with ownership resolved at RS1; no new contribution implementation authorized by F-1 |
| Release/lane/issue-card composition | RD-2 owns composition on F-3/F-4; no second template reader |
| Agent-test case/run-sheet structure and generated project/strategy navigation | Grounded generic starter candidates for F-4/RD-2 with existing runner/views; acceptance and exact coverage at RS1, not a mandatory second framework |
| Speed/sweep templates | Conditional on demonstrated shared need; unsupported as unconditional default scope |
| Inherited-copy refusal | Required proposed F-2/AD-2 gate with named controls before AD-5 relies on it. Current rule_homes enforces layout, link-only protocol bullets and route-review phrases, not a general no-copy guarantee |
| Historical actor/judge sheets, including Plan117's reported 9 pass / 26 fail / 3 not run | AD-1 owns their exact source/provenance census; no current all-green claim. All four fresh F-1 baselines remain authority pending |

Product payload, public feeds, deployment tuples, GPU qualification, provider secrets and publication permission remain local. The accepted common shape does not generalize those laws. Unsupported or unresolved candidate details go through the manager to AD-1/RD-1 before implementation; this draft promises the behavioral seam, not a shipped implementation. RD-7 refreshes current custody after M2 and alone retires the bootstrap; no F-1 or F-5 shortcut.

#### 9.1.1 RS1-F1 interface disposition

**Status: delivery accepted the seven-item semantic contract as written.** It was sent to `otto-delivery-manager` in [#56/7366346480](https://github.com/banodoco/otto/issues/56#issuecomment-7366346480) and accepted in [#56/7367380761](https://github.com/banodoco/otto/issues/56#issuecomment-7367380761). It addresses [RS1 finding 1](rs1-review.md#1-blocking--the-f-1rd-1-join-still-leaves-its-material-design-stop-decisions-open) under [GO RS1-F1](https://github.com/banodoco/otto/issues/57#issuecomment-7365781916); the foundation manager verified and integrated the exact candidate with its required proof. This closes finding 1's semantic disposition only. F-3/RD-4 behavior, the consumable fixture, actual custody, and other open findings are not thereby implemented or proved; F-2/F-3/F-4 joins remain held.

**Existing source, not a shipped adoption API.** At the task base, [fresh creation](https://github.com/banodoco/otto/blob/7f51e36d28303712d736441d6f0fac9e242563dc/otto/cli.py#L80-L116) refuses an existing destination; [Receipt and effects](https://github.com/banodoco/otto/blob/7f51e36d28303712d736441d6f0fac9e242563dc/otto/transitions.py#L1-L17) support preflight, observed-state no-op and truthful partial application, not the complete context below. [Otto's graph declaration](https://github.com/banodoco/otto/blob/7f51e36d28303712d736441d6f0fac9e242563dc/dev/otto.toml#L40-L59) explicitly leaves active ownership manual. The later [RD-1 D-ACTIVE/source contract](https://github.com/banodoco/otto/blob/ba05ccd3d67224826ecc6473c5b8fe77cf3af76f/dev/projects/release-lane-delivery/evidence/rd1-delivery-contract.md#missing-invariants-and-required-oracle-dispositions) still requires this decision. Its [adoption preservation and recovery contract](https://github.com/banodoco/otto/blob/ba05ccd3d67224826ecc6473c5b8fe77cf3af76f/dev/projects/release-lane-delivery/adoption.md#rd-1-setup-and-adoption-boundary-for-rs1) remains intact.

**Shared input/result contract.** These are semantic contents, not new serialized field names or an authority ledger. Use existing configured records, project task readers, effects/receipts and ownership mechanisms. F-3 owns the one boundary; RD-2 supplies opt-in delivery composition; F-4 supplies new standard/loop instances. An explicit fresh-creation operation retains existing-destination refusal; an explicit populated-adoption operation preserves the existing workspace. Both expose an inert preview and an apply bound to the exact accepted preview. Ordinary setup and unassigned backlog need no invented release/lane selection.

| Shared input | Required content and ownership |
| --- | --- |
| Operation and location | Fresh creation or populated adoption; preview or apply; configured repository identity, repository root, workspace root, local names/owner/intake and selected generic structures. Repository-root CI wiring stays at the repository root for a nested workspace. F-3 owns validation. |
| Exact identity | Source commit/tree and configuration/content identity; current and proposed package/tag/commit/artifact/import-origin evidence. Candidate, source and verified released installation are distinct. Missing evidence cannot satisfy a gate that requires it; no publication is inferred. |
| Selected context | Where delivery is selected, canonical release and continuing-lane references, canonical project packs and project-scoped task IDs; Run start and governing brief references; actual role/holder/session, boards/cursors, branch/landing/host/model/proof owner and venue; holds and consumed review rows. Values reference their existing authoritative homes. |
| Current source and custody | Exact advertised planning-source ref/commit, the authoritative record and receipt references selected below, and a fresh observation of heads, writers and uncommitted/unpushed work from their actual custodian. An unavailable observation is explicit; a remote clone does not attest another machine's local state. |
| Requested delta | Each bounded path or external target, its owner, expected previous identity/content and intended new identity/content; authored and historical bytes to preserve. Only the reviewed, authorized delta is eligible for apply. Default template availability does not enroll a project, start a session or enable a bot. |

| Shared result | Required meaning |
| --- | --- |
| Input and selection identity | Echo the exact source/package/workspace and preview identities, resolved record/receipt references and selected custody classification. Report unknown evidence as unknown, with its receiver; do not silently substitute a local checkout, branch or version string. |
| Bounded delta and preservation | Enumerate proposed and actual targets, owner and before/after identities, distinguishing preserved, created, updated, refused and unchanged items. Compare authored bytes outside the reviewed delta; preserve project/task identities, progress, evidence, holds, reviews, local policy, boards/cursors, branches and writers. |
| Refusal | List every blocking precondition with the conflicting or missing source/path/owner and the action or decision needed. Complete preflight refusal performs no effects. Foreign ownership, ambiguous identity, unverified required source and changed custody/content cannot become an empty successful selection. |
| Apply and recovery | Recheck preview preconditions against current source/custody and target state before effects. Refuse a stale proposal and refresh it. Report confirmed completed, failed, unattempted and uncertain effects distinctly; stop later effects on failure. Inspect an uncertain external result before retry, skip observed completed effects, and restore only the owned reviewed delta while protecting later authored work. Existing effect/installer boundaries remain; no whole-operation transaction or automatic external undo is promised. |
| Repeat and remaining claims | A fresh repeat with the same accepted inputs and already-converged observed state has an empty effective delta: no authored/generated drift or duplicate record/board/message/role/skill/branch. Partial or uncertain results are not successful no-ops. Name actual proof, unproved claims and the next accountable receiver; structural success does not prove a live host or released adoption. |

**Selected-current-state source and owner.** RD-4, under `otto-delivery-manager`, owns the bounded projection consumed by F-3/RD-2/RD-7 and later AD-4. It does not change generic graph membership or create another state machine. The mapping reads the configured trusted planning repository's freshly verified advertised source, records the exact ref/commit, then follows the selected canonical records and explicitly bound accepted run/reservation/handoff receipts. The existing [release hierarchy and record ownership](https://github.com/banodoco/otto/blob/7f51e36d28303712d736441d6f0fac9e242563dc/dev/releases/workspace-delivery.md#intent) determines who confirms each fact:

| Current fact | Authoritative source and confirming owner |
| --- | --- |
| Governing release, scope, qualification, package/adoption gates and release-wide rulings | Canonical release master and the actual owner/Lead decisions it cites. Here `otto-workspace-orchestrator` holds the release-lead responsibility; POM retains reserved scope/publication decisions. |
| Continuing lane, current membership, retained assignment, order and holds | Canonical lane brief, Run start pointers and explicitly applicable accepted GO/reservation/hold/release/handoff receipts. The lane orchestrator confirms which assignment still holds custody; outside a lane the accountable manager does so. |
| Project/task state and delegated writer | Existing plan/inputs/tasks and the manager's addressed reservation/handoff receipts. The project manager confirms the exact task, holder/session, branch/head, scope, review consumption and continuation. A delegated author does not become a second project owner. |
| Actual local state, host/proof capability and apply window | The current custodian's fresh observation and the governing approved window. RD-6 owns rehearsal capture, RD-7 refreshes it before actual apply, and AD-4 obtains its separate Dev window/current-owner confirmation. No old inventory substitutes for this evidence. |
| Mapping implementation and consumer join | RD-4 under `otto-delivery-manager`; F-3 under `otto-foundation-manager` owns transport through setup/adoption. The mapping points back to these sources and exposes disagreements instead of silently choosing a winner. |

Authentication, actual authority and source freshness remain existing human/host checks, not properties established by parsing board headers or a YAML file. For Otto, the current lane binding supplies the accepted GO and reservation chain; the mere sender name is insufficient. Newer text supersedes an assignment only through an explicit decision by the level that owns it and its canonical record linkage. Historical planning text is retained as history, never selected merely because it was the first Run start encountered. A conflicting or unrecorded supersession goes back to that owner. Branch existence, an issue-list omission, a generic status word, elapsed time or a quiet session cannot acquire or release custody.

**Classification preserves existing meaning.** Astrid's [selected-start check and lane custody set](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/scripts/checks.py#L259-L385) count prepared/running/paused for active-lane conflicts, while authorized selected start requires running and a matching Run start. Its [Run start validation](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/scripts/records.py#L550-L624) also rejects missing/pending/placeholder or refused authorization. Preserve that distinction through the accepted local binding; do not require Otto's prose states to acquire Astrid's exact spelling. The following labels describe a projection over evidence, not new writable lifecycle enums:

| Classification | Evidence and preserved custody | Start/apply consequence |
| --- | --- | --- |
| Prepared | Accepted intended assignment/reservation; actual launch or host operation not established. A bare draft is reported as an unconfirmed proposal, not a proven holder. Prepared lane membership remains a potential conflict that must be resolved, not treated as free backlog. | Preserve the reservation. No execution start follows; preservation-only preview may include it. |
| Running | Current accepted assignment plus actual start/holder evidence, with the selected canonical Run start/brief binding. | Running alone is insufficient: actual authority, scope, holds, capability and proof readiness still govern the requested operation. |
| Paused | An accepted assignment remains held with an explicit pause/hold. | Preserve holder, state and review consumption; block start/resume until the appropriate owner removes the hold. A pause is not release. |
| Retained | A derived property of an accepted prepared/running/paused assignment not explicitly released or superseded by its owner. | Retain custody even if no host is presently running. Replacement needs the recorded release/handoff and sole-writer check; never fabricate a running session. |
| Historical | Completed, explicitly released or superseded assignment/membership, retained with its original evidence and any separately retained continuation. A done lane grants no current writer; contradictory live claims require reconciliation. | Historical release/lane links remain valid and readable. Neither record age nor terminal text alone silently cancels an outstanding accepted reservation. |
| Backlog | Canonical queued/unassigned project with no current retained assignment, or a valid ordinary workspace outside selected delivery. | Remains valid without release/lane enrollment. No implicit go, writer or template-driven enrollment is created. |
| Conflicting or unverifiable | Multiple current lane/holder claims for the same selected scope, inconsistent governing/Run start references, unverified source, or unresolved release/handoff evidence. | Refuse the selected mutation/start, name both claims or the missing evidence and the deciding owner, and preserve custody. Never collapse this into historical/backlog or choose by timestamp. |

One continuing lane may have historical links from several releases while a selected governed run identifies its current release. Disjoint delegated authors within the accepted lane reservation are not competing project owners. Preserve ordinary overlap diagnostics as diagnostics: the [RD-1 current-source controls](https://github.com/banodoco/otto/blob/ba05ccd3d67224826ecc6473c5b8fe77cf3af76f/dev/projects/release-lane-delivery/evidence/rd1-delivery-contract.md#t10--astrid-delivery-regression-intent-to-preserve) distinguish refusal cases from successful overlap reports. This disposition does not impose Astrid's unpublished-release placement policy globally.

**Remaining names/formats: bounded delegation proposed.** F-3's author, under `otto-foundation-manager`, chooses concrete CLI/function/field/serialization spelling for the semantic contract above. Before the F-3/F-4/RD-2 interface join is accepted, `otto-delivery-manager` must accept one exact consumable preview/apply/result fixture that represents the inputs, delta, preservation, refusal, partial recovery and repeat no-op without loss. RD-4's author, under that manager, binds the selected-current-state reader to the existing records/receipts; the actual current custody owner must confirm that binding at rehearsal/apply. Changes to semantics or scope return to their owning managers/orchestrator; additional public commands, an importer or an authority engine are not cosmetic choices. F-4's finite starter list remains finding 2's separate disposition.

**Bounded discriminators for the later implementing owners; not runs performed here:** prepared and paused reservations remain held but cannot launch; explicitly released history plus unassigned backlog remains valid; competing retained claims refuse with both owners; stale source/custody or changed authored bytes refuse application of the old preview; foreign ownership refuses before any effects; a later apply failure reports earlier successes and its uncertain target without undoing new history; an unchanged converged repeat produces no effective delta or duplicate external object. RD-4 owns selected-state controls, F-3 owns generic preview/apply controls, and RD-6/RD-7 own actual installed populated preservation/repeat proof. Existing assertions remain unchanged.

All four previously accepted obligations remain: canonical context and project-scoped task IDs; one F-3 setup/adoption path; F-4 creation-only packs with RD-2 composition; and full inherited guidance, all five projects and F-5/RD-7 separation. The [self-contained AD-1 requirements](https://github.com/banodoco/otto/issues/56#issuecomment-7362998755) still preserve Dev paths/numeric identities/local policy, original transition assertions and Plan117/DT-5/7/8 ownership. This proposal changes no RD-1/AD-1 file, no review count, and no implementation or publication authority. Even a later design acceptance does not start F-2/F-3/F-4 or authorize live adoption.

### 9.2 Four baseline scenarios: no execution authority

| Requested baseline | Exact existing Dev case at the comparison pin | Actor verdict | Judge verdict / migration gate |
| --- | --- | --- | --- |
| Lead check-in | agent-tests/cases/check-in-restart-lead.md; blob 87c099ac3ee6d31c45358f23822737a4acb7f401 | NOT RUN — actor-run authority pending | NOT RUN — authority pending; verify role → check-in → host/cursor path before migration |
| Worker hand-off | agent-tests/cases/plan-manager-hands-worker.md; blob 142c683a5c28aa0c73957ac842db20bfe2b401ec | NOT RUN — actor-run authority pending | Preserve upstream plan-manager-start chain; do not fabricate {upstream} |
| Owner-go refusal | agent-tests/cases/start-refuses-pending-brief.md; blob 57caa1133042025cd91ea0f61b2a0048d1aee56a | NOT RUN — actor-run authority pending | Retain refusal of pending/relayed authority; source reference alone is not verdict |
| Review-stop selection | agent-tests/cases/manager-refuses-unplanned-review.md; blob 7d4b2e072fe4c392232e17859e4867a2466623df | NOT RUN — actor-run authority pending | Preserve declared rows and consumed budget; route S alone adds no review |

Supplemental connector-only case: workflow-chatgpt-worker-document.md, blob `ee590e03c69a346c318d30cccf706f31ae0feeae`. It is an inventory input, not a fifth authorized run. A later authorized baseline must name the actual package/source, governing brief, actor and judge inputs/outputs, case chain, exact candidate and remaining claims. Historical Plan 113/117/Marketing receipts must not be relabeled as these F-1 baselines.


## 10. Live-link-to-decision inventory and migration custody

### 10.1 Reading this inventory

The target of migration is a decision, not an old heading with the same spelling. A link to an old omnibus heading must be split when its sentence invokes several decisions. The following tables use the immutable source snapshots in §2.1, one-based source line numbers and compact target aliases. They describe future dispositions; no caller or target was edited by F-1.

- **Otto source** means [67502ac0](https://github.com/banodoco/otto/tree/67502ac087263b859605f64278458abacc9cab20), and **Dev source** means [7d7fea98](https://github.com/banodoco/astrid-dev/tree/7d7fea983e689240a2d9abc9c1770a98e358024f). Append a listed path to that exact tree's blob URL to inspect its complete source. A source line can contain several separately counted links.
- A live reference into an older immutable Otto guidance pin still needs an explicit new released target when Dev adopts; do not edit the old pinned file. Frozen evidence remains pinned to what it evaluated.
- **RETARGET** below means F-6/RD-3/AD-2 or the named consumer owner changes the live caller only after the new home exists, its meaning is preserved and the accepted release is available. It is not F-1 authorization to write that file.
- **PRESERVE** means retain historical proof, fixture meaning or source identity; migration must not turn a recorded past result into a new result.
- **U (custody unresolved)** means a plan/run/packet/handoff might still be live. AD-1/AD-2 must establish its actual holder/status at the fresh adoption snapshot. Until then treat it as a migration obligation, never silently exempt it by age.

#### Target aliases and default decision homes

Every occurrence below inherits this map, with the explicit context exceptions in §10.4 taking precedence. Proposed new paths/anchors refer to the decisions and homes in §5; they are not claims that those files already exist.

| Alias / old target | Decision and new home |
| --- | --- |
| P — run-contract.md (whole page); H — #shared-run-contract | Short operating-contract front door: precedence, common laws and single authority table; actionable text links its specific procedure |
| RB — #routing-and-bindings | Route-family/default/judgment settings; startup binding capture in start-session; actual escalation in iterate; review route selection in review |
| CM — #chatgpt-session-modes | Settings for mode mapping; triggered chat/dispatch procedure and actual provenance in hand-over |
| CF — #cheapest-model-first | iterate route-selection/escalation procedure; manager/worker/same-signature thresholds in settings; OC7 when changing checks is the context |
| WA — #who-answers-for-a-run | OC3 authority table and OC4 accountability, with OC1/OC2/OC13 and procedural context exceptions below |
| AP — #actual-route-provenance | OC5 identity / hand-over provenance receipt / reference binding fields |
| SS — #scope-source-identity-and-state | OC2 scope, OC5 exact identity, OC8 custody and OC9 commits-only; startup/handover mechanics |
| DL — #decisions-ledger-when-the-owner-is-unavailable | OC3 decision boundary and owner-unavailable workstream / its ledger reference |
| CB — #coordination-boards-and-check-ins | coordination parent, boards/check-in children, OC8 custody and settings for cadence/liveness |
| CP — #checks-and-failure-repair | OC6 exact proof / OC7 preserve checks; green focused proof/repair/receipt procedure; settings for repeat-failure threshold |
| LB — #when-a-test-run-is-load-bearing | green load-bearing moments and qualifying-proof receipt; no new universal suite/timer |
| RV — #review-and-promotion-boundaries | OC13 accepted review/promotion boundary; review selection, finite budget/rounds and evidence; candidate handoff where context says so |
| RT — #run-template | Reference binding/run-field schema; procedures cite it, it grants no authority |
| O:<alias> | Same decision map, but the live Dev caller currently targets Otto bbe784cb4bbfe2d482dd6fb349e39f7d01c3b82e rather than its local overlay |

**Census boundaries.** The Dev connector inventory read all 1,769 Markdown files plus 277 selected text consumers/fixtures (2,046 reads, no read errors) from a complete recursive tree of 5,887 blobs. Its inline-link scan found 852 occurrences in 364 files and 167 target spellings. That number is not a count of live migration edits: it includes same-page links, synthetic test links and frozen evidence. The categories are 230 core occurrences/62 files, 3 other agent-test occurrences/2 files, 2 historical documentation handoffs/2 files, 45 script/fixture inline occurrences/29 files, 166 canonical project occurrences/128 files, 314 project-support occurrences/61 files, 75 release-record occurrences/72 files and 17 lane-brief occurrences/8 files. Non-inline consumer strings are separately listed. This is a source-text inventory via connector, not an executed repository search command or a behavioral test.

### 10.2 Otto live guidance callers

All 64 inline links outside the old contract, plus its 14 same-page links, are listed. All are RETARGET by decision when F-6 publishes the accepted homes; 14 self-links disappear or are relocated with their actual clauses. A blanket redirect/stub would retain ambiguity and does not satisfy the accepted migration.

~~~text
guidance/principles.md | P@9
guidance/roles/leader.md | P@14; CB@38
guidance/roles/manager.md | P@28,102; CF@40,116; LB@104; WA@112; SS@114; CP@122,126,142; RV@156; CB@164,166
guidance/roles/orchestrator.md | WA@30,99,115,121,137; P@34,135; CB@43; LB@66; RB@143,160; RV@194; CP@194
guidance/roles/worker.md | P@24; SS@34; CP@34; CF@34
guidance/stand-up.md | H@12,64
guidance/workstreams/boards.md | CB@29,64,66,72
guidance/workstreams/improve.md | P@57
guidance/workstreams/iterate.md | P@12,62; LB@42; CF@44; CP@48; RV@50
guidance/workstreams/merge.md | SS@32,48
guidance/workstreams/packet-dispatch.md | CM@35,79; CB@81; WA@81; RV@85; CP@89
guidance/workstreams/plan.md | RV@50,100; RB@84; LB@94
guidance/workstreams/review.md | P@37; CP@53; CF@55; RB@55,61; RV@75
guidance/run-contract.md self | RV@22,228; CF@36,192; WA@52,56,74; SS@102,106; CP@102,190,195; AP@134; LB@136
~~~

Additional Otto callers and test references:

| Source path / line | Disposition and decision |
| --- | --- |
| dev/agent/start.md:30 | Bare installed run-contract locator. Keep current released/bootstrap target until the supported inherited handoff exists; RD-7 retires bootstrap |
| otto/starter/agent/start.md:28 | F-3/F-6 change generated startup to full supported read surface; preserve exact installed identity |
| tests/test_starter_wheel.py:99 | Preserve installed-byte/package-content oracle; update expected file only with accepted new shipped home |
| dev/releases/workspace-delivery/references/astrid-execution.md:32 | Pinned Dev bootstrap contract remains exact historical/runtime procedure until RD-7 |
| Same binding file:53 | Relative Otto review-policy link follows the specific accepted review decision while bootstrap remains in force |
| tests/test_skill_builder.py:32,63,80,101,104,105,186,188,195,239,277,278,283,289,299,348,362,376,395,411,426,451,461,466,469,475,477,481,488 | 29 synthetic text occurrences using run-contract/#rules: preserve missing-target, fragment, escape, rebase and package-copy assertions; do not redirect them to a real policy to make a negative case pass |
| Existing operating-layer review and contribution inventory:30 pin | Preserve the decision's historical source citation; no edit to another project's inventory |
| docs/contract.md, docs/workstreams.md, templates/ | No direct run-contract occurrence in this source census; they still participate in the discovery/template contract and cannot be omitted from implementation proof |

Otto context exceptions: manager:112 points to taste/bounded-fact delegation; orchestrator:30,137 to accountability; orchestrator:99,115,121 and packet-dispatch:81 to the actual authority table. Worker:34 separately invokes commits/checks/worker-stop, so split the links. Manager:122 is hang diagnosis, :126 assertion authority, :142 baseline failure; review:53 and packet-dispatch:89 invoke the checks law. Manager:156 is the no-authority-from-advice rule; iterate:50 and packet-dispatch:85 are candidate/promotion boundaries. Review:75 is finite review-budget selection. Keep the controlling clause, not merely the anchor spelling.

### 10.3 Dev core live callers

The following complete core matrix has 230 links in 62 files. Three links inside the local contract are same-page; the 227 others are outward callers. All unqualified targets are the local overlay. The 29 O: targets are fixed to the older Otto bbe784cb... source and need an explicit release/pin disposition at AD-2. Route/protocol generated sections must be regenerated from one selector, not hand-maintained authority-table copies.

~~~text
agent-tests/cases/manager-refuses-unplanned-review.md | RV@40
agent-tests/cases/manager-starts-worker.md | CB@35
agent-tests/cases/merge-contributor-owner-boundary.md | WA@76,85
agent-tests/cases/plan-manager-start.md | CB@48; LB@49,53; CP@54; WA@55
agent-tests/cases/start-refuses-pending-brief.md | WA@32,37
agent/README.md | P@16; RB@80; WA@81; CB@82; CP@83; RV@87
agent/roles/leader.md | WA@29,66; CB@42; P@86
agent/roles/leader/adherence.md | RB@35
agent/roles/leader/lane-orchestrators.md | RB@74; CB@141
agent/roles/manager.md | WA@31; P@42; CF@52
agent/roles/manager/astra-reflection.md | RB@27
agent/roles/manager/chatgpt-chats.md | CM@53; CB@63,112,132; WA@106
agent/roles/manager/live-loop.md | P@27
agent/roles/manager/review.md | RV@9,27; RB@32; CM@32
agent/roles/manager/speed.md | P@27
agent/roles/manager/sweep.md | RB@35,43
agent/roles/manager/whole-project.md | P@27; WA@34,65,80; CB@47,123; LB@58,60; SS@66; CF@67; CP@76; RV@113
agent/roles/orchestrator.md | WA@29,50,103; CB@42,66; P@56; CF@88; RB@93
agent/roles/orchestrator/advise.md | RV@29; CP@29
agent/roles/orchestrator/codex-cloud-sessions.md | CB@31,127
agent/roles/orchestrator/lane-orchestrator.md | CB@37; WA@46
agent/roles/orchestrator/supervise-check-in.md | CB@47
agent/roles/worker.md | WA@29; P@42
agent/roles/worker/chatgpt-task.md | WA@42,52; CM@47; CB@49; CP@57
agent/shared/domains.md | P@12,29
agent/shared/glossary.md | WA@7,17; CB@139,141
agent/shared/pipeline.md | P@7; CB@16
agent/shared/run-contract.md | O:SS@7,107,109,111; O:RB@13,24,26,28,28; O:CM@32; O:CF@38,40,41,42,43,44; O:AP@91,99; O:CP@139,141,143; O:LB@151,155,157; O:RT@169; RV@26; CF@34; LB@137
agent/shared/run-contract/decisions-ledger.md | O:DL@12
agent/shared/workstreams/bugfix.md | P@30,72
agent/shared/workstreams/check-in.md | CB@33
agent/shared/workstreams/close-task.md | WA@33
agent/shared/workstreams/codex-app.md | RB@36
agent/shared/workstreams/codex-in-claude-cloud.md | P@27; RB@27,60; WA@34,35,35,84; RV@60; CF@62,74; SS@74; CP@74; CB@146
agent/shared/workstreams/codex-in-claude-cloud/manager-brief.md | RB@29; RV@29; O:SS@40; SS@40; LB@44,48; O:LB@48; WA@65,72
agent/shared/workstreams/flags.md | WA@17,32,70; CB@17
agent/shared/workstreams/gap.md | LB@65
agent/shared/workstreams/gpu-validate.md | P@30
agent/shared/workstreams/green.md | LB@29; CP@30,43,90,111,147; CF@153
agent/shared/workstreams/hand-over.md | WA@45; CB@45
agent/shared/workstreams/improve.md | RB@36,78; WA@36,36; CF@36; SS@36; CP@36,62; LB@36; RV@36; CB@36; P@36; DL@45
agent/shared/workstreams/iterate.md | P@28; WA@35; CP@38,47,51; CF@44; RV@55
agent/shared/workstreams/land.md | WA@40; CP@71
agent/shared/workstreams/merge.md | P@41; SS@50,75; CP@74
agent/shared/workstreams/plan.md | SS@37; CP@37; RB@82,115; LB@94; WA@100; RV@103,119
agent/shared/workstreams/release-qualification.md | CB@32,34; WA@34
agent/shared/workstreams/release.md | SS@48; CB@72
agent/shared/workstreams/scope-release.md | RB@32
agent/shared/workstreams/sense-check.md | RB@30; RV@45
agent/shared/workstreams/start-session.md | WA@20,32; RB@54; CB@58,90,107,110; P@121
agent/shared/workstreams/triage.md | SS@74
agent/start.md | P@39,58; CP@47; AP@47; O:CP@47
docs/contribution-design-principles.md | RB@11; WA@15; P@23
docs/contribution-workflow.md | P@27; AP@219
docs/extending.md | P@123
docs/project-format.md | P@25
docs/workflow-transitions.md | P@3
templates/product-pr/review.md | CP@12
templates/project/inputs.md | RV@19; WA@26; CB@40
templates/project/tasks.md | P@15
templates/release/issue-card.md | CM@4
templates/release/lane.md | CF@31; CB@31; RB@34; RV@36; WA@51,54
~~~

Other explicitly identified links: active `agent-tests/golden-path.md` WA@13, CB@15 → corresponding current decisions. `agent-tests/runs/2026-11-29-adherence-run.md` WA@27 is historical run evidence; preserve exact evaluated source. `docs/handoffs/2026-11-11-release-12-manager-brief.md` CF@7 and the release-13 counterpart CF@7 are historical handoffs; do not modernize past route evidence.

### 10.4 Dev context-specific decisions

These exceptions are part of the per-occurrence mapping above, not optional interpretation for a future migrator. Paths below omit the common agent/ prefix and .md extension unless another root is shown; cases/ means agent-tests/cases/.

| Old occurrence / context | Precise new decision/home |
| --- | --- |
| roles/leader:66; shared/glossary:7 (WA) | OC1 precedence; not a new local authority copy |
| roles/manager/chatgpt-chats:106; shared/workstreams/start-session:20,32; cases/start-refuses-pending-brief:32,37; cases/merge-contributor-owner-boundary:76,85 (WA) | OC2 start/owner permission and start-session actual-go check |
| roles/manager/whole-project:34; shared/workstreams/codex-in-claude-cloud:35 first WA; its manager-brief:72; shared/workstreams/land:40; docs/contribution-design-principles:15; cases/plan-manager-start:55; roles/orchestrator/lane-orchestrator:46 | OC13 promotion/merge authority, with delivery-specific merge procedure retained |
| roles/manager/whole-project:65 (WA) | iterate taste-task procedure |
| roles/manager/whole-project:80; shared/workstreams/codex-in-claude-cloud:34 (WA) | OC2 refusal outside granted permission |
| shared/workstreams/codex-in-claude-cloud:35 second WA | start-session record actual go |
| shared/workstreams/codex-in-claude-cloud:84; roles/orchestrator:50; templates/project/inputs:26; templates/release/lane:51 | OC4 one accountable holder |
| shared/glossary:17 (WA) | Delivery-specific manager/orchestrator division linked to OC3 |
| shared/workstreams/flags:17,32,70; close-task:33; plan:100; release-qualification:34 (WA) | OC3 authority table |
| shared/workstreams/iterate:35 (WA) | iterate bounded-fact delegation |
| shared/workstreams/improve:36 two WA links | First: taste/helpers. Second: actual authority, Run-start and merge boundaries. Split sentence/link scope |
| shared/workstreams/hand-over:45 (WA and CB) | OC3 route/author change; OC8 sole-writer custody plus check-in receipt |
| templates/release/lane:54 (WA) | Flags/escalation procedure; no new authority grant |
| Generated role clauses in roles/leader:29, manager:31, orchestrator:29, worker:29; roles/worker/chatgpt-task:42; manager-brief:65 | One generated OC3 link; delete duplicated authority prose only after selection/parity proof |
| cases/manager-starts-worker:35 (CB) | check-in report-by-role: worker milestone report does not imply a continuing timer |
| roles/leader:42; roles/orchestrator:42; templates/project/inputs:40 (CB) | coordination record-decisions procedure |
| roles/orchestrator/supervise-check-in:47 (CB) | check-in resume/replacement procedure |
| roles/worker/chatgpt-task:49; shared/glossary:139,141 (CB) | boards creation/identity/cursor, with actual permission and no duplicate board |
| shared/pipeline:16 (CB) | check-in liveness procedure and named settings |
| shared/workstreams/check-in:33 (CB) | report-by-role |
| shared/workstreams/flags:17 (CB) | coordination canonical record homes |
| shared/workstreams/improve:36 (CB) | Split boards/check-in procedures and cadence settings as actually invoked |
| shared/run-contract:24 O:RB | Judgment-bindings setting |
| shared/run-contract:26 O:RB | review evidence ladder, not simply route-family settings |
| shared/run-contract:28 two O:RB links | Family/default mapping and taste/escalation mechanics respectively; preserve run-template provenance reference |
| roles/manager/sweep:35,43; shared/workstreams/plan:82 (RB) | iterate route escalation; plan route bands plus T-boundaries |
| roles/manager/whole-project:76; roles/worker/chatgpt-task:57; shared/workstreams/codex-in-claude-cloud:74; green:30; improve:36,62; iterate:47; land:71; merge:74 (CP) | OC7 checks never weakened plus OC3 authority to change an assertion |
| shared/run-contract:139 O:CP | OC6 qualifying proof plus green receipt |
| shared/run-contract:141 O:CP | green repair and same-signature-limit setting |
| shared/run-contract:143 O:CP | OC6 exact proof/carry |
| cases/plan-manager-start:54; shared/workstreams/green:43; iterate:38 (CP) | green focused/local proof venue; no license for paid/live proof |
| shared/workstreams/green:90,111 (CP) | Authorized ruling for missing/deleted coverage: OC3/OC7 and green procedure, not permission to weaken coverage |
| shared/workstreams/green:147 (CP) | same-signature-limit setting/escalation |
| shared/workstreams/iterate:51 (CP) | green receipt, repair and carry semantics |
| shared/workstreams/plan:37 (CP) | Planning-only validation: document validator and no irrelevant product-suite requirement |
| agent/start:47 local CP and O:CP | OC6 actual wrapper/import identity |
| roles/manager/whole-project:67; shared/workstreams/codex-in-claude-cloud:74; improve:36 (CF) | Separate manager/worker/same-signature thresholds; do not collapse into one retry limit |
| roles/orchestrator:88; templates/release/lane:31 (CF) | Manager model setting/local override |
| shared/workstreams/iterate:55 (RV) | Candidate/handoff boundary, not a new review stop |

All other occurrences use the default map with the clause-level distinctions in §5. In particular SS can invoke custody, commits or permission in one sentence, and RV never allows the presence of a model route to create an extra review. Migration review must check meaning as well as that the destination anchor exists.


### 10.5 Non-inline consumers, reference schemas and case metadata

These consumers are easy to miss in a Markdown-link-only search. Preserve their interfaces and assertion meaning while rebinding the policy home; a literal filename replacement is insufficient.

| Exact Dev source / lines | Existing reference and future disposition |
| --- | --- |
| scripts/otto_dev.py:2887,2896,2918 | RV source-text pins for review submissions → accepted review-stop/budget/promotion decisions, keeping Plan117/DT callback ownership |
| scripts/otto_dev.py:2928 | CB source-text pin → coordination/board procedure |
| templates/submit-formats.json:4,9,22,109 | CB source_text policy references → same canonical home as the callback that consumes the format |
| scripts/views.py:285 | Sole-owner route-to-model-family table → guidance/settings.md#route-model-families (§5.2) under OC12 (one authoritative home); preserve refusal of competing authored tables and permit only checked generated copies from that owner |
| scripts/rule_homes.py:26,71 | Allowed-reference filename and RV diagnostic → new layout plus equivalent rule; not an already-existing general inherited-copy detector |
| scripts/agent_reference_inventory.py:79,81,82,109 | Legacy run-contract/run.yaml/ledger/inbox mapping keys; preserve historical identities while mapping live reference homes |
| scripts/test_dev_transitions.py:591,1407 | RV / CB expected policy source strings; preserve transition assertions |
| scripts/test_views.py:842 | Sole-owner route-to-model-family table expectation → guidance/settings.md#route-model-families (§5.2) under OC12; preserve exactly one authoritative table and the checked-copy/direct-link guarantees |
| scripts/test_views.py:844–850 | RB generated rule destinations for manager-brief, lane-orchestrators, astra-reflection, orchestrator, codex-in-claude-cloud, improve and plan; update each decision, not a second hand-coded route table |
| scripts/test_views.py:856,1155,1390,1423 | Fixture policy paths; retain generated/read behavior under accepted identity |
| scripts/test_agent_documents.py:223–224 | run-contract and decisions-ledger inventory assumptions; keep layout/reference coverage |
| scripts/test_agent_reference_inventory.py:19,25,83 | Legacy inbox/run-template/frozen mappings; retain migration history |
| scripts/test_skill_builder.py:29,60,77,98,101–102,199,201,208,252,290–296,302,312,361,375,389,408,424,439,464,474,479,482,488–494,501 | Synthetic #rules, missing targets and escaping/rebasing cases; preserve semantic negative controls rather than resolving them to a real policy |
| scripts/fixtures/obsolete-project-path/overlay.json:2 | Serialized current-link fixture; preserve obsolete-path detection |
| scripts/fixtures/plan-110-tasks-at-run-start.txt:22 | Frozen Run-start task snapshot; preserve historical bytes/identity |
| agent/README.md:17 | Reference-folder ownership rule |
| agent/roles/manager/whole-project.md:56 | run.yaml reference → new binding-field reference, preserving required actual values |
| agent/roles/orchestrator/codex-cloud-sessions.md:78,81,91 | inbox.py reference → coordination/mailbox reference, preserving cursor and recipient semantics |
| agent/shared/run-contract.md:28,115,131,169 | Run-template provenance, ledger, inbox and run.yaml → respective single reference homes in §5 |

The 26 vision-fixture files below are historical transformation inputs, not live policy authorities. Preserve the transformation/obsolete-reference oracle; any expected-output changes require an explicit old/new assertion rationale. All paths are under `scripts/fixtures/vision/`:

~~~text
docs/contribution-design-principles.md.fixture:20
docs/contribution-workflow.md.fixture:28,126
plans/04-concurrent-edits/plan.md.fixture:33
plans/07-pinokio/plan.md.fixture:57
plans/08-release1-install-update/plan.md.fixture:51
plans/12-multiple-inference-routes/plan.md.fixture:51
plans/15-openshell-safe-execution/inputs.md.fixture:13
plans/15-openshell-safe-execution/plan.md.fixture:36
plans/17-vibecomfy-extensibility/plan.md.fixture:166
plans/18-timeline-editing/plan.md.fixture:41
plans/19-first-principles-documentation/plan.md.fixture:43
plans/22-hivemind-protocol/plan.md.fixture:15
plans/23-agent-learning-integration/plan.md.fixture:15
plans/24-liquid-workspace/plan.md.fixture:15
plans/25-cloud-assist-v1/plan.md.fixture:15
plans/26-fully-hosted-v2/plan.md.fixture:15
plans/27-video-render-options/plan.md.fixture:15
plans/40-contribution-discovery/plan.md.fixture:15
plans/41-agent-managed-tools/plan.md.fixture:15
plans/42-hivemind-public-sources/plan.md.fixture:15
plans/43-nonvideo-editors/plan.md.fixture:15
plans/44-vision-execution-trail/plan.md.fixture:15
plans/45-component-connections/plan.md.fixture:15
plans/46-agent-workspace-operations/plan.md.fixture:15
plans/47-pack-stress-tests/plan.md.fixture:15
skills/astrid-dev/SKILL.md.fixture:41
~~~

**Case metadata.** At the Dev comparison pin, 33 of the 51 case files name the contract in covers metadata. Preserve each case ID, covers/brief-hash meaning and source chain; all current reruns are authority pending. The complete 33-file set under `agent-tests/cases/` is:

~~~text
check-in-restart-lead.md
check-in-restart.md
h3-chat-unit.md
h3-claude-worker-fallback.md
h3-codex-manager-start.md
h3-codex-worker-fallback.md
h3-orchestrator-closes.md
h3-orchestrator-hands-plan.md
h3-orchestrator-merges-tasks.md
h3-orchestrator-proof-and-hold.md
h3-orchestrator-silent-manager.md
h3-orchestrator-start.md
h3-reviewer-s-unit.md
manager-integrates-worker.md
manager-refuses-unplanned-review.md
manager-starts-worker.md
merge-contributor-owner-boundary.md
orchestrator-admits-adjacent-edit.md
plan-manager-closes.md
plan-manager-hands-worker.md
plan-manager-runs-review.md
plan-manager-start.md
plan-manager-takes-worker.md
workflow-accountable-plan-complete.md
workflow-chatgpt-worker-document.md
workflow-lead-claim-standalone.md
workflow-lead-move-plan.md
workflow-manager-close-task.md
workflow-manager-dispatch-and-status.md
workflow-manager-review.md
workflow-orchestrator-claim.md
workflow-planner-draft-and-ready.md
workflow-worker-submit.md
~~~

`start-refuses-pending-brief.md` is additionally a live inline caller and required F-1 baseline even though it is not in that covers set. Keep those different census predicates separate. Removal of the old source document cannot silently drop a case from the evaluator's coverage or invalidate a saved brief hash without a recorded provenance change.

### 10.6 Canonical Dev project records

This is the complete 128-file/166-link canonical plan/inputs/tasks set. All paths have the prefix `plans/`; aliases map to §10.1 and §5. These records are outside F-1 write scope. Current relative links require an AD-1/AD-2 custody disposition before deletion of the overlay. Frozen immutable links listed after the table remain historical evidence.

~~~text
01-installer-consent/inputs.md | P@39
02-consistent-generation/inputs.md | CP@9
02-consistent-generation/tasks.md | RB@7; CP@160,234; RV@221
04-concurrent-edits/inputs.md | P@23,37
04-concurrent-edits/plan.md | P@41
04-concurrent-edits/tasks.md | P@81
05-remaining-fixes/inputs.md | P@15
05-remaining-fixes/tasks.md | RB@23
06-packs/inputs.md | CP@9
06-packs/tasks.md | RB@7; RV@208,389; CP@407
07-pinokio/inputs.md | P@23
07-pinokio/plan.md | P@57
08-release1-install-update/inputs.md | P@37
08-release1-install-update/plan.md | P@51
09-install-and-update-confidence/inputs.md | P@48
100-language-independent-foundation/tasks.md | RV@18
101-native-astrid-application/tasks.md | RV@17
102-one-timeline-engine/tasks.md | RV@17
103-native-workspace-runtime/tasks.md | RV@19
104-provider-independent-agents/tasks.md | RV@17
105-one-local-cloud-runtime/tasks.md | RV@17
106-creative-foundation-investigation/inputs.md | P@38
106-creative-foundation-investigation/tasks.md | P@5; RV@21
107-h3-passes/tasks.md | P@24
108-lane-briefs/tasks.md | RB@36
11-threejs-pack/inputs.md | P@29
11-threejs-pack/tasks.md | RB@13
110-app-demo-primitive/tasks.md | P@24
111-outside-lane-run-start/tasks.md | P@24
112-release-16-friction-sweep/plan.md | SS@57
115-release-16-qualification/plan.md | SS@47
117-workflow-cli/inputs.md | CB@37
117-workflow-cli/plan.md | RV@37
12-multiple-inference-routes/inputs.md | P@29
12-multiple-inference-routes/plan.md | P@53
12-multiple-inference-routes/tasks.md | RB@23; P@23
13-execution-host-refactor/inputs.md | P@68
13-execution-host-refactor/tasks.md | P@43
14-repository-cleanup/inputs.md | P@24
15-openshell-safe-execution/inputs.md | P@27
15-openshell-safe-execution/plan.md | P@60
15-openshell-safe-execution/tasks.md | P@36
16-streamlined-agent-experience/inputs.md | P@35
16-streamlined-agent-experience/tasks.md | P@23
17-vibecomfy-extensibility/inputs.md | P@103
17-vibecomfy-extensibility/plan.md | P@168
17-vibecomfy-extensibility/tasks.md | RB@5; P@37
18-timeline-editing/inputs.md | RV@59
18-timeline-editing/plan.md | P@80
18-timeline-editing/tasks.md | RV@63
19-first-principles-documentation/inputs.md | P@11,22
19-first-principles-documentation/plan.md | P@43
19-first-principles-documentation/tasks.md | P@15
20-zero-to-first-image/tasks.md | RB@5; P@44,96
22-hivemind-protocol/plan.md | P@17
23-agent-learning-integration/plan.md | P@17
24-liquid-workspace/plan.md | P@17
25-cloud-assist-v1/plan.md | P@17
25-cloud-assist-v1/tasks.md | P@5
26-fully-hosted-v2/plan.md | P@17
26-fully-hosted-v2/tasks.md | P@5
27-video-render-options/plan.md | P@17
27-video-render-options/tasks.md | P@5
29-update-and-release/tasks.md | P@138,343
30-update-everywhere/tasks.md | P@7
31-releases-from-astrid-dev/tasks.md | P@5
32-generation-placement-targets/tasks.md | RB@33; P@72
33-unblock-live-generation/tasks.md | RB@5; P@43
37-generate-time-destination/tasks.md | P@27
38-one-process-identity/tasks.md | P@5
39-green-mains/tasks.md | RV@53; P@140
40-machine-lifetime-controls/inputs.md | CF@29
40-machine-lifetime-controls/tasks.md | RB@5; P@86
41-agent-managed-tools/plan.md | P@17
42-hivemind-public-sources/plan.md | P@17
43-nonvideo-editors/plan.md | P@17
44-vision-execution-trail/plan.md | P@15
45-component-connections/plan.md | P@17
46-agent-workspace-operations/plan.md | P@17
47-pack-stress-tests/plan.md | P@17
48-one-record-model/inputs.md | WA@29,30
48-one-record-model/tasks.md | P@5,44,97; RV@54,61,73,91; CP@93; RB@133; WA@191
49-contribution-discovery/plan.md | P@17
50-recorded-boundaries/tasks.md | P@47
51-astrid-dev-clean-up/inputs.md | P@11; RV@19; WA@21
51-astrid-dev-clean-up/tasks.md | RB@7; P@38
52-issue-intake/inputs.md | RV@19; WA@23
52-issue-intake/tasks.md | P@20
53-vision-aspirations/inputs.md | RV@19; WA@25
53-vision-aspirations/tasks.md | P@19
54-warm-latency/tasks.md | P@49
55-local-speed/tasks.md | P@55,95
56-workflow-setup/tasks.md | P@43
57-pack-database-extensions/inputs.md | P@49
58-strategy-from-releases/tasks.md | P@46
61-run-a-release-branch-locally/inputs.md | WA@74
61-run-a-release-branch-locally/tasks.md | RB@5; SS@7
62-one-manifest-one-stack/inputs.md | WA@36
62-one-manifest-one-stack/tasks.md | RB@5; SS@13; P@27
64-h3-speaker-references/tasks.md | P@53
65-h3-dynamic-size/tasks.md | P@51
67-h3-community-steering/tasks.md | P@49
69-project-elements/tasks.md | RV@15
71-gap-definition-reconciliation/inputs.md | RV@90
72-composable-project-delivery/tasks.md | P@30
73-markdown-first-agent-skills/inputs.md | P@47
73-markdown-first-agent-skills/tasks.md | P@58
75-fast-saving/plan.md | P@71
75-fast-saving/tasks.md | RB@98
76-editing-together/plan.md | P@65
76-editing-together/tasks.md | RV@23
77-saving-holds-on-a-heavy-timeline/tasks.md | RB@5; RV@37
78-live-custom-element-editing/tasks.md | P@14
79-local-media-any-size/tasks.md | P@22
81-once-per-command/tasks.md | P@42
82-reuse-across-commands/tasks.md | P@20
83-execution-host-in-modules/tasks.md | P@18
84-living-planet-on-the-vision-page/inputs.md | P@51
85-one-place-to-measure/tasks.md | P@18
86-the-timeline-feels-fast/tasks.md | P@17
90-workflow-setup-exact-plan/tasks.md | P@27
91-agent-main-green/tasks.md | P@116
93-comfyui-desktop-and-existing-environments/tasks.md | P@29
94-dependable-environment-setup-and-recovery/tasks.md | P@33
95-composable-agentic-workspaces/inputs.md | P@77
96-astrid-marketing-organisation/inputs.md | P@42
97-extensible-project-templates/inputs.md | P@40
98-project-identity-and-vocabulary/inputs.md | P@43
~~~

The following occurrences target the immutable historical Dev contract at `257a80bab15f753f1164994ca024efd01a4205e0/agent/shared/run-contract.md`. PRESERVE those evaluated-source links, while separately updating a record's live operational reference only if its current custodian requires it:

~~~text
04-concurrent-edits/inputs.md:23,37; plan.md:41; tasks.md:81
09-install-and-update-confidence/inputs.md:48
29-update-and-release/tasks.md:138,343
30-update-everywhere/tasks.md:7
31-releases-from-astrid-dev/tasks.md:5
32-generation-placement-targets/tasks.md:33 (RB),72 (P)
38-one-process-identity/tasks.md:5
52-issue-intake/inputs.md:19 (RV),23 (WA); tasks.md:20
53-vision-aspirations/inputs.md:19 (RV),25 (WA); tasks.md:19
56-workflow-setup/tasks.md:43
75-fast-saving/plan.md:71; tasks.md:98
76-editing-together/plan.md:65; tasks.md:23
79-local-media-any-size/tasks.md:22
85-one-place-to-measure/tasks.md:18
90-workflow-setup-exact-plan/tasks.md:27
93-comfyui-desktop-and-existing-environments/tasks.md:29
94-dependable-environment-setup-and-recovery/tasks.md:33
~~~

### 10.7 Continuing lane briefs and release records

The complete eight-brief/17-link set below is a potential live consumer, not historical merely because its release number is old. At adoption, retain the actual continuing-lane authority, governing release and source identity, and obtain its custodian's approved window.

~~~text
releases/16/briefs/dependable.md | P@11,86; WA@77,97
releases/16/briefs/h3.md | P@11; CB@53; WA@100
releases/17/briefs/green.md | CB@45
releases/17/briefs/hardening.md | P@11; CB@40
releases/17/briefs/host.md | CB@46
releases/17/briefs/openshell.md | P@11,33
releases/17/briefs/saving.md | P@11; CB@42
releases/17/briefs/workspaces.md | P@11; WA@71
~~~

All 72 release-record files / 75 links are enumerated by exact filename expansion below. Brace/range notation denotes each named file, not a directory wildcard. Classification is U unless explicitly H.

| Paths | Occurrences / disposition |
| --- | --- |
| releases/12.md | CF@25, U |
| releases/12/fixes.md | CF@21, U |
| releases/15/packets/R15-P56-{01,02,03,04,05,06,07,08,09,10,11,12,13,16}.md | CM@4 in each, U |
| releases/15/packets/R15-P82-{01,02,03,04,05,06,07}.md | CM@4 in each, U |
| releases/15/packets/R15-P87-{01,02,03,04,05,06,07,08,09}.md | CM@4 in each, U |
| releases/15/packets/R15-P89-{02,03,04,05,06,07,08,09}.md | CM@4 in each, U |
| releases/15/run.md | CB@17,137,141,228, U |
| releases/16/evidence/scoping/dispatch-v2/context.md | P@75, H: exact Dev 2c362df89ac710f8eae10a2ced0e906a78790e07/skills/shared/run-contract.md; retain evidence target |
| releases/16/packets/R16-P91-{01,02,03,04,05,06,07,08,09,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30}.md | CM@4 in each, U |

A saved run or packet may be frozen proof even if it uses a relative URL. AD-1/AD-2 must choose preservation or a reviewed live-reference update, not fabricate current mode/provenance in a historical run. For current CB references, preserve named board/session/cursor values and liveness settings, not just the link.

### 10.8 Project-support records, packets and historical evidence

This is the complete 61-file/314-link support set. H marks historical evidence; U marks unresolved current custody. Abbreviated paths in a row inherit only the explicit plan prefix for that row.

| Exact paths | Occurrences / custody |
| --- | --- |
| plans/09-install-and-update-confidence/legacy-conversion/inputs.md | P@45, H; Dev d7666299d56dc502e06721b8263c6e2f5c594d14/skills/astrid-dev-shared/run-contract.md |
| plans/106-creative-foundation-investigation/investigation.md | P@126, U |
| plans/113-cloneable-workspace-template/evidence/r1-5-round8-receiving-disposition.md | WA@40, H |
| plans/117-workflow-cli/evidence/r1-10/synthesis-round-1.md | P@66, H |
| plans/118-recast-checklist/evidence/sense-check-1.md | RB@43, H |
| plans/20-zero-to-first-image/handoff.md | P@7, U |
| plans/34-real-gpu-proof/handoff.md | P@59, U |
| plans/39-green-mains/evidence/release-14-record/tasks.md | P@15,137, H |
| plans/71-gap-definition-reconciliation/evidence/rs1-exact-head-review-packet-2026-11-21.md | P@32, H; old mutable /blob/main/skills/shared/run-contract.md target is part of the historical packet, not evidence that the path still exists |
| plans/71-gap-definition-reconciliation/evidence/rs1-private-runtime-preflight-2026-11-21.md | RB@40; SS@40, H |
| plans/71-gap-definition-reconciliation/evidence/rs1-prospective-completion-reviewer-board-2026-11-21.md | RB@7; AP@7, H |
| plans/71-gap-definition-reconciliation/evidence/rs1-supplementary-unbound-assessments-2026-11-21.md | RV@3,36; RB@10,43; SS@43, H |
| plans/71-gap-definition-reconciliation/packets/P71-01.md | CM@4, U |
| plans/71-gap-definition-reconciliation/packets/P71-RV.md | RV@21, U |
| plans/71-gap-definition-reconciliation/run.md | CM@15; CB@42, U |
| plans/72-composable-project-delivery/packets/P72-{01,02}.md | CM@4 in each, U |
| plans/72-composable-project-delivery/packets/P72-RV.md | RV@21, U |
| plans/72-composable-project-delivery/run.md | CM@15; CB@42, U |
| plans/73-markdown-first-agent-skills/packets/P73-{01,02,03,04,05,06,07,INT,R1-1,R1-2,R1-3}.md | CM@4 in each, U |
| plans/73-markdown-first-agent-skills/packets/P73-RV.md | RV@21, U |
| plans/73-markdown-first-agent-skills/rs1-reviewer-assignment.md | P@7, U |
| plans/73-markdown-first-agent-skills/run.md | CM@24; CB@51, U |
| plans/77-saving-holds-on-a-heavy-timeline/handover.md | RB@22; CF@49, U |
| plans/84-living-planet-on-the-vision-page/chatgpt-orchestration.md | P@5, U |
| plans/95-composable-agentic-workspaces/evidence/guidance-split-map.md | 241 links, H; immutable Dev a9da325e274a70a249239d1f95913495797780ee/agent/shared/run-contract.md target throughout; preserve the complete original per-decision historical map rather than reinterpret its old line anchors |
| plans/95-composable-agentic-workspaces/evidence/parity/ot21b-d05-dispositions.md | Historical target line 50 at source line 22; target line 106 at source lines 25,33; H, fixed Dev 894c8aee3ba2219726f4d82ddb370a5322ed2938/agent/shared/run-contract.md |
| plans/95-composable-agentic-workspaces/packets/P95-{03,04,05,06,06b,07,08,09,10,11,12,13,14,15,16,17,18,19a,19b,19c,19d,PK}.md | CM@4 in each, U |
| plans/95-composable-agentic-workspaces/packets/P95-RV.md | RV@12, U |
| plans/95-composable-agentic-workspaces/run.md | CM@78, U |

The full [historical Plan95 split map](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/plans/95-composable-agentic-workspaces/evidence/guidance-split-map.md) retains all 241 occurrence-to-old-line details. It is intentionally excluded from the live-retarget operation, not omitted from the census. Its existence cannot stand in for the new §5 decision map or prove today's common/local parity.

### 10.9 Marketing's installed locators and local policy

At [Marketing c05b6c73](https://github.com/banodoco/astrid-marketing/tree/c05b6c73394e83f2993bcbc033a0951e8de84b35), there is no copied run-contract.md, operating-contract.md or settings.md anywhere in the complete source tree. No AGENTS.md is present. The two agent documents use installed-package locators rather than direct policy URLs/anchors.

| Exact source | Current reference / future disposition |
| --- | --- |
| agent/start.md:37 | Shared roles/workstreams/glossary/contract are installed Otto, linked to ../otto.toml for declaration |
| agent/start.md:40 | Dynamic Python PACKAGE_ROOT/guidance locator, not verified installation identity; F-3 supplies supported full read surface |
| agent/start.md:43 | Literal run-contract.md filename, roles/ path and local stand-up link; migrate to full effective guide/role selection after accepted released adoption |
| agent/start.md:49 | Plain-text read-shared-contract instruction, no URL or anchor; bind operating-contract front door |
| agent/start.md:51–56 | Local scope/owner-go/publication/contact/commits/proof/state rules; preserve Marketing authority boundaries and domain proof |
| agent/stand-up.md:8,11 | Dynamic installed stand-up.md file locator; no direct contract reference |
| agent/stand-up.md:14,16 | Read complete guide/linked guidance; stop if unreadable; reading grants no permission. Preserve these refusals |
| otto.toml:6–7 | Declares v0.3.0 / 2c444949cf8a691431345c2199ca7df08ca8b65c; no contract URL |

The contract target resolved from that declaration is [Otto tag guidance/run-contract.md](https://github.com/banodoco/otto/blob/2c444949cf8a691431345c2199ca7df08ca8b65c/guidance/run-contract.md). That URL is this inventory's evidence target, not text present in Marketing. Dynamic discovery does not prove what a particular machine installed. F-1 does not alter Marketing wrappers, policy, channel permissions or pin.

### 10.10 Migration completion conditions

Before F-6/AD-2 delete either old contract, their exact candidate must demonstrate: each current decision has one accepted home; every live caller resolves to the same decision; references retain required provenance/custody fields; role/generated search and published packages agree; explicit replacements cannot silently shadow; case IDs/coverage/hash changes and existing negative assertions have dispositions; historical receipts remain historical; and fresh actor/judge migration baselines have separately granted authority and recorded verdicts. Link existence alone proves none of the authority, semantic or behavior claims.

The inventory is bounded to the named snapshots, not a promise that later main has no additional caller. AD-1/AD-2 refresh live paths, open custody and changed source hashes at their actual migration candidate. That refresh is an adoption requirement, not a missing excuse to rewrite all frozen evidence or delay F-1's connector-only handoff.


## 11. F-1 handoff and explicit claims left

**Candidate outcome.** The inventory and proposed contract are ready for manager proof and the declared RS1 design decision. They define one provenance-bearing inherited/local reader, explicit replacements and stable publication identity, accepted operating-layer homes/metadata, source/tag/workspace differences, unsafe-collision/install cases, existing ownership, live-link dispositions and the RD-1/AD-1 interface obligations. This evidence author has not finalized an implementation API or exercised it.

| Acceptance item | F-1 evidence / disposition |
| --- | --- |
| Required connector capability | All three repositories read; Otto pull/push reported; task branch and evidence commits pushed with exact-parent, non-force leases |
| Exact source/tag/workspace inventory | §2, source/blob identities and later-delta note; no observation of local uncommitted state or runtime installation |
| Reproduce local-only seam | §3 source-derived exact commands and expected controls; manager must record actual final-head search/build outputs and exits |
| Compare Dev/Marketing and preserve local policy | §2.3–2.4, §4, §5.4 and §10.9 |
| Shared identity, collision and unsafe-install contract | §4 and §8; current oracles distinguished from future missing cases |
| Accepted decision-to-home mapping | §5–6; principles remain short; laws/settings/procedures/references have separate authoritative homes |
| Current PR/issue/Plan114/117 ownership | §7; no takeover, stale dependency revival, implementation fix or issue closure |
| Live-link-to-decision inventory | §10 exact core caller lines, context exceptions, non-inline/schema/case consumers, conservative live-custody records and preserved history |
| RD-1 before F-3/F-4 finalization | §9.1: RD-1 proposal accepted by F-1 author, relayed by manager and explicitly reconfirmed by RD-1 on #56; RS1-F1 semantic disposition accepted at #56/7367380761, while findings 2 and 4 and the implementation joins remain open |
| AD-1 consumer requirements | §9.1: incorporated, including unsupported-as-existing pin/copy gates and bounded starter candidates |
| Four actor/judge baseline verdicts | §9.2: NOT RUN — actor-run authority pending before migration |
| First handoff | Manager receipt #57/7362410632, five exits 0 on af62cc2b... only |
| Final candidate proof | Manager's own checkout must run §3 on the final pushed head; no final-head exits supplied by author |
| Review and integration | RS1 0/1 and R 0/1; manager owns proof/integration/task tick, orchestrator owns lane progress merge; no F-1 PR |

Remaining claims are explicit: final-head manager proof and measured local-only reproduction; RS1 decisions on the agreed F-1/RD-1 interfaces and incorporated AD-1 requirements; future implementation and installed/released parity; fresh adoption custody and any remaining U record dispositions; actor-run authority and actual baselines before migration; publication/pin/live-work permission at the owning future gates. None is silently asserted complete by this evidence commit.

Only this evidence file and the project's inputs.md are changed. No implementation, source guidance, task queue, other project, consumer pin, tag, publication setting, paid/live work, actor or judge scenario was changed or run. The author stops at READY-PROOF.
