# R1.6 — the CLI's status and output contract, and the pinned-invocation replay

Card: **P3-R1.6** ("Finding 6, Complete status, output and pinned invocation proof").
Finding: [`r-round-1.md`](./r-round-1.md) § *Finding 6. Complete status, output and
pinned invocation proof*.  Split policy: [`rs3-round-1.md`](./rs3-round-1.md)
Finding 4 declines the literal four-way synonym collapse — `--to`, `--to-session`
and `--actor-session` stay three distinct destinations.

Two artefacts:

| Artefact | What it is |
| --- | --- |
| this file | the one status/output contract for `otto`, with the code that implements each row |
| [`p3-r1-6-pinned-invocation-replay.py`](./p3-r1-6-pinned-invocation-replay.py) | the generator that re-derives the before/after transcript below from any checkout |

The behavioural test of the same contract is
`tests/test_cli_exit_codes.py::PinnedInvocationTests` (class at line 393): it
rebuilds the fixture per door and compares status, normalised streams and file
effects across the library, console and module doors.

## 1. The contract

**One status decider.** `otto/exits.py` is the only module that exits.

| Status | Name | Means |
| --- | --- | --- |
| `0` | `exits.OK` (l. 34) | the command completed |
| `1` | `exits.FAILURE` (l. 35) | a check, refusal or located failure |
| `2` | `exits.USAGE` (l. 36) | the invocation itself was malformed — argparse's own default |
| `3` | `exits.PENDING` (l. 37) | the command did not complete; a gated prerequisite is outstanding |

`exits.CODES` (l. 41) is the closed set; every status named anywhere under
`otto/` is one of these four (proved statically by
`ExitSurfaceTests.test_every_cli_integer_return_is_a_canonical_code` and
`test_the_entry_point_and_delegated_commands_decide_no_literal_status`).

**One exit path per entry point.** `exits.run(main)` (l. 63) is the shared
epilogue: the console script (``otto = otto.cli:console``), `python -m otto.cli`
(`otto/cli/__main__.py`) and every other `__main__` raise `SystemExit` only
through it. `tests/test_cli_exit_codes.py` proves mechanically that no other
module names `sys.exit`/`SystemExit`; `otto.controller.__main__` is the one
documented exception (import-isolated leaf, its own closure proof).

**One output surface.** `otto/cli/emitter.py` owns every byte the CLI writes:
`out` → stdout, `err` → stderr, `document` → the JSON convention. The facade
injects them as keyword-only ports (`out=`, `err=`) into every delegated command
module. R1.6 closed the last two leaks:

| Leak | Fix | Site |
| --- | --- | --- |
| the three sibling modules decided statuses as bare literals | they take the codes as an injected `exits` port — the `cli` stratum still imports nothing from `otto` (DAG unchanged, `tests/test_strata_dag.py`) | `otto/cli/broker.py:25`, `otto/cli/docs.py:18`, `otto/cli/transitions.py:13` |
| `exits.refuse` wrote its line itself | `refuse(..., write=...)` (l. 72) takes the writer; `otto.cli` passes `emitter.err` | `otto/cli/__init__.py:2392`, `:2394`, and the three handlers at `:343`, `:893`, `:901` |

**One refusal convention.** With `parser`, `refuse` reproduces argparse's own
`parser.error`: the usage line, then `<prog>: error: <message>` on the refusal
stream; without one it writes `message` verbatim. Status is the caller's
(`USAGE` by default). The default writer is `print(..., file=sys.stderr)`, so a
caller that never imports `otto.cli` — a standalone script, or `core` itself —
keeps the identical stderr convention rather than a second surface.

**Distinct destinations stay distinct** (RS3 Finding 4): `--state`/`--state-dir`
are one mutually exclusive group (both spellings together → status `2`, no
effect); `--out`/`--destination` are one destination under two spellings;
`--to`, `--to-session` and `--actor-session` remain three separate values.

## 2. The pinned inventory, replayed

