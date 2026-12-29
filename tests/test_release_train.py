"""Tests for the optional release train (MR-5).

Exercised against disposable temporary git repositories with deterministic
commit identities, so every remote read is a real ``git ls-remote`` or ``git
fetch`` against a local path and no network is required.  The train composes
MR-2's release graph for real; MR-3's and MR-4's gates are proved through the
provider contract the train resolves them by.
"""
import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from otto import checks, templates
from otto.config import load_workspace
# The engine reads guidance documents through a declared seam that the guidance
# pack fills when its readers are imported (§2: the engine never imports packs),
# so a caller that drives ``templates``/``views`` directly composes it first.
from otto.packs.guidance import workstreams as _guidance_readers  # noqa: F401
from otto.packs.delivery.release_graph import capture_graph
from otto.packs.delivery.release_graph import dumps as graph_dumps
from otto.packs.delivery.release_graph import loads as graph_loads
from otto.packs.delivery.release_train import CONTRACT_GATE, CORE_GATES, DEFAULT_GATES, GRAPH_GATE, MANIFEST_NAME, PACK_GATE, SCOPE_GATE, TRAIN_VERSION, CycleError, InvalidTrainError, ManifestMutationError, PackState, digest_of, dumps, freeze, loads, ordering, publish, read_manifest, write_manifest

IDENTITY = {
    "GIT_AUTHOR_NAME": "Release Train Test",
    "GIT_AUTHOR_EMAIL": "train@example.test",
    "GIT_COMMITTER_NAME": "Release Train Test",
    "GIT_COMMITTER_EMAIL": "train@example.test",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_SYSTEM": "/dev/null",
}

OWNER = "otto-owner"


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=repo, text=True, capture_output=True,
                          check=True, env={**os.environ, **IDENTITY})


class TrainTestCase(unittest.TestCase):
    """Shared disposable remotes, graphs and manifests."""

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.made: list[str] = []

    def make_repo(self, name: str, content: str = "one\n") -> Path:
        repo = self.root / f"{name}-{len(self.made):02d}"
        self.made.append(name)
        repo.mkdir()
        _git(repo, "init", "-q", "-b", "main")
        (repo / "file.txt").write_text(content, encoding="utf-8")
        _git(repo, "add", "file.txt")
        _git(repo, "commit", "-q", "-m", "init")
        return repo

    def commit(self, repo: Path, content: str) -> str:
        (repo / "file.txt").write_text(content, encoding="utf-8")
        _git(repo, "add", "file.txt")
        _git(repo, "commit", "-q", "-m", "update")
        return _git(repo, "rev-parse", "HEAD").stdout.strip()

    def head(self, repo: Path, ref: str = "HEAD") -> str:
        return _git(repo, "rev-parse", ref).stdout.strip()

    def graph(self, release: str = "organisations", repos: tuple[str, ...] = ("core", "web")):
        made = {name: self.make_repo(name) for name in repos}
        return capture_graph(release, [{"name": name, "url": str(made[name])}
                                       for name in sorted(made)]), made

    def steps(self):
        """``web`` and ``docs`` both wait on ``core``."""
        return [{"id": "core", "repository": "core"},
                {"id": "web", "repository": "web", "needs": ["core"]},
                {"id": "docs", "repository": "web", "needs": ["core"]}]

    def frozen(self, graph=None, steps=None, gates=DEFAULT_GATES, owner=OWNER,
               packs=(), reviewed=None):
        graph = self.graph()[0] if graph is None else graph
        text = graph_dumps(graph)
        manifest = freeze("release-2", text, steps=self.steps() if steps is None else steps,
                          owner=owner, gates=gates, packs=packs, reviewed=reviewed)
        return manifest, text

    def approval(self, manifest, **overrides):
        approval = {"decision": "approved", "digest": manifest["digest"], "actor": OWNER}
        approval.update(overrides)
        return approval

    def scope_contract(self):
        """Both composed proofs report nothing."""
        return {SCOPE_GATE: lambda m, g: [], CONTRACT_GATE: lambda m, g: []}

    def everything_done(self):
        return ["core", "web", "docs"]


