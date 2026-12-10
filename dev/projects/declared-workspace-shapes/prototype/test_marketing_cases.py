"""DS-1 findings 3, 8 and 9: synthetic Marketing rows and projections.

Run only in the manager's checkout on the exact task head. These fixtures
contain no copied consumer content and grant no publication permission.
"""
from copy import deepcopy
import hashlib
from pathlib import Path
import tempfile
import tomllib
import unittest

from otto.ids import RecordRef, SourceLocation
from otto.records import Record

from local_policy import FUNCTIONS, exact_version
from projections import declared_views, render, replace_block
from shapes import Engine, RowAddress


POSTS = ["Channel", "Planned", "Status", "Approved by", "Link"]
PACKAGE = ["Deliverable", "Channel", "Planned", "Status", "Approved by", "Link"]
CALENDAR_INTRO = (
    "# Posts calendar\n\n"
    "Every row of every piece's Posts table, across all channels, by planned date "
    "(TBD last). Edit the piece's README, then run `otto views generate`. "
    "A row here is a plan, not permission to post: each post needs the owner's "
    "approval of that exact post first.\n\n"
)
CHANNEL_TEXT = (
    "# POM on X\n\n**Platform:** X\n**Owner:** POM\n"
    "**Handle:** sample\n**Aspect ratio:** 16:9\n**Max length:** TBD\n"
    "**Who may post:** POM\n\n## Pieces\n\n"
    "<!-- block:pieces:start -->\nSTALE\n<!-- block:pieces:end -->\n"
)
CAMPAIGN_TEXT = (
    "# Launch\n\n**Status:** active\n**Dates:** 2026-12-07 to 2026-12-27\n"
    "**Owner:** POM\n\n## Work\n\n"
    "<!-- block:work:start -->\nSTALE\n<!-- block:work:end -->\n"
)


