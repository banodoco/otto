# P4-1 — Authority-writer inventory (every durable authority, its schema and its SCC)

**Card:** P4-1 (`[ ]`, route `N`, depends on —). **Scope:** this `evidence/`
directory only; **zero production code**. **Pinned revision:**
`banodoco/otto` **`4f572007460607854a26dd0d254b64cd91fae7f0`** (`git rev-parse HEAD`).

**Method.** One static `ast` scan of the `otto/` import graph through the P3-1
checker's own machinery (`tests/test_strata_dag.py`: `discover_modules` →
`collect_edges` → `strongly_connected_components`), exactly as
`p4-1-cycle-baseline.py` does. Nothing is imported and no provider is called.
Every writer symbol is a literal `path:line` that the generator re-reads and
asserts, and each writer's **module** is resolved to its SCC. Reproduce with:

```bash
cd /home/ec2-user/wt/p4-1-auth
python3 -B dev/projects/p4-headless-runtime-and-relay-boundary/evidence/p4-1-authority-inventory.py
```

The card row requires, verbatim: *"inventory every authority writer, its schema
and its SCC (the coordination document, the wake lease, the dedication lease, the
runtime store/authority and the chat wiring), not just the cycle count."*
`p4-1-cycle-baseline.md` freezes the cycle half; this file is the writer half.

## 1. Result at the pinned SHA

| Measure | Value |
| --- | --- |
| Modules under `otto/` (bare root excluded) | **174** |
| Non-trivial SCCs | **4** — sizes **77, 5, 4, 4** |
| Modules reachable from the six seams | **138** |
| Durable writer symbols inventoried | **49** across **11** modules |

