"""The Initiative Lead role and its two workstreams land as valid Otto guidance.

The role is authored once, in the package, and consumed three ways: as a role
document, as a pair of shared workstreams, and as generated skills. This test
pins all three, plus the cross-links that make the role reachable, through the
real ``otto.skills`` readers rather than a private parser.
"""
from pathlib import Path
from urllib.parse import unquote, urlsplit
import re
import tomllib
import unittest

from otto.markdown import headings, markdown_heading_anchors, section
from otto.skills import SkillConfig
from otto.skills.builder import expected_packages
from otto.skills.documents import discover_documents, parse_document, validate_documents

SOURCE = Path(__file__).resolve().parents[1]

ROLE = Path("guidance/roles/initiative-lead.md")
TRIAGE = Path("guidance/workstreams/programme-triage.md")
SYNC = Path("guidance/workstreams/sync-guidance.md")
NEW_DOCUMENTS = (ROLE, TRIAGE, SYNC)

ROLE_ID = "otto:roles/initiative-lead"
TRIAGE_ID = "otto:workstreams/programme-triage"
SYNC_ID = "otto:workstreams/sync-guidance"

ROLE_SECTIONS = ("Responsibility", "Authority", "Responsibilities", "Handoff")
STREAM_SECTIONS = ("When to use", "Outcome", "Inputs", "Procedure", "Completion")

LEADER = Path("guidance/roles/leader.md")
CHAIRMAN = Path("guidance/roles/chairman.md")
SCOUT = Path("packs/astrid-friction-scout/workstreams/scout-friction.md")

_LINK = re.compile(r"!?\[[^\]]*\]\(\s*([^)\s]+)")


def package_config() -> SkillConfig:
    return SkillConfig("otto-", Path("guidance"), Path(".generated/skills"))


def prose(text: str) -> str:
    """Drop fenced code blocks, so an example never contributes a link."""
    kept: list[str] = []
    fence: str | None = None
    for line in text.splitlines():
        stripped = line.lstrip()
        marker = re.match(r"(`{3,}|~{3,})", stripped)
        if fence is None:
            if marker:
                fence = marker.group(1)[0]
                continue
            kept.append(line)
        elif marker and marker.group(1)[0] == fence:
            fence = None
    return "\n".join(kept)


class RoleDocumentTests(unittest.TestCase):
    def test_role_parses_as_a_valid_otto_role(self):
        document = parse_document(SOURCE, ROLE, package_config())
        self.assertEqual(document.kind, "role")
        self.assertEqual(document.owner, "initiative-lead")
        self.assertTrue(document.skill)
        self.assertEqual(document.skill_name, "otto-initiative-lead")
        self.assertEqual(headings(document.body)[: len(ROLE_SECTIONS)], list(ROLE_SECTIONS))
        for name in ROLE_SECTIONS:
            self.assertTrue(section(document.body, name).strip())

    def test_role_states_its_four_outcomes_and_its_limits(self):
        body = parse_document(SOURCE, ROLE, package_config()).body
        responsibility = section(body, "Responsibility")
        self.assertEqual(re.findall(r"(?m)^(\d)\. ", responsibility),
                         ["1", "2", "3", "4"])
        for phrase in ("One front door", "Programme coherence",
                       "Flow across freezes", "One owner ask"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, responsibility)

    def test_role_carries_the_authority_matrix(self):
        body = parse_document(SOURCE, ROLE, package_config()).body
        matrix = section(body, "Authority matrix")
        for column in ("Initiative Lead", "Release Lead", "Chairman", "Owner"):
            self.assertIn(column, matrix)
        # The two settled boundaries: machinery is the Chairman's, spend is the owner's.
        self.assertIn("Fixes it at the one authoritative home", matrix)
        self.assertIn("Decides", matrix)

    def test_role_bounds_the_sweep_and_the_owner_queue(self):
        body = parse_document(SOURCE, ROLE, package_config()).body
        sweep = section(body, "The bounded programme sweep")
        self.assertIn("at most twelve", sweep)
        self.assertIn("one repository per item", sweep)
        self.assertIn("one release per item", sweep)
        self.assertIn("red-first", sweep.lower())
        self.assertIn("24 hours", section(body, "Anti-shadow-PM timeout"))
        proposals = section(body, "No more than two pending proposals")
        self.assertIn("at most **two** proposals", proposals)
        self.assertIn('"do nothing"', proposals)
        self.assertIn("Daily programme zoom-out", body)

    def test_role_model_triggers_bind_judgment_separately_from_execution(self):
        body = parse_document(SOURCE, ROLE, package_config()).body
        triggers = section(body, "Model triggers")
        for binding in ("`plan_judgment`", "`advisor`", "`triage`", "`T`"):
            self.assertIn(binding, triggers)
        # Judgment is bound by link, never a hardcoded vendor family.
        self.assertIn("../settings.md#judgment-bindings", triggers)
        self.assertIn("not the `S` execution route", triggers)
        self.assertIn("../workstreams/sense-check.md#choose-the-check", triggers)
        self.assertIn("model-routing.yaml", triggers)


