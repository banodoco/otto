"""MA-8 — the pinned software routing default and the workspace-local table.

The delivery pack ships one versioned routing default as a declared
contribution of its ``software`` organisation template
(``otto/packs/delivery/pack.toml``), read through the one pack loader. Nothing
in it activates on its own: a workspace materializes its own
``model-routing.yaml`` from those bytes (``otto.runtime.routing``) and every
reader — brief rendering, ``sync-omp``, the CLI and ``otto check`` — then reads
that one document.

These cases drive the resolution: inherit follows a newly accepted default,
customizing one field keeps it while unrelated inherited fields advance,
resetting reveals the default, replacing stands a complete table alone, a
broken reference is refused before anything is written, and a legacy full file
is read exactly as it always was.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from otto import (
    bootstrap,  # noqa: F401  (the composition root otto.checks reads)
    checks,
    templates,
)
from otto.config import load_workspace
from otto.core.resources import PACKS_ROOT
from otto.pack_manifest import declared_items, load_pack
from otto.runtime import brief, routing

REPO = Path(__file__).resolve().parents[1]
#: The one declared routing default of the ``software`` organisation template.
DECLARED = "routing/software-model-routing.yaml"
#: The ten-field canonical binding every route entry normalizes to.
CANONICAL_FIELDS = {"role", "model", "provider", "model_id", "effort", "transport",
                    "delegate_to", "read_only", "independent", "use_for"}
#: The four rubric bands a routing document must name.
BANDS = ("N", "X", "S", "T")
CONFIG = ('version = 1\n\n[workspace]\nname = "pinned-routing-fixture"\n'
          'skill_namespace = "pinned-routing-fixture-"\n')


def pinned_default() -> dict:
    """The template's declared default, as the pack contract reads it."""
    return templates.pinned_routing("software")


def reissue(pinned: dict, changes: dict, *, version: str | None = None) -> routing.RoutingDefault:
    """The same declared default one release on: named fields moved, same version."""
    table = routing.parse_routing_yaml(pinned["text"])
    for path, value in changes.items():
        section, name, attribute = path.split(".", 2)
        table[section][name][attribute] = value
    text = routing.render_routing_yaml(table)
    return routing.RoutingDefault(
        text=text, pack=pinned["pack"], template=pinned["template"],
        version=pinned["version"] if version is None else version,
        digest=hashlib.sha256(text.encode("utf-8")).hexdigest())


def reissued(pinned: dict, path: str, value, *, version: str | None = None) -> routing.RoutingDefault:
    """The same declared default with one field changed."""
    return reissue(pinned, {path: value}, version=version)


def explicit_paths(table) -> list[str]:
    """The field paths the document's provenance header sets for the workspace."""
    header = table[routing.SOURCE_KEY] or {}
    return sorted(path for path in header if path not in routing.SOURCE_KEYS)


