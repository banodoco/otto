#!/usr/bin/env python3
"""P4-1 — inventory every durable authority writer, its schema and its SCC.

The companion of ``p4-1-cycle-baseline.py``: that file freezes the runtime/host
**cycle** baseline (both SCCs, cut sets); this one completes the same card row's
other half — "inventory every authority writer, its schema and its SCC (the
coordination document, the wake lease, the dedication lease, the runtime
store/authority and the chat wiring), not just the cycle count".

Method (identical to P4-1's cycle baseline): **one static ``ast`` scan** of the
``otto/`` import graph through the P3-1 checker's own machinery
(``tests/test_strata_dag.py``: ``discover_modules`` -> ``collect_edges`` ->
``strongly_connected_components``). Nothing is imported at runtime — no ``otto``
module, no provider, no network, no credentials. Each writer symbol is a literal
``path:line`` that the script re-reads and asserts, so a drift is reported rather
than silently trusted.

    python3 dev/projects/p4-headless-runtime-and-relay-boundary/evidence/p4-1-authority-inventory.py

Exit status is 0 whether or not citations drifted — this is an inventory, not a
gate.
"""
from __future__ import annotations

import importlib.util
import sys
from collections import defaultdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]

_spec = importlib.util.spec_from_file_location("sdag", REPO_ROOT / "tests" / "test_strata_dag.py")
sdag = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sdag)

#: The six seams the card names. The chat wiring is ``otto/bootstrap/chat.py``'s
#: ``otto chat`` use case, whose writer module is ``otto/runtime/quick_chat.py``.
SEAM_ROOTS = (
    "otto.coordination",
    "otto.wake",
    "otto.dedication",
    "otto.runtime.store",
    "otto.runtime.github_authority",
    "otto.runtime.quick_chat",
    "otto.cli",
)

#: Authority classes the P4 store contract distinguishes (``otto/runtime/store.py``'s
#: module docstring): the *sole* durable authority, a *rebuildable* cache, or an
#: *independent* durable authority for the same fact.
SOLE = "sole durable authority"
CACHE = "rebuildable cache / projection"
INDEPENDENT = "independent durable authority (same fact)"

