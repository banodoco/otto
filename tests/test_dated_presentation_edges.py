"""Private CLI and scoped week regressions on synthetic dated work."""

import json
from unittest.mock import patch

from test_dated_work import CLOCK, DOC, LEAD, PROJECT, DatedCase


class PresentationEdges(DatedCase):
    def report(self, *args):
        return json.loads(self.invoke(*args, "--json"))

    def test_inherited_start_is_scheduled_and_shows_the_actual_holder(self):
        self.confirm()
        start = "2027-01-11T08:00:00Z"
        self.substitute(self.project, 'kind = "block"', f'kind = "block"\nnot_before = "{start}"')
        self.substitute(self.project, 'target = "2027-01-11T14:00:00Z"\n', "")
        args = ("today", "--at", CLOCK["at"], "--actor", "agent:design")
        self.assertEqual(self.report(*args, "--view", "unscheduled")["items"], [])
        row, = self.report(*args, "--view", "day")["items"]
        self.assertNotIn("not_before", row)
        self.assertEqual(row["starts"], [start])
        week = self.report(*args, "--week", "2027-01-11")["week"]
        self.assertEqual(week["undated"], [])
        self.assertEqual(week["days"]["2027-01-11"],
                         [{"key": PROJECT + "V", "fields": ["not_before"]}])
        text = self.invoke("today", "--at", CLOCK["at"], "--view", "lead", "--actor", LEAD)
        self.assertIn("inherited not_before " + start, text)
        self.assertIn("holder agent:design-1 (generation 1)", text)
        self.assertIn("follow up " + LEAD, text)

        # A second start on the same display day must not double-count the task.
        self.substitute(self.project, 'id = "V"', 'id = "V"\nnot_before = "2027-01-11T09:00Z"')
        self.assertEqual(self.report(*args, "--week", "2027-01-11")["week"], week)

    def test_source_midnight_and_display_day_share_one_week_index(self):
        self.substitute(self.question, "schema =", 'zone = "Pacific/Kiritimati"\nschema =')
        self.substitute(self.question, 'deadline = "2027-01-11T10:00:00Z"',
                        'check_at = "2027-01-11"\nnot_before = "2027-01-11"\nplan_day = "2027-01-11"')
        args = ("today", "--source", "documents/commitments.toml",
                "--at", "2027-01-10T10:01:00Z", "--zone", "UTC")
        row, = self.report(*args, "--view", "day")["items"]
        self.assertEqual(row["date_flags"], ["today", "check_due"])
        week = self.report(*args, "--week", "2027-01-04")["week"]
        self.assertEqual(week["days"]["2027-01-10"],
                         [{"key": DOC + "A", "fields": ["not_before", "check_at"]}])
        following = self.report(*args, "--week", "2027-01-11")["week"]
        self.assertEqual(following["days"]["2027-01-11"],
                         [{"key": DOC + "A", "fields": ["plan_day"]}])
        self.assertEqual(following["carry_in"], [DOC + "A"])

    def test_deadlines_and_targets_use_end_of_short_source_day(self):
        self.substitute(self.question, "schema =", 'zone = "America/Los_Angeles"\nschema =')
        self.substitute(self.question, 'deadline = "2027-01-11T10:00:00Z"',
                        'deadline = "2026-03-08"\ntarget = "2026-03-08"')
        args = ("today", "--zone", "UTC", "--at", "2026-03-09T06:59:59Z")
        week = self.report(*args, "--week", "2026-03-09")["week"]
        self.assertEqual(week["days"]["2026-03-09"],
                         [{"key": DOC + "A", "fields": ["target", "deadline"]}])
        self.assertNotIn(DOC + "A", week["carry_in"])
        row, = self.report(*args, "--view", "day")["items"]
        self.assertEqual(row["date_flags"], ["today"])

    def test_skipped_display_day_is_rejected_and_midnight_gap_is_normalised(self):
        for choice in (("--day", "2011-12-30"), ("--week", "2011-12-26")):
            with self.subTest(choice=choice):
                error = self.invoke("today", "--zone", "Pacific/Apia", *choice, status=1)
                self.assertIn("does not exist", error)
        view = self.report("today", "--zone", "America/Havana", "--day", "2026-03-08")
        self.assertEqual(view["day"], "2026-03-08")
        self.assertEqual(view["at"], "2026-03-08T01:00:00-04:00")
        for flag in ("--day", "--week", "--at"):
            self.invoke("today", flag, "", status=1)

    def test_portfolio_uses_only_projected_dates_and_zone(self):
        row = dict(id="opening", workspace="desk", summary="Choose an opening",
                   state="waiting", date_flags=["unresolved_time"], check_at="2027-01-11")
        projected = dict(audience="owner", day="2027-01-10", zone="UTC",
                         observed_at=CLOCK["at"], items=[row])
        args = ("work", "portfolio", "synthetic", "--audience", "owner",
                "--week", "2027-01-10", "--at", "2027-01-10T10:01:00Z")
        entry = [{"key": "desk::opening", "fields": ["check_at"]}]
        with patch("otto.dated_portfolio.portfolio", return_value=projected):
            week = self.report(*args)["week"]
            self.assertEqual(week["days"]["2027-01-11"], entry)
            self.assertEqual(week["days"]["2027-01-10"], [])
            text = self.invoke(*args)
            for private in ("holder", "generation", "inherited", "Pacific/", "person:", DOC):
                self.assertNotIn(private, text)
            row.update(source_zone="Pacific/Kiritimati", date_flags=["today", "check_due"])
            week = self.report(*args)["week"]
            self.assertEqual(week["days"]["2027-01-10"], entry)
            self.assertEqual(week["days"]["2027-01-11"], [])
            self.assertIn("Pacific/Kiritimati", self.invoke(*args))

    def test_private_preview_explains_effective_dependencies_and_dates(self):
        start = "2027-01-11T08:00:00Z"
        change = dict(ref=PROJECT + "B", actor=LEAD, set=dict(not_before=start))
        args = ("work", "edit", json.dumps(change), "--at", CLOCK["at"])
        original = self.project.read_bytes()
        preview = self.report(*args)
        text = self.invoke(*args)
        for item in preview["changed"]:
            self.assertIn("Changed " + item["ref"], text)
        member = text.split("Changed " + PROJECT + "V\n")[1].splitlines()
        self.assertIn("Before · proposed · requires " + DOC + "A", member[0])
        self.assertIn("After · proposed · requires " + DOC + "A", member[1])
        self.assertNotIn(start, member[0])
        self.assertIn("inherited not_before " + start, member[1])
        self.assertIn("target 2027-01-11T14:00:00Z", member[1])
        self.assertEqual(self.project.read_bytes(), original)