class FrozenManifestTests(TrainTestCase):
    """The frozen manifest is immutable once frozen."""

    def test_freeze_records_the_graph_release_and_digest(self):
        manifest, text = self.frozen()
        self.assertEqual(manifest["version"], TRAIN_VERSION)
        self.assertEqual(manifest["release"], "organisations")
        self.assertEqual(manifest["owner"], OWNER)
        self.assertEqual(manifest["gates"], list(DEFAULT_GATES))
        self.assertEqual(set(manifest["graph"]), {"digest"})
        body = {key: value for key, value in manifest.items() if key != "digest"}
        self.assertEqual(manifest["digest"], digest_of(body))
        self.assertEqual(manifest["graph"]["digest"],
                         digest_of(graph_loads(graph_dumps(graph_loads(text)))))

    def test_manifest_round_trips_and_re_reads_unchanged(self):
        manifest, _ = self.frozen()
        path = self.root / MANIFEST_NAME
        write_manifest(path, manifest)
        self.assertEqual(read_manifest(path), manifest)
        self.assertEqual(dumps(loads(dumps(manifest))), dumps(manifest))

    def test_serialisation_is_canonical_and_key_order_independent(self):
        manifest, _ = self.frozen()
        text = dumps(manifest)
        self.assertTrue(text.endswith("\n"))
        self.assertLess(text.index('"digest"'), text.index('"owner"'))

    def test_a_later_edit_to_the_frozen_manifest_is_refused(self):
        manifest, _ = self.frozen()
        path = self.root / MANIFEST_NAME
        write_manifest(path, manifest)
        path.write_text(dumps(manifest).replace('"release-2"', '"release-9"'),
                        encoding="utf-8")
        with self.assertRaisesRegex(ManifestMutationError, "read, never rewritten"):
            read_manifest(path)

    def test_a_rewritten_manifest_with_a_stale_digest_is_refused_at_its_read(self):
        manifest, _ = self.frozen()
        body = {key: value for key, value in manifest.items() if key != "digest"}
        body["owner"] = "somebody-else"
        with self.assertRaisesRegex(ManifestMutationError, "does not match its content"):
            loads(dumps({**body, "digest": manifest["digest"]}))

    def test_a_manifest_without_a_digest_or_version_is_refused(self):
        manifest, _ = self.frozen()
        body = {key: value for key, value in manifest.items() if key != "digest"}
        with self.assertRaisesRegex(InvalidTrainError, "records no digest"):
            loads(dumps(body))
        with self.assertRaisesRegex(InvalidTrainError, "unsupported release train version"):
            loads(dumps({**body, "version": 99, "digest": digest_of(body)}))
        with self.assertRaisesRegex(InvalidTrainError, "not a release train manifest"):
            loads("not json")
        for text in ("[]", "5", '"manifest"'):
            with self.subTest(text=text):
                with self.assertRaisesRegex(InvalidTrainError, "not a release train manifest"):
                    loads(text)

    def test_freeze_reads_the_release_from_the_graph_itself(self):
        graph, _ = self.graph(release="multi-repo-delivery")
        manifest, _ = self.frozen(graph=graph)
        self.assertEqual(manifest["release"], "multi-repo-delivery")

    def test_freeze_refuses_a_document_that_is_not_a_release_graph(self):
        for text, message in ((graph_dumps({"version": 1}), "records no release"),
                              ("{}", "unsupported version"),
                              ("not json", "not a release graph document")):
            with self.subTest(text=text):
                with self.assertRaisesRegex(InvalidTrainError, message):
                    freeze("r", text, steps=self.steps(), owner=OWNER)


