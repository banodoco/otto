# Structured sense-checks

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-structured-sense-checks; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Organisations from Otto](../../releases/organisations.md) (active) → [Templates](../../releases/organisations/briefs/templates.md) (active)
<!-- block:delivery-links:end -->

**Project:** Structured sense-checks

**Goal:**
- A sense-check becomes a durable, typed record rather than prose scattered in a directory convention: one declared `[kinds.sense-check]` kind, one typed `checks` edge to the single thing it judges, and one minimal header set.
- One reusable convention for the questions a fresh reader answers: three lean built-in Markdown templates in the package plus a workspace-local path for custom templates that needs no code.
- `otto check` refuses a claimed `HOLD` that carries no blocking finding and refuses a check that closes with a blocking finding undisposed, so a passing check cannot fail its consumer.
- Sharing one raw idea with an agent runs the whole loop — parallel prior-art and placement scouts, a draft, a fresh routed judge, a durable verdict, reasoned dispositions and a queued project pack — with no new CLI ceremony.

**Status:** queued

**Owner:** Unassigned

**Estimate:** TBD — size SC-1 first and re-estimate from its measured floor.

**Waiting on:** Lane launch, a holder and the owner's scope approval. It queues third on the [templates lane](../../releases/organisations/briefs/templates.md#projects-and-order) (`#133`) behind every open `TM R1.*` and `SW R1.*` correction, and starts only after `T1` and the [release joins](../../releases/organisations.md#joins-with-the-dispatch-mechanism). Two real workspaces must witness it. A card may rely on a command or check only after verifying it in the installed pin.

## Outcome and scope

Turn the workspace's existing sense-check practice — an independent reader, a written verdict and a numbered set of findings — into one declared record and one reusable question set, so a check can be produced, read and validated the same way everywhere, and so "share an idea with an agent" runs the whole planning loop end to end.

**Included:**

1. **One declared sense-check kind (`SC-1`, `SC-2`).** Add `[kinds.sense-check]` (lowercase kebab-case; Otto rejects an underscore in a kind name) with `name = "sense-checks"` and the single glob `files = ["sense-checks/*.md"]` at the workspace root. Ship it as a **separate** `templates/sense-check/declarations.toml` composed through `_SOFTWARE_V1.declarations`, so the existing three-kind `templates/delivery/declarations.toml` release/lane/project schema is left untouched. Declare the `checks` relation — exactly one target of `project | lane | release` — so the record's target is typed, not re-encoded in the path. A cross-plan sequencing check targets the governing `lane` or `release` that owns the ordering.

2. **Durable records with minimal headers (`SC-1`, `SC-2`).** One file per check at the workspace root, `sense-checks/<target-kind>-<target-slug>-<check>-r<n>.md`: the round lives in the filename only, so a re-run increments it (`r1` → `r2`) instead of duplicating a record or drifting from a header, and a single glob discovers every check with a unique stem. Headers are the smallest set that binds a verdict: `Kind`, `Target`, `Baseline` (the commit the reader judged), `Reviewer` (the model or role and the route it came from) and `Verdict` (`ACCEPT` or `HOLD`). There is no `Date` header — git records it. The body carries `## Questions` (from the template) and a numbered `## Findings`, each with `blocking: yes|no`, `where`, the `smallest fix`, and a `disposition` (`open`, `adopted`, `simplified`, `declined (<reason>)` or `owner-decision`).

3. **Question templates — built-in and custom, one convention (`SC-1`, `SC-2`).** A record kind's scaffolding templates live at `templates/<kind>/<variant>.md` — a directory named for the kind, one Markdown file per variant. For sense-check the three lean built-ins are `templates/sense-check/plan.md` (technical plans and amendments), `templates/sense-check/release.md` (release scope and qualification) and `templates/sense-check/taste.md` (advisory UX and editorial judgement); lane rehearsals and the seven lenses are optional question blocks inside `plan`, not separate kinds. A workspace drops its own `<custom>.md` into the **same** directory with zero code. `card-check` stays with `otto task ready` readiness and `end-of-project` correctness stays with the budgeted `R` review; neither becomes a variant.

4. **`otto check` validation and one generalized record creator (`SC-1`, `SC-2`).** A check's target reference must resolve to exactly one record; a `HOLD` must carry at least one blocking finding; and every blocking finding must be disposed before the check may close or ship, while a non-blocking finding warns only — all through the existing `[checks]` registry and record/relation reader, no second framework. The existing `otto new project <slug>` special case (`_PROJECT_MODE` and `_new_project` in [`otto/cli.py`](../../../otto/cli/__init__.py)) is **generalized** to `otto new <kind> <slug> [--template <variant>]`: any workspace that declares `[kinds.<name>]` and keeps templates at `templates/<kind>/<variant>.md` can scaffold a valid structured record — required headers plus the template's sections — in one command that passes `otto check` immediately, with `otto new project <slug>` kept backward-compatible. `sense-check` is the first non-project witness; a second trivial kind (`postmortem`) in the tests proves the seam carries no `sense-check` special case.

