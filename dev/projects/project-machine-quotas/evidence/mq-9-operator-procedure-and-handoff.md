# MQ-9 — Operator procedure, traceability proof and handoff

**Card:** [MQ-9](../tasks.md). **Built on:** `d5501b75` (398/398 offline tests green; the race suite is green three times over). **For:** whoever operates the pilot machine quota, and the Lead who will one day close this project. **Method:** offline tests against a counting provider and a fixture Hub. No AWS account, live store, deployed function, board or GitHub page was contacted.

**Finding.** The whole path works end to end offline and is traceable through every store it is recorded in. One request keeps one identity (`operation_id/attempt_id/generation`) from the preview, through the Fleet reservation, the launch ledger, Fleet's append-only history, the recovery book, the drain receipt and the single redacted Hub comment, and both layers derive the same `alloc-…` id from that identity. This card adds no production code: it adds the operator procedure below and one focused proof, `tests/test_quota_traceability.py`.

**The project is not closed, and this document does not close it.** Every gate listed in [Closure is HELD](#closure-is-held) is still open. Two real launches were cleared and the offline cards are done; the paid pilot has not run.

## 1. Three kinds of evidence — keep them separate

Earlier documentation mixed these. They are separate, they prove different things, and only the first proves a machine was ever bought for real.

| Evidence | What it is | Where it is recorded | What it does **not** prove |
| --- | --- | --- | --- |
| **MQ-0A** — Role Appointments AP-1, cleared | A real paid launch, in another project's lane, with its own authority | host `i-0d9b41d46ac814d84` (`t3.medium`, route/model `codex-astra`), job `ba6de54845a44a05bd58e8f3361daa40`, exit 0, 25/25 pass, host stopped cleanly; lane receipts `#175/8227963321`, `#175/8228365973`; #174 milestone `#174/8227966806`, `#174/8228371759`; task ref `refs/otto/tasks/role-appointments@548eef82` | Nothing about the machine quota: it ran under AP's own authority and never touched this project's store |
| **MQ-0W** — Workspace Operating Practices WOP-1, cleared | A real paid launch, in another project's lane, with its own authority | host `i-0da61ca10d907be19` (`t3.medium`, model `aws/us.anthropic.claude-opus-5-6`), job `45251d799afb498089dda719a20d095e`, exit 0, branch `work/wop-1-contract-baseline@9c8da67e`, host stopped cleanly; lane receipts `#1237/8228143294`, `#1237/8229054947`; #174 milestone `#174/8228148292`, `#174/8229057945`; task ref `refs/otto/tasks/workspace-operating-practices@f40ff024` | Same: it is a workspace-practice launch, not a quota launch |
| Planning and repair merges | Ordinary repository work | [PR #1291](https://github.com/banodoco/otto/pull/1291) merged `d21ed554` (28/28 green); [PR #1299](https://github.com/banodoco/otto/pull/1299) (the MQ-0W guard/checkpoint fix) merged `872c661f` (28/28 green) | A merged pull request is never a launch receipt or a pilot receipt |
| **Offline quota work** — MQ-1…MQ-6 and R | The machinery, proved without spending | MQ-1 `63bd853d` + `536275c8` (RS1.1–RS1.3 and MQ-1 T fixes), MQ-2 `37b7c887`, MQ-3 `96e54823`, MQ-4 `9aca9a4b`, MQ-5 `fd1c115b`, MQ-6 `808e7b88`, R1.1–R1.12 remediation `d5501b75` | No machine was started, no Fleet operation was exercised against a real provider, no publication reached a real Hub |
| **The pilot** — MQ-7, MQ-8 | Not run | — | Everything the pilot must show is still unproven |

Lead custody of the two launch handoffs is recorded at `#174/8227902600`.

## 2. Effective limits, and what is charged

Only the owner-approved policy in force is authoritative. The numbers this card exercises are rehearsal fixtures and grant nothing: for the test target, a `medium` host class at `0.05 USD/h` and `0.08 USD/GiB-month`, ceilings of 40 portfolio / 24 workspace / 16 release / 12 lane, a two-hour renewable lease, an eight-hour lifetime, 50 GiB per machine and 4000 GiB of retained storage.

- **One machine uses one slot at every level it names**, and levels are never added together. The smallest remaining allowance on the path bounds new grants.
- **Charged states:** `reserved`, `booting`, `active`, `stopped_assigned`, `draining`, `uncertain`. A stopped or unresolved machine still holds its slot and still costs.
- **Released is not free.** `released` (or `cancelled_before_launch`) returns the slot, but any disk the provider still bills stays charged and is reported as retained storage until it is deleted and confirmed.
- **Expiry blocks new grants and renewals. It never confers a right to delete.** Only a provider readback of `terminated` or `pooled` frees a slot, and only the recorded cleanup owner, an accountable role or the current writer may act.
- **Paused is not broken.** With new starts paused (`cleanup_only`, or an expired configuration), cleanup, recovery and visibility keep working; only new starts are refused.

## 3. Monitoring — how to read the state, and where to look

### 3.1 One request, read-only

`otto.engine.quota_authority.inspect_for_operator(...)` renders the operator view and `render_operator_decision(...)` prints it. It creates nothing, reserves nothing and posts nothing.

The first line is the outcome; read it before anything else:

| Heading | What it means | What it does not mean |
| --- | --- | --- |
| `WITHIN LIMITS: this run may request a machine` | The run may ask. A preview is not a reservation | Nothing was reserved |
| `MACHINES HELD` | A status report: here is what is held, by whom, until when | It is not a request and grants nothing |
| `NO ROOM: this request is not queued` | Every applicable level is full. `Nothing was reserved, started or sent. This request is not queued.` | It is not queued anywhere and no automatic retry exists |
| `SETTLE FIRST` | This run already holds a machine — `Existing alloc-…, recorded active; no further cost` — or its lease/lifetime has ended and must be settled first | A second machine is not the answer |
| `ALREADY ALLOCATED` | The same identity already has a machine: use it | The limit did not reset |
| `AUTHORITY REFUSED` / `NOT ELIGIBLE` / `REFUSED` | Who may ask, and for what, has not been satisfied | A comment cannot grant it |

Every view ends with `Next safe action` and numbered steps, and every explanation carries `Nothing retries, upgrades or evicts automatically.`

### 3.2 The Hub page

The register is published as the `utility:machine-allocations` summary plus one comment per allocation. It is a **view of Fleet**: Fleet is the record and is checked before any machine is bought.

- **Freshness first.** The summary opens with `Current until <UTC>. After that, treat this page as STALE and ask Fleet, even if no banner appears.` A page that never synced says `Not yet synced. Treat this page as STALE and ask Fleet.` and marks itself `**STALE**`. Past that time, the page is not evidence.
- **One distinct total.** `**N machine(s)** hold a slot` is the only total; scope rows overlap because a parent holds what its children hold, so they are never added together.
- **Counts and cleanup.** `| Running | n |`, `| Held reservations (reserved, starting, stopped or unsettled) | n |`, `| Pending cleanup | n |`, then `Retired allocations kept in this register: n (m with retained storage awaiting cleanup).`
- **One comment per allocation**, keyed by an opaque marker, so a second sync edits the existing comment instead of posting another. Each entry carries status (`running`, `pending cleanup (lease expired)`, `pending cleanup (release requested)`, `held (stopped)`, `held (launch outcome unknown)`, `released (terminated)`), current and last holder as a role alias, `| Lease expires |`, `| Cleanup owner |`, `| Released at |` and `| Evidence | complete |` (or the exact gap, e.g. `partial: final disposition not corroborated by Fleet history`).
- **Redaction is enforced**, not promised: no provider token, host id, client token, configuration digest, account id or cost ever appears in the dump, and `assert_redacted` raises rather than publishing one.
- **The page is not a request.** `Comments here are not requests. Send capacity requests on the appropriate role board.` Machines that ran outside this project's Fleet are listed separately as earlier handoffs and their evidence is explicitly partial.

### 3.3 Pending cleanup — where to look

| Symptom | Read | Then |
| --- | --- | --- |
| `pending cleanup (lease expired)` | The machine is still `active` past its lease; the slot and the disk are still charged | Settle it through the close path (drain, checkpoint, release). Expiry gave no right to touch it |
| `pending cleanup (release requested)` | The release was asked for and the provider does not yet show the machine gone | Re-read the provider; confirm the release only on `terminated`/`pooled` |
| `released` with retained storage | The machine is gone and the disk is still billed | Have the disk deleted and confirmed, then reconcile the cost |
| `held (stopped)` / `held (launch outcome unknown)` | The host stopped, or the launch result was never read back | Read the provider by the saved token; never buy a second machine |
| `expired-protected-host`, `machine-missing`, `unmanaged-host`, `inventory-incomplete` | An escalation from the independent watcher: the provider is not showing the machine, the page is incomplete, or the host was never recognised | A human decides. Absence of evidence is not evidence |

The independent cleanup watcher (`CleanupWatcher.sweep()`) acts on the same facts without any new start, and escalates what it cannot finish by name to the cleanup owner.

### 3.4 The three things operators confuse

| Artefact | Identity | Where it lives | It creates |
| --- | --- | --- | --- |
| **A status report** | none | The Hub summary; the `MACHINES HELD` view | Nothing, no queue, no reservation |
| **A capacity request** | the run's `operation_id/attempt_id` | One addressed board `REQUEST` to the Chairman | Nothing on its own. It is a conversation |
| **The current lease** | `alloc-…`, derived from that same identity | Fleet's store and history, the launch ledger, the recovery book, the allocation comment | The charge, until a verified release |

Telling them apart: the report says `MACHINES HELD` and never asks for anything; the request contains `This request grants nothing`; the lease is the one that names `Existing alloc-…, recorded active; no further cost` and charges the scope.

## 4. When capacity runs out — the four manual steps

`allocation.md#when-capacity-runs-out`, in the operator's words. Each step is recorded, and nothing reads a comment as a grant.

1. **Explain the refusal.** The view names the limiting scope, current usage, pending cleanup and the next safe action. No exception, upgrade, scheduled retry or eviction is created automatically.
2. **Ask once.** Post one addressed `REQUEST` to the Chairman with the run, shortfall, duration, reason and the safe operation reference. It is a plain board message: posting it reserves nothing.
3. **Choose deliberately.** The Chairman consults the responsible Release Lead (`REQUEST` to the Lead, `STATUS` reply, then a `DECISION` linked to the original message) and records the ruling and scope. The record's `grants` is empty: a ruling is evidence, not a machine. Changes beyond delegated limits go to the owner.
4. **Retry explicitly.** Re-issue the *same* request. Every limit and permission is rechecked from scratch, so the identical retry is still refused until the ceiling actually moves. Only a change applied through the protected Fleet controls (by the authorised role or operator) can move it — and then the same identity gets the machine, not a second one.

## 5. Reversal, rollback and re-entry

Roll back before you stress the fleet further. The order matters, and one part is genuinely irreversible.

1. **Pause new starts.** Load the protected configuration with `cleanup_only=True` (or let it expire). New starts are refused `starts-paused`; cleanup, recovery, visibility and publication keep working.
2. **Preserve evidence.** Fleet's `provider_history` is append-only. Never rewrite, delete or "tidy" it. Take the store and the receipts together so a later reader can reconcile them.
3. **Finish the active work.** Do not stop a machine that still runs an assignment: drain it, verify the checkpoint is off the host, and only then release. Close the assignment, not the fleet.
4. **Reconcile every allocation.** Compare the store with a complete provider inventory and the register. Import known hosts, quarantine disputed rows and count uncertain supply as charged. A missing machine is never treated as free.
5. **Reconcile residual cost.** List every released allocation still showing retained storage, have the disk deleted and confirmed, and reconcile it so the register and the budget agree.
6. **Restore a single writer.** `FleetQuotaStore.activate` / `fence` are the protected single-writer operations; a stale writer is refused `writer-fenced`. Only one writer may hold the store, and every controller must present the same configuration digest.
7. **Verify re-entry before any new start.** Complete inventory, no unresolved cleanup, no retained storage awaiting confirmation, the register current within its `Current until` window, one writer, and an approved policy that has not expired. Only then turn starts back on.
8. **What is not reversible.** A stopped instance cannot be un-stopped back into service, a terminated host and its disk are gone, and a retained volume costs money until it is deleted. Rollback restores *control and truth*, not lost capacity: a machine left unusable after rollback is recorded as such, with the conditions for re-entry.

## 6. Routing profile provenance

The manager selects `dev/projects/project-machine-quotas/manager-routing.yaml` explicitly, pinned by its SHA-256:

```bash
shasum -a 256 dev/projects/project-machine-quotas/manager-routing.yaml
# a875295f32e3bf0c516244efe72c7d747e320539bf62f67722fc9826ce2fe820
python3 -B -m otto.managed_models --root dev \
  --profile projects/project-machine-quotas/manager-routing.yaml --route N     # X, S, T, plan_judgment
python3 -B -m otto.managed_models --root dev \
  --profile projects/project-machine-quotas/manager-routing.yaml --role reviewer
```

Requested versus observed are recorded separately, and a mismatch holds only the affected work — never the project, and never a substitution without an explicit Lead decision:

| Route | Requested model | Effort / transport | Observed |
| --- | --- | --- | --- |
| `N` | `modal-deepseek-nf/deepseek-ai/DeepSeek-V4.1-1216` | high / native | Matches. This card was produced on it |
| `X` | `aws/us.anthropic.claude-sonnet-5-5` (+ N helpers) | high / native | Recorded per run on the host that did the work |
| `S` | `aws/us.anthropic.claude-opus-5-6` (+ N helpers) | high / native | Recorded per run |
| `T` | `aws/us.anthropic.claude-opus-5-6`, read-only | high / native | Recorded per run |
| `review` (and `completion_reviewer`) | `aws/us.openai.gpt-6.3-astra`, read-only, independent | max / native | Recorded per run |

A route label chooses a model and effort. It never adds or removes a review.

## Closure is HELD

`evaluate_closure_readiness` in `tests/test_quota_traceability.py` fails closed. A group counts only if one of its **own** receipts is recorded with a real reference (never `TODO`, `pending`, `unknown` or blank), and the R row additionally needs a recorded `ACCEPT` or `HOLD`. Every gate must read exactly `cleared`; anything else — `held`, blank, or missing — blocks, and so does any unresolved handoff.

| Required | State today |
| --- | --- |
| MQ-0A launch — lane receipt **or** #174 milestone | Recorded (`#175/8227963321`, `#174/8227966806`) |
| MQ-0W launch — lane receipt **or** #174 milestone | Recorded (`#1237/8228143294`, `#174/8228148292`) |
| R review disposition (`ACCEPT`/`HOLD`) | Recorded: `HOLD`, with R1.1–R1.12 remediation landed at `d5501b75` |
| **MQ-D2** live pilot receipt | **Missing** — the paid pilot has not run |
| Post-R HOLD review-allowance disposition ([`guidance/workstreams/review.md:91`](../../../../guidance/workstreams/review.md)) | **Open** — R's single round was consumed at `808e7b88`; a correction, recheck or continuation never replenishes it, so a further round needs a recorded owner amendment |
| MQ-D2 owner pilot decision | **Open** |
| Hub owner publication approval (destination, audience, publisher, recovery contact) | **Open** |
| AP-D2 (`#175`) and Fleet `#422` rollout gates | **Open** — `deploy/aws/**` adapter, distributed store, IAM writer fencing, P4 `RS4`/`P4-6` |
| Unresolved handoffs | None recorded; the two launch handoffs are cleared in their owning projects |

Nothing here — not a green pull request, not a merged commit, not an earlier launch — can be substituted for a missing receipt or gate.

## Proof

```bash
HOME=$(mktemp -d) PYTHONPATH=tests /opt/homebrew/bin/python3 -B -m unittest \
  tests/test_quota_traceability.py tests/test_strata_dag.py
```

31 tests, `OK`. Obligation to test class:

| Obligation | Test |
| --- | --- |
| Request → decision → binding/appointment → work → reconciliation → disposition → final and retained cost, traced by `operation_id` **and** `alloc-…` through the ledger row, Fleet's history, the drain receipt, the recovery book and the Hub comment | `Lifecycle.test_one_request_traces_from_preview_through_ledger_recovery_and_register` |
| A preview reserves nothing and the register never leaks a provider token, host id or cost | same test (`fleet_fingerprint`, `assert_no_leak`) |
| A new operator finds pending cleanup, and tells a report from a request from the current lease | `OperatorReading.test_a_fresh_operator_finds_pending_cleanup_and_tells_a_report_a_request_and_a_lease_apart` |
| The four manual steps: explain, ask once, consult and rule, retry explicitly — and a ruling grants nothing | same test |
| Missing receipt, placeholder, unruled disposition, uncleared gate or unresolved handoff prevents closure | `ClosureGate` (5 tests) |