class WorkstreamDocumentTests(unittest.TestCase):
    def test_both_workstreams_parse_as_valid_otto_workstreams(self):
        for path in (TRIAGE, SYNC):
            with self.subTest(path=path.name):
                document = parse_document(SOURCE, path, package_config())
                self.assertEqual(document.kind, "workstream")
                self.assertTrue(document.skill)
                self.assertEqual(document.skill_name, "otto-" + path.stem)
                self.assertEqual(headings(document.body)[: len(STREAM_SECTIONS)],
                                 list(STREAM_SECTIONS))
                for name in STREAM_SECTIONS:
                    self.assertGreaterEqual(len(section(document.body, name)), 12)

    def test_triage_rubric_is_seven_first_match_steps(self):
        body = parse_document(SOURCE, TRIAGE, package_config()).body
        rubric = section(body, "The first-match rubric")
        self.assertEqual(re.findall(r"(?m)^(\d)\. ", rubric),
                         [str(number) for number in range(1, 8)])
        self.assertIn("first step that matches", body)

    def test_triage_calibrates_on_twenty_placements(self):
        body = parse_document(SOURCE, TRIAGE, package_config()).body
        calibration = section(body, "Calibrating the rubric")
        self.assertIn("twenty", calibration)
        self.assertIn("Weekly", calibration)
        self.assertIn("Two or more misfires", calibration)

    def test_sync_lands_as_three_ordered_pull_requests(self):
        body = parse_document(SOURCE, SYNC, package_config()).body
        pull_requests = section(body, "The three pull requests")
        for step in ("PR 1 — Pin bump", "PR 2 — Direct port, unfrozen",
                     "PR 3 — Safe overlay pilot"):
            self.assertIn(step, pull_requests)
        procedure = section(body, "Procedure")
        for phrase in ("Pin and API-break check", "Replacement audit",
                       "Reuse the rule-preservation split map",
                       "Verify every consumer, anchor and link",
                       "unfrozen", "relay"):
            self.assertIn(phrase, procedure)


