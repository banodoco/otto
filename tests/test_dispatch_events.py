"""TD-7 contract fixtures exercise actual HB read and TD ports/reducer."""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import json
import re
import unittest
from unittest.mock import patch, Mock

from otto.packs.boards import boards
from otto.config import DeclarationSourceMap
from otto.declarations import Invocation
from otto.packs.delivery.dispatch_config import parse_manifest
from otto.packs.delivery.dispatch_events import FormError, SCOPE_KINDS, EVENT_KINDS
from otto.packs.delivery.dispatch_ports import AuthorityGrant, EvidenceGrant, CardObservation, DispatchPorts, HBPort, prepare_dispatch_post
from otto.packs.delivery.dispatch_state import read_dispatch
from otto.packs.delivery.dispatch_types import ActorKey, ActorBinding, BoardBinding, Card, CapacityObservation, CapacityReceipt, DispatchIdentity, ScopeGraph, EventRef, utc

FIXTURES = json.loads((Path(__file__).parent / "fixtures/task_dispatch/contract.json").read_text())
CASES = {row["id"]: row for row in FIXTURES["cases"]}
TEMPLATES = FIXTURES["fixture_context"]["positive_form_templates"]
SRC = "fixture/dispatch/manifest.toml"
TASK = "task:alpha/A-1"
RUN = "fixture-run"
REPO = "fixture/workspace"
BOARD = "board:alpha"
BOARD_TYPES = {
    "reserved": "RESERVE", "started": "STARTED", "progress": "PROGRESS",
    "proof": "READY-PROOF", "blocked": "BLOCKED", "answered": "ANSWER",
    "resume-requested": "RESUME", "resume-admitted": "ADMIT",
    "delivery-observed": "DELIVERY", "nudge": "NUDGE", "released": "RELEASE",
    "merged": "MERGED", "terminal-record-confirmed": "TERMINAL",
    "decision-recorded": "DECISION", "decision-revoked": "REVOKED",
    "scope-ask-opened": "REQUEST", "scope-fault-opened": "TOOL-FAULT",
    "scope-ask-resolved": "DECISION", "scope-fault-resolved": "DONE",
}
EXTRA = {name: "Fixture dispatch event" for name in set(BOARD_TYPES.values()) | {"ACK"}
         if name not in boards.DEFAULT_BOARD_TYPES}
EXTRA["RESERVE"] += "\n@body-fields: payload"


def actor_key(ref):
    scope, role, session, generation = ref[6:].split("/")
    return ActorKey("role:" + scope + "/" + role, session, int(generation[1:]))


def task_actors():
    refs = FIXTURES["fixture_context"]["actors"]
    values = list(refs.values()) + [
        "actor:alpha/worker-2/session-worker-2/g1",
        "actor:beta/orchestrator/session-orch-b/g1",
    ]
    result = []
    for ref in values:
        key = actor_key(ref)
        scope, role = key.role_ref[5:].split("/")
        allowed = ("project:" + scope,) if scope != "workspace" else ("project:alpha",)
        aliases = (key.session_ref, f"{scope}-{role}")
        result.append(ActorBinding(key, aliases, "fixture-" + role,
                    role, key.session_ref, allowed, "authority:" + role))
    return tuple(result)


