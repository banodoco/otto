"""The card-event recorder rule the organisations page prints, run for real.

``dev/releases/organisations/references/astrid-execution.md`` binds one recorder per
card to the plan's task event ref and prints that recorder's commands. This module
reads the page's own ``sh`` block, runs each printed line through the real
``otto task-events`` CLI, and proves the states the page promises: one claim per
card, one tick after the acceptance is durable, a failed launch that leaves no
bogus claim, no premature tick, and a reconciled retry that never records a
second tick.

Nothing here reaches a real remote: every printed command says ``--root dev``,
and the root this module supplies is a throwaway clone whose ``origin`` is a bare
directory under the test's temporary directory.
"""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from otto.cli import main
from otto.task_events import TaskEventStore, card_status, project_task_states, releases

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "dev/releases/organisations/references/astrid-execution.md"
SECTION = "## Card events: one recorder per card"
PLAN = "runtime-and-allocation"
CARD = "RA-4"
HOLDER = "runtime-and-allocation-orchestrator"
INTEGRATOR = "runtime-and-allocation-integrator"
RECEIPT = "https://github.com/banodoco/otto/issues/174#issuecomment-1"
CANDIDATE = "https://github.com/banodoco/otto/pull/1360"


def git(root, *args) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True,
                          capture_output=True).stdout.decode().strip()


def documented_block() -> list[str]:
    """Every command line the reference page's card-events section prints, in order."""
    text = REFERENCE.read_text(encoding="utf-8")
    if SECTION not in text:
        raise AssertionError(f"{REFERENCE} has no {SECTION!r} section")
    body = text.split(SECTION, 1)[1]
    if "```sh\n" not in body:
        raise AssertionError(f"{SECTION} prints no 'sh' block of commands")
    return [line.strip() for line in body.split("```sh\n", 1)[1].split("```", 1)[0].splitlines()
            if line.strip()]


