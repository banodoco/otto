"""PT-16b / PT-18. Five simulated working days, with no elapsed pilot or dispatch."""
from datetime import datetime
import json

from otto import dated_edit, dated_insert
from test_dated_work import DatedCase, LEAD, PROJECT


class FiveDayRehearsal(DatedCase):
    """Use only the disposable copy of the public Lantern walk example."""

    def advance(self, day, time):
        instant = f"2027-01-{day}T{time}:00Z"
        self.assertGreater(instant, getattr(self, "now", ""))
        self.assertEqual(datetime.fromisoformat(instant).weekday(), day - 11)
        self.now = instant

    def snapshot(self, **kw):
        # The inherited receipt builder reads the current subject here too.
        kw.setdefault("at", self.now)
        view = super().snapshot(**kw)
        self.assertFalse(view["dispatch"])
        return view

    def receipt(self, key, kind, evidence, **kw):
        result = self.record(key, kind, at=self.now, evidence=evidence, **kw)
        self.assertTrue(result["applied"])
        self.assertFalse(result["dispatch"])
        self.assertEqual(result["observed_at"], self.now)
        return result

    def move_block(self, target):
        args = dict(at=self.now, zone="UTC",
                    change=dict(ref=PROJECT + "B", actor=LEAD, set=dict(target=target)))
        proposal = dated_edit.preview(self.root, **args)
        self.assertEqual([r["ref"] for r in proposal["changed"]], [PROJECT + "B"])
        result = dated_edit.preview(self.root, **args, apply=proposal["preview_id"])
        self.assertTrue(result["applied"])
        self.assertFalse(result["dispatch"])

    def test_monday_to_friday(self):
        self.advance(11, "09:00")
        original = self.snapshot()
        self.assertTrue(all(i["state"] == "proposed" for i in original["items"]))
        files = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

        # Monday. Confirm only the fictional copy, bind generation 1 holders
        # and spread its compressed one-day example over a working week.
        self.confirm()
        for hour, day in (("13:00", 12), ("14:00", 13), ("14:30", 13), ("16:00", 14)):
            self.substitute(self.project, f"01-11T{hour}", f"01-{day}T{hour}")
        self.assertEqual([k for k, r in self.rows().items() if r["eligible"]], ["A"])
        decision = self.receipt("A", "accept", "Moonrise on brief revision 1")
        self.assertEqual(decision["newly_ready"], [PROJECT + "C", PROJECT + "V"])
        self.advance(11, "09:10")
        for key in ("C", "V"):
            self.receipt(key, "offer", "Draft from Moonrise revision 1")
        self.advance(11, "09:15")
        for key, holder in (("C", "agent:writing-1"), ("V", "agent:design-1")):
            self.receipt(key, "acknowledge", "Draft picked up", offer=key + "-offer")
            self.assertEqual(self.rows()[key]["handoff"]["holder"], holder)
        self.assertEqual({k for k, r in self.rows().items() if r["state"] == "acknowledged"},
                         {"C", "V"})

        # Tuesday. Copy alone releases translation while the poster continues.
        self.advance(12, "12:30")
        self.checked("C", "writing-v1")
        first = self.receipt("C", "complete", "Invitation writing-v1")
        self.assertEqual(first["newly_ready"], [PROJECT + "E"])
        self.assertEqual(self.rows()["V"]["state"], "acknowledged")
        self.assertFalse(self.rows()["D"]["eligible"])
        self.advance(12, "15:00")
        self.checked("E", "editor-v1")
        self.receipt("E", "complete", "Translation editor-v1 of writing-v1")
        translation = self.rows()["E"]["result"]

        # Wednesday. A reversible timing edit cannot move either member or the review.
        self.advance(13, "09:00")
        unchanged = self.snapshot()
        self.move_block("2027-01-13T15:00:00Z")
        self.move_block("2027-01-13T14:30:00Z")
        self.assertEqual(self.snapshot(), unchanged)
        self.advance(13, "13:45")
        self.checked("V", "design-v1")
        second = self.receipt("V", "complete", "Poster design-v1")
        self.assertEqual(second["newly_ready"], [PROJECT + "D"])
        self.assertTrue(self.rows()["B"]["completed"])

        # Thursday. Compare an optional extra check, then decline the patch.
        self.advance(14, "09:00")
        before = self.snapshot()
        spec = json.loads((self.root / "insert.json").read_text())
        spec.update(after=["B"], before={"D": "*"})
        spec["block"]["target"] = "2027-01-14T11:00:00Z"
        proposal = dated_insert.insert(self.root, at=self.now, zone="UTC", spec=spec)
        self.assertFalse(proposal["can_apply"] or proposal["applied"] or proposal["dispatch"])
        self.assertEqual(proposal["newly_blocked"], [PROJECT + "D"])
        changes = {r["ref"]: r for r in proposal["changed"]}
        self.assertFalse(changes[PROJECT + "D"]["after"]["eligible"])
        self.assertNotIn(PROJECT + "E", changes)
        self.assertEqual(self.snapshot(), before)
        self.advance(14, "12:00")
        self.checked("D", "pair-v1")
        self.receipt("D", "accept", "Reviewed design-v1 and writing-v1 together")
        self.assertTrue(self.rows()["D"]["completed"])

        # Friday. Reopen only the poster. Its review becomes historical.
        self.advance(15, "09:00")
        reopened = self.receipt("V", "reopen", "Revise poster contrast")
        self.assertEqual(set(reopened["invalidated"]), {PROJECT + k for k in "BDV"})
        rows = self.rows()
        self.assertEqual(rows["D"]["stale_events"], ["D-accept"])
        self.assertEqual(rows["D"]["state"], "waiting")
        self.assertEqual(rows["E"]["result"], translation)
        self.assertEqual([k for k, r in rows.items() if r["eligible"]], ["V"])
        initial = {r["id"]: r for r in unchanged["items"]}
        for key, field in (("C", "target"), ("V", "target"), ("D", "deadline")):
            self.assertEqual(rows[key][field], initial[key][field])

        # Discard the synthetic run only. Real source receipts stay append-only.
        for path in (self.tasks, self.question, self.project):
            path.write_bytes(files[path])
        self.assertEqual({p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}, files)
        self.assertEqual(self.snapshot(at=original["at"]), original)
