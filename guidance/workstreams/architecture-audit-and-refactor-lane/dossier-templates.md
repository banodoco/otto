---
description: Define how a DeepSeek worker distills the raw inventory JSON, the holistic surfaces and the extra signals into the five compact A, B, C, D and E evidence dossiers the judgment roles read.
skill: false
---

# Evidence dossier templates

The judgment roles never read raw source. They read five compact dossiers, each a few pages of claims where every claim carries an inventory field or an exact `path:line`. A DeepSeek (`N`) worker compiles them from the frozen `otto-inventory.json`, the deterministic `extra-signals.json` produced by [the inventory workstream](../codebase-inventory.md) and the holistic `otto-surfaces.json` the surfaces pass writes; the five are named by theme, `dossier-a-seam-failures`, `dossier-b-core-knot-and-duplication`, `dossier-c-weight-pull-and-boundaries`, `dossier-d-mechanism-vs-org-bleed` and `dossier-e-contracts-beside-code`, and a reader must be able to tell them apart from the filename alone. This page is the compilation contract: it names the source fields, the record shape, the budget and the exclusions for each dossier.

## Ground truth available to a compiler

A dossier may cite only two kinds of thing: a named field of the frozen inventory or extra-signals document, or a `path:line` the compiler re-read from the snapshot. Never copy a count into this page or into a dossier — read every count from the file at compile time, because any number typed here is stale the moment the inventory is rebuilt. The compiler opens the JSON, resolves each count from its field, and cites the field, not a remembered figure.

| Source | Fields a dossier may cite |
| --- | --- |
| `otto-inventory.json` | `meta.counts`, `meta.graph_summary`, `meta.pull_thresholds`, `domains`, `layers`, `capabilities`, `code_units`, `concepts`, `consumer_parallels`, `consumer_extensions`, `consumer_extensions_summary`, `overlaps`, `io_signal_groups`, `integrity_report` |
| `extra-signals.json` | `signals.literal_context_breakdown`, `signals.cochange_and_state_targets`, `signals.astrid_dev_adapter_breakdown` |
| `otto-surfaces.json` | `meta.merge`, `meta.surface_a`, `meta.surface_c`, `meta.surface_f`, `meta.surface_b.command_and_flag_drift`, `meta.agent_test_coverage`, `meta.desloppify`, `badge_index` |

## Dossier A: seam failures — downstream parallels and private reaches

Purpose: let Astra and Opus see every consumer file that re-implements an Otto capability outside the framework, and every place framework or consumer code reaches past a public interface into `_`-private symbols, without reading the files. Source: `consumer_parallels` (`consumer`, `path`, `loc`, `relation`, `parallels_cap_id`, `is_test`, `file_role`, `otto_modules_imported`, `otto_symbols_used`, `evidence`), the `parallel-impl`, `private-reach` and `same-format-parser` rows of `overlaps`, `capabilities[].boundary_observations`, and `extra-signals.signals.astrid_dev_adapter_breakdown`.

Each row pairs a consumer file with the capability it parallels and states its `relation` (for example `predates-otto`). Roll the production rows up per consumer with their file and LOC totals, then list the private `_` reaches grouped by the reached Otto module with the caller `path:line`. A refactor that deletes a framework capability must name every consumer parallel that reaches it, so this dossier is where those consumers appear with their `evidence` strings. A compiler must not summarize a file it has not read; any added sentence cites a `path:line`.

## Dossier B: the core knot and duplication

Purpose: show the framework's own import cycles and hubs, the files that house several capabilities at once, every grounded overlap between capabilities, and the files and state targets that change together, so a refactor can be sequenced and fenced. Source: `meta.graph_summary` (the strongly-connected components, the mutual-import pairs, the capability-projected edge counts and the top fan-in and fan-out hubs), `capabilities[].code_unit_breakdown` (files that carry more than one capability), `overlaps` by kind, `io_signal_groups`, and `extra-signals.signals.cochange_and_state_targets` (`framework_py_files`, `import_edge_count`, the non-import co-change pairs, and `state_targets.{targets_examined,targets_found,multi_writer_targets,targets[]}`).

