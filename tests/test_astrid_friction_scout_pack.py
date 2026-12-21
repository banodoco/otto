"""Contract test for the provisional Astrid friction-scout pack.

The pack is authored at the repository root rather than under ``otto/`` because
PK-3 of ``dev/projects/interoperable-packs`` creates the pure ``otto/packs.py``
module there, which an ``otto/packs/`` package would shadow; PK-14
(``packs/desloppify/``) and PK-17 (``packs/cost-accounting/``) fix the same
repository-root ``packs/`` layout.
"""
from pathlib import Path
from urllib.parse import unquote, urlsplit
import re
import tomllib
import unittest

from otto.markdown import headings, markdown_heading_anchors
from otto.skills import SkillConfig
from otto.skills.documents import discover_documents, parse_document, validate_documents

ROOT = Path(__file__).resolve().parents[1]
RELATIVE_PACK = Path("packs") / "astrid-friction-scout"
PACK = ROOT / RELATIVE_PACK
CONFIG = SkillConfig("astrid-friction-scout-", RELATIVE_PACK, Path(".generated/skills"))

FILES = (
    "pack.toml",
    "README.md",
    "workstreams/scout-friction.md",
    "workstreams/supervise-battle-test.md",
    "references/friction-log.md",
    "references/routing-matrix.md",
    "references/battle-test-brief-template.md",
    "examples/minkhole-r18-walkthrough.md",
)
WORKSTREAM = RELATIVE_PACK / "workstreams" / "scout-friction.md"
BATTLE_TEST = RELATIVE_PACK / "workstreams" / "supervise-battle-test.md"
WORKSTREAMS = (WORKSTREAM, BATTLE_TEST)
BRIEF_TEMPLATE = RELATIVE_PACK / "references" / "battle-test-brief-template.md"
SECTIONS = ("When to use", "Outcome", "Inputs", "Procedure", "Completion")

# The decided provisional v1 surface (interoperable-packs plan, outcome 11).
# PK-1 owns the ratified contract, so an unratified key fails loudly here.
MANIFEST_KEYS = {"version", "applies_to", "requires"}
CAPABILITIES = ["releases", "checks", "boards"]

_LINK = re.compile(r"!?\[[^\]]*\]\(\s*([^)\s]+)")


def prose(text: str) -> str:
    """Drop fenced code blocks, so an example never contributes a link."""
    kept: list[str] = []
    fence: str | None = None
    for line in text.splitlines():
        marker = re.match(r"[ ]{0,3}(`{3,}|~{3,})", line)
        if fence is None:
            if marker:
                fence = marker.group(1)
                continue
        elif marker and marker.group(1)[0] == fence[0] and len(marker.group(1)) >= len(fence):
            fence = None
            continue
        else:
            continue
        kept.append(line)
    return "\n".join(kept)


class ManifestTests(unittest.TestCase):
    def test_manifest_parses_with_only_the_decided_keys(self):
        manifest = tomllib.loads((PACK / "pack.toml").read_text(encoding="utf-8"))
        self.assertEqual(set(manifest), MANIFEST_KEYS)
        self.assertEqual(manifest["version"], 1)
        self.assertEqual(manifest["applies_to"], ["software"])
        self.assertEqual(set(manifest["requires"]), {"capabilities"})
        self.assertEqual(manifest["requires"]["capabilities"], CAPABILITIES)


