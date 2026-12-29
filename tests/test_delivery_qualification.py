"""Packaged preflight and Otto's closed workspace-delivery evidence.

The archived coverage region is a snapshot. Recompute it here without
registering a writer for a closed release. Publication, literal source version
and continuation are Otto-specific proof obligations beyond the package's
read-only preflight. Exercise them separately, including the package's
refusal to treat an unverified carry as a successful qualification.
"""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path
import shutil
import subprocess
import tempfile
import tomllib
import unittest

from otto.packs.delivery import delivery_guards as guards
from otto import checks
from otto.checks import Context, workspace_registry
from otto.config import load_workspace
# The engine reads guidance documents through a declared seam that the guidance
# pack fills when its readers are imported (§2: the engine never imports packs),
# so a caller that drives ``views``/``templates`` directly composes it first.
from otto.packs.guidance import workstreams as _guidance_readers  # noqa: F401
from otto.templates import create_project
from otto.transitions import invoke, workspace_registry as transitions
from otto.views import load_views
from tests.dev_candidate import load_candidate_dev, prepare_candidate_dev

SOURCE = Path(__file__).resolve().parents[1]
BOARD = "https://github.com/banodoco/otto/issues/61#issuecomment-1"
HEADER = "| Relation | Target | Role |\n| --- | --- | --- |\n"
CLAIM_HEADER = "| Gate | Claim | Receiver | Requirement |\n| --- | --- | --- | --- |\n"


PUBLICATION = {"M2": "m1-publication-and-ci4", "closure": "m2-qualification-publication"}


def coverage(text):
    policy = guards._qualification_policy(text)
    if set(policy) != {"M1", "M2", "closure"}:
        raise ValueError("expected M1, M2 and closure")
    for gate, claim in PUBLICATION.items():
        if policy[gate].get(claim, (None, None))[1] != "pass":
            raise ValueError(f"{gate}: missing required {claim} claim")
    return policy


def publication(identity, packet):
    claim = PUBLICATION[identity["gate"]]
    row, = [r for r in packet["claims"] if r["claim"] == claim]
    published = row.get("publication")
    if (not isinstance(published, dict)
            or not guards._sha(published.get("candidate"))
            or not guards._sha(published.get("tree"))
            or not guards._sha(published.get("artifact"), 64)
            or not guards._receipt(published.get("receipt"))
            or not guards._receipt(published.get("decision"))
            or not guards._present(published.get("version"))
            or re.search(r"\s", published["version"])
            or published.get("tag") != "v" + published["version"]
            or published.get("tag_commit") != published["candidate"]):
        raise ValueError("inconsistent exact published identity")
    if identity["gate"] == "M2":
        if any(published[k] == identity[k] for k in ("candidate", "version", "artifact")):
            raise ValueError("M1 and M2 require distinct immutable package identities")
    elif any(published[k] != identity[k] for k in ("candidate", "tree", "version", "artifact")):
        raise ValueError("published M2 does not match the selected closure candidate")


def carry(item):
    before, after = item["before"], item["after"]
    for field in ("project", "task", "history", "progress", "scope", "review_used",
                  "review_limit", "branch", "head", "remaining_scope"):
        if field not in after or field not in before or after[field] != before[field]:
            raise ValueError(f"carry-forward changed or omitted {field}")
    if (not guards._sha(after["history"], 64) or not guards._sha(after["head"])
            or not all(guards._present(after[k]) for k in ("project", "task", "remaining_scope", "branch"))
            or type(after["review_used"]) is not int or type(after["review_limit"]) is not int
            or not 0 <= after["review_used"] <= after["review_limit"]):
        raise ValueError("invalid carry history, continuation or review allowance")
    if (not guards._present(before.get("owner")) or not guards._present(after.get("owner"))
            or item.get("receiving_owner") != after["owner"]):
        raise ValueError("missing current or receiving owner")
    if not all(guards._receipt(item.get(k)) for k in ("decision", "handoff")):
        raise ValueError("carry-forward requires owner disposition and acknowledged custody")
    return after


