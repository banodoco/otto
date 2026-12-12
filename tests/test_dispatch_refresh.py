"""One exact-authority refresh on private Git refs, including replay."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from otto.dispatch_draft import Draft, DraftError
from otto.dispatch_workers import HandoffError, inspect_handoffs
from otto.dispatch_workspace import Workspace, WorkspaceError
import test_dispatch_workers as workers
from test_dispatch_workspace import commit, git, python


class RefreshTests(unittest.TestCase):
    def setUp(self):
        self.fixture = workers.WorkerTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.source = self.fixture.source

    def start(self):
        self.job, self.take = self.fixture.start()
        self.path = self.take.workspace.path
        self.head = commit(self.path)
        self.target = commit(self.source, "sibling", "other project")
        self.reply = (self.take.agent, self.head, "reply")

    def approve(self, choice, worker, destination):
        self.assertEqual(choice, self.job.choice)
        self.assertEqual((worker, destination), (self.head, self.target))
        return "refresh-receipt"

    def test_exact_delta_reproof_replay_and_draft_readback(self):
        proof_command = python("""from pathlib import Path
assert Path('sibling').read_text() == 'other project'
assert Path('src/file').read_text() == 'change'""")
        self.fixture.grant = replace(self.fixture.grant, proof=proof_command)
        self.start()
        with self.assertRaises(HandoffError):
            self.job.prove(*self.reply, authorize_refresh=lambda *_: True)
        result = self.job.prove(*self.reply, authorize_refresh=self.approve)
        self.assertEqual((result.worker_head, result.base), (self.head, self.target))
        row, = inspect_handoffs(self.job.store)
        saved = json.loads(row["integration"])
        self.assertEqual((row["phase"], row["head"], saved["head"]), ("proved", self.head, result.head))
        parents = git(saved["path"], "show", "-s", "--format=%P", result.head)
        self.assertEqual(parents.split(), [self.target, self.head])
        self.assertEqual(git(self.path, "rev-parse", "HEAD"), self.head)
        self.assertEqual(git(self.source, "rev-parse", "HEAD"), self.target)
        self.fixture.rig.restart()
        job = self.fixture.job()
        with patch.object(Workspace, "prove", side_effect=AssertionError("repeated proof")):
            self.assertEqual(job.prove(*self.reply, authorize_refresh=self.approve), result)
        with self.assertRaises(HandoffError):
            job.prove(*self.reply)
        draft = Draft(result.repository, 42, result.task_branch, "main", self.fixture.base,
                      self.head, "open", True)
        fresh = replace(draft, head_sha=result.head)
        readings = iter([[draft], [fresh]])
        options = dict(read=lambda _: next(readings), deadline=10, clock=lambda: 0, delays=(0,))
        self.assertEqual(result.confirm_draft(draft, **options), fresh)
        for field in ("repo", "branch", "base_branch", "head_sha"):
            with self.assertRaises(DraftError):
                result.confirm_draft(replace(draft, **{field: "other"}), **options)
        self.assertEqual(len(self.fixture.rig.sent), 1)

    def test_clean_git_merge_with_changed_blob_is_rejected(self):
        path = "src/file"
        self.fixture.base = commit(self.source, path, "a\nb\nc\nd\n")
        job, take = self.fixture.start()
        head = commit(take.workspace.path, path, "A\nb\nc\nd\n")
        commit(self.source, path, "a\nb\nc\nD\n")
        with self.assertRaisesRegex(WorkspaceError, "worker delta"):
            job.prove(take.agent, head, "reply", authorize_refresh=lambda *_: "permitted")
        self.assertEqual(inspect_handoffs(job.store)[0]["phase"], "testing")

    def test_conflict_keeps_the_workers_original_commit(self):
        self.start()
        commit(self.source, "src/file", "conflict")
        with self.assertRaises(WorkspaceError):
            self.job.prove(*self.reply, authorize_refresh=lambda *_: "permitted")
        self.assertEqual(git(self.path, "rev-parse", "HEAD"), self.head)

    def test_rewritten_history_is_not_a_forward_refresh(self):
        self.start()
        git(self.source, "checkout", "--orphan", "new")
        git(self.source, "commit", "-qm", "root")
        git(self.source, "branch", "-f", "main", "HEAD")
        with self.assertRaises(WorkspaceError):
            self.job.prove(*self.reply, authorize_refresh=lambda *_: "permitted")

    def test_block_second_destination_and_competing_parents(self):
        self.start()
        def parent():
            try:
                return self.job.prove(*self.reply, authorize_refresh=self.approve)
            except HandoffError:
                return None
        with ThreadPoolExecutor(2) as pool:
            outcomes = list(pool.map(lambda _: parent(), range(2)))
        self.assertEqual(len({p.head for p in outcomes if p}), 1)
        commit(self.source, "third")
        with self.assertRaises(WorkspaceError):
            self.job.prove(*self.reply, authorize_refresh=self.approve)
        self.assertEqual(len(self.fixture.rig.sent), 1)

    def test_proof_failure_and_interrupted_retry_pin_the_combined_head(self):
        self.start()
        with patch.object(Workspace, "prove", side_effect=InterruptedError):
            with self.assertRaises(InterruptedError):
                self.job.prove(*self.reply, authorize_refresh=self.approve)
        row, = inspect_handoffs(self.job.store)
        self.assertEqual(row["phase"], "testing")
        self.job.reconcile(self.take.agent, observe_stopped=lambda _: "checked-stop")
        with self.assertRaises(HandoffError):
            self.job.prove(*self.reply, authorize_refresh=lambda *_: "different")
        proof = self.job.prove(*self.reply, authorize_refresh=self.approve)
        self.assertEqual(proof.head, json.loads(row["integration"])["head"])

    def test_movement_during_the_combined_proof_fails_closed(self):
        self.fixture.grant = replace(self.fixture.grant, proof=python(
            f"from pathlib import Path; import subprocess; p=Path({str(self.source)!r}); "
            "subprocess.run(['git','-c','user.name=Test','-c','user.email=t@example.org',"
            "'commit','--allow-empty','-qm','move'],cwd=p,check=True)"))
        self.start()
        with self.assertRaisesRegex(WorkspaceError, "base moved"):
            self.job.prove(*self.reply, authorize_refresh=self.approve)
        self.assertEqual(inspect_handoffs(self.job.store)[0]["phase"], "testing")

    def test_move_during_first_proof_rechecks_both_commits_on_one_grant(self):
        log = self.fixture.root / "tested"
        self.fixture.grant = replace(self.fixture.grant, proof=python(f"""
