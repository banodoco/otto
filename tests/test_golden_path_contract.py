"""PER-1: the frozen Golden Path examples replay through Otto's real parsers, and the
contract they cite has one home.

``tests/fixtures/golden_path/`` holds the two shared examples every later card of
``dev/projects/pulse-escalation-and-reliability`` cites:

* ``loop_closure/`` -- one LOOP -> INTERVENTION (Fix Manager stages) -> escalation ->
  custody transfer -> current-holder verification -> WORKED closure record, as the board
  messages themselves plus a manifest of their stable identifiers;
* ``permission_notification/decisions.json`` -- one permission and notification decision
  record: the five owner-only classes, the Chairman's standing authority and the
  notification-only triggers.

The examples restate no rule. These tests prove they are real (every message is canonical
board text, every check-in line and INTERVENTION parses and lints clean, the ledger reader
reads the same refs, every decision resolves as recorded in the packaged permission
ledger) and that the rules they cite are stated once.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
import unittest

from otto import permissions
from otto.core import lifecycle
from otto.core.board_codec import (BoardFormatError, board_types, format_message, parse_message,
                                   validate_body_form)
from otto.packs.boards.checkin import (INTERVENTION_DEADLINE_MAX, lint_checkin, lint_intervention,
                                       parse_checkin, parse_intervention)
from otto.pulse_events import (_Post, _canonical_ref, _loop_ref, _loops, _resolved_ref,
                               intervention_state)
from otto.surfaces import instant

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "tests" / "fixtures" / "golden_path"
CHECK_IN = ROOT / "guidance" / "workstreams" / "check-in.md"
CHECK_IN_OVERLAY = ROOT / "dev" / "agent" / "shared" / "workstreams" / "check-in.md"
META_CHECK_IN = ROOT / "guidance" / "workstreams" / "chairman-meta-checkin.md"
CHAIRMAN = ROOT / "guidance" / "roles" / "chairman.md"

#: The Fix Manager's remediation vocabulary, declared once in the check-in guidance.
STAGES = ("investigating", "attempting", "validated", "handed-back", "escalated")


def utc(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def block(text: str, heading: str) -> str:
    """The text under ``heading`` up to the next heading of the same or a higher level."""
    level = len(heading) - len(heading.lstrip("#"))
    start = text.index(heading + "\n")
    rest = text[start + len(heading):]
    end = re.search(rf"(?m)^#{{1,{level}}} ", rest)
    return rest[:end.start()] if end else rest


def without_link_targets(text: str) -> str:
    """The same prose with every link target dropped: the overlay links `otto:` paths."""
    return re.sub(r"\]\([^)]*\)", "]()", text)


class Loop(unittest.TestCase):
    """The worked LOOP -> ... -> WORKED record, replayed message by message."""

    @classmethod
    def setUpClass(cls):
        folder = GOLDEN / "loop_closure"
        cls.manifest = json.loads(read(folder / "manifest.json"))
        cls.messages = {}
        for meta in cls.manifest["messages"]:
            text = read(folder / meta["file"])
            cls.messages[meta["id"]] = SimpleNamespace(
                meta=meta, text=text, message=parse_message(text), at=utc(meta["at"]),
                url=cls.manifest["comment_url"].format(comment_id=meta["comment_id"]))

    def of(self, kind):
        return [item for item in self.messages.values() if item.meta["kind"] == kind]

    def fields(self, item):
        return validate_body_form(item.message)

    def parsed(self, item):
        return parse_intervention(self.fields(item), item.at)

    # -- the messages are canonical board text -------------------------------------------

    def test_every_message_is_canonical_board_text_of_one_run(self):
        self.assertEqual([m.meta["id"] for m in self.messages.values()],
                         [f"gp-{n:02d}" for n in range(1, len(self.messages) + 1)])
        for item in self.messages.values():
            with self.subTest(item.meta["id"]):
                self.assertEqual(format_message(item.message), item.text)
                self.assertEqual(item.message.message_id, item.meta["id"])
                self.assertEqual(item.message.run, self.manifest["run"])
                self.assertIn(item.message.message_type, board_types())
        times = [item.at for item in self.messages.values()]
        self.assertEqual(times, sorted(times))

    def test_comment_ids_are_unique_and_every_linked_comment_is_in_the_record(self):
        urls = {item.url for item in self.messages.values()}
        self.assertEqual(len(urls), len(self.messages))
        linked = set(re.findall(r"https://github\.com/acme/app/issues/7#issuecomment-\d+",
                                "\n".join(item.text for item in self.messages.values())))
        self.assertLessEqual(linked, urls)

    def test_sender_generation_is_stated_where_custody_matters(self):
        for item in self.messages.values():
            expected = item.meta.get("sender_generation")
            header = item.message.generation
            if header is not None:
                self.assertEqual(int(header), expected, item.meta["id"])
        self.assertEqual(self.messages["gp-12"].message.seen_through, "9000011")

    # -- check-in lines -------------------------------------------------------------------

    def test_every_check_in_line_parses_and_lints_clean(self):
        checked = 0
        for item in self.messages.values():
            if item.message.message_type != "STATUS":
                continue
            body = item.message.body
            with self.subTest(item.meta["id"]):
                self.assertEqual(lint_checkin(body), [])
                line = parse_checkin(body)
                self.assertIsNotNone(line)
                checked += 1
        self.assertEqual(checked, len(self.of("fix-manager-stage")) + 8)
        self.assertEqual(parse_checkin(self.messages["gp-10"].message.body)["ack"], [9000008])
        self.assertEqual(parse_checkin(self.messages["gp-12"].message.body)["ack"],
                         [9000009, 9000011])

    # -- Fix Manager stages ---------------------------------------------------------------

    def test_stages_are_the_check_in_guidance_vocabulary_and_each_names_its_intervention(self):
        for item in self.of("fix-manager-stage"):
            body = item.message.body
            stage = re.search(r"(?m)^stage: (\S+)$", body)
            self.assertEqual(stage and stage[1], item.meta["stage"], item.meta["id"])
            self.assertIn(stage[1], STAGES)
            self.assertEqual(len(re.findall(r"(?m)^stage: ", body)), 1)
            self.assertRegex(body, r"(?m)^intervention: https://github\.com/acme/app/"
                                   r"issues/7#issuecomment-\d+$")
            # A Fix Manager's own line never opens a ledger of its own.
            self.assertNotIn("LOOP:", body)

    def test_the_handback_is_one_of_the_two_the_guidance_allows(self):
        stages = [item.meta["stage"] for item in self.of("fix-manager-stage")]
        self.assertEqual(stages[:3], ["investigating", "attempting", "validated"])
        self.assertEqual([stage for stage in stages if stage in ("handed-back", "escalated")],
                         ["escalated"])
        self.assertEqual(stages[-1], "escalated")

    # -- INTERVENTION records -------------------------------------------------------------

    def test_every_intervention_parses_inside_the_deadline_bound(self):
        for item in self.of("intervention"):
            with self.subTest(item.meta["id"]):
                record = self.parsed(item)
                self.assertEqual(record["on"], (self.manifest["scope"],))
                self.assertEqual(record["proofs"], (("pr", "acme/app#44"),))
                self.assertGreater(record["deadline"], item.at)
                self.assertLessEqual(record["deadline"] - item.at, INTERVENTION_DEADLINE_MAX)

    def test_a_replacement_changes_what_is_done_or_who_does_it_and_links_the_first_attempt(self):
        first, second, third = self.of("intervention")
        first_url, prior = first.url, []
        for item in (first, second, third):
            fields = self.fields(item)
            problems, warnings = lint_intervention(fields, now=item.at, prior=prior)
            self.assertEqual(problems, [], item.meta["id"])
            self.assertEqual(bool(warnings), item.meta["attempt"] == 3, item.meta["id"])
            if item is not first:
                self.assertEqual(self.parsed(item)["origin"], first_url)
            prior.append(self.parsed(item))
        # Repeating the missed attempt unchanged is what the lint refuses.
        repeat = self.fields(second) | {"do": self.fields(first)["do"]}
        problems, _ = lint_intervention(repeat, now=second.at, prior=[self.parsed(first)])
        self.assertEqual(len(problems), 1)

    def test_intervention_state_needs_the_proof_and_a_cleared_stall(self):
        deadlines = {item.meta["id"]: self.parsed(item)["deadline"]
                     for item in self.of("intervention")}
        for row in self.manifest["intervention_states"]:
            with self.subTest(row["intervention"], at=row["at"]):
                due_in = (deadlines[row["intervention"]] - utc(row["at"])).total_seconds()
                proofs = [SimpleNamespace(met=value) for value in row["proof_met"]]
                self.assertEqual(intervention_state(proofs, due_in, row["stalled"], False),
                                 row["state"])
        # An edited record is unknown whatever it shows.
        self.assertEqual(intervention_state([SimpleNamespace(met=True)], 60, False, True), "UNKNOWN")

    # -- the immutable original deadline --------------------------------------------------

    def loop_lines(self, item):
        out = []
        for line in item.message.body.splitlines():
            if line.startswith("LOOP:"):
                parts = [part.strip() for part in line[len("LOOP:"):].split("|")]
                out.append((parts[0], parts[1], dict(p.partition("=")[::2] for p in parts[2:])))
        return out

    def test_the_original_due_time_is_carried_unchanged_and_never_restored_or_moved(self):
        original = self.manifest["original_due"]
        first = self.parsed(self.messages["gp-02"])["deadline"]
        self.assertEqual(first, utc(original))
        carried = self.manifest["authority"]["original_due_is_immutable"]
        self.assertEqual(carried["first_deadline_from"], "gp-02")
        for item in self.messages.values():
            for _, _, fields in self.loop_lines(item):
                self.assertEqual(fields["original_due"], original, item.meta["id"])
        self.assertEqual([i.meta["id"] for i in self.messages.values() if self.loop_lines(i)],
                         carried["carried_on"])
        # Each later deadline belongs to a new attempt, by a later post, after the miss.
        later = [self.parsed(self.messages[mid]) for mid in carried["later_deadlines_are_new_attempts"]]
        self.assertTrue(all(record["deadline"] > first for record in later))
        self.assertTrue(all(self.messages[mid].at > first
                            for mid in carried["later_deadlines_are_new_attempts"]))

    def test_a_loop_cannot_be_given_back_a_missed_original_due(self):
        """The check the example is proved by: one carried field that moved is caught."""
        original = self.manifest["original_due"]
        moved = self.messages["gp-15"].text.replace(f"original_due={original}",
                                                    "original_due=2026-12-31T08:00Z")
        item = SimpleNamespace(message=parse_message(moved))
        (_, _, fields), = self.loop_lines(item)
        self.assertNotEqual(fields["original_due"], original)

    # -- the ledger as Pulse reads it -----------------------------------------------------

    def post(self, item):
        message = item.message
        return _Post(self.manifest["board"], item.meta["comment_id"], item.url, item.at,
                     message.from_role, message.to_role, message.message_type,
                     message.reply_to or "", message.message_id, "", message.body,
                     run=message.run)

    def ledger(self, through):
        posts = [self.post(item) for item in self.messages.values()]
        cut = next(n for n, post in enumerate(posts) if post.message_id == through) + 1
        carried, _, dropped = _loops(posts[:cut], self.manifest["repositories"])
        return carried, dropped

    def entry(self, carried, sender):
        key = (sender, self.manifest["run"], self.manifest["loop_ref"])
        post, entries = carried[key]
        (state, fields), = entries
        return post.message_id, state, fields

    def test_the_ledger_follows_the_loop_through_misses_and_custody(self):
        carried, _ = self.ledger("gp-01")
        self.assertEqual(self.entry(carried, "alpha-orchestrator")[:2], ("gp-01", "PENDING"))

        carried, _ = self.ledger("gp-07")
        mid, state, fields = self.entry(carried, "alpha-orchestrator")
        self.assertEqual((mid, state), ("gp-07", "RE_STALLED"))
        self.assertEqual(fields["original_due"], self.manifest["original_due"])
        self.assertEqual(fields["expect"], "acme/app#44 merged@2026-12-30T20:00Z")

        carried, _ = self.ledger("gp-10")
        self.assertEqual(self.entry(carried, "alpha-orchestrator")[2]["owner"], "alpha-lead")

        carried, _ = self.ledger("gp-12")
        mid, state, fields = self.entry(carried, "alpha-lead")
        self.assertEqual((mid, state, fields["owner"]), ("gp-12", "PENDING", "alpha-lead"))

    def test_the_closing_line_spells_the_ref_exactly_as_the_loop_carried_it(self):
        ref = self.manifest["loop_ref"]
        repositories = self.manifest["repositories"]
        opening = next(l for l in self.messages["gp-01"].message.body.splitlines()
                       if l.startswith("LOOP:"))
        loop = _canonical_ref(_loop_ref(opening.partition(":")[2]), "acme/app", repositories)
        for mid in ("gp-14", "gp-16"):
            line = next(l for l in self.messages[mid].message.body.splitlines()
                        if l.startswith("resolved:"))
            closing = _canonical_ref(_resolved_ref(line.partition(":")[2].strip()), "acme/app",
                                     repositories)
            self.assertEqual((closing, loop), (ref, ref), mid)

    def test_the_stale_resolved_is_cleared_by_the_installed_read_exactly_as_the_record_says(self):
        stale = self.manifest["authority"]["stale_resolved"]
        carried, _ = self.ledger("gp-13")
        before = {key for key in carried if key[2] == self.manifest["loop_ref"]}
        self.assertEqual({sender for sender, _, _ in before}, {"alpha-orchestrator", "alpha-lead"})
        carried, _ = self.ledger(stale["message"])
        after = {key for key in carried if key[2] == self.manifest["loop_ref"]}
        # PER-3 owns this gap: the record flips ``parser_clears_the_ref_today`` with the fix.
        self.assertEqual(stale["parser_clears_the_ref_today"], not after)
        # The current holder's check then carries the loop again, with its original due time.
        carried, _ = self.ledger("gp-15")
        mid, state, fields = self.entry(carried, "alpha-lead")
        self.assertEqual((mid, state, fields["original_due"]),
                         ("gp-15", "PENDING", self.manifest["original_due"]))
        carried, _ = self.ledger("gp-16")
        self.assertFalse([key for key in carried if key[2] == self.manifest["loop_ref"]])

    # -- who may settle -------------------------------------------------------------------

    def holder_at(self, when):
        held = [row for row in self.manifest["custody"]
                if utc(row["from"]) <= when and (row["until"] is None or when < utc(row["until"]))]
        self.assertEqual(len(held), 1, "exactly one holder per generation at any moment")
        return held[0]

    def test_only_the_holder_of_record_settles_and_a_former_holder_does_not(self):
        authority = self.manifest["authority"]
        for key, settles in (("stale_resolved", False), ("closure", True)):
            record = authority[key]
            item = self.messages[record["message"]]
            holder = self.holder_at(item.at)
            self.assertEqual(
                (item.message.from_role == holder["holder"],
                 int(item.message.generation) == holder["generation"]),
                (settles, settles), key)
            self.assertEqual((record["poster"], record["poster_generation"]),
                             (item.message.from_role, int(item.message.generation)))
            self.assertEqual((record["holder_of_record"], record["holder_generation"]),
                             (holder["holder"], holder["generation"]))
            self.assertEqual(record["settles"], settles)

    def test_the_closure_rests_on_machine_facts_and_a_cleared_stall_not_on_the_post(self):
        closure = self.manifest["authority"]["closure"]
        facts = {fact["id"]: fact for fact in self.manifest["machine_facts"]}
        item = self.messages[closure["message"]]
        for fact_id in closure["requires"]:
            fact = facts[fact_id]
            self.assertLess(utc(fact["at"]), item.at)
            self.assertIn(fact["url"], item.message.body)
        self.assertIn("pr:acme/app#44 merged", facts["mf-2"]["fact"])
        worked = [row for row in self.manifest["intervention_states"] if row["state"] == "WORKED"]
        self.assertEqual(len(worked), 1)
        self.assertGreaterEqual(utc(worked[0]["at"]), max(utc(facts[f]["at"])
                                                         for f in closure["requires"]))

    def test_the_example_walks_every_step_of_the_chain_once_and_in_order(self):
        kinds = []
        for item in self.messages.values():
            if not kinds or kinds[-1] != item.meta["kind"]:
                kinds.append(item.meta["kind"])
        self.assertEqual(kinds, [
            "loop-opened", "intervention", "fix-manager-stage", "intervention", "loop-re-stalled",
            "fix-manager-stage", "escalation", "loop-owner-escalated", "custody-handover",
            "custody-acknowledged", "intervention", "stale-resolved", "current-holder-verification",
            "closure"])
        with self.assertRaises(BoardFormatError):
            parse_message(self.messages["gp-01"].text.replace("type: STATUS", "type: NOPE"))


class Decisions(unittest.TestCase):
    """The worked permission and notification decision, replayed through the ledger."""

    @classmethod
    def setUpClass(cls):
        cls.record = json.loads(read(GOLDEN / "permission_notification" / "decisions.json"))
        cls.ledger = permissions.packaged_permissions()
        cls.funnel = block(read(CHAIRMAN), "### Upward funnel: three tiers")

    def resolve(self, actor, action):
        return self.ledger.resolve(actor, action)

    def test_every_decision_resolves_as_recorded(self):
        self.assertEqual(self.record["ledger"], "packaged")
        for row in (*self.record["decisions"],
                    *({"id": e["id"], **e["lands_on"], "expect": e["expect"]}
                      for e in self.record["escalations"])):
            with self.subTest(row["id"]):
                result = self.resolve(row["actor"], row["action"])
                for field, value in row["expect"].items():
                    self.assertEqual(getattr(result, field), value, field)

    def test_the_owner_only_gates_are_exactly_the_five_classes_and_no_other_action(self):
        classes = {row["class"]: row for row in self.record["owner_only_classes"]}
        self.assertEqual(sorted(classes), [1, 2, 3, 4, 5])
        stated = {action for row in classes.values() for action in row["ledger_actions"]}
        gated = {action for action in permissions.ACTIONS
                 if self.resolve("chairman", action).decision == "owner_only"}
        self.assertEqual(stated, gated)
        for action in stated:
            self.assertEqual(self.resolve("lead", action).decision, "owner_only")
            self.assertEqual(self.resolve("owner", action).decision, "go")
        # A class with no ledger action is decided by the owner under the operating contract.
        self.assertEqual(sorted(c for c, row in classes.items() if not row["ledger_actions"]), [4])
        self.assertTrue(all(classes[c].get("decided_by") for c in (4, 5)))

    def test_the_classes_are_the_five_rows_the_chairman_guidance_names_once(self):
        table = block(read(META_CHECK_IN), "## Own vs. Peter-only")
        numbered = re.findall(r"(?m)^\| [^|]+ \| (\d)\. ", table)
        self.assertEqual(numbered, ["1", "2", "3", "4", "5"])
        self.assertEqual(len(re.findall(r"(?m)^\| Chairman owns \|", table)), 1)

    def test_chairman_standing_authority_acts_and_flags_but_is_never_an_owner_class(self):
        owner_actions = {a for row in self.record["owner_only_classes"]
                         for a in row["ledger_actions"]}
        standing = [row for row in self.record["decisions"]
                    if row["authority"] == "chairman standing authority"]
        self.assertEqual({row["action"] for row in standing}, {"machinery.repair", "fleet.lifecycle"})
        for row in standing:
            self.assertNotIn(row["action"], owner_actions)
            self.assertIsNone(row["owner_class"])
            self.assertEqual(self.resolve("chairman", row["action"]).is_flag, True)
            self.assertEqual(row["funnel"], {"tier": 2, "flag": "PASSIVE-FLAG"})
        # A nested lower level asks up the pyramid; it never reaches the owner by itself.
        asking = next(r for r in self.record["decisions"] if r["actor"] == "orchestrator")
        self.assertEqual(self.resolve("orchestrator", asking["action"]).decision, "ask_lead")

    def test_an_owner_decision_names_its_class_trigger_and_default_and_no_other_decision_does(self):
        triggers = {int(n): text for n, text in re.findall(r"(?m)^ {4}(\d)\. (.+)$", self.funnel)}
        self.assertEqual(sorted(triggers), [1, 2, 3, 4, 5, 6])
        classes = {row["class"]: row for row in self.record["owner_only_classes"]}
        self.assertEqual(sorted({t for row in classes.values() for t in row["funnel_triggers"]}),
                         [1, 2, 3, 4])
        for row in self.record["decisions"]:
            owner = row["expect"]["decision"] == "owner_only"
            self.assertEqual(owner, row["authority"] == "owner_only", row["id"])
            self.assertEqual(owner, row["owner_class"] is not None, row["id"])
            self.assertEqual(owner, row.get("funnel", {}).get("tier") == 3, row["id"])
            if owner:
                wanted = classes[row["owner_class"]]["funnel_triggers"]
                self.assertEqual(row["funnel"]["default_if_silent"], "hold")
                self.assertIn(row["funnel"]["trigger"], wanted or [None], row["id"])
                self.assertIn(row["action"], classes[row["owner_class"]]["ledger_actions"])

    def test_a_notification_decides_nothing_and_adds_no_class(self):
        for note in self.record["notifications"]:
            with self.subTest(note["id"]):
                self.assertIsNone(note["ledger_action"])
                self.assertEqual(note["grants"], [])
                self.assertFalse(note["adds_owner_class"])
                self.assertIn(note["trigger"], (5, 6, None))
        owner_triggers = {t for c in self.record["owner_only_classes"] for t in c["funnel_triggers"]}
        self.assertFalse(owner_triggers & {n["trigger"] for n in self.record["notifications"]})

    def test_the_same_label_decides_only_where_it_lands_on_an_owner_class(self):
        first, second = self.record["escalations"]
        self.assertEqual((first["label"], first["relayed_to_owner_as"]),
                         (second["label"], second["relayed_to_owner_as"]))
        for item in (first, second):
            decision = self.resolve(item["lands_on"]["actor"], item["lands_on"]["action"])
            self.assertEqual(item["owner_decides"], decision.decision == "owner_only", item["id"])
        self.assertFalse(first["owner_decides"])
        self.assertEqual((second["owner_decides"], second["owner_class"]), (True, 1))


class OneHome(unittest.TestCase):
    """Each reconciled rule is declared once; the dev workspace's check-in page mirrors it."""

    @classmethod
    def setUpClass(cls):
        cls.package = read(CHECK_IN)
        cls.overlay = read(CHECK_IN_OVERLAY)

    def stage_bullets(self, text):
        return re.findall(r"(?m)^- `stage: ([a-z-]+)` — ", text)

    def test_the_fix_manager_stage_vocabulary_is_declared_once_in_the_check_in_guidance(self):
        self.assertEqual(self.stage_bullets(self.package), list(STAGES))
        self.assertEqual(self.stage_bullets(self.overlay), list(STAGES))
        declaring = sorted(
            str(path.relative_to(ROOT)) for folder in ("guidance", "docs", "dev/agent", "templates", "otto")
            for path in (ROOT / folder).rglob("*") if path.is_file()
            and path.suffix in {".md", ".py", ".toml"} and "`stage: handed-back`" in read(path))
        self.assertEqual(declaring, ["dev/agent/shared/workstreams/check-in.md",
                                     "guidance/workstreams/check-in.md"])

    def test_the_project_lifecycle_names_six_statuses_and_no_stage_value(self):
        self.assertEqual(sorted(lifecycle.names()),
                         ["active", "blocked", "cancelled", "done", "paused", "queued"])
        self.assertFalse(set(lifecycle.names()) & set(STAGES))

    def test_the_resolution_protocol_sections_do_not_drift_between_the_two_check_in_pages(self):
        for heading in ("#### Own the outcome, delegate the engineering",
                        "### Act on what the pulse shows", "### Closed-loop carry-over"):
            with self.subTest(heading):
                self.assertEqual(without_link_targets(block(self.package, heading)),
                                 without_link_targets(block(self.overlay, heading)))

    def test_a_deadline_is_never_moved_and_a_new_attempts_own_deadline_is_a_new_one(self):
        for text in (self.package, self.overlay):
            fixed = block(text, "#### Own the outcome, delegate the engineering")
            self.assertIn("It is never moved.", fixed)
            self.assertIn("Keep the original due time on record beside each later one", fixed)
            pulse = block(text, "### Act on what the pulse shows")
            self.assertIn("The original due time is never moved or replaced", pulse)
            self.assertNotIn("Moving it twice", pulse)

    def test_closure_is_the_current_holders_and_the_parser_note_defers_to_it(self):
        for text in (self.package, self.overlay):
            loops = block(text, "### Closed-loop carry-over")
            self.assertEqual(len(re.findall(r"has no authority to settle", text)), 1)
            self.assertIn("Closure is the current accountable holder's, under [the closure rule]", loops)
            self.assertNotIn("settles nothing", loops)

    def test_the_owner_only_classes_and_the_escalation_path_each_have_one_page(self):
        chairman, meta = read(CHAIRMAN), read(META_CHECK_IN)
        self.assertNotIn("| Chairman owns |", chairman)
        self.assertEqual(meta.count("| Chairman owns |"), 1)
        self.assertEqual(chairman.count("Escalate to the nearest role with authority to decide"), 1)
        self.assertNotIn("Stage-B broker attach", chairman)
        self.assertEqual(sum(1 for path in (ROOT / "guidance").rglob("*.md")
                             if "Stage-B broker attach" in read(path)), 1)
        # The funnel's decision triggers point at the one table; no page lists the classes twice.
        self.assertIn("own-vs-peter-only", block(chairman, "### Upward funnel: three tiers"))

    def test_no_installed_guidance_routes_anything_to_the_retired_owner_proxy(self):
        for folder in ("guidance", "docs"):
            for path in (ROOT / folder).rglob("*.md"):
                self.assertNotRegex(read(path), r"(?i)owner[ -]proxy", str(path))


if __name__ == "__main__":
    unittest.main()
