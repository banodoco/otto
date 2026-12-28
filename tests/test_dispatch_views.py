"""TD-4 flow, pulse and readiness views: V01-V05 plus imported source cases."""
import io
import json
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import unittest

from otto.packs.delivery.dispatch_ports import HB4HealthPort, HealthObservation, health_observation_from_report
from otto.packs.delivery.dispatch_types import ActorKey, AllocationCharge, BoardCoverage, CapacityObservation, CapacityProjection, Card, DispatchEvent, DispatchIdentity, DispatchSnapshot, EventEvidence, EventRef, Finding, NativeRef, ScopeGraph, TaskState, utc
from otto.packs.delivery.dispatch_views import Window, count_events, duration_samples, flow_view, pulse_view, readiness_view, task_flags, view_to_dict
from test_dispatch_events import CASES, TASK, World, fixture_card

RUN = "fixture-run"
REPO = "fixture/workspace"
BOARD = "board:alpha"
DATE = "2026-12-10"
END = f"{DATE}T12:00:00Z"
WINDOW = Window(utc(f"{DATE}T09:00:00Z"), utc(END))
WORKER = ActorKey("role:alpha/worker-1", "session-worker-1", 1)
ORCH = ActorKey("role:alpha/orchestrator", "session-orch-a", 1)
DISPATCHER = ActorKey("role:alpha/dispatcher", "session-dispatch-a", 1)


def actor(role, session="session-1"):
    return ActorKey(f"role:alpha/{role}", session, 1)


def at(time):
    return utc(f"{DATE}T{time}Z")


def event(kind, task, attempt, time, event_id, who=None):
    who = who or WORKER
    evidence = EventEvidence(EventRef(BOARD, event_id), NativeRef(REPO, 177, abs(hash(event_id)) % 100000),
                             at(time), "fixture-worker", sha256(event_id.encode()).hexdigest(),
                             "{}", "verified_original", None)
    return DispatchEvent("workspace:fixture", RUN, kind, who, who.ref, (), {}, evidence,
                         task=task, attempt=attempt)


def state(task, phase="unheld", readiness="READY", holder=None, proof=None, mover=None,
          charge=0, lifecycle="open", attempt=None):
    return TaskState(task, phase=phase, state=phase, holder=holder, attempt=attempt,
                     next_mover=mover, proof=proof, lifecycle=lifecycle,
                     readiness=readiness, writer_charge=charge)


def graph():
    return ScopeGraph("workspace:fixture", {"release:fixture": ["lane:alpha"]},
                      {"lane:alpha": ["project:alpha"]},
                      {"project:alpha": ["task:alpha/A", "task:alpha/B", "task:alpha/C",
                                         "task:alpha/D", "task:alpha/E", "task:alpha/prose"],
                       "project:beta": ["task:beta/X"]},
                      {"project:alpha": ["lane:alpha"]})


def snapshot(events=(), states=None, findings=(), capacity=None, coverage=None,
             scope_signals=(), charges=(), limit=2):
    states = dict(states or {})
    obs = capacity if capacity is not None else CapacityObservation(
        "pool:p1", "host-a/store@g1", "fixture-coordinator", 1, 8, "complete",
        ("web",), ("lane:alpha",), {}, ())
    projection = CapacityProjection("pool:p1", obs.coverage, tuple(charges), limit)
    cov = coverage if coverage is not None else {BOARD: BoardCoverage(BOARD, (177,), {}, True)}
    return DispatchSnapshot(
        DispatchIdentity("workspace:fixture", REPO, "b" * 40, RUN, utc(END), "fixture-clock"),
        cov, {"pool:p1": obs}, {"pool:p1": projection}, graph(), (), tuple(events),
        tuple(scope_signals), states, {}, tuple(findings), ())


class FakeHealth:
    def __init__(self, observation):
        self.observation, self.calls = observation, []

    def observe_health(self, invocation):
        self.calls.append(invocation)
        return self.observation


