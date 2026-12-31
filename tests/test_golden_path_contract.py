"""PER-1: the frozen Golden Path examples replay through Otto's real parsers, against the
installed candidate's guidance, and the contract they cite has one home.

``tests/fixtures/golden_path/`` holds the two shared examples every later card of
``dev/projects/pulse-escalation-and-reliability`` cites:

* ``loop_closure/`` -- one LOOP -> INTERVENTION (Fix Manager stages) -> escalation ->
  custody transfer -> current-holder verification -> WORKED closure record, as the complete
  board envelopes themselves plus a manifest of their stable identifiers and the custody
  history they are fenced against;
* ``permission_notification/decisions.json`` -- one permission and notification decision
  record: the five owner-only classes, the Chairman's standing authority, the two trigger
  namespaces, the notification-only triggers and two packaged results that are not
  effective grants.

The examples restate no rule. These tests prove they are real (every message is canonical
board text that survives the checked-post preparation, every check-in line and INTERVENTION
parses and lints clean, the pulse reader reads the same envelopes and refs, every decision
resolves as recorded in the packaged permission ledger) and that the rules they cite are
stated once, in the guidance the installed candidate actually resolves.

Guidance is read through the package's own document inventory (``otto:`` ids) and, for the
dev workspace's replacement check-in page, through a disposable copy of ``dev/`` whose
organisation selection is rebound to this candidate -- the same rehearsal
``scripts/ci_dev_workspace.py`` runs. ``dev/otto.toml``'s fallback pin is never moved.
"""
from __future__ import annotations

import ast
import importlib.util
import json
import os
import re
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest import mock

from otto import effects, permissions, templates
from otto.cli import load_skill_config
from otto.core import lifecycle
from otto.core.board_codec import (ACTIVITY_VALUES, BoardFormatError, board_types, format_message,
                                   parse_message, validate_body_form)
from otto.packs.boards.boards import continuation_link
from otto.packs.boards.checkin import (INTERVENTION_DEADLINE_MAX, lint_checkin, lint_intervention,
                                       parse_checkin, parse_intervention)
from otto.packs.boards.comms import (RESOLUTION_MESSAGE_TYPES, parse_field_block, parse_pulse,
                                     post_evidence)
from otto.packs.boards.comms import parse_intervention as comms_parse_intervention
from otto.pulse_events import (BoardCodec, PostEvidence, _canonical_ref, _Declared, _loop_asks,
                               _loop_ref, _loops, _post, _resolved_ref, intervention_state)
from otto.runtime.lead_digest import comment_entry
from otto.runtime.schedules import derive_routes
from otto.skills import SkillConfig
from otto.skills.documents import discover_documents

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "tests" / "fixtures" / "golden_path"
HOST_OPS = ROOT / "deploy" / "aws" / "host-ops" / "handler.py"

#: The Fix Manager's remediation vocabulary, declared once in the check-in guidance.
STAGES = ("investigating", "attempting", "validated", "handed-back", "escalated")
CHECK_IN_ID = "otto:workstreams/check-in"
META_ID = "otto:workstreams/chairman-meta-checkin"
CHAIRMAN_ID = "otto:roles/chairman"
OVERLAY_ID = "workspace:otto-dev:shared/workstreams/check-in"

_CANDIDATE = {}
_PINNED_BEFORE = (ROOT / "dev" / "otto.toml").read_text(encoding="utf-8")


def candidate():
    """The guidance the installed candidate resolves: the package's own ``otto:`` documents,
    and the dev workspace's documents with its organisation selection rebound to them."""
    if not _CANDIDATE:
        package = discover_documents(Path(templates.PACKAGE_ROOT),
                                     SkillConfig("otto-", Path("guidance"), Path(".generated/skills")))
        scratch = tempfile.mkdtemp(prefix="per1-dev-")
        dev = Path(scratch) / "dev"
        shutil.copytree(ROOT / "dev", dev, ignore=shutil.ignore_patterns("evidence", ".generated"))
        selection = templates.organisation_selection("software")
        declaration = (dev / "otto.toml").read_text(encoding="utf-8")
        (dev / "otto.toml").write_text(
            re.sub(r'sha256 = "[0-9a-f]{64}"', f'sha256 = "{selection.sha256}"', declaration, count=1),
            encoding="utf-8")
        workspace = discover_documents(dev, load_skill_config(dev))
        _CANDIDATE.update(
            package={doc.canonical_id: doc.source_text for doc in package},
            workspace={doc.canonical_id: doc.source_text for doc in workspace},
            scratch=scratch)
    return _CANDIDATE


