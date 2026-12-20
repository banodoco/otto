# Inputs — Structured sense-checks

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Prepared for the [templates lane](../../releases/organisations/briefs/templates.md) on `#133`. The end state is one declared sense-check kind, one typed target edge, one file glob, three lean built-in templates plus one workspace-local custom path, one `otto check` rule, and one documented idea-to-queued-project flow. Placed **third** on `#133`, `Status: queued`, behind every open `TM R1.*` and `SW R1.*` correction, preserving `T1` and withholding launch. **Pending** the owner's scope approval and the lane holder.

**Prior art:**
- The record layer is one declarative reader: compact `[kinds.<name>]` / `[[relation_kinds]]` in [`otto/config.py`](../../../otto/config.py) (the underscore in a kind name is refused), the record/relation batch in [`otto/records.py`](../../../otto/records.py), and the fixed `[checks]` registry with `[check_policies.<id>]` in [`otto/checks.py`](../../../otto/checks.py). Nothing today declares a sense-check, a review record or a typed target edge.
- The template layer is the packaged `OrganisationTemplate` ([`otto/templates.py`](../../../otto/templates.py)): `_SOFTWARE_V1.declarations` composes packaged declaration fragments into a fresh `otto.toml` and `.documents` composes inherited Markdown, so a new `templates/sense-checks/declarations.toml` joins the same mechanism rather than a new one.
- The precedent for a declared non-project record root beside delivery is [`templates/hub/declarations.toml`](../../../templates/hub/declarations.toml); the three-kind release/lane/project schema to leave untouched is [`templates/delivery/declarations.toml`](../../../templates/delivery/declarations.toml).
- Sense-checking already exists as prose and a directory convention only: [`guidance/workstreams/sense-check.md`](../../../guidance/workstreams/sense-check.md) (three tiers, seven lenses, `plan_judgment` and `T` judge routes) and [`guidance/workstreams/plan.md`](../../../guidance/workstreams/plan.md); evidence is bare `projects/*/evidence/` and `releases/*/evidence/` directories with no declared kind.
- The routing seam already exists: `resolve_route(route, *, model=override)` in [`otto/runtime/routing.py`](../../../otto/runtime/routing.py) honours a caller-specified model over the workspace default, with the route→model table read from the workspace's [`model-routing.yaml`](../../model-routing.yaml) and no model id in Otto core.
- Ownership: `TM-5` already owns "one sense-check workstream that the three current copies extend" ([organisation templates](../organisation-templates/plan.md)); `SW R1.2–SW R1.8` promotes the release-level `sense-check` rail into `_SOFTWARE_V1`. This project builds beside both.

**Approach:** one small seam, no second engine. Declare the kind and its typed `checks` target once (SC-1), review the contract (RS1), ship the declaration fragment, the three built-in Markdown templates, the workspace-local custom resolution, the **generalized** `otto new <kind> <slug>` creator (replacing the project-only special case) and the `otto check` rule (SC-2), then fold the packaged and dev-effective planning guidance into the one-shot idea-to-queued-project flow and rehearse it blinded across two witnesses (SC-3), then a final independent review (R). `card-check` stays with `otto task ready`; `end-of-project` correctness stays with the budgeted `R` review.

**Challenge:** both independent sense-checks returned `HOLD` on the first draft, and every finding and cut is adopted.
- **Codex GPT-6.3 Astra** (`banodoco/otto@c1d7b14`, `plan_judgment`) — three blocking findings: (1) declaration and discovery (kebab-case kind name, `files = ["sense-checks/*.md"]`, a separate `templates/sense-check/declarations.toml` through `_SOFTWARE_V1.declarations`, an exactly-one `project | lane | release` target, never globbing `evidence/*.md`); (2) placement and ownership (queue third on `#133` behind the `R1` corrections, two witnesses, preserve `T1`); (3) six-card DAG and effective routing (`dev/otto.toml` replaces packaged planning guidance and required `architecture_taste` is missing). One non-blocking finding on check taxonomy.
- **Claude Opus 5.5** (`aws/us.anthropic.claude-opus-5-5`, second-opinion elegance) — one blocking finding: a cross-plan sequencing check has no single `project|lane|release` target, so point it at the shared **lane** (or release) that owns the ordering. Cuts: use root `sense-checks/`; ship three built-ins (`plan`, `release`, `taste`); do not add `architecture_taste` (use `S`/`T` plus a `model=` override); drop the `Date` header; merge `SC-2 ∥ SC-3` into a five-card chain `SC-1 → RS1 → SC-2 → SC-3(flow) → R`; keep it as guidance; interrupt the owner once, for blocking product decisions only, and make re-runs raise the round rather than duplicate.

A later **owner enhancement** supersedes Opus's "no new CLI" cut: instead of hand-filling a record, `otto new project`'s special case is generalized to `otto new <kind> <slug> [--template <variant>]`, so any declared kind with templates at `templates/<kind>/<variant>.md` scaffolds a valid record in one command, with `otto new project <slug>` unchanged. It is folded into the plan, tasks and SC-D2, and recorded against the Opus cut.

The verbatim checks, with each finding's `where`, smallest fix and adopted disposition, are in [evidence/sense-check-astra-opus.md](evidence/sense-check-astra-opus.md).

