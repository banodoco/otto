# Sense-check — momentum and stall visibility

[Plan](../plan.md) · [Inputs](../inputs.md) · [Tasks](../tasks.md)

Two independent, read-only planning sense-checks were run on this draft under [sense-check a proposal](../../../../guidance/workstreams/sense-check.md). Neither is a delivery review, neither consumes an `RS1` or `R` round, and neither authorizes a start. This record holds both verdicts, every finding, and the disposition the draft took for each, so a later reader can trace the plan to the evidence rather than to a summary of it.

| Check | Route | Verdict | Effect on the draft |
| --- | --- | --- | --- |
| Claude Opus 5.5 | `plan_judgment` (read-only, independent) | **ACCEPT the direction. HOLD activation until the findings below are fixed and `MV-D1`–`MV-D4` are ruled.** | Kept the work inside `otto task pulse`; added the coverage-honesty rule; kept fleet and portfolio enrichment outside core. |
| Codex GPT-6.3 Astra | `plan_judgment` (read-only, independent) | **HOLD, with three blocking findings.** | All three adopted; four non-blocking findings also adopted. |

**Rule 0 grounding.** Both readers ran read-only against the real checkout at `origin/main` `c2667fc` (20 December 2026) and cited the files and lines they read. Every citation below was re-verified by the author against that revision before the draft was revised.

## Claude Opus 5.5

**Verdict: ACCEPT the direction. HOLD activation until findings O1–O3 are fixed and the owner rules `MV-D1`–`MV-D4`.** The direction is sound because the capability is a projection over state Otto already holds, not a new store; three things had to be pinned down before the cards were worth writing.

