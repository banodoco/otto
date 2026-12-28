# P3-5 — role-ladder extraction & Core org-chart de-bleed

Card: `dev/projects/p3-strata-cli-and-pack-composition/tasks.md` → P3-5 (route X).
Branch: `lane/p3-5-role-ladder-and-pack-roles`, base `origin/main@d97eba0f`.
Binding GO (Lead, 2026-12-28T11:09Z): strip the org-chart bleed
(`orchestrator`, `owner-computer`, `BRIEF_ROLES`) from Core, move the declared
role data into `otto/packs/guidance/**` as pack data read through the one PK-S
loader, and complete the `otto/permissions.py` trusted role-vocabulary handoff
**without changing authorization precedence**.

## What moved

`pack:guidance` now declares the whole org chart as inert data —
`[[contributes.role_ladder]]`, six entries in shipped order — and Core derives
every taxonomy from it through the one loader (`otto/pack_manifest.load_pack` +
`contribution_entries`):

| was a Core literal | now read from the declaration | declared field |
| --- | --- | --- |
| `BRIEF_ROLES` (`context.py`) | `context.BRIEF_ROLES = tuple(ROLE_LADDER)` | entry order / `id` |
| `ROLE_ALIASES` (`lead → leader`) | `context.ROLE_ALIASES` | `canonical` |
| `LANE_ROLES`, `COORDINATING_ROLES` | same names, derived | `lane`, `coordinates` |
| `DEFAULT_CHECK_IN_CADENCE`, `CHECK_IN_SCOPE` | same names, derived | `cadence`, `scope` |
| `DEFAULT_ROUTE_BY_ROLE` (`N`, `review`) | `brief.DEFAULT_ROUTE_BY_ROLE` | `route` |
| `FALLBACK_ROLES` prose | `brief.FALLBACK_ROLES` | `prose` |
| `["guidance/roles/orchestrator.md"]` (a `dev/` path) | `lane_orientation_for(role)` | `lane_orientation` |
| `role == "orchestrator"`, `== "leader"`, `== "worker"`, `== "reviewer"`, `role: str = "worker"`, `cadence = "3h"` | `context.lane_scope_for` / `carries_release_rubric` / `authors_card` / `read_only_role` / `DEFAULT_BRIEF_ROLE` / `RELEASE_RUBRIC_CADENCE` | `lane_always`, `release_rubric`, `authors`, `read_only`, `default_role`, `cadence` |

`otto/runtime/brief.py` and `otto/runtime/context.py` keep every public name
(`BRIEF_ROLES`, `FALLBACK_ROLES`, …) so nothing downstream changes shape — the
names are now *derived*, never literals. `otto/dispatch_holders.py` no longer
re-exports the workspace's execution location; the literal stays where the org
declares it, in `otto/packs/delivery/dispatch_holders.py`.

**Why not the launch tool surface.** `CANONICAL_TOOLS` / `DEFAULT_COMMANDS` were
verified and left in Core: they name Otto's *own* CLI (`otto board read`,
`otto schedule add`), carry no org identity, and every role word in them is
prose inside a sentence — moving them would relocate the framework's own command
surface into an organisation's pack. The one role reference (`to: chairman`) is
prose, not a declaration.

## The mechanical refusal

`tests/test_p3_5_core_de_bleed.py` scans the packet's Core surface
(`otto/runtime/context.py`, `otto/runtime/brief.py`, `otto/dispatch_holders.py`)
with `ast` and refuses **any string literal** that is a declared role id, alias,
canonical role, cadence, route letter or lane-orientation path, or that contains
the org name, the execution location, or a workspace-relative `dev/` path
(docstrings and comments excepted — prose *about* roles is not a declaration;
`/dev/null` is not a `dev/` path). The forbidden token set is **read from the
pack**, so renaming a role in the declaration automatically moves what Core may
not spell out. `RegressionTests` feeds the scanner the twelve exact pre-P3-5
literals and requires each to be refused, so the check cannot go vacuous.

## Permission-role handoff (`otto/permissions.py`, vocabulary only)