5. **The one-shot idea-to-queued-project flow (`SC-3`).** Update the packaged `guidance/workstreams/plan.md`, `sense-check.md`, `scope-release.md` and `amend-plan.md` **and** Otto dev's effective planning override (`dev/agent/shared/workstreams/plan.md`, bound by `[guidance.replacements]` in [`dev/otto.toml`](../../../dev/otto.toml)) so a single raw idea is the only input: parallel `N` prior-art and placement scouts, a draft, then `otto new sense-check <target>-plan-r1 --template plan` (release scope with `--template release`, taste with `--template taste`, a workspace-local check with `--template <custom>`), the judge route read from the workspace's `model-routing.yaml` through the existing `resolve_route(route, model=override)` ([`otto/runtime/routing.py`](../../../otto/runtime/routing.py)) — honouring a caller-specified model with no hardcoded model id — then a durable `sense-checks/` record, every non-owner finding disposed inline, and the owner interrupted **once** only for a blocking product decision. The output is the opened queued project pack PR wired into its lane. Reconcile `sense-check.md`'s missing `architecture_taste` reference by mapping its Lenses 3 and 5 onto the existing `S` and `T` routes plus a `model=` override, rather than inventing a route.

**Non-goals (do not absorb):**

- **No second review engine.** Reviews, review counters, custody and qualification stay with the software development template's release and lane workflow (`SW R1.*`). This project adds a record kind, a relation, a few templates, one validation rule and one generalized creator.
- **No kind-specific command.** `otto new <kind> <slug>` is generalized from the existing project creator, not duplicated per kind: the record kind, its headers and its `templates/<kind>/` directory are all declared, so no `sense-check` branch exists in code and `otto new project <slug>` keeps working unchanged.
- **No re-encoding the target in the path.** Alongside-target directories (`projects/*/sense-checks/`) are rejected: they would store the typed link twice and drift.
- **No `Date` header, no round header.** Git records the date; the filename records the round.
- **No touching the delivery schema.** `templates/delivery/declarations.toml` remains the three-kind release/lane/project schema.
- **No work of other lanes.** OTTO-only routing, allocation and cost stay where they are; this project consumes `resolve_route` and `model-routing.yaml` read-only.

## Existing work and decision

Reuse what the workspace already has rather than adding a parallel mechanism. The record layer is one declarative reader: compact `[kinds.<name>]` and `[[relation_kinds]]` in [`otto/config.py`](../../../otto/config.py), the record/relation batch in [`otto/records.py`](../../../otto/records.py), and the fixed `[checks]` registry in [`otto/checks.py`](../../../otto/checks.py). The template layer is the packaged `OrganisationTemplate` bundle ([`otto/templates.py`](../../../otto/templates.py)) whose `_SOFTWARE_V1.declarations`/`.documents` already compose declaration fragments and inherited documents into a fresh workspace. The precedent for a declared non-project record root sitting *beside* delivery is [`templates/hub/declarations.toml`](../../../templates/hub/declarations.toml). Sense-checking itself already exists as prose: [`guidance/workstreams/sense-check.md`](../../../guidance/workstreams/sense-check.md) (three tiers, seven lenses, two judge routes) and [`guidance/workstreams/plan.md`](../../../guidance/workstreams/plan.md) — both prose-only, with no record kind, no typed target and no check. Evidence today is a bare directory convention (`projects/*/evidence/`, `releases/*/evidence/`).

The decision is the lean architecture the two sense-checks narrowed, plus one owner enhancement: **one declared kind, one typed target edge, one file glob, three built-in templates, one custom path, one validation rule and one generalized record creator.** The [templates lane](../../releases/organisations/briefs/templates.md) is the owner: TM-5 already owns "one sense-check workstream that the three current copies extend", and the design sends the homeless sense check into the software development template. SW R1's promotion of the release-level `sense-check` rail into `_SOFTWARE_V1` is the sibling this project builds beside, not against.

