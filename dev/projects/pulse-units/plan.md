# Pluggable measurement for `otto pulse`

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-pulse-units; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** Pluggable measurement for `otto pulse`

**Goal:**
- **Finish the plug-in point that already ships.** `[[surfaces]]` already binds a record kind's statuses, or a registered read-only reader, to the pulse steps `in-progress / in-review / accepted / live` (`otto/config.py`, `otto/surfaces.py`). `otto.pulse/2` only half uses it: it drops a record kind's `in-review` row, counts its `live` rows as "Merged product", and never lets a ticked card move a scope. Complete that seam instead of adding a second contract — and add no `PulseSensor` API and no pack-gated measurement, because none of the five workspaces this project measures selects a pack.
- **Keep the universal parts universal.** Scopes and their ancestry, windows, board asks and `NEEDS YOU`, the `INTERVENTION` lifecycle and its state words, stall words, cards read from `tasks.md`, GitHub pull requests opted in per workspace through `[[repos]]`, and the portfolio rollup stay in core and are read the same way for every workspace — software or not.
- **One additive key on the schema we already shipped.** Stay on `otto.pulse/2` and add exactly one optional top-level `units` key, **omitted when empty**, so a workspace that declares no surface emits JSON and a human render byte-identical to the `/2` baseline and **no strictly-old decoder of `/2` ever sees a key it does not know**. Every behavioural change is scoped to an **explicit per-workspace opt-in** (a declared `[[surfaces]]` reader); a workspace with no declaration is never touched.
- **One clock, one proof form, one stall rule.** One shared Git-history helper dates a status change to the commit that made it; one generic proof `expect: unit:<kind>/<id>=<status>` lets any workspace declare what it expects to change; one opt-in `stale_after` per status lets a workspace say how long is too long without core inventing a domain rule.
- **Absorb the duplicate, not the neighbour.** `momentum-and-stall-visibility` `MV-3` bundles the measurement contract with a projection witness and a stage axis. This project owns the **measurement/evidence contract alone** (`PU-6`); it deletes nothing of that pack's `otto task pulse`/`build_lead_digest` projection witness, its stage or reason mappings, or its `MV-1`/`MV-5` consistency (`PU-D3`).

**Status:** queued

**Owner:** Unassigned

**Estimate:** TBD — four ordered core cards (`PU-1`…`PU-4`), one review (`RS1`) and one taste read (`T`), then **two independent, owner-controlled adoption cards** (`PU-5` marketing, `PU-6` RM) that run in parallel. Size `PU-1` first; no card is startable without a lane brief and the owner's rulings on `PU-D1`–`PU-D3` in [inputs.md](inputs.md#owner-decisions). These are planning estimates, not measured elapsed work.

