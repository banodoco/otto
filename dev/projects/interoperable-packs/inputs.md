# Inputs — Interoperable packs and Semantic PRs

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** On 18 December 2026 the owner asked for an elegant, genuinely powerful Otto-level architecture for composable packs, not a timid minimum. Any Otto workspace must be able to author and share packs that interoperate with each other, carry executable CLI tools and checks, and apply perspective-driven Semantic PRs with textual conditionals. The mechanism must serve both a shared pack and a workspace's own customisation, keep Otto's deterministic read-time runtime, and add no new mandatory core role ([#108 composability](https://github.com/banodoco/otto/issues/108)). The chosen scope is the three-layer model (Core → Template → Pack → Workspace) with programmatic, data and semantic plug-in buckets, and one flagship witness.

**Prior art:** The selection and manifest model comes from [#134 organisation templates](../organisation-templates/plan.md#outcome-and-scope) and [#135 software development template](../software-development-template/plan.md); guarded commands and record shapes come from [declared transitions](../declared-transitions/plan.md) and [declared workspace shapes](../declared-workspace-shapes/plan.md). The gate seam already exists in [`templates/delivery/release.md`](../../../templates/delivery/release.md) and [`otto/release_train.py`](../../../otto/release_train.py). The declarative mechanism is the extension of Otto's current two-root readers in [`otto/templates.py`](../../../otto/templates.py), [`otto/config.py`](../../../otto/config.py) and [`otto/checks.py`](../../../otto/checks.py). The flagship pack layers [`peteromallet/desloppify`](https://github.com/peteromallet/desloppify) on top of the software development template.

**Approach:** One mechanism for packs and workspace customisation. Assets sort into three buckets — programmatic (`otto/`), data (`otto.toml`, `pack.toml`, `.otto/`) and semantic (`semantic-prs/`). The runtime stays deterministic and offline; the LLM runs only at adaptation write time. Existing roles absorb the pack duties, and three native workstreams (`adapt-pack`, `manage-packs`, `author-pack`) plus targeted updates to [`building-on-otto.md`](../../../guidance/workstreams/building-on-otto.md), [`stand-up.md`](../../../guidance/stand-up.md) and [`release-qualification.md`](../../../guidance/workstreams/release-qualification.md) carry the procedure.

**Challenge:** Three Opus 5.5 deep design reviews, two DeepSeek reviews and one Astra 6.3 robustness review examined the draft. Opus challenged the split between additive, programmatic and semantic classes and the CLI exposure; DeepSeek checked the data and dispatch surfaces; Astra returned HOLD with twenty blocking findings. The plan adopts Astra's repairs: content-addressed `.otto/snapshots/` for merge-identity-free provenance, a closed per-pass state machine, a lossless span ownership map with per-format target adapters, core-owned retirement state, a ref-only `.otto/trust.toml` with an isolated offline tool bundle, an `objective_score` mechanical ratchet on PRs with `show --output` T4 reads and governed `investigation_batches` blind review behind `packs-ratchet`, and a delivery `Milestone` plus `release_train` `gates=` bridge for releases.

**Proof and limits:** Require offline use with the pack's Git source absent, an identical due result after squash and depth-one fork checkouts, a missing snapshot refused as a named integrity failure, foreign-span byte identity across two packs, a decline that stays visible, a name collision refused, a bypassed trust grant refused, a freeze refused while a pass is outstanding, and a removal that unwinds cleanly to base while preserving human prose. These cases do not prove publication, live adoption authority or writes to the external `desloppify` repository.

**Review rounds:** Decided — `RS1` one independent architecture round on PK-1 (the contract everything consumes), `RT1` one taste round on the PK-13 user surfaces, and `R` one independent final-completion round on its own bounded row before publication.

**Run start:** Pending — no lane, release or worker is assigned. `#134` and `#135` must clear their R1 corrections and the owner must decide allocation before any implementation starts.

## Owner decisions

Peter made all four decisions on 18 December 2026; each is closed and recorded below.

- [x] **PK-0 — Glossary.** `pack` means an installable, versioned, selectable layer, managed through `otto packs` and identified as `pack:<name>`. `project pack` is always written in full for the three-file folder (`plan.md`, `inputs.md`, `tasks.md`); `pack-shape` stays only as a legacy check id. Astrid's runtime creative plugin is a separate concept (`product pack`) and may be renamed later.
- [x] **D-1 — Tool trust.** Default to two pull requests: an owner-approved `.otto/trust.toml` grant lands on `main` first and is read strictly from the immutable Git OID, then the pack pin or bump pull request lands. The same-pull-request alternative is allowed only when an owner approval binds the exact head SHA through a distinct trusted approval verifier.
- [x] **MR-4 — Release bridge.** Ship `PK-9b` on the single `Milestone` table in [`templates/delivery/release.md`](../../../templates/delivery/release.md), the `release_train` `gates=` override, and a core `packs-adapted` gate that covers both active and `retiring` packs. Coordinate with [multi-repo delivery](../multi-repo-delivery/plan.md) and keep the mandatory core gates; do not block on unimplemented default providers.
- [x] **D-2 — Default example pack.** Ship `packs/desloppify/` included by default as Otto's flagship example pack, referencing a pinned `peteromallet/desloppify` commit. It combines desloppify's CLI tooling with modern Astrid-grade multi-agent coordination: four rolling slots, red-first checks, `N -> X -> S` escalation, `attempts/<item>.md` dossiers, a wide comparison every four merges, governed parallel `investigation_batches` blind reviews, and a monotonic `objective_score` ratchet.

## Source identities

Planning baseline Otto `v0.5.0` (`31249c4d46c88c55825c4fba2be005d4b02bbcd2`), the pin in [`otto.toml`](../../otto.toml), checked against the source in this repository. Record the actual engine, template, pack and workspace revisions from PK-1 before implementation. The flagship pack pins `peteromallet/desloppify` at a 40-hex commit fixed in PK-14; the two witness workspaces are `otto/dev` (this workspace) and `astrid-dev` at the revision its adoption records.

## References

[Strategy](../../strategy.md) · [Release order](../../releases/README.md#release-order) · [Vision](../../vision.md) · [Organisation templates](../organisation-templates/plan.md) · [Software development template](../software-development-template/plan.md) · [Multi-repo delivery](../multi-repo-delivery/plan.md) · [Declared transitions](../declared-transitions/plan.md) · [Declared workspace shapes](../declared-workspace-shapes/plan.md) · [Review workstream](../../../guidance/workstreams/review.md)