def tearDownModule():
    if _CANDIDATE:
        shutil.rmtree(_CANDIDATE["scratch"], ignore_errors=True)


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def utc(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)


def block(text: str, heading: str) -> str:
    """The text under ``heading`` up to the next heading of the same or a higher level."""
    level = len(heading) - len(heading.lstrip("#"))
    start = text.index(heading + "\n")
    rest = text[start + len(heading):]
    end = re.search(rf"(?m)^#{{1,{level}}} ", rest)
    return rest[:end.start()] if end else rest


def without_link_targets(text: str) -> str:
    """The same prose with every link target dropped: the overlay links ``otto:`` paths."""
    return re.sub(r"\]\([^)]*\)", "]()", text)


class CandidateGuidance(unittest.TestCase):
    """The guidance the examples cite resolves from the installed candidate itself."""

    def test_the_packaged_and_the_dev_replacement_check_in_pages_resolve(self):
        found = candidate()
        for identity in (CHECK_IN_ID, META_ID, CHAIRMAN_ID):
            self.assertIn(identity, found["package"])
        self.assertIn(OVERLAY_ID, found["workspace"])
        # The dev workspace's pin is a fallback, never moved by this test: only the disposable
        # copy was rebound to this candidate's organisation selection.
        pinned = (ROOT / "dev" / "otto.toml").read_text(encoding="utf-8")
        self.assertEqual(pinned, _PINNED_BEFORE)
        self.assertRegex(pinned, r'(?m)^commit = "[0-9a-f]{40}"$')
        self.assertIn(
            templates.organisation_selection("software").sha256,
            (Path(found["scratch"]) / "dev" / "otto.toml").read_text(encoding="utf-8"),
        )