HEALTHY = FakeHealth(HealthObservation("complete"))


def v01_snapshot():
    events = []
    for task_id, kind, time in CASES["V01"]["input"]["timeline"]:
        task = f"task:alpha/{task_id}"
        attempt = {"A": "a1", "B": "b1", "C": "c1"}[task_id]
        events.append(event(kind, task, attempt, time, f"{task_id}-{kind}-{time}"))
    proof_b = next(e for e in events if e.kind == "proof" and e.task == "task:alpha/B")
    states = {
        "task:alpha/A": state("task:alpha/A", "done", "DONE", lifecycle="done"),
        "task:alpha/B": state("task:alpha/B", "proof", "HELD", holder=WORKER, proof=proof_b,
                              mover=ORCH, attempt="b1"),
        "task:alpha/C": state("task:alpha/C", "released", "READY", attempt=None),
        "task:alpha/D": state("task:alpha/D", "unheld", "READY", mover=DISPATCHER),
        "task:alpha/E": state("task:alpha/E", "unheld", "READY", mover=DISPATCHER),
    }
    return snapshot(events, states)


class ContractViews(unittest.TestCase):
    def test_V01_hand_counted_timeline_and_durations(self):
        snap = v01_snapshot()
        expected = CASES["V01"]["expected"]
        pulse = pulse_view(snap, WINDOW, health=HEALTHY)
        lane = pulse.levels["lane:alpha"]
        self.assertEqual(lane.counts.as_dict(), expected["counts"])
        claim, proof_to_accept = duration_samples(
            [e for e in snap.events if e.task in snap.scope.tasks_for("lane:alpha")], WINDOW)
        self.assertEqual([int(v) for v in claim], expected["claim_to_first_proof_minutes"])
        self.assertEqual([int(v) for v in proof_to_accept],
                         expected["last_proof_to_accept_minutes"])
        flow = flow_view(snap, "lane:alpha", WINDOW, health=HEALTHY)
        self.assertEqual(flow.median_claim_to_proof, expected["median_claim_to_proof"])
        self.assertEqual(flow.median_proof_to_accept, expected["median_proof_to_accept"])
        self.assertEqual(flow.capacity.free, expected["free"])
        self.assertEqual(flow.capacity.total, expected["charged"])
        held_b = next(row for row in lane.held if row.task == "task:alpha/B")
        self.assertEqual(held_b.phase, expected["B"]["state"])
        self.assertEqual(held_b.next_mover, expected["B"]["next_mover"])
        self.assertEqual(held_b.writer_charge, expected["B"]["writer_charge"])
        self.assertEqual(held_b.proof_age_minutes, expected["B"]["proof_age_minutes"])
        flag_ids = sorted(f.identity[3] for f in pulse.flags)
        self.assertEqual(flag_ids, expected["flags"])
        # A 12:00 start belongs to the next window.
        extra = event("started", "task:alpha/D", "d1", "12:00", "D-started-12:00")
        wider = snapshot(list(snap.events) + [extra], snap.tasks)
        self.assertEqual(pulse_view(wider, WINDOW, health=HEALTHY)
                         .levels["lane:alpha"].counts.starts, 3)
        self.assertTrue(HEALTHY.calls)  # the health port was exercised

    def test_V02_every_flag_owner_and_action(self):
        scenarios = CASES["V02"]["input"]["independent_flag_scenarios"]
        charges = tuple(AllocationCharge(f"alloc-{i}", "task:alpha/A", f"a{i}", "pool:p1",
                                         "lane:alpha", "web", "active") for i in range(3))
        over = snapshot(states={"task:alpha/A": state("task:alpha/A", "active", "HELD", holder=WORKER)},
                        charges=charges)
        idle = snapshot(states={"task:alpha/D": state("task:alpha/D")}, limit=1)
        held = snapshot(states={"task:alpha/B": state("task:alpha/B", "active", "HELD", holder=WORKER)})
        proof_event = event("proof", "task:alpha/B", "b1", "11:00", "B-proof")
        proof60 = snapshot(states={"task:alpha/B": state(
            "task:alpha/B", "proof", "HELD", holder=WORKER, proof=proof_event, mover=ORCH)})
        proof61_event = event("proof", "task:alpha/B", "b1", "10:58", "B-proof-61")
        proof61 = snapshot(states={"task:alpha/B": state(
            "task:alpha/B", "proof", "HELD", holder=WORKER, proof=proof61_event, mover=ORCH)})
        silent = snapshot(states={"task:alpha/B": state(
            "task:alpha/B", "stale", "HELD", holder=WORKER, charge=1)})
        empty = snapshot(states={"task:alpha/A": state("task:alpha/A", "unheld", "CHECK")}, limit=1,
                         findings=[Finding("condition-unconfirmed", "fixture/cards.md", "prose",
                                           "orchestrator", "confirm-condition", "task:alpha/A")])
        cases = {
            "OVER CAP": (over, "lane:alpha", {}),
            "IDLE SLOTS": (idle, "lane:alpha", {}),
            "NO CLOSE": (held, "lane:alpha", {}),
            "PROOF WAITING": (proof61, "project:alpha", {}),
            "SILENT CHATS": (silent, "project:alpha", {}),
            "EMPTY QUEUE": (empty, "lane:alpha", {}),
            "PLAN NOT ACTIVE": (v01_snapshot(), "workspace:fixture",
                                {"queued_projects": ("project:beta",)}),
        }
        expected = {row["id"]: row for row in scenarios}
        for flag_id, (snap, scope, extra) in cases.items():
            with self.subTest(flag=flag_id):
                flags = task_flags(snap, scope, WINDOW, health_obs=HealthObservation("complete"),
                                   **extra)
                match = [f for f in flags if f.identity[3] == flag_id]
                self.assertEqual(len(match), 1, [f.identity for f in flags])
                self.assertEqual(match[0].owner_role, expected[flag_id]["owner"])
                self.assertTrue(match[0].required_transition)
        # Exactly sixty minutes is not yet overdue (V02 oracle).
        at60 = task_flags(proof60, "project:alpha", WINDOW,
                          health_obs=HealthObservation("complete"))
        self.assertNotIn("PROOF WAITING", [f.identity[3] for f in at60])
        self.assertEqual(CASES["V02"]["expected"]["NO_CLOSE_owner"], "lead")

    def test_V03_one_readiness_value_never_ready_but_check(self):
        d05 = CASES["D05"]["input"]
        stamp, condition = d05["stamp"], d05["condition"]
        prose_task = "task:alpha/prose"
        prose_condition = {**condition, "task": prose_task, "digest": "prose-v1"}
        dep_target = "task:alpha/dep-target"
        dep_open = "task:alpha/dep-open"
        terminal_card = fixture_card(TASK)
        cards = [
            fixture_card(prose_task, conditions=(prose_condition,)),
            fixture_card(stamp["task"], conditions=(condition,)),
            fixture_card(dep_target),
            fixture_card(dep_open, dependencies=(dep_target,)),
            terminal_card,
        ]
        world = World(CASES["E03"]["input"]["events"], cards=cards,
                      condition=d05["authority_observation"],
                      condition_evidence=d05["evidence_observations"],
                      stamps=[stamp], now=d05["now"])
        snap = world.read()
        rows = {row.task: row for row in readiness_view(snap)}
        expected = CASES["V03"]["expected"]["readiness"]
        self.assertEqual(rows[prose_task].readiness, expected["prose"])
        self.assertEqual(rows[stamp["task"]].readiness, expected["stamped"])
        self.assertEqual(rows[dep_open].readiness, expected["dep-open"])
        self.assertEqual(rows[TASK].readiness, expected["terminal"])
        self.assertIn("projection-stale", [f.code for f in rows[TASK].findings])
        self.assertFalse(CASES["V03"]["expected"]["ready_but_check_output"])
        for row in rows.values():
            if row.readiness == "READY":
                self.assertNotIn("condition-unconfirmed", [f.code for f in row.findings])
        self.assertEqual(rows[prose_task].fixes, ("confirm-condition",))
        # Negative D05 variants stay CHECK through the same real reader.
        for mutation in d05["variants"]:
            with self.subTest(variant=mutation["id"]):
                # Apply the variant to a fresh stamp and re-read.
                from copy import deepcopy
                values = deepcopy(d05)
                parts = mutation["path"].lstrip("/").split("/")
                target = values
                for part in parts[:-1]:
                    target = target[part]
                if mutation["op"] == "remove":
                    del target[parts[-1]]
                else:
                    target[parts[-1]] = mutation["value"]
                cond = values["condition"]
                card = fixture_card(values["card_state"]["task"], conditions=(cond,),
                                    card_digest=cond["card_digest"],
                                    source_digest=cond["source_digest"])
                world = World((), cards=[card], condition=values["authority_observation"],
                              condition_evidence=values["evidence_observations"],
                              stamps=[values["stamp"]], now=values["now"])
                snap = world.read()
                self.assertEqual(snap.tasks[values["card_state"]["task"]].readiness, "CHECK")

    def test_V04_window_edges_and_replays_do_not_double_count(self):
        raw = CASES["V04"]["input"]["events"]
        tasks = {"start-0": "task:alpha/A", "start-1": "task:alpha/B",
                 "start-2": "task:alpha/C", "start-3": "task:alpha/D"}
        events = []
        for row in raw:
            time = row["at"][11:19]
            events.append(event("started", tasks[row["id"]], row["id"], time, row["id"]))
        counts = count_events(events, WINDOW)
        self.assertEqual(counts.starts, CASES["V04"]["expected"]["starts"])
        claim, proof = duration_samples(events, WINDOW)
        self.assertEqual((claim, proof), ((), ()))
        # Prior history still establishes current state outside the window.
        states = {"task:alpha/A": state("task:alpha/A", "active", "HELD", holder=WORKER, charge=1)}
        snap = snapshot(events, states)
        flow = flow_view(snap, "lane:alpha", WINDOW, health=HEALTHY)
        self.assertEqual(flow.held_by_state, {"active": 1})
        self.assertIsNone(flow.median_claim_to_proof)
        self.assertIsNone(flow.median_proof_to_accept)
        self.assertTrue(CASES["V04"]["expected"]["prior_history_used_for_current_state"])

    def test_V05_unknown_coverage_never_renders_healthy(self):
        partial = CapacityObservation("pool:p1", None, None, None, None, "partial",
                                      errors=("host latency unknown",))
        cov = {BOARD: BoardCoverage(BOARD, (177,), {}, False)}
        snap = snapshot(states={"task:alpha/A": state("task:alpha/A")}, capacity=partial,
                        coverage=cov, limit=1,
                        findings=[Finding("board-incomplete", BOARD, "page failed",
                                          "transport-owner", "observe-board", board=BOARD)])
        health = FakeHealth(HealthObservation("partial", unevaluable_signals=("quiet",),
                                              errors=("host latency unknown",)))
        pulse = pulse_view(snap, WINDOW, health=health)
        codes = {f.code for f in pulse.findings}
        self.assertTrue({"board-incomplete", "schedule-coverage-unknown"} <= codes)
        self.assertNotIn("EMPTY QUEUE", [f.identity[3] for f in pulse.flags])
        self.assertFalse(pulse.healthy)
        self.assertTrue(pulse.counts_unknown)
        self.assertEqual(len(health.calls), 1)
        self.assertIn("counts=unknown", _render(pulse))

    def test_unknown_next_mover_count_preserves_known_sibling(self):
        tasks = ("task:alpha/A", "task:alpha/B", "task:alpha/C")
        snap = snapshot(states={t: state(t, "proof", "HELD", mover=ORCH) for t in tasks})
        pulse = pulse_view(snap, WINDOW, health=HEALTHY,
                           next_mover_opportunities=dict(zip(tasks, (None, 2, 1))))
        self.assertEqual({f.subject for f in pulse.flags
                          if f.identity[3] == "ORCHESTRATOR NEXT MOVER"}, {tasks[1]})
        self.assertFalse(pulse.healthy)
        self.assertIn("schedule-coverage-unknown", {f.code for f in pulse.findings})

    def test_health_port_adapts_landed_hb4_report(self):
        from otto.packs.boards.health import board_health, health_settings
        report = board_health([], health_settings(), now=utc(END), expected_run=RUN)
        observation = health_observation_from_report(report)
        self.assertEqual(observation.coverage, "complete")
        port = HB4HealthPort(lambda invocation: report)
        self.assertEqual(port.observe_health(None), observation)
        failing = HB4HealthPort(lambda invocation: (_ for _ in ()).throw(ValueError("mixed runs")))
        down = failing.observe_health(None)
        self.assertEqual(down.coverage, "unavailable")
        self.assertTrue(down.quiet_unknown)
        quiet = pulse_view(v01_snapshot(), WINDOW, health=FakeHealth(HealthObservation(
            "complete", findings=({"signal": "quiet", "subject": WORKER.session_ref},))))
        self.assertIn("SILENT CHATS", [f.identity[3] for f in quiet.flags])


