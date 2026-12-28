# Evidence — Astra and Opus 5.5 sense-checks

[Plan](../plan.md) · [Inputs](../inputs.md) · [Tasks](../tasks.md)

Two independent frontier sense-checks judged the first draft of this project and its placement in the [templates lane](../../../releases/organisations/briefs/templates.md) (`#133`). Both returned `HOLD`. Every finding and every cut below is **adopted**; where a later owner enhancement supersedes one cut's guard it is marked **superseded by owner**, and the dispositions are recorded against each item. The design reflected in [plan.md](../plan.md) is the folded result.

For readability every request and reply is quoted verbatim inside a fenced block; the surrounding prose is the record of disposition.

## Check 1 — Codex GPT-6.3 Astra (technical plan)

**Route:** `plan_judgment` (Astra, read-only, independent). **Baseline:** `banodoco/otto@c1d7b14`. **Verdict:** `HOLD`.

### Request, verbatim

```
You are **GPT-6.3 Astra** sense-checking a proposed new **`banodoco/otto`** project: **`Structured Sense-Checks` (`dev/projects/structured-sense-checks/`)** and its placement in the **`templates` lane (`#133`, `dev/releases/organisations/briefs/templates.md`)**.

Inspect in `/Users/peteromalley/Documents/Otto-Development/dispatch-1213/otto`:
- `templates/delivery/declarations.toml` and `otto/templates.py` (`_SOFTWARE_V1` / `OrganisationTemplate`)
- `dev/releases/organisations/briefs/templates.md` & `dev/projects/organisation-templates/tasks.md` (`TM-5`) & `dev/projects/software-development-template/tasks.md` (`SW R1.*`)
- `guidance/workstreams/sense-check.md`, `guidance/workstreams/plan.md`, `dev/model-routing.yaml`

PROPOSAL:
- Add one declared record kind (`[kinds.sense_check]`) inherited via `"software"` template, stored beside projects/lanes/releases (choose cleanest non-colliding path!).
- Plain-Markdown question templates (`templates/sense-checks/<kind>.md`) for built-in types + workspace-local custom templates.
- Thin scaffolding (`otto new sense-check <target> --kind <kind>`) + `otto check` validation of target ref, verdict (`ACCEPT|HOLD`), and blocking-finding disposition.
- Update `guidance/workstreams/plan.md` so an agent given an idea runs: parallel prior-art scouts (`N`) → draft → sense-check using template + declared judge models from `model-routing.yaml` (or caller-specified override models) → durable record → dispose findings → queue into lane!
- Queue in **`templates` lane (`#133`, `organisations` release)** behind `TM R1.1–R1.9` & `SW R1.1–R1.9` (`Status: queued`, NOT launched yet).

RETURN A STRUCTURED SENSE-CHECK IN <=360 WORDS:
- **Verdict:** `ACCEPT` or `HOLD`
- **Numbered Findings (each `BLOCKING` or `NON-BLOCKING`)** citing exact files/lines in `banodoco/otto`:
  1. Non-colliding path/glob for `[kinds.sense_check]` so existing `evidence/*.md` files don't break `otto check`!
  2. Which check types fit `[kinds.sense_check]` cleanly vs should stay separate (`card-check` / `end-of-project`)?
  3. Exact lane placement (`templates` `#133`) & overlap with `SW R1.2–R1.8` / `TM-5`!
  4. Smallest 4–6 card DAG (`SC-1..SC-N`, `RS1`, `R`) to ship both structured sense-checks AND the one-shot idea-to-plan + model-selection workstream cleanly!
```

### Response, verbatim

```
**Verdict: HOLD** — the project belongs in Templates, subject to three corrections before admission. Reviewed `banodoco/otto@c1d7b14`.

1. **BLOCKING — Record declaration and discovery.** Otto rejects underscores in kind names (`otto/config.py:806–810`). Use `[kinds.sense-check]`, `name = "sense-checks"`, `files = ["sense-checks/*.md"]`, with workspace-root filenames `<target-kind>-<slug>-<check>-<round>.md`. Never glob `evidence/*.md`. IDs default to stems and duplicates fail (`otto/config.py:828–834`, `otto/ids.py:134–141`). Ship a separate `templates/sense-checks/declarations.toml` through `_SOFTWARE_V1.declarations` and Markdown through `.documents` (`otto/templates.py:1354–1363`). Declare an exactly-one target relationship permitting project, lane or release. Delivery's existing schema assumes three kinds (`otto/delivery.py:171–176`).

