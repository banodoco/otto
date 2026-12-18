"""SR-1a: the agent tree and model history view.

Inventory and design rationale
------------------------------

Sources (durable evidence, consumed read-only):

* The versioned archive manifests SR-1 already consumes. SR-1a reads the
  launch, session and model-use records they carry
  ([dispatch.md](../../dev/releases/managed-workers/dispatch.md)
  "What gets saved") and ignores unknown fields. Fields added here:
  ``dispatcher``, ``grant`` and ``machine`` (assignment record),
  ``parent_session``, ``reason``, ``route`` and ``brief_digest`` (launch
  record), ``started_at``/``ended_at`` (session lifecycle) and ``turns``
  (one model-use record per observed invocation).
* The private HB-5 usage store, through SR-1's index, so a manifest-declared
  invocation with no receipt is reported as a gap.

Design decisions:

* The tree is rebuilt from manifests, not filenames. An attempt's identity is
  its ``launch_id`` and the parent edge is ``parent_launch_id``. One spawn
  call can start several siblings, and a display name or tool-call ID can
  recur elsewhere, so reuse is reported (``name_reused``/``call_reused``) and
  never used to join.
* A replacement records ``predecessor``: an edge to the earlier attempt that
  is distinct from the parent edge, so a replacement is never a child. A
  manifest that records both is reported as a gap rather than silently
  re-parented, and an in-flight retry whose interval overlaps its predecessor
  is named, not merged.
* Model-use records are ordered by ``turn`` and deduplicated by stable
  ``event_id``/``supersedes`` identity, so a reordered or replayed upload
  yields the same history. A correction supersedes the current record for its
  launch and turn; an overlapping retry that agrees on neither is excluded
  and reported rather than counted twice.
* Each turn reports the requested binding (a resolved model wins) and the
  observed model and provider. A turn that reports only an alias keeps its
  upstream identity unknown. An observed provider that differs from the
  requested one is flagged as a fallback.
* Gaps: a missing parent or root manifest, a manifest-declared missing file,
  a declared invocation with no receipt, a session with no recorded start or
  end, and a non-terminal status.
* The operator view is private and shows models, routes and session
  identities. ``render_board_summary`` is the board-safe projection: counts
  and status only, with no model, provider, invocation, receipt, brief
  digest, session or transcript value.

CLI: ``otto session tree --manifests DIR [--usage STORE] [--board URL]
[--run RUN] [--task TASK] [--summary] [--json]``. Exit 0 resolved, 1 refused
(ambiguous/invalid), 3 missing/unknown. The lookup is read-only: no writes,
no network, no board or dispatch effect.
"""
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock
import io
import json
import tempfile
import unittest
from pathlib import Path

from otto import cli
from otto.hosts import session_index


TRANSCRIPT = "SECRET-TRANSCRIPT-xyz"
PRIVATE_PROVIDER = "secret-provider-xyz"
PRIVATE_MODEL = "secret-model-xyz"
PRIVATE_RECEIPT = "secret-receipt-xyz"
PRIVATE_DIGEST = "secret-digest-xyz"
PRIVATE_SESSION = "secret-session-xyz"


def manifest(**overrides):
    values = {
        "manifest_version": 1,
        "sequence": 1,
        "attempt_id": "att-root",
        "run": "run-1",
        "task": "proj/T-1",
        "issue": {"repo": "owner/repo", "number": 426},
        "host": "host-a",
        "host_binding": "binding-a",
        "launch_id": "att-root",
        "root_id": "att-root",
        "dispatcher": "fleet-dispatcher",
        "grant": "grant-1",
        "machine": "host-a",
        "session": "session-root",
        "started_at": "2026-12-10T01:00:00Z",
        "ended_at": "2026-12-10T02:00:00Z",
        "status": "complete",
    }
    values.update(overrides)
    return values


def turn(**overrides):
    values = {
        "event_id": "ev-1",
        "turn": 1,
        "invocation_id": "inv-1",
        "requested_provider": "provider-a",
        "requested_model": "model-a",
        "resolved_model": "model-a",
        "observed_provider": "provider-a",
        "observed_model": "model-a",
        "status": "complete",
    }
    values.update(overrides)
    return values