def manifest_raw(pool=False, only_scope=False):
    selected = SCOPE_KINDS if only_scope else EVENT_KINDS
    statuses = ("unheld", "unstarted", "active", "blocked", "proof", "resume-waiting",
                "resume-admitted", "released", "nudged", "chatless", "done")
    live = ["unstarted", "active", "blocked", "proof", "resume-waiting", "resume-admitted",
            "nudged", "chatless"]
    moves = [
        ("reserved", ["unheld", "released"], "unstarted", "dispatch.reserve-worker"),
        ("reserved", ["unheld", "released"], "chatless", "dispatch.reserve-chatless"),
        ("started", ["unstarted"], "active", "dispatch.move-authorized"),
        ("blocked", live, "blocked", "dispatch.move-authorized"),
        ("proof", live, "proof", "dispatch.move-authorized"),
        ("answered", ["blocked", "proof"], "resume-waiting", "dispatch.move-authorized"),
        ("resume-requested", ["blocked", "proof"], "resume-waiting", "dispatch.move-authorized"),
        ("resume-admitted", ["resume-waiting"], "resume-admitted", "dispatch.move-authorized"),
        ("progress", ["active", "nudged", "resume-admitted"], "active", "dispatch.move-authorized"),
        ("progress", ["chatless"], "chatless", "dispatch.move-authorized"),
        ("nudge", ["active", "nudged"], "nudged", "dispatch.move-authorized"),
        ("released", live, "released", "dispatch.move-authorized"),
        ("merged", live, "done", "dispatch.move-authorized"),
        ("terminal-record-confirmed", ["unheld", "released"] + live, "done", "dispatch.move-authorized"),
    ]
    raw = {
        "version": 1,
        "bindings": {"source": SRC, **{n: f"fixture.{n}" for n in
                        ("cards", "actors", "authority", "boards", "proofs")}},
        "scope": {"source": SRC, "workspace": "workspace:fixture",
                  "release_lane_relation": "includes-lane", "lane_project_relation": "includes-project",
                  "task_owner_binding": "fixture.owner"},
        "forms": [{"id": k, "source": SRC, "board_type": BOARD_TYPES[k], "event_kind": k,
                   "schema": f"dispatch.{k}-form", "formatter": f"dispatch.{k}-format"}
                  for k in sorted(selected)],
        "statuses": [{"id": s, "source": SRC, "terminal": s == "done",
                      "next_mover": "dispatch.context-mover", "charge": "dispatch.context-charge"}
                     for s in statuses],
        "moves": [{"id": f"move-{i}", "source": SRC, "event": event, "from": origins,
                   "to": target, "guard": guard}
                  for i, (event, origins, target, guard) in enumerate(moves) if event in selected],
        "readiness": {"source": SRC, "rules": [], "condition_decision": "condition-confirmed"},
        "decision_kinds": [{"id": "condition-confirmed", "source": SRC,
                            "resolver": "dispatch.condition-confirmed",
                            "allowed_gate_ids": ["readiness/manual-1"],
                            "authority": "dispatch.condition-authority"}],
    }
    if pool:
        raw["pools"] = [{"id": "pool:p1", "source": SRC, "routes": ["web"], "limit": 1,
                          "coordinator_binding": "fixture-coordinator", "store": "state/capacity",
                          "custody_lock_dir": "state/custody",
                          "lane_limits": {"lane:alpha": 1}, "new_starts_per_slot": {"lane:alpha": 4}}]
        raw["routes"] = [{"id": "web", "source": SRC, "host": "web-host", "account": "fixture-account",
                           "model_binding": "fixture-model", "allowed_work": ["build"],
                           "capabilities": ["write"], "limit": 1, "state": "available",
                           "fallback": "web"}]
        raw["bindings"]["capacity_observer"] = "fixture.capacity"
    return raw


def make_manifest(pool=False, only_scope=False):
    return parse_manifest(manifest_raw(pool, only_scope), DeclarationSourceMap(SRC, {}))


def fixture_card(task=TASK, **changes):
    actors = FIXTURES["fixture_context"]["actors"]
    values = dict(task=task, source="fixture/cards.md", card_digest="card-v1",
                  source_digest="source-v1", dispatcher=actor_key(actors["dispatcher"]),
                  proof_decider=actor_key(actors["orchestrator"]), location="connector")
    values.update(changes)
    return Card(**values)


def payload(event):
    return {k: deepcopy(v) for k, v in event.items() if k != "observed_source"}


def normalize_e14(event):
    """E14 is a behavior oracle, not a wire-form fixture. Supply its exact
    stop/action/branch facts in the canonical form; never weaken the parser."""
    event = deepcopy(event)
    data = event["data"]
    if event["kind"] == "released":
        event["data"] = {"holder": event["subject"], "reason": data["reason"],
                         "branches": data["repositories"], "notes": data["notes"],
                         "stop_receipt": data["custody_evidence"]}
    elif event["kind"] == "blocked":
        event["data"] = {"gate": data["gate"], "decider": data["decider"],
                         "reason": data["reason"], "needed_action": "answer-ordinary-work",
                         "evidence_refs": data["evidence"]}
    elif event["kind"] == "progress":
        data["evidence_refs"] = data.pop("evidence")
    elif event["kind"] == "resume-requested":
        event["data"] = {"stop_cause": data["stop"], "decider": event["actor"],
                         "instruction_id": event["event_id"], "permitted_scope": data["permitted_scope"]}
    return event


class NativeTransport:
    def __init__(self, comments, root, fail_page=None):
        self.comments = sorted(comments, key=lambda x: x["id"])
        self.root = root
        self.fail_page = fail_page
        self.calls = []

    def __call__(self, endpoint, etag):
        self.calls.append(endpoint)
        if endpoint == f"/repos/{REPO}/issues/{self.root}":
            return boards.FetchResult(200, None, {"number": self.root, "body": "",
                                                    "comments": len(self.comments)})
        match = re.fullmatch(rf"/repos/{REPO}/issues/{self.root}/comments\?per_page=100&page=(\d+)", endpoint)
        if not match:
            raise AssertionError(endpoint)
        page = int(match[1])
        if page == self.fail_page:
            return boards.FetchResult(503, None)
        return boards.FetchResult(200, None, self.comments[(page-1)*100:page*100])


