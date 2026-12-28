# Pluggable measurement for `otto pulse`

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-pulse-units; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** Pluggable measurement for `otto pulse`

**Goal:**
- **Finish the plug-in point that already ships.** `[[surfaces]]` already binds a record kind's statuses, or a registered read-only reader, to the pulse steps `in-progress / in-review / accepted / live` (`otto/config.py`, `otto/surfaces.py`). `otto.pulse/2` only half uses it: it drops a record kind's `in-review` row, counts its `live` rows as "Merged product", and never lets a ticked card move a scope. Complete that seam instead of adding a second contract — and add no `PulseSensor` API and no pack-gated measurement, because none of the five workspaces this project measures selects a pack.
- **Keep the universal parts universal.** Scopes and their ancestry, windows, board asks and `NEEDS YOU`, the `INTERVENTION` lifecycle and its state words, stall words, cards read from `tasks.md`, GitHub pull requests opted in per workspace through `[[repos]]`, and the portfolio rollup stay in core and are read the same way for every workspace — software or not.
- **One additive key on the schema we already shipped.** Stay on `otto.pulse/2` and add exactly one optional top-level `units` key, omitted when empty, so a software workspace's JSON and human render stay byte-identical and no consumer of `/2` breaks.
- **One clock, one proof form, one stall rule.** One shared Git-history helper dates a status change to the commit that made it; one generic proof `expect: unit:<kind>/<id>=<status>` lets any workspace declare what it expects to change; one opt-in `stale_after` per status lets a workspace say how long is too long without core inventing a domain rule.
- **Absorb the duplicate.** `momentum-and-stall-visibility` `MV-3` is the same "template adapter and non-software witness" contract at a different zoom. This project owns the measurement half of it explicitly (`PU-6`), so two projects never own one contract.

**Status:** queued

**Owner:** Unassigned

**Estimate:** TBD — six ordered cards (`PU-1`…`PU-6`) across `otto/surfaces.py`, `otto/pulse.py`, `otto/pulse_events.py`, `otto/config.py`, `otto/packs/boards/checkin.py`, the project templates and two consumer workspaces (marketing and RM). Size `PU-1` first; no card is startable without a lane brief and the owner's rulings on `PU-D1`–`PU-D3` in [inputs.md](inputs.md#owner-decisions). These are planning estimates, not measured elapsed work.