#: One record per durable authority writer. ``line`` is the ``def``/call site at
#: the pinned revision; ``expect`` is a token the line must contain (checked).
#: ``medium`` is the exact ref/namespace or file; ``schema`` enumerates the
#: serialized document's keys.
W = [
    # --- 1. the coordination document ------------------------------------
    dict(sym="CoordinationStore._push", mod="otto.coordination",
         path="otto/coordination.py", line=462, expect="def _push",
         kind="custody / claim / generation (write)",
         medium="Git ref refs/otto/coordination, blob coordination.json "
                "(DEFAULT_REF / DEFAULT_BLOB), CAS --force-with-lease",
         schema="{schema=1, generation, claims{<role>: Lease}, custody(Lease|null), "
                "receipts[], updated_at}",
         role=SOLE, note="the one document the coordination ref holds; every "
                          "CoordinationStore write funnels through here"),
    dict(sym="CoordinationStore.acquire_claim", mod="otto.coordination",
         path="otto/coordination.py", line=487, expect="def acquire_claim",
         kind="claim", medium="refs/otto/coordination::claims[<role>]",
         schema="Lease", role=SOLE, note="join a role's claim (CAS)"),
    dict(sym="CoordinationStore.renew_claim", mod="otto.coordination",
         path="otto/coordination.py", line=502, expect="def renew_claim",
         kind="claim", medium="refs/otto/coordination::claims[<role>]",
         schema="Lease", role=SOLE, note="extend one live claim"),
    dict(sym="CoordinationStore.release_claim", mod="otto.coordination",
         path="otto/coordination.py", line=512, expect="def release_claim",
         kind="claim", medium="refs/otto/coordination::claims[<role>]",
         schema="Lease", role=SOLE, note="release one held claim"),
    dict(sym="CoordinationStore.take_custody", mod="otto.coordination",
         path="otto/coordination.py", line=523, expect="def take_custody",
         kind="custody", medium="refs/otto/coordination::custody",
         schema="Lease", role=SOLE, note="take the 60-minute Lead custody lease"),
    dict(sym="CoordinationStore.renew_custody", mod="otto.coordination",
         path="otto/coordination.py", line=541, expect="def renew_custody",
         kind="custody", medium="refs/otto/coordination::custody",
         schema="Lease", role=SOLE, note="heartbeat-renew custody"),
    dict(sym="CoordinationStore.release_custody", mod="otto.coordination",
         path="otto/coordination.py", line=550, expect="def release_custody",
         kind="custody", medium="refs/otto/coordination::custody",
         schema="Lease", role=SOLE, note="release custody"),
    dict(sym="CoordinationStore.sweep_expired_custody", mod="otto.coordination",
         path="otto/coordination.py", line=559, expect="def sweep_expired_custody",
         kind="custody / generation", medium="refs/otto/coordination::custody",
         schema="Lease", role=SOLE, note="revert an expired custody at the next generation"),
    dict(sym="CoordinationStore.record_delivery", mod="otto.coordination",
         path="otto/coordination.py", line=589, expect="def record_delivery",
         kind="other (spent delivery receipt)",
         medium="refs/otto/coordination::receipts[]",
         schema="[delivery_id, ...]", role=SOLE, note="mark a delivery spent exactly once"),

    # --- 2. the runtime coordination authority (HC-4b.2) -----------------
    dict(sym="GitHubBackedAuthority._write", mod="otto.runtime.github_authority",
         path="otto/runtime/github_authority.py", line=748, expect="def _write",
         kind="claim / lease / ask / resolution (write)",
         medium="a coordination document via CoordinationRef.push "
                "(GitHub/Git ref, or FileCoordinationRef)",
         schema="{version=1, leases[FencedLease], asks[{repo,issue,comment_id,asked_at}], "
                "resolutions[{repo,issue,comment_id,resolved_at}]}",
         role=INDEPENDENT, note="SECOND durable document schema for the same "
                                "generation-fenced lease fact as coordination.py"),
    dict(sym="GitHubBackedAuthority.claim", mod="otto.runtime.github_authority",
         path="otto/runtime/github_authority.py", line=531, expect="def claim",
         kind="claim / lease", medium="coordination document :: leases[] (worker|coordinator)",
         schema="FencedLease", role=INDEPENDENT, note="take the next generation on a thread seat"),
    dict(sym="GitHubBackedAuthority.take_over", mod="otto.runtime.github_authority",
         path="otto/runtime/github_authority.py", line=568, expect="def take_over",
         kind="claim / chat-thread (coordinator)", medium="coordination document :: leases[]",
         schema="FencedLease", role=INDEPENDENT, note="fence+claim the coordinator seat"),
    dict(sym="GitHubBackedAuthority.release", mod="otto.runtime.github_authority",
         path="otto/runtime/github_authority.py", line=584, expect="def release",
         kind="claim / lease", medium="coordination document :: leases[]",
         schema="FencedLease", role=INDEPENDENT, note="close a lease generation"),
    dict(sym="GitHubBackedAuthority.record_ask", mod="otto.runtime.github_authority",
         path="otto/runtime/github_authority.py", line=612, expect="def record_ask",
         kind="other (inbox ask)", medium="coordination document :: asks[]",
         schema="{repo, issue, comment_id, asked_at}", role=INDEPENDENT, note="durable owner ask"),
    dict(sym="GitHubBackedAuthority.commit_command", mod="otto.runtime.github_authority",
         path="otto/runtime/github_authority.py", line=637, expect="def commit_command",
         kind="chat-thread / generation", medium="coordination document :: leases[] (coordinator)",
         schema="FencedLease", role=INDEPENDENT, note="conditional coordinator command commit"),
    dict(sym="GitHubBackedAuthority.resolve", mod="otto.runtime.github_authority",
         path="otto/runtime/github_authority.py", line=701, expect="def resolve",
         kind="other (resolution)", medium="coordination document :: resolutions[]",
         schema="{repo, issue, comment_id, resolved_at}", role=INDEPENDENT, note="close an ask"),
    dict(sym="FileCoordinationRef.push", mod="otto.runtime.github_authority",
         path="otto/runtime/github_authority.py", line=253, expect="def push",
         kind="claim / lease / ask (transport)",
         medium="local JSON file <--coordination> + <name>.lock (flock)",
         schema="{version=1, leases, asks, resolutions} (same document as the Git ref)",
         role=INDEPENDENT, note="a local file and a Git ref are two transports of ONE document"),
    dict(sym="FileCoordinationRef._atomic_write", mod="otto.runtime.github_authority",
         path="otto/runtime/github_authority.py", line=295, expect="def _atomic_write",
         kind="transport", medium="<coordination> via mkstemp+fsync+os.replace",
         schema="(the coordination document text)", role=INDEPENDENT, note="atomic publish"),

    # --- 3. the disposable runtime cache ---------------------------------
    dict(sym="SQLiteRuntimeCache.rebuild", mod="otto.runtime.store",
         path="otto/runtime/store.py", line=296, expect="def rebuild",
         kind="claim / lease / ask / resolution (projection)",
         medium="SQLite file <path> (WAL, synchronous=FULL)",
         schema="{schema=2}; projection tables lease/ask/resolution",
         role=CACHE, note="re-read GitHub/Git once and re-materialise; disposable"),
    dict(sym="SQLiteRuntimeCache._materialise", mod="otto.runtime.store",
         path="otto/runtime/store.py", line=310, expect="def _materialise",
         kind="claim / lease / ask / resolution (projection)",
         medium="SQLite <path> tables lease/ask/resolution + cache_meta(schema,digest)",
         schema="lease(key, holder, operation_id, generation, acquired_at, ttl_seconds, "
                "released_at, predecessor); ask/resolution(repo, issue, comment_id, <stamp>)",
         role=CACHE, note="the projection write; GitHub is still the authority"),
    dict(sym="SQLiteRuntimeCache.claim_occurrence", mod="otto.runtime.store",
         path="otto/runtime/store.py", line=413, expect="def claim_occurrence",
         kind="other (occurrence lock)", medium="SQLite <path> table occurrence",
         schema="occurrence(occurrence_id, holder, claimed_at) — local, never derived",
         role=CACHE, note="local-disposable: losing the cache re-fires nothing GitHub recorded"),
    dict(sym="SQLiteRuntimeCache.record_delivery", mod="otto.runtime.store",
         path="otto/runtime/store.py", line=431, expect="def record_delivery",
         kind="cursor (seen-set)", medium="SQLite <path> table seen",
         schema="seen(repo, issue, comment_id, ingested_at) — local, never derived",
         role=CACHE, note="local ingestion seen-set"),
    dict(sym="SQLiteRuntimeCache.put_cursor", mod="otto.runtime.store",
         path="otto/runtime/store.py", line=455, expect="def put_cursor",
         kind="cursor", medium="SQLite <path> table cursor",
         schema="cursor(repo, issue, position) — monotonic, local",
         role=CACHE, note="ingestion cursor, never moves backwards"),

    # --- 4. the wake lease -----------------------------------------------
    dict(sym="LeaseStore._write", mod="otto.wake",
         path="otto/wake.py", line=290, expect="def _write",
         kind="lease", medium="JSON file <lease-store> + <lease-store>.lock (flock)",
         schema="{schema=1, lease: Lease}; Lease keys = LEASE_FIELDS "
                "(role, session, account, generation, wake_generation, wake_id, "
                "acquired_at, ttl_seconds, released_at, predecessor)",
         role=INDEPENDENT, note="the one durable record of who holds a role, one file per role"),
    dict(sym="LeaseStore.acquire", mod="otto.wake",
         path="otto/wake.py", line=342, expect="def acquire",
         kind="lease", medium="<lease-store> :: lease", schema="Lease",
         role=INDEPENDENT, note="join via plan_acquire (shared with coordination.py)"),
    dict(sym="LeaseStore.renew", mod="otto.wake",
         path="otto/wake.py", line=362, expect="def renew",
         kind="lease", medium="<lease-store> :: lease", schema="Lease",
         role=INDEPENDENT, note="extend one live lease"),
    dict(sym="LeaseStore.release", mod="otto.wake",
         path="otto/wake.py", line=377, expect="def release",
         kind="lease", medium="<lease-store> :: lease", schema="Lease",
         role=INDEPENDENT, note="release one held lease"),
    dict(sym="wake._write_json (boot record)", mod="otto.wake",
         path="otto/wake.py", line=1931, expect="def _write_json",
         kind="wake", medium="JSON file <state-dir>/boot.json (mkstemp+fsync+os.replace)",
         schema="{schema=1, request: WakeRequest, wake: Wake}",
         role=INDEPENDENT, note="written by _boot; read back by --exit before any stop"),
    dict(sym="wake._boot", mod="otto.wake",
         path="otto/wake.py", line=1974, expect="def _boot",
         kind="wake", medium="<state-dir>/boot.json (call site: line 1988)",
         schema="{schema, request, wake}", role=INDEPENDENT,
         note="cold-boot record: request + the joined lease"),

    # --- 5. the dedication lease -----------------------------------------
    dict(sym="DedicationStore._write", mod="otto.dedication",
         path="otto/dedication.py", line=277, expect="def _write",
         kind="dedication", medium="JSON file <path> + <path>.lock (flock)",
         schema="{schema=1, dedication: Dedication}; Dedication keys = DEDICATION_FIELDS "
                "(workspace_id, project_id, lane_id, generation, holder, operation_id, "
                "acquired_at, ttl_seconds, released_at, predecessor)",
         role=INDEPENDENT, note="the one durable record of a lane's holder"),
    dict(sym="DedicationStore.acquire", mod="otto.dedication",
         path="otto/dedication.py", line=329, expect="def acquire",
         kind="dedication", medium="<path> :: dedication", schema="Dedication",
         role=INDEPENDENT, note="join a lane (new or takeover)"),
    dict(sym="DedicationStore._takeover", mod="otto.dedication",
         path="otto/dedication.py", line=379, expect="def _takeover",
         kind="dedication / generation", medium="<path> :: dedication", schema="Dedication",
         role=INDEPENDENT, note="generation+1 takeover of a lapsed lane"),
    dict(sym="DedicationStore.renew", mod="otto.dedication",
         path="otto/dedication.py", line=386, expect="def renew",
         kind="dedication", medium="<path> :: dedication", schema="Dedication",
         role=INDEPENDENT, note="extend one live dedication"),
    dict(sym="DedicationStore.release", mod="otto.dedication",
         path="otto/dedication.py", line=401, expect="def release",
         kind="dedication", medium="<path> :: dedication", schema="Dedication",
         role=INDEPENDENT, note="release one held dedication"),

    # --- 6. the chat wiring (oto chat) -----------------------------------
    dict(sym="bootstrap.chat._chat_authority", mod="otto.bootstrap.chat",
         path="otto/bootstrap/chat.py", line=28, expect="def _chat_authority",
         kind="claim / chat-thread (wiring)",
         medium="GitHubBackedAuthority(FileCoordinationRef(--coordination))",
         schema="(the coordination document)", role=INDEPENDENT,
         note="the terminal's write seam: same doc as github_authority"),
    dict(sym="bootstrap.chat.run", mod="otto.bootstrap.chat",
         path="otto/bootstrap/chat.py", line=87, expect="def run",
         kind="chat-thread (start/attach/take-over)",
         medium="authority.claim/claim_coordinator/take_over (lines 147/157/165)",
         schema="FencedLease", role=INDEPENDENT,
         note="the one thread contract's write path"),
    dict(sym="quick_chat.claim_coordinator", mod="otto.runtime.quick_chat",
         path="otto/runtime/quick_chat.py", line=836, expect="def claim_coordinator",
         kind="chat-thread", medium="authority.claim(scope=COORDINATOR)",
         schema="FencedLease", role=INDEPENDENT, note="take the coordinator seat"),
    dict(sym="quick_chat.take_over", mod="otto.runtime.quick_chat",
         path="otto/runtime/quick_chat.py", line=846, expect="def take_over",
         kind="chat-thread", medium="authority.take_over (coordinator)",
         schema="FencedLease", role=INDEPENDENT, note="hand the coordinator seat to another holder"),
    dict(sym="quick_chat.idle_stop", mod="otto.runtime.quick_chat",
         path="otto/runtime/quick_chat.py", line=560, expect="def idle_stop",
         kind="chat-thread / lease",
         medium="checkpoint upload; authority.release(worker) at line 609",
         schema="StopReceipt(thread, attempt_id, checkpoint_sequence, released_generation, "
                "stopped, detail)", role=INDEPENDENT, note="stop-then-release custody"),
    dict(sym="quick_chat.coordinate", mod="otto.runtime.quick_chat",
         path="otto/runtime/quick_chat.py", line=903, expect="def coordinate",
         kind="chat-thread / generation", medium="authority.commit_command (coordinator)",
         schema="FencedLease", role=INDEPENDENT, note="conditional coordinator command"),

    # --- 7. writer modules the seams call --------------------------------
    dict(sym="launch.AppointmentStore.persist", mod="otto.runtime.launch",
         path="otto/runtime/launch.py", line=467, expect="def persist",
         kind="custody / appointment", medium="JSON file <state-dir>/appointments.json + .lock",
         schema="{schema='appointment/1', appointments{<appointment_id>: Appointment}}",
         role=INDEPENDENT, note="reached from wake.LaunchOnWake._launch (wake.py:1768)"),
    dict(sym="launch.AppointmentStore.put", mod="otto.runtime.launch",
         path="otto/runtime/launch.py", line=471, expect="def put",
         kind="custody / appointment", medium="<state-dir>/appointments.json :: appointments{}",
         schema="Appointment(appointment_id, workspace, role, target, expected_epoch, "
                "expires_at, created_at, ... )", role=INDEPENDENT, note="mint one appointment"),
    dict(sym="launch._bump_custody", mod="otto.runtime.launch",
         path="otto/runtime/launch.py", line=508, expect="def _bump_custody",
         kind="custody / generation", medium="BindingStore hosts.json :: launch_custody{slot}",
         schema="{epoch, holder{ref, appointment_id, claimant, role, workspace, target, "
                "claimed_at, receipt_id, epoch}, history[]}",
         role=INDEPENDENT, note="the monotonic custody epoch; CUSTODY_KEY='launch_custody'"),
    dict(sym="BindingStore._save_locked", mod="otto.hosts.base",
         path="otto/hosts/base.py", line=287, expect="def _save_locked",
         kind="custody / other (host-local state)",
         medium="JSON file <state-dir>/hosts.json + .lock (flock, mkstemp+fsync+os.replace)",
         schema="host-local: restart budget, consumed attempts, heartbeat, delivery journal, "
                "launch_custody", role=INDEPENDENT,
         note="reached from launch._bump_custody and comms_inbox; hosts.json is host-local"),
    dict(sym="BindingStore.transact", mod="otto.hosts.base",
         path="otto/hosts/base.py", line=318, expect="def transact",
         kind="custody / other (host-local state)",
         medium="<state-dir>/hosts.json (read-modify-write under one lock)",
         schema="(the hosts.json document)", role=INDEPENDENT, note="the write gateway"),
    dict(sym="packs.boards.boards._write_delivery_state", mod="otto.packs.boards.boards",
         path="otto/packs/boards/boards.py", line=349, expect="def _write_delivery_state",
         kind="other (delivery journal)",
         medium="JSON file <path> (mkstemp+fsync+os.replace)",
         schema="{schema, binding, watermark, segments, journal[JournalEntry], acknowledged}",
         role=INDEPENDENT, note="reached from boards.watch_board_file (wake.py:1673)"),
    dict(sym="packs.boards.comms_inbox.move", mod="otto.packs.boards.comms_inbox",
         path="otto/packs/boards/comms_inbox.py", line=129, expect="def move",
         kind="other (message lifecycle)",
         medium="BindingStore hosts.json :: lifecycle rows",
         schema="LifecycleRow(key, state, note, reply_to, role, session, "
                "acknowledged_at, resolved_at)", role=INDEPENDENT,
         note="reached from the otto comms CLI, not the otto chat wiring"),
    dict(sym="packs.boards.comms_inbox.acknowledge", mod="otto.packs.boards.comms_inbox",
         path="otto/packs/boards/comms_inbox.py", line=175, expect="def acknowledge",
         kind="other (message lifecycle)", medium="BindingStore hosts.json :: lifecycle rows",
         schema="LifecycleRow", role=INDEPENDENT, note="acknowledged -> resolved"),
    dict(sym="packs.boards.comms_inbox.resolve", mod="otto.packs.boards.comms_inbox",
         path="otto/packs/boards/comms_inbox.py", line=181, expect="def resolve",
         kind="other (message lifecycle)", medium="BindingStore hosts.json :: lifecycle rows",
         schema="LifecycleRow", role=INDEPENDENT, note="close one addressed message"),
]