class FakeAuthority:
    def __init__(self, actors, condition=None, evidence=(), scope_fixture=None):
        self.actors = {b.key: b for b in actors}
        self.condition = condition
        self.evidence = {v["id"]: v for v in evidence}
        self.scope_fixture = scope_fixture

    def authorize(self, inv, event, scope):
        binding = self.actors.get(event.actor)
        if binding is None or scope not in binding.scopes:
            return None
        role = binding.header_role
        allowed = {
            "reserved": {"dispatcher"}, "started": {"dispatcher", "worker-1", "worker-2", "orchestrator"},
            "proof": {"worker-1", "worker-2", "orchestrator"},
            "blocked": {"worker-1", "worker-2", "orchestrator"},
            "progress": {"worker-1", "worker-2", "orchestrator"},
            "answered": {"orchestrator"}, "resume-requested": {"orchestrator"},
            "resume-admitted": {"dispatcher"}, "delivery-observed": {"dispatcher"},
            "released": {"dispatcher"}, "nudge": {"orchestrator"}, "merged": {"dispatcher"},
            "terminal-record-confirmed": {"dispatcher"}, "decision-recorded": {"orchestrator"},
            "decision-revoked": {"orchestrator"},
        }
        if event.kind in SCOPE_KINDS:
            records = self.scope_fixture["trusted_actor_bindings"]
            record = next((r for r in records if r["actor"] == event.actor.ref), None)
            action = {"scope-ask-opened": "open-ask", "scope-fault-opened": "open-fault",
                      "scope-ask-resolved": "answer-ask", "scope-fault-resolved": "repair-fault"}[event.kind]
            if not record or action not in record["allowed_actions"]:
                return None
            if event.kind.endswith("-opened"):
                owners = [o for o in self.scope_fixture["owner_bindings"]
                          if o["scope"] == scope and o["owner_role"] == event.data["owner_role"]
                          and o["signal_kind"] == ("unanswered-ask" if action == "open-ask" else "tool-fault")]
                if len(owners) != 1:
                    return None
        elif role not in allowed.get(event.kind, set()):
            return None
        return AuthorityGrant(event.actor, scope, event.kind, event.subject, binding.authority_ref,
                              event.task, event.attempt, event.ref, event.evidence.digest)

    def condition_authority(self, inv, condition):
        return self.condition

    def condition_evidence(self, inv, evidence_ref):
        return self.evidence.get(evidence_ref)

    def condition_predicate(self, inv, name, condition):
        return False


def evidence_refs(event):
    data = event["data"]
    kind = event["kind"]
    if kind == "started":
        return [(kind, data["launch_receipt"])]
    if kind == "proof":
        return [(kind, r.get("receipt", r["run"])) for r in data["repositories"]]
    if kind == "released":
        return [(kind, data["stop_receipt"])]
    if kind == "resume-admitted":
        return [("resume-admission", data["ticket"])]
    if kind == "delivery-observed":
        return [(kind, data["receipt"])]
    return [(kind, ref) for ref in data.get("evidence_refs", ())]


def known_task_events():
    result = []
    for name in ("E01", "E02", "E03", "E04", "E06"):
        result.extend(CASES[name]["input"]["events"])
    result.extend(TEMPLATES.values())
    result.extend(CASES["E10"]["input"]["event_payloads"].values())
    e14 = CASES["E14"]["input"]
    result.extend(normalize_e14(e) for e in e14["common_events"])
    result.extend(normalize_e14(e) for v in e14["variants"] for e in v["append_events"])
    return result


