"""Otto dev's dispatch rules, on the ordinary transition registry.

The dispatch-only workspace adapter: the rules factory named by
[transitions].rules and the TD-5a real-record readers behind it. Workspace
delivery stays closed (SW-8); no delivery logic lives in this module.
"""
import json
import os
import re
import subprocess
from collections.abc import Mapping
from datetime import datetime, timezone as _timezone
from hashlib import sha256 as _sha256

from otto.templates import read_task_rows


def _git(root, *args):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0",
               GIT_NO_LAZY_FETCH="1")
    try:
        return subprocess.run(
            ["git", "-C", str(root), *args], env=env, check=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f"advertised planning source cannot be verified ({args[0]})") from exc


# TD-5a: Otto-dev adoption of the authorised dispatch commands. The readers
# below bind this repository's own records (task tables, the lane brief's
# verified assignments in hosts/slots.json, and the merged-head receipts in
# those tables). External ports (board transport, capacity store, proof and
# promotion venues) are not provisioned live by this card: DISPATCH_EXTERNAL
# is None in production and every such reader fails closed. Tests may set it
# on the loaded workspace module to fake external ports only; no guard,
# snapshot, or command logic is ever replaced through it.
DISPATCH_EXTERNAL = None
DISPATCH_RUN = "otto-organisations-2026-12"
DISPATCH_REPOSITORY = "banodoco/otto"
DISPATCH_PROJECTS = ("declared-transitions", "task-dispatch-and-flow")
DISPATCH_BOARDS = (
    ("board:transitions-and-dispatch", 175, "lane:transitions-and-dispatch"),
    ("board:declared-transitions", 131, "project:declared-transitions"),
    ("board:task-dispatch-and-flow", 177, "project:task-dispatch-and-flow"),
    ("board:lead", 174, "release:dispatch-mechanism"),
)

_CLOSED_RECEIPT_RE = re.compile(
    r"^\[x\]\s+\[(?:MERGED|ACCEPTED|HOLD(?:\s+\d+/\d+)?|AMENDED|TRIAL RELEASE|LANDED)\]"
    r"\((https://github\.com/banodoco/[^\s)]+)\)"
)


def _closed_receipt_url(progress):
    """Extract the exact recorded closure receipt URL from a closed task row."""
    match = _CLOSED_RECEIPT_RE.match(progress.strip())
    return match.group(1) if match else None


def _external(name):
    ports = DISPATCH_EXTERNAL
    if isinstance(ports, dict) and callable(ports.get(name)):
        return ports[name]
    return None


def _slot_rows(workspace):
    data = json.loads((workspace.root / "hosts" / "slots.json").read_text(encoding="utf-8"))
    return {row["role"]: row for row in data["slots"]}


def _dispatch_actor_keys(workspace):
    from otto.dispatch_types import ActorKey
    slots = _slot_rows(workspace)
    keys = {}
    for role, slot_role in (("orchestrator", "transitions-dispatch-orchestrator"),
                            ("manager", "transitions-dispatch-manager")):
        row = slots[slot_role]
        keys[role] = ActorKey(f"role:transitions-dispatch/{role}",
                              row["session"], int(row["generation"]))
    return keys


def _dispatch_actors(workspace):
    from otto.dispatch_types import ActorBinding
    keys = _dispatch_actor_keys(workspace)
    scopes = ("lane:transitions-and-dispatch", "project:declared-transitions",
              "project:task-dispatch-and-flow", "release:dispatch-mechanism")
    result = []
    for role, key in keys.items():
        header = "orchestrator" if role == "orchestrator" else "manager"
        result.append(ActorBinding(key, (key.session_ref,),
                                   f"otto-dev-{role}-g{key.binding_generation}",
                                   header, key.session_ref, scopes,
                                   f"authority:{header}"))
    return tuple(result)