```
python3 dev/projects/p3-strata-cli-and-pack-composition/evidence/p3-r1-6-pinned-invocation-replay.py \
    [--repo /path/to/checkout]
```

Nine pinned invocations (base = the review's tree `origin/main`
`f6000c74dca48dd044401b49220feee3c5081213`; candidate = this branch). Each is
run through the library door (`otto.cli.main`), the console door
(`otto.cli.console`) and the module door (`python -m otto.cli`), each door from
its own fresh fixture. Columns: the target the invocation resolved, its
decision, a digest of the files it left behind with `unchanged`/`changed`
against the fixture, digests of the two streams, and the status.

Two non-contract values are normalised before hashing: the temp path (which
differs per run) and a rendered wall clock (`…T…Z`). Nothing else is.

```text
| # | Pinned invocation | Door | Target | Decision | Effects | stdout | stderr | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `--root <tmp>/ws skills install --out <tmp>/ws/a --destination <tmp>/ws/b` | library | `<tmp>/ws` | effected | `7dd37c2d661c` (changed) | `3d9a34681315` ('linked <tmp>/ws/a/otto-stand-up') | `e3b0c44298fc` ('empty') | 0 |
| 1 | … | console | `<tmp>/ws` | effected | `7dd37c2d661c` (changed) | `3d9a34681315` | `e3b0c44298fc` | 0 |
| 1 | … | module | `<tmp>/ws` | effected | `7dd37c2d661c` (changed) | `3d9a34681315` | `e3b0c44298fc` | 0 |
| 2 | `--root <tmp>/ws skills install --destination <tmp>/ws/c` | library | `<tmp>/ws` | effected | `5ec6a0c0dddf` (changed) | `7b3e5db0c50a` ('linked <tmp>/ws/c/otto-stand-up') | `e3b0c44298fc` | 0 |
| 2 | … | console | `<tmp>/ws` | effected | `5ec6a0c0dddf` (changed) | `7b3e5db0c50a` | `e3b0c44298fc` | 0 |
| 2 | … | module | `<tmp>/ws` | effected | `5ec6a0c0dddf` (changed) | `7b3e5db0c50a` | `e3b0c44298fc` | 0 |
| 3 | `--root <tmp>/ws skills install --out <tmp>/ws/missing` | library | `<tmp>/ws` | refused | `646855d33d19` (unchanged) | `e3b0c44298fc` | `afc4950bea30` ('destination must already be a real directory: <tmp>/ws/missi') | 1 |
| 3 | … | console | `<tmp>/ws` | refused | `646855d33d19` (unchanged) | `e3b0c44298fc` | `afc4950bea30` | 1 |
| 3 | … | module | `<tmp>/ws` | refused | `646855d33d19` (unchanged) | `e3b0c44298fc` | `afc4950bea30` | 1 |
| 4 | `routing override S codex-astra --reason pinned --routing <repo>/dev/model-routing.yaml --state-dir <tmp>/state-dir --json` | library | `<tmp>` | effected | `c4a0e6128c35` (changed) | `a17d369d1ad4` ('{') | `e3b0c44298fc` | 0 |
| 4 | … | console | `<tmp>` | effected | `c4a0e6128c35` (changed) | `a17d369d1ad4` | `e3b0c44298fc` | 0 |
| 4 | … | module | `<tmp>` | effected | `c4a0e6128c35` (changed) | `a17d369d1ad4` | `e3b0c44298fc` | 0 |
| 5 | `routing override S codex-astra --reason pinned --routing <repo>/dev/model-routing.yaml --state <tmp>/state.json --json` | library | `<tmp>` | effected | `822050bdbc6c` (changed) | `a17d369d1ad4` ('{') | `e3b0c44298fc` | 0 |
| 5 | … | console | `<tmp>` | effected | `822050bdbc6c` (changed) | `a17d369d1ad4` | `e3b0c44298fc` | 0 |
| 5 | … | module | `<tmp>` | effected | `822050bdbc6c` (changed) | `a17d369d1ad4` | `e3b0c44298fc` | 0 |
| 6 | `routing override S codex-astra --reason pinned --routing <repo>/dev/model-routing.yaml --state <tmp>/state.json --state-dir <tmp>/state-dir --json` | library | `<tmp>` | refused | `4f53cda18c2b` (unchanged) | `e3b0c44298fc` | `7e57e9fc4dc7` ('usage: otto routing override [-h] [--for DUR] [--until ISO] ') | 2 |
| 6 | … | console | `<tmp>` | refused | `4f53cda18c2b` (unchanged) | `e3b0c44298fc` | `7e57e9fc4dc7` | 2 |
| 6 | … | module | `<tmp>` | refused | `4f53cda18c2b` (unchanged) | `e3b0c44298fc` | `7e57e9fc4dc7` | 2 |
| 7 | `--root <tmp>/ws comms check-in --actor orchestrator --actor-session sess-actor --role orchestrator --to lead --to-session sess-recipient --slot 1 --state ok --repo owner/repo --issue 1 --run run-1` | library | `<tmp>/ws` | refused | `437a78fd3d7f` (unchanged) | `e3b0c44298fc` | `8f1db04047ef` ('cannot establish the GitHub credential context for board rea') | 1 |
| 7 | … | console | `<tmp>/ws` | refused | `437a78fd3d7f` (unchanged) | `e3b0c44298fc` | `8f1db04047ef` | 1 |
| 7 | … | module | `<tmp>/ws` | refused | `437a78fd3d7f` (unchanged) | `e3b0c44298fc` | `8f1db04047ef` | 1 |
| 8 | `board watch --repo owner/repo --issue 1 --run run-1 --to lead --to-session sess-recipient --state-dir <tmp>/state-dir --binding-id b1 --generation 1` | library | `<tmp>` | refused | `4f53cda18c2b` (unchanged) | `e3b0c44298fc` | `8f1db04047ef` | 1 |
| 8 | … | console | `<tmp>` | refused | `4f53cda18c2b` (unchanged) | `e3b0c44298fc` | `8f1db04047ef` | 1 |
| 8 | … | module | `<tmp>` | refused | `4f53cda18c2b` (unchanged) | `e3b0c44298fc` | `8f1db04047ef` | 1 |
| 9 | `--root <tmp>/ws schedules export --format relay` | library | `<tmp>/ws` | pending | `c77824308c8a` (unchanged) | `e3b0c44298fc` | `9ddbe6791b94` ('otto schedules export: the workspace declaration is invalid:') | 3 |
| 9 | … | console | `<tmp>/ws` | pending | `c77824308c8a` (unchanged) | `e3b0c44298fc` | `9ddbe6791b94` | 3 |
| 9 | … | module | `<tmp>/ws` | pending | `c77824308c8a` (unchanged) | `e3b0c44298fc` | `9ddbe6791b94` | 3 |
```

