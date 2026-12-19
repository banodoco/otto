"""RT-2 focused proof: reconcile resources against the launch ledger.

Scenario coverage required by the card: 50 workers, a lost create reply, a
duplicate, a missing page and a foreign job; report owned orphans by the next
complete sweep, surface incomplete coverage and retain unresolved operation
IDs.  The reconciliation is proved over a real durable ledger and a scripted
paginated reader; no network, provider or board write is made.
"""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from otto.hosts.worker_inventory import (
    LaunchRecord, Ledger, Ownership, Page, Resource, Sweeper,
    InventoryError, read_inventory, reconcile, render_report,
)


WORKSPACE = "otto"
RUN = "fleet-ops"
OWN = Ownership(WORKSPACE, RUN, "aws")


# --- builders -------------------------------------------------------------

def record(op, *, workspace=WORKSPACE, run=RUN, task="T1", attempt=None,
           generation=1, resource_id=None, provider="aws"):
    return LaunchRecord(workspace=workspace, run=run, task=task,
                        attempt=attempt or op, generation=generation,
                        operation_id=op, provider=provider, resource_id=resource_id)


def resource(op, rid, *, workspace=WORKSPACE, run=RUN, task="T1", attempt=None,
             generation=1, provider="aws", state="running"):
    return Resource(provider=provider, resource_id=rid, workspace=workspace, run=run,
                    task=task, attempt=attempt or op, generation=generation,
                    operation_id=op, state=state)


class ScriptedReader:
    """A paginated reader backed by a dict of cursor -> Page."""

    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def read_page(self, provider, cursor):
        self.calls.append(cursor)
        page = self.pages.get(cursor)
        if page is None:
            return Page(provider, cursor, error=f"no such page {cursor!r}")
        return page


def one_page(provider, resources):
    return Page(provider, None, tuple(resources), next_cursor=None)


def page(provider, cursor, resources, next_cursor):
    return Page(provider, cursor, tuple(resources), next_cursor=next_cursor)


def inventory_of(resources, *, provider="aws"):
    return read_inventory(ScriptedReader({None: one_page(provider, resources)}), provider)


# --- a whole page of clean matches ---------------------------------------

class FiftyWorkerTests(unittest.TestCase):
    """Fifty independent workers reconcile one-to-one."""

    def test_fifty_workers_all_match(self):
        records = [record(f"op-{i}", resource_id=f"i-{i}") for i in range(50)]
        resources = [resource(f"op-{i}", f"i-{i}") for i in range(50)]
        report = reconcile(records, inventory_of(resources), OWN)
        self.assertTrue(report.complete)
        self.assertTrue(report.actionable)
        self.assertEqual(len(report.matched), 50)
        self.assertEqual(report.orphans, ())
        self.assertEqual(report.unresolved, ())
        self.assertEqual(report.conflicts, ())

    def test_reads_every_page(self):
        pages = {
            None: page("aws", None, [resource(f"op-{i}", f"i-{i}") for i in range(20)], "c1"),
            "c1": page("aws", "c1", [resource(f"op-{i}", f"i-{i}") for i in range(20, 35)], "c2"),
            "c2": page("aws", "c2", [resource(f"op-{i}", f"i-{i}") for i in range(35, 50)], None),
        }
        reader = ScriptedReader(pages)
        inventory = read_inventory(reader, "aws")
        self.assertTrue(inventory.complete)
        self.assertEqual(inventory.pages_read, 3)
        self.assertEqual(len(inventory.resources), 50)
        self.assertEqual(reader.calls, [None, "c1", "c2"])
        records = [record(f"op-{i}", resource_id=f"i-{i}") for i in range(50)]
        report = reconcile(records, inventory, OWN)
        self.assertEqual(len(report.matched), 50)


# --- lost create reply ----------------------------------------------------

