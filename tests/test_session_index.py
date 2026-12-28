"""SR-1: read-only task and session history index.

Inventory and design rationale
------------------------------

Sources (durable evidence, consumed read-only):

* Versioned archive manifests, one manifest version per run attempt. The
  manifest schema is owned by the log-backup project (LB-3); SR-1 consumes
  a documented subset and ignores unknown fields. Fields consumed:
  ``manifest_version``, ``sequence``, ``attempt_id``/``launch_id``,
  ``run``, ``task``, ``issue``, ``host``, ``host_binding``, ``workspace``,
  ``generation``, ``parent_launch_id``, ``predecessor``, ``root_id``,
  ``session``, ``name``, ``slot``, ``spawn_call``, ``status``,
  ``requested_model``, ``observed_model``, ``uploaded_at``,
  ``last_verified_upload``, ``missing``, ``digest`` and ``invocations``.
* The private HB-5 usage store (``otto/usage.py``). Each effective event
  carries ``invocation_id``, ``run``, ``task``, ``host_binding`` and the
  public grouping fields.

Design decisions:

* An attempt is identified by ``attempt_id``. Manifests for one attempt
  are its versions (ordered by ``sequence``); the highest sequence owns
  the attempt identity. ``launch_id`` defaults to ``attempt_id`` and links
  the root/child tree.
* A usage invocation attaches to an attempt when the manifest declares it
  in ``invocations``, or when exactly one attempt matches
  ``(run, task, host_binding)``. A receipt with no owner is *unattached*;
  one with several owners is *ambiguous*. Both are reported, never guessed.
* Usage receipts are deduplicated by ``event_id`` (identical retry) and by
  the ``supersedes`` chain (the latest correction wins). Each invocation is
  counted once.
* The index stores references only: attempt identity, archive references
  and invocation IDs. It never stores transcripts, prompts, patches or
  provider receipts. The public usage summary exposes grouping fields and
  token totals, never provider/model/override.
* A lookup resolves a board URL (repo + issue) plus run and task. Several
  distinct tasks in the result is an ambiguity and is refused; several
  attempts for one task is the history. Missing history (no attempt, a
  parent/root launch with no manifest, or a declared invocation with no
  receipt) is reported distinctly from a refusal.

CLI: ``otto session history --manifests DIR [--usage STORE] [--board URL]
[--run RUN] [--task TASK] [--json]``. Exit 0 resolved, 1 refused
(ambiguous/invalid), 3 missing/unknown.
"""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import tempfile
import unittest
from pathlib import Path

from otto import cli, usage
from otto.hosts import session_index


TRANSCRIPT = "SECRET-TRANSCRIPT-xyz"
PRIVATE_PROVIDER = "secret-provider-xyz"
PRIVATE_MODEL = "secret-model-xyz"
PRIVATE_OVERRIDE = "secret-override-xyz"


def manifest(**overrides):
    values = {
        "manifest_version": 1,
        "sequence": 1,
        "attempt_id": "att-1",
        "run": "run-1",
        "task": "proj/T-1",
        "issue": {"repo": "owner/repo", "number": 426},
        "host": "host-a",
        "host_binding": "binding-a",
        "launch_id": "att-1",
        "root_id": "att-1",
        "status": "complete",
    }
    values.update(overrides)
    return values


def usage_event(**overrides):
    values = {
        "invocation_id": "inv-1", "run": "run-1", "actor": "worker-1",
        "host_binding": "binding-a", "observed_at": "2026-12-10T01:00:00Z",
        "route": "N", "role": "worker", "task": "proj/T-1",
        "basis": "runtime-observed", "evidence": "receipt-1",
        "provider": PRIVATE_PROVIDER, "model": PRIVATE_MODEL,
        "override": PRIVATE_OVERRIDE,
        "tokens": {"input": 10, "output": 5, "total": 15},
    }
    values.update(overrides)
    return usage.make_record(**values)