class MarketingCases(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.declaration = tomllib.loads(
            Path(__file__).with_name("marketing.toml").read_text(encoding="utf-8"))
        self.records = []
        for series in ("astrid-explainers", "made-with-astrid", "creative-journey"):
            self.record("series", series, f"series/{series}/README.md", series,
                        f"# {series}\n\n**Format:** demo\n**Length:** short\n"
                        "**Voice:** POM\n**Tone:** plain\n**Default channels:** —\n"
                        "\n## Pieces\n\n<!-- block:pieces:start -->\nSTALE\n"
                        "<!-- block:pieces:end -->\n")
        self.channel = self.record("channel", "pom-x", "channels/pom-x.md",
                                   "POM on X", CHANNEL_TEXT)
        self.record("channel", "pom-instagram", "channels/pom-instagram.md",
                    "POM on Instagram", CHANNEL_TEXT.replace("POM on X", "POM on Instagram"))
        self.campaign = self.record("campaign", "launch", "campaigns/launch.md",
                                    "Launch", CAMPAIGN_TEXT)
        self.write("README.md", "# Workspace\n\n<!-- block:pieces:start -->\n"
                   "STALE\n<!-- block:pieces:end -->\n")

    def write(self, path, text):
        destination = self.root / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(text, encoding="utf-8")

    def record(self, kind, identity, path, title, text, fields=None):
        self.write(path, text)
        record = Record(RecordRef(kind, identity), SourceLocation(path, 1),
                        title=title, fields=fields or {})
        self.records.append(record)
        return record

    def piece(self, rows, *, series="astrid-explainers", header=None,
              identity="sample", title="Sample", channels="pom-x", campaign="—"):
        if header is None:
            header = PACKAGE if series == "made-with-astrid" else POSTS
        text = (
            f"# {title}\n\n**Status:** active\n**Series:** {series}\n"
            f"**Channels:** {channels}\n**Campaign:** {campaign}\n\n## Posts\n\n"
            + "| " + " | ".join(header) + " |\n"
            + "|" + " --- |" * len(header) + "\n"
            + "".join("| " + " | ".join(row) + " |\n" for row in rows)
        )
        return self.record("piece", identity, f"projects/{identity}/README.md", title, text)

    def engine(self):
        return Engine(self.root, self.records, self.declaration, FUNCTIONS)

    def projection(self, name):
        return next(spec for spec in self.declaration["projections"] if spec["name"] == name)

    def keyed_posts(self):
        """Synthetic future layout only; no consumer table is migrated here."""
        table = self.declaration["kinds"]["piece"]["tables"]["Posts"]
        table["header"] = ["ID", *POSTS]
        table["key"] = {"column": "ID"}
        table["columns"]["ID"] = {"required": True}
        table["layouts"][0]["header"] = ["ID", *PACKAGE]

    def test_f3_ordinary_posts_accept_exact_current_header(self):
        piece = self.piece([["pom-x", "2026-12-07", "draft", "—", "—"]])
        engine = self.engine()
        self.assertEqual(engine.errors(), [])
        row, = engine.table(engine.by_ref[piece.ref], "Posts").rows
        self.assertEqual(row.source, SourceLocation("projects/sample/README.md", 12))
        self.assertEqual(row.cells, {"Channel": "pom-x", "Planned": "2026-12-07",
                                    "Status": "draft", "Approved by": "—", "Link": "—"})

    def test_f3_made_with_astrid_accepts_all_three_deliverables(self):
        self.piece([
            ["creative-work", "pom-x", "2026-12-07", "approved", "POM", "—"],
            ["making-of", "pom-x", "2026-12-07", "draft", "—", "—"],
            ["combined", "pom-x", "TBD", "draft", "—", "—"],
        ], series="made-with-astrid")
        self.assertEqual(self.engine().errors(), [])

    def test_f3_current_creative_journey_uses_ordinary_header(self):
        self.piece([["pom-x", "TBD", "draft", "—", "—"]], series="creative-journey")
        self.assertEqual(self.engine().errors(), [])

    def test_f3_creative_journey_rejects_package_header(self):
        self.piece([], series="creative-journey", header=PACKAGE)
        errors = self.engine().errors()
        self.assertEqual(len(errors), 1)
        self.assertIn("projects/sample/README.md:10:", errors[0])
        self.assertIn("no Posts table with exact header", errors[0])

    def test_f3_package_missing_deliverable_column_is_refused(self):
        self.piece([], series="made-with-astrid", header=POSTS)
        errors = self.engine().errors()
        self.assertEqual(len(errors), 1)
        self.assertIn("projects/sample/README.md:10:", errors[0])
        self.assertIn("'Deliverable'", errors[0])

    def test_f3_package_invalid_deliverable_is_refused_at_row(self):
        self.piece([["unknown", "pom-x", "TBD", "draft", "—", "—"]],
                   series="made-with-astrid")
        self.assertEqual(self.engine().errors(), [
            "projects/sample/README.md:12: value 'unknown' must be one of "
            "['creative-work', 'making-of', 'combined']"])

    def test_f3_post_channel_must_be_named_in_piece_header(self):
        self.piece([["pom-instagram", "TBD", "draft", "—", "—"]])
        self.assertEqual(self.engine().errors(), [
            "projects/sample/README.md:12: reference is not listed in **Channels:**"])

    def test_f3_draft_cannot_name_an_approver(self):
        self.piece([["pom-x", "TBD", "draft", "POM", "—"]])
        self.assertEqual(self.engine().errors(), [
            "projects/sample/README.md:12: a draft post has no approval; write — in Approved by"])

    def test_f3_tbd_is_not_an_approver(self):
        self.piece([["pom-x", "TBD", "approved", "TBD", "—"]])
        self.assertEqual(self.engine().errors(), [
            "projects/sample/README.md:12: an approved post must name who approved this exact post"])

    def test_f3_posted_markdown_public_url_is_accepted(self):
        self.piece([["pom-x", "2026-12-07", "posted", "POM", "[post](https://example.test/1)"]])
        self.assertEqual(self.engine().errors(), [])

    def test_f3_posted_missing_public_link_is_refused(self):
        self.piece([["pom-x", "2026-12-07", "posted", "POM", "—"]])
        self.assertEqual(self.engine().errors(), [
            "projects/sample/README.md:12: a posted post must link to the public post"])

    def test_f3_impossible_date_is_an_explicit_tightening(self):
        # The old consumer regex accepted this shape; the date type refuses it.
        self.piece([["pom-x", "2026-02-31", "draft", "—", "—"]])
        self.assertEqual(self.engine().errors(), [
            "projects/sample/README.md:12: impossible date '2026-02-31'"])

    def test_f8_calendar_retains_tied_rows_puts_tbd_last_and_labels_packages(self):
        self.piece([
            ["combined", "pom-x", "TBD", "draft", "—", "—"],
            ["creative-work", "pom-x", "2026-12-07", "approved", "POM", "—"],
            ["making-of", "pom-x", "2026-12-07", "draft", "—", "—"],
        ], series="made-with-astrid")
        engine = self.engine()
        self.assertEqual(engine.errors(), [])
        expected = CALENDAR_INTRO + (
            "| Planned | Channel | Piece | Status | Approved by | Link |\n"
            "| --- | --- | --- | --- | --- | --- |\n"
            "| 2026-12-07 | pom-x | [Sample — Creative work](../projects/sample/README.md) | approved | POM | — |\n"
            "| 2026-12-07 | pom-x | [Sample — Making-of](../projects/sample/README.md) | draft | — | — |\n"
            "| TBD | pom-x | [Sample — Creative work + making-of](../projects/sample/README.md) | draft | — | — |\n"
        )
        self.assertEqual(render(engine, self.projection("calendar"), None, "views/calendar.md"), expected)

    def test_f8_title_pipe_is_escaped_and_links_are_relative(self):
        self.piece([["pom-x", "TBD", "draft", "—", "—"]], title="One | Two")
        actual = render(self.engine(), self.projection("calendar"), None, "views/calendar.md")
        self.assertEqual(actual, CALENDAR_INTRO + (
            "| Planned | Channel | Piece | Status | Approved by | Link |\n"
            "| --- | --- | --- | --- | --- | --- |\n"
            "| TBD | pom-x | [One &#124; Two](../projects/sample/README.md) | draft | — | — |\n"))

    def test_f8_empty_posts_calendar_is_explicit(self):
        self.piece([])
        self.assertEqual(render(self.engine(), self.projection("calendar"), None, "views/calendar.md"),
                         CALENDAR_INTRO + "No posts planned yet.\n")

    def test_f8_channel_lists_linked_piece_even_with_no_posts(self):
        self.piece([])
        engine = self.engine()
        actual = render(engine, self.projection("channel-{id}"),
                        engine.by_ref[self.channel.ref], "channels/pom-x.md")
        expected = CHANNEL_TEXT.replace("STALE\n", (
            "| Piece | Status | Series | Posts here |\n"
            "| --- | --- | --- | --- |\n"
            "| [Sample](../projects/sample/README.md) | active | astrid-explainers | none planned |\n"))
        self.assertEqual(actual, expected)

    def test_f8_channel_without_linked_work_has_empty_message(self):
        engine = self.engine()
        actual = render(engine, self.projection("channel-{id}"),
                        engine.by_ref[self.channel.ref], "channels/pom-x.md")
        self.assertEqual(actual, CHANNEL_TEXT.replace("STALE\n", "No pieces name this channel yet.\n"))

    def test_f8_campaign_includes_pieces_and_projects_in_declared_order(self):
        self.record("project", "a-loop", "projects/a-loop/plan.md", "Outreach",
                    "# Outreach\n\n**Status:** active\n**Campaign:** launch\n\n## Outcome\nDo work.\n",
                    {"Status": "active"})
        self.piece([], identity="z-piece", title="Film", campaign="launch")
        engine = self.engine()
        self.assertEqual(engine.errors(), [])
        actual = render(engine, self.projection("campaign-{id}"),
                        engine.by_ref[self.campaign.ref], "campaigns/launch.md")
        expected = CAMPAIGN_TEXT.replace("STALE\n", (
            "| Work | Kind | Status |\n| --- | --- | --- |\n"
            "| [Film](../projects/z-piece/README.md) | piece | active |\n"
            "| [Outreach](../projects/a-loop/plan.md) | project | active |\n"))
        self.assertEqual(actual, expected)

    def test_f8_malformed_duplicate_and_reversed_markers_are_refused(self):
        cases = {
            "missing-end": "<!-- block:pieces:start -->\nold\n",
            "missing-start": "old\n<!-- block:pieces:end -->\n",
            "duplicate-start": "<!-- block:pieces:start -->\n<!-- block:pieces:start -->\n<!-- block:pieces:end -->\n",
            "duplicate-end": "<!-- block:pieces:start -->\n<!-- block:pieces:end -->\n<!-- block:pieces:end -->\n",
            "reversed": "<!-- block:pieces:end -->\nold\n<!-- block:pieces:start -->\n",
        }
        for label, text in cases.items():
            with self.subTest(case=label), self.assertRaisesRegex(ValueError, "exactly one ordered"):
                replace_block(text, "README.md", "block:pieces", "new")

    def test_f8_duplicate_view_names_are_refused(self):
        extra = deepcopy(self.projection("pieces"))
        extra["target"] = "OTHER.md"
        self.declaration["projections"].append(extra)
        with self.assertRaisesRegex(ValueError, "duplicate projection name or destination pieces"):
            declared_views(self.engine())

    def test_f8_duplicate_view_destinations_are_refused(self):
        extra = deepcopy(self.projection("pieces"))
        extra["name"] = "another-pieces"
        self.declaration["projections"].append(extra)
        with self.assertRaisesRegex(ValueError, "duplicate projection name or destination another-pieces"):
            declared_views(self.engine())

    def test_f8_render_is_pure_repeatable_and_detects_stale_actual_bytes(self):
        self.piece([])
        engine = self.engine()
        views, errors = declared_views(engine)
        self.assertEqual(errors, [])
        view = next(item for item in views if item.name == "pieces")
        expected = (
            "# Workspace\n\n<!-- block:pieces:start -->\n"
            "| Piece | Status | Series | Channels | Campaign |\n"
            "| --- | --- | --- | --- | --- |\n"
            "| [Sample](projects/sample/README.md) | active | astrid-explainers | pom-x | — |\n"
            "<!-- block:pieces:end -->\n"
        )
        before = (self.root / "README.md").read_bytes()
        self.assertEqual(view.render(self.root), expected)
        self.assertEqual(view.render(self.root), expected)
        self.assertNotEqual(before, expected.encode("utf-8"))
        self.assertEqual((self.root / "README.md").read_bytes(), before)

    def test_f9_same_channel_and_date_do_not_merge_keyed_posts(self):
        self.keyed_posts()
        piece = self.piece([
            ["post-1", "pom-x", "2026-12-07", "approved", "POM", "—"],
            ["post-2", "pom-x", "2026-12-07", "draft", "—", "—"],
        ], header=["ID", *POSTS])
        engine = self.engine()
        self.assertEqual(engine.errors(), [])
        first = engine.row(RowAddress(piece.ref, "Posts", "post-1"))
        second = engine.row(RowAddress(piece.ref, "Posts", "post-2"))
        self.assertEqual(first.source.line, 12)
        self.assertEqual(second.source.line, 13)
        self.assertEqual(first.cells["Status"], "approved")
        self.assertEqual(second.cells["Status"], "draft")
        self.assertNotEqual(first.address, second.address)

    def test_f9_duplicate_authored_post_id_is_refused(self):
        self.keyed_posts()
        self.piece([
            ["post-1", "pom-x", "2026-12-07", "draft", "—", "—"],
            ["post-1", "pom-x", "TBD", "draft", "—", "—"],
        ], header=["ID", *POSTS])
        self.assertEqual(self.engine().errors(), [
            "projects/sample/README.md:13: duplicate key 'post-1'; first at projects/sample/README.md:12"])

    def test_f9_edit_with_same_id_does_not_inherit_exact_version_approval(self):
        self.keyed_posts()
        piece = self.piece([
            ["post-1", "pom-x", "2026-12-07", "approved", "POM", "—"],
        ], header=["ID", *POSTS])
        before = self.engine().row(RowAddress(piece.ref, "Posts", "post-1"))
        approved_digest = hashlib.sha256(b"version-one: approved exact copy").hexdigest()
        self.assertTrue(exact_version(approved_digest, approved_digest))
        text = (self.root / piece.source.path).read_text(encoding="utf-8")
        self.write(piece.source.path, text.replace("| 2026-12-07 |", "| 2026-12-08 |"))
        after = self.engine().row(RowAddress(piece.ref, "Posts", "post-1"))
        current_digest = hashlib.sha256(b"version-two: changed date and copy").hexdigest()
        self.assertEqual(after.address, before.address)
        self.assertEqual(after.cells["Planned"], "2026-12-08")
        self.assertFalse(exact_version(current_digest, approved_digest))
        self.assertFalse(exact_version(current_digest, ""))

    def test_f3_campaign_event_relative_prose_preserves_raw_value_and_projection(self):
        phrase = "Four weeks, starting when the first explainer is posted"
        authored = CAMPAIGN_TEXT.replace("2026-12-07 to 2026-12-27", phrase)
        self.write("campaigns/launch.md", authored)
        self.piece([], campaign="launch")
        engine = self.engine()
        self.assertEqual(engine.errors(), [])
        campaign = engine.by_ref[self.campaign.ref]
        self.assertEqual(campaign.fields["Dates"], phrase)
        self.assertEqual(engine.location(campaign, "Dates"), SourceLocation("campaigns/launch.md", 4))
        expected = authored.replace("STALE\n", (
            "| Work | Kind | Status |\n| --- | --- | --- |\n"
            "| [Sample](../projects/sample/README.md) | piece | active |\n"))
        self.assertEqual(render(engine, self.projection("campaign-{id}"), campaign,
                                "campaigns/launch.md"), expected)
        self.assertEqual((self.root / "campaigns/launch.md").read_text(encoding="utf-8"), authored)

    def test_f3_campaign_annotated_concrete_range_is_valid_and_preserved(self):
        value = "2026-12-07 to 2026-12-27 (provisional three-week publishing window)"
        self.write("campaigns/launch.md", CAMPAIGN_TEXT.replace("2026-12-07 to 2026-12-27", value))
        engine = self.engine()
        self.assertEqual(engine.errors(), [])
        self.assertEqual(engine.by_ref[self.campaign.ref].fields["Dates"], value)

    def test_f3_campaign_impossible_concrete_range_is_refused_at_field(self):
        self.write("campaigns/launch.md", CAMPAIGN_TEXT.replace(
            "2026-12-07 to 2026-12-27", "2026-02-31 to 2026-03-07"))
        self.assertEqual(self.engine().errors(), [
            "campaigns/launch.md:4: impossible date '2026-02-31'"])

    def test_f3_campaign_empty_required_dates_is_refused_at_field(self):
        self.write("campaigns/launch.md", CAMPAIGN_TEXT.replace("2026-12-07 to 2026-12-27", ""))
        self.assertEqual(self.engine().errors(), [
            "campaigns/launch.md:4: required value is missing or empty"])


if __name__ == "__main__":
    unittest.main()
