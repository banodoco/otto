# TD-2b evidence — admission and shared custody boundary

**Holder:** transitions-dispatch-TD-2b; same ChatGPT session, GPT-6.2,
Extra High per dispatcher ACK 7616410250. **Base:**
`4b9e86f78585eb59d79a0df57e65f8a8c3cd5960` on
`project/task-dispatch-and-flow`. Branch
`task/task-dispatch-and-flow/TD-2b`. GO 7616170608; RESERVE 7616379221;
Lead ruling 7616660219 authorizes the bounded index within the existing
guard. No new task or upstream prerequisite.

## Delivered surface

- `dispatch_admission.py`: immutable pure proposal from the shared snapshot's
  allocation union and the trusted HB slot context; ordered resumes then
  starts, all configured bounds, explicit card/project/location/repository
  facts; stale-plan revalidation and one selected pool/task commit through
  the checked HB effect. A durable unknown POST fence is written before the
  effect; same-op replay never sends, exact no-effect releases the fence.
- `dispatch_capacity.py`: verified coordinator/store topology; local
  interprocess task locks acquired before the pool lock; atomic, revisioned
  per-pool files; persisted start ledger, full read-only capacity observer,
  exact event-link reconciliation and retained historical receipt identity.
  Explicit initial provisioning only (no implicit clone-local coordinator).
- Lead-ruling index: the shared SQLite linkage table contains only
  `workspace, task, operation_id` and unique operation identity. The
  operation marker is namespaced to canonical TaskRef; pool headers anchor
  the provisioned index inode. `TaskGuard.register_chatless` validates the
  exact prepared typed event and safe-send request before recording the link;
  `observe_chatless` re-reads public `SQLiteStore.read(operation_id)`
  receipts under the guard, never its internal schema. Missing or foreign
  link/receipt, unknown attempted state, and mismatched or absent original
  event fail closed. Confirmed exact event delegates live custody to the
  shared snapshot; definitive safe-send ready/no-effect can free custody.
  No chatless worker charge. TD-3 will perform the first checked POST and
  subsequent command/reconciliation under this guard.
- Existing `bind_capacity_store` hook implemented once. Actual observer
  registration through the declared manifest binding; optional trusted
  `dispatch.admission-context` reader. Existing `task ready --free`
  registration uses the snapshot and context, with JSON preview; TD-4
  parser/dispatch unchanged. `parse_admission` validates resolved
  store/route/account/coordinator identities. Documentation inserted only
  in Task dispatch and flow's Admission subsection.

## Focused proof inventory

A01–A09 methods and all fifteen exact ImportedBehaviorTests selectors in
TD-1b's inventory are present in `tests/test_dispatch_admission.py`.
A01/A02/A03/A04/A05/A06/A07 cover ordering and slot counts, late/replay and
restart, concurrent final-slot commits, independent pools and budgets,
held routes, owner/repository exclusion and partial coverage. A03 config
variants also exercise the actual parser and resolved topology (including
aliased accounts/stores and split or unverified common custody).
A08 uses a real temporary durable store through the registered capacity
observer, the real shared reader, fake HB transport and the public safe-send
API, unknown POST, the fixed five-step charge vectors, exact reconciliation,
lagging frontier and no duplicate send. A09 drives the three original starts
through commit, re-reads E14's independent invalid-progress branches and
the valid stopped/queued/admitted/active branch; no additional start for a
resume. Extra controls cover stale source, operation payload collision,
unknown chatless POST without board event, same-op retry, different op
and alternate-route refusal, exact original event reconciliation and release,
definite no-effect, orphaned/foreign/missing/replaced index and independent
task admission. The fixture at `tests/fixtures/task_dispatch/td-2b/admission.json`
contains the index oracles. These are authored tests, **not execution results**.

## Commands and proof limits

| Command | Exit / status |
| --- | --- |
| `timeout 10 git ls-remote https://github.com/banodoco/otto.git HEAD` | 128: Could not resolve host github.com |
| `python3 -m unittest discover -s tests -p test_dispatch_admission.py` | NOT RUN — no reachable checkout |
| `python3 -m unittest discover -s tests -p test_dispatch_config.py` | NOT RUN — no reachable checkout |
| `python3 -m unittest discover -s tests -p test_cli.py` | NOT RUN — no reachable checkout; CLI registration changed |
| `otto check` in `dev/` | NOT RUN — dispatcher runs on task and merged project heads |

Connector get_repo confirmed Otto push/pull and astrid-dev pull; pinned
source reads and board GO/RESERVE/ACK/ruling verified; exact task branch
created from the reserved base. Connector static checks: the nine A methods
and fifteen source selectors each present exactly once; fixture JSON parses;
only the existing named capacity port hook changed; TD-4 parser and
dispatch functions unchanged; config tests retained; docs insertion is
within the dispatch Admission subsection. No local Python runtime or
suite result is asserted. No astrid-dev command, worker launch, live owner
lock, external POST, PR, merge, tick, rebase or force-push.

**Claims left:** dispatcher exact-head and merged-head execution of the
listed commands; TD-3 consumes the guard/index and commit boundary; R
owns the full J01 reader/preview/flow/pulse comparison. Adoption must supply
the verified coordinator identity, complete possible/prior route binding and
the actual current HB tick context from its trusted workspace rules factory.
No live adoption or scheduler change is part of this card.