class FakeProofs:
    def __init__(self, extra=(), scope_fixture=None, closure_records=()):
        self.records = {}
        for e in (*known_task_events(), *extra):
            for purpose, ref in evidence_refs(e):
                self.records.setdefault((purpose, ref), []).append((e["task"], e.get("attempt"), e["subject"]))
        self.scope_fixture = scope_fixture
        self.closure_records = set(closure_records) | {
            (TASK, "close-1"), (TASK, "historical-closure-1"),
        }

    def evidence(self, inv, ref, purpose, event, scope):
        if event.kind in SCOPE_KINDS:
            records = self.scope_fixture["evidence_port_records"]
            action = {"scope-fault-opened": "open-fault", "scope-ask-resolved": "answer-ask",
                      "scope-fault-resolved": "repair-fault"}.get(event.kind)
            if not any(r["ref"] == ref and r["scope"] == scope and r["actor"] == event.actor.ref
                       and r["action"] == action and r["subject"]["logical_board"] == event.subject["logical_board"]
                       and r["subject"]["event_id"] == event.subject["event_id"] for r in records):
                return None
        elif (event.task, event.attempt, event.subject) not in self.records.get((purpose, ref), ()):
            return None
        return EvidenceGrant(ref, purpose, scope, event.subject, event.actor, event.task,
                             event.attempt, event.ref, event.evidence.digest)

    def closure(self, inv, card, event):
        task = event.task if event else card.task
        ref = event.data["verified_closure_receipt"] if event else card.terminal_evidence["verified_closure_receipt"]
        if (task, ref) not in self.closure_records:
            return None
        scope = "project:" + task.split("/", 1)[0][5:]
        return EvidenceGrant(ref, "terminal-closure", scope, task, task=task,
                             event_ref=event.ref if event else None,
                             payload_digest=event.evidence.digest if event else None)


class FakeCapacity:
    def __init__(self, receipts=(), revision=8, coverage="complete", used=1, identity="host-a/store@g1",
                 wrong_frontier=False):
        self.receipts, self.revision, self.coverage, self.used = tuple(receipts), revision, coverage, used
        self.identity, self.wrong_frontier = identity, wrong_frontier
        self.calls = []

    def observe_capacity(self, invocation, pool_ref, board_frontiers):
        self.calls.append((pool_ref, board_frontiers))
        return CapacityObservation(pool_ref, self.identity, "fixture-coordinator", 1, self.revision,
                                   self.coverage, ("web",), ("lane:alpha",),
                                   {} if self.wrong_frontier else board_frontiers, self.receipts,
                                   {"slot:alpha/fixture-1": self.used})


def capacity_receipt(raw, *, outcome=None, link=None, attempt=None):
    return CapacityReceipt(raw["operation_id"], raw["allocation_id"], raw["task"], raw["pool"],
                           raw["lane"], raw["route"], raw["worker_binding"], raw["admission_ticket"],
                           raw["expected_event_id"], outcome or raw.get("outcome", raw.get("post_outcome")),
                           attempt or raw.get("attempt"), link if link is not None else raw.get("verified_event_link"),
                           expected_board=BOARD)


