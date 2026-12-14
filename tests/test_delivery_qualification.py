"""RD-5 local qualification guard, claim coverage and preservation controls."""
from argparse import Namespace
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from otto.checks import Context, workspace_registry
from otto.config import load_workspace
from otto.templates import create_project
from otto.transitions import invoke, workspace_registry as transitions
from otto.views import expected, load_views

SOURCE = Path(__file__).resolve().parents[1]
BOARD = "https://github.com/banodoco/otto/issues/61#issuecomment-1"
HEADER = "| Relation | Target | Role |\n| --- | --- | --- |\n"
CLAIM_HEADER = "| Gate | Claim | Receiver | Requirement |\n| --- | --- | --- | --- |\n"


class QualificationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="otto-qualification-")
        self.addCleanup(temp.cleanup)
        self.outer = Path(temp.name).resolve()
        self.repo = self.outer / "planning"
        self.repo.mkdir()
        self.root = self.repo / "dev"
        self.root.mkdir()
        self.origin = self.outer / "remote.git"
        self.git(self.repo, "init", "-q", "-b", "main")
        self.git(self.outer, "init", "-q", "--bare", str(self.origin))
        self.git(self.repo, "remote", "add", "origin", str(self.origin))
        for name in ("otto.toml", "delivery.py"):
            shutil.copyfile(SOURCE / "dev" / name, self.root / name)
        # Strip the [dispatch] registration from the copied otto.toml:
        # this qualification workspace is not the Otto dev workspace, so
        # it does not carry transitions/dispatch/manifest.toml or its
        # bindings. Dispatch adoption in the real dev workspace is
        # proved by the dispatch adoption tests, not by this fixture.
        config = self.root / "otto.toml"
        kept, skipping = [], False
        for line in config.read_text(encoding="utf-8").splitlines(keepends=True):
            if line.strip() == "[dispatch]":
                skipping = True
                continue
            if skipping and line.strip().startswith("["):
                skipping = False
            if not skipping:
                kept.append(line)
        config.write_text("".join(kept), encoding="utf-8")
        self.assertNotIn("[dispatch]", config.read_text(encoding="utf-8"))
        self.write(self.repo / "otto/__init__.py", '__version__ = "1.2.3"\n')
        (self.root / "projects").mkdir()
        create_project(load_workspace(self.root), "first", template="standard")
        tasks = self.root / "projects/first/tasks.md"
        tasks.write_text(tasks.read_text().replace("| | | | | | |",
            "| A-1 Work | N | — | src/file.py | focused proof | [ ] |"))
        self.release = self.root / "releases/workspace-delivery.md"
        table = CLAIM_HEADER + "".join(
            f"| {gate} | {claim} | manager-one | {requirement} |\n"
            for gate in ("M1", "M2", "closure")
            for claim, requirement in (("candidate-build", "pass"),
                                       ("installed-package", "pass"),
                                       ("review", "pass"),
                                       ("actor", "owner-disposition")))
        table += ("| M2 | m1-publication-and-ci4 | manager-one | pass |\n"
                  "| closure | m2-qualification-publication | manager-one | pass |\n")
        self.write(self.release, "# Release\n\n**Status:** active\n\n" + table
                   + "\n<!-- qualification-receivers:start -->\n"
                   + "not yet generated\n<!-- qualification-receivers:end -->\n\n"
                   + "## Relationships\n\n" + HEADER
                   + "| has-lane | lane:continuing | delivery |\n")
        self.write(self.root / "releases/workspace-delivery/briefs/continuing.md",
                   "# Lane\n\n**Status:** active\n\n## Relationships\n\n" + HEADER
                   + "| includes-project | project:first | included |\n")
        self.head = self.commit()
        self.git(self.repo, "push", "-q", "origin", "main")
        self.git(self.repo, "push", "-q", "origin", self.head + ":refs/heads/task/first/A-1")
        self.identity = dict(release="release:workspace-delivery", gate="M2",
                             source=self.head, candidate=self.head,
                             tree=self.git(self.repo, "rev-parse", "HEAD^{tree}"),
                             version="1.2.3", artifact="a" * 64, installed="b" * 64)
        self.evidence = self.outer / "proof.json"
        self.workspace = load_workspace(self.root)
        self.module = self.workspace._module

    def write(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def git(self, root, *args):
        return subprocess.run(["git", "-C", str(root), *args], check=True,
                              capture_output=True, text=True).stdout.strip()

    def commit(self):
        self.git(self.repo, "add", ".")
        self.git(self.repo, "-c", "user.name=Fixture", "-c",
                 "user.email=fixture@example.invalid", "commit", "-qm", "fixture")
        return self.git(self.repo, "rev-parse", "HEAD")

    def packet(self, identity=None):
        identity = dict(identity or self.identity)
        def row(claim, **extra):
            return dict(claim=claim, receiver="manager-one", identity=dict(identity),
                        receipt=BOARD, verdict="pass", proof="exact fixture proof",
                        proof_kind="command", exit=0, observations=1,
                        result="observed pass", **extra)
        claims = [
            row("candidate-build", built_from=identity["candidate"],
                built_tree=identity["tree"], artifact_sha256=identity["artifact"]),
            row("installed-package", installed_from_sha256=identity["artifact"],
                installed_record_sha256=identity["installed"], installed_version=identity["version"]),
            row("review"), row("actor")]
        if identity["gate"] == "M2":
            claims.append(row("m1-publication-and-ci4", publication=dict(
                candidate="c" * 40, tree="d" * 40, artifact="e" * 64,
                version="1.2.2", tag="v1.2.2", tag_commit="c" * 40,
                receipt=BOARD, decision=BOARD)))
        if identity["gate"] == "closure":
            claims.append(row("m2-qualification-publication", publication=dict(
                **{field: identity[field] for field in ("candidate", "tree", "artifact", "version")},
                tag="v" + identity["version"], tag_commit=identity["candidate"],
                receipt=BOARD, decision=BOARD)))
        return dict(identity=identity, claims=claims)

    def invoke(self, packet=None, dry_run=True, **changes):
        data = dict(self.identity, **changes)
        self.evidence.write_text(json.dumps(self.packet() if packet is None else packet))
        data["evidence_file"] = str(self.evidence)
        argv = [arg for key, value in data.items() if value is not None
                for arg in ("--" + key.replace("_", "-"), value)]
        with patch.object(self.module, "PLANNING_ORIGINS", {str(self.origin)}):
            return invoke(self.workspace, "delivery-qualification", argv, dry_run=dry_run)

    def assertRefused(self, result, message):
        self.assertFalse(result.ok, result)
        self.assertIn(message, "\n".join(result.missing))
        self.assertEqual((result.changed, result.posted, result.planned_changes,
                          result.planned_posts), ((), (), (), ()))

    def test_registered_policy_view_and_exact_guard_have_no_effects(self):
        check = next(c for c in workspace_registry(self.workspace)
                     if c.id == "delivery-qualification-policy")
        self.assertEqual(check.run(Context(self.root)), [])
        views, errors = load_views(self.workspace)
        self.assertEqual(errors, [])
        view = next(v for v in views if v.name == "delivery-qualification")
        rendered = expected(view, self.root)
        self.assertIn("| M2 | 4 | 1 |", rendered)
        self.assertIn("no gate is qualified by this view", rendered)
        self.assertNotEqual(rendered, self.release.read_text())
        self.assertEqual(self.invoke().status, "dry-run")
        self.assertEqual(self.invoke(dry_run=False).status, "no-op")
        self.assertEqual(self.git(self.repo, "status", "--porcelain"), "")

    def test_missing_stale_duplicate_and_wrong_receiver_refuse(self):
        packet = self.packet()
        packet["claims"].pop(3)
        self.assertRefused(self.invoke(packet), "actor (receiver manager-one): missing")
        packet = self.packet()
        packet["claims"][2]["identity"]["installed"] = "c" * 64
        self.assertRefused(self.invoke(packet), "stale or missing")
        packet = self.packet()
        packet["claims"].append(deepcopy(packet["claims"][2]))
        self.assertRefused(self.invoke(packet), "duplicate qualification evidence")
        packet = self.packet()
        packet["claims"][2]["receiver"] = "unassigned"
        self.assertRefused(self.invoke(packet), "wrong or missing receiver")
        self.assertRefused(self.invoke({}, candidate=None), "missing required context --candidate")
        for field, value in (("exit", 1), ("observations", 0), ("result", "not run")):
            packet = self.packet()
            packet["claims"][2][field] = value
            self.assertFalse(self.invoke(packet).ok, field)

    def test_wrong_candidate_tree_version_and_installed_provenance_refuse(self):
        self.assertRefused(self.invoke(tree="f" * 40), "candidate tree does not match")
        self.assertRefused(self.invoke(version="1.2.4"), "package version does not match")
        packet = self.packet()
        packet["claims"][0]["built_from"] = "f" * 40
        self.assertRefused(self.invoke(packet), "build provenance")
        packet = self.packet()
        packet["claims"][1]["installed_from_sha256"] = "c" * 64
        self.assertRefused(self.invoke(packet), "installed identity does not match")
        packet = self.packet()
        packet["claims"][1]["verdict"] = "accepted-limitation"
        packet["claims"][1]["decision"] = BOARD
        packet["claims"][1]["remaining_scope"] = "install"
        self.assertRefused(self.invoke(packet), "required evidence has not passed")

    def test_owner_disposition_has_explicit_decision_and_receiver(self):
        packet = self.packet()
        packet["claims"][3].update(verdict="accepted-limitation", remaining_scope="paid actor")
        self.assertRefused(self.invoke(packet), "missing accepted owner decision")
        packet["claims"][3]["decision"] = BOARD
        self.assertTrue(self.invoke(packet).ok)

    def test_advertised_source_and_selected_local_inputs_must_match(self):
        path = self.root / "projects/first/inputs.md"
        path.write_text(path.read_text() + "\nNew local decision.\n")
        self.assertRefused(self.invoke(), "local record differs from advertised source")
        latest = self.commit()
        self.git(self.repo, "push", "-q", "origin", "main")
        self.assertRefused(self.invoke(), "does not match the advertised planning ref")
        self.assertNotEqual(latest, self.head)

    def test_package_milestones_are_distinct_selected_gates(self):
        self.assertRefused(self.invoke(gate="M1"), "stale qualification packet identity")
        identity = dict(self.identity, gate="M1")
        self.assertTrue(self.invoke(self.packet(identity), gate="M1").ok)
        packet = self.packet()
        packet["claims"][-1]["publication"].update(
            candidate=self.identity["candidate"], tag_commit=self.identity["candidate"])
        self.assertRefused(self.invoke(packet), "M1 and M2 require distinct immutable package identities")
        packet = self.packet()
        packet["claims"][-1]["publication"]["tag_commit"] = "f" * 40
        self.assertRefused(self.invoke(packet), "inconsistent exact published")
        self.assertRefused(self.invoke(gate="other"), "unknown selected local release or qualification gate")

    def test_closure_requires_canonical_carry_and_preserves_history_branch_and_reviews(self):
        identity = dict(self.identity, gate="closure")
        packet = self.packet(identity)
        packet["carry"] = []
        self.assertRefused(self.invoke(packet, gate="closure"), "open task lacks authorized carry-forward")
        ref = next(r for r in self.module._graph(self.workspace)[0].values()
                   if str(r.ref) == "project:first")
        row = self.module._tasks(self.workspace, ref)[0]
        observation = dict(project="project:first", task=row.task_id, progress=row.progress,
                           scope=row.scope, history="c" * 64, review_used=1, review_limit=1,
                           branch="task/first/A-1", head=self.head,
                           remaining_scope="focused repair", owner="manager-one")
        packet["carry"] = [dict(before=dict(observation), after=dict(observation),
                                receiving_owner="manager-one", receiving_release="backlog",
                                decision=BOARD, handoff=BOARD)]
        self.assertTrue(self.invoke(packet, gate="closure").ok)
        for field, value in (("history", "d" * 64), ("head", "e" * 40),
                             ("review_used", 0), ("branch", "task/new/A-1"),
                             ("remaining_scope", "expanded"), ("task", "A-2")):
            with self.subTest(field=field):
                changed = deepcopy(packet)
                changed["carry"][0]["after"][field] = value
                self.assertRefused(self.invoke(changed, gate="closure"),
                                   f"carry-forward changed or omitted {field}")
        changed = deepcopy(packet)
        changed["carry"][0]["receiving_owner"] = "manager-two"
        self.assertRefused(self.invoke(changed, gate="closure"), "missing current or receiving owner")
        changed = deepcopy(packet)
        changed["carry"][0]["decision"] = "pending"
        self.assertRefused(self.invoke(changed, gate="closure"), "requires owner disposition")
        changed = deepcopy(packet)
        changed["carry"][0]["receiving_release"] = None
        self.assertRefused(self.invoke(changed, gate="closure"), "unknown or invalid receiving release")
        changed = deepcopy(packet)
        for field in ("before", "after"):
            changed["carry"][0][field]["head"] = "f" * 40
        self.assertRefused(self.invoke(changed, gate="closure"),
                           "continuation branch no longer has the exact carried head")
        changed = deepcopy(packet)
        changed["claims"][-1]["publication"]["artifact"] = "f" * 64
        self.assertRefused(self.invoke(changed, gate="closure"),
                           "published M2 does not match the selected closure candidate")

    def test_policy_malformed_or_missing_required_claim_refuses(self):
        text = self.release.read_text()
        self.release.write_text(text.replace("| M2 | candidate-build | manager-one | pass |\n", ""))
        check = next(c for c in workspace_registry(self.workspace)
                     if c.id == "delivery-qualification-policy")
        self.assertIn("missing required candidate-build", "\n".join(check.run(Context(self.root))))
        self.assertRefused(self.invoke(), "missing required candidate-build")


    def test_dev_delivery_registry_retains_explicit_adapter_ownership(self):
        workspace = load_workspace(SOURCE / "dev")
        self.assertEqual(workspace.config.adapters.module, "delivery.py")
        for name in ("delivery-invariants", "delivery-qualification-policy"):
            entries = [e for e in workspace_registry(workspace, listing=True) if e.id == name]
            self.assertEqual(len(entries), 1, name)
            self.assertIn("[adapter: delivery.py]", entries[0].description)
            self.assertEqual(entries[0].run.__module__, workspace._module.__name__)
        for name in ("delivery-ready", "delivery-completion", "delivery-qualification"):
            entries = [e for e in transitions(workspace) if e.name == name]
            self.assertEqual(len(entries), 1, name)
            self.assertIn("[adapter: delivery.py]", entries[0].description)
            self.assertEqual(entries[0].guards[-1].run.__module__, workspace._module.__name__)