def v2_event(**overrides):
    """One valid v2 leaf row (CA-1a) built through the live HB-5 writer."""
    values = {
        "root_session_id": "root-1", "entry_id": "entry-1",
        "session_timestamp": "2026-12-01T00:00:00Z",
        "run": "run-1", "actor": "worker-1", "host_binding": "binding-a",
        "observed_at": "2026-12-01T00:00:01Z", "route": "N", "role": "worker",
        "task": "proj/T-1", "basis": "runtime-observed", "evidence": "receipt-1",
        "project": "otto", "workspace": "otto-dev",
        "lane": "live-improvement-loop", "agent_type": "task",
        "tokens": {"input": 10, "output": 5, "total": 15,
                   "cache_read": 2, "cache_write": 1, "reasoning": 3},
    }
    values.update(overrides)
    return usage.make_v2_record(**values)


def write_store(path, events):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(
        json.dumps(event, sort_keys=True, separators=(",", ":")) + "\n"
        for event in events), encoding="utf-8")
    return path


def run_cli(*args):
    stdout, stderr = io.StringIO(), io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        try:
            code = cli.main(list(args))
        except SystemExit as exc:
            code = exc.code
    return code, stdout.getvalue(), stderr.getvalue()


class BoardUrlTests(unittest.TestCase):
    def test_parses_issue_url_and_short_form(self):
        self.assertEqual(
            session_index.parse_board_url("https://github.com/banodoco/otto/issues/426"),
            ("banodoco/otto", 426))
        self.assertEqual(
            session_index.parse_board_url(
                "https://github.com/banodoco/otto/issues/426#issuecomment-1"),
            ("banodoco/otto", 426))
        self.assertEqual(session_index.parse_board_url("banodoco/otto#426"),
                         ("banodoco/otto", 426))

    def test_rejects_non_issue_reference(self):
        for value in ("", "banodoco/otto", "https://github.com/banodoco/otto/pull/1",
                      "not a url"):
            with self.assertRaises(session_index.SessionIndexError):
                session_index.parse_board_url(value)


class ManifestLoadingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="otto-sr1-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_directory_reads_every_json_file(self):
        (self.root / "a.json").write_text(json.dumps(manifest()), encoding="utf-8")
        (self.root / "nested").mkdir()
        (self.root / "nested" / "b.json").write_text(
            json.dumps([manifest(attempt_id="att-2", launch_id="att-2")]),
            encoding="utf-8")
        entries, errors = session_index.load_manifests(self.root)
        self.assertEqual(errors, [])
        self.assertEqual(len(entries), 2)

    def test_invalid_json_is_reported_not_raised(self):
        (self.root / "bad.json").write_text("{not json", encoding="utf-8")
        entries, errors = session_index.load_manifests(self.root)
        self.assertEqual(entries, [])
        self.assertEqual(len(errors), 1)

    def test_missing_source_is_reported(self):
        entries, errors = session_index.load_manifests(self.root / "absent")
        self.assertEqual(entries, [])
        self.assertIn("not found", errors[0])

    def test_validate_rejects_missing_identity(self):
        with self.assertRaises(session_index.SessionIndexError):
            session_index.validate_manifest({"run": "r", "task": "t",
                                             "manifest_version": 1, "sequence": 1})
        with self.assertRaises(session_index.SessionIndexError):
            session_index.validate_manifest(manifest(manifest_version=99))


