"""PK-27a — collect and replay the independent consumer fixtures.

The fixtures live under ``tests/fixtures/pk27a_consumer/`` and are described by
``manifest.json``; ``tests/pk27a_consumer_fixtures.py`` is the replay helper.

What this module proves (see ``dev/projects/interoperable-packs/tasks.md`` row
``PK-27a``):

* the **previous** and **candidate** pack sources are captured, load as valid
  packs, hash to the digests the catalogue records, and differ by
  added / removed / changed rows;
* a **manual divergence** is detected, its workspace answer is refused by the
  candidate schema while the prior answer bytes are preserved, and its
  version-stamped override conflicts once the target moves;
* an example of a **skipped update** is a tracked, visible ``declined`` shard
  that only ``reopen`` ends;
* the **failure controls** — staged Git add, changed eligibility, an unmet
  dependency, revoked trust, stale-bytes trust and removal — each produce the
  refusal code the contract names;
* the synthetic **Astrid-shaped** fixture loads as a monorepo consumer, carries
  thirteen legacy registrations, numbered plans, release carry and the provider
  and product gates, and reaches no live workspace;
* every path here is **offline and deterministic**: ``offline()`` fails the run
  on any network call, and repeated materialisation yields an identical tree
  digest.

Nothing in this module spends, authenticates or reaches the network; every
workspace is a copy under a temporary directory. Run it as::

    python3 -m unittest tests.test_pk27a_consumer_fixtures
"""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import tempfile
import tomllib
import unittest

from otto.adaptations import (Answer, load_schema, override_conflicts, parse_overrides,
                              declined_passes, reopen_pass, resolve_overrides,
                              validate_answer)
from otto.config import load_workspace
from otto.inventory import compose_workspace
from otto.pack_manifest import (contribution_entries, declared_checks, declared_items,
                                diff_pack_trees, load_pack, pack_digest, plan_remove,
                                resolve_requires, verify_selection)
from otto.tool_runner import declared_tools, load_trust, run_tool

from tests.pk27a_consumer_fixtures import (APPLIES_TO, catalogue, control,
                                           eligibility_refusal, failure_path, git_repo,
                                           materialise, offline, refusal_of, source_path,
                                           tree_digest, workspace_path)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _moved_targets(before, after) -> frozenset:
    """The contribution targets whose declaration changed between two manifests.

    This is the ``moved`` set ``adaptations.resolve_override`` takes: a target
    is moved when the pack's own declaration of it changed, so an override
    written against the old revision is a reviewable conflict.
    """
    def bodies(manifest):
        out = {}
        for kind, entry in manifest.contributes.items():
            for name, body, _where in contribution_entries(kind, entry):
                if isinstance(name, str) and name:
                    out[f"{kind}.{name}"] = json.dumps(body, sort_keys=True, default=str)
        return out

    old, new = bodies(before), bodies(after)
    return frozenset(name for name in set(old) | set(new) if old.get(name) != new.get(name))


class FixtureHelpers:
    """Shared plumbing for the mixins below (plain class: collected once).

    A ``unittest.TestCase`` subclass declared here would be collected *and*
    inherited, running every control twice. Plain mixins keep one collected
    class (:class:`Pk27aConsumerFixtureTests`) while ``self.subTest`` and the
    ``assert*`` helpers still resolve through ``unittest.TestCase`` in its MRO.
    """

    def temp_root(self, name: str) -> Path:
        directory = tempfile.mkdtemp(prefix=f"pk27a-{name}-")
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)
        return Path(directory) / name

    def build(self, name: str) -> Path:
        """Materialise one workspace fixture into a fresh temporary root."""
        return materialise(name, self.temp_root(name))


