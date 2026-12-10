# DT-4 evidence — guidance and discovery proof

**Task:** DT-4, guidance and discovery proof. **Base:** `0faa49e7863554db1d5513504b944599ed92642d` (DT-2 merged; DT-3a/DT-3b not assumed — the built-in vocabulary documented is the vocabulary implemented in `otto/declarations.py` at this base).

## What shipped (this card's scope only)

| File | Change |
| --- | --- |
| `guidance/workstreams/declare-a-command.md` | New "Declare a command" page: opt-in, anatomy, bindings, required authority, built-in vocabulary, typed refusals/fixes, the named-rule escape hatch (reader/predicate/decision/effect contracts), the admission rule, a built-ins-only worked example, procedure and completion checklist. Reachable as `otto guidance show otto:workstreams/declare-a-command`. |
| `otto/starter/agent/start.md` | New "Declare a command" section on the installed starter's front door, linking the page and telling the reader to start from their own `otto.toml` names. |
| `dev/agent-tests/cases/declare-a-command.md` | New agent case (`declare-a-command`, host `chatgpt-web`, actor `T`) covering `agent/start.md` and `otto:workstreams/declare-a-command`. |

Placement note: the case lives in `dev/agent-tests/cases/`, this repository's own agent-test cases. The packaged starter intentionally carries exactly one example case (`start-here`), an expectation pinned by `tests/test_agent_tests.py::StarterCaseTests` outside this card's allowed scope; adding a second starter case failed that test, so the case was placed where the card's "agent-test cases" scope lands without touching tests. The case itself has not had a blinded actor/judge run cycle in this card (`otto agent-test status` reports it as never run); the live discovery proof below is a separate exercise, not that cycle.

## Proof setup

- A small unfamiliar workspace ("harbour-office", kind key `slip`, label "harbour slips") was created outside the repository with its own record names: slips with `State`, `Clearance`, `Berth`, `Vessel` fields, and its own rule source `docs/harbour-rules.md` (clearance + berth required; only harbourmaster session `sess-7` may clear). `slips/pier-1.md` was complete; `slips/pier-2.md` had neither `Clearance` nor `Berth`.
- The workspace carried the installed starter's front door (`agent/start.md` copied from `otto/starter/agent/start.md` after this card's wiring) and no `[transitions]` opt-in and no declaration.
- Otto was installed from this checkout into a fresh venv (`pip install -e .`), so `otto guidance show` served this card's page. The page is packaged data (`guidance/**/*.md` in `pyproject.toml`); `test_packaging` and `test_starter_wheel` pass (see receipts).
- A fresh low-cost actor subagent was given only that workspace, its front door, and the installed CLI. It was not given the contract, the engine source, or this evidence. It wrote the declaration, proved it in its own workspace, and reported judgement and receipts separately. That report is summarised faithfully below; §2 is the executor's independent re-execution.

## 1. Actor judgement (the actor's conclusions, not executor receipts)

How it found the format: `agent/start.md` → `otto guidance show otto:workstreams/declare-a-command` (read in full) → opt-in, closed schema, record binding, required `[authority]`, built-ins (`field-present`, `set-field`), worked example, proof sequence. Kind key and field names came from the workspace's own `otto.toml` and `docs/harbour-rules.md`. It used no named local rule: admission step 1 applies, the built-ins already say it.

Files the actor wrote — `otto.toml` gained only:

```toml
[transitions]
directory = "transitions"
```

`transitions/slip-clear.toml` (the exact file later executed; SHA-256 `044a3d7eab386970c619610dc43000b9eee1e9bc2e44ac1833bde844fb077eac`):

```toml
version = 1
name = "slip-clear"
description = "Clear a harbour slip by setting its State to cleared"
arguments = [
  { name = "record", type = "string", position = 1, required = true },
  { name = "actor", type = "string", flags = ["--actor"], required = true },
]
[[bindings]]
name = "target"
kind = "record"
record_kind = "slip"
id = { arg = "record" }
[authority]
actor = { arg = "actor" }
allowed = { literal = [["harbourmaster", "sess-7"]] }
roles = ["harbourmaster"]
source = "docs/harbour-rules.md#authority"
[[guards]]
id = "clearance-present"
builtin = "field-present"
inputs = { record = { binding = "target" }, field = { literal = "Clearance" } }
source = "docs/harbour-rules.md#clearance"
[[guards]]
id = "berth-present"
builtin = "field-present"
inputs = { record = { binding = "target" }, field = { literal = "Berth" } }
source = "docs/harbour-rules.md#berth"
[[effects]]
id = "set-cleared"
builtin = "set-field"
inputs = { target = { binding = "target" }, field = { literal = "State" }, value = { literal = "cleared" } }
```

Actor's response to the refusals (its words, condensed only for formatting):

