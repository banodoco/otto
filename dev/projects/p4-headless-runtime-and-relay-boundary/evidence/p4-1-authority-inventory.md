# P4-1 — Authority-writer inventory (every durable authority, its schema and its SCC)

**Card:** P4-1 (`[ ]`, route `N`, depends on —). **Scope:** this `evidence/`
directory only; **zero production code**. **Pinned revision:**
`banodoco/otto` **`46347609e50690c4fe07a4405dba05fd58659ab2`** (`git rev-parse HEAD`).

**Method.** One static `ast` scan of the `otto/` import graph through the P3-1
checker's own machinery (`tests/test_strata_dag.py`: `discover_modules` →
`collect_edges` → `strongly_connected_components`), exactly as
`p4-1-cycle-baseline.py` does. Nothing is imported and no provider is called.
Every writer symbol is a literal `path:line` that the generator re-reads and
asserts, and each writer's **module** is resolved to its SCC. Reproduce with:

```bash
cd <otto checkout at the pinned revision>
python3 -B dev/projects/p4-headless-runtime-and-relay-boundary/evidence/p4-1-authority-inventory.py
```

The card row requires, verbatim: *"inventory every authority writer, its schema
and its SCC (the coordination document, the wake lease, the dedication lease, the
runtime store/authority and the chat wiring), not just the cycle count."*
`p4-1-cycle-baseline.md` freezes the cycle half; this file is the writer half.

## 1. Result at the pinned SHA

| Measure | Value |
| --- | --- |
| Modules under `otto/` (bare root excluded) | **315** |
| Non-trivial SCCs | **9** — sizes **8, 5, 5, 4, 4, 4, 3, 2, 2** |
| Modules reachable from the six seams | **228** |
| Durable writer symbols inventoried | **49** across **11** modules |

