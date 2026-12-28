"""Exercise the public dated-work commands against a disposable Lantern walk."""
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from otto.cli import main
from otto.config import load_workspace
from otto.records import load_records
from otto.packs.delivery.time_snapshot import HEADER, build_snapshot, read_timed_outcomes


EXAMPLE = Path(__file__).resolve().parents[1] / "examples/dated-work"
BRIEF = "documents/commitments.toml"
PLAN = "projects/launch/commitments.toml"
CHOICE = "studio::document:brief::A"
TASK = "studio::project:launch::"
AT = "2027-01-11T09:00:00Z"


class DatedCLI(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "studio"
        shutil.copytree(EXAMPLE, self.root)
        self.brief = self.root / BRIEF
        self.plan = self.root / PLAN

    def files(self):
        return {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def invoke(self, *args, stdin="", error=None):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err), patch("sys.stdin", StringIO(stdin)):
            code = main(["--root", str(self.root), *args])
        if error:
            self.assertEqual((code, out.getvalue()), (1, ""))
            self.assertIn(error, err.getvalue())
        else:
            self.assertEqual((code, err.getvalue()), (0, ""))
        return out.getvalue()

    def report(self, *args, **kwargs):
        report = json.loads(self.invoke(*args, "--json", **kwargs))
        self.assertFalse(report["dispatch"])
        return report

    def test_lead_and_personal_views_are_stable_read_only_queries(self):
        before = self.files()
        lead = ("today", "--at", AT, "--view", "lead", "--actor", "role:producer")
        with patch("otto.dated_cli.datetime", wraps=datetime) as clock:
            clock.now.return_value = datetime.fromisoformat(AT)
            raw = self.invoke(*lead, "--json")
            self.assertEqual(raw, self.invoke(*lead, "--json"))
        self.assertEqual({i["id"] for i in json.loads(raw)["items"]}, set("ABCVDE"))
        self.assertIn("follow up role:producer", self.invoke(*lead))
        owner = self.report("today", "--at", AT, "--actor", "person:owner", "--view", "chairman")
        self.assertEqual([i["ref"] for i in owner["items"]], [CHOICE, TASK + "D"])
        self.assertEqual(owner["items"][0]["releases"], [TASK + "C", TASK + "V"])
        self.assertEqual(self.report("today", "--at", AT, "--actor", "role:producer")["items"], [])
        self.assertEqual(self.files(), before)

    def test_explicit_sources_must_include_local_dependencies(self):
        one = self.report("today", "--source", BRIEF, "--at", AT)
        self.assertEqual(one["coverage"], {BRIEF: "document:brief"})
        self.assertEqual([i["ref"] for i in one["items"]], [CHOICE])
        self.invoke("today", "--source", PLAN, "--at", AT, error="unknown local prerequisite")
        both = self.report("today", "--source", PLAN, "--source", BRIEF, "--at", AT)
        self.assertEqual(both["revision"], self.report("today", "--at", AT)["revision"])

    def test_local_day_and_new_year_week_order_deadlines_by_instant(self):
        self.brief.write_text(self.brief.read_text().replace(
            "2027-01-11T10:00:00Z", "2026-12-31T14:00:00Z"))
        self.plan.write_text(self.plan.read_text()
                             .replace("2027-01-11T16:00:00Z", "2027-01-01T01:00:00+14:00")
                             .replace("2027-01-11T13:00:00Z", "2027-01-01T06:00:00Z")
                             .replace("2027-01-11T14:00:00Z", "2026-12-28T00:01:00Z")
                             .replace("2027-01-11T14:30:00Z", "2027-01-01T09:00:00Z"))
        args = ("today", "--zone", "America/Los_Angeles")
        day = self.report(*args, "--day", "2026-12-31", "--view", "day")
        self.assertEqual(day["at"], "2026-12-31T00:00:00-08:00")
        self.assertEqual([i["id"] for i in day["items"]], ["D", "A", "C", "V"])
        args += ("--week", "2026-12-28", "--at", day["at"])
        week = self.report(*args)["week"]
        self.assertEqual(list(week["days"]), [
            "2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31",
            "2027-01-01", "2027-01-02", "2027-01-03"])
        self.assertEqual([r["key"] for r in week["days"]["2026-12-31"]],
                         [TASK + "D", CHOICE, TASK + "C"])
        self.assertEqual(week["days"]["2027-01-01"], [{"key": TASK + "B", "fields": ["target"]}])
        self.assertEqual((week["carry_in"], week["undated"]), ([TASK + "V"], [TASK + "E"]))
        text = self.invoke(*args)
        self.assertLess(text.index("\n2026-12-31"), text.index("\n2027-01-01"))

    def test_preview_edit_and_reuse_insert_file_without_applying_the_pair(self):
        change = dict(ref=TASK + "B", actor="role:producer", set=dict(target="2027-01-11T15:00:00Z"))
        edit = ("work", "edit", json.dumps(change), "--at", AT)
        before = self.files()
        token = self.report(*edit)["preview_id"]
        self.assertIn("--apply " + token, self.invoke(*edit))
        self.assertEqual(self.files(), before)
        self.assertTrue(self.report(*edit, "--apply", token)["applied"])
        self.assertIn('target = "2027-01-11T15:00:00Z"', self.plan.read_text())
        before = self.files()
        result = self.report("work", "insert", "@" + str(self.root / "insert.json"), "--at", AT)
        self.assertFalse(result["can_apply"])
        self.assertIn("+++ b/" + PLAN, result["patch"])
        self.assertIn("+++ b/projects/launch/tasks.md", result["patch"])
        self.assertIn("V, C, print-art, print-copy", result["patch"])
        self.assertEqual(self.files(), before)

    def test_event_uses_current_subject_then_reads_and_replays_once(self):
        self.brief.write_text(self.brief.read_text().replace('"proposed"', '"confirmed"'))
        query = ("today", "--at", AT, "--source", BRIEF)
        row, = self.report(*query)["items"]
        event = ("work", "event", CHOICE, "accept", "--event-id", "choice-1",
                 "--subject", row["fingerprint"], "--actor", "person:owner",
                 "--evidence", "Moonrise for revision 1", "--at", AT)
        before = self.files()
        token = self.report(*event)["preview_id"]
        self.assertEqual(self.files(), before)
        self.assertTrue(self.report(*event, "--apply", token)["applied"])
        saved = self.files()
        with patch("otto.dated_cli.datetime", wraps=datetime) as clock:
            clock.now.return_value = datetime.fromisoformat(AT)
            done, = self.report(*query, "--view", "done")["items"]
        self.assertEqual((done["ref"], done["history"]), (CHOICE, ["choice-1"]))
        self.assertEqual(done["event"]["evidence"], "Moonrise for revision 1")
        self.assertTrue(self.report(*event, "--apply", token)["replay"])
        self.assertEqual(self.files(), saved)

    def test_calendar_from_stdin_compares_the_supplied_revision_and_scope(self):
        plan = self.root / "projects/launch/plan.md"
        with plan.open("a") as out:
            out.write("\n## Timed outcomes\n\n| " + " | ".join(HEADER) + " |\n")
            out.write("| --- " * len(HEADER) + "|\n")
            out.write("| C | Screen invitation | review | planned | 2027-01-12 |" + " |" * 10 + "\n")
        workspace = load_workspace(self.root)
        batch = load_records(workspace)
        kinds = ["document", "project"]
        rows = read_timed_outcomes(workspace, batch, kinds=kinds)
        revision = "ab" * 20
        feed = build_snapshot("studio", revision, AT[:10], rows, kinds=kinds,
                              records=[r.ref for r in batch.records], stale_days=5)
        args = ("work", "calendar", "-", "--at", AT, "--kind", "project", "--kind", "document",
                "--stale-days", "5", "--revision")
        match = self.report(*args, revision, stdin=json.dumps(feed))
        self.assertEqual(match["coverage"], {"project:launch": "matched",
                                             "document:brief": "no_milestones"})
        self.assertEqual(match["matches"][0]["milestones"][0]["due"], "2027-01-12")
        self.assertTrue(self.report(*args, "cd" * 20, stdin=json.dumps(feed))["partial"])

    def test_portfolio_week_uses_only_approved_dates_and_a_trusted_clock(self):
        self.brief.write_text(self.brief.read_text().replace('"proposed"', '"confirmed"')
                              + 'not_before = "2027-01-11T09:30:00Z"\n')
        revision = self.report("today", "--source", BRIEF, "--at", AT)["revision"]
        grant = self.root / ".dated-grants/owner.toml"
        grant.parent.mkdir()
        grant.write_text(f'''schema = "otto.dated-grant.v1"
workspace = "studio"
audience = "owner"
alias = "desk"
revision = "{revision}"
observed_at = "2027-01-11T08:30:00Z"
expires_at = "2027-01-11T10:00:00Z"
paths = ["{BRIEF}"]
[[item]]
ref = "{CHOICE}"
id = "opening"
summary = "Choose an opening"
fields = ["state", "deadline"]
''')
        registry = self.root.parent / "registry.toml"
        registry.write_text(f'''schema = "otto.dated-registry.v1"
audience = "owner"
max_age_seconds = 3600
[[source]]
workspace = "studio"
root = "studio"
grant_sha256 = "{sha256(grant.read_bytes()).hexdigest()}"
''')
        args = ("work", "portfolio", str(registry), "--zone", "Pacific/Kiritimati",
                "--week", "2027-01-11", "--audience", "owner", "--at")
        with patch("otto.dated_portfolio.datetime") as clock:
            clock.now.return_value = datetime.fromisoformat(AT)
            raw = self.invoke(*args, "2027-01-11T12:00:00Z", "--json")
            view = json.loads(raw)
            self.assertFalse(view["partial"])
            self.assertEqual(view["day"], "2027-01-12")
            self.assertEqual(view["observed_at"], "2027-01-11T09:00:00+00:00")
            self.assertEqual(view["items"], [dict(
                workspace="desk", id="opening", summary="Choose an opening", state="waiting",
                deadline="2027-01-11T10:00:00Z", date_flags=["today", "overdue"])])
            self.assertEqual(view["week"]["days"]["2027-01-12"],
                             [dict(key="desk::opening", fields=["deadline"])])
            clock.now.return_value = datetime.fromisoformat("2027-01-11T11:00:00Z")
            denied = self.report(*args, AT)
            self.assertTrue(denied["partial"])
            self.assertEqual(denied["items"], [])
            self.assertFalse(any(denied["week"]["days"].values()))
            self.assertNotIn("opening", json.dumps(denied))
            # A previously visible source can revoke access between reads.
            clock.now.return_value = datetime.fromisoformat(AT)
            grant.unlink()
            revoked = self.report(*args, AT)
            self.assertTrue(revoked["partial"])
            self.assertEqual(revoked["week"], denied["week"])
            self.assertEqual(revoked["items"], [])
        for token in ("studio", "Moonrise", "09:30", "not_before", "person:", str(self.root)):
            self.assertNotIn(token, raw + json.dumps([denied, revoked]))
