---
description: Audit the reconciled dataset against structural questions, run the Holistic Surfaces pass over four capped row kinds, fold shared I/O signals, extract the extra deterministic signals, and verify the offline explorer in a headless DOM.
skill: false
---

# Phase 3b: live-dataset audit, extra signals and explorer verification

Phase 3b runs after [Phase 3](phase-3-reconcile-and-render.md) has produced `otto-inventory.json`. It does four things the merge alone cannot: an independent Astra (`S`) audit of the assembled dataset against concrete structural questions, a deterministic cleanup pass that folds shared I/O into groups, the extra deterministic signals a refactor lane needs, and the **Holistic Surfaces pass** over four capped row kinds. It is read-only over the frozen artifacts and never re-derives a Phase 0 fact.

## Astra (`S`) live-dataset audit

Once the dataset is assembled, hand it to an independent Astra (`S`) reader and ask concrete structural questions, not a vibe check. Each question is a claim the assembled numbers must survive, and each is written as a gate a script can re-run so the audit is never a one-off read:

- **CLI fan-out.** Does any consumer's CLI-hit total exceed its distinct verb count? A capability cannot be invoked more times than there are distinct verbs, so `cli_verb_hits <= distinct` for every consumer; the audit also pins the known-scale figures (`astrid-dev` is not 825 hits, `astrid-marketing` is not 276) so an inflation bug is caught at the boundary.
- **Private reaches.** Do the recorded `private-reach` rows name the exact symbols the consumers actually reach — for example `_api` and `_board_binding` in `astrid-dev`, `_block_regions` in `astrid-marketing` — and is each relay pin a real SHA rather than an unpinned local main?
- **Graph inflation.** Does the capability graph count `otto/cli.py`'s glue edges, or does it report the honest edge count with the glue removed?
- **Pin coverage.** Is every `pin_availability` value exactly `full` or `partial`, does its word form agree with the boolean, and does the claimed `n/m` coverage fall in range?
- **Org merge.** Do the two `astrid-marketing` checkouts resolve to one organisation while the distinct-org count stays bounded, and are production and test sites both non-zero?

A question that fails is a cleanup instruction, not a new fact. The audit's job is to make the assembled dataset honest, not to widen it.

## Deterministic cleanup: fold the shared I/O signals

The per-capability scan will report the same I/O signal — filesystem write, json state, subprocess, git, markdown, toml, http network, github api, sqlite — against many capabilities at once. Report each signal **once** as a group rather than as one row per pair: nine `io_signal_groups` fold what would otherwise be 1,650 pair rows, and no I/O kind may leak back into the `overlaps` array. The fold is deterministic and provable: the group count is nine, the folded pair count is recovered exactly by `sum(g.cap_count * (g.cap_count - 1) / 2)`, and each group's members match its cap list. This is the cleanup the rendered orientation summary reports as its result; the audit above is what proves it holds.

## Extra deterministic signals

A refactor lane needs three further facts that the inventory proper does not carry, and [`extract_extra_signals.py`](tools/extract_extra_signals.py) computes them from the pinned sources and the frozen inventory, read-only:

1. **Literal-context breakdown.** For every `mixed` or `org-opinion` capability, classify each concrete literal as runtime org-bleed, a generalizable workflow default, a legacy compat shim, or doc/example prose. The split separates mechanism from org opinion at a glance and names the capabilities whose runtime module carries an org literal.
2. **Adapter-section breakdown.** AST-group the consumer adapters — the `astrid-dev` Otto adapters by functional section — into exact LOC and the exact `otto.*` symbols each section touches, so a seam failure is attributable to a section rather than to a file.
3. **Co-change and multi-writer state.** Git co-change pairs that share no import edge, plus the persisted-state targets grouped by writer and reader count, so a refactor can sequence around files that change together and converge on one writer before moving state.

The script takes the same portable flags as the pipeline (`--config` / `--work-dir` / `--out-dir`; see [the tools readme](tools/README.md)) and writes `extra-signals.json`. Every judgment role reads these signals only through the compiled [dossiers](../architecture-audit-and-refactor-lane/dossier-templates.md), never by re-running the scan.