class ArchiveTests(unittest.TestCase):
    def test_closed_release_coverage_and_receiver_view(self):
        text = (SOURCE / "dev/releases/workspace-delivery.md").read_text()
        policy = coverage(text)
        start, end = ("<!-- qualification-receivers:start -->", "<!-- qualification-receivers:end -->")
        self.assertEqual((text.count(start), text.count(end)), (1, 1))
        region = text.split(start)[1].split(end)[0]
        self.assertIn("Generated view: delivery-qualification", region)
        self.assertIn("no gate is qualified by this view", region)
        counts = []
        for gate in ("M1", "M2", "closure"):
            rows = policy[gate]
            passes = sum(req == "pass" for _, req in rows.values())
            counts.append(f"| {gate} | {passes} | {len(rows) - passes} |")
        self.assertEqual(counts, ["| M1 | 3 | 0 |", "| M2 | 8 | 4 |", "| closure | 6 | 0 |"])
        self.assertEqual([line for line in region.splitlines() if line.startswith("| ")][2:], counts)
        for gate, claim in PUBLICATION.items():
            line, = [line for line in text.splitlines() if line.startswith(f"| {gate} | {claim} |")]
            with self.subTest(gate=gate), self.assertRaisesRegex(ValueError, "missing required " + claim):
                coverage(text.replace(line + "\n", ""))

    def test_immutable_closure_publication_and_carry(self):
        releases = SOURCE / "dev/releases"
        path = releases / "workspace-delivery/evidence/closure.json"
        packet = guards._load_qualification_evidence(path)
        identity = packet["identity"]
        policy = coverage((releases / "workspace-delivery.md").read_text())
        self.assertEqual(guards._qualification_claims(policy["closure"], identity, packet), [])
        publication(identity, packet)
        # Compare with the historical observations. Later progress, branch
        # movements and package upgrades must not rewrite this proof.
        self.assertEqual(identity["candidate"], "6587318bf07f201d215f6ca859b29c3777e3d076")
        self.assertEqual(identity["version"], "0.4.0")
        for item in packet["carry"]:
            after = carry(item)
            history = json.dumps(item["history_files"], sort_keys=True, separators=(",", ":"))
            self.assertEqual(after["history"], sha256(history.encode()).hexdigest())
            self.assertEqual(item["receiving_release"], "backlog")
        self.assertCountEqual([c["after"]["task"] for c in packet["carry"]], ["CI-5S", "CI-5T"])
        self.assertCountEqual([c["task"] for c in packet["additional_carry"]], ["SW-7", "SW-8"])
        self.assertEqual(sha256(path.read_bytes()).hexdigest(),
                         "99cbe51ef5a2fff7b2ae6ce985997d0b94e08dff7155dfa0c25d6f75cbbc6fa9")


class QualificationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="otto-qualification-")
        self.addCleanup(temp.cleanup)
        self.outer = Path(temp.name).resolve()
        self.repo = self.outer / "planning"
        self.repo.mkdir()
        self.root = self.repo / "dev"
        self.root.mkdir()
        self.git(self.repo, "init", "-q", "-b", "main")
        # A local fixture advertises its own refs. No remote writes.
        self.git(self.repo, "remote", "add", "origin", self.repo.as_uri())
        config = (SOURCE / "dev/otto.toml").read_text()
        origins = tomllib.loads(config)["delivery"]["planning_origins"]
        self.write(self.root / "otto.toml", config.replace(
            json.dumps(origins), json.dumps([self.repo.as_uri()])))
        shutil.copytree(SOURCE / "dev/pipelines", self.root / "pipelines")
        shutil.copytree(SOURCE / "dev/overlays", self.root / "overlays")
        # Explicit software selection resolves all declared packs at load time.
        shutil.copytree(SOURCE / "dev/.otto/packs", self.root / ".otto/packs")
        prepare_candidate_dev(self.root)
        # The copied config keeps [adapters]: the dispatch-only module must
        # exist here, or the workspace load fails on a missing adapter.
        shutil.copy(SOURCE / "dev/dispatch_rules.py", self.root / "dispatch_rules.py")
        # Strip the [dispatch] registration from the copied otto.toml:
        # this qualification workspace is not the Otto dev workspace, so
        # it does not carry transitions/dispatch/manifest.toml or its
        # bindings. Dispatch adoption in the real dev workspace is
        # proved by the dispatch adoption tests, not by this fixture.
        config_path = self.root / "otto.toml"
        kept, skipping = [], False
        for line in config_path.read_text(encoding="utf-8").splitlines(keepends=True):
            if line.strip() in ("[dispatch]", "[guidance.replacements]"):
                skipping = True
                continue
            if skipping and line.strip().startswith("["):
                skipping = False
            if not skipping:
                kept.append(line)
        config_path.write_text("".join(kept), encoding="utf-8")
        self.assertNotIn("[dispatch]", config_path.read_text(encoding="utf-8"))
        self.write(self.repo / "otto/__init__.py", '__version__ = "1.2.3"\n')
        (self.root / "projects").mkdir()
        create_project(load_workspace(self.root), "first", template="standard")
        tasks = self.root / "projects/first/tasks.md"
        tasks.write_text(tasks.read_text().replace("| | | | | |",
            "| A-1 Work | N | — | src/file.py | focused proof |"))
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
        self.write(self.release, "# Release\n\n**Release:** workspace-delivery\n\n**Status:** active\n\n**Owner:** manager-one\n\n**Release lead:** manager-one\n\n**Board:** 130\n\n**Package version:** 1.2.3\n\n" + table
                   + "\n<!-- qualification-receivers:start -->\n"
                   + "not yet generated\n<!-- qualification-receivers:end -->\n\n"
                   + "## Relationships\n\n" + HEADER
                   + "| has-lane | lane:continuing | delivery |\n")
        self.write(self.root / "releases/workspace-delivery/briefs/continuing.md",
                   "# Lane\n\n**Lane:** continuing\n\n**Release:** workspace-delivery\n\n**Status:** active\n\n**State:** active\n\n**Go:** records\n\n**Orchestrator:** manager-one\n\n**Board:** 130\n\n## Relationships\n\n" + HEADER
                   + "| includes-project | project:first | included |\n")
        self.head = self.commit()
        self.git(self.repo, "branch", "task/first/A-1", self.head)
        self.identity = dict(release="release:workspace-delivery", gate="M2",
                             source=self.head, candidate=self.head,
                             tree=self.git(self.repo, "rev-parse", "HEAD^{tree}"),
                             version="1.2.3", artifact="a" * 64, installed="b" * 64)
        self.evidence = self.outer / "proof.json"
        self.workspace = load_workspace(self.root)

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
        return invoke(self.workspace, "delivery-qualification", argv, dry_run=dry_run)

    def assertRefused(self, result, message):
        self.assertFalse(result.ok, result)
        self.assertIn(message, "\n".join(result.missing))
        self.assertEqual((result.changed, result.posted, result.planned_changes,
                          result.planned_posts), ((), (), (), ()))

    def test_packaged_policy_and_exact_guard_have_no_effects_or_archive_writer(self):
        check = next(c for c in workspace_registry(self.workspace)
                     if c.id == "delivery-qualification-policy")
        self.assertEqual(check.run(Context(self.root)), [])
        views, errors = load_views(self.workspace)
        self.assertEqual(errors, [])
        self.assertNotIn("delivery-qualification", {v.name for v in views})
        self.assertEqual(len(coverage(self.release.read_text())["M2"]), 5)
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
        check_release_version = run_path(str(SOURCE / "scripts/check_release_version.py"))["check_release_version"]
        version_file = self.outer / "candidate-version.py"
        self.write(version_file, self.git(self.repo, "show", self.head + ":otto/__init__.py"))
        check_release_version("v" + self.identity["version"], version_file)
        wrong = dict(self.identity, version="1.2.4")
        with self.assertRaisesRegex(ValueError, "does not match"):
            check_release_version("v" + self.packet(wrong)["identity"]["version"], version_file)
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
        self.assertRefused(self.invoke(), "does not match the advertised planning ref")
        self.assertNotEqual(latest, self.head)

    def test_package_milestones_are_distinct_selected_gates(self):
        self.assertRefused(self.invoke(gate="M1"), "stale qualification packet identity")
        identity = dict(self.identity, gate="M1")
        self.assertTrue(self.invoke(self.packet(identity), gate="M1").ok)
        publication(self.identity, self.packet())
        packet = self.packet()
        packet["claims"][-1]["publication"].update(
            candidate=self.identity["candidate"], tag_commit=self.identity["candidate"])
        with self.assertRaisesRegex(ValueError, "M1 and M2 require distinct immutable package identities"):
            publication(self.identity, packet)
        packet = self.packet()
        packet["claims"][-1]["publication"]["tag_commit"] = "f" * 40
        with self.assertRaisesRegex(ValueError, "inconsistent exact published"):
            publication(self.identity, packet)
        self.assertRefused(self.invoke(gate="other"), "unknown selected qualification gate")

    def check_closure(self, packet):
        identity = packet["identity"]
        policy = coverage(self.release.read_text())
        errors = guards._qualification_claims(policy["closure"], identity, packet)
        if errors:
            raise ValueError(", ".join(errors))
        publication(identity, packet)
        records, index = guards._graph(self.workspace)
        release = guards._ref(records, "release", identity["release"])
        open_rows = {(str(edge.target), row.task_id): row
                     for lane in index.outgoing(release, "has-lane")
                     for edge in index.outgoing(lane.target, "includes-project")
                     for row in guards._tasks(self.workspace, records[edge.target])
                     if row.progress.startswith("[ ]")}
        for item in packet["carry"]:
            after = carry(item)
            row = open_rows.pop((after["project"], after["task"]), None)
            if row is None or (row.progress, row.scope) != (after["progress"], after["scope"]):
                raise ValueError("carry does not preserve the canonical open task")
            if item.get("receiving_release") != "backlog":
                target = item.get("receiving_release")
                if not target or target == str(release) or not any(
                        str(ref) == target and ref.kind == "release" and
                        guards._state(record) in guards.CURRENT | {"queued", "draft"}
                        for ref, record in records.items()):
                    raise ValueError("unknown or invalid receiving release")
            branch = "refs/heads/" + after["branch"]
            self.git(self.repo, "check-ref-format", branch)
            if self.git(self.repo, "ls-remote", "origin", branch) != after["head"] + "\t" + branch:
                raise ValueError("continuation branch no longer has the exact carried head")
        if open_rows:
            raise ValueError("open task lacks authorized carry-forward")

    def test_closure_requires_canonical_carry_and_preserves_history_branch_and_reviews(self):
        identity = dict(self.identity, gate="closure")
        packet = self.packet(identity)
        packet["carry"] = []
        with self.assertRaisesRegex(ValueError, "open task lacks authorized carry-forward"):
            self.check_closure(packet)
        ref = next(r for r in guards._graph(self.workspace)[0].values()
                   if str(r.ref) == "project:first")
        row = guards._tasks(self.workspace, ref)[0]
        observation = dict(project="project:first", task=row.task_id, progress=row.progress,
                           scope=row.scope, history="c" * 64, review_used=1, review_limit=1,
                           branch="task/first/A-1", head=self.head,
                           remaining_scope="focused repair", owner="manager-one")
        packet["carry"] = [dict(before=dict(observation), after=dict(observation),
                                receiving_owner="manager-one", receiving_release="backlog",
                                decision=BOARD, handoff=BOARD)]
        self.assertRefused(self.invoke(packet, gate="closure"), "requires an explicit local qualification policy")
        self.check_closure(packet)
        for field, value in (("history", "d" * 64), ("head", "e" * 40),
                             ("review_used", 0), ("branch", "task/new/A-1"),
                             ("remaining_scope", "expanded"), ("task", "A-2")):
            with self.subTest(field=field):
                changed = deepcopy(packet)
                changed["carry"][0]["after"][field] = value
                with self.assertRaisesRegex(ValueError, f"carry-forward changed or omitted {field}"):
                    self.check_closure(changed)
        for field, value, error in (
                ("receiving_owner", "manager-two", "missing current or receiving owner"),
                ("decision", "pending", "requires owner disposition"),
                ("receiving_release", None, "unknown or invalid receiving release")):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, error):
                changed = deepcopy(packet)
                changed["carry"][0][field] = value
                self.check_closure(changed)
        changed = deepcopy(packet)
        for field in ("before", "after"):
            changed["carry"][0][field]["head"] = "f" * 40
        with self.assertRaisesRegex(ValueError, "continuation branch no longer has the exact carried head"):
            self.check_closure(changed)
        changed = deepcopy(packet)
        changed["claims"][-1]["publication"]["artifact"] = "f" * 64
        with self.assertRaisesRegex(ValueError, "published M2 does not match the selected closure candidate"):
            self.check_closure(changed)

    def test_policy_malformed_or_missing_required_claim_refuses(self):
        text = self.release.read_text()
        self.release.write_text(text.replace("| M2 | candidate-build | manager-one | pass |\n", ""))
        check = next(c for c in workspace_registry(self.workspace)
                     if c.id == "delivery-qualification-policy")
        self.assertIn("missing required candidate-build", "\n".join(check.run(Context(self.root))))
        self.assertRefused(self.invoke(), "local record differs from advertised source")
        self.assertRefused(self.invoke(source=self.commit()), "missing required candidate-build")

    def test_removed_publication_row_cannot_qualify_the_preserved_packet(self):
        for gate, claim in PUBLICATION.items():
            with self.subTest(gate=gate):
                original = self.release.read_text()
                self.release.write_text(original.replace(f"| {gate} | {claim} | manager-one | pass |\n", ""))
                with self.assertRaisesRegex(ValueError, "missing required " + claim):
                    coverage(self.release.read_text())
                identity = dict(self.identity, gate=gate, source=self.commit())
                self.assertRefused(self.invoke(self.packet(identity), **identity),
                                   claim + ": not a claim for selected gate")
                self.release.write_text(original)

    def test_dev_workspace_passes_its_declared_shapes(self):
        # DS-12.2: the real dev workspace's records satisfy the declared record
        # shapes. The four checks that read those shapes run on the real workspace,
        # through the same registry the `otto check` command runs.
        from otto.cli import _workspace_registry
        workspace = load_candidate_dev()
        readers = {"relationship-validity", "delivery-invariants",
                  "delivery-qualification-policy", "declared-transitions"}
        registry = [e for e in _workspace_registry(workspace) if e.id in readers]
        self.assertEqual({e.id for e in registry}, readers)
        context = Context(workspace.root)
        self.assertEqual(checks.run_registry(context, registry, ordered=True), 0)

    def test_dev_delivery_registry_selects_packaged_guards(self):
        workspace = load_candidate_dev()
        self.assertEqual(workspace.config.adapters.module, "dispatch_rules.py")
        # P3-F1b lifted the guard reads into the engine (``otto.transitions``), so
        # these entries' callables are engine code; the ``[package: …]`` label
        # still names the delivery pack that contributes them.
        for name in ("delivery-invariants", "delivery-qualification-policy"):
            entries = [e for e in workspace_registry(workspace, listing=True) if e.id == name]
            self.assertEqual(len(entries), 1, name)
            self.assertIn("[package: otto.packs.delivery.delivery_guards]", entries[0].description)
            self.assertEqual(entries[0].run.__module__, "otto.transitions")
        for name in ("delivery-ready", "delivery-completion", "delivery-qualification"):
            entries = [e for e in transitions(workspace) if e.name == name]
            self.assertEqual(len(entries), 1, name)
            self.assertIn("[package: otto.packs.delivery.delivery_guards]", entries[0].description)
            self.assertEqual(entries[0].guards[-1].run.__module__, "otto.transitions")