def build_index(manifests, events=()):
    entries = [(f"m{i}.json", item) for i, item in enumerate(manifests)]
    return session_index.build_index(entries, list(events))


def tree_for(manifests, events=(), **selectors):
    index = build_index(manifests, events)
    selectors.setdefault("run", "run-1")
    selectors.setdefault("task", "proj/T-1")
    return session_index.resolve_agent_tree(index, **selectors)


def node(tree, attempt_id):
    for item in tree.nodes:
        if item.attempt_id == attempt_id:
            return item
    raise AssertionError(f"no node {attempt_id} in tree")


def gaps_for(tree, attempt_id):
    return node(tree, attempt_id).gaps


def session_manifests():
    """A root, two same-named siblings started by one call, and turns."""
    return [
        manifest(attempt_id="att-root", launch_id="att-root", root_id="att-root",
                 name="root", slot="0", spawn_call="call-root",
                 session="session-root",
                 turns=[turn(turn=2, event_id="ev-r2", invocation_id="inv-r2",
                             requested_model="model-b", resolved_model="model-b",
                             observed_model="model-b"),
                        turn(turn=1, event_id="ev-r1", invocation_id="inv-r1")]),
        manifest(attempt_id="att-child-a", launch_id="att-child-a",
                 parent_launch_id="att-root", root_id="att-root",
                 name="helper", slot="1", spawn_call="call-1",
                 host="host-b", host_binding="binding-b",
                 session="session-child-a",
                 started_at="2026-12-10T01:05:00Z",
                 ended_at="2026-12-10T01:30:00Z", status="failed",
                 turns=[turn(event_id="ev-c1", invocation_id="inv-c1",
                             observed_provider="provider-b", retries=1,
                             fallbacks=["provider-a->provider-b"])]),
        manifest(attempt_id="att-child-b", launch_id="att-child-b",
                 parent_launch_id="att-root", root_id="att-root",
                 name="helper", slot="2", spawn_call="call-1",
                 host="host-c", host_binding="binding-c",
                 session="session-child-b",
                 started_at="2026-12-10T01:06:00Z",
                 ended_at="2026-12-10T01:40:00Z", status="open",
                 turns=[turn(event_id="ev-c2", invocation_id="inv-c2",
                             observed_alias="vendor-ghost",
                             observed_model=None)]),
    ]


class ResolutionTests(unittest.TestCase):
    def test_resolves_starter_parent_children_and_status(self):
        tree = tree_for(session_manifests(), repo="owner/repo", issue=426)
        self.assertTrue(tree.found)
        self.assertEqual(tree.repo, "owner/repo")
        self.assertEqual(tree.issue, 426)
        self.assertEqual(tree.root_attempt_id, "att-root")
        self.assertEqual(tree.starter["attempt_id"], "att-root")
        self.assertEqual(tree.starter["dispatcher"], "fleet-dispatcher")
        self.assertEqual(tree.starter["grant"], "grant-1")
        self.assertEqual(tree.starter["machine"], "host-a")
        root = node(tree, "att-root")
        self.assertEqual(root.children, ("att-child-a", "att-child-b"))
        self.assertIsNone(root.parent_attempt_id)
        self.assertEqual(root.status, "complete")
        self.assertEqual(gaps_for(tree, "att-root"), ())
        self.assertEqual(node(tree, "att-child-a").parent_attempt_id, "att-root")
        self.assertEqual(node(tree, "att-child-b").parent_attempt_id, "att-root")
        self.assertEqual(node(tree, "att-child-b").status, "open")

    def test_missing_history_is_distinct_from_a_refusal(self):
        tree = tree_for(session_manifests(), task="proj/absent", run="run-1")
        self.assertFalse(tree.found)
        self.assertEqual(tree.nodes, ())

    def test_ambiguous_lookup_is_refused(self):
        manifests = session_manifests() + [
            manifest(attempt_id="att-other", launch_id="att-other",
                     task="proj/T-2", invocations=[])]
        index = build_index(manifests)
        with self.assertRaises(session_index.SessionIndexError):
            session_index.resolve_agent_tree(index, repo="owner/repo", issue=426,
                                             run="run-1")


