"""Otto dev's dispatch rules, on the ordinary transition registry.

Card status is the plan's task event ref over ``tasks.md``. That projection is
a claim: closures and review verdicts are verified against the committed
planning source or an independently authenticated attestation, never the ref.

The dispatch-only workspace adapter: the rules factory named by
[transitions].rules and the TD-5a real-record readers behind it. Workspace
delivery stays closed (SW-8); no delivery logic lives in this module.
"""
import json
import os
import re
import subprocess
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone as _timezone
from hashlib import sha256 as _sha256
from pathlib import Path

from otto.task_events import live_task_states, overlay_task_rows
from otto.templates import read_task_rows


def _live_rows(workspace, slug, text):
    """Task rows with the plan's task event ref overlaid (execution state)."""
    states = live_task_states(workspace.root, slug) or {}
    return overlay_task_rows(read_task_rows(text), states, slug)


def _git(root, *args, stdin=None):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0",
               GIT_NO_LAZY_FETCH="1")
    try:
        return subprocess.run(
            ["git", "-C", str(root), *args], env=env, check=True, input=stdin,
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
# Each declared board names the scope it is rooted at and the scopes it speaks
# for. Which descendant scopes a board covers is read from the workspace's own
# records: the ``ScopeGraph`` the manifest's scope declaration builds, never a
# second hand-kept list here, so a project placed under one of these roots is
# covered by its board on the next read with no edit to this table. Dispatcher
# *authority* is narrower and stays the declared roots alone: reading a placed
# project into the graph must not silently widen it (tests/test_pulse.py).
DISPATCH_BOARDS = (
    ("board:transitions-and-dispatch", 175, "lane:transitions-and-dispatch"),
    ("board:declared-transitions", 131, "project:declared-transitions"),
    ("board:task-dispatch-and-flow", 177, "project:task-dispatch-and-flow"),
    ("board:lead", 174, "release:dispatch-mechanism"),
)

@dataclass(frozen=True)
class ClosureAttestation:
    """A closure an independent venue authenticated, for one attempt and head.

    Supplied only by the ``closure_attestations`` external port; it is never
    derived from a card, a board projection or a task event.
    """

    receipt: str
    task: str
    attempt: str
    repository: str
    head: str


# One closure receipt per canonical badge. The badges are not interchangeable:
# each records its own fact, and only a resolved blocking verdict (ACCEPT)
# authorizes dependent work. A consumed review stop (HOLD) finishes the
# review; publication authority (TRIAL RELEASE, LANDED) and integration
# (MERGED) are separate again.
_CLOSED_RECEIPT_RE = re.compile(
    r"^\[x\]\s+\[(MERGED|ACCEPTED|ACCEPT|AMENDED|TRIAL RELEASE|LANDED|HOLD(?: \d+/\d+)?)\]"
    r"\((https://github\.com/banodoco/[^\s)]+)\)"
)
_RECEIPT_FACTS = {
    "MERGED": "merged",
    "ACCEPTED": "resolved-blocking",
    "ACCEPT": "resolved-blocking",
    "TRIAL RELEASE": "publication",
    "LANDED": "publication",
    "AMENDED": "amended",
}
_REVIEW_FACT = "review-finished"
# A consumed HOLD recorded with its box open: the round is spent, the row is not closed.
_OPEN_HOLD_RE = re.compile(
    r"^\[ \]\s+\[(HOLD(?: \d+/\d+)?)\]\((https://github\.com/banodoco/[^\s)]+)\)"
)
# A fix row is named for its review stop, with an optional round: RS1.1, R1.2.
_FIX_ROW_RE = re.compile(r"\.?\d+(?:\.\d+)*\Z")


@dataclass(frozen=True)
class ClosureReceipt:
    """The exact badge one closed row records, the fact it establishes, and its URL."""

    badge: str
    fact: str
    url: str

    @property
    def review_verdict(self):
        """The review verdict this receipt carries, or None for a non-review row."""
        return {"resolved-blocking": "ACCEPT", _REVIEW_FACT: "HOLD"}.get(self.fact)


def _closed_receipt(progress):
    """Read one closed row's exact receipt, or None when it records none."""
    match = _CLOSED_RECEIPT_RE.match(progress.strip())
    if match is None:
        return None
    badge, url = match.group(1), match.group(2)
    fact = _REVIEW_FACT if badge.startswith("HOLD") else _RECEIPT_FACTS[badge]
    return ClosureReceipt(badge, fact, url)


def _review_receipt(progress):
    """The receipt of a closed row, or of a consumed HOLD whose box stays open."""
    match = _OPEN_HOLD_RE.match(progress.strip())
    if match is not None:
        return ClosureReceipt(match.group(1), _REVIEW_FACT, match.group(2))
    return _closed_receipt(progress)


def _closed_receipt_url(progress):
    """Extract the exact recorded closure receipt URL from a closed task row."""
    receipt = _closed_receipt(progress)
    return receipt.url if receipt is not None else None


def _remediates(task_id, stop):
    """Whether ``task_id`` is one of ``stop``'s fix rows (``RS1.1``, ``R1.2``)."""
    if task_id == stop or not task_id.startswith(stop):
        return False
    return _FIX_ROW_RE.fullmatch(task_id[len(stop):]) is not None


def _review_stops(rows):
    """Each review stop's (verdict, remediated) pair.

    A review stop is a top-level row whose own receipt is a review verdict. A
    consumed ``HOLD`` finishes the review and never authorizes dependent work
    merely because the row closed; ``ACCEPT`` records the resolved blocking
    findings and does. A HOLD whose linked fix rows have all landed is
    remediated and no longer gates: an exhausted review budget must not
    deadlock the work that discharges its findings.
    """
    stops = {}
    for row in rows:
        receipt = _review_receipt(row.progress)
        if "." not in row.task_id and receipt is not None and receipt.review_verdict is not None:
            stops[row.task_id] = (receipt.review_verdict, False)
    for stop, (verdict, _) in list(stops.items()):
        if verdict != "HOLD":
            continue
        fixes = [row for row in rows if _remediates(row.task_id, stop)]
        if fixes and all(row.progress.startswith("[x]") for row in fixes):
            stops[stop] = ("ACCEPT", True)
    return stops


def _review_of(rows, stops, task_id):
    """The review stop row a fix row remediates, or None."""
    for row in rows:
        if row.task_id in stops and _remediates(task_id, row.task_id):
            return row
    return None


def _planning_source(workspace):
    """The workspace's advertised planning source: declared origins, ref, root.

    The trust declaration is ``otto.toml``'s ``[delivery]`` table, validated by
    the ordinary delivery guard. The workspace's configured ``origin`` must be
    one of the declared origins. Nothing here fetches, writes or checks out.
    """
    from otto.delivery_guards import validate_planning_trust
    declaration = tomllib.loads((workspace.root / "otto.toml").read_text(encoding="utf-8"))
    origins, ref = validate_planning_trust(declaration.get("delivery"))
    origin = _git(workspace.root, "remote", "get-url", "origin").decode().strip()
    if origin not in origins:
        raise ValueError("origin does not match the configured planning repository")
    repo = Path(_git(workspace.root, "rev-parse", "--show-toplevel").decode().strip()).resolve()
    root = Path(workspace.root).resolve()
    if root != repo and not root.is_relative_to(repo):
        raise ValueError("workspace is outside its planning repository")
    prefix = "" if root == repo else root.relative_to(repo).as_posix() + "/"
    return origins, ref, repo, prefix


def _planning_revision(workspace, ref):
    """Resolve the advertised planning ref to an exact commit, local or tracking."""
    candidates = [ref]
    if ref.startswith("refs/heads/"):
        candidates.append("refs/remotes/origin/" + ref[len("refs/heads/"):])
    for candidate in candidates:
        try:
            return _git(workspace.root, "rev-parse", "--verify",
                        f"{candidate}^{{commit}}").decode().strip()
        except ValueError:
            continue
    raise ValueError(f"advertised planning source cannot be verified ({ref})")


def _dispatch_graph(workspace):
    from otto.dispatch_config import load_manifest
    from otto.dispatch_types import workspace_scope_graph

    scope = load_manifest(workspace.root / workspace.config.dispatch.manifest).scope
    graph, _, _ = workspace_scope_graph(workspace, declaration=scope)
    return graph


def _planning_rows(workspace, graph=None):
    """Each project's task rows as committed in the advertised planning source.

    Read through git at the workspace's declared planning ref, never from the
    working tree the card reader parsed and never overlaid with task events, so
    a receipt or verdict that exists only in a card's own claim is refused.
    Fail-closed: a missing declaration, ref, blob or git failure raises and the
    caller grants nothing.
    """
    _, ref, _, prefix = _planning_source(workspace)
    commit = _planning_revision(workspace, ref)
    planned = {}
    graph = graph or _dispatch_graph(workspace)
    slugs = [p.removeprefix("project:") for p in graph.project_tasks]
    request = "".join(f"{commit}:{prefix}projects/{slug}/tasks.md\n" for slug in slugs)
    blobs = _git(workspace.root, "cat-file", "--batch", stdin=request.encode())
    offset = 0
    for slug in slugs:
        newline = blobs.index(b"\n", offset)
        header = blobs[offset:newline].split()
        if len(header) != 3 or header[1] != b"blob":
            raise ValueError(f"unverified planning source for project:{slug}")
        start = newline + 1
        offset = start + int(header[2]) + 1
        text = blobs[start:offset - 1].decode("utf-8")
        planned[slug] = tuple(row for row in read_task_rows(text)
                              if row.well_formed and row.task_id)
    return planned


def _planning_records(workspace):
    """Closure receipts recorded in the advertised planning source."""
    receipts = {}
    for slug, rows in _planning_rows(workspace).items():
        for row in rows:
            receipt = _closed_receipt(row.progress)
            if receipt is not None:
                receipts[f"task:{slug}/{row.task_id}"] = receipt
    return receipts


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


def _covered(graph, scope):
    """Every scope a binding rooted at ``scope`` speaks for, per this graph.

    A root the workspace's records no longer place (or never placed) has no
    descendants here, and ``read_dispatch`` reports the declaration conflict for
    that binding rather than this reader inventing a scope for it.
    """
    return tuple(sorted(graph.descendants(scope))) if scope in graph.scopes else ()


def _dispatch_actors(workspace):
    from otto.dispatch_types import ActorBinding
    keys = _dispatch_actor_keys(workspace)
    # Authority is exactly the scopes this adapter declares: a dispatcher speaks
    # for the roots in DISPATCH_BOARDS, not for every project the records later
    # place beneath them (tests/test_pulse.py). A card in such a placed project
    # is covered by its board (_dispatch_boards), never by inventing a new actor
    # scope here.
    scopes = tuple(scope for _, _, scope in DISPATCH_BOARDS)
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
    graph = _dispatch_graph(workspace)
    try:
        committed = _planning_rows(workspace, graph)
    except ValueError:
        committed = {}  # no baseline: every claimed verdict stays pending
    cards, project_tasks = [], {}
    for project in graph.project_tasks:
        slug = project.removeprefix("project:")
        path = f"projects/{slug}/tasks.md"
        text = (workspace.root / path).read_text(encoding="utf-8")
        digest = _sha256(text.encode()).hexdigest()
        rows = tuple(row for row in _live_rows(workspace, slug, text)
                     if row.well_formed and row.task_id)
        # The claimed rows say which cards are review stops; only the committed
        # rows say what a stop's verdict was.
        baseline = committed.get(slug, ())
        verified = _review_stops(baseline)
        reports = {row.task_id: _review_receipt(row.progress).url
                   for row in baseline if row.task_id in verified}
        stops = {stop: claim if verified.get(stop) == claim else ("pending", False)
                 for stop, claim in _review_stops(rows).items()}
        project_tasks[f"project:{slug}"] = []
        for row in rows:
            task = f"task:{slug}/{row.task_id}"
            project_tasks[f"project:{slug}"].append(task)
            deps = tuple(f"task:{slug}/{d.strip().strip('*`')}" for d in row.depends_on.split(",")
                         if d.strip().strip("*`") and d.strip().strip("*`") not in {"-", "—"})
            receipt = _closed_receipt(row.progress)
            fields = {"scope": row.scope, "proof": row.proof}
            if receipt is not None:
                fields["closure_fact"] = receipt.fact
            verdict = stops.get(row.task_id)
            if verdict is not None:
                fields["review_stop"] = True
                fields["review_required"] = True
                fields["review_verdict"], fields["review_remediated"] = verdict
            errors = (("review round consumed by HOLD",)
                      if receipt is None and verdict is not None else ())
            stop = _review_of(baseline, verified, row.task_id)
            if stop is not None:
                # A fix row is authorized by its review having finished, never
                # by the stop's verdict: a consumed HOLD must not deadlock the
                # rows that discharge its findings.
                fields["remediation_of"] = f"task:{slug}/{stop.task_id}"
                fields["review_report"] = reports[stop.task_id]
                deps = tuple(d for d in deps if d != f"task:{slug}/{stop.task_id}")
            terminal_evidence = (
                {"verified_closure_receipt": receipt.url} if receipt is not None else None
            )
            cards.append(Card(task, path, _sha256(row.scope.encode()).hexdigest(), digest,
                              keys["manager"], keys["manager"], deps, (),
                              errors, row.progress.startswith("[x]"), terminal_evidence, None,
                              "connector", fields))
    graph = ScopeGraph(graph.workspace, graph.release_lanes, graph.lane_projects,
                       project_tasks, graph.operational_owners)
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
    """Closure receipts verified independently of the card table and task events.

    A historical closed row (E06) is granted only when the committed planning
    revision records the same receipt and closure fact. A live TASK-MERGED
    board event is granted when that revision records its receipt, or when the
    ``closure_attestations`` port authenticated it for the exact task, attempt
    and every merged repository head. Fail-closed: when the advertised planning
    source cannot be resolved nothing is granted.
    """

    def __init__(self, workspace):
        self.workspace = workspace
        self.records = {}
        self.receipts = {}
        self.facts = {}
        self.unverified = None
        try:
            receipts = _planning_records(workspace)
        except ValueError as exc:
            self.unverified = str(exc)
            return
        for task, receipt in receipts.items():
            self.records[task] = receipt.badge
            self.receipts[task] = receipt.url
            self.facts[task] = receipt.fact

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
        if self.unverified is not None:
            return None
        recorded = self.receipts.get(card.task)
        scope = "project:" + card.task.split("/", 1)[0][5:]
        if event is None:
            if recorded is None or not card.progress_closed or card.terminal_evidence is None:
                return None
            claimed = (card.terminal_evidence.get("verified_closure_receipt")
                       if isinstance(card.terminal_evidence, Mapping)
                       else card.terminal_evidence)
            if claimed != recorded or card.fields.get("closure_fact") != self.facts[card.task]:
                return None
            return EvidenceGrant(recorded, "terminal-closure", scope, card.task, task=card.task,
                                 event_ref=None, payload_digest=None)
        claimed = event.data.get("verified_closure_receipt")
        if claimed is None or (claimed != recorded
                               and not self._attested(invocation, card.task, event)):
            return None
        return EvidenceGrant(claimed, "terminal-closure", scope, card.task, task=card.task,
                             event_ref=event.ref, payload_digest=event.evidence.digest)

    def _attested(self, invocation, task, event):
        """Whether every merged head of ``event``'s attempt is independently attested."""
        reader = _external("closure_attestations")
        if reader is None:
            return False
        members = event.data.get("repositories") or (
            {"repository": DISPATCH_REPOSITORY, "head": event.data["head"]},)
        attested = set(reader(invocation))
        return all(ClosureAttestation(event.data["verified_closure_receipt"], task, event.attempt,
                                      member["repository"].lower(), member["head"]) in attested
                   for member in members)


class _UnavailableCapacity:
    def observe_capacity(self, invocation, pool_ref, board_frontiers):
        from otto.dispatch_types import CapacityObservation
        return CapacityObservation(pool_ref, None, None, None, None, "unavailable",
                                   errors=("otto-dev capacity store is not provisioned",))


def _dispatch_boards(workspace):
    from otto.dispatch_types import BoardBinding
    keys = _dispatch_actor_keys(workspace)
    graph = _dispatch_graph(workspace)
    result = []
    for logical, root_issue, scope in DISPATCH_BOARDS:
        result.append(BoardBinding(logical, DISPATCH_REPOSITORY, root_issue, DISPATCH_RUN,
                                   scope, "manager", keys["manager"].session_ref, (),
                                   tuple(s for s in _covered(graph, scope)
                                         if s != scope and not s.startswith("release:"))))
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
        return _dispatch_graph(workspace).operational_owners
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
