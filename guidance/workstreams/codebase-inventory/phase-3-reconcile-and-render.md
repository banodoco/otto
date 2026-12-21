---
description: Reconcile LOC by largest remainder, resolve global overlaps, gate integrity and render the offline HTML explorer and CSV exports.
skill: false
---

# Phase 3: reconcile and render

Phase 3 runs once, after every slice is accepted. It merges the slices, attributes the framework's LOC to capabilities, resolves the overlaps that are only visible across slices, gates the result, and renders the offline explorer and CSV exports. Its output is one `otto-inventory.json`, fixed by [inventory.schema.json](schemas/inventory.schema.json). The assembled dataset then passes through [Phase 3b](phase-3b-audit-and-extra-signals.md), which audits it, folds the shared I/O signals and verifies the explorer.

## Attribute LOC by largest remainder

Capability LOC is derived from file LOC, an integer that naive rounding cannot split without losing or inventing lines. Each file's LOC is divided among the capabilities that own it with the largest-remainder method: floor each exact share, then hand the leftover lines to the capabilities with the largest fractional parts, breaking ties by capability ID. The attribution sums exactly to the framework LOC, so no line is dropped and none is counted twice.

## Resolve the global overlaps

Overlaps that no single slice can see, such as a module basename used in two domains, a symbol reached through two capability boundaries, or a consumer file that parallels more than one unit, are collected in one global pass and emitted as typed `overlaps` rows. Each row carries a kind, the participating paths or IDs, and a one-line note.

## Gate integrity

The integrity gate checks that the merged dataset is internally consistent: every referenced capability and concept ID exists, every code unit and symbol appears exactly once, the LOC totals match the Phase 0 snapshot, and the overlap and consumer sections are complete. Any violation fails the render, so a broken dataset is never published.

## Render the explorer and exports

The renderer emits one self-contained offline HTML explorer and the CSV exports from the validated JSON, with no network fetch. Every explorer row and every CSV line cites the exact path and line it came from, so a reader can trace any claim back to source.

## Verify the explorer's interaction

Rendering is not proof that the explorer works. The rendered file is opened in a headless browser and driven the way a reader would: every view, filter, sort and drawer state round-trips through the URL hash, the detail drawer opens from a treemap or scatter click and closes on `Esc` and backdrop click, and each cross-link moves between capabilities, code units, concepts and dependencies with no network request. A failed interaction is fixed in the renderer, never patched into the generated HTML; the full procedure is in [Phase 3b](phase-3b-audit-and-extra-signals.md).

## Read from the frozen artifacts only

`reconcile_inventory.py` merges the frozen registry and the accepted slices into `otto-inventory.json`, `render_explorer.py` renders that JSON, and `verify_inventory.py` re-derives every invariant from the same artifacts independently; none of the three re-derives a source fact, so Phase 3 is reproducible from the artifacts alone. The final dataset is validated against [inventory.schema.json](schemas/inventory.schema.json) and follows the [workstream](../codebase-inventory.md).
