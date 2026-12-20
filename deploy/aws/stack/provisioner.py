"""Stack provisioning and teardown for the AWS worker environment (AW-4).

The card is ``dev/projects/aws-worker-environment/tasks.md`` row AW-4 and the
checklist is ``dev/releases/managed-workers/aws.md``. This module reconciles the
AW-1 deployment manifest against an injected provider and guarantees the
checklist's removal rules offline:

- **apply twice**: a second apply reconciles by stable identity and creates
  nothing new (``plan_fingerprint`` binds the pass to one plan);
- **partial apply**: a failed or lost create leaves the resource *owed*, and a
  later pass creates only what is missing — shared resources are never touched;
- **teardown preserves**: only owned, ``delete_on_teardown``, non
  ``persist_at_zero`` resources are removed; shared network/storage and
  retained evidence survive, and a foreign deployment's resources are
  itemised, not deleted;
- **coordinator-free expiry**: :class:`ExpiryHandler` acts on the retained
  state file alone (deadline, inventory) with no manifest and no coordinator,
  so an independent scheduled job can still remove an expired deployment;
- **one winner**: apply, teardown and expiry serialize on an exclusive
  ``flock`` + in-process lock, so a concurrent teardown cannot double-delete.

``MODE == "offline"``: standard library only; the provisioner makes no AWS
call of its own and reads no credential. A live deployment injects the real
provider through the same three-call transport.
"""

from __future__ import annotations

import argparse
import fcntl
import importlib.util
import json
import math
import os
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence, Tuple

# ``python3 -m deploy.aws.stack.provisioner`` sets ``__package__``; the
# documented direct invocation ``python3 deploy/aws/stack/provisioner.py``
# leaves it empty, so bind the enclosing package before the relative imports.
if __package__ in (None, ""):  # pragma: no cover - direct script execution
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "stack"

from .errors import ForeignResource, PlanRefused, StackError, UnknownDeployment
from .model import (
    OWNED,
    SHARED,
    ApplyResult,
    Resource,
    StackState,
    TeardownReport,
    reject_duplicate_ids,
)

MODE = "offline"

# One reentrant guard per state file, so two threads in one process serialize
# in memory while the ``flock`` serializes separate processes.
_GUARDS: dict[str, threading.RLock] = {}
_GUARDS_LOCK = threading.Lock()

# Per-thread set of locks already held, so a nested acquisition on one thread
# is a no-op instead of a second ``flock`` that would deadlock against itself.
_LOCAL = threading.local()