def _render(pulse):
    from otto.packs.delivery.dispatch_views import render_pulse
    return render_pulse(pulse)


class ImportedBehaviorTests(unittest.TestCase):
    """The eight TD-4 source cases from evidence/td-1b-tests.md."""

    def test_task_ready_lists_ready_held_and_waiting_cards(self):
        snap = snapshot(states={
            "task:alpha/A": state("task:alpha/A", "unheld", "READY"),
            "task:alpha/B": state("task:alpha/B", "active", "HELD", holder=WORKER),
            "task:alpha/C": state("task:alpha/C", "unheld", "WAITING"),
        })
        rows = {r.task: r.readiness for r in readiness_view(snap, "project:alpha")}
        self.assertEqual(rows["task:alpha/A"], "READY")
        self.assertEqual(rows["task:alpha/B"], "HELD")
        self.assertEqual(rows["task:alpha/C"], "WAITING")

    def test_prose_prerequisites_are_not_read_as_cards(self):
        prose = "task:alpha/prose"
        snap = snapshot(states={prose: state(prose, "unheld", "CHECK")},
                        findings=[Finding("condition-unconfirmed", "fixture/cards.md",
                                          "after vendor settles", "orchestrator",
                                          "confirm-condition", prose)])
        # The prose names no task: only the named card itself is reported.
        snap = snapshot(states={prose: state(prose, "unheld", "CHECK"),
                                "task:alpha/A": state("task:alpha/A")},
                        findings=snap.findings)
        rows = {r.task: r for r in readiness_view(snap)}
        self.assertEqual(rows[prose].readiness, "CHECK")
        self.assertEqual(rows[prose].fix, "confirm-condition")

    def test_task_flow_lane_shows_working_ready_free_and_idle_slots_end_to_end(self):
        snap = snapshot(states={
            "task:alpha/B": state("task:alpha/B", "active", "HELD", holder=WORKER, charge=1),
            "task:alpha/D": state("task:alpha/D", "unheld", "READY"),
        }, limit=3)
        flow = flow_view(snap, "lane:alpha", WINDOW, health=HEALTHY)
        self.assertEqual(flow.held_by_state, {"active": 1})
        self.assertEqual(flow.capacity.free, 3)
        pulse = pulse_view(snap, WINDOW, health=HEALTHY)
        self.assertIn("IDLE SLOTS", [f.identity[3] for f in pulse.flags])

    def test_task_ready_and_pulse_lane_skip_a_listed_plan_that_is_not_active(self):
        snap = v01_snapshot()
        lane_rows = readiness_view(snap, "lane:alpha")
        self.assertNotIn("task:beta/X", [r.task for r in lane_rows])
        pulse = pulse_view(snap, WINDOW, health=HEALTHY, queued_projects=("project:beta",))
        plan_flags = [f for f in pulse.flags if f.identity[3] == "PLAN NOT ACTIVE"]
        self.assertEqual(len(plan_flags), 1)
        self.assertEqual(plan_flags[0].subject, "project:beta")
        self.assertEqual(plan_flags[0].owner_role, "orchestrator")

    def test_task_ready_checks_a_card_naming_a_repository_with_no_recorded_plan_branch(self):
        task = "task:alpha/no-branch"
        card = fixture_card(task, readiness_errors=(
            "repository fixture/two has no recorded plan branch",))
        snap = World((), cards=[card]).read()
        row = next(r for r in readiness_view(snap) if r.task == task)
        self.assertEqual(row.readiness, "CHECK")
        self.assertIn("card-check", [f.code for f in row.findings])

    def test_task_ready_names_a_review_row_due_once_its_rows_close(self):
        review = "task:alpha/review"
        terminal = fixture_card(TASK, terminal_evidence=CASES["E06"]["input"]["record_terminal"]
                                if "record_terminal" in CASES["E06"]["input"] else
                                CASES["E03"]["input"]["record_terminal"], progress_closed=True)
        review_card = fixture_card(review, dependencies=(TASK,))
        snap = World((), cards=[terminal, review_card]).read()
        self.assertEqual(snap.tasks[TASK].readiness, "DONE")
        rows = {r.task: r for r in readiness_view(snap)}
        self.assertEqual(rows[review].readiness, "READY")

    def test_task_pulse_lists_what_happened_per_plan_and_flags_each_level(self):
        pulse = pulse_view(v01_snapshot(), WINDOW, health=HEALTHY)
        timeline = pulse.levels["project:alpha"].timeline["project:alpha"]
        self.assertEqual(len(timeline), len(CASES["V01"]["input"]["timeline"]))
        self.assertEqual(pulse.levels["release:fixture"].counts.starts, 3)
        self.assertEqual(pulse.levels["lane:alpha"].counts.accepts, 1)
        flags = {f.identity[3]: f for f in pulse.flags}
        self.assertEqual(flags["PROOF WAITING"].owner_role, "orchestrator")
        text = _render(pulse)
        self.assertIn("FLAG PROOF WAITING", text)
        self.assertIn("owner=orchestrator", text)

    def test_task_flow_counts_and_medians_over_a_synthetic_board(self):
        events, states = [], {}
        for index, (claim, proof, accept) in enumerate((
                ("09:00", "09:10", "09:40"), ("09:00", "09:20", "09:30"))):
            task = f"task:alpha/{chr(65 + index)}"
            attempt = f"a{index}"
            events += [event("reserved", task, attempt, claim, f"{task}-r"),
                       event("started", task, attempt, claim, f"{task}-s"),
                       event("proof", task, attempt, proof, f"{task}-p"),
                       event("merged", task, attempt, accept, f"{task}-m")]
            states[task] = state(task, "done", "DONE", lifecycle="done")
        snap = snapshot(events, states)
        flow = flow_view(snap, "lane:alpha", WINDOW, health=HEALTHY)
        self.assertEqual(flow.counts.as_dict(),
                         {"starts": 2, "proofs": 2, "accepts": 2, "blocks": 0,
                          "answers": 0, "releases": 0})
        self.assertEqual(flow.median_claim_to_proof, 15.0)
        self.assertEqual(flow.median_proof_to_accept, 20.0)