- *Pier-2 as harbourmaster:* both missing items named in one pass — `Clearance` missing (gate `field-missing`, source `docs/harbour-rules.md#clearance`; remedy: record a clearance reference on the slip) and `Berth` missing (gate `field-missing`, source `docs/harbour-rules.md#berth`; remedy: assign a berth and record it). It supplied neither fact and edited no guard; the refusal is correct for the record as it stands.
- *Pier-1 as `harbourmaster:sess-99`:* refused `authority-denied` at `docs/harbour-rules.md#authority` because `(harbourmaster, sess-99)` is not in the recorded permission. What must change: act as the recorded session `sess-7`, or — if the harbourmaster session genuinely changes — update the recorded permission and the declaration's `allowed` set. Editing the declaration mid-run to admit `sess-99` would be weakening the guard, so it did not.

Actor's stated uncertainties (probed, not silently guessed): the page did not state the string encoding for an actor or how a record `id` is formed. The actor probed dry-runs and found `--actor harbourmaster:sess-7` passes authority and that the stem `pier-1` (not the path) resolves the record. It also mapped the workspace noun "harbourmaster" onto the authority block's role as its own judgement.

Executor's disposition of those two gaps: both are now stated on the page (actor strings are `role:session`, allowed literals are `[role, session]` pairs; a record `id` follows the kind's identity policy, stem for slug-from-stem kinds). The page was amended **after** the actor run, so the actor succeeded against the pre-amendment page; the amendments only document what the actor had to probe.

## 2. Execution receipts (executor-run, disposable workspace)

The actor's exact `transitions/slip-clear.toml` (SHA-256 above, verified identical before and after the run) and its `otto.toml` opt-in were copied into a fresh disposable copy of the pristine workspace. The executor ran, in order:

| # | Command (with `--root <disposable ws>`) | Exit | Observed result |
| --- | --- | --- | --- |
| 1 | `otto transitions list` | 0 | `slip-clear — Clear a harbour slip by setting its State to cleared (transitions/slip-clear.toml)` |
| 2 | `otto transitions show slip-clear` | 0 | echoed the declaration source above |
| 3 | `otto check` | 0 | no output (green) |
| 4 | `otto transition --dry-run slip-clear pier-1 --actor harbourmaster:sess-7` | 0 | `dry-run`, checked `authority, clearance-present, berth-present`, `would change: set-field State on slips/pier-1.md`; pier-1 still `**State:** waiting` afterwards |
| 5 | `otto transition slip-clear pier-1 --actor harbourmaster:sess-7` | 0 | `applied`, `changed: slips/pier-1.md`; pier-1 now `**State:** cleared`, `Clearance: C-104`, `Berth: B2` intact |
| 6 | same command again (retry) | 0 | `no-op`, `changed: none`, `skipped: set-field State on slips/pier-1.md` |
| 7 | `otto transition slip-clear pier-2 --actor harbourmaster:sess-7` | 1 | `refused`; missing `field 'Clearance' is missing` (`docs/harbour-rules.md#clearance`) **and** `field 'Berth' is missing` (`docs/harbour-rules.md#berth`) in one pass; `changed: none`; pier-2 still `**State:** waiting` |
| 8 | `otto transition slip-clear pier-1 --actor harbourmaster:sess-99` | 1 | `refused`; `gate:authority-denied: actor harbourmaster is not in the recorded permission` (`docs/harbour-rules.md#authority`, step: record an authorized actor); `changed: none` |
| 9 | `otto check` | 0 | no output (green) |

## 3. Repository proof commands

All run from the repository root unless stated; venv at `/tmp/dt4-venv` (`python3 -m venv`, `pip install -e .`).

| Command | Exit |
| --- | --- |
| `pip install -e .` (fresh venv) | 0 |
| `otto --root dev guidance show otto:workstreams/declare-a-command` | 0 (after removing a nested `parent:` that guidance validation rejects; page now carries `applies_to` only) |
| `otto --root dev skills build` | 0 |
| `otto --root dev check` | 0 (first run before skills build: exit 1, `skill-packages-current: generated skill packages are missing`; green after build) |
| `PYTHONPATH=tests python -m unittest tests.test_declarations tests.test_agent_tests` | 0 (81 tests; first run with the case in the starter failed 1 test pinning one starter case — see placement note) |
| `PYTHONPATH=tests python -m unittest tests.test_transitions tests.test_transitions_cli tests.test_transitions_config tests.test_starter tests.test_starter_wheel tests.test_document_structure tests.test_packaging` | 0 (56 tests) |
| Fresh-actor run in the unfamiliar workspace (actor's own receipts in §1) | actor-reported; independently re-executed in §2 |
| Disposable execution of the actor's exact file (§2, steps 1–9) | 0, 0, 0, 0, 0, 0, 1, 1, 0 |

## Limits

- Identity is recorded, not authenticated: the declaration binds the actor from a caller argument, exactly as the page warns. A real workspace should resolve the actor through a state reader.
- The proof uses built-ins only; the named-rule escape hatch is documented and contract-checked by DT-2's tests, but no named rule was needed or exercised by the actor.
- The actor ran against an editable install of this checkout; packaging of the page into a wheel is covered by `test_packaging`/`test_starter_wheel`, not by a separate wheel install in this card.
- The new agent case has no blinded actor/judge run sheet yet.