class IndexTests(unittest.TestCase):
    def build(self, manifests, events=()):
        entries = [(f"m{i}.json", item) for i, item in enumerate(manifests)]
        return session_index.build_index(entries, list(events))

    def test_maps_archive_refs_and_invocations_to_attempts(self):
        index = self.build(
            [manifest(sequence=1, uploaded_at="t1"),
             manifest(sequence=2, uploaded_at="t2")],
            [usage_event(invocation_id="inv-1")])
        self.assertEqual(len(index.attempts), 1)
        attempt = index.attempts[0]
        self.assertEqual([ref.sequence for ref in attempt.archive_refs], [1, 2])
        self.assertEqual(attempt.invocation_ids, ("inv-1",))
        self.assertIs(index.attempt_for_invocation("inv-1"), attempt)
        self.assertIs(index.attempt_for_archive_ref("att-1", 1, 2), attempt)
        self.assertIsNone(index.attempt_for_invocation("missing"))

    def test_declared_invocation_without_receipt_is_missing(self):
        index = self.build([manifest(invocations=["inv-1", "inv-2"])],
                           [usage_event(invocation_id="inv-1")])
        self.assertEqual(index.missing_receipts, ("inv-2",))

    def test_join_by_run_task_and_binding(self):
        index = self.build(
            [manifest(attempt_id="a", launch_id="a", host_binding="binding-a"),
             manifest(attempt_id="b", launch_id="b", host_binding="binding-b")],
            [usage_event(invocation_id="inv-a", host_binding="binding-a"),
             usage_event(invocation_id="inv-b", host_binding="binding-b")])
        self.assertEqual(index.attempt_for_invocation("inv-a").attempt_id, "a")
        self.assertEqual(index.attempt_for_invocation("inv-b").attempt_id, "b")
        self.assertEqual(index.unattached, ())

    def test_unattached_and_ambiguous_invocations_are_reported(self):
        # Two attempts share (run, task, binding); an invocation that names
        # only that binding cannot be attributed to one of them.
        index = self.build(
            [manifest(attempt_id="a", launch_id="a", host_binding="binding-a"),
             manifest(attempt_id="b", launch_id="b", host_binding="binding-a")],
            [usage_event(invocation_id="inv-orphan", run="other-run"),
             usage_event(invocation_id="inv-ambiguous", host_binding="binding-a")])
        self.assertEqual(index.unattached, ("inv-orphan",))
        self.assertEqual(index.ambiguous,
                         (("inv-ambiguous", ("a", "b")),))
        self.assertIsNone(index.attempt_for_invocation("inv-ambiguous"))


class DedupTests(unittest.TestCase):
    def test_identical_retry_counts_once(self):
        event = usage_event()
        effective, errors = session_index.dedupe_usage([event, dict(event)])
        self.assertEqual(errors, [])
        self.assertEqual(len(effective), 1)

    def test_superseding_correction_wins(self):
        first = usage_event()
        correction = usage_event(supersedes=first["event_id"], route="X")
        effective, errors = session_index.dedupe_usage([first, correction])
        self.assertEqual(errors, [])
        self.assertEqual(len(effective), 1)
        self.assertEqual(effective[0]["route"], "X")

    def test_conflicting_event_is_excluded(self):
        first = usage_event()
        conflict = usage_event(route="X")  # no supersedes -> conflict
        effective, errors = session_index.dedupe_usage([first, conflict])
        self.assertEqual(effective, [])
        self.assertEqual(len(errors), 1)

    def test_index_dedups_receipts_from_a_store(self):
        temp = tempfile.TemporaryDirectory(prefix="otto-sr1-")
        self.addCleanup(temp.cleanup)
        store = write_store(Path(temp.name) / "usage.jsonl",
                            [usage_event(), usage_event()])
        events, errors = usage.read_records(store)
        self.assertEqual(errors, [])
        index = session_index.build_index(
            [("m.json", manifest())], events)
        self.assertEqual(len(index.receipts), 1)
        self.assertEqual(index.attempts[0].invocation_ids, ("inv-1",))


class ForeignTurnTests(unittest.TestCase):
    def test_a_turn_from_a_foreign_launch_is_excluded_and_reported(self):
        record = manifest(turns=[{
            "event_id": "ev-foreign", "turn": 1, "launch_id": "att-9",
            "invocation_id": "inv-foreign"}])
        index = session_index.build_index([("m.json", record)])
        self.assertEqual(index.attempts[0].turns, ())
        self.assertTrue(any("att-9" in error for error in index.errors))

    def test_a_turn_without_a_launch_uses_the_enclosing_launch(self):
        record = manifest(turns=[{
            "event_id": "ev-1", "turn": 1, "invocation_id": "inv-1"}])
        index = session_index.build_index([("m.json", record)])
        (only,) = index.attempts[0].turns
        self.assertEqual(only.launch_id, "att-1")
        self.assertEqual(index.errors, ())


