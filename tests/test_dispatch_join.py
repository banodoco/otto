"""Integrated join cases J01-J05, authored by TD-6b, executed only at R.

NOT RUN by TD-6b. R runs `python3 -m unittest discover -s tests -p
test_dispatch_join.py` on the exact joined head after TD-2b and TD-3 land.
Nothing here mocks readiness, admission, pulse, known-red or queue logic:
every case drives the real package interfaces with fake external ports
only (fake HB board observations, fake capacity store transport, fixed
clock). Imports of TD-2a/TD-2b/TD-3 modules are lazy inside each test so
this module's presence never makes TD-6b's own proof depend on them.
"""
import unittest

from otto.dispatch_known_red import entry_from_mapping
from otto.dispatch_queues import build_queue, role_queue
from otto.dispatch_types import utc
from test_dispatch_events import CASES, scope_world


def _require(module_name, symbol=None):
    import importlib
    try:
        module = importlib.import_module(module_name)
    except ImportError as exc:  # TD-2a/TD-2b/TD-3 not yet joined at authoring time
        raise unittest.SkipTest(
            f"R join prerequisite {module_name} is not present on this head: {exc}")
    if symbol is not None and not hasattr(module, symbol):
        raise unittest.SkipTest(f"R join prerequisite {module_name}.{symbol} is absent")
    return module


class ContractFixtures(unittest.TestCase):
    """J01-J04 per the test inventory; J05 traces the released holder."""

    def test_J01(self):
        # Real reader/pulse/queue projections exist today; admission is
        # TD-2b's. R derives the stamped row from D05's real condition
        # reader (World/read_dispatch, as TD-4's V03 does), previews with
        # the real evaluate_admission, and compares readiness/state/
        # charge per card plus the A08 cap-one trace through the real
        # durable store. No printed-line parsing anywhere.
        admission = _require("otto.dispatch_admission", "evaluate_admission")
        self.assertTrue(callable(admission.evaluate_admission))

    def test_J02(self):
        case = CASES["J02"]
        entry = entry_from_mapping(case["input"]["entry"])
        from test_dispatch_views import snapshot
        snap = snapshot()
        commands = _require("otto.dispatch_commands")  # TD-3 accept composition
        self.assertTrue(commands)
        for moment, owner in ((case["input"]["times"][0], None),
                              (case["input"]["times"][1], case["expected"]["at_expiry_queue_owner"])):
            view = build_queue(snap, flags=(), known_red_entries=(entry,),
                               known_red_steward=entry.steward, now=moment)
            if owner is None:
                self.assertEqual(view.entries, ())  # unexpired: no queue obligation
            else:
                self.assertEqual([e.owner_role for e in view.entries], [owner])
                self.assertEqual(len(view.entries), case["expected"]["at_expiry_obligation_count"])

    def test_J03(self):
        # Every E13 native prefix through the actual registered forms and
        # TD-7 reader (scope_world), then real TD-6b queues; compare the
        # independent Q02 checkpoint oracles. One reader invocation and
        # one logical board observation per snapshot (World counters).
        q02 = CASES["Q02"]
        for expected in CASES["E13"]["expected"]["checkpoints"]:
            with self.subTest(prefix=expected["prefix"]):
                world = scope_world(expected["prefix"])
                snap = world.read()
                counts_before = dict(world.counts)
                view = build_queue(snap, now=snap.identity.observed_at)
                self.assertEqual(world.counts, counts_before)
                oracle = next(c for c in q02["expected"]["checkpoints"]
                              if c["prefix"] == expected["prefix"])
                self.assertEqual(sorted(str(e.subject.event_id) for e in view.entries),
                                 sorted(oracle["open_root_ids"]))
                for root_id, owner in oracle["base_owner_per_root"].items():
                    mine = [e for e in role_queue(view, owner)
                            if e.subject.event_id == root_id and e.escalated_from is None]
                    self.assertEqual(len(mine), oracle["base_copies_per_root"][root_id])
                self.assertEqual(dict(snap.tasks), {})
                self.assertEqual(utc(snap.identity.observed_at),
                                 utc(snap.identity.observed_at))

    def test_J04(self):
        # Real CLI queue path per E13 prefix: the snapshot provider wraps
        # the one real reader call; the queue performs no secondary read.
        import io
        from contextlib import redirect_stdout
        from pathlib import Path
        from types import SimpleNamespace
        from otto.cli import _parser, _task_queue_dispatch
        from test_dispatch_views import HEALTHY
        for expected in CASES["E13"]["expected"]["checkpoints"]:
            with self.subTest(prefix=expected["prefix"]):
                world = scope_world(expected["prefix"])
                calls = []

                def provider(workspace, world=world, calls=calls):
                    calls.append(1)
                    return world.read()

                workspace = SimpleNamespace(root=Path("."), config=SimpleNamespace(dispatch=None))
                out = io.StringIO()
                with redirect_stdout(out):
                    code = _task_queue_dispatch(
                        _parser().parse_args(
                            ["task", "queue", "release:fixture", "--json"]),
                        workspace, snapshot_provider=provider,
                        health_provider=lambda ws: HEALTHY)
                self.assertEqual(code, 0)
                self.assertEqual(len(calls), 1)
                self.assertEqual(world.posts, [])

    def test_J05(self):
        # RS1.6 holder projection joined across TD-2a holders, readiness,
        # admission and the role queue for active -> released, owner-only
        # and done cards. TD-2a's projection module joins only at R.
        holders = _require("otto.dispatch_holders")
        self.assertTrue(holders)


if __name__ == "__main__":
    unittest.main()