def build(root: Path = REPO_ROOT):
    modules = sdag.discover_modules(root)
    edges = sdag.collect_edges(root, modules)
    adjacency: dict = defaultdict(set)
    for edge in edges:
        if edge.src != edge.dst:
            adjacency[edge.src].add(edge.dst)
    nontrivial = sdag.non_trivial_sccs(list(modules), edges)
    scc_id, scc_size = {}, {}
    for i, comp in enumerate(sorted(nontrivial, key=lambda c: (-len(c), sorted(c))), start=1):
        for member in comp:
            scc_id[member] = i
            scc_size[member] = len(comp)
    reachable = set()
    stack = [m for m in SEAM_ROOTS if m in modules]
    while stack:
        node = stack.pop()
        if node in reachable:
            continue
        reachable.add(node)
        stack.extend(d for d in adjacency.get(node, ()) if d not in reachable)
    return modules, nontrivial, scc_id, scc_size, reachable


def _scc_cell(mod, scc_id, scc_size):
    if mod not in scc_id:
        return "singleton (trivial)"
    return f"#{scc_id[mod]} / {scc_size[mod]} (non-trivial)"


def _verify(record) -> tuple[bool, str]:
    path = REPO_ROOT / record["path"]
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:  # pragma: no cover
        return False, f"UNREADABLE ({exc})"
    if record["line"] > len(lines):
        return False, "OUT OF RANGE"
    text = lines[record["line"] - 1]
    return (record["expect"] in text), text.strip()