class Loop(unittest.TestCase):
    """The worked LOOP -> ... -> WORKED record, replayed envelope by envelope."""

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
        cls.codec = BoardCodec(comment_entry, parse_field_block, continuation_link,
                               RESOLUTION_MESSAGE_TYPES, derive_routes, comms_parse_intervention,
                               None, lambda body: PostEvidence(**post_evidence(body)),
                               checkin=parse_pulse)

    def of(self, kind):
        return [item for item in self.messages.values() if item.meta["kind"] == kind]

    def fields(self, item):
        return validate_body_form(item.message)

    def parsed(self, item):
        return parse_intervention(self.fields(item), item.at)

    # -- the messages are canonical, checked board text -----------------------------------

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

    def test_every_message_is_bound_to_a_session_and_every_status_declares_its_activity(self):
        sessions = {(row["role"], row["session"]) for row in self.manifest["sessions"]}
        for item in self.messages.values():
            message = item.message
            with self.subTest(item.meta["id"]):
                self.assertIn((message.from_role, message.from_session), sessions)
                self.assertTrue(message.to_session)
                if message.message_type == "STATUS":
                    self.assertIn(message.activity, ACTIVITY_VALUES)
                else:
                    self.assertIsNone(message.activity)

    def test_the_checked_post_preparation_accepts_the_bound_actor_and_refuses_any_other(self):
        repository, _, number = self.manifest["board"].partition("#")
        environment = {"OTTO_BOARD_POSTER": "fleet-poster",
                       "OTTO_BOARD_SEND_STORE": str(Path(tempfile.gettempdir()) / "per1-never-opened.db")}
        with mock.patch.dict(os.environ, environment):
            for item in self.messages.values():
                message = item.message
                with self.subTest(item.meta["id"]):
                    effect = effects.post_message(
                        repository, int(number), message, run=self.manifest["run"],
                        actor=message.from_role, actor_session=message.from_session)
                    self.assertIn(message.message_id, effect.name)
            first = self.messages["gp-12"].message
            for actor, session, run in (
                    ("alpha-lead", "gp-sess-lead-1", self.manifest["run"]),
                    ("alpha-orchestrator", first.from_session, self.manifest["run"]),
                    ("alpha-lead", first.from_session, "another-run")):
                with self.subTest(actor=actor, session=session, run=run):
                    with self.assertRaises(BoardFormatError):
                        effects.post_message(repository, int(number), first, run=run, actor=actor,
                                             actor_session=session)

    def test_the_pulse_reader_takes_each_full_envelope_as_the_post_it_describes(self):
        for item in self.messages.values():
            with self.subTest(item.meta["id"]):
                post, _ = _post(self.comment(item), self.manifest["board"], utc("2026-12-31T01:00Z"),
                                {"fleet-member"}, {"peteromallet"}, self.codec)
                self.assertEqual((post.role, post.type, post.message_id, post.run, post.comment_id),
                                 (item.message.from_role, item.message.message_type,
                                  item.meta["id"], self.manifest["run"], item.meta["comment_id"]))
                self.assertEqual((post.url, post.at), (item.url, item.at))
                self.assertEqual(post.body, item.text)

    def test_comment_ids_are_unique_and_every_linked_comment_is_in_the_record(self):
        urls = {item.url for item in self.messages.values()}
        self.assertEqual(len(urls), len(self.messages))
        linked = set(re.findall(r"https://github\.com/acme/app/issues/7#issuecomment-\d+",
                                "\n".join(item.text for item in self.messages.values())))
        self.assertLessEqual(linked, urls)

    # -- check-in lines -------------------------------------------------------------------

    def check_ins(self):
        return [item for item in self.messages.values()
                if item.message.message_type == "STATUS"
                and item.message.body.startswith("check-in:")]

    def test_every_check_in_line_parses_and_lints_clean(self):
        for item in self.check_ins():
            with self.subTest(item.meta["id"]):
                self.assertEqual(lint_checkin(item.message.body), [])
                self.assertIsNotNone(parse_checkin(item.message.body))
        self.assertEqual(parse_checkin(self.messages["gp-10"].message.body)["ack"], [9000008])
        self.assertEqual(parse_checkin(self.messages["gp-12"].message.body)["ack"],
                         [9000009, 9000011])

    def test_last_names_the_roles_own_previous_check_in_or_its_first_wake(self):
        previous = {}
        for item in self.check_ins():
            role = item.message.from_role
            last = re.search(r"(?m)^LAST: (\S+)(?: \| (.*))?$", item.message.body)
            if last:
                expected = previous.get(role)
                if expected is None:
                    self.assertEqual((last[1], last[2]), ("none", "first wake"), item.meta["id"])
                else:
                    self.assertEqual(last[1], str(expected), item.meta["id"])
            previous[role] = item.meta["comment_id"]

    def test_a_ledger_carries_the_newest_intervention_posted_before_it(self):
        for item in self.messages.values():
            if "LOOP:" not in item.message.body:
                continue
            earlier = [other for other in self.of("intervention") if other.at < item.at]
            linked = re.findall(r"(?m)^intervention: (\S+)$", item.message.body)
            with self.subTest(item.meta["id"]):
                self.assertEqual(linked, [earlier[-1].url] if earlier else [])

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
        prior = []
        for item in (first, second, third):
            problems, warnings = lint_intervention(self.fields(item), now=item.at, prior=prior)
            self.assertEqual(problems, [], item.meta["id"])
            self.assertEqual(bool(warnings), item.meta["attempt"] == 3, item.meta["id"])
            if item is not first:
                self.assertEqual(self.parsed(item)["origin"], first.url)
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
        moved = self.messages["gp-16"].text.replace(f"original_due={original}",
                                                    "original_due=2026-12-31T08:00Z")
        (_, _, fields), = self.loop_lines(SimpleNamespace(message=parse_message(moved)))
        self.assertNotEqual(fields["original_due"], original)

    # -- the ledger as Pulse reads it -----------------------------------------------------

    def comment(self, item):
        stamp = item.at.strftime("%Y-%m-%dT%H:%M:%SZ")
        return {"id": item.meta["comment_id"], "body": item.text, "created_at": stamp,
                "updated_at": stamp, "html_url": item.url, "user": {"login": "fleet-member"},
                "author_association": "MEMBER"}

    def ledger(self, through, *, skip=()):
        posts = []
        for item in self.messages.values():
            post, _ = _post(self.comment(item), self.manifest["board"], utc("2026-12-31T01:00Z"),
                            {"fleet-member"}, {"peteromallet"}, self.codec)
            posts.append(post)
            if post.message_id == through:
                break
        posts = [post for post in posts if post.message_id not in skip]
        carried, _, dropped = _loops(posts, self.manifest["repositories"])
        return carried

    def entry(self, carried, sender):
        key = (sender, self.manifest["run"], self.manifest["loop_ref"], self.manifest["board"])
        post, entries = carried[key]
        (state, fields), = entries
        return post.message_id, state, fields

    def open_keys(self, carried):
        return {key for key in carried if key[2] == self.manifest["loop_ref"]}

    def test_the_ledger_follows_the_loop_through_misses_and_custody(self):
        carried = self.ledger("gp-01")
        self.assertEqual(self.entry(carried, "alpha-orchestrator")[:2], ("gp-01", "PENDING"))

        mid, state, fields = self.entry(self.ledger("gp-07"), "alpha-orchestrator")
        self.assertEqual((mid, state), ("gp-07", "RE_STALLED"))
        self.assertEqual(fields["original_due"], self.manifest["original_due"])
        self.assertEqual(fields["expect"], "acme/app#44 merged@2026-12-30T20:00Z")

        self.assertEqual(self.entry(self.ledger("gp-10"), "alpha-orchestrator")[2]["owner"],
                         "alpha-lead")

        mid, state, fields = self.entry(self.ledger("gp-12"), "alpha-lead")
        self.assertEqual((mid, state, fields["owner"]), ("gp-12", "PENDING", "alpha-lead"))

    def test_the_closing_line_spells_the_ref_exactly_as_the_loop_carried_it(self):
        ref = self.manifest["loop_ref"]
        repositories = self.manifest["repositories"]
        opening = next(l for l in self.messages["gp-01"].message.body.splitlines()
                       if l.startswith("LOOP:"))
        loop = _canonical_ref(_loop_ref(opening.partition(":")[2]), "acme/app", repositories)
        for mid in ("gp-14", "gp-15", "gp-17"):
            line = next(l for l in self.messages[mid].message.body.splitlines()
                        if l.startswith("resolved:"))
            closing = _canonical_ref(_resolved_ref(line.partition(":")[2].strip()), "acme/app",
                                     repositories)
            self.assertEqual((closing, loop), (ref, ref), mid)

    def test_the_installed_read_clears_a_stale_resolved_exactly_as_the_record_says(self):
        authority = self.manifest["authority"]
        holder = authority["obligation"]["holder"]
        self.assertEqual({sender for sender, *_ in self.open_keys(self.ledger("gp-13"))},
                         {"alpha-orchestrator", "alpha-lead"})
        # The production parser (not the record) refuses each stale line, alone and together.
        for stale in authority["stale_resolved"]:
            skipped = {"gp-14", "gp-15"} - {stale["message"]}
            cleared = not self.open_keys(self.ledger(stale["message"], skip=skipped))
            self.assertEqual(authority["parser_clears_the_ref_today"], cleared, stale["message"])
            self.assertEqual(stale["settles"], cleared, stale["message"])
        both = self.open_keys(self.ledger("gp-15"))
        self.assertIn(holder, {sender for sender, *_ in both})
        # The current holder's check then carries the loop again, with its original due time.
        mid, state, fields = self.entry(self.ledger("gp-16"), holder)
        self.assertEqual((mid, state, fields["original_due"]),
                         ("gp-16", "PENDING", self.manifest["original_due"]))
        self.assertTrue(self.open_keys(self.ledger("gp-16")))
        # Only the active generation-2 holder's verified resolved: clears it, for every ledger.
        self.assertFalse(self.open_keys(self.ledger("gp-17")))

    def test_the_ask_stays_due_at_the_original_time_through_every_replacement(self):
        original = utc(self.manifest["original_due"]).isoformat()
        graph = SimpleNamespace(release_lanes={}, lane_projects={}, project_tasks={})
        for through, attempt in (("gp-01", None), ("gp-07", "2026-12-30T20:00:00+00:00"),
                                 ("gp-16", "2026-12-31T02:00:00+00:00")):
            carried = self.ledger(through)
            (ask,) = _loop_asks(graph, _Declared({}, {}, set(), {}, []), carried, set(), {}, set(),
                                set(), utc("2026-12-31T00:00Z"), "gp")
            self.assertEqual((ask.deadline, ask.attempt_deadline, ask.claimant),
                             (original, attempt, "UNKNOWN"), through)

    # -- who may settle: the generation fence, not the role name ---------------------------

    def holder_at(self, when):
        held = [row for row in self.manifest["custody"]
                if utc(row["from"]) <= when and (row["until"] is None or when < utc(row["until"]))]
        self.assertEqual(len(held), 1, "exactly one holder per generation at any moment")
        return held[0]

    def fenced_in(self, item):
        """Whether the envelope's role, session and generation together are the holder of record."""
        holder, message = self.holder_at(item.at), item.message
        return (message.from_role == holder["holder"]
                and message.from_session == holder["session"]
                and int(message.generation) == holder["generation"])

    def test_only_the_holder_of_record_settles_and_the_role_name_alone_never_does(self):
        authority = self.manifest["authority"]
        for stale in authority["stale_resolved"]:
            item = self.messages[stale["message"]]
            holder = self.holder_at(item.at)
            with self.subTest(stale["message"]):
                self.assertEqual(item.message.from_role == holder["holder"],
                                 stale["role_matches_holder"])
                self.assertFalse(self.fenced_in(item))
                self.assertEqual(stale["settles"], False)
        same_role = self.messages["gp-15"]
        self.assertEqual((same_role.message.from_role, same_role.message.generation),
                         ("alpha-lead", "1"))
        self.assertEqual(self.holder_at(same_role.at)["holder"], "alpha-lead")
        self.assertNotEqual(same_role.message.from_session, self.holder_at(same_role.at)["session"])
        closure = self.messages[authority["closure"]["message"]]
        self.assertTrue(self.fenced_in(closure))
        self.assertTrue(authority["closure"]["settles"])

    def test_the_successors_own_obligation_survives_every_stale_resolved(self):
        obligation = self.manifest["authority"]["obligation"]
        opened = self.messages[obligation["from"]]
        holder = self.holder_at(opened.at)
        self.assertEqual((holder["holder"], holder["session"], holder["generation"]),
                         (obligation["holder"], obligation["session"], obligation["generation"]))
        self.assertTrue(self.fenced_in(opened))
        settled = [item for item in self.messages.values()
                   if re.search(r"(?m)^resolved: acme/app#41:deploy$", item.message.body)
                   and self.fenced_in(item) and item.at > opened.at]
        self.assertEqual([item.meta["id"] for item in settled], ["gp-17"])
        for stale in self.manifest["authority"]["stale_resolved"]:
            self.assertLess(self.messages[stale["message"]].at, settled[0].at)
        self.assertEqual(obligation["state_after_every_stale_resolved"], "open")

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
            "custody-acknowledged", "intervention", "stale-resolved", "stale-resolved-same-role",
            "current-holder-verification", "closure"])
        with self.assertRaises(BoardFormatError):
            parse_message(self.messages["gp-01"].text.replace("type: STATUS", "type: NOPE"))