def _load_preview() -> Any:
    """Load the AW-1 planner (``deploy/aws/plan/preview.py``) by location."""

    name = "otto_aws_plan_preview"
    if name in sys.modules:
        return sys.modules[name]
    path = Path(__file__).resolve().parents[1] / "plan" / "preview.py"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:  # pragma: no cover - defensive
        raise StackError(f"cannot load the AW-1 planner at {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


preview = _load_preview()


def _canonical(state_path: str | os.PathLike[str]) -> Path:
    """The one true path for a state file.

    ``realpath`` makes two spellings of one file — for example through a
    symlinked directory — share a single lock, so they cannot both win a
    mutation and never deadlock on two descriptors.
    """

    return Path(os.path.realpath(os.fspath(state_path)))


def _guard_for(lock_path: Path) -> threading.RLock:
    key = str(lock_path)
    with _GUARDS_LOCK:
        guard = _GUARDS.get(key)
        if guard is None:
            guard = threading.RLock()
            _GUARDS[key] = guard
        return guard


def _held_locks() -> dict[str, int]:
    """The locks this thread already holds, keyed by canonical lock path."""

    held = getattr(_LOCAL, "locks", None)
    if held is None:
        held = {}
        _LOCAL.locks = held
    return held


@contextmanager
def _exclusive(state_path: str | os.PathLike[str]):
    """Serialize a stack mutation across threads and processes.

    Re-entering the same lock on one thread is a no-op: the outer acquisition
    already holds the ``flock``, and a second ``flock`` on a new descriptor
    would block forever. The in-process ``RLock`` serializes separate threads
    and the on-disk ``flock`` serializes separate processes.
    """

    path = _canonical(state_path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock_path = path.with_name(path.name + ".lock")
    held = _held_locks()
    if str(lock_path) in held:
        yield
        return
    with _guard_for(lock_path):
        with open(lock_path, "a+", encoding="utf-8") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            held[str(lock_path)] = 1
            try:
                yield
            finally:
                held.pop(str(lock_path), None)
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def read_state(state_path: str | os.PathLike[str]) -> StackState | None:
    """Read the retained stack state, or ``None`` when there is none.

    A present but unreadable file is a refusal, never a silent "no state": an
    empty or truncated state must not let a teardown skip its identity check.
    """

    path = _canonical(state_path)
    if not path.exists():
        return None
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise StackError(f"malformed stack state at {path}: {exc}") from exc
    if not text.strip():
        raise StackError(f"malformed stack state at {path}: empty file")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise StackError(f"malformed stack state at {path}: {exc}") from exc
    return StackState.from_dict(data)


def write_state(state_path: str | os.PathLike[str], state: StackState) -> None:
    """Persist ``state`` atomically, readable only by its owner.

    Each write uses its own temporary file, so concurrent writers never race on
    one shared name, and ``fsync`` plus ``os.replace`` make the swap atomic.
    """

    if not isinstance(state.deployment_id, str) or not state.deployment_id.strip():
        raise StackError(
            "refusing to write stack state with a blank deployment_id: "
            f"{state.deployment_id!r}")

    path = _canonical(state_path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        payload = json.dumps(
            state.to_dict(), indent=2, sort_keys=True, allow_nan=False
        ) + "\n"
    except ValueError as exc:
        raise StackError(f"refusing to write malformed stack state: {exc}") from exc
    descriptor, temporary = tempfile.mkstemp(
        dir=str(path.parent), prefix=path.name + ".", suffix=".tmp"
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            os.chmod(temporary, 0o600)
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def _shared_ids(resources: Sequence[Resource]) -> frozenset[str]:
    """The ids of resources the plan marks shared, whatever their provider owner.

    A shared resource is referenced, never owned: it may legitimately carry
    another deployment's ``deployment_id`` or none at all.
    """

    return frozenset(r.id for r in resources if r.ownership == SHARED)


def _moment(value: Any, *, source: str) -> float:
    """A finite numeric instant, or a refusal — never a silent ``NaN`` compare.

    ``float("nan") < expires_at`` is ``False``, so an unvalidated ``now`` would
    bypass the deadline guard and tear a live stack down early.
    """

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise StackError(f"malformed {source}: {value!r}")
    try:
        moment = float(value)
    except (OverflowError, ValueError) as exc:
        raise StackError(f"malformed {source}: {value!r}") from exc
    if not math.isfinite(moment):
        raise StackError(f"malformed {source}: {value!r}")
    return moment


def _unlisted_owned(
    own: Mapping[str, Mapping[str, Any]], known_ids: set[str]
) -> Tuple[Resource, ...]:
    """Owned provider rows this deployment holds but the plan does not list.

    They are surfaced, never dropped, so an interrupted or superseded apply can
    never masquerade as a clean removal.
    """

    return tuple(
        Resource(
            id=resource_id,
            kind=str(own[resource_id].get("kind") or ""),
            ownership=OWNED,
        )
        for resource_id in sorted(own)
        if resource_id not in known_ids
    )


def _partition_rows(
    rows: Sequence[Mapping[str, Any]],
    deployment_id: str,
    shared_ids: frozenset[str] = frozenset(),
) -> tuple[
    dict[str, Mapping[str, Any]],
    dict[str, Mapping[str, Any]],
    dict[str, Mapping[str, Any]],
]:
    """Split provider rows into this deployment's, shared and foreign rows.

    The provider identifies a resource by ``id`` and ``deployment_id``; a
    ``shared`` resource is referenced by many deployments and so belongs to
    none, while any other resource tagged with another ``deployment_id`` is
    foreign and must never be removed here.
    """

    own: dict[str, Mapping[str, Any]] = {}
    shared: dict[str, Mapping[str, Any]] = {}
    foreign: dict[str, Mapping[str, Any]] = {}
    for row in rows:
        resource_id = str(row.get("id"))
        if resource_id in shared_ids:
            shared[resource_id] = row
        elif str(row.get("deployment_id")) == deployment_id:
            own[resource_id] = row
        else:
            foreign[resource_id] = row
    return own, shared, foreign


class StackProvisioner:
    """Reconcile an AW-1 manifest against one injected provider transport."""

    def __init__(
        self,
        transport: Any,
        state_path: str | os.PathLike[str],
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.transport = transport
        self.state_path = Path(state_path)
        self._clock = clock

    # -- planning ----------------------------------------------------------
    def plan(self, manifest: Mapping[str, Any]) -> dict[str, Any]:
        """Validate ``manifest`` and return the AW-1 preview, or refuse."""

        findings = preview.validate(manifest)
        rejections = [f for f in findings if f.severity == "reject"]
        deployment_id = manifest.get("deployment_id") if isinstance(manifest, Mapping) else None
        if (not isinstance(deployment_id, str) or not deployment_id.strip()) \
                and not any(f.field == "deployment_id" for f in rejections):
            # A blank or non-string identity collapses to "" downstream, which
            # would hijack unowned provider rows and write a state file that
            # ``read_state`` refuses to load. Refuse it with the planner's code.
            rejections.append(preview.Finding(
                "manifest.missing_field", "deployment_id",
                "deployment_id must be a non-empty string"))
        if rejections:
            summary = "; ".join(f"{f.code} ({f.field})" for f in rejections)
            raise PlanRefused(
                f"deployment manifest rejected: {summary}",
                codes=sorted({f.code for f in rejections}),
            )
        return preview.build_preview(manifest)

    def _desired(self, manifest: Mapping[str, Any]) -> Tuple[Resource, ...]:
        entries = manifest.get("resources") or ()
        desired = tuple(Resource.from_manifest(entry) for entry in entries)
        reject_duplicate_ids(desired, source="deployment manifest")
        return desired

    def _deadline(self, manifest: Mapping[str, Any]) -> float:
        lifetime = manifest.get("lifetime") or {}
        started = _moment(self._clock(), source="clock")
        return started + int(lifetime.get("max_seconds") or 0)

    def _state_from_manifest(
        self,
        manifest: Mapping[str, Any],
        pv: Mapping[str, Any],
        present: Sequence[str],
        expires_at: float,
    ) -> StackState:
        return StackState(
            deployment_id=str(pv["deployment_id"]),
            fingerprint=str(pv["plan_fingerprint"]),
            expires_at=float(expires_at),
            expiry_handler=str(pv["lifetime"]["expiry_handler"]),
            resources=self._desired(manifest),
            present=tuple(sorted(present)),
        )

    # -- operations --------------------------------------------------------
    def apply(self, manifest: Mapping[str, Any]) -> ApplyResult:
        """Create every missing owned resource; reconcile by stable id.

        A first apply sets the deployment deadline; a later apply of the same
        plan preserves the deadline already recorded, so a retry never extends
        the lifetime. State is written before the first create, so an apply
        interrupted by a provider fault is still discoverable by the expiry
        handler instead of leaking an unrecorded resource.
        """

        pv = self.plan(manifest)
        deployment_id = str(pv["deployment_id"])
        fingerprint = str(pv["plan_fingerprint"])
        with _exclusive(self.state_path):
            prior = read_state(self.state_path)
            if prior is not None and (
                prior.deployment_id != deployment_id or prior.fingerprint != fingerprint
            ):
                raise ForeignResource(
                    "retained stack state belongs to a different deployment",
                    retained=prior.deployment_id,
                    offered=deployment_id,
                )
            desired = self._desired(manifest)
            shared_ids = _shared_ids(desired)
            own, shared_rows, foreign_rows = _partition_rows(
                self.transport.list(), deployment_id, shared_ids
            )
            # A shared resource belongs to no single deployment, so a row under
            # another owner is legitimate; only an *owned* id another deployment
            # holds is a hijack.
            hijacked = sorted(
                r.id for r in desired if r.ownership == OWNED and r.id in foreign_rows
            )
            if hijacked:
                raise ForeignResource(
                    "resource id is owned by another deployment",
                    resources=hijacked,
                    deployment_id=deployment_id,
                )
            present = set(own) | set(shared_rows)
            deadline = prior.expires_at if prior is not None else self._deadline(manifest)
            write_state(
                self.state_path,
                self._state_from_manifest(manifest, pv, present, deadline),
            )
            reused: list[str] = []
            attempted: list[str] = []
            for resource in desired:
                if resource.ownership != OWNED:
                    continue
                if resource.id in present:
                    reused.append(resource.id)
                    continue
                attempted.append(resource.id)
                try:
                    self.transport.create(resource, deployment_id)
                except StackError:
                    pass
            # Reconcile: a create whose reply was lost is present and must not
            # be launched again; only an absent resource stays owed.
            own, shared_rows, foreign_rows = _partition_rows(
                self.transport.list(), deployment_id, shared_ids
            )
            present = set(own) | set(shared_rows)
            created = [rid for rid in attempted if rid in present]
            failed = [rid for rid in attempted if rid not in present]
            manifest_ids = {resource.id for resource in desired}
            remaining = [
                resource.id
                for resource in desired
                if resource.ownership == OWNED and resource.id not in present
            ]
            foreign = sorted(set(foreign_rows) | (present - manifest_ids))
            write_state(
                self.state_path,
                self._state_from_manifest(manifest, pv, present, deadline),
            )
            return ApplyResult(
                deployment_id=deployment_id,
                fingerprint=fingerprint,
                created=tuple(created),
                reused=tuple(reused),
                failed=tuple(failed),
                remaining=tuple(remaining),
                foreign=tuple(foreign),
                present=tuple(sorted(present)),
            )

    def teardown(
        self,
        manifest: Mapping[str, Any],
        actor: str = "operator",
        reason: str = "teardown",
    ) -> TeardownReport:
        """Remove this deployment's ephemeral resources, preserving the rest.

        Teardown acts only on resources this deployment owns and refuses unless
        the retained state matches the offered plan, so it can never be pointed
        at another deployment's infrastructure or run without a record of what
        it created.
        """

        pv = self.plan(manifest)
        deployment_id = str(pv["deployment_id"])
        fingerprint = str(pv["plan_fingerprint"])
        with _exclusive(self.state_path):
            state = read_state(self.state_path)
            if state is None:
                raise UnknownDeployment(f"no retained stack state at {self.state_path}")
            if state.deployment_id != deployment_id or state.fingerprint != fingerprint:
                raise ForeignResource(
                    "retained stack state belongs to a different deployment",
                    retained=state.deployment_id,
                    offered=deployment_id,
                )
            desired = self._desired(manifest)
            shared_ids = _shared_ids(desired)
            manifest_ids = {resource.id for resource in desired}
            own, _shared, _foreign = _partition_rows(
                self.transport.list(), deployment_id, shared_ids
            )
            deleted: list[str] = []
            for resource in desired:
                if not resource.ephemeral or resource.id not in own:
                    continue
                try:
                    self.transport.delete(resource.id)
                    deleted.append(resource.id)
                except StackError:
                    continue
            own, shared_rows, foreign_rows = _partition_rows(
                self.transport.list(), deployment_id, shared_ids
            )
            present = set(own) | set(shared_rows)
            unlisted = _unlisted_owned(own, manifest_ids)
            remaining = tuple(r for r in desired if r.id in present) + unlisted
            owned_running = tuple(r.id for r in remaining if r.ephemeral) + tuple(
                r.id for r in unlisted
            )
            write_state(self.state_path, replace(state, present=tuple(sorted(present))))
            return TeardownReport(
                deployment_id=deployment_id,
                actor=actor,
                deleted=tuple(deleted),
                preserved_shared=tuple(
                    r.id for r in desired if r.ownership == SHARED and r.id in present
                ),
                preserved_persistent=tuple(
                    r.id
                    for r in desired
                    if r.ownership == OWNED and r.persist_at_zero and r.id in present
                ),
                remaining=remaining,
                foreign=tuple(sorted(foreign_rows)),
                owned_running=owned_running,
                reason=reason,
            )

    def remaining(self, manifest: Mapping[str, Any]) -> Tuple[Resource, ...]:
        """Return this deployment's manifest resources still present."""

        pv = self.plan(manifest)
        desired = self._desired(manifest)
        own, shared_rows, _foreign = _partition_rows(
            self.transport.list(), str(pv["deployment_id"]), _shared_ids(desired)
        )
        present = set(own) | set(shared_rows)
        return tuple(r for r in desired if r.id in present)


class ExpiryHandler:
    """Remove an expired deployment from the retained state alone.

    It reads only the state file — no manifest, no coordinator — so an
    independent scheduled job stays effective while the coordinator is down.
    """

    def __init__(
        self,
        transport: Any,
        state_path: str | os.PathLike[str],
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.transport = transport
        self.state_path = Path(state_path)
        self._clock = clock

    def run(self, now: float | None = None) -> TeardownReport | None:
        """Remove owned ephemeral resources once the deadline has passed.

        Returns ``None`` before the deadline, so a caller can treat "not due"
        and "removed" distinctly.
        """

        with _exclusive(self.state_path):
            state = read_state(self.state_path)
            if state is None:
                raise UnknownDeployment(f"no retained stack state at {self.state_path}")
            source = "expiry clock" if now is None else "expiry deadline"
            moment = _moment(self._clock() if now is None else now, source=source)
            if moment < state.expires_at:
                return None
            wanted = state.resource_map()
            manifest_ids = set(wanted)
            shared_ids = _shared_ids(state.resources)
            own, _shared, _foreign = _partition_rows(
                self.transport.list(), state.deployment_id, shared_ids
            )
            deleted: list[str] = []
            for resource_id in sorted(own):
                resource = wanted.get(resource_id)
                if resource is None or not resource.ephemeral:
                    continue
                try:
                    self.transport.delete(resource_id)
                    deleted.append(resource_id)
                except StackError:
                    continue
            own, shared_rows, foreign_rows = _partition_rows(
                self.transport.list(), state.deployment_id, shared_ids
            )
            present = set(own) | set(shared_rows)
            unlisted = _unlisted_owned(own, manifest_ids)
            remaining = tuple(r for r in state.resources if r.id in present) + unlisted
            write_state(self.state_path, replace(state, present=tuple(sorted(present))))
            return TeardownReport(
                deployment_id=state.deployment_id,
                actor="expiry-handler",
                deleted=tuple(deleted),
                preserved_shared=tuple(
                    r.id for r in state.resources if r.ownership == SHARED and r.id in present
                ),
                preserved_persistent=tuple(
                    r.id
                    for r in state.resources
                    if r.ownership == OWNED and r.persist_at_zero and r.id in present
                ),
                remaining=remaining,
                foreign=tuple(sorted(foreign_rows)),
                owned_running=tuple(r.id for r in remaining if r.ephemeral)
                + tuple(r.id for r in unlisted),
                reason="expiry",
            )


def run_expiry(
    state_path: str | os.PathLike[str],
    transport: Any,
    now: float | None = None,
    clock: Callable[[], float] = time.time,
) -> TeardownReport | None:
    """Module-level convenience wrapper over :class:`ExpiryHandler`."""

    return ExpiryHandler(transport, state_path, clock=clock).run(now=now)


def render_report(report: TeardownReport) -> str:
    """Render a teardown report as a human-readable operator summary."""

    lines = [
        f"Stack {report.reason}: {report.deployment_id} (by {report.actor})",
        f"  removed:             {', '.join(report.deleted) or 'none'}",
        f"  preserved (shared):  {', '.join(report.preserved_shared) or 'none'}",
        f"  preserved (evidence):{', '.join(report.preserved_persistent) or 'none'}",
        f"  foreign PRESERVED:   {', '.join(report.foreign) or 'none'}",
        f"  owned still running: {', '.join(report.owned_running) or 'none'}",
        "  remaining resources:",
    ]
    for resource in report.remaining:
        lines.append(f"    - {resource.id} [{resource.ownership}] {resource.kind}")
    if not report.remaining:
        lines.append("    none")
    return "\n".join(lines)


def load_manifest(path: str | os.PathLike[str]) -> Mapping[str, Any]:
    """Load a JSON or TOML manifest from ``path``."""

    text = Path(path).read_text(encoding="utf-8")
    if str(path).endswith(".toml"):
        import tomllib

        return tomllib.loads(text)
    return json.loads(text)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="deploy.aws.stack",
        description="Validate or preview an AWS worker deployment plan (offline).",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    plan_cmd = sub.add_parser("plan", help="validate a manifest and print its preview")
    plan_cmd.add_argument("manifest", help="path to a JSON or TOML manifest")
    plan_cmd.add_argument("--json", action="store_true", help="emit JSON")
    args = parser.parse_args(argv)

    try:
        manifest = load_manifest(args.manifest)
    except FileNotFoundError:
        print(f"no manifest at {args.manifest}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as exc:
        print(f"cannot read manifest {args.manifest}: {exc}", file=sys.stderr)
        return 2
    if not isinstance(manifest, Mapping):
        print(f"manifest {args.manifest} must be an object", file=sys.stderr)
        return 2
    try:
        pv = StackProvisioner(transport=_NoTransport(), state_path="/dev/null").plan(manifest)
    except PlanRefused as refused:
        for code in refused.context.get("codes", []):
            print(code, file=sys.stderr)
        print(refused.message, file=sys.stderr)
        return 2
    except (StackError, TypeError, AttributeError, ValueError) as exc:
        print(f"invalid manifest {args.manifest}: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(pv, indent=2, sort_keys=True))
    else:
        print(preview.render_text(pv))
    return 0


class _NoTransport:
    """A transport the ``plan`` command never calls, so planning stays offline."""

    def create(self, resource: Resource, deployment_id: str) -> Mapping[str, Any]:  # pragma: no cover
        raise AssertionError("planning must not create resources")

    def delete(self, resource_id: str) -> Mapping[str, Any]:  # pragma: no cover
        raise AssertionError("planning must not delete resources")

    def list(self) -> Sequence[Mapping[str, Any]]:  # pragma: no cover
        raise AssertionError("planning must not read the provider")


if __name__ == "__main__":  # pragma: no cover - exercised via subprocess
    raise SystemExit(main())