The nine non-trivial SCCs are all **outside the core path**
(`BASELINE_CORE_PATH_SCC_MEMBERS` is empty): **#1** the 8-node **runtime pack**
(`adherence`, `managed_models`, `runtime`, `runtime.{allocation,brief,lanes,
launch,supervisor}`); **#2** the 5-node **host** component
(`hosts.{base,omp_controller,omp_relay,schedule}`); **#3** the 5-node
**delivery dispatch** pack; **#4** `controller.*` (4); **#5** the **guidance /
skills** pack (4); **#6** `session_logs.*` (4); **#7** the **delivery
contribution** pack (3); **#8** `delivery`/`delivery_guards` (2); **#9** the
**runtime chat/wake** substrate (`runtime.quick_chat`, `wake`). Seven of the
eleven writer modules sit as **trivial singletons** — `otto.coordination`,
`otto.dedication`, `otto.runtime.store`, `otto.bootstrap.chat`,
`otto.runtime.github_authority`, `otto.packs.boards.boards`,
`otto.packs.boards.comms_inbox` — so their writers carry **no SCC risk** of their
own; they are leaf authority stores. The remaining four sit inside a non-trivial
SCC: `otto.runtime.launch` in **#1**, `otto.hosts.base` in **#2**, and
`otto.runtime.quick_chat`/`otto.wake` together in **#9**.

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
| 1 | `CoordinationStore._push` → `otto/coordination.py:462` | custody/claim/generation (the one write) | `refs/otto/coordination` | singleton |
| 2 | `CoordinationStore.acquire_claim` → `otto/coordination.py:487` | claim | `::claims[<role>]` | singleton |
| 3 | `CoordinationStore.renew_claim` → `otto/coordination.py:502` | claim | `::claims[<role>]` | singleton |
| 4 | `CoordinationStore.release_claim` → `otto/coordination.py:512` | claim | `::claims[<role>]` | singleton |
| 5 | `CoordinationStore.take_custody` → `otto/coordination.py:523` | custody | `::custody` | singleton |
| 6 | `CoordinationStore.renew_custody` → `otto/coordination.py:541` | custody | `::custody` | singleton |
| 7 | `CoordinationStore.release_custody` → `otto/coordination.py:550` | custody | `::custody` | singleton |
| 8 | `CoordinationStore.sweep_expired_custody` → `otto/coordination.py:559` | custody/generation | `::custody` | singleton |
| 9 | `CoordinationStore.record_delivery` → `otto/coordination.py:589` | other (spent receipt) | `::receipts[]` | singleton |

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
| 10 | `GitHubBackedAuthority._write` → `otto/runtime/github_authority.py:748` | claim/lease/ask/resolution (write) | coordination document | singleton |
| 11 | `GitHubBackedAuthority.claim` → `otto/runtime/github_authority.py:531` | claim/lease | `::leases[]` (worker\|coordinator) | singleton |
| 12 | `GitHubBackedAuthority.take_over` → `otto/runtime/github_authority.py:568` | claim (coordinator) | `::leases[]` | singleton |
| 13 | `GitHubBackedAuthority.release` → `otto/runtime/github_authority.py:584` | claim/lease | `::leases[]` | singleton |
| 14 | `GitHubBackedAuthority.record_ask` → `otto/runtime/github_authority.py:612` | other (ask) | `::asks[]` | singleton |
| 15 | `GitHubBackedAuthority.commit_command` → `otto/runtime/github_authority.py:637` | chat-thread/generation | `::leases[]` (coordinator) | singleton |
| 16 | `GitHubBackedAuthority.resolve` → `otto/runtime/github_authority.py:701` | other (resolution) | `::resolutions[]` | singleton |
| 17 | `FileCoordinationRef.push` → `otto/runtime/github_authority.py:253` | transport | local JSON file `<--coordination>` + `.lock` | singleton |
| 18 | `FileCoordinationRef._atomic_write` → `otto/runtime/github_authority.py:295` | transport | same file, atomic replace | singleton |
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
| 24 | `LeaseStore._write` → `otto/wake.py:290` | lease (the one write) | `<lease-store>` | #9 / 2 |
| 25 | `LeaseStore.acquire` → `otto/wake.py:342` | lease | `<lease-store>::lease` | #9 / 2 |
| 26 | `LeaseStore.renew` → `otto/wake.py:362` | lease | `<lease-store>::lease` | #9 / 2 |
| 27 | `LeaseStore.release` → `otto/wake.py:377` | lease | `<lease-store>::lease` | #9 / 2 |
| 28 | `wake._write_json` → `otto/wake.py:1931` | wake | `<state-dir>/boot.json` | #9 / 2 |
| 29 | `wake._boot` → `otto/wake.py:1974` (call site `:1988`) | wake | `<state-dir>/boot.json` | #9 / 2 |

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

### 2.5 The chat wiring — `otto/bootstrap/chat.py` + `otto/runtime/quick_chat.py`

The `otto chat` command builds its authority in `bootstrap.chat._chat_authority`
(`GitHubBackedAuthority(FileCoordinationRef(args.coordination))`) and writes
through it in `bootstrap.chat.run` (`start`→`authority.claim` at `:147`,
`attach`→`claim_coordinator` at `:157`, `take-over`→`take_over` at `:165`).
P3-R1.2b moved these verbs out of `otto.cli`; the seat writers live in
`otto/runtime/quick_chat.py`. All write the **same** coordination document as
§2.2.

