# Interoperable packs and Semantic PRs

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-interoperable-packs; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Extend an organisation with packs](../../releases/extensions.md) (active) → [Pack integration](../../releases/extensions/briefs/pack-integration.md) (active)
<!-- block:delivery-links:end -->

**Formal contract:** [contract.md](contract.md) — the `pack.toml` v1 schema, `[[packs]]` selection, the three decisions (install, select, execute), the `.otto/` tracked-versus-gitignored split, version-stamped overrides, the tracked provenance shards, the provider and adapt protocols, Facts v1 and intent spans, the declared ordered extension point, and the thin `Inventory` protocol with its fixture contract, fixed at `PK-1` and gated by `RS1`. This plan cites that contract; it does not restate it.

**Declarative contribution shapes (Stream B).** A pack may declaratively contribute **role vocabulary, line names, message types (existing `@body-fields` grammar) and suggested intake labels** — **shapes only**. It may **not** carry concrete live assignments, authority, executable behaviour or wake ownership, and a name collision is a **refusal**. The shapes are resolved by the composed readers (`PK-5b`), which never grant a permission from vocabulary alone.

**Project:** Interoperable packs and Semantic PRs

**Goal:** A team can start from a versioned template, select packs, edit its workspace by hand and keep its work through upgrades. Prove this in Otto Dev and Astrid Dev with independent pins, offline checks and reversible changes.

**Status:** active

**Owner:** otto-lead through the `pack-integration` lane

**Estimate:** Size the remaining Stage B changes by the independent proofs in the [task table](tasks.md). Start from shipped code and close each gap with the smallest change that passes its installed test.

