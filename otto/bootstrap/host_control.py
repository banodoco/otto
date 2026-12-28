"""``otto host ...``: drive a host adapter through its durable binding store.

The decisions behind each verb (start, deliver, reconcile, observe, heartbeat,
stop, artifacts, schedule, restart, controller serve/shutdown) and their exit
statuses. The CLI hands in its stdout sink; this module never imports
:mod:`otto.cli`. An invocation argparse cannot produce is an
:class:`otto.exits.InternalFailure`, not a refusal.
"""
from __future__ import annotations

import json

from ..exits import InternalFailure
from ..outcomes import Refused


def run(args, *, out) -> int:
    """`otto host ...` (HB-3). Exit 0 accepted, 1 refused/unsupported, 3 unknown/blocked."""
    from hashlib import sha256
    from ..hosts import Binding, BindingStore, get_adapter
    from ..hosts.base import DeliveryResult, DeliveryStatus, LivenessStatus

    if not args.state_dir and args.host_command != "capabilities":
        raise Refused("host-refused", "--state-dir is required (durable bindings, journal and restart budget)")
    if args.adapter == "omp-controller" and args.state_dir:
        args.state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    store = BindingStore(args.state_dir) if args.state_dir else None
    if args.host_command == "controller-serve":
        from ..hosts.omp_controller import ControllerError, serve_controller
        try:
            serve_controller(store, args.omp_executable)
        except (ControllerError, OSError) as exc:
            raise Refused("host-refused", str(exc)) from exc
        return 0
    if args.host_command == "controller-shutdown":
        from ..hosts.omp_controller import ControllerError, OmpControllerAdapter
        try:
            OmpControllerAdapter(store=store).shutdown()
        except (ControllerError, OSError) as exc:
            raise Refused("host-refused", str(exc)) from exc
        return 0
    backend = None
    if args.base_url:
        from ..hosts.omp_relay import CdpRelayBackend
        backend = CdpRelayBackend(args.base_url)
    adapter = get_adapter(args.adapter, store=store, backend=backend)

    def binding(required=True):
        if required and (store is None or store.get_binding(args.binding_id) is None):
            raise Refused("host-refused", f"unknown binding: {args.binding_id} (start it first)")
        # Never construct a successor identity from the current store head.
        # The adapter verifies the caller's expected generation/session under
        # the same lock as the operation; an old invocation cannot retarget.
        return Binding(args.binding_id or "", args.adapter,
                       native_id=getattr(args, "native_id", "") or "",
                       native_url=getattr(args, "url", "") or "",
                       generation=args.generation if args.generation is not None else 1,
                       session=args.session)

    def emit(payload, code):
        if args.json:
            out(json.dumps(payload, sort_keys=True))
        else:
            for key, value in payload.items():
                out(f"{key}: {value}")
        return code

    def delivery_code(status):
        return {DeliveryStatus.ACCEPTED: 0, DeliveryStatus.WOKEN: 0,
                DeliveryStatus.RESUMED: 0, DeliveryStatus.QUEUED: 0,
                DeliveryStatus.READ: 0, DeliveryStatus.UNKNOWN: 3}.get(status, 1)

    cmd = args.host_command
    if cmd == "capabilities":
        caps = adapter.capabilities(binding(required=False))
        return emit({"adapter": args.adapter,
                     "capabilities": {k: v.to_dict() for k, v in caps.items()}}, 0)
    if cmd == "start":
        # Pass the caller's actual identity to the adapter; it compares against
        # the authoritative record under the lifecycle lock. Never mutate the
        # recorded snapshot or silently substitute conflicting assignment fields.
        generation = args.generation if args.generation is not None else 1
        b = Binding(args.binding_id, args.adapter, run=args.run,
                    actor=args.actor, session=args.session,
                    governing_owner=args.governing_owner, native_id=args.native_id,
                    native_url=args.url, generation=generation,
                    custody="adopted" if args.adopt or args.native_id else "")
        if args.adapter == "omp-controller":
            if args.adopt:
                raise Refused("host-refused", "omp-controller does not adopt live interactive sessions")
            b.custody = ""
            b.native_id = args.native_id or args.session
            result = adapter.start(b, predecessor_pid=args.predecessor_pid,
                                   confirmed_by=args.confirmed_by, retirement_evidence=args.retirement_evidence,
                                   changes_evidence=args.changes_evidence, confirmation_evidence=args.confirmation_evidence)
        else:
            result = adapter.start(b)
        return emit({**result.to_dict(), "native_id": b.native_id,
                     "url": b.native_url, "owned": b.owned}, delivery_code(result.status))
    if cmd == "deliver":
        text = (args.text_file.read_text() if args.text_file
                else args.text or "")
        computed = sha256(text.encode()).hexdigest()
        if args.digest and args.digest != computed:
            result = DeliveryResult(
                DeliveryStatus.REFUSED, args.binding_id,
                message_id=args.message_id, digest=args.digest,
                reason="supplied digest does not match the submitted text; "
                       "refusing to deliver under a tampered digest",
                next_mover="the caller: resend with the digest of the exact "
                           "text, or omit --digest")
            return emit(result.to_dict(), 1)
        digest = args.digest or computed
        result = adapter.deliver(binding(), args.message_id, digest, text, mode=args.mode)
        return emit(result.to_dict(), delivery_code(result.status))
    if cmd == "reconcile":
        result = adapter.reconcile(binding(), args.message_id, args.digest)
        return emit(result.to_dict(), delivery_code(result.status))
    if cmd == "observe":
        obs = adapter.observe(binding())
        code = 3 if obs.status in (LivenessStatus.BLOCKED, LivenessStatus.UNKNOWN) else 0
        return emit(obs.to_dict(), code)
    if cmd == "heartbeat":
        obs = adapter.heartbeat(binding(), store)
        code = 3 if obs.status in (LivenessStatus.BLOCKED, LivenessStatus.UNKNOWN) else 0
        return emit(obs.to_dict(), code)
    if cmd == "stop":
        result = adapter.stop(binding())
        return emit(result.to_dict(), delivery_code(result.status))
    if cmd == "artifacts":
        result = adapter.artifacts(binding())
        code = 0 if result.status == "retrieved" else 1
        return emit(result.to_dict(), code)
    if cmd == "schedule":
        table = json.loads(args.slot_table.read_text())
        readback = json.loads(args.readback.read_text()) if args.readback else None
        payload = adapter.schedule(binding(), table, installed=readback)
        # A generated plan is successful planning, never native installation.
        status = payload["installation"]["status"]
        code = 1 if status == "drift" else (3 if args.readback and status == "unknown" else 0)
        return emit(payload, code)
    if cmd == "restart":
        # The persisted budget gates the actual recovery path: crash
        # (automatic) recovery is refused before any host operation once
        # exhausted; deliberate/waiting resumes are not gated or counted.
        obs, result = adapter.recover(binding(), kind=args.kind, cap=args.cap)
        payload = obs.to_dict()
        if result is not None:
            payload["recovery"] = result.to_dict()
        if obs.status == LivenessStatus.BLOCKED or \
                (result is not None and result.status == DeliveryStatus.UNKNOWN):
            code = 3
        elif result is not None and result.status == DeliveryStatus.REFUSED:
            code = 1
        else:
            code = 0
        return emit(payload, code)
    raise InternalFailure(f"unknown host command: {cmd}")