| # | symbol → `path:line` | kind | medium / call | SCC |
| --- | --- | --- | --- | --- |
| 35 | `bootstrap.chat._chat_authority` → `otto/bootstrap/chat.py:28` | wiring | `GitHubBackedAuthority(FileCoordinationRef)` | singleton |
| 36 | `bootstrap.chat.run` → `otto/bootstrap/chat.py:87` | chat-thread | writes at `:147`/`:157`/`:165` | singleton |
| 37 | `quick_chat.claim_coordinator` → `otto/runtime/quick_chat.py:836` | chat-thread | `authority.claim(scope=coordinator)` | #9 / 2 |
| 38 | `quick_chat.take_over` → `otto/runtime/quick_chat.py:846` | chat-thread | `authority.take_over` | #9 / 2 |
| 39 | `quick_chat.idle_stop` → `otto/runtime/quick_chat.py:560` | chat-thread/lease | `authority.release(worker)` at `:609` | #9 / 2 |
| 40 | `quick_chat.coordinate` → `otto/runtime/quick_chat.py:903` | chat-thread/generation | `authority.commit_command` | #9 / 2 |

### 2.6 Writer modules the seams call

Reached from the seams above (not the five named areas, but durable writers the
seams execute).

| # | symbol → `path:line` | kind | medium / schema | SCC |
| --- | --- | --- | --- | --- |
| 41 | `launch.AppointmentStore.persist` → `otto/runtime/launch.py:467` | custody/appointment | `<state-dir>/appointments.json` = `{schema:"appointment/1", appointments{<id>: Appointment}}` | #1 / 8 |
| 42 | `launch.AppointmentStore.put` → `otto/runtime/launch.py:471` | custody/appointment | `::appointments{}` (reached from `wake.py:1768`) | #1 / 8 |
| 43 | `launch._bump_custody` → `otto/runtime/launch.py:508` | custody/generation | `hosts.json::launch_custody{slot}` = `{epoch, holder{…,receipt_id}, history[]}` | #1 / 8 |
| 44 | `BindingStore._save_locked` → `otto/hosts/base.py:287` | custody/host-local | `<state-dir>/hosts.json` (restart budget, attempts, heartbeat, journal, `launch_custody`) | #2 / 5 |
| 45 | `BindingStore.transact` → `otto/hosts/base.py:318` | custody/host-local | `hosts.json` (read-modify-write gateway) | #2 / 5 |
| 46 | `packs.boards.boards._write_delivery_state` → `otto/packs/boards/boards.py:349` | other (delivery journal) | journal file `{schema, binding, watermark, segments, journal[JournalEntry], acknowledged}` (reached from `wake.py:1673`) | singleton |
| 47 | `packs.boards.comms_inbox.move` → `otto/packs/boards/comms_inbox.py:129` | other (message lifecycle) | `hosts.json` lifecycle rows `LifecycleRow(key, state, note, reply_to, role, session, acknowledged_at, resolved_at)` | singleton |
| 48 | `packs.boards.comms_inbox.acknowledge` → `otto/packs/boards/comms_inbox.py:175` | other (message lifecycle) | `hosts.json` lifecycle rows | singleton |
| 49 | `packs.boards.comms_inbox.resolve` → `otto/packs/boards/comms_inbox.py:181` | other (message lifecycle) | `hosts.json` lifecycle rows | singleton |

## 3. Sole authority / rebuildable cache / independent durable authority

