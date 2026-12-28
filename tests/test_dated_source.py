"""Contract checks for the opt-in dated-work source reader."""
from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from otto.dated_source import TIMES, actor, instant, parse_date, read_sources
from otto.task_events import TaskEventStore, new_event


EXAMPLE = Path(__file__).resolve().parents[1] / "examples/dated-work"
BRIEF = "documents/brief.md"
ASKS = "documents/commitments.toml"
TASKS = "projects/launch/tasks.md"
PLAN = "projects/launch/commitments.toml"
CHOICE = "studio::document:brief::A"
PROJECT = "studio::project:launch::"


def text(path):
    return (EXAMPLE / path).read_bytes().decode("utf-8")


class PublicExample(unittest.TestCase):
    def test_exact_example_references_dependencies_and_clocks(self):
        expected = json.loads(text("expected.json"))
        bundle = read_sources(EXAMPLE)
        self.assertEqual(bundle, read_sources(EXAMPLE, list(reversed(expected["sources"]))))
        self.assertEqual(bundle["workspace"], expected["workspace"])
        self.assertEqual(set(bundle["files"]), {"otto.toml", BRIEF, ASKS, TASKS, PLAN})
        self.assertEqual(set(bundle["order"]), set(expected["refs"].values()))
        self.assertEqual(list(bundle["nodes"]), sorted(bundle["order"]))
        timeline, undated = [], []
        for ref, node in bundle["nodes"].items():
            label = node["id"]
            self.assertEqual(ref, expected["refs"][label])
            self.assertEqual(node["ref"], ref)
            self.assertEqual(node["intent"], "proposed")
            self.assertEqual(node["requires"], sorted(
                expected["refs"][key] for key in expected["expanded_requires"][label]))
            for parent in node["requires"]:
                self.assertLess(bundle["order"].index(parent), bundle["order"].index(ref))
            if not set(TIMES).intersection(node):
                undated.append(label)
            timeline.extend([label, k, node[k]] for k in TIMES if k in node)
        self.assertEqual(sorted(timeline, key=lambda x: x[2]), expected["timeline"])
        self.assertEqual(undated, expected["undated"])
        self.assertEqual(bundle["events"], [])
        nodes = bundle["nodes"]
        self.assertEqual(nodes[CHOICE]["action"], "input")
        self.assertEqual(nodes[PROJECT + "D"]["action"], "review")
        self.assertEqual(nodes[PROJECT + "V"]["needs"], [])
        self.assertTrue(nodes[PROJECT + "V"]["source_held"])
        self.assertFalse(nodes[PROJECT + "V"]["checked"])
        self.assertIsNone(nodes[PROJECT + "B"]["line"])
        self.assertRegex(bundle["revision"], "^[a-f0-9]{64}$")
        json.dumps(bundle)

    def test_selected_inputs_and_projected_bytes_are_bound_to_revision(self):
        bundle = read_sources(EXAMPLE, [ASKS])
        self.assertEqual(bundle["order"], [CHOICE])
        self.assertNotEqual(bundle["revision"], read_sources(EXAMPLE)["revision"])
        crlf = text(BRIEF).replace("\n", "\r\n")
        preview = read_sources(EXAMPLE, [ASKS], overrides={BRIEF: crlf})
        self.assertEqual(preview["files"][BRIEF], crlf)
        self.assertNotEqual(preview["revision"], bundle["revision"])
        self.assertEqual(preview["nodes"], bundle["nodes"])
        self.assertEqual(bundle, read_sources(EXAMPLE, [ASKS]))
        with self.assertRaisesRegex(ValueError, "unknown local prerequisite"):
            read_sources(EXAMPLE, [PLAN])
        for invalid in ({TASKS: ""}, {"otto.toml": ""}, {BRIEF: 1}, {"missing.md": ""}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                read_sources(EXAMPLE, [ASKS], overrides=invalid)

    def test_subject_binds_row_content_except_position_or_progress(self):
        def row(table):
            return read_sources(EXAMPLE, overrides={TASKS: table})["nodes"][PROJECT + "V"]

        table = text(TASKS)
        original = row(table)
        updated = row("\n" + table.replace("[ ] Held for A", "[x] [proof](inputs.md)"))
        self.assertEqual(original["line"] + 1, updated["line"])
        self.assertEqual(original["source_subject"], updated["source_subject"])
        self.assertTrue(updated["checked"])
        self.assertFalse(updated["source_held"])
        self.assertFalse(updated["ambiguous"])
        self.assertEqual(updated["route"], "N")
        self.assertEqual(updated["summary"], "Draft the poster")
        for old in ("Draft the poster", "Use the opening", "Link a poster", " N "):
            self.assertNotEqual(original["source_subject"],
                                row(table.replace(old, "Revised"))["source_subject"])

    def test_prose_wait_missing_proof_and_negative_evidence_never_clear(self):
        for progress in ("done", "[x]", "[x] [HOLD](proof.md)", "[x] Rejected [x](a.md)",
                         "[x] cancelled [details](b.md)", "[x] Superseded by another draft",
                         "[x] ![image](e.png)", "[x] `[example](a)`", "[x] [evidence]( )"):
            with self.subTest(progress=progress):
                table = text(TASKS).replace("[ ] Held for A", progress)
                node = read_sources(EXAMPLE, overrides={TASKS: table})["nodes"][PROJECT + "V"]
                self.assertTrue(node["ambiguous"])
        table = text(TASKS).replace("V, C", "V, C, after editorial clearance")
        result = read_sources(EXAMPLE, overrides={TASKS: table})["nodes"][PROJECT + "D"]
        self.assertTrue(result["ambiguous"])
        self.assertEqual(result["needs"], [PROJECT + key for key in "BCV"])

    def test_legacy_task_syntax_and_canonical_gates(self):
        table = text(TASKS).replace("Task / outcome", "Unit").replace(
            "V Draft", "**V** Draft").replace("C Draft", "`C` Draft")
        result = read_sources(EXAMPLE, overrides={TASKS: table})
        self.assertEqual(result["nodes"][PROJECT + "C"]["summary"], "Draft the invitation")
        for changed in (table.replace("V, C", "V, X"), table.replace("V, C", "V, B"),
                        table.replace("Depends on", "Prerequisites"),
                        table.replace("Depends on", "Route"),
                        table.replace(" N | V, C |", " N |"),
                        table.replace("**V** Draft", "**C** Draft"),
                        table.replace("| **V**", "\n| **V**")):
            with self.subTest(table=changed), self.assertRaises(ValueError):
                read_sources(EXAMPLE, overrides={TASKS: changed})
        with self.assertRaisesRegex(ValueError, "incomplete task inventory"):
            read_sources(EXAMPLE, overrides={PLAN: text(PLAN).rsplit("[[item]]", 1)[0]})

    def test_detached_rows_cannot_disappear_from_an_otherwise_complete_inventory(self):
        table = text(TASKS)
        orphan = "| X Extra check | N | V | Poster | Link a proof | [ ] |\n"
        notes = "\n| Key | Detail |\n| --- | --- |\n| note | Later |\n\n| note | More |\n"
        for broken in (orphan + "\n" + table, table + "\n" + orphan,
                       table + "Intervening prose\n" + orphan, table + notes + "## More\n" + orphan):
            with self.subTest(table=broken), self.assertRaisesRegex(ValueError, "orphan table row"):
                read_sources(EXAMPLE, overrides={TASKS: broken})
        # A non-task table keeps its own continuations. Fenced rows are examples.
        extra = notes + "\n## Notes\n~~~\n" + orphan + "~~~\nUse one | or the other.\n"
        selected = read_sources(EXAMPLE, overrides={TASKS: table + extra})
        self.assertEqual(selected["nodes"], read_sources(EXAMPLE)["nodes"])

    def test_live_section_matches_and_content_boundaries(self):
        def request(body):
            return read_sources(EXAMPLE, [ASKS], overrides={BRIEF: body})["nodes"][CHOICE]

        example = "~~~\n## Choose the opening\n~~~\n"
        source = "## Choose the opening\nFirst\n### Detail\nChoice\n## Other\nOutside\n"
        initial = request(source)
        moved = request(example + source.replace("Outside", "Different"))
        self.assertEqual(moved["line"], 4)
        self.assertEqual(initial["source_subject"], moved["source_subject"])
        self.assertNotEqual(initial["source_subject"],
                            request(source.replace("Choice", "New choice"))["source_subject"])
        for bad in (example, source + source, "## Other\n", "<!--\n" + source + "-->\n"):
            with self.subTest(body=bad), self.assertRaisesRegex(ValueError, "section"):
                request(bad)

    def test_schema_aliases_intent_and_field_validation(self):
        original = text(ASKS)
        for old, new in (("otto.commitments.v1", "otto.commitments.v2"), ("studio", "other"),
                         ("document:brief", "a::b"), ("document:brief", "document:../notes"),
                         ('id = "A"', 'id = "A--1"'), ("proposed", "done"),
                         ('kind = "request"', 'kind = "other"'),
                         ("input", "execute"), ("follow_up", "accountable"),
                         ('"2027-01-11T10:00:00Z"', "2027-01-11T10:00:00Z"),
                         ("documents/brief.md", "projects/launch/tasks.md")):
            with self.subTest(old=old), self.assertRaises(ValueError):
                read_sources(EXAMPLE, [ASKS], overrides={ASKS: original.replace(old, new)})
        for extra in ('plan_day = "2027-01-11T14:00:00Z"', 'subject = ""', 'hold = " "',
                      'needs = ["A", "A"]', 'needs = ["studio::document:x::?"]',
                      'holder = "person:studio"', 'generation = 2',
                      'holder = "agent:studio"\ngeneration = true',
                      'holder = "agent:studio"\ngeneration = 0', 'needs = "X"',
                      'members = ["B"]', 'assignee = "agent:second"'):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                read_sources(EXAMPLE, [ASKS], overrides={ASKS: original + "\n" + extra})
        for field in ("assignee", "follow_up"):
            value = "\n".join(s for s in original.splitlines() if not s.startswith(field))
            value = value.replace("proposed", "confirmed")
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "accountable"):
                read_sources(EXAMPLE, [ASKS], overrides={ASKS: value})
        with self.assertRaises(ValueError):
            read_sources(EXAMPLE, overrides={PLAN: text(PLAN).replace("project:launch", "project:other")})


