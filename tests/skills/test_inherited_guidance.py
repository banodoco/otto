"""F-2: real inherited defaults, exact origin and publication/refusal controls."""
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
import venv

from otto.cli import main
from otto.config import load_skill_config
from otto.skills.builder import build_packages, check_packages, expected_packages
from otto.skills.documents import discover_documents, read_document
from otto.skills.installer import install_packages
from otto.templates import PACKAGE_ROOT
from otto.views import check_registered, load_views, sync
from otto.config import load_workspace
from otto.packs.guidance.workstreams import search_workstreams
from skills.empty_package import empty_package


SOURCE = Path(__file__).resolve().parents[2]
PACKAGE_DOCUMENTS = {
    "glossary", "principles", "operating-contract", "settings", "stand-up",
    "workstreams/start-session/run-bindings",
    "workstreams/green", "workstreams/green/proof-receipt",
    "workstreams/coordination", "workstreams/check-in", "workstreams/owner-unavailable",
    "workstreams/owner-unavailable/decisions-ledger", "references/environments/session-liveness",
    "references/environments/github-requests", "references/dated-work", "references/plan-week",
    "references/hosts/chatgpt", "references/hosts/claude-code", "references/hosts/codex-app",
    "references/hosts/codex-cloud", "references/hosts/omp",
    "roles/chairman", "roles/initiative-lead", "roles/leader", "roles/manager",
    "roles/mr-backstop", "roles/orchestrator", "roles/qualifier", "roles/worker",
    "workstreams/programme-triage", "workstreams/sync-guidance",
    "workstreams/reliability-audit",
    "workstreams/backstop-report",
    "workstreams/backstop-system-fix",
    "workstreams/backstop-throughput",
    "workstreams/boards", "workstreams/building-on-otto", "workstreams/find-workstream",
    "workstreams/manage-packs", "workstreams/author-pack",
    "workstreams/adapt-pack", "workstreams/rebase-pack", "workstreams/reconcile-workspace",
    "workstreams/improve", "workstreams/improve/diagnose-role-behaviour",
    "workstreams/live-loop",
    "workstreams/improve/audit-fleet-behaviour", "workstreams/iterate", "workstreams/merge", "workstreams/packet-dispatch",
    "workstreams/plan", "workstreams/amend-plan", "workstreams/dated-work", "workstreams/sense-check",
    "workstreams/battle-test",
    "workstreams/battle-test/harvest",
    "workstreams/battle-test/trace",
    "workstreams/battle-test/compress",
    "workstreams/battle-test/audit",
    "workstreams/battle-test/probe",
    "workstreams/battle-test/bake",
    "workstreams/queue-sweep", "workstreams/review", "workstreams/start-session",
    "workstreams/hand-over", "workstreams/workspace-setup", "workstreams/milestones",
    "workstreams/release-lane-delivery", "workstreams/chairman-meta-checkin",
    "workstreams/release-qualification", "workstreams/supply-the-lead",
    "workstreams/declare-a-command",
    "workstreams/farm-worker-tasks",
    "workstreams/calibration-capture",
    "workstreams/calibration-run",
    "workstreams/calibration-review",
    "workstreams/switching-models",
    "workstreams/technical-philosophy",
    "workstreams/codebase-inventory",
    "workstreams/codebase-inventory/phase-0-extract",
    "workstreams/codebase-inventory/phase-0a-freshness-and-schema",
    "workstreams/codebase-inventory/phase-1-registry",
    "workstreams/codebase-inventory/phase-2-slice-populate",
    "workstreams/codebase-inventory/phase-3-reconcile-and-render",
    "workstreams/codebase-inventory/phase-3b-audit-and-extra-signals",
    "workstreams/codebase-inventory/tools/README",
    "workstreams/architecture-audit-and-refactor-lane",
    "workstreams/architecture-audit-and-refactor-lane/convergence-loop",
    "workstreams/architecture-audit-and-refactor-lane/core-doc-amendments",
    "workstreams/architecture-audit-and-refactor-lane/craft-loop",
    "workstreams/architecture-audit-and-refactor-lane/dossier-templates",
    "workstreams/architecture-audit-and-refactor-lane/dual-model-critique",
    "workstreams/architecture-audit-and-refactor-lane/lane-pack-handoff",
    "workstreams/architecture-audit-and-refactor-lane/narrow-facts-template",
    "workstreams/architecture-audit-and-refactor-lane/tools/README",
}
PACKAGE_SKILLS = {
    "otto-chairman", "otto-initiative-lead", "otto-leader", "otto-manager",
    "otto-live-loop",
    "otto-mr-backstop", "otto-orchestrator", "otto-qualifier", "otto-worker",
    "otto-reliability-audit",
    "otto-backstop-report",
    "otto-backstop-system-fix",
    "otto-backstop-throughput",
    "otto-stand-up", "otto-find-workstream", "otto-improve", "otto-iterate",
    "otto-merge", "otto-plan", "otto-amend-plan", "otto-dated-work", "otto-queue-sweep",
    "otto-battle-test",
    "otto-sense-check",
    "otto-declare-a-command", "otto-farm-worker-tasks",
    "otto-calibration-capture", "otto-calibration-run", "otto-calibration-review",
    "otto-architecture-audit-and-refactor-lane", "otto-codebase-inventory",
    "otto-technical-philosophy",
    "otto-programme-triage", "otto-sync-guidance",
    "otto-manage-packs", "otto-author-pack",
    "otto-adapt-pack", "otto-rebase-pack", "otto-reconcile-workspace",
}
DECLARATION = """version = 1
[workspace]
name = "studio"
skill_namespace = "studio-local-"
"""
ROLE = """---
description: Own an assigned creative outcome.
---

# Producer

## Responsibility
Own the accepted assignment.

## Authority
Stay inside the actual owner grant.

## Responsibilities
Deliver the accepted work.

## Handoff
Report evidence and limits.
"""
STREAM = """---
description: Perform an independently useful procedure.
{metadata}---

# {title}

## When to use
When the assigned procedure is required.

## Outcome
An independently verifiable outcome.

## Inputs
The accepted assignment and evidence.

## Procedure
{procedure}

## Completion
Report the actual result and limits.
"""
REFERENCE = """---
description: A local reference for the assignment.
{metadata}---

# {title}

{body}
"""