class ReuseTests(unittest.TestCase):
    def test_reused_names_and_call_ids_do_not_merge_launches(self):
        tree = tree_for(session_manifests())
        first, second = node(tree, "att-child-a"), node(tree, "att-child-b")
        # Same display name and same spawn call, but separate launches.
        self.assertEqual(first.attempt.name, second.attempt.name)
        self.assertEqual(first.attempt.spawn_call, second.attempt.spawn_call)
        self.assertEqual(first.attempt.launch_id, "att-child-a")
        self.assertEqual(second.attempt.launch_id, "att-child-b")
        self.assertTrue(first.name_reused and second.name_reused)
        self.assertTrue(first.call_reused and second.call_reused)
        # Each launch keeps its own session and host.
        self.assertEqual({first.session, second.session},
                         {"session-child-a", "session-child-b"})
        self.assertNotEqual(first.attempt.host, second.attempt.host)
        self.assertFalse(node(tree, "att-root").name_reused)


class ModelHistoryTests(unittest.TestCase):
    def test_turns_are_ordered_and_show_requested_versus_observed(self):
        tree = tree_for(session_manifests())
        root = node(tree, "att-root")
        self.assertEqual([item.turn for item in root.turns], [1, 2])
        first, second = root.turns
        self.assertEqual(first.requested, "model-a")
        self.assertEqual(first.observed, "model-a")
        self.assertFalse(first.provider_fallback)
        self.assertEqual(second.requested, "model-b")
        self.assertEqual(second.observed, "model-b")

    def test_provider_fallback_is_flagged(self):
        child = node(tree_for(session_manifests()), "att-child-a")
        (only,) = child.turns
        self.assertTrue(only.provider_fallback)
        self.assertEqual(only.requested_provider, "provider-a")
        self.assertEqual(only.observed_provider, "provider-b")
        self.assertEqual(only.retries, 1)
        self.assertEqual(only.fallbacks, ("provider-a->provider-b",))

    def test_unknown_model_keeps_upstream_identity_unknown(self):
        child = node(tree_for(session_manifests()), "att-child-b")
        (only,) = child.turns
        self.assertTrue(only.observed_unknown)
        self.assertIsNone(only.observed)
        self.assertEqual(only.observed_alias, "vendor-ghost")

    def test_resolved_model_wins_over_requested(self):
        manifests = [manifest(turns=[turn(
            requested_model="model-alias", resolved_model="model-real")])]
        (only,) = node(tree_for(manifests), "att-root").turns
        self.assertEqual(only.requested, "model-real")

    def test_turn_correction_supersedes_the_original(self):
        manifests = [manifest(turns=[
            turn(event_id="ev-1", turn=1, invocation_id="inv-1",
                 observed_model="model-a"),
            turn(event_id="ev-2", turn=1, invocation_id="inv-1",
                 supersedes="ev-1", observed_model="model-b"),
        ])]
        index = build_index(manifests)
        (only,) = index.attempts[0].turns
        self.assertEqual(only.event_id, "ev-2")
        self.assertEqual(only.observed, "model-b")
        self.assertEqual(index.errors, ())

    def test_overlapping_retry_records_are_excluded_not_double_counted(self):
        manifests = [manifest(turns=[
            turn(event_id="ev-1", turn=1, invocation_id="inv-1"),
            turn(event_id="ev-2", turn=1, invocation_id="inv-9"),
        ])]
        index = build_index(manifests)
        self.assertEqual(index.attempts[0].turns, ())
        self.assertTrue(any("overlapping turn" in error for error in index.errors))