class ManifestIdentityTests(unittest.TestCase):
    def test_attempt_id_conflict_never_joins_history_between_tasks(self):
        first = manifest(sequence=1, run="run-a", task="a/T-1",
                         issue={"repo": "owner/a", "number": 1}, invocations=["old"])
        second = manifest(sequence=2, run="run-b", task="b/T-1",
                          issue={"repo": "owner/b", "number": 1}, invocations=["new"])
        index = session_index.build_index([first, second])
        self.assertTrue(index.errors)
        self.assertEqual(index.attempts, ())
        self.assertIsNone(index.attempt_for_invocation("old"))
        self.assertIsNone(index.attempt_for_invocation("new"))

    def test_declared_invocation_cannot_import_another_tasks_usage(self):
        record = manifest(invocations=["inv-1"])
        foreign = usage_event(invocation_id="inv-1", run="foreign-run", task="other/T-1")
        index = session_index.build_index([record], [foreign])
        self.assertTrue(index.errors)
        self.assertIsNone(index.attempt_for_invocation("inv-1"))
        self.assertNotIn("inv-1", index.attempts[0].invocation_ids)

    def test_conflicting_same_sequence_is_refused(self):
        first = manifest(sequence=1, invocations=["a"])
        second = manifest(sequence=1, invocations=["b"])
        index = session_index.build_index([first, second])
        self.assertTrue(index.errors)
        self.assertEqual(index.attempts, ())


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.manifests = [
            manifest(attempt_id="att-root", launch_id="att-root", root_id="att-root",
                     host="host-a", host_binding="binding-a",
                     invocations=["inv-root"]),
            manifest(attempt_id="att-child", launch_id="att-child",
                     parent_launch_id="att-root", root_id="att-root",
                     host="host-b", host_binding="binding-b",
                     invocations=["inv-child"]),
        ]
        self.events = [
            usage_event(invocation_id="inv-root", host_binding="binding-a"),
            usage_event(invocation_id="inv-child", host_binding="binding-b"),
        ]
        self.index = session_index.build_index(
            [(f"m{i}.json", item) for i, item in enumerate(self.manifests)],
            self.events)

    def test_resolves_root_and_children_across_machines(self):
        history = session_index.resolve_history(
            self.index, repo="owner/repo", issue=426, run="run-1", task="proj/T-1")
        self.assertTrue(history.found)
        self.assertEqual(history.root_attempt_id, "att-root")
        self.assertEqual(history.children, {"att-root": ("att-child",)})
        self.assertEqual({a.attempt_id for a in history.attempts},
                         {"att-root", "att-child"})
        self.assertEqual(history.usage["total_invocations"], 2)
        self.assertEqual(history.missing, ())

    def test_lookup_by_task_across_machines(self):
        history = session_index.resolve_history(self.index, task="proj/T-1")
        self.assertEqual(len(history.attempts), 2)
        self.assertEqual({a.host for a in history.attempts}, {"host-a", "host-b"})

    def test_missing_history_is_distinct_from_refusal(self):
        history = session_index.resolve_history(
            self.index, run="run-1", task="proj/absent")
        self.assertFalse(history.found)
        self.assertEqual(history.attempts, ())

    def test_ambiguous_lookup_is_refused(self):
        manifests = self.manifests + [
            manifest(attempt_id="att-other", launch_id="att-other",
                     task="proj/T-2", invocations=[])]
        index = session_index.build_index(
            [(f"m{i}.json", item) for i, item in enumerate(manifests)], self.events)
        with self.assertRaises(session_index.SessionIndexError):
            session_index.resolve_history(index, repo="owner/repo", issue=426,
                                          run="run-1")

    def test_exact_task_wins_over_a_shared_prefix(self):
        manifests = self.manifests + [
            manifest(attempt_id="att-other", launch_id="att-other",
                     task="proj/T-10", invocations=[])]
        index = session_index.build_index(
            [(f"m{i}.json", item) for i, item in enumerate(manifests)], self.events)
        history = session_index.resolve_history(index, task="proj/T-1")
        self.assertEqual({a.task for a in history.attempts}, {"proj/T-1"})

    def test_duplicate_launch_identity_cannot_choose_a_parent(self):
        records = [manifest(attempt_id="a", launch_id="same"),
                   manifest(attempt_id="b", launch_id="same"),
                   manifest(attempt_id="c", launch_id="child", parent_launch_id="same")]
        index = session_index.build_index(records)
        with self.assertRaisesRegex(session_index.SessionIndexError, "ambiguous launch"):
            session_index.resolve_history(index, task="proj/T-1", run="run-1")

    def test_same_task_across_runs_requires_explicit_run(self):
        records = [manifest(attempt_id="a", launch_id="a", run="run-a"),
                   manifest(attempt_id="b", launch_id="b", run="run-b")]
        index = session_index.build_index(records)
        with self.assertRaisesRegex(session_index.SessionIndexError, "ambiguous run"):
            session_index.resolve_history(index, task="proj/T-1")
        self.assertEqual(len(session_index.resolve_history(index, task="proj/T-1", run="run-a").attempts), 1)

    def test_same_task_across_boards_requires_explicit_board(self):
        records = [manifest(attempt_id="a", launch_id="a",
                            issue={"repo": "owner/a", "number": 1}),
                   manifest(attempt_id="b", launch_id="b",
                            issue={"repo": "owner/b", "number": 1})]
        index = session_index.build_index(records)
        with self.assertRaisesRegex(session_index.SessionIndexError, "ambiguous board"):
            session_index.resolve_history(index, task="proj/T-1", run="run-1")
        self.assertEqual(len(session_index.resolve_history(index, task="proj/T-1", run="run-1",
                         repo="owner/a", issue=1).attempts), 1)

    def test_ambiguous_task_prefix_is_refused(self):
        manifests = self.manifests + [
            manifest(attempt_id="att-other", launch_id="att-other",
                     task="proj/T-10", invocations=[])]
        index = session_index.build_index(
            [(f"m{i}.json", item) for i, item in enumerate(manifests)], self.events)
        with self.assertRaises(session_index.SessionIndexError):
            session_index.resolve_history(index, task="proj/T")

    def test_missing_parent_manifest_is_reported(self):
        manifests = [manifest(attempt_id="att-child", launch_id="att-child",
                              parent_launch_id="att-gone", root_id="att-gone")]
        index = session_index.build_index([("m.json", manifests[0])], [])
        history = session_index.resolve_history(index, task="proj/T-1")
        self.assertTrue(any("att-gone" in item for item in history.missing))