class LostCreateReplyTests(unittest.TestCase):
    """An intent with no reply is resolved by readback, never re-issued."""

    def test_intent_binds_on_readback(self):
        led = Ledger(tempfile.mkdtemp())
        led.record(record("op-7"))  # reply lost: no resource_id yet
        self.assertIsNone(led.get("op-7").resource_id)

        reader = ScriptedReader({None: one_page("aws", [resource("op-7", "i-7")])})
        report = Sweeper(led, reader, OWN).sweep()

        self.assertEqual(report.bindings, (("op-7", "i-7"),))
        self.assertEqual(len(report.matched), 1)
        self.assertEqual(led.get("op-7").resource_id, "i-7")
        self.assertEqual(led.get("op-7").state, "bound")

    def test_repeated_sweep_is_idempotent(self):
        led = Ledger(tempfile.mkdtemp())
        led.record(record("op-7"))
        reader = ScriptedReader({None: one_page("aws", [resource("op-7", "i-7")])})
        sweeper = Sweeper(led, reader, OWN)
        sweeper.sweep()
        second = sweeper.sweep()  # must not rebind or re-create
        self.assertEqual(len(second.matched), 1)
        self.assertEqual(led.get("op-7").resource_id, "i-7")

    def test_record_before_effect_is_durable(self):
        root = Path(tempfile.mkdtemp())
        led = Ledger(root)
        led.record(record("op-7", task="T-lost"))
        self.assertTrue(any((root / "intents").glob("*.json")))
        # A fresh process over the same root sees the intent.
        again = Ledger(root).get("op-7")
        self.assertEqual(again.task, "T-lost")
        self.assertIsNone(again.resource_id)


# --- duplicates -----------------------------------------------------------

class DuplicateTests(unittest.TestCase):
    """Two provider resources for one intent is a conflict, not a pick."""

    def test_duplicate_resource_conflicts(self):
        records = [record("op-9")]
        resources = [resource("op-9", "i-9a"), resource("op-9", "i-9b")]
        report = reconcile(records, inventory_of(resources), OWN)
        self.assertEqual(report.matched, ())
        self.assertEqual([c.kind for c in report.conflicts], ["duplicate"])
        self.assertEqual(report.conflicts[0].resource_ids, ("i-9a", "i-9b"))
        self.assertFalse(report.actionable)

    def test_duplicate_against_bound_intent_conflicts(self):
        records = [record("op-9", resource_id="i-9a")]
        resources = [resource("op-9", "i-9a"), resource("op-9", "i-9b")]
        report = reconcile(records, inventory_of(resources), OWN)
        self.assertEqual([c.kind for c in report.conflicts], ["duplicate"])
        self.assertFalse(report.actionable)

    def test_conflicting_generation_is_unknown(self):
        records = [record("op-3", resource_id="i-3", generation=2)]
        resources = [resource("op-3", "i-3", generation=1)]
        report = reconcile(records, inventory_of(resources), OWN)
        self.assertEqual([c.kind for c in report.conflicts], ["generation"])
        self.assertEqual(report.matched, ())
        self.assertFalse(report.actionable)

    def test_identity_conflict_across_pages(self):
        pages = {
            None: page("aws", None, [resource("op-4", "i-4", task="T4")], "c1"),
            "c1": page("aws", "c1", [resource("op-4", "i-4", task="OTHER")], None),
        }
        inventory = read_inventory(ScriptedReader(pages), "aws")
        report = reconcile([record("op-4", resource_id="i-4", task="T4")], inventory, OWN)
        self.assertIn("identity", [c.kind for c in report.conflicts])


# --- missing page / incomplete coverage -----------------------------------

class MissingPageTests(unittest.TestCase):
    """A failed page makes the sweep incomplete and withholds confirmation."""

    def _reader(self, second_page_ok):
        first = page("aws", None, [resource("op-1", "i-1"), resource("orphan-op", "i-orphan")], "c1")
        second = (page("aws", "c1", [resource("op-2", "i-2")], None) if second_page_ok
                  else Page("aws", "c1", error="throttled"))
        return ScriptedReader({None: first, "c1": second})

    def test_missing_page_is_incomplete(self):
        led = Ledger(tempfile.mkdtemp())
        led.record(record("op-1", resource_id="i-1"))
        report = Sweeper(led, self._reader(False), OWN).sweep()
        self.assertFalse(report.complete)
        self.assertFalse(report.actionable)
        self.assertEqual(len(report.unread), 1)
        self.assertEqual(report.orphans, ())  # not confirmed on a partial view
        self.assertEqual([s.resource_id for s in report.orphan_candidates], ["i-orphan"])

    def test_next_complete_sweep_confirms_orphan(self):
        led = Ledger(tempfile.mkdtemp())
        led.record(record("op-1", resource_id="i-1"))
        led.record(record("op-2", resource_id="i-2"))
        report = Sweeper(led, self._reader(True), OWN).sweep()
        self.assertTrue(report.complete)
        self.assertTrue(report.actionable)
        self.assertEqual([s.resource_id for s in report.orphans], ["i-orphan"])
        self.assertEqual(led.read_orphans(), ("i-orphan",))
        # A partial view never rewrites the confirmed set.
        Sweeper(led, self._reader(False), OWN).sweep()
        self.assertEqual(led.read_orphans(), ("i-orphan",))

    def test_cursor_loop_is_incomplete(self):
        looped = page("aws", None, [], "c1")
        reader = ScriptedReader({None: looped, "c1": page("aws", "c1", [], "c1")})
        inventory = read_inventory(reader, "aws")
        self.assertFalse(inventory.complete)
        self.assertTrue(any(p.error == "cursor loop" for p in inventory.unread))