## Offline HTML JS/DOM verification

The [renderer](phase-3-reconcile-and-render.md) emits a single self-contained explorer, so its correctness is an interaction property, not just a parse. Open the rendered file in a headless browser and exercise its DOM the way a reader would: that every view, filter, sort and open drawer writes to the URL hash and that loading a hashed URL restores the same state; that the detail drawer opens from a treemap or scatter click and closes on `Esc` and on a backdrop click; and that every cross-link in the drawer moves between capabilities, code units, concepts and dependencies without a network request. A failed interaction is a render bug fixed in the renderer, never patched in the generated HTML. Verification is complete when the explorer loads with no external request and every recorded interaction works from a cold open.

## The Holistic Surfaces pass

The inventory proper covers modules and symbols. The **Holistic Surfaces pass** extends the same deterministic `N`/`D` discipline to four more row kinds an agent-run org depends on — the tests that lock in internals, the prose agents execute, the effect sites that write state, and the repo's own hygiene — and runs as four portable scripts over the frozen pins, sharing one verifier, one `S` spot-check and one loop.

### The four capped surfaces

| Surface | Row | Cap | `N` (deterministic extract) | `D` (DeepSeek describe) |
| --- | --- | --- | --- | --- |
| **A — Missing Ports Map** | one test-mock / private-import target, grouped by `prod_module.attr` | ≤ 60 described | AST over `otto/tests/`: every `patch.object` / `patch.dict` target and `_` test import, labelled 3-way | port name + rationale, only on the non-public-seam rows |
| **B — Mechanical Prose Drift & Coverage** | one dead command/flag, plus the measured coverage | deterministic | every `otto <verb> --flag` in `guidance/`, `templates/` and the `cli.py` epilog checked against the live parser; the measured agent-test coverage; the `RS0-5b` guidance diff | none |
| **C — Narrowed Effect Sites** | one write / silent-except / env read | ≤ 250 total | AST over `otto/` and `deploy/aws/`: `.write_text` vs `os.replace`, silent and broad excepts on commit paths, distinct `os.environ` names — merged with the local `desloppify` mechanical findings | three sequential per-classifier batches (writes / excepts / env), each ≤ 80 rows |
| **F — Repo Hygiene & Cross-language** | one oversized blob / duplicate / cross-language group | ≤ 30 | tracked blobs over 100 KB, byte-identical fixture duplicates, and `kind=cross_language` groups (`integrations/issue-channel/` JS/TS plus shell) | none |

### Strict `N` vs `D`

Every row ships two disjoint column sets. `n` holds only deterministic facts and must carry non-empty `signal_ids`; `d` holds only DeepSeek judgements and its keys must be disjoint from `n`'s, so a judgement never overwrites a fact. The verifier fails closed if a `d` cell does not cite at least one existing `n` signal id, or an explicit `skip` clause. Surface A's `N` pass labels every seam **3-way** — `existing_public_seam:<sym>`, `private_symbol`, or `imported_name` — and it never auto-skips a monkeypatched **public** symbol: a public symbol that tests reach by patch is exactly the missing-port evidence the surface exists to find. Every `D` column carries a `look_for`/`skip` contract, so the describer is told what to match and what to leave.

### The independent verifier

[`verify_surfaces.py`](tools/verify_surfaces.py) is authored in parallel with the extractors — verifier author ≠ data author — straight from the verification contract, and ships with failing bad fixtures plus a `--self-test` (one good payload must pass and six bad ones must fail). It re-hashes the frozen `core.sha256` before it trusts a row, checks every `path` resolves and every `cap_id` exists, enforces the `N`/`D` separation and the row caps, and re-derives the `badge_index` counts. It exits non-zero on the first non-empty failure set.

### The stratified `S` spot-check and its calibrated escalation

