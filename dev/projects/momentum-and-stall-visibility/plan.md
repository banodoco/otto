# Momentum and stall visibility

**Project:** Momentum and stall visibility

**Goal:**
- One `otto task pulse <scope>` read answers "what is moving, what has stalled, and why" at every zoom — workspace, release, lane and project — by showing several disjoint windows together (1h/3h/12h), each as a normalized rate over one shared observation time.
- Every row carries an honest, actionable stall context: `stalled_for`, `state_age`, a `trend` separate from a domain-neutral `reason`, a nullable `next_actor` resolved through declared workspace roles, a nullable clickable `blocker_ref`, and scoped `ready`/`active` counts that never fabricate starvation from a shared pool.
- Otto core stays 100% domain-neutral: it names no software concept, and a workspace template plugs in its own material outputs so a software workspace and a non-software workspace get the exact same view.

**Status:** queued

**Owner:** Unassigned

**Estimate:** TBD — size `MV-1` first and re-estimate from its measured floor. Six cards (`MV-1`, `RS1`, `MV-2`, `MV-3`, `R`, `MV-4`) and two review stops.

**Waiting on:** The owner's rulings on `MV-D1`–`MV-D4` in [inputs.md](inputs.md#owner-decisions) and a lane launch. Recording this plan authorizes no card: `MV-1` does not start, and no session is launched, until the owner rules and a lane brief carries the project.

## Outcome and scope

Otto already projects dispatch state, but it can only show one window at a time, only per session, and only inside one workspace; nothing in core states a per-project reason for a stall, and a stalled project and a quiet-but-healthy one look the same. This project adds one honest momentum read to the surface that already exists, and nothing else.

**Included:**

1. **`otto task pulse <scope>` grows three flags; no fifth command (`MV-2`).** The existing `otto task pulse` (`otto/cli.py:702-716` parser, `_task_views_dispatch` dispatch) and its projections in `otto/dispatch_views.py` (`pulse_view`, `flow_view`, `readiness_view`, `Window`/`Counts`, `_SPECIFICITY`, `_level_scopes`, `task_flags`) gain:
   - `--windows 1h,3h,12h` — several disjoint windows reported **together at one observation time**, each rendered as a normalized rate. Legacy `--window-seconds N` and the unqualified output it produces stay byte-identical.
   - `--by <workspace|release|lane|project>` — the grouping level. It defaults to the immediate children of the resolved scope, validates membership against the snapshot's `ScopeGraph`, selects descendants **before** flag deduplication, refuses a grouping coarser than the scope itself (no upward grouping) and returns the scope itself for a leaf. It preserves unassigned workspace projects, and it fixes the existing scope-passthrough defect where `pulse_view` never receives the resolved `scope` (`otto/cli.py:1896`).
   - `--only stalled` — filters rows by `trend`, and never hides `BLOCKED`, `CHECK_FAILED` or `OWNER_WAIT` work.