| # | Finding | Disposition |
| --- | --- | --- |
| O1 | **The read must stay inside the command that already exists.** Adding `otto momentum` or `otto project status` would create a second name for one read, split the owner of the pulse contract between two verbs, and leave `otto task pulse`'s own scope argument still ignored. | **Adopted.** The plan extends `otto task pulse` only, and `MV-2` explicitly fixes the ignored scope at `otto/cli.py:1896` rather than routing around it. |
| O2 | **A rate at one observation time is the point; several snapshots are not.** Reporting 1h, 3h and 12h as three separate reads would let the windows disagree about the same instant and would make "trend" an artefact of read order rather than of evidence. | **Adopted.** `--windows` is specified as disjoint windows sharing one observation time (`--at` or the snapshot's `observed_at`), and the legacy single-window path is preserved byte-for-byte. |
| O3 | **Do not let an unavailable input become a value.** `pulse_view` already reports `counts_unknown` and refuses to call an incompletely covered workspace healthy; a momentum read that fell back to `0m` or `MOVING` when a check fetch failed would be worse than no read, because it would be trusted. | **Adopted.** `stalled_for` reports a real lower bound on complete coverage and `unknown` otherwise; a failed external check fetch marks coverage `unknown` and never infers `MOVING`; `DONE` requires every scoped task terminal. |
| O4 | **Fleet, cost and cross-workspace rollup must not move into core.** `personal-relay` already owns that read and already names per-project stall causes core lacks; importing it would drag placement and cost into a package that must stay workspace-neutral. | **Adopted.** The boundary is written into the Non-goals of [plan.md](../plan.md#outcome-and-scope); `MV-4` compares readers read-only and keeps `chairman-status` external. |
| O5 | **Non-blocking — name the second witness.** A single software witness cannot show that the vocabulary is domain-neutral; a non-software workspace is the cheapest proof that the adapter boundary is real. | **Adopted.** `MV-3` requires a non-software fixture witness rendering the identical view. |

Opus 5.5 also recorded one question for the owner, folded into the open decisions rather than settled here: whether the adapter is a `"software"` template document or a declared workspace table (`MV-D2`).

## Codex GPT-6.3 Astra

**Verdict: HOLD, with three blocking findings (A1–A3) and four non-blocking (A4–A7). All seven were adopted.** The findings are ordered as Astra raised them; the draft's change for each is recorded with the finding.

### A1 — BLOCKING · Otto core must be 100% domain-neutral; the software adapter belongs to the `"software"` template

Astra read `otto/idle_detection.py` and observed that the definition of material output in core is already a software definition: `MATERIAL_OUTPUT_KINDS` (`otto/idle_detection.py:73-76`) lists `commits`, `pull-request-opens`, `pull-request-updates` and `pull-request-merges` alongside the workspace-neutral `cards-ticked`, `reviews-completed`, `lead-decisions-resolved` and `investigation-receipts`. A non-software workspace that is making progress would therefore be reported as stalled by the very list meant to detect stalls. Astra also flagged the reason vocabulary the draft had begun to sketch (`CI_RED`, `REVIEW_WAIT`) and any core resolution of an actor as `chairman` or `ci`.

**Adopted in full.** Core now owns nine ordered, first-match-wins reason codes with no software content — `DONE`, `OWNER_WAIT`, `BLOCKED`, `TOOL_FAULT`, `CHECK_FAILED`, `APPROVAL_WAIT`, `NO_WORKER`, `CHATTER`, `MOVING`; `next_actor` resolves strictly through declared workspace roles and is nullable; and progress is split into **role productivity** (card ticks and decisions, read where they already are) and **product throughput** (material deliverable outputs the workspace template declares through a pluggable adapter interface). The `"software"` template supplies the first implementation — product-repo commits and pull requests versus records churn, and GitHub PR/CI checks mapping to `CHECK_FAILED` and `APPROVAL_WAIT` — and `MV-3` must prove a non-software witness renders the identical view, with a search over `otto/**/*.py` finding no software noun, no repository, no provider and no hardcoded actor.

### A2 — BLOCKING · Every row must carry actionable, honest stall context

Astra traced what a reader could actually do with a row and found three failures in the draft. First, `stalled_for` fabricated `0m` when coverage was incomplete instead of admitting `unknown`. Second, `state_age` was computed against the snapshot rather than from the event that opened the state. Third, bidirectionally: a failed external check fetch (for example a GitHub API error) was treated as evidence of movement, and a shared allocation pool was read as a project's own starvation; and `DONE` could be reported while scoped work was still open.

**Adopted in full.** Each row now carries `stalled_for` (`now - last_material_output_at`, reported as `>=12h` on complete zero-output 12-hour coverage and `unknown` when coverage is incomplete — never a fabricated `0m`), `state_age` (from the actual state-opening event), `trend` (`accelerating`, `steady`, `slowing`, `stalled`, `unknown`) reported separately from the reason code, `reason`, nullable `next_actor`, nullable clickable `blocker_ref`, and `ready`/`active` counting scoped `READY` tasks and distinct active allocation charges so a shared pool never fabricates project starvation. A failed external check fetch marks coverage `unknown` and never infers `MOVING`, and `DONE` requires all scoped work terminal. `MV-2`'s focused proof states each of these as a case, including the 12-hour complete-versus-incomplete pair.

### A3 — BLOCKING · The projection and CLI contract must be exact, and the existing bug fixed rather than walked around

Astra read the dispatch path and found that `otto/cli.py:1896` resolves a canonical scope and passes it to `readiness_view` and `flow_view`, but `pulse_view` (`otto/dispatch_views.py:503`) never receives it, so `otto task pulse <scope>` silently ignores its own argument. It then pressed on the three proposed flags: `--by` must validate membership against the snapshot's `ScopeGraph`, must select descendants **before** flag deduplication or a grouped view can drop a row, must refuse upward grouping, must return the scope itself for a leaf, and must preserve unassigned workspace projects; `--windows` must be disjoint and share one observation time; `--only stalled` must never hide `BLOCKED`, `CHECK_FAILED` or `OWNER_WAIT` work; and legacy `--window-seconds` output must stay byte-identical.

**Adopted in full.** All five rules are written into `MV-2`'s scope and focused proof, and the scope-passthrough fix is `MV-2`'s own deliverable rather than a workaround.

### Non-blocking findings, all adopted

| # | Finding | Disposition |
| --- | --- | --- |
| A4 | The card graph should be stated as one exact chain rather than a set of parallel cards, because `MV-2` and `MV-3` write the same two files. | **Adopted.** The DAG is fixed as `MV-1 → RS1 → MV-2 → MV-3 → R → MV-4`, with the serialisation reason recorded. |
| A5 | `MV-4` needs a bounded frame: a 48-hour read-only shadow window with a recorded disposition per difference, not an open-ended comparison. | **Adopted.** `MV-4`'s outcome and proof both carry the 48-hour window and the per-difference disposition. |
| A6 | Name the comparison target and gate retirement: `relay-cli lead-digest` and `relay-cli progress`, with retirement of any duplicate reader only after parity, a rehearsed rollback and the relay owner's own approval. | **Adopted.** Written into `MV-D4` and `MV-4`. |
| A7 | Verify every command and symbol in the **installed pin** (`v0.5.0`, `31249c4d`), not only in source, since the shipped package is what a workspace runs. | **Adopted.** Required by `MV-1`, repeated in the test inventory, and stated as a dependency in [plan.md](../plan.md#sequence-and-readiness). |

## Anti-bloat review

Both readers were asked to add nothing. Four proposals were declined and the reasons are recorded so the judgment is visible rather than silent:

- **A new `otto momentum` command** — declined; the read already exists under `otto task pulse`, and a second verb would need a second owner for one contract.
- **A momentum store or cache** — declined; the view derives from the one dispatch snapshot plus existing reads, and a cache would create a freshness claim nothing can verify.
- **A per-tier reader for each role (Chairman, Lead, orchestrator, manager)** — declined; four readers imply four definitions of "stalled", which is exactly the disagreement this project exists to remove.
- **A third review stop after `MV-2`** — declined as ceremony; the contract is what `RS1` protects and the integration is what `R` protects, and `MV-2` and `MV-3` are on one chain with no consumer between them.

## Residual uncertainties

- **`MV-D1`–`MV-D4` are open.** The reason-code vocabulary and order, the adapter's home, the review allowance and the live scope of `MV-4` are the owner's rulings, not the readers' recommendations.
- **The external readers are read-only inputs.** `personal-relay` and `astrid-dev` were inspected at the revisions the scouts recorded; those exact revisions must be re-recorded before `MV-4` starts, and neither repository is changed except under its own authority.
- **`MV-4`'s live half depends on reachability.** A shadow window requires the relay to be reachable; that is an environment condition, not a property of this project, and a failure there blocks `MV-4`, not the project.
- **Neither check proves delivery.** A planning opinion grants no permission to start, and nothing in this record substitutes for `RS1` or `R` once a lane carries the project.