class PinnedDefaultTests(unittest.TestCase):
    """The default is declared pack data, read through the one loader."""

    def setUp(self):
        self.pinned = pinned_default()
        self.table = routing.parse_routing_yaml(self.pinned["text"])

    def test_the_software_template_declares_one_routing_default(self):
        self.assertEqual(templates.organisation_templates()["software"].routing, DECLARED)

    def test_the_default_is_read_from_the_pack_that_declares_it(self):
        path = PACKS_ROOT / "delivery" / DECLARED
        raw = path.read_bytes()
        self.assertEqual(self.pinned["pack"], "delivery")
        self.assertEqual(self.pinned["template"], "software")
        self.assertEqual(self.pinned["source"], DECLARED)
        self.assertEqual(self.pinned["version"], "1")
        self.assertEqual(self.pinned["digest"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(self.pinned["text"], raw.decode("utf-8"))

    def test_a_template_that_declares_no_default_is_refused_by_name(self):
        with self.assertRaises(ValueError) as caught:
            templates.pinned_routing("hub")
        self.assertIn("declares no routing default", str(caught.exception))

    def test_the_default_carries_the_bands_and_the_canonical_binding(self):
        table = routing.load_routing(data=self.pinned["text"])
        self.assertEqual(routing.missing_required_routes(table), [])
        self.assertLessEqual(set(BANDS), set(table["routes"]))
        for name, entry in table["routes"].items():
            self.assertEqual(set(entry), CANONICAL_FIELDS, name)
        self.assertIn(table["default_route"], table["routes"])
        for role, route in table["defaults_by_role"].items():
            self.assertIn(route, table["routes"], role)

    def test_the_default_carries_no_billing_preference_or_credential(self):
        # The schema itself is the guard: a top-level key and a route field this
        # module does not declare are refused, so no billing preference, rail,
        # account or credential can travel inside the default unnoticed.
        self.assertLessEqual(set(self.table), set(routing.TOP_LEVEL_KEYS))
        for name, entry in self.table["routes"].items():
            self.assertLessEqual(set(entry), set(routing.ROUTE_FIELDS), name)
        for alias, value in self.table["aliases"].items():
            self.assertNotIn(" ", value, alias)

    def test_the_default_stays_inert_until_a_workspace_materializes_it(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            templates.organisation_templates()
            pinned_default()
            self.assertEqual(sorted(path.name for path in root.iterdir()), [])
            # Nothing is loaded for a workspace that has no document of its own.
            with patch.object(Path, "home", staticmethod(lambda: root)):
                self.assertIsNone(routing.find_routing_file(workspace=root, env={}))
                self.assertIsNone(routing.optional_routing(workspace=root, env={}))
        # The declaration is data, not a second selection surface.
        declared = {item["id"] for item in declared_items(load_pack(PACKS_ROOT / "delivery"))}
        self.assertNotIn("routing", declared)


class InheritanceTests(unittest.TestCase):
    """Inherit, customize, reset and replace, from the pinned default."""

    def setUp(self):
        self.pinned = pinned_default()
        self.table = routing.parse_routing_yaml(self.pinned["text"])
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        (self.workspace / "otto.toml").write_text(CONFIG, encoding="utf-8")

    def later(self) -> routing.RoutingDefault:
        """The accepted default one release on: two routes moved, same version."""
        effort = self.table["routes"]["N"]["effort"]
        return reissue(self.pinned, {
            "routes.S.model": self.table["routes"]["X"]["model"],
            "routes.N.effort": "low" if effort != "low" else "high"})

    def document(self) -> dict:
        """The workspace's own document, exactly as it stands."""
        return routing.parse_routing_yaml((self.workspace / routing.DEFAULT_FILENAME)
                                          .read_text(encoding="utf-8"))

    def test_inherit_follows_an_updated_default(self):
        routing.materialize_routing(self.workspace, self.pinned, intent="inherit")
        before = routing.resolve_model("S", workspace=self.workspace)
        later = self.later()
        # The version label is unchanged; the content digest is what moves.
        self.assertEqual(later.version, self.pinned["version"])
        self.assertNotEqual(later.digest, self.pinned["digest"])
        routing.materialize_routing(self.workspace, later)
        after = routing.resolve_model("S", workspace=self.workspace)
        self.assertNotEqual(before, after)
        self.assertEqual(after, routing.load_routing(data=later.text)["routes"]["S"]["model"])
        self.assertEqual(routing.load_routing(workspace=self.workspace)[routing.SOURCE_KEY]["digest"],
                         later.digest)

    def test_customizing_one_field_keeps_it_while_other_fields_advance(self):
        pinned_model = self.table["routes"]["S"]["model"]
        routing.materialize_routing(self.workspace, self.pinned, intent="customize",
                                    explicit={"routes.S.model": pinned_model})
        later = self.later()
        routing.materialize_routing(self.workspace, later)
        table = routing.load_routing(workspace=self.workspace)
        # The explicit field keeps the value the workspace set, even though the
        # default it was copied from has moved on.
        self.assertEqual(table["routes"]["S"]["model"],
                         routing.load_routing(data=self.pinned["text"])["routes"]["S"]["model"])
        self.assertEqual(table["routes"]["S"]["model"],
                         routing.load_routing(data=self.pinned["text"])["aliases"][pinned_model])
        # An unrelated inherited field advances to the newly accepted default.
        self.assertEqual(table["routes"]["N"]["effort"],
                         routing.load_routing(data=later.text)["routes"]["N"]["effort"])
        self.assertEqual(table[routing.SOURCE_KEY]["intent"], "customize")
        self.assertEqual(explicit_paths(table), ["routes.S.model"])

    def test_resetting_a_field_reveals_the_current_default(self):
        routing.materialize_routing(self.workspace, self.pinned, intent="customize",
                                    explicit={"routes.S.model": self.table["routes"]["S"]["model"],
                                              "routes.N.effort": self.table["routes"]["N"]["effort"]})
        later = self.later()
        routing.materialize_routing(self.workspace, later, explicit={"routes.N.effort":
                                                                     self.table["routes"]["N"]["effort"]})
        table = routing.load_routing(workspace=self.workspace)
        # The reset field follows the accepted default again; the kept one does not.
        self.assertEqual(table["routes"]["S"]["model"],
                         routing.load_routing(data=later.text)["routes"]["S"]["model"])
        self.assertEqual(table["routes"]["N"]["effort"],
                         routing.load_routing(data=self.pinned["text"])["routes"]["N"]["effort"])
        self.assertEqual(explicit_paths(table), ["routes.N.effort"])

    def test_replace_keeps_a_complete_standalone_table_until_inheritance(self):
        routing.materialize_routing(self.workspace, self.pinned, intent="inherit")
        local = self.document()
        local["routes"]["S"]["model"] = local["routes"]["T"]["model"]
        (self.workspace / routing.DEFAULT_FILENAME).write_text(
            routing.render_routing_yaml(local), encoding="utf-8")
        later = self.later()
        plan = routing.materialize_routing(self.workspace, later, intent="replace")
        self.assertEqual(plan.intent, "replace")
        table = routing.load_routing(workspace=self.workspace)
        self.assertEqual(routing.missing_required_routes(table), [])
        self.assertEqual(table["routes"]["S"]["model"],
                         routing.load_routing(data=pinned_default()["text"])["routes"]["T"]["model"])
        self.assertEqual(table[routing.SOURCE_KEY]["intent"], "replace")
        # Restoring inheritance is explicit, and then the default decides again.
        routing.materialize_routing(self.workspace, later, intent="inherit")
        restored = routing.load_routing(workspace=self.workspace)
        self.assertEqual(restored["routes"]["S"]["model"],
                         routing.load_routing(data=later.text)["routes"]["S"]["model"])

    def test_a_plan_reports_the_local_table_and_its_edits_without_writing(self):
        routing.materialize_routing(self.workspace, self.pinned, intent="inherit")
        target = self.workspace / routing.DEFAULT_FILENAME
        local = self.document()
        local["routes"]["S"]["model"] = self.table["routes"]["X"]["model"]
        target.write_text(routing.render_routing_yaml(local), encoding="utf-8")
        before = target.read_bytes()
        plan = routing.plan_routing(self.workspace, self.pinned, intent="customize",
                                    explicit={"routes.S.model": self.table["routes"]["X"]["model"]})
        self.assertEqual(target.read_bytes(), before, "planning writes nothing")
        self.assertEqual(plan.intent, "customize")
        self.assertEqual(plan.local_edits, ("routes.S.model",))
        self.assertEqual(plan.previous["routes"]["S"]["model"],
                         self.table["routes"]["X"]["model"])
        self.assertEqual(plan.to_dict(), {
            "path": str(target), "intent": "customize",
            "source": {"pack": self.pinned["pack"], "template": self.pinned["template"],
                       "version": self.pinned["version"], "digest": self.pinned["digest"]},
            "explicit": [["routes.S.model", self.table["routes"]["X"]["model"]]],
            "local_edits": ["routes.S.model"], "before": plan.before, "changed": True})

    def test_a_custom_route_declared_purely_in_yaml_resolves(self):
        alias = self.table["routes"]["N"]["model"]
        routing.materialize_routing(
            self.workspace, self.pinned, intent="customize",
            explicit={"routes.video_qa.model": alias,
                      "routes.video_qa.use_for": "Video review"})
        table = routing.load_routing(workspace=self.workspace)
        self.assertEqual(table["routes"]["video_qa"]["model"],
                         routing.load_routing(data=self.pinned["text"])["aliases"][alias])
        self.assertEqual(routing.resolve_model("video_qa", workspace=self.workspace),
                         table["routes"]["video_qa"]["model"])
        self.assertEqual(table["routes"]["video_qa"]["use_for"], "Video review")
        # The route survives the next accepted default, because the workspace
        # set it itself.
        routing.materialize_routing(self.workspace, self.later())
        self.assertEqual(routing.resolve_model("video_qa", workspace=self.workspace),
                         routing.load_routing(data=self.pinned["text"])["aliases"][alias])


class RefusalTests(unittest.TestCase):
    """Every broken reference is refused before a byte is written."""

    def setUp(self):
        self.pinned = pinned_default()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.target = self.workspace / routing.DEFAULT_FILENAME

    def refuse(self, **keywords) -> str:
        with self.assertRaises(ValueError) as caught:
            routing.materialize_routing(self.workspace, self.pinned, **keywords)
        self.assertFalse(self.target.exists(), "a refusal must write nothing")
        return str(caught.exception)

    def test_a_dangling_alias_reference_is_refused(self):
        message = self.refuse(intent="customize", explicit={"routes.S.model": "ghost"})
        self.assertIn("routes.S.model", message)
        self.assertIn("ghost", message)

    def test_an_invalid_role_default_is_refused(self):
        message = self.refuse(intent="customize", explicit={"defaults_by_role.worker": "absent"})
        self.assertIn("defaults_by_role.worker", message)
        self.assertIn("absent", message)

    def test_an_ambiguous_or_unresolvable_field_path_is_refused(self):
        message = self.refuse(intent="customize", explicit={"routes.S": "a/b"})
        self.assertIn("routes.S", message)
        message = self.refuse(intent="customize", explicit={"colour": "red"})
        self.assertIn("colour", message)
        message = self.refuse(intent="customize", explicit={"routes.S.colour": "red"})
        self.assertIn("routes.S.colour", message)

    def test_an_unknown_intent_is_refused(self):
        self.assertIn("intent", self.refuse(intent="maybe"))

    def test_a_header_naming_another_pack_or_template_is_refused(self):
        routing.materialize_routing(self.workspace, self.pinned, intent="inherit")
        before = self.target.read_bytes()
        other = routing.RoutingDefault(text=self.pinned["text"], pack="other",
                                       template="software", version="1",
                                       digest=self.pinned["digest"])
        with self.assertRaises(ValueError) as caught:
            routing.materialize_routing(self.workspace, other)
        self.assertIn("other/software", str(caught.exception))
        self.assertEqual(self.target.read_bytes(), before)

    def test_an_edited_document_is_refused_until_the_caller_decides(self):
        routing.materialize_routing(self.workspace, self.pinned, intent="inherit")
        target = self.target
        was = self.pinned_table()["routes"]["N"]["use_for"]
        edited = f"{was} (edited locally)"
        target.write_text(target.read_text(encoding="utf-8").replace(
            json.dumps(was), json.dumps(edited)), encoding="utf-8")
        self.assertEqual(routing.load_routing(workspace=self.workspace)["routes"]["N"]["use_for"],
                         edited)
        with self.assertRaises(ValueError) as caught:
            routing.materialize_routing(self.workspace, self.pinned)
        self.assertIn("edited since it was materialized", str(caught.exception))
        # The caller's decision is what applies; the edit is neither silently
        # lost nor silently kept.
        plan = routing.materialize_routing(self.workspace, self.pinned, intent="customize",
                                           explicit={"routes.N.use_for": edited})
        self.assertEqual(plan.table["routes"]["N"]["use_for"], edited)

    def pinned_table(self) -> dict:
        """The pinned default as the reader normalizes it."""
        return routing.load_routing(data=self.pinned["text"])


class LegacyDocumentTests(unittest.TestCase):
    """A workspace document with no provenance is read exactly as before."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.workspace = Path(directory.name).resolve() / "workspace"
        self.workspace.mkdir()
        self.text = (REPO / "dev" / "model-routing.yaml").read_text(encoding="utf-8")
        (self.workspace / routing.DEFAULT_FILENAME).write_text(self.text, encoding="utf-8")

    def test_a_standalone_file_resolves_with_no_provenance_header(self):
        table = routing.load_routing(workspace=self.workspace)
        self.assertIsNone(table[routing.SOURCE_KEY])
        self.assertEqual(routing.resolve_model("S", workspace=self.workspace),
                         table["routes"]["S"]["model"])
        self.assertEqual(routing.find_routing_file(workspace=self.workspace),
                         self.workspace / routing.DEFAULT_FILENAME)

    def test_adopting_a_standalone_file_needs_an_explicit_intent(self):
        before = (self.workspace / routing.DEFAULT_FILENAME).read_bytes()
        with self.assertRaises(ValueError) as caught:
            routing.materialize_routing(self.workspace, pinned_default())
        self.assertIn("records no provenance", str(caught.exception))
        self.assertEqual((self.workspace / routing.DEFAULT_FILENAME).read_bytes(), before)


class ReaderAgreementTests(unittest.TestCase):
    """One effective table, read by every consumer, in every workspace."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.pinned = pinned_default()
        self.table = routing.parse_routing_yaml(self.pinned["text"])

    def workspace(self, name: str) -> Path:
        root = self.root / name
        root.mkdir()
        (root / "otto.toml").write_text(CONFIG, encoding="utf-8")
        return root

    def findings(self, root: Path) -> list[str]:
        registry = checks.workspace_registry(load_workspace(root))
        entry = next(item for item in registry if item.id == "model-routing")
        return entry.run(checks.Context(root))

    def cli(self, *args) -> tuple[int, dict]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = routing.main([str(arg) for arg in args])
        return code, json.loads(out.getvalue())

    def test_every_reader_reads_the_one_effective_table(self):
        workspace = self.workspace("one")
        routing.materialize_routing(workspace, self.pinned, intent="customize",
                                    explicit={"routes.S.model": self.table["routes"]["X"]["model"]})
        expected = routing.load_routing(workspace=workspace)["routes"]["S"]["model"]
        # The brief renderer's reader.
        self.assertEqual(brief.load_model_routes(workspace=workspace)["S"], expected)
        # The module CLI, run the way a consumer runs it.
        code, payload = self.cli("--workspace", workspace, "--json")
        self.assertEqual(code, 0)
        self.assertEqual(payload["routes"]["S"]["model"], expected)
        self.assertEqual(payload[routing.SOURCE_KEY]["pack"], "delivery")
        # The OMP mirror.
        agents = self.root / "agents"
        agents.mkdir()
        (agents / "worker.md").write_text('---\nmodel: "@S"\n---\n\n# Worker\n', encoding="utf-8")
        config = self.root / "config.yml"
        report = routing.sync_omp_config(workspace=workspace, config=config, agents_dir=agents)
        self.assertEqual(report["managed"]["S"], expected)
        # otto check's own model-routing assertion, over the same file.
        self.assertEqual(self.findings(workspace), [])

    def test_two_workspaces_on_one_host_keep_their_own_tables(self):
        first, second = self.workspace("team-one"), self.workspace("team-two")
        for workspace in (first, second):
            routing.materialize_routing(workspace, self.pinned, intent="inherit")
        routing.materialize_routing(second, self.pinned, intent="customize",
                                    explicit={"routes.S.model": self.table["routes"]["X"]["model"]})
        self.assertNotEqual(routing.resolve_model("S", workspace=first),
                            routing.resolve_model("S", workspace=second))
        self.assertEqual(routing.resolve_model("S", workspace=first),
                         routing.load_routing(data=self.pinned["text"])["routes"]["S"]["model"])
        # An unrelated accepted change advances both; only one team's S is local.
        later = reissued(self.pinned, "routes.N.effort", "low")
        for workspace in (first, second):
            routing.materialize_routing(workspace, later)
        for workspace in (first, second):
            table = routing.load_routing(workspace=workspace)
            self.assertEqual(table["routes"]["N"]["effort"],
                             routing.load_routing(data=later.text)["routes"]["N"]["effort"])
            self.assertEqual(self.findings(workspace), [])
        self.assertEqual(routing.resolve_model("S", workspace=second),
                         routing.load_routing(data=self.pinned["text"])["aliases"]
                         [self.table["routes"]["X"]["model"]])
        self.assertEqual(routing.resolve_model("S", workspace=first),
                         routing.load_routing(data=later.text)["routes"]["S"]["model"])


if __name__ == "__main__":  # pragma: no cover - run through the suite
    unittest.main()