from pathlib import Path
import subprocess
log = Path({str(log)!r})
with log.open('a') as f:
    f.write(subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True))
if not Path('sibling').exists():
    p = Path({str(self.source)!r})
    (p / 'sibling').write_text('landed')
    subprocess.run(['git', 'add', 'sibling'], cwd=p, check=True)
    subprocess.run(['git','-c','user.name=Test','-c','user.email=t@example.org',
                    'commit','-qm','sibling'], cwd=p, check=True)
"""))
        job, take = self.fixture.start()
        head = commit(take.workspace.path)
        def grant(choice, worker, target):
            self.assertEqual(worker, head)
            self.assertEqual(target, git(self.source, "rev-parse", "HEAD"))
            return "checked"
        proof = job.prove(take.agent, head, "reply", authorize_refresh=grant)
        self.assertEqual(log.read_text().splitlines(), [head, proof.head])
        self.assertNotEqual(proof.head, head)

    def test_red_combined_result_never_returns_old_green_proof(self):
        self.fixture.grant = replace(self.fixture.grant, proof=python(
            "from pathlib import Path; assert not Path('sibling').exists()"))
        job, take = self.fixture.start()
        head = commit(take.workspace.path)
        self.assertEqual(job.prove(take.agent, head, "reply").head, head)
        commit(self.source, "sibling", "other project")
        with self.assertRaisesRegex(WorkspaceError, "proof failed"):
            job.prove(take.agent, head, "reply", authorize_refresh=lambda *_: "checked")
        self.assertEqual(inspect_handoffs(job.store)[0]["phase"], "testing")