def write(root, relative, body):
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(body, encoding="utf-8")
    return target


def stream(root, relative, title, *, metadata="", procedure="Preserve the accepted scope and evidence."):
    return write(root, relative, STREAM.format(
        metadata=metadata, title=title, procedure=procedure))


def local_fixture(root):
    write(root, "otto.toml", DECLARATION)
    write(root, "agent/roles/producer.md", ROLE)
    stream(root, "agent/roles/producer/draft.md", "Draft", metadata="skill: true\n")
    stream(root, "agent/shared/workstreams/critique.md", "Critique")
    write(root, "agent/stand-up.md", REFERENCE.format(
        metadata="skill: true\n", title="Local stand-up", body="Keep local policy."))


def inventory_ids(rows):
    return {row.canonical_id for row in rows}


def snapshot(root):
    return {p.relative_to(root).as_posix():
            ("link", os.readlink(p)) if p.is_symlink()
            else ("dir", None) if p.is_dir()
            else ("file", p.read_bytes())
            for p in root.rglob("*")}


class RealPackageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        local_fixture(self.root)
        self.config = load_skill_config(self.root)

    def cli(self, *args):
        output, error = StringIO(), StringIO()
        with redirect_stdout(output), redirect_stderr(error):
            status = main(["--root", str(self.root), *args])
        return status, output.getvalue(), error.getvalue()

    def test_build_uses_one_fresh_reverse_index_for_all_workstreams(self):
        from unittest.mock import patch
        from otto.packs.guidance import workstreams
        with patch.object(workstreams, "guidance_uses", wraps=workstreams.guidance_uses) as build:
            packages = expected_packages(self.root, self.config)
            self.assertGreater(len(packages), 1)
            self.assertEqual(build.call_count, 1)
            self.assertEqual(expected_packages(self.root, self.config), packages)
            self.assertEqual(build.call_count, 2)

    def test_amendment_has_one_parent_and_a_shared_route_definition(self):
        inventory = discover_documents(self.root, self.config)
        documents = {doc.canonical_id: doc for doc in inventory}
        amendment = documents["otto:workstreams/amend-plan"]
        self.assertEqual(amendment.parent_id, "otto:workstreams/plan")
        self.assertEqual(amendment.skill_name, "otto-amend-plan")
        for name in ("plan", "amend-plan", "iterate"):
            doc = documents["otto:workstreams/" + name]
            self.assertIn("../settings.md#default-execution-route", doc.body)
        for role in ("leader", "orchestrator"):
            matches = search_workstreams(self.root, self.config, role=role, query="amend")
            ids = [row.canonical_id for row in matches.workstreams]
            self.assertEqual(ids.count(amendment.canonical_id), 1)

    def test_dated_work_is_discoverable_and_examples_match_the_table(self):
        docs = {doc.canonical_id: doc for doc in discover_documents(self.root, self.config)}
        stream = docs["otto:workstreams/dated-work"]
        self.assertEqual(stream.parent_id, "otto:workstreams/plan")
        self.assertEqual(stream.skill_name, "otto-dated-work")
        for role in ("leader", "worker"):
            result = search_workstreams(self.root, self.config, role=role, query="dated")
            self.assertIn(stream.canonical_id, {row.canonical_id for row in result.workstreams})
        self.assertIn("../references/plan-week.md", stream.body)
        weekly = docs["otto:references/plan-week"]
        self.assertIn("../workstreams/dated-work.md", weekly.body)
        self.assertIn("plan_day", weekly.body)
        self.assertIn("[timing]", weekly.body)
        self.assertIn("[timing]", stream.body)
        self.assertIn("follow-up owner", weekly.body)
        body = docs["otto:references/dated-work"].body
        project, brief = [tomllib.loads(part.split("```", 1)[0])
                          for part in body.split("```toml\n")[1:]]
        for record in (project, brief):
            self.assertEqual(record["schema"], "otto.commitments.v1")
            self.assertTrue(all(item["intent"] == "proposed" for item in record["item"]))
        rows = body.split("~~~md\n", 1)[1].split("~~~", 1)[0].splitlines()[2:]
        items = {item["id"]: item for item in project["item"]}
        self.assertEqual([row.split()[1] for row in rows],
                         [key for key, item in items.items() if item["kind"] == "task"])
        self.assertEqual(project["timing"], {"intent": "proposed", "follow_up": "role:producer",
                                             "deadline": "2027-01-15T17:00:00+00:00"})
        self.assertEqual(items["L-4"]["deadline"], "2027-01-14T14:00:00+00:00")
        self.assertEqual(items["drafts"]["members"], ["L-2", "L-3"])
        self.assertEqual(items["L-4"]["needs"], ["drafts"])
        self.assertEqual(brief["item"][0]["needs"], ["studio::project:launch::L-2"])

    def test_exact_default_inventory_role_selection_and_publication(self):
        before = snapshot(self.root)
        inventory = discover_documents(self.root, self.config)
        self.assertEqual(inventory_ids(inventory), {
            "otto:" + item for item in PACKAGE_DOCUMENTS
        } | {
            "workspace:studio:roles/producer", "workspace:studio:roles/producer/draft",
            "workspace:studio:shared/workstreams/critique", "workspace:studio:stand-up",
        })
        inherited = {doc.canonical_id: doc for doc in inventory if doc.origin == "otto"}
        self.assertEqual({doc.skill_name for doc in inherited.values() if doc.skill}, PACKAGE_SKILLS)
        self.assertEqual({doc.relative.stem for doc in inherited.values() if doc.kind == "role"},
                         {"chairman", "initiative-lead", "leader", "manager",
                          "mr-backstop", "orchestrator", "qualifier", "worker"})
        self.assertEqual({doc.canonical_id for doc in inventory if doc.owner == "producer"},
                         {"workspace:studio:roles/producer", "workspace:studio:roles/producer/draft"})
        for doc in inherited.values():
            self.assertEqual(doc.root, PACKAGE_ROOT.resolve())
            self.assertTrue(doc.content_sha256)
        selected = search_workstreams(self.root, self.config, role="producer")
        self.assertEqual(selected.workstreams[0].canonical_id, "workspace:studio:roles/producer/draft")
        self.assertEqual({row.canonical_id for row in selected.workstreams},
                         {"workspace:studio:roles/producer/draft",
                          "workspace:studio:shared/workstreams/critique"} |
                         {"otto:" + item for item in PACKAGE_DOCUMENTS if item.startswith("workstreams/") and item.count("/") == 1})
        self.assertEqual({row.owner for row in search_workstreams(
            self.root, self.config, role="manager").workstreams}, {None})
        code, output, error = self.cli("guidance", "list", "--json")
        self.assertEqual((code, error), (0, ""))
        self.assertEqual({row["id"] for row in json.loads(output)}, inventory_ids(inventory))
        code, output, error = self.cli("guidance", "show", "otto:roles/manager", "--json")
        self.assertEqual((code, error), (0, ""))
        record = json.loads(output)
        self.assertEqual(record["id"], "otto:roles/manager")
        self.assertEqual(record["source"], (PACKAGE_ROOT / "guidance/roles/manager.md").read_text())
        self.assertIn("## Your workstreams", record["body"])
        self.assertIn("otto:workstreams/plan", record["body"])
        self.assertIsNone(record["verified_commit"])
        code, output, error = self.cli("guidance", "show", "otto:resource/docs/contract.md", "--json")
        self.assertEqual((code, error), (0, ""))
        self.assertEqual(json.loads(output)["source"], (PACKAGE_ROOT / "docs/contract.md").read_text())
        self.assertEqual(snapshot(self.root), before)
        expected = expected_packages(self.root, self.config)
        # Availability is not activation: with no organisation selected only the
        # workspace's own skills and the always-on stand-up front door generate.
        self.assertEqual(set(expected), {"otto-stand-up", "studio-local-draft", "studio-local-stand-up"})
        build_packages(self.root, self.config)
        self.assertEqual(check_packages(self.root, self.config), [])
        output = self.root / self.config.output
        self.assertEqual((output / "otto-stand-up/repo").resolve(), PACKAGE_ROOT.resolve())
        self.assertEqual((output / "studio-local-stand-up/repo").resolve(), self.root)
        self.assertIn("repo/docs/contract.md#", expected["otto-stand-up"][0])
        self.assertEqual(build_packages(self.root, self.config), [])
        self.assertEqual(self.cli("guidance", "show", "stand-up")[0], 1)

    def test_foreign_inherited_destination_refuses_before_mutation(self):
        destination = self.root / "installed"
        destination.mkdir()
        foreign_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(foreign_tmp.cleanup)
        foreign = Path(foreign_tmp.name)
        local_fixture(foreign)
        other = load_skill_config(foreign)
        build_packages(foreign, other)
        (destination / "otto-stand-up").symlink_to(
            foreign / other.output / "otto-stand-up", target_is_directory=True)
        build_packages(self.root, self.config)
        before = snapshot(destination)
        with self.assertRaisesRegex(ValueError, "foreign symlink"):
            install_packages(self.root, self.config, [destination], dry_run=True)
        self.assertEqual(snapshot(destination), before)
        with self.assertRaisesRegex(ValueError, "foreign symlink"):
            install_packages(self.root, self.config, [destination])
        self.assertEqual(snapshot(destination), before)


class ResolutionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.package = empty_package(self)
        write(self.root, "otto.toml", DECLARATION)
        write(self.root, "agent/roles/producer.md", ROLE)
        self.config = load_skill_config(self.root)
        self.original = stream(self.package, "guidance/workstreams/coordination.md",
                               "Packaged coordination", metadata="skill: true\n")
        self.original.write_text(self.original.read_text() + "\n## Rules\nKeep the original rule.\n")
        self.child = stream(self.package, "guidance/workstreams/check-in.md", "Check-in",
                            metadata="skill: true\nparent: otto:workstreams/coordination\n"
                                     "applies_to: producer\n",
                            procedure="Read the [original](coordination.md#rules).")
        self.replacement = stream(self.root, "agent/shared/workstreams/coordination.md",
                                  "Local coordination", metadata="skill: true\n")
        self.replacement.write_text(self.replacement.read_text() + "\n## Rules\nLocal procedure only.\n")
        self.package_id = "otto:workstreams/coordination"
        self.local_id = "workspace:studio:shared/workstreams/coordination"
        # A chosen operating model names the inherited workstreams it activates;
        # this synthetic package declares no organisation, so name them directly.
        self.config = replace(self.config,
                              replacements=((self.package_id, self.local_id),),
                              activation=frozenset({"otto:workstreams/coordination",
                                                    "otto:workstreams/check-in"}))

    def test_parent_follows_replacement_but_original_markdown_link_does_not(self):
        all_docs = discover_documents(self.root, self.config, include_replaced=True)
        original = next(doc for doc in all_docs if doc.canonical_id == self.package_id)
        child = next(doc for doc in all_docs if doc.canonical_id == "otto:workstreams/check-in")
        self.assertEqual(original.replaced_by, self.local_id)
        self.assertFalse(original.effective)
        self.assertEqual((child.parent, child.parent_id), (self.package_id, self.local_id))
        self.assertEqual(read_document(self.root, self.config, self.package_id).path, self.original)
        result = search_workstreams(self.root, self.config, role="producer")
        self.assertNotIn(self.package_id, {item.canonical_id for item in result.workstreams})
        self.assertIn(self.local_id, {item.canonical_id for item in result.workstreams})
        self.assertIn("repo/guidance/workstreams/coordination.md#rules",
                      expected_packages(self.root, self.config)["otto-check-in"][0])
        build_packages(self.root, self.config)
        output = self.root / self.config.output
        before = snapshot(output)
        self.original.write_text(self.original.read_text().replace("## Rules", "## Changed"))
        with self.assertRaisesRegex(ValueError, "missing heading"):
            build_packages(self.root, self.config)
        self.assertEqual(snapshot(output), before)

    def test_replacement_refusals_parent_refusals_and_unknown_audience(self):
        for pairs in (
            ((self.package_id, "workspace:studio:shared/workstreams/absent"),),
            ((self.local_id, self.package_id),),
            ((self.package_id, self.local_id), ("otto:workstreams/check-in", self.local_id)),
            ((self.package_id, "workspace:studio:roles/producer"),),
        ):
            with self.subTest(pairs=pairs), self.assertRaisesRegex(ValueError, "invalid guidance replacement"):
                discover_documents(self.root, replace(self.config, replacements=pairs))
        initial = self.replacement.read_text()
        self.replacement.write_text(initial.replace("---\n\n#", "parent: " + self.package_id + "\n---\n\n#"))
        with self.assertRaisesRegex(ValueError, "self, cyclic or nested parent"):
            discover_documents(self.root, self.config)
        self.replacement.write_text(initial)
        with self.assertRaisesRegex(ValueError, "ambiguous guidance identity"):
            # Without an explicit replacement, a short stem identifies two parents.
            initial_child = self.child.read_text()
            self.child.write_text(initial_child.replace(self.package_id, "coordination"))
            discover_documents(self.root, replace(self.config, replacements=()))
        self.child.write_text(initial_child.replace("applies_to: producer", "applies_to: absent"))
        with self.assertRaisesRegex(ValueError, "unknown roles"):
            discover_documents(self.root, self.config)
        self.child.write_text(initial_child.replace("applies_to: producer", "applies_to: all"))
        with self.assertRaisesRegex(ValueError, "applies_to"):
            discover_documents(self.root, self.config)

    def test_missing_package_and_foreign_role_refuse_without_retirement(self):
        build_packages(self.root, self.config)
        output = self.root / self.config.output
        before = snapshot(output)
        self.package.joinpath("guidance").rename(self.package / "hidden")
        with self.assertRaisesRegex(ValueError, "missing packaged guidance"):
            build_packages(self.root, self.config)
        self.assertEqual(snapshot(output), before)
        self.package.joinpath("hidden").rename(self.package / "guidance")
        stream(self.root, "agent/roles/unknown/foreign.md", "Foreign")
        with self.assertRaisesRegex(ValueError, "has no definition"):
            discover_documents(self.root, self.config)
        self.assertEqual(snapshot(output), before)

    def test_effective_cycle_depth_missing_parent_and_protected_replacement(self):
        second = stream(self.package, "guidance/workstreams/other.md", "Other")
        local_other = stream(self.root, "agent/shared/workstreams/other.md", "Local other",
                             metadata="parent: " + self.package_id + "\n")
        other_package_id = "otto:workstreams/other"
        other_local_id = "workspace:studio:shared/workstreams/other"
        initial = self.replacement.read_text()
        self.replacement.write_text(initial.replace(
            "---\n\n#", "parent: " + other_package_id + "\n---\n\n#"))
        both = replace(self.config, replacements=(*self.config.replacements,
                                                  (other_package_id, other_local_id)))
        with self.assertRaisesRegex(ValueError, "self, cyclic or nested parent"):
            discover_documents(self.root, both)
        with self.assertRaisesRegex(ValueError, "self, cyclic or nested parent"):
            discover_documents(self.root, self.config)
        self.replacement.write_text(initial)
        local_other.unlink()
        second.unlink()
        self.original.unlink()
        with self.assertRaisesRegex(ValueError, "missing guidance identity"):
            discover_documents(self.root, replace(self.config, replacements=()))
        write(self.package, "guidance/operating-contract.md",
              REFERENCE.format(metadata="", title="Laws", body="Keep existing authority."))
        write(self.root, "agent/operating-contract.md",
              REFERENCE.format(metadata="", title="Local laws", body="Keep existing authority."))
        with self.assertRaisesRegex(ValueError, "invalid guidance replacement"):
            discover_documents(self.root, replace(self.config, replacements=(
                ("otto:operating-contract", "workspace:studio:operating-contract"),)))

    def test_exact_copied_common_body_refuses_even_with_different_publication(self):
        copy = self.root / "agent/shared/workstreams/copied.md"
        copy.write_text(self.original.read_text().replace("skill: true", "skill: false"),
                        encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "copied inherited guidance"):
            discover_documents(self.root, self.config)

    def test_implicit_duplicate_role_and_unsafe_links(self):
        role = write(self.package, "guidance/roles/producer.md", ROLE)
        with self.assertRaisesRegex(ValueError, "duplicate role"):
            discover_documents(self.root, self.config)
        role.unlink()
        original_child = self.child.read_text()
        for address, message in (
            ("../../../foreign.md", "link escapes checkout"),
            ("file:/tmp/private.md", "file: or absolute filesystem link"),
            ("otto:workstreams/coordination#absent", "missing heading"),
            ("otto:resource/../foreign.md", "unsafe guidance resource"),
        ):
            with self.subTest(address=address), self.assertRaisesRegex(ValueError, message):
                self.child.write_text(original_child.replace("coordination.md#rules", address))
                expected_packages(self.root, self.config)
        self.child.write_text(original_child)

    def test_modern_role_view_uses_selector_and_detects_stale_sections(self):
        write(self.root, "otto.toml", DECLARATION + '\n[guidance.replacements]\n'
              f'"{self.package_id}" = "{self.local_id}"\n')
        role = self.root / "agent/roles/producer.md"
        role.write_text(role.read_text() + """
## Your workstreams

<!-- your-workstreams:start -->
<!-- your-workstreams:end -->

## Also binds you

<!-- also-binds-you:start -->
<!-- also-binds-you:end -->

## Settings you use

<!-- settings-you-use:start -->
<!-- settings-you-use:end -->
""")
        write(self.package, "guidance/settings.md", REFERENCE.format(
            metadata="", title="Settings", body="## Cadence\n<!-- applies_to: producer -->\nHourly."))
        write(self.root, "agent/settings.md", REFERENCE.format(
            metadata="", title="Local settings", body="## Cadence\nEvery thirty minutes."))
        workspace = load_workspace(self.root)
        views, errors = load_views(workspace)
        self.assertEqual(errors, [])
        self.assertEqual(sync(self.root, views), ["agent/roles/producer.md"])
        self.assertEqual(check_registered(workspace, views, errors), [])
        body = role.read_text()
        self.assertIn("[Local coordination](../shared/workstreams/coordination.md)", body)
        self.assertIn("  - [Check-in](otto:workstreams/check-in)", body)
        self.assertIn("otto:settings#cadence", body)
        self.assertIn("../settings.md#cadence", body)
        self.child.write_text(self.child.read_text().replace("Check-in", "Check in again"))
        self.assertTrue(check_registered(workspace, views, errors))
        self.assertEqual(role.read_text(), body)