Readings:

- **Target.** Each invocation resolves the destination it names — `--out`/`--destination`
  to the directory the consumer passed, `--state-dir`/`--state` to a file whose
  *content* is the same document (pins 4 and 5 differ only in spelling), and the
  refusal pins resolve the same target with no write.
- **Decision.** `effected` (0), `refused` (1 or 2) or `pending` (3) is a
  function of the invocation, not of the door: the three doors agree on every
  row, including the refusal *before any effect* (pins 3, 6, 7, 8 leave the tree
  `unchanged`, and pin 6 writes nothing at all).
- **Streams.** stdout is empty exactly when nothing was produced (refusals and
  pending), stderr is empty exactly when nothing went wrong; the refusal text is
  the same string through all three doors.
- **Status.** 0/1/2/3 as the contract's table, with `PENDING` reached by a real
  broken declaration rather than a synthetic code.

**Before/after.** The transcript above is the candidate
(`fix/p3-r1-6`). The base (`origin/main`, `/home/ec2-user/otto`) produces the
same table byte for byte:

```
$ diff /tmp/before.md /tmp/after.md && echo IDENTICAL before/after
IDENTICAL before/after
```

That is the "replayed" clause of the finding: the statuses, the output bytes and
the file effects of every pinned invocation are unchanged by this card.