class InventoryTests(unittest.TestCase):
    def test_the_whole_package_validates(self):
        self.assertEqual(validate_documents(SOURCE, package_config()), [])

    def test_new_documents_resolve_in_the_inventory(self):
        inventory = {doc.canonical_id: doc for doc in
                     discover_documents(SOURCE, package_config())}
        self.assertIn(ROLE_ID, inventory)
        self.assertIn(TRIAGE_ID, inventory)
        self.assertIn(SYNC_ID, inventory)
        self.assertEqual(inventory[ROLE_ID].owner, "initiative-lead")
        self.assertIn("initiative-lead", inventory[TRIAGE_ID].applies_to)
        self.assertIn("initiative-lead", inventory[SYNC_ID].applies_to)

    def test_skill_builder_emits_and_link_checks_all_three(self):
        # expected_packages rewrites every Otto link in the inventory, so a
        # broken link or renamed anchor fails here before any skill is written.
        packages = expected_packages(SOURCE, package_config())
        for name in ("otto-initiative-lead", "otto-programme-triage",
                     "otto-sync-guidance"):
            self.assertIn(name, packages)
        content = packages["otto-initiative-lead"][0]
        self.assertIn("name: otto-initiative-lead", content)
        self.assertIn("Programme triage", content)
        # The Initiative Lead inherits the Lead's audience, and its review
        # clauses land in two *named* sections. Assert each binding inside
        # its own section — never against the whole skill — so a dropped
        # section fails here instead of passing on a stray match elsewhere.
        binds = section(content, "Also binds you")
        self.assertIn("otto:operating-contract#review-and-promotion", binds)
        self.assertIn("otto:workstreams/queue-sweep", binds)
        settings = section(content, "Settings you use")
        self.assertIn("otto:settings#owner-holds", settings)
        self.assertNotIn("None.", settings)


class LinkTests(unittest.TestCase):
    def test_every_relative_link_and_anchor_in_the_new_documents_resolves(self):
        checked = 0
        for relative in NEW_DOCUMENTS:
            source = SOURCE / relative
            for raw in _LINK.findall(prose(source.read_text(encoding="utf-8"))):
                url = urlsplit(unquote(raw))
                if url.scheme or raw.startswith("//"):
                    continue
                self.assertFalse(url.path.startswith("/"), f"{relative}: {raw!r}")
                destination = source if not url.path else source.parent / url.path
                if url.path:
                    self.assertTrue(destination.exists(), f"{relative}: {raw!r} unresolved")
                if url.fragment:
                    self.assertTrue(destination.is_file())
                    anchors = {anchor for _, _, anchor in
                               markdown_heading_anchors(destination.read_text(encoding="utf-8"))}
                    self.assertIn(url.fragment, anchors, f"{relative}: {raw!r} missing heading")
                checked += 1
        self.assertGreaterEqual(checked, 8)

    def test_cross_links_from_the_existing_pages_resolve(self):
        self.assertIn("(initiative-lead.md)",
                      (SOURCE / LEADER).read_text(encoding="utf-8"))
        self.assertIn("(initiative-lead.md)",
                      (SOURCE / CHAIRMAN).read_text(encoding="utf-8"))
        scout = (SOURCE / SCOUT).read_text(encoding="utf-8")
        for identity in ("otto:roles/initiative-lead", "otto:workstreams/programme-triage"):
            self.assertIn(identity, _LINK.findall(prose(scout)))

    def test_role_page_names_no_workspace_or_product_noun(self):
        body = prose(parse_document(SOURCE, ROLE, package_config()).body).casefold()
        for noun in ("astrid", "banodoco", "peteromallet", "runpod"):
            self.assertNotIn(noun, body)


class PackagingTests(unittest.TestCase):
    def test_pyproject_patterns_cover_every_guidance_file_automatically(self):
        with (SOURCE / "pyproject.toml").open("rb") as stream:
            patterns = tomllib.load(stream)["tool"]["setuptools"]["package-data"]["otto._assets"]
        packaged = set()
        for pattern in patterns:
            packaged.update(p.relative_to(SOURCE) for p in SOURCE.glob(pattern) if p.is_file())
        for relative in NEW_DOCUMENTS:
            self.assertIn(relative, packaged)
        # The glob is the contract: every authored guidance file is packaged.
        authored = {p.relative_to(SOURCE) for p in (SOURCE / "guidance").rglob("*") if p.is_file()}
        self.assertLessEqual(authored, packaged)


if __name__ == "__main__":
    unittest.main()