class AdoptionTests(unittest.TestCase):
    """The page's own commands, against a disposable bare remote and two clones."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.origin = self.base / "origin.git"
        subprocess.run(["git", "init", "-q", "--bare", str(self.origin)], check=True)
        self.writer = self.base / "writer"
        subprocess.run(["git", "init", "-q", str(self.writer)], check=True)
        self.identity(self.writer)
        (self.writer / "README.md").write_text("scratch\n", encoding="utf-8")
        git(self.writer, "add", "README.md")
        git(self.writer, "commit", "-qm", "base")
        self.base_sha = git(self.writer, "rev-parse", "HEAD")
        (self.writer / "integrated.md").write_text("the accepted candidate\n", encoding="utf-8")
        git(self.writer, "add", "integrated.md")
        git(self.writer, "commit", "-qm", "the integrated candidate")
        self.integrated_sha = git(self.writer, "rev-parse", "HEAD")
        git(self.writer, "remote", "add", "origin", str(self.origin))
        git(self.writer, "push", "-q", "origin", "HEAD:refs/heads/main")
        self.reader = self.clone("reader")

    def identity(self, root):
        git(root, "config", "user.email", "t@example.invalid")
        git(root, "config", "user.name", "t")

    def clone(self, name):
        path = self.base / name
        subprocess.run(["git", "clone", "-q", str(self.origin), str(path)], check=True)
        self.identity(path)
        return path

    # -- the page's commands --------------------------------------------
    def command(self, kind: str) -> str:
        """The one line the page prints for ``kind`` (an emit kind, ``show`` or ``sync``)."""
        if kind in ("show", "sync"):
            hits = [line for line in documented_block() if f"task-events {kind} " in line]
        else:
            hits = [line for line in documented_block()
                    if "task-events emit" in line and f"--kind {kind} " in line]
        if len(hits) != 1:
            raise AssertionError(f"the page prints {len(hits)} {kind} command(s): {hits}")
        return hits[0]

    def values(self, **overrides) -> dict:
        values = {
            "$plan": PLAN, "$card": CARD, "$holder": HOLDER, "$base_sha": self.base_sha,
            "$integrator": INTEGRATOR, "$integrated_sha": self.integrated_sha,
            "<the MERGED comment URL>": RECEIPT, "<the candidate URL>": CANDIDATE,
            "<why the custody ends>": "worker died: exit 137",
        }
        values.update(overrides)
        return values

    def argv(self, line: str, values: dict) -> list[str]:
        """``line`` as the CLI's own arguments, with its shell variables filled in."""
        parts = shlex.split(line)
        self.assertEqual(parts[:3], ["otto", "--root", "dev"], line)
        for token, value in values.items():
            parts = [part.replace(token, value) for part in parts]
        missing = sorted({name for part in parts for name in re.findall(r"\$(\w+)", part)})
        self.assertEqual(missing, [], f"{line} names {missing}, which this test did not supply")
        return parts[3:]

    def invoke(self, root, args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                status = main(["--root", str(root), *args])
            except SystemExit as exc:
                status = exc.code
        return status, out.getvalue(), err.getvalue()

    def emit(self, kind: str, root=None, **overrides):
        values = self.values(**overrides)
        return self.invoke(root or self.writer, self.argv(self.command(kind), values))

    def reconcile(self, root):
        """The read-after-an-uncertain-write step the page names: ``sync``, then ``show``."""
        status, output, error = self.invoke(root, self.argv(self.command("sync"), self.values()))
        self.assertEqual((status, error), (0, ""))
        self.assertRegex(output.strip(), rf"^refs/otto/tasks/{PLAN} [0-9a-f]{{40}}$")
        status, output, error = self.invoke(
            root, [*self.argv(self.command("show"), self.values()), "--json"])
        self.assertEqual((status, error), (0, ""))
        return json.loads(output)

    def ref_events(self):
        """The events the authoritative remote holds, as any reader would fold them."""
        store = TaskEventStore(self.writer, PLAN, remote="origin")
        return store.read(store.remote_head())

    def kinds(self, task=CARD):
        return [event.kind for event in self.ref_events() if event.task_id == task]

    # -- the rules the page states --------------------------------------
    def test_the_direct_route_records_one_claim_then_one_tick_across_two_clones(self):
        status, output, error = self.emit("claim")
        self.assertEqual((status, error), (0, ""))
        self.assertRegex(output.strip(), rf"^refs/otto/tasks/{PLAN} [0-9a-f]{{40}}$")

        payload = self.reconcile(self.reader)
        self.assertEqual([(event["kind"], event["actor"], event["commit"])
                          for event in payload["events"]], [("claim", HOLDER, self.base_sha)])
        self.assertEqual(payload["tasks"][CARD]["claimer"], HOLDER)
        self.assertIsNone(payload["tasks"][CARD]["done"], "a claim is custody, not a completion")
        self.assertIsNone(payload["tasks"][CARD]["commit"], "only a tick names an integrated head")

        status, _, error = self.emit("tick")
        self.assertEqual((status, error), (0, ""))
        payload = self.reconcile(self.reader)
        self.assertTrue(payload["tasks"][CARD]["done"])
        self.assertEqual(payload["tasks"][CARD]["commit"], self.integrated_sha)
        self.assertEqual([(event["kind"], event["actor"], event["commit"])
                          for event in payload["events"]],
                         [("claim", HOLDER, self.base_sha), ("tick", INTEGRATOR, self.integrated_sha)])
        self.assertEqual(payload["events"][1]["meta"], {"status": f"[x] [MERGED]({RECEIPT})"})

    def test_a_dispatcher_lane_has_one_recorder_and_a_second_claim_is_refused(self):
        dispatcher = "transitions-and-dispatch-dispatcher"
        self.assertEqual(self.emit("claim", **{"$holder": dispatcher})[0], 0)
        status, _, error = self.emit("claim", **{"$holder": "transitions-and-dispatch-orchestrator"})
        self.assertEqual(status, 1)
        self.assertIn(f"claimed by {dispatcher}", error)

        events = self.ref_events()
        self.assertEqual([(event.kind, event.actor) for event in events],
                         [("claim", dispatcher)], "exactly one recorder claims a card")
        self.assertEqual(project_task_states(events)[CARD].claimer, dispatcher)

    def test_a_failed_launch_leaves_no_claim_or_returns_custody_cleanly(self):
        self.assertEqual(self.kinds("TD-7"), [], "nothing is recorded for a launch never seen to start")
        holder = "transitions-and-dispatch-td-7-e1"
        card = {"$card": "TD-7", "$holder": holder}
        self.assertEqual(self.emit("claim", **card)[0], 0)
        status, _, error = self.emit("release", **card)
        self.assertEqual((status, error), (0, ""))
        self.assertEqual(self.kinds("TD-7"), ["claim", "release"])

        states = project_task_states(self.ref_events())
        self.assertIsNone(states["TD-7"].claimer, "a dead worker's claim does not stand")
        self.assertIsNone(states["TD-7"].done)
        self.assertFalse(releases({"TD-7": card_status(None, states["TD-7"], PLAN)}, "TD-7", "TD-7.1"))

        self.assertEqual(self.emit("claim", **{"$card": "TD-7", "$holder": "td-7-e2"})[0], 0)
        self.assertEqual(project_task_states(self.ref_events())["TD-7"].claimer, "td-7-e2")

    def test_no_tick_is_recorded_before_the_acceptance_is_durable(self):
        status, _, error = self.emit("evidence")
        self.assertEqual((status, error), (0, ""))
        states = project_task_states(self.ref_events())
        self.assertEqual(states[CARD].status, f"[ ] [PR]({CANDIDATE})")
        self.assertIsNone(states[CARD].done)
        self.assertFalse(releases({CARD: card_status(None, states[CARD], PLAN)}, CARD, "DEP-1"))

        # The page's own tick line, with its receipt still an open pull request.
        premature = [part.replace("[x]", "[ ]")
                     for part in self.argv(self.command("tick"), self.values())]
        status, _, error = self.invoke(self.writer, premature)
        self.assertEqual(status, 1)
        self.assertIn("is not a terminal receipt", error)
        self.assertEqual(self.kinds(), ["evidence"])

        status, _, error = self.emit("tick")
        self.assertEqual((status, error), (0, ""))
        self.assertEqual(self.kinds(), ["evidence", "tick"])
        states = project_task_states(self.ref_events())
        self.assertTrue(states[CARD].done)
        self.assertTrue(releases({CARD: card_status(None, states[CARD], PLAN)}, CARD, "DEP-1"))

    def test_an_uncertain_write_is_reconciled_and_never_recorded_twice(self):
        self.assertEqual(self.emit("claim")[0], 0)
        # The tick landed from a parallel checkout and its acknowledgement never
        # came back, so the recorder retries the same documented command here.
        status, _, error = self.raced()
        self.assertEqual(status, 1)
        self.assertIn("changed since this command observed it", error)
        self.assertIn(f"task-events show --plan {PLAN}", error)
        self.assertEqual(self.kinds(), ["claim", "tick"], "the refused retry adds no second tick")

        payload = self.reconcile(self.reader)
        self.assertTrue(payload["tasks"][CARD]["done"], "the reconciling read shows the landed tick")
        self.assertEqual([event["kind"] for event in payload["events"]], ["claim", "tick"])
        self.assertEqual(self.kinds().count("tick"), 1, "one tick, never two")

    def raced(self):
        """The reader records the same documented tick just before the writer appends."""
        append = TaskEventStore.append
        fired = []

        def rival_first(store, events, *, expected):
            if not fired:
                fired.append(True)
                status, _, error = self.emit("tick", root=self.reader)
                self.assertEqual((status, error), (0, ""))
            return append(store, events, expected=expected)

        with patch.object(TaskEventStore, "append", rival_first):
            return self.emit("tick")


if __name__ == "__main__":
    unittest.main()