class InheritedWheelTests(unittest.TestCase):
    def test_clean_installed_wheel_uses_real_default_and_package_owned_links(self):
        with tempfile.TemporaryDirectory(prefix="otto-f2-wheel-") as directory:
            scratch = Path(directory).resolve()
            self.assertFalse(scratch.is_relative_to(SOURCE))
            source = scratch / "source"
            source.mkdir()
            for filename in ("pyproject.toml", "README.md", "LICENSE"):
                shutil.copyfile(SOURCE / filename, source / filename)
            for folder in ("otto", "templates", "guidance", "docs", "packs"):
                shutil.copytree(SOURCE / folder, source / folder,
                                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            env = dict(os.environ)
            for key in ("PYTHONPATH", "PYTHONHOME"):
                env.pop(key, None)
            venv_dir = scratch / "venv"
            venv.EnvBuilder(with_pip=True).create(venv_dir)
            scripts = venv_dir / ("Scripts" if os.name == "nt" else "bin")
            python = scripts / ("python.exe" if os.name == "nt" else "python")
            otto = scripts / ("otto.exe" if os.name == "nt" else "otto")

            def run(*command, cwd=scratch):
                result = subprocess.run([str(arg) for arg in command], cwd=cwd, env=env,
                                        capture_output=True, text=True, timeout=300, check=False)
                self.assertEqual(result.returncode, 0,
                                 f"{command}\n{result.stdout}\n{result.stderr}")
                return result.stdout

            wheelhouse = scratch / "wheelhouse"
            wheelhouse.mkdir()
            run(python, "-m", "pip", "wheel", "--no-deps", "--wheel-dir", wheelhouse, source)
            wheels = list(wheelhouse.glob("banodoco_otto-*.whl"))
            self.assertEqual(len(wheels), 1)
            run(python, "-m", "pip", "install", "--no-index", "--no-deps", wheels[0])
            workspace = scratch / "workspace"
            local_fixture(workspace)
            # A misleading sibling source cannot be used as a fallback.
            write(scratch, "guidance/workstreams/plan.md", "Foreign placeholder.")
            installed_root = Path(run(python, "-I", "-c",
                "from otto.templates import PACKAGE_ROOT; print(PACKAGE_ROOT)").strip()).resolve()
            self.assertTrue(installed_root.is_relative_to(venv_dir.resolve()))
            if sys.platform == "linux":
                cli = (python, "-I", "-m", "otto.executor_conformance")
                self.assertIn("Add a CLI executor", run(*cli, "guide"))
                self.assertIn("A read-only route for Claude Code", run(*cli, "guide", "--host"))
                run(*cli, "init", "sample-claude", "--from", "claude-code")
                self.assertIn("PASS sample-claude offline", run(*cli, "check", "sample-claude"))
            rows = json.loads(run(otto, "guidance", "list", "--json", cwd=workspace))
            self.assertEqual({row["id"] for row in rows if row["origin"] == "otto"},
                             {"otto:" + name for name in PACKAGE_DOCUMENTS})
            self.assertEqual({row["skill_name"] for row in rows if row["origin"] == "otto" and row["skill"]},
                             PACKAGE_SKILLS)
            self.assertEqual({row["id"] for row in rows if row["origin"] != "otto"}, {
                "workspace:studio:roles/producer", "workspace:studio:roles/producer/draft",
                "workspace:studio:shared/workstreams/critique", "workspace:studio:stand-up"})
            record = json.loads(run(otto, "guidance", "show", "otto:stand-up", "--json", cwd=workspace))
            self.assertEqual(record["source"], (installed_root / "guidance/stand-up.md").read_text())
            self.assertIn("otto:resource/docs/contract.md#", record["body"])
            run(otto, "skills", "build", cwd=workspace)
            self.assertEqual(run(otto, "skills", "check", cwd=workspace), "")
            output = workspace / ".generated/skills"
            self.assertEqual({path.name for path in output.iterdir()},
                             {"otto-stand-up", "studio-local-draft", "studio-local-stand-up"})
            self.assertEqual((output / "otto-stand-up/repo").resolve(), installed_root)
            self.assertEqual((output / "studio-local-stand-up/repo").resolve(), workspace)
            target = output / "otto-stand-up/repo/docs/contract.md"
            self.assertEqual(target.read_bytes(), (source / "docs/contract.md").read_bytes())
            destination = scratch / "destination"
            destination.mkdir()
            dry_run = run(otto, "skills", "install", "--dry-run", "--destination", destination, cwd=workspace)
            self.assertIn("would-link " + str(destination / "otto-stand-up"), dry_run)
            self.assertEqual(list(destination.iterdir()), [])


class InheritedRepoLinkMigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="otto-inherited-repo-link-")
        self.addCleanup(self.temp.cleanup)
        self.scratch = Path(self.temp.name).resolve()
        self.workspace = self.scratch / "workspace"
        local_fixture(self.workspace)
        self.config = load_skill_config(self.workspace)

    def test_build_migrates_inherited_repo_link_from_prior_otto_checkout_or_wheel(self):
        build_packages(self.workspace, self.config)
        package = self.workspace / ".generated" / "skills" / "otto-stand-up"
        link = package / "repo"
        expected_target = os.readlink(link)

        prior_checkout = self.scratch / "prior-checkout"
        (prior_checkout / "guidance").mkdir(parents=True)
        link.unlink()
        link.symlink_to(prior_checkout, target_is_directory=True)

        errors = check_packages(self.workspace, self.config)
        self.assertTrue(any("expected canonical repo link" in error for error in errors), errors)

        actions = build_packages(self.workspace, self.config)
        self.assertIn("repo otto-stand-up", actions)
        self.assertEqual(os.readlink(link), expected_target)
        self.assertEqual(check_packages(self.workspace, self.config), [])

    def test_build_migrates_inherited_repo_link_when_prior_wheel_root_deleted(self):
        build_packages(self.workspace, self.config)
        package = self.workspace / ".generated" / "skills" / "otto-stand-up"
        link = package / "repo"
        expected_target = os.readlink(link)

        deleted_wheel_root = self.scratch / "old-venv" / "lib" / "python3.12" / "site-packages" / "otto" / "_assets"
        link.unlink()
        link.symlink_to(deleted_wheel_root, target_is_directory=True)

        actions = build_packages(self.workspace, self.config)
        self.assertIn("repo otto-stand-up", actions)
        self.assertEqual(os.readlink(link), expected_target)
        self.assertEqual(check_packages(self.workspace, self.config), [])

    def test_build_retires_stale_inherited_package_with_prior_otto_repo_link(self):
        build_packages(self.workspace, self.config)
        stale_package = self.workspace / ".generated" / "skills" / "otto-obsolete"
        stale_package.mkdir()
        (stale_package / self.config.marker).write_text(
            "otto:guidance/workstreams/obsolete.md\n"
            "version: 0.6.0\n"
            "sha256: " + "0" * 64 + "\n",
            encoding="utf-8",
        )
        (stale_package / "SKILL.md").write_text("# Obsolete\n", encoding="utf-8")
        prior_checkout = self.scratch / "prior-checkout"
        (prior_checkout / "guidance").mkdir(parents=True)
        (stale_package / "repo").symlink_to(prior_checkout, target_is_directory=True)

        actions = build_packages(self.workspace, self.config)
        self.assertIn("retired otto-obsolete", actions)
        self.assertFalse(stale_package.exists())
        self.assertEqual(check_packages(self.workspace, self.config), [])

    def test_build_refuses_foreign_inherited_repo_link_without_mutation(self):
        build_packages(self.workspace, self.config)
        package = self.workspace / ".generated" / "skills" / "otto-stand-up"
        link = package / "repo"
        foreign_existing = self.scratch / "foreign-dir"
        foreign_existing.mkdir()

        for target in (foreign_existing, self.scratch / "foreign-missing", Path("../foreign-rel")):
            with self.subTest(target=str(target)):
                link.unlink()
                link.symlink_to(target, target_is_directory=True)
                with self.assertRaisesRegex(ValueError, "expected canonical repo link"):
                    build_packages(self.workspace, self.config)
                self.assertEqual(os.readlink(link), str(target))


if __name__ == "__main__":
    unittest.main()
