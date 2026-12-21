# Interoperable packs and Semantic PRs

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-interoperable-packs; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Extend an organisation with packs](../../releases/extensions.md) (draft) → [Pack integration](../../releases/extensions/briefs/pack-integration.md) (draft)
<!-- block:delivery-links:end -->

**Project:** Interoperable packs and Semantic PRs

**Goal:** Any Otto workspace can pin, select and share interoperable packs from any Git source, run their declared tools and checks deterministically and offline, and carry perspective-driven Semantic PRs that rebase themselves as the workspace, its templates and its sibling packs change.

**Status:** queued

**Owner:** Unassigned

**Estimate:** Size after PK-1 fixes the contract and PK-3 with PK-4a prove the pure data layer against the installed package.

**Waiting on:** `#134` ([organisation templates](../organisation-templates/plan.md)) and `#135` ([software development template](../software-development-template/plan.md)) clear their R1 corrections, because packs compose on the `[organisation]` selection and the template manifest those two projects fix. Outside the [current release order](../../releases/README.md#release-order). The owner decides allocation and start.

**Proposed destination:** [Extensions · Pack integration](../../releases/extensions/briefs/pack-integration.md) (draft). Use the Accountant as a contract example from PK-1 and prove composition at PK-17 with fixtures. The live accounting rollout is a separate decision.

## Outcome and scope

Twelve end states define done:

1. **One pin bump reaches every workspace.** An owner writes `[[packs]]` in `otto.toml`, the workspace vendors the exact pack bytes under `.otto/packs/<name>/`, verifies their `sha256`, and every later pin bump is one reviewed commit that changes the pin, the vendored tree and the generated views and nothing else.
2. **Available is not active.** Vendoring a pack activates no tool, check, transition, skill or pass until the workspace names it in `[[packs]].select`; there are no wildcards and no implicit dependency activation.
3. **The runtime is deterministic and offline.** `otto check`, `otto views generate`, `otto skills build`, `otto transition` and `otto tool` make zero LLM calls and zero network fetches in CI; pack bytes are vendored and verified, and no downstream reader re-enters composition.
4. **A pack ships runnable tools.** `otto tool <name>` runs an isolated, commit-pinned CLI out of process behind a trusted executable record read only from the trusted ref, and refuses to spawn anything that record does not approve.
5. **A pack ships perspective, not forks.** A Semantic PR carries textual conditionals, so one pack adapts the same workspace differently for an Astrid multi-role monorepo, OttoDev or a solo Lean repo, and records the difference as an owned span rather than a copied file.
6. **Adaptation is a computed queue, not a tracker.** A pass is due exactly when the facts the trusted tree produces differ from the facts recorded for it, ordered deterministically by trigger class, pack and pass, and recomputed from the tree rather than kept in a second ledger.
7. **Every adaptation PR proves its own scope.** An Otto-generated, byte-checked `<!-- otto-facts:start -->` block lists the upstream diff, every changed target and every stale target left unchanged, and the independent [`review`](../../../guidance/workstreams/review.md) route signs off on the chunk digest and the Facts digest.
8. **Nothing collides.** The composed inventory sorts by `(kind, id)`, so declaration order is irrelevant, and every public-name collision across Otto, packs and the workspace is refused before any write.
9. **Removal is as clean as addition.** `otto packs remove` deactivates first, unwinds every pass, keeps vendored bytes present so link checks stay green until the last provenance shard is empty, and only then deletes the vendor tree.
10. **No release ships stale.** `packs-adapted` refuses `freeze` while any selected pass is due, retiring or held, and the release Qualification table names exactly which packs were adapted for that release.
11. **A pack declares where it applies.** `pack.toml` carries `applies_to = "*"` for a universal pack any organisation template may host, or `applies_to = ["software", ...]` for a template-scoped pack, plus `requires.capabilities = ["releases", "checks", "boards"]`; a universal pack fails closed on a capability its host template does not provide rather than naming templates.
12. **A pack can add an organisational capability.** Accounting must add a role, extend an existing role’s check-in, expose a tool and a check, and contribute scheduled work as one reversible adoption. Prove this in PK-17 before publication.

## Accounting as a required pack example

Use [cost accounting](../cost-accounting/accountant.md) alongside Desloppify and GPU qualification. Include this case when PK-1 defines the contract. A Hub selects the Accountant role, its investigation procedure, an offline reconciliation command and freshness check, a Chairman review step and daily and weekly check-ins. Give the Chairman step a stable owner and a removable span. A participating project can emit receipts without scheduling another portfolio Accountant.

Declare schedule identity, responsible role, procedure, period, time zone and required host capabilities. The existing [host planner](../../../otto/hosts/schedule.py) accepts hourly slots only. PK-17 must prove a daily and weekly due rule against authorized host wakes or extend the generic planner with equivalent validation. Never silently substitute hourly work. Bind the host separately. A pin, adaptation, preview or CI check cannot grant billing access or install a timer.

Use a synthetic Hub with two projects. Adding the pack without selection changes nothing. Selecting it must produce one role, one Chairman step and one obligation per due period. Reject missing capabilities, name collisions, absent role bindings and duplicate schedule identities. Test repeat wakes, missed periods and a pin upgrade. Deselecting stops future obligations, removes only owned changes and retains evidence and open investigations. The [collector](../cost-accounting/tools/README.md) supplies the example shape. Use fixtures throughout, with no dependency on live collection or CA-9 completion.

Boundaries: no registry, no outside download and no wildcard selection; commits only, never rebase or force-push; no second release engine; and Astrid's runtime creative plugin stays a separate concept (`product pack`). The three prerequisite fixes in PK-2 land first rather than being patched around.

## Existing work and decision

Packs compose on the selection and manifest model that [#134 organisation templates](../organisation-templates/plan.md#outcome-and-scope) and [#135 software development template](../software-development-template/plan.md) establish, and reuse the declared command and shape primitives of [declared transitions](../declared-transitions/plan.md) and [declared workspace shapes](../declared-workspace-shapes/plan.md). The release train and its Qualification table ([`templates/delivery/release.md`](../../../templates/delivery/release.md)) already carry the gate seam the release bridge needs, and [multi-repo delivery](../multi-repo-delivery/plan.md) (MR-4) owns the real default gate providers. The single author composer extends Otto's current two-root readers in [`otto/templates.py`](../../../otto/templates.py), [`otto/config.py`](../../../otto/config.py) and [`otto/checks.py`](../../../otto/checks.py) rather than adding a parallel loader.

The owner's four decisions of 18 December 2026 (glossary `PK-0`, tool trust `D-1`, release bridge `MR-4`, default example pack `D-2`) and the independent challenge record are in [planning evidence](inputs.md#planning-evidence) and [owner decisions](inputs.md#owner-decisions). The approach keeps one mechanism for three layers and refuses any new mandatory core role, per [#108 composability](https://github.com/banodoco/otto/issues/108).

**Three plug-in buckets.** Every pack asset belongs to one of three buckets, ordered from cheapest to most flexible:

| Bucket | Publishes | Applies |
| --- | --- | --- |
| Programmatic (`otto/`) | `otto/packs.py` (manifest, digest, trust, out-of-process `run_tool`, `provider_call`, `assert_backend`), `otto/inventory.py` (one order-independent N-origin composer), `otto/adaptations.py` (sharded ledger, packet, Facts, record) and the static `otto packs`/`otto adapt`/`otto tool` verbs. | Deterministic, in-process, zero LLM and zero network at read time. |
| Data (`otto.toml`, `pack.toml`, `.otto/`) | One closed `[[packs]]` key, the versioned `pack.toml` v1 schema (`applies_to`, `requires.capabilities`), the tracked authored config under `.otto/` (`.otto/branch-policy.toml`, `.otto/packs.toml`, `.otto/trust.toml`) and the gitignored runtime state under `.otto/state/` (content-addressed snapshots and per-pass provenance shards). | Deterministic merge with loud structured refusals on unknown or colliding keys. |
| Semantic (`semantic-prs/<id>.md`) | Versioned Semantic PRs with typed-fact textual conditionals, owned `intent` spans and per-format target adapters. | Reviewed commits produced once at write time, then proven by Otto's mechanical checks. |

**Native integration, no new core role.** Existing roles absorb the pack duties: the Lead/Owner approves trust grants and pin bumps; the Orchestrator owns `adaptation-due` and `deslop-sweep-due`; the Manager and Worker execute passes; and an independent [`review`](../../../guidance/workstreams/review.md) route signs off. Three native workstreams carry the procedure: `adapt-pack`, `manage-packs` and `author-pack`. Targeted updates land in [`building-on-otto.md`](../../../guidance/workstreams/building-on-otto.md) (the Core → Template → Pack → Workspace layer rule), [`stand-up.md`](../../../guidance/stand-up.md) (optional pack selection including `packs/desloppify/`) and [`release-qualification.md`](../../../guidance/workstreams/release-qualification.md) (the `packs-adapted` gate). One revision- and policy-bound evidence snapshot feeds the registered scorecard (objective/floor/delta, open T4 IDs, review freshness and proof links), the Now region and the lead digest. No read spawns the scanner: `query.json` narrative, reminders and `next_command` are ignored. Untriaged in-scope findings or a due wide comparison raise one `deslop-sweep-due` per project to the Orchestrator, and it clears only once they are triaged and the comparison is current; missing or stale evidence is visible, never a clean result.

**Robustness repairs.** The independent review found the first draft dependency-unsound; these repairs are now part of the contract. The ledger is content-addressed under `.otto/state/snapshots/`, so a pass is provable after a squash, a depth-one fork checkout or a missing `--previous-package`, and a missing snapshot is a named integrity failure rather than an empty diff. `due` is a closed per-pass state machine over `selected`, `retiring`, `applied`, `declined` and `superseded`, so a zero-edit result, a decline and a self-triggering pass are all representable. Ownership is one lossless map keyed by pack, pass, branch, iteration key and occurrence, with before/after bytes for rewrites, rather than whole-file hashes. Comment markers are not the mutation format: each file format gets a target adapter with an explicit grammar, and structured formats use a sidecar ownership record. Core owns a retirement record, so a pack cannot disappear from release enforcement before its unwind finishes. Executable trust is a ref-only `.otto/trust.toml` plus an isolated, verified offline tool bundle, not `uvx --isolated`. The flagship gate scores the mechanical `objective_score` ratchet on PRs and reads open T4 identities from `show --output`; Otto alone dispatches blind `investigation_batches` through governed routes outside deterministic reads and CI: one complete validated import binds to the packet digest, source revision and independent assignment, and stale, partial, duplicate or self-authored results are refused. The pack disables `review --run-batches`, `--external-start` and external submission; subjective results are evidence, never an Otto verdict or an extra review round, and only Otto `review-start`/`review-verdict` govern candidate rounds, independence and allowance. Release integration bridges the delivery `Milestone` table and the `release_train` `gates=` override instead of joining two unrelated systems.

**Guarded finding intake.** Desloppify supplies detector facts, scores and blind packet content only. A selected pack reader normalizes pinned structured output into read-only finding records, and only a guarded Otto intake transition admits findings to the six-column `tasks.md` table. Bind the full source identity, namespaced by repository and detector, to a stable Otto task ID on the card or its linked evidence, preserving scope, dependencies, route, human edits, claims and proof on replay. Refuse ambiguous matches and re-triage recurrence against the original card; a missing finding never ticks a card. `otto task queue` alone dispatches: engine `plan`, `next`, `plan.json`, triage and commit tracking neither order work nor post progress.

## Pack targeting and the `.otto/` namespace

A pack declares where it may be hosted, so one pack serves every template it genuinely fits and refuses the rest instead of switching on a template name.

| Declaration | Form | Meaning |
| --- | --- | --- |
| `applies_to` | `"*"` | A universal pack (`desloppify`, `hivemind`, `gpu-qualification`) may be hosted by any organisation template — `projects`, `software` or `hub`. |
| `applies_to` | `["software", ...]` | A template-scoped pack (for example `astrid`) is selectable only in the organisation templates it names. |
| `requires.capabilities` | `["releases", "checks", "boards"]` | The host-template capabilities the pack needs — release records and gates, the check registry and declared boards. A universal pack fails closed on a capability its host does not provide rather than naming a template. |

Selection resolves `applies_to` against the host template and then checks `requires.capabilities` against what that template provides; a missing capability is a named refusal at selection time, never a silent downgrade. The vocabulary is closed and kept separate from `RUNTIME_CAPABILITIES` in [`otto/config.py`](../../../otto/config.py), which describe a host rather than a template.

`.otto/` is one namespace with a tracked-versus-gitignored split, reserved in [`otto/config.py`](../../../otto/config.py)'s `_RESERVED_PATHS` so no record kind or declared path may claim it:

| Path | State | Home |
| --- | --- | --- |
| `.otto/branch-policy.toml` | tracked, authored | The existing branch policy ([`otto/policies.py`](../../../otto/policies.py)). |
| `.otto/packs.toml` | tracked, authored | The pack configuration beside the `[[packs]]` selection in `otto.toml`. |
| `.otto/trust.toml` | tracked, authored, ref-only | The tool trust grant, read only from the immutable Git OID. |
| `.otto/packs/<name>/` | tracked, authored | The vendored pack bytes, `sha256`-verified. |
| `.otto/state/snapshots/` | gitignored, runtime | Content-addressed ledger snapshots. |
| `.otto/state/provenance/` | gitignored, runtime | Per-pass provenance shards (`<pack>/<semantic>.toml`). |

## Sequence and readiness

The DAG is repaired so no row consumes its own output. PK-0 (glossary) → PK-1 (contract) → RS1 (architecture sense-check) → PK-2 (prerequisite fixes) and PK-3 (pure data layer) in parallel → PK-4a (configuration and vendor primitives) → PK-5 (the one composer). PK-5's pure composer starts beside PK-4a once PK-3 freezes the thin `Inventory` contract, and its reader rewire lands after PK-4a; PK-6 (transitions) and PK-11a (pure snapshot, facts, ownership and due) start beside PK-4a against that frozen fixture contract and land with PK-5. From PK-5 run PK-7 → PK-8 (execution and checks); PK-11a → PK-10 (preview and settings) → PK-11b (persisted queue and decline) → PK-12 (PR verification and trusted decision). PK-4b (safe update, remove and finalize) waits for PK-10, PK-11b and PK-12. PK-9a joins views and dispatch on inventory and due; PK-9b joins release gates on due, gate execution and the real default providers. PK-13 consumes the finished user surfaces and native workstreams; PK-14 authors the flagship pack data and runs alongside RT1; PK-15 and PK-16 run the witness adoptions and rehearsals. PK-17 runs alongside the other examples after PK-13 and RT1. RT1 taste-checks PK-13 and R reviews both PK-16 and PK-17 before publication. Withholding PK-10 must still leave the due core buildable and must not ship destructive commands. Full details, scopes and proofs are in [tasks.md](tasks.md).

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

Consumes the `#134`/`#135` selection and template contracts and the Otto package at the workspace pin. Produces `otto/packs.py`, `otto/inventory.py`, `otto/adaptations.py`, the static `otto packs`/`otto adapt`/`otto tool` verbs, the versioned `pack.toml` v1 schema (`applies_to`, `requires.capabilities`), the tracked `.otto/` config (`.otto/branch-policy.toml`, `.otto/packs.toml`, `.otto/trust.toml`) with gitignored `.otto/state/` runtime state, the `semantic-prs/` grammar and the three native workstreams. The first real consumers are the flagship `packs/desloppify/` example pack and the two witness workspaces (`otto/dev` and `astrid-dev`), exercised through a full add → adapt → upgrade → multi-pack composition → remove/unwind lifecycle. Every new surface is additive to the closed top-level `otto.toml` keys and the closed `ORGANISATION_CATALOGUE`, and no pack write may touch `otto/**`, `otto.toml`, `.otto/**` or a foreign vendored tree.

## Completion

PK-17 must pass the [accounting adoption and removal test](#accounting-as-a-required-pack-example). A fresh workspace pins a pack, selects it, and runs its tools and checks offline with the pack's Git source absent. The same pack adapts differently in an Astrid multi-role monorepo, OttoDev and a solo Lean repo without forking, and each adaptation PR proves its scope from its own Facts block. A pin bump, a base-template upgrade, a workspace fact change and a removal each open exactly the passes they should, and a declined pass stays visible. Freeze refuses while a pass is outstanding and succeeds once it is adapted. Removing a pack unwinds every owned span, restores base rewrites and preserves human prose and sibling-pack spans. Negative cases that must be proved are a forged-but-rehashed shard, an edited Facts block, a stale base, a foreign-span edit, a missing snapshot, an unbound route, a name collision, a bypassed trust grant and a removal that would strand a dependent. These proofs establish the local contract; they do not prove publication, live adoption authority or the external `desloppify` repository, which remain with the owner. Completion requires the PK-15 finding lifecycle and PK-16 sweep/reversal witnesses, not merely an executable and green score.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:pin-bump-misses-copies | primary |
| bridges-gap | gap:workspaces-carry-generic-code | supporting |
| bridges-gap | gap:new-organisation-needs-a-copy | supporting |