class World:
    def __init__(self, events=(), cards=None, *, actors=None, graph=None, retained=(), capacity=None,
                 pool=False, condition=None, condition_evidence=(), stamps=(), now="2026-12-10T11:59:00Z",
                 extra_proofs=(), scope_fixture=None, comments=None, fail_page=None):
        self.scope_fixture = scope_fixture
        self.manifest = make_manifest(pool, only_scope=scope_fixture is not None)
        self.actors = tuple(actors if actors is not None else task_actors())
        self.cards = tuple(cards if cards is not None else (fixture_card(),))
        self.graph = graph or ScopeGraph("workspace:fixture", {"release:fixture": ["lane:alpha"]},
                           {"lane:alpha": ["project:alpha"]},
                           {"project:alpha": [c.task for c in self.cards]},
                           {"project:alpha": ["lane:alpha"]})
        self.identity = DispatchIdentity(REPO, REPO, "b"*40, RUN, utc(now), "fixture-clock")
        self.observation = CardObservation(self.identity, self.graph, self.cards, stamps)
        self.authority = FakeAuthority(self.actors, condition, condition_evidence, scope_fixture)
        self.proofs = FakeProofs(extra_proofs, scope_fixture)
        self.retained = retained
        self.capacity = capacity
        self.root = 900 if scope_fixture is not None else 177
        self.binding = BoardBinding("board:lead" if scope_fixture is not None else BOARD, REPO,
                        self.root, RUN, "release:fixture" if scope_fixture is not None else "project:alpha",
                        "dispatcher", "session-dispatch-a", tuple(b.provider_author for b in self.actors),
                        ("project:alpha",) if scope_fixture is not None else ())
        self.counts = {}
        self.posts = []
        self.native = list(comments) if comments is not None else self.native_comments(events)
        self.fail_page = fail_page

    def native_comments(self, events):
        result = []
        for i, event in enumerate(events, 1001):
            p = payload(event)
            actor = next(b for b in self.actors if b.key.ref == p["actor"])
            message_type = BOARD_TYPES[p["kind"]]
            body = json.dumps(p, sort_keys=True, separators=(",", ":"))
            if message_type == "RESERVE":
                body = "payload: " + body
            reply_to = p["causes"][0] if p["causes"] else None
            msg = boards.BoardMessage(RUN, p["event_id"], actor.header_role, "dispatcher",
                       message_type, reply_to, body, actor.header_session, "session-dispatch-a")
            time = event["observed_source"]["created_at"]
            result.append({"id": i, "body": boards.format_message(msg, extra_types=EXTRA),
                           "user": {"login": actor.provider_author},
                           "created_at": time, "updated_at": time})
        return result

    def _count(self, name, value):
        self.counts[name] = self.counts.get(name, 0) + 1
        return value

    def make_ports(self):
        self.transport = NativeTransport(self.native, self.root, self.fail_page)
        hb = HBPort(boards.ConditionalBoardReader(self.transport, scope="fixture"), EXTRA, self.manifest.forms)
        def observe(binding):
            self._count("board", None)
            return hb.observe(binding)
        def prepare(binding, message, sender):
            self.posts.append(message)
            return hb.prepare(binding, message, sender)
        return DispatchPorts(self.manifest, lambda inv: self._count("cards", self.observation),
                  lambda inv: self._count("actors", self.actors),
                  lambda inv: self._count("boards", (self.binding,)),
                  lambda inv: self._count("authority", self.authority),
                  lambda inv: self._count("proofs", self.proofs), observe, prepare,
                  self.capacity, lambda inv: self._count("retained", self.retained),
                  {"dispatch.reserve-worker": lambda old, new, event: event.data["binding"] is not None,
                   "dispatch.reserve-chatless": lambda old, new, event: event.data["binding"] is None}, EXTRA)

    def read(self):
        self.counts = {}
        return read_dispatch(Invocation("fixture", Path("."), {}), self.make_ports())

    def assert_one_read(self, test):
        test.assertEqual(self.counts, {n: 1 for n in ("cards", "actors", "boards", "authority", "proofs", "board", "retained")})
        test.assertEqual(self.posts, [])

    def sender(self, event):
        return next(b for b in self.actors if b.key.ref == event["actor"])


def scope_world(prefix=None, comments=None):
    row = CASES["E13"]["input"]
    actors = tuple(ActorBinding(actor_key(r["actor"]), (r["mailbox"], r["session"]),
                    r["provider_author"], r["mailbox"], r["session"], tuple(r["allowed_scopes"]),
                    r["authority_ref"]) for r in row["trusted_actor_bindings"])
    if comments is None:
        comments = [{"id": r["comment"], "body": r["body"], "user": {"login": r["provider_author"]},
                     "created_at": r["created_at"], "updated_at": r["created_at"]}
                    for r in row["native_comments"][:prefix]]
    return World(cards=(), actors=actors, scope_fixture=row, comments=comments, now=row["as_of"])