# --- foreign jobs ---------------------------------------------------------

class ForeignJobTests(unittest.TestCase):
    """A resource outside our scope is reported, never owned or touched."""

    def test_foreign_job_is_quarantined(self):
        resources = [resource("op-1", "i-1"), resource("op-x", "i-x", workspace="astrid")]
        report = reconcile([record("op-1", resource_id="i-1")], inventory_of(resources), OWN)
        self.assertEqual([s.resource_id for s in report.foreign], ["i-x"])
        self.assertEqual(report.orphans, ())  # a foreign job is not our orphan
        self.assertEqual(report.orphan_candidates, ())
        self.assertTrue(report.actionable)

    def test_other_run_same_workspace_is_foreign(self):
        resources = [resource("op-1", "i-1"), resource("op-y", "i-y", run="other-run")]
        report = reconcile([record("op-1", resource_id="i-1")], inventory_of(resources), OWN)
        self.assertEqual([s.resource_id for s in report.foreign], ["i-y"])


# --- unresolved operation IDs --------------------------------------------

class UnresolvedTests(unittest.TestCase):
    """An operation with no resource is retained and surfaced."""

    def test_unaccounted_intent_blocks_action(self):
        # A lost create reply leaves an unbound intent: not actionable.
        report = reconcile([record("op-lost")], inventory_of([]), OWN)
        self.assertEqual(report.unresolved_operation_ids, ("op-lost",))
        self.assertEqual(report.unaccounted_operation_ids, ("op-lost",))
        self.assertFalse(report.actionable)

    def test_bound_absent_resource_is_accounted(self):
        # A bound record whose resource the provider no longer lists is gone.
        report = reconcile([record("op-gone", resource_id="i-gone")], inventory_of([]), OWN)
        self.assertEqual(report.unresolved_operation_ids, ("op-gone",))
        self.assertEqual(report.unaccounted, ())
        self.assertTrue(report.actionable)

    def test_unresolved_survives_restart(self):
        root = tempfile.mkdtemp()
        Ledger(root).record(record("op-lost"))
        report = Sweeper(Ledger(root), ScriptedReader({None: one_page("aws", [])}), OWN).sweep()
        self.assertEqual(report.unresolved_operation_ids, ("op-lost",))
        self.assertEqual(Ledger(root).records()[0].operation_id, "op-lost")


# --- ledger identity rules ------------------------------------------------

class LedgerRulesTests(unittest.TestCase):
    def test_record_refuses_a_different_intent(self):
        led = Ledger(tempfile.mkdtemp())
        led.record(record("op-1", task="T1"))
        with self.assertRaises(InventoryError):
            led.record(record("op-1", task="DIFFERENT"))

    def test_binding_is_idempotent_and_rebind_refused(self):
        led = Ledger(tempfile.mkdtemp())
        led.record(record("op-1"))
        self.assertEqual(led.bind("op-1", "i-1").resource_id, "i-1")
        self.assertEqual(led.bind("op-1", "i-1").resource_id, "i-1")
        with self.assertRaises(InventoryError):
            led.bind("op-1", "i-2")

    def test_bind_without_intent_refused(self):
        with self.assertRaises(InventoryError):
            Ledger(tempfile.mkdtemp()).bind("op-none", "i-1")

    def test_record_validates_identity(self):
        with self.assertRaises(InventoryError):
            record("op 1")  # whitespace is not an operation token
        with self.assertRaises(InventoryError):
            record("op-1", generation=-1)


# --- Lead review regressions (RT-2 HOLD) ----------------------------------

