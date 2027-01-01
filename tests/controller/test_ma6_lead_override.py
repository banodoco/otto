"""MA-6 slice 1: one lead override must decide both the allocator and the scheduler.

``inputs.md`` → "Controller amendment" records the divergence MA-6 exists to fix: the
scheduled controller did not honour a workspace model-routing override that the
allocator did. This module holds the comparison on the *same* fixture that amendment
names — the real ``dev/model-routing.yaml`` and ``dev/model-allocation.yaml`` copied
into a throw-away directory, one isolated ``$OTTO_ROUTING_STATE`` handed to both paths,
and ``TickCase``'s fake fleet — and additionally reads the decision at the boundary
that matters: the ``model`` the controller actually hands :class:`FakeFleet` when it
submits, which ``--dry-run`` receipts alone cannot show.

Both paths must name Gemini 4 Neon, both must move to Opus 5.6 for the override's 30
minutes, and both must fall back once it expires. The dry-run comparison makes no fleet
call at all.
"""
from __future__ import annotations

import io
import json
import shutil
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from tests.controller import test_aws_tick
from tests.controller.test_aws_tick import SLOT, TickCase

_REPO_ROOT = Path(__file__).resolve().parents[2]


def setUpModule() -> None:
    """``deploy.*`` is imported for this module's run only.

    Other suites assert that no ``deploy`` module is loaded in the shared test
    process, so the tick module comes and goes with the harness it borrows.
    """
    test_aws_tick.setUpModule()


def tearDownModule() -> None:
    test_aws_tick.tearDownModule()


class LeadOverrideParityTests(TickCase):
    """The allocator and the scheduled controller resolve one override identically."""

    NEON = "gcp/google/gemini-4-neon"
    OPUS = "aws/us.anthropic.claude-opus-5-6"
    SET_AT = datetime(2026, 12, 30, 17, 14, tzinfo=timezone.utc)
    BEFORE = SET_AT - timedelta(minutes=1)
    INSIDE = SET_AT + timedelta(minutes=29)
    AFTER = SET_AT + timedelta(minutes=30)

    def setUp(self) -> None:
        super().setUp()
        for name in ("model-routing.yaml", "model-allocation.yaml"):
            shutil.copy(_REPO_ROOT / "dev" / name, self.tmp / name)
        self.state_file = self.tmp / "routing-state.json"
        self.base_env = {"OTTO_ROUTING_STATE": str(self.state_file)}
        self.runs = 0

    # -- the two paths -------------------------------------------------------
    def scope(self) -> str:
        """The state scope the routing file owns: both paths read overrides from it."""
        from otto.runtime import allocation, routing
        return allocation.scope_key(routing.load_routing(path=self.routing))

    def allocator_model(self, moment: datetime) -> str:
        from otto.runtime import allocation
        decision = allocation.select_route(
            role="lead", target="ec2", routing_path=self.routing, env=self.base_env,
            state_path=self.state_file, now=moment)
        return decision["binding"]["model"]

    def tick_at(self, fleet, moment: datetime, *extra: str) -> tuple[int, dict]:
        self.runs += 1
        env = self.env(OTTO_CONTROLLER_INTENT_ID=f"ma6-lead-override-{self.runs}", **self.base_env)
        out = io.StringIO()
        code = test_aws_tick.tick.main(
            self.args(*extra), env=env, fleet=fleet, sleep=self.clock.sleep,
            monotonic=self.clock.monotonic, now=lambda: moment, out=out, log=self.logs.append)
        lines = out.getvalue().splitlines()
        self.assertEqual(len(lines), 1, "exactly one receipt line on stdout")
        return code, json.loads(lines[0])

    def pin_lead_to_opus(self) -> None:
        from otto.runtime import allocation
        allocation.set_override("lead", "opus", duration=timedelta(minutes=30),
                                reason="Lead override", scope=self.scope(),
                                state_path=self.state_file, env=self.base_env, now=self.SET_AT)

    def submitting_fleet(self):
        fleet = self.fleet()
        fleet.poll_script = [self.green_output(SLOT)]
        return fleet

    # -- proofs --------------------------------------------------------------
    def test_both_paths_agree_before_during_and_after_the_override(self):
        fleet = self.fleet()

        self.assertEqual(self.allocator_model(self.BEFORE), self.NEON)
        code, receipt = self.tick_at(fleet, self.BEFORE, "--dry-run")
        self.assertEqual((code, receipt["outcome"], receipt["model"]),
                         (0, "dry-run", self.NEON))

        self.pin_lead_to_opus()
        self.assertEqual(self.allocator_model(self.INSIDE), self.OPUS)
        code, receipt = self.tick_at(fleet, self.INSIDE, "--dry-run")
        self.assertEqual((code, receipt["outcome"], receipt["model"]),
                         (0, "dry-run", self.OPUS))

        self.assertEqual(self.allocator_model(self.AFTER), self.NEON)
        code, receipt = self.tick_at(fleet, self.AFTER, "--dry-run")
        self.assertEqual((code, receipt["outcome"], receipt["model"]),
                         (0, "dry-run", self.NEON))

        self.assertEqual(fleet.calls, [], "a dry-run comparison never calls the fleet")

    def test_the_submit_boundary_hands_the_fleet_the_allocators_model(self):
        fleet = self.submitting_fleet()

        code, receipt = self.tick_at(fleet, self.BEFORE)
        self.assertEqual((code, receipt["model"], receipt["launched"]),
                         (0, self.NEON, True))
        self.assertEqual([request["model"] for request in fleet.submits], [self.NEON])

        self.pin_lead_to_opus()
        code, receipt = self.tick_at(fleet, self.INSIDE)
        self.assertEqual(self.allocator_model(self.INSIDE), self.OPUS)
        self.assertEqual((code, receipt["model"], receipt["launched"]),
                         (0, self.OPUS, True))
        self.assertEqual([request["model"] for request in fleet.submits],
                         [self.NEON, self.OPUS],
                         "the override reaches the argv the fleet is handed")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