class PrivacyTests(unittest.TestCase):
    def test_transcript_and_private_receipt_fields_are_not_stored(self):
        entry = manifest(transcript=TRANSCRIPT)
        index = session_index.build_index([("m.json", entry)],
                                          [usage_event()])
        history = session_index.resolve_history(index, task="proj/T-1")
        payload = json.dumps(session_index._history_payload(history))
        self.assertNotIn(TRANSCRIPT, payload)
        self.assertNotIn(PRIVATE_PROVIDER, payload)
        self.assertNotIn(PRIVATE_MODEL, payload)
        self.assertNotIn(PRIVATE_OVERRIDE, payload)
        # The index keeps references, not the receipt payload.
        self.assertEqual(index.attempts[0].invocation_ids, ("inv-1",))


class CliTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="otto-sr1-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.manifests = self.root / "manifests"
        self.manifests.mkdir()
        self.store = self.root / "usage.jsonl"
        self.board = "https://github.com/owner/repo/issues/426"

    def write(self, manifests, events=()):
        for i, item in enumerate(manifests):
            (self.manifests / f"m{i}.json").write_text(
                json.dumps(item), encoding="utf-8")
        write_store(self.store, list(events))

    def test_history_json_and_exit_zero(self):
        self.write(
            [manifest(attempt_id="att-root", launch_id="att-root",
                      root_id="att-root", invocations=["inv-root"]),
             manifest(attempt_id="att-child", launch_id="att-child",
                      parent_launch_id="att-root", root_id="att-root",
                      host="host-b", host_binding="binding-b",
                      invocations=["inv-child"])],
            [usage_event(invocation_id="inv-root", host_binding="binding-a"),
             usage_event(invocation_id="inv-child", host_binding="binding-b")])
        code, out, err = run_cli(
            "session", "history", "--manifests", str(self.manifests),
            "--usage", str(self.store), "--board", self.board,
            "--run", "run-1", "--task", "proj/T-1", "--json")
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertTrue(payload["found"])
        self.assertEqual(payload["root_attempt_id"], "att-root")
        self.assertEqual(payload["children"], {"att-root": ["att-child"]})
        self.assertEqual(payload["usage"]["total_invocations"], 2)
        self.assertEqual(payload["errors"], [])

    def test_missing_history_exits_three(self):
        self.write([manifest()], [])
        code, out, err = run_cli(
            "session", "history", "--manifests", str(self.manifests),
            "--run", "run-1", "--task", "proj/absent")
        self.assertEqual(code, 3, err)
        self.assertIn("no history found", out)

    def test_ambiguous_lookup_exits_one(self):
        self.write([manifest(attempt_id="a", launch_id="a", task="proj/T-1"),
                    manifest(attempt_id="b", launch_id="b", task="proj/T-2")])
        code, out, err = run_cli(
            "session", "history", "--manifests", str(self.manifests),
            "--board", self.board, "--run", "run-1")
        self.assertEqual(code, 1)
        self.assertIn("ambiguous", err)

    def test_malformed_manifest_is_unknown_not_silent(self):
        self.write([manifest()])
        (self.manifests / "bad.json").write_text("{not json", encoding="utf-8")
        code, out, err = run_cli(
            "session", "history", "--manifests", str(self.manifests),
            "--run", "run-1", "--task", "proj/T-1")
        self.assertEqual(code, 3)
        self.assertIn("index errors", err)