class ReadinessTests(TrainTestCase):
    """Readiness, chokepoints and cycle rejection."""

    def test_order_ready_blocked_and_chokepoint(self):
        manifest, _ = self.frozen()
        resolved = ordering(manifest)
        self.assertEqual(resolved["order"], ["core", "web", "docs"])
        self.assertEqual(resolved["ready"], ["core"])
        self.assertEqual(resolved["blocked"], {"web": ["core"], "docs": ["core"]})
        self.assertEqual(resolved["chokepoints"], ["core"])
        self.assertEqual(resolved["done"], [])

    def test_completing_the_chokepoint_releases_every_waiter(self):
        manifest, _ = self.frozen()
        resolved = ordering(manifest, done=["core"])
        self.assertEqual(resolved["ready"], ["web", "docs"])
        self.assertEqual(resolved["blocked"], {})
        self.assertEqual(resolved["chokepoints"], [])

    def test_a_step_waited_on_by_one_other_step_is_not_a_chokepoint(self):
        manifest, _ = self.frozen(steps=[
            {"id": "core", "repository": "core"},
            {"id": "web", "repository": "web", "needs": ["core"]},
        ])
        self.assertEqual(ordering(manifest)["chokepoints"], [])

    def test_chokepoints_are_transitive(self):
        # base <- mid <- leaf, and base <- doc: two unfinished steps wait on base.
        manifest, _ = self.frozen(steps=[
            {"id": "base", "repository": "core"},
            {"id": "mid", "repository": "core", "needs": ["base"]},
            {"id": "leaf", "repository": "web", "needs": ["mid"]},
            {"id": "doc", "repository": "web", "needs": ["base"]},
        ])
        self.assertEqual(ordering(manifest)["chokepoints"], ["base"])

    def test_a_cycle_is_refused_when_frozen(self):
        with self.assertRaisesRegex(CycleError, "step dependency cycle: core -> web -> core"):
            self.frozen(steps=[{"id": "core", "repository": "core", "needs": ["web"]},
                               {"id": "web", "repository": "web", "needs": ["core"]}])

    def test_a_cycle_is_refused_on_every_later_read(self):
        body = {"version": TRAIN_VERSION, "train": "t", "owner": OWNER, "release": "r",
                "graph": {"digest": "0" * 64}, "gates": [GRAPH_GATE],
                "steps": [{"id": "a", "repository": "core", "needs": ["b"]},
                          {"id": "b", "repository": "web", "needs": ["a"]}]}
        manifest = loads(dumps({**body, "digest": digest_of(body)}))
        with self.assertRaisesRegex(CycleError, "cycle"):
            ordering(manifest)

    def test_a_done_step_outside_the_train_and_a_broken_step_table_are_refused(self):
        manifest, _ = self.frozen()
        with self.assertRaisesRegex(InvalidTrainError, "done names unknown step: 'absent'"):
            ordering(manifest, done=["absent"])
        for steps, message in (
            ([], "at least one step"),
            ([{"id": "a", "repository": "core"}, {"id": "a", "repository": "core"}],
             "duplicate step id"),
            ([{"id": "a", "repository": "core", "needs": ["a"]}], "needs itself"),
            ([{"id": "a", "repository": "core", "needs": ["b"]}], "needs unknown step"),
            ([{"id": "a", "repository": "core", "needs": ["b", "b"]}], "repeats"),
            ([{"id": "a", "repository": ""}], "repository must be a nonempty string"),
            ([{"id": "a"}], "repository must be a nonempty string"),
        ):
            with self.subTest(message=message):
                with self.assertRaisesRegex(InvalidTrainError, message):
                    self.frozen(steps=steps)

    def test_a_train_declares_at_least_one_gate(self):
        with self.assertRaisesRegex(InvalidTrainError, "at least one gate"):
            self.frozen(gates=[])
        with self.assertRaisesRegex(InvalidTrainError, "repeats"):
            self.frozen(gates=[GRAPH_GATE, GRAPH_GATE])


