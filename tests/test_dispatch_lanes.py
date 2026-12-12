"""Explicit lanes resolve before the default release in flow and pulse."""
from dataclasses import replace
from pathlib import Path
import unittest

from otto.config import load_workspace
from otto.dispatch_types import Finding, ScopeGraph
from otto.dispatch_views import LaneSelection, flow_view, pulse_view, resolve_lane
from otto.records import load_records
from test_dispatch_views import HEALTHY, WINDOW, event, v01_snapshot


CURRENT = "release:17"
NEXT = "release:18"
BRIEFS = {"lane:alpha": "releases/17/briefs/shared.md",
          "lane:beta": "releases/18/briefs/shared.md"}


class DispatchLanesTests(unittest.TestCase):
    def setUp(self):
        snap = v01_snapshot()
        self.graph = replace(snap.scope, release_lanes={CURRENT: ["lane:alpha"], NEXT: ["lane:beta"]},
                             lane_projects={"lane:alpha": ["project:alpha"], "lane:beta": ["project:beta"]})

    def test_real_workspace_records_and_release_memberships(self):
        workspace = load_workspace(Path(__file__).resolve().parents[1] / "dev")
        batch = load_records(workspace)
        paths = {str(r.ref): r.source.path for r in batch.records if str(r.ref).startswith("lane:")}
        releases = {}
        for edge in batch.relationships:
            if edge.kind == "has-lane":
                releases.setdefault(str(edge.source), []).append(str(edge.target))
        graph = ScopeGraph("workspace:dev", releases, dict.fromkeys(paths, ()), {})
        expected = LaneSelection("lane:templates", "release:organisations")
        for selector in ("templates", "lane:templates", "releases/organisations/briefs/templates.md"):
            self.assertEqual(resolve_lane(graph, lane=selector, briefs=paths,
                                          default_release="release:dispatch-mechanism"), expected)

    def test_only_explicit_release_may_disambiguate_or_exclude_a_lane(self):
        with self.assertRaisesRegex(ValueError, "ambiguous lane"):
            resolve_lane(self.graph, lane="shared", briefs=BRIEFS, default_release=CURRENT)
        expected = LaneSelection("lane:beta", NEXT)
        self.assertEqual(resolve_lane(self.graph, lane=BRIEFS["lane:beta"], briefs=BRIEFS,
                                      default_release=CURRENT), expected)
        self.assertEqual(resolve_lane(self.graph, lane="shared", briefs=BRIEFS,
                                      release=NEXT, default_release=CURRENT), expected)
        with self.assertRaisesRegex(ValueError, "not found for release"):
            resolve_lane(self.graph, lane="beta", release=CURRENT)

    def test_continuing_lane_prefers_listed_default_and_never_guesses(self):
        graph = replace(self.graph, release_lanes={NEXT: ["lane:beta"], CURRENT: ["lane:beta"]})
        self.assertEqual(resolve_lane(graph, lane="beta", default_release=CURRENT).release, CURRENT)
        self.assertEqual(resolve_lane(graph, lane="beta", release=NEXT, default_release=CURRENT).release, NEXT)
        for default in (None, "release:other"):
            with self.assertRaisesRegex(ValueError, "ambiguous release"):
                resolve_lane(graph, lane="beta", default_release=default)

    def test_unknown_or_inexact_selectors_never_fall_back(self):
        for name in ("", "unknown", "briefs/shared.md", "./" + BRIEFS["lane:beta"]):
            with self.assertRaisesRegex(ValueError, "not found"):
                resolve_lane(self.graph, lane=name, briefs=BRIEFS, default_release=CURRENT)
        for path in ("/tmp/shared.md", "../shared.md", "briefs//shared.md"):
            with self.assertRaisesRegex(ValueError, "workspace-relative"):
                resolve_lane(self.graph, lane=path, briefs={"lane:beta": path})
        with self.assertRaisesRegex(ValueError, "unknown release"):
            resolve_lane(self.graph, lane="beta", release="release:missing")
        with self.assertRaisesRegex(ValueError, "no lanes"):
            resolve_lane(self.graph, default_release="release:missing")

    def test_selected_views_use_same_counts_pool_and_descendants(self):
        snap = v01_snapshot()
        obs = replace(snap.capacity["pool:p1"], pool="pool:p2", lanes=("lane:beta",))
        allocation = replace(snap.allocations["pool:p1"], pool=obs.pool, limit=7)
        other = Finding("projection-stale", "alpha", "", "orchestrator", "fix", "task:alpha/A")
        snap = replace(snap, scope=self.graph, findings=(other,),
                       events=(*snap.events, event("started", "task:beta/X", "x1", "10:00", "x")),
                       capacity={**snap.capacity, obs.pool: obs},
                       allocations={**snap.allocations, obs.pool: allocation})
        chosen = resolve_lane(self.graph, lane="beta", default_release=CURRENT)
        flow = flow_view(snap, chosen.scope, WINDOW, health=HEALTHY)
        pulse = pulse_view(snap, WINDOW, scope=chosen.scope, health=HEALTHY)
        self.assertEqual(set(pulse.levels), {"lane:beta", "project:beta"})
        self.assertEqual(flow.counts.starts, 1)
        self.assertEqual(pulse.levels[chosen.scope].counts, flow.counts)
        self.assertEqual(pulse.capacity_by_scope[chosen.scope], flow.capacity)
        self.assertEqual(flow.capacity.limit, 7)
        self.assertNotIn(other, pulse.findings)
        self.assertTrue(pulse.healthy)
        self.assertTrue(all(f.scope in pulse.levels for f in pulse.flags))
        current = resolve_lane(self.graph, default_release=CURRENT)
        release = pulse_view(snap, WINDOW, scope=current.scope, health=HEALTHY)
        self.assertEqual(set(release.levels), {CURRENT, "lane:alpha", "project:alpha"})
        self.assertEqual(release.capacity_by_scope[CURRENT].limit, 2)
        self.assertIn(other, release.findings)

    def test_shared_project_does_not_inherit_another_lanes_pool(self):
        graph = replace(self.graph, lane_projects={"lane:alpha": ["project:alpha"],
                                                   "lane:beta": ["project:alpha"]})
        snap = replace(v01_snapshot(), scope=graph)
        for root in ("lane:beta", NEXT):
            pulse = pulse_view(snap, WINDOW, scope=root, health=HEALTHY)
            self.assertFalse(pulse.healthy)
            self.assertEqual(pulse.capacity_by_scope["project:alpha"].coverage, "unknown")
        # A pool shared by the two lanes stays wholly charged and counts once.
        obs = replace(snap.capacity["pool:p1"], lanes=("lane:alpha", "lane:beta"))
        shared = replace(snap, capacity={obs.pool: obs})
        pulse = pulse_view(shared, WINDOW, scope=NEXT, health=HEALTHY)
        self.assertTrue(pulse.healthy)
        self.assertEqual(pulse.capacity_by_scope["project:alpha"].limit, 2)

    def test_unselected_preserves_workspace_including_unassigned_projects(self):
        snap = v01_snapshot()
        default = resolve_lane(snap.scope)
        self.assertEqual(default, LaneSelection(snap.scope.workspace, None))
        original = pulse_view(snap, WINDOW, health=HEALTHY)
        self.assertIn("project:beta", original.levels)
        self.assertEqual(pulse_view(snap, WINDOW, scope=default.scope, health=HEALTHY), original)
        with self.assertRaisesRegex(ValueError, "unknown scope"):
            pulse_view(snap, WINDOW, scope="lane:missing")