class MixedVersionUsageTests(unittest.TestCase):
    """CA-1a: the index consumes a mixture of v1 and v2 usage rows.

    A v2 row joins by the same ``invocation_id``/``run``/``task``/
    ``host_binding`` fields a v1 row does, so history and the agent tree are
    unchanged for v1; it additionally carries the placement the fleet reader
    needs, which is reported beside the v1 rollup. A divergent collision -- one
    origin lineage, two contents -- is quarantined and reported, never summed.
    """

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="otto-sr1-mixed-")
        self.addCleanup(temp.cleanup)
        self.store = Path(temp.name) / "usage.jsonl"

    def stored_events(self):
        events, errors = usage.read_records(self.store)
        self.assertEqual(errors, [])
        return events

    def test_a_mixed_store_joins_both_versions_and_counts_each_once(self):
        manifests = [
            manifest(attempt_id="att-v1", launch_id="att-v1",
                     host_binding="binding-v1"),
            manifest(attempt_id="att-v2", launch_id="att-v2",
                     host_binding="binding-v2"),
        ]
        write_store(self.store, [
            usage_event(invocation_id="inv-v1", host_binding="binding-v1"),
            v2_event(host_binding="binding-v2"),
        ])
        index = session_index.build_index(
            [(f"m{i}.json", item) for i, item in enumerate(manifests)],
            self.stored_events())
        self.assertEqual(index.errors, ())
        self.assertEqual({attempt.attempt_id for attempt in index.attempts},
                         {"att-v1", "att-v2"})
        history = session_index.resolve_history(index, task="proj/T-1")
        self.assertEqual(history.usage["total_invocations"], 2)
        self.assertEqual(history.usage["by_project"], {"otto": 1})
        self.assertEqual(history.usage["by_lane"], {"live-improvement-loop": 1})
        self.assertEqual(history.usage["by_agent_type"], {"task": 1})
        self.assertIn("by project: otto (1)", session_index.render_history(history))

    def test_a_v1_only_history_reports_exactly_what_it_did(self):
        write_store(self.store, [usage_event()])
        index = session_index.build_index([("m.json", manifest())],
                                          self.stored_events())
        history = session_index.resolve_history(index, task="proj/T-1")
        self.assertEqual(history.usage["total_invocations"], 1)
        self.assertEqual(sorted(history.usage),
                         ["by_basis", "by_role", "by_route", "tokens",
                          "total_invocations"])
        rendered = session_index.render_history(history)
        self.assertNotIn("by project", rendered)
        self.assertNotIn("by lane", rendered)

    def test_a_divergent_v2_collision_is_quarantined_not_summed(self):
        first = v2_event()
        second = v2_event(tokens={"input": 99, "output": 5, "total": 104,
                                  "cache_read": 0, "cache_write": 0, "reasoning": 0})
        # One origin lineage, two contents (``fork_dedupe_v1``).
        self.assertEqual(first["invocation_id"], second["invocation_id"])
        self.assertNotEqual(first["event_id"], second["event_id"])
        write_store(self.store, [first, second])
        index = session_index.build_index([("m.json", manifest())],
                                          self.stored_events())
        self.assertEqual(index.receipts, {})
        self.assertTrue(any("does not supersede" in error
                            for error in index.errors))


if __name__ == "__main__":
    unittest.main()