2. **NON-BLOCKING — Check taxonomy.** Include technical plans, amendments, cross-plan dependencies, release scope, lane sequencing and advisory UX/editorial taste. Treat seven lenses as selectable questions (`guidance/workstreams/sense-check.md:39–70`). Keep `card-check` with readiness (`otto/cli.py:706`) and `end-of-project` correctness with budgeted R review (`guidance/workstreams/review.md:85–95`).

3. **BLOCKING — Placement and ownership.** Queue `dev/projects/structured-sense-checks/` third under `organisations/templates` #133, `Status: queued`, behind TM R1.1–9 and SW R1.1–9. SW R1.9 already merged. Obtain owner scope approval, establish two workspace witnesses and add the `includes-project` relationship. Preserve T1 and withhold launch (`dev/releases/organisations/briefs/templates.md:43–62,86–87,107–114,123–128`). Reuse TM-5 discovery and SW's release guidance promotion. Leave review counters, custody, qualification, auto-merge and bootstrap handoff with SW (`dev/projects/{organisation-templates,software-development-template}/tasks.md:30,36–43`).

4. **BLOCKING — Six-card DAG and effective routing.** Otto dev replaces packaged planning guidance (`dev/otto.toml:27`). Required `architecture_taste` is missing (`guidance/workstreams/sense-check.md:67–69`, `dev/model-routing.yaml:45–99`).

   - **SC-1 → RS1** — Freeze schema, witnesses, disposition rules and routing contract. Independent review.
   - **RS1 → SC-2 ∥ SC-3** — Declarative validation and scaffolding alongside packaged/local question resolution.
   - **Both → SC-4 → R** — Update packaged and effective planning guidance. Rehearse parallel N scouts → draft → fresh routed judges → durable verdict → reasoned dispositions → authorized queue. Preserve caller pins and independence (`otto/runtime/allocation.py:1015–1025`). Test refused targets, unresolved blockers and unavailable routes. Final independent review (`guidance/workstreams/plan.md:121–127`).
