"""Synthetic rehearsal of planning edits and local event receipts."""
from pathlib import Path
import shutil
import stat
import subprocess
from tempfile import TemporaryDirectory
import tomllib
import unittest
from unittest.mock import patch

from otto import dated_edit
from otto.dated_work import snapshot
from otto.task_events import TaskEventStore, new_event

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "dated-work"
BRIEF = "documents/commitments.toml"
PLAN = "projects/launch/commitments.toml"
TABLE = "projects/launch/tasks.md"
CLOCK = {"at": "2027-01-11T09:00:00Z", "zone": "UTC"}
DOC = "studio::document:brief::"
TASK = "studio::project:launch::"
PRODUCER = "role:producer"
MERGED = "[x] [MERGED](https://github.com/o/r/pull/1)"


def edit(ref, **fields):
    return {"ref": ref, "actor": PRODUCER, "set": fields}


class EditTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "workspace"
        shutil.copytree(EXAMPLE, self.root)
        self.plan = self.root / PLAN
        self.brief = self.root / BRIEF
        self.move = edit(TASK + "B", target="2027-01-11T15:00:00Z")

    def read(self, **kw):
        return {r["ref"]: r for r in snapshot(self.root, **{**CLOCK, **kw})["items"]}

    def preview(self, change, **kw):
        return dated_edit.preview(self.root, change=change, **{**CLOCK, **kw})

    def propose_only(self, change, **kw):
        result = self.preview(change, **kw)
        self.assertFalse(result["can_apply"])
        self.assertFalse(result["applied"])
        with self.assertRaisesRegex(ValueError, "proposal only"):
            self.preview(change, apply=result["preview_id"], **kw)
        return result

    def test_move_one_target_preserves_comments_bytes_and_other_dates(self):
        original = self.plan.read_text().replace('14:30:00Z"', '14:30:00Z"  # draft')
        original = original.rstrip().replace("\n", "\r\n").encode()
        self.plan.write_bytes(original)
        self.plan.chmod(0o640)
        before = self.read()
        result = self.preview(self.move)
        self.assertTrue(result["can_apply"])
        self.assertFalse(result["dispatch"])
        self.assertEqual(self.plan.read_bytes(), original)
        self.assertEqual(result["coverage"]["before"]["items"], 6)
        self.assertEqual(result["critical_path"]["before"], result["critical_path"]["after"])
        self.assertEqual(len(result["critical_path"]["before"]), 4)
        self.assertEqual(result["conflicts"]["after"], [])
        self.assertEqual([x["ref"] for x in result["changed"]], [TASK + "B"])
        self.assertIn(f"--- a/{PLAN}\n+++ b/{PLAN}\n", result["patch"])
        self.assertEqual(result, self.preview(self.move))
        applied = self.preview(self.move, apply=result["preview_id"], at="2027-01-11T09:01:00Z")
        self.assertTrue(applied["applied"])
        self.assertEqual(applied["revision"], result["after_revision"])
        self.assertEqual(stat.S_IMODE(self.plan.stat().st_mode), 0o640)
        self.assertEqual(self.plan.read_bytes(), original.replace(b"14:30:00", b"15:00:00"))
        after = self.read()
        for key in ("C", "V", "D", "E"):
            self.assertEqual(before[TASK + key], after[TASK + key])
        with self.assertRaisesRegex(ValueError, "stale"):
            self.preview(self.move, apply=result["preview_id"])

    def test_splice_multiline_values_and_remove_a_date(self):
        initial = self.plan.read_text().replace('["V", "C"]', '[\n "V",\n "C"\n] # keep')
        self.plan.write_text(initial.replace('14:30:00Z"', '14:30:00Z" # keep-date'))
        change = edit(TASK + "B", target=None, members=["V"], plan_day="2027-01-12",
                      summary='A # sign and "quote"')
        result = self.preview(change)
        self.preview(change, apply=result["preview_id"])
        self.assertIn('members = ["V"] # keep', self.plan.read_text())
        self.assertIn("# keep-date", self.plan.read_text())
        item = self.read()[TASK + "B"]
        self.assertNotIn("target", item)
        self.assertEqual(item["members"], [TASK + "V"])
        self.assertEqual(item["summary"], change["set"]["summary"])

    def test_propose_insert_between_block_and_review_without_blocking_translation(self):
        source = (self.root / TABLE).read_text()
        task = "| K Compare | N | V, C | Read only | Record comparison | [ ] |\n"
        table = source.replace("| D Review", task + "| D Review").replace(
            "| V, C | Owner feedback", "| V, C, K | Owner feedback")
        entry = '\n[[item]]\nid = "K"\nkind = "task"\nneeds = ["B"]\nintent = "proposed"\n'
        companion = self.plan.read_text() + entry
        for changes in ({PLAN: companion}, {TABLE: table}):
            with self.assertRaises(ValueError):
                self.preview({"replace": changes})
        result = self.propose_only({"replace": {PLAN: companion, TABLE: table}})
        self.assertEqual(result["coverage"]["after"]["items"], 7)
        self.assertEqual(result["critical_path"]["after"][-3:], [TASK + k for k in "BKD"])
        changed = {r["ref"]: r for r in result["changed"]}
        self.assertIn(TASK + "K", changed[TASK + "D"]["after"]["requires"])
        self.assertNotIn(TASK + "E", changed)
        self.assertNotIn("role:editor", result["affected_holders"])
        self.assertIn(f"+++ b/{TABLE}", result["patch"])
        self.assertIn(f"+++ b/{PLAN}", result["patch"])
        self.assertEqual((self.root / TABLE).read_text(), source)
        self.assertNotIn('id = "K"', self.plan.read_text())

    def test_add_is_patch_only_and_rejects_duplicate_and_confirmed_items(self):
        add = dict(kind="request", id="J", section="Choose the opening", summary="Compare",
                   assignee="person:owner", follow_up=PRODUCER)
        change = {"companion": BRIEF, "add": add}
        result = self.propose_only(change)
        self.assertIn('+id = "J"', result["patch"])
        self.assertEqual(result, self.preview(change))
        for bad in (dict(id="A"), dict(intent="confirmed"), dict(id="X", unknown="text"),
                    dict(holder="role:lead", generation=2)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.preview({"companion": BRIEF, "add": {**add, **bad}})

    def test_missing_holder_partial_selection_and_no_implied_authority(self):
        change = edit(DOC + "A", plan_day="2027-01-11")
        part = self.propose_only(change, paths=[BRIEF])
        self.assertFalse(part["coverage"]["before"]["complete"])
        self.assertTrue(self.preview(change, paths=[BRIEF, PLAN])["can_apply"])
        self.propose_only({"ref": DOC + "A", "set": change["set"]})
        self.brief.write_text(self.brief.read_text().replace('follow_up = "role:producer"', ""))
        self.propose_only(change)

    def test_invalid_controls_paths_graph_and_evidence_are_rejected(self):
        plan = self.plan.read_text()
        source = (self.root / TABLE).read_text()
        cases = [
            {**self.move, "actor": "person:outsider"}, {**self.move, "unknown": 1},
            edit(TASK + "B", id="X"), edit(TASK + "V", kind="request"),
            edit(TASK + "V", needs=["B"]), edit(TASK + "V", needs=["ghost"]),
            edit(TASK + "B", deadline="2027-01-05", not_before="2027-02-01"),
            edit(TASK + "B", target=True), edit(TASK + "C", intent="confirmed"),
            edit(TASK + "C", assignee="agent:other"), edit(TASK + "C", generation=1),
            {"replace": {"otto.toml": ""}}, {"replace": {"../other.toml": ""}},
            {"replace": {PLAN: plan.replace('id = "E"', 'id = "Z"')}},
            {"replace": {PLAN: plan.replace("proposed", "confirmed")}},
            {"replace": {TABLE: source.replace("[ ] Held for A", "[x] [proof](output.md)")}},
            {"replace": {TABLE: "# Unrelated instructions\n" + source}},
            {"replace": {"documents/brief.md": (
                (self.root / "documents/brief.md").read_text() + "\n## Other\nUnrelated.\n")}},
        ]
        for change in cases:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.preview(change)
        self.assertEqual(self.plan.read_text(), plan)

    def test_conflicts_and_unresolved_source_zones(self):
        result = self.preview(edit(TASK + "B", target="2027-01-11T17:00:00Z"))
        self.assertTrue(any(x.get("predecessor") == TASK + "B" and x["ref"] == TASK + "D"
                            for x in result["conflicts"]["after"]))
        result = self.preview(edit(TASK + "V", check_at="2027-02-12"))
        self.assertTrue(any("zone" in c["reason"] for c in result["conflicts"]["after"]))
        self.plan.write_text('zone = "Pacific/Kiritimati"\n' + self.plan.read_text())
        result = self.preview(edit(TASK + "V", deadline="2027-01-11"))
        self.assertIn(dict(ref=TASK + "V", reason="target after deadline"),
                      result["conflicts"]["after"])

    def test_compare_and_swap_binds_sources_zone_state_and_operation(self):
        token = self.preview(self.move)["preview_id"]
        other = edit(TASK + "B", target="2027-01-11T15:00:01Z")
        for change, options in ((other, {}), (self.move, {"zone": "Europe/Paris"}),
                                (self.move, {"at": "2027-01-11T12:00:00Z"})):
            with self.assertRaisesRegex(ValueError, "stale"):
                self.preview(change, apply=token, **options)
        self.brief.write_text(self.brief.read_text() + "\n# competing change")
        with self.assertRaisesRegex(ValueError, "stale"):
            self.preview(self.move, apply=token)
        self.assertIn("14:30:00", self.plan.read_text())

    def test_lock_refusal_and_atomic_replace_failure_clean_up(self):
        token = self.preview(self.move)["preview_id"]
        lock = self.root / dated_edit._LOCK
        lock.mkdir()
        with self.assertRaisesRegex(ValueError, "locked"):
            self.preview(self.move, apply=token)
        lock.rmdir()
        with patch("otto.dated_edit.os.replace", side_effect=OSError("interrupted")):
            with self.assertRaisesRegex(ValueError, "interrupted"):
                self.preview(self.move, apply=token)
        self.assertIn("14:30:00", self.plan.read_text())
        self.assertFalse(lock.exists())
        self.assertFalse(list(self.plan.parent.glob(".*")))

    def test_concurrent_change_to_a_sibling_stops_the_write(self):
        token = self.preview(self.move)["preview_id"]
        def intervene(_fd):
            self.brief.write_text(self.brief.read_text() + "\n# late edit")
        with patch("otto.dated_edit.os.fsync", side_effect=intervene):
            with self.assertRaisesRegex(ValueError, "stale"):
                self.preview(self.move, apply=token)
        self.assertIn("14:30:00", self.plan.read_text())
        self.assertTrue(self.brief.read_text().endswith("# late edit"))

    def test_target_replaced_by_symlink_cannot_redirect_a_write(self):
        token = self.preview(self.move)["preview_id"]
        other = self.root / "other.toml"
        self.plan.rename(other)
        self.plan.symlink_to(other)
        with self.assertRaises(ValueError):
            self.preview(self.move, apply=token)
        self.assertIn("14:30:00", other.read_text())


    def confirmed(self):
        text = self.brief.read_text().replace('intent = "proposed"', 'intent = "confirmed"')
        text += """
[[item]]
id = "F"
kind = "request"
section = "Choose the opening"
summary = "Draft an invitation"
needs = ["A"]
assignee = "agent:writer"
holder = "agent:writer-1"
generation = 3
follow_up = "role:producer"
intent = "confirmed"
subject = "draft-v1"
"""
        self.brief.write_bytes(text.rstrip().replace("\n", "\r\n").encode())
        return self.event("A", "accept", "person:owner", "choice")

    def event(self, key, kind, actor, event_id, **kw):
        ref = DOC + key
        return dict(item=ref, kind=kind, actor=actor, event_id=event_id, evidence='Version "A" #1',
                    subject=self.read()[ref]["fingerprint"], **kw)

    def record(self, event, **kw):
        return dated_edit.record_event(self.root, **{**CLOCK, **event, **kw})

    def apply_event(self, event):
        result = self.record(event)
        self.assertTrue(result["can_apply"])
        applied = self.record(event, apply=result["preview_id"])
        self.assertTrue(applied["applied"])
        return applied

    def test_append_typed_event_and_replay_once_with_clock_drift(self):
        event = self.confirmed()
        before = self.brief.read_bytes()
        result = self.apply_event(event)
        self.assertEqual(result["newly_ready"], [DOC + "F"])
        self.assertEqual(result["invalidated"], [])
        self.assertEqual(self.read()[DOC + "A"]["state"], "done")
        saved = self.brief.read_bytes()
        self.assertTrue(saved.startswith(before + b"\r\n\r\n[[event]]\r\n"))
        self.assertNotIn(b"\n", saved.replace(b"\r\n", b""))
        row, = tomllib.loads(saved.decode())["event"]
        self.assertEqual(row["evidence"], event["evidence"])
        self.assertEqual((row["holder"], row["generation"]), ("person:owner", 1))
        replay = self.record(event, apply=result["preview_id"], at="2027-01-11T09:30:00Z")
        self.assertTrue(replay["replay"])
        self.assertFalse(replay["applied"])
        self.assertEqual(replay["patch"], "")
        with self.assertRaises(ValueError):
            self.record(event, evidence="Conflicting answer")
        self.assertEqual(saved, self.brief.read_bytes())

    def test_partial_event_and_later_recording(self):
        event = self.confirmed()
        partial = self.record(event, paths=[BRIEF])
        self.assertFalse(partial["can_apply"])
        with self.assertRaisesRegex(ValueError, "all local"):
            self.record(event, paths=[BRIEF], apply=partial["preview_id"])
        result = self.record(event)
        for override in (dict(at="2027-01-11T09:02:00Z"), dict(recorded_at="2027-01-11T09:02:00Z"),
                         dict(evidence="Different evidence")):
            with self.assertRaisesRegex(ValueError, "stale"):
                self.record(event, apply=result["preview_id"], **override)
        later = "2027-01-11T09:04:00Z"
        self.apply_event(dict(event, recorded_at=later))
        self.assertFalse(self.read()[DOC + "A"]["completed"])
        self.assertTrue(self.read(at=later)[DOC + "A"]["completed"])

    def test_reopening_keeps_history_and_invalidates_the_prior_subject(self):
        event = self.confirmed()
        self.apply_event(event)
        before = self.brief.read_bytes()
        modified = self.brief.read_text().replace('kind = "accept"', 'kind = "decline"')
        for tampered in (modified, modified.split("[[event]]")[0]):
            with self.assertRaisesRegex(ValueError, "history"):
                self.preview({"replace": {BRIEF: tampered}})
        self.assertEqual(before, self.brief.read_bytes())
        reopen = self.event("A", "reopen", PRODUCER, "reopen-1")
        result = self.apply_event(reopen)
        self.assertIn(DOC + "A", result["invalidated"])
        self.assertIn(DOC + "F", result["newly_blocked"])
        self.assertEqual(self.read()[DOC + "A"]["history"], ["choice", "reopen-1"])
        with self.assertRaisesRegex(ValueError, "stale"):
            self.record(event, event_id="choice-2")
        self.assertTrue(self.record(event)["replay"])
        self.assertFalse(self.read()[DOC + "A"]["completed"])

    def test_accepted_choice_survives_attention_date_but_not_new_subject(self):
        self.apply_event(self.confirmed())
        move = edit(DOC + "A", plan_day="2027-02-01")
        result = self.preview(move)
        self.assertFalse(result["invalidated"])
        self.preview(move, apply=result["preview_id"])
        self.assertTrue(self.read()[DOC + "A"]["completed"])
        revision = edit(DOC + "A", subject="version-2")
        result = self.preview(revision)
        self.assertIn(DOC + "A", result["invalidated"])
        self.assertIn(DOC + "F", result["newly_blocked"])
        self.assertEqual(result["newly_ready"], [DOC + "A"])

    def test_handoff_cannot_be_edited_directly_or_by_invalidating_its_inputs(self):
        self.apply_event(self.confirmed())
        offer = self.event("F", "offer", PRODUCER, "offer-1")
        self.apply_event(offer)
        self.assertEqual(self.read()[DOC + "F"]["state"], "offered")
        self.propose_only(edit(DOC + "F", check_at="2027-01-11T12:00:00Z"))
        self.propose_only(edit(DOC + "A", subject="v2"))
        ack = self.event("F", "acknowledge", "agent:writer-1", "ack-1", offer="offer-1")
        with self.assertRaises(ValueError):
            self.record(ack, actor="agent:writer-2")
        self.apply_event(ack)
        self.assertEqual(self.read()[DOC + "F"]["state"], "acknowledged")
        self.propose_only(edit(DOC + "F", subject="draft-v2"))
        self.apply_event(self.event("F", "complete", "agent:writer-1", "completion-1"))
        self.assertTrue(self.read()[DOC + "F"]["completed"])

    def test_hold_and_confirmed_gate_need_source_review(self):
        self.apply_event(self.confirmed())
        self.propose_only(edit(DOC + "A", action="work"))
        change = edit(DOC + "F", hold="Await the editor")
        result = self.preview(change)
        self.assertIn(DOC + "F", result["newly_blocked"])
        self.preview(change, apply=result["preview_id"])
        self.assertEqual(self.read()[DOC + "F"]["state"], "held")
        self.propose_only(edit(DOC + "F", hold=None))
        with self.assertRaises(ValueError):
            self.record(self.event("F", "offer", PRODUCER, "offer-1"))

    def test_stale_assignment_cannot_record(self):
        self.apply_event(self.confirmed())
        event = self.event("F", "offer", PRODUCER, "offer-new")
        token = self.record(event)["preview_id"]
        self.brief.write_text(self.brief.read_text().replace("writer-1", "writer-2").replace(
            "generation = 3", "generation = 4"))
        with self.assertRaisesRegex(ValueError, "stale"):
            self.record(event, apply=token)


    def test_member_insertion_delays_only_whole_block_consumers(self):
        choice = self.confirmed()
        self.brief.write_text(self.brief.read_text() + """

[[item]]
id = "J"
kind = "block"
summary = "Drafts"
members = ["F"]
follow_up = "role:producer"
intent = "confirmed"
""" + "".join(f"""
[[item]]
id = "{key}"
kind = "request"
section = "Choose the opening"
summary = "Check {key}"
assignee = "person:owner"
action = "input"
needs = ["{dependency}"]
follow_up = "role:producer"
intent = "confirmed"
""" for key, dependency in (("G", "A"), ("Both", "J"), ("Copy", "F"))))
        self.apply_event(choice)
        self.apply_event(self.event("F", "complete", "agent:writer-1", "draft-1"))
        before = self.read()
        self.assertTrue(before[DOC + "Both"]["eligible"])
        self.assertTrue(before[DOC + "Copy"]["eligible"])
        change = edit(DOC + "J", members=["F", "G"])
        result = self.preview(change)
        self.assertEqual(result["newly_blocked"], [DOC + "Both", DOC + "J"])
        self.preview(change, apply=result["preview_id"])
        after = self.read()
        self.assertEqual(before[DOC + "Copy"], after[DOC + "Copy"])
        self.assertTrue(after[DOC + "G"]["eligible"])
        self.assertFalse(after[DOC + "Both"]["eligible"])

    def test_explicit_rejection_and_old_retry_never_release_more_work(self):
        initial = self.confirmed()
        rejected = dict(initial, kind="decline")
        self.apply_event(rejected)
        self.assertEqual(self.read()[DOC + "A"]["state"], "declined")
        self.assertFalse(self.read()[DOC + "F"]["eligible"])
        self.assertTrue(self.record(rejected)["replay"])
        with self.assertRaises(ValueError):
            self.record(initial)

    def test_delayed_receipt_cannot_conflict_with_an_earlier_one(self):
        event = self.confirmed()
        self.apply_event(dict(event, recorded_at="2027-01-11T09:05:00Z"))
        before = self.brief.read_bytes()
        with self.assertRaises(ValueError):
            self.record(event, event_id="other", kind="decline",
                        at="2027-01-11T09:01:00Z", recorded_at="2027-01-11T09:06:00Z")
        self.assertEqual(self.brief.read_bytes(), before)

    def test_event_only_change_between_preview_and_apply_refuses_stale(self):
        """F7: an event-only hold or tick after a preview is refused as stale."""
        subprocess.run(["git", "init", "-q", str(self.root)], check=True, capture_output=True)
        before = self.plan.read_bytes()
        store = TaskEventStore(self.root / "projects/launch", "launch")
        for task_id, kind, fields in (("V", "hold", {"reason": "awaiting legal clearance"}),
                                      ("C", "tick", {"meta": {"status": MERGED}})):
            with self.subTest(kind=kind):
                result = self.preview(self.move)
                self.assertTrue(result["can_apply"])
                store.append([new_event("launch", task_id, kind, "agent:design-1", **fields)],
                             expected=store.head())
                # The event ref moved, so the observation digest moved with it.
                self.assertNotEqual(self.preview(self.move)["revision"], result["revision"])
                with self.assertRaisesRegex(ValueError, "stale"):
                    self.preview(self.move, apply=result["preview_id"])
        self.assertEqual(self.plan.read_bytes(), before)

    def test_a_ref_moving_during_the_read_refuses_rather_than_mixing_observations(self):
        """R2-6: a preview never folds one commit's nodes against another's revision."""
        subprocess.run(["git", "init", "-q", str(self.root)], check=True, capture_output=True)
        before = self.plan.read_bytes()
        store = TaskEventStore(self.root / "projects/launch", "launch")
        store.append([new_event("launch", "B", "hold", "agent:design-1", reason="first")],
                     expected=store.head())
        from otto import dated_source
        real = dated_source._event_refs
        windows = []

        def observing(scopes):
            refs = real(scopes)
            windows.append(dict(refs))
            if len(windows) == 1:
                store.append([new_event("launch", "C", "tick", "agent:design-2",
                                        meta={"status": MERGED})], expected=store.head())
            return refs

        with patch("otto.dated_source._event_refs", side_effect=observing):
            with self.assertRaisesRegex(ValueError, "moved"):
                self.preview(self.move)
        self.assertNotEqual(windows[0], windows[1])
        self.assertEqual(self.plan.read_bytes(), before)