The P4 store contract (`otto/runtime/store.py`'s own module docstring) makes
GitHub/Git the **sole source of truth** and the local store a **disposable
cache**. Applying it to §2:

| Authority fact | Sole authority | Cache / projection | Independent durable authorities (same fact) |
| --- | --- | --- | --- |
| Generation-fenced **role claim / custody** | `refs/otto/coordination` (`coordination.py`) | — | **`GitHubBackedAuthority` document** (`runtime/github_authority.py`, transport `FileCoordinationRef`); **`LeaseStore`** file (`wake.py`); **`DedicationStore`** file (`dedication.py`); **`hosts.json::launch_custody`** epoch (`launch._bump_custody`) |
| **Thread seat** (worker/coordinator) | `GitHubBackedAuthority` document | `SQLiteRuntimeCache` (`runtime/store.py`, `lease` table) | — |
| **Appointment / redemption** | `appointments.json` (`launch.AppointmentStore`) | — | — |
| **Board delivery journal** | `packs.boards.boards._write_delivery_state` file | — | `hosts.json` journal (`BindingStore`) |
| **Inbox ask / resolution** | `GitHubBackedAuthority` document (`asks`/`resolutions`) | `SQLiteRuntimeCache` (`ask`/`resolution`) | `hosts.json` lifecycle rows (`packs.boards.comms_inbox`) |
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
`git rev-parse HEAD` is **`46347609`**, which is **1088 commits ahead** of
`979ff4cd` (verified: `git merge-base --is-ancestor 979ff4cd HEAD`). The baseline
is accurate **for its own pin** (142 modules; 3 non-trivial SCCs `77/5/4`; at
`979ff4cd` `DEFERRED_SCCS` listed only `hosts` + `session_logs`). Re-read at
`46347609`:

| Baseline claim (`979ff4cd`) | At `46347609` |
| --- | --- |
| 142 modules under `otto/` | **315** |
| 3 non-trivial SCCs, sizes **77, 5, 4** | **9**, sizes **8, 5, 5, 4, 4, 4, 3, 2, 2** — the 77-node core-path SCC dissolved: P3 peeled the runtime/host packs onto the side strata (`packs.delivery.*`, `packs.guidance`, `skills.*`, `controller.*`) and `BASELINE_CORE_PATH_SCC_MEMBERS` is now empty |
| `render_brief` `otto/runtime/brief.py:1567` | **`otto/runtime/brief.py:1690`** |
| `launch_role` `otto/runtime/launch.py:1821` | **`otto/runtime/launch.py:1966`** |
| `read_board` `otto/boards.py:1225` | **`otto/core/board_reader.py:868`** — the reader moved to the core path; `otto/boards.py` is now a P3-4b re-export alias |
| `deploy/aws` reach `otto/runtime/launch.py:1263`,`:1271` | **`otto/runtime/launch.py:1372`/`:1380`** (a second reach is `otto/calibration/ec2.py:283`) |
| `Tick` `otto/adherence.py:143` | **`otto/adherence.py:311`** |
| `adherence → runtime.brief` module edge `otto/adherence.py:32` | **`otto/adherence.py:41`** |
| `upsert_trial` `otto/calibration/ledger.py:279` | `:279` (unchanged) |
| `BRIEF_ROLES` `otto/runtime/context.py:69` | derived at runtime (`otto/runtime/context.py:254`, no literal `def` line) |
| cycle-edge lines `runtime/__init__.py:25`; `launch.py:65`/`:66`; `brief.py:48`; `supervisor.py:75`; `hosts/__init__.py:3`/`:12`/`:15` | `runtime/__init__.py:25`, `launch.py:65`/`:66` and `hosts/__init__.py:3`/`:12`/`:15` unchanged; `brief.py:48` → **`:50`**; `supervisor.py:75` → **`:76`** |

### 4.1 Writer-citation drift (this inventory's own pin `4f572007` → `46347609`)

This inventory was last pinned at **`4f572007`**; re-reading its `W` table at
`46347609` drifts as follows (module renames included):

| Writer | At `4f572007` | At `46347609` |
| --- | --- | --- |
| `CoordinationStore._push` | `otto/coordination.py:255` | **`:462`** |
| `CoordinationStore.acquire_claim` | `otto/coordination.py:307` | **`:487`** |
| `CoordinationStore.renew_claim` | `otto/coordination.py:322` | **`:502`** |
| `CoordinationStore.release_claim` | `otto/coordination.py:332` | **`:512`** |
| `CoordinationStore.take_custody` | `otto/coordination.py:343` | **`:523`** |
| `CoordinationStore.renew_custody` | `otto/coordination.py:361` | **`:541`** |
| `CoordinationStore.release_custody` | `otto/coordination.py:370` | **`:550`** |
| `CoordinationStore.sweep_expired_custody` | `otto/coordination.py:379` | **`:559`** |
| `CoordinationStore.record_delivery` | `otto/coordination.py:409` | **`:589`** |
| `GitHubBackedAuthority._write` | `otto/runtime/github_authority.py:549` | **`:748`** |
| `GitHubBackedAuthority.claim` | `otto/runtime/github_authority.py:332` | **`:531`** |
| `GitHubBackedAuthority.take_over` | `otto/runtime/github_authority.py:369` | **`:568`** |
| `GitHubBackedAuthority.release` | `otto/runtime/github_authority.py:385` | **`:584`** |
| `GitHubBackedAuthority.record_ask` | `otto/runtime/github_authority.py:413` | **`:612`** |
| `GitHubBackedAuthority.commit_command` | `otto/runtime/github_authority.py:438` | **`:637`** |
| `GitHubBackedAuthority.resolve` | `otto/runtime/github_authority.py:502` | **`:701`** |
| `FileCoordinationRef.push` | `otto/runtime/github_authority.py:180` | **`:253`** |
| `FileCoordinationRef._atomic_write` | `otto/runtime/github_authority.py:222` | **`:295`** |
| `SQLiteRuntimeCache.*` (5 writers) | `otto/runtime/store.py:296/310/413/431/455` | unchanged |
| `LeaseStore.*` + `wake._write_json`/`_boot` (6) | `otto/wake.py:290/342/362/377/1931/1974` | unchanged |
| `DedicationStore.*` (5 writers) | `otto/dedication.py:277/329/379/386/401` | unchanged |
| `bootstrap.chat._chat_authority` | `otto/cli.py:1152` | **`otto/bootstrap/chat.py:28`** (module moved, P3-R1.2b) |
| `bootstrap.chat.run` (was `cli._chat_command`) | `otto/cli.py:1161` | **`otto/bootstrap/chat.py:87`** — `_chat_command` no longer exists; `run` is the same `start`/`attach`/`take-over` write path |
| `quick_chat.claim_coordinator` | `otto/runtime/quick_chat.py:833` | **`:836`** |
| `quick_chat.take_over` | `otto/runtime/quick_chat.py:843` | **`:846`** |
| `quick_chat.idle_stop` | `otto/runtime/quick_chat.py:557` | **`:560`** |
| `quick_chat.coordinate` | `otto/runtime/quick_chat.py:900` | **`:903`** |
| `launch.AppointmentStore.persist`/`put`, `launch._bump_custody` | `otto/runtime/launch.py:467/471/508` | unchanged |
| `BindingStore._save_locked`/`transact` | `otto/hosts/base.py:287/318` | unchanged |
| `packs.boards.boards._write_delivery_state` | `otto/boards.py:1712` | **`otto/packs/boards/boards.py:349`** (module moved, P3-4b) |
| `packs.boards.comms_inbox.move`/`acknowledge`/`resolve` | `otto/comms_inbox.py:129/175/181` | **`otto/packs/boards/comms_inbox.py:129/175/181`** (module moved, P3-4b) |

No **durable authority** disappeared: the writers moved line (and, for the chat
wiring and the boards pack, module), but the facts and schemas in §2 are
unchanged. The one symbol that is gone is `cli._chat_command`, whose write path
now lives in `bootstrap.chat.run`. Every writer citation in §2 is re-read at
`46347609` and resolves — the generator prints
`OK: all 49 citations resolve to their symbol at this revision.`

## 5. Limits

- **Static only.** No `otto` module is imported, no function is called, no
  network, provider, credential or `.env` is touched. The generator loads
  `tests/test_strata_dag.py` by path and runs `ast` over source text.
- **It does not prove runtime reachability.** The 228-module set is the static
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
cd <otto checkout at the pinned revision>
git rev-parse HEAD           # 46347609e50690c4fe07a4405dba05fd58659ab2
python3 -B dev/projects/p4-headless-runtime-and-relay-boundary/evidence/p4-1-authority-inventory.py
# prints this inventory; exits 0; asserts all 49 path:line citations
```