class PublicationTests(TrainTestCase):
    """Publication composes the graph, the declared gates and the owner gate."""

    def test_publication_without_the_owner_approval_gate_is_refused(self):
        manifest, text = self.frozen()
        result = publish(dumps(manifest), graph_text=text, gates=self.scope_contract(),
                         done=self.everything_done())
        self.assertFalse(result["published"])
        self.assertFalse(result["ok"])
        self.assertTrue(any("owner approval gate" in problem for problem in result["problems"]))
        self.assertTrue(any(manifest["digest"] in problem for problem in result["problems"]))
        self.assertEqual(result["gates"][-1]["name"], "owner-approval")
        self.assertFalse(result["gates"][-1]["ok"])

    def test_an_approval_that_binds_another_digest_or_actor_is_refused(self):
        manifest, text = self.frozen()
        for approval, message in (
            (self.approval(manifest, digest="0" * 64), "not this frozen manifest"),
            (self.approval(manifest, actor="somebody-else"), "is not the manifest owner"),
            (self.approval(manifest, decision="hold"), "approval decision"),
            ("approved", "must record decision, digest and actor"),
        ):
            with self.subTest(message=message):
                result = publish(dumps(manifest), graph_text=text,
                                 gates=self.scope_contract(), approval=approval,
                                 done=self.everything_done())
                self.assertFalse(result["published"])
                self.assertTrue(any(message in problem for problem in result["problems"]))

    def test_an_approved_train_with_every_gate_passing_publishes(self):
        manifest, text = self.frozen()
        result = publish(dumps(manifest), graph_text=text, gates=self.scope_contract(),
                         approval=self.approval(manifest), done=self.everything_done())
        self.assertEqual(result["problems"], [])
        self.assertTrue(result["published"])
        self.assertEqual(result["release"], "organisations")
        self.assertEqual(result["order"], ["core", "web", "docs"])
        self.assertEqual([gate["name"] for gate in result["gates"]],
                         [*DEFAULT_GATES, "owner-approval"])

    def test_publication_waits_for_every_step_to_be_done(self):
        manifest, text = self.frozen()
        result = publish(dumps(manifest), graph_text=text, gates=self.scope_contract(),
                         approval=self.approval(manifest))
        self.assertFalse(result["published"])
        self.assertIn("step 'core' has not landed", result["problems"])
        self.assertIn("step 'web' is not ready: needs core", result["problems"])
        self.assertIn("step 'docs' is not ready: needs core", result["problems"])

    def test_a_manifest_that_names_another_graph_is_refused(self):
        manifest, _ = self.frozen()
        other = graph_dumps(self.graph(release="organisations")[0])
        result = publish(dumps(manifest), graph_text=other, gates=self.scope_contract(),
                         approval=self.approval(manifest), done=self.everything_done())
        self.assertFalse(result["published"])
        self.assertTrue(any("names release graph digest" in problem
                            for problem in result["problems"]))

    def test_a_mutated_manifest_is_refused_before_any_gate_runs(self):
        manifest, text = self.frozen()
        with self.assertRaises(ManifestMutationError):
            publish(dumps(manifest).replace("organisations", "something-else"),
                    graph_text=text, approval=self.approval(manifest),
                    done=self.everything_done())

    def test_publication_refuses_a_declared_gate_with_no_implementation(self):
        manifest, text = self.frozen()
        result = publish(dumps(manifest), graph_text=text, approval=self.approval(manifest),
                         done=self.everything_done())
        self.assertFalse(result["published"])
        for gate in (SCOPE_GATE, CONTRACT_GATE):
            self.assertIn(f"{gate}: gate {gate!r} is declared by the manifest but no "
                          "implementation is installed", result["problems"])

    def test_a_declared_gate_the_train_does_not_know_is_refused(self):
        manifest, text = self.frozen(gates=(GRAPH_GATE, "team-review"))
        result = publish(dumps(manifest), graph_text=text, gates=self.scope_contract(),
                         approval=self.approval(manifest), done=self.everything_done())
        self.assertFalse(result["published"])
        self.assertIn("team-review: gate 'team-review' is declared by the manifest but no "
                      "implementation is installed", result["problems"])

    def test_a_composed_gate_refuses_publication_with_its_own_reason(self):
        manifest, text = self.frozen()
        gates = {SCOPE_GATE: lambda m, g: ["web: path 'deploy/x' is outside the declared scope"],
                 CONTRACT_GATE: lambda m, g: []}
        result = publish(dumps(manifest), graph_text=text, gates=gates,
                         approval=self.approval(manifest), done=self.everything_done())
        self.assertFalse(result["published"])
        self.assertIn(f"{SCOPE_GATE}: web: path 'deploy/x' is outside the declared scope",
                      result["problems"])
        contract = next(gate for gate in result["gates"] if gate["name"] == CONTRACT_GATE)
        self.assertTrue(contract["ok"])

    def test_a_composed_gate_is_resolved_from_the_module_that_owns_it(self):
        manifest, text = self.frozen()
        module = types.ModuleType("otto.packs.delivery.landing_scope")
        module.release_train_gate = lambda m, g: ["scope proof is not satisfied"]
        with mock.patch.dict(sys.modules, {"otto.packs.delivery.landing_scope": module}):
            result = publish(dumps(manifest), graph_text=text,
                             gates={CONTRACT_GATE: lambda m, g: []},
                             approval=self.approval(manifest), done=self.everything_done())
        self.assertFalse(result["published"])
        self.assertIn(f"{SCOPE_GATE}: scope proof is not satisfied", result["problems"])

    def test_a_module_without_the_provider_attribute_is_not_installed(self):
        manifest, text = self.frozen()
        with mock.patch.dict(sys.modules, {"otto.packs.delivery.landing_scope": types.ModuleType("x")}):
            result = publish(dumps(manifest), graph_text=text,
                             gates={CONTRACT_GATE: lambda m, g: []},
                             approval=self.approval(manifest), done=self.everything_done())
        self.assertIn(f"{SCOPE_GATE}: gate {SCOPE_GATE!r} is declared by the manifest "
                      "but no implementation is installed", result["problems"])


