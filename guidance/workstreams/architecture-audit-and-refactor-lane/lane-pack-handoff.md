---
description: Give the exact Otto release master, lane brief and project pack templates a refactor lane is authored into, and the otto check invariants it must pass.
skill: false
---

# Lane and pack handoff

Once the convergence loop returns `ACCEPT`, the Main/Lead authors the native Otto records. This page is the authoring contract: the release master, the lane brief, and one project pack per refactor, each with its `otto check` invariants. It mirrors Otto's release and lane delivery workstream and its plan workstream; it adds no new record kind.

## The four homes

Resolve the concrete paths from the workspace configuration rather than inventing names. With the default delivery composition the homes are:

| Home | Path | Accountable writer | Holds |
| --- | --- | --- | --- |
| Release master | `releases/<release>.md` | Lead, within the owner's delegation | outcome, scope, qualification bar, cut line, cross-lane rulings |
| Lane brief | `releases/<release>/briefs/<lane>.md` | assigned orchestrator | ordered project membership, start conditions, hosts, managers, reservations |
| Project pack | `dev/projects/<project>/` | accountable manager | `plan.md` owns scope, `inputs.md` owns decisions and review budget, `tasks.md` owns dependencies and proof |
| Task card | a row in `tasks.md` | manager owns the record; one reserved worker owns the candidate | exact permitted paths, base, outcome, route and proof |

An existing lane may keep its original path across releases; keep historical relationships readable.

## Release master template

```markdown
# <Release name>

**Outcome:** <one sentence: the served state this release reaches>

**Owner:** <role, session>
**Cut line:** <the commit or tag the release is frozen at>

## Scope

**Included:** <bulleted scope>
**Not included:** <bulleted exclusions>

## Lanes

| Lane | Delivers | Depends on |
| --- | --- | --- |
| <lane> | <what one lane must deliver before another proceeds> | <release or lane> |

## Rulings and readiness

No owner `GO`, active custody or publication authority is established by this record. Each load-bearing fork is a choice where two defensible designs change the refactor's shape, cost or risk, and every recommended default here is **proposal-only and not self-ratifying**: a non-default choice must name the exact cards it changes and trigger a replan/review gate before `Go`. Until a fork is ruled, its recommendation holds and the dependent project does not start.

| Fork | Question | Proposal-only default | Ruling | Blocks | Readiness |
| --- | --- | --- | --- | --- | --- |
| RS0-<k> | <the choice, stated as two defensible designs> | <the recommended default, labelled proposal-only> | _open_ | <project or card> | <project> held |

**Readiness.** <which project is safe to authorize and why, which forks each project is blocked on, and the rule that a project starts only on its own RS0 ruling plus its predecessor's `R` landing SHA.>

### Portfolio fit @ `<origin/main SHA>`

| Lens | Finding | Cards affected | Disposition |
| --- | --- | --- | --- |
| Custody | | | |
| Same seam, two owners | | | |
| Pays twice | | | |
| Custom: `<derived from codebase>` | | | |

## End-state budget

One checkable target per line, so Lens 5 can measure "dramatically simpler" rather than assert it. Each figure cites the dossier or narrow fact that grounds it; none is copied into the philosophy body.

| Budget line | Baseline (inventory) | End-state target |
| --- | --- | --- |
| <what shrinks> | <the inventory-grounded baseline> | <the checkable end-state figure> |

## Qualification and handoff

Every promise maps to a milestone, a claim, an accountable **adoption owner**, a **baseline → adoption tuple**, the **expected consumer LOC deleted**, and a requirement. Missing proof is `pending` or `blocked`; a dated owner disposition **defers** the claim and never counts as parity. The full consumer matrix is the qualification bar — the release does not cut until each row is `pass` or carries a dated owner disposition.

| Milestone | Claim | Adoption owner | Baseline → adoption tuple | Expected consumer LOC deleted | Requirement |
| --- | --- | --- | --- | --- | --- |
| <milestone> | <the falsifiable claim> | <consumer owner> | <baseline SHA → adoption SHA> | <consumer LOC removed> | <pass | pending | blocked | owner-disposition> |

## Decisions

<each cross-lane ruling once, with its date, condition and next action>
```

## Owner forks, readiness and the Go gate

The release master's **Rulings and readiness** table is the lane's spine, and it is authored before any project starts. List every load-bearing fork once with its `RS0-<k>` id, the question stated as two defensible designs, a **proposal-only** default, the project or card it blocks and the readiness state it holds. Three rules make it load-bearing rather than decorative:

