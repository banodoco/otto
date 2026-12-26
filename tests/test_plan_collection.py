"""Exercise the same granted tomorrow through the human and agent commands."""
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from io import StringIO
import json
import unittest

import test_dated_portfolio as demo
from otto.cli import main


class PlanCollection(unittest.TestCase):
    def setUp(self):
        self.p = demo.Portfolio()
        self.p.setUp()
        self.addCleanup(self.p.doCleanups)
        # Display date is fixed. Permission checks use the real host clock.
        self.now = datetime.now(timezone.utc)

    def grant(self, entry, alias, *rules, expired=False, version=2):
        start = self.now - timedelta(minutes=60 if expired else 1)
        scope = {"actor": self.p.header["actor"]} if "actor" in self.p.header else {}
        return self.p.grant(entry, alias, schema=f"otto.dated-grant.v{version}", rules=rules,
                            observed_at=start.isoformat(),
                            expires_at=(start + timedelta(minutes=30)).isoformat(), **scope)

    def invoke(self, *args, denied=False):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["plan", "tomorrow", "--at", "2027-01-10T09:00:00Z", "--zone", "UTC",
                         "--collection", str(self.p.manifest), "--audience", "owner", *args])
        text = out.getvalue() + err.getvalue()
        for secret in ("sealed", "notes/", "2027-01-11T03:", str(self.p.base), "commitments.toml"):
            self.assertNotIn(secret, text)
        if denied:
            self.assertNotEqual(code, 0)
            self.assertEqual(out.getvalue(), "")
        else:
            self.assertEqual((code, err.getvalue()), (0, ""))
        return out.getvalue()

    def report(self, *args, partial=False):
        data = json.loads(self.invoke(*args, "--json"))
        self.assertEqual(data["schema"], "otto.plan.v1")
        self.assertIs(data["private"], False)
        self.assertIs(data["dispatch"], False)
        self.assertIs(data["partial"], partial)
        for row in data["items"]:
            self.assertEqual(row["key"], row["workspace"] + "::" + row["id"])
            self.assertTrue(row.keys().isdisjoint({
                "actor", "assignee", "holder", "follow_up", "requires", "members", "releases",
                "priority_source", "fingerprint", "source", "ref", "check_at",
            }))
        return data["items"]

    def test_equal_deadlines_sort_by_visible_priority_and_filter_by_public_names(self):
        for alias, rank, initiative, project, group in (
            ("desk", 4, "winter", "edition", "proofs"),
            ("press", 1, "summer", "launch", "prints"),
        ):
            entry = self.p.add("sealed-" + alias, alias)
            path = self.p.base / entry["root"] / demo.COMPANION
            path.write_text(f"priority = {rank}\n" + path.read_text())
            rule = demo.rule(entry["workspace"], fields=["state", "deadline", "kind", "priority"])
            self.grant(entry, alias, dict(rule, initiative=initiative, project=project, block=group))
        before = {p: p.read_bytes() for p in self.p.base.rglob("*") if p.is_file()}
        rows = self.report("--sort", "priority")
        self.assertEqual([(i["key"], i["priority"]) for i in rows],
                         [("press::choose", 1), ("desk::choose", 4)])
        for flag, value in (("--org", "desk"), ("--initiative", "winter"),
                            ("--project", "edition"), ("--block", "proofs")):
            with self.subTest(flag=flag):
                self.assertEqual([i["key"] for i in self.report(flag, value)], ["desk::choose"])
        self.assertEqual(self.report("--org", "desk", "--project", "launch"), [])
        self.invoke("--item", "choose", "--json", denied=True)
        self.assertEqual(self.report("--item", "press::choose"), [rows[0]])
        self.assertIn("Choose a cover", self.invoke("--project", "edition"))
        self.assertEqual(before, {p: p.read_bytes() for p in self.p.base.rglob("*") if p.is_file()})

    def test_private_check_and_rank_cannot_affect_display_or_tomorrow_selection(self):
        entry = self.p.add()
        rule = demo.rule(entry["workspace"])
        self.grant(entry, "desk", rule)
        before = self.report("--sort", "priority")
        self.assertEqual([row["key"] for row in before], ["desk::choose"])
        path = self.p.base / entry["root"] / demo.COMPANION
        path.write_text("priority = 1\n" + path.read_text().replace("03:00:00Z", "03:15:00Z"))
        self.grant(entry, "desk", rule)
        self.assertEqual(self.report("--sort", "priority"), before)
        self.grant(entry, "desk", dict(rule, fields=["state"]))
        self.assertEqual(self.report(), [])

    def test_personal_query_requires_existing_scope_and_hides_other_actors(self):
        entry = self.p.add()
        self.grant(entry, "desk", demo.rule(entry["workspace"]))
        self.invoke("--actor", demo.OWNER, "--json", denied=True)
        self.p.header["actor"] = demo.OWNER
        path = self.p.base / entry["root"] / demo.COMPANION
        extra = 'id = "B"\ndeadline = "2027-01-11T10:00Z"'
        path.write_text(path.read_text().replace('id = "B"', extra))
        self.grant(entry, "desk", demo.rule(entry["workspace"]),
                   demo.rule(entry["workspace"], "B", "other", "Other decision"))
        rows = self.report("--actor", demo.OWNER)
        self.assertEqual([i["key"] for i in rows], ["desk::choose"])
        self.assertEqual(self.report(), rows)
        self.assertNotIn("Other decision", self.invoke("--actor", demo.OWNER))
        self.invoke("--actor", "person:other", "--json", denied=True)
        for flags in (("--view", "lead"), ("--view", "chairman"), ("--group-by", "actor"),
                      ("--sort", "unblocks"), ("--source", "notes/commitments.toml"), ("--dependencies",)):
            with self.subTest(flags=flags):
                self.invoke(*flags, "--json", denied=True)

    def test_partial_coverage_preserves_only_the_current_sibling(self):
        first = self.p.add()
        second = self.p.add("sealed-press", "press")
        self.grant(first, "desk", demo.rule(first["workspace"]), version=1)
        rule = demo.rule(second["workspace"])
        grant = self.grant(second, "press", rule)
        self.assertEqual(len(self.report()), 2)
        grant.unlink()
        remaining = self.report(partial=True)
        self.assertEqual([i["key"] for i in remaining], ["desk::choose"])
        self.assertEqual(self.report("--org", "press", partial=True), [])
        self.assertIn("Partial coverage", self.invoke("--org", "press"))
        self.grant(second, "press", rule, expired=True)
        self.assertEqual(self.report(partial=True), remaining)
        self.grant(second, "press", rule)
        path = self.p.base / second["root"] / demo.COMPANION
        path.write_text(path.read_text() + "\n# New revision\n")
        self.assertEqual(self.report(partial=True), remaining)