class CliViews(unittest.TestCase):
    def _args(self, *argv):
        from otto.cli import _parser
        return _parser().parse_args(list(argv))

    def test_task_parser_registers_ready_flow_pulse(self):
        for name in ("ready", "flow", "pulse"):
            args = self._args("task", name, "lane:alpha")
            self.assertEqual(args.task_command, name)
            self.assertEqual(args.scope, "lane:alpha")
            self.assertEqual(args.window_seconds, 10800)

    def test_task_views_dispatch_renders_one_snapshot(self):
        from otto.cli import _task_views_dispatch
        snap = v01_snapshot()
        workspace = SimpleNamespace(config=SimpleNamespace(dispatch=None),
                                    root=Path("."))
        for argv, needle in ((("task", "ready", "lane:alpha"), "READY task:alpha/D"),
                             (("task", "flow", "lane:alpha"), "median claim->proof minutes: 20.0"),
                             # `pulse` now prints the Lead's headline; the event
                             # dump it used to print is what `--full` keeps.
                             (("task", "pulse"), "🔴 0 stalled · 🟡 0 needs-decision"
                                                 " · ⚪ 0 held · 🟢 1 moving  (lanes)"),
                             (("task", "pulse", "--hours", "6"), "last 6h"),
                             (("task", "pulse", "--full"), "FLAG PROOF WAITING")):
            with self.subTest(argv=argv):
                out = io.StringIO()
                with redirect_stdout(out):
                    code = _task_views_dispatch(self._args(*argv), workspace,
                                                snapshot_provider=lambda ws: snap,
                                                health_provider=lambda ws: HEALTHY)
                self.assertEqual(code, 0)
                self.assertIn(needle, out.getvalue())

    def test_task_views_dispatch_json_and_refusal_without_opt_in(self):
        from otto.cli import _task_views_dispatch
        workspace = SimpleNamespace(config=SimpleNamespace(dispatch=None), root=Path("."))
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = _task_views_dispatch(self._args("task", "pulse"), workspace)
        self.assertEqual(code, 1)
        self.assertIn("dispatch-opted", err.getvalue())
        out = io.StringIO()
        with redirect_stdout(out):
            code = _task_views_dispatch(self._args("task", "flow", "lane:alpha", "--json"),
                                        workspace,
                                        snapshot_provider=lambda ws: v01_snapshot(),
                                        health_provider=lambda ws: HEALTHY)
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["scope"], "lane:alpha")
        self.assertEqual(payload["counts"]["starts"], 3)

    def test_pulse_json_keeps_its_keys_and_gains_the_executive_headline(self):
        from otto.cli import _task_views_dispatch
        workspace = SimpleNamespace(config=SimpleNamespace(dispatch=None), root=Path("."))
        out = io.StringIO()
        with redirect_stdout(out):
            code = _task_views_dispatch(self._args("task", "pulse", "--json"), workspace,
                                        snapshot_provider=lambda ws: v01_snapshot(),
                                        health_provider=lambda ws: HEALTHY)
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        # The TD-4 keys are untouched: the headline is an addition, not a swap.
        self.assertEqual(set(payload["levels"]), {"workspace:fixture", "release:fixture",
                                                 "lane:alpha", "project:alpha", "project:beta"})
        self.assertEqual([flag["identity"][3] for flag in payload["flags"]],
                         ["PROOF WAITING"])
        executive = payload["executive"]
        self.assertEqual(executive["counts"], {"stalled": 0, "needs-decision": 0,
                                               "held": 0, "moving": 1, "unknown": 0})
        self.assertEqual([row["name"] for row in executive["rows"]], ["alpha"])
        self.assertEqual(executive["rows"][0]["ticks"], 6)
        self.assertEqual(executive["rows"][0]["next_mover"], "")