The `multi_writer_targets` list is the chokepoint list: every target with more than one writer is a place a refactor must converge on one writer before it can move state. `deep_history.note` and `checkout_is_shallow` record the scan's own limits, and a dossier must carry them so a critique does not over-read a shallow history.

## Dossier C: weight, pull and boundaries

Purpose: show how the framework's LOC distributes across domains, which heavy capabilities no production org actually pulls, the thin surfaces and low-fan-in modules, the exact import cut sets of each subsystem, and today's package layout. Source: `domains`, `capabilities` (`attributed_loc`, `code_unit_breakdown`, `symbol_count`, `distinct_prod_orgs`, `parallel_impl_loc_total`, `consumption[*].pull_score`, `pin_availability`), `code_units` (`framework_fan_in`, `internal_imports`, `artifact_kind`), and `meta` (`framework_loc_total`, `pull_thresholds`, counts).

Rank the heavy-but-unpulled capabilities by attributed LOC against `pull_score`, list the capabilities under a thin floor, and name the modules with framework fan-in zero. `distinct_prod_orgs` counts the framework's own workspace as an organisation, so say so where it changes the reading. This is the dossier Lens 5 measures "dramatically simpler" against.

## Dossier D: mechanism versus org bleed

Purpose: show which examined capabilities carry neutral mechanism, which carry a workflow default, which hard-code one organisation at runtime, and how each consumer's `otto.toml` declares itself. Source: `extra-signals.signals.literal_context_breakdown` (`capabilities_examined`, `category_totals`, `per_capability`), `extra-signals.signals.astrid_dev_adapter_breakdown`, `capabilities[].boundary_observations`, `consumer_extensions` and `consumer_extensions_summary`, plus the pinned `otto.toml` files read into `phase0.config_keys_by_consumer`.

The `category_totals` split — `org-hardcode-runtime`, `workflow-policy-default`, `compat-shim`, `doc-or-example` — is the headline: it separates mechanism from org opinion at a glance. Rank the runtime org-bleed capabilities and cite each one's first `path:line`; list the workflow-defaults-only capabilities that a consumer can re-point without touching a naming literal; and give the per-consumer `otto.toml` section presence and extension-hook rows.

## Dossier E: contracts beside code

Purpose: give the judgment roles one compact summary of the four holistic surfaces — the tests that patch internals (A), the prose agents execute (B), the effect sites that write state (C) and the repo's own hygiene (F) — plus the verified record-shape signatures, so a critic reads the surfaces without opening `otto-surfaces.json`. Source: `otto-surfaces.json` (`meta.merge` for the row counts; `meta.surface_a`, `meta.surface_c` and `meta.surface_f` for each surface's own metadata; `meta.surface_b.command_and_flag_drift` and `meta.agent_test_coverage` for the drift and the measured coverage; `meta.desloppify` for the local mechanical run; and `badge_index` for the per-capability drawer badges), plus the verified signature rows read from `otto-inventory.json`.

Report each surface's row count against its cap, the Surface A described-row total (naming the overflow count when the candidate set exceeds the cap), the dead-command and dead-flag totals against the valid top verbs, the measured coverage ratio with its tested and untested split, the `desloppify` version with its per-detector counts, and the `badge_index` key coverage. **Never type a live count into this page or into the dossier**: resolve every figure from the parsed JSON at compile time and cite the field, because any number typed here is stale the moment the surfaces are rebuilt. End every claim with the field it rests on, and mark a row that no capability joins as unjoined rather than dropping it.

## Shape and budget of every dossier

Each dossier opens with a two-line scope statement naming its sources and pin, then a table of rows, then a "claims" list where every claim is one sentence with its citation, then an "uncertain" list naming the facts the compiler could not ground. Keep each dossier under four pages: the judgment roles are spending their budget on judgment, not on reading. End every claim with the field or `path:line` it rests on, so a critique treats an ungrounded statement as a question rather than as evidence.