class ContractFixtures(unittest.TestCase):
    def test_E01(self):
        case = CASES["E01"]
        events = deepcopy(case["input"]["events"])
        for variant in (False, True):
            with self.subTest(variant=variant):
                current = deepcopy(events)
                expected = case["expected"]["variant" if variant else "base"]
                if variant:
                    v = case["input"]["variant"]
                    p = next(e for e in current if e["event_id"] == v["replace_event"])
                    p["kind"], p["data"] = v["with_kind"], v["with_data"]
                world = World(current, extra_proofs=current)
                snap = world.read()
                state = snap.tasks[TASK]
                self.assertEqual((state.state, state.next_mover.ref, state.writer_charge,
                                  state.current_stop.event_id),
                                 (expected["state"], expected["next_mover"], expected["writer_charge"], expected["current_stop"]))
                self.assertEqual(state.delivery["resume-r1"]["result"], "accepted")
                world.assert_one_read(self)

    def test_E02(self):
        case = CASES["E02"]
        world = World(case["input"]["events"])
        snap = world.read()
        state = snap.tasks[TASK]
        self.assertEqual(state.state, "active")
        self.assertEqual(state.next_mover.ref, case["expected"]["next_mover"])
        self.assertEqual(state.writer_charge, 1)
        self.assertEqual(sum(e.kind == "started" for e in snap.events), 1)
        self.assertEqual(state.reservation.data["base"], case["expected"]["base"])

    def test_E05(self):
        events = deepcopy(CASES["E04"]["input"]["events"])
        reserve, start = deepcopy(events[0]), deepcopy(events[1])
        holder = CASES["E05"]["input"]["current_holder"]
        reserve.update(event_id="reserve-a2", attempt="reserve-a2", subject=holder)
        reserve["data"].update(holder=holder, binding="worker-2/g1", operation_id="claim-a2", admission_ticket="ticket-a2")
        reserve["observed_source"]["created_at"] = "2026-12-10T10:01:00Z"
        start.update(event_id="start-a2", attempt="reserve-a2", actor=holder, subject=holder, causes=["reserve-a2"])
        start["data"]["binding"] = "worker-2/g1"
        start["observed_source"]["created_at"] = "2026-12-10T10:02:00Z"
        stale, wrong = deepcopy(events[-1]), deepcopy(events[-1])
        stale["event_id"] = "stale-release"
        stale["observed_source"]["created_at"] = "2026-12-10T10:03:00Z"
        wrong.update(event_id="wrong-holder-release", attempt="reserve-a2", causes=["reserve-a2"])
        wrong["observed_source"]["created_at"] = "2026-12-10T10:04:00Z"
        events.extend((reserve, start, stale, wrong))
        snapshot = World(events, extra_proofs=events).read()
        self.assertEqual(snapshot.tasks[TASK].state, "active")
        self.assertEqual(snapshot.tasks[TASK].writer_charge, 1)
        self.assertEqual(snapshot.tasks[TASK].holder.ref, holder)
        self.assertFalse({"stale-release", "wrong-holder-release"} & {e.event_id for e in snapshot.events})
        self.assertTrue({"stale-attempt", "holder-mismatch"} <= {f.code for f in snapshot.findings})

    def test_E07(self):
        world = World()
        ports = world.make_ports()
        reserve = payload(CASES["E01"]["input"]["events"][0])
        proof = payload(CASES["E01"]["input"]["events"][5])
        with patch("otto.effects.logical_board_comment", return_value=object()) as provider:
            for bad in (proof, {**reserve, "invented": 1},
                        {**reserve, "data": {**reserve["data"], "base": 17}},
                        {**reserve, "data": {**reserve["data"], "foreign": "x"}}):
                with self.subTest(bad=bad):
                    with self.assertRaises(FormError) as err:
                        prepare_dispatch_post(ports, world.binding, "RESERVE", bad,
                            world.sender(reserve), to_role="dispatcher", to_session="session-dispatch-a")
                    self.assertIn("/", str(err.exception))
                    self.assertEqual(world.posts, [])
                    provider.assert_not_called()
            self.assertEqual(reserve["data"], CASES["E07"]["input"]["positive_counterpart"]["payload"])
            prepare_dispatch_post(ports, world.binding, "RESERVE", reserve, world.sender(reserve),
                                  to_role="dispatcher", to_session="session-dispatch-a")
            self.assertEqual(len(world.posts), 1)
            provider.assert_called_once()
            self.assertTrue(world.posts[0].body.startswith("payload: "))

    def test_E10(self):
        inputs = CASES["E10"]["input"]["event_payloads"]
        world = World([inputs["original"]])
        original = world.read()
        self.assertEqual(len(original.events), 1)
        world.retained = original.retained_evidence
        replay = world.read()
        self.assertEqual(len(replay.events), 1)
        self.assertEqual(original.events[0].evidence.digest, replay.events[0].evidence.digest)
        edit = World([inputs["edited"]]).native[0]
        edit["updated_at"] = "2026-12-10T10:00:00Z"
        world.native = [edit]
        conflict = world.read()
        self.assertEqual(conflict.tasks[TASK].readiness, "CHECK")
        self.assertEqual(conflict.events[0].data["base"], inputs["original"]["data"]["base"])
        self.assertEqual(conflict.events[0].evidence, original.events[0].evidence)
        self.assertIn("event-identity-conflict", {f.code for f in conflict.findings})
        self.assertEqual(conflict.retained_evidence[0].body, original.retained_evidence[0].body)
        self.assertEqual(world.posts, [])
        for updated in ("2026-12-10T10:00:00Z", None):
            fresh = World(comments=[{**edit, "updated_at": updated}])
            snap = fresh.read()
            self.assertEqual(snap.events, ())
            self.assertEqual(snap.tasks[TASK].readiness, "CHECK")
            self.assertIsNone(snap.tasks[TASK].attempt)
            self.assertIn("event-provenance-unknown", {f.code for f in snap.findings})
            fresh.assert_one_read(self)
        for key in ("correction", "wrong_actor", "missing_cause", "missing_reply"):
            with self.subTest(key=key):
                correction = inputs["correction"] if key == "missing_reply" else inputs[key]
                fresh = World([inputs["original"], correction])
                if key == "missing_reply":
                    fresh.native[1]["body"] = fresh.native[1]["body"].replace("reply_to: reserve-a1", "reply_to: none")
                snap = fresh.read()
                expected = ["reserve-a1", "release-a1"] if key == "correction" else ["reserve-a1"]
                self.assertEqual([e.event_id for e in snap.events], expected)
                self.assertEqual(snap.tasks[TASK].state, "released" if key == "correction" else "unstarted")
                fresh.assert_one_read(self)

    def test_E12(self):
        base = deepcopy(CASES["E02"]["input"]["events"])
        foreign = deepcopy(CASES["E03"]["input"]["events"][-1])
        foreign.update(task="task:alpha/A-10", attempt="reserve-a10", event_id="foreign-merge", causes=[])
        resume = deepcopy(CASES["E01"]["input"]["events"][3])
        resume["causes"] = ["missing-stop"]
        base.extend((foreign, resume))
        cards = [fixture_card(dependencies=("task:alpha/A-2",)),
                 fixture_card("task:alpha/A-2", dependencies=(TASK,)), fixture_card("task:alpha/A-10")]
        snap = World(base, cards=cards).read()
        self.assertEqual(snap.tasks[TASK].state, "active")
        self.assertEqual(snap.tasks[TASK].readiness, "CHECK")
        self.assertTrue({"cause-unresolved", "dependency-cycle"} <= {f.code for f in snap.findings})
        self.assertNotIn("foreign-merge", [e.event_id for e in snap.events])

    def test_E13(self):
        case = CASES["E13"]
        for expected in case["expected"]["checkpoints"]:
            with self.subTest(prefix=expected["prefix"]):
                world = scope_world(expected["prefix"])
                snap = world.read()
                self.assertEqual([e.event_id for e in snap.events], expected["accepted_event_ids"])
                self.assertEqual([f.event_id for f in snap.findings], expected["diagnostic_event_ids"])
                self.assertEqual([s.subject.event_id for s in snap.scope_signals if s.resolution is None], expected["open"])
                self.assertEqual([s.subject.event_id for s in snap.scope_signals if s.resolution is not None], expected["resolved"])
                for signal in snap.scope_signals:
                    root = case["expected"]["roots"]["ask" if signal.signal_kind == "unanswered-ask" else "fault"]
                    self.assertEqual(list(signal.identity), root["identity"])
                    self.assertEqual(signal.owner_role, root["owner_role"])
                    self.assertEqual(signal.opening_native.comment, root["opening_native"]["comment"])
                    self.assertEqual(signal.opening_actor.ref, root["opening_actor"])
                    self.assertEqual(signal.opening_authority, root["opening_authority"])
                    self.assertEqual(signal.owner_authority, root["owner_authority"])
                    self.assertEqual(signal.coverage, "complete")
                    if signal.resolution:
                        self.assertEqual(signal.resolution.event_id,
                            case["expected"]["resolved_roots"]["ask" if signal.signal_kind == "unanswered-ask" else "fault"]["resolution"]["event"]["event_id"])
                self.assertEqual(dict(snap.tasks), {})
                self.assertEqual(dict(snap.allocations), {})
                world.assert_one_read(self)
        world = scope_world(2)
        world.native.append({**world.native[-1], "id": 9200})
        self.assertEqual(len(world.read().scope_signals), 2)
        full = scope_world(12)
        ports = full.make_ports()
        with patch("otto.effects.logical_board_comment") as provider:
            for mutation in case["input"]["negative_form_mutations"]:
                raw = next(c["body"] for c in case["input"]["native_comments"]
                           if f"message_id: {mutation['base_event']}\n" in c["body"])
                msg = boards.parse_message(raw, extra_types=EXTRA)
                p = json.loads(msg.body)
                p.update(mutation.get("add", {}))
                p.update(mutation.get("replace", {}))
                for field in mutation.get("remove", []):
                    p.pop(field)
                with self.assertRaises(FormError):
                    prepare_dispatch_post(ports, full.binding, msg.message_type, p, full.sender(p),
                                          to_role=msg.to_role, to_session=msg.to_session)
            self.assertEqual(full.posts, [])
            provider.assert_not_called()

    def test_E14(self):
        row = CASES["E14"]["input"]
        expected = {v["id"]: v for v in CASES["E14"]["expected"]["variants"]}
        receipts = {r["operation_id"]: r for r in row["capacity_receipts"]}
        for variant in row["variants"]:
            with self.subTest(variant=variant["id"]):
                # Native replay uses a new native observation of the exact
                # same logical message, not two copies of one native ID.
                events = [normalize_e14(e) for e in row["common_events"] + variant["append_events"]]
                capacity = FakeCapacity([capacity_receipt(receipts[id]) for id in variant["receipt_ids"]],
                                        revision=variant["store_revision"], used=variant["used_starts"])
                world = World(events, cards=[fixture_card(), fixture_card("task:alpha/B-1")],
                              capacity=capacity, pool=True, now=row["as_of"], extra_proofs=events)
                snapshot = world.read()
                state, pool = snapshot.tasks[TASK], snapshot.allocations["pool:p1"]
                want = expected[variant["id"]]
                self.assertEqual(state.state, want["a_state"])
                self.assertEqual(state.holder.ref, want["a_holder"])
                self.assertEqual(state.next_mover.ref, want["a_next_mover"])
                self.assertEqual(state.current_stop.event_id if state.current_stop else None, want["a_current_stop"])
                self.assertEqual(state.possible_writer, want["a_observed_possible_writer"])
                self.assertEqual(state.writer_charge, want["a_writer_charge"])
                self.assertEqual(state.allocation_unknown_reason, want["allocation_unknown_reason"])
                self.assertEqual((pool.active, pool.reserved, pool.unknown, pool.total_charge, pool.free),
                    tuple(want[k] for k in ("active", "reserved", "unknown", "total_charge", "free")))
                self.assertEqual(sorted(c.allocation_id for c in pool.charges), sorted(want["charge_ids"]))
                self.assertEqual(len(capacity.calls), 1)
                world.assert_one_read(self)

    def test_positive_forms_expand_and_refuse_missing_evidence(self):
        e01 = CASES["E01"]["input"]["events"]
        e03 = CASES["E03"]["input"]["events"]
        e04 = CASES["E04"]["input"]["events"]
        traces = [e01[:i] for i in range(1, len(e01)+1)] + [e03, e04,
                  e01[:2] + [TEMPLATES["progress"]], e01[:3] + [TEMPLATES["answered"]],
                  e01[:2] + [TEMPLATES["nudge"]],
                  e03[:3] + [TEMPLATES["terminal-record-confirmed"]],
                  e03[:3] + [TEMPLATES["decision-recorded"]],
                  e03[:3] + [TEMPLATES["decision-recorded"], TEMPLATES["decision-revoked"]]]
        kinds = set()
        missing = {
            "reserved": [("data", "holder"), ("data", "base"), ("data", "route"), ("data", "operation_id")],
            "started": [("data", "launch_receipt")],
            "progress": [("data", "evidence_refs")],
            "proof": [("data", "repositories", 0, "branch")],
            "blocked": [("data", "gate"), ("data", "needed_action"), ("data", "evidence_refs")],
            "answered": [("data", "stop_cause"), ("data", "decider"), ("data", "decision_id")],
            "resume-requested": [("data", "stop_cause"), ("data", "instruction_id")],
            "resume-admitted": [("data", "ticket")],
            "delivery-observed": [("data", "content_digest"), ("data", "receipt")],
            "nudge": [("attempt",)],
            "released": [("data", "reason"), ("data", "branches", 0, "branch")],
            "merged": [("data", "head"), ("data", "verified_closure_receipt")],
            "terminal-record-confirmed": [("data", "accepted_heads"), ("data", "verified_closure_receipt")],
            "decision-recorded": [("data", "decision_id"), ("data", "gate"), ("data", "evidence_refs")],
            "decision-revoked": [("data", "decision_id"), ("data", "reason"), ("data", "evidence_refs")],
        }
        for trace in traces:
            last = trace[-1]
            kind = last["kind"]
            with self.subTest(kind=kind):
                world = World(trace)
                snap = world.read()
                self.assertIn(last["event_id"], [e.event_id for e in snap.events])
                ports = world.make_ports()
                kinds.add(kind)
                with patch("otto.effects.logical_board_comment") as provider:
                    for path in [("subject",), *missing[kind]]:
                        bad = payload(last)
                        target = bad
                        for part in path[:-1]:
                            target = target[part]
                        del target[path[-1]]
                        with self.assertRaises(FormError) as error:
                            prepare_dispatch_post(ports, world.binding, BOARD_TYPES[kind], bad,
                                 world.sender(last), to_role="dispatcher", to_session="session-dispatch-a")
                        self.assertIn("/" + "/".join(map(str, path)), str(error.exception))
                    provider.assert_not_called()
                    self.assertEqual(world.posts, [])
        self.assertEqual(kinds, EVENT_KINDS - SCOPE_KINDS)
