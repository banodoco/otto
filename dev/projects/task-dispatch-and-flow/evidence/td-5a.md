# TD-5a — Otto-dev adoption evidence

## Baseline identities (recorded before the first write)

- Main commit (`git rev-parse main`, equal to `HEAD` at capture): `439b9b6dc7e5420639e52f8ad28d4d4525ceba97`
- Package pin in `dev/otto.toml` `[otto]`: commit `6587318bf07f201d215f6ca859b29c3777e3d076`, tag `v0.4.0`
- Source commit (this checkout, baseline `HEAD` at capture): `439b9b6dc7e5420639e52f8ad28d4d4525ceba97`
- Configuration identity before adoption: SHA-256 of `dev/otto.toml` =
  `b269e969d2b39c7e1e310b8f8d3fdc927372c4201c5d47dd1931c30b99a1b6cd`;
  SHA-256 of `dev/delivery.py` =
  `41c7bc1242828ada98de3c0b59d09e48b4422d340ca98ee810b0cb2cce90d343`
  (both re-verified against commit `439b9b6` in this repair turn).
- Rollback commit: `439b9b6dc7e5420639e52f8ad28d4d4525ceba97`. Rollback reverts the
  nine adopted paths to this commit and discards the isolated installation below.
  No package pin is changed by this card.

## Six bound sources (each this repository's real record)

No fixture record is bound. The manifest at
`dev/transitions/dispatch/manifest.toml` names these bindings; the readers
in `dev/delivery.py` (`bind_dispatch_rules` composed in `register_rules`)
read only the records below.

1. **Cards — declared-transitions task table.** `dev/projects/declared-transitions/tasks.md`,
   read by `_dispatch_cards` for slug `declared-transitions` (binding
   `otto-dev.cards`). Rows become `task:declared-transitions/<id>` cards.
2. **Cards — task-dispatch-and-flow task table.**
   `dev/projects/task-dispatch-and-flow/tasks.md`, read by `_dispatch_cards`
   for slug `task-dispatch-and-flow` (binding `otto-dev.cards`). This holds
   the TD-5a card itself (`task:task-dispatch-and-flow/TD-5a`, route N, open).
