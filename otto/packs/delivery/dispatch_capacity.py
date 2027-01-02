"""TD-2b durable allocation receipts and common TaskRef custody boundary.

The trusted workspace provisions a single local coordinator and registers the
observer. No read initializes files; no lock is inferred from a clone or route.
The task-operation index stores *only* links to HB's existing safe-send store.
"""
from collections.abc import Mapping
from contextlib import contextmanager, ExitStack, closing
from dataclasses import dataclass, fields, is_dataclass, replace
from hashlib import sha256
import json
import os
import re
import stat
from pathlib import Path
import sqlite3
import tempfile
import fcntl

from .dispatch_types import CapacityObservation, CapacityReceipt, canonical_scope, canonical_task, frozen
from ...send import SQLiteStore, SendSpec, SendRecord, content_digest


class CapacityRefusal(ValueError):
    def __init__(self, code, detail):
        self.code = code
        super().__init__(f"{code}: {detail}")


def _require(test, code, detail):
    if not test:
        raise CapacityRefusal(code, detail)


def _plain(value):
    if is_dataclass(value):
        return {f.name: _plain(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, Mapping):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_plain(v) for v in value]
    return value


def _json(value):
    return json.dumps(_plain(value), sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _hash(value):
    return sha256(_json(value).encode("ascii")).hexdigest()


def _token(value):
    return isinstance(value, str) and bool(value) and value == value.strip() and value.isprintable()


def _digest(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _launch_ref(value):
    return _token(value) and not any(c.isspace() for c in value)


def _valid_launch(row, receipt):
    if not isinstance(row, dict) or set(row) != {"request", "binding", "launch_ref", "started"}:
        return False
    if not (_digest(row["request"]) and _digest(row["binding"]) and _launch_ref(row["launch_ref"])
            and receipt.outcome == "confirmed" and receipt.attempt == receipt.expected_event_id):
        return False
    started = row["started"]
    if started is None:
        return receipt.uncertainty == "launch"
    return (receipt.uncertainty == "post" and isinstance(started, dict)
            and set(started) == {"event_id", "digest"}
            and _launch_ref(started["event_id"]) and _digest(started["digest"]))


def _lane(value):
    return value if value.startswith("lane:") else "lane:" + value


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate durable key {key}")
        result[key] = value
    return result


@dataclass(frozen=True)
class CoordinatorBinding:
    """Evidence from a trusted workspace binding resolver, never CLI flags.

    Paths and guard device/inode refer to the provisioned coordinator host,
    not a workspace clone. Store IDs are assigned once by the resource owner.
    The resolver verifies the actual host, authority and canonical route and
    account identities before constructing this value.
    """
    workspace: str
    binding: str
    generation: int
    authority: str
    root: Path
    custody_dir: Path
    custody_identity: tuple[int, int]
    safe_send_path: Path
    store_ids: Mapping
    route_ids: Mapping
    account_ids: Mapping

    def __post_init__(self):
        for name in ("root", "custody_dir", "safe_send_path"):
            object.__setattr__(self, name, Path(getattr(self, name)))
        for name in ("store_ids", "route_ids", "account_ids"):
            object.__setattr__(self, name, frozen(getattr(self, name)))
        _require(canonical_scope(self.workspace).startswith("workspace:") and
                 all(_token(x) for x in (self.binding, self.authority, *self.store_ids.values(),
                                        *self.route_ids.values(), *self.account_ids.values())),
                 "capacity-coordinator-unavailable", "invalid verified binding")


def _topology(manifest, binding):
    # The durable identity changes when a route, account, lane membership,
    # store, guard or generation changes. Such a reconfiguration needs an
    # owner-authorized reconciliation and migration under the old domain.
    return _hash({
        "workspace": binding.workspace, "coordinator": binding.binding,
        "generation": binding.generation, "custody": list(binding.custody_identity),
        "safe_send": str(binding.safe_send_path),
        "pools": {key: {"store": pool.store, "store_id": binding.store_ids[key],
                        "routes": sorted(pool.routes),
                        "lanes": sorted(_lane(lane) for lane in pool.lane_limits)}
                  for key, pool in manifest.pools.items()},
        "route_ids": binding.route_ids, "accounts": binding.account_ids,
    })


@contextmanager
def _lock(path):
    # Lock an enduring sibling, never the atomically replaced data file.
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        st = os.fstat(fd)
        _require(st.st_nlink == 1 and stat.S_ISREG(st.st_mode), "capacity-coordinator-unavailable", "aliased or nonregular lock file")
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _publish(path, value):
    fd, name = tempfile.mkstemp(prefix=".capacity-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="ascii") as output:
            output.write(_json(value) + "\n")
            output.flush()
            os.fsync(output.fileno())
        os.replace(name, path)
        dfd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def _read_file(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "r", encoding="ascii") as source:
        _require(os.fstat(source.fileno()).st_nlink == 1,
                 "capacity-coordinator-unavailable", "aliased capacity file")
        return json.load(source, object_pairs_hook=_unique_pairs)


def _exact_board_receipt(row, event):
    """Match HB's public SendRecord against TD-7's validated event, not prose.

    HB's safe-send body identity is the digest of the canonical JSON comment
    request. Native target and poster must match the observed original too.
    """
    ev = event.evidence
    spec = row.spec
    marker = "message_id: " + event.event_id
    target = f"/repos/{ev.native.repository.lower()}/issues/{ev.native.issue}/comments"
    payload = _json({"body": ev.body}).encode("ascii")
    confirmation = row.confirmation
    return (ev.provenance == "verified_original" and
            sha256(ev.body.encode("utf-8")).hexdigest() == ev.digest and
            spec.operation_id == spec.record == spec.approval_id == marker and
            spec.workspace == ev.native.repository.lower() and
            spec.destination.provider == "github" and spec.destination.target == target and
            spec.destination.poster == spec.destination.account == ev.provider_author.lower() and
            spec.content_digest == content_digest(payload) and
            (confirmation is None or (
                confirmation.operation_id == marker and
                confirmation.binding_digest == spec.binding_digest and
                confirmation.attempt_id == row.attempt_id and
                confirmation.provider_id == str(ev.native.comment) and
                confirmation.url.lower() ==
                f"https://github.com/{ev.native.repository}/issues/{ev.native.issue}#issuecomment-{ev.native.comment}".lower())))


def chatless_event_id(workspace, task, nonce):
    """Namespaced event ID for TD-3's typed non-worker reservation."""
    canonical_task(task)
    _require(_token(nonce) and not any(c.isspace() for c in nonce),
             "custody-identity", "invalid operation nonce")
    return "chatless-" + _hash([workspace, task]) + "-" + nonce


def _chatless_marker(workspace, task, operation_id):
    prefix = "message_id: " + chatless_event_id(workspace, task, "x")[:-1]
    return (_token(operation_id) and operation_id.startswith(prefix) and
            bool(operation_id[len(prefix):]) and
            not any(c.isspace() for c in operation_id[len(prefix):]))


def release_event_id(workspace, run, task, attempt):
    """One managed RELEASE operation for a workspace/run/TaskRef/attempt.

    Release and transfer use the same identity, regardless of branch/head,
    route, holder, reason or caller. Another attempt has its own identity.
    """
    canonical_task(task)
    _require(_token(run) and _token(attempt), "custody-identity",
             "invalid release run/attempt identity")
    return "held-release-" + _hash([workspace, task]) + "-" + _hash([run, attempt])


def _plain_event_identity(event):
    return {"logical_board": event.ref.logical_board, "event_id": event.event_id,
            "digest": event.evidence.digest}


def _release_prefix(workspace, task):
    return "message_id: held-release-" + _hash([workspace, task]) + "-"


def _release_marker(workspace, task, marker):
    return (isinstance(marker, str) and
            re.fullmatch(re.escape(_release_prefix(workspace, task)) + r"[0-9a-f]{64}", marker) is not None)


def acceptance_event_id(workspace, run, task, attempt):
    """The one managed MERGED identity for a workspace/run/TaskRef/attempt."""
    canonical_task(task)
    _require(_token(run) and _token(attempt), "custody-identity",
             "invalid acceptance run/attempt identity")
    return "held-accept-" + _hash([workspace, task]) + "-" + _hash([run, attempt])


def _acceptance_prefix(workspace, task):
    return "message_id: held-accept-" + _hash([workspace, task]) + "-"


def _acceptance_marker(workspace, task, marker):
    return (isinstance(marker, str) and
            re.fullmatch(re.escape(_acceptance_prefix(workspace, task)) + r"[0-9a-f]{64}", marker) is not None)


@dataclass(frozen=True)
class PromotionTarget:
    """Exact selected ref move; the workspace owns the non-forced effect.

    Identity helpers bind a trusted registered effect's ConfirmedResult to
    this acceptance and target. They do not perform or authorize a ref move.
    A target already at its selected head can be confirmed as a no-op.
    """
    repository: str
    branch: str
    expected_head: str
    head: str

    def __post_init__(self):
        _require(isinstance(self.repository, str)
                 and re.fullmatch(r"[a-z0-9_.-]+/[a-z0-9_.-]+", self.repository)
                 and _token(self.branch) and not any(c.isspace() for c in self.branch)
                 and all(isinstance(h, str) and re.fullmatch(r"[0-9a-f]{40}", h)
                         for h in (self.expected_head, self.head)),
                 "custody-identity", "invalid exact promotion target")

    def operation_id(self, event_id):
        return "promotion-" + _hash([event_id, self.repository, self.branch])

    def payload_digest(self, event_id):
        return _hash([event_id, self])

    @property
    def target_identity(self):
        return self.repository + ":" + self.branch

    def result_values(self, outcome):
        """Shape of a trusted effect readback (not itself proof of a result)."""
        _require(outcome in {"confirmed", "no-effect"}, "custody-identity",
                 "unknown promotion outcome")
        return {"repository": self.repository, "branch": self.branch,
                "expected_head": self.expected_head, "head": self.head,
                "observed_head": self.head if outcome == "confirmed" else self.expected_head,
                "outcome": outcome}


def _promotion_outcome(target, event_id, result):
    from ...declarations import ConfirmedResult
    if result is None:
        return None
    _require(isinstance(result, ConfirmedResult) and isinstance(result.values, Mapping)
             and result.operation_id == target.operation_id(event_id)
             and result.payload_digest == target.payload_digest(event_id)
             and result.target_identity == target.target_identity
             and _token(result.evidence),
             "custody-coverage-unknown", "unverified exact promotion readback")
    outcome = result.values.get("outcome")
    _require(outcome in {"confirmed", "no-effect"}
             and dict(result.values) == target.result_values(outcome)
             and (outcome != "no-effect" or target.expected_head != target.head),
             "custody-coverage-unknown", "promotion readback differs from selected ref")
    return outcome


@dataclass(frozen=True)
class AcceptanceIntent:
    """Read-only custody fence and explicit permission for at most one effect.

    The index stores the immutable acceptance plan, prepared request and
    per-ref confirmations. HB's own journal remains authoritative for the post.
    """
    operation_id: str
    record: Mapping
    receipt: SendRecord | None
    resolved: bool
    promotion_to_apply: PromotionTarget | None = None
    closure_to_post: bool = False

    def __post_init__(self):
        object.__setattr__(self, "record", frozen(self.record))


@dataclass(frozen=True)
class RecoveredAcceptanceRequest:
    """Original checked request, resolved against fresh trusted bindings.

    This is request data only, not permission to promote or send. Prepare
    the existing HB effect with board, message and sender; continue through
    verify_acceptance, or reconcile the original safe-send receipt.
    """
    intent: AcceptanceIntent
    body: str
    spec: SendSpec
    payload: Mapping
    message: object
    board: object
    sender: object
    holder: object
    promotions: tuple[PromotionTarget, ...]

    def __post_init__(self):
        object.__setattr__(self, "payload", frozen(self.payload))
        object.__setattr__(self, "promotions", tuple(self.promotions))


@dataclass(frozen=True)
class IndexedIntent:
    operation_id: str
    receipt: SendRecord
    resolved: bool


class TaskGuard:
    """An active guard capability; callers must not retain it after exit."""
    def __init__(self, store, tasks):
        self._store, self.tasks, self._active = store, tasks, True
        self._pools = set()

    def check(self, task):
        _require(self._active and task in self.tasks,
                 "custody-guard-unavailable", "exact TaskRef guard is not held")

    def observe_chatless(self, task, snapshot):
        """Read all indexed operations using safe-send's public read API."""
        self.check(task)
        return self._store._observe_chatless(task, snapshot)

    def observe_releases(self, task, snapshot):
        """Discover registered release/transfer intents; receipt state is HB's.

        Reconcile the original checked effect through safe-send, never a new
        first effect. A missing receipt is an unresolved linkage, not absence.
        """
        self.check(task)
        return self._store._observe_releases(task, snapshot)

    def observe_acceptances(self, task, snapshot, *, invocation, ports, relevant_pools=()):
        """Revalidate durable acceptance progress and HB closure receipt.

        Renew the trusted board read under the guard, including when a
        verified MERGED is already visible. The supplied snapshot is the
        expected observation. This read-only result is never a first-effect
        capability; only an exact confirmed original closure resolves it.
        """
        self.check(task)
        return self._store._fresh_acceptance_status(
            task, snapshot, relevant_pools, invocation=invocation, ports=ports)

    def recover_acceptance(self, task, snapshot, *, attempt, invocation, ports,
                           relevant_pools=()):
        """Recover the exact original checked MERGED request under the guard.

        Requires the durable attempt record and fresh covered observations;
        never reconstruct a different envelope from the current card or
        infer a send outcome from the presence/absence of request data.
        This read-only result grants no first-effect permission.
        """
        self.check(task)
        _require(_token(attempt), "custody-identity", "exact acceptance attempt required")
        return self._store._fresh_acceptance_status(
            task, snapshot, relevant_pools, invocation=invocation, ports=ports,
            recover_attempt=attempt)

    def verify_acceptance(self, task, snapshot, relevant_pools, *, holder, attempt,
                          payload, spec, body, board, sender, invocation, ports,
                          promotions, readback, promote=None, close=False):
        """Verify and record a held-proof acceptance under this guard.

        Supply the exact checked MERGED body/spec using acceptance_event_id,
        all selected PromotionTargets, and the trusted workspace's existing
        exact registered-effect readback callable (invocation, target, event_id).
        It returns a ConfirmedResult for a confirmed selected head or a
        definitively no-effect expected head; None means unresolved. Mere
        absence or a failed lookup is NOT evidence of no-effect. TD-3 owns
        proof gates, all-effect preflight, ref application and reconciliation.

        With no requested effect, register/revalidate the immutable intent
        and record readbacks. With promote=repository, return permission for
        that one exact non-forced effect only if its current result is
        definitive no-effect. With close=True, return permission for the
        exact checked MERGED post only after every selected ref is confirmed
        and the registered terminal-closure rule verifies. Hold this same
        guard through the permitted effect. Reconcile unknown effects under
        the original identities; never use observation as send permission.
        """
        self.check(task)
        return self._store._verify_acceptance(
            task, snapshot, relevant_pools, holder=holder, attempt=attempt,
            payload=payload, spec=spec, body=body, board=board, sender=sender,
            invocation=invocation, ports=ports, promotions=promotions,
            readback=readback, promote=promote, close=close)

    def retire_acceptance(self, task, snapshot, relevant_pools, *, holder, attempt,
                          dispatcher, decision_ref, invocation, ports):
        """Retire only a positively proven no-effect acceptance, under this guard.

        This does not release the reservation or confer new effect permission.
        The original record and authorized decision are kept for audit. The
        ordinary held RELEASE path may now resolve that reservation.
        """
        self.check(task)
        return self._store._retire_acceptance(
            task, snapshot, relevant_pools, holder=holder, attempt=attempt,
            dispatcher=dispatcher, decision_ref=decision_ref, invocation=invocation,
            ports=ports)

    def verify(self, task, snapshot, relevant_pools, *, resume=False):
        """Revalidate current task and relevant worker/non-worker intents.

        Claims and resumes use this entry point; held releases/transfers use
        the explicit paths below under the very same TaskRef guard. An
        existing indexed operation can be reconciled, not silently skipped.
        """
        self.check(task)
        self._store._verify_custody(task, snapshot, relevant_pools, resume=resume)

    def record_launch_intent(self, receipt, snapshot, *, holder, board, sender, invocation, ports,
                             request_digest, launch_ref):
        """Fence one confirmed worker reservation before any launch effect.

        The trusted launch integration must validate the task's requested
        action, permit and host separately. This method conveys no spawn
        authority. True records the first intent; False is an exact readback.
        """
        return self._store._launch_intent(
            self, receipt, snapshot, holder=holder, board=board, sender=sender,
            invocation=invocation, ports=ports, request_digest=request_digest,
            launch_ref=launch_ref, confirm=False)

    def confirm_launch_intent(self, receipt, snapshot, *, holder, board, sender, invocation, ports,
                              request_digest, launch_ref):
        """Settle only from an exact, freshly verified STARTED event."""
        return self._store._launch_intent(
            self, receipt, snapshot, holder=holder, board=board, sender=sender,
            invocation=invocation, ports=ports, request_digest=request_digest,
            launch_ref=launch_ref, confirm=True)

    def verify_release(self, task, snapshot, relevant_pools, *, holder, attempt,
                       payload, spec, body, board, sender, invocation, ports):
        """Revalidate the exact held attempt and prepared RELEASE before its first effect.

        snapshot is the expected read; ports carry the trusted fresh factory.
        Use release_event_id for the typed event and checked HB effect.
        After validation, this registers the durable TaskRef linkage before
        the first effect. The caller holds the guard through its application.
        A retry reconciles the original operation, not a second first POST.
        This method neither posts nor changes projected custody.
        """
        self.check(task)
        self._store._verify_held_move(
            task, snapshot, relevant_pools, holder=holder, attempt=attempt,
            payload=payload, spec=spec, body=body, board=board, sender=sender,
            invocation=invocation, ports=ports, transfer=False)

    def verify_transfer(self, task, snapshot, relevant_pools, *, holder, attempt,
                        payload, spec, body, board, sender, invocation, ports):
        """Verify the release leg of an authorized custody transfer.

        The existing released form carries the trusted stop/transfer receipt.
        Only an open card may be transferred. A successor must use ordinary
        claim/admission after the authoritative reader observes the release;
        this verification confers no successor custody or allocation.
        """
        self.check(task)
        self._store._verify_held_move(
            task, snapshot, relevant_pools, holder=holder, attempt=attempt,
            payload=payload, spec=spec, body=body, board=board, sender=sender,
            invocation=invocation, ports=ports, transfer=True)

    def register_chatless(self, task, snapshot, relevant_pools, payload, spec, *, body, board, sender):
        """Register linkage before the first POST under this same guard.

        TD-3 prepares the checked HB effect from this exact typed payload
        and body, registers its immutable safe-send identity here, and
        applies the prepared effect before leaving the guard. False means
        existing operation: reconciliation only, never another first POST.
        A crash after linkage and before a receipt is unresolved, not free.
        """
        from .dispatch_events import validate_payload
        self.check(task)
        event = validate_payload(payload)
        marker = "message_id: " + event["event_id"]
        from .dispatch_ports import resolve_actor
        project = snapshot.scope.project_of(task)
        state = snapshot.tasks.get(task)
        card = state.card if state is not None else None
        # Case 114: the ordinary dispatcher path is unchanged. The only
        # additional sender is this card's currently bound orchestrator,
        # claiming itself (never an arbitrary role label or another holder).
        own_orchestrator = (
            card is not None and project is not None and
            card.proof_decider == sender.key and
            sender.key.role_ref.rsplit("/", 1)[-1] == "orchestrator" and
            sender in snapshot.actors and project in sender.scopes and
            resolve_actor(snapshot.actors, sender.key.ref, project) == sender.key and
            resolve_actor(snapshot.actors, event["actor"], project) ==
            resolve_actor(snapshot.actors, event["subject"], project) ==
            resolve_actor(snapshot.actors, event["data"].get("holder"), project) == sender.key and
            sender.provider_author in board.trusted_authors and
            project in (board.scope, *board.allowed_descendants))
        _require(isinstance(spec, SendSpec) and event["kind"] == "reserved" and
                 event["task"] == task and event["run"] == snapshot.identity.run and
                 event["data"]["binding"] is None and
                 _chatless_marker(self._store.binding.workspace, task, marker) and
                 spec.operation_id == spec.record == spec.approval_id == marker and
                 spec.content_digest == content_digest(_json({"body": body}).encode("ascii")) and
                 spec.workspace == board.repository.lower() and spec.destination.provider == "github" and
                 spec.destination.target == f"/repos/{board.repository.lower()}/issues/{board.root_issue}/comments" and
                 spec.destination.poster == spec.destination.account == sender.provider_author.lower() and
                 board.run == snapshot.identity.run and board.logical_board in snapshot.coverage and
                 snapshot.coverage[board.logical_board].complete and
                 card is not None and
                 (sender.key == card.dispatcher or own_orchestrator) and
                 event["actor"] == sender.key.ref,
                 "custody-identity", "non-worker intent does not bind the exact checked event")
        # Validate the body through the existing HB form reader, not a local
        # wire parser. The exact immutable request is the one TD-3 will send.
        from ...core.board_codec import parse_message
        from .dispatch_ports import read_wire_payload, render_dispatch_body
        from .dispatch_admission import reservation_note
        from types import SimpleNamespace
        msg = parse_message(body, extra_types=self._store.extra_types)
        expected_body = render_dispatch_body(
            SimpleNamespace(manifest=self._store.manifest, extra_types=self._store.extra_types),
            msg.message_type, event, note=reservation_note(snapshot.tasks[task].card))
        _require(msg.message_id == event["event_id"] and msg.run == event["run"] and
                 msg.from_role == sender.header_role and msg.from_session == sender.header_session and
                 msg.body == expected_body and
                 read_wire_payload(self._store.manifest.forms, msg, self._store.extra_types) == event,
                 "custody-identity", "HB envelope does not bind the registered event and note")
        existing = self._store._operation_ids(task)
        if marker in existing:
            indexed = self.observe_chatless(task, snapshot)
            row = next((i.receipt for i in indexed if i.operation_id == marker), None)
            _require(row is not None and row.spec == spec,
                     "custody-coverage-unknown", "indexed operation lacks exact safe-send receipt")
            return False
        self.verify(task, snapshot, relevant_pools)
        from .dispatch_ports import resolve_actor
        project = snapshot.scope.project_of(task)
        holder = resolve_actor(snapshot.actors, event["data"]["holder"], project)
        _require(holder is not None and
                 resolve_actor(snapshot.actors, event["subject"], project) == holder and
                 event["data"]["chatless_role"] == holder.role_ref and
                 sender in snapshot.actors and project in sender.scopes and
                 project in (board.scope, *board.allowed_descendants) and
                 sender.provider_author in board.trusted_authors,
                 "custody-identity", "non-worker holder or board authority is not exactly bound")
        _require(self._store._safe_row(marker) is None,
                 "custody-identity", "unindexed operation already exists")
        self._store._register(task, marker)
        return True


class CapacityStore:
    """One verified topology; one independent atomic receipt file per pool."""

    def __init__(self, manifest, binding, *, extra_types=None):
        from .dispatch_config import parse_admission
        self.manifest, self.binding = manifest, binding
        self.extra_types = dict(extra_types or {})
        try:
            self.paths = parse_admission(manifest, binding)
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            if isinstance(exc, CapacityRefusal):
                raise
            raise CapacityRefusal("capacity-coordinator-unavailable", str(exc)) from exc
        self.topology = _topology(manifest, binding)
        self.index = binding.custody_dir / "task-operations.sqlite3"
        self.safe_send = SQLiteStore(binding.safe_send_path)

    def _header(self, pool):
        st = self.index.stat()
        _require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and self.index.resolve() == self.index,
                 "custody-coverage-unknown", "unverified operation index identity")
        return {"workspace": self.binding.workspace, "pool": pool,
                "index_identity": [st.st_dev, st.st_ino],
                "store_identity": self.binding.store_ids[pool], "coordinator": self.binding.binding,
                "generation": self.binding.generation, "topology": self.topology}

    def _verify_domain(self):
        from .dispatch_config import parse_admission
        try:
            _require(parse_admission(self.manifest, self.binding) == self.paths,
                     "capacity-coordinator-unavailable", "coordinator topology changed")
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            if isinstance(exc, CapacityRefusal):
                raise
            raise CapacityRefusal("capacity-coordinator-unavailable", str(exc)) from exc

    def provision(self, *, revision=0):
        """Explicit initial provisioning by resource owner; never called by reads.

        Require all paths to be new. No reset, migration or automatic repair.
        Tests use only temporary directories. Provisioning is not admission.
        """
        self._verify_domain()
        _require(type(revision) is int and revision >= 0,
                 "capacity-coordinator-unavailable", "invalid initial revision")
        with _lock(self.binding.custody_dir / "provision.lock"):
            _require(not self.index.exists() and not any(p.exists() for p in self.paths.values()),
                     "capacity-coordinator-unavailable", "refuse to initialize an existing domain")
            with closing(sqlite3.connect(self.index)) as db:
                db.execute("PRAGMA synchronous=FULL")
                with db:
                    db.execute("CREATE TABLE task_operations (workspace TEXT NOT NULL, "
                               "task TEXT NOT NULL, operation_id TEXT NOT NULL UNIQUE, "
                               "PRIMARY KEY(workspace, task, operation_id))")
            for pool, path in self.paths.items():
                _publish(path, {"identity": self._header(pool), "revision": revision,
                                "operations": {}, "starts": {}})
            dfd = os.open(self.index.parent, os.O_RDONLY)
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)

    @contextmanager
    def guard(self, *tasks):
        self._verify_domain()
        tasks = tuple(sorted(set(canonical_task(t) for t in tasks)))
        _require(bool(tasks), "custody-guard-unavailable", "no affected task")
        with ExitStack() as stack:
            for task in tasks:
                key = _hash([self.binding.workspace, task])
                stack.enter_context(_lock(self.binding.custody_dir / ("task-" + key + ".lock")))
            self._verify_domain()
            # Verify the durable index is present even when it has no rows.
            self._operation_ids(tasks[0])
            # At least one provisioned store must attest to this index inode.
            # Do not let a deleted/recreated empty index masquerade as free
            # custody. Unavailable unrelated stores do not block a healthy one.
            anchored = False
            for pool in self.paths:
                try:
                    self._read(pool)
                    anchored = True
                    break
                except CapacityRefusal:
                    continue
            _require(anchored, "custody-coverage-unknown", "no verified index identity anchor")
            guard = TaskGuard(self, tasks)
            try:
                yield guard
            finally:
                guard._active = False

    @contextmanager
    def pool_lock(self, guard, pool, task):
        guard.check(task)
        _require(guard._store is self and pool in self.paths,
                 "capacity-coordinator-unavailable", "guard or pool belongs to another store")
        _require(not guard._pools, "custody-guard-unavailable", "one pool lock at a time")
        with _lock(self.paths[pool].with_name(self.paths[pool].name + ".lock")):
            self._verify_domain()
            guard._pools.add(pool)
            try:
                yield
            finally:
                guard._pools.remove(pool)

    def _index_open(self, write=False):
        _require(self.index.is_file() and self.index.resolve() == self.index and
                 self.index.stat().st_nlink == 1,
                 "custody-coverage-unknown", "missing or aliased TaskRef operation index")
        return sqlite3.connect(self.index.as_uri() + ("?mode=rw" if write else "?mode=ro"),
                               uri=True, timeout=10)

    def _operation_ids(self, task):
        try:
            with closing(self._index_open()) as db:
                prefix = "message_id: " + chatless_event_id(self.binding.workspace, task, "x")[:-1]
                release_prefix = _release_prefix(self.binding.workspace, task)
                acceptance_prefix = _acceptance_prefix(self.binding.workspace, task)
                rows = db.execute("SELECT workspace, task, operation_id FROM task_operations "
                                  "WHERE (workspace=? AND task=?) OR operation_id LIKE ? "
                                  "OR operation_id LIKE ? OR operation_id LIKE ? ORDER BY operation_id",
                                  (self.binding.workspace, task, prefix + "%", release_prefix + "%",
                                   acceptance_prefix + "%")).fetchall()
                ids = tuple(row[2] for row in rows)
                _require(len(set(ids)) == len(ids) and all(
                    w == self.binding.workspace and t == task and
                    (_chatless_marker(w, t, op) or _release_marker(w, t, op)
                     or _acceptance_marker(w, t, op)) for w, t, op in rows),
                    "custody-coverage-unknown", "ambiguous or foreign TaskRef linkage")
                return ids
        except (sqlite3.Error, OSError) as exc:
            raise CapacityRefusal("custody-coverage-unknown", "cannot read TaskRef index") from exc

    def _register(self, task, marker):
        try:
            with closing(self._index_open(write=True)) as db:
                db.execute("PRAGMA synchronous=FULL")
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    db.execute("INSERT INTO task_operations VALUES (?, ?, ?)",
                               (self.binding.workspace, task, marker))
        except (sqlite3.Error, OSError) as exc:
            raise CapacityRefusal("custody-coverage-unknown", "cannot persist unique TaskRef linkage") from exc

    def _safe_row(self, marker):
        try:
            row = self.safe_send.read(marker)
        except (sqlite3.Error, OSError, ValueError, TypeError, AttributeError) as exc:
            raise CapacityRefusal("custody-coverage-unknown", "safe-send receipt unavailable") from exc
        if row is not None:
            _require(isinstance(row, SendRecord) and row.spec.operation_id == marker and
                     row.spec.record == row.spec.approval_id == marker and
                     row.spec.destination.provider == "github" and
                     row.spec.destination.account == row.spec.destination.poster and
                     re.fullmatch(r"/repos/" + re.escape(row.spec.workspace) +
                                  r"/issues/[1-9][0-9]*/comments", row.spec.destination.target) and
                     row.spec.governing_timezone is None and row.spec.window is None and
                     _token(row.attempt_id) and row.state in {"ready", "reserved", "attempted", "confirmed"}
                     and (row.confirmation is not None) == (row.state == "confirmed"),
                     "custody-coverage-unknown", "unverifiable safe-send receipt")
        return row

    def _observe_chatless(self, task, snapshot):
        _require(snapshot.scope.workspace == self.binding.workspace,
                 "custody-coverage-unknown", "foreign workspace snapshot")
        results = []
        for marker in self._operation_ids(task):
            if not _chatless_marker(self.binding.workspace, task, marker):
                continue
            row = self._safe_row(marker)
            _require(row is not None, "custody-coverage-unknown",
                     "orphaned TaskRef linkage: no authoritative safe-send receipt")
            matching = [e for e in snapshot.events
                        if "message_id: " + e.event_id == marker]
            if matching:
                _require(len(matching) == 1 and matching[0].task == task and
                         matching[0].workspace == snapshot.identity.workspace and
                         matching[0].run == snapshot.identity.run and
                         matching[0].kind == "reserved" and matching[0].data["binding"] is None and
                         matching[0].attempt == matching[0].event_id and
                         _exact_board_receipt(row, matching[0]),
                         "custody-coverage-unknown", "indexed receipt/event identity mismatch")
                cov = snapshot.coverage.get(matching[0].ref.logical_board)
                _require(cov is not None and cov.complete,
                         "custody-coverage-unknown", "indexed event board coverage incomplete")
                _require(row.state != "ready", "custody-coverage-unknown",
                         "no-effect receipt conflicts with visible event")
            # ready is safe-send's definitive no-effect state (release before
            # attempt or NotSent). confirmed still needs exact visible event;
            # task state then decides whether live custody has ended.
            resolved = row.state == "ready" or (row.state == "confirmed" and len(matching) == 1)
            results.append(IndexedIntent(marker, row, resolved))
        return tuple(results)

    def _observe_releases(self, task, snapshot):
        """Resolve links in the existing index against the existing HB store.

        The canonical marker is also derivable from every observed attempt:
        an orphaned safe-send receipt or managed visible RELEASE must not
        masquerade as an empty index. Historical external RELEASEs have no
        managed marker and are not given fabricated receipts.
        """
        _require(snapshot.scope.workspace == self.binding.workspace,
                 "custody-coverage-unknown", "foreign workspace snapshot")
        workspace, run = self.binding.workspace, snapshot.identity.run
        indexed = {m for m in self._operation_ids(task) if _release_marker(workspace, task, m)}
        attempts = {}
        for event in snapshot.events:
            if event.task != task:
                continue
            if event.kind == "reserved":
                marker = "message_id: " + release_event_id(workspace, run, task, event.attempt)
                _require(event.workspace == snapshot.identity.workspace and event.run == run
                         and marker not in attempts,
                         "custody-coverage-unknown", "ambiguous release attempt history")
                attempts[marker] = event
            elif event.kind == "released" and event.event_id.startswith("held-release-"):
                marker = "message_id: " + event.event_id
                _require(marker == "message_id: " + release_event_id(workspace, run, task, event.attempt)
                         and marker in indexed,
                         "custody-coverage-unknown", "managed release lacks exact TaskRef linkage")
        _require(indexed <= set(attempts), "custody-coverage-unknown",
                 "indexed release attempt history unavailable")
        results = []
        for marker, reservation in sorted(attempts.items()):
            row = self._safe_row(marker)
            if marker not in indexed:
                _require(row is None, "custody-coverage-unknown", "unindexed managed release receipt")
                continue
            _require(row is not None, "custody-coverage-unknown",
                     "orphaned release linkage: no authoritative safe-send receipt")
            matching = [e for e in snapshot.events if "message_id: " + e.event_id == marker]
            if matching:
                _require(len(matching) == 1 and matching[0].task == task
                         and matching[0].workspace == snapshot.identity.workspace and matching[0].run == run
                         and matching[0].kind == "released" and matching[0].attempt == reservation.attempt
                         and reservation.ref in matching[0].causes and _exact_board_receipt(row, matching[0]),
                         "custody-coverage-unknown", "indexed release receipt/event identity mismatch")
                cov = snapshot.coverage.get(matching[0].ref.logical_board)
                _require(cov is not None and cov.complete and not any(
                         f.blocking and f.board == matching[0].ref.logical_board and f.task in (None, task)
                         for f in snapshot.findings),
                         "custody-coverage-unknown", "indexed release board coverage incomplete")
                _require(row.state != "ready", "custody-coverage-unknown",
                         "no-effect release receipt conflicts with visible event")
            resolved = row.state == "ready" or (row.state == "confirmed" and len(matching) == 1)
            results.append(IndexedIntent(marker, row, resolved))
        return tuple(results)

    def _acceptance_rows(self, task):
        """Read the acceptance extension of the *existing* anchored index.

        Old provisioned indices have no table until the first acceptance.
        A missing table/row with a managed link is unknown, never empty
        custody. Read operations do not provision or migrate anything.
        """
        workspace = self.binding.workspace
        indexed = {m for m in self._operation_ids(task) if _acceptance_marker(workspace, task, m)}
        try:
            with closing(self._index_open()) as db:
                exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                                    "AND name='task_acceptances'").fetchone()
                rows = (db.execute("SELECT workspace, task, operation_id, record FROM task_acceptances "
                                   "WHERE (workspace=? AND task=?) OR operation_id LIKE ? ORDER BY operation_id",
                                   (workspace, task, _acceptance_prefix(workspace, task) + "%")).fetchall()
                        if exists else ())
                _require({m for _, _, m, _ in rows} == indexed and len(rows) == len(indexed)
                         and all(w == workspace and t == task for w, t, _, _ in rows),
                         "custody-coverage-unknown", "acceptance intent linkage missing or foreign")
                return {m: json.loads(raw, object_pairs_hook=_unique_pairs) for _, _, m, raw in rows}
        except CapacityRefusal:
            raise
        except (sqlite3.Error, OSError, ValueError, TypeError) as exc:
            raise CapacityRefusal("custody-coverage-unknown", "cannot read acceptance intent") from exc

    def _write_acceptance(self, task, marker, previous, record):
        """One transaction in the original index; never create a send store.

        The schema addition is lazy on the first *authorized* write, so an
        existing index inode and all accepted chatless/release links remain
        intact. The compare-and-set keeps the immutable attempt plan stable.
        """
        try:
            with closing(self._index_open(write=True)) as db:
                db.execute("PRAGMA synchronous=FULL")
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    db.execute("CREATE TABLE IF NOT EXISTS task_acceptances ("
                               "workspace TEXT NOT NULL, task TEXT NOT NULL, "
                               "operation_id TEXT PRIMARY KEY NOT NULL, record TEXT NOT NULL)")
                    if previous is None:
                        db.execute("INSERT INTO task_operations VALUES (?, ?, ?)",
                                   (self.binding.workspace, task, marker))
                        db.execute("INSERT INTO task_acceptances VALUES (?, ?, ?, ?)",
                                   (self.binding.workspace, task, marker, _json(record)))
                    else:
                        count = db.execute("UPDATE task_acceptances SET record=? WHERE workspace=? "
                                           "AND task=? AND operation_id=? AND record=?",
                                           (_json(record), self.binding.workspace, task, marker,
                                            _json(previous))).rowcount
                        _require(count == 1, "custody-conflict", "acceptance intent changed")
        except (sqlite3.Error, OSError) as exc:
            raise CapacityRefusal("custody-coverage-unknown", "cannot persist acceptance intent") from exc

    def _acceptance_request(self, marker, record):
        """Decode and verify the original request retained with the plan.

        HB serializes a BoardMessage with its canonical header and unchanged
        message body. Retain the whole original string rather than rerender
        typed JSON or invent recipient/reply routing. The two existing
        digests and safe-send's exact content identity all still bind it.
        """
        from ...core.board_codec import format_message, parse_message
        from .dispatch_ports import read_wire_payload
        from ...send import Destination

        request = record["request"]
        _require(isinstance(request, Mapping)
                 and set(request) == {"body", "spec", "sender"}
                 and isinstance(request["body"], str) and _token(request["sender"])
                 and _hash(request) == record["request_digest"],
                 "custody-coverage-unknown", "missing or changed prepared acceptance request")
        body = request["body"]
        fields = dict(request["spec"])
        fields["destination"] = Destination(**fields["destination"])
        spec = SendSpec(**fields)
        msg = parse_message(body, extra_types=self.extra_types)
        payload = read_wire_payload(self.manifest.forms, msg, self.extra_types)
        _require(format_message(msg, extra_types=self.extra_types) == body
                 and sha256(body.encode("utf-8")).hexdigest() == record["body_digest"]
                 and spec.binding_digest == record["spec_digest"]
                 and spec.operation_id == spec.record == spec.approval_id == marker
                 and spec.destination.provider == "github"
                 and spec.destination.account == spec.destination.poster
                 and re.fullmatch(r"/repos/" + re.escape(spec.workspace) +
                                  r"/issues/[1-9][0-9]*/comments", spec.destination.target)
                 and spec.governing_timezone is None and spec.window is None
                 and spec.content_digest == content_digest(_json({"body": body}).encode("ascii"))
                 and "message_id: " + msg.message_id == marker
                 and msg.run == record["run"]
                 and payload["kind"] == "merged" and payload["event_id"] == msg.message_id
                 and (payload["run"], payload["task"], payload["attempt"]) ==
                     (record["run"], record["task"], record["attempt"])
                 and payload["data"]["verified_closure_receipt"] == record["closure_ref"],
                 "custody-coverage-unknown", "prepared acceptance request differs from immutable identity")
        return body, spec, msg, payload

    def _retirement_audit(self, record, marker, targets, spec):
        """Validate retained terminal disposition without re-authorizing history."""
        from ...declarations import ConfirmedResult
        retirement = record.get("retirement")
        if retirement is None:
            return False
        _require(isinstance(retirement, Mapping) and
                 set(retirement) == {"decision", "promotions", "post"} and
                 not record["confirmed"] and not record["closing"],
                 "custody-coverage-unknown", "malformed no-effect retirement")
        original = {k: v for k, v in record.items() if k != "retirement"}
        decision = retirement["decision"]
        _require(isinstance(decision, Mapping) and
                 decision.get("record_digest") == _hash(original) and
                 (decision.get("task"), decision.get("holder"), decision.get("attempt"),
                  decision.get("operation_id")) ==
                 (record["task"], record["holder"], record["attempt"], marker) and
                 decision.get("kind") == "acceptance-retired" and
                 _token(decision.get("id")) and _token(decision.get("authority_source")) and
                 isinstance(retirement["promotions"], Mapping) and
                 set(retirement["promotions"]) == set(targets),
                 "custody-coverage-unknown", "retirement audit differs from the original intent")
        event_id = marker.removeprefix("message_id: ")
        results = [ConfirmedResult(**retirement["promotions"][repo]) for repo in sorted(targets)]
        _require(all(_promotion_outcome(targets[repo], event_id, result) == "no-effect"
                     for repo, result in zip(sorted(targets), results)),
                 "custody-coverage-unknown", "retired promotion was not positively refused")
        post = ConfirmedResult(**retirement["post"])
        self._check_no_post(spec, post)
        _require(set(decision.get("evidence_refs", ())) ==
                 {r.evidence for r in results} | {post.evidence},
                 "custody-coverage-unknown", "retirement evidence does not bind every effect")
        return True

    @staticmethod
    def _check_no_post(spec, result):
        from ...declarations import ConfirmedResult
        _require(isinstance(result, ConfirmedResult) and
                 result.operation_id == spec.operation_id and
                 result.payload_digest == spec.content_digest and
                 result.target_identity == spec.destination.target and
                 dict(result.values) == {"outcome": "no-effect", "binding_digest": spec.binding_digest,
                                         "closure_permitted": False} and _token(result.evidence),
                 "custody-coverage-unknown", "no exact positive post no-effect evidence")

    def _observe_acceptances(self, task, snapshot):
        """Resolve the plan/progress fence only against original HB evidence."""
        from ...declarations import ConfirmedResult
        from .dispatch_ports import resolve_actor
        _require(snapshot.scope.workspace == self.binding.workspace,
                 "custody-coverage-unknown", "foreign workspace snapshot")
        workspace, run = self.binding.workspace, snapshot.identity.run
        records = self._acceptance_rows(task)
        reservations = {}
        for event in snapshot.events:
            if event.task != task:
                continue
            if event.kind == "reserved":
                marker = "message_id: " + acceptance_event_id(workspace, run, task, event.attempt)
                _require(event.workspace == snapshot.identity.workspace and event.run == run
                         and marker not in reservations,
                         "custody-coverage-unknown", "ambiguous acceptance attempt history")
                reservations[marker] = event
            elif event.kind == "merged" and event.event_id.startswith("held-accept-"):
                marker = "message_id: " + event.event_id
                _require(marker == "message_id: " + acceptance_event_id(workspace, run, task, event.attempt)
                         and marker in records,
                         "custody-coverage-unknown", "managed MERGED lacks exact acceptance intent")
        _require(set(records) <= set(reservations), "custody-coverage-unknown",
                 "indexed acceptance attempt history unavailable")
        results = []
        for marker, reservation in sorted(reservations.items()):
            row = self._safe_row(marker)
            if marker not in records:
                _require(row is None, "custody-coverage-unknown", "unindexed managed MERGED receipt")
                continue
            record = records[marker]
            event_id = marker.removeprefix("message_id: ")
            try:
                required = {"workspace", "run", "task", "attempt", "holder",
                            "reservation", "proof", "board", "spec_digest", "body_digest", "closure_ref",
                            "request", "request_digest", "promotions", "started", "confirmed", "closing"}
                _require(set(record) in (required, required | {"retirement"})
                         and (record["workspace"], record["run"], record["task"], record["attempt"]) ==
                         (workspace, run, task, reservation.attempt)
                         and record["reservation"] == _plain_event_identity(reservation)
                         and resolve_actor(snapshot.actors, reservation.subject,
                                           snapshot.scope.project_of(task)).ref == record["holder"]
                         and all(_token(record[k]) for k in ("holder", "board", "closure_ref"))
                         and all(isinstance(record[k], str) and re.fullmatch(r"[0-9a-f]{64}", record[k])
                                 for k in ("spec_digest", "body_digest", "request_digest"))
                         and type(record["closing"]) is bool,
                         "custody-coverage-unknown", "malformed or foreign acceptance intent")
                body, spec, msg, payload = self._acceptance_request(marker, record)
                _require(resolve_actor(snapshot.actors, payload["subject"],
                                       snapshot.scope.project_of(task)).ref == record["holder"],
                         "custody-coverage-unknown", "prepared acceptance holder differs from intent")
                proof = [e for e in snapshot.events if e.task == task and e.kind == "proof"
                         and e.run == run and e.attempt == reservation.attempt
                         and e.actor.ref == record["holder"]
                         and _plain_event_identity(e) == record["proof"]]
                _require(len(proof) == 1, "custody-coverage-unknown", "acceptance proof history unavailable")
                targets = {p["repository"]: PromotionTarget(**p) for p in record["promotions"]}
                _require(bool(targets) and len(targets) == len(record["promotions"])
                         and set(targets) == {p["repository"].lower()
                                              for p in proof[0].data["repositories"]}
                         and reservation.data["repository"].lower() in targets
                         and isinstance(record["started"], list)
                         and len(set(record["started"])) == len(record["started"])
                         and set(record["started"]) <= set(targets)
                         and isinstance(record["confirmed"], dict)
                         and set(record["confirmed"]) <= set(targets),
                         "custody-coverage-unknown", "malformed acceptance promotion progress")
                primary = reservation.data["repository"].lower()
                listed = payload["data"].get("repositories")
                _require(payload["data"]["head"] == targets[primary].head
                         and ((listed is None and len(targets) == 1) or
                              (listed is not None and
                               {p["repository"].lower(): (p["branch"], p["head"]) for p in listed}
                               == {repo: (p.branch, p.head) for repo, p in targets.items()})),
                         "custody-coverage-unknown", "prepared acceptance refs differ from intent")
                for repo, confirmation in record["confirmed"].items():
                    _require(_promotion_outcome(targets[repo], event_id, ConfirmedResult(**confirmation))
                             == "confirmed", "custody-coverage-unknown", "unverified stored promotion confirmation")
                _require(not record["closing"] or set(record["confirmed"]) == set(targets),
                         "custody-coverage-unknown", "closure intent without complete promotion confirmations")
                for name in {record["board"], reservation.ref.logical_board, proof[0].ref.logical_board}:
                    cov = snapshot.coverage.get(name)
                    _require(cov is not None and cov.complete and not any(
                             f.blocking and f.board == name and f.task in (None, task)
                             for f in snapshot.findings),
                             "custody-coverage-unknown", "acceptance history board coverage incomplete")
                if row is not None:
                    _require(record["closing"] and row.spec.binding_digest == record["spec_digest"]
                             and row.spec == spec,
                             "custody-coverage-unknown", "MERGED receipt differs from registered closure")
                matching = [e for e in snapshot.events if e.event_id == event_id]
                if matching:
                    e = matching[0]
                    state = snapshot.tasks.get(task)
                    _require(len(matching) == 1 and record["closing"] and row is not None
                             and e.task == task and e.kind == "merged" and e.run == run
                             and e.workspace == snapshot.identity.workspace and e.attempt == reservation.attempt
                             and e.ref.logical_board == record["board"] and proof[0].ref in e.causes
                             and e.evidence.digest == record["body_digest"] and e.evidence.body == body
                             and e.data["verified_closure_receipt"] == record["closure_ref"]
                             and e.data["head"] == targets[reservation.data["repository"].lower()].head
                             and ((e.data.get("repositories") is None and len(targets) == 1) or
                                  (e.data.get("repositories") is not None and
                                   {p["repository"].lower(): (p["branch"], p["head"])
                                    for p in e.data["repositories"]} ==
                                   {repo: (p.branch, p.head) for repo, p in targets.items()}))
                             and _exact_board_receipt(row, e) and row.state != "ready"
                             and state is not None and state.lifecycle == "done"
                             and state.terminal_evidence == record["closure_ref"],
                             "custody-coverage-unknown", "MERGED does not match exact acceptance closure")
                retired = self._retirement_audit(record, marker, targets, spec)
                _require(not retired or (row is None and not matching),
                         "custody-coverage-unknown", "retired acceptance conflicts with a post")
                resolved = retired or bool(row is not None and row.state == "confirmed" and len(matching) == 1)
                results.append(AcceptanceIntent(marker, record, row, resolved))
            except CapacityRefusal:
                raise
            except (ValueError, TypeError, KeyError, AttributeError) as exc:
                raise CapacityRefusal("custody-coverage-unknown", "invalid durable acceptance intent") from exc
        return tuple(results)

    def _read(self, pool):
        try:
            value = _read_file(self.paths[pool])
            _require(set(value) == {"identity", "revision", "operations", "starts"} and
                     value["identity"] == self._header(pool) and
                     type(value["revision"]) is int and value["revision"] >= 0 and
                     isinstance(value["operations"], dict) and isinstance(value["starts"], dict),
                     "capacity-coverage-unknown", "invalid store identity, schema or revision")
            for key, count in value["starts"].items():
                parsed = json.loads(key)
                _require(isinstance(parsed, list) and len(parsed) == 4 and all(_token(p) for p in parsed)
                         and type(count) is int and count >= 0,
                         "capacity-coverage-unknown", "malformed persisted slot budget")
            allocation_ids = set()
            expected_starts = {}
            for op, entry in value["operations"].items():
                required = {"receipt", "fingerprint", "kind", "slot"}
                _require(required <= set(entry) <= required | {"launch"} and
                         _token(entry["fingerprint"]) and entry["kind"] in {"start", "resume"},
                         "capacity-coverage-unknown", "malformed operation ledger")
                receipt = CapacityReceipt(**entry["receipt"])
                _require(receipt.operation_id == op and receipt.pool == pool and
                         receipt.route in self.manifest.pools[pool].routes and
                         _lane(receipt.lane) in {_lane(x) for x in self.manifest.pools[pool].lane_limits} and
                         all(_token(x) for x in (receipt.operation_id, receipt.allocation_id,
                             receipt.worker_binding, receipt.admission_ticket, receipt.expected_event_id,
                             receipt.expected_board)) and receipt.allocation_id not in allocation_ids and
                         receipt.uncertainty in {"post", "launch", "release"} and
                         (receipt.outcome != "confirmed" or receipt.verified_event_link is not None),
                         "capacity-coverage-unknown", "malformed or conflicting allocation receipt")
                if "launch" in entry:
                    _require(entry["kind"] == "start" and _valid_launch(entry["launch"], receipt),
                             "capacity-coverage-unknown", "malformed stored launch intent")
                allocation_ids.add(receipt.allocation_id)
                if entry["kind"] == "start" and receipt.outcome != "refused":
                    slot = entry["slot"]
                    _require(slot in value["starts"], "capacity-coverage-unknown", "missing start counter")
                    expected_starts[slot] = expected_starts.get(slot, 0) + 1
            _require({k: v for k, v in value["starts"].items() if v} == expected_starts,
                     "capacity-coverage-unknown", "start counters disagree with durable operations")
            return value
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            if isinstance(exc, CapacityRefusal):
                raise
            raise CapacityRefusal("capacity-coverage-unknown", "cannot read verified capacity file") from exc

    def observe_capacity(self, invocation, pool_ref, board_frontiers):
        """Read-only implementation of the TD-7 named CapacityObservationPort."""
        try:
            self._verify_domain()
            row = self._read(pool_ref)
            pool = self.manifest.pools[pool_ref]
            receipts = tuple(CapacityReceipt(**e["receipt"]) for e in row["operations"].values())
            return CapacityObservation(pool_ref, self.binding.store_ids[pool_ref],
                        self.binding.binding, self.binding.generation, row["revision"], "complete",
                        pool.routes, tuple(pool.lane_limits), board_frontiers, receipts, row["starts"])
        except (CapacityRefusal, KeyError, OSError, TypeError) as exc:
            return CapacityObservation(pool_ref, None, None, None, None, "unavailable",
                                       errors=(str(exc),))

    def _verify_observation(self, snapshot, pool):
        observed = snapshot.capacity.get(pool)
        _require(observed is not None and observed.verified and
                 observed.pool == pool and observed.store_identity == self.binding.store_ids[pool] and
                 observed.coordinator == self.binding.binding and
                 observed.binding_generation == self.binding.generation and
                 set(observed.routes) == set(self.manifest.pools[pool].routes) and
                 set(map(_lane, observed.lanes)) == set(map(_lane, self.manifest.pools[pool].lane_limits)),
                 "custody-coverage-unknown", f"unverified relevant pool {pool}")
        for board, frontier in observed.board_frontiers.items():
            cov = snapshot.coverage.get(board)
            _require(cov is not None and cov.complete and cov.frontier == frontier,
                     "custody-coverage-unknown", "incomplete task-relevant board frontier")
        current = self.observe_capacity(None, pool, observed.board_frontiers)
        _require(current.verified and current.revision == observed.revision and
                 current.receipts == observed.receipts and current.used_starts == observed.used_starts,
                 "stale-admission-plan", "capacity store changed since fresh observation")
        return observed

    def _verify_custody(self, task, snapshot, relevant_pools, *, resume):
        state = snapshot.tasks.get(task)
        _require(snapshot.scope.workspace == self.binding.workspace and state is not None and
                 state.lifecycle == "open" and not state.possible_writer and
                 not any(f.blocking and f.task == task for f in snapshot.findings),
                 "custody-coverage-unknown", "task custody is unresolved or terminal")
        _require((resume and state.holder is not None and state.phase == "resume-waiting") or
                 (not resume and state.holder is None and state.phase in {"unheld", "released"}),
                 "custody-conflict", "task does not have the requested custody state")
        self._verify_relevant_custody(task, snapshot, relevant_pools)

    def _verify_relevant_custody(self, task, snapshot, relevant_pools, *, required_boards=(),
                                 acceptance_marker=None, launch_allocation=None):
        """Shared pool, revision, frontier and intent checks for every custody path."""
        from .dispatch_state import _receipt_matches
        state = snapshot.tasks[task]
        # Historical observed routes/receipts are relevant even when the
        # current card no longer advertises them. A missing historical route
        # is a topology change requiring reconciliation under the old guard.
        historical = {e.data["route"] for e in snapshot.events
                      if e.task == task and e.kind == "reserved" and e.data["binding"] is not None}
        relevant = set(relevant_pools)
        lane = snapshot.scope.owner(task)
        _require(lane is not None, "custody-coverage-unknown", "task operational lane unresolved")
        # Use the card's explicit route set. If no worker binding is declared
        # (chatless-only work), conservatively cover every pool for that lane.
        declared = state.card.fields.get("admission", {}) if state.card else {}
        routes = declared.get("routes", ()) if isinstance(declared, Mapping) else ()
        if not routes:
            relevant.update(p for p, row in self.manifest.pools.items()
                            if lane in {_lane(k) for k in row.lane_limits})
        else:
            _require(isinstance(routes, (tuple, list)) and all(isinstance(r, str) for r in routes),
                     "custody-coverage-unknown", "malformed possible-route binding")
            historical.update(routes)
        for route in historical:
            found = {pool for pool, p in self.manifest.pools.items() if route in p.routes}
            _require(len(found) == 1, "custody-coverage-unknown", "historical route is not covered")
            relevant.update(found)
        for pool, obs in snapshot.capacity.items():
            if any(r.task == task for r in obs.receipts):
                relevant.add(pool)
        _require(relevant <= set(self.paths), "custody-coverage-unknown", "unresolved relevant pool")
        matched_refs = set()
        for pool in sorted(relevant):
            observation = self._verify_observation(snapshot, pool)
            if lane in {_lane(k) for k in self.manifest.pools[pool].lane_limits}:
                _require(set(required_boards) <= set(observation.board_frontiers),
                         "custody-coverage-unknown", "task board absent from relevant pool frontier")
            for receipt in observation.receipts:
                if receipt.task != task or receipt.outcome == "refused":
                    continue
                matches = []
                for event in snapshot.events:
                    if event.task != task or event.kind not in {"reserved", "resume-admitted"}:
                        continue
                    reservation = event if event.kind == "reserved" else next(
                        (e for e in snapshot.events if e.task == task and e.kind == "reserved" and
                         e.attempt == event.attempt), None)
                    if _receipt_matches(receipt, event, reservation, pool, snapshot.scope):
                        matches.append(event)
                _require(len(matches) == 1 and (receipt.uncertainty == "post" or
                         (receipt.uncertainty == "launch" and receipt == launch_allocation)),
                         "custody-conflict", "prior worker allocation intent is unresolved")
                matched_refs.add(matches[0].ref)
        chatless = self._observe_chatless(task, snapshot)
        for intent in chatless:
            _require(intent.resolved, "custody-conflict", "prior chatless intent is unresolved")
        # Forward checks alone cannot detect deletion of the managed link.
        # The task-namespaced reservation marker identifies managed events,
        # not arbitrary externally evidenced historical chatless reservations.
        reservation = state.reservation
        if reservation is not None and reservation.data["binding"] is None:
            marker = "message_id: " + reservation.event_id
            if re.match(r"chatless-[0-9a-f]{64}(?:-|$)", reservation.event_id):
                _require(_chatless_marker(self.binding.workspace, task, marker)
                         and any(i.operation_id == marker and i.resolved
                                 and i.receipt.state == "confirmed" for i in chatless),
                         "custody-coverage-unknown", "managed chatless reservation lacks exact registered receipt")
        for intent in self._observe_releases(task, snapshot):
            _require(intent.resolved, "custody-conflict", "prior release/transfer intent is unresolved")
        for intent in self._observe_acceptances(task, snapshot):
            # Only the acceptance entry point may revalidate its own exact
            # plan. All other custody paths see the unresolved fence.
            _require(intent.resolved or intent.operation_id == acceptance_marker,
                     "custody-conflict", "prior acceptance/closure intent is unresolved")
        return relevant, matched_refs

    def _held_state(self, task, snapshot, holder, attempt, *, transfer):
        from .dispatch_types import ActorKey
        from .dispatch_ports import resolve_actor
        state = snapshot.tasks.get(task)
        _require(snapshot.scope.workspace == self.binding.workspace and state is not None
                 and state.task == task and state.lifecycle in {"open", "removed"}
                 and (state.card is not None) == (state.lifecycle == "open")
                 and (not transfer or state.lifecycle == "open")
                 and state.phase not in {"unheld", "released", "done"},
                 "custody-conflict", "task lifecycle does not permit the held move")
        _require(isinstance(holder, ActorKey) and holder == state.holder and
                 resolve_actor(snapshot.actors, holder.ref, snapshot.scope.project_of(task)) == holder,
                 "holder-mismatch", "expected canonical holder is not current")
        _require(_token(attempt) and state.attempt == attempt,
                 "stale-attempt", "expected attempt is not current")
        reservation = state.reservation
        _require(reservation is not None and reservation.kind == "reserved" and
                 reservation.task == task and reservation.attempt == reservation.event_id == attempt
                 and reservation.workspace == snapshot.identity.workspace
                 and reservation.run == snapshot.identity.run
                 and sum(e == reservation for e in snapshot.events) == 1
                 and resolve_actor(snapshot.actors, reservation.data["holder"],
                                   snapshot.scope.project_of(task)) == holder
                 and resolve_actor(snapshot.actors, reservation.subject,
                                   snapshot.scope.project_of(task)) == holder,
                 "custody-coverage-unknown", "exact retained reservation unavailable")
        _require(not state.possible_writer and
                 not any(f.blocking and f.task == task for f in snapshot.findings),
                 "custody-coverage-unknown", "task custody or possible writer is unresolved")
        return state

    def _held_coverage(self, task, snapshot, state, relevant_pools, board, *,
                       acceptance_marker=None, launch_allocation=None):
        # The retained reservation (and any stop/instruction) may be on
        # a different authoritative board than the release destination.
        events = tuple(e for e in snapshot.events if e.task == task)
        boards = {board.logical_board, *(e.ref.logical_board for e in events)}
        for e in events:
            _require(e.workspace == snapshot.identity.workspace and e.run == snapshot.identity.run
                     and e.evidence.provenance == "verified_original"
                     and sha256(e.evidence.body.encode("utf-8")).hexdigest() == e.evidence.digest,
                     "custody-coverage-unknown", "unverified task event evidence")
        for ref in (state.reservation.ref, state.current_stop, state.instruction, state.admission):
            if ref is not None:
                _require(sum(e.ref == ref and e.attempt == state.attempt for e in events) == 1,
                         "custody-coverage-unknown", "current custody evidence is absent or ambiguous")
        relevant, matched = self._verify_relevant_custody(
            task, snapshot, relevant_pools, required_boards=boards,
            acceptance_marker=acceptance_marker, launch_allocation=launch_allocation)
        if state.reservation.data["binding"] is not None:
            _require(state.reservation.ref in matched and state.allocation_event in matched,
                     "custody-coverage-unknown", "held worker has no exact allocation receipt")
        for pool in relevant:
            boards.update(snapshot.capacity[pool].board_frontiers)
        for name in boards:
            cov = snapshot.coverage.get(name)
            _require(cov is not None and cov.complete and not any(
                         f.blocking and f.board == name and f.task in (None, task)
                         for f in snapshot.findings),
                     "custody-coverage-unknown", "incomplete or disputed custody board frontier")
        return relevant, boards, events

    def _fresh_held(self, task, expected, relevant_pools, *, holder, attempt, board,
                    sender, invocation, ports, transfer, acceptance_marker=None,
                    launch_allocation=None):
        """The same locked fresh state/coverage comparison for held moves."""
        from .dispatch_admission import _config_key
        from .dispatch_ports import DispatchPorts
        from .dispatch_state import read_dispatch
        from .dispatch_types import BoardBinding, ActorBinding
        _require(isinstance(ports, DispatchPorts) and
                 _config_key(ports.manifest) == _config_key(self.manifest)
                 and dict(ports.extra_types) == self.extra_types
                 and isinstance(board, BoardBinding) and isinstance(sender, ActorBinding),
                 "custody-coverage-unknown", "unverified release bindings")
        state = self._held_state(task, expected, holder, attempt, transfer=transfer)
        # Materialize the iterable once so both checks cover the same pools.
        relevant_pools = tuple(relevant_pools)
        pools, names, history = self._held_coverage(
            task, expected, state, relevant_pools, board, acceptance_marker=acceptance_marker,
            launch_allocation=launch_allocation)
        # Fresh authoritative read under the exact TaskRef guard. Capture
        # the trusted bindings once, using them for read and preflight.
        ports = ports.fresh_for(invocation)
        _require(_config_key(ports.manifest) == _config_key(self.manifest)
                 and dict(ports.extra_types) == self.extra_types,
                 "custody-coverage-unknown", "fresh dispatch configuration changed")
        bindings = tuple(ports.read_boards(invocation))
        authority = ports.read_authority(invocation)
        proofs = ports.read_proofs(invocation)
        _require(sum(b.logical_board == board.logical_board for b in bindings) == 1
                 and board in bindings, "custody-coverage-unknown", "release board binding changed")
        current_ports = replace(ports, read_boards=lambda _: bindings,
                                read_authority=lambda _: authority, read_proofs=lambda _: proofs)
        fresh = read_dispatch(invocation, current_ports)
        current = self._held_state(task, fresh, holder, attempt, transfer=transfer)
        new_pools, new_names, new_history = self._held_coverage(
            task, fresh, current, relevant_pools, board, acceptance_marker=acceptance_marker,
            launch_allocation=launch_allocation)
        a, b = expected.identity, fresh.identity
        _require((a.workspace, a.repository, a.run, a.source_sha, a.digests) ==
                 (b.workspace, b.repository, b.run, b.source_sha, b.digests)
                 and current == state and history == new_history
                 and pools == new_pools and names == new_names
                 and all(expected.capacity[p] == fresh.capacity[p] for p in pools)
                 and all((expected.coverage[n].segments, expected.coverage[n].frontier) ==
                         (fresh.coverage[n].segments, fresh.coverage[n].frontier) for n in names),
                 "stale-admission-plan", "held custody, source, store or board frontier changed")

        return current_ports, fresh, current, authority, proofs

    def _verify_held_move(self, task, expected, relevant_pools, *, holder, attempt,
                          payload, spec, body, board, sender, invocation, ports, transfer):
        """Validate against the real held state, then dry-run the existing typed release.

        Never replace the current snapshot with a made-up unheld/open card.
        The prospective event is not a board observation, and the reducer's
        result is only a validation of the declared lifecycle move.
        """
        from ...core.board_codec import parse_message
        from .dispatch_ports import read_wire_payload
        from .dispatch_state import _event, _task_event
        from .dispatch_types import EventEvidence, EventRef, NativeRef
        from .dispatch_events import validate_payload
        from ...outcomes import Refused

        try:
            current_ports, fresh, current, authority, proofs = self._fresh_held(
                task, expected, relevant_pools, holder=holder, attempt=attempt, board=board,
                sender=sender, invocation=invocation, ports=ports, transfer=transfer)
            ports, b = current_ports, fresh.identity

            typed = validate_payload(payload)
            msg = parse_message(body, extra_types=ports.extra_types)
            marker = "message_id: " + typed["event_id"]
            _require(typed["kind"] == "released" and typed["task"] == task
                     and typed["attempt"] == attempt and typed["run"] == fresh.identity.run
                     and typed["event_id"] == release_event_id(self.binding.workspace, typed["run"], task, attempt)
                     and msg.message_id == typed["event_id"] and msg.run == typed["run"]
                     and read_wire_payload(self.manifest.forms, msg, ports.extra_types) == typed
                     and board.run == typed["run"] and sender in fresh.actors
                     and sender.provider_author in board.trusted_authors
                     and msg.from_role == sender.header_role and msg.from_session == sender.header_session
                     and isinstance(spec, SendSpec)
                     and spec.operation_id == spec.record == spec.approval_id == marker
                     and spec.workspace == board.repository.lower()
                     and spec.destination.provider == "github"
                     and spec.destination.target == f"/repos/{board.repository.lower()}/issues/{board.root_issue}/comments"
                     and spec.destination.poster == spec.destination.account == sender.provider_author.lower()
                     and spec.content_digest == content_digest(_json({"body": body}).encode("ascii"))
                     and spec.governing_timezone is None and spec.window is None,
                     "custody-identity", "release evidence does not bind the exact checked event and effect")
            registered = marker in self._operation_ids(task)
            receipt = self._safe_row(marker)
            # Only safe-send's definitive no-effect state permits retrying
            # the very same immutable operation after fresh revalidation.
            # An unsettled or confirmed attempt never authorizes another POST.
            _require(not any(e.event_id == typed["event_id"] for e in fresh.events)
                     and ((not registered and receipt is None)
                          or (registered and receipt is not None
                              and receipt.state == "ready" and receipt.spec == spec)),
                     "custody-conflict", "release operation exists; reconcile rather than send again")
            accepted = {e.ref: e for e in fresh.events}
            aliases = {e.evidence.native: e.ref for e in fresh.events}
            _require(len(accepted) == len(aliases) == len(fresh.events),
                     "custody-coverage-unknown", "ambiguous accepted event identity")
            # No native comment exists before the first POST. The authority
            # and proof ports must verify the exact prospective body digest,
            # event identity, subject, attempt and stop/transfer receipt.
            prospective = EventEvidence(EventRef(board.logical_board, typed["event_id"]),
                NativeRef(board.repository, board.root_issue, 0), b.observed_at,
                sender.provider_author, sha256(body.encode("utf-8")).hexdigest(),
                body, "prospective", msg.reply_to)
            event, scope, _ = _event((board, msg, prospective, typed), b, fresh.scope,
                fresh.actors, authority, invocation, accepted, aliases, set())
            _require(event.actor == sender.key,
                     "custody-identity", "release authority does not bind the sender")
            # Reuse the reader's exact cause, holder, receipt and declared
            # move checks, including removed-row semantics. Discard its
            # prospective result; only a subsequent real read ends custody.
            result, refusal = _task_event(current_ports, current, event, scope,
                fresh.actors, proofs, invocation, accepted, aliases, fresh.scope, fresh.capacity)
            _require(refusal is None and result.phase == "released" and result.holder is None
                     and result.attempt is None and result.lifecycle == current.lifecycle,
                     "custody-conflict", "declared release does not end the exact attempt")
            # Persist the single attempt-scoped link before returning the
            # first-effect capability. A crash here or after POST is discoverable
            # and fences every custody path until the original HB receipt resolves.
            if not registered:
                self._register(task, marker)
        except CapacityRefusal:
            raise
        except Refused as exc:
            raise CapacityRefusal(exc.code, str(exc)) from exc
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            raise CapacityRefusal("custody-coverage-unknown", "cannot verify exact held move") from exc

    def _fresh_acceptance_status(self, task, expected, relevant_pools, *, invocation, ports,
                                 recover_attempt=None):
        """Use the registered reader for recovery, even after terminal projection."""
        from .dispatch_admission import _config_key
        from .dispatch_ports import DispatchPorts, resolve_actor, resolve_sender
        from .dispatch_state import read_dispatch

        try:
            _require(isinstance(ports, DispatchPorts)
                     and _config_key(ports.manifest) == _config_key(self.manifest)
                     and dict(ports.extra_types) == self.extra_types,
                     "custody-coverage-unknown", "unverified acceptance recovery bindings")
            current_ports = ports.fresh_for(invocation)
            _require(_config_key(current_ports.manifest) == _config_key(self.manifest)
                     and dict(current_ports.extra_types) == self.extra_types,
                     "custody-coverage-unknown", "fresh dispatch configuration changed")
            # Capture the exact registered board bindings used by the same
            # fresh reader, not a second board lookup or cached preview.
            if recover_attempt is not None:
                bindings = tuple(current_ports.read_boards(invocation))
                current_ports = replace(current_ports, read_boards=lambda _: bindings)
            fresh = read_dispatch(invocation, current_ports)
            state = fresh.tasks.get(task)
            a, b = expected.identity, fresh.identity
            history = tuple(e for e in fresh.events if e.task == task)
            _require((a.workspace, a.repository, a.run, a.source_sha, a.digests) ==
                     (b.workspace, b.repository, b.run, b.source_sha, b.digests)
                     and state == expected.tasks.get(task)
                     and history == tuple(e for e in expected.events if e.task == task),
                     "stale-admission-plan", "acceptance recovery observation changed")
            intents = self._observe_acceptances(task, fresh)
            if not intents:
                _require(recover_attempt is None, "custody-coverage-unknown",
                         "exact durable acceptance request unavailable")
                return ()
            unresolved = tuple(i for i in intents if not i.resolved)
            chosen = (tuple(i for i in intents if i.record["attempt"] == recover_attempt)
                      if recover_attempt is not None else unresolved)
            _require(len(unresolved) <= 1 and (recover_attempt is None or len(chosen) == 1)
                     and state is not None and not state.possible_writer
                     and not any(f.blocking and f.task == task for f in fresh.findings),
                     "custody-coverage-unknown", "acceptance recovery custody is unresolved")
            # This is observation of the original fence, not authority to
            # begin a new effect; permit only that fence during coverage.
            names = {*(i.record["board"] for i in intents), *(e.ref.logical_board for e in history)}
            pools, matched = self._verify_relevant_custody(
                task, fresh, relevant_pools, required_boards=names,
                acceptance_marker=unresolved[0].operation_id if unresolved else None)
            if state.reservation is not None and state.reservation.data["binding"] is not None:
                _require(state.reservation.ref in matched and state.allocation_event in matched,
                         "custody-coverage-unknown", "acceptance recovery allocation receipt is missing")
            for pool in pools:
                names.update(fresh.capacity[pool].board_frontiers)
            for name in names:
                cov = fresh.coverage.get(name)
                _require(cov is not None and cov.complete and not any(
                         f.blocking and f.board == name and f.task in (None, task)
                         for f in fresh.findings),
                         "custody-coverage-unknown", "acceptance recovery board coverage incomplete")
            _require(all(expected.capacity.get(p) == fresh.capacity[p] for p in pools)
                     and all(expected.coverage.get(n) is not None
                             and expected.coverage[n].complete
                             and (expected.coverage[n].segments, expected.coverage[n].frontier) ==
                                 (fresh.coverage[n].segments, fresh.coverage[n].frontier) for n in names),
                     "stale-admission-plan", "acceptance recovery store or frontier changed")
            if recover_attempt is None:
                return intents
            intent = chosen[0]
            record = intent.record
            _require(record["attempt"] == recover_attempt
                     and intent.operation_id == "message_id: " + acceptance_event_id(
                         self.binding.workspace, fresh.identity.run, task, recover_attempt),
                     "stale-attempt", "recovery does not name the original acceptance attempt")
            body, spec, msg, payload = self._acceptance_request(intent.operation_id, record)
            project = fresh.scope.project_of(task)
            matches = [board for board in bindings if board.logical_board == record["board"]]
            _require(len(matches) == 1, "custody-coverage-unknown",
                     "original acceptance board binding unavailable")
            board = matches[0]
            # Resolve the original sender against current trusted actor
            # bindings. Keep the recipient and reply-to exactly as encoded
            # in the original message, even if current defaults differ.
            senders = [sender for sender in fresh.actors
                       if sender.key.ref == record["request"]["sender"]
                       and sender.provider_author.lower() == spec.destination.poster
                       and resolve_sender(fresh.actors, msg, sender.provider_author,
                                          payload["actor"], project) == sender]
            holder = resolve_actor(fresh.actors, record["holder"], project)
            _require(len(senders) == 1 and holder is not None and holder.ref == record["holder"]
                     and board.run == msg.run
                     and project in (board.scope, *board.allowed_descendants)
                     and senders[0].provider_author in board.trusted_authors
                     and spec.workspace == board.repository.lower()
                     and spec.destination.target ==
                         f"/repos/{board.repository.lower()}/issues/{board.root_issue}/comments",
                     "custody-coverage-unknown", "original acceptance sender or board binding changed")
            return RecoveredAcceptanceRequest(intent, body, spec, payload, msg, board,
                senders[0], holder, tuple(PromotionTarget(**p) for p in record["promotions"]))
        except CapacityRefusal:
            raise
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            raise CapacityRefusal("custody-coverage-unknown", "cannot observe exact acceptance recovery") from exc

    def _retire_acceptance(self, task, expected, relevant_pools, *, holder, attempt,
                           dispatcher, decision_ref, invocation, ports):
        from .dispatch_ports import command_port, DecisionAuthorityPort, PromotionPort, resolve_actor
        from .dispatch_types import utc
        try:
            pools = tuple(relevant_pools)
            request = self._fresh_acceptance_status(
                task, expected, pools, invocation=invocation, ports=ports, recover_attempt=attempt)
            marker = request.intent.operation_id
            previous = _plain(request.intent.record)
            _require(not request.intent.resolved and "retirement" not in previous and
                     not previous["confirmed"] and not previous["closing"] and request.intent.receipt is None,
                     "custody-conflict", "confirmed, unknown-post or retired acceptance cannot be retired")
            current_ports, fresh, current, _, _ = self._fresh_held(
                task, expected, pools, holder=holder, attempt=attempt, board=request.board,
                sender=request.sender, invocation=invocation, ports=ports,
                transfer=False, acceptance_marker=marker)
            _require(current.phase == "proof" and current.card is not None and
                     current.proof is not None and _plain_event_identity(current.proof) == previous["proof"]
                     and current.card.dispatcher == dispatcher and request.holder == holder and
                     current.card.location != "owner-computer" and not current.card.fields.get("owner_held") and
                     not (current.card.gate_owner is not None and
                          current.card.gate_owner.role_ref.rsplit("/", 1)[-1] == "owner"),
                     "authority-mismatch", "retirement requires the exact dispatcher and ordinary held proof")
            relevant, _, _ = self._held_coverage(task, fresh, current, pools, request.board,
                                                 acceptance_marker=marker)
            revisions = {pool: {"store": fresh.capacity[pool].store_identity,
                                "coordinator": fresh.capacity[pool].coordinator,
                                "generation": fresh.capacity[pool].binding_generation,
                                "revision": fresh.capacity[pool].revision} for pool in sorted(relevant)}
            decisions = command_port(current_ports, invocation, "decision_authority", DecisionAuthorityPort)
            promotions = command_port(current_ports, invocation, "promotion", PromotionPort)
            ruling = decisions.lookup(invocation, decision_ref, fresh)
            required = {"id", "kind", "task", "holder", "attempt", "operation_id", "record_digest",
                        "revisions", "decider", "authority_source", "issued_at", "expires_at",
                        "evidence_refs", "revoked", "supersedes"}
            _require(isinstance(ruling, Mapping) and set(ruling) == required and
                     ruling["id"] == decision_ref and ruling["kind"] == "acceptance-retired" and
                     (ruling["task"], ruling["holder"], ruling["attempt"], ruling["operation_id"],
                      ruling["record_digest"]) == (task, holder.ref, attempt, marker, _hash(previous)) and
                     _plain(ruling["revisions"]) == revisions and ruling["revoked"] is False and
                     ruling["supersedes"] is None and _token(ruling["authority_source"]) and
                     utc(ruling["issued_at"]) <= fresh.identity.observed_at < utc(ruling["expires_at"]),
                     "authority-mismatch", "no current recorded retirement decision for exact attempt and revision")
            decider = resolve_actor(fresh.actors, ruling["decider"], fresh.scope.project_of(task))
            _require(decider is not None and decider.ref == ruling["decider"] and
                     current.card.proof_decider == decider and
                     decider.role_ref.rsplit("/", 1)[-1] == "orchestrator" and
                     decisions.authorize(invocation, ruling, fresh, decider) is True,
                     "authority-mismatch", "retirement requires verified current lane orchestrator")
            observations = {}
            event_id = marker.removeprefix("message_id: ")
            for target in request.promotions:
                result = promotions.readback(invocation, target, event_id)
                _require(_promotion_outcome(target, event_id, result) == "no-effect",
                         "custody-conflict", "retirement requires positive no-effect for every selected ref")
                observations[target.repository] = result
            post = promotions.post_no_effect(invocation, request, fresh)
            self._check_no_post(request.spec, post)
            refs = ruling["evidence_refs"]
            _require(isinstance(refs, (list, tuple)) and len(refs) == len(set(refs)) and
                     set(refs) == {r.evidence for r in observations.values()} | {post.evidence} and
                     all(decisions.evidence(invocation, ref, ruling, fresh) is True for ref in refs),
                     "authority-mismatch", "no-effect evidence is not the exact recorded verified comparison")
            # No permission for another first effect or post was issued by
            # this operation. Persist one disposition via the existing CAS.
            _require(self._safe_row(marker) is None, "custody-conflict", "post outcome changed during retirement")
            retired = {**previous, "retirement": {"decision": _plain(ruling),
                         "promotions": {repo: _plain(r) for repo, r in observations.items()},
                         "post": _plain(post)}}
            self._retirement_audit(retired, marker, {t.repository: t for t in request.promotions}, request.spec)
            self._write_acceptance(task, marker, previous, retired)
            return AcceptanceIntent(marker, retired, None, True)
        except CapacityRefusal:
            raise
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            raise CapacityRefusal("custody-coverage-unknown", "cannot verify exact no-effect retirement") from exc

    def _verify_acceptance(self, task, expected, relevant_pools, *, holder, attempt,
                           payload, spec, body, board, sender, invocation, ports,
                           promotions, readback, promote, close):
        from ...core.board_codec import format_message, parse_message
        from .dispatch_events import validate_payload
        from .dispatch_ports import read_wire_payload, resolve_actor
        from .dispatch_state import _event, _task_event
        from .dispatch_types import EventEvidence, EventRef, NativeRef
        from ...outcomes import Refused

        try:
            event_id = acceptance_event_id(self.binding.workspace, expected.identity.run, task, attempt)
            marker = "message_id: " + event_id
            current_ports, fresh, current, authority, proofs = self._fresh_held(
                task, expected, relevant_pools, holder=holder, attempt=attempt, board=board,
                sender=sender, invocation=invocation, ports=ports, transfer=False,
                acceptance_marker=marker)
            proof = current.proof
            _require(current.lifecycle == "open" and current.phase == "proof"
                     and proof is not None and proof.ref == current.current_stop
                     and proof.actor == holder and proof.attempt == attempt
                     and sum(e == proof for e in fresh.events) == 1,
                     "custody-conflict", "acceptance requires the exact current held proof")

            targets = tuple(promotions)
            _require(bool(targets) and all(isinstance(p, PromotionTarget) for p in targets)
                     and callable(readback) and type(close) is bool
                     and not (close and promote is not None),
                     "custody-identity", "exact promotion plan and readback required")
            by_repo = {p.repository: p for p in targets}
            proof_repos = {p["repository"].lower() for p in proof.data["repositories"]}
            admission = current.card.fields.get("admission", {})
            required = admission.get("repositories", ()) if isinstance(admission, Mapping) else ()
            _require(len(by_repo) == len(targets) and set(by_repo) == proof_repos
                     and (not required or set(by_repo) == {r.lower() for r in required})
                     and (promote is None or promote in by_repo),
                     "custody-identity", "promotion must cover exactly the held proof's required repositories")
            primary = current.reservation.data["repository"].lower()
            _require(primary in by_repo, "custody-identity", "primary repository has no selected head")

            typed = validate_payload(payload)
            msg = parse_message(body, extra_types=current_ports.extra_types)
            data = typed["data"]
            _require(typed["kind"] == "merged" and typed["task"] == task
                     and typed["attempt"] == attempt and typed["run"] == fresh.identity.run
                     and typed["event_id"] == event_id and msg.message_id == event_id
                     and msg.run == typed["run"]
                     and read_wire_payload(self.manifest.forms, msg, current_ports.extra_types) == typed
                     # HB's checked preparation serializes a canonical header.
                     # Its original message body is retained without rerendering.
                     and format_message(msg, extra_types=current_ports.extra_types) == body
                     and data["head"] == by_repo[primary].head
                     and resolve_actor(fresh.actors, typed["subject"], fresh.scope.project_of(task)) == holder
                     and board.run == typed["run"] and sender in fresh.actors
                     and sender.provider_author in board.trusted_authors
                     and msg.from_role == sender.header_role and msg.from_session == sender.header_session
                     and isinstance(spec, SendSpec)
                     and spec.operation_id == spec.record == spec.approval_id == marker
                     and spec.workspace == board.repository.lower()
                     and spec.destination.provider == "github"
                     and spec.destination.target == f"/repos/{board.repository.lower()}/issues/{board.root_issue}/comments"
                     and spec.destination.poster == spec.destination.account == sender.provider_author.lower()
                     and spec.content_digest == content_digest(_json({"body": body}).encode("ascii"))
                     and spec.governing_timezone is None and spec.window is None,
                     "custody-identity", "acceptance does not bind the exact checked MERGED effect")
            selected = {p.repository: (p.branch, p.head) for p in targets}
            listed = data.get("repositories")
            _require((listed is None and len(selected) == 1) or
                     (listed is not None and
                      {p["repository"].lower(): (p["branch"], p["head"]) for p in listed} == selected),
                     "custody-identity", "MERGED repository heads differ from selected promotion plan")

            accepted = {e.ref: e for e in fresh.events}
            aliases = {e.evidence.native: e.ref for e in fresh.events}
            _require(len(accepted) == len(aliases) == len(fresh.events)
                     and not any(e.event_id == event_id for e in fresh.events),
                     "custody-conflict", "acceptance event already exists or history is ambiguous")
            # Verify authority and exact typed causes before any promotion.
            # The terminal-closure proof rule runs only at closure, after
            # all exact promotion readbacks have been confirmed.
            prospective = EventEvidence(EventRef(board.logical_board, event_id),
                NativeRef(board.repository, board.root_issue, 0), fresh.identity.observed_at,
                sender.provider_author, sha256(body.encode("utf-8")).hexdigest(),
                body, "prospective", msg.reply_to)
            event, scope, _ = _event((board, msg, prospective, typed), fresh.identity, fresh.scope,
                fresh.actors, authority, invocation, accepted, aliases, set())
            _require(event.actor == sender.key and proof.ref in event.causes,
                     "custody-identity", "acceptance must bind the current proof and exact sender")
            request = {"body": body, "spec": _plain(spec), "sender": sender.key.ref}
            immutable = {"workspace": self.binding.workspace, "run": fresh.identity.run,
                         "task": task, "attempt": attempt, "holder": holder.ref,
                         "reservation": _plain_event_identity(current.reservation),
                         "proof": _plain_event_identity(proof), "board": board.logical_board,
                         "spec_digest": spec.binding_digest, "body_digest": prospective.digest,
                         "request": request, "request_digest": _hash(request),
                         "closure_ref": data["verified_closure_receipt"],
                         "promotions": [_plain(p) for p in sorted(targets, key=lambda p: p.repository)]}
            existing = next((i for i in self._observe_acceptances(task, fresh)
                             if i.operation_id == marker), None)
            previous = _plain(existing.record) if existing else None
            receipt = existing.receipt if existing else self._safe_row(marker)
            if previous is None:
                _require(receipt is None, "custody-coverage-unknown", "unindexed MERGED receipt")
                record = {**immutable, "started": [], "confirmed": {}, "closing": False}
            else:
                _require("retirement" not in previous, "custody-conflict",
                         "retired acceptance cannot authorize another effect")
                _require(all(previous[k] == v for k, v in immutable.items()),
                         "custody-conflict", "acceptance already binds a different proof, ref plan or closure")
                # Once the closure was authorized, only exact safe-send
                # no-effect evidence permits a new first application.
                _require(not previous["closing"] or
                         (close and receipt is not None and receipt.state == "ready" and receipt.spec == spec),
                         "custody-conflict", "closure intent exists; reconcile the original MERGED effect")
                record = {**previous, "started": list(previous["started"]),
                          "confirmed": dict(previous["confirmed"])}

            # Read back every selected ref under the same guard. The
            # registered workspace effect owns the actual expected-head
            # preflight and reconciliation; neither a string head nor a
            # missing result can stand in for its exact typed confirmation.
            outcomes = {}
            for repo, target in sorted(by_repo.items()):
                try:
                    observation = readback(invocation, target, event_id)
                except (OSError, ValueError, TypeError, AttributeError):
                    observation = None  # failed lookup is unknown, never no-effect
                outcome = _promotion_outcome(target, event_id, observation)
                outcomes[repo] = outcome
                _require(repo not in record["confirmed"] or outcome == "confirmed",
                         "custody-conflict", "previously confirmed promotion is not currently verified")
                if outcome == "confirmed" and repo not in record["confirmed"]:
                    record["confirmed"][repo] = _plain(observation)

            # Keep exact partial progress even if a subsequent promotion
            # or closure gate refuses. This write grants no new permission.
            if previous is not None and record != previous:
                self._write_acceptance(task, marker, previous, record)
                previous = _plain(record)
            # Do not authorize another first effect while any result is unknown.
            if any(v is None for v in outcomes.values()):
                raise CapacityRefusal("custody-conflict", "promotion outcome is unresolved")
            selected_effect = None
            closure_to_post = False
            if close:
                _require(set(record["confirmed"]) == set(by_repo),
                         "custody-conflict", "not all selected promotions are confirmed")
                result, refusal = _task_event(current_ports, current, event, scope,
                    fresh.actors, proofs, invocation, accepted, aliases, fresh.scope, fresh.capacity)
                _require(refusal is None and result.phase == "done" and result.lifecycle == "done"
                         and result.holder is None and result.attempt is None
                         and result.terminal_evidence == immutable["closure_ref"],
                         "custody-conflict", "registered closure does not end this exact proof attempt")
                record["closing"] = True
                closure_to_post = True
            elif promote is not None and outcomes[promote] == "no-effect":
                selected_effect = by_repo[promote]
                if promote not in record["started"]:
                    record["started"].append(promote)
                    record["started"].sort()

            # Persist before returning any first-effect permission, in the
            # same transaction as the canonical TaskRef link. A crash even
            # before applying the effect therefore keeps custody fenced.
            if previous is None or record != previous:
                self._write_acceptance(task, marker, previous, record)
            return AcceptanceIntent(marker, record, receipt, False, selected_effect, closure_to_post)
        except CapacityRefusal:
            raise
        except Refused as exc:
            raise CapacityRefusal(exc.code, str(exc)) from exc
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            raise CapacityRefusal("custody-coverage-unknown", "cannot verify exact held acceptance") from exc

    def _launch_intent(self, guard, receipt, expected, *, holder, board, sender, invocation, ports,
                       request_digest, launch_ref, confirm):
        """Record or reconcile the original start allocation under its custody guard."""
        from .dispatch_admission import _admission_fingerprint, _start_choice, card_admission
        from .dispatch_holders import route_admits_start
        from .dispatch_state import _receipt_matches

        _require(isinstance(receipt, CapacityReceipt) and receipt.outcome == "confirmed"
                 and receipt.uncertainty in {"post", "launch"}
                 and receipt.attempt == receipt.expected_event_id
                 and _digest(request_digest) and _launch_ref(launch_ref),
                 "launch-binding-unresolved", "confirmed initial allocation and exact launch identity required")
        task, pool = receipt.task, receipt.pool
        with self.pool_lock(guard, pool, task):
            row = self._read(pool)
            entry = row["operations"].get(receipt.operation_id)
            _require(entry is not None and entry["kind"] == "start"
                     and CapacityReceipt(**entry["receipt"]) == receipt,
                     "stale-admission-plan", "confirmed allocation receipt changed")
            previous = entry.get("launch")
            _require(receipt.uncertainty == "post" or previous is not None,
                     "custody-conflict", "original launch intent is unavailable")
            _require(not confirm or previous is not None,
                     "custody-conflict", "no original launch intent to confirm")
            _, fresh, state, _, _ = self._fresh_held(
                task, expected, (pool,), holder=holder, attempt=receipt.attempt, board=board,
                sender=sender, invocation=invocation, ports=ports, transfer=False,
                launch_allocation=receipt if previous is not None else None)
            reservation = state.reservation
            _require(state.lifecycle == "open" and not state.card.progress_closed
                     and state.card.gate_owner is None and sender in fresh.actors
                     and sender.key == state.card.dispatcher == reservation.actor
                     and state.allocation_event == reservation.ref
                     and reservation.ref.logical_board == board.logical_board
                     and _receipt_matches(receipt, reservation, reservation, pool, fresh.scope),
                     "launch-binding-unresolved", "reservation is not the current confirmed worker allocation")
            facts = card_admission(state.card, self.manifest)
            route = self.manifest.routes[receipt.route]
            repository = reservation.data["repository"]
            _require(facts.project_active and facts.board == board.logical_board
                     and facts.route == receipt.route and facts.worker_binding == receipt.worker_binding
                     and repository == facts.repositories[0]
                     and reservation.data["base"] == facts.bases[repository],
                     "launch-binding-unresolved", "card launch binding differs from the original reservation")
            choice = _start_choice(state, facts, holder, receipt.lane, pool, self.manifest)
            original = replace(receipt, outcome="unknown", verified_event_link=None, uncertainty="post")
            _require(entry["fingerprint"] == _admission_fingerprint(
                         self.binding.workspace, fresh.identity.run, choice, original, entry["slot"],
                         self.manifest, state.card),
                     "stale-admission-plan", "card or bindings changed since the original admission")
            binding = _hash({
                "workspace": fresh.identity.workspace, "run": fresh.identity.run,
                "project": fresh.scope.project_of(task), "task": task, "attempt": receipt.attempt,
                "allocation": receipt.allocation_id, "reservation": reservation.evidence.digest,
                "source": fresh.identity.source_sha, "card": state.card.card_digest,
                "card_source": state.card.source_digest, "holder": holder.ref,
                "worker_binding": receipt.worker_binding,
                "host": route.host, "route": self.binding.route_ids[receipt.route],
                "account": self.binding.account_ids[route.account],
                "work": facts.work, "bases": facts.bases,
            })
            intent = {"request": request_digest, "binding": binding,
                      "launch_ref": launch_ref, "started": None}
            if previous is not None:
                _require(previous == {**intent, "started": previous["started"]},
                         "operation-collision", "immutable launch request changed")
                if not confirm:
                    return False
            if confirm:
                matches = [event for event in fresh.events
                           if event.ref == state.started and event.kind == "started"
                           and event.task == task and event.attempt == receipt.attempt
                           and event.causes == (reservation.ref,)
                           and event.ref.logical_board == board.logical_board
                           and event.data["launch_receipt"] == launch_ref]
                _require(state.phase == "active" and len(matches) == 1,
                         "launch-unconfirmed", "await exact authoritative STARTED for the original intent")
                started = matches[0]
                intent["started"] = {"event_id": started.event_id, "digest": started.evidence.digest}
                if previous["started"] is not None:
                    _require(previous == intent,
                             "operation-collision", "verified STARTED differs from the settled launch")
                    return False
                uncertainty = "post"
            else:
                _require(state.phase == "unstarted" and state.started is None
                         and route_admits_start(route, fresh.identity.observed_at),
                         "custody-conflict", "reservation cannot take a first launch intent")
                uncertainty = "launch"
            entry["launch"] = intent
            entry["receipt"] = _plain(replace(receipt, uncertainty=uncertainty))
            row["revision"] += 1
            _publish(self.paths[pool], row)
            return True

    def operation(self, guard, pool, task, operation_id):
        guard.check(task)
        _require(guard._store is self and pool in guard._pools,
                 "custody-guard-unavailable", "foreign guard or pool lock not held")
        return self._read(pool)["operations"].get(operation_id)

    def _persist(self, guard, pool, receipt, *, fingerprint, kind, slot, revision):
        """Caller holds TaskRef then pool lock; persist before first HB effect."""
        guard.check(receipt.task)
        _require(guard._store is self and receipt.pool == pool and pool in guard._pools,
                 "custody-guard-unavailable", "foreign receipt or pool lock not held")
        row = self._read(pool)
        _require(row["revision"] == revision, "stale-admission-plan", "capacity revision changed")
        _require(receipt.operation_id not in row["operations"] and all(
                 e["receipt"]["allocation_id"] != receipt.allocation_id for e in row["operations"].values()),
                 "operation-collision", "allocation or operation identity already exists")
        row["operations"][receipt.operation_id] = {"receipt": _plain(receipt), "fingerprint": fingerprint,
                                                  "kind": kind, "slot": slot}
        if kind == "start":
            row["starts"][slot] = row["starts"].get(slot, 0) + 1
        row["revision"] += 1
        _publish(self.paths[pool], row)

    def _settle(self, guard, receipt, outcome, link=None):
        guard.check(receipt.task)
        _require(guard._store is self and receipt.pool in guard._pools,
                 "custody-guard-unavailable", "foreign guard or pool lock not held")
        row = self._read(receipt.pool)
        entry = row["operations"].get(receipt.operation_id)
        _require(entry is not None and CapacityReceipt(**entry["receipt"]) == receipt,
                 "stale-admission-plan", "receipt changed")
        if receipt.outcome == outcome and receipt.verified_event_link == link:
            return receipt
        _require(receipt.outcome != "refused" and
                 (receipt.outcome != "confirmed" or outcome == "confirmed"),
                 "custody-conflict", "cannot reverse settled receipt")
        updated = replace(receipt, outcome=outcome, verified_event_link=link)
        entry["receipt"] = _plain(updated)
        if outcome == "refused" and entry["kind"] == "start":
            row["starts"][entry["slot"]] -= 1
        row["revision"] += 1
        _publish(self.paths[receipt.pool], row)
        return updated

    def reconcile(self, guard, receipt, snapshot):
        """Exact typed event-link reconciliation; no send and no dropped receipt."""
        from .dispatch_state import _receipt_matches
        guard.check(receipt.task)
        matches = []
        for event in snapshot.events:
            if event.task != receipt.task or event.kind not in {"reserved", "resume-admitted"}:
                continue
            reservation = event if event.kind == "reserved" else next(
                (e for e in snapshot.events if e.task == receipt.task and e.kind == "reserved" and
                 e.attempt == event.attempt), None)
            if _receipt_matches(receipt, event, reservation, receipt.pool, snapshot.scope):
                matches.append(event)
        _require(snapshot.scope.workspace == self.binding.workspace and
                 len(matches) == 1 and receipt.uncertainty == "post",
                 "custody-conflict", "no exact event-link evidence")
        event = matches[0]
        cov = snapshot.coverage.get(event.ref.logical_board)
        _require(cov is not None and cov.complete and event.workspace == snapshot.identity.workspace
                 and event.run == snapshot.identity.run and
                 not any(f.blocking and (f.task == receipt.task or f.board == event.ref.logical_board)
                         for f in snapshot.findings),
                 "custody-coverage-unknown", "event is not covered by an authoritative frontier")
        link = {"operation_id": receipt.operation_id, "allocation_id": receipt.allocation_id,
                "event_id": event.event_id, "attempt": event.attempt, "logical_board": event.ref.logical_board}
        with self.pool_lock(guard, receipt.pool, receipt.task):
            self._verify_observation(snapshot, receipt.pool)
            return self._settle(guard, receipt, "confirmed", link)

    def definite_no_effect(self, guard, receipt, expected_spec):
        """Only HB safe-send's exact durable ready state can release a fence."""
        _require(isinstance(expected_spec, SendSpec) and
                 expected_spec.operation_id == "message_id: " + receipt.expected_event_id,
                 "custody-identity", "wrong expected safe-send identity")
        row = self._safe_row(expected_spec.operation_id)
        _require(row is not None and row.spec == expected_spec and row.state == "ready",
                 "custody-conflict", "no definitive no-effect receipt")
        return self._settle(guard, receipt, "refused")


def _register_promotion_reader() -> None:
    """Hand the promotion-readback validator to :mod:`otto.effects` at import.

    §2 forbids ``engine`` from importing ``packs``, so ``effects`` binds a MERGED
    citation through the seam instead of importing this module.
    """
    from ...effects import register_promotion_outcome
    register_promotion_outcome(_promotion_outcome)


_register_promotion_reader()