class ReorderTests(unittest.TestCase):
    def test_reordered_manifest_versions_and_turns_rebuild_one_history(self):
        versions = [
            manifest(attempt_id="a", launch_id="a", root_id="a", session="s-a",
                     sequence=2, status="complete",
                     ended_at="2026-12-10T02:00:00Z",
                     turns=[turn(event_id="ev-2", turn=2, invocation_id="inv-2"),
                            turn(event_id="ev-1", turn=1, invocation_id="inv-1")]),
            manifest(attempt_id="a", launch_id="a", root_id="a", session="s-a",
                     sequence=1, status="open",
                     turns=[turn(event_id="ev-1", turn=1, invocation_id="inv-1")]),
        ]
        index = build_index(versions)
        tree = session_index.build_agent_tree(
            session_index.resolve_history(index, run="run-1", task="proj/T-1"),
            index)
        only = node(tree, "a")
        self.assertEqual([item.turn for item in only.turns], [1, 2])
        self.assertEqual(only.status, "complete")
        self.assertEqual(only.attempt.to_dict()["manifest_versions"], 2)
        self.assertEqual(index.errors, ())

    def test_manifest_file_order_does_not_change_the_tree(self):
        manifests = session_manifests()
        forward = tree_for(manifests)
        reverse = tree_for(list(reversed(manifests)))
        self.assertEqual(
            [(item.attempt_id, item.children) for item in forward.nodes],
            [(item.attempt_id, item.children) for item in reverse.nodes])
        self.assertEqual(forward.root_attempt_id, reverse.root_attempt_id)


class ReplacementTests(unittest.TestCase):
    def test_replacement_is_distinct_from_a_child(self):
        manifests = [
            manifest(attempt_id="att-1", launch_id="att-1", root_id="att-1",
                     session="s-1"),
            manifest(attempt_id="att-2", launch_id="att-2", root_id="att-1",
                     predecessor="att-1", session="s-2",
                     started_at="2026-12-10T03:00:00Z",
                     ended_at="2026-12-10T04:00:00Z"),
        ]
        tree = tree_for(manifests)
        replacement = node(tree, "att-2")
        self.assertEqual(replacement.predecessor_attempt_id, "att-1")
        self.assertIsNone(replacement.parent_attempt_id)
        self.assertEqual(tree.replacements, (("att-2", "att-1"),))
        original = node(tree, "att-1")
        self.assertNotIn("att-2", original.children)
        self.assertFalse(replacement.predecessor_overlaps)
        self.assertFalse(any("child" in gap for gap in replacement.gaps))

    def test_replacement_also_recorded_as_a_child_is_flagged(self):
        manifests = [
            manifest(attempt_id="a", launch_id="a", root_id="a", session="s-a"),
            manifest(attempt_id="b", launch_id="b", root_id="a",
                     parent_launch_id="a", predecessor="a", session="s-b"),
        ]
        tree = tree_for(manifests)
        self.assertTrue(any("also recorded as a child" in gap
                            for gap in gaps_for(tree, "b")))

    def test_in_flight_retry_overlap_is_named_not_merged(self):
        manifests = [
            manifest(attempt_id="a", launch_id="a", root_id="a", session="s-a",
                     started_at="2026-12-10T01:00:00Z",
                     ended_at="2026-12-10T02:00:00Z"),
            manifest(attempt_id="b", launch_id="b", root_id="a",
                     predecessor="a", session="s-b",
                     started_at="2026-12-10T01:30:00Z",
                     ended_at="2026-12-10T03:00:00Z"),
        ]
        tree = tree_for(manifests)
        self.assertEqual(len(tree.nodes), 2)
        retry = node(tree, "b")
        self.assertTrue(retry.predecessor_overlaps)
        self.assertTrue(any("overlaps predecessor" in gap for gap in retry.gaps))


class GapTests(unittest.TestCase):
    def test_missing_session_start_and_end_are_reported(self):
        manifests = [manifest(attempt_id="a", launch_id="a", root_id="a",
                              session="s-a", started_at=None, ended_at=None,
                              status="open")]
        gaps = gaps_for(tree_for(manifests), "a")
        self.assertTrue(any("no session start" in gap for gap in gaps))
        self.assertTrue(any("no session end" in gap for gap in gaps))
        self.assertTrue(any("non-terminal status" in gap for gap in gaps))

    def test_archive_gaps_include_missing_files_and_receipts(self):
        manifests = [manifest(attempt_id="a", launch_id="a", root_id="a",
                              session="s-a", missing=["blob-1"],
                              invocations=["inv-lost"])]
        gaps = gaps_for(tree_for(manifests, events=[]), "a")
        self.assertTrue(any("blob-1" in gap for gap in gaps))
        self.assertTrue(any("inv-lost has no receipt" in gap for gap in gaps))

    def test_missing_parent_manifest_is_a_gap_on_the_child(self):
        manifests = [manifest(attempt_id="att-child", launch_id="att-child",
                              parent_launch_id="att-gone", root_id="att-gone",
                              session="s-child")]
        tree = tree_for(manifests)
        child = node(tree, "att-child")
        self.assertIsNone(child.parent_attempt_id)
        self.assertTrue(any("att-gone" in gap for gap in child.gaps))
        self.assertTrue(any("att-gone" in gap for gap in tree.gaps))

    def test_predecessor_with_no_manifest_is_reported(self):
        manifests = [manifest(attempt_id="a", launch_id="a", root_id="a",
                              predecessor="att-gone", session="s-a")]
        gaps = gaps_for(tree_for(manifests), "a")
        self.assertTrue(any("predecessor att-gone has no manifest" in gap
                            for gap in gaps))