class ComposedGraphTests(TrainTestCase):
    """MR-2's reader runs against the real remotes under the train's gates."""

    def test_a_frozen_train_resolves_its_graph_from_the_remote(self):
        manifest, text = self.frozen()
        result = publish(dumps(manifest), graph_text=text, gates=self.scope_contract(),
                         approval=self.approval(manifest), done=self.everything_done())
        self.assertTrue(result["published"], result["problems"])

    def test_a_moved_remote_branch_refuses_publication(self):
        graph, repos = self.graph()
        manifest = freeze("release-2", graph_dumps(graph), steps=self.steps(), owner=OWNER)
        self.commit(repos["core"], "moved\n")
        result = publish(dumps(manifest), graph_text=graph_dumps(graph),
                         gates=self.scope_contract(), approval=self.approval(manifest),
                         done=self.everything_done())
        self.assertFalse(result["published"])
        self.assertTrue(any("disagrees with remote" in problem for problem in result["problems"]))
        self.assertTrue(any(GRAPH_GATE in problem for problem in result["problems"]))

    def test_a_locally_forged_branch_is_refused_by_the_graph_gate(self):
        graph, repos = self.graph()
        manifest = freeze("release-2", graph_dumps(graph), steps=self.steps(), owner=OWNER)
        forged = self.root / "forged"
        _git(self.root, "clone", "-q", str(repos["core"]), str(forged))
        self.commit(forged, "forged\n")
        result = publish(dumps(manifest), graph_text=graph_dumps(graph),
                         gates=self.scope_contract(), approval=self.approval(manifest),
                         done=self.everything_done(), local={"core": str(forged)})
        self.assertFalse(result["published"])
        self.assertTrue(any("release graph:" in problem for problem in result["problems"]))

    def test_a_pinned_base_that_is_not_an_ancestor_refuses_publication(self):
        repo = self.make_repo("solo")
        _git(repo, "checkout", "-q", "-b", "release")
        self.commit(repo, "release work\n")
        graph = capture_graph("release-2", [{"name": "solo", "url": str(repo),
                                             "branch": "release", "base": "0" * 40}])
        manifest = freeze("release-2", graph_dumps(graph),
                          steps=[{"id": "solo", "repository": "solo"}], owner=OWNER)
        result = publish(dumps(manifest), graph_text=graph_dumps(graph),
                         gates=self.scope_contract(), approval=self.approval(manifest),
                         done=["solo"])
        self.assertFalse(result["published"])
        self.assertTrue(any("not an ancestor" in problem for problem in result["problems"]))