def report():
    modules, nontrivial, scc_id, scc_size, reachable = build()
    print("# P4-1 — authority-writer inventory (every durable authority, its schema and its SCC)")
    print()
    print(f"**Pinned revision:** `{_head_sha()}` (`git rev-parse HEAD`).")
    print(f"**Modules under `otto/` (bare root excluded):** {len(modules)}.")
    print(f"**Non-trivial SCCs:** {len(nontrivial)} — sizes "
          f"{[len(c) for c in sorted(nontrivial, key=lambda c: (-len(c), sorted(c)))]}.")
    print(f"**Seam roots:** {', '.join('`' + s + '`' for s in SEAM_ROOTS)}.")
    print(f"**Modules reachable from the seams:** {len(reachable)}.")
    print()
    print("Method: one static `ast` scan of the `otto/` import graph via "
          "`tests/test_strata_dag.py` (`discover_modules` -> `collect_edges` -> "
          "`strongly_connected_components`). Nothing is imported; every citation is "
          "re-read and asserted.")
    print()
    print("## Durable authority writers")
    print()
    print("| # | symbol (`path:line`) | kind | medium / ref | schema keys | SCC | class |")
    print("| --- | --- | --- | --- | --- | --- | --- |")
    for i, record in enumerate(W, start=1):
        loc = f"`{record['path']}:{record['line']}`"
        print(f"| {i} | `{record['sym']}` {loc} | {record['kind']} | {record['medium']} "
              f"| {record['schema']} | {_scc_cell(record['mod'], scc_id, scc_size)} "
              f"| {record['role']} |")
    print()
    print("## SCC membership — writer modules")
    print()
    print("| module | reachable from seams | SCC | non-trivial |")
    print("| --- | --- | --- | --- |")
    for mod in sorted({r["mod"] for r in W}):
        cell = _scc_cell(mod, scc_id, scc_size)
        print(f"| `{mod}` | {'yes' if mod in reachable else 'no'} | "
              f"{cell.split(' /')[0]} | {'yes' if mod in scc_id else 'no'} |")
    print()
    print("## Citation check")
    print()
    drift = 0
    for record in W:
        ok, text = _verify(record)
        if not ok:
            drift += 1
            print(f"- DRIFT `{record['path']}:{record['line']}` expected "
                  f"`{record['expect']}` — reads `{text}`")
    if not drift:
        print(f"- OK: all {len(W)} citations resolve to their symbol at this revision.")
    print()
    print("## Limits")
    print()
    print("- **Static only.** No `otto` module is imported, no function is called, "
          "no network, provider or credential is touched.")
    print("- This is an **inventory**, not a proof: it names every writer it can reach "
          "by static import, and asserts each cited line; it does **not** prove a writer "
          "is reachable at runtime (dynamic dispatch), nor that the schemas are "
          "exhaustive of every field a caller may add.")
    return drift


def _head_sha() -> str:
    import subprocess
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, text=True,
                              capture_output=True).stdout.strip() or "unknown"
    except OSError:  # pragma: no cover
        return "unknown"


if __name__ == "__main__":
    report()