class CatalogueTests(FixtureHelpers):
    def test_catalogue_covers_every_card_requirement(self):
        cases = {entry["id"] for entry in catalogue()["cases"]}
        for required in ("sources-previous-candidate", "manual-divergence", "skipped-update",
                         "staged-git-add", "changed-eligibility", "revoked-trust",
                         "removal-blocked", "astrid-shaped", "sw8-views-and-checks",
                         "sw9-ordinary-and-carried"):
            self.assertIn(required, cases)

    def test_every_case_names_provenance_and_an_existing_fixture(self):
        fixtures = catalogue()["workspaces"]
        for entry in catalogue()["cases"]:
            with self.subTest(case=entry["id"]):
                self.assertTrue(entry.get("provenance"), "a case names where it comes from")
                self.assertTrue(entry.get("expect"))
                for relative in entry["fixtures"]:
                    self.assertTrue((failure_path(relative)).exists()
                                    or any(relative.startswith(value["path"])
                                           for value in fixtures.values()),
                                    f"missing fixture {relative}")
                self.assertTrue(entry["family"] in {"pk27a", "sw8", "sw9"})

    def test_every_proved_case_names_a_test_that_exists(self):
        methods = {name for name in dir(Pk27aConsumerFixtureTests)
                   if name.startswith("test_")}
        for entry in catalogue()["cases"]:
            proved_by = entry.get("proved_by")
            if proved_by is None:
                self.assertIn(entry.get("status"), {"declared", "external"},
                              f"{entry['id']} must be proved or explicitly not yet provable")
                continue
            self.assertIn(proved_by, methods, f"{entry['id']} names no test")
            self.assertIn(entry["status"], {"proved", "oracle-pinned"})
            if entry["status"] == "oracle-pinned":
                self.assertTrue(entry["note"], f"{entry['id']} must say why it is only pinned")

    def test_every_control_declares_a_refusal_and_a_site(self):
        for name, entry in catalogue()["controls"].items():
            with self.subTest(control=name):
                self.assertTrue(entry["site"].startswith("otto."))
                self.assertTrue(entry["refusal"])
                # A control may name a fixture path (a workspace, a grant file
                # or a case file) and/or a pack id at its known location.
                for key in ("workspace", "grant", "case"):
                    if key in entry:
                        self.assertTrue(failure_path(entry[key]).exists(),
                                        f"{name}: missing {entry[key]}")
                if "pack" in entry and "/" in entry["pack"]:
                    self.assertTrue(failure_path(entry["pack"]).is_dir(),
                                    f"{name}: missing {entry['pack']}")
                if "owner" in entry:
                    self.assertTrue(entry["owner"].startswith("PK-"))
                # A control whose engine site does not exist at this base must
                # say so, name the card that activates it and carry a reason, so
                # the fixture is never mistaken for a live proof.
                if entry.get("status") == "oracle-pinned":
                    self.assertTrue(entry["activated_by"].startswith("PK-"))
                    self.assertTrue(entry["note"])

    def test_no_fixture_reaches_a_live_workspace(self):
        forbidden = ("/home/", "git@github.com", "astrid-dev.git", "api.github.com",
                     "file://", "AKIA")
        for path in sorted(failure_path("").rglob("*")):
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            for needle in forbidden:
                with self.subTest(path=path.name, needle=needle):
                    self.assertNotIn(needle, text)

    def test_offline_guard_refuses_the_network(self):
        # If offline() were a no-op the fixtures could reach a host without the
        # suite noticing, so the guard itself is proved to refuse.
        import socket
        with self.assertRaises(AssertionError):
            with offline():
                socket.create_connection(("example.invalid", 80))