class GraphAndClock(unittest.TestCase):
    def test_strict_dates_offsets_and_actor_forms(self):
        for value in ("person:owner", "agent:design", "role:lead-one"):
            self.assertEqual(actor(value), value)
        for value in ("owner", "role:Lead", "actor:owner", "agent:..", "role:x//a", [], 3):
            with self.subTest(value=value), self.assertRaises(ValueError):
                actor(value)
        self.assertEqual(parse_date("2028-02-29"), date(2028, 2, 29))
        self.assertEqual(instant("2027-01-11T00:01Z"),
                         datetime(2027, 1, 11, 0, 1, tzinfo=timezone.utc))
        at = instant("2027-01-11T00:01:02.004111-05:30")
        self.assertEqual(at.microsecond, 4111)
        self.assertEqual(at.utcoffset(), timedelta(hours=-5, minutes=-30))
        for bad in ("2027-02-29", "20271101", date(2027, 1, 1), "2027-01-11T10:00",
                    "2027-01-11T10:00:00+00:60", "2027-01-11T10:00-00:00",
                    "2027-01-11T10:00+24:00", "2027-01-11T10:00+01:10:01",
                    "2027-01-11T10:00:01.1234567Z", "0001-01-01T10:00+14:00"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_date(bad)

    def test_nested_blocks_propagate_only_entry_gates_not_targets_or_siblings(self):
        outer = '''
[[item]]
id = "all"
kind = "block"
summary = "Package"
needs = ["outside::document:brief::A"]
members = ["B"]
not_before = "2027-01-10"
target = "2027-01-15"
hold = "wait for permit"
'''
        plan = text(PLAN).replace('id = "B"', 'id = "B"\nnot_before = "2027-01-11"') + outer
        bundle = read_sources(EXAMPLE, overrides={PLAN: plan, ASKS: 'zone="UTC"\n'+text(ASKS)})
        external = "outside::document:brief::A"
        self.assertNotIn(external, bundle["nodes"])
        self.assertNotIn(external, bundle["order"])
        for name in ("V", "C"):
            node = bundle["nodes"][PROJECT + name]
            self.assertEqual(node["source_zone"], "UTC")
            self.assertEqual(node["requires"], sorted([CHOICE, external]))
            self.assertEqual(node["inherited_holds"], ["wait for permit"])
            self.assertEqual(node["starts"], ["2027-01-10", "2027-01-11"])
            self.assertTrue(node["target"].startswith("2027-01-11T"))
        self.assertEqual(bundle["nodes"][PROJECT + "E"]["requires"], [PROJECT + "C"])

    def test_cycle_created_only_on_block_expansion(self):
        # Acyclic before expansion: B joins C and V and requires E, which needs C.
        # Expansion makes C depend on E, and E still depends on C.
        plan = text(PLAN).replace('needs = ["' + CHOICE + '"]', 'needs = ["E"]')
        for bad in (plan, text(PLAN).replace('id = "V"', 'id = "V"\nneeds = ["B"]')):
            with self.assertRaisesRegex(ValueError, "dependency cycle"):
                read_sources(EXAMPLE, overrides={PLAN: bad})
        for members in ("[]", '["V","V"]', '["other::document:b::X"]'):
            bad = text(PLAN).replace('["V", "C"]', members)
            with self.assertRaises(ValueError):
                read_sources(EXAMPLE, overrides={PLAN: bad})

    def test_inherited_bounds_civil_end_of_day_and_repeated_hour(self):
        def read(start, end, zone=None):
            plan = text(PLAN).replace('id = "B"', f'id = "B"\nnot_before="{start}"')
            plan = plan.replace('id = "V"', f'id = "V"\ndeadline="{end}"')
            if zone:
                plan = f'zone="{zone}"\n' + plan
            return read_sources(EXAMPLE, overrides={PLAN: plan})["nodes"][PROJECT + "V"]

        for case in json.loads(text("migration-cases.json")):
            if "valid" not in case:
                continue
            with self.subTest(case=case["case"]):
                if case["valid"]:
                    self.assertEqual(read(case["not_before"], case["deadline"])["starts"],
                                     [case["not_before"]])
                else:
                    with self.assertRaisesRegex(ValueError, "start after deadline"):
                        read(case["not_before"], case["deadline"])
        boundary = "2027-01-10T10:00:00Z"
        self.assertIsNone(read(boundary, "2027-01-10")["source_zone"])
        read("2027-01-10T09:59:59.999999Z", "2027-01-10", "Pacific/Kiritimati")
        read("2027-01-11", boundary, "Pacific/Kiritimati")
        for start, end in ((boundary, "2027-01-10"), ("2027-01-12", boundary),
                           ("2027-01-12", "2027-01-11")):
            with self.assertRaisesRegex(ValueError, "start after deadline"):
                read(start, end, "Pacific/Kiritimati")
        for zone in ("Mars/Studio", "Europe/London"):
            with self.assertRaises(ValueError):
                read_sources(EXAMPLE, overrides={
                    PLAN: 'zone="UTC"\n' + text(PLAN), ASKS: f'zone="{zone}"\n' + text(ASKS)})


class SourceBoundaries(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.parent = Path(folder.name)
        self.root = self.parent / "root"
        self.root.mkdir()
        (self.root / "otto.toml").write_text('[workspace]\nname="studio"\n')
        (self.root / "documents").mkdir()
        for source in (BRIEF, ASKS):
            (self.root / source).write_bytes(text(source).replace("\n", "\r\n").encode())

    def test_new_workspace_invalidates_previously_selected_source(self):
        granted = read_sources(self.root, [ASKS])
        marker = self.root / "documents/otto.toml"
        marker.write_text('[workspace]\nname="child"\n')
        # All original bytes still match. A previous grant cannot cross a
        # newly established boundary, even with exact previous overrides.
        for path, content in granted["files"].items():
            self.assertEqual((self.root / path).read_bytes(), content.encode())
        for overrides in (None, {BRIEF: granted["files"][BRIEF]}):
            with self.assertRaisesRegex(ValueError, "nested workspace"):
                read_sources(self.root, [ASKS], overrides=overrides)
        with self.assertRaisesRegex(ValueError, "no dated work"):
            read_sources(self.root)

    def test_discovery_skips_entire_child_and_rejects_untrusted_markers(self):
        original = read_sources(self.root)
        nested = self.root / "outer/child"
        nested.mkdir(parents=True)
        path = nested / "commitments.toml"
        path.write_text(text(ASKS).replace(BRIEF, "outer/child/brief.md")
                        .replace("document:brief", "document:other"))
        (nested / "brief.md").write_text(text(BRIEF))
        child = "outer/child/commitments.toml"
        self.assertEqual(len(read_sources(self.root)["nodes"]), 2)
        marker = nested.parent / "otto.toml"
        for shape in ("same-name", "invalid", "symlink", "dangling", "directory", "fifo"):
            if shape == "directory":
                marker.mkdir()
            elif shape == "fifo":
                os.mkfifo(marker)
            elif shape in ("symlink", "dangling"):
                marker.symlink_to(self.root / ("otto.toml" if shape == "symlink" else "missing"))
            else:
                marker.write_text('[workspace]\nname="studio"\n' if shape == "same-name" else "!")
            with self.subTest(shape=shape):
                self.assertEqual(read_sources(self.root), original)
                self.assertEqual(read_sources(self.root, [ASKS]), original)
                with self.assertRaisesRegex(ValueError, "nested workspace"):
                    read_sources(self.root, [child])
            if shape == "directory":
                marker.rmdir()
            else:
                marker.unlink()

    def test_child_boundary_appearing_during_a_file_open_is_refused(self):
        real_open = os.open
        marker = self.root / "documents/otto.toml"
        for target in ("commitments.toml", "brief.md"):
            def open_after_marker(path, flags, *args, **kwargs):
                if path == target:
                    marker.symlink_to(self.parent / "missing")
                return real_open(path, flags, *args, **kwargs)

            with self.subTest(target=target), patch("otto.dated_source.os.open", open_after_marker):
                with self.assertRaisesRegex(ValueError, "nested workspace"):
                    read_sources(self.root, [ASKS])
            marker.unlink()

    def test_discovery_ignores_dependencies_hidden_dirs_and_links_without_loading_code(self):
        for directory in ("vendor", "node_modules", ".draft", "__pycache__", "build"):
            path = self.root / directory
            path.mkdir()
            (path / "commitments.toml").write_text("invalid")
        (self.root / "linked").symlink_to(self.root / "documents", target_is_directory=True)
        (self.root / "otto.py").write_text('raise RuntimeError("must never execute")\n')
        bundle = read_sources(self.root, [])
        self.assertEqual(set(bundle["files"]), {"otto.toml", ASKS, BRIEF})
        self.assertIn("\r\n", bundle["files"][BRIEF])
        self.assertEqual(bundle, read_sources(self.root, [ASKS]))
        before = bundle["revision"]
        (self.root / "otto.toml").write_text('[workspace]\nname="studio"\n# context\n')
        self.assertNotEqual(before, read_sources(self.root)["revision"])
        (self.root / "otto.toml").write_text('[workspace]\nname="bad name"\n')
        with self.assertRaisesRegex(ValueError, "workspace name"):
            read_sources(self.root)

    def test_refuse_unsafe_unknown_duplicate_and_empty_selection(self):
        for paths in (["../" + ASKS], ["./" + ASKS], [str(self.root / ASKS)],
                      [".hidden/commitments.toml"], ["documents//commitments.toml"],
                      ["documents/../" + ASKS], ["documents\\commitments.toml"], [BRIEF],
                      ["linked/commitments.toml"], [ASKS, ASKS], ASKS, [None], [1]):
            with self.subTest(paths=paths), self.assertRaises(ValueError):
                read_sources(self.root, paths)
        for replacement in ("../brief.md", "./documents/brief.md", "records/brief.md", "a.txt"):
            with self.assertRaises(ValueError):
                read_sources(self.root, overrides={ASKS: text(ASKS).replace(BRIEF, replacement)})
        (self.root / ASKS).unlink()
        with self.assertRaisesRegex(ValueError, "no dated work"):
            read_sources(self.root)
        with self.assertRaises(ValueError):
            read_sources(self.root, [ASKS], overrides={ASKS: text(ASKS)})

    def test_no_intermediate_or_leaf_symlink_hardlink_or_fifo(self):
        alias = self.parent / "alias"
        alias.symlink_to(self.parent, target_is_directory=True)
        with self.assertRaises(ValueError):
            read_sources(alias / "root")
        (self.root / "alias").symlink_to(self.root / "documents", target_is_directory=True)
        with self.assertRaises(ValueError):
            read_sources(self.root, ["alias/commitments.toml"])
        for name in ("otto.toml", BRIEF, ASKS):
            path = self.root / name
            other = path.rename(self.parent / path.name)
            path.symlink_to(other)
            with self.subTest(name=name), self.assertRaises(ValueError):
                read_sources(self.root)
            path.unlink()
            path.hardlink_to(other)
            with self.assertRaises(ValueError):
                read_sources(self.root)
            path.unlink()
            os.mkfifo(path)
            with self.assertRaises(ValueError):
                read_sources(self.root)
            path.unlink()
            other.rename(path)

    def test_replacement_during_open_is_refused(self):
        original = os.open

        def swap(path, flags, *args, **kwargs):
            if path == "brief.md":
                newer = self.parent / "revision.md"
                newer.write_text(text(BRIEF))
                newer.replace(self.root / BRIEF)
            return original(path, flags, *args, **kwargs)

        with patch("otto.dated_source.os.open", side_effect=swap):
            with self.assertRaisesRegex(ValueError, "replaced during read"):
                read_sources(self.root, [ASKS])


class EventRecords(unittest.TestCase):
    EVENT = dict(id="decision-1", item="A", actor="person:owner", kind="accept",
                 at="2027-01-11T09:30:01Z", recorded_at="2027-01-11T10:31:00+01:00",
                 subject="a"*64, evidence="Choice on revision 1", holder="person:owner",
                 generation=1)

    @staticmethod
    def encoded(fields):
        return "\n[[event]]\n" + "".join(f"{k} = {json.dumps(v)}\n" for k, v in fields.items())

    def test_local_event_shape_and_order_retained(self):
        raw = self.encoded(self.EVENT)
        reopen = dict(self.EVENT, id="retry-2", kind="reopen", actor="role:producer")
        bundle = read_sources(EXAMPLE, overrides={ASKS: text(ASKS) + raw + self.encoded(reopen)})
        self.assertEqual(bundle["events"], [dict(self.EVENT, ref=CHOICE), dict(reopen, ref=CHOICE)])
        with self.assertRaisesRegex(ValueError, "duplicate event ID"):
            read_sources(EXAMPLE, overrides={
                ASKS: text(ASKS) + raw,
                PLAN: text(PLAN) + self.encoded(dict(self.EVENT, item="D"))})
        for item in ("B", "A", CHOICE):
            with self.subTest(item=item), self.assertRaises(ValueError):
                read_sources(EXAMPLE, overrides={
                    PLAN: text(PLAN) + self.encoded(dict(self.EVENT, item=item))})

    def test_invalid_or_partial_events_are_not_silently_discarded(self):
        invalid = [{k: v for k, v in self.EVENT.items() if k != field} for field in self.EVENT]
        for extra in ({"extra": "value"}, {"holder": "owner"}, {"generation": False},
                      {"generation": -1}, {"actor": "unknown"}, {"kind": "dispatch"},
                      {"kind": "acknowledge"}, {"offer": "offer-1"}, {"id": "../"},
                      {"subject": "current"}, {"subject": "A"*64}, {"at": "2027-01-11"},
                      {"recorded_at": "2027-01-11T09:30:00Z"}, {"evidence": " "}):
            invalid.append(dict(self.EVENT, **extra))
        for fields in invalid:
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                read_sources(EXAMPLE, overrides={ASKS: text(ASKS) + self.encoded(fields)})


class EventRefRevision(unittest.TestCase):
    """F7: the observation revision binds the authoritative task-event ref OIDs.

    An event-only hold or tick writes nothing to the selected files, so the
    revision must also carry the exact ``refs/otto/tasks/<plan>`` commits.
    """

    MERGED = "[x] [MERGED](https://github.com/o/r/pull/1)"

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "studio"
        shutil.copytree(EXAMPLE, self.root)
        self.paths = [ASKS, PLAN]
        subprocess.run(["git", "init", "-q", str(self.root)], check=True, capture_output=True)

    def append(self, task_id, kind, **fields):
        store = TaskEventStore(self.root / "projects/launch", "launch")
        store.append([new_event("launch", task_id, kind, "agent:design-1", **fields)],
                     expected=store.head())
        return store.head()

    def test_absent_ref_is_bound_deterministically(self):
        self.assertEqual(read_sources(self.root, self.paths)["refs"],
                         {"documents/brief.md": "absent", "projects/launch/tasks.md": "absent"})
        self.assertEqual(read_sources(self.root, self.paths),
                         read_sources(self.root, self.paths))

    def test_hold_or_tick_moves_the_revision_without_touching_a_file(self):
        before = read_sources(self.root, self.paths)
        oid = self.append("V", "hold", reason="awaiting legal clearance")
        held = read_sources(self.root, self.paths)
        self.assertEqual(held["files"], before["files"])
        self.assertEqual(held["refs"]["projects/launch/tasks.md"], oid)
        self.assertNotEqual(held["revision"], before["revision"])
        self.append("C", "tick", meta={"status": self.MERGED})
        self.assertNotEqual(read_sources(self.root, self.paths)["revision"], held["revision"])

    def test_a_ref_that_moves_between_capture_and_digest_is_refused(self):
        """R2-6: never stamp OID-A nodes with OID-B's revision.

        The reader captures each ref OID once and folds exactly that commit. A
        concurrent hold landing between the capture and the digest is refused, so
        the two can never describe different commits.
        """
        from otto import dated_source
        first = self.append("V", "hold", reason="awaiting legal clearance")
        real = dated_source._event_refs
        windows = []

        def observing(scopes):
            refs = real(scopes)
            windows.append(dict(refs))
            if len(windows) == 1:
                self.append("C", "tick", meta={"status": self.MERGED})  # concurrent move
            return refs

        with patch("otto.dated_source._event_refs", side_effect=observing):
            with self.assertRaisesRegex(ValueError, "moved"):
                read_sources(self.root, self.paths)
        self.assertEqual(windows[0]["projects/launch/tasks.md"], first)
        self.assertNotEqual(windows[0], windows[1])
        # The move is the only change: the refused read left the two OIDs distinct.
        self.assertEqual(read_sources(self.root, self.paths)["refs"]
                         ["projects/launch/tasks.md"], windows[1]["projects/launch/tasks.md"])

    def test_the_fold_reads_the_captured_commit_not_the_live_ref(self):
        """The nodes come from ``git show <oid>:events.jsonl``, never a re-lookup."""
        oid = self.append("V", "hold", reason="awaiting legal clearance")
        reads, real_read = [], TaskEventStore.read

        def record(self, at=None):
            reads.append(at)
            return real_read(self, at)

        with patch.object(TaskEventStore, "read", record):
            bundle = read_sources(self.root, self.paths)
        self.assertEqual(bundle["refs"]["projects/launch/tasks.md"], oid)
        self.assertEqual(reads, [oid])
        self.assertTrue(bundle["nodes"][PROJECT + "V"]["event_held"])
        # A ref that advances after the read is a different observation, and the
        # fold never borrows its events: the captured OID's nodes stand.
        self.append("C", "tick", meta={"status": self.MERGED})
        self.assertTrue(read_sources(self.root, self.paths)["nodes"][PROJECT + "V"]["event_held"])
        self.assertFalse(read_sources(self.root, self.paths)["nodes"][PROJECT + "C"]["event_held"])
