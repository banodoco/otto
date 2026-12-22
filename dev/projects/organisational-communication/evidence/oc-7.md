# OC-7 · Hand off to the existing owners

[Plan](../plan.md) · [Proposed contract](../contract.md) · [Source comparison](coverage.md) · [OC-6 evidence](oc-6.md) · [First turn](../first-turn.md)

**21 December 2026.** The [OC-7](../tasks.md) handoff record: the proven change, the
actual pins, the remaining differences, the selected owner for each consumer decision
and the reversal. It records only — no product code, no `tasks.md`/`rounds.md` edit and
no live send. Each consumer decision stays local to its named owner.

## The proven change

One read-only view from an accepted assignment to its outstanding correspondence,
composed from the existing readers at the board command boundary. No new mailbox,
scheduler, registry or durable store; the exchange stays at its original GitHub
location and the consequential decision is linked from the canonical record.

| Card | What it added | Merged |
| --- | --- | --- |
| OC-3 | `otto board outstanding` — one explained row per obligation, deduplicated across subscriptions and qualified by coverage (`otto/correspondence.py`: `outstanding`, `render_outstanding`, `run_outstanding_command`). | [#663](https://github.com/banodoco/otto/pull/663) `4d9176f` |
| OC-4 | `resolve_line(purpose, scope=…)` — resolves a `report`/`ask`/`coordinate`/`exception`/`approve` line from derived relations; a declared line only breaks a genuine tie (`otto/correspondence.py`, `LINE_PURPOSES`). | [#669](https://github.com/banodoco/otto/pull/669) `5c99b42` |
| OC-5 | The existing brief links the read view and response composition re-resolves the binding, generation, tail and authority before any effect (`otto/runtime/brief.py`: `DEFAULT_COMMANDS["outstanding"]`, `_render_layer_envelope`). | [#680](https://github.com/banodoco/otto/pull/680) `6c15ad8` |
| OC-6 | The two-workspace rehearsal: six acceptance cases, cold/warm request accounting, a genuine summary-disabled reversal, and a blinded actor with an independent judge (`tests/test_oc6_rehearsal.py`; record [`oc-6.md`](oc-6.md)). | [#683](https://github.com/banodoco/otto/pull/683) `a17f8ea` |

**Review disposition.** The declared `R` review (route `S`, round 1 of 1) returned HOLD
with five blocking findings ([#176/7915657687](https://github.com/banodoco/otto/issues/176#issuecomment-7915657687)).
All five are now closed at source: findings 1 (the rendered command could not parse),
2 (false closure past `--now`) and 4 (unbound custody dropped the restriction) in
[#694](https://github.com/banodoco/otto/pull/694) `0392982`; finding 3 (guard identity
assumed `subject.event_id == message_id`) in [#697](https://github.com/banodoco/otto/pull/697)
`ccb8de5`; finding 5 (discovery and reversal unproved) in
[#701](https://github.com/banodoco/otto/pull/701) `5d11d3a`. The dispositions stand
against the revision below.

## Actual pins

Read at `origin/main @ 8fe3951`. The reader is the landed source in this repository —
one package, no fork.

| Pin | Value (revision) |
| --- | --- |
| Reader source | `banodoco/otto@8fe3951`, `otto.__version__` `0.6.0` |
| `otto/correspondence.py` | `11789cc1cc3765656d52d15237b03e99968e6240` |
| `otto/boards.py` | `233ca8688a7288e8ecdf240b1f6d9fadf94c2295` |
| `otto/health.py` | `e418f4be486dd432db300ccd0f6a717abf49c104` |
| `otto/cli.py` | `111cba8339afe7ac95861cf21e2a63d153a66b57` |
| Rehearsal workspace D | `otto-dev@ba84fc5` (accepted dispatch snapshot) |
| Rehearsal workspace C | `banodoco/astrid-marketing@ff9a8107951c5619404c9fd6dac80c02191f2b08` (no dispatch) |

Consumer declarations, from the [source comparison](coverage.md) (read at `0d6205e`,
20 December 2026) and re-read tonight: the dev workspace
[`dev/otto.toml`](../../../otto.toml) pins released Otto `v0.5.0` at `31249c4`, while
[`dev/otto-version.txt`](../../../otto-version.txt) still reads `0.3.0`; Astrid Dev
declares `a66b18d`; the Hub records `0.5.0`. Refresh each against the landing base and
the selected installation before any grant ([inputs.md](../inputs.md#source-identities)).

## Remaining differences

Named, not waived. Each stays with its owner.

| Difference | Owner | State |
| --- | --- | --- |
| Live consumer pins not refreshed or installed (dev `v0.5.0`, astrid-dev `a66b18d`, Hub `0.5.0`) | Consumer owners ([OC-D6](../inputs.md), open) | Owner-gated; the offline reader behaviour they consume is what OC-6 proves |
| `dev/otto-version.txt` (`0.3.0`) disagrees with the `dev/otto.toml` pin (`v0.5.0`) | Dev workspace records | Recorded drift; refresh with the pin |
| `_mapping_guard` may append `None` to `GuardIndex.unmapped` on a non-mapping entry | Reader — Boards and Hosts | Non-blocking; guard on the next `correspondence.py` touch |
| Selection, inheritance and optional line policy proposed, not enabled | Templates ([OC-D2](../inputs.md), [OC-D3](../inputs.md)) | This handoff enables no declaration |
| Cross-workspace viewer | Workspace Management ([OC-D8](../inputs.md)) | Deferred; reopen on measured cost |
| astrid-dev command-family switches | astrid-dev, via the [HB-9 shadow plan](../../agent-hosts-and-boards/evidence/hb-9-shadow-plan.md) and the `SW-9` receipt | Owner-gated; no switch here |

## Selected owner

The smallest proven change is offered to the project that already owns the boundary.
No implementation card goes to two lanes. Reviewers are the current holders of each
boundary at the time of the decision.

| Boundary | Owner | Decision kept local |
| --- | --- | --- |
| Reader behaviour (`outstanding`, `resolve_line`) | Boards and Hosts (`agent-hosts-and-boards`) | Whether the view is offered from guidance alone, from the brief, or as the board command |
| Guarded evidence and the dispatch-snapshot join | Transitions and Dispatch (`task-dispatch-and-flow`) | Event grammar, scope signals and the accepted snapshot stay authoritative |
| Inherited choices, templates and optional line policy | Templates (`organisation-templates`, `software-development-template`) | Which relative-recipient/destination declaration, if any, to enable |
| Projection of the brief line into a run | Runtime (`workspace-runtime-and-coordination`, WR-7) | Whether the summary is embedded or linked |
| Shared reads and the conditional cache | Fleet Operations (`shared-github-reads`) | Rollout and budget of the conditional reader |
| Cross-workspace viewer | Workspace Management | Deferred ([OC-D8](../inputs.md)) |

## Reversal

The optional view is a declared line, never a durable record. Removing it restores
prior behaviour: the derived resolution is unchanged (`via=derived`), and the native
links and obligations, the workspace `tasks.md` and `permissions.json`, and the shared
`OTTO_BOARD_SEND_STORE` journal are byte-identical with the line present and removed.

Proof: `tests/test_oc6_rehearsal.py::WorkspaceRehearsalTests::test_disabling_the_optional_view_leaves_native_facts_untouched`
(OC-6 acceptance case 6). No comment moves and no authority is rebuilt. A reversal is
local to the consumer: it never moves board history, pending asks or per-session
delivery state.

## Reproduce

~~~sh
python3 -m unittest tests.test_correspondence tests.test_oc6_rehearsal
python3 -m otto.cli --root dev views generate && python3 -m otto.cli --root dev check

# the read view, from an accepted assignment (offline fixture, or a live board)
python3 -m otto.cli --root dev board outstanding --fixture <board.json> --to <role> --run <run>
python3 -m otto.cli --root dev board outstanding owner/repo#<n> --to <role> --run <run>
~~~

## Limits

An offline simulation over synthetic recorded pins and a scripted REST transport: it
runs no dispatcher, fetches no denied board itself, installs no template and grants no
send. No live pilot follows from a passing rehearsal, and the consumer pins above are
refreshed against the landing base before any switch. See the fuller [OC-6 limits](oc-6.md#limits).
