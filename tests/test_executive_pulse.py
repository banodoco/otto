"""Opus #2 — the executive rollup: the card delta, silent repos, the headline.

Three claims, one per addition, each false under the obvious implementation:

* **The card delta reads history, not the reflog.** A fresh clone has no useful
  reflog, so ``<ref>@{6h ago}`` would report the wrong baseline (or none); the
  delta uses ``git rev-list -1 --first-parent --before=<iso>``. A window with no
  baseline at all is ``n/a`` — never ``+0``, which would read as "nothing
  happened" rather than "I could not look".
* **Silence is two zeroes, and only from a source that answered.** A repo is
  silent when the merge read *and* the commit read both say zero; a read that was
  skipped or failed is ``unknown``. A direct push has no pull request and must
  not be reported as silence.
* **A lane is counted once, by precedence.** Needs-decision → moving → held →
  stalled, so a lane that merged three times while a decision waits is ``🟡``.
  Every non-moving row names its next mover — an orchestrator or the lead, never
  the owner — and the headline never exceeds twelve lines.
"""
from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from otto.dispatch_views import (
    EXECUTIVE_MAX_LINES,
    LaneEvidence,
    executive_view,
    lane_state,
    render_executive,
)
from otto.runtime.lead_digest import card_delta, silent_repos
from otto.task_events import TaskEventStore, new_event

NOW = datetime(2026, 12, 22, 18, 0, tzinfo=timezone.utc)
BEFORE_WINDOW = "2026-12-22T08:00:00+00:00"
INSIDE_WINDOW = "2026-12-22T15:00:00+00:00"

AFTER_END = "2026-12-22T20:00:00+00:00"