The four non-trivial SCCs are: **#1** the 77-node core-path SCC (holds `wake`,
`boards`, `cli`, `runtime.{launch,github_authority,quick_chat}`); **#2** the
5-node **host** component (`hosts.{base,omp_controller,omp_relay,schedule}`);
**#3** `controller.*` (4); **#4** `session_logs.*` (4). Three writer modules sit
as **trivial singletons** — `otto.coordination`, `otto.dedication`,
`otto.runtime.store` — so their writers carry **no SCC risk** of their own; they
are leaf authority stores. The remaining eight writer modules sit inside the
77-node core-path SCC (#1) or the 5-node host SCC (#2).

## 2. Every durable authority writer

For each writer: the **kind** of authority fact, the **storage medium and exact
ref/namespace**, the **serialized document shape**, its **module SCC**, and its
**class** (see §3).

### 2.1 The coordination document — `otto/coordination.py`

Medium: Git ref **`refs/otto/coordination`** (`DEFAULT_REF`), blob
**`coordination.json`** (`DEFAULT_BLOB`), written by
`git push --force-with-lease=<ref>:<expected>` (compare-and-swap; a mismatch
raises `CoordinationConflict` and writes nothing). Schema **1**.

Document shape (`CoordinationDocument.to_dict`): `{schema, generation,
claims{<role>: Lease}, custody(Lease|null), receipts[], updated_at}`.
`Lease` keys (`wake.LEASE_FIELDS`): `role, session, account, generation,
wake_generation, wake_id, acquired_at, ttl_seconds, released_at, predecessor`.

| # | symbol → `path:line` | kind | ref / namespace | SCC |
| --- | --- | --- | --- | --- |
| 1 | `CoordinationStore._push` → `otto/coordination.py:255` | custody/claim/generation (the one write) | `refs/otto/coordination` | singleton |
| 2 | `CoordinationStore.acquire_claim` → `otto/coordination.py:307` | claim | `::claims[<role>]` | singleton |
| 3 | `CoordinationStore.renew_claim` → `otto/coordination.py:322` | claim | `::claims[<role>]` | singleton |
| 4 | `CoordinationStore.release_claim` → `otto/coordination.py:332` | claim | `::claims[<role>]` | singleton |
| 5 | `CoordinationStore.take_custody` → `otto/coordination.py:343` | custody | `::custody` | singleton |
| 6 | `CoordinationStore.renew_custody` → `otto/coordination.py:361` | custody | `::custody` | singleton |
| 7 | `CoordinationStore.release_custody` → `otto/coordination.py:370` | custody | `::custody` | singleton |
| 8 | `CoordinationStore.sweep_expired_custody` → `otto/coordination.py:379` | custody/generation | `::custody` | singleton |
| 9 | `CoordinationStore.record_delivery` → `otto/coordination.py:409` | other (spent receipt) | `::receipts[]` | singleton |

### 2.2 The runtime store/authority — `otto/runtime/github_authority.py` + `otto/runtime/store.py`

**Authority (HC-4b.2).** Medium: a coordination document pushed through an
injected `CoordinationRef` (a GitHub/Git ref, or the local-file transport
`FileCoordinationRef`). Document shape (`GitHubBackedAuthority._write`):
`{version=1, leases[FencedLease], asks[{repo,issue,comment_id,asked_at}],
resolutions[{repo,issue,comment_id,resolved_at}]}`. `FencedLease` keys:
`key, holder, operation_id, generation, acquired_at, ttl_seconds, released_at,
predecessor`. VERSION **1** (`_DOCUMENT_KEYS = {version, leases, asks,
resolutions}`). **Store (HC-4b.3).** Medium: a **disposable SQLite cache**
(WAL, `synchronous=FULL`), SCHEMA **2**; projection tables `lease/ask/
resolution` and local-disposable `seen/cursor/occurrence/cache_meta`.

| # | symbol → `path:line` | kind | medium / table | SCC |
| --- | --- | --- | --- | --- |
| 10 | `GitHubBackedAuthority._write` → `otto/runtime/github_authority.py:549` | claim/lease/ask/resolution (write) | coordination document | #1 / 77 |
| 11 | `GitHubBackedAuthority.claim` → `otto/runtime/github_authority.py:332` | claim/lease | `::leases[]` (worker\|coordinator) | #1 / 77 |
| 12 | `GitHubBackedAuthority.take_over` → `otto/runtime/github_authority.py:369` | claim (coordinator) | `::leases[]` | #1 / 77 |
| 13 | `GitHubBackedAuthority.release` → `otto/runtime/github_authority.py:385` | claim/lease | `::leases[]` | #1 / 77 |
| 14 | `GitHubBackedAuthority.record_ask` → `otto/runtime/github_authority.py:413` | other (ask) | `::asks[]` | #1 / 77 |
| 15 | `GitHubBackedAuthority.commit_command` → `otto/runtime/github_authority.py:438` | chat-thread/generation | `::leases[]` (coordinator) | #1 / 77 |
| 16 | `GitHubBackedAuthority.resolve` → `otto/runtime/github_authority.py:502` | other (resolution) | `::resolutions[]` | #1 / 77 |
| 17 | `FileCoordinationRef.push` → `otto/runtime/github_authority.py:180` | transport | local JSON file `<--coordination>` + `.lock` | #1 / 77 |
| 18 | `FileCoordinationRef._atomic_write` → `otto/runtime/github_authority.py:222` | transport | same file, atomic replace | #1 / 77 |
| 19 | `SQLiteRuntimeCache.rebuild` → `otto/runtime/store.py:296` | projection | SQLite `lease/ask/resolution` | singleton |
| 20 | `SQLiteRuntimeCache._materialise` → `otto/runtime/store.py:310` | projection | SQLite `lease/ask/resolution` + `cache_meta` | singleton |
| 21 | `SQLiteRuntimeCache.claim_occurrence` → `otto/runtime/store.py:413` | other (occurrence) | SQLite `occurrence` | singleton |
| 22 | `SQLiteRuntimeCache.record_delivery` → `otto/runtime/store.py:431` | cursor (seen-set) | SQLite `seen` | singleton |
| 23 | `SQLiteRuntimeCache.put_cursor` → `otto/runtime/store.py:455` | cursor | SQLite `cursor` | singleton |

### 2.3 The wake lease — `otto/wake.py`

Medium: JSON file `<lease-store>` (+ `<lease-store>.lock`, `flock`), atomic
(`mkstemp` + `fsync` + `os.replace`). Shape: `{schema: 1, lease: Lease}`;
`Lease` keys = `LEASE_FIELDS` (`role, session, account, generation,
wake_generation, wake_id, acquired_at, ttl_seconds, released_at, predecessor`).
The boot record is a second file, `<state-dir>/boot.json`: `{schema, request:
WakeRequest, wake: Wake}`.

| # | symbol → `path:line` | kind | medium | SCC |
| --- | --- | --- | --- | --- |
| 24 | `LeaseStore._write` → `otto/wake.py:290` | lease (the one write) | `<lease-store>` | #1 / 77 |
| 25 | `LeaseStore.acquire` → `otto/wake.py:342` | lease | `<lease-store>::lease` | #1 / 77 |
| 26 | `LeaseStore.renew` → `otto/wake.py:362` | lease | `<lease-store>::lease` | #1 / 77 |
| 27 | `LeaseStore.release` → `otto/wake.py:377` | lease | `<lease-store>::lease` | #1 / 77 |
| 28 | `wake._write_json` → `otto/wake.py:1931` | wake | `<state-dir>/boot.json` | #1 / 77 |
| 29 | `wake._boot` → `otto/wake.py:1974` (call site `:1988`) | wake | `<state-dir>/boot.json` | #1 / 77 |

### 2.4 The dedication lease — `otto/dedication.py`

Medium: JSON file `<path>` (+ `<path>.lock`, `flock`), atomic. Shape:
`{schema: 1, dedication: Dedication}`; `Dedication` keys =
`DEDICATION_FIELDS` (`workspace_id, project_id, lane_id, generation, holder,
operation_id, acquired_at, ttl_seconds, released_at, predecessor`).

| # | symbol → `path:line` | kind | medium | SCC |
| --- | --- | --- | --- | --- |
| 30 | `DedicationStore._write` → `otto/dedication.py:277` | dedication (the one write) | `<path>` | singleton |
| 31 | `DedicationStore.acquire` → `otto/dedication.py:329` | dedication | `<path>::dedication` | singleton |
| 32 | `DedicationStore._takeover` → `otto/dedication.py:379` | dedication/generation | `<path>::dedication` | singleton |
| 33 | `DedicationStore.renew` → `otto/dedication.py:386` | dedication | `<path>::dedication` | singleton |
| 34 | `DedicationStore.release` → `otto/dedication.py:401` | dedication | `<path>::dedication` | singleton |

### 2.5 The chat wiring — `otto/cli.py` + `otto/runtime/quick_chat.py`

The `otto chat` command builds its authority in `_chat_authority`
(`GitHubBackedAuthority(FileCoordinationRef(args.coordination))`) and writes
through it in `_chat_command` (`start`→`authority.claim`,
`attach`→`claim_coordinator`, `take-over`→`take_over`). The seat writers live in
`otto/runtime/quick_chat.py`. All write the **same** coordination document as
§2.2.

| # | symbol → `path:line` | kind | medium / call | SCC |
| --- | --- | --- | --- | --- |
| 35 | `cli._chat_authority` → `otto/cli.py:1152` | wiring | `GitHubBackedAuthority(FileCoordinationRef)` | #1 / 77 |
| 36 | `cli._chat_command` → `otto/cli.py:1161` | chat-thread | writes at `:1233`/`:1243`/`:1251` | #1 / 77 |
| 37 | `quick_chat.claim_coordinator` → `otto/runtime/quick_chat.py:833` | chat-thread | `authority.claim(scope=coordinator)` | #1 / 77 |
| 38 | `quick_chat.take_over` → `otto/runtime/quick_chat.py:843` | chat-thread | `authority.take_over` | #1 / 77 |
| 39 | `quick_chat.idle_stop` → `otto/runtime/quick_chat.py:557` | chat-thread/lease | `authority.release(worker)` at `:606` | #1 / 77 |
| 40 | `quick_chat.coordinate` → `otto/runtime/quick_chat.py:900` | chat-thread/generation | `authority.commit_command` | #1 / 77 |

### 2.6 Writer modules the seams call

Reached from the seams above (not the five named areas, but durable writers the
seams execute).

| # | symbol → `path:line` | kind | medium / schema | SCC |
| --- | --- | --- | --- | --- |
| 41 | `launch.AppointmentStore.persist` → `otto/runtime/launch.py:467` | custody/appointment | `<state-dir>/appointments.json` = `{schema:"appointment/1", appointments{<id>: Appointment}}` | #1 / 77 |
| 42 | `launch.AppointmentStore.put` → `otto/runtime/launch.py:471` | custody/appointment | `::appointments{}` (reached from `wake.py:1768`) | #1 / 77 |
| 43 | `launch._bump_custody` → `otto/runtime/launch.py:508` | custody/generation | `hosts.json::launch_custody{slot}` = `{epoch, holder{…,receipt_id}, history[]}` | #1 / 77 |
| 44 | `BindingStore._save_locked` → `otto/hosts/base.py:287` | custody/host-local | `<state-dir>/hosts.json` (restart budget, attempts, heartbeat, journal, `launch_custody`) | #2 / 5 |
| 45 | `BindingStore.transact` → `otto/hosts/base.py:318` | custody/host-local | `hosts.json` (read-modify-write gateway) | #2 / 5 |
| 46 | `boards._write_delivery_state` → `otto/boards.py:1712` | other (delivery journal) | journal file `{schema, binding, watermark, segments, journal[JournalEntry], acknowledged}` (reached from `wake.py:1661`) | #1 / 77 |
| 47 | `comms_inbox.move` → `otto/comms_inbox.py:129` | other (message lifecycle) | `hosts.json` lifecycle rows `LifecycleRow(key, state, note, reply_to, role, session, acknowledged_at, resolved_at)` | #1 / 77 |
| 48 | `comms_inbox.acknowledge` → `otto/comms_inbox.py:175` | other (message lifecycle) | `hosts.json` lifecycle rows | #1 / 77 |
| 49 | `comms_inbox.resolve` → `otto/comms_inbox.py:181` | other (message lifecycle) | `hosts.json` lifecycle rows | #1 / 77 |

## 3. Sole authority / rebuildable cache / independent durable authority

The P4 store contract (`otto/runtime/store.py`'s own module docstring) makes
GitHub/Git the **sole source of truth** and the local store a **disposable
cache**. Applying it to §2:

| Authority fact | Sole authority | Cache / projection | Independent durable authorities (same fact) |
| --- | --- | --- | --- |
| Generation-fenced **role claim / custody** | `refs/otto/coordination` (`coordination.py`) | — | **`GitHubBackedAuthority` document** (`runtime/github_authority.py`, transport `FileCoordinationRef`); **`LeaseStore`** file (`wake.py`); **`DedicationStore`** file (`dedication.py`); **`hosts.json::launch_custody`** epoch (`launch._bump_custody`) |
| **Thread seat** (worker/coordinator) | `GitHubBackedAuthority` document | `SQLiteRuntimeCache` (`runtime/store.py`, `lease` table) | — |
| **Appointment / redemption** | `appointments.json` (`launch.AppointmentStore`) | — | — |
| **Board delivery journal** | `boards._write_delivery_state` file | — | `hosts.json` journal (`BindingStore`) |
| **Inbox ask / resolution** | `GitHubBackedAuthority` document (`asks`/`resolutions`) | `SQLiteRuntimeCache` (`ask`/`resolution`) | `hosts.json` lifecycle rows (`comms_inbox`) |
| **Ingestion cursor / seen-set / occurrence** | — | `SQLiteRuntimeCache` (`cursor`/`seen`/`occurrence`) | — |

**The flag the card asks for.** The store contract requires P4-2 to leave
**exactly one** durable authority for *custody, generations and claims*.
At this revision there are **four independent durable authorities for that one
fact** — the coordination ref (`coordination.py`), the `GitHubBackedAuthority`
document, the per-role `LeaseStore` file (`wake.py`), the per-lane
`DedicationStore` file (`dedication.py`) — plus a fifth host-local custody epoch
in `hosts.json` (`launch._bump_custody`). Two of them (`coordination.py` and
`github_authority.py`) are two **different document schemas** over the same
generation-fenced lease: `{schema, generation, claims, custody, receipts,
updated_at}` versus `{version, leases, asks, resolutions}`. They share the
*acquire rule* (`wake.plan_acquire`) but **not** the store, so a claim recorded
in one is invisible to the other. `SQLiteRuntimeCache` is the only writer that is
a genuine **rebuildable cache**; everything else in §2 is either the sole
authority for its fact or a second independent durable authority for a fact that
already has one.

## 4. Cited-line drift vs the existing baseline

`p4-1-cycle-baseline.md` pins **`979ff4cd`** (commit `f6740539`); this worktree's
`git rev-parse HEAD` is **`4f572007`**, which is **379 commits ahead** of
`979ff4cd` (verified: `git merge-base --is-ancestor 979ff4cd HEAD`). The baseline
is accurate **for its own pin** (142 modules; 3 non-trivial SCCs `77/5/4`; at
`979ff4cd` `DEFERRED_SCCS` listed only `hosts` + `session_logs`). Re-read at
`4f572007`:

| Baseline claim (`979ff4cd`) | At `4f572007` |
| --- | --- |
| 142 modules under `otto/` | **174** |
| 3 non-trivial SCCs, sizes **77, 5, 4** | **4**, sizes **77, 5, 4, 4** — the 4th is `otto.controller.{,fence,runner,shadow}`, absent at `979ff4cd` |
| `render_brief` `otto/runtime/brief.py:1567` | **`otto/runtime/brief.py:1575`** |
| `launch_role` `otto/runtime/launch.py:1821` | **`otto/runtime/launch.py:1923`** |
| `read_board` `otto/boards.py:1225` | **`otto/boards.py:1318`** |
| `deploy/aws` reach `otto/runtime/launch.py:1263`,`:1271` | **`:1289`/`:1331`/`:1339`** |
| `Tick` `otto/adherence.py:143` | **`otto/adherence.py:297`** |
| `adherence → runtime.brief` module edge `otto/adherence.py:32` | **`otto/adherence.py:42`** |
| `upsert_trial` `otto/calibration/ledger.py:279` | `:279` (unchanged) |
| `BRIEF_ROLES` `otto/runtime/context.py:69` | `:69` (unchanged) |
| cycle-edge lines `runtime/__init__.py:25`; `launch.py:65`/`:66`; `brief.py:48`; `supervisor.py:75`; `hosts/__init__.py:3`/`:12`/`:15` | all unchanged |

No writer symbol in §2 disappeared; only the **baseline's pin is stale relative
to HEAD**, which is why the card's own "pinned revision (`git rev-parse HEAD`)"
matters and why this inventory pins `4f572007` explicitly.

## 5. Limits

- **Static only.** No `otto` module is imported, no function is called, no
  network, provider, credential or `.env` is touched. The generator loads
  `tests/test_strata_dag.py` by path and runs `ast` over source text.
- **It does not prove runtime reachability.** The 138-module set is the static
  import closure of the six seams; a writer reached only by dynamic dispatch
  (`importlib`, a plugin table, an injected object) is not enumerated here. The
  P3-1 allowlist of dynamic sites (`otto.release_train`) is unchanged.
- **It does not prove the schemas are exhaustive.** Each schema lists the keys
  the writer's own `to_dict`/`_write` emits at this revision; a caller that adds a
  field the writer does not validate is outside this inventory. It is not a proof
  that "exactly one durable authority" holds — §3 shows it does **not** yet.
- **It is not a gate.** Exit status is 0 whether or not a citation drifts; the
  gate is `tests/test_strata_dag.py`.

## 6. Reproduce with

```bash
cd /home/ec2-user/wt/p4-1-auth
git rev-parse HEAD           # 4f572007460607854a26dd0d254b64cd91fae7f0
python3 -B dev/projects/p4-headless-runtime-and-relay-boundary/evidence/p4-1-authority-inventory.py
# prints this inventory; exits 0; asserts all 49 path:line citations
```