WORKSPACE_CONFIG = """version = 1
[workspace]
name = "example"
skill_namespace = "example-"
[paths]
items = "items"
[ids.project]
policy = "slug"
source = "parent"
[[record_kinds]]
name = "project"
root = "items"
files = ["*/plan.md"]
reader = "headers"
pack = true
"""


class WorkspaceSelectionTests(unittest.TestCase):
    """A workspace selects the train deliberately; one that selects nothing is unchanged."""

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.write("otto.toml", WORKSPACE_CONFIG)
        (self.root / "items").mkdir()

    def write(self, path, content):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return target

    def asset(self, path):
        return (templates.PACKAGE_ROOT / "templates" / path).read_text(encoding="utf-8")

    def pack(self, template=None):
        plan = self.asset("project/plan.md")
        if template is not None:
            title, body = plan.split("\n", 1)
            plan = f"{title}\n\n**Template:** {template}\n{body}"
        self.write("items/sample/plan.md", plan)
        self.write("items/sample/inputs.md", self.asset("project/inputs.md"))
        self.write("items/sample/tasks.md", self.asset("project/tasks.md"))

    def check(self):
        """Run the registered ``pack-shape`` check, as ``otto check`` does."""
        workspace = load_workspace(self.root)
        registry = checks.workspace_registry(workspace, include_prerequisite_errors=True)
        return next(entry for entry in registry if entry.id == "pack-shape").run(
            checks.Context(self.root))

    def test_the_shipped_inventory_offers_the_train_as_a_project_template(self):
        inventory = templates.discover_templates(load_workspace(self.root))
        self.assertIn("release-train", inventory)
        train = inventory["release-train"]
        self.assertEqual(train.kind, "project")
        self.assertEqual([document.path for document in train.documents], ["manifest.md"])
        self.assertEqual(train.documents[0].headings,
                         ("Frozen", "Repositories", "Readiness", "Chokepoints", "Approval"))
        # Nothing else changed shape: the other packs keep their documents.
        self.assertEqual(inventory["standard"].documents, ())
        self.assertEqual([document.path for document in inventory["loop"].documents],
                         ["rounds.md"])

    def test_a_project_that_selects_the_train_passes_otto_check(self):
        self.pack()  # nothing selected yet: no manifest is required
        self.assertEqual(self.check(), [])
        self.pack("release-train")
        self.assertEqual(self.check(), [
            "items/sample/plan.md:1: template release-train: "
            "missing required document manifest.md",
        ])
        self.write("items/sample/manifest.md", self.asset("release-train/manifest.md"))
        self.assertEqual(self.check(), [])

    def test_a_train_pack_missing_a_heading_is_refused(self):
        self.pack("release-train")
        self.write("items/sample/manifest.md",
                   self.asset("release-train/manifest.md").replace("## Approval\n", ""))
        errors = self.check()
        self.assertEqual(len(errors), 1)
        self.assertIn("template release-train: manifest.md is missing heading '## Approval'",
                      errors[0])

    def test_selecting_another_template_creates_no_train_artifacts(self):
        self.pack("loop")
        self.assertEqual(self.check(), [
            "items/sample/plan.md:1: template loop: missing required document rounds.md",
        ])
        self.assertFalse((self.root / "items/sample" / MANIFEST_NAME).exists())
        # The train adds nothing to another pack's own document contract.
        self.write("items/sample/rounds.md", self.asset("loop/rounds.md"))
        self.assertEqual(self.check(), [
            "items/sample/rounds.md:3: template loop: rounds.md needs **Standing task:** "
            "naming one existing task",
        ])

    def test_a_standard_project_is_unchanged(self):
        self.pack("standard")
        self.assertEqual(self.check(), [])
        self.assertFalse((self.root / "items/sample" / MANIFEST_NAME).exists())
        self.assertEqual(sorted(path.name for path in (self.root / "items/sample").iterdir()),
                         ["inputs.md", "plan.md", "tasks.md"])

    def test_the_train_is_never_a_default_for_a_new_project(self):
        workspace = load_workspace(self.root)
        files = templates.project_template_files(workspace, title="Sample")
        self.assertNotIn("manifest.md", files)
        self.assertNotIn("**Template:**", files["plan.md"].decode("utf-8"))
        train = templates.project_template_files(workspace, "release-train", title="Sample")
        self.assertEqual(set(train), {"plan.md", "inputs.md", "tasks.md", "manifest.md"})
        self.assertIn("**Template:** release-train", train["plan.md"].decode("utf-8"))


