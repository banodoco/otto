"""PK-9a: the pure pack views, the ``block:packs`` Now region and the raised
pack obligation's one-owner routing (pack contract §10, §15).

Covers the row's focused proof: a stale view fails ``generated-views``; a
raised ``obligation`` routes to exactly one owner across repeated reads, a
clear and a reopen, refuses a stale view and keeps its routing under a
contradictory engine reminder; and the committed Now block stays stable for an
unrelated fact-only change.
"""
import subprocess
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from otto.adaptations import AdaptationRefused
from otto.config import load_workspace
from otto.packs.delivery.dispatch_queues import build_queue, entry_to_dict, raise_pack_obligations
from otto.inventory import PackSelection, compose, compose_workspace
from otto.pack_manifest import load_pack, pack_digest
# The engine reads guidance documents through a declared seam that the guidance
# pack fills when its readers are imported (§2: the engine never imports packs),
# so a caller that drives ``views`` directly composes it first.
from otto.packs.guidance import workstreams as _guidance_readers  # noqa: F401
from otto.runtime.brief import parse_board_header
from otto.runtime.lead_digest import (SUMMARY_KEYS, build_lead_digest,
                                      format_lead_digest_markdown)
from otto.views import check_registered, load_views, pack_views, sync, touched
from test_dispatch_views import ORCH, snapshot, state

README = """# Demo

<!-- block:packs:start -->
<!-- block:packs:end -->

Authored prose after the region.
"""

README_NO_MARKER = "# Demo\n\nNo pack region here.\n"

PACK = """version = 1
id = "cost-accounting"
name = "Cost accounting"
applies_to = "*"

[contributes.roles.accountant]
description = "Portfolio cost reconciliation."

[[contributes.obligations]]
id = "reconcile-daily"
role = "accountant"
due = "daily"
clear = "period-reconciled"

[[contributes.obligations]]
id = "review-weekly"
role = "accountant"
due = "weekly"
clear = "week-reviewed"
"""


# The pack source directories must outlive the call that composes them.
_KEEP = []


def pack_selection(pack_id="cost-accounting", text=PACK, *, origin="wheel",
                   version="1.0") -> PackSelection:
    temporary = tempfile.TemporaryDirectory()
    _KEEP.append(temporary)
    root = Path(temporary.name) / pack_id
    root.mkdir(parents=True)
    (root / "pack.toml").write_text(text, encoding="utf-8")
    return PackSelection(load_pack(root), origin, version, pack_digest(root))


class WorkspaceCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def write(self, name, body, *, root=None):
        path = (root or self.root) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
        return path

    def workspace(self, readme=README):
        self.write("otto.toml", 'version = 1\n[workspace]\nname = "demo"\n'
                               'skill_namespace = "demo-"\n[paths]\nagent = "instructions"\n')
        self.write("README.md", readme)
        return load_workspace(self.root)

    def vendored_workspace(self, readme=README):
        """The same workspace, with the pack vendored and selected ``local``.

        The ``wheel`` ``pack_selection`` above cannot be composed (its bytes live
        in a temporary directory, not under the package root), so the one
        production shape — ``compose_workspace`` over a ``[[packs]]`` entry — is
        built here.
        """
        self.write(".otto/packs/cost-accounting/pack.toml", PACK)
        self.write("otto.toml", 'version = 1\n[workspace]\nname = "demo"\n'
                               'skill_namespace = "demo-"\n[paths]\nagent = "instructions"\n'
                               '[[packs]]\nid = "cost-accounting"\norigin = "local"\n'
                               'path = ".otto/packs/cost-accounting"\n')
        self.write("README.md", readme)
        return load_workspace(self.root)

    def names(self, registry):
        views, errors = registry
        self.assertEqual(errors, [])
        return {view.name for view in views}