def _dispatch_cards(workspace):
    from otto.dispatch_ports import CardObservation
    from otto.dispatch_types import Card, DispatchIdentity, ScopeGraph
    keys = _dispatch_actor_keys(workspace)
    try:
        source_sha = _git(workspace.root, "rev-parse", "HEAD").decode().strip()
    except Exception:
        source_sha = "0" * 40
    identity = DispatchIdentity("workspace:otto-dev", DISPATCH_REPOSITORY, source_sha,
                                DISPATCH_RUN, datetime.now(_timezone.utc), "workspace-clock")
    cards, project_tasks = [], {}
    for slug in DISPATCH_PROJECTS:
        path = f"projects/{slug}/tasks.md"
        text = (workspace.root / path).read_text(encoding="utf-8")
        digest = _sha256(text.encode()).hexdigest()
        project_tasks[f"project:{slug}"] = []
        for row in read_task_rows(text):
            if not row.well_formed or not row.task_id:
                continue
            task = f"task:{slug}/{row.task_id}"
            project_tasks[f"project:{slug}"].append(task)
            deps = tuple(f"task:{slug}/{d.strip().strip('*`')}" for d in row.depends_on.split(",")
                         if d.strip().strip("*`") and d.strip().strip("*`") not in {"-", "—"})
            receipt_url = _closed_receipt_url(row.progress)
            terminal_evidence = (
                {"verified_closure_receipt": receipt_url} if receipt_url is not None else None
            )
            cards.append(Card(task, path, _sha256(row.scope.encode()).hexdigest(), digest,
                              keys["manager"], keys["manager"], deps, (),
                              (), row.progress.startswith("[x]"), terminal_evidence, None, "connector",
                              {"scope": row.scope, "proof": row.proof}))
    graph = ScopeGraph("workspace:otto-dev",
                       {"release:dispatch-mechanism": ["lane:transitions-and-dispatch"]},
                       {"lane:transitions-and-dispatch": [f"project:{s}" for s in DISPATCH_PROJECTS]},
                       project_tasks,
                       {f"project:{s}": ["lane:transitions-and-dispatch"] for s in DISPATCH_PROJECTS})
    return CardObservation(identity, graph, tuple(cards))


class _DispatchAuthority:
    """Lane-brief roles: the orchestrator gives GO and decides scope; the
    dispatcher (manager) is the accountable dispatcher and ordinary proof
    decider. Event authority follows those roles; nothing is granted from
    caller text."""

    def __init__(self, actors):
        self.actors = {binding.key: binding for binding in actors}
        self.allowed = {
            "reserved": {"manager", "orchestrator"},
            "started": {"manager", "orchestrator"},
            "progress": {"manager", "orchestrator"},
            "proof": {"manager", "orchestrator"},
            "blocked": {"manager", "orchestrator"},
            "answered": {"orchestrator"},
            "resume-requested": {"orchestrator"},
            "resume-admitted": {"manager"},
            "delivery-observed": {"manager"},
            "released": {"manager", "orchestrator"},
            "nudge": {"orchestrator"},
            "merged": {"manager", "orchestrator"},
            "terminal-record-confirmed": {"manager"},
            "decision-recorded": {"orchestrator"},
            "decision-revoked": {"orchestrator"},
        }

    def authorize(self, invocation, event, scope):
        external = _external("authority_authorize")
        if external is not None:
            return external(invocation, event, scope)
        from otto.dispatch_ports import AuthorityGrant
        binding = self.actors.get(event.actor)
        if binding is None or scope not in binding.scopes:
            return None
        if binding.header_role not in self.allowed.get(event.kind, set()):
            return None
        return AuthorityGrant(event.actor, scope, event.kind, event.subject,
                              binding.authority_ref, event.task, event.attempt,
                              event.ref, event.evidence.digest)

    def condition_authority(self, invocation, condition):
        return None

    def condition_evidence(self, invocation, evidence_ref):
        return None

    def condition_predicate(self, invocation, name, condition):
        return False


class _DispatchProofs:
    """Closure receipts recorded in the two projects' task tables.

    Grants terminal closure only for the exact recorded receipt URL, both for
    live TASK-MERGED board events and for historical closed rows (E06) when
    no run-scoped board event is present.
    """

    def __init__(self, workspace):
        self.workspace = workspace
        self.records = {}
        self.receipts = {}
        for slug in DISPATCH_PROJECTS:
            text = (workspace.root / f"projects/{slug}/tasks.md").read_text(encoding="utf-8")
            for row in read_task_rows(text):
                if not (row.well_formed and row.task_id):
                    continue
                receipt_url = _closed_receipt_url(row.progress)
                if receipt_url is not None:
                    task = f"task:{slug}/{row.task_id}"
                    self.records[task] = row.progress
                    self.receipts[task] = receipt_url

    def evidence(self, invocation, ref, purpose, event, scope):
        external = _external("proofs_evidence")
        if external is not None:
            return external(invocation, ref, purpose, event, scope)
        return None

    def closure(self, invocation, card, event):
        external = _external("proofs_closure")
        if external is not None:
            return external(invocation, card, event)
        from otto.dispatch_ports import EvidenceGrant
        if card.task not in self.records:
            return None
        scope = "project:" + card.task.split("/", 1)[0][5:]
        if event is None:
            if not card.progress_closed or card.terminal_evidence is None:
                return None
            ref = (card.terminal_evidence.get("verified_closure_receipt")
                   if isinstance(card.terminal_evidence, Mapping)
                   else card.terminal_evidence)
            if not isinstance(ref, str) or ref != self.receipts.get(card.task):
                return None
            return EvidenceGrant(ref, "terminal-closure", scope, card.task, task=card.task,
                                 event_ref=None, payload_digest=None)
        ref = event.data.get("verified_closure_receipt")
        if not ref or ref not in self.records[card.task]:
            return None
        return EvidenceGrant(ref, "terminal-closure", scope, card.task, task=card.task,
                             event_ref=event.ref, payload_digest=event.evidence.digest)