**Waiting on:** [PK-0](https://github.com/banodoco/otto/pull/883) waits for T1-SW publication. Astrid controls PK-16 adoption. Neither decision blocks Otto-side corrections, the reconciliation procedure or disposable rehearsals. Final review needs both real workspaces. [SW-11](../software-development-template/tasks.md) remains with the next named project.

**Release:** [Extensions · Pack integration](../../releases/extensions/briefs/pack-integration.md). [Stage A passed](https://github.com/banodoco/otto/issues/863#issuecomment-8140069444). Preserve that decision and the [PK-15 acceptance](https://github.com/banodoco/otto/issues/863#issuecomment-8158331523). The [29 December amendment](inputs.md#workspace-upgrades-and-manual-edits) extends Stage B. Use [Reconcile a workspace](reconcile-workspace.md) now for manual review.

## Stages

Two stages keep a promised operation from outrunning the machinery that makes it safe:

| Stage | Covers | Closes with |
| --- | --- | --- |
| **Stage A — compose, trust, tools, accounting** | `PK-0`…`PK-8` (with `PK-4a` selection, the two `PK-5` halves, and the **generic transactional `PK-4b-core`** built on `P2`'s commit boundary), the composition joins `PK-9a`, `PK-9b`, `PK-10`, `PK-11a`, `PK-11b`, the `PK-13a` rows (`manage-packs`, `author-pack`) and the `PK-17` Accountant fixture | `PK-17` on fixtures plus the independent **`RA`** review |
| **Stage B — adoption and upgrades** | Semantic PRs, reversible removal, Desloppify, RT1 and PK-15, followed by the concurrent corrections and proofs in PK-19 through PK-28 and PK-16. PK-18 remains a separate proposal. | Independent `R` after the two current consumer proofs and `RA`. |

Stage A ships **no destructive production path** before `PK-4b-core` exists, and a pack that needs Semantic adaptation is **refused** until Stage B supplies `PK-4b-semantic`.

## Outcome and scope

Seventeen end states define done.

1. **A consumer controls uptake.** A wheel follows its Otto pin. A Git pack pins its own commit and verified tree. A local pack and ordinary workspace files remain with the team. Each update previews the resulting changes. Only the accepting workspace advances.
2. **Available is not active.** Vendoring a pack activates no tool, check, transition, skill or pass until the workspace names it in `[[packs]].select`; there are no wildcards and no implicit dependency activation.
3. **The runtime is deterministic and offline.** `otto check`, `otto views generate`, `otto skills build`, `otto transition` and `otto tool` make zero LLM calls and zero network fetches in CI; pack bytes are vendored and verified, and no downstream reader re-enters composition.
4. **A pack ships runnable tools — and execution is a third decision, not a consequence of the first two.** `otto tool <name>` runs an isolated, commit-pinned CLI out of process behind a trusted executable record read only from the trusted ref, and refuses to spawn anything that record does not approve. **A wheel pin is never implicit execution authority:** installation authenticates bytes, selection activates data, and execution requires an **explicit named authority with verified bytes for every origin (`wheel`, `git`, `local`)** — `otto/bootstrap/` wires and never grants. `D-1`'s trusted-ref grant protocol is preserved for external tools, and its verification machinery is shared with [`standing-permissions`](../standing-permissions/plan.md) where compatible **without merging their authority domains**.
5. **A pack ships perspective, not forks.** A Semantic PR carries textual conditionals, so one pack adapts the same workspace differently for an Astrid multi-role monorepo, OttoDev or a solo Lean repo, and records the difference as an owned span rather than a copied file.
6. **Adaptation is a computed queue, not a tracker.** A pass is due exactly when the facts the trusted tree produces differ from the facts recorded for it, ordered deterministically by trigger class, pack and pass, and recomputed from the tree rather than kept in a second ledger.
7. **Every adaptation PR proves its own scope.** An Otto-generated, byte-checked `<!-- otto-facts:start -->` block lists the upstream diff, every changed target and every stale target left unchanged, and the independent [`review`](../../../guidance/workstreams/review.md) route signs off on the chunk digest and the Facts digest.
8. **Nothing collides.** The composed inventory sorts by `(kind, id)`, so declaration order is irrelevant, and every public-name collision across Otto, packs and the workspace is refused before any write.
9. **Removal is as clean as addition.** `otto packs remove` deactivates first, unwinds every pass, keeps vendored bytes present so link checks stay green until the last provenance shard is empty, and only then deletes the vendor tree — deselect, regenerate and delete in one reviewed commit over `PK-4b-core`'s transactional boundary, with `PK-4b-semantic` refusing to release any span that is not yet unwound.
10. **No release ships stale.** `packs-adapted` refuses `freeze` while any selected pass is due, retiring or held, and the release Qualification table names exactly which packs were adapted for that release.
11. **A pack declares where it applies, and what it needs.** `pack.toml` carries `applies_to = "*"` for a universal pack any organisation template may host, or `applies_to = ["software", ...]` for a template-scoped pack, plus `requires.capabilities = ["releases", "checks", "boards"]` and `requires.packs = ["delivery"]`; a universal pack fails closed on a capability its host template does not provide rather than naming templates, and a missing or version-incompatible pack is refused by name and **never auto-activated**. **`applies_to` is retained as declarative eligibility, distinct from capabilities**, so invariant 7 of the [philosophy](../../technical-philosophy.md#4-nine-falsifiable-sense-check-invariants) is preserved rather than weakened.
12. **A pack can add an organisational capability.** Accounting must add a role, extend an existing role’s check-in, expose a tool and a check, and contribute scheduled work as one reversible adoption. Prove this in PK-17 before publication.
13. **Any pack can ship workspace templates.** A template proposes selections plus starter values. The same readers handle wheel, Git and local origins. Ship `software` inside Otto’s `delivery` pack. Prove a second template from an independent source without changing Core. Preserve [version and compatibility rules](contract.md#11-templates-are-named-pack-selections-plus-starter-values).
14. **A pack asks; the workspace answers.** A pack declares `[[bindings]]` — a question id, the LLM instructions, an answer schema and a proof obligation — and the workspace's tracked answers live in `bindings/<pack>/`. Changing a fact re-opens only the bindings that relied on it, and neither a pack upgrade nor a new starter file overwrites an answer.
15. **The whole stack upgrades as one recomposition.** One pin change previews the composed result: the base pack arrives with the Otto version, a stacked pack moves by its own commit, and the workspace layer is reapplied unchanged. Local bytes survive, only the bindings whose inputs changed become due, and a fresh clone of the upgraded workspace composes the same result. `PK-17` proves this on fixtures and `PK-16` in the real witness.

16. **The team controls reconciliation.** Retain connected updates, opt-in assisted rebase and explicit detachment. A connected workspace can edit ordinary files and reconcile by hand, even without optional packs.
17. **Each adopter can explain the result.** Show the source and local edit location, the effective change, new duties or privileges, and decisions still open. Prove that the running role follows the accepted instruction and a different workspace can defer it.

## Accounting as a required pack example

Use [cost accounting](../cost-accounting/accountant.md) alongside Desloppify and GPU qualification. Include this case when PK-1 defines the contract. A Hub selects the Accountant role, its investigation procedure, an offline reconciliation command and freshness check, a Chairman review step and daily and weekly check-ins. Give the Chairman step a stable owner and a removable span. A participating project can emit receipts without scheduling another portfolio Accountant.

Declare schedule identity, responsible role, procedure, period, time zone and required host capabilities. The existing [host planner](../../../otto/hosts/schedule.py) accepts hourly slots only. PK-17 must prove a daily and weekly due rule against authorized host wakes or extend the generic planner with equivalent validation. Never silently substitute hourly work. Bind the host separately. A pin, adaptation, preview or CI check cannot grant billing access or install a timer.

Use a synthetic Hub with two projects. Adding the pack without selection changes nothing. Selecting it must produce one role, one Chairman step and one obligation per due period. Reject missing capabilities, name collisions, absent role bindings and duplicate schedule identities. Test repeat wakes, missed periods and a pin upgrade. Deselecting stops future obligations, removes only owned changes and retains evidence and open investigations. The [collector](../cost-accounting/tools/README.md) supplies the example shape. Use fixtures throughout, with no dependency on live collection or CA-9 completion.

Boundaries: no registry, no outside download and no wildcard selection; commits only, never rebase or force-push; no second release engine; and Astrid's runtime creative plugin stays a separate concept (`product pack`). **`PK-2` is rebaselined against the merged `P1` and template work** — repairs already satisfied are pruned, while `PK-9b`, `PK-11a`/`PK-11b`, `PK-12` and the overlapping-pack witnesses are retained — so no card is patched around. **Rebaseline outcome** ([PR #944](https://github.com/banodoco/otto/pull/944)): the duplicate-`relation_kinds` refusal, the anchor-keyed heading digests and the structural TOML editor for `[[packs]]` are **pruned** — already merged by `OT-8` and #893 — and the editor's value vocabulary is **retained and fixed** so it reaches the `repo`/`vendor` values `PK-4a` (#908) put in the live `[[packs]]` schema; `PK-9b`, `PK-11a`/`PK-11b`, `PK-12` and the overlapping-pack witnesses stay with their own cards.

## Presenter recording pilot

[PK-18](tasks.md#proposed-pilot-pk-18) asks whether one optional pack can take an author from a script to an editor-ready recording in two different workspaces. One read feeds two edits. A pickup can replace a line in just one edit. The [pilot and failure cases](presenter-recording.md) test where the reusable workflow ends and the host's files, tools and permissions begin.

The pilot is outside the release gates. Accounting remains the Stage A proof and Desloppify remains the default example. The [existing completion criteria](#completion) and current assignments stand.

## The stack: base pack, stacked packs and the workspace

Keep one composition path, `Core → selected packs → workspace`. Core supplies identity, integrity, conflict detection, deterministic reads, transactions and permission enforcement. Engineering defaults belong in delivery. Optional capabilities use the same manifest, role, workstream, check and tool formats regardless of which template first suggested them.

| What changes | Where to edit | How a consumer takes the change |
| --- | --- | --- |
| Starting choices and seed content | The template contribution of its publishing pack | A new workspace accepts a preset. Existing teams compare new suggestions explicitly. |
| A routine every software team needs | Shared guidance or the delivery pack | Upgrade the pinned source. Keep a required behaviour test in the source. |
| An independently useful method | Its pack, initially local if convenient | Take its selected contributions at a reviewed revision. Optional removal preserves evidence. |
| A team's focus, answers, scripts or exception | Ordinary workspace files, settings, bindings, additions or replacements | Edit locally. Keep a proving example. Propose a generalisation only if it helps others. |

No dedicated template repository, wrapper pack or per-workstream manifest is required. Separate publication makes sense for an independently maintained capability. A workspace can start bare. A software team can keep the same template and change optional selections later.

### Packs own the questions; workspaces own the answers

A pack ships reusable behaviour **and the questions only the workspace can answer**. Declarative `[[bindings]]` in `pack.toml`:

```toml
[[bindings]]
id = "cost-drivers"
instructions = "adapt/find-cost-drivers.md"
schema = "schemas/drivers.json"
proof = "reconciles-to-source"
```

The workspace holds the answers in `bindings/<pack>/` — tracked, authored and never overwritten by a pack upgrade. `astrid-dev` answers *GPU-hour by job, reconciled against provider invoices*; `astrid-marketing` answers *payment by creator or campaign, reconciled against ad invoices and payouts*. The same pack, two true answers, and neither is a fork of the pack.

Deterministic apply covers what a declaration can express; a binding covers what it cannot, by giving an LLM a question, the instructions to answer it, an answer schema and a proof obligation. This is **Stage A machinery** — binding files, input-change detection, tracked provenance and their review — because the real Accountant pack must bind its questions before Stage B exists. Only rewriting existing prose (`PK-12` and `PK-4b-semantic`) waits for Stage B.

*Packs own reusable behaviour and the questions; workspaces own the answers and exceptions; upgrades recompose the former and revisit only the answers whose inputs changed.*

## Staying connected, forking or rebasing

Start with [Reconcile a workspace](reconcile-workspace.md). The common case is a direct local edit. A team can take an upstream fix, keep its own instruction, merge both by hand or defer. Compare effective behaviour as well as file differences. Show changed upstream sections even behind a local replacement. Keep the existing source available until the team accepts the replacement.

- **Connected.** Pin the chosen sources. Inherit unchanged defaults by reference, preserve editable starter records, settings, overlays, scripts and local tests. A user who edits a workstream does not have to package the edit.
- **Optional assisted rebase.** [Rebase a pack](../../../guidance/workstreams/rebase-pack.md) uses the same old source, new source and local intent. Automate the two diffs and suggest take, keep or merge. Require an explicit decision on collisions. The existing guide covers overrides and local packs. Extend assistance to ordinary files with the same manual decisions, even without a local pack. Use the existing Facts, provenance and transaction protocol only for pack-owned prose. Advance stamps only after the accepted result is verified.
- **Detached.** The queued [independent template path](../independent-organisation-templates/plan.md) describes a deliberate fork. Preserve origin as history. An ordinary edit or delayed update never opts a team into detachment.

**Operational compatibility.** The current `[organisation]` reader supplies live defaults, inherited guidance and replacement rules. Preserve those behaviours and the old digest while resolving it with explicit `[[packs]]`. Refuse disagreements. Retire duplicated author input only after equivalence on existing workspaces. Never silently replace a divergent local copy of a pipeline or transition. Recover the old base, compare the effective guards and reconcile the difference before reconnecting a copied default.

## Existing work and decision

Packs compose on the selection and manifest model that [#134 organisation templates](../organisation-templates/plan.md#outcome-and-scope) and [#135 software development template](../software-development-template/plan.md) establish, and reuse the declared command and shape primitives of [declared transitions](../declared-transitions/plan.md) and [declared workspace shapes](../declared-workspace-shapes/plan.md). The release train and its Qualification table ([`templates/delivery/release.md`](../../../templates/delivery/release.md)) already carry the gate seam the release bridge needs, and [multi-repo delivery](../multi-repo-delivery/plan.md) (MR-4) owns the real default gate providers. The single author composer extends Otto's current two-root readers in [`otto/templates.py`](../../../otto/templates.py), [`otto/config.py`](../../../otto/config.py) and [`otto/checks.py`](../../../otto/checks.py) rather than adding a parallel loader.

The owner's four decisions of 18 December 2026 (glossary `PK-0`, tool trust `D-1`, release bridge `MR-4`, default example pack `D-2`) and the independent challenge record are in [planning evidence](inputs.md#planning-evidence) and [owner decisions](inputs.md#owner-decisions). The approach keeps one mechanism for three layers and refuses any new mandatory core role, per [#108 composability](https://github.com/banodoco/otto/issues/108).

**Three plug-in buckets.** Every pack asset belongs to one of three buckets, ordered from cheapest to most flexible:

| Bucket | Publishes | Applies |
| --- | --- | --- |
| Programmatic (`otto/`) | `otto/pack_manifest.py` (manifest, digest, trust) and `otto/tool_runner.py` (the out-of-process adapter: `run_tool`, `provider_call`, `assert_backend`), `otto/inventory.py` (one order-independent N-origin composer), `otto/adaptations.py` (sharded ledger, packet, Facts, record) and the `otto packs` and `otto tool` commands and `otto.adaptations.record` API. **`otto/packs.py` is split rather than parked beside `otto/packs/`**, which is reserved strictly for pack content, and every shared file has exactly one landing holder (`config.py`, `templates.py`, `checks.py`, `cli.py`, `declarations.py`, `dispatch_queues.py` — see [tasks.md](tasks.md)). | Deterministic, in-process, zero LLM and zero network at read time. |
| Data (`otto.toml`, `pack.toml`, `.otto/`) | One closed `[[packs]]` key, the versioned `pack.toml` v1 schema (`applies_to`, `requires.capabilities`, `requires.packs`, `[[bindings]]`), the tracked authored config under `.otto/` (`.otto/branch-policy.toml`, `.otto/trust.toml`) and the **tracked, lossless provenance** under `.otto/provenance/`; the only gitignored runtime state is the deterministically reconstructible snapshot cache under `.otto/state/snapshots/`. There is no second `.otto/packs.toml` — the `[[packs]]` selection in `otto.toml` is its one home. | Deterministic merge with loud structured refusals on unknown or colliding keys. |
| Semantic (`semantic-prs/<id>.md`) | Versioned Semantic PRs with typed-fact textual conditionals, owned `intent` spans and per-format target adapters. | Reviewed commits produced once at write time, then proven by Otto's mechanical checks. |

**Native integration, no new core role.** Existing roles absorb the pack duties: the Lead/Owner approves trust grants and pin bumps; the Orchestrator owns the generic **`obligation`** primitive — id, role binding, due rule and clear condition — that `adaptation-due` and the Desloppify sweep raise; the Manager and Worker execute passes; and an independent [`review`](../../../guidance/workstreams/review.md) route signs off. Packs **declare** obligations only: comms owns line and session resolution, the runtime owns wakes and leases, and no pack adds a queue or a scheduler. Four native workstreams carry the procedure: `manage-packs` and `author-pack` (`PK-13a`, Stage A) and `adapt-pack` and `rebase-pack` (`PK-13b`, Stage B). Targeted updates land in [`building-on-otto.md`](../../../guidance/workstreams/building-on-otto.md) (the Core → Packs → Workspace layer rule; a template is a named pack selection plus starter values), [`stand-up.md`](../../../guidance/stand-up.md) (optional pack selection including `packs/desloppify/`) and [`release-qualification.md`](../../../guidance/workstreams/release-qualification.md) (the `packs-adapted` gate). One revision- and policy-bound evidence snapshot feeds the registered scorecard (objective/floor/delta, open T4 IDs, review freshness and proof links), the Now region and the lead digest. No read spawns the scanner: `query.json` narrative, reminders and `next_command` are ignored. Untriaged in-scope findings or a due wide comparison raise exactly one generic `obligation` per project to the Orchestrator, and it clears only once they are triaged and the comparison is current; missing or stale evidence is visible, never a clean result.

**Robustness repairs.** The independent review found the first draft dependency-unsound; these repairs are now part of the contract. The ledger is content-addressed under `.otto/state/snapshots/` as a **disposable cache** — only deterministically reconstructible snapshots live there — while the **lossless historical material** replay needs is **tracked** at `.otto/provenance/<pack>/<semantic>.toml`, so a pass is provable after a squash, a depth-one fork checkout or a missing `--previous-package`, and a missing shard is a named integrity failure rather than an empty diff. Every accepted transition binds to the trusted **prior** state, the **target revision** and an **independent approval**; hashing proves bytes, never authorship, so a forged-but-rehashed shard, an overlapping edit to the same owned span, missing history and concurrent disjoint PRs are refused or reconciled explicitly, never merely left to Git. `due` is a closed per-pass state machine over `selected`, `retiring`, `applied`, `declined` and `superseded`, so a zero-edit result, a decline and a self-triggering pass are all representable. Ownership is one lossless map keyed by pack, pass, branch, iteration key and occurrence, with before/after bytes for rewrites, rather than whole-file hashes. Comment markers are not the mutation format: each file format gets a target adapter with an explicit grammar, and structured formats use a sidecar ownership record. Core owns a retirement record, so a pack cannot disappear from release enforcement before its unwind finishes. Executable trust is a ref-only `.otto/trust.toml` plus an isolated, verified offline tool bundle, not `uvx --isolated`. The flagship gate scores the mechanical `objective_score` ratchet on PRs and reads open T4 identities from `show --output`; Otto alone dispatches blind `investigation_batches` through governed routes outside deterministic reads and CI: one complete validated import binds to the packet digest, source revision and independent assignment, and stale, partial, duplicate or self-authored results are refused. The pack disables `review --run-batches`, `--external-start` and external submission; subjective results are evidence, never an Otto verdict or an extra review round, and only Otto `review-start`/`review-verdict` govern candidate rounds, independence and allowance. Release integration bridges the delivery `Milestone` table and the `release_train` `gates=` override instead of joining two unrelated systems.

**Guarded finding intake.** Desloppify supplies detector facts, scores and blind packet content only. A selected pack reader normalizes pinned structured output into read-only finding records, and only a guarded Otto intake transition admits findings to the six-column `tasks.md` table. Bind the full source identity, namespaced by repository and detector, to a stable Otto task ID on the card or its linked evidence, preserving scope, dependencies, route, human edits, claims and proof on replay. Refuse ambiguous matches and re-triage recurrence against the original card; a missing finding never ticks a card. `otto task queue` alone dispatches: engine `plan`, `next`, `plan.json`, triage and commit tracking neither order work nor post progress.

## Pack targeting and the `.otto/` namespace

Check template eligibility (`applies_to`) and host capabilities (`requires.capabilities`) separately. Neither grants execution. A template is a named selection and starter values supplied by a pack. Use `[organisation]` with `name = "software"`, its version and digest, and resolve it against the accepted delivery selection.

| Declaration | Form | Meaning |
| --- | --- | --- |
| `applies_to` | `"*"` | A universal pack (`desloppify`, `hivemind`, `gpu-qualification`) may be hosted by any organisation template — `projects`, `software`, `hub` or `marketing`. |
| `applies_to` | `["software", ...]` | A template-scoped pack (for example `astrid`) is selectable only in the organisation templates it names. |
| `requires.capabilities` | `["releases", "checks", "boards"]` | The host-template capabilities the pack needs — release records and gates, the check registry and declared boards. A universal pack fails closed on a capability its host does not provide rather than naming a template. |
| `requires.packs` | `["delivery"]` | The **versioned packs** this pack needs. They are resolved and checked, and a missing or incompatible one is a named refusal — never auto-activated as a side effect of selection. |

Validate `applies_to` against the host template, `requires.capabilities` against what that template provides and `requires.packs` against the packs actually selected. Refuse missing capabilities or packs by name at selection time. The vocabulary is closed and kept separate from `RUNTIME_CAPABILITIES` in [`otto/config.py`](../../../otto/config.py), which describe a host rather than a template.

`.otto/` is one namespace with a tracked-versus-gitignored split, reserved in [`otto/config.py`](../../../otto/config.py)'s `RESERVED_NAMESPACE` so no record kind or declared path may claim it:

| Path | State | Home |
| --- | --- | --- |
| `.otto/branch-policy.toml` | tracked, authored | The existing branch policy ([`otto/policies.py`](../../../otto/policies.py)). |
| `.otto/trust.toml` | tracked, authored, ref-only | The tool trust grant, read only from the immutable Git OID. |
| `.otto/packs/<name>/` | tracked, authored | The vendored `git` pack bytes (`sha256`-verified) and the workspace's own `local` pack, which composes last and replaces only through a declared override. |
| `.otto/overrides/<pack>.toml` | tracked, authored | Explicit overrides, each naming its target and the version it was written against; an incompatible target is a reviewable conflict, never a silent win. |
| `bindings/<pack>/` | tracked, authored | The workspace's answers to a pack's binding questions, plus any custom collector the answer needs (which still requires its own execution grant). |
| `.otto/state/snapshots/` | gitignored, runtime | Content-addressed ledger snapshots. |
| `.otto/provenance/` | tracked, authored | The lossless per-pass provenance shards (`<pack>/<semantic>.toml`) replay needs, including the fact values they bind to and the inputs each binding relied on. |

## Sequence and readiness

The [shared template landed in both workspaces](https://github.com/banodoco/otto/issues/135#issuecomment-8187853832). Composition, the P2 transaction boundary, both adaptation stages and the first adoption are available. Reuse them. The [lane's gate correction](https://github.com/banodoco/otto/issues/863#issuecomment-8168347202) supersedes the earlier P2 wait. Coordinate shared files with [P3](../p3-strata-cli-and-pack-composition/plan.md) while its dependency cleanup continues.

Use the [remaining critical path](tasks.md#task-table). Prove the same result from the command line, installed readers, rolling pin PR, local scripts and an offline clone. Report any failure reproduced on an actual release candidate to its release Lead with the violated promise and a failing example. Keep the software publication decision independent of the Astrid trial. An approved update can change behaviour without changing who may dispatch, publish or spend.

### First-class consumers

- **Otto Dev.** Use the same software choice as a fresh team. Keep release qualification for installed wheels, acknowledgement rules, host limits, protected paths and the nine Desloppify contributions plus their active `deslop-policy` binding, answer and review history. Check the local pack against its source and state who updates it. Preserve baseline evidence and link the existing independent verdict. Use the [source rehearsal](../../../scripts/ci_dev_workspace.py) and the fallback pin separately. T1-SW and the authorised SW-8 switch remain on the [software release track](../../releases/organisations.md#timeline).
- **Astrid Dev.** Extend the [SW-9 acceptance and rollback matrix](https://github.com/banodoco/astrid-dev/blob/main/env/software-adoption.md) at the actual installed pin. Keep numbered plans, release carry, provider and product gates, pending work, custody and review history. Test the real wrapper, skill and command paths. Do not mix the transition directory with the thirteen legacy registrations or switch live writers here. Keep [dispatch adoption](../astrid-dev-adoption/plan.md) with its receiving owners.
- **Both.** Account for all thirteen inherited targets in the [Otto](../../overlays/README.md) and [Astrid](https://github.com/banodoco/astrid-dev/blob/main/overlays/README.md) inventories. Also check local scripts, copies, data, tests and entry points outside that list. Keep a replacement until the narrower form reproduces its intended result. Demonstrate a normal local edit, a shared fix, an optional addition, a deferred update and rollback at separate pins. Record the resulting PRs, installed identities and proof of first use. Neither workspace dictates the other's release date.

Five split choke points keep pack work out of unrelated feature PRs:

| Failure mode | Choke point | Surface | Behaviour |
| --- | --- | --- | --- |
| Forgotten | `adaptation-due` obligation | `otto packs status` and the `block:packs` Now region | Routes one owner with a due clock and escalation. |
| Corrupted or forged state | `packs-current` | `always` check | Integrity only: verifies vendored `sha256`, valid `select` ids, typed `inputs`, valid route bindings and non-forged shards. It never fails merely because a pass is due. |
| Mixed into an unrelated PR | `packs-isolation`, `adapt-facts`, independent grant review | `pr` check (`--base`) | Pin PRs touch only the pin, vendor tree and generated views; adaptation PRs carry one trigger, touch only declared targets plus the shard, byte-match the Facts block and flag any trust edit. |
| Quietly skipped | `otto packs decline` | Explicit provenance shard | The only legal skip; writes `state = "declined"` with an owner authority ref and stays visible. |
| Shipped stale | `packs-adapted` | `release_train` `freeze`/`publish` | Refuses freeze while any selected pass is due, retiring or held. |

Routing names route families, never raw model ids. A pass declares `route`, an optional `helper`, an optional read-only `taste` and an independent `review` route from the workspace's `model-routing.yaml`; an unbound or incompatible route enters `held` rather than being silently downgraded, and a workspace may only raise a binding, never lower it.

## Checks supplied by a pack

A pack can supply a workspace selection, project templates, workstreams, documents, tools and checks together. Resolve dependencies through the same composer. Give the author three choices.

1. For a structural requirement, put the rule on the selected kind or template. Reuse [Shapes](../declared-workspace-shapes/plan.md#requirements-inside-a-template). Run that rule through the ordinary check on the affected records, with no tool, extra installation or network call.
2. Keep the pack's own unit and fixture tests with the publisher. Validate the package and its examples in a clean install. For a consumer test, name the approved operation, affected inputs and expected result through the existing check and tool declarations. Never auto-discover test code in a consumer or install a pack's CI workflow. An optional tool can stay unused. An inactive feature imposes no operational requirement.
3. For an editorial suggestion, supply data for the [advisory report](../workspace-operating-practices/checks.md#two-kinds-of-finding). No silent conversion to a mandatory test.

**Required evidence.** The workspace accepts a requirement at selection or by local policy. Show it and its execution needs before acceptance. Keep existing optional checks compatible. Resolve every required check to its provider and actual implementation, distinguishing a registered validator from a recorded result. Use existing operation grants tied to trusted bytes. Installing or selecting a pack cannot grant execution. Refuse an unavailable mandatory capability before activation. At a required gate accept only a successful result from the trusted runner for the current inputs, operation, provider revision, bindings, policy and declared scope. For per-file checks account for every applicable file. Reuse existing result and provenance storage. Reject absent, partial, stale, malformed, timed-out, untrusted or below-threshold proof. A skipped job or a result supplied by the candidate alone cannot pass. Explain the missing permission or rerun without executing code during inspection. Keep owner approval for weaker floors and protected policy.

**Who produces the result.** The trusted host enumerates expected inputs from the selected requirement and verified trees before reading any output. WOP-V1 uses the existing granted runner in a clean, run-specific output location outside candidate control. The host checks exit status and captures only that invocation's results against the expected set. It binds them to the exact candidate and input identities through the existing trusted job context. Verify the origin and scope independently of claims in the JSON. Prefer a same-job handoff to `otto check`. If a separate job is necessary, require host-verified run and artifact identity. No credentials in the candidate and no new standing permissions. Use a reviewed local fixture to prove this offline. WOP-2d exercises the trusted handoff in CI and WOP-3 ships the working example.

**Changing the selection.** Resolve the staged workspace on add, update, deselect, removal, manual edit and pin change. Inspect both old and new users, including requirements on other providers. Show affected records and checks, discarded evidence and changed permissions. Refuse broken references, silent same-name substitution and loss of a required rule. Name each live dependency and offer keeping the pin, explicit migration or a reviewed compatible local source. Preserve human edits, bindings, project history and the historical source identity. A receipt by itself is no live dependency. Recheck the read inputs at apply as well as the write plan. A new consumer since preview invalidates the plan. Rehearse interrupted writes, restoration and removal in both orders with existing transactions.

[Implementation handoff](tasks.md#portable-check-handoff) builds on the accepted pack work. Keep Stage B and its real consumer decisions separate.

## Interfaces and handoff

The rolling PR owns comparison of the effective workspace and an explicit hold on unresolved changes. Coordinate with [GI-5](../github-identity-consolidation/tasks.md) for shared workflow edits. [Lead intake #1194](https://github.com/banodoco/otto/issues/1194) covers delivery to active holders across hosts. Supply the changed role, its next action, revision and proof. Reuse the normal handoff to verify first use in each trial even if the wider rollout proposal is still pending. No new notification service or change to a live schedule is needed.

Consumes the `#134`/`#135` selection and template contracts and the Otto package at the workspace pin. Produces `otto/pack_manifest.py` (engine) and `otto/tool_runner.py` (adapter) — **not** an `otto/packs.py` beside the reserved `otto/packs/` content tree — plus `otto/inventory.py`, `otto/adaptations.py`, the `otto packs` and `otto tool` commands and `otto.adaptations.record` API, the versioned `pack.toml` v1 schema (`applies_to`, `requires.capabilities`, `requires.packs`, `[[bindings]]`), the tracked `.otto/` config (`.otto/branch-policy.toml`, `.otto/trust.toml`) and the tracked `.otto/provenance/` shards, with only the reconstructible `.otto/state/snapshots/` cache gitignored, the `semantic-prs/` grammar and the native pack workstreams and the manual workspace procedure. Each shared file has one landing holder, named in [tasks.md](tasks.md#module-and-shared-file-custody) and agreed with [P3](../p3-strata-cli-and-pack-composition/tasks.md): `config.py`, `templates.py`, `checks.py`, `cli.py`, `declarations.py` and `dispatch_queues.py`. The first real consumers are the flagship `packs/desloppify/` example pack and the two witness workspaces (`otto/dev` and `astrid-dev`), exercised through a full add → adapt → upgrade → multi-pack composition → remove/unwind lifecycle. Every new surface is additive to the closed top-level `otto.toml` keys and the existing catalogue, and no pack write may touch `otto/**`, `otto.toml`, `.otto/**` or a foreign vendored tree.

## Completion

**Stage A** completes when `PK-17` passes the [accounting adoption and removal test](#accounting-as-a-required-pack-example) on fixtures and the `RA` review accepts; **Stage B** completes when the Semantic-PR engine, the Desloppify pack and both witnesses pass under `R`. A fresh workspace pins a pack, selects it, and runs its tools and checks offline with the pack's Git source absent. The same pack adapts differently in an Astrid multi-role monorepo, OttoDev and a solo Lean repo without forking, and each adaptation PR proves its scope from its own Facts block. A pin bump, a base-template upgrade, a workspace fact change and a removal each open exactly the passes they should, and a declined pass stays visible. Freeze refuses while a pass is outstanding and succeeds once it is adapted. Removing a pack unwinds every owned span, restores base rewrites and preserves human prose and sibling-pack spans. Negative cases that must be proved are a forged-but-rehashed shard, an edited Facts block, a stale base, a foreign-span edit, a missing snapshot, an unbound route, a name collision, a bypassed trust grant, an overlapping edit to one owned span, missing history after a depth-one checkout and a removal that would strand a dependent. These proofs establish the local contract; they do not prove publication, live adoption authority or the external `desloppify` repository, which remain with the owner. Completion requires the PK-15 finding lifecycle and PK-16 sweep/reversal witnesses, not merely an executable and green score. The opt-in `rebase-pack` path closes the loop for a customised connected workspace: its 3-way checklist separates `auto-take`, `auto-keep` and collision cleanly and advances the override version stamps only on an approved apply.

**Candidate convergence.** Run the Otto Dev baseline immediately. Prepare the five isolated fixtures alongside the repairs. Run the approved Astrid adoption as soon as its two-pack safety checks pass. Neither consumer waits for all five fixtures. When versions move, compare against each recorded result and rerun affected cases on the integrated candidate. Supply both current consumer receipts to the independent reviewer. A baseline alone never closes R.

**Additional Stage B evidence.** Require the manual and assisted paths, distinct template versions, a second publisher, five isolated workspaces, Otto Dev's current adoption and Astrid's authorised two-pack proof. See [the task table](tasks.md#task-table) for exact acceptance tests. Five live migrations, a registry, independent template distribution infrastructure, new schedules and live dispatch replacement are outside this release.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:pin-bump-misses-copies | primary |
| bridges-gap | gap:workspaces-carry-generic-code | supporting |
| bridges-gap | gap:new-organisation-needs-a-copy | supporting |