# --------------------------------------------------------------------------- #
# A dated git repository: history is the input, so the fixture builds history
# --------------------------------------------------------------------------- #
def git(root: Path, *args: str, date: str | None = None) -> str:
    env = dict(os.environ, HOME=str(root), GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_NAME="Otto Test", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Otto Test", GIT_COMMITTER_EMAIL="test@example.invalid")
    if date:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = date
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                          text=True, env=env, check=False)
    if done.returncode:
        raise AssertionError(f"git {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout


def commit_cards(root: Path, date: str, rows: list[tuple[str, str]]) -> str:
    """Commit a ``tasks.md`` whose rows are ``(id, progress)`` pairs."""
    body = "".join(f"| {name} | {progress} |\n" for name, progress in rows)
    (root / "tasks.md").write_text(
        f"# Tasks\n\n| Task / outcome | Progress |\n|---|---|\n{body}", encoding="utf-8")
    git(root, "add", "tasks.md")
    git(root, "commit", "--quiet", "-m", f"cards at {date}", date=date)
    return git(root, "rev-parse", "HEAD").strip()


class CardDeltaCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "origin"
        self.root.mkdir()
        git(self.root, "init", "--quiet", "-b", "main")

    def clone(self) -> Path:
        """A fresh clone: correct history, no reflog to fall back on."""
        target = Path(self.tmp.name) / "clone"
        subprocess.run(["git", "clone", "--quiet", "-c", "core.logAllRefUpdates=false",
                        str(self.root), str(target)], check=True, capture_output=True, text=True)
        return target


CARD_MD = "| Task / outcome | Progress |\n|---|---|\n"


class CardDeltaTests(CardDeltaCase):
    def test_baseline_comes_from_history_in_a_fresh_clone(self):
        # Two commits: one before the six-hour window, one inside it.
        self.before = commit_cards(self.root, BEFORE_WINDOW,
                                   [("A", "[x] done"), ("B", "[ ] open")])
        commit_cards(self.root, INSIDE_WINDOW,
                     [("A", "[x] done"), ("B", "[x] done"), ("C", "[ ] open")])
        clone = self.clone()
        self.assertLessEqual(len(git(clone, "reflog", "--format=%H").split()), 1,
                             "a fresh clone has no reflog to answer with")
        delta = card_delta(clone, "HEAD", 6.0, now=NOW)
        self.assertTrue(delta["available"])
        self.assertEqual(delta["baseline"], self.before)
        self.assertEqual((delta["done_before"], delta["total_before"]), (1, 2))
        self.assertEqual((delta["done_after"], delta["total_after"]), (2, 3))

    def test_a_completion_after_the_named_end_stays_out_of_the_window(self):
        # The window ends at NOW. A later commit closes more cards; resolving the
        # end ref at NOW keeps them out of the delta. Reading HEAD instead is the
        # `--at` bug: a pulse asked for the past would count the future.
        commit_cards(self.root, BEFORE_WINDOW,
                     [("A", "[x] done"), ("B", "[ ] open")])
        commit_cards(self.root, INSIDE_WINDOW,
                     [("A", "[x] done"), ("B", "[ ] open"), ("C", "[ ] open")])
        commit_cards(self.root, AFTER_END,
                     [("A", "[x] done"), ("B", "[x] done"), ("C", "[ ] open")])
        delta = card_delta(self.root, "HEAD", 6.0, now=NOW)
        self.assertTrue(delta["available"])
        self.assertEqual((delta["done_before"], delta["total_before"]), (1, 2))
        self.assertEqual((delta["done_after"], delta["total_after"]), (1, 3))
        self.assertEqual(delta["delta_done"], 0,
                         "a completion after the window end is not inside the window")
        self.assertEqual(delta["new"], 1)

    def test_task_event_ticks_count_up_to_the_window_end(self):
        """A pack without a status column reads done from its event ref, by instant."""
        (self.root / "projects/p").mkdir(parents=True)
        (self.root / "projects/p/tasks.md").write_text(
            "| Task / outcome | Focused proof |\n|---|---|\n| A x | p |\n| B y | p |\n",
            encoding="utf-8")
        git(self.root, "add", "projects")
        git(self.root, "commit", "--quiet", "-m", "cards", date=BEFORE_WINDOW)
        TaskEventStore(self.root, "p").append_with_retry([
            new_event("p", "A", "tick", "w", ts=INSIDE_WINDOW,
                      meta={"status": "[x] [MERGED](url)"}),
            new_event("p", "B", "tick", "w", ts=AFTER_END,
                      meta={"status": "[x] [MERGED](url)"})])
        delta = card_delta(self.root, "HEAD", 6.0, now=NOW)
        self.assertEqual((delta["done_before"], delta["done_after"], delta["total_after"]),
                         (0, 1, 2))

    def test_added_cards_change_the_total_without_reducing_done(self):
        self.before = commit_cards(self.root, BEFORE_WINDOW,
                                   [("A", "[x] done"), ("B", "[ ] open")])
        commit_cards(self.root, INSIDE_WINDOW,
                     [("A", "[x] done"), ("B", "[x] done"), ("C", "[ ] open")])
        delta = card_delta(self.root, "HEAD", 6.0, now=NOW)
        self.assertEqual(delta["delta_done"], 1)
        self.assertEqual(delta["new"], 1)
        self.assertGreaterEqual(delta["done_after"], delta["done_before"])
        # Scope growth is reported beside progress, never folded into it.
        line = render_executive(executive_view(workspace="w", hours=6.0, now=NOW,
                                              lanes=(), cards=delta))
        self.assertIn("+1 done · +1 new", line)

    def test_missing_history_is_n_a_never_plus_zero(self):
        commit_cards(self.root, INSIDE_WINDOW, [("A", "[x] done")])
        delta = card_delta(self.root, "HEAD", 6.0, now=NOW)
        self.assertFalse(delta["available"])
        self.assertIsNone(delta["baseline"])
        self.assertIsNone(delta["delta_done"], "no baseline must not become +0")
        self.assertIn("n/a", delta["note"])
        line = render_executive(executive_view(workspace="w", hours=6.0, now=NOW,
                                              lanes=(), cards=delta))
        self.assertIn("Cards   n/a", line)
        self.assertNotIn("+0 done", line)

    def test_a_repository_git_cannot_read_is_named_not_zeroed(self):
        delta = card_delta(Path(self.tmp.name) / "absent", "HEAD", 6.0, now=NOW)
        self.assertFalse(delta["available"])
        self.assertTrue(delta["note"])


class SilentRepoTests(unittest.TestCase):
    def test_one_repo_at_zero_is_flagged_despite_org_wide_merges(self):
        pulls = [{"repo": "banodoco/otto", "merged": [{"number": 1}, {"number": 2}]},
                 {"repo": "banodoco/astrid-dev", "merged": []}]
        commits = {"banodoco/otto": {"count": 37, "merges": 2},
                   "banodoco/astrid-dev": {"count": 0, "merges": 0}}
        self.assertEqual([row["repo"] for row in silent_repos(pulls, commits)],
                         ["banodoco/astrid-dev"])

    def test_a_failed_pull_read_is_unknown_not_silent(self):
        pulls = [{"repo": "banodoco/otto", "merged": [], "errors": ["GitHubUnavailable: 502"]}]
        rows = silent_repos(pulls, {"banodoco/otto": {"count": 0, "merges": 0}})
        self.assertEqual([row["state"] for row in rows], ["unknown"])

    def test_a_direct_push_with_no_merges_is_not_silent(self):
        pulls = [{"repo": "banodoco/otto", "merged": []}]
        rows = silent_repos(pulls, {"banodoco/otto": {"count": 4, "merges": 0}})
        self.assertEqual(rows, [])
        # …and a repo nobody read is never claimed by the silent line.
        unread = silent_repos([], {"banodoco/otto": {"skipped": "no client"}})
        self.assertEqual([row["state"] for row in unread], ["unknown"])


class HeadlineTests(unittest.TestCase):
    def test_a_lane_with_merges_and_a_pending_decision_counts_once_as_needs_decision(self):
        evidence = LaneEvidence(name="release-17", merges=3, done=0,
                                decision="scope choice")
        self.assertEqual(lane_state(evidence), "needs-decision")
        view = executive_view(workspace="banodoco", hours=6.0, now=NOW, lanes=[evidence])
        self.assertEqual(view.counts["needs-decision"], 1)
        self.assertEqual(view.counts["moving"], 0)
        self.assertEqual([row.name for row in view.rows], ["release-17"])
        self.assertIn("🟡 release-17", render_executive(view))

    def test_finished_and_unknown_lanes_are_omitted_and_counted(self):
        lanes = [LaneEvidence("done", finished=True),
                 LaneEvidence("unread", unknown=True),
                 LaneEvidence("open", open_cards=2)]
        view = executive_view(workspace="banodoco", hours=6.0, now=NOW, lanes=lanes)
        self.assertEqual([row.name for row in view.rows], ["open"])
        self.assertEqual(view.counts["unknown"], 1)
        line = render_executive(view)
        self.assertIn("· ? 1 unknown", line)
        self.assertNotIn("done", line.split("\n")[1])

    def test_golden_headline_folds_greens_and_routes_nobody_to_the_owner(self):
        lanes = [
            LaneEvidence("agent", open_cards=5, next_mover="Peter"),
            LaneEvidence("motion", open_cards=3,
                         next_mover="motion-orchestrator: restart or release"),
            LaneEvidence("release-17", decision="scope choice", next_mover="@peteromallet"),
            LaneEvidence("billing", hold="dependency hold"),
            LaneEvidence("core", done=6, merges=8),
            LaneEvidence("runtime", done=3, merges=4),
            LaneEvidence("hub", done=1, merges=2),
            LaneEvidence("pack", done=0, merges=1),
            LaneEvidence("docs", done=0, ticks=2),
        ]
        view = executive_view(
            workspace="banodoco", hours=6.0, now=NOW, lanes=lanes,
            cards={"available": True, "done_before": 1046, "done_after": 1056,
                   "total_before": 1402, "total_after": 1402, "delta_done": 10, "new": 0},
            repos={"merges": 14, "commits": 37, "active": 3, "total": 5},
            silent=[{"repo": "astrid-agent", "state": "silent"},
                    {"repo": "Steerable-Motion", "state": "silent"}])
        text = render_executive(view)
        self.assertEqual(text, GOLDEN)
        lines = text.rstrip("\n").split("\n")
        self.assertEqual(len(lines), EXECUTIVE_MAX_LINES)
        self.assertEqual(lines[-1], "+3 more")
        self.assertNotIn("Peter", text)
        self.assertNotIn("@peteromallet", text)
        self.assertEqual(lines[5].split("→")[-1].strip(), "lead: restart or release")
        self.assertEqual(lines[7].split("→")[-1].strip(), "lead: decide or escalate")


GOLDEN = """\
PULSE · banodoco · last 6h · as of 18:00Z
🔴 2 stalled · 🟡 1 needs-decision · ⚪ 1 held · 🟢 5 moving  (lanes)
Cards   74.6% → 75.3%  (1046 → 1056 of 1402 · +10 done · +0 new)
Repos   14 merges · 37 commits · 3 of 5 repos active
🔴 SILENT  astrid-agent = 0 · Steerable-Motion = 0  (merges + commits)
🔴 agent        +0 · 5 open cards    → lead: restart or release
🔴 motion       +0 · 3 open cards    → motion-orchestrator: restart or release
🟡 release-17   +0 · scope choice    → lead: decide or escalate
⚪ billing      +0 · dependency hold → lead: confirm hold
🟢 core         +6 · 8 merges
🟢 runtime      +3 · 4 merges
+3 more
"""


if __name__ == "__main__":
    unittest.main()