class SourceCaptureTests(FixtureHelpers):
    def test_sources_capture_previous_and_candidate(self):
        recorded = catalogue()["sources"]
        with offline():
            previous = load_pack(source_path("previous"))
            candidate = load_pack(source_path("candidate"))
            digests = (pack_digest(source_path("previous")), pack_digest(source_path("candidate")))
        self.assertEqual(digests, (recorded["previous"]["digest"], recorded["candidate"]["digest"]))
        self.assertEqual(previous.id, candidate.id)
        self.assertEqual(previous.applies_to, ("software",))
        # The candidate re-declares the same id at a new revision: no fork.
        self.assertNotEqual(digests[0], digests[1])

        rows = diff_pack_trees(source_path("previous"), source_path("candidate"))
        statuses = {row["status"] for row in rows}
        self.assertEqual(statuses, {"added", "removed", "changed"})
        changed = {row["path"] for row in rows}
        self.assertIn("pack.toml", changed)
        self.assertIn("legacy/obsolete.md", {r["path"] for r in rows if r["status"] == "removed"})
        self.assertIn("tools/verify.py", {r["path"] for r in rows if r["status"] == "added"})
        # An unchanged file is not a diff row at all.
        self.assertNotIn("tools/reconcile.py", changed)

    def test_candidate_adds_one_duty_that_is_not_silently_active(self):
        with offline():
            previous = load_pack(source_path("previous"))
            candidate = load_pack(source_path("candidate"))
        before = {item["id"] for item in declared_items(previous) if item["kind"] == "roles"}
        after = {item["id"] for item in declared_items(candidate) if item["kind"] == "roles"}
        self.assertEqual(before, {"drafter"})
        self.assertEqual(after, {"drafter", "auditor"})
        # The candidate also lifts a declared floor; both facts are the *data* a
        # pin bump must surface rather than silently activate.
        self.assertEqual(declared_checks(previous.contributes)[0].floor, 80.0)
        self.assertEqual(declared_checks(candidate.contributes)[0].floor, 90.0)

    def test_digests_are_a_pure_function_of_bytes(self):
        with offline():
            self.assertEqual(pack_digest(source_path("candidate")),
                             pack_digest(source_path("candidate")))
            self.assertEqual(tree_digest(source_path("candidate")),
                             tree_digest(source_path("candidate")))


class WorkspaceShapeTests(FixtureHelpers):
    def test_sw8_fresh_software_materialises_deterministically(self):
        first, second = self.build("fresh-software"), self.build("fresh-software")
        self.assertEqual(tree_digest(first), tree_digest(second))
        with offline():
            workspace = load_workspace(first)
            selections = {entry.id: entry for entry in workspace.config.packs}
            refusals = verify_selection(first, selections["interop-demo"])
        self.assertEqual(workspace.config.name, "pk27a-fresh-software")
        self.assertEqual(refusals, ())
        self.assertEqual(selections["delivery"].origin, "wheel")
        self.assertEqual(selections["interop-demo"].origin, "git")

    def test_fresh_software_composes_only_what_it_selected(self):
        root = self.build("fresh-software")
        with offline():
            workspace = load_workspace(root)
            composed = compose_workspace(root, workspace, package_root=REPO_ROOT)
            digest = composed.inventory.digest()
            roles = composed.contributions("interop-demo", "roles")
        self.assertEqual(composed.inventory.refusals(), ())
        self.assertEqual([role.id for role in roles], ["drafter"])
        # The candidate's new duty is declared but unselected, so it is absent
        # from the composed inventory (contract section 2, "a new recommendation
        # is opt-in").
        self.assertNotIn("auditor", [role.id for role in roles])
        # Order independence: a second composition agrees.
        with offline():
            again = compose_workspace(root, load_workspace(root), package_root=REPO_ROOT)
        self.assertEqual(again.inventory.digest(), digest)

    def test_solo_lean_uses_the_local_origin(self):
        root = self.build("solo-lean")
        with offline():
            workspace = load_workspace(root)
            refusals = verify_selection(root, workspace.config.packs[0])
        selection = workspace.config.packs[0]
        self.assertEqual((selection.id, selection.origin), ("interop-demo", "local"))
        self.assertIsNone(selection.sha256)
        self.assertEqual(refusals, ())