class BoardSummaryTests(unittest.TestCase):
    def test_summary_is_redacted(self):
        manifests = [
            manifest(attempt_id="att-1", launch_id="att-1", root_id="att-1",
                     name="root", session=PRIVATE_SESSION,
                     brief_digest=PRIVATE_DIGEST, transcript=TRANSCRIPT,
                     turns=[turn(event_id="ev-secret", invocation_id=PRIVATE_RECEIPT,
                                 observed_provider=PRIVATE_PROVIDER,
                                 observed_model=PRIVATE_MODEL,
                                 requested_model=PRIVATE_MODEL)]),
            manifest(attempt_id="att-2", launch_id="att-2", root_id="att-1",
                     predecessor="att-1", name="helper", session="s-2",
                     status="failed", turns=[]),
        ]
        tree = tree_for(manifests)
        summary = session_index.render_board_summary(tree)
        for secret in (TRANSCRIPT, PRIVATE_PROVIDER, PRIVATE_MODEL,
                       PRIVATE_RECEIPT, PRIVATE_DIGEST, PRIVATE_SESSION,
                       "ev-secret", "inv-1", "provider-a"):
            self.assertNotIn(secret, summary)
        self.assertIn("proj/T-1", summary)
        self.assertIn("run-1", summary)
        self.assertIn("2 attempt(s)", summary)
        self.assertIn("1 helper", summary)

    def test_summary_reports_missing_history_without_detail(self):
        tree = tree_for(session_manifests(), task="proj/absent", run="run-1")
        self.assertEqual(session_index.render_board_summary(tree),
                         "no history found for the requested task\n")

    def test_operator_tree_payload_keeps_private_values_out_of_the_summary(self):
        tree = tree_for(session_manifests())
        payload = json.dumps(tree.to_dict())
        summary = session_index.render_board_summary(tree)
        # Models are visible to the operator view, never to the board summary.
        self.assertIn("model-a", payload)
        self.assertNotIn("model-a", summary)
        self.assertIn("att-child-a", payload)
        self.assertNotIn("att-child-a", summary)


class ReadOnlyTests(unittest.TestCase):
    def test_tree_lookup_does_not_write(self):
        with tempfile.TemporaryDirectory(prefix="otto-sr1a-") as temp:
            root = Path(temp)
            manifests = root / "manifests"
            manifests.mkdir()
            for i, item in enumerate(session_manifests()):
                (manifests / f"m{i}.json").write_text(
                    json.dumps(item), encoding="utf-8")
            before = {path: path.read_bytes()
                      for path in sorted(root.rglob("*")) if path.is_file()}
            code, out, err = run_cli(
                "session", "tree", "--manifests", str(manifests),
                "--run", "run-1", "--task", "proj/T-1")
            self.assertEqual(code, 0, err)
            self.assertIn("starter: att-root", out)
            after = {path: path.read_bytes()
                     for path in sorted(root.rglob("*")) if path.is_file()}
            self.assertEqual(before, after)

    def test_tree_lookup_opens_no_network(self):
        with mock.patch("socket.socket", side_effect=AssertionError("network used")):
            tree = tree_for(session_manifests())
            session_index.render_agent_tree(tree)
            session_index.render_board_summary(tree)
            self.assertTrue(tree.found)