**Waiting on:** this is a **follow-up pack and blocks nothing in the current rollout.** The `otto.pulse/2` read, the `INTERVENTION` lifecycle and the `otto.pulse.portfolio/1` rollup keep shipping exactly as they are; every change here is additive and proved against the software output as a frozen baseline (`PU-1`). Before any card starts: the pre-greenlight `plan_judgment` sense-check of this pack recorded in [inputs.md](inputs.md#owner-decisions) and [tasks.md](tasks.md) must return `ACCEPT` on the exact head SHA, the owner must rule `PU-D1`–`PU-D3`, and the `scripts/review-stops.toml` policy amendment that registers the pack must have landed (a candidate cannot widen its own coverage; see [inputs.md](inputs.md#source-identities)). Task progress stays in [tasks](tasks.md); this document starts no card.

## Outcome and scope

`otto pulse` reads a workspace's heartbeat through one document, `otto.pulse/2`. It measures the model well when the workspace is a software repository and badly — or not at all — when it is not. The fix is not a new plug-in system: the declaration seam for exactly this already exists and is half-wired. This project finishes it.

### The verdict this pack implements

An independent design read by Opus 5.6 on 28 December 2026, over Otto at `ffea595a` plus the local marketing, RM (`2nd-Renaissance-Man`), astrid-dev and Hub configurations, returned **ACCEPT the direction, HOLD the framing**. The framing it rejected — a new `PulseSensor` plug-in API, and moving pull-request measurement into the delivery pack — would have added a second contract beside `[[surfaces]]` and gated measurement behind a pack selection no workspace makes. The findings that follow are the pack's scope; they are recorded here so a reviewer can check each one against the code rather than against prose.

### The five findings this pack answers

1. **Pack-gated measurement reaches nobody.** None of the five workspaces read (Otto dev, `astrid-dev`, marketing, RM and the Hub) declares `[[packs]]`. A sensor that requires the delivery pack would go dark in Otto's own workspace. Therefore: the plug-in point stays `[[surfaces]]`, which is opt-in per workspace and needs no pack selection.
2. **A non-software workspace cannot read as calmly quiet.** With no repository, no surface and no board, `_observe_sources` appends `no deliverable source declared` (`otto/pulse.py`) and the events read appends `no board declared: wakes, asks and blockers unread` (`otto/pulse_events.py`). Both feed `complete`, so the workspace reads `UNKNOWN` with `NEEDS YOU unread` permanently — the wrong answer, not merely missing nouns. `PU-3` fixes this with a built-in `card` surface and a boardless completeness rule, while a board that *fails to load* still reads unread.
3. **`otto.pulse/2` drops or mislabels surface rows.** An open row is only read as open when its change id contains `#` (`otto/pulse.py`), so a record kind's `in-review` rows vanish; `live` rows are counted into `merged_product` (`otto/pulse.py`), so a published post reads as a merged pull request; and `_verdict_state` (`otto/pulse.py`) moves a scope only on product merges, so a ticked card never makes anything `MOVING`. `PU-2` and `PU-3` fix all three.
4. **The record clock is wrong.** `_record_rows` (`otto/pulse.py`) prefers an authored `Updated`/`updated_at` field and otherwise dates a record by the last commit touching its file. Fixing a typo in a `done` record therefore reads as new output. `PU-1` dates the *transition*, from the commit that changed the status.
5. **This project already exists.** `momentum-and-stall-visibility` card `MV-3` is a "software template adapter and a non-software witness". Left alone, two projects own one contract. `PU-6` records the split (`PU-D3`).

### What stays universal in core

Nothing in this list becomes a plug-in, a template arm or an opt-in: the `ScopeGraph` ancestry and scope resolution; windows and the observation instant; board asks, `NEEDS YOU`, waiting-on and the stall words; the `INTERVENTION` lifecycle, its field grammar and its state words; cards read from `tasks.md` table rows; GitHub pull requests, already opted in per workspace through `[[repos]]`; and the `otto.pulse.portfolio/1` rollup. Cards are not software-specific — the marketing loop and RM both keep `tasks.md` — and a pull request is a Git-host fact that `[[repos]]` already switches on per workspace, so neither moves out of core.

### The three additive core changes

Nothing else is added. If `PU-5` needs a fourth concept, the abstraction is wrong and the pack stops (`Stop rule`, below).

1. **One transition clock — `record_transitions(paths, parse, since, end)`.** One helper reads Git history and answers, per path, which commit changed a record's status and to what, so a status change is dated to its own commit rather than to the file's last edit. It has exactly three callers, all in this pack: record kinds (`PU-2`), the marketing Posts reader (`PU-5`) and today's `_git_ticks` (`otto/pulse_events.py`, `PU-1`). A shallow or truncated history reports a gap rather than a fabricated instant.
2. **One optional top-level `units` key.** Surface rows leave `merged_product` and appear under their own nouns, read from the declaration, so no label configuration is needed:

   ```text
   post · posted 0/0/0 · approved 0 · draft 9
   ```

   The key is omitted when empty (the same way `to_dict` already drops empty per-row fields), so a workspace that declares no surface — every workspace today — emits byte-identical JSON and an identical render. The internal name is `units`; on screen a person reads `posts`, `cards` or whatever their declaration calls them.
3. **One generic proof form and one opt-in stall rule.** `expect:` accepts `unit:<kind>/<id>=<status>` beside the existing `pr:` and `card:` forms (`PU-4`), the transition must post-date the intervention, an unknown unit is refused, and a `unit:` proof may carry a deadline up to 7 days where `pr:` and `card:` keep today's 12-hour cap. `stale_after` is an optional per-status duration on a surface, reported through the existing `JAMMED` state; a status with no `stale_after` never stalls.

### What is deliberately not built

- **No second plug-in contract.** No `PulseSensor` API, no pack selection, no per-workspace Python beyond a registered reader name in `[[surfaces]]`.
- **No new proof vocabulary.** No `stage:`, `rep:`, `sitting:`, `record:` or `url:` forms. A live page does not prove an approved post went out, and a `url:` proof would be checkable only by whoever posted it.
- **No rep or sitting streaks.** RM's own guidance says a rep is "not a quota" and that a sitting is never scheduled; a missed-sitting alarm would break the product's promise. RM reads cards and nothing else.
- **No dated-work stalls.** Neither marketing nor RM has a confirmed item or a `deadline` today, so `stale_after` is deferred for dated work rather than guessed.
- **No derivation from pipelines or transitions.** Pipelines describe relationships and marketing's only transition file tracks work, not publication; neither says when something was published.
- **No schema break.** `/3` is reserved for a removal or a rename (`merged_product` is the first candidate) and is not this pack's.

### Absorbing `MV-3`

`MV-3` bundles two different things: the template-supplied statement of what counts as material output, proved by a non-software witness; and a three-stage delivery axis with a `[kinds.stall-justification]` record. This pack owns the first — `PU-2`'s surface rows and `PU-3`'s non-software witness are exactly that contract — and does not own the second, which is `momentum-and-stall-visibility`'s stage model. `PU-6` records the split and, on the owner's ruling (`PU-D3`), narrows `MV-3`'s row to the half that pack keeps. No card of this pack edits the `momentum-and-stall-visibility` records before that ruling, and no card of that pack is touched otherwise.

### Ordered delivery

The cards in [tasks.md](tasks.md) run in one chain: `PU-1` dates status transitions from Git and routes `_git_ticks` through the same helper; `PU-2` puts surface rows in `units` under their own nouns and stops them feeding `merged_product`; `PU-3` adds the built-in `card` surface and the boardless completeness rule; `PU-4` adds the `unit:` proof and `stale_after`; `RS1` reads the four additive changes before any consumer adopts them; `PU-5` moves the marketing workspace onto them under its own owner's pin approval; `PU-6` moves RM, ships the starter declarations and records the `MV-3` split. Every card edits `otto/pulse.py`, so the chain is serial — the same file never has two writers.

**Boundaries and deferred items:**

- **Nothing here blocks the current rollout.** The rollout is the frozen baseline every card is proved against, not a thing this pack changes.
- **Additive only.** A workspace that declares no `[[surfaces]]` sees byte-identical JSON and an identical render after every card here.
- **No second writer on one file.** The chain serialises on `otto/pulse.py`; no card reserves a path another card owns.
- **A pin moves before config.** All three consumer workspaces read by the sense-check pin an Otto that predates `[[surfaces]]` (no `surfaces_declaration` in their pinned `otto/config.py`), so each consumer's pin moves under its own owner **before** that workspace's declaration lands, or the declaration fails that workspace's own `otto check` (`PU-D2`).
- **Read-only outside Otto.** `PU-5` and `PU-6` write each consumer workspace through that workspace's own review and authority; this pack publishes nothing and moves no pin it does not own.
- **Honest gaps over convenient zeros.** A shallow clone, an unreadable board and an unknown unit each report a gap or refuse; none becomes a `0`.

## Existing work and decision

The read reuses what is already there and changes nothing it does not have to:

- **The declaration seam.** `Surface` (`otto/surfaces.py`) already binds a record `kind` and its status→step mapping, or a registered `reader`, and `surfaces_declaration` (`otto/config.py`) already validates `kind`, `steps` and `reader` and refuses a duplicate kind. `PU-2`–`PU-4` extend that table with `stale_after` only.
- **A registered-reader precedent.** A non-software workspace already registers a read-only reader in the same registry, so the marketing Posts reader (`PU-5`) follows a path that exists rather than inventing one.
- **The Git reader.** `_git_ticks` (`otto/pulse_events.py`) already walks first-parent history with merge diffs and reads `tasks.md` at two revisions. `PU-1` factors that walk into `record_transitions` and keeps `_git_ticks`'s existing output.
- **The proof grammar.** `parse_intervention` and its `_PROOF` table (`otto/packs/boards/checkin.py`) already refuse a proof form it cannot check and already carry `INTERVENTION_DEADLINE_MAX`. `PU-4` adds one form and a per-form cap rather than a new grammar.
- **The boardless gap.** `otto/pulse_events.py` already emits `no board declared: wakes, asks and blockers unread`, and `otto/pulse.py` already treats any `board `/`no board declared` gap as an unread board. `PU-3` separates "no board is declared at all" from "the declared board failed to load".
- **The adjacent pack.** [Momentum and stall visibility](../momentum-and-stall-visibility/plan.md) owns the multi-window momentum read, the reason-code vocabulary, the stage axis and the stall-justification record. This pack owns the measurement half of its `MV-3` and nothing else; see `PU-D3`.

**Decision and why this is the smallest sound approach.** Finish `[[surfaces]]` and add one key, one helper, one proof form and one optional duration. The alternatives were considered and rejected: a `PulseSensor` API would be a second contract beside a working one; gating measurement behind the delivery pack would go dark in every workspace that measures today, because none selects a pack; deriving output from pipelines or transitions would read a relationship as a publication; and a per-domain proof vocabulary (`stage:`, `rep:`, `sitting:`) would put marketing's and RM's nouns into core, which is exactly what the witness proves must not happen.

## Sequence and readiness

```text
PU-1 (X) Transition clock
  └── PU-2 (S) Units in the pulse ──> T (taste) units render with their own nouns
        └── PU-3 (S) Honest quiet
              └── PU-4 (S) Unit proofs and stalls
                    └── RS1 (review) the three additive changes, before any consumer
                          └── PU-5 (X) Marketing adoption
                                └── PU-6 (X) RM, templates, MV-3 split
```

`PU-1` is a prerequisite of every later card because each one dates a transition; `PU-2` must land before `PU-3` because the `card` surface is a surface row and reads through the same path; `PU-4` extends the proof grammar and the surface table both cards already touch; `RS1` reads the four additive changes as one artifact before `PU-5` moves a consumer's pin; `PU-5` is the first real non-software witness and `PU-6` the second, plus the templates and the `MV-3` record. Start only under a recorded assignment.

**Dependencies and constraints.** `PU-1`–`PU-6` all edit `otto/pulse.py`, and `PU-2`–`PU-4` also edit `otto/surfaces.py` and `otto/config.py`, so the graph serialises them rather than reserving the same file twice. `PU-4` additionally edits `otto/packs/boards/checkin.py`, which the boards pack owns; that change is confined to the proof table, the per-form deadline cap and the refusal case. `PU-5` and `PU-6` are the only cards that write a second workspace, and each does so under that workspace's own authority and pin approval. Every card must confirm the command and symbols it relies on in the **installed pin** before its proofs, not only in source, because the shipped package is what a workspace runs.

**Draft — do not start.** Every card and test path above is a plan, not a standing reservation; `PU-1` does not start, no pin moves and no session launches until the `plan_judgment` sense-check returns `ACCEPT`, the owner rules `PU-D1`–`PU-D3` and a lane brief carries the project.

## Interfaces and handoff

**Consumes** (to be re-verified in the installed pin before each `GO`):

- `otto/surfaces.py` — `Surface`, `STEPS`, `Change` and the status→step mapping `PU-2`–`PU-4` extend.
- `otto/config.py` — `surfaces_declaration`, whose `{"kind", "steps", "reader"}` key set `PU-4` widens by one optional key.
- `otto/pulse.py` — `_observe_sources` (where `no deliverable source declared` is appended and where each surface row is read), `_record_rows` (the record clock `PU-1` replaces), `_verdict_state` (the completeness rule `PU-3` changes) and the `units`-bearing summary path.
- `otto/pulse_events.py` — `_git_ticks`, `PulseV2`, `WindowCounts` and the `no board declared` gap `PU-1`–`PU-3` touch.
- `otto/pulse_render.py` — the dense renderer and the noun-carrying rows `PU-2` extends; its output is the byte-comparable baseline.
- `otto/packs/boards/checkin.py` — `parse_intervention`, `_PROOF` and `INTERVENTION_DEADLINE_MAX`, which `PU-4` widens by one form and one cap.
- External, read-only and never imported by core: the marketing workspace's own Posts parser (`scripts/workspace.py`, `_posts`) and its checks, the RM workspace's registered reader and its sitting/rep guidance, and the Hub's rollup read.

**Produces:**

- **`record_transitions(paths, parse, since, end)`** in core, with `_git_ticks` re-expressed through it and a gap reported on unusable history (`PU-1`).
- **The `units` key** on `otto.pulse/2`: surface rows under declaration-supplied nouns, omitted when empty, feeding no `merged_product` count (`PU-2`).
- **A built-in `card` surface** and the boardless completeness rule that lets a laneless workspace read `QUIET` or `MOVING` while a failed board load still reads unread (`PU-3`).
- **The `unit:<kind>/<id>=<status>` proof form** with its post-dating rule, its 7-day cap and its unknown-unit refusal, plus opt-in `stale_after` per status (`PU-4`).
- **Live declarations** in the marketing and RM workspaces, each behind its own owner's pin approval, with counts-only privacy to the Hub (`PU-5`, `PU-6`).
- **Starter declarations** in the templates — including `[[repos]]` in the delivery/software starter fragment (`templates/delivery/declarations.toml`), which carries none today — and the recorded split of `MV-3` (`PU-6`).

## Completion

1. **One clock (`PU-1`).** A status change is dated to the commit that made it: a typo fix in an already-`done` record counts as nothing, `queued → active` is dated to its own commit, `_git_ticks` reports the same ticks it reports today, and a shallow or truncated history reports a gap rather than an instant it cannot prove.
2. **Units, additively (`PU-2`).** A workspace with a declared surface renders its rows under their own nouns in `units`, and a workspace with none emits JSON and a render byte-identical to the `/2` baseline — proved by diff, not by inspection. No surface row is counted as `merged_product`.
3. **Honest quiet, honest unread (`PU-3`).** A laneless, boardless workspace with a `card` surface reads `QUIET` with no ticks and `MOVING` with one; a declared board that fails to load still reads unread; a workspace with no declaration at all still reads `UNKNOWN` rather than a fabricated verdict.
4. **Unit proofs and stalls (`PU-4`).** `expect: unit:<kind>/<id>=<status>` is checked only when the transition post-dates the intervention, a transition that predates the post does not count, an unknown unit is refused, a `unit:` deadline of up to 7 days is accepted while `pr:`/`card:` keep 12 hours, `pr:` and `card:` are unchanged, and a status with no `stale_after` never reports a stall.
5. **Real adoption (`PU-5`, `PU-6`).** A marketing read matches a hand count of every Posts row and reports duplicate `<piece>/<channel>` rows as a gap rather than double-counting; RM reads cards and emits no rep, sitting or streak data; the Hub receives counts only, never card titles or ask text; and both workspaces pass their own `otto check` after their own pin move.
6. **One owner for one contract (`PU-6`).** `MV-3`'s adapter-and-witness half is recorded as owned by this pack and its row is narrowed to what `momentum-and-stall-visibility` keeps, on the owner's ruling — with no edit to that pack's records before the ruling.

**Limits of that proof.** Proof runs on fixtures and on the marketing, RM and Otto dev workspaces over a bounded window. It does not prove a production multi-tenant portfolio, publishes nothing, moves no pin this pack does not own and authorizes no consumer deployment. `PU-5` and `PU-6` depend on two external workspaces and their owners' pin approvals, which are external conditions, not properties of this project.

**Integration boundary.** The observable result is one additive schema key, one Git-history helper, one proof form, one optional surface duration and two workspace declarations, proved in Otto dev against its own frozen baseline. The `/3` schema, package publication and any retirement or rename of an existing field stay outside this project.