class PackGateFreezeTests(TrainTestCase):
    """PK-9b: the manifest carries the core gates, and a no-pack train is unchanged."""

    def test_a_train_that_covers_no_pack_freezes_exactly_as_before(self):
        graph = self.graph()[0]
        text = graph_dumps(graph)
        manifest = freeze("release-2", text, steps=self.steps(), owner=OWNER)
        self.assertEqual(manifest["gates"], list(DEFAULT_GATES))
        self.assertNotIn(PACK_GATE, manifest["gates"])
        # The manifest's own shape and bytes are unchanged: the join adds no
        # recorded field, and freezing the same graph text twice is byte-identical.
        self.assertEqual(sorted(manifest), ["digest", "gates", "graph", "owner",
                                            "release", "steps", "train", "version"])
        self.assertEqual(dumps(freeze("release-2", text, steps=self.steps(), owner=OWNER)),
                         dumps(manifest))

    def test_the_core_gates_are_retained_however_the_caller_spells_gates(self):
        graph = self.graph()[0]
        text = graph_dumps(graph)
        manifest = freeze("release-2", text, steps=self.steps(), owner=OWNER,
                          gates=(SCOPE_GATE,))
        self.assertEqual(manifest["gates"], [SCOPE_GATE, GRAPH_GATE])

    def test_a_duplicate_gate_is_still_refused_before_the_union(self):
        with self.assertRaisesRegex(InvalidTrainError, "repeats"):
            self.frozen(gates=[SCOPE_GATE, SCOPE_GATE])

    def test_a_train_that_covers_a_pack_carries_the_pack_gate(self):
        manifest, _ = self.frozen(gates=CORE_GATES, packs=[PackState("demo")],
                                  reviewed=("demo",))
        self.assertEqual(manifest["gates"], [GRAPH_GATE, PACK_GATE])

    def test_freeze_refuses_an_unadapted_pack_and_succeeds_once_adapted(self):
        graph = self.graph()[0]
        text = graph_dumps(graph)
        with self.assertRaisesRegex(InvalidTrainError, "demo: is due"):
            freeze("release-2", text, steps=self.steps(), owner=OWNER,
                   packs=[PackState("demo", due=("update",))], reviewed=("demo",))
        manifest = freeze("release-2", text, steps=self.steps(), owner=OWNER,
                          packs=[PackState("demo")], reviewed=("demo",))
        self.assertIn(PACK_GATE, manifest["gates"])


if __name__ == "__main__":
    unittest.main()