What the card adds is the proof that they are a contract rather than an accident.
The base's guards pass, but only by *naming the offenders as exceptions*: its
`LITERAL_DECIDERS_RESIDUAL` allowlist holds `broker.py`, `docs.py` and
`transitions.py` as modules "the one decision has not reached yet", and
`otto/exits.py` writes its refusal line itself. The card deletes those three
rows and routes the line through `emitter.err`; the pin
(`test_the_modules_still_deciding_a_literal_status_are_pinned`) refuses a stale
entry, so the deletion is itself the proof. Run the base revision's own test
file against the migrated tree and exactly that one pin fails:

```text
$ mkdir -p /tmp/p3-base && git archive origin/main | tar -x -C /tmp/p3-base
$ cp /tmp/p3-base/tests/test_cli_exit_codes.py tests/_scratch_base_checks.py
$ PYTHONPATH=$PWD:$PWD/tests python3 -m unittest tests._scratch_base_checks
Ran 10 tests in 5.363s
FAILED (failures=1)

AssertionError: Lists differ:
['broker.py', 'contract.py', 'docs.py', 'gh.py', 'graph.py', 'transitions.py']
             != ['contract.py', 'gh.py', 'graph.py']
: a module started deciding a bare literal status, or a migrated one kept its pin
```

The other nine base assertions still pass on the migrated tree — including
`test_console_routes_the_status_through_the_helper` and both halves of
`test_both_doors_reach_the_one_epilogue`, which this card therefore keeps
verbatim. (`tests/_scratch_base_checks.py` is scratch; it is deleted.)

## 3. Evidence commands

```text
# the contract's behavioural test (19 tests)
$ PYTHONPATH=$PWD python3 -m unittest tests.test_cli_exit_codes
Ran 19 tests in 25.007s
OK

# the acceptance trio plus every file the card touches (161 tests, 1 pre-existing skip)
$ PYTHONPATH=$PWD:$PWD/tests python3 -m unittest \
    tests.test_cli_exit_codes tests.test_cli_output_emitter tests.test_cli_flag_allowlist \
    tests.test_cli_noun_extraction tests.test_transitions_cli tests.test_cli tests.test_strata_dag \
    tests.test_check_docs tests.test_broker_custody tests.test_pack_transitions
Ran 161 tests in 54.715s
OK (skipped=1)

# the before/after transcript: the pristine base tree, then the candidate
$ mkdir -p /tmp/p3-base && git archive origin/main | tar -x -C /tmp/p3-base
$ python3 dev/…/p3-r1-6-pinned-invocation-replay.py --repo /tmp/p3-base    > /tmp/before.md
$ python3 dev/…/p3-r1-6-pinned-invocation-replay.py --repo $PWD            > /tmp/after.md
$ diff /tmp/before.md /tmp/after.md && echo IDENTICAL before/after
IDENTICAL before/after
```

The base tree is `git archive origin/main` (5 commits ahead of the
`/home/ec2-user/otto` checkout), so "before" is the revision the review read
(`f6000c74`), not whatever happens to be checked out locally.

## 4. Deviations

- **Injected `exits` port, not an import.** `otto/cli/broker.py`, `docs.py` and
  `transitions.py` still import nothing from `otto`; importing `otto.exits`
  directly is rejected by `tests/test_strata_dag.py`
  (`NEW illegal import: otto.cli.broker (cli) -> otto.exits (core)`).  The
  codes therefore arrive as a keyword-only port, exactly like `out`/`err`.
- **`refuse` gained `write=` rather than a second printing surface**, so
  `test_no_module_writes_a_stream_beside_the_emitter` keeps holding; the default
  `print` stays for callers outside `otto.cli`.
- **`--to`/`--to-session`/`--actor-session` were not collapsed** (RS3 Finding 4);
  the replay pins them as three distinct values.
- **Two non-contract values are normalised** in the replay and the test: the
  wall clock and the temp path. No assertion was loosened: the digests in the
  transcript are compared *in full* between doors and between base and candidate.
