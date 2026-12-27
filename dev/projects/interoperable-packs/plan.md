# Interoperable packs and Semantic PRs

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-interoperable-packs; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Extend an organisation with packs](../../releases/extensions.md) (active) → [Pack integration](../../releases/extensions/briefs/pack-integration.md) (active)
<!-- block:delivery-links:end -->

**Formal contract:** [contract.md](contract.md) — the `pack.toml` v1 schema, `[[packs]]` selection, the three decisions (install, select, execute), the `.otto/` tracked-versus-gitignored split, version-stamped overrides, the tracked provenance shards, the provider and adapt protocols, Facts v1 and intent spans, the declared ordered extension point, and the thin `Inventory` protocol with its fixture contract, fixed at `PK-1` and gated by `RS1`. This plan cites that contract; it does not restate it.

**Declarative contribution shapes (Stream B).** A pack may declaratively contribute **role vocabulary, line names, message types (existing `@body-fields` grammar) and suggested intake labels** — **shapes only**. It may **not** carry concrete live assignments, authority, executable behaviour or wake ownership, and a name collision is a **refusal**. The shapes are resolved by the composed readers (`PK-5b`), which never grant a permission from vocabulary alone.

**Project:** Interoperable packs and Semantic PRs

**Goal:** Any Otto workspace can pin, select and share interoperable packs from any Git source, run their declared tools and checks deterministically and offline, and carry perspective-driven Semantic PRs that rebase themselves as the workspace, its templates and its sibling packs change.

**Status:** active

**Owner:** otto-lead (release lead), packing the `pack-integration` lane

**Estimate:** Size after PK-1 fixes the contract and **`PK-S`** (`RS1` + `PK-3` + `PK-4a` + `PK-5a`/`PK-5b`) proves the manifest, resolution and composition layers against the installed package.

**Waiting on:** the downstream gates only (**`PK` code** waits on `RS1` ACCEPT + both `SW R1`/`TM R1`; `PK-4b-core` on `P2 R`; `PK-5b` on `P1 R`). `PK-0`, `PK-1` and `RS1` started immediately on the owner's 22 December authorization ([#174#issuecomment-7961773642](https://github.com/banodoco/otto/issues/174#issuecomment-7961773642)), with the `PK-0` **merge** held until `T1-SW` publishes. This project never gates the template milestones: **`T1-SW` and `SW-9` are unblocked by `PK`/`P3`**, packs consume the template contract rather than the reverse, and `T1-TM` is not a prerequisite.

**Proposed destination:** [Extensions · Pack integration](../../releases/extensions/briefs/pack-integration.md) (draft). Use the Accountant as a contract example from PK-1 and prove composition at PK-17 with fixtures. **Stage A** closes there under the `RA` review and **Stage B** closes under `R`. The live accounting rollout is a separate decision.

## Stages

Two stages keep a promised operation from outrunning the machinery that makes it safe:

| Stage | Covers | Closes with |
| --- | --- | --- |
| **Stage A — compose, trust, tools, accounting** | `PK-0`…`PK-8` (with `PK-4a` selection, the two `PK-5` halves, and the **generic transactional `PK-4b-core`** built on `P2`'s commit boundary), the composition joins `PK-9a`, `PK-9b`, `PK-10`, `PK-11a`, `PK-11b`, the `PK-13a` rows (`manage-packs`, `author-pack`) and the `PK-17` Accountant fixture | `PK-17` on fixtures plus the independent **`RA`** review |
| **Stage B — Semantic PRs, Desloppify, adoption** | The Semantic-PR engine and its unwind (`PK-12`, **`PK-4b-semantic`**), the `adapt-pack` and `rebase-pack` rows (`PK-13b`), the Desloppify `PK-14` example, the witnesses `PK-15`/`PK-16`, and the uncounted `RT1` taste check | The independent **`R`** review; `PK-16` is separately authorized by Astrid |

Stage A ships **no destructive production path** before `PK-4b-core` exists, and a pack that needs Semantic adaptation is **refused** until Stage B supplies `PK-4b-semantic`.

## Outcome and scope

Sixteen end states define done:

1. **One pin bump reaches every workspace.** **One manifest, three origins:** an owner writes `[[packs]]` in `otto.toml`, the workspace vendors the exact pack bytes under `.otto/packs/<name>/`, verifies their `sha256`, and every later pin bump is one reviewed commit that changes the pin, the vendored tree and the generated views and nothing else. A **`wheel`** origin is pinned by Otto's own release version — `software` and `marketing` ship as the included in-wheel **base packs** — a **`git`** origin is pinned by its own commit and vendored, and a **`local`** origin is the workspace's own pack, authored and owned by the workspace, so no pack upgrade overwrites it. No origin invents a second first-party pin, and exactly one base selection is named by the `[organisation]` template — `software` (carried by `delivery`) and `marketing` are the included defaults.
2. **Available is not active.** Vendoring a pack activates no tool, check, transition, skill or pass until the workspace names it in `[[packs]].select`; there are no wildcards and no implicit dependency activation.
3. **The runtime is deterministic and offline.** `otto check`, `otto views generate`, `otto skills build`, `otto transition` and `otto tool` make zero LLM calls and zero network fetches in CI; pack bytes are vendored and verified, and no downstream reader re-enters composition.
4. **A pack ships runnable tools — and execution is a third decision, not a consequence of the first two.** `otto tool <name>` runs an isolated, commit-pinned CLI out of process behind a trusted executable record read only from the trusted ref, and refuses to spawn anything that record does not approve. **A wheel pin is never implicit execution authority:** installation authenticates bytes, selection activates data, and execution requires an **explicit named authority with verified bytes for every origin (`wheel`, `git`, `local`)** — `bootstrap.py` wires and never grants. `D-1`'s trusted-ref grant protocol is preserved for external tools, and its verification machinery is shared with [`standing-permissions`](../standing-permissions/plan.md) where compatible **without merging their authority domains** (`standing-permissions` is **0/4**, not a shipped dependency).
5. **A pack ships perspective, not forks.** A Semantic PR carries textual conditionals, so one pack adapts the same workspace differently for an Astrid multi-role monorepo, OttoDev or a solo Lean repo, and records the difference as an owned span rather than a copied file.
6. **Adaptation is a computed queue, not a tracker.** A pass is due exactly when the facts the trusted tree produces differ from the facts recorded for it, ordered deterministically by trigger class, pack and pass, and recomputed from the tree rather than kept in a second ledger.
7. **Every adaptation PR proves its own scope.** An Otto-generated, byte-checked `<!-- otto-facts:start -->` block lists the upstream diff, every changed target and every stale target left unchanged, and the independent [`review`](../../../guidance/workstreams/review.md) route signs off on the chunk digest and the Facts digest.
8. **Nothing collides.** The composed inventory sorts by `(kind, id)`, so declaration order is irrelevant, and every public-name collision across Otto, packs and the workspace is refused before any write.
9. **Removal is as clean as addition.** `otto packs remove` deactivates first, unwinds every pass, keeps vendored bytes present so link checks stay green until the last provenance shard is empty, and only then deletes the vendor tree — deselect, regenerate and delete in one reviewed commit over `PK-4b-core`'s transactional boundary, with `PK-4b-semantic` refusing to release any span that is not yet unwound.
10. **No release ships stale.** `packs-adapted` refuses `freeze` while any selected pass is due, retiring or held, and the release Qualification table names exactly which packs were adapted for that release.
11. **A pack declares where it applies, and what it needs.** `pack.toml` carries `applies_to = "*"` for a universal pack any organisation template may host, or `applies_to = ["software", ...]` for a template-scoped pack, plus `requires.capabilities = ["releases", "checks", "boards"]` and `requires.packs = ["delivery"]`; a universal pack fails closed on a capability its host template does not provide rather than naming templates, and a missing or version-incompatible pack is refused by name and **never auto-activated**. **`applies_to` is retained as declarative eligibility, distinct from capabilities**, so invariant 7 of the [philosophy](../../technical-philosophy.md#4-nine-falsifiable-sense-check-invariants) is preserved rather than weakened.
12. **A pack can add an organisational capability.** Accounting must add a role, extend an existing role’s check-in, expose a tool and a check, and contribute scheduled work as one reversible adoption. Prove this in PK-17 before publication.
13. **Any pack can ship a workspace template.** A workspace template is nothing but a **named pack selection plus starter values**, so **any** pack — an in-wheel default, a third-party Git pack or the workspace's own `local` pack — may ship one through the same manifest, the same resolution and the same loader; there is **no template-specific loader, path, registry or Core special case**. The `software` and `marketing` templates ship simply as **default in-wheel packs** under `otto/packs/` (the `delivery` pack carries the software starter values, the `marketing` pack carries Marketing's), and `[organisation] template = "software"` lowers to that pack selection.
14. **A pack asks; the workspace answers.** A pack declares `[[bindings]]` — a question id, the LLM instructions, an answer schema and a proof obligation — and the workspace's tracked answers live in `bindings/<pack>/`. Changing a fact re-opens only the bindings that relied on it, and neither a pack upgrade nor a new starter file overwrites an answer.
15. **The whole stack upgrades as one recomposition.** One pin change previews the composed result: the base pack arrives with the Otto version, a stacked pack moves by its own commit, and the workspace layer is reapplied unchanged. Local bytes survive, only the bindings whose inputs changed become due, and a fresh clone of the upgraded workspace composes the same result. `PK-17` proves this on fixtures and `PK-16` in the real witness.

16. **Three lawful paths to upstream updates, chosen per workspace.** A workspace stays connected and recomposes on each pin bump (`PK-S`); it detaches through the hard-fork path, where `origin` is history only and upstream never mutates it; or it takes the opt-in `rebase-pack` path (`PK-13b`), replaying upstream onto its own edits through the reviewable 3-way checklist. No path is implicit: the owner names one, and none rewrites a workspace that did not choose it.

## Accounting as a required pack example

Use [cost accounting](../cost-accounting/accountant.md) alongside Desloppify and GPU qualification. Include this case when PK-1 defines the contract. A Hub selects the Accountant role, its investigation procedure, an offline reconciliation command and freshness check, a Chairman review step and daily and weekly check-ins. Give the Chairman step a stable owner and a removable span. A participating project can emit receipts without scheduling another portfolio Accountant.

Declare schedule identity, responsible role, procedure, period, time zone and required host capabilities. The existing [host planner](../../../otto/hosts/schedule.py) accepts hourly slots only. PK-17 must prove a daily and weekly due rule against authorized host wakes or extend the generic planner with equivalent validation. Never silently substitute hourly work. Bind the host separately. A pin, adaptation, preview or CI check cannot grant billing access or install a timer.

Use a synthetic Hub with two projects. Adding the pack without selection changes nothing. Selecting it must produce one role, one Chairman step and one obligation per due period. Reject missing capabilities, name collisions, absent role bindings and duplicate schedule identities. Test repeat wakes, missed periods and a pin upgrade. Deselecting stops future obligations, removes only owned changes and retains evidence and open investigations. The [collector](../cost-accounting/tools/README.md) supplies the example shape. Use fixtures throughout, with no dependency on live collection or CA-9 completion.

Boundaries: no registry, no outside download and no wildcard selection; commits only, never rebase or force-push; no second release engine; and Astrid's runtime creative plugin stays a separate concept (`product pack`). **`PK-2` is rebaselined against the merged `P1` and template work** — repairs already satisfied are pruned, while `PK-9b`, `PK-11a`/`PK-11b`, `PK-12` and the overlapping-pack witnesses are retained — so no card is patched around. **Rebaseline outcome** ([PR #944](https://github.com/banodoco/otto/pull/944)): the duplicate-`relation_kinds` refusal, the anchor-keyed heading digests and the structural TOML editor for `[[packs]]` are **pruned** — already merged by `OT-8` and #893 — and the editor's value vocabulary is **retained and fixed** so it reaches the `repo`/`vendor` values `PK-4a` (#908) put in the live `[[packs]]` schema; `PK-9b`, `PK-11a`/`PK-11b`, `PK-12` and the overlapping-pack witnesses stay with their own cards.

## Presenter recording pilot

[PK-18](tasks.md#proposed-pilot-pk-18) asks whether one optional pack can take an author from a script to an editor-ready recording in two different workspaces. One read feeds two edits. A pickup can replace a line in just one edit. The [pilot and failure cases](presenter-recording.md) test where the reusable workflow ends and the host's files, tools and permissions begin.

The pilot is outside the release gates. Accounting remains the Stage A proof and Desloppify remains the default example. The [existing completion criteria](#completion) and current assignments stand.

## The stack: base pack, stacked packs and the workspace

Three strata compose into the effective workspace, and only the third is yours:

| Stratum | Contains | On upgrade |
| --- | --- | --- |
| **Base pack** (exactly one base selection, named by `[organisation]` template; `software` — carried by `delivery` — and `marketing` are the included defaults) | Record kinds, workstreams, checks, starter files | Linked, except starter files, which are copied once and are then the workspace's |
| **Stacked packs** (`cost-accounting`, `desloppify`) | Roles, checks, obligations, tools, adaptation instructions | Linked: pinned and never edited in place |
| **Workspace** (`astrid-dev`) | Selections, bindings, overrides, the `local` pack | Owned: no upgrade overwrites it |

The effective workspace is computed from all three, deterministically and offline. Nothing in the first two strata is edited in place, so there are no forked copies to merge; the workspace's own additions live in its `local` pack and its overrides, and every override names its target and the version it was written against, so a moved target yields a conflict to review rather than a silent win for either side.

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

A workspace has three lawful ways to take upstream updates, and the owner names one per workspace:

| Path | Home | What the workspace gets |
| --- | --- | --- |
| **Stay connected** | `PK-S` recomposition | Every pin bump recomposes the base, stacked and workspace layers; local bytes survive, and a moved target surfaces a version-stamped conflict to review rather than a silent win for either side. |
| **Hard fork** | [`IT-4`](../independent-organisation-templates/tasks.md) | The workspace detaches: `origin` is recorded purely as history, there is no runtime parent, and upstream never mutates the fork. |
| **Opt-in rebase** | `rebase-pack` (`PK-13b`) | A heavily customised **connected** workspace, or one carrying a version-stamped override conflict after a base or stacked pack upgrade, replays upstream onto its own edits through a reviewable 3-way LLM checklist instead of losing either side. |

The `rebase-pack` workstream is that checklist procedure, not a second engine:

1. **Machine 3-way diff.** Compute the exact diff from `origin@v1 → upstream@v2` and the diff from `origin@v1 → workspace overrides/edits`. The workspace side is its tracked overrides and `local` pack, never the vendored pack bytes.
2. **3-bucket sort.** Classify every changed item as **`auto-take`** (upstream improved an item the workspace never touched), **`auto-keep`** (the workspace edited an item upstream left alone) or **`true collision`** (both changed the same rule, workstream or override).
3. **Reviewable LLM checklist.** Before any file is edited, the LLM reads both intents and writes a concrete checklist — one `[ ] take / keep / merge` line plus a recommendation per collision — recorded as the pass's provenance shard.
4. **Reviewed apply and pin bump.** The approved checklist is applied in one reviewed PR, `otto check` and the tests run, and the override target-version stamps advance from `v1 → v2`. Nothing advances on an unapproved or partially reviewed checklist.

`rebase-pack` reuses `adapt-pack`'s ledger, Facts block and `PK-4b-core` transaction and adds only the 3-way reconciliation checklist. A workspace that would rather stop receiving upstream updates takes the hard fork instead; one that stays connected without overrides never needs the checklist at all.

## Existing work and decision

Packs compose on the selection and manifest model that [#134 organisation templates](../organisation-templates/plan.md#outcome-and-scope) and [#135 software development template](../software-development-template/plan.md) establish, and reuse the declared command and shape primitives of [declared transitions](../declared-transitions/plan.md) and [declared workspace shapes](../declared-workspace-shapes/plan.md). The release train and its Qualification table ([`templates/delivery/release.md`](../../../templates/delivery/release.md)) already carry the gate seam the release bridge needs, and [multi-repo delivery](../multi-repo-delivery/plan.md) (MR-4) owns the real default gate providers. The single author composer extends Otto's current two-root readers in [`otto/templates.py`](../../../otto/templates.py), [`otto/config.py`](../../../otto/config.py) and [`otto/checks.py`](../../../otto/checks.py) rather than adding a parallel loader.

The owner's four decisions of 18 December 2026 (glossary `PK-0`, tool trust `D-1`, release bridge `MR-4`, default example pack `D-2`) and the independent challenge record are in [planning evidence](inputs.md#planning-evidence) and [owner decisions](inputs.md#owner-decisions). The approach keeps one mechanism for three layers and refuses any new mandatory core role, per [#108 composability](https://github.com/banodoco/otto/issues/108).

**Three plug-in buckets.** Every pack asset belongs to one of three buckets, ordered from cheapest to most flexible:

| Bucket | Publishes | Applies |
| --- | --- | --- |
| Programmatic (`otto/`) | `otto/pack_manifest.py` (manifest, digest, trust) and `otto/tool_runner.py` (the out-of-process adapter: `run_tool`, `provider_call`, `assert_backend`), `otto/inventory.py` (one order-independent N-origin composer), `otto/adaptations.py` (sharded ledger, packet, Facts, record) and the static `otto packs`/`otto adapt`/`otto tool` verbs. **`otto/packs.py` is split rather than parked beside `otto/packs/`**, which is reserved strictly for pack content, and every shared file has exactly one landing holder (`config.py`, `templates.py`, `checks.py`, `cli.py`, `declarations.py`, `dispatch_queues.py` — see [tasks.md](tasks.md)). | Deterministic, in-process, zero LLM and zero network at read time. |
| Data (`otto.toml`, `pack.toml`, `.otto/`) | One closed `[[packs]]` key, the versioned `pack.toml` v1 schema (`applies_to`, `requires.capabilities`, `requires.packs`, `[[bindings]]`), the tracked authored config under `.otto/` (`.otto/branch-policy.toml`, `.otto/trust.toml`) and the **tracked, lossless provenance** under `.otto/provenance/`; the only gitignored runtime state is the deterministically reconstructible snapshot cache under `.otto/state/snapshots/`. There is no second `.otto/packs.toml` — the `[[packs]]` selection in `otto.toml` is its one home. | Deterministic merge with loud structured refusals on unknown or colliding keys. |
| Semantic (`semantic-prs/<id>.md`) | Versioned Semantic PRs with typed-fact textual conditionals, owned `intent` spans and per-format target adapters. | Reviewed commits produced once at write time, then proven by Otto's mechanical checks. |

**Native integration, no new core role.** Existing roles absorb the pack duties: the Lead/Owner approves trust grants and pin bumps; the Orchestrator owns the generic **`obligation`** primitive — id, role binding, due rule and clear condition — that `adaptation-due` and the Desloppify sweep raise; the Manager and Worker execute passes; and an independent [`review`](../../../guidance/workstreams/review.md) route signs off. Packs **declare** obligations only: comms owns line and session resolution, the runtime owns wakes and leases, and no pack adds a queue or a scheduler. Four native workstreams carry the procedure: `manage-packs` and `author-pack` (`PK-13a`, Stage A) and `adapt-pack` and `rebase-pack` (`PK-13b`, Stage B). Targeted updates land in [`building-on-otto.md`](../../../guidance/workstreams/building-on-otto.md) (the Core → Packs → Workspace layer rule; a template is a named pack selection plus starter values), [`stand-up.md`](../../../guidance/stand-up.md) (optional pack selection including `packs/desloppify/`) and [`release-qualification.md`](../../../guidance/workstreams/release-qualification.md) (the `packs-adapted` gate). One revision- and policy-bound evidence snapshot feeds the registered scorecard (objective/floor/delta, open T4 IDs, review freshness and proof links), the Now region and the lead digest. No read spawns the scanner: `query.json` narrative, reminders and `next_command` are ignored. Untriaged in-scope findings or a due wide comparison raise exactly one generic `obligation` per project to the Orchestrator, and it clears only once they are triaged and the comparison is current; missing or stale evidence is visible, never a clean result.

**Robustness repairs.** The independent review found the first draft dependency-unsound; these repairs are now part of the contract. The ledger is content-addressed under `.otto/state/snapshots/` as a **disposable cache** — only deterministically reconstructible snapshots live there — while the **lossless historical material** replay needs is **tracked** at `.otto/provenance/<pack>/<semantic>.toml`, so a pass is provable after a squash, a depth-one fork checkout or a missing `--previous-package`, and a missing shard is a named integrity failure rather than an empty diff. Every accepted transition binds to the trusted **prior** state, the **target revision** and an **independent approval**; hashing proves bytes, never authorship, so a forged-but-rehashed shard, an overlapping edit to the same owned span, missing history and concurrent disjoint PRs are refused or reconciled explicitly, never merely left to Git. `due` is a closed per-pass state machine over `selected`, `retiring`, `applied`, `declined` and `superseded`, so a zero-edit result, a decline and a self-triggering pass are all representable. Ownership is one lossless map keyed by pack, pass, branch, iteration key and occurrence, with before/after bytes for rewrites, rather than whole-file hashes. Comment markers are not the mutation format: each file format gets a target adapter with an explicit grammar, and structured formats use a sidecar ownership record. Core owns a retirement record, so a pack cannot disappear from release enforcement before its unwind finishes. Executable trust is a ref-only `.otto/trust.toml` plus an isolated, verified offline tool bundle, not `uvx --isolated`. The flagship gate scores the mechanical `objective_score` ratchet on PRs and reads open T4 identities from `show --output`; Otto alone dispatches blind `investigation_batches` through governed routes outside deterministic reads and CI: one complete validated import binds to the packet digest, source revision and independent assignment, and stale, partial, duplicate or self-authored results are refused. The pack disables `review --run-batches`, `--external-start` and external submission; subjective results are evidence, never an Otto verdict or an extra review round, and only Otto `review-start`/`review-verdict` govern candidate rounds, independence and allowance. Release integration bridges the delivery `Milestone` table and the `release_train` `gates=` override instead of joining two unrelated systems.

**Guarded finding intake.** Desloppify supplies detector facts, scores and blind packet content only. A selected pack reader normalizes pinned structured output into read-only finding records, and only a guarded Otto intake transition admits findings to the six-column `tasks.md` table. Bind the full source identity, namespaced by repository and detector, to a stable Otto task ID on the card or its linked evidence, preserving scope, dependencies, route, human edits, claims and proof on replay. Refuse ambiguous matches and re-triage recurrence against the original card; a missing finding never ticks a card. `otto task queue` alone dispatches: engine `plan`, `next`, `plan.json`, triage and commit tracking neither order work nor post progress.

## Pack targeting and the `.otto/` namespace

A pack declares where it may be hosted, so one pack serves every template it genuinely fits and refuses the rest instead of switching on a template name. **Eligibility is declarative and separate from capability:** `applies_to` says which host templates *may* host a pack, `requires.capabilities` says what the pack *needs* — retaining both is what invariant 7 requires, and neither grants executable authority. **A pack may also ship a workspace template**, in-wheel or from Git, because a template is only a named pack selection plus starter values; first-party packs get no privileged loader, and `templates/` stays content rather than a layer. The workspace stack is therefore **three layers — Core → Packs → Workspace** — not four: `Template` is **not** a layer, it lowers to a named pack selection plus starter values, and `[organisation] template = "software"` stays valid because it resolves to exactly that selection.

| Declaration | Form | Meaning |
| --- | --- | --- |
| `applies_to` | `"*"` | A universal pack (`desloppify`, `hivemind`, `gpu-qualification`) may be hosted by any organisation template — `projects`, `software`, `hub` or `marketing`. |
| `applies_to` | `["software", ...]` | A template-scoped pack (for example `astrid`) is selectable only in the organisation templates it names. |
| `requires.capabilities` | `["releases", "checks", "boards"]` | The host-template capabilities the pack needs — release records and gates, the check registry and declared boards. A universal pack fails closed on a capability its host does not provide rather than naming a template. |
| `requires.packs` | `["delivery"]` | The **versioned packs** this pack needs. They are resolved and checked, and a missing or incompatible one is a named refusal — never auto-activated as a side effect of selection. |

Selection resolves `applies_to` against the host template, checks `requires.capabilities` against what that template provides and `requires.packs` against the packs actually selected; a missing capability or pack is a named refusal at selection time, never a silent downgrade and never an implicit activation. The vocabulary is closed and kept separate from `RUNTIME_CAPABILITIES` in [`otto/config.py`](../../../otto/config.py), which describe a host rather than a template.

`.otto/` is one namespace with a tracked-versus-gitignored split, reserved in [`otto/config.py`](../../../otto/config.py)'s `_RESERVED_PATHS` so no record kind or declared path may claim it:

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

The DAG is repaired so no row consumes its own output. `PK-0` (glossary) → `PK-1` (contract) → `RS1` (architecture sense-check) → `PK-2` (prerequisite fixes) and `PK-3` (per manifest) in parallel → `PK-4a` (configuration and vendor primitives) → `PK-5a` (the pure composer) → `PK-5b` (reader rewire). Together `RS1` + `PK-3` + `PK-4a` + `PK-5a`/`PK-5b` are **`PK-S`**, the single pack resolution and composition path. `PK-5a` starts beside `PK-4a` once `PK-1` freezes the thin `Inventory` contract; **`PK-5b` waits for `PK-4a` and `P1` `R`** because `P1` is reshaping those readers. `PK-6` (transitions) and `PK-11a` (pure snapshot, facts, ownership and due) start beside `PK-4a` against that frozen fixture contract and land with `PK-5a` — **both depend on `RS1`**. From `PK-5a` run `PK-7` → `PK-8` (execution and checks); `PK-11a` → `PK-10` (preview and settings) → `PK-11b` (persisted queue and decline) → `PK-12` (PR verification and trusted decision). **`PK-4b-core`** (generic transactional update, remove and finalize) waits for `PK-10` and `PK-11b` and consumes `P2`'s commit boundary; **`PK-4b-semantic`** (the Semantic-PR unwind) additionally waits for `PK-12`, so the two halves split cleanly across the stages. `PK-9a` joins views and dispatch on inventory and due; `PK-9b` joins release gates on due, gate execution and the real default providers. `PK-13a` lands the `manage-packs`/`author-pack` rows and `PK-13b` the `adapt-pack` and `rebase-pack` rows. `PK-14` authors the flagship pack data and runs alongside `RT1`; `PK-15` and `PK-16` run the witness adoptions and rehearsals. **`PK-17` runs after `PK-6`, `PK-8` and `PK-13a`, and closes Stage A**; `RT1` taste-checks the `PK-13` surfaces (both halves), and `R` reviews both `PK-16` and `PK-17` before publication as Stage B's close. Withholding `PK-10` must still leave the due core buildable and must not ship destructive commands. Full details, scopes and proofs are in [tasks.md](tasks.md).

Five split choke points keep pack work out of unrelated feature PRs:

| Failure mode | Choke point | Surface | Behaviour |
| --- | --- | --- | --- |
| Forgotten | `adaptation-due` obligation | `otto packs status` and the `block:packs` Now region | Routes one owner with a due clock and escalation. |
| Corrupted or forged state | `packs-current` | `always` check | Integrity only: verifies vendored `sha256`, valid `select` ids, typed `inputs`, valid route bindings and non-forged shards. It never fails merely because a pass is due. |
| Mixed into an unrelated PR | `packs-isolation`, `adapt-facts`, `packs-trust` | `pr` check (`--base`) | Pin PRs touch only the pin, vendor tree and generated views; adaptation PRs carry one trigger, touch only declared targets plus the shard, byte-match the Facts block and flag any trust edit. |
| Quietly skipped | `otto adapt decline` | Explicit provenance shard | The only legal skip; writes `state = "declined"` with an owner authority ref and stays visible. |
| Shipped stale | `packs-adapted` | `release_train` `freeze`/`publish` | Refuses freeze while any selected pass is due, retiring or held. |

Routing names route families, never raw model ids. A pass declares `route`, an optional `helper`, an optional read-only `taste` and an independent `review` route from the workspace's `model-routing.yaml`; an unbound or incompatible route enters `held` rather than being silently downgraded, and a workspace may only raise a binding, never lower it.

## Interfaces and handoff

Consumes the `#134`/`#135` selection and template contracts and the Otto package at the workspace pin. Produces `otto/pack_manifest.py` (engine) and `otto/tool_runner.py` (adapter) — **not** an `otto/packs.py` beside the reserved `otto/packs/` content tree — plus `otto/inventory.py`, `otto/adaptations.py`, the static `otto packs`/`otto adapt`/`otto tool` verbs, the versioned `pack.toml` v1 schema (`applies_to`, `requires.capabilities`, `requires.packs`, `[[bindings]]`), the tracked `.otto/` config (`.otto/branch-policy.toml`, `.otto/trust.toml`) and the tracked `.otto/provenance/` shards, with only the reconstructible `.otto/state/snapshots/` cache gitignored, the `semantic-prs/` grammar and the four native workstreams. Each shared file has one landing holder, named in [tasks.md](tasks.md#module-and-shared-file-custody) and agreed with [P3](../p3-strata-cli-and-pack-composition/tasks.md): `config.py`, `templates.py`, `checks.py`, `cli.py`, `declarations.py` and `dispatch_queues.py`. The first real consumers are the flagship `packs/desloppify/` example pack and the two witness workspaces (`otto/dev` and `astrid-dev`), exercised through a full add → adapt → upgrade → multi-pack composition → remove/unwind lifecycle. Every new surface is additive to the closed top-level `otto.toml` keys and the closed `ORGANISATION_CATALOGUE`, and no pack write may touch `otto/**`, `otto.toml`, `.otto/**` or a foreign vendored tree.

## Completion

**Stage A** completes when `PK-17` passes the [accounting adoption and removal test](#accounting-as-a-required-pack-example) on fixtures and the `RA` review accepts; **Stage B** completes when the Semantic-PR engine, the Desloppify pack and both witnesses pass under `R`. A fresh workspace pins a pack, selects it, and runs its tools and checks offline with the pack's Git source absent. The same pack adapts differently in an Astrid multi-role monorepo, OttoDev and a solo Lean repo without forking, and each adaptation PR proves its scope from its own Facts block. A pin bump, a base-template upgrade, a workspace fact change and a removal each open exactly the passes they should, and a declined pass stays visible. Freeze refuses while a pass is outstanding and succeeds once it is adapted. Removing a pack unwinds every owned span, restores base rewrites and preserves human prose and sibling-pack spans. Negative cases that must be proved are a forged-but-rehashed shard, an edited Facts block, a stale base, a foreign-span edit, a missing snapshot, an unbound route, a name collision, a bypassed trust grant, an overlapping edit to one owned span, missing history after a depth-one checkout and a removal that would strand a dependent. These proofs establish the local contract; they do not prove publication, live adoption authority or the external `desloppify` repository, which remain with the owner. Completion requires the PK-15 finding lifecycle and PK-16 sweep/reversal witnesses, not merely an executable and green score. The opt-in `rebase-pack` path closes the loop for a customised connected workspace: its 3-way checklist separates `auto-take`, `auto-keep` and collision cleanly and advances the override version stamps only on an approved apply.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:pin-bump-misses-copies | primary |
| bridges-gap | gap:workspaces-carry-generic-code | supporting |
| bridges-gap | gap:new-organisation-needs-a-copy | supporting |