class Decisions(unittest.TestCase):
    """The worked permission and notification decision, replayed through the ledger."""

    @classmethod
    def setUpClass(cls):
        cls.record = json.loads(read(GOLDEN / "permission_notification" / "decisions.json"))
        cls.ledger = permissions.packaged_permissions()
        cls.guidance = candidate()["package"]
        cls.ladder = block(cls.guidance[CHAIRMAN_ID], "### Upward funnel: three tiers")
        cls.workspace = cls.record["triggers"]["workspace"]["list"]

    def resolve(self, actor, action):
        return self.ledger.resolve(actor, action)

    def classes(self):
        return {row["class"]: row for row in self.record["owner_only_classes"]}

    def test_every_decision_resolves_as_recorded(self):
        self.assertEqual(self.record["ledger"], "packaged")
        for row in (*self.record["decisions"],
                    *({"id": e["id"], **e["lands_on"], "expect": e["expect"]}
                      for e in self.record["escalations"]),
                    *({"id": e["id"], "actor": e["actor"], "action": e["action"],
                       "expect": e["packaged_result"]}
                      for e in self.record["effective_authority"]["examples"])):
            with self.subTest(row["id"]):
                result = self.resolve(row["actor"], row["action"])
                for field, value in row["expect"].items():
                    self.assertEqual(getattr(result, field), value, field)

    def test_the_owner_only_gates_are_exactly_the_five_classes_and_no_other_action(self):
        classes = self.classes()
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
        table = block(self.guidance[META_ID], "## Own vs. Peter-only")
        self.assertEqual(re.findall(r"(?m)^\| [^|]+ \| (\d)\. ", table), ["1", "2", "3", "4", "5"])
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
            self.assertTrue(self.resolve("chairman", row["action"]).is_flag)
            self.assertEqual(row["funnel"], {"tier": 2, "flag": "PASSIVE-FLAG"})
        # A nested lower level asks up the pyramid; it never reaches the owner by itself.
        asking = next(r for r in self.record["decisions"] if r["actor"] == "orchestrator")
        self.assertEqual(self.resolve("orchestrator", asking["action"]).decision, "ask_lead")

    # -- the two trigger namespaces -------------------------------------------------------

    def test_the_packaged_ladder_is_the_six_triggers_the_chairman_guidance_states(self):
        stated = {int(n): text.rstrip(";.") for n, text in
                  re.findall(r"(?m)^ {4}(\d)\. (.+)$", self.ladder)}
        self.assertEqual(stated, {int(n): text for n, text in
                                  self.record["triggers"]["packaged"].items()})
        self.assertIn("packaged default", self.ladder)
        self.assertIn("selected workspace declares a notification protocol", self.ladder)

    def test_every_packaged_trigger_maps_once_to_a_workspace_trigger_and_none_is_omitted(self):
        triggers = self.record["triggers"]
        self.assertEqual(sorted(triggers["packaged_to_workspace"]), ["1", "2", "3", "4", "5", "6"])
        self.assertEqual(sorted(self.workspace), ["1", "2", "3", "4", "5", "6"])
        self.assertTrue(set(map(str, triggers["packaged_to_workspace"].values())) <= set(self.workspace))
        for number, row in self.workspace.items():
            self.assertIn(row["kind"], ("decision", "routing", "notification"), number)
            if row["kind"] == "notification":
                self.assertEqual(row["grants"], [])
            if row["kind"] == "decision":
                self.assertEqual((row["inbox"], row["default_if_silent"]), ("A", "hold"))
        # The packaged triggers that decide are exactly the ones inside an owner-only class.
        deciding = {int(p) for p, w in triggers["packaged_to_workspace"].items()
                    if self.workspace[str(w)]["kind"] == "decision"}
        in_a_class = {t for row in self.record["owner_only_classes"] for t in row["packaged_triggers"]}
        self.assertEqual(deciding, in_a_class)
        self.assertEqual(deciding, {1, 2, 3, 4})

    def test_an_owner_decision_names_its_class_and_both_triggers_and_no_other_decision_does(self):
        classes = self.classes()
        for row in self.record["decisions"]:
            owner = row["expect"]["decision"] == "owner_only"
            self.assertEqual(owner, row["authority"] == "owner_only", row["id"])
            self.assertEqual(owner, row["owner_class"] is not None, row["id"])
            self.assertEqual(owner, row.get("funnel", {}).get("tier") == 3, row["id"])
            if owner:
                row_class = classes[row["owner_class"]]
                funnel = row["funnel"]
                self.assertIn(row["action"], row_class["ledger_actions"])
                self.assertIn(funnel["packaged_trigger"], row_class["packaged_triggers"] or [None])
                self.assertIn(funnel["workspace_trigger"], row_class["workspace_triggers"])
                workspace = self.workspace[str(funnel["workspace_trigger"])]
                self.assertEqual((workspace["kind"], workspace["inbox"], workspace["default_if_silent"]),
                                 ("decision", "A", "hold"))

    def test_class_five_is_a_workspace_owner_decision_with_no_packaged_trigger(self):
        row = next(r for r in self.record["decisions"] if r["owner_class"] == 5)
        self.assertEqual(row["funnel"]["packaged_trigger"], None)
        self.assertEqual(self.classes()[5]["packaged_triggers"], [])
        workspace = self.workspace[str(row["funnel"]["workspace_trigger"])]
        self.assertEqual((workspace["name"], workspace["inbox"], workspace["default_if_silent"]),
                         ("OWNER DECISION", "A", "hold"))

    def test_an_outage_is_an_inbox_b_notification_that_grants_nothing(self):
        outage = next(n for n in self.record["notifications"] if n["id"] == "gp-pn-3")
        workspace = self.workspace[str(outage["workspace_trigger"])]
        self.assertEqual((workspace["kind"], workspace["inbox"], workspace["grants"]),
                         ("notification", "B", []))
        self.assertEqual((outage["inbox"], outage["grants"], outage["ledger_action"],
                          outage["adds_owner_class"], outage["packaged_trigger"]),
                         ("B", [], None, False, None))

    def test_a_notification_decides_nothing_and_adds_no_class(self):
        for note in self.record["notifications"]:
            with self.subTest(note["id"]):
                self.assertIsNone(note["ledger_action"])
                self.assertEqual(note["grants"], [])
                self.assertFalse(note["adds_owner_class"])
                self.assertNotEqual(self.workspace[str(note["workspace_trigger"])]["kind"], "decision")
                if note["packaged_trigger"] is not None:
                    self.assertEqual(self.record["triggers"]["packaged_to_workspace"]
                                     [str(note["packaged_trigger"])], note["workspace_trigger"])
        decided = {t for row in self.record["owner_only_classes"] for t in row["packaged_triggers"]}
        self.assertFalse(decided & {n["packaged_trigger"] for n in self.record["notifications"]})

    def test_the_same_label_decides_only_where_it_lands_on_an_owner_class(self):
        first, second = self.record["escalations"]
        trigger = self.workspace["3"]
        self.assertEqual(trigger["kind"], "routing")
        self.assertEqual({e["outcome"] for e in (first, second)}, set(trigger["outcomes"]))
        self.assertEqual((first["label"], first["relayed_to_owner_as"], first["workspace_trigger"]),
                         (second["label"], second["relayed_to_owner_as"], second["workspace_trigger"]))
        for item in (first, second):
            decision = self.resolve(item["lands_on"]["actor"], item["lands_on"]["action"])
            self.assertEqual(item["owner_decides"], decision.decision == "owner_only", item["id"])
        self.assertFalse(first["owner_decides"])
        self.assertEqual((second["owner_decides"], second["owner_class"]), (True, 1))

    # -- a packaged result is not an effective grant --------------------------------------

    def actuator_verbs(self):
        spec = importlib.util.spec_from_file_location("per1_host_ops", HOST_OPS)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return set(module.ACTION_SPEC)

    def test_a_packaged_go_is_refused_where_the_workspace_rule_or_the_actuator_says_no(self):
        merge, host = self.record["effective_authority"]["examples"]
        self.assertEqual(merge["packaged_result"]["decision"], "go")
        self.assertEqual((merge["effective"], merge["binds"]), ("refused", "workspace rule"))
        self.assertEqual(self.resolve("lead", merge["action"]).decision, "go")
        self.assertEqual(host["effective"], "refused")
        verbs = self.actuator_verbs()
        for request in host["requests"]:
            # PER-5 owns the repin verb: it flips ``exists_today`` with the actuator.
            self.assertEqual(request["verb"] in verbs, request["exists_today"], request["verb"])
        self.assertFalse(any(request["exists_today"] for request in host["requests"]
                             if request["gap_owner"] is None))
        guidance = self.guidance[META_ID]
        self.assertIn("resolver result, not an effective grant", guidance)
        self.assertIn("always bind", guidance)

    def test_the_actuator_module_the_example_names_declares_its_verbs_by_name(self):
        tree = ast.parse(read(HOST_OPS))
        names = {target.id for node in tree.body if isinstance(node, ast.Assign)
                 for target in node.targets if isinstance(target, ast.Name)}
        self.assertIn(self.record["effective_authority"]["examples"][1]["actuator"]["registry"], names)


