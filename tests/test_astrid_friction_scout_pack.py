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
ROUTING = RELATIVE_PACK / "references" / "routing-matrix.md"
FRONT_DOOR = "banodoco/astrid-dev/issues/5476"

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


class FrontDoorTests(unittest.TestCase):
    """The #714 landing plus Astra's targeted polish: one addressed REQUEST, no inputs.md.

    #714 already sent cross-release findings to the single front door. The polish
    closes the remaining gap: resolve the active Initiative Lead board dynamically
    (verifying #5476 only as a fallback, never from a ``board:`` title prefix),
    file and reconcile every friction id as found, and replace the multi-board
    broadcast with one addressed ``type: REQUEST``.
    """

    def _bodies(self) -> dict[Path, str]:
        return {path: parse_document(ROOT, path, CONFIG).body
                for path in (WORKSTREAM, ROUTING)}

    def test_no_document_instructs_a_write_into_plan_inputs(self):
        # A plan's inputs file is its owner's record, never a scout's target: every
        # remaining mention must be the prohibition, and no document may list it as
        # one of the record tracks a pass keeps.
        for path, body in self._bodies().items():
            with self.subTest(path=path.name):
                self.assertNotIn("the plan inputs", body)
            for line in prose(body).splitlines():
                if "inputs.md" in line:
                    with self.subTest(path=path.name, line=line[:60]):
                        self.assertIn("never", line.lower())

    def test_the_hand_off_is_one_addressed_request_never_a_broadcast(self):
        for path, body in self._bodies().items():
            with self.subTest(path=path.name):
                self.assertIn("type: REQUEST", body)
                self.assertIn("`type: NOTE`", body)
        self.assertIn("rather than a broadcast", self._bodies()[WORKSTREAM])

    def test_the_front_door_links_its_fallback_without_a_title_prefix(self):
        for path, body in self._bodies().items():
            with self.subTest(path=path.name):
                self.assertIn(FRONT_DOOR, body)
                self.assertIn("title prefix alone", body)

    def test_the_workstream_resolves_the_board_dynamically_and_files_as_found(self):
        body = self._bodies()[WORKSTREAM]
        for phrase in ("otto board health --json", "relay-cli board read",
                       "relay-cli lead-digest", "file as you find"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, body)
        self.assertIn("every friction id reconciles to a filed-issue link or an explicit reason", body)

    def test_the_workstream_expects_the_six_receipt_backed_outcomes(self):
        body = self._bodies()[WORKSTREAM]
        for phrase in ("existing project", "bug sweep", "new idea", "another workspace",
                       "Waiting on:", "Recheck:", "If still stuck:",
                       "later backlog", "close with reason"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, body)

    def test_immediate_harm_keeps_its_release_contribution_route(self):
        for path, body in self._bodies().items():
            with self.subTest(path=path.name):
                self.assertIn("release-contribution.md", body)
                self.assertIn("harm", body)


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
        # PK-3 moved otto/packs.py to otto/pack_cli.py, and the P3-4 GO
        # co-locates the first-party packs under otto/packs/**: that directory
        # is intended, and this repo-root example pack (packs/<name>) stays a
        # distinct path from otto/packs/<id> — neither shadows the other.
        first_party = (ROOT / "otto" / "packs").resolve()
        example = (ROOT / RELATIVE_PACK).resolve()
        self.assertTrue(first_party.is_dir(), "otto/packs is the first-party pack directory")
        self.assertEqual(RELATIVE_PACK.parts[0], "packs")
        self.assertNotEqual(first_party, example.parent)


if __name__ == "__main__":
    unittest.main()