class LedgerBindingSafetyTests(unittest.TestCase):
    """Regressions for the RT-2 review HOLD: a partial or conflicted sweep
    never writes a binding, and an identity mismatch is a conflict, never a
    silent match or a false orphan."""

    def test_incomplete_sweep_does_not_bind(self):
        led = Ledger(tempfile.mkdtemp())
        led.record(record("op-1"))
        pages = {None: page("aws", None, [resource("op-1", "i-1")], "c1"),
                 "c1": Page("aws", "c1", error="throttled")}
        report = Sweeper(led, ScriptedReader(pages), OWN).sweep()
        self.assertFalse(report.complete)
        self.assertEqual(report.bindings, ())
        self.assertIsNone(led.get("op-1").resource_id)  # no irreversible pick

    def test_cross_page_identity_conflict_does_not_bind(self):
        pages = {None: page("aws", None, [resource("op-4", "i-4", task="T4")], "c1"),
                 "c1": page("aws", "c1",
                            [resource("op-OTHER", "i-4", task="OTHER", generation=99)], None)}
        inventory = read_inventory(ScriptedReader(pages), "aws")
        report = reconcile([record("op-4", task="T4")], inventory, OWN)
        self.assertIn("identity", [c.kind for c in report.conflicts])
        self.assertEqual(report.matched, ())
        self.assertEqual(report.bindings, ())

    def test_resource_id_drift_is_conflict_not_false_orphan(self):
        records = [record("op-1", resource_id="i-1")]
        resources = [resource("op-DRIFT", "i-1", task="OTHER", attempt="OTHER")]
        report = reconcile(records, inventory_of(resources), OWN)
        self.assertIn("identity", [c.kind for c in report.conflicts])
        self.assertEqual(report.orphans, ())
        self.assertEqual(report.orphan_candidates, ())
        self.assertFalse(report.actionable)

    def test_identity_mismatch_blocks_match_and_bind(self):
        records = [record("op-3", task="T1", attempt="a1")]
        resources = [resource("op-3", "i-3", task="WRONG-TASK", attempt="WRONG-ATTEMPT")]
        report = reconcile(records, inventory_of(resources), OWN)
        self.assertIn("identity", [c.kind for c in report.conflicts])
        self.assertEqual(report.matched, ())
        self.assertEqual(report.bindings, ())
        self.assertFalse(report.actionable)

    def test_record_outside_ownership_scope_conflicts(self):
        records = [record("op-1", run="other-run", resource_id="i-1")]
        report = reconcile(records, inventory_of([resource("op-1", "i-1")]), OWN)
        self.assertIn("scope", [c.kind for c in report.conflicts])
        self.assertFalse(report.actionable)

    def test_one_resource_bound_to_two_operations_conflicts(self):
        records = [record("op-1", resource_id="i-1"), record("op-2", resource_id="i-1")]
        report = reconcile(records, inventory_of([resource("op-1", "i-1")]), OWN)
        self.assertIn("duplicate", [c.kind for c in report.conflicts])
        self.assertFalse(report.actionable)

    def test_cross_scope_duplicate_id_conflicts(self):
        pages = {None: page("aws", None, [resource("op-1", "i-x")], "c1"),
                 "c1": page("aws", "c1",
                            [resource("op-2", "i-x", workspace="astrid")], None)}
        inventory = read_inventory(ScriptedReader(pages), "aws")
        report = reconcile([record("op-1", resource_id="i-x")], inventory, OWN)
        self.assertIn("identity", [c.kind for c in report.conflicts])
        self.assertEqual([s.resource_id for s in report.orphan_candidates], [])


# --- redacted shared surface ---------------------------------------------

class RenderTests(unittest.TestCase):
    def test_render_report_redacts_secrets_and_counts(self):
        secret = "ghp_" + "A" * 36
        bad = Page("aws", "c1", error=f"denied while using {secret}")
        reader = ScriptedReader({None: page("aws", None, [resource("op-1", "i-1")], "c1"),
                                 "c1": bad})
        led = Ledger(tempfile.mkdtemp())
        led.record(record("op-1", resource_id="i-1"))
        report = Sweeper(led, reader, OWN).sweep()
        text = render_report(report)
        self.assertNotIn(secret, text)
        self.assertIn("[redacted]", text)
        self.assertIn("INCOMPLETE", text)

    def test_render_lists_orphans_and_unresolved(self):
        report = reconcile(
            [record("op-lost", resource_id="i-gone")],
            inventory_of([resource("orphan-op", "i-orphan")]), OWN)
        text = render_report(report)
        self.assertIn("i-orphan", text)
        self.assertIn("op-lost", text)


if __name__ == "__main__":
    unittest.main()