class DocumentTests(unittest.TestCase):
    def test_the_pack_holds_exactly_the_declared_files(self):
        for name in FILES:
            with self.subTest(name=name):
                self.assertTrue((RELATIVE_PACK / name).is_file())

    def test_every_workstream_is_a_valid_otto_workstream(self):
        for path in WORKSTREAMS:
            with self.subTest(name=path.name):
                document = parse_document(ROOT, path, CONFIG)
                self.assertEqual(document.kind, "workstream")
                self.assertEqual(document.skill_name,
                                 "astrid-friction-scout-" + path.stem)
                self.assertEqual(headings(document.body)[: len(SECTIONS)], list(SECTIONS))

    def test_supervise_battle_test_names_its_owner_audience_and_exact_sections(self):
        document = parse_document(ROOT, BATTLE_TEST, CONFIG)
        self.assertEqual(document.skill_name, "astrid-friction-scout-supervise-battle-test")
        self.assertEqual(document.parent, "otto:workstreams/improve")
        self.assertEqual(document.applies_to, ("leader", "orchestrator", "manager"))
        self.assertEqual(headings(document.body), list(SECTIONS))

    def test_supervise_battle_test_is_parented_in_the_workstream_graph(self):
        inventory = discover_documents(ROOT, CONFIG)
        document = next(doc for doc in inventory if doc.path == ROOT / BATTLE_TEST)
        self.assertEqual(document.parent_id, "otto:workstreams/improve")
        parent = next(doc for doc in inventory if doc.canonical_id == "otto:workstreams/improve")
        self.assertIn(document.canonical_id, parent.children)

    def test_no_workstream_escapes_this_test(self):
        declared = {path.relative_to(RELATIVE_PACK).as_posix() for path in WORKSTREAMS}
        found = {path.relative_to(RELATIVE_PACK).as_posix()
                 for path in (RELATIVE_PACK / "workstreams").glob("*.md")}
        self.assertEqual(found, declared)

    def test_every_pack_document_passes_the_real_validator(self):
        self.assertEqual(validate_documents(ROOT, CONFIG), [])

    def test_battle_test_brief_template_is_a_valid_reference_document(self):
        document = parse_document(ROOT, BRIEF_TEMPLATE, CONFIG)
        self.assertEqual(document.kind, "reference")
        self.assertFalse(document.skill)
        self.assertIsNone(document.skill_name)
        self.assertEqual(headings(document.body), [
            "The four-step escalation ladder",
            "The hand-off contract",
            "The programmatic-first check",
            "Isolating a parallel run",
            "The brief skeleton",
        ])
        self.assertEqual(headings(document.body, 3), [
            "Rung 1: native Astrid tools first",
            "Rung 2: build or extend a custom pack",
            "Rung 3: custom code, with the pack limitation named",
            "Rung 4: reflect continuously and log every friction",
        ])

    def test_battle_test_brief_template_carries_the_ladder_the_hand_off_and_the_check(self):
        body = parse_document(ROOT, BRIEF_TEMPLATE, CONFIG).body
        for phrase in ("Native Astrid tools first", "pack.yaml",
                       "python3 -m astrid.core.pack.cli validate", "STATE.md",
                       "~/work/<project>/STATE.md", "--resume-job", "omp-upload",
                       "frictions.md", "agent_mistake", "programmatic"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, body)

    def test_supervise_battle_test_integrates_the_ladder_and_parallel_supervision(self):
        body = parse_document(ROOT, BATTLE_TEST, CONFIG).body
        self.assertIn("the battle-test brief template", body)
        for phrase in ("Native Astrid tools first", "pack.yaml", "schema gap",
                       "--resume-job", "STATE.md", "~/work/<project>/", "Fleet busy",
                       "Roll the frictions up"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, body)


class LinkTests(unittest.TestCase):
    def test_relative_links_resolve_to_real_files_and_headings(self):
        checked = 0
        for path in sorted(RELATIVE_PACK.rglob("*.md")):
            source = ROOT / path
            for raw in _LINK.findall(prose(source.read_text(encoding="utf-8"))):
                url = urlsplit(unquote(raw))
                if url.scheme or raw.startswith("//"):
                    continue
                self.assertFalse(url.path.startswith("/"), f"{path}: {raw!r} must be relative")
                destination = source if not url.path else source.parent / url.path
                if url.path:
                    self.assertTrue(destination.exists(), f"{path}: {raw!r} does not resolve")
                if url.fragment:
                    self.assertTrue(destination.is_file(), f"{path}: {raw!r} cannot carry a heading anchor")
                    anchors = {anchor for _, _, anchor in
                               markdown_heading_anchors(destination.read_text(encoding="utf-8"))}
                    self.assertIn(url.fragment, anchors, f"{path}: {raw!r} names a missing heading")
                checked += 1
        self.assertGreaterEqual(checked, 10, "the pack should link its own files")


class LayoutTests(unittest.TestCase):
    def test_pack_keeps_the_repository_root_layout(self):
        self.assertEqual(RELATIVE_PACK.parts, ("packs", "astrid-friction-scout"))

    def test_pack_does_not_shadow_the_otto_packs_module(self):
        # PK-3 creates otto/packs.py; an otto/packs/ package would shadow it.
        self.assertFalse((ROOT / "otto" / "packs").exists())
        self.assertEqual(RELATIVE_PACK.parts[0], "packs")


if __name__ == "__main__":
    unittest.main()
