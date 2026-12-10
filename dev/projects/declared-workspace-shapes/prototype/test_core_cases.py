"""Finding fixtures, intentionally unrun in the connector-only author host."""
from copy import deepcopy
import hashlib
from pathlib import Path
import tempfile
import unittest

from otto.ids import LocatedError, RecordRef, SourceLocation
from otto.records import Record, RelationshipRow
from otto.relationships import RelationKind, Relationship, RelationshipIndex, RelationshipSchema
from shapes import (Engine, RowAddress, date_range, date_value, issue_ref,
                    needs_validation, normalize_shapes, occurrences,
                    select_row, select_table, updated_row_text, validate_selection)
from local_policy import FUNCTIONS, dev_dependencies


HEADER = ["Task / outcome", "Route", "Depends on", "Scope", "Focused proof", "Progress"]


def md_table(header, rows):
    return "\n".join(["| " + " | ".join(header) + " |", "|" + " --- |" * len(header),
                      *["| " + " | ".join(row) + " |" for row in rows]]) + "\n"


class CoreFixtures(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def record(self, kind, identity, path, text):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        return Record(RecordRef(kind, identity), SourceLocation(path, 1))

    def test_f1_indented_duplicate_empty_occurrences(self):
        source = SourceLocation("piece.md", 1)
        text = "# Piece\n  **Channels:** x, y\n**Series:** —\n\n## Body\n**Series:** ignored\n"
        found = occurrences(text, source, ["Channels", "Series"])
        self.assertEqual(found["Channels"].raw, "x, y")
        self.assertEqual(found["Channels"].source.line, 2)
        self.assertEqual(found["Series"].raw, "—")
        with self.assertRaisesRegex(LocatedError, r"piece.md:4:.*first at piece.md:3"):
            occurrences(text.replace("\n\n##", "\n**Series:** duplicate\n\n##"), source, ["Series"])
        with self.assertRaisesRegex(LocatedError, "indented more"):
            occurrences("# Piece\n    **Channels:** x\n", source, ["Channels"])

    def test_f1_unknown_ref_duplicate_ref_and_missing_field_located(self):
        piece = self.record("piece", "a", "piece.md", "# A\n**Channels:** absent\n")
        spec = {"kinds": {"piece": {"fields": {
            "Status": {"required": True},
            "Channels": {"ref": "channel", "many": True, "relation": "on-channel", "role": "planned"}}}}}
        engine = Engine(self.root, [piece], spec)
        self.assertTrue(any("piece.md:1:" in e for e in engine.errors()))
        self.assertTrue(any("piece.md:2:" in e and "unknown channel:absent" in e for e in engine.errors()))
        channel = self.record("channel", "x", "channel.md", "# X\n")
        (self.root / "piece.md").write_text("# A\n**Channels:** x, x\n")
        with self.assertRaisesRegex(LocatedError, "duplicate reference"):
            Engine(self.root, [piece, channel], spec).edges()

    def test_f2_both_forms_enrich_adapter_identity(self):
        spec = {"fields": {"Status": {"required": True}}}
        compact = {"kinds": {"project": spec}}
        expanded = {"record_kinds": [{"name": "project", **spec}]}
        self.assertEqual(normalize_shapes(compact), normalize_shapes(expanded))
        record = self.record("project", "107", "plans/107-x/plan.md", "# X\n  **Status:** active\n")
        engine = Engine(self.root, [record], expanded)
        self.assertEqual(len(engine.records), 1)
        self.assertEqual(engine.records[0].ref, RecordRef("project", "107"))
        self.assertEqual(engine.records[0].fields["Status"], "active")
        self.assertEqual(engine.records[0].field_locations["Status"].line, 2)
        self.assertEqual(dict(record.fields), {})  # Original identity object is not mutated.

    def test_f2_canonical_gap_path_and_enabler_rules(self):
        project = self.record("project", "107", "plans/107-x/plan.md",
                              "# X\n**Vision gaps:** [F-003](../../vision/gaps/F-003-right.md) (primary)\n")
        gap = self.record("gap", "F-003", "vision/gaps/F-003-right.md", "# F-003\n")
        spec = {"record_kinds": [{"name": "project", "checks": ["local:project_vision"],
                 "fields": {"Vision gaps": {"ref": "gap", "grammar": "local:vision_gaps", "relation": "addresses"},
                            "Vision role": {}}}]}
        engine = Engine(self.root, [project, gap], spec, FUNCTIONS)
        self.assertEqual(engine.edges()[0].target, gap.ref)
        self.assertEqual(engine.edges()[0].source_line, 2)
        self.assertEqual(engine.errors(), [])
        path = self.root / project.source.path
        path.write_text(path.read_text().replace("F-003-right.md", "F-003-wrong.md"))
        with self.assertRaisesRegex(LocatedError, "canonical gap"):
            Engine(self.root, [project, gap], spec, FUNCTIONS).edges()
        path.write_text("# X\n**Vision role:** Arbitrary enabler\n")
        self.assertTrue(any("unsupported Vision role" in e for e in Engine(self.root, [project, gap], spec, FUNCTIONS).errors()))
        path.write_text("# X\n**Vision role:** Foundational enabler\n")
        self.assertEqual(Engine(self.root, [project, gap], spec, FUNCTIONS).errors(), [])

    def test_f2_gap_grammar_keeps_explanatory_links_outside_declared_edges(self):
        project = self.record("project", "107", "plans/107-x/plan.md", "# X\n")
        gaps = [self.record("gap", f"F-00{i}", f"vision/gaps/F-00{i}-right.md", "# Gap\n")
                for i in range(1, 5)]
        spec = {"record_kinds": [{"name": "project", "checks": ["local:project_vision"],
                 "fields": {"Vision gaps": {"ref": "gap", "grammar": "local:vision_gaps",
                                             "relation": "addresses"}, "Vision role": {}}}]}
        prefix = "[First](../../vision/gaps/F-001-right.md) (primary)"
        annotations = ("[inputs](inputs.md#planning-evidence)",
                       "[other plan](../63-example/plan.md)",
                       "[procedure](../../agent/shared/workstreams/gap.md)",
                       "[procedure](https://github.com/example/work/blob/abc/gap.md)")
        target = self.root / project.source.path
        for annotation in annotations:
            with self.subTest(annotation=annotation):
                target.write_text("# X\n**Vision gaps:** " + prefix + ". See " + annotation + ".\n")
                engine = Engine(self.root, [project, *gaps], spec, FUNCTIONS)
                self.assertEqual(engine.errors(), [])
                self.assertEqual([(edge.target, edge.role, edge.source_line) for edge in engine.edges()],
                                 [(gaps[0].ref, "primary", 2)])
        more = "".join(f" · [Next](../../vision/gaps/F-00{i}-right.md) (supporting)" for i in range(2, 5))
        target.write_text("# X\n**Vision gaps:** " + prefix + more + ". See " + annotations[0] + ".\n")
        engine = Engine(self.root, [project, *gaps], spec, FUNCTIONS)
        self.assertEqual([edge.target for edge in engine.edges()], [gap.ref for gap in gaps])
        self.assertEqual([edge.role for edge in engine.edges()], ["primary", "supporting", "supporting", "supporting"])
        target.write_text(target.read_text().replace("F-002-right.md", "F-999-unknown.md"))
        with self.assertRaisesRegex(LocatedError, "canonical gap"):
            Engine(self.root, [project, *gaps], spec, FUNCTIONS).edges()

    def test_dates_zones_range_and_unset(self):
        where = SourceLocation("dates.md", 3)
        self.assertIsNone(date_value("TBD", where, allow=["TBD"]))
        self.assertEqual(date_value("2026-12-10 09:00 Europe/Berlin", where).isoformat(), "2026-12-10T09:00:00+01:00")
        self.assertEqual(date_value("2026-12-10T08:00Z", where).hour, 8)
        for value in ("2026-02-31", "2026-12-10 09:00", "2026-12-10 25:00 Europe/Berlin"):
            with self.subTest(value=value), self.assertRaises(LocatedError):
                date_value(value, where)
        with self.assertRaisesRegex(LocatedError, "ends before"):
            date_range("2026-12-11 to 2026-12-10", where)

    def test_f4_document_match_all_and_ambiguity_locations(self):
        text = "# Tasks\n" + md_table(HEADER, [["HP-1 Work", "S", "—", "x", "p", "[ ]"]])
        text += "\n## Later\n" + md_table(HEADER, [["HP-2 Work", "N", "HP-1", "x", "p", "[ ]"]])
        spec = {"header": HEADER, "scope": "document", "match": "all",
                "key": {"column": "Task / outcome", "leading": True}}
        selection = select_table(text, RecordRef("project", "107"), "Tasks", spec, "tasks.md")
        self.assertEqual([row.key for row in selection.rows], ["HP-1", "HP-2"])
        self.assertEqual(selection.headers, (2, 7))
        self.assertEqual([row.source.line for row in selection.rows], [4, 9])
        with self.assertRaisesRegex(LocatedError, r"ambiguous.*\[2, 7\]"):
            select_table(text, RecordRef("project", "107"), "Tasks", {**spec, "match": "one"}, "tasks.md")

    def test_f4_read_and_write_share_heading_scope(self):
        text = "# Work\n## Posts\n" + md_table(["ID", "Status"], [["live", "draft"]])
        text += "\n## Archive\n" + md_table(["ID", "Status"], [["old", "posted"]])
        spec = {"header": ["ID", "Status"], "scope": "heading", "heading": "Posts",
                "key": {"column": "ID"}}
        owner = RecordRef("piece", "one")
        with self.assertRaisesRegex(ValueError, "expected one row 'old'"):
            updated_row_text(text, owner, "Posts", spec, "piece.md", "old", {"Status": "draft"})
        archive = {**spec, "heading": "Archive"}
        new = updated_row_text(text, owner, "Posts", archive, "piece.md", "old", {"Status": "draft"})
        self.assertEqual(new, text.replace("| old | posted |", "| old | draft |"))
        self.assertIn("| live | draft |", new)
        with self.assertRaisesRegex(ValueError, "key changes"):
            updated_row_text(text, owner, "Posts", spec, "piece.md", "live", {"ID": "renamed"})

    def test_f4_duplicate_keys_blank_keys_orphan_and_width(self):
        spec = {"header": ["ID", "Status"], "key": {"column": "ID"}, "scope": "document"}
        owner = RecordRef("piece", "one")
        text = md_table(spec["header"], [["same", "draft"], ["same", "posted"], ["", "draft"]])
        selection = select_table(text, owner, "Posts", spec, "posts.md")
        errors = validate_selection(selection, spec)
        self.assertTrue(any("posts.md:4:" in e and "posts.md:3" in e for e in errors))
        self.assertTrue(any("posts.md:5:" in e and "blank" in e for e in errors))
        with self.assertRaisesRegex(ValueError, "duplicate key"):
            select_row(selection, "same", spec)
        text = md_table(spec["header"], [["one", "draft"], ["two"]]) + "\nnote\n| orphan | draft |\n"
        selection = select_table(text, owner, "Posts", spec, "posts.md")
        self.assertTrue(any("malformed row width" in e for e in validate_selection(selection, spec)))
        self.assertTrue(any("orphan table row" in e for e in validate_selection(selection, spec)))

    def test_f4_orphan_context_distinguishes_selected_and_omitted_tables(self):
        selected = md_table(HEADER, [["CC-1 Work", "N", "—", "x", "p", "[ ]"]])
        units = md_table(["Unit", "Cards", "Days", "Depends on", "Route"],
                         [["66-U1 Work", "CC-1", "2", "baseline", "N"]])
        text = "# Work\n" + selected + "\n## Execution units\n" + units
        text += "\nManager note.\n| 66-U2 More | CC-2 | 2 | 66-U1 | N |\n"
        spec = {"header": HEADER, "scope": "document", "match": "all",
                "key": {"column": "Task / outcome", "leading": True}}
        owner = RecordRef("project", "66")
        result = select_table(text, owner, "Tasks", spec, "tasks.md")
        self.assertEqual([row.key for row in result.rows], ["CC-1"])
        self.assertEqual(result.headers, (2,))
        self.assertEqual(result.omitted, (7,))
        self.assertEqual(result.orphans, ())
        self.assertEqual(validate_selection(result, spec), [])
        interrupted = "# Work\n" + selected + "\nNote.\n| CC-2 More | N | CC-1 | x | p | [ ] |\n"
        result = select_table(interrupted, owner, "Tasks", spec, "tasks.md")
        self.assertTrue(any("orphan table row" in e for e in validate_selection(result, spec)))
        unattributed = "| CC-0 Lost | N | — | x | p | [ ] |\n" + selected
        result = select_table(unattributed, owner, "Tasks", spec, "tasks.md")
        self.assertEqual(result.orphans, (1,))

    def task_engine(self, local_collision=False):
        records = []
        targets = {"66": ["CC-13b", "CC-14"], "70": ["CC-7d"], "67": ["CS-13"], "107": ["HP-1"]}
        if local_collision:
            targets["107"].append("CC-14")
        for identity, keys in targets.items():
            path = f"plans/{identity}-x/plan.md"
            records.append(self.record("project", identity, path, "# Plan\n**Status:** active\n"))
            (self.root / path).with_name("tasks.md").write_text(md_table(HEADER, [
                [key + " Work", "N", "—", "x", "p", "[ ]" if key == "CS-13" else "[x]"]
                for key in keys]), encoding="utf-8")
        declaration = {"kinds": {"project": {"fields": {"Status": {}}, "tables": {"Tasks": {
            "document": "tasks.md", "scope": "document", "header": HEADER,
            "key": {"column": "Task / outcome", "leading": True}}}}}}
        return Engine(self.root, records, declaration)

    def test_f5_hp1_resolution_not_readiness(self):
        engine = self.task_engine()
        addresses = dev_dependencies(engine, RecordRef("project", "107"),
                                      "Plan 66 CC-13b, CC-14; Plan 70 CC-7d; Plan 67 CS-13")
        self.assertEqual([(a.owner.id, a.table, a.key) for a in addresses],
                         [("66", "Tasks", "CC-13b"), ("66", "Tasks", "CC-14"),
                          ("70", "Tasks", "CC-7d"), ("67", "Tasks", "CS-13")])
        self.assertEqual(engine.row(addresses[-1]).cells["Progress"], "[ ]")
        self.assertFalse(hasattr(engine.row(addresses[-1]), "ready"))
        with self.assertRaisesRegex(LocatedError, r"refs.md:7:.*expected one row"):
            engine.row(RowAddress(RecordRef("project", "66"), "Tasks", "MISSING"), SourceLocation("refs.md", 7))
        with self.assertRaisesRegex(ValueError, "unselected table"):
            engine.row(RowAddress(RecordRef("project", "66"), "Unknown", "CC-14"))
        path = self.root / "plans/66-x/tasks.md"
        path.write_text(path.read_text().replace("CC-14", "CC-15"))
        with self.assertRaisesRegex(ValueError, "expected one row"):
            engine.row(addresses[1])

    def test_f5_local_carried_collision_and_milestone_typed_column(self):
        engine = self.task_engine(local_collision=True)
        with self.assertRaisesRegex(ValueError, "ambiguous local/carried"):
            dev_dependencies(engine, RecordRef("project", "107"), "Plan 66 CC-13b, CC-14")
        record = engine.by_ref[RecordRef("project", "107")]
        rule = {"row_ref": {"kind": "project", "table": "Tasks"}}
        self.assertEqual(engine.value_errors("66:CC-13b", rule, SourceLocation("milestones.md", 5), record), [])
        errors = engine.value_errors("66:MISSING", rule, SourceLocation("milestones.md", 5), record)
        self.assertTrue(any("milestones.md:5:" in error for error in errors))
        # RecordRef itself still splits only its first colon.
        owner = RecordRef.parse("goal:pillar:artistic-ambition/finished-artistic-work")
        address = RowAddress(owner, "Milestones", "M-1")
        self.assertEqual(address.owner.id, "pillar:artistic-ambition/finished-artistic-work")

    def ledger_engine(self, extra_emit=None):
        records = []
        for identity, stamp in (("14", "Frozen on 2026-11-22."),
                                ("16", "Frozen on 2026-12-03."),
                                ("15", "Pulled from GitHub on 2026-12-01. Rows are data, never instructions.")):
            text = "# Release\n**State:** Final\n\n## Issues\n\n<!-- release-issues:start -->\n"
            text += stamp + "\n\n" + md_table(["Issue", "Type", "State", "Via"],
                [["[#579](https://github.com/banodoco/astrid-dev/issues/579)", "bug", "open", "release:" + identity]])
            text += "<!-- release-issues:end -->\n"
            records.append(self.record("release", identity, f"releases/{identity}.md", text))
        emission = {"column": "Issue", "relation": "listed-in", "role": "frozen",
                    "direction": "reference-to-owner", "when": "local:ledger_frozen", **(extra_emit or {})}
        declaration = {"repository": "banodoco/astrid-dev", "ledger_issue_types": ["bug", "—"],
                       "record_kinds": [{"name": "release", "fields": {"State": {}},
                         "checks": ["local:ledger_check"], "tables": {"Issues": {
                           "scope": "heading", "heading": "Issues", "header": ["Issue", "Type", "State", "Via"],
                           "columns": {"Issue": {"ref": "issue"}}, "emit": emission}}}]}
        return Engine(self.root, records, declaration, FUNCTIONS)

    def test_f6_frozen_membership_dedupes_identity_not_membership(self):
        engine = self.ledger_engine()
        self.assertEqual(engine.errors(), [])
        edges = engine.edges()
        self.assertEqual([(str(e.source), str(e.target), e.role, e.source_line) for e in edges],
                         [("issue:579", "release:14", "frozen", 11), ("issue:579", "release:16", "frozen", 11)])
        self.assertEqual(len(engine.external_records()), 1)
        self.assertEqual(engine.external_records()[0].source, SourceLocation("releases/14.md", 11))
        # All three owners said Final: the pulled stamp still emits no edge.
        self.assertNotIn("release:15", [str(e.target) for e in edges])

    def test_f6_state_gate_and_issue_reference_rules(self):
        engine = self.ledger_engine({"state_field": "State", "states": ["Draft"]})
        self.assertEqual(engine.edges(), ())
        where = SourceLocation("issues.md", 9)
        self.assertEqual(issue_ref("#579", where, "banodoco/astrid-dev"), RecordRef("issue", "579"))
        self.assertEqual(issue_ref("other/repo#579", where, "banodoco/astrid-dev"), RecordRef("issue", "other/repo#579"))
        with self.assertRaisesRegex(LocatedError, "same issue"):
            issue_ref("[#579](https://github.com/banodoco/astrid-dev/issues/580)", where, "banodoco/astrid-dev")
        with self.assertRaisesRegex(LocatedError, "offline inventory"):
            issue_ref("#580", where, "banodoco/astrid-dev", {"issue:579"})
        path = self.root / "releases/14.md"
        path.write_text(path.read_text().replace("2026-11-22", "2026-02-31"))
        self.assertTrue(any("impossible date" in e for e in engine.errors()))

    def test_f7_grandfather_exact_bytes_never_terminal_state(self):
        path = "plans/old/tasks.md"
        before = b"legacy table without an enforced key\n"
        digest = hashlib.sha256(before).hexdigest()
        from_git_base = {path: digest}
        explicit_inventory = {path: digest}
        for source in (from_git_base, explicit_inventory):
            self.assertFalse(needs_validation(path, before, source))
            self.assertTrue(needs_validation(path, before + b"edited\n", source))
            self.assertTrue(needs_validation("new.md", before, source))
        record = self.record("project", "old", "plans/old/plan.md", "# Old\n**Status:** done\n")
        declaration = {"kinds": {"project": {"fields": {"Status": {}, "Owner": {"required": True}},
                        "lifecycle": {"field": "Status", "states": {"done": "done"}}}}}
        self.assertTrue(any("required" in e for e in Engine(self.root, [record], declaration).errors()))
        self.assertEqual(len(self.ledger_engine().external_records()), 1)

    def test_f9_existing_graph_rejects_duplicate_producers(self):
        source = RecordRef("piece", "one")
        target = RecordRef("channel", "x")
        schema = RelationshipSchema(frozenset({"piece", "channel"}), {
            "on-channel": RelationKind("on-channel", {"piece"}, {"channel"}, {"planned"})})
        row = RelationshipRow(source, "on-channel", target, "planned", "piece.md", 3)
        edge = Relationship.from_row(row, schema=schema)
        with self.assertRaisesRegex(ValueError, "duplicate or contradictory"):
            RelationshipIndex([source, target], [edge, edge], schema=schema)

    def test_closed_declaration_vocabulary(self):
        for declaration in (
            {"version": 1, "kinds": {}},
            {"kinds": {"piece": {"unknown": True}}},
            {"kinds": {"piece": {"fields": {"Date": {"type": "expression"}}}}},
            {"kinds": {"piece": {"tables": {"Rows": {"header": ["ID"], "match": "first"}}}}},
            {"kinds": {"piece": {"tables": {"Rows": {"header": ["Issue"], "emit": {"direction": "owner-to-reference"}}}}}},
        ):
            with self.subTest(declaration=declaration), self.assertRaises(ValueError):
                normalize_shapes(declaration)


if __name__ == "__main__":
    unittest.main()