class OneHome(unittest.TestCase):
    """Each reconciled rule is declared once; the dev workspace's check-in page mirrors it."""

    @classmethod
    def setUpClass(cls):
        found = candidate()
        cls.package = found["package"][CHECK_IN_ID]
        cls.overlay = found["workspace"][OVERLAY_ID]
        cls.chairman = found["package"][CHAIRMAN_ID]
        cls.meta = found["package"][META_ID]
        cls.found = found

    def stage_bullets(self, text):
        return re.findall(r"(?m)^- `stage: ([a-z-]+)` — ", text)

    def test_the_fix_manager_stage_vocabulary_is_declared_once_in_the_check_in_guidance(self):
        self.assertEqual(self.stage_bullets(self.package), list(STAGES))
        self.assertEqual(self.stage_bullets(self.overlay), list(STAGES))
        marker = "`stage: handed-back`"
        declaring = sorted(
            [identity for scope in ("package", "workspace") for identity, text in self.found[scope].items()
             if marker in text]
            + [str(path.relative_to(ROOT)) for folder in ("docs", "templates", "otto")
               for path in (ROOT / folder).rglob("*") if path.is_file()
               and path.suffix in {".md", ".py", ".toml"} and marker in read(path)])
        self.assertEqual(declaring, [CHECK_IN_ID, OVERLAY_ID])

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
        self.assertNotIn("| Chairman owns |", self.chairman)
        self.assertEqual(self.meta.count("| Chairman owns |"), 1)
        self.assertEqual(self.chairman.count("Escalate to the nearest role with authority to decide"), 1)
        self.assertNotIn("Stage-B broker attach", self.chairman)
        self.assertEqual(sum("Stage-B broker attach" in text
                             for text in self.found["package"].values()), 1)
        self.assertIn("own-vs-peter-only", block(self.chairman, "### Upward funnel: three tiers"))

    def test_the_lease_watch_window_is_stated_once_in_the_meta_check_in(self):
        self.assertNotIn("30 minutes of lease expiry", self.chairman)
        self.assertIn("lease-watch window", self.chairman)
        self.assertIn("within 4 hours of lease expiry with no renewal", self.meta)

    def test_no_installed_guidance_routes_anything_to_the_retired_owner_proxy(self):
        texts = [*self.found["package"].values(),
                 *(read(path) for path in (ROOT / "docs").rglob("*.md"))]
        for text in texts:
            self.assertNotRegex(text, r"(?i)owner[ -]proxy")


if __name__ == "__main__":
    unittest.main()
