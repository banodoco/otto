---
description: Take a codebase inventory and a Technical Philosophy through the dual-model critique to an owner-approved, executable Otto refactor lane and pack set.
skill: true
applies_to: leader, orchestrator, manager
---

# Architecture audit and refactor lane

## When to use

When a codebase inventory and a technical philosophy already exist and the owner wants a real refactor to follow from them, or when an existing refactor lane's brief no longer matches the architecture the inventory describes. Use it to convert evidence into an executable, taste-checked refactor lane, not to invent new inventory facts or to run the refactor itself. If the philosophy is missing or stale, do [the technical philosophy](technical-philosophy.md) workstream first.

## Outcome

An owner-approved Otto release/lane brief and its project packs (`plan.md`, `inputs.md`, `tasks.md`) whose refactor scope was set by two independent read-only critiques — Astra on plan judgment and Opus on taste — that worked only from evidence dossiers and the Technical Philosophy, and whose convergence closed with an `ACCEPT`. The lane cites the exact capability and code-unit IDs it will unify or delete, names what dies, and is ready for `otto check` and normal lane delivery.

## Inputs

The frozen inventory (`otto-inventory.json`), the deterministic extra signals (`extra-signals.json`) and the holistic surfaces (`otto-surfaces.json`) this suite produces ([the inventory workstream](codebase-inventory.md)); the workspace `technical-philosophy.md` and `vision.md`; the owner's refactor goal and any recorded scope decisions; and the current Otto release and lane records. Every claim a dossier carries must resolve to an exact `path:line` or a named inventory field. The workspace's `model-routing.yaml` names the routes: DeepSeek does the code reading on the default flush route, Astra binds `plan_judgment`, and Opus binds the taste route.

## Procedure

### 1. Split the labor by what each role is allowed to see

Fix the division before any critique starts, and keep it for the whole lane. This is the whole point of the workstream: the expensive judgment roles never read raw source.

| Role | Reads | Produces | Never does |
| --- | --- | --- | --- |
| **DeepSeek (`N`)** | the raw snapshots, inventory JSON, CSVs, the holistic surfaces and git history | the five evidence dossiers and every fact lookup | architecture verdicts or taste rulings |
| **Astra (`S`)** | the dossiers and the Technical Philosophy | the plan-judgment critique (`ACCEPT`/`HOLD`, numbered findings) | grinds through raw source files |
| **Opus (`T`)** | the dossiers and the Technical Philosophy | the taste critique of the proposed end state | confirms code correctness or invariants |
| **Main / Lead** | the dossiers, both critiques, the philosophy and the owner's goal | the release/lane brief, the project packs and `review-stops.toml` rows; the convergence loop | debugs source or authors task code |

Any ad-hoc fact either judgment role needs is delegated back to an `N` scout, which returns a cited `path:line` recorded under [the narrow-facts contract](architecture-audit-and-refactor-lane/narrow-facts-template.md). Astra and Opus must never be given a raw source tree to browse; if one asks for a file, an `N` helper reads it and answers with the exact citation.

### 2. Compile the evidence dossiers with DeepSeek

Have `N` distill the raw inventory JSON, the deterministic extra signals and the holistic surfaces into five compact dossiers using [the dossier templates](architecture-audit-and-refactor-lane/dossier-templates.md). Each dossier is a few pages of claims, every claim carrying an inventory field or a `path:line`. The dossiers are the only code-shaped input the judgment roles receive; keep them complete enough that neither role needs the source, and no fuller.

### 3. Run the dual-model critique without cross-talk

Give Astra and Opus the same dossiers and the same Technical Philosophy, in parallel, under the exact input contract and prompts in [the dual-model critique](architecture-audit-and-refactor-lane/dual-model-critique.md). Astra judges on `plan_judgment` — is this the smallest change that reaches the outcome, and what does it make harder later. Opus judges on taste — is the proposed end state genuinely elegant, and does it unify identity, authority and evidence without collapsing lifecycle, execution or state. Neither role sees the other's answer, and neither sees the owner's goal restated as a conclusion; both get the evidence and the question.

### 4. Converge under a bounded loop

Main/Lead reads both critiques against the dossiers, more than once if needed, and drives the bounded convergence described in [the convergence loop](architecture-audit-and-refactor-lane/convergence-loop.md). Adopt or decline every finding with a one-line reason. Take only load-bearing owner forks — the choices where two defensible designs change the refactor's shape, cost or risk — to the owner with a recommendation. The loop runs as Otto's sense-check Tier 3 and two rounds of the parallel `S`+`T` pair, closing on the counted `RS<n>` plan-judgment stops and the counted `R` landing verification, with each `RT<n>` taste check as an uncounted Route `T` sense-check, until it returns `ACCEPT`.

### 5. Author the lane brief and project packs

Once accepted, author the native Otto records using [the lane and pack handoff](architecture-audit-and-refactor-lane/lane-pack-handoff.md): the release master (including its `RS0` fork and readiness table and its end-state budget), the lane brief, and one project pack per refactor with `plan.md`, `inputs.md` and `tasks.md`. Every refactor card cites the capability or code-unit ID it changes and names the code that dies. Add the counted convergence stops to the workspace's [review-stops manifest](architecture-audit-and-refactor-lane/convergence-loop.md#the-manifest). Then run [`verify_lane.py --lane-dir <lane>`](architecture-audit-and-refactor-lane/tools/README.md) and `otto check`, and confirm the project packs validate before any implementation starts.

Before the project packs are released for `Go`, run the [pre-`Go` operational stress-test](architecture-audit-and-refactor-lane/convergence-loop.md#pre-go-operational-stress-test), which negative-proves the four operational lenses — control and gate loss, process-global mutation and env bleed, identity and exclusion clash, and unbounded progress and clock bypass — against the authored project packs, including the Portfolio fit questions in the convergence loop.

Also before `Go`, run the design-mode [Craft Loop](architecture-audit-and-refactor-lane/craft-loop.md) Pass 0 over the ≤3 pinned seams, which rules on seam beauty — the shorter design that does not yet exist — that the operational stress-test cannot see.

## Completion

The lane exists as native Otto records; every refactor card traces to a dossier claim and a `path:line`; the counted `RS<n>` and `R` stops are recorded in the review-stops manifest with their routes and agreement prose while each `RT<n>` taste check is an uncounted Route `T` row; the owner has ruled on every load-bearing `RS0` fork; every Craft Loop Pass 0 ruling is recorded (each pinned seam `ADOPT` / `DEFER` / `DECLINE`); [`verify_lane.py --lane-dir`](architecture-audit-and-refactor-lane/tools/README.md) exits zero; and the convergence loop closed with a recorded `ACCEPT` on the exact brief. Making this lane available authorizes no implementation, release or repository change.