class ManualDivergenceTests(FixtureHelpers):
    def test_manual_divergence_is_detected_and_protected(self):
        root = self.build("manual-divergence")
        divergence = catalogue()["workspaces"]["manual-divergence"]["divergence"]
        upstream = (source_path("previous") / divergence["pack_rel"]).read_text(encoding="utf-8")
        local = (root / divergence["workspace_rel"]).read_text(encoding="utf-8")
        # The workspace's own edit is a real divergence, and it is declared, not
        # hidden: otto.toml replaces the pack's procedure with the workspace's.
        self.assertNotEqual(upstream, local)
        self.assertIn("Local note", local)
        self.assertNotIn("Local note", upstream)
        declaration = (root / "otto.toml").read_text(encoding="utf-8")
        self.assertIn("[guidance.replacements]", declaration)

        # The workspace's answer validates against the previous schema and is
        # refused by the candidate schema, whose items require `snapshot`.
        previous = load_pack(source_path("previous"))
        candidate = load_pack(source_path("candidate"))
        decl = next(b for b in candidate.bindings if b.id == "drivers")
        self.assertEqual([b.id for b in candidate.bindings], ["drivers", "cadence"])
        answer_path = root / "bindings" / "interop-demo" / "drivers.json"
        before_bytes = answer_path.read_bytes()
        value = json.loads(before_bytes)
        with offline():
            validate_answer(decl, Answer("drivers", value, decl.proof),
                            schema=load_schema((source_path("previous")
                                                / "schemas" / "drivers.json").read_text()))
            code, detail = refusal_of(
                validate_answer, decl, Answer("drivers", value, decl.proof),
                schema=load_schema((source_path("candidate")
                                    / "schemas" / "drivers.json").read_text()))
        self.assertEqual(code, "binding-invalid")
        self.assertIn("snapshot", detail)
        # The refusal never touched the workspace's own answer.
        self.assertEqual(answer_path.read_bytes(), before_bytes)
        self.assertEqual(previous.bindings[0].proof, decl.proof)

    def test_version_stamped_override_conflicts_only_when_the_target_moves(self):
        root = self.build("manual-divergence")
        previous = load_pack(source_path("previous"))
        candidate = load_pack(source_path("candidate"))
        moved = _moved_targets(previous, candidate)
        self.assertIn("checks.freshness", moved)
        overrides = parse_overrides((root / ".otto" / "overrides" / "interop-demo.toml")
                                    .read_text(encoding="utf-8"))
        self.assertEqual([o.target for o in overrides], ["checks.freshness"])
        revision = catalogue()["sources"]["previous"]["revision"]
        # Authored against the revision it names: applies cleanly, no conflict.
        self.assertEqual(resolve_overrides(overrides, version=revision, moved=moved), overrides)
        self.assertEqual(override_conflicts(overrides, version=revision, moved=moved), ())
        # Moved to the candidate revision: surfaced for review, never applied.
        with offline():
            conflicts = override_conflicts(
                overrides, version=catalogue()["sources"]["candidate"]["revision"], moved=moved)
            code, _detail = refusal_of(
                resolve_overrides, overrides,
                version=catalogue()["sources"]["candidate"]["revision"], moved=moved)
        self.assertEqual([o.target for o in conflicts], ["checks.freshness"])
        self.assertEqual(code, "override-moved")


class SkippedUpdateTests(FixtureHelpers):
    def test_skipped_update_stays_visible(self):
        root = self.build("skipped-update")
        pinned = tomllib.loads((root / "otto.toml").read_text())["packs"][0]["commit"]
        with offline():
            declined = declined_passes(root)
            workspace = load_workspace(root)
        self.assertEqual(len(declined), 1)
        shard = declined[0]
        self.assertEqual((shard.pack, shard.semantic, shard.state),
                         ("interop-demo", "upgrade", "declined"))
        self.assertEqual(shard.approval, "owner:peteromallet#issuecomment-0000000000")
        # The skip is recorded against the revision the workspace still holds...
        self.assertEqual(shard.prior_revision, pinned)
        self.assertEqual(workspace.config.packs[0].commit, pinned)
        self.assertEqual(shard.prior_digest, catalogue()["sources"]["previous"]["digest"])
        # ... and names the candidate it declined to move to.
        self.assertEqual(shard.target_revision, catalogue()["sources"]["candidate"]["revision"])
        with offline():
            reopened = reopen_pass(root, "interop-demo", "upgrade")
            after = declined_passes(root)
        self.assertEqual(reopened.state, "selected")
        self.assertEqual(after, ())

    def test_the_skip_is_the_only_pass_record_in_the_fixture(self):
        root = self.build("skipped-update")
        shards = sorted((root / ".otto" / "provenance").rglob("*.toml"))
        self.assertEqual([p.name for p in shards], ["upgrade.toml"])