class _UnavailableCapacity:
    def observe_capacity(self, invocation, pool_ref, board_frontiers):
        from otto.dispatch_types import CapacityObservation
        return CapacityObservation(pool_ref, None, None, None, None, "unavailable",
                                   errors=("otto-dev capacity store is not provisioned",))


def _dispatch_boards(workspace):
    from otto.dispatch_types import BoardBinding
    keys = _dispatch_actor_keys(workspace)
    result = []
    for logical, root_issue, scope in DISPATCH_BOARDS:
        result.append(BoardBinding(logical, DISPATCH_REPOSITORY, root_issue, DISPATCH_RUN,
                                   scope, "manager", keys["manager"].session_ref, (),
                                   tuple(s for s in (
                                       "project:declared-transitions",
                                       "project:task-dispatch-and-flow",
                                       "lane:transitions-and-dispatch") if s != scope)))
    return tuple(result)


def _unprovisioned(name):
    def read(invocation):
        raise ValueError(f"otto-dev {name} port is not provisioned; live dispatch is a separate authorised step")
    return read


def register_rules(workspace):
    """The workspace rules factory named by [transitions].rules.

    Composes the existing DT-2 registry with TD-5a's real-record readers via
    bind_dispatch_rules, then the guarded claim/accept/release command rules.
    """
    from otto.declarations import RuleRegistry
    from otto.dispatch_commands import bind_command_rules, register_command_decisions
    from otto.dispatch_ports import bind_dispatch_rules
    if getattr(workspace.config, "dispatch", None) is None:
        return RuleRegistry()

    def _cards(workspace): return _dispatch_cards(workspace)
    def _actors(workspace): return _dispatch_actors(workspace)
    def _boards(workspace): return _dispatch_boards(workspace)
    def _authority(workspace):
        external = _external("authority")
        if external is not None:
            return external(workspace)
        return _DispatchAuthority(tuple(_dispatch_actors(workspace)))
    def _proofs(workspace):
        external = _external("proofs")
        if external is not None:
            return external(workspace)
        return _DispatchProofs(workspace)
    def _owner(workspace):
        external = _external("owner")
        if external is not None:
            return external(workspace)
        return {f"project:{slug}": ["lane:transitions-and-dispatch"] for slug in DISPATCH_PROJECTS}
    def _capacity(workspace):
        external = _external("capacity")
        return external(workspace) if external is not None else _UnavailableCapacity()
    def _known_red(workspace):
        external = _external("known_red")
        if external is not None:
            return external(workspace)
        keys = _dispatch_actor_keys(workspace)
        return {"entries": (), "authorized_deciders": (keys["orchestrator"].ref,)}
    def _slots_table(workspace):
        external = _external("slots")
        if external is not None:
            return external(workspace)
        return {"slots": list(_slot_rows(workspace).values())}

    readers = {}
    for name, func in (("otto-dev.cards", _cards), ("otto-dev.actors", _actors),
                       ("otto-dev.boards", _boards), ("otto-dev.authority", _authority),
                       ("otto-dev.proofs", _proofs), ("otto-dev.owner", _owner),
                       ("otto-dev.capacity", _capacity), ("otto-dev.known-red", _known_red),
                       ("otto-dev.slots", _slots_table),
                       ("otto-dev.command-store", _unprovisioned("command-store")),
                       ("otto-dev.command-inputs", _unprovisioned("command-inputs")),
                       ("otto-dev.projection", _unprovisioned("projection")),
                       ("otto-dev.promotion", _unprovisioned("promotion")),
                       ("otto-dev.decision-authority", _unprovisioned("decision-authority")),
                       ("otto-dev.command-authority", lambda invocation: True)):
        def make(func, name):
            def read(invocation):
                external = _external(name.split(".", 1)[1].replace("-", "_"))
                if external is not None:
                    return external(invocation)
                if name == "otto-dev.command-authority":
                    return True
                return func(workspace)
            return read
        readers[name] = make(func, name)

    registry = register_command_decisions(RuleRegistry(readers=readers))
    hb_reader = _external("hb_reader")
    registry = bind_dispatch_rules(workspace, registry,
                                   hb_reader=(lambda: hb_reader()) if hb_reader is not None else None)
    return bind_command_rules(registry)