class OperatorViewTests(unittest.TestCase):
    def test_view_shows_launch_session_and_model_evidence(self):
        manifests = [manifest(attempt_id="a", launch_id="a", root_id="a",
                              session="s-a", parent_session="s-parent",
                              route="N", reason="bounded-fix",
                              brief_digest="digest-1",
                              turns=[turn(observed_alias="vendor-ghost",
                                          observed_model=None)])]
        view = session_index.render_agent_tree(tree_for(manifests))
        self.assertIn("starter: a", view)
        self.assertIn("session=s-a", view)
        self.assertIn("parent_session=s-parent", view)
        self.assertIn("route=N", view)
        self.assertIn("reason=bounded-fix", view)
        self.assertIn("brief=digest-1", view)
        self.assertIn("alias:vendor-ghost (upstream unknown)", view)


class ValidationTests(unittest.TestCase):
    def test_malformed_turn_rejects_the_attempt_not_silently(self):
        index = build_index([manifest(turns=[{"turn": 1}])])
        self.assertEqual(index.attempts, ())
        self.assertTrue(any("event_id" in error for error in index.errors))

    def test_negative_turn_or_retry_is_rejected(self):
        for bad in ({"event_id": "ev", "turn": -1},
                    {"event_id": "ev", "retries": -1},
                    {"event_id": "ev", "turn": True}):
            with self.assertRaises(session_index.SessionIndexError):
                session_index.validate_manifest(manifest(turns=[bad]))


def run_cli(*args):
    stdout, stderr = io.StringIO(), io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        try:
            code = cli.main(list(args))
        except SystemExit as exc:
            code = exc.code
    return code, stdout.getvalue(), stderr.getvalue()


class CliTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="otto-sr1a-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.manifests = self.root / "manifests"
        self.manifests.mkdir()
        self.board = "https://github.com/owner/repo/issues/426"
        for i, item in enumerate(session_manifests()):
            (self.manifests / f"m{i}.json").write_text(
                json.dumps(item), encoding="utf-8")

    def test_tree_json_exposes_starter_children_and_turns(self):
        code, out, err = run_cli(
            "session", "tree", "--manifests", str(self.manifests),
            "--board", self.board, "--run", "run-1", "--task", "proj/T-1",
            "--json")
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["schema"], session_index.SCHEMA)
        self.assertEqual(payload["root_attempt_id"], "att-root")
        self.assertEqual(payload["starter"]["dispatcher"], "fleet-dispatcher")
        by_id = {item["attempt_id"]: item for item in payload["nodes"]}
        self.assertEqual(by_id["att-root"]["children"],
                         ["att-child-a", "att-child-b"])
        self.assertEqual([item["turn"] for item in by_id["att-root"]["turns"]],
                         [1, 2])
        self.assertTrue(by_id["att-child-a"]["turns"][0]["provider_fallback"])
        self.assertTrue(by_id["att-child-b"]["turns"][0]["observed_unknown"])
        self.assertEqual(payload["errors"], [])

    def test_tree_summary_flag_prints_the_redacted_summary(self):
        code, out, err = run_cli(
            "session", "tree", "--manifests", str(self.manifests),
            "--run", "run-1", "--task", "proj/T-1", "--summary")
        self.assertEqual(code, 0, err)
        self.assertIn("attempt(s)", out)
        self.assertNotIn("model-a", out)
        self.assertNotIn("att-child-a", out)

    def test_tree_missing_history_exits_three(self):
        code, out, err = run_cli(
            "session", "tree", "--manifests", str(self.manifests),
            "--run", "run-1", "--task", "proj/absent")
        self.assertEqual(code, 3, err)
        self.assertIn("no history found", out)

    def test_tree_ambiguous_lookup_exits_one(self):
        (self.manifests / "other.json").write_text(
            json.dumps(manifest(attempt_id="att-other", launch_id="att-other",
                                task="proj/T-2", invocations=[])),
            encoding="utf-8")
        code, out, err = run_cli(
            "session", "tree", "--manifests", str(self.manifests),
            "--board", self.board, "--run", "run-1")
        self.assertEqual(code, 1)
        self.assertIn("ambiguous", err)


if __name__ == "__main__":
    unittest.main()
