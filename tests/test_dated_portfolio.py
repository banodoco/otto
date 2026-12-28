"""PT-05, PT-09 and PT-13a. All source records and grants are synthetic."""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from otto import dated_source, dated_work
from otto.dated_portfolio import portfolio
from otto.task_events import TaskEventStore, new_event

AT = "2027-01-11T09:00:00Z"
OBSERVED = "2027-01-11T08:30:00Z"
EXPIRES = "2027-01-11T11:00:00Z"
COMPANION = "notes/commitments.toml"
OWNER = "person:sealed-owner"


def toml(fields):
    return "".join(f"{key} = {json.dumps(value)}\n" for key, value in fields.items())


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def rule(workspace, key="A", alias="choose", label="Choose a cover",
         fields=("state", "deadline"), record="document:sealed-brief"):
    return dict(ref=f"{workspace}::{record}::{key}", id=alias,
                summary=label, fields=list(fields))


class Portfolio(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.manifest = self.base / "registry.toml"
        self.entries = []
        self.header = dict(schema="otto.dated-registry.v1", audience="owner", max_age_seconds=3600)

    def save_registry(self):
        write(self.manifest, toml(self.header) + "".join(
            "\n[[source]]\n" + toml(entry) for entry in self.entries))

    def sign_off(self, entry, path):
        entry["grant_sha256"] = digest(path)
        self.save_registry()

    def grant(self, entry, alias="desk", *, rules=None, paths=(COMPANION,), **changes):
        name = entry["workspace"]
        root = self.base / entry["root"]
        revision = dated_source.read_sources(root, paths)["revision"]
        data = dict(schema="otto.dated-grant.v1", workspace=name, alias=alias, audience="owner",
                    observed_at=OBSERVED, expires_at=EXPIRES, revision=revision, paths=list(paths))
        data.update(changes)
        path = root / ".dated-grants/owner.toml"
        rules = [rule(name)] if rules is None else rules
        text = toml(data) + "".join("\n[[item]]\n" + toml(r) for r in rules)
        write(path, text if rules else text + "item = []\n")
        self.sign_off(entry, path)
        return path

    def add(self, name="sealed-home", alias="desk", *, folder=None, parents=(), **grant):
        entry = dict(workspace=name, root=folder or name, parents=list(parents))
        self.entries.append(entry)
        root = self.base / entry["root"]
        write(root / "otto.toml", f'[workspace]\nname = "{name}"\n')
        write(root / "notes/brief.md", "# Sealed\n\n## sealed-section\n\nsealed answers\n")
        common = dict(kind="request", intent="confirmed", action="input", section="sealed-section",
                      summary="sealed subject", follow_up="role:sealed-producer")
        a = dict(common, id="A", assignee="agent:sealed-agent", next_actor=OWNER,
                 deadline="2027-01-11T08:00:00Z", check_at="2027-01-11T03:00:00Z")
        b = dict(common, id="B", assignee="person:sealed-editor", needs=["A"])
        header = dict(schema="otto.commitments.v1", workspace=name, source="notes/brief.md",
                      record="document:sealed-brief", zone="UTC")
        write(root / COMPANION, toml(header) + "\n[[item]]\n" + toml(a) + "\n[[item]]\n" + toml(b))
        self.grant(entry, alias, **grant)
        return entry

    def read(self, **kw):
        query = dict(at=AT, zone="UTC", audience="owner", observed_at=AT)
        query.update(kw)
        return portfolio(self.manifest, **query)

    def assert_private(self, report):
        text = json.dumps(report)
        for token in ("sealed", "notes/", "commitments", "revision", "grant", "count", "::",
                      "agent:", "person:", "role:", "source_zone", "requires", "releases",
                      "fingerprint", str(self.base)):
            self.assertNotIn(token, text)

    def test_three_sources_own_work_diamond_and_same_local_keys(self):
        self.add(folder=".")
        self.add("sealed-publisher", "press", parents=["sealed-home"])
        leaf = self.add("sealed-project", "folio", parents=["sealed-home", "sealed-publisher"])
        before = {p: digest(p) for p in self.base.rglob("*") if p.is_file()}
        with patch.object(dated_work, "snapshot", wraps=dated_work.snapshot) as snapshot:
            result = self.read()
            self.assertEqual(snapshot.call_count, 3)
        self.assertEqual(before, {p: digest(p) for p in self.base.rglob("*") if p.is_file()})
        self.assertEqual(result, dict(schema="otto.dated-portfolio.v1", audience="owner",
            at=AT, zone="UTC", day="2027-01-11", observed_at="2027-01-11T09:00:00+00:00",
            partial=False, dispatch=False, items=[
                dict(workspace=alias, id="choose", summary="Choose a cover", state="ready",
                     date_flags=["today", "overdue"], deadline="2027-01-11T08:00:00Z")
                for alias in ("desk", "folio", "press")]))
        self.assert_private(result)
        leaf["parents"] = ["sealed-publisher"]
        self.entries.reverse()
        self.save_registry()
        self.assertEqual(result, self.read())

    def test_documented_owner_agenda_matches_the_public_example(self):
        repository = Path(__file__).resolve().parents[1]
        doc = (repository / "docs/dated-portfolio.md").read_text(encoding="utf-8")
        grant, registry = re.findall(r"```toml\n(.*?)\n```", doc, re.S)
        expected = json.loads(re.search(r"```json\n(.*?)\n```", doc, re.S)[1])
        root = self.base / "studio"
        shutil.copytree(repository / "examples/dated-work", root)
        paths = ["documents/commitments.toml", "projects/launch/commitments.toml"]
        revision = dated_source.read_sources(root, paths)["revision"]
        path = root / ".dated-grants/owner.toml"
        write(path, grant.replace("INPUT_REVISION", revision))
        write(self.manifest, registry.replace("GRANT_DIGEST", digest(path)))
        result = self.read()
        self.assertFalse(result["partial"])
        self.assertFalse(result["dispatch"])
        self.assertEqual(result["items"], [expected])

    def test_owner_requires_explicit_items_and_effective_next_actor(self):
        self.header["actor"] = OWNER
        entry = self.add(actor=OWNER)
        name = entry["workspace"]
        rules = [rule(name), rule(name, "B", "other", "Other request")]
        self.grant(entry, actor=OWNER, rules=rules)
        result = self.read()
        self.assertEqual([row["id"] for row in result["items"]], ["choose"])
        self.assert_private(result)
        self.grant(entry, actor=OWNER, rules=[rules[1]])
        self.assertEqual(self.read()["items"], [])
        self.grant(entry)  # A broader grant does not satisfy the actor-bound registry.
        self.assertTrue(self.read()["partial"])
        with self.assertRaises(ValueError):
            self.read(audience="crew")

    def test_private_priority_requires_fresh_grant_and_stays_private(self):
        entry = self.add()
        before = self.read()
        path = self.base / entry["root"] / COMPANION
        write(path, "priority = 4\n" + path.read_text().replace('id = "A"', 'id = "A"\npriority = 1'))
        self.assertTrue(self.read()["partial"])
        self.grant(entry)
        self.assertEqual(self.read(), before)
        for field in ("priority", "priority_source"):
            self.grant(entry, rules=[rule(entry["workspace"], fields=("state", field))])
            self.assertTrue(self.read()["partial"])
            self.assertEqual(self.read()["items"], [])

    def test_withheld_dates_do_not_contribute_flags_or_ordering(self):
        entry = self.add()
        self.grant(entry, rules=[rule("sealed-home", fields=["state"])])
        row, = self.read()["items"]
        self.assertEqual(row, dict(workspace="desk", id="choose", summary="Choose a cover",
                                   date_flags=[], state="ready"))
        path = self.base / entry["root"] / COMPANION
        write(path, path.read_text().replace('deadline = "2027-01-11T08:00:00Z"',
                                              'not_before = "2027-01-13"'))
        self.grant(entry, rules=[rule("sealed-home", fields=["state"])])
        row, = self.read()["items"]
        self.assertEqual((row["state"], row["date_flags"]), ("waiting", []))
        self.grant(entry, rules=[rule("sealed-home", fields=["state", "check_at"])])
        row, = self.read(zone="America/Los_Angeles")["items"]
        self.assertEqual(row["date_flags"], ["check_due"])
        self.assertNotIn("not_before", row)

    def test_civil_dates_cannot_probe_a_withheld_source_zone(self):
        entry = self.add()
        path = self.base / entry["root"] / COMPANION
        original = path.read_text().replace('deadline = "2027-01-11T08:00:00Z"',
                                            'deadline = "2027-01-11"')
        for zone in ("Pacific/Kiritimati", "America/Los_Angeles"):
            write(path, original.replace('zone = "UTC"', f'zone = "{zone}"'))
            self.grant(entry)
            for instant in ("2027-01-11T09:59:59Z", "2027-01-11T10:00:00Z"):
                result = self.read(at=instant)
                self.assert_private(result)
                row, = result["items"]
                self.assertEqual(row["date_flags"], ["unresolved_time"])
                self.assertEqual(row["deadline"], "2027-01-11")
            self.grant(entry, rules=[rule(entry["workspace"],
                                          fields=["state", "deadline", "source_zone"])])
            row, = self.read(at="2027-01-11T10:00:00Z")["items"]
            self.assertEqual(row["source_zone"], zone)
            self.assertEqual("overdue" in row["date_flags"], zone == "Pacific/Kiritimati")
        self.grant(entry, rules=[rule(entry["workspace"], fields=["state", "source_zone"])])
        self.assertTrue(self.read()["partial"])
        self.assertEqual(self.read()["items"], [])

    def test_synthetic_join_two_changes_and_revert(self):
        self.add("sealed-personal", "desk")
        self.add("sealed-publisher", "press")
        root = self.base / "studio"
        shutil.copytree(Path(__file__).resolve().parents[1] / "examples/dated-work", root)
        entry = dict(root="studio", workspace="studio")
        self.entries.append(entry)
        paths = ["documents/commitments.toml", "projects/launch/commitments.toml"]
        rules = [rule("studio", "D", "proof", "Review the pair", record="project:launch"),
                 rule("studio", "B", "pair", "Both drafts", ["state", "target"], "project:launch")]
        self.grant(entry, "art", rules=rules, paths=paths)
        baseline = self.read()
        self.assertFalse(baseline["partial"])
        self.assertEqual(len(baseline["items"]), 4)
        self.assert_private(baseline)
        path = root / paths[1]
        original = path.read_text()
        for new in ("15:00", "15:30"):
            write(path, original.replace("14:30", new))
            self.assertTrue(self.read()["partial"])
            self.grant(entry, "art", rules=rules, paths=paths)
            pair, review, *other = self.read()["items"]
            self.assertEqual(pair["target"], f"2027-01-11T{new}:00Z")
            self.assertEqual(review, baseline["items"][1])
            self.assertEqual(other, baseline["items"][2:])
        write(path, original)
        self.grant(entry, "art", rules=rules, paths=paths)
        self.assertEqual(self.read(), baseline)

    def test_authority_clock_is_independent_of_display_time(self):
        self.add()
        for day in ("2024-01-11", "2030-01-11"):
            result = self.read(at=day + "T09:00:00Z")
            self.assertFalse(result["partial"])
            self.assertEqual(result["day"], day)
            self.assertEqual(len(result["items"]), 1)
        for now in ("2027-01-11T08:29:59Z", "2027-01-11T09:30:00Z", EXPIRES):
            with self.subTest(now=now):
                result = self.read(observed_at=now)
                self.assertTrue(result["partial"])
                self.assertEqual(result["items"], [])
        with patch("otto.dated_portfolio.datetime") as clock:
            clock.now.return_value = datetime.fromisoformat(EXPIRES)
            self.assertTrue(self.read(at=AT, observed_at=None)["partial"])

    def test_browsing_a_future_day_never_uses_unobserved_evidence(self):
        entry = self.add()
        root = self.base / entry["root"]
        private = dated_work.snapshot(root, [COMPANION], at=AT, zone="UTC")
        decision = next(i for i in private["items"] if i["id"] == "A")
        later = "2027-01-11T09:10:00Z"
        event = dated_work.event_record(dated_source.read_sources(root, [COMPANION]),
            item=decision["ref"], actor=OWNER, kind="accept", subject=decision["fingerprint"],
            at=AT, recorded_at=later, zone="UTC", evidence="sealed decision", event_id="answer")
        path = root / COMPANION
        write(path, path.read_text() + "\n[[event]]\n" + toml(event))
        self.grant(entry)
        future = "2027-02-20T09:00:00Z"
        view = self.read(at=future)
        self.assertEqual(view["items"][0]["state"], "ready")
        self.assertEqual(view["items"][0]["date_flags"], ["overdue"])
        self.assertEqual(self.read(at=future, observed_at=later)["items"][0]["state"], "done")
        self.assertEqual(self.read(at=AT, observed_at=later)["items"][0]["state"], "done")
        self.assert_private(view)


    def test_hidden_start_and_predecessor_cannot_be_probed_by_viewer_time(self):
        entry = self.add()
        root = self.base / entry["root"]
        path = root / COMPANION
        original = path.read_text()
        start = "2027-01-13T12:34:56.123456Z"
        earlier = "2027-01-13T12:34:56.123455Z"
        write(path, original.replace('deadline = "2027-01-11T08:00:00Z"',
                                     f'not_before = "{start}"'))
        self.grant(entry, rules=[rule(entry["workspace"], fields=["state"])])
        before, after = self.read(at=earlier), self.read(at=start, zone="Asia/Tokyo")
        self.assertEqual(before["items"], after["items"])
        self.assertEqual(after["items"][0]["state"], "waiting")
        self.assert_private(after)

        write(path, original)
        private = dated_work.snapshot(root, [COMPANION], at=AT, zone="UTC")
        first = next(i for i in private["items"] if i["id"] == "A")
        recorded = "2027-01-11T08:58:43.123456Z"
        event = dated_work.event_record(dated_source.read_sources(root, [COMPANION]),
            item=first["ref"], actor=OWNER, kind="accept", subject=first["fingerprint"],
            at=OBSERVED, recorded_at=recorded, zone="UTC", evidence="sealed decision", event_id="answer")
        write(path, original + "\n[[event]]\n" + toml(event))
        self.grant(entry, rules=[rule(entry["workspace"], "B", fields=["state"])])
        before = self.read(at="2027-01-11T08:58:43.123455Z")
        after = self.read(at=recorded)
        self.assertEqual(before["items"], after["items"])
        self.assertEqual(after["items"][0]["state"], "ready")
        self.assert_private(after)

    def test_unregistered_nearer_workspace_revokes_parent_selection(self):
        self.add(folder=".")
        self.add("sealed-sibling", "other")
        self.assertEqual(len(self.read()["items"]), 2)
        child = self.base / "notes/otto.toml"
        write(child, '[workspace]\nname = "omitted-child"\n')
        report = self.read()
        self.assertTrue(report["partial"])
        self.assertEqual([r["workspace"] for r in report["items"]], ["other"])
        self.assert_private(report)
        child.unlink()
        original = dated_work.snapshot

        def new_workspace(root, *args, **kwargs):
            result = original(root, *args, **kwargs)
            if root.name == "sealed-sibling":
                write(child, '[workspace]\nname = "omitted-child"\n')
            return result

        with patch.object(dated_work, "snapshot", new_workspace):
            again = self.read()
        self.assertEqual(again, report)

    def test_parent_cannot_read_nested_child_as_a_local_companion(self):
        entry = self.add(folder=".")
        child = self.add("sealed-child", "child")
        grant = self.grant(entry)
        write(grant, grant.read_text().replace(COMPANION, child["root"] + "/" + COMPANION))
        self.sign_off(entry, grant)
        with patch.object(dated_work, "snapshot", wraps=dated_work.snapshot) as snapshot:
            result = self.read()
            self.assertEqual(snapshot.call_count, 1)
        self.assertTrue(result["partial"])
        self.assertEqual([r["workspace"] for r in result["items"]], ["child"])

    def test_current_sibling_survives_without_private_error_details(self):
        self.add()
        entry = self.add("sealed-sibling", "other")
        for changes in (dict(observed_at="2027-01-12T00:00:00Z"),
                        dict(observed_at="2027-01-08T00:00:00Z"), dict(expires_at=AT),
                        dict(revision="f" * 64), dict(audience="outsider"),
                        dict(workspace="invalid"), dict(schema="otto.dated-portfolio.v1"),
                        dict(unexpected=True)):
            with self.subTest(changes=changes):
                self.grant(entry, "other", **changes)
                view = self.read()
                self.assertTrue(view["partial"])
                self.assertEqual([r["workspace"] for r in view["items"]], ["desk"])
                self.assert_private(view)
        path = self.grant(entry, "other")
        write(path, path.read_text() + "# changed\n")
        self.assertEqual(view, self.read())
        path.unlink()
        self.assertEqual(view, self.read())
        entry["root"] = "sealed-missing"
        self.save_registry()
        self.assertEqual(view, self.read())

    def test_no_invented_grant_fields_paths_or_wildcards(self):
        entry = self.add()
        name = entry["workspace"]
        for changes in (dict(ref="*"), dict(ref=f"{name}::document:sealed-brief::*"),
                        dict(fields=["*"]), dict(fields=["state", "actor"]),
                        dict(fields=["state", "state"]), dict(fields=[]), dict(id="../bad"),
                        dict(summary="person:sealed-actor"), dict(summary="leak\npath"),
                        dict(summary="https://invalid.example"), dict(path="extras")):
            with self.subTest(change=changes):
                self.grant(entry, rules=[dict(rule(name), **changes)])
                self.assertTrue(self.read()["partial"])
                self.assertEqual(self.read()["items"], [])
        for rules in ([rule(name), rule(name, "B")], [rule(name), rule(name, alias="other")]):
            self.grant(entry, rules=rules)
            self.assertTrue(self.read()["partial"])
        self.grant(entry, rules=[])
        self.assertEqual(self.read()["items"], [])
        for value in ("[]", '["../commitments.toml"]', '["/tmp/commitments.toml"]'):
            path = self.grant(entry)
            write(path, path.read_text().replace(json.dumps([COMPANION]), value))
            self.sign_off(entry, path)
            with patch.object(dated_work, "snapshot") as snapshot:
                self.assertTrue(self.read()["partial"])
                snapshot.assert_not_called()

    def test_strict_registry_and_request_fail_without_disclosing_fields(self):
        a = self.add()
        b = self.add("sealed-child", "child", parents=["sealed-home"])
        for entry, key, bad in (
            (a, "parents", ["sealed-child"]), (a, "parents", ["missing"]),
            (b, "parents", ["sealed-home"] * 2), (b, "workspace", a["workspace"]),
            (b, "root", a["root"]), (b, "root", ".."), (b, "root", "/absolute"),
            (b, "root", "a//b"), (b, "root", "a/../b"), (b, "root", "C:\\bad"),
            (b, "grant_sha256", "*"), (self.header, "max_age_seconds", True),
            (self.header, "max_age_seconds", 0), (self.header, "schema", "otto.dated-portfolio.v1"),
        ):
            with self.subTest(key=key, bad=bad):
                old, entry[key] = entry[key], bad
                self.save_registry()
                with self.assertRaises(ValueError) as error:
                    self.read()
                self.assertNotIn("sealed", str(error.exception))
                self.assertIsNone(error.exception.__context__)
                entry[key] = old
        self.save_registry()
        for kw in (dict(zone="unknown-nowhere"), dict(audience="*"), dict(at="2027-01-11"),
                   dict(observed_at="2027-01-11"), dict(audience="../private")):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                self.read(**kw)

    def test_grant_or_source_switch_during_read_is_detected(self):
        entry = self.add()
        self.add("sealed-second", "second")
        grant = self.grant(entry)
        original = dated_work.snapshot
        for path in (grant, self.base / entry["root"] / "notes/brief.md", self.manifest):
            original_text = path.read_text()

            def change_during_read(root, *args, **kwargs):
                result = original(root, *args, **kwargs)
                if root.name == "sealed-second":
                    write(path, original_text + "# changed\n")
                return result

            with self.subTest(name=path.name), patch.object(dated_work, "snapshot", change_during_read):
                if path == self.manifest:
                    with self.assertRaises(ValueError):
                        self.read()
                else:
                    view = self.read()
                    self.assertTrue(view["partial"])
                    self.assertEqual([r["workspace"] for r in view["items"]], ["second"])
            write(path, original_text)

    def test_symlinks_and_grant_aliases_are_never_followed(self):
        self.add()
        entry = self.add("sealed-second", "other")
        grant = self.grant(entry, "other")
        root = self.base / entry["root"]
        for path in (grant, grant.parent, root, root / "notes", root / COMPANION, self.manifest):
            with self.subTest(path=path):
                moved = path.rename(path.with_name(path.name + "-moved"))
                path.symlink_to(moved)
                if path == self.manifest:
                    with self.assertRaises(ValueError):
                        self.read()
                else:
                    view = self.read()
                    self.assertTrue(view["partial"])
                    self.assertEqual([r["workspace"] for r in view["items"]], ["desk"])
                path.unlink()
                moved.rename(path)
        (self.base / "alias").hardlink_to(grant)
        self.assertTrue(self.read()["partial"])

    def test_colliding_public_aliases_cannot_replace_each_other(self):
        self.add()
        self.add("sealed-b", "desk")
        self.add("sealed-c", "different")
        result = self.read()
        self.assertTrue(result["partial"])
        self.assertEqual([r["workspace"] for r in result["items"]], ["different"])
        self.entries.reverse()
        self.save_registry()
        self.assertEqual(result, self.read())

    def test_event_only_change_invalidates_an_older_grant(self):
        """F7: an event-only change moves the revision an older grant pinned."""
        entry = self.add(folder=".")
        root = self.base / entry["root"]
        subprocess.run(["git", "init", "-q", str(root)], check=True, capture_output=True)
        granted = self.read()
        self.assertFalse(granted["partial"])
        self.assertTrue(granted["items"])
        store = TaskEventStore(root / "notes", "notes")
        store.append([new_event("notes", "A", "hold", "role:sealed-producer", reason="frozen")],
                     expected=store.head())
        stale = self.read()
        self.assertTrue(stale["partial"])
        self.assertEqual(stale["items"], [])