Astra (`S`) reads a stratified ten-row sample per surface — Surface A: the most-patched `D` rows first plus a few `existing_public_seam` rows the matcher might have mislabelled; Surface C: at least three rows per classifier plus one random. Battle-Test #1 calibrated the escalation rule: `0` failures is `PASS`; exactly `1` failure fixes the row and re-runs that classifier if the rule tightened; **`≥2` failures — or any failure on a record-commit write or a `secret` env hit — makes Main tighten `look_for`/`skip`, re-describe the class, and Astra check a fresh non-overlapping ten-row sample (`max 1 retry`), after which the surface ships `N`-only** and the calibration is logged as a finding. The loop dispatches an `N` worker to apply the spot-check fixes and Main re-runs the verifier.

### The local `desloppify` runner

Surface C merges the local `desloppify` **mechanical detectors only** — never its subjective `review` pass — run over a **scratch copy** of the snapshot, so the frozen tree is never mutated. The console shim is broken, so the run is `PYTHONPATH=<skill> python3 -m desloppify …`; where a detector is not exposed through the CLI, the in-process fallback covers `dict_keys`, `signature` and `global_mutable_config` directly. The run records the tool version, its per-detector counts and its status, and the original snapshot hash is verified untouched before and after.

The offline library surface is exactly five pure calls, invoked in-process over the scratch copy; their outputs are the sole input contract, `desloppify_run.json` — no adapter script is added, so the blueprint stays at twelve deterministic inventory scripts:

```
detect_schema_drift          -> mechanical_detectors.dict_keys_schema_drift
detect_dict_key_flow         -> mechanical_detectors.dict_keys_flow
detect_signature_variance    -> mechanical_detectors.signature_variance
detect_global_mutable_config -> mechanical_detectors.global_mutable_config
detect_layer_violations      -> mechanical_detectors.layer_violations
```

### Process-global mutation index

`surface_c_n.json` also carries a `process_mutation_sites` **metadata-only** index — it is never a Surface C row, so it changes no row count, no cap and no `C_ENUM` value, and `verify_surfaces.py` never reads it. A deterministic AST pass records the process-global hazards a single-process stress test must negative-prove: an installed audit hook (`sys.addaudithook(...)`), a rebound stdlib seam (`os.open = ...`), and a child launched with the whole parent environment (`env=os.environ` / `env=dict(os.environ)`). Each entry is `{path, line, kind, enclosing_qualname}`, `kind` being one of `audithook` / `os_open_rebind` / `environ_forward`, and lane cards cite a site by `path:line`.

### `badge_index` drawer badges

[`assemble_surfaces.py`](tools/assemble_surfaces.py) precomputes a `badge_index` — `{cap_id | unit_id: {tests_patch, effect_sites, drift_hits, rows:[…]}}` — joining each surface row to its containing capability and code unit. The explorer renders expanding drawer badges from that index alone: a badge tagged `described` is a DeepSeek judgement, while `patched symbols` and `mechanical facts` are deterministic, so facts and judgements never mix under one pill. The render asserts the HTML badge counts equal the `badge_index` and captures a capability-drawer and a code-unit-drawer screenshot as proof.

### The Graduation Rule

A surface table exists to produce mechanical checks, so it is retired the moment it has done its job. A finding class seen **≥3 times with a deterministic signature** graduates out of the semantic table into a mechanical check and is skipped thereafter, routed by the Amendment 5 ownership boundary: a **file-local** class joins `pack:desloppify`'s mechanical detectors, while a **cross-unit or cross-surface** class becomes an `otto check`. A table with **0 tasked findings across two consecutive runs** is retired; and from the second run on, the verifier carries a **suspect guard** — a class that drops from ≥5 to 0 between runs is held as an extractor regression until it is proved a fix, never read as an improvement.

## Completion

The Astra audit passes every structural question as a re-runnable gate; the nine I/O signal groups fold the pair rows exactly and no I/O kind remains in `overlaps`; `extra-signals.json` is written from the portable flags; the explorer passes the headless JS/DOM interaction check offline; and the four Holistic Surfaces artifacts verify independently — one good payload passes and six bad fixtures fail, every `D` cell cites an `N` signal, and the row caps hold. Only then is `otto-inventory.json`, its explorer and its surfaces fit to hand to the [architecture audit and refactor lane](../architecture-audit-and-refactor-lane.md).