class PackViewTests(WorkspaceCase):
    def test_no_pack_path_is_byte_identical_to_today(self):
        workspace = self.workspace()
        self.assertNotIn("packs", self.names(load_views(workspace)))
        self.assertEqual(self.names(load_views(workspace)),
                         self.names(load_views(workspace, inventory=None)))

    def test_the_inventory_seam_is_named_inventory(self):
        # The seam name is pinned: PR #928 adds ``composed`` (a different,
        # richer object) to ``load_views``, so this view's pack-composition
        # parameter must not collide with it. The fused signature carries both
        # seams; ``pack_views`` reads only the composed inventory.
        import inspect
        self.assertIn("inventory", inspect.signature(load_views).parameters)
        self.assertIn("composed", inspect.signature(load_views).parameters)
        self.assertIn("inventory", inspect.signature(pack_views).parameters)
        self.assertNotIn("composed", inspect.signature(pack_views).parameters)

    def test_a_markerless_readme_emits_no_pack_view(self):
        workspace = self.workspace(README_NO_MARKER)
        self.assertNotIn("packs", self.names(load_views(workspace, inventory=compose([pack_selection()]))))

    def test_pack_view_renders_the_roster_and_declared_obligations(self):
        workspace = self.workspace()
        inventory = compose([pack_selection()])
        views, errors = load_views(workspace, inventory=inventory)
        self.assertEqual(errors, [])
        pack_view = next(view for view in views if view.name == "packs")
        self.assertEqual(pack_view.region, "block:packs")
        self.assertEqual(pack_view.target, "README.md")
        sync(self.root, views)
        body = (self.root / "README.md").read_text(encoding="utf-8")
        self.assertIn("- cost-accounting (wheel, v1.0)", body)
        self.assertIn("- reconcile-daily (from cost-accounting)", body)
        self.assertIn("- review-weekly (from cost-accounting)", body)
        self.assertIn("Authored prose after the region.", body)
        self.assertEqual(check_registered(workspace, views, errors), [])

    def test_the_composition_alone_wires_the_pack_view(self):
        """A caller that holds the composition need not re-pass its inventory.

        Every production caller passes ``composed=`` and nothing else, so the
        region was unreachable and ``generated-views`` could never see a stale or
        hand-edited pack block.
        """
        workspace = self.vendored_workspace()
        composed = compose_workspace(self.root, workspace)
        views, errors = load_views(workspace, composed=composed)
        self.assertEqual(errors, [])
        self.assertIn("packs", {view.name for view in views})
        pack_view = next(view for view in views if view.name == "packs")
        self.assertEqual(pack_view.region, "block:packs")
        self.assertEqual(pack_view.target, "README.md")
        sync(self.root, views)
        body = (self.root / "README.md").read_text(encoding="utf-8")
        self.assertIn("- cost-accounting (local, vlocal)", body)
        self.assertIn("- reconcile-daily (from cost-accounting)", body)
        self.assertEqual(check_registered(workspace, views, errors), [])
        # ...and the check now fails the block it could not see before.
        self.write("README.md", body.replace("- review-weekly (from cost-accounting)",
                                             "- review-weekly (from somewhere else)"))
        findings = check_registered(workspace, views, errors)
        self.assertEqual(len(findings), 1)
        self.assertIn("view packs", findings[0])
        self.assertIn("README.md", findings[0])

    def test_no_composition_still_emits_no_pack_view(self):
        """The fallback is exactly ``composed.inventory``: no composition, no
        region, so a workspace with no pack selection is byte-identical."""
        workspace = self.workspace()
        self.assertNotIn("packs", self.names(load_views(workspace, composed=None)))

    def test_stale_pack_view_fails_generated_views(self):
        workspace = self.workspace()
        views, errors = load_views(workspace, inventory=compose([pack_selection()]))
        sync(self.root, views)
        self.assertEqual(check_registered(workspace, views, errors), [])
        # A hand-edit inside the generated region is exactly what the check refuses.
        text = (self.root / "README.md").read_text(encoding="utf-8")
        self.write("README.md", text.replace("- reconcile-daily (from cost-accounting)",
                                             "- reconcile-daily (from somewhere else)"))
        findings = check_registered(workspace, views, errors)
        self.assertEqual(len(findings), 1)
        self.assertIn("view packs", findings[0])
        self.assertIn("README.md", findings[0])

    def test_committed_block_is_stable_for_an_unrelated_fact_only_change(self):
        workspace = self.workspace()
        views, errors = load_views(workspace, inventory=compose([pack_selection()]))
        sync(self.root, views)
        git = ["git", "-c", "user.email=t@example.com", "-c", "user.name=t"]
        subprocess.run([*git, "init", "-q"], cwd=self.root, check=True)
        subprocess.run([*git, "add", "-A"], cwd=self.root, check=True)
        subprocess.run([*git, "commit", "-qm", "base"], cwd=self.root, check=True)
        pack_view = next(view for view in views if view.name == "packs")
        before = (self.root / "README.md").read_text(encoding="utf-8")
        # A fact-only change: tracked provenance moves, the view's sources do not.
        self.write(".otto/provenance/cost-accounting.toml", 'digest = "moved"\n')
        for view in views:
            self.assertFalse(touched(view, self.root, "HEAD"), view.name)
        self.assertEqual(before, (self.root / "README.md").read_text(encoding="utf-8"))
        self.assertEqual(check_registered(workspace, views, errors), [])


def raised(obligation_id, role, due="daily", clear="period-reconciled", **extra):
    row = {"id": obligation_id, "role": role, "due": due, "clear": clear}
    row.update(extra)
    return row


