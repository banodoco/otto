"""RT-2 focused proof: reconcile every resource against the launch ledger.

Design rationale
================

``otto/hosts/worker_inventory.py`` is the reconciliation layer of the
managed-worker retirement policy.  One sweep joins the durable launch ledger to
the paginated provider inventory **in both directions** and survives a
coordinator restart:

* a launch record with no readable provider resource (a lost create reply) is
  *retained unresolved*, never re-sent and never dropped;
* a provider resource with no launch record that we *own* is an orphan,
  reported only once a *second complete* sweep still sees it;
* a provider resource we do not own is *foreign* and is quarantined;
* a listing that stopped early (a missing page) or an undescribable handle
  leaves the sweep *incomplete*: it can neither confirm a new orphan nor clear
  an existing one.

No second reader
----------------

The provider inventory is listed and described by the existing AW-3 reader
(``deploy/aws/driver/client.TaskDriver.list_tasks``), which already returns
``{"tasks", "missing", "pages", "complete"}``.  This module never pages the
provider itself; it joins that listing to ``OperationLedger.rows()`` using the
driver's own ``TaskView``, ``OperationRecord``, ``State`` and
``identity_matches``.  The proof therefore drives the *real* ledger and the real
identity convention, with the listing injected as data.

The five mandated scenarios
---------------------------

==============  ==========================================================
scenario        expected outcome
==============  ==========================================================
50 workers      all reconciled, complete coverage, no orphans
lost create     operation id retained unresolved on every sweep
duplicate       resource for one identity, two rows -> ambiguous, unresolved
missing page    coverage incomplete; no new orphan confirmed
foreign job     quarantined as foreign, never an owned orphan
==============  ==========================================================

Owned orphans are reported *by the next complete sweep*: the first complete
sweep names them as candidates, the second complete sweep confirms them.
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "deploy" / "aws"))

from otto.hosts.worker_inventory import (
    Coverage,
    SweepLedger,
    SweepState,
    owned_by,
    reconcile,
    reconcile_ledger,
)
from driver import OperationLedger, OperationRecord, State
from driver.model import (
    TAG_ATTEMPT,
    TAG_GENERATION,
    TAG_OPERATION,
    LaunchIntent,
    TaskView,
)

CLUSTER = "i-otto-cluster"
OWNER = "otto/"


def record(operation_id, *, attempt="a1", generation=1, workspace="ws",
           task="t", run="r", task_definition="td", started_by="",
           state=State.INTENT, resource_id=""):
    return OperationRecord(
        operation_id=operation_id, attempt_id=attempt, generation=generation,
        workspace=workspace, task=task, run=run, cluster=CLUSTER,
        task_definition=task_definition, fingerprint="fp-" + operation_id,
        client_token="ot-" + operation_id, started_by=started_by or f"otto/{workspace}/{operation_id}",
        state=state, resource_id=resource_id)


def task(resource_id, *, operation_id="", attempt="a1", generation=1,
         workspace="ws", task_definition="td", last_status="RUNNING",
         started_by="", owner=True):
    tags = {}
    if operation_id:
        tags[TAG_OPERATION] = operation_id
        tags[TAG_ATTEMPT] = attempt
        tags[TAG_GENERATION] = str(generation)
    if started_by == "":
        started_by = f"otto/{workspace}/{operation_id}" if owner else "someone-else/job"
    return TaskView(resource_id=resource_id, cluster=CLUSTER,
                    task_definition=task_definition, last_status=last_status,
                    started_by=started_by, tags=tags)


def listing(tasks, *, pages=1, complete=True, missing=()):
    return {"tasks": list(tasks), "missing": list(missing), "pages": pages,
            "complete": complete, "next_token": "" if complete else "tok"}


class FiftyWorkersTests(unittest.TestCase):
    """50 launch records, 50 provider resources: a clean complete sweep."""

    def test_fifty_reconcile_with_no_orphans(self):
        records = [record(f"op-{i:02d}", state=State.RUNNING, resource_id=f"res-{i:02d}")
                   for i in range(50)]
        tasks = [task(f"res-{i:02d}", operation_id=f"op-{i:02d}") for i in range(50)]
        report, state = reconcile(listing(tasks, pages=5), records, sweep_id="s1")
        self.assertEqual(report.coverage, Coverage.COMPLETE)
        self.assertEqual(report.scanned, 50)
        self.assertEqual(len(report.reconciled), 50)
        self.assertEqual(report.unresolved, ())
        self.assertEqual(report.owned_orphans, ())
        self.assertEqual(report.candidate_orphans, ())
        self.assertEqual(report.foreign, ())
        self.assertEqual(state.confirmed_orphans, {})


class LostCreateReplyTests(unittest.TestCase):
    """A launch whose create reply was lost has no readable resource yet."""

    def test_operation_retained_unresolved(self):
        records = [record("op-lost", state=State.UNKNOWN)]
        report, state = reconcile(listing([]), records, sweep_id="s1")
        self.assertEqual(report.unresolved, ("op-lost",))
        self.assertEqual(report.coverage, Coverage.COMPLETE)
        self.assertIn("op-lost", state.unresolved)

    def test_unresolved_operation_survives_restart_and_clears_on_recovery(self):
        records = [record("op-lost", state=State.INTENT)]
        _, state = reconcile(listing([]), records, sweep_id="s1")
        # Restart: the retained state is reloaded and the op still resolved by name.
        report, state = reconcile(listing([]), records, state=state, sweep_id="s2")
        self.assertEqual(report.unresolved, ("op-lost",))
        # The lost reply is finally matched by a later readback.
        recovered = [record("op-lost", state=State.RUNNING, resource_id="res-x")]
        report, state = reconcile(listing([task("res-x", operation_id="op-lost")]),
                                  recovered, state=state, sweep_id="s3")
        self.assertEqual(report.unresolved, ())
        self.assertEqual(report.reconciled, ("op-lost",))
        self.assertNotIn("op-lost", state.unresolved)

    def test_refused_record_is_not_unresolved(self):
        records = [record("op-refused", state=State.REFUSED)]
        report, _ = reconcile(listing([]), records, sweep_id="s1")
        self.assertEqual(report.unresolved, ())
        self.assertEqual(report.reconciled, ())


class DuplicateTests(unittest.TestCase):
    """One identity that maps to more than one resource or row is ambiguous."""

    def test_two_resources_for_one_identity_is_ambiguous(self):
        records = [record("op-dup", state=State.RUNNING, resource_id="res-1")]
        tasks = [task("res-1", operation_id="op-dup"),
                 task("res-2", operation_id="op-dup")]
        report, state = reconcile(listing(tasks), records, sweep_id="s1")
        self.assertEqual(report.ambiguous, ("op-dup",))
        self.assertEqual(report.reconciled, ())
        # The row still owes an outcome: it is retained for a human, not guessed.
        self.assertIn("op-dup", state.unresolved)
        # Neither resource is an orphan: both carry the row's own identity.
        self.assertEqual(report.owned_orphans, ())
        self.assertEqual(report.candidate_orphans, ())

    def test_duplicate_resource_does_not_leak_into_orphans(self):
        records = [record("op-dup", state=State.RUNNING, resource_id="res-1")]
        tasks = [task("res-1", operation_id="op-dup"),
                 task("res-2", operation_id="op-dup")]
        first, state = reconcile(listing(tasks), records, sweep_id="s1")
        second, _ = reconcile(listing(tasks), records, state=state, sweep_id="s2")
        for report in (first, second):
            self.assertEqual(report.owned_orphans, ())
            self.assertEqual(report.candidate_orphans, ())
        self.assertEqual(report.foreign, ())


class MissingPageTests(unittest.TestCase):
    """An incomplete listing may not confirm a new orphan."""

    def test_incomplete_sweep_surfaces_incomplete_coverage(self):
        records = []
        tasks = [task("res-orphan", operation_id="op-orphan")]
        report, _ = reconcile(listing(tasks, complete=False, missing=["res-gone"]),
                              records, sweep_id="s1")
        self.assertEqual(report.coverage, Coverage.INCOMPLETE)
        self.assertEqual(report.owned_orphans, ())
        self.assertIn("res-orphan", report.candidate_orphans)
        self.assertTrue(any("incomplete" in n for n in report.notes))
        self.assertEqual(report.missing, ("res-gone",))

    def test_incomplete_sweep_carries_but_does_not_confirm(self):
        records = []
        tasks = [task("res-orphan", operation_id="op-orphan")]
        _, state = reconcile(listing(tasks), records, sweep_id="s1")  # complete: candidate
        report, state = reconcile(listing(tasks, complete=False), records,
                                  state=state, sweep_id="s2")
        self.assertEqual(report.owned_orphans, ())  # not confirmed by an incomplete sweep
        self.assertIn("res-orphan", report.candidate_orphans)


class ForeignJobTests(unittest.TestCase):
    """A resource we do not own is quarantined, never an owned orphan."""

    def test_foreign_job_is_not_owned(self):
        records = []
        tasks = [task("res-foreign", operation_id="", started_by="other-team/job",
                      owner=False)]
        report, _ = reconcile(listing(tasks), records, sweep_id="s1")
        self.assertEqual(report.foreign, ("res-foreign",))
        self.assertEqual(report.owned_orphans, ())
        self.assertEqual(report.candidate_orphans, ())

    def test_owned_by_checks_the_resource_marker(self):
        self.assertTrue(owned_by(task("r", operation_id="op-9"), OWNER))
        self.assertFalse(owned_by(task("r", operation_id="", started_by="x/y",
                                       owner=False), OWNER))


class OwnedOrphanTests(unittest.TestCase):
    """An owned resource with no launch record is confirmed by the next sweep."""

    def test_confirmed_by_the_next_complete_sweep(self):
        records = []
        tasks = [task("res-orphan", operation_id="op-orphan")]
        first, state = reconcile(listing(tasks), records, sweep_id="s1")
        self.assertEqual(first.candidate_orphans, ("res-orphan",))
        self.assertEqual(first.owned_orphans, ())
        second, state = reconcile(listing(tasks), records, state=state, sweep_id="s2")
        self.assertEqual(second.owned_orphans, ("res-orphan",))
        self.assertEqual(second.candidate_orphans, ())
        self.assertEqual(second.coverage, Coverage.COMPLETE)

    def test_confirmed_orphan_clears_when_a_complete_sweep_no_longer_sees_it(self):
        records = []
        tasks = [task("res-orphan", operation_id="op-orphan")]
        _, state = reconcile(listing(tasks), records, sweep_id="s1")
        _, state = reconcile(listing(tasks), records, state=state, sweep_id="s2")
        report, state = reconcile(listing([]), records, state=state, sweep_id="s3")
        self.assertEqual(report.owned_orphans, ())
        self.assertEqual(state.confirmed_orphans, {})

    def test_reconciled_resource_is_never_an_orphan(self):
        records = [record("op-1", state=State.RUNNING, resource_id="res-1")]
        tasks = [task("res-1", operation_id="op-1")]
        # Seen as an orphan candidate first, then reconciled: it is not an orphan.
        _, state = reconcile(listing([]), [record("op-1")], sweep_id="s0")
        report, _ = reconcile(listing(tasks), records, sweep_id="s1")
        self.assertEqual(report.reconciled, ("op-1",))
        self.assertNotIn("res-1", report.owned_orphans)


class TerminalRowLivenessTests(unittest.TestCase):
    """A terminal ledger row must not hide a still-live provider resource."""

    def test_live_resource_under_a_stopped_row_is_surfaced(self):
        records = [record("op-done", state=State.STOPPED, resource_id="res-live")]
        tasks = [task("res-live", operation_id="op-done", last_status="RUNNING")]

        first, state = reconcile(listing(tasks), records, sweep_id="s1")
        self.assertEqual(first.reconciled, ())
        self.assertIn("res-live", first.candidate_orphans)
        self.assertTrue(any("still live" in note for note in first.notes))

        second, _ = reconcile(listing(tasks), records, state=state, sweep_id="s2")
        self.assertIn("res-live", second.owned_orphans)

    def test_stopped_row_with_a_provider_stopped_resource_is_accounted(self):
        records = [record("op-done", state=State.STOPPED, resource_id="res-gone")]
        tasks = [task("res-gone", operation_id="op-done", last_status="STOPPED")]

        report, _ = reconcile(listing(tasks), records, sweep_id="s1")

        self.assertEqual(report.owned_orphans, ())
        self.assertEqual(report.candidate_orphans, ())


class SweepLedgerTests(unittest.TestCase):
    """The sweep state is durable across a coordinator restart."""

    def test_state_survives_a_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sweep.json"
            led = SweepLedger(path)
            records = []
            tasks = [task("res-orphan", operation_id="op-orphan")]
            led.sweep(listing(tasks), records, sweep_id="s1")
            # A fresh process reads the same file and continues the confirmation.
            again = SweepLedger(path)
            report = again.sweep(listing(tasks), records, sweep_id="s2")
            self.assertEqual(report.owned_orphans, ("res-orphan",))
            self.assertEqual(json.loads(path.read_text())["version"], SweepLedger.VERSION)

    def test_reconcile_ledger_reads_rows_from_the_real_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = OperationLedger(Path(tmp) / "ops.json")
            intent = LaunchIntent(operation_id="op-1", attempt_id="a1", generation=1,
                                  workspace="ws", task="t", run="r", task_definition="td")
            ledger.put(OperationRecord.from_intent(intent, cluster=CLUSTER)
                       )
            report, _ = reconcile_ledger(ledger, listing([]), sweep_id="s1")
            self.assertEqual(report.unresolved, ("op-1",))


if __name__ == "__main__":
    unittest.main()
