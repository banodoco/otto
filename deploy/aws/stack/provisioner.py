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
import os
import sys
import threading
import time
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence, Tuple

from .errors import ForeignResource, PlanRefused, StackError, UnknownDeployment
from .model import (
    OWNED,
    SHARED,
    ApplyResult,
    Resource,
    StackState,
    TeardownReport,
)

MODE = "offline"

# One reentrant guard per state file, so two threads in one process serialize
# in memory while the ``flock`` serializes separate processes.
_GUARDS: dict[str, threading.RLock] = {}
_GUARDS_LOCK = threading.Lock()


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


def _guard_for(state_path: Path) -> threading.RLock:
    key = str(state_path)
    with _GUARDS_LOCK:
        guard = _GUARDS.get(key)
        if guard is None:
            guard = threading.RLock()
            _GUARDS[key] = guard
        return guard


@contextmanager
def _exclusive(state_path: Path):
    """Serialize a stack mutation across threads and processes."""

    state_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock_path = state_path.with_name(state_path.name + ".lock")
    with _guard_for(state_path):
        with open(lock_path, "a+", encoding="utf-8") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def read_state(state_path: str | os.PathLike[str]) -> StackState | None:
    """Read the retained stack state, or ``None`` when there is none."""

    path = Path(state_path)
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return None
    return StackState.from_dict(json.loads(text))


def write_state(state_path: str | os.PathLike[str], state: StackState) -> None:
    """Persist ``state`` atomically, readable only by its owner."""

    path = Path(state_path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps(state.to_dict(), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.chmod(temporary, 0o600)
    os.replace(temporary, path)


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
        if rejections:
            summary = "; ".join(f"{f.code} ({f.field})" for f in rejections)
            raise PlanRefused(
                f"deployment manifest rejected: {summary}",
                codes=sorted({f.code for f in rejections}),
            )
        return preview.build_preview(manifest)

    def _desired(self, manifest: Mapping[str, Any]) -> Tuple[Resource, ...]:
        entries = manifest.get("resources") or ()
        return tuple(Resource.from_manifest(entry) for entry in entries)

    def _state_from_manifest(
        self, manifest: Mapping[str, Any], pv: Mapping[str, Any], present: Sequence[str]
    ) -> StackState:
        lifetime = manifest.get("lifetime") or {}
        max_seconds = int(lifetime.get("max_seconds") or 0)
        return StackState(
            deployment_id=str(pv["deployment_id"]),
            fingerprint=str(pv["plan_fingerprint"]),
            expires_at=self._clock() + max_seconds,
            expiry_handler=str(pv["lifetime"]["expiry_handler"]),
            resources=self._desired(manifest),
            present=tuple(sorted(present)),
        )

    # -- operations --------------------------------------------------------
    def apply(self, manifest: Mapping[str, Any]) -> ApplyResult:
        """Create every missing owned resource; reconcile by stable id."""

        pv = self.plan(manifest)
        with _exclusive(self.state_path):
            desired = self._desired(manifest)
            present = {row["id"] for row in self.transport.list()}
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
                    self.transport.create(resource, str(pv["deployment_id"]))
                except StackError:
                    pass
            # Reconcile: a create whose reply was lost is present and must not
            # be launched again; only an absent resource stays owed.
            present = {row["id"] for row in self.transport.list()}
            created = [rid for rid in attempted if rid in present]
            failed = [rid for rid in attempted if rid not in present]
            manifest_ids = {resource.id for resource in desired}
            remaining = [
                resource.id
                for resource in desired
                if resource.ownership == OWNED and resource.id not in present
            ]
            foreign = sorted(present - manifest_ids)
            state = self._state_from_manifest(manifest, pv, present)
            write_state(self.state_path, state)
            return ApplyResult(
                deployment_id=str(pv["deployment_id"]),
                fingerprint=str(pv["plan_fingerprint"]),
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
        """Remove this deployment's ephemeral resources, preserving the rest."""

        pv = self.plan(manifest)
        with _exclusive(self.state_path):
            state = read_state(self.state_path)
            fingerprint = str(pv["plan_fingerprint"])
            if state is not None and state.fingerprint != fingerprint:
                raise ForeignResource(
                    "retained stack state belongs to a different plan",
                    retained=state.fingerprint,
                    offered=fingerprint,
                )
            desired = self._desired(manifest)
            present = {row["id"] for row in self.transport.list()}
            deleted: list[str] = []
            for resource in desired:
                if not resource.ephemeral or resource.id not in present:
                    continue
                try:
                    self.transport.delete(resource.id)
                    deleted.append(resource.id)
                except StackError:
                    continue
            present = {row["id"] for row in self.transport.list()}
            desired_ids = {r.id for r in desired}
            remaining = tuple(r for r in desired if r.id in present)
            owned_running = tuple(r.id for r in remaining if r.ephemeral)
            if state is not None:
                write_state(self.state_path, replace(state, present=tuple(sorted(present))))
            return TeardownReport(
                deployment_id=str(pv["deployment_id"]),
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
                foreign=tuple(sorted(rid for rid in present if rid not in desired_ids)),
                owned_running=owned_running,
                reason=reason,
            )

    def remaining(self, manifest: Mapping[str, Any]) -> Tuple[Resource, ...]:
        """Return the manifest resources still present in the provider."""

        present = {row["id"] for row in self.transport.list()}
        return tuple(r for r in self._desired(manifest) if r.id in present)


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
            moment = self._clock() if now is None else float(now)
            if moment < state.expires_at:
                return None
            wanted = state.resource_map()
            present = {row["id"] for row in self.transport.list()}
            deleted: list[str] = []
            for resource_id in sorted(present):
                resource = wanted.get(resource_id)
                if resource is None or not resource.ephemeral:
                    continue
                try:
                    self.transport.delete(resource_id)
                    deleted.append(resource_id)
                except StackError:
                    continue
            present = {row["id"] for row in self.transport.list()}
            remaining = tuple(r for r in state.resources if r.id in present)
            known = state.resource_map()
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
                foreign=tuple(sorted(rid for rid in present if rid not in known)),
                owned_running=tuple(r.id for r in remaining if r.ephemeral),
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
        pv = StackProvisioner(transport=_NoTransport(), state_path="/dev/null").plan(manifest)
    except PlanRefused as refused:
        for code in refused.context.get("codes", []):
            print(code, file=sys.stderr)
        print(refused.message, file=sys.stderr)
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