```

### Findings and dispositions

| # | Blocking | Where | Smallest fix | Disposition |
| --- | --- | --- | --- | --- |
| A1 | **yes** | kind name and glob ([`otto/config.py`](../../../../otto/config.py)); shipping seam ([`otto/templates.py`](../../../../otto/templates.py)); delivery schema ([`otto/delivery.py`](../../../../otto/delivery.py)) | `[kinds.sense-check]` (kebab-case), `name = "sense-checks"`, `files = ["sense-checks/*.md"]`, workspace-root filename `<target-kind>-<slug>-<check>-<round>.md`; ship a separate `templates/sense-checks/declarations.toml` through `_SOFTWARE_V1.declarations`; declare an exactly-one target permitting project, lane or release; never glob `evidence/*.md` | **Adopted.** The plan names the kebab-case kind, the single `sense-checks/*.md` glob, the separate declaration file and the exactly-one `checks` target; the delivery schema is left untouched. |
| A2 | no | taxonomy ([`guidance/workstreams/sense-check.md`](../../../../guidance/workstreams/sense-check.md)); readiness ([`otto/cli.py`](../../../../otto/cli/__init__.py)); review ([`guidance/workstreams/review.md`](../../../../guidance/workstreams/review.md)) | Cover technical plans, amendments, cross-plan dependencies, release scope, lane sequencing and advisory taste; treat the seven lenses as selectable questions; keep `card-check` with readiness and `end-of-project` correctness with the budgeted `R` review | **Adopted.** Three built-ins (`plan`, `release`, `taste`) with lane-rehearsal and 7-lens blocks inside `plan`; `card-check` stays in `otto task ready` and `end-of-project` stays in `R`. |
| A3 | **yes** | placement and ownership ([lane brief](../../../releases/organisations/briefs/templates.md); [TM tasks](../../../projects/organisation-templates/tasks.md); [SW tasks](../../../projects/software-development-template/tasks.md)) | Queue third under `#133`, `Status: queued`, behind `TM R1.1–9` and `SW R1.1–9`; owner scope approval; two witnesses; add `includes-project`; preserve `T1`; withhold launch; reuse TM-5 discovery and SW's guidance promotion; leave reviews, custody, qualification, auto-merge and bootstrap with SW | **Adopted.** The pack queues third on `#133` as `Status: queued`; the lane brief gains the `includes-project` row; the plan's non-goals leave reviews, custody, qualification and auto-merge with SW. |
| A4 | **yes** | guidance override ([`dev/otto.toml`](../../../../dev/otto.toml)); missing route ([`guidance/workstreams/sense-check.md`](../../../../guidance/workstreams/sense-check.md), [`model-routing.yaml`](../../../model-routing.yaml)); DAG | Freeze schema, witnesses, disposition and routing in one card, review it, then build validation and effective guidance; test refused targets, unresolved blockers, unavailable routes; final review | **Adopted, simplified.** The contract is frozen in SC-1, reviewed in RS1, then SC-2 (validation and templates) and SC-3 (guidance and the effective override) run in sequence and R closes — a five-card chain, not six (see Opus O2/O4). The `architecture_taste` reference is reconciled onto `S`/`T` plus a `model=` override rather than added as a route (Opus O3). |

## Check 2 — Claude Opus 5.5 (elegance and anti-overengineering)

**Route:** `aws/us.anthropic.claude-opus-5-5`, read-only second opinion. **Baseline:** the Astra-folded design at `banodoco/otto@c1d7b14`. **Verdict:** `HOLD` (one blocking contract conflict).

### Request, verbatim

```
You are **Claude Opus 5.5** giving a crisp second-opinion sense-check for **elegance and anti-overengineering** on a proposed new **`banodoco/otto`** project: **`Structured Sense-Checks` (`dev/projects/structured-sense-checks/`)** AFTER folding in Codex GPT-6.3 Astra's 4 code-grounded findings (`banodoco/otto@c1d7b14`).

REVISED PROPOSAL (incorporating Astra's code catches):
1. **Record kind:** `[kinds.sense-check]` (kebab-case — Otto rejects underscores at `otto/config.py:806-810`), shipped as a separate `templates/sense-checks/declarations.toml` via `_SOFTWARE_V1.declarations` (leaving `templates/delivery/declarations.toml`'s 3-kind schema untouched!).
   - Stored beside project/lane/release in non-colliding subdirs (`projects/*/sense-checks/*.md`, `releases/*/sense-checks/*.md` with unique stem `<target-kind>-<slug>-<check>-<round>.md`) OR workspace-root `sense-checks/*.md` — **which is more elegant?**
   - Typed `Target` relation (`checks`: exactly-one target of `project | lane | release`), minimal headers (`Kind`, `Target`, `Baseline`, `Reviewer`, `Verdict: ACCEPT|HOLD`, `Date`), `## Questions` + numbered `## Findings` with `blocking: yes|no` + `disposition`.
2. **Templates + Custom Checks:** Built-in Markdown question templates shipped under `templates/sense-checks/*.md` (project scope, amendment, cross-plan sequencing, release scope, 7-lens selectable questions, lane rehearsal, UX/editorial taste; keeping `card-check` in `otto task ready` and `end-of-project` correctness in budgeted `R` review). Workspace-local custom templates drop into the workspace's `sense-checks/templates/<custom>.md` (zero code).
3. **One-Shot Idea-to-Queued-Project Planning Flow (`SC-4`):** Wire `guidance/workstreams/plan.md` (+ Otto dev's replacement!) so an agent given an idea runs: parallel `N` scouts for prior art & placement → draft → scaffold sense-check template → invoke fresh judge(s) via existing `resolve_route(route, model=override)` (`otto/runtime/routing.py:580-601`, using `model-routing.yaml` defaults + adding missing `architecture_taste` route, or caller-specified override models!) → durable sense-check record → dispose every finding → open queued project pack PR wired into the right lane.
4. **Queue Placement:** 6-card DAG (`SC-1 → RS1 → SC-2 ∥ SC-3 → SC-4 → R`), `Status: queued`, placed 3rd in **`organisations/templates` (`#133`)** behind `TM R1.1–R1.9` and `SW R1.1–R1.9` (preserving T1, NOT launched yet).

ANSWER IN <=280 WORDS:
- **Verdict:** `ACCEPT` or `HOLD`
- **3 Sharpest Elegance / Anti-Overengineering Calls:** (1) alongside-target `*/sense-checks/` vs root `sense-checks/`, (2) any unnecessary machinery to cut from `SC-1..SC-4`, (3) what makes the "share an idea with a subagent → end-to-end planning + sense-check" UX genuinely effortless instead of bureaucratic!
```

### Response, verbatim