**Waiting on:** this is a **follow-up pack and blocks nothing in the current rollout.** The `otto.pulse/2` read, the `INTERVENTION` lifecycle and the `otto.pulse.portfolio/1` rollup keep shipping exactly as they are; every change here is additive, proved against the software output as a frozen baseline (`PU-1`), and **opt-in**. Before any card starts: the pre-greenlight `plan_judgment` sense-check of this pack recorded in [inputs.md](inputs.md#owner-decisions) and [tasks.md](tasks.md) must return `ACCEPT` on the exact head SHA, the owner must rule `PU-D1`–`PU-D3`, the `scripts/review-stops.toml` policy amendment that registers the pack must have landed (a candidate cannot widen its own coverage; see [inputs.md](inputs.md#source-identities)), and **greenlight itself requires a further, separate owner-approved amendment to that trusted-base manifest** that allocates the one `RS1` round (`stops = ["RS1"], routes = ["review"], counters = false`) — until that lands the pack stays declared exempt (`stops = []`) and no card may start. Task progress stays in [tasks](tasks.md); this document starts no card.

## Outcome and scope

`otto pulse` reads a workspace's heartbeat through one document, `otto.pulse/2`. It measures the model well when the workspace is a software repository and badly — or not at all — when it is not. The fix is not a new plug-in system: the declaration seam for exactly this already exists and is half-wired. This project finishes it.

### The verdict this pack implements

An independent design read by Opus 5.6 on 28 December 2026, over Otto at `ffea595a` plus the local marketing, RM (`2nd-Renaissance-Man`), astrid-dev and Hub configurations, returned **ACCEPT the direction, HOLD the framing**. The framing it rejected — a new `PulseSensor` plug-in API, and moving pull-request measurement into the delivery pack — would have added a second contract beside `[[surfaces]]` and gated measurement behind a pack selection no workspace makes. The findings that follow are the pack's scope; they are recorded here so a reviewer can check each one against the code rather than against prose.

### The five findings this pack answers

1. **Pack-gated measurement reaches nobody.** None of the five workspaces read (Otto dev, `astrid-dev`, marketing, RM and the Hub) declares `[[packs]]`. A sensor that requires the delivery pack would go dark in Otto's own workspace. Therefore: the plug-in point stays `[[surfaces]]`, which is opt-in per workspace and needs no pack selection.
2. **A non-software workspace cannot read as calmly quiet.** With no repository, no surface and no board, `_observe_sources` appends `no deliverable source declared` (`otto/pulse.py`) and the events read appends `no board declared: wakes, asks and blockers unread` (`otto/pulse_events.py`). Both feed `complete`, so the workspace reads `UNKNOWN` with `NEEDS YOU unread` permanently — the wrong answer, not merely missing nouns. `PU-3` fixes this with a built-in `card` surface and a boardless completeness rule, **behind the same opt-in** (a workspace that declares nothing still reads `UNKNOWN`).
3. **`otto.pulse/2` drops or mislabels surface rows.** An open row is only read as open when its change id contains `#` (`otto/pulse.py`), so a record kind's `in-review` rows vanish; `live` rows are counted into `merged_product` (`otto/pulse.py`), so a published post reads as a merged pull request; and `_verdict_state` (`otto/pulse.py`) moves a scope only on product merges, so a ticked card never makes anything `MOVING`. `PU-2` and `PU-3` fix all three.
4. **The record clock is wrong.** `_record_rows` (`otto/pulse.py`) prefers an authored `Updated`/`updated_at` field and otherwise dates a record by the last commit touching its file. Fixing a typo in a `done` record therefore reads as new output. `PU-1` dates the *transition*, from the commit that changed the status, over the record's **stable unit identity** — never the file's path or its last-edit time — and the authored `Updated` field is **no longer consulted** (a change to it with no status change is not a transition).
5. **This project already exists.** `momentum-and-stall-visibility` card `MV-3` is a "software template adapter and a non-software witness". Left alone, two projects own one contract. `PU-6` records the split (`PU-D3`).

### What stays universal in core

Nothing in this list becomes a plug-in, a template arm or an opt-in: the `ScopeGraph` ancestry and scope resolution; windows and the observation instant; board asks, `NEEDS YOU`, waiting-on and the stall words; the `INTERVENTION` lifecycle, its field grammar and its state words; cards read from `tasks.md` table rows; GitHub pull requests, already opted in per workspace through `[[repos]]`; and the `otto.pulse.portfolio/1` rollup. Cards are not software-specific — the marketing loop and RM both keep `tasks.md` — and a pull request is a Git-host fact that `[[repos]]` already switches on per workspace, so neither moves out of core. Marketing's Posts grammar and its `Deliverable` validation, and RM's deliverable-repo entry, are **not** core: they live in those workspaces' own adapters (below).

### The three additive core changes

Nothing else is added. The pack **stops before `PU-1` starts and again at each adoption card** if any core concept is needed beyond the three below — see `Stop rule` in [tasks.md](tasks.md), which now covers any new trust boundary, permission mechanism or wire contract, not only a fourth field at `PU-5`.

1. **One transition clock — `record_transitions(paths, parse, since, end)`.** One helper reads Git history and answers, per **stable unit identity** (the record's declared id, not its file path and not its last-edit timestamp), which commit changed a record's status and to what, so a status change is dated to its own commit rather than to the file's last edit. It has exactly three callers, all in this pack: record kinds (`PU-2`), the marketing Posts reader (`PU-5`) and today's `_git_ticks` (`otto/pulse_events.py`, `PU-1`). The walk is **batched and bounded**: one `git log --first-parent --name-status` pass over the window, and one batched content read per commit (`git cat-file --batch`, or `git show` restricted to the changed paths) — **never two subprocesses per changed file per commit**. It separates the **standing inventory** (what is current) from **transition history** (what moved in the window), and it distinguishes a **genuine unit creation** (a status where the identity did not exist) from an **unreadable or failed parent read**: a failed `git show` at a revision is reported as `coverage: unknown` for that identity, **not** as an empty table (today `_git_ticks` treats a failed `git show` as an empty table, which fabricates a creation or a deletion). A shallow or truncated history reports the same gap rather than a fabricated instant.
2. **One optional top-level `units` key.** Surface rows leave `merged_product` and appear under their own nouns, read from the declaration, so no label configuration is needed. The key is a **nested object**, not a flat list, and is omitted entirely when it would be empty (the same way `to_dict` already drops empty per-row fields), so a workspace that declares no surface — every workspace today — emits byte-identical JSON and an identical render. Its exact shape, its `raw_status` preservation and its bounded serialization are fixed in `PU-2` (below). The internal name is `units`; on screen a person reads `posts`, `cards` or whatever their declaration calls them.
3. **One generic proof form and one opt-in stall rule.** `expect:` accepts `unit:<kind>/<id>=<status>` beside the existing `pr:` and `card:` forms (`PU-4`), the transition must **strictly post-date** the intervention, an unknown unit is refused, and a `unit:` proof — and a `stale_after` duration — may look back up to **7 days**, independent of any display window. Where a mixed expectation includes any legacy `pr:` or `card:` proof, the whole expectation keeps today's **12-hour** ceiling. `stale_after` is an optional per-status duration on a surface, reported through the existing `JAMMED` state; a status with no `stale_after` never stalls.

#### The `units` wire and evidence contract (`PU-2`)

`units` is one object on `otto.pulse/2` with three keys — the current **standing inventory**, the window **transitions**, and the read's **coverage** — plus a deterministic **`omitted`** accounting when the document would exceed its size ceiling:

```json
"units": {
  "inventory":   [{"unit": "post/pom-x/creative-work", "kind": "post", "raw_status": "approved",
                   "step": "accepted", "scope": "projects/pom-x", "since": "2026-12-04T11:20:00Z"}],
  "transitions": [{"unit": "post/pom-x/creative-work", "kind": "post", "raw_status": "posted",
                   "step": "live", "at": "2026-12-20T09:03:00Z", "commit": "<sha>"}],
  "coverage": "complete",
  "omitted": {"inventory": 0, "transitions": 0}
}
```

Each row carries the **unit identity** (`unit`, the `<kind>/<id>` form a `unit:` proof names), its `kind`, the **`raw_status`** the reader reported, the **mapped `step`**, its **scope attribution** (`scope`, or `null` when the declaration attributes none), and — for inventory rows — the `since` commit time; transition rows carry the `at` time and the `commit`. `inventory` is the current standing state; `transitions` is what moved inside the observation window; the two are never conflated. `coverage` is `complete` or `unknown` (a failed parent read, a shallow clone, or a missing reader). `raw_status` is **preserved through `Surface` and `_observe_sources`** so two raw statuses that map to one step stay distinguishable for a `unit:` proof and for `stale_after`.

The document is **bounded**: `inventory` and `transitions` are each capped (a fixed row limit, ordered deterministically by unit identity then commit time), and every dropped row is counted in `omitted`, so the serialized `otto.pulse/2` stays **under 100 KB** no matter how many units a workspace declares. Unit evidence is **strictly separated from pull-request evidence before both event collection and projection**: **both the `accepted` and the `live` surface rows stop entering PR merge accounting** (`merged_product`), not only `live` rows. A unit id that contains `#` therefore makes **zero** GitHub requests, and a mixed read that contains both `pr:` evidence and unit rows reconciles with **zero double-counting**.

### What is deliberately not built

- **No second plug-in contract.** No `PulseSensor` API, no pack selection, no per-workspace Python beyond a registered reader name in `[[surfaces]]` and a workspace's own adapter module.
- **No new proof vocabulary.** No `stage:`, `rep:`, `sitting:`, `record:` or `url:` forms. A live page does not prove an approved post went out, and a `url:` proof would be checkable only by whoever posted it.
- **No rep or sitting streaks.** RM's own guidance says a rep is "not a quota" and that a sitting is never scheduled; a missed-sitting alarm would break the product's promise. RM reads cards and nothing else.
- **No dated-work stalls.** Neither marketing nor RM has a confirmed item or a `deadline` today, so `stale_after` is deferred for dated work rather than guessed.
- **No derivation from pipelines or transitions.** Pipelines describe relationships and marketing's only transition file tracks work, not publication; neither says when something was published.
- **No domain nouns in core.** Marketing's `Deliverable` column, its Posts grammar and its "no stale `draft`" rule stay in `astrid-marketing`'s own adapter; RM's deliverable-repo entry and its counts-only export stay in RM's own adapter.
- **No schema break.** `/3` is reserved for a removal or a rename (`merged_product` is the first candidate) and is not this pack's — see the old-decoder contract below.

#### Compatibility and the old-decoder contract (`PU-2`/`PU-3`)

Every behavioural change here — including the boardless `QUIET`/`MOVING` behaviour — is scoped to an **explicit opt-in**: a workspace must declare the surface (or the `card` surface) to be affected; a workspace with no declaration is untouched and reads exactly as it does today. The byte-identity claim is stated **strictly**: for a **fixed observation time, elapsed time, inputs and row ordering**, on an **unchanged no-surface fixture**, the emitted JSON and the human render are byte-identical to the frozen `/2` baseline — proved by diff, not by inspection.

`PU-2` also fixes the **strict old-decoder contract**: the shape of `otto.pulse/2` must stay decodable by a reader that predates this pack. The pack **omits `units` entirely when empty** and requires a **reader-first rollout** — a producer emits `units` only after every reader in scope accepts the key. `PulseV2(**values)` compatibility is tested explicitly: the new decoder accepts a document **without** `units`, and a frozen strict decoder of the old field set **rejects** a `units`-bearing document, so no producer may emit `units` to an old reader. `/3` is required **only** if a reader that predates the key must consume a workspace that emits it; that decision is not this pack's. `PU-2`'s proof additionally covers **high-cardinality** unit counts and the `omitted` accounting, showing the serialized document stays under the 100 KB ceiling with rows dropped deterministically and counted.

### Absorbing `MV-3` — the shared measurement contract only

`MV-3` bundles two different things: the template-supplied statement of what counts as material output, proved by a non-software witness; and a three-stage delivery axis with a `[kinds.stall-justification]` record, rendered by `momentum-and-stall-visibility`'s `otto task pulse` / `build_lead_digest` projection. This pack owns **only the measurement/evidence contract** — `PU-2`'s surface rows and `PU-3`'s non-software witness — and **nothing else**. `PU-6` records the split and, on the owner's ruling (`PU-D3`), narrows `MV-3`'s row. It **deletes or absorbs none** of that pack's `otto task pulse` / `build_lead_digest` projection witness, its stage or reason mappings, or the `MV-1`/`MV-5` consistency it depends on. The split is a **coordinated amendment**: `PU-6` names the hard dependency and edits no `momentum-and-stall-visibility` record until **that pack's owner** has agreed the amendment in writing, and neither pack may implement its half before the other's owner has confirmed the boundary.

### Ordered delivery

The core cards in [tasks.md](tasks.md) run in one chain, and the two adoption cards then run **independently, in parallel, each under its own owner**: `PU-1` dates status transitions from Git over stable unit identities and routes `_git_ticks` through the same batched helper; `PU-2` puts surface rows in the nested `units` object under their own nouns and stops **both** `accepted` and `live` rows feeding `merged_product`; `PU-3` adds the built-in `card` surface and the boardless completeness rule; `PU-4` adds the `unit:` proof, the 7-day lookback and `stale_after`; `RS1` reads the four core changes as one artifact; `T` reads the rendered output; then **`PU-5` (marketing) and `PU-6` (RM, templates, `MV-3` record) adopt independently** — neither waits on the other, and a refused pin move in one stops only that card. `PU-1`–`PU-4` all edit `otto/pulse.py`, so the **core** chain is serial — the same file never has two writers; the two adoptions touch disjoint consumer workspaces and may run in parallel.

**Boundaries and deferred items:**

- **Nothing here blocks the current rollout.** The rollout is the frozen baseline every card is proved against, not a thing this pack changes.
- **Additive and opt-in only.** A workspace that declares no `[[surfaces]]` sees byte-identical JSON and an identical render after every card here; the boardless behaviour is behind the same opt-in.
- **No second writer on one core file.** The core chain serialises on `otto/pulse.py`; the two adoption cards write disjoint consumer workspaces and run in parallel.
- **A pin moves before config.** Every consumer workspace read by the sense-check pins an Otto at `2a3724aa`, which accepts `[[surfaces]]` but **does not** accept `stale_after`; so each consumer's pin moves to a **full-feature** Otto under its own owner **before** that workspace's `stale_after` declaration lands, or the declaration fails that workspace's own `otto check` (`PU-D2`), and the rollout is **reversible** and consumer-owned.
- **Read-only outside Otto.** `PU-5` and `PU-6` write each consumer workspace through that workspace's own review and authority; this pack publishes nothing and moves no pin it does not own.
- **Honest gaps over convenient zeros.** A shallow clone, an unreadable board and an unknown unit each report a gap or refuse; none becomes a `0`.

## Existing work and decision

The read reuses what is already there and changes nothing it does not have to:

- **The declaration seam.** `Surface` (`otto/surfaces.py`) already binds a record `kind` and its status→step mapping, or a registered `reader`, and `surfaces_declaration` (`otto/config.py`) already validates `kind`, `steps` and `reader` and refuses a duplicate kind. `PU-2`–`PU-4` extend that table with `raw_status` preservation and `stale_after` only.
- **A registered-reader precedent.** A non-software workspace already registers a read-only reader in the same registry, so the marketing Posts reader (`PU-5`) follows a path that exists rather than inventing one — and it lives in **that workspace's adapter**, registered through its own `[transitions].rules`, not in core.
- **The Git reader.** `_git_ticks` (`otto/pulse_events.py`) already walks first-parent history with merge diffs and reads `tasks.md` at two revisions per commit. `PU-1` factors that walk into `record_transitions`, batches the content reads, fixes the failed-`git show` case, and keeps `_git_ticks`'s existing output.
- **The proof grammar.** `parse_intervention` and its `_PROOF` table (`otto/packs/boards/checkin.py`) already refuse a proof form it cannot check and already carry `INTERVENTION_DEADLINE_MAX`. `PU-4` adds one form and a per-form cap rather than a new grammar.
- **The boardless gap.** `otto/pulse_events.py` already emits `no board declared: wakes, asks and blockers unread`, and `otto/pulse.py` already treats any `board `/`no board declared` gap as an unread board. `PU-3` separates "no board is declared at all" from "the declared board failed to load", and reuses the **canonical card evidence** (the task-event ref, which takes precedence over Git ticks) rather than rescanning `tasks.md`.
- **The adjacent pack.** [Momentum and stall visibility](../momentum-and-stall-visibility/plan.md) owns the multi-window momentum read, the reason-code vocabulary, the stage axis, the `otto task pulse`/`build_lead_digest` projection witness and the stall-justification record. This pack shares only the measurement/evidence contract of its `MV-3` and nothing else; see `PU-D3`.

**Decision and why this is the smallest sound approach.** Finish `[[surfaces]]` and add one key, one helper, one proof form and one optional duration. The alternatives were considered and rejected: a `PulseSensor` API would be a second contract beside a working one; gating measurement behind the delivery pack would go dark in every workspace that measures today, because none selects a pack; deriving output from pipelines or transitions would read a relationship as a publication; a per-domain proof vocabulary (`stage:`, `rep:`, `sitting:`) would put marketing's and RM's nouns into core, which is exactly what the witness proves must not happen; and a shared `units` object that carried marketing's or RM's own validation would put one workspace's rules in another's — so each keeps its own adapter.

## Sequence and readiness

The core chain is serial; the two adoptions are **independent and parallel**, each owner-controlled:

```text
PU-1 (X) Transition clock
  └── PU-2 (S) Units in the pulse ──> T (taste) units render with their own nouns
        └── PU-3 (S) Honest quiet
              └── PU-4 (S) Unit proofs and stalls
                    └── RS1 (review) the four additive changes, before any consumer
                          ├── PU-5 (X) Marketing adoption   (owner: astrid-marketing)
                          └── PU-6 (X) RM, templates, MV-3   (owner: RM / otto dev)
```

`PU-1` is a prerequisite of every later core card because each one dates a transition; `PU-2` must land before `PU-3` because the `card` surface is a surface row and reads through the same path; `PU-4` extends the proof grammar and the surface table both cards already touch; `RS1` reads the four core changes as one artifact and `T` reads the render, both before **either** adoption moves a consumer pin. `PU-5` and `PU-6` are **independent**: each depends only on `RS1` and `T`, each is the second real non-software witness to the same contract, and neither blocks the other — a `HOLD` or a refused pin in one leaves the other's proof standing. Start only under a recorded assignment.

**Dependencies and constraints.** `PU-1`–`PU-4` all edit `otto/pulse.py`, and `PU-2`–`PU-4` also edit `otto/surfaces.py` and `otto/config.py`, so the **core** graph serialises them rather than reserving the same file twice. `PU-4` additionally edits `otto/pulse_events.py` and `otto/packs/boards/checkin.py`, which the boards pack owns; that change is confined to the proof table, the per-form deadline cap and the refusal case. `PU-5` and `PU-6` write **disjoint** consumer workspaces and may run in parallel, each under that workspace's own authority and pin approval. Every card must confirm the command and symbols it relies on in the **installed pin** before its proofs, not only in source, because the shipped package is what a workspace runs.

**Draft — do not start.** Every card and test path above is a plan, not a standing reservation; `PU-1` does not start, no pin moves and no session launches until the `plan_judgment` sense-check returns `ACCEPT`, the owner rules `PU-D1`–`PU-D3`, the greenlight manifest amendment allocating the `RS1` round has landed, and a lane brief carries the project.

## Interfaces and handoff

**Consumes** (to be re-verified in the installed pin before each `GO`):

- `otto/surfaces.py` — `Surface`, `STEPS`, `Change` and the status→step mapping `PU-2`–`PU-4` extend with `raw_status` preservation.
- `otto/config.py` — `surfaces_declaration`, whose `{"kind", "steps", "reader"}` key set `PU-4` widens by one optional key.
- `otto/pulse.py` — `_observe_sources` (where `no deliverable source declared` is appended and where each surface row is read), `_record_rows` (the record clock `PU-1` replaces), `_verdict_state` (the completeness rule `PU-3` changes) and the `units`-bearing summary path.
- `otto/pulse_events.py` — `_git_ticks`, `PulseV2`, `WindowCounts` and the `no board declared` gap `PU-1`–`PU-4` touch.
- `otto/pulse_render.py` — the dense renderer and the noun-carrying rows `PU-2` extends; its output is the byte-comparable baseline.
- `otto/packs/boards/checkin.py` — `parse_intervention`, `_PROOF` and `INTERVENTION_DEADLINE_MAX`, which `PU-4` widens by one form and one cap.
- External, read-only and never imported by core: the marketing workspace's own adapter (`banodoco/astrid-marketing` `scripts/workspace.py`, its `_posts` parser registered through that workspace's `[transitions].rules`) and its checks, the RM workspace's registered reader and its sitting/rep guidance, and the Hub's rollup read.

**Produces:**

- **`record_transitions(paths, parse, since, end)`** in core, batched and bounded, over stable unit identities, with `_git_ticks` re-expressed through it and a gap (not an empty table) reported on a failed parent read or unusable history (`PU-1`).
- **The nested `units` object** on `otto.pulse/2`: standing inventory and window transitions under declaration-supplied nouns, `raw_status` preserved, `coverage` and bounded `omitted` accounting, omitted when empty, feeding no `merged_product` count (`PU-2`).
- **A built-in `card` surface** and the boardless completeness rule that lets an opted-in laneless workspace read `QUIET` or `MOVING` while an unread board tick history reads `UNKNOWN` and a failed board load reads unread (`PU-3`).
- **The `unit:<kind>/<id>=<status>` proof form** with its strict post-dating rule, its 7-day lookback and its unknown-unit refusal, plus opt-in `stale_after` per status (`PU-4`).
- **Live declarations** in the marketing and RM workspaces, each behind its **own owner's** pin approval and a **reversible, consumer-owned** rollout, with counts-only privacy to the Hub (`PU-5`, `PU-6`).
- **Starter declarations** in the templates — including a **conditional** `[[repos]]` in the delivery/software starter fragment (`templates/delivery/declarations.toml`), which carries none today and which is emitted only on explicit repository identity input — and the recorded split of `MV-3` (`PU-6`).

## Completion

1. **One clock (`PU-1`).** A status change is dated to the commit that made it over the record's stable identity: a typo fix in an already-`done` record counts as nothing, a changed authored `Updated` with no status change counts as nothing, `queued → active` is dated to its own commit, `_git_ticks` reports the same ticks it reports today, a failed parent read is a gap rather than an empty table, and a shallow or truncated history reports a gap rather than an instant it cannot prove.
2. **Units, additively (`PU-2`).** A workspace with a declared surface renders its rows under their own nouns in the nested `units` object, and a workspace with none emits JSON and a render byte-identical to the `/2` baseline — proved by diff on a fixed-time, fixed-ordering, unchanged fixture. No surface row — `accepted` **or** `live` — is counted as `merged_product`; a unit id containing `#` makes zero GitHub requests; high-cardinality output stays under 100 KB with `omitted` accounting; and a frozen strict old decoder rejects `units` (reader-first rollout).
3. **Honest quiet, honest unread (`PU-3`).** An **opted-in** laneless, boardless workspace with a `card` surface reads `QUIET` on a complete zero and `MOVING` on an observed tick (card movement reusing the task-event ref over Git ticks), reads `UNKNOWN` when the tick history is unavailable, a positively boardless workspace carries no board obligation, a declared-but-unreadable board reads unread, and a published non-card unit drives `MOVING` after leaving `merged_product`.
4. **Unit proofs and stalls (`PU-4`).** `expect: unit:<kind>/<id>=<status>` is checked only when the transition strictly post-dates the intervention, a transition that predates the post does not count, an unknown unit is refused, a `unit:` proof and a `stale_after` window look back up to 7 days while a mixed expectation that includes a legacy `pr:`/`card:` proof keeps 12 hours, `pr:` and `card:` are unchanged, and a status with no `stale_after` never reports a stall.
5. **Real adoption (`PU-5`, `PU-6`).** A marketing read matches a hand count of every Posts row and resolves deliverable-aware unit ids (`<piece>/<channel>`, or `<piece>/<channel>/<deliverable>` when `Deliverable` is present) without rejecting a valid multi-deliverable row; RM reads cards and emits no rep, sitting or streak data; the Hub receives counts only — an allowlist projection applied **at the RM source before transfer**, never in a renderer — and never a card title, PR title, ask, stall, id, path or source-error string; and both workspaces pass their own `otto check` after their own reversible pin move.
6. **One owner for one contract (`PU-6`).** `MV-3`'s adapter-and-witness half is recorded as owned by this pack and its row is narrowed to what `momentum-and-stall-visibility` keeps, on the owner's ruling — with **no** deletion of that pack's projection witness, stage/reason mappings or `MV-1`/`MV-5` consistency, and no edit to that pack's records before its owner agrees.

**Limits of that proof.** Proof runs on fixtures and on the marketing, RM and Otto dev workspaces over a bounded window. It does not prove a production multi-tenant portfolio, publishes nothing, moves no pin this pack does not own and authorizes no consumer deployment. `PU-5` and `PU-6` depend on two external workspaces and their owners' pin approvals, which are external conditions, not properties of this project.

**Integration boundary.** The observable result is one additive schema key, one Git-history helper, one proof form, one optional surface duration and two workspace declarations, proved in Otto dev against its own frozen baseline. The `/3` schema, package publication and any retirement or rename of an existing field stay outside this project.
