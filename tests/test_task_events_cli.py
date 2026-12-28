"""`otto task-events sync|emit|show`: the append-only ref through the CLI.

The command is a thin binding over :mod:`otto.task_events`: ``emit`` appends one
validated event under compare-and-swap, ``show`` projects the per-task state the
bridge readers see, and ``sync`` brings the remote ref in. No path opens a pull
request or edits ``tasks.md`` — the ref is the one home.
"""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from otto.cli import main
from otto.task_events import TaskEventStore, live_task_states, project_task_states

RECEIPT = '{"status": "[x] [MERGED](url)"}'


def git(root, *args) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True,
                          capture_output=True).stdout.decode().strip()


class TaskEventsCliTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.origin = self.base / "origin.git"
        subprocess.run(["git", "init", "-q", "--bare", str(self.origin)], check=True)
        self.root = self.base / "work"
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        git(self.root, "config", "user.email", "t@example.invalid")
        git(self.root, "config", "user.name", "t")
        (self.root / "README.md").write_text("scratch\n")
        git(self.root, "add", "README.md")
        git(self.root, "commit", "-qm", "init")
        git(self.root, "remote", "add", "origin", str(self.origin))
        git(self.root, "push", "-q", "origin", "HEAD:refs/heads/main")

    def invoke(self, *args, root=None):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                status = main(["--root", str(root or self.root), *args])
            except SystemExit as exc:
                status = exc.code
        return status, out.getvalue(), err.getvalue()

    def emit(self, *extra):
        return self.invoke("task-events", "emit", "--plan", "plan-a", *extra)

    def test_emit_show_and_json_round_trip(self):
        status, output, error = self.emit("--task", "A-1", "--kind", "tick",
                                          "--actor", "worker", "--commit", "abc1234",
                                          "--meta", RECEIPT)
        self.assertEqual((status, error), (0, ""))
        self.assertRegex(output.strip(), r"^refs/otto/tasks/plan-a [0-9a-f]{40}$")

        status, output, error = self.invoke("task-events", "show", "--plan", "plan-a", "--json")
        self.assertEqual((status, error), (0, ""))
        payload = json.loads(output)
        self.assertEqual(payload["ref"], "refs/otto/tasks/plan-a")
        self.assertEqual(payload["tasks"]["A-1"]["done"], True)
        self.assertEqual(payload["tasks"]["A-1"]["commit"], "abc1234")
        self.assertEqual([e["kind"] for e in payload["events"]], ["tick"])

        status, output, error = self.invoke("task-events", "show", "--plan", "plan-a")
        self.assertEqual((status, error), (0, ""))
        self.assertIn("A-1 · done · commit=abc1234", output)

        status, _, error = self.emit("--task", "A-2", "--kind", "evidence", "--actor", "worker",
                                     "--meta", '{"status": "[ ] [PR](url)"}')
        self.assertEqual((status, error), (0, ""))
        status, output, _ = self.invoke("task-events", "show", "--plan", "plan-a", "--json")
        payload = json.loads(output)
        evidence = [e for e in payload["events"] if e["task_id"] == "A-2"]
        self.assertEqual(evidence[0]["meta"], {"status": "[ ] [PR](url)"})
        self.assertIsNone(payload["tasks"]["A-2"]["done"])
        for extra, message in ((("--kind", "tick"), "needs its terminal receipt"),
                               (("--kind", "evidence", "--meta", RECEIPT),
                                "cannot complete a card"),
                               (("--kind", "tick", "--meta", '{"status": "[x] [PR](url)"}'),
                                "is not a terminal receipt")):
            with self.subTest(extra=extra):
                status, _, error = self.emit("--task", "A-4", "--actor", "w", *extra)
                self.assertEqual(status, 1)
                self.assertIn(message, error)
        status, _, error = self.emit("--task", "A-3", "--kind", "tick", "--actor", "w",
                                     "--meta", "not-json")
        self.assertEqual(status, 1)
        self.assertIn("--meta must be a JSON object", error)

    def test_emit_appends_a_typed_event_and_the_bridge_reads_it_back(self):
        for kind, extra in (("claim", []), ("hold", ["--reason", "owner"]),
                            ("route_override", ["--route", "route:X"]),
                            ("board_ref", ["--board", "o/r#1"]), ("tick", ["--meta", RECEIPT]),
                            ("untick", []), ("unhold", [])):
            status, _, error = self.emit("--task", "A-1", "--kind", kind, "--actor", "w", *extra)
            self.assertEqual((status, error), (0, ""))
        states = live_task_states(self.root, "plan-a")
        self.assertIsNotNone(states)
        state = states["A-1"]
        self.assertEqual((state.done, state.held, state.route, state.board_ref, state.claimer),
                         (False, False, "route:X", "o/r#1", "w"))

    def test_the_event_ref_is_never_a_branch_and_the_worktree_is_untouched(self):
        before = sorted(p.name for p in self.root.iterdir())
        branches = git(self.root, "for-each-ref", "--format=%(refname)", "refs/heads")
        self.emit("--task", "A-1", "--kind", "claim", "--actor", "worker")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), before)
        self.assertEqual(git(self.root, "for-each-ref", "--format=%(refname)", "refs/heads"), branches)
        self.assertEqual(git(self.root, "for-each-ref", "--format=%(refname)",
                             "refs/otto/tasks"), "refs/otto/tasks/plan-a")

    def test_a_remote_append_pushes_the_ref_and_a_second_clone_syncs_it(self):
        status, _, error = self.emit("--task", "A-1", "--kind", "tick", "--actor", "worker",
                                     "--meta", RECEIPT, "--remote", "origin")
        self.assertEqual((status, error), (0, ""))
        pushed = git(self.origin, "rev-parse", "refs/otto/tasks/plan-a")
        self.assertEqual(pushed, TaskEventStore(self.root, "plan-a").head())

        clone = self.base / "second"
        subprocess.run(["git", "clone", "-q", str(self.origin), str(clone)], check=True)
        status, output, error = self.invoke("task-events", "sync", "--plan", "plan-a",
                                            "--remote", "origin", root=clone)
        self.assertEqual((status, error), (0, ""))
        self.assertEqual(output.strip(), f"refs/otto/tasks/plan-a {pushed}")
        self.assertEqual(TaskEventStore(clone, "plan-a").head(), pushed)

    def clone(self, name):
        path = self.base / name
        subprocess.run(["git", "clone", "-q", str(self.origin), str(path)], check=True)
        return path

    def test_a_fresh_checkout_observes_every_move_after_the_writer_is_deleted(self):
        other = self.clone("other")
        moves = ((self.root, "A-1", "claim", ()), (other, "A-1", "release", ()),
                 (self.root, "A-2", "tick", ("--meta", RECEIPT)),
                 (other, "A-3", "evidence", ("--meta", '{"status": "[ ] [PR](url)"}')))
        for root, task, kind, extra in moves:
            status, _, error = self.invoke("task-events", "emit", "--plan", "plan-a",
                                           "--task", task, "--kind", kind, "--actor", "worker",
                                           *extra, root=root)
            self.assertEqual((status, error), (0, ""))
        shutil.rmtree(self.root)
        fresh = self.clone("fresh")
        status, _, error = self.invoke("task-events", "sync", "--plan", "plan-a", root=fresh)
        self.assertEqual((status, error), (0, ""))
        status, output, _ = self.invoke("task-events", "show", "--plan", "plan-a", "--json",
                                        root=fresh)
        payload = json.loads(output)
        self.assertEqual([(e["task_id"], e["kind"]) for e in payload["events"]],
                         [(task, kind) for _, task, kind, _ in moves])
        tasks = payload["tasks"]
        self.assertIsNone(tasks["A-1"]["claimer"])
        self.assertTrue(tasks["A-2"]["done"])
        self.assertEqual(tasks["A-3"]["status"], "[ ] [PR](url)")

    def test_offline_publication_fails_until_the_workspace_declares_local(self):
        self.origin.rename(self.base / "gone.git")
        claim = ("--task", "A-1", "--kind", "claim", "--actor", "worker")
        status, _, error = self.emit(*claim)
        self.assertEqual(status, 1)
        self.assertIn("unavailable", error)
        self.assertIsNone(TaskEventStore(self.root, "plan-a").head())
        (self.root / "otto.toml").write_text(
            'version = 1\n[workspace]\nname = "w"\nskill_namespace = "w-"\n'
            '[task_events]\nlocal = true\n')
        status, _, error = self.emit(*claim)
        self.assertEqual((status, error), (0, ""))
        self.assertIsNotNone(TaskEventStore(self.root, "plan-a").head())

    def test_a_claim_over_another_claimer_is_refused(self):
        self.emit("--task", "A-1", "--kind", "claim", "--actor", "one")
        status, _, error = self.emit("--task", "A-1", "--kind", "claim", "--actor", "two")
        self.assertEqual(status, 1)
        self.assertIn("claimed by one, not two", error)

    def raced(self, *moves):
        """Another clone records ``moves`` just before the command's first append."""
        other = self.clone("rival")
        append, raced = TaskEventStore.append, []

        def lose_the_race(store, events, *, expected):
            if not raced:
                raced.append(True)
                for move in moves:
                    status, _, error = self.invoke("task-events", "emit", "--plan", "plan-a",
                                                   *move, root=other)
                    self.assertEqual((status, error), (0, ""))
            return append(store, events, expected=expected)

        return patch.object(TaskEventStore, "append", lose_the_race)

    def remote_history(self):
        store = TaskEventStore(self.root, "plan-a", remote="origin")
        return [(e.task_id, e.kind, e.actor) for e in store.read(store.remote_head())]

    def claimer(self, task="A-1"):
        status, output, _ = self.invoke("task-events", "show", "--plan", "plan-a", "--json")
        self.assertEqual(status, 0)
        return json.loads(output)["tasks"][task]["claimer"]

    def test_only_the_holder_or_one_naming_it_releases_a_claim(self):
        self.assertEqual(self.emit("--task", "A-1", "--kind", "claim", "--actor", "x")[0], 0)
        other = self.clone("other")
        status, _, error = self.invoke("task-events", "emit", "--plan", "plan-a", "--task",
                                       "A-1", "--kind", "release", "--actor", "y", root=other)
        self.assertEqual(status, 1)
        self.assertIn("claimed by x, not y", error)
        self.assertEqual(self.remote_history(), [("A-1", "claim", "x")])
        status, _, error = self.emit("--task", "A-1", "--kind", "release", "--actor", "lead",
                                     "--meta", '{"holder": "x"}')
        self.assertEqual((status, error), (0, ""))
        self.assertEqual(self.remote_history(),
                         [("A-1", "claim", "x"), ("A-1", "release", "lead")])

    def test_a_release_never_clears_a_reclaim_made_while_it_was_running(self):
        claim = ("--task", "A-1", "--kind", "claim", "--actor", "x")
        release = ("--task", "A-1", "--kind", "release", "--actor", "x")
        self.assertEqual(self.emit(*claim)[0], 0)
        with self.raced(release, claim):
            status, _, error = self.emit(*release)
        self.assertEqual(status, 1)
        self.assertIn("changed since this command observed it", error)
        self.assertEqual(self.remote_history(), [("A-1", "claim", "x"), ("A-1", "release", "x"),
                                                 ("A-1", "claim", "x")])
        self.assertEqual(self.claimer(), "x")

    def test_a_competing_claim_made_first_wins(self):
        with self.raced(("--task", "A-1", "--kind", "claim", "--actor", "y")):
            status, _, error = self.emit("--task", "A-1", "--kind", "claim", "--actor", "x")
        self.assertEqual(status, 1)
        self.assertIn("claimed by y, not x", error)
        self.assertEqual(self.remote_history(), [("A-1", "claim", "y")])

    def test_a_competing_write_of_the_same_kind_made_first_wins(self):
        with self.raced(("--task", "A-1", "--kind", "route_override", "--actor", "y",
                         "--route", "winner")):
            status, _, error = self.emit("--task", "A-1", "--kind", "route_override",
                                         "--actor", "x", "--route", "loser")
        self.assertEqual(status, 1)
        self.assertIn("changed since this command observed it", error)
        store = TaskEventStore(self.root, "plan-a", remote="origin")
        events = store.read(store.remote_head())
        self.assertEqual([(e.actor, e.route) for e in events], [("y", "winner")])
        self.assertEqual(project_task_states(events)["A-1"].route, "winner")

    def test_another_cards_write_only_costs_a_retry(self):
        with self.raced(("--task", "A-2", "--kind", "claim", "--actor", "y")):
            status, _, error = self.emit("--task", "A-1", "--kind", "claim", "--actor", "x")
        self.assertEqual((status, error), (0, ""))
        self.assertEqual(self.remote_history(), [("A-2", "claim", "y"), ("A-1", "claim", "x")])
        self.assertEqual((self.claimer(), self.claimer("A-2")), ("x", "y"))

    def test_the_documented_hold_verdict_shows_a_consumed_open_hold(self):
        status, _, error = self.emit("--task", "R", "--kind", "evidence", "--actor", "reviewer",
                                     "--meta", '{"verdict": "HOLD"}')
        self.assertEqual((status, error), (0, ""))
        self.assertEqual(self.emit("--task", "R", "--kind", "release", "--actor",
                                   "reviewer")[0], 0)
        status, output, _ = self.invoke("task-events", "show", "--plan", "plan-a", "--json")
        state = json.loads(output)["tasks"]["R"]
        self.assertEqual((state["status"], state["verdict"], state["review_consumed"],
                          state["done"]), ("[ ] [HOLD 1/1]", "HOLD", True, None))
        status, output, _ = self.invoke("task-events", "show", "--plan", "plan-a")
        self.assertIn("R · unknown · verdict=HOLD · review consumed", output)

        for kind in ("claim", "hold", "tick"):
            with self.subTest(kind=kind):
                meta = {"verdict": "HOLD"}
                if kind == "tick":
                    meta["status"] = "[x] [MERGED](url)"
                status, _, error = self.emit("--task", "A-1", "--kind", kind, "--actor", "w",
                                             "--meta", json.dumps(meta))
                self.assertEqual(status, 1)
                self.assertIn("review", error)
        self.assertEqual(len(self.remote_history()), 2)

    def test_show_on_an_absent_ref_is_empty_not_an_error(self):
        status, output, error = self.invoke("task-events", "show", "--plan", "plan-none")
        self.assertEqual((status, error), (0, ""))
        self.assertIn("refs/otto/tasks/plan-none (absent)", output)

    def test_an_unknown_kind_is_refused_by_the_parser(self):
        status, _, error = self.emit("--task", "A-1", "--kind", "teleport", "--actor", "w")
        self.assertEqual(status, 2)
        self.assertIn("invalid choice", error)

    def test_an_invalid_plan_or_a_missing_board_is_refused_before_any_write(self):
        for plan, kind, extra, message in (("../escape", "tick", (), "invalid plan name"),
                                           ("plan-a", "board_ref", (), "needs a board")):
            with self.subTest(plan=plan, kind=kind):
                status, _, error = self.invoke("task-events", "emit", "--plan", plan,
                                               "--task", "A-1", "--kind", kind, "--actor", "w",
                                               *extra)
                self.assertEqual(status, 1)
                self.assertIn(message, error)
        self.assertIsNone(TaskEventStore(self.root, "plan-a").head())


if __name__ == "__main__":
    unittest.main()
