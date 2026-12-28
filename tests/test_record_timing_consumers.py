"""Whole-record timing across local views, exact grants and calendar comparison."""
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from otto.cli import main
from otto.dated_calendar import compare_calendar
from otto.dated_portfolio import portfolio
from otto.dated_work import snapshot
from otto.ids import RecordRef
from otto.packs.delivery.time_snapshot import build_snapshot

AT = "2027-01-11T09:00:00Z"
DEADLINE = "2027-01-12T00:00:00.123456+05:30"
PROJECT = "studio::project:launch"
PIECE = "studio::piece:launch"
DOC = "studio::document:launch"
TASK = PROJECT + "::A"
LEAD = "person:planner"


def toml(**fields):
    return "".join(f"{key} = {json.dumps(value)}\n" for key, value in fields.items())


class RecordTimingConsumers(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "studio"
        self.root.mkdir()
        (self.root / "otto.toml").write_text('[workspace]\nname = "studio"\n')
        for kind, timing in (
            ("project", dict(intent="confirmed", follow_up=LEAD, deadline=DEADLINE,
                             plan_day="2027-01-13", not_before="2027-01-11T10:00:00Z",
                             target="2027-01-11", check_at="2027-01-11T08:00:00Z")),
            ("piece", dict(target="2027-01-14")),
            ("document", {}),
        ):
            folder = self.root / (kind + "s") / "launch"
            folder.mkdir(parents=True)
            source = folder / ("tasks.md" if kind == "project" else "brief.md")
            body = "# Private notes\n\n"
            header = toml(schema="otto.commitments.v1", workspace="studio", record=kind + ":launch",
                          source=source.relative_to(self.root).as_posix(), zone="Pacific/Kiritimati")
            text = header + "\n[timing]\n" + toml(**timing)
            if kind == "project":
                body += ("| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |\n"
                         "| --- | --- | --- | --- | --- | --- |\n"
                         "| A Secret task | N | — | Secret work | Draft | [ ] |\n")
                text += "\n[[item]]\n" + toml(id="A", kind="task", assignee=LEAD,
                                               intent="confirmed", follow_up="role:editor",
                                               deadline="2027-01-15T10:00:00Z")
            source.write_text(body, encoding="utf-8")
            (folder / "commitments.toml").write_text(text)
        self.view = snapshot(self.root, at=AT, zone="UTC")

    def today(self, *args, text=False):
        out, err = StringIO(), StringIO()
        command = ["--root", str(self.root), "today", "--at", AT, *args]
        with redirect_stdout(out), redirect_stderr(err):
            code = main(command if text else [*command, "--json"])
        self.assertEqual((code, err.getvalue()), (0, ""))
        return out.getvalue() if text else json.loads(out.getvalue())

    def test_week_keeps_typed_owners_distinct_and_exact_stamps_intact(self):
        view = self.today("--week", "2027-01-11")
        self.assertFalse(view["dispatch"])
        week = view["week"]
        self.assertEqual(week["undated"], [DOC])
        self.assertEqual(week["days"]["2027-01-11"], [
            dict(key=PROJECT, fields=["not_before", "target", "deadline", "check_at"])])
        self.assertEqual(week["days"]["2027-01-13"], [dict(key=PROJECT, fields=["plan_day"])])
        self.assertEqual(week["days"]["2027-01-14"], [dict(key=PIECE, fields=["target"])])
        self.assertEqual(week["days"]["2027-01-15"], [dict(key=TASK, fields=["deadline"])])
        row, = self.today("--view", "day")["items"]
        self.assertEqual((row["ref"], row["deadline"], row["eligible"]), (PROJECT, DEADLINE, False))
        self.assertIn(DEADLINE, self.today("--view", "day", text=True))
        self.assertIn("follow up " + LEAD, self.today("--view", "lead", "--actor", LEAD, text=True))

    def test_record_follow_up_is_not_an_assignment_or_gate_for_its_task(self):
        for args, expected in (
            (("--view", "lead", "--actor", LEAD), {PROJECT}),
            (("--actor", LEAD), {TASK}),
            (("--view", "ready"), {TASK}),
            (("--view", "chairman"), {TASK}),
            (("--view", "unscheduled"), {DOC}),
            (("--view", "proposed"), {PIECE, DOC}),
        ):
            with self.subTest(args=args):
                self.assertEqual({row["ref"] for row in self.today(*args)["items"]}, expected)

    def grant(self, *refs, fields=("state", "deadline"), **scope):
        data = toml(schema="otto.dated-grant.v1", workspace="studio", alias="desk", audience="owner",
                    revision=self.view["revision"], paths=list(self.view["coverage"]),
                    observed_at=AT, expires_at="2027-01-11T10:00:00Z", **scope)
        for n, ref in enumerate(refs):
            data += "\n[[item]]\n" + toml(ref=ref, id=f"slot{n}", summary="Review", fields=fields)
        path = self.root / ".dated-grants/owner.toml"
        path.parent.mkdir(exist_ok=True)
        path.write_text(data)
        self.registry = self.root.parent / "registry.toml"
        header = toml(schema="otto.dated-registry.v1", audience="owner", max_age_seconds=3600, **scope)
        source = toml(workspace="studio", root="studio",
                      grant_sha256=sha256(path.read_bytes()).hexdigest())
        self.registry.write_text(header + "\n[[source]]\n" + source)

    def read(self, at=AT):
        return portfolio(self.registry, at=at, observed_at=AT, zone="UTC", audience="owner")

    def test_owner_grant_exposes_exact_alias_and_permitted_date_only(self):
        self.grant(PROJECT)
        view = self.read()
        self.assertFalse(view["partial"])
        expected = dict(workspace="desk", id="slot0", summary="Review", state="record",
                        date_flags=["today"], deadline=DEADLINE)
        self.assertEqual(view["items"], [expected])
        self.assertEqual(self.read(DEADLINE)["items"], [expected])
        later = "2027-01-11T18:30:00.123457Z"
        self.assertEqual(self.read(later)["items"], [dict(expected, date_flags=["today", "overdue"])])
        self.grant(PROJECT, fields=["state"])
        self.assertEqual(self.read()["items"], [dict(workspace="desk", id="slot0", summary="Review",
                                                   state="record", date_flags=[])])

    def test_owner_civil_dates_need_a_separate_zone_grant(self):
        self.grant(PIECE, fields=["state", "target"])
        piece, = self.read()["items"]
        self.assertEqual((piece["state"], piece["date_flags"]), ("proposed", ["unresolved_time"]))
        self.assertNotIn("source_zone", piece)
        self.grant(PIECE, fields=["state", "target", "source_zone"])
        piece, = self.read()["items"]
        self.assertEqual((piece["source_zone"], piece["date_flags"]), ("Pacific/Kiritimati", []))

    def test_task_grant_and_actor_scope_never_expand_to_the_owner(self):
        self.grant(TASK)
        task, = self.read()["items"]
        self.assertEqual((task["state"], task["deadline"]), ("ready", "2027-01-15T10:00:00Z"))
        self.grant(PROJECT, TASK, actor=LEAD)
        view = self.read()
        self.assertFalse(view["partial"])
        self.assertEqual(view["items"], [dict(task, id="slot1")])

    def test_bad_owner_grants_and_changed_source_withdraw_the_whole_projection(self):
        self.grant(PROJECT, fields=["state", "follow_up"])
        view = self.read()
        self.assertEqual((view["partial"], view["items"]), (True, []))
        for ref in (PROJECT + "::*", PROJECT + "::", PROJECT + "::missing", PROJECT + "-other"):
            with self.subTest(ref=ref):
                self.grant(TASK, ref)
                view = self.read()
                self.assertEqual((view["partial"], view["items"]), (True, []))
        self.grant(PROJECT, TASK)
        self.assertEqual(len(self.read()["items"]), 2)
        path = self.root / "projects/launch/commitments.toml"
        path.write_text(path.read_text().replace(DEADLINE, "2027-01-16"))
        view = self.read()
        self.assertEqual((view["partial"], view["items"]), (True, []))

    def test_calendar_requires_exact_owners_and_never_promotes_dates_to_milestones(self):
        revision = "ab" * 20
        scope = dict(kinds=["project", "piece", "document"], stale_days=3)
        owners = [RecordRef.parse(k) for k in ("project:launch", "document:launch")]
        feed = build_snapshot("studio", revision, self.view["day"], [], records=owners, **scope)
        report = compare_calendar(self.view, feed, revision=revision, scope=scope)
        self.assertEqual(report["coverage"], {"project:launch": "no_milestones",
                                              "document:launch": "no_milestones",
                                              "piece:launch": "unknown"})
        self.assertEqual(report["matches"], [])
        self.assertNotIn(DEADLINE, json.dumps(report))
        rows = {r["ref"]: r for r in self.view["items"]}
        owner = rows.pop(PROJECT)
        for extra in ([owner, owner], [dict(owner, ref=PROJECT + "::B")],
                      [dict(owner, id="piece:launch")], [dict(owner, kind="task", id="A")],
                      [dict(owner, ref="other::project:launch")]):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                altered = dict(self.view, items=[*rows.values(), *extra])
                compare_calendar(altered, feed, revision=revision, scope=scope)