2. **The row contract: honest, actionable stall context (`MV-1`, `MV-2`).** Every row carries `stalled_for`, `state_age`, `trend`, `reason`, `next_actor`, `blocker_ref`, `ready` and `active`. The rules are stated once (below and in `MV-1`'s contract) so a reader can tell what the number means and what it cannot claim.
3. **Domain-neutral core with a template-supplied adapter (`MV-1`, `MV-3`).** Core's reason codes carry no software jargon; core resolves `next_actor` only through declared workspace roles; core separates **role productivity** from **product throughput** and lets the workspace template declare what a material product output is. The `"software"` template supplies the software adapter (product-repo commits/PRs versus records churn; GitHub PR/CI checks mapping to `CHECK_FAILED`/`APPROVAL_WAIT`), and a non-software fixture witness plugs in its own material outputs and gets the same view.
4. **Opt-in, shadow-proved downstream reuse (`MV-4`).** Pre-scoped wake hints in briefs and a 48-hour shadow comparison against `relay-cli lead-digest` / `relay-cli progress`, with retirement of duplicates only after parity, rollback proof and the relay owner's approval.

**Boundaries and deferred items:**

- **No new command and no new store.** `otto task pulse` is extended; no `otto momentum`, no `otto project status`, no second projection engine and no new durable state. The view derives from the one dispatch snapshot plus the existing reads.
- **No software coupling in core.** No `CI_RED`, no `REVIEW_WAIT`, no `chairman`/`ci` hardcoded actor, no repository or provider name in `otto/`. Software concepts live only in the `"software"` template adapter.
- **No fabricated freshness.** A missing or failed read (for example a GitHub API error) marks coverage `unknown` and can never be reported as `MOVING` or as `0m` stalled.
- **No fleet or portfolio enrichment in core.** Live fleet discovery, EC2 placement, cost and cross-workspace rollup stay in `relay-cli` / `chairman-status`. Core's job is one scoped, evidence-honest read; `MV-4` keeps the boundary and only compares readers.
- **No retirement of an existing reader before parity.** `otto/runtime/lead_digest.py` and the relay stay authoritative until `MV-4`'s shadow comparison shows agreement and a rehearsed rollback.
- **No authority change.** The view is read-only. It never resumes, wakes, reserves, claims or closes anything; `MV-4`'s wake hints are opt-in text a brief may carry, not an actuator.

## Existing work and decision

**What already exists (read at `origin/main` `c2667fc`, 20 December 2026):**

- **The projection surface.** `otto task ready|flow|pulse|queue` are one snapshot read turned into pure projections (`otto/cli.py:702-746`, `otto/dispatch_views.py`). `pulse_view` (`otto/dispatch_views.py:503`) already emits per-level timelines and flags and already ranks scopes by `_SPECIFICITY` (`:26`); `Window`/`DEFAULT_WINDOW_SECONDS` (`:20`, `:29`) and `Counts` (`:74`) are the reusable window primitives. This is the only momentum surface in core today.
- **The honesty machinery to reuse.** `pulse_view` already reports `counts_unknown`, a `healthy` verdict gated on complete coverage, and `coverage_findings` (including `schedule-coverage-unknown`), and it already refuses to call a workspace healthy on incomplete board or capacity coverage. The row contract below extends that stance rather than inventing a new one.
- **The two halves of "progress".** `otto/idle_detection.py:73-76` defines `MATERIAL_OUTPUT_KINDS` — `commits`, `pull-request-opens`, `pull-request-updates`, `pull-request-merges`, `cards-ticked`, `reviews-completed`, `lead-decisions-resolved`, `investigation-receipts` — and `assess_session_activity` (`:261`) returns a three-axis verdict per **session**, never per project. Those kinds are exactly the contamination Astra's first blocking finding names: half of them are software concepts, so core cannot own the list as it stands.
- **The extracted digest with no verb.** `otto/runtime/lead_digest.py::build_lead_digest` (`:1085-1097`) already zooms workspace/lane/project but is not reachable from the CLI.
- **The cross-repo stack that must not be duplicated.** `relay-cli progress` (`--group-by workspace|release|lane|project`), `relay-cli lead-digest` (`--hours`, `--lane`, `--project`) and `relay-cli chairman-status` in `personal-relay` already roll up across repositories from records, Git and boards, and already name per-project stall causes that core lacks. Core must reuse its seam, never re-implement it.
- **The second witness to keep honest.** `astrid-dev` reads momentum through `scripts/task_flow.py` (`lane_flow:233`, `render_pulse:491`), `scripts/release_status.py` (`cards_data:456`) and `scripts/board_health.py` (`quiet:338`, `unanswered:366`) — counts per lane and plan, with a stuck project's reason split across three homes. It is the concrete non-Otto consumer this view should be able to serve without learning software vocabulary.

**Decision and why this is the smallest sound approach.** Keep the capability inside the command that already exists and extend the projection that already ranks scopes, rather than adding a momentum command, a momentum store or a second engine. Everything needed — the window primitive, the scope graph, the coverage-honesty stance and the snapshot — is already there; what is missing is the multi-window rate, the per-project reason, and the layer split that stops core from knowing what "CI" means. Alternatives considered and rejected: a new `otto momentum` verb (a fifth command and a second name for the same read); deriving momentum in `otto views generate` (views are authored projections over records, not over a live snapshot); a core-owned material-output list in the shape of today's `MATERIAL_OUTPUT_KINDS` (the software coupling Astra blocked); and a per-tier bespoke reader per role (four readers, four definitions of stalled). The full reasoning, the sense-check verdicts and every disposition are in [inputs.md](inputs.md#planning-evidence) and [evidence/sense-check-opus-astra.md](evidence/sense-check-opus-astra.md).

## Sequence and readiness

```text
MV-1 (S) Evidence inventory and domain-neutral contract
  └── RS1 (S) Independent contract review — at most 1 round
        └── MV-2 (X) Scoped multi-window projection and CLI
              └── MV-3 (X) "software" template adapter + non-software witness
                    └── R (S) Integrated cross-reader review — at most 1 round
                          └── MV-4 (N) Opt-in wake hints + 48h shadow comparison
```

The graph is a single chain: **no card is independently startable**, because each one consumes the contract or the projection the card before it fixes. `MV-1` is a contract and inventory card and writes no production code; `RS1` reads it and gates `MV-2`; `MV-3` may not begin before `MV-2`'s projection exists, since it must prove the same view renders for a non-software witness; `R` reads the integrated candidate; `MV-4` is the only card that touches a second repository, and it does so under that repository's own authority.

**Dependencies and constraints.** `MV-2` and `MV-3` both edit `otto/dispatch_views.py` and `otto/cli.py`, so they are serialised by the graph rather than reserved in parallel — the same file never has two writers. `MV-3` adds a template-supplied adapter; the interface it implements is fixed by `MV-1`, so the contract card is the only place the boundary is decided. Every card must confirm the command and symbols it relies on in the **installed pin** (`v0.5.0`, `31249c4d`) before its proofs, not only in source, because the shipped package is what a workspace actually runs. `MV-4` is the only card with an outside dependency (the relay owner's approval and a 48-hour shadow window).

**Unresolved decisions.** `MV-D1`–`MV-D4` in [inputs.md](inputs.md#owner-decisions) are open and are the owner's alone: the reason-code vocabulary and its first-match order; whether the template adapter ships as a `"software"` template document or as a declared workspace table; the review allowance and the two review stops; and whether `MV-4`'s shadow comparison and any retirement of a duplicate reader are in this project's scope at all. No card starts before they are ruled. See [tasks.md](tasks.md) for each card's bounded outcome, scope, route and focused proof.

## Interfaces and handoff

**Consumes** (exact symbols, verified in source at `c2667fc` and to be re-verified in the installed pin before each `GO`):

- `otto/dispatch_views.py`: `Window` (`:20`) and `DEFAULT_WINDOW_SECONDS` (`:29`), `Counts` (`:74`), `_SPECIFICITY` (`:26`), `_level_scopes` (`:510-513`), `pulse_view` (`:503`), `flow_view` (`:475`), `readiness_view` (`:461`), `task_flags` (`:355-455`), `render_pulse` (`:613`), `view_to_dict`.
- `otto/cli.py`: the `task` parser (`:702-716`), `task queue` (`:742-746`) and `_task_views_dispatch` (`:1869`).
- `otto/dispatch_types.py`: `canonical_scope`, `ScopeGraph` (workspace/release/lane/project ancestry and `project_tasks`), the snapshot identity and `observed_at`.
- `otto/idle_detection.py`: `MATERIAL_OUTPUT_KINDS` (`:73-76`), `ProgressState`, `assess_session_activity` (`:261`).
- `otto/runtime/lead_digest.py`: `build_lead_digest` (`:1085-1097`) and its roles/lanes inputs.
- `otto/health.py`: the board-health settings and `no-output-delta` signal (`:101-110`, `:2088`).
- External, read-only, and never imported by core: `relay-cli progress|lead-digest|chairman-status` in `personal-relay` and the `astrid-dev` readers named above.

**Produces:**

- **`otto task pulse` with `--windows`, `--by` and `--only`**, plus the fixed scope passthrough, preserving legacy `--window-seconds` and unqualified output byte-for-byte.
- **One documented row contract** — `stalled_for`, `state_age`, `trend`, `reason`, `next_actor`, `blocker_ref`, `ready`, `active` — with the ordered core reason codes (`DONE`, `OWNER_WAIT`, `BLOCKED`, `TOOL_FAULT`, `CHECK_FAILED`, `APPROVAL_WAIT`, `NO_WORKER`, `CHATTER`, `MOVING`), each decided first-match-wins.
- **One pluggable adapter interface** that a workspace template implements to declare its own material product outputs, with the `"software"` template's implementation as the first instance and a non-software fixture as the proof that core carries none.
- **Evidence** in this pack, including the recorded sense-check verdicts and dispositions.

**Compatibility boundary.** A workspace that declares no template adapter keeps today's behaviour: core falls back to role productivity and reports product throughput as `unknown` rather than guessing. Existing consumers of `otto task pulse` see the same output unless they pass a new flag. `otto/runtime/lead_digest.py` and the relay keep their current shapes and authority; `MV-4` changes neither without the owner's ruling.

## Completion

1. **Multi-window honesty (`MV-2`).** `otto task pulse workspace:otto-dev --windows 1h,3h,12h` reports three disjoint windows at **one** observation time, each as a normalized rate, and the same command without flags prints exactly the legacy bytes. A failing external check fetch (simulated API error) marks coverage `unknown` and never yields `MOVING`; `--only stalled` never hides a `BLOCKED`, `CHECK_FAILED` or `OWNER_WAIT` row; `--by project` from a release scope returns the projects, `--by workspace` from a project scope is refused, and a leaf scope returns itself.
2. **Per-row truth (`MV-2`).** On a fixture with 12 hours of complete zero-output coverage the row reads `stalled_for >=12h`, not `0m`; with incomplete coverage it reads `unknown`. `state_age` is measured from the state-opening event, not from the snapshot. `trend` and `reason` are independent: a `CHATTER` row can be `accelerating` in post rate and still be `NO_WORKER`. A shared allocation pool never makes a project `ready 0` when its own scoped work is `READY`; `DONE` appears only when every scoped task is terminal.
3. **Domain neutrality (`MV-3`).** No core module under `otto/` names a software concept (`CI_RED`, `REVIEW_WAIT`, a repository, a provider, `chairman` or `ci` as an actor); `next_actor` resolves only through declared workspace roles or is null. The `"software"` adapter maps a red CI check to `CHECK_FAILED` and a pending review to `APPROVAL_WAIT`; a non-software fixture witness declaring its own material outputs renders the identical view, and removing the adapter degrades honestly to `unknown` rather than to a software guess.
4. **Cross-reader parity and reversibility (`MV-4`).** Over a 48-hour shadow window the new read and `relay-cli lead-digest`/`progress` agree on scoped counts, or every difference has a recorded disposition; the pre-scoped wake hint is at most ~70 bytes of command line in a brief; and retiring any duplicate reader is shown to be reversible with one revert.

**Limits of that proof.** Proof runs on fixtures and on Otto dev's own workspace, and the shadow comparison is read-only over a bounded window; it does not prove a production multi-tenant portfolio, and it publishes nothing, moves no pin and authorizes no consumer change. `MV-4`'s live comparison depends on the relay being reachable, which is an external condition, not a property of this project.

**Integration boundary.** The observable result is one read-only command and one documented adapter interface, proved in Otto dev and, at `MV-4`, shadowed against the existing external reader. Package publication, consumer pin moves, the retirement of any existing reader and all deployment authority stay outside this project.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:operational-state-reflects-reality | primary |
