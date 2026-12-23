# RS1 round 1 — Read-model contract review

**Verdict: ACCEPT (pass).** No blocking findings. The read-model contract is
delivered as declared: one home per parser, one `Finding` projection, four public
read seams over one refusal channel, single-process isolation, and the
executable-prose and grammar floors. Three observations are declined in one line
each. One review round is consumed (`rounds used: 1 of 1`).

**Reviewer:** `transitions-dispatch-orchestrator` (read-only wake), on the
Mycelial fleet. This review re-derived every claim from the landed code at the
reviewed ref; it did not rely on the card authors' summaries.
**Date:** 23 December 2026.
**Review budget:** RS1 round 1 of 1. This report adds no round.
**Repository:** banodoco/otto.
**Reviewed ref:** `origin/main` @ `54e01d95` (`#833` merged; `#819`, `#818` on main).
**Authority:** otto-lead ruling [#175/7976059538](https://github.com/banodoco/otto/issues/175#issuecomment-7976059538)
(02:13Z — "Continue active authorized slice: **P1 RS1** ... on the read-model
contract at `origin/main@54e01d95`"), under the lane brief and the release master.

## Review basis and proof limits

This is a **read-model review on the exact head**. I read the pack's
[plan](../plan.md), [inputs](../inputs.md) and [tasks](../tasks.md), the
read-model contract [`docs/contract.md` §21](../../../../docs/contract.md)
(lines 1786–1811), and the landed card diffs: `P1-1` [#723](https://github.com/banodoco/otto/pull/723),
`P1-2` [#736](https://github.com/banodoco/otto/pull/736), `P1-3` [#741](https://github.com/banodoco/otto/pull/741),
`P1-4` [#762](https://github.com/banodoco/otto/pull/762), `P1-5` [#769](https://github.com/banodoco/otto/pull/769),
`P1-6` [#774](https://github.com/banodoco/otto/pull/774), `P1-7` [#759](https://github.com/banodoco/otto/pull/759),
`P1-7a` core [#724](https://github.com/banodoco/otto/pull/724) + Part 2b [#818](https://github.com/banodoco/otto/pull/818).

It ran no consumer command, opened no write path, and touched no record. Failure
cases are structural reads of the code, not executed consumer tests. The
`astrid-marketing` two-part deletability proof is plan completion item 4 and is
tracked separately; it is not this stop's instrument.

## Focused proof (this host, candidate head `54e01d95`)

| Check | Command | Result |
| --- | --- | --- |
| Isolation (P1-5) | `python3 -m unittest tests.test_read_seams_isolation` | 10 tests **OK** |
| Public seams (P1-4) | `python3 -m unittest tests.test_public_seams` | 10 **OK** |
| Neutrality (P1-6) | `python3 -m unittest tests.test_read_model_neutrality` | 6 **OK** |
| Grammar (P1-7a) | `python3 -m unittest tests.test_grammar` | 28 **OK** |
| Outcomes (P1-0b) | `python3 -m unittest tests.test_outcomes` | 19 **OK** |
| Parser spine (P1-2) | `python3 -m unittest tests.test_core_documents` | 6 **OK** |
| Views (P1-4) | `python3 -m unittest tests.test_views` | 24 **OK** |
| Dead-verb/flag lint (P1-7) | `python3 -m otto.cli --root dev check` | no dead verb or flag; only the pre-existing `skill-packages-current` gap (no generated packages on this host) |
| Grammar regen (P1-7a) | `python3 -m otto.cli --root dev docs grammar --check` | `generated tables are current` |

## Verified conditions

### 1. One home per parser (P1-2) — verified

`matches`, `parse`, `REPO`, `REPO_PATTERN` and `FENCE` are defined **only** in
`otto/core/documents.py`; the former sites (`otto/checks.py`, `otto/templates.py`,
`otto/records.py`, `otto/repos.py`, `otto/views.py`) read them from there. This
module is a stdlib-only leaf, so any reader imports it cycle-free.
`otto/impact.py:95 _matches` is a **delegate**, not a duplicate — it is
`return any(documents.matches(path, pattern) for pattern in patterns)` — so the
glob grammar still has one home.

### 2. One `Finding` projection (P1-3) — verified

`otto/health.py::project_finding` is the single pure, stateless projection;
`health.Finding.to_dict` and `otto/dispatch_types.py::Finding.to_dict` both read
through it (the latter by a deliberate local import, keeping `health` free of
`dispatch_types` at import time). A run confirms the dispatch carrier projects
through the one home:
`DFinding(code,source,detail,owner,action).to_dict()` →
`{'code','source','detail','owner','action','task','board','event_id','blocking'}`.

### 3. Four public read seams over one refusal channel (P1-4) — verified

`otto.workspace.resolve`, `otto.application.describe`, `otto.core.documents.parse`
and `otto.views.plan` all import from outside `otto/` with no `_` reach.
`documents.parse` is a pure string function and never refuses
(`parse("/a//b/./c") == ('a','b','c')`, `parse("") == ()`). `resolve(empty_root)`
returns a refused `Outcome` with `code="unresolved-binding"`, and
`Outcome.raise_if_refused()` raises `Refused`, which **is** a `ValueError`
subclass — so a caller guarding only malformed input still catches it. The
`REQUIRED_CODES` registry (`custody-identity`, `known-red-conflict`,
`known-red-unowned`, `list-empty`, `list-invalid-element`, `unresolved-binding`)
is present and composed.

### 4. P1-5 single-process isolation — **the condition this stop owns** — verified

Independently reproduced on the reviewed head (not merely the card's test):
`A → failing B → A` in one process returns **identical** capture maps,
`os.open` is the **same object** after the run, and `sys.modules` carries **no**
`_otto_workspace_*` entries. `otto/config.py` installs no
`sys.addaudithook` and no `os.open` rebind (AST-scanned). The four retired
private names (`_capture_workspace_inputs`, `_suspend_workspace_input_capture`,
`_block_regions`, `_live_lines`) are imported cross-module nowhere; their homes
are public (`otto.core.inputs`, `otto.views` / `otto.records`).

### 5. Executable-prose floor (P1-7) — verified

`otto check` fails closed on a dead verb or flag against the live argparse tree;
on this head it reports no dead verb or flag. The one dead command Surface B
measured (`otto ready` at `guidance/operating-contract.md:68`) is fixed to
`otto task ready`. The agent-test coverage ratchet baseline (`11/28`,
`dev/agent-tests/coverage-floor.json`) is in place and monotonic.

### 6. Grammar-as-data (P1-7a) — verified

`declarations._Validator` and `config._Validator` are **gone** (no match under
`otto/`); `Shape`/`F`/`check()` is the one structural `otto.toml` walker;
`otto docs grammar --check` reports the generated tables current, and
`tests/test_grammar.py` passes 28/28.

## Findings — dispositions

Every observation resolves to a **one-line decline**; none blocks the contract.

- **D1 — `health.project_finding` matches the dispatch carrier structurally.**
  It dispatches on `hasattr(finding, "code") and hasattr(finding, "blocking")`
  rather than an explicit type, to keep `health` from importing
  `dispatch_types` at import time. *Declined:* the card chose the structural
  match precisely to keep the seam one-directional, the function is total (it
  raises `TypeError` otherwise), and the real carrier unification is `P3-4`;
  only two framework carriers exist, so the match is not over-broad in practice.
- **D2 — `owner/name` regexes still exist in `otto/calibration/card.py:906` and
  `otto/hosts/session_index.py:32`.** *Declined:* those are not the P1-2
  duplicate — `calibration/` leaves the wheel with `RS0-3`, `hosts/` is the
  bastion lane's surface, and the pattern there (`^[^/\s]+/[^/\s]+$`) is a
  looser grammar than `documents.REPO`, so folding them in would change behavior,
  not remove a duplicate.
- **D3 — `CODES`/`CodeRegistry` is not iterable/mapping-like.** *Declined:*
  `P1-0b` is not an RS1 dependency; the readable surface is `REQUIRED_CODES` and
  `.owned`, which is what the acceptance criteria name. Cosmetic only.

## Verdict

**ACCEPT.** The read-model contract at `54e01d95` delivers the plan's completion
items 1–3 and 5–7 as written, and the P1-5 single-process isolation condition
this stop owns is verified. RS1 consumes its single round (`rounds used: 1 of 1`).
P1 `R` (post-RS completion/landing verification) is the next card.

**Limit.** This proves the read model only. It does not prove write authority
(`P2`'s), does not remove CLI sprawl (`P3`'s), and does not execute the
`astrid-marketing` consumer deletion (a consumer-owned adoption handoff).
