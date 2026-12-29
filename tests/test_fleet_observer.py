"""Focused proof for HC-4b.1 -- the real fleet-job observer (``otto/hosts/fleet_observer.py``).

``LaunchOnWake`` must never start a second holder for a slot it cannot see.  The
observer reads the durable operation ledger and an injected fleet probe and
answers the two ``JobObservation`` questions.  What is asserted here, in the
order the contract names it:

* **running** -- a live ledger row for the route's run and fence, agreed by the
  probe, is that route's holder;
* **absent** -- no matching row with a fleet that sees nobody is ``None`` (the
  slot is free and a wake may proceed);
* **unreachable** -- a probe that raises leaves the state ``unknown``, and an
  ``unknown`` answer blocks a ``LaunchOnWake`` delivery rather than launching;
* **partial ledger** -- an unreadable or malformed ledger, two live rows at one
  generation, an unresolved lost-reply row, or a ledger and a fleet that
  disagree are ``unknown``, never a guess or a pick; a lost reply blocks a
  ``LaunchOnWake`` delivery rather than launching a second holder;
* the observer reads the ledger by its own ``driver`` package, never by
  importing ``deploy`` -- which would leave ``deploy`` in ``sys.modules`` and
  poison the offline ``test_calibration_cli_ec2`` checks in the same process.

The rows are the real ``driver.model.OperationRecord`` values written
through the real ``OperationLedger``, so the proof is against the actual record
shape and not a paraphrase of it.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _path in (ROOT, ROOT / "deploy" / "aws"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

# Import the driver tree by its own package name (``driver``), exactly as
# ``tests/aws/`` does: ``deploy/aws/driver/__init__.py`` eagerly imports the
# fleet transport, and leaving ``deploy`` in ``sys.modules`` would break
# ``test_calibration_cli_ec2``'s "offline" assertions in the same process.
from driver.ledger import OperationLedger  # noqa: E402
from driver.model import OperationRecord, State  # noqa: E402
from otto import wake  # noqa: E402
from otto.hosts.fleet_observer import FleetJobObserver  # noqa: E402

RUN = "otto-organisations-2026-12"

#: CL-2: ``LaunchOnWake.deliver_one`` reads the post's own persisted
#: ``@line``/``@interrupt`` witness -- never the board type -- as the single
#: interrupt decision, and fails closed: a post carrying no witness is
#: delivered ``queued`` and never reaches the fleet-observability check.  The
#: ``AdapterTests`` cases below prove that check, so their comment must be a
#: genuine actionable wake request and carry the witness a real ``otto comms``
#: send prepends.
ACTIONABLE_WITNESS = "@line: request\n@interrupt: interrupt\nwork the next card"


def _route(*, run: str = RUN, generation: int = 1) -> "wake.WakeRoute":
    return wake.WakeRoute(
        role="runtime-and-allocation-orchestrator", run=run, binding_id="ra-orch",
        generation=generation, session="ra-orch-mailbox", board="banodoco/otto#590",
        trusted=("peteromallet",), wake=True, wake_owner="relay")


def _record(operation_id: str, *, run: str = RUN, generation: int = 1,
            state: str = State.RUNNING, workspace: str = "") -> OperationRecord:
    return OperationRecord(
        operation_id=operation_id, attempt_id="a1", generation=generation,
        workspace=workspace, task="runtime-and-allocation-orchestrator", run=run,
        cluster="otto", task_definition="otto-worker", fingerprint="f",
        client_token="tok", started_by="otto", state=state)


class _Probe:
    """A fleet probe: a fixed holder/state per call, or a raised ``error``."""

    def __init__(self, *, holder=None, states=None, error: Exception | None = None) -> None:
        self._holder = holder
        self.states = dict(states or {})
        self.error = error
        self.calls: list[object] = []

    def holder(self, route):
        self.calls.append(("holder", route.binding_id, route.generation))
        if self.error is not None:
            raise self.error
        return self._holder

    def state(self, job_id):
        self.calls.append(("state", job_id))
        if self.error is not None:
            raise self.error
        return self.states.get(job_id, wake.JOB_UNKNOWN)


class RunningJobTests(unittest.TestCase):
    def test_running_job_reports_the_holder_the_ledger_and_fleet_agree_on(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = OperationLedger(Path(tmp) / "ops.json")
            ledger.put(_record("op-live"))
            observer = FleetJobObserver(ledger, probe=_Probe(holder="op-live"))
            self.assertEqual(observer.running_job(_route()), "op-live")

    def test_running_job_trusts_a_holder_no_local_row_knows(self):
        """A host move: the fleet names the holder this host's ledger never saw."""
        with tempfile.TemporaryDirectory() as tmp:
            observer = FleetJobObserver(OperationLedger(Path(tmp) / "ops.json"),
                                        probe=_Probe(holder="op-elsewhere"))
            self.assertEqual(observer.running_job(_route()), "op-elsewhere")

    def test_running_job_is_none_when_no_row_matches_and_the_fleet_sees_nobody(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = OperationLedger(Path(tmp) / "ops.json")
            ledger.put(_record("op-other-run", run="another-run"))
            ledger.put(_record("op-next-gen", generation=2))
            observer = FleetJobObserver(ledger, probe=_Probe(holder=None))
            self.assertIsNone(observer.running_job(_route()))

    def test_running_job_reads_the_ledger_when_no_probe_is_bound(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = OperationLedger(Path(tmp) / "ops.json")
            ledger.put(_record("op-live"))
            observer = FleetJobObserver(ledger)
            self.assertEqual(observer.running_job(_route()), "op-live")


class FailClosedTests(unittest.TestCase):
    def test_one_unscoped_job_cannot_identify_two_quick_chat_holders(self):
        # A legacy row has no thread identity. Without a probe, neither a
        # queue to that job nor a new launch is safe for either issue.
        with tempfile.TemporaryDirectory() as tmp:
            ledger = OperationLedger(Path(tmp) / "ops.json")
            row = _record("op-live", workspace="staging")
            row.task = "quick-chat"
            ledger.put(row)
            observer = FleetJobObserver(ledger, workspace="staging")
            routes = [wake.WakeRoute(
                role="quick-chat", run=RUN, generation=1, repo_id=88,
                binding_id=f"chat:88/{issue}", session=f"quick-chat-{issue}",
                board=f"example/test#{issue}", trusted=("owner",))
                for issue in (11, 12)]
            self.assertEqual([observer.running_job(route) for route in routes],
                             [wake.JOB_UNKNOWN, wake.JOB_UNKNOWN])

    def test_running_job_is_unknown_when_the_fleet_is_unreachable(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = OperationLedger(Path(tmp) / "ops.json")
            ledger.put(_record("op-live"))
            observer = FleetJobObserver(
                ledger, probe=_Probe(error=RuntimeError("fleet unreachable")))
            self.assertEqual(observer.running_job(_route()), wake.JOB_UNKNOWN)

    def test_running_job_is_unknown_when_ledger_and_fleet_disagree(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = OperationLedger(Path(tmp) / "ops.json")
            ledger.put(_record("op-live"))
            observer = FleetJobObserver(ledger, probe=_Probe(holder=None))
            self.assertEqual(observer.running_job(_route()), wake.JOB_UNKNOWN)

    def test_running_job_is_unknown_on_a_partial_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ops.json"
            # A row missing its required identity fields is a partial ledger.
            path.write_text(json.dumps({"version": 1, "operations": {"op-1": {"state": "running"}}}),
                            encoding="utf-8")
            observer = FleetJobObserver(OperationLedger(path), probe=_Probe(holder="op-live"))
            self.assertEqual(observer.running_job(_route()), wake.JOB_UNKNOWN)

    def test_running_job_is_unknown_on_an_unreadable_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ops.json"
            path.write_text("{ not json", encoding="utf-8")
            self.assertEqual(FleetJobObserver(OperationLedger(path)).running_job(_route()),
                             wake.JOB_UNKNOWN)

    def test_two_live_rows_at_one_generation_are_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = OperationLedger(Path(tmp) / "ops.json")
            ledger.put(_record("op-a"))
            ledger.put(_record("op-b"))
            observer = FleetJobObserver(ledger, probe=_Probe(holder="op-a"))
            self.assertEqual(observer.running_job(_route()), wake.JOB_UNKNOWN)

    def test_a_lost_reply_row_is_unknown_and_never_a_free_slot(self):
        """A lost reply may have started: it is never read as a free slot."""
        with tempfile.TemporaryDirectory() as tmp:
            ledger = OperationLedger(Path(tmp) / "ops.json")
            ledger.put(_record("op-lost", state=State.UNKNOWN))
            observer = FleetJobObserver(ledger, probe=_Probe(holder=None))
            self.assertEqual(observer.running_job(_route()), wake.JOB_UNKNOWN)

    def test_a_lost_reply_row_needs_no_probe_to_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = OperationLedger(Path(tmp) / "ops.json")
            ledger.put(_record("op-lost", state=State.UNKNOWN))
            self.assertEqual(FleetJobObserver(ledger).running_job(_route()), wake.JOB_UNKNOWN)

    def test_a_lost_reply_row_outranks_a_probe_naming_a_holder(self):
        """A lost reply keeps disagreement fail-closed even with a probe bound."""
        with tempfile.TemporaryDirectory() as tmp:
            ledger = OperationLedger(Path(tmp) / "ops.json")
            ledger.put(_record("op-lost", state=State.UNKNOWN))
            ledger.put(_record("op-live"))
            observer = FleetJobObserver(ledger, probe=_Probe(holder="op-live"))
            self.assertEqual(observer.running_job(_route()), wake.JOB_UNKNOWN)


class JobStateTests(unittest.TestCase):
    def test_job_state_reads_the_ledger_without_a_probe(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = OperationLedger(Path(tmp) / "ops.json")
            ledger.put(_record("op-run", state=State.RUNNING))
            ledger.put(_record("op-done", state=State.STOPPED))
            observer = FleetJobObserver(ledger)
            self.assertEqual(observer.job_state("op-run"), wake.JOB_RUNNING)
            self.assertEqual(observer.job_state("op-done"), wake.JOB_ABSENT)

    def test_job_state_reads_the_probe_when_one_is_bound(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = OperationLedger(Path(tmp) / "ops.json")
            ledger.put(_record("op-run"))
            observer = FleetJobObserver(ledger, probe=_Probe(states={"op-run": wake.JOB_ABSENT}))
            self.assertEqual(observer.job_state("op-run"), wake.JOB_ABSENT)

    def test_job_state_is_unknown_for_a_lost_reply_or_an_unknown_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = OperationLedger(Path(tmp) / "ops.json")
            ledger.put(_record("op-lost", state=State.UNKNOWN))
            observer = FleetJobObserver(ledger)
            self.assertEqual(observer.job_state("op-lost"), wake.JOB_UNKNOWN)
            self.assertEqual(observer.job_state("never-launched"), wake.JOB_UNKNOWN)

    def test_job_state_is_unknown_when_the_probe_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = OperationLedger(Path(tmp) / "ops.json")
            ledger.put(_record("op-run"))
            observer = FleetJobObserver(ledger, probe=_Probe(error=OSError("no route")))
            self.assertEqual(observer.job_state("op-run"), wake.JOB_UNKNOWN)


class AdapterTests(unittest.TestCase):
    def test_the_observer_is_a_structural_job_observation(self):
        with tempfile.TemporaryDirectory() as tmp:
            observer = FleetJobObserver(OperationLedger(Path(tmp) / "ops.json"))
            self.assertTrue(callable(getattr(observer, "running_job", None)))
            self.assertTrue(callable(getattr(observer, "job_state", None)))

    def test_launch_on_wake_blocks_a_delivery_it_cannot_observe(self):
        """An unreachable fleet blocks with a named next mover, never a launch."""

        class _Comment:
            logical_id = "comment-1"
            digest = "deadbeef"
            body = ACTIONABLE_WITNESS
            comment_id = 1

        def _renderer(_request):  # must never be reached on the blocked path
            raise AssertionError("a blocked delivery never renders a brief")

        with tempfile.TemporaryDirectory() as tmp:
            observer = FleetJobObserver(
                OperationLedger(Path(tmp) / "ops.json"),
                probe=_Probe(error=RuntimeError("fleet unreachable")))
            adapter = wake.LaunchOnWake(
                route=_route(), workspace=tmp, renderer=_renderer, jobs=observer,
                state_dir=Path(tmp) / "state")
            outcome = adapter.deliver_one(_Comment())
            self.assertEqual(outcome.status, "unknown")
            self.assertIn("cannot be observed", outcome.reason or "")

    def test_launch_on_wake_blocks_on_an_unresolved_lost_reply(self):
        """A lost-reply row must never let a second holder start."""

        class _Comment:
            logical_id = "comment-lost"
            digest = "cafef00d"
            body = ACTIONABLE_WITNESS
            comment_id = 2

        def _renderer(_request):  # must never be reached on the blocked path
            raise AssertionError("a blocked delivery never renders a brief")

        with tempfile.TemporaryDirectory() as tmp:
            ledger = OperationLedger(Path(tmp) / "ops.json")
            ledger.put(_record("op-lost", state=State.UNKNOWN))
            observer = FleetJobObserver(ledger, probe=_Probe(holder=None))
            adapter = wake.LaunchOnWake(
                route=_route(), workspace=tmp, renderer=_renderer, jobs=observer,
                state_dir=Path(tmp) / "state")
            outcome = adapter.deliver_one(_Comment())
            self.assertEqual(outcome.status, "unknown")
            self.assertIn("cannot be observed", outcome.reason or "")


if __name__ == "__main__":
    unittest.main()