`PermissionLedger` resolves through a `RoleVocabulary` (`roles` lowest → highest
+ the role each `ask_*` addresses) instead of one hardcoded tuple; `parse_source`
/ `load_permissions` / `load_workspace_permissions` / `packaged_permissions`
thread it, and derived ledgers carry it. `ROLES` / `RANK` / `ASK_LEVEL` remain as
the **trusted shipped** vocabulary's aliases (`SHIPPED_VOCABULARY`), so
`otto/broker.py`, `otto/runtime/launch.py` and `software_lifecycle.py` are
unchanged.

Not moved, deliberately: precedence (`deny > owner_only > ask_chairman >
ask_lead > go`), the four `owner_only` gates, the no-`go` fallback and the
packaged ledger are module facts, and a `RoleVocabulary` **has no field for
them** — a vocabulary can rename the ladder and nothing else.
`tests/test_p3_5_permission_role_vocabulary.py` proves an alternative vocabulary
(`apprentice < journeyer < foreman < steward < principal`) resolves, that the
decision order / self-resolution / gate set are identical to the shipped
vocabulary's, that only the custody role resolves an `owner_only` gate, and that
a write may not address a higher role, loosen a gate, widen the writer's own
answer or move a trusted ref. A pack cannot reach this: the module imports no
pack loader (asserted), and `otto/permissions.py` is classified `workspace`, not
Core, by `tests/test_strata_dag.py`.

## Proof

```
python3 -m unittest tests.test_execution_context tests.test_brief_schedules \
  tests.test_worker_brief tests.test_permissions tests.test_permissions_brief \
  tests.test_permissions_writes tests.test_role_spec tests.test_read_model_neutrality \
  tests.test_sw10_rehearsal tests.test_ls2_software_authority tests.test_strata_dag \
  tests.test_p3_5_core_de_bleed tests.test_p3_5_permission_role_vocabulary
→ Ran 357 tests in 63.9s — OK   (327 from the packet's list, 30 new)
```

Wider net, also green: `discover -s tests -p 'test_dispatch_*.py'` (298),
`test_launch*` (64), `test_routing_cli*` (63), `test_runtime_extract`,
`test_correspondence`, `test_first_party_packs`, `test_cli_pack_help`,
`test_agent_tests`, `test_workstreams`, `test_tm5_guidance`,
`test_chairman_and_hub_template`, `test_initiative_lead_guidance`,
`test_broker_custody`, `test_builtin_templates`.

### `astrid-dev` dry-plan parity — green

Seven `otto launch --dry-run --json` runs in `/home/ec2-user/astrid/astrid-dev`
(worker `--project`, worker programmatic `--project-mode`, reviewer,
orchestrator `--lane`, manager `--lane`, manager `--project`, lead `--release`),
each executed twice: once with the pre-change Core exported from the branch base
(`git archive d97eba0f` → `/tmp/otto-base`) and once with this branch. All seven
render `ok=True` with **identical `brief_sha256`, identical `delivery.payload_bytes`
and identical every non-volatile field** — the shipped role vocabulary, cadences,
route letters, prose and lane-orientation document were relocated without moving
behaviour. (Appointment ids and timestamps are the only volatile fields.)
Harness: `/tmp/p3_5_parity.py` (throwaway, outside the repo).

## Gaps / notes

- **`otto/packs/delivery/**` (reported, not edited).** The literal
  `"owner-computer"` now lives only in the delivery pack
  (`dispatch_holders.py`, `dispatch_admission.py`, `dispatch_capacity.py`,
  `dispatch_commands.py`, `dispatch_queues.py`) — all **outside this packet's
  permitted paths**, per the assignment's stop-and-report note. It is therefore
  pack data, not Core bleed, and none of it was touched.
- **Residual flat-alias surfaces.** `otto/dispatch_admission.py` (a P3-4b alias,
  not in this packet's paths) still re-exports `OWNER_LOCATION` from the pack.
  Only `otto/dispatch_holders.py` is in P3-5's custody and it was stripped. The
  other flat aliases' docstrings still name the pre-move workspace; again outside
  this packet's paths.
- **`tests.test_starter_upgrade` cannot be imported on this host** (`skills`
  package missing — it is generated by `otto skills build`); verified identical
  at the branch base, so it is pre-existing and unrelated.
- `CANONICAL_TOOLS` / `DEFAULT_COMMANDS` deliberately stay in Core (rationale
  above) — flagged for `RS3`/`RT1` in case the taste check disagrees.