Astra and Opus 5.5 both returned `HOLD` on the first draft; every finding and every cut is adopted and recorded verbatim in [evidence/sense-check-astra-opus.md](evidence/sense-check-astra-opus.md), with the dispositions in [inputs.md](inputs.md#planning-evidence). One later owner enhancement supersedes Opus's "no new CLI" cut: the existing `otto new project` creator is generalized to `otto new <kind> <slug>` rather than left project-only, so the sense-check scaffolding is one data-driven seam and not a hand-filled file. That enhancement is folded into [tasks.md](tasks.md) and recorded against its cut.

## Sequence and readiness

`SC-1 → RS1 → SC-2 → SC-3 → R`. SC-1 freezes the contract every later card reads — the kind, the `checks` relation, the header set, the `templates/<kind>/<variant>.md` convention, the three built-in templates, the custom variant, the disposition rule, the generalized `otto new <kind> <slug>` creator and the two-workspace witness — so RS1 reviews it before anything consumes it. SC-2 then ships the declaration fragment, the Markdown templates, the generalized creator and the `otto check` rule on top of the frozen contract. SC-3 folds the packaged and effective planning guidance into the one-shot flow and rehearses it blinded. R is the final independent review before integration. The critical path is the whole chain; there is no parallel branch, so the run is five stops and two reviews. Each card is small and single-purpose: SC-2 is declaration, templates, creator and validation, SC-3 is guidance.

Dependencies: a two-workspace witness (`banodoco/otto` and `banodoco/astrid-dev`) must use the kind before it is promoted; the flow consumes the workspace's `model-routing.yaml` and `resolve_route` read-only; the lane must hold the brief before any `GO`. Recording this plan authorizes nothing.

## Interfaces and handoff

**Consumes:** the one configuration loader in [`otto/config.py`](../../../otto/config.py) (compact `[kinds.*]` and `[[relation_kinds]]`); the record/relation reader in [`otto/records.py`](../../../otto/records.py); the check registry and policy hook in [`otto/checks.py`](../../../otto/checks.py); the `OrganisationTemplate` bundle with `_SOFTWARE_V1.declarations`/`.documents` in [`otto/templates.py`](../../../otto/templates.py); `resolve_route(route, *, model=...)` and the workspace's `model-routing.yaml`; the delivered release/lane/project schema in [`templates/delivery/declarations.toml`](../../../templates/delivery/declarations.toml) (read-only, untouched).

**Produces:** a declared `[kinds.sense-check]` kind and a `checks` relation, shipped as `templates/sense-check/declarations.toml` and composed through `_SOFTWARE_V1`; three built-in question templates under `templates/sense-check/` and a workspace-local custom variant at the same path; a **generalized** `otto new <kind> <slug> [--template <variant>]` creator replacing the project-only special case, with `otto new project <slug>` kept backward-compatible; an `otto check` rule that validates the target reference, the `HOLD`/blocking rule and blocking-finding disposition; and updated packaged and dev-effective planning, release-scope and amendment guidance that runs the idea-to-queued-project loop. The exact revisions, retained files and integration destination are recorded in [inputs.md](inputs.md#source-identities).

## Completion

- **Observable result:** a workspace can scaffold a check with `otto new sense-check <target>-plan-r1 --template plan` and get a record with the required headers and template sections that passes `otto check`; `otto check` resolves its `Target` to exactly one project, lane or release, refuses a `HOLD` with no blocking finding, and refuses a close with a blocking finding still `open`; the same templates serve an Otto-authored check and a workspace-local `<custom>.md`; the generalized creator also scaffolds any other declared kind (`postmortem`) with no `sense-check` branch; and a single idea shared with an agent produces a queued project pack through the documented flow.
- **Evidence:** SC-1's frozen contract with its two-workspace witness; SC-2's focused `otto check` runs over a valid record and over each refusal (unresolved target, empty-`HOLD`, undisposed blocking finding, a non-blocking warning); SC-3's blinded end-to-end rehearsal on `banodoco/otto` and the `banodoco/astrid-dev` fixture, including a refused target, an unresolved blocker, a safe re-run (`r1` → `r2`) and an unavailable route.
- **Negative cases:** an unknown target ref, a `HOLD` with no blocking finding, a blocking finding left `open` at close, a duplicated round, a malformed kind name, an unavailable judge route, and an undeclared kind or missing `templates/<kind>/<variant>.md` are each refused and named; `otto new project <slug>` is unchanged.
- **Limits:** the proofs use two real workspaces as witnesses and local fixtures, not a production multi-tenant fleet; the flow is guidance plus one validation rule and one generalized creator, and it does not itself publish a package, move a consumer pin or launch a lane.
- **Integration boundary:** this proves the kind, the templates, the generalized creator and the flow in Otto dev and the astrid-dev fixture; it does not touch `templates/delivery`, publish a package or authorize any consumer change.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:guards-not-in-the-package | supporting |