```
**Verdict: `HOLD`.** One blocking contract conflict, and it is cheap to fix. You list a cross-plan sequencing template, but the `Target` relation is "exactly one of project | lane | release". A check that spans several projects has no single target. Fix: point sequencing checks at the **lane** they share, since sequencing is decided at the lane. Once that is done, this is an `ACCEPT`.

**1. Use root `sense-checks/`.** The typed `Target` header already links each check to what it judges. Nesting checks under `projects/*/sense-checks/` would store that link a second time in the path, and the two can drift apart. Lanes probably don't have their own directories either [INFERENCE], so alongside-target storage would be uneven anyway. Root storage needs one glob and one listing. Use the stem `<target-slug>-<check>-r<n>.md`, and keep the round in the filename only, not also in a header. Put custom templates in a workspace `templates/sense-checks/`, the same path as the built-in ones. That gives one convention for both and keeps templates out of the records directory.

**2. Cuts:**
- **Templates:** ship 3 built-ins (plan, release, taste). An amendment check is just a plan check with a new `Baseline`. Lane rehearsal and the 7-lens questions can be optional sections inside the plan template.
- **Routes:** don't add `architecture_taste`. Use existing `S` or `T`, plus `model=` override.
- **Headers:** drop `Date`, since git already records it.
- **Cards:** merge `SC-2 ∥ SC-3`. That leaves `SC-1 → RS1 → SC-2 → SC-3(flow) → R`, 5 cards.

**3. What makes it effortless:**
- **The idea is the only input.** The agent picks the template from the target kind, the route from `model-routing.yaml`, and the lane from the placement scout, without asking.
- **The user is interrupted only once**, for blocking findings that need a product decision. The agent settles the rest of the dispositions inline in the record.
- **One output:** the PR link, the verdict, and any open decisions, each in a line.
- **Reruns are safe.** Running it again raises the round number rather than duplicating records.
- **No new CLI.** Keep it as guidance in `plan.md`.
```

### Findings and dispositions

| # | Kind | Call | Disposition |
| --- | --- | --- | --- |
| O1 | **BLOCKING** | A cross-plan sequencing check has no single `project \| lane \| release` target; point it at the shared **lane** (or release) that owns the ordering | **Adopted.** The plan states an exactly-one `checks` target and sends cross-plan sequencing checks to their governing `lane` or `release`; the contract in SC-1 fixes it. |
| O2 | cut | Store records at the workspace root (`sense-checks/`) with the typed `Target` header carrying the link; keep the round in the filename only; put custom templates at the same path as the built-ins | **Adopted.** Root `sense-checks/*.md`, round in the filename only. One template path for built-in and custom, generalized to `templates/<kind>/<variant>.md` (directory named for the record kind), so `templates/sense-check/{plan,release,taste}.md` and a workspace-local `templates/sense-check/<custom>.md` read the same way. |
| O3 | cut | Do not add an `architecture_taste` route; use the existing `S` or `T` plus a `model=` override | **Adopted.** SC-3 maps Lenses 3 and 5 onto `S`/`T` with a `model=` override; no route is added. |
| O4 | cut | Drop the `Date` header (git records it) and merge `SC-2 ∥ SC-3`, leaving five cards `SC-1 → RS1 → SC-2 → SC-3(flow) → R` | **Adopted.** The header set is `Kind`, `Target`, `Baseline`, `Reviewer`, `Verdict`; [tasks.md](../tasks.md) holds the five-card chain. |
| O5 | cut | Ship three built-in templates (`plan`, `release`, `taste`); an amendment is a plan check with a new `Baseline`; lane rehearsal and the seven lenses are optional blocks in `plan` | **Adopted.** Three built-ins at `templates/sense-check/`; the amendment/rehearsal/7-lens questions are optional blocks inside the `plan` template. |
| O6 | refinement | Make the flow effortless: the idea is the only input; interrupt the owner once, for blocking product decisions only, and dispose the rest inline; one output line (PR, verdict, open decisions); re-runs raise the round; no new CLI | **Adopted, with one clause superseded by the owner.** SC-3 encodes the effortlessness, the single interruption, the re-run round increment and the one output line. The "no new CLI" guard is superseded: the owner directed that the existing `otto new project` creator be **generalized** to `otto new <kind> <slug> [--template <variant>]` for any declared kind with `templates/<kind>/<variant>.md`, keeping `otto new project <slug>` backward-compatible, with a second trivial kind (`postmortem`) proving no `sense-check` branch. |

## Convergence

Both readers put the project in the templates lane (`#133`) and both returned `HOLD` on the first draft. Astra supplied the code-grounded corrections (kebab-case kind, the `sense-checks/*.md` glob, the separate declaration file, the exactly-one target, placement and ownership, the effective-guidance override); Opus supplied the contract correction (the cross-plan sequencing target) and the cuts that leave five cards and one generalized creator rather than a per-kind command. Every item above is adopted; the folded design is in [plan.md](../plan.md) and the decisions awaiting the owner are in [inputs.md](../inputs.md#owner-decisions).