class FailureControlTests(FixtureHelpers):
    def test_staged_git_add_refusals(self):
        missing = control("staged-git-add-missing")
        stale = control("staged-git-add-stale-digest")

        # The reproduction: the declaration records a digest, but the bytes were
        # never materialised at the uninstalled final path.
        root = materialise("staged-git-add", self.temp_root("staged-add"))
        self.assertFalse((root / ".otto" / "packs" / "interop-demo").exists())
        with offline():
            workspace = load_workspace(root)
            refusals = verify_selection(root, workspace.config.packs[0])
        self.assertEqual([r.code for r in refusals], [missing["refusal"]])
        self.assertIn("is absent", refusals[0].detail)

        # The same declaration with the *previous* tree staged: the digest is
        # stale, so it is refused as `digest` rather than silently repinned.
        staged = self.temp_root("staged-stale")
        shutil.copytree(root, staged)
        shutil.copytree(source_path("previous"),
                        staged / ".otto" / "packs" / "interop-demo")
        with offline():
            workspace = load_workspace(staged)
            refusals = verify_selection(staged, workspace.config.packs[0])
        self.assertEqual([r.code for r in refusals], [stale["refusal"]])
        self.assertIn("recorded", refusals[0].detail)

        # Materialising the exact bytes the declaration pins clears it.
        good = self.build("staged-git-add")
        shutil.copytree(source_path("candidate"), good / ".otto" / "packs" / "interop-demo")
        with offline():
            refusals = verify_selection(good, load_workspace(good).config.packs[0])
        self.assertEqual(refusals, ())

    def test_changed_eligibility_is_refused(self):
        entry = control("changed-eligibility")
        with offline():
            manifest = load_pack(failure_path(entry["pack"]))
        self.assertEqual(manifest.applies_to, ("hub",))
        self.assertEqual(eligibility_refusal(manifest.applies_to, entry["host_template"]),
                         entry["refusal"])
        self.assertEqual(eligibility_refusal(manifest.applies_to, "hub"), None)
        # A universal pack is hosted everywhere and fails closed on capabilities
        # instead of naming a template (contract section 2).
        self.assertEqual(eligibility_refusal(("*",), "software"), None)
        # The code the oracle pins is the one the manifest parser already names.
        self.assertEqual(APPLIES_TO, entry["refusal"])
        self.assertEqual(eligibility_refusal(("hub",), "software"), APPLIES_TO)

    def test_missing_dependency_is_refused_by_name(self):
        entry = control("missing-dependency")
        with offline():
            manifest = load_pack(failure_path(entry["pack"]))
            refusals = resolve_requires(manifest, entry["selected_versions"])
        self.assertEqual([r.code for r in refusals], [entry["refusal"]])
        self.assertIn("delivery", refusals[0].detail)
        # Selecting a compatible version clears it, and the dependency is
        # *checked*, never activated.
        with offline():
            self.assertEqual(resolve_requires(manifest, {"delivery": "1.0.0"}), ())

    def test_revoked_trust_is_refused(self):
        root = self.temp_root("trust-history")
        granted = (workspace_path("fresh-software") / ".otto" / "trust.toml").read_text()
        revoked = failure_path(control("revoked-trust")["grant"]).read_text()
        commits = git_repo(root, [
            ("grant reconcile", {".otto/trust.toml": granted}, ()),
            ("revoke the grant", {".otto/trust.toml": revoked}, ()),
        ])
        self.assertEqual(len(commits), 2)
        # The grant really was in force at the earlier revision.
        with offline():
            earlier = load_trust(commits[0], repo=root)
            now = load_trust(str(root), repo=root)
        self.assertIsNotNone(earlier.for_tool("reconcile"))
        # The revoking revision keeps the schema but removes the grant, so the
        # tool is untrusted and `run_tool` refuses it before any spawn (proved
        # in the next test).
        self.assertIsNone(now.for_tool("reconcile"))
        # A grant file deleted outright is a loud refusal, never an empty grant
        # that would silently deny (or worse, silently allow).
        gone = self.temp_root("trust-gone")
        git_repo(gone, [
            ("grant reconcile", {".otto/trust.toml": granted}, ()),
            ("delete the grant", {}, (".otto/trust.toml",)),
        ])
        with offline():
            code, detail = refusal_of(load_trust, str(gone), repo=gone)
        self.assertEqual(code, "untrusted-tool")
        self.assertIn("missing", detail)

    def test_local_git_fixture_is_reproducible(self):
        # The history is built in a temp repo, never cloned, and identical input
        # yields identical commit ids: PK-27b can cite or regenerate it offline.
        granted = (workspace_path("fresh-software") / ".otto" / "trust.toml").read_text()
        revoked = failure_path(control("revoked-trust")["grant"]).read_text()
        script = [
            ("grant reconcile", {".otto/trust.toml": granted}, ()),
            ("revoke the grant", {".otto/trust.toml": revoked}, ()),
        ]
        commits = git_repo(self.temp_root("repro-a"), script)
        again = git_repo(self.temp_root("repro-b"), script)
        self.assertEqual(commits, again)
        for commit in commits:
            self.assertEqual(len(commit), 40)
            int(commit, 16)
        # The commit ids are content-addressed: the grant bytes really differ.
        self.assertNotEqual(granted, revoked)

    def test_revoked_trust_refuses_a_real_run_without_spawning(self):
        root = self.temp_root("trust-run")
        granted = (workspace_path("fresh-software") / ".otto" / "trust.toml").read_text()
        revoked = failure_path(control("revoked-trust")["grant"]).read_text()
        commits = git_repo(root, [
            ("grant reconcile", {".otto/trust.toml": granted}, ()),
            ("revoke the grant", {".otto/trust.toml": revoked}, ()),
        ])
        vendored = self.build("fresh-software") / ".otto" / "packs" / "interop-demo"
        with offline():
            manifest = load_pack(vendored)
            declared = declared_tools(manifest.contributes, pack="interop-demo")[0]
        spawned = []
        # Granted revision: the run reaches the spy, which records the argv.
        with offline():
            status = run_tool("reconcile", "compare-windows", declared=declared,
                              pack_root=vendored, workspace=root, trust_ref=commits[0],
                              spawn=lambda argv, env, cwd: spawned.append((argv, env, cwd)) or 0)
        self.assertEqual(status, 0)
        self.assertEqual(len(spawned), 1)
        argv, env, _cwd = spawned[0]
        self.assertEqual(argv[0], str(vendored / "tools" / "reconcile.py"))
        self.assertEqual(argv[1:3], ("compare-windows", "--root"))
        self.assertNotIn("AWS_SECRET_ACCESS_KEY", env)
        # Revoked revision (HEAD): refused, and the spy is never reached.
        with offline():
            code, _detail = refusal_of(run_tool, "reconcile", "compare-windows",
                                       declared=declared, pack_root=vendored, workspace=root,
                                       spawn=lambda *a, **k: spawned.append(a))
        self.assertEqual(code, "untrusted-tool")
        self.assertEqual(len(spawned), 1)

    def test_stale_bytes_trust_is_refused(self):
        root = self.temp_root("trust-stale")
        stale = failure_path(control("stale-bytes-trust")["grant"]).read_text()
        commits = git_repo(root, [("grant the old bytes", {".otto/trust.toml": stale}, ())])
        vendored = self.build("fresh-software") / ".otto" / "packs" / "interop-demo"
        with offline():
            manifest = load_pack(vendored)
            declared = declared_tools(manifest.contributes, pack="interop-demo")[0]
        self.assertEqual(pack_digest(vendored), catalogue()["sources"]["candidate"]["digest"])
        spawned = []
        with offline():
            code, detail = refusal_of(run_tool, "reconcile", "compare-windows",
                                      declared=declared, pack_root=vendored, workspace=root,
                                      trust_ref=commits[0],
                                      spawn=lambda *a, **k: spawned.append(a))
        self.assertEqual(code, "untrusted-bytes")
        self.assertIn("approves", detail)
        self.assertEqual(spawned, [])
        # An undeclared operation is refused before the byte check, too.
        with offline():
            code, _detail = refusal_of(run_tool, "reconcile", "pass-through",
                                       declared=declared, pack_root=vendored, workspace=root,
                                       trust_ref=commits[0], spawn=lambda *a, **k: None)
        self.assertEqual(code, "operation-not-declared")

    def test_removal_blocked_and_workspace_bytes_kept(self):
        entry = control("removal-blocked")
        root = self.build("removal-blocked")
        with offline():
            workspace = load_workspace(root)
            plan = plan_remove(root, workspace.config.packs, entry["pack"])
            local = plan_remove(root, workspace.config.packs, "stacked-demo")
        self.assertEqual(plan["blockers"], ["stacked-demo requires interop-demo"])
        self.assertTrue(plan["deselect_first"])
        self.assertFalse(plan["applies"])
        self.assertEqual(plan["would_delete_override"], None)
        self.assertEqual(plan["workspace_owned_kept"], "bindings/interop-demo")
        self.assertIn(".otto/packs/interop-demo/pack.toml", plan["would_delete"])
        self.assertFalse(plan["local_pack_is_workspace_authored"])
        # A local pack is the workspace's own, so removal never overwrites it.
        self.assertTrue(local["local_pack_is_workspace_authored"])
        self.assertEqual(local["workspace_owned_kept"], "bindings/stacked-demo")
        # A pack that is neither selected nor present cannot be removed.
        with offline():
            code, _detail = refusal_of(plan_remove, root, workspace.config.packs, "absent-demo")
        self.assertEqual(code, "unselected")

    def test_empty_prior_text_removal_case_is_recorded_for_pk22(self):
        entry = control("removal-empty-prior-text")
        case = json.loads(failure_path(entry["case"]).read_text(encoding="utf-8"))
        self.assertEqual(case["status"], entry["status"])
        self.assertEqual(case["owner"], entry["owner"])
        self.assertEqual(case["span"]["before"], "")
        self.assertNotEqual(case["span"]["after"], case["live"])
        self.assertEqual(case["format"], "markdown")
        self.assertEqual(case["site"], entry["site"])
        self.assertTrue(case["observed"].startswith("dev/projects/interoperable-packs/inputs.md"))


