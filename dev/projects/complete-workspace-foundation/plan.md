# Complete the inherited workspace foundation

**Project:** Complete the inherited workspace foundation

**Goal:** A workspace created or upgraded with Otto can use the common roles, workstreams, skills, session-start conventions, setup and project templates from its pinned Otto version without copying Astrid-dev or writing local Python.

**Status:** queued

**Owner:** POM; manager slot `otto-foundation-manager` (launch pending)

**Estimate:** Pending exact inventory and independent critique; aim for small separately provable tasks.

**Waiting on:** [Lane launch preflight](../../releases/workspace-delivery/briefs/workspace-delivery.md#launch-preflight), F-1 and RS1 contract decisions; coordinate Astrid-dev Plans 114 and 117. Otto PR #53 is already merged.

## Outcome and scope

Make the existing workspace foundation genuinely transferable. One canonical versioned home for common guidance and behavior in Otto; a workspace adds its own context, procedures and explicit local policy, not another copy of Otto. Otto's own nested development workspace is the first acceptance consumer; Astrid-dev and Astrid Marketing are contrasting controls.

- **Agent guidance is one system:** roles are continuing responsibilities, workstreams are triggered procedures, and skills are the opt-in publication of either or of other suitable documents. Use the existing document reader, discovery and skill tooling. A fresh workspace can list, search, read, build and, with permission, install inherited and local guidance. Preserve authoritative identity, source/version provenance, role ownership, independent publication flags, valid references and installer ownership. Explicit local replacements are visible and tested; ambiguous collisions refuse. No shadowing by accidental filename, copied guidance trees, or compatibility shims.
- **Operating layer:** common guidance takes the [operating-layer shape](evidence/operating-layer.md). The run contract becomes a short operating contract: which source wins, the laws and who decides what. Tunable values go to an anchored settings page; triggered procedures go to workstreams under declared parents; references sit beside their owners. Roles carry generated sections for their workstreams, the clauses that bind them and the settings they use. One selector serves role pages and `otto workstreams`. Checks reject unknown roles, broken parents and anchors, and stale sections. No redirect, stub or copied rule survives the move.
- **Session startup and shared conventions:** extract the common parts of starting and replacing a session, preparing its brief, verifying the owner decision and limits, routing it to its role and task, establishing the board, first STATUS and handoff, check-ins and escalation. Reuse the shared run contract and board format; reconcile old conflicting guidance instead of copying Astrid-specific release rules. A connector-only ChatGPT worker is not told to run local commands it cannot run; a proof owner is named. Never infer permission from a skill, an issue or a launch line.
- **Workspace setup:** a fresh install and existing workspace upgrade expose the common foundation. Make root and nested workspace setup work, including a verified release pin, setup/check instructions, explicit owner/intake, safe build/install and CI wiring at the actual repository root. Support adoption without overwriting existing files. Distinguish release pin identity from an unverified development wheel.
- **Everything generic, on by default:** whatever astrid-dev has proved and that any workspace could use is available from Otto, and `otto new` includes it by default. A workspace may switch a part off in configuration, but never copies it. The first example is the vision structure: a vision built from pillars and driving principles, each a page with a statement, explanation and aspirations; gaps linked to the pillar they block; and a generated vision summary. Astrid's public website feed stays local to Astrid. AD-1's inventory names the other candidates (owner, 2 December 2026).
- **Project templates:** make the packaged standard and loop project templates discoverable and usable from a workspace, with their workstream, required documents and checks consistent with the installed version. Audit Astrid-dev's speed and sweep templates for genuinely generic parts; add optional built-ins only where a common outcome and proof justify them. New projects use the current selected template; existing authored projects and historical evidence are not silently rewritten. No local template copy is the canonical common source.
- **Proof:** extend Otto's existing deterministic tests, clean-wheel and upgrade controls and agent-test runner as needed for this specific foundation. Do not start a second test project or test framework.

Out of scope: broader state-machine/authority engine, new model-execution service, universal declarative validation overhaul, arbitrary marketing template formats, product/release-specific procedures, and change-aware CI selection. The latter already has its own [project](../change-aware-validation/plan.md). No paid/GPU runs, tag movement, product changes or branch-protection changes.

## Existing work and decision

[Plan 113](https://github.com/banodoco/astrid-dev/blob/main/plans/113-cloneable-workspace-template/plan.md) delivered the starter and common agent-test runner, but its first-hour proof did not require inherited role/workstream discovery and publication. Otto's dev workspace was created by `otto new dev`, not by cloning Astrid-dev ([creation commit](https://github.com/banodoco/otto/commit/062b4a6ee2418acf857c4093618a78cd730ef9de)). Its v0.3.0 pin contains shared guidance; its local agent tree contains no role definitions or discoverable workstreams. The local-only resolver is the missing seam, not a bad tag. [PR #53](https://github.com/banodoco/otto/pull/53) merged common generated navigation as `e19b0857c89daa8685c691d54934dd97de8991c4`; consume its implementation and tests rather than implement a second index.

The owner requested the foundation in Otto itself, including roles, skills, workstreams, session startup, setup and templates. [inputs.md](inputs.md) records exact sources, scope boundaries and the pending design choices. Prefer one common implementation over a copy or independent Astrid-dev implementation.

### Organisational-learning evidence

[Continuous organisational learning](../../gaps/continuous-organisational-learning.md), its [source audit](../../gaps/evidence/continuous-organisational-learning.md) and [issue #113](https://github.com/banodoco/otto/issues/113) distinguish reusable procedural knowledge from technical gaps. [#65](https://github.com/banodoco/otto/issues/65) already identified common procedures for extraction; compare its inventory with actual accepted Foundation guidance and dispositions. The richer gap template is not proof that the gap lifecycle is operational. This is a witness for existing commitments, not a late scope change: record covered/deferred/residual items and route any additional work through the owner. Do not widen active cards or review allowances.

## Sequence and readiness

Inventory and resolve the shared guidance identity contract first, with release/lane delivery RD-1 supplying its required context and setup/template interfaces before F-3/F-4 are finalized. The setup and template work can proceed on disjoint surfaces once the common interface is agreed; build on merged PR #53 and coordinate with Plans 114 and 117 before touching consumer pins or wrappers. The [workspace delivery lane](../../releases/workspace-delivery/briefs/workspace-delivery.md) coordinates the four projects and their shared-file reservations. Reuse existing runner and validation work. Run the clean-wheel and existing-workspace upgrade proof before proposing a release. See [tasks.md](tasks.md). Foundation F-5/R retain their own clean-wheel/upgrade/first-handoff acceptance; [release/lane delivery](../release-lane-delivery/plan.md) owns the full hierarchy and RD-7 owns actual final re-import and Astrid bootstrap retirement. Foundation closure does not depend on that later cutover. This planning record does not start implementation or authorize a tag.

## Interfaces and handoff

Consumes Otto's packaged guidance, canonical agent-document reader, skill builder/installer, role-aware workstream search, existing views, starter, template manifests, board/parser and agent-test runner. Produces a consistent inherited/local inventory and usable packaged guidance and templates through the Otto interface; local adapters are unnecessary for these common functions. Name the exact candidate and release identities and prove both source and installed distribution behavior.

Otto owns implementation and common proof. Otto dev consumes the candidate as its own workspace; Dev and Marketing adoption use a coordinated pin upgrade, with local-only rules preserved. A change to Otto's common guidance reaches consumers through a pin bump, not a re-copy of their project records or agents.

## Completion

- Clean wheel outside the source checkout: create a root workspace and a nested workspace, resolve all four default roles, find shared and local procedures with role filtering, read full guidance, build/check skills, dry-run and test authorized installation in a scratch destination, and verify exact provenance. Reject missing guidance, ambiguous identity and foreign package replacement.
- A fresh agent can use the actual packaged guidance to start a project, prepare a bounded worker handoff, handle absent authorization or an unavailable host capability, receive evidence and route the result. Prove refusal and replacement paths as well as success; cold-read evidence is not live execution proof.
- Start valid standard and loop projects with all required files and focused checks; reject a missing required file or invalid template selection. Any additional generic template has its own discriminating proof.
- Upgrade a populated workspace to the exact candidate without recreating it; common guidance and template selection update, local authored bytes and historical records remain intact, generated output converges, and existing installations are protected. A changed common input is visible to the relevant proof rather than reporting stale evidence as current.
- `guidance/run-contract.md` no longer exists in the candidate, and nothing in candidate guidance, the starter or the docs links to it. Otto dev's own pointer changes at RD-7 adoption. A fresh actor finds the right rule from its role page, for at least the Lead check-in, worker hand-off, owner-go refusal and review-stop cases, from the installed wheel.
- Otto dev, a Dev-shaped fixture and a Marketing-shaped fixture use the same common implementation with different vocabulary. Existing applicable deterministic tests, clean-wheel and upgrade controls pass; record actual behavioral evidence and limits separately. No dependency on an Astrid-dev checkout or uncoordinated consumer migration.
