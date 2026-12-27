"""The workspace-scope Lead's two shared workstreams land as valid Otto guidance.

There is one ``Lead`` role, and its workspace-scope title — the *Initiative
Lead* — is defined by ``guidance/roles/leader.md#scope`` and carried by two
shared workstreams: ``programme-triage`` and ``sync-guidance``. This test pins
the structural contract — parse, audience, inventory, links and generated
skills — through the real ``otto.skills`` readers rather than a private parser,
and leaves the prose to review.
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

TRIAGE = Path("guidance/workstreams/programme-triage.md")
SYNC = Path("guidance/workstreams/sync-guidance.md")
WORKSTREAMS = (TRIAGE, SYNC)

TRIAGE_ID = "otto:workstreams/programme-triage"
SYNC_ID = "otto:workstreams/sync-guidance"

STREAM_SECTIONS = ("When to use", "Outcome", "Inputs", "Procedure", "Completion")
TRIAGE_AUDIENCE = ("leader",)
SYNC_AUDIENCE = ("leader", "orchestrator", "chairman")
ROLE_STEMS = {"chairman", "initiative-lead", "leader", "manager", "mr-backstop",
              "orchestrator", "qualifier", "worker"}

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


class WorkstreamDocumentTests(unittest.TestCase):
    def test_both_workstreams_parse_as_valid_otto_workstreams(self):
        for path in WORKSTREAMS:
            with self.subTest(path=path.name):
                document = parse_document(SOURCE, path, package_config())
                self.assertEqual(document.kind, "workstream")
                self.assertTrue(document.skill)
                self.assertEqual(document.skill_name, "otto-" + path.stem)
                self.assertEqual(headings(document.body)[: len(STREAM_SECTIONS)],
                                 list(STREAM_SECTIONS))
                for name in STREAM_SECTIONS:
                    self.assertTrue(section(document.body, name).strip())

    def test_each_workstream_declares_its_own_audience(self):
        # A shared workstream carries its audience in ``applies_to``; the Lead
        # is the workspace-scope owner of both, and there is no extra role.
        self.assertEqual(
            parse_document(SOURCE, TRIAGE, package_config()).applies_to, TRIAGE_AUDIENCE)
        self.assertEqual(
            parse_document(SOURCE, SYNC, package_config()).applies_to, SYNC_AUDIENCE)


class InventoryTests(unittest.TestCase):
    def test_the_whole_package_validates(self):
        self.assertEqual(validate_documents(SOURCE, package_config()), [])

    def test_workstreams_resolve_in_the_inventory(self):
        inventory = {doc.canonical_id: doc for doc in
                     discover_documents(SOURCE, package_config())}
        self.assertIn(TRIAGE_ID, inventory)
        self.assertIn(SYNC_ID, inventory)
        self.assertIsNone(inventory[TRIAGE_ID].owner)
        self.assertIsNone(inventory[SYNC_ID].owner)
        self.assertEqual(inventory[TRIAGE_ID].applies_to, TRIAGE_AUDIENCE)
        self.assertEqual(inventory[SYNC_ID].applies_to, SYNC_AUDIENCE)

    def test_every_declared_role_document_is_present_and_validated(self):
        # Every role stem, including the workspace-scope Initiative Lead and the
        # steward roles, has exactly one role document; discovery is exhaustive.
        roles = {doc.relative.stem for doc in discover_documents(SOURCE, package_config())
                 if doc.kind == "role"}
        self.assertEqual(roles, ROLE_STEMS)
        self.assertTrue((SOURCE / "guidance/roles/initiative-lead.md").exists())
        self.assertTrue((SOURCE / "guidance/roles/qualifier.md").exists())
        self.assertTrue((SOURCE / "guidance/roles/mr-backstop.md").exists())

    def test_skill_builder_emits_and_link_checks_both_workstreams(self):
        # expected_packages rewrites every Otto link in the inventory, so a
        # broken link or renamed anchor fails here before any skill is written.
        packages = expected_packages(SOURCE, package_config())
        for name in ("otto-programme-triage", "otto-sync-guidance"):
            self.assertIn(name, packages)


class LinkTests(unittest.TestCase):
    def test_every_relative_link_and_anchor_in_the_new_documents_resolves(self):
        checked = 0
        for relative in WORKSTREAMS:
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
        # The canonical definition is the Lead's scope section; the scout pack
        # reads it and the programme triage route by qualified identity.
        self.assertIn("(../workstreams/programme-triage.md)",
                      (SOURCE / LEADER).read_text(encoding="utf-8"))
        self.assertIn("(leader.md#scope)",
                      (SOURCE / CHAIRMAN).read_text(encoding="utf-8"))
        scout = _LINK.findall(prose((SOURCE / SCOUT).read_text(encoding="utf-8")))
        for identity in ("otto:roles/leader#scope", "otto:workstreams/programme-triage"):
            self.assertIn(identity, scout)

    def test_both_pages_name_no_workspace_or_product_noun(self):
        for relative in WORKSTREAMS:
            body = prose(parse_document(SOURCE, relative, package_config()).body).casefold()
            for noun in ("astrid", "banodoco", "peteromallet", "runpod"):
                self.assertNotIn(noun, body)


class PackagingTests(unittest.TestCase):
    def test_pyproject_patterns_cover_every_guidance_file_automatically(self):
        with (SOURCE / "pyproject.toml").open("rb") as stream:
            patterns = tomllib.load(stream)["tool"]["setuptools"]["package-data"]["otto._assets"]
        packaged = set()
        for pattern in patterns:
            packaged.update(p.relative_to(SOURCE) for p in SOURCE.glob(pattern) if p.is_file())
        for relative in WORKSTREAMS:
            self.assertIn(relative, packaged)
        # The glob is the contract: every authored guidance file is packaged.
        authored = {p.relative_to(SOURCE) for p in (SOURCE / "guidance").rglob("*") if p.is_file()}
        self.assertLessEqual(authored, packaged)


if __name__ == "__main__":
    unittest.main()