class AstridShapedTests(FixtureHelpers):
    def test_astrid_shaped_fixture_is_synthetic_and_offline(self):
        root = self.build("astrid-shaped")
        with offline():
            workspace = load_workspace(root)
            nested = load_workspace(root / "dev")
            refusals = verify_selection(root / "dev", nested.config.packs[0])
        self.assertEqual(workspace.config.name, "astrid-shaped")
        self.assertEqual(nested.config.name, "astrid-shaped-dev")
        self.assertEqual(refusals, ())

        registrations = tomllib.loads(
            (root / "registrations" / "legacy.toml").read_text(encoding="utf-8"))
        self.assertEqual(len(registrations["registration"]), 13)
        self.assertEqual({r["family"] for r in registrations["registration"]},
                         {"project", "task", "review", "local"})

        plan = (root / "plans" / "38-interoperable-packs" / "plan.md").read_text()
        self.assertIn("| 38.3 |", plan)
        release = (root / "releases" / "19.md").read_text()
        self.assertIn("## Carry", release)
        self.assertIn("## Rollback", release)

        for gate in ("provider-gate", "product-gate"):
            body = tomllib.loads((root / "env" / f"{gate}.toml").read_text())
            self.assertTrue(body["gate"][0]["owner"])
            self.assertTrue(body["gate"][0]["refuses_when"])

        matrix = tomllib.loads((root / "env" / "otto-adoption.toml").read_text())
        self.assertEqual({case["kind"] for case in matrix["case"]},
                         {"acceptance", "negative", "rollback", "boundary"})

        # Synthetic: the fixture is constructed, not a copy of the live workspace.
        self.assertNotEqual(workspace.config.name, "astrid-dev")
        self.assertEqual(workspace.config.otto.commit, catalogue()["base"])

    def test_astrid_shaped_declares_no_pack_at_the_root(self):
        # The consumer has not adopted yet, which is exactly the state PK-27a
        # prepares for while the adoption decision is pending.
        root = self.build("astrid-shaped")
        with offline():
            workspace = load_workspace(root)
        self.assertEqual(workspace.config.packs, ())
        self.assertEqual(workspace.config.name, "astrid-shaped")


class Pk27aConsumerFixtureTests(CatalogueTests, SourceCaptureTests, WorkspaceShapeTests,
                                ManualDivergenceTests, SkippedUpdateTests,
                                FailureControlTests, AstridShapedTests, unittest.TestCase):
    """The single collected class: every PK-27a fixture control in one suite."""