1. **No self-ratifying defaults.** A default is a recommendation, not a decision. The record states plainly that no `GO`, custody or publication authority exists until the owner rules, so a recommendation can never be read as consent.
2. **Per-project readiness gating.** A project starts only on its own `RS0` ruling and its predecessor's `R` landing SHA on `main` — never on a mid-project card. State which project is safe to authorize first and why its work is neutral to the forks still open.
3. **The `Go` gate.** A non-default choice names the exact cards it changes and forces a replan/review gate before `Go`; listing a project authorizes no run, and each project starts only on the owner's launch message after its ruling is recorded. Before `Go`, run the [pre-`Go` operational stress-test](convergence-loop.md#pre-go-operational-stress-test) over the four operational lenses.

Once the lane is running, the post-`P3` [Craft Loop](craft-loop.md) sidecar runs parallel to `P4`: its `craft/craft-ledger.md` lives outside `--lane-dir` so `verify_lane.py` is untouched, and its `ADOPTED` rows land as cards inside the existing owning projects.

## Two-part consumer deletability and the adoption handoff

The lane never edits a consumer repository, so a framework card can only prove that its consumer-facing code is **deletable**, never that the deletion happened. Every consumer-felt claim is therefore proved in two parts, cover each consumer separately:

1. **Deletability.** The pinned checkout either works unchanged or **refuses cleanly** (the philosophy's invariant 8) against the new seam, and a throwaway proof branch of that checkout at its pinned SHA, with the superseded code deleted and rewired onto the public seam, passes parity.
2. **Adoption handoff.** The actual consumer edit executes as a named, **consumer-owned adoption handoff**, tracked on the release master's **Qualification and handoff** table with its owner, `baseline → adoption` tuple and expected LOC deleted. A framework card that only adds without naming the code that dies is refused.

So the release master carries a **Qualification and handoff** table with one row per consumer, and every row reads `pass`, `pending`, `blocked` or a dated `owner-disposition`. A row that is not `pass` **defers** its claim; it never counts as parity, and the release does not cut until every row resolves.

## Lane brief template

```markdown
# <Lane name> lane brief

**Release:** <release> · **Manager:** <role> · **Orchestrator:** <role>
**Board:** <address> · **Branch:** <ref>

## Membership

| Project | Manager | Depends on | Lands by |
| --- | --- | --- | --- |
| <project> | <role> | <release or project> | <order> |

## Start conditions

<what must be true before a project starts: its own `RS0` ruling recorded, its predecessor's `R` landing SHA on `main`, the written authority and the run-start record. This brief authorizes nothing; it queues a lane that starts only on the owner's launch message after the `Go` gate.>

## Hosts and bindings

<the resolved host, model and effort per route, from model-routing.yaml>

## Proof and landing

<the load-bearing join each project proves, the proof owner, and the landing order>

## Reserved decisions

<what this lane may not decide and who owns it>
```

## Project pack templates

Each refactor is one project pack. The three files are distinct: `plan.md` owns scope, `inputs.md` owns decisions and review budget, `tasks.md` owns dependencies and proof. Do not put scope in `tasks.md` or proof status in `plan.md`.

```markdown
# <Project name>

**Project:** <name>
**Goal:** <one sentence, the user's terms>
**Status:** <planning | active | done>
**Owner:** <manager role, under the lane orchestrator>
**Waiting on:** <external waits, named>

## Outcome and scope

**Included:** <bulleted; each item names the capability or code-unit ID it changes>
**Not included:** <bulleted exclusions>

## Existing work and decision

<what already exists, the critique that shaped this scope, and the owner's rulings with dates>

## Sequence and readiness

<the ordered waves; where the counted `RS<n>` and `R` stops fall and the uncounted `RT<n>` taste checks sit; the `RS0` fork this project waits on and the `Go` condition that releases it.>

## Interfaces and handoff

**Consumes:** <pinned inputs, with SHAs>
**Produces:** <the artifacts this project lands>

## Completion

<numbered, falsifiable completion statements; each with its focused proof and its limits>

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | <gap id> | <primary | supporting> |
```

```markdown
# Inputs — <Project name>

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** <owner quote, date, session>
**Prior art:** <each item labelled by how it is known: observed in code at a SHA, or unverified>
**Approach:** <the alternatives considered and the chosen one>
**Challenge:** <the sense-check and dual-model critique reports, by path>

**Review rounds:** <the `RS<n>` and `RT<n>` recommendation, and the owner's agreed number>

**Run start:** <the run record, accountable manager, branch at its SHA>

## Owner decisions

- [ ] **RS0-<k> <question>:** <options>. Recommended (proposal-only): <default>. Blocks <project>. <Decided: date, session | open>
- [ ] **Go:** the launch message naming the run start, recorded once the project's `RS0` ruling is in. <Date, session | pending>

## Source identities

| Source | Identity |
| --- | --- |
| <repo> | <SHA verified at dispatch> |

## References

<the philosophy, vision, dossiers and related projects>
```

```markdown
# Tasks — <Project name>

[Plan](plan.md) · [Inputs](inputs.md)

**Task ids:** <prefix-1 … prefix-N, RS<n>, RT<n>, R>
**Critical path:** <the shortest chain; name the earliest usable result on each edge>

**Test inventory:** <the existing tests this plan affects>

| Task | Route | Depends on | Scope | Focused proof |
| --- | --- | --- | --- | --- |
| <prefix-1> <outcome> | <N | X | S | T> | <dependency> | <exact paths> | <exact command or oracle> |
| RS<n> <review the load-bearing part, at most 1 round> | S | <prefix-n> | read-only | <the exact critique> |
| RT<n> <taste check the end state> | T | <prefix-n> | read-only | <the exact critique> |
| R <post-RS completion and landing verification, at most 1 round> | S | RS<n> | read-only | Verdict, package identity, receipt |
```

`tasks.md` is the plan alone, with no `Progress` column: a card's claim, hold, tick, evidence and review verdict are appended to the plan's task event ref `refs/otto/tasks/<plan>` (`otto task-events emit`), never committed here. A historical six-column pack stays readable — its `Progress` cell is read, never demanded — so an existing counted pack need not be rewritten.

## otto check invariants

Every pack must pass `otto check` before implementation starts. The generic checks that bear on this lane are:

| Check | Invariant |
| --- | --- |
| `markdown-links` | every relative Markdown link resolves inside the checkout |
| `link-anchors` | every linked heading exists in its target |
| `pack-shape` | the pack and its template files are well formed |
| `relationship-validity` | every declared relationship names a real target |
| `model-routing` | `model-routing.yaml` names a route for each of `N`, `X`, `S`, `T` |
| `skill-packages-current` | generated skill packages match their source (`otto skills build`) |
| `generated-views` | generated views match their source |
| review-limit guard | every project pack under `dev/projects` has a `scripts/review-stops.toml` entry, and each declared stop is a `tasks.md` row whose counter, when written, matches the counted form |

Two rules the guard enforces on a pack's review stops, so author them exactly: the manifest's `stops` and `routes` lists must be the same length with unique non-empty stop names, and each declared stop must appear as its `tasks.md` row. A pack on the event-backed contract writes **no committed counter** — the round is reserved and spent on the plan's task event ref `refs/otto/tasks/<plan>` (`otto task-events emit`). A historical six-column pack keeps its counter cell, which must be exactly `[ ] rounds used: 0 of 1` while the round is unspent, or its canonical linked receipt (`[x] [ACCEPT](https://github.com/banodoco/otto/issues/<n>#issuecomment-<m>) rounds used: 1 of 1`, or the `HOLD` equivalent) once spent; a malformed cell is refused. An `RT<n>` taste check is **uncounted**: it appears as a Route `T` row with no `rounds used` cell and is left out of the manifest, because the guard's `RS?\d*` grammar cannot count it. Ambiguous extra review wording is refused, so record a stop once and link it.

When a card performs a real file or directory move, do it in a disposable checkout with the opt-in `desloppify move SRC DST --dry-run` first, then grep for the string patch targets and prose links that named the old path, and repoint them in the same card.

- **Portfolio fit.** The Release Master carries a `### Portfolio fit @ <hex SHA>` block under `## Rulings and readiness` with the three required universal rows (`Custody`, `Same seam, two owners`, `Pays twice`) plus an optional fourth `Custom:` row, every `Finding`, `Cards affected` and `Disposition` cell non-empty; [`verify_lane.py`](tools/README.md) check 7 fails when the block or its hex pin is missing, and every open `RS0` fork pre-empted by active code appears in `Same seam, two owners`.