**Taste / UX check:** None required. No workspace surface, record or view changes for a user to see; the change is a declared kind, a relation, Markdown question templates, one validation rule and one generalized CLI creator; nothing user-visible changes. No `T` reader is needed beyond the `taste` built-in template's advisory copy, which SC-1 freezes as text.

**Proof and limits:** SC-1's contract names its two-workspace witness and every disposition rule; SC-2 scaffolds a record with `otto new` and runs `otto check` over a valid record and over each refusal (unresolved target, empty-`HOLD`, undisposed blocking finding, non-blocking warning), and scaffolds a second kind (`postmortem`) to prove no `sense-check` branch; SC-3 rehearses the flow blinded on `banodoco/otto` and the `banodoco/astrid-dev` fixture, including a refused target, an unresolved blocker, a safe re-run (`r1` → `r2`) and an unavailable route. **Limits:** the proofs use two real workspaces as witnesses and local fixtures, not a production fleet; the flow is guidance plus one rule and does not itself publish a package, move a pin or launch a lane.

**Review rounds:** recommend one independent `RS1` round on the frozen contract (everything else consumes it) and one independent `R` round on the integrated candidate — the two reserved rounds the five-card DAG names. No further round: SC-2 is declaration, templates, the generalized creator and validation; SC-3 is guidance, each proved by its own card. **Pending owner confirmation.**

**Run start:** Pending — no run is authorized. The lane brief records the holder, board and dispatcher before any `GO`.

## Owner decisions

- [ ] **SC-D1 — Sense-check storage.** Options: one workspace-root `sense-checks/<target-kind>-<target-slug>-<check>-r<n>.md` glob with the typed `Target` header carrying the link (recommended — one glob, one listing, no path-vs-header drift, even when a target has no directory), or alongside-target subdirectories (`projects/*/sense-checks/`, `releases/*/sense-checks/`) that repeat the link in the path. Recommendation: workspace-root, per the Opus cut. **Pending.**
- [ ] **SC-D2 — Template set, custom path and creation.** Options: three lean built-ins (`plan`, `release`, `taste`) under `templates/<kind>/` with a workspace-local custom variant at the **same** path, scaffolded by a generalized `otto new <kind> <slug> [--template <variant>]` (recommended — one convention, zero code, `card-check` stays with `otto task ready` and `end-of-project` correctness stays with the `R` review), or a longer built-in list that pulls `card-check`/`end-of-project` in. Recommendation: three built-ins plus the shared custom path. **Pending.**
- [ ] **SC-D3 — Queue placement.** Options: queue `dev/projects/structured-sense-checks/` **third** on the [templates lane](../../releases/organisations/briefs/templates.md) (`#133`, `organisations` release) as `Status: queued`, behind every open `TM R1.1–R1.9` and `SW R1.1–R1.9` correction and after the Shapes `R` landings, preserving `T1` and withholding launch (recommended), or place it elsewhere / start it early. Recommendation: third on `#133`, queued, per the Astra finding. **Pending.**
- [ ] **SC-D4 — Review allowance.** Options: two reserved independent rounds — `RS1` on the SC-1 contract and `R` on the integrated candidate, one round each (recommended) — or none before integration. Recommendation: `RS1` + `R`, per the five-card DAG. **Pending.**

## Source identities

Selected template: standard; Otto version 0.5.0 (package/version label, not a verified release commit).

Record the exact revisions, retained changes, dependencies and intended integration destination before implementation. Distinguish historical snapshots from current source.

- **The two sense-checks** were taken against `banodoco/otto@c1d7b14` (Astra, `plan_judgment`) and its folded revision (Opus 5.5). Their verbatim texts and dispositions are in [evidence/sense-check-astra-opus.md](evidence/sense-check-astra-opus.md); the baseline is recorded in each check's own `Baseline` header when SC-2 lands the record kind.
- **Otto `main`:** this planning PR is cut from `origin/main`; the exact commit is recorded by the PR. The intended integration destination is `banodoco/otto` `main` via the [templates lane](../../releases/organisations/briefs/templates.md).
- **Installed pin:** [`dev/otto.toml`](../../../dev/otto.toml) pins `otto` at commit `31249c4d46c88c55825c4fba2be005d4b02bbcd2` / tag `v0.5.0`; the dev-workspace CI checks `dev/` with both the pinned Otto and the source in the change.
- **Consumers read-only:** `astrid-dev` and Otto dev are consumed as the two witnesses that already keep sense-check prose and `evidence/` directories; no consumer change is authorized by this plan.

## References

- [Lane brief — Templates](../../releases/organisations/briefs/templates.md) (`#133`) and [release — Organisations from Otto](../../releases/organisations.md).
- [Organisation templates](../organisation-templates/plan.md) (TM-5, the shared sense-check workstream) and [software development template](../software-development-template/plan.md) (`SW R1.*`).
- [Sense-check a proposal](../../../guidance/workstreams/sense-check.md) and [plan a new project](../../../guidance/workstreams/plan.md) — the prose this project gives a record and a flow.
- [Evidence — Astra and Opus 5.5 sense-checks](evidence/sense-check-astra-opus.md).
- Gap bridged: [Guards live only in Otto's own workspace](../../gaps/guards-not-in-the-package.md).
