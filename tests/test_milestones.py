"""DS-7: declared milestone tables, frozen-clock readiness, shared axis."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from otto.ids import LocatedError, RecordRef, SourceLocation
from otto.packs.delivery.milestones import MilestoneTable, assess_milestones, milestone_view, read_milestones
from otto.core.records import Record
from otto.records import RecordBatch

HEADER = ("Milestone", "Outcome", "Type", "State", "Due", "Prerequisites", "Evidence")
CATEGORIES = {
    "planned": "waiting",
    "active": "active",
    "stuck": "blocked",
    "complete": "done",
    "dropped": "cancelled",
}
TYPES = ("start", "delivery", "review", "approval", "publication", "deadline")


def table(**overrides):
    values = dict(name="milestones", owner_kind="project", header=HEADER,
                  categories=CATEGORIES, types=TYPES, unset="TBD")
    values.update(overrides)
    return MilestoneTable(**values)


def row(key, outcome="Outcome", kind="delivery", state="planned",
        due="2026-12-10", prerequisites="", evidence=""):
    return f"| {key} | {outcome} | {kind} | {state} | {due} | {prerequisites} | {evidence} |"


def document(*rows, heading="# Plan\n"):
    lines = [heading.rstrip("\n"), ""]
    lines.append("| " + " | ".join(HEADER) + " |")
    lines.append("| " + " | ".join("---" for _ in HEADER) + " |")
    lines.extend(rows)
    return "\n".join(lines) + "\n"


class MilestoneFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def write(self, path, text):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def workspace(self, files, owners):
        """A minimal workspace: files on disk, owner records by (kind,id,path)."""
        for path, text in files.items():
            self.write(path, text)
        records = []
        for kind, identity, path in owners:
            records.append(Record(RecordRef(kind, identity),
                                  SourceLocation(path, 1), title=identity))
        return SimpleNamespace(root=self.root), RecordBatch(tuple(records))

    def read(self, files, owners, declarations=None):
        workspace, batch = self.workspace(files, owners)
        return read_milestones(workspace, batch, declarations or (table(),))


class ReadinessTests(MilestoneFixture):
    def test_ready_waiting_blocked_cancelled_and_done(self):
        files = {"projects/alpha/plan.md": document(
            row("design", state="complete"),
            row("build", state="active", prerequisites="design"),
            row("ship", state="active", prerequisites="build"),
            row("launch", state="planned"),
            row("blocked-one", state="stuck", prerequisites="design"),
            row("dropped-one", state="dropped"),
        )}
        milestones = self.read(files, [("project", "alpha", "projects/alpha/plan.md")])
        by_key = {m.identity.key: m for m in milestones}
        assessed = {a.milestone.identity.key: a
                    for a in assess_milestones(milestones, as_of="2026-12-01")}
        self.assertEqual(assessed["design"].status, "done")
        # Direct prerequisite done: ready even though the chain continues.
        self.assertEqual(assessed["build"].status, "ready")
        self.assertEqual(assessed["ship"].status, "waiting")
        self.assertEqual(assessed["launch"].status, "ready")
        self.assertEqual(assessed["blocked-one"].status, "blocked")
        self.assertEqual(assessed["dropped-one"].status, "cancelled")
        self.assertEqual(by_key["build"].prerequisite_refs, ("design",))
        self.assertEqual(by_key["build"].prerequisites[0].key, "design")

    def test_cancelled_or_blocked_prerequisite_never_satisfies(self):
        files = {"projects/alpha/plan.md": document(
            row("gone", state="dropped"),
            row("stuck", state="stuck"),
            row("after-gone", state="active", prerequisites="gone"),
            row("after-stuck", state="active", prerequisites="stuck"),
        )}
        milestones = self.read(files, [("project", "alpha", "projects/alpha/plan.md")])
        assessed = {a.milestone.identity.key: a.status
                    for a in assess_milestones(milestones, as_of="2026-12-01")}
        self.assertEqual(assessed["after-gone"], "waiting")
        self.assertEqual(assessed["after-stuck"], "waiting")

    def test_cross_owner_bare_owner_id_and_typed_references(self):
        files = {
            "projects/alpha/plan.md": document(row("design", state="complete")),
            "projects/beta/plan.md": document(
                row("build", state="active", prerequisites="alpha:design"),
                row("ship", state="active", prerequisites="project:alpha:design"),
            ),
        }
        milestones = self.read(files, [
            ("project", "alpha", "projects/alpha/plan.md"),
            ("project", "beta", "projects/beta/plan.md"),
        ])
        by_key = {m.identity.key: m for m in milestones}
        for key in ("build", "ship"):
            self.assertEqual(by_key[key].prerequisites[0].owner,
                             RecordRef("project", "alpha"))
        assessed = {a.milestone.identity.key: a.status
                    for a in assess_milestones(milestones, as_of="2026-12-01")}
        self.assertEqual(assessed["build"], "ready")
        self.assertEqual(assessed["ship"], "ready")


class RefusalTests(MilestoneFixture):
    def test_prerequisite_cycle_is_refused_naming_the_cycle(self):
        files = {"projects/alpha/plan.md": document(
            row("a", prerequisites="b"),
            row("b", prerequisites="a"),
        )}
        with self.assertRaisesRegex(LocatedError, "cycle: a .* -> b .* -> a"):
            self.read(files, [("project", "alpha", "projects/alpha/plan.md")])

    def test_self_prerequisite_is_a_cycle(self):
        files = {"projects/alpha/plan.md": document(row("a", prerequisites="a"))}
        with self.assertRaisesRegex(LocatedError, "milestone prerequisite cycle"):
            self.read(files, [("project", "alpha", "projects/alpha/plan.md")])

    def test_unknown_prerequisite_is_refused_at_the_row_line(self):
        text = document(row("a", prerequisites="missing"))
        line = text.splitlines().index(row("a", prerequisites="missing")) + 1
        with self.assertRaises(LocatedError) as caught:
            self.read({"projects/alpha/plan.md": text},
                      [("project", "alpha", "projects/alpha/plan.md")])
        source = caught.exception.source
        self.assertEqual(f"{source.path}:{source.line}",
                         f"projects/alpha/plan.md:{line}")
        self.assertIn("unknown milestone prerequisite 'missing'", str(caught.exception))

    def test_unknown_state_and_type_are_refused_at_the_row(self):
        for bad, message in ((row("a", state="doing"), "unknown milestone state 'doing'"),
                             (row("a", kind="party"), "unknown milestone type 'party'")):
            with self.subTest(message=message):
                with self.assertRaisesRegex(LocatedError, message):
                    self.read({"projects/alpha/plan.md": document(bad)},
                              [("project", "alpha", "projects/alpha/plan.md")])

    def test_invalid_and_blank_due_are_located_refusals(self):
        for bad in (row("a", due="2026-02-31"), row("a", due="")):
            with self.subTest(bad=bad):
                with self.assertRaises(LocatedError):
                    self.read({"projects/alpha/plan.md": document(bad)},
                              [("project", "alpha", "projects/alpha/plan.md")])

    def test_blank_due_is_undated_only_where_declared(self):
        files = {"projects/alpha/plan.md": document(row("a", due=""))}
        milestones = self.read(files, [("project", "alpha", "projects/alpha/plan.md")],
                               declarations=(table(allow_empty_due=True),))
        self.assertEqual(milestones[0].due_key[0], 1)

    def test_ambiguous_owner_id_reference_is_refused(self):
        files = {
            "projects/one/plan.md": document(row("design", state="complete")),
            "projects/two/plan.md": document(row("design", state="complete")),
            "projects/beta/plan.md": document(
                row("build", state="active", prerequisites="shared:design")),
        }
        with self.assertRaisesRegex(LocatedError, "ambiguous milestone prerequisite"):
            self.read(files, [
                ("project", "shared", "projects/one/plan.md"),
                ("campaign", "shared", "projects/two/plan.md"),
                ("project", "beta", "projects/beta/plan.md"),
            ], declarations=(table(), table(owner_kind="campaign")))

    def test_ambiguous_owner_id_refused_when_owners_hold_different_keys(self):
        # Only project:shared carries "design"; campaign:shared holds a
        # different key. The bare owner ID is still ambiguous and must
        # not silently bind to the sole key match.
        files = {
            "projects/one/plan.md": document(row("design", state="complete")),
            "campaigns/two/plan.md": document(row("launch", state="complete")),
            "projects/beta/plan.md": document(
                row("build", state="active", prerequisites="shared:design")),
        }
        with self.assertRaisesRegex(
                LocatedError,
                r"ambiguous milestone prerequisite 'shared:design'"):
            self.read(files, [
                ("project", "shared", "projects/one/plan.md"),
                ("campaign", "shared", "campaigns/two/plan.md"),
                ("project", "beta", "projects/beta/plan.md"),
            ], declarations=(table(), table(owner_kind="campaign")))

    def test_ambiguous_owner_id_refused_when_other_owner_table_is_empty(self):
        # campaign:shared is a read owner whose declared table holds no
        # rows at all; it still makes the bare owner ID ambiguous.
        files = {
            "projects/one/plan.md": document(row("design", state="complete")),
            "campaigns/two/plan.md": document(),
            "projects/beta/plan.md": document(
                row("build", state="active", prerequisites="shared:design")),
        }
        with self.assertRaisesRegex(
                LocatedError,
                r"ambiguous milestone prerequisite 'shared:design'"):
            self.read(files, [
                ("project", "shared", "projects/one/plan.md"),
                ("campaign", "shared", "campaigns/two/plan.md"),
                ("project", "beta", "projects/beta/plan.md"),
            ], declarations=(table(), table(owner_kind="campaign")))

    def test_typed_owner_reference_succeeds_despite_shared_owner_id(self):
        # Control for both ambiguity shapes above: the fully typed
        # reference names exactly one owner and binds to it.
        scenarios = {
            "different-keys": document(row("launch", state="complete")),
            "empty-table": document(),
        }
        for label, other_document in scenarios.items():
            with self.subTest(scenario=label):
                files = {
                    "projects/one/plan.md": document(
                        row("design", state="complete")),
                    "campaigns/two/plan.md": other_document,
                    "projects/beta/plan.md": document(
                        row("build", state="active",
                            prerequisites="project:shared:design")),
                }
                milestones = self.read(files, [
                    ("project", "shared", "projects/one/plan.md"),
                    ("campaign", "shared", "campaigns/two/plan.md"),
                    ("project", "beta", "projects/beta/plan.md"),
                ], declarations=(table(), table(owner_kind="campaign")))
                build = next(m for m in milestones
                             if m.identity.key == "build")
                self.assertEqual(build.prerequisites[0].owner,
                                 RecordRef("project", "shared"))
                self.assertEqual(build.prerequisites[0].key, "design")
                assessed = {a.milestone.identity.key: a.status
                            for a in assess_milestones(
                                milestones, as_of="2026-12-01")}
                self.assertEqual(assessed["build"], "ready")

    def test_unknown_declaration_column_is_refused(self):
        with self.assertRaisesRegex(ValueError, "unknown milestone table due_column"):
            table(due_column="Deadline")
        with self.assertRaisesRegex(ValueError, "unknown categories"):
            table(categories={"planned": "pending"})


class ColonReferenceTests(MilestoneFixture):
    """Colon-bearing owner IDs and keys never resolve by final-colon split."""

    def test_competing_typed_interpretations_are_refused_at_the_row(self):
        # project:alpha owns "phase:review"; project:alpha:phase owns
        # "review". The token project:alpha:phase:review matches both
        # interpretations and must not silently select the done one.
        dependent = row("build", state="active",
                        prerequisites="project:alpha:phase:review")
        text_beta = document(dependent)
        line = text_beta.splitlines().index(dependent) + 1
        files = {
            "projects/alpha/plan.md": document(
                row("phase:review", state="planned")),
            "projects/alpha-phase/plan.md": document(
                row("review", state="complete")),
            "projects/beta/plan.md": text_beta,
        }
        with self.assertRaises(LocatedError) as caught:
            self.read(files, [
                ("project", "alpha", "projects/alpha/plan.md"),
                ("project", "alpha:phase", "projects/alpha-phase/plan.md"),
                ("project", "beta", "projects/beta/plan.md"),
            ])
        message = str(caught.exception)
        self.assertIn("ambiguous milestone prerequisite "
                      "'project:alpha:phase:review'", message)
        self.assertIn("phase:review", message)
        source = caught.exception.source
        self.assertEqual(f"{source.path}:{source.line}",
                         f"projects/beta/plan.md:{line}")

    def test_colon_owner_id_typed_reference_resolves_when_unambiguous(self):
        files = {
            "projects/alpha-phase/plan.md": document(
                row("review", state="complete")),
            "projects/beta/plan.md": document(row(
                "build", state="active",
                prerequisites="project:alpha:phase:review")),
        }
        milestones = self.read(files, [
            ("project", "alpha:phase", "projects/alpha-phase/plan.md"),
            ("project", "beta", "projects/beta/plan.md"),
        ])
        build = next(m for m in milestones if m.identity.key == "build")
        self.assertEqual(build.prerequisites[0].owner,
                         RecordRef("project", "alpha:phase"))
        self.assertEqual(build.prerequisites[0].key, "review")

    def test_colon_owner_id_bare_reference_resolves_when_unambiguous(self):
        files = {
            "projects/alpha-phase/plan.md": document(
                row("review", state="complete")),
            "projects/beta/plan.md": document(row(
                "build", state="active", prerequisites="alpha:phase:review")),
        }
        milestones = self.read(files, [
            ("project", "alpha:phase", "projects/alpha-phase/plan.md"),
            ("project", "beta", "projects/beta/plan.md"),
        ])
        build = next(m for m in milestones if m.identity.key == "build")
        self.assertEqual(build.prerequisites[0].owner,
                         RecordRef("project", "alpha:phase"))
        self.assertEqual(build.prerequisites[0].key, "review")

    def test_colon_key_same_owner_reference_resolves(self):
        files = {"projects/alpha/plan.md": document(
            row("phase:review", state="complete"),
            row("build", state="active", prerequisites="phase:review"),
        )}
        milestones = self.read(files, [("project", "alpha", "projects/alpha/plan.md")])
        by_key = {m.identity.key: m for m in milestones}
        self.assertEqual(by_key["build"].prerequisites[0].key, "phase:review")
        assessed = {a.milestone.identity.key: a.status
                    for a in assess_milestones(milestones, as_of="2026-12-01")}
        self.assertEqual(assessed["build"], "ready")

    def test_colon_key_bare_reference_resolves_when_unambiguous(self):
        files = {
            "projects/alpha/plan.md": document(
                row("phase:review", state="complete")),
            "projects/beta/plan.md": document(row(
                "build", state="active", prerequisites="alpha:phase:review")),
        }
        milestones = self.read(files, [
            ("project", "alpha", "projects/alpha/plan.md"),
            ("project", "beta", "projects/beta/plan.md"),
        ])
        build = next(m for m in milestones if m.identity.key == "build")
        self.assertEqual(build.prerequisites[0].owner, RecordRef("project", "alpha"))
        self.assertEqual(build.prerequisites[0].key, "phase:review")

    def test_colon_key_typed_reference_resolves_when_unambiguous(self):
        files = {
            "projects/alpha/plan.md": document(
                row("phase:review", state="complete")),
            "projects/beta/plan.md": document(row(
                "build", state="active",
                prerequisites="project:alpha:phase:review")),
        }
        milestones = self.read(files, [
            ("project", "alpha", "projects/alpha/plan.md"),
            ("project", "beta", "projects/beta/plan.md"),
        ])
        build = next(m for m in milestones if m.identity.key == "build")
        self.assertEqual(build.prerequisites[0].owner, RecordRef("project", "alpha"))
        self.assertEqual(build.prerequisites[0].key, "phase:review")

    def test_competing_same_owner_and_bare_interpretations_are_refused(self):
        # alpha's own "phase:review" competes with project:phase's
        # "review" for the token phase:review written on alpha.
        files = {
            "projects/alpha/plan.md": document(
                row("phase:review", state="planned"),
                row("build", state="active", prerequisites="phase:review"),
            ),
            "projects/phase/plan.md": document(row("review", state="complete")),
        }
        with self.assertRaisesRegex(
                LocatedError,
                r"ambiguous milestone prerequisite 'phase:review'"):
            self.read(files, [
                ("project", "alpha", "projects/alpha/plan.md"),
                ("project", "phase", "projects/phase/plan.md"),
            ])


    def test_ambiguous_bare_owner_refused_despite_colon_owner_match(self):
        # The token's bare split at the first colon (owner "alpha", key
        # "phase:review") is ambiguous between project:alpha and the
        # empty-tabled campaign:alpha, independently of key existence.
        # The split at the second colon yields the sole written match
        # (project:alpha:phase's completed "review"); the outstanding
        # bare-owner ambiguity must still refuse the reference at the
        # dependent's row instead of letting build inherit readiness.
        dependent = row("build", state="active",
                        prerequisites="alpha:phase:review")
        text_beta = document(dependent)
        line = text_beta.splitlines().index(dependent) + 1
        files = {
            "projects/alpha/plan.md": document(
                row("design", state="planned")),
            "campaigns/alpha/plan.md": document(),
            "projects/alpha-phase/plan.md": document(
                row("review", state="complete")),
            "projects/beta/plan.md": text_beta,
        }
        with self.assertRaises(LocatedError) as caught:
            self.read(files, [
                ("project", "alpha", "projects/alpha/plan.md"),
                ("campaign", "alpha", "campaigns/alpha/plan.md"),
                ("project", "alpha:phase", "projects/alpha-phase/plan.md"),
                ("project", "beta", "projects/beta/plan.md"),
            ], declarations=(table(), table(owner_kind="campaign")))
        message = str(caught.exception)
        self.assertIn("ambiguous milestone prerequisite "
                      "'alpha:phase:review'", message)
        self.assertIn("campaign:alpha", message)
        self.assertIn("project:alpha", message)
        source = caught.exception.source
        self.assertEqual(f"{source.path}:{source.line}",
                         f"projects/beta/plan.md:{line}")


class ChronologyTests(MilestoneFixture):
    def assess_one(self, due, as_of, state="active", **overrides):
        files = {"projects/alpha/plan.md": document(row("a", state=state, due=due))}
        milestones = self.read(files, [("project", "alpha", "projects/alpha/plan.md")],
                               declarations=(table(**overrides),))
        return assess_milestones(milestones, as_of=as_of)[0]

    def test_zoned_due_and_as_of_compare_by_absolute_instant(self):
        # 09:00+02:00 is 07:00Z: before an 08:30Z as-of although lexical
        # order puts "09:00+02:00" after "08:30Z".
        assessment = self.assess_one("2026-12-10T09:00+02:00", "2026-12-10T08:30Z")
        self.assertTrue(assessment.due)
        self.assertTrue(assessment.overdue)
        # The same pair reversed: 08:30Z is after the 07:00Z as-of instant.
        assessment = self.assess_one("2026-12-10T08:30Z", "2026-12-10T09:00+02:00")
        self.assertFalse(assessment.due)
        self.assertFalse(assessment.overdue)

    def test_date_only_and_zoned_compare_on_the_one_axis(self):
        # Date-only anchors at 00:00 UTC: equal to a midnight-Z as-of.
        at_anchor = self.assess_one("2026-12-10", "2026-12-10T00:00Z")
        self.assertTrue(at_anchor.due)
        self.assertFalse(at_anchor.overdue)
        before = self.assess_one("2026-12-10", "2026-12-09T23:00Z")
        self.assertFalse(before.due)
        # Date-only as-of against a zoned due on the same axis.
        zoned = self.assess_one("2026-12-10T01:00+02:00", "2026-12-10")
        self.assertTrue(zoned.overdue)  # 2026-12-09T23:00Z < 2026-12-10T00:00Z

    def test_unset_due_is_never_due_or_overdue_and_sorts_last(self):
        files = {"projects/alpha/plan.md": document(
            row("undated", due="TBD"),
            row("set", due="2026-12-10"),
        )}
        milestones = self.read(files, [("project", "alpha", "projects/alpha/plan.md")])
        assessed = assess_milestones(milestones, as_of="2030-01-01")
        self.assertEqual([a.milestone.identity.key for a in assessed],
                         ["set", "undated"])
        undated = assessed[-1]
        self.assertFalse(undated.due)
        self.assertFalse(undated.overdue)
        self.assertEqual(undated.status, "ready")

    def test_tied_due_values_are_all_kept_in_located_order(self):
        files = {"projects/alpha/plan.md": document(
            row("one", due="2026-12-10T09:00+02:00"),
            row("two", due="2026-12-10T07:00Z"),
            row("three", due="2026-12-10"),
        )}
        milestones = self.read(files, [("project", "alpha", "projects/alpha/plan.md")])
        assessed = assess_milestones(milestones, as_of="2026-12-01")
        self.assertEqual([a.milestone.identity.key for a in assessed],
                         ["three", "one", "two"])

    def test_done_and_cancelled_are_never_overdue(self):
        for state, status in (("complete", "done"), ("dropped", "cancelled")):
            with self.subTest(state=state):
                assessment = self.assess_one("2026-12-10", "2026-12-20", state=state)
                self.assertEqual(assessment.status, status)
                self.assertTrue(assessment.due)
                self.assertFalse(assessment.overdue)

    def test_as_of_is_required_explicit_and_valid(self):
        files = {"projects/alpha/plan.md": document(row("a"))}
        milestones = self.read(files, [("project", "alpha", "projects/alpha/plan.md")])
        with self.assertRaises(TypeError):
            assess_milestones(milestones)
        for bad in ("", "TBD", "2026-02-31", "2026-12-10 09:00"):
            with self.subTest(as_of=bad):
                with self.assertRaises(ValueError):
                    assess_milestones(milestones, as_of=bad)
        # A frozen clock: the same explicit as-of decides the same way twice,
        # and a different explicit as-of changes the answer — no wall clock.
        early = assess_milestones(milestones, as_of="2026-12-01")[0]
        late = assess_milestones(milestones, as_of="2026-12-20")[0]
        repeat = assess_milestones(milestones, as_of="2026-12-01")[0]
        self.assertFalse(early.due)
        self.assertTrue(late.overdue)
        self.assertEqual(
            (early.status, early.due, early.overdue),
            (repeat.status, repeat.due, repeat.overdue))


class ReadingTests(MilestoneFixture):
    def test_sibling_document_under_a_heading(self):
        files = {"projects/alpha/tasks.md": (
            "# Tasks\n\n## Milestones\n\n"
            "| " + " | ".join(HEADER) + " |\n"
            "| " + " | ".join("---" for _ in HEADER) + " |\n"
            + row("design", state="complete") + "\n")}
        milestones = self.read(files, [("project", "alpha", "projects/alpha/plan.md")],
                               declarations=(table(document="tasks.md",
                                                   heading="Milestones"),))
        self.assertEqual([m.identity.key for m in milestones], ["design"])
        self.assertEqual(milestones[0].row.source.path, "projects/alpha/tasks.md")

    def test_view_renders_deterministically_with_explicit_as_of(self):
        from otto.config import load_workspace

        self.write("otto.toml", '''version = 1
[workspace]
name = "example"
skill_namespace = "example-"
[paths]
projects = "projects"
[ids.project]
policy = "slug"
source = "stem"
[[record_kinds]]
name = "project"
root = "projects"
files = ["*.md"]
reader = "headers"
''')
        self.write("projects/alpha.md", document(
            row("design", outcome="Design it", state="complete", due="2026-12-01"),
            row("build", outcome="Build it", state="active",
                due="2026-12-05", prerequisites="design")))
        workspace = load_workspace(self.root)
        view = milestone_view(workspace, "milestones", "views/milestones.md",
                              (table(),), as_of="2026-12-10")
        rendered = view.render(self.root)
        self.assertIn("milestones:design", rendered)
        self.assertEqual(rendered, view.render(self.root))
        lines = rendered.splitlines()
        self.assertTrue(any("[done; due]" in line for line in lines), rendered)
        self.assertTrue(any("[ready; overdue]" in line for line in lines), rendered)

    def test_view_factory_refuses_a_missing_or_invalid_as_of(self):
        workspace, _batch = self.workspace(
            {"projects/alpha/plan.md": document(row("a"))},
            [("project", "alpha", "projects/alpha/plan.md")])
        # load_records inside render needs a full workspace config, so only
        # the declaration-time as-of validation is exercised here.
        with self.assertRaises(ValueError):
            milestone_view(workspace, "milestones", "views/milestones.md",
                           (table(),), as_of="")
        with self.assertRaises(ValueError):
            milestone_view(workspace, "milestones", "views/milestones.md",
                           (table(),), as_of="2026-02-31")


if __name__ == "__main__":
    unittest.main()