class PackObligationRoutingTests(unittest.TestCase):
    def test_routes_to_exactly_one_owner_across_repeated_reads(self):
        snap = snapshot()
        due = [raised("reconcile-daily", "accountant"), raised("review-weekly", "accountant")]
        first = raise_pack_obligations(snap, due)
        second = raise_pack_obligations(snap, due)
        self.assertEqual(first, second)
        self.assertEqual(len(first), 2)
        self.assertEqual({entry.owner_role for entry in first}, {"accountant"})
        self.assertEqual(len({entry.identity for entry in first}), 2)

    def test_a_clear_ends_and_a_reopen_restores_exactly_one(self):
        snap = snapshot()
        due = [raised("reconcile-daily", "accountant")]
        self.assertEqual(len(raise_pack_obligations(snap, due)), 1)
        self.assertEqual(raise_pack_obligations(snap, [raised("reconcile-daily", "accountant",
                                                              open=False)]), ())
        reopened = raise_pack_obligations(snap, due)
        self.assertEqual(len(reopened), 1)
        self.assertEqual(reopened[0].obligation_id, "obligation:reconcile-daily:accountant:daily")

    def test_a_duplicate_schedule_identity_is_refused_by_name(self):
        snap = snapshot()
        due = [raised("reconcile-daily", "accountant"), raised("reconcile-daily", "accountant")]
        with self.assertRaises(AdaptationRefused) as caught:
            raise_pack_obligations(snap, due)
        self.assertEqual(caught.exception.code, "duplicate-schedule")
        # A repeated READ of one row set is not a duplicate: it still routes once.
        self.assertEqual(len(raise_pack_obligations(snap, due[:1])), 1)
        self.assertEqual(len(raise_pack_obligations(snap, due[:1])), 1)

    def test_refuses_a_stale_view(self):
        stale = replace(snapshot(), identity=replace(
            snapshot().identity, digests={"inventory": "moved"}))
        with self.assertRaises(ValueError) as caught:
            raise_pack_obligations(stale, [raised("reconcile-daily", "accountant",
                                                  evidence=(("inventory", "opened"),))])
        self.assertIn("stale-view", str(caught.exception))

    def test_an_input_the_snapshot_does_not_record_is_changed(self):
        # One change-detector (``adaptations.changed_inputs``): an input absent
        # from the snapshot's recorded digests counts as changed, so a vanished
        # fact re-opens the pass rather than silently passing on stale facts.
        snap = replace(snapshot(), identity=replace(
            snapshot().identity, digests={"inventory": "moved"}))
        with self.assertRaises(ValueError) as caught:
            raise_pack_obligations(snap, [raised("reconcile-daily", "accountant",
                                                 evidence=(("other", "opened"),))])
        self.assertIn("stale-view", str(caught.exception))

    def test_routing_is_unchanged_under_a_contradictory_engine_reminder(self):
        # The snapshot's own engine reminder points a task at the orchestrator.
        # The pack obligation is derived only from the raised set, so it still
        # routes once, to its declared owner, unchanged by that reminder.
        task = "task:alpha/A"
        reminded = snapshot(states={task: state(task, "unheld", "READY", mover=ORCH)})
        entries = raise_pack_obligations(reminded, [raised("reconcile-daily", "accountant")])
        quiet = raise_pack_obligations(snapshot(), [raised("reconcile-daily", "accountant")])
        self.assertEqual(entries, quiet)
        self.assertEqual([e.owner_role for e in entries], ["accountant"])
        # ``build_queue`` routes the reminder as its own entry and never mints a
        # second copy of the pack obligation.
        queued = build_queue(reminded, flags=())
        self.assertEqual(
            len([e for e in queued.entries if "reconcile-daily" in e.obligation_id]), 0)


class LeadDigestPackObligationTests(unittest.TestCase):
    """The runtime consumer: ``build_lead_digest`` carries the join, unchanged
    for every report that supplies no pack obligations."""

    NOW = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)

    def digest(self, **kwargs):
        from test_runtime_extract import _inputs
        return build_lead_digest(_inputs(), hours=3.0, now=self.NOW,
                                 owner_handle="owner",
                                 header_parser=parse_board_header, **kwargs)

    def test_default_leaves_the_report_unchanged(self):
        report = self.digest()
        self.assertIsNone(report["pack_obligations"])
        self.assertEqual(set(report["summary"]), set(SUMMARY_KEYS))
        self.assertNotIn("Pack Obligations", format_lead_digest_markdown(report))

    def test_raised_obligations_are_carried_without_moving_the_summary(self):
        rows = [entry_to_dict(entry) for entry in raise_pack_obligations(
            snapshot(), [raised("reconcile-daily", "accountant")])]
        report = self.digest(pack_obligations=rows)
        self.assertEqual(set(report["summary"]), set(SUMMARY_KEYS))
        self.assertEqual([row["owner_role"] for row in report["pack_obligations"]],
                         ["accountant"])
        markdown = format_lead_digest_markdown(report)
        self.assertIn("## Pack Obligations", markdown)
        self.assertIn("reconcile-daily", markdown)
        self.assertIn("**accountant**", markdown)

    def test_an_overdue_obligation_says_so(self):
        report = self.digest(pack_obligations=[{
            "obligation_id": "obligation:review-weekly:accountant:weekly",
            "owner_role": "accountant", "action": "week-reviewed",
            "due_at": "2026-01-01T09:00:00+00:00", "overdue": True}])
        self.assertIn("**overdue**", format_lead_digest_markdown(report))

if __name__ == "__main__":
    unittest.main()