3. **Actors — verified slot assignments.** `dev/hosts/slots.json`, read by
   `_dispatch_actor_keys` (binding `otto-dev.actors`):
   `transitions-dispatch-orchestrator`, session
   `01a25cfd-cf2a-7000-be7e-5353971b4a59`, generation 1, and
   `transitions-dispatch-manager` (this lane's dispatcher), session
   `01a25d8e-2a5b-7000-9e9e-8a880398d6b4`, generation 1. Both are hourly
   standing slots in run `otto-organisations-2026-12`. The test
   `test_real_records_are_bound_not_fixtures` asserts both session refs
   against `slots.json` and generation 1 for every actor.
4. **Authority — lane brief.** `dev/releases/dispatch-mechanism/briefs/transitions-and-dispatch.md`:
   section "How it runs" (one dispatcher for the lane; the dispatcher reads
   both projects' boards; dispatcher proves each task on its own checkout)
   and section "Roles" (the orchestrator "gives every GO" and creates no
   task worker; the dispatcher is "the accountable manager for both
   projects" and runs every card's worker or chat and its proof). This is
   encoded in `_DispatchAuthority`: the orchestrator gives GO/scope and the
   dispatcher (manager) is the ordinary proof decider; card proof decider
   and dispatcher are both the manager key, generation 1.
5. **Boards — the four real boards.** Lane board `board:transitions-and-dispatch`
   = `banodoco/otto` issue 175 (`lane:transitions-and-dispatch`); project
   boards `board:declared-transitions` = issue 131
   (`project:declared-transitions`) and `board:task-dispatch-and-flow` =
   issue 177 (`project:task-dispatch-and-flow`); Lead board `board:lead` =
   issue 174 (`release:dispatch-mechanism`). Declared in `DISPATCH_BOARDS`
   in `dev/delivery.py`, read by `_dispatch_boards` (binding
   `otto-dev.boards`); the lane brief's launch text names the same four
   numbers (175 lane, 131 and 177 projects, 174 Lead).
6. **Proofs — merged-head receipts in the task tables.** `_DispatchProofs`
   (binding `otto-dev.proofs`) records the `MERGED` receipts in both
   projects' task tables: 15 in `declared-transitions/tasks.md` and 25 in
   `task-dispatch-and-flow/tasks.md`, e.g. TD-7 merged on issue 177
   (`#issuecomment-7593369144`, head `efae1f2`) and DT receipts on issue
   131. Closure grants only an exact recorded ref on the card's own row.

Two further manifest declarations are read through registered rules, not
fixtures: the known-red register (`otto-dev.known-red`, steward = the
orchestrator actor above, matcher `dispatch.known-red`) and the schedule
(`otto-dev.slots` over the same `dev/hosts/slots.json` table, binding
`slot_table = "otto-dev.slots"`). The two start-duty pairs the ordinary
queue requires are declared in the manifest: `task-start-duty` (signal
`task-start`, owner `dispatcher`) and `owner-task-start-duty` (signal
`owner-task-start`, owner `owner`).

Repair note (defect 1): the faked board transport in the test serves
`banodoco/otto` issue 177 (`/repos/banodoco/otto/issues/177…`, board
`board:task-dispatch-and-flow`), not the fixture repository endpoint; the
fixture `NativeTransport` is no longer imported. The faked readers are
named `read_cards`/`read_actors`/`read_proofs` so the faked record
attributes do not shadow them, the fake scope graph lists only tasks with
faked cards, and the fake post transport implements the send `lookup`
recovery the real `safe_send` journal calls. Claim, accept and release
then pass the real state reader through `otto.transitions.invoke`.

## Proof

Unit command (real command paths through the real transition runner;
faked external ports only — board transport, capacity store provisioned
fixture, native board comments, proof runs, promotion venue):

- `python3 -m unittest discover -s tests -p test_dispatch_dev_adoption.py`
  — 6 tests, exit code **0**.
- Coverage shown: a claim then release through the shared guard; a release
  that frees a removed row's reservation; an acceptance through the shared
  guard; an orchestrator claiming a card for itself (chatless, binding
  `None`); the claim note kept whole on the reservation post; and the real
  records above bound instead of fixtures.

Dry runs (same faked ports, `invoke(..., dry_run=True)`):

- Dry claim: `ok=True`, checked authority and command-gates, would change
  "project confirmed reserved", would post "guarded worker reservation";
  0 native comments posted.
- Dry release (after a real faked claim): `ok=True`, would change
  "project confirmed released", would post "guarded release";
  0 RELEASED messages posted.

Isolated installation (exact accepted candidate, RS1.11 venue):

- Wheel built from this checkout at the baseline source commit above
  (the checkout's `otto/` package tree is byte-identical to
  `439b9b6dc7e5420639e52f8ad28d4d4525ceba97`): file
  `banodoco_otto-0.5.0-py3-none-any.whl`, SHA-256
  `07bb9305c3106adb006f704fef703df1b9fa5ecfe971f7636116c17e81e2841e`.
- Fresh venv `/tmp/td5a-venv` (outside the checkout), wheel installed
  alone (`pip install --no-deps <wheel>`), `otto --version` → `otto 0.5.0`.

Workspace checks in `dev/` (each after its own `otto skills build`;
generated skills land in gitignored `dev/.generated/`):

| Check | Installation | Command | Exit |
| --- | --- | --- | --- |
| Isolated candidate | wheel above in `/tmp/td5a-venv` | `otto skills build`; `otto check` | 0; **0** |
| Source | `pip install .` from this checkout in `/tmp/td5a-source-venv` | `otto skills build`; `otto check` | 0; **0** |
| Pinned baseline P | `banodoco-otto @ git+https://github.com/banodoco/otto@v0.4.0` (pin `6587318bf07f201d215f6ca859b29c3777e3d076`) in `/tmp/td5a-pinned-venv` | `otto skills build`; `otto check` | 1; **1** |

The pinned result is the expected RS1.11 incompatibility, reported
separately and not a TD-5a pass or failure: both pinned commands refuse
the adopted configuration with
`otto.toml:115: unknown key 'dispatch' in otto.toml`.
No package pin was changed to make the pinned package accept the key.

No live board post, admission, acceptance or release was performed by this
card; the live proof remains the separate step after an adoption ruling.
