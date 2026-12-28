"""Git fixtures for project scoping and focused proof over Otto's own packs."""
from contextlib import chdir
import json
import os
import sys
from pathlib import Path
import subprocess
import tempfile
import textwrap
import unittest
from unittest.mock import patch

from otto import project_ci
from otto.project_ci import Plan, check_inventory, classify, plan
from otto.templates import read_task_rows


ROOT = Path(__file__).resolve().parents[1]
FULL = ("full", ())


class ProjectChangesTests(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args],
            text=True).strip()

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "snapshot")
        return self.git("rev-parse", "HEAD")

    def setUp(self):
        self.enterContext(chdir(self.enterContext(tempfile.TemporaryDirectory())))
        self.git("init", "-q")
        self.root = Path("nested/work/briefs")
        self.root.mkdir(parents=True)
        self.config = Path("nested/otto.toml")
        self.config.write_text('[kinds.project]\nname="initiatives"\nfolder="work/briefs"\n')
        for slug in ("alpha", "beta"):
            pack = self.root / slug
            pack.mkdir()
            for name in ("plan.md", "inputs.md", "tasks.md"):
                (pack / name).write_text("before")
        self.tasks = self.root / "beta/tasks.md"
        self.base = self.commit()

    def scope(self):
        return classify(self.base, self.commit(), "nested")

    def test_exact_packs_once_and_union_of_records(self):
        self.assertEqual(classify(self.base, self.base, "nested"), FULL)
        self.tasks.write_text("after")
        self.assertEqual(self.scope(), ("tasks", ("beta",)))
        (self.root / "alpha/tasks.md").write_text("after")
        self.assertEqual(self.scope(), ("tasks", ("alpha", "beta")))
        for leaf in ("plan.md", "inputs.md"):
            (self.root / "beta" / leaf).write_text("after")
            self.assertEqual(self.scope(), ("project", ("alpha", "beta")))
        self.config.write_text('[kinds.project]\nfolder="elsewhere"\n')
        self.assertEqual(self.scope(), FULL)

    def test_move_even_between_packs_is_full(self):
        self.tasks.replace(self.root / "alpha/tasks.md")
        self.assertEqual(self.scope(), FULL)

    def test_mixed_control_or_tricky_file_name_is_full(self):
        self.tasks.write_text("after")
        for path in ("otto/project_ci.py", ".github/workflows/test.yml",
                     "nested/work/briefs/alpha/evidence/tasks.md", "line\nscope=tasks"):
            with self.subTest(path=path):
                p = Path(path)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("addition")
                self.assertEqual(self.scope(), FULL)
                p.unlink()

    def test_mode_change_and_symlink_are_full(self):
        self.tasks.chmod(0o755)
        self.assertEqual(self.scope(), FULL)
        self.tasks.unlink()
        self.tasks.symlink_to("plan.md")
        self.assertEqual(self.scope(), FULL)

    def test_incomplete_pack_and_invalid_base_declaration_are_full(self):
        (self.root / "beta/plan.md").unlink()
        self.base = self.commit()
        self.tasks.write_text("after")
        self.assertEqual(self.scope(), FULL)
        self.config.write_text("[invalid")
        self.base = self.commit()
        self.tasks.write_text("another")
        self.assertEqual(self.scope(), FULL)

    def test_adapter_with_relocated_project_root(self):
        self.config.write_text('[paths]\nitems="work/briefs"\n[[record_kinds]]\n'
                               'name="project"\nroot="items"\nfiles=["*/plan.md"]\npack=true\n')
        self.base = self.commit()
        self.tasks.write_text("after")
        self.assertEqual(self.scope(), ("tasks", ("beta",)))

    def test_unknown_or_mismatched_identity_policy_requires_full(self):
        for extra in ('pack=false', 'id.source="stem"', 'id.policy="NN-slug"',
                      'id.policy="regex"', 'id.policy="other"', '[ids.project]\npolicy="slug"'):
            self.config.write_text(f'[kinds.project]\nfolder="work/briefs"\n{extra}\n')
            self.base = self.commit()
            self.tasks.write_text(extra)
            self.assertEqual(self.scope(), FULL, extra)
        self.config.write_text('[kinds.project]\nfolder="work/briefs"\n'
                               '[kinds.project.id]\npolicy="slug"\nsource="parent"\n')
        self.base = self.commit()
        self.tasks.write_text("valid compact project")
        self.assertEqual(self.scope(), ("tasks", ("beta",)))

    def policy(self):
        dest = Path(".github/project-ci.toml")
        dest.parent.mkdir()
        dest.write_text(
            'version = 1\nworkspace = "nested"\ntest_dir = "scripts"\n'
            'tasks = ["test_sample.Tasks"]\nproject = ["test_sample.Pack"]\n')
        Path("scripts").mkdir()
        Path("scripts/test_sample.py").write_text(textwrap.dedent("""\
            import os
            import unittest

            class Tasks(unittest.TestCase):
                def test_project(self):
                    self.assertEqual(os.environ["OTTO_CI_PROJECTS"], "beta")

            class Pack(unittest.TestCase):
                def test_plan(self):
                    pass
        """))
        self.base = self.commit()
        return dest

    def cli(self, *args, **env):
        # Match both entry points. Classification must work with just the
        # extracted file. Execution and audit have the package.
        if args[0] == "plan":
            command = ["-I", ROOT / "otto/project_ci.py"]
        else:
            command = ["-P", "-m", "otto.project_ci"]
            env["PYTHONPATH"] = str(ROOT)
        return subprocess.run([sys.executable, *command, *args],
                              env={**os.environ, **env}, capture_output=True, text=True)

    def test_policy_union_and_changes_to_controls(self):
        policy = self.policy()
        self.tasks.write_text("changed")
        selected = plan(self.base, self.commit())
        self.assertEqual(selected, Plan("tasks", ("beta",), "scripts", ("test_sample.Tasks",)))
        self.assertTrue(selected.includes("test_sample.Tasks.test_one"))
        self.assertFalse(selected.includes("test_sample.TasksOther.test_one"))
        (self.tasks.parent / "plan.md").write_text("changed")
        selected = plan(self.base, self.commit())
        self.assertEqual(selected.tests, ("test_sample.Tasks", "test_sample.Pack"))
        policy.write_text(policy.read_text().replace("test_sample.Tasks", "test_fake"))
        self.assertEqual(plan(self.base, self.commit()), Plan())
        self.assertEqual(plan("absent", "HEAD"), Plan())

    def test_missing_old_or_ambiguous_policy_means_full(self):
        self.tasks.write_text("changed")
        self.assertEqual(plan(self.base, self.commit()), Plan())
        policy = self.policy()
        original = policy.read_text()
        for index, change in enumerate(("[bad", 'extra=42', 'version=2', 'tasks=[]',
                                        'test_dir="../other"', 'project=["test_sample.Tasks"]')):
            field = change.partition("=")[0]
            lines = [line for line in original.splitlines() if not line.startswith(field + " ")]
            policy.write_text("\n".join([*lines, change]))
            self.base = self.commit()
            self.tasks.write_text(str(index))
            self.assertEqual(plan(self.base, self.commit()), Plan(), change)

    def test_project_readers_are_unioned_once_and_checked_against_discovery(self):
        policy = self.policy()
        policy.write_text(policy.read_text() +
                          '[[by_project]]\nprojects=["alpha","beta"]\ntests=["test_shared"]\n'
                          '[[by_project]]\nprojects=["beta"]\ntests=["test_beta"]\n')
        self.base = self.commit()
        (self.root / "alpha/tasks.md").write_text("edit")
        self.assertEqual(plan(self.base, self.commit()).tests, ("test_sample.Tasks", "test_shared"))
        self.tasks.write_text("changed")
        self.assertEqual(plan(self.base, self.commit()).tests,
                         ("test_sample.Tasks", "test_shared", "test_beta"))
        ids = ["test_sample.Tasks.test_one", "test_sample.Pack.test_plan", "test_shared.Test.test_a"]
        with self.assertRaisesRegex(ValueError, "test_beta"):
            check_inventory(ids)
        check_inventory([*ids, "test_beta.T.test_a"])
        policy.write_text(policy.read_text().replace('["beta"]', '["typo"]'))
        base = self.commit()
        self.tasks.write_text("edit after typo")
        self.assertEqual(plan(base, self.commit()), Plan())
        with self.assertRaisesRegex(ValueError, "typo"):
            check_inventory([*ids, "test_beta.T.test_a"])

    def test_bad_project_rule_never_narrows_ci(self):
        policy = self.policy()
        original = policy.read_text()
        for index, rule in enumerate(('[by_project]\nalpha=["test_shared"]',
                                      '[[by_project]]\nprojects=["beta"]',
                                      '[[by_project]]\nprojects=[]\ntests=["test_shared"]',
                                      '[[by_project]]\nprojects=["beta"]\ntests=[]',
                                      '[[by_project]]\nprojects=["beta","beta"]\ntests=["test_shared"]')):
            policy.write_text(original + rule)
            base = self.commit()
            self.tasks.write_text(str(index))
            self.assertEqual(plan(base, self.commit()), Plan(), rule)

    def test_nested_unittest_groups_require_a_real_test_directory(self):
        policy = self.policy()
        policy.write_text(policy.read_text().replace("test_sample.", "unit.test_sample."))
        Path("scripts/unit").mkdir()
        Path("scripts/unit/__init__.py").touch()
        Path("scripts/test_sample.py").rename("scripts/unit/test_sample.py")
        base = self.commit()
        self.tasks.write_text("changed")
        head = self.commit()
        self.assertEqual(plan(base, head).tests, ("unit.test_sample.Tasks",))
        checked = self.cli("run")
        self.assertEqual(checked.returncode, 0, checked.stderr)
        policy.write_text(policy.read_text().replace('test_dir = "scripts"', 'test_dir = "absent"'))
        base = self.commit()
        self.tasks.write_text("again")
        self.assertEqual(plan(base, self.commit()), Plan())
        with self.assertRaisesRegex(ValueError, "invalid test directory"):
            check_inventory([])

    def test_trusted_merge_receipt_and_missed_failure_control(self):
        self.policy()
        self.tasks.write_text("changed")
        head = self.commit()
        merge = self.git("commit-tree", "HEAD^{tree}", "-p", self.base, "-p", head, "-m", "merge")
        self.git("switch", "--detach", "-q", merge)
        tree = self.git("rev-parse", "HEAD^{tree}")
        env = dict(PR_HEAD_SHA=head, GITHUB_EVENT_NAME="pull_request", GITHUB_SHA=merge)
        proc = self.cli("plan", "--github", **env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.splitlines(), [f"tree={tree}", "scope=tasks", "projects=beta"])
        for update in (dict(PR_HEAD_SHA=self.base), dict(GITHUB_SHA=head), dict(GITHUB_EVENT_NAME="push")):
            self.assertNotEqual(self.cli("plan", "--github", **{**env, **update}).returncode, 0)
        for option, value in [("--tree", head), ("--scope", "project"), ("--projects", "alpha")]:
            self.assertNotEqual(self.cli("run", option, value).returncode, 0)
        self.tasks.write_text("uncommitted")
        refused = self.cli("run")
        self.assertEqual(refused.returncode, 1)
        self.assertEqual(refused.stderr.strip(), "focused checks require a clean tracked checkout")
        self.git("restore", str(self.tasks))
        proc = self.cli("run", "--projects", "beta", "--tree", tree, "--scope", "tasks",
                        "--receipt", "report.json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        receipt = json.loads(Path("report.json").read_text())
        self.assertEqual(receipt["passed"], ["test_sample.Tasks.test_project"])
        audit = ("audit", "failures.json", "--receipt", "report.json")
        # A squash preserves the tree and first parent but changes the SHA.
        self.git("switch", "--detach", "-q", head)
        Path("failures.json").write_text(json.dumps(receipt["passed"]))
        self.assertEqual(self.cli(*audit).returncode, 0)
        Path("failures.json").write_text('["test_sample.Pack.test_plan"]')
        control = self.cli(*audit)
        self.assertEqual(control.returncode, 1)
        self.assertIn("Project CI omission", control.stdout)
        for key, value in (("base", head), ("tree", head), ("projects", []), ("passed", []),
                           ("passed", receipt["passed"] * 2), ("passed", ["test_other.bad"])):
            Path("report.json").write_text(json.dumps({**receipt, key: value}))
            self.assertNotEqual(self.cli(*audit).returncode, 0, key)

    def test_failed_skipped_empty_or_missing_groups_cannot_pass(self):
        self.policy()
        module = Path("scripts/test_sample.py")
        for code in ('self.fail("defect")', 'self.skipTest("skipped")', "pass", None):
            module.write_text("import unittest\nclass Tasks(unittest.TestCase):\n" +
                              (f"    def test_task(self): {code}\n" if code else "    pass\n"))
            if code == "pass":
                module.unlink()
            base = self.commit()
            self.tasks.write_text(str(code))
            self.commit()
            proc = self.cli("run", "--base", base, "--receipt", "report.json")
            self.assertNotEqual(proc.returncode, 0, code)
            self.assertFalse(Path("report.json").exists())


def _selected_packs():
    projects = ROOT / "dev/projects"
    names = os.environ.get("OTTO_CI_PROJECTS", "").split()
    return ([projects / name for name in names] if names
            else sorted(path.parent for path in projects.glob("*/plan.md")))


class ProjectRecordsTests(unittest.TestCase):
    def test_task_tables_have_unique_readable_rows(self):
        packs = _selected_packs()
        self.assertTrue(packs)
        for pack in packs:
            with self.subTest(project=pack.name):
                rows = read_task_rows((pack / "tasks.md").read_text(encoding="utf-8"))
                self.assertTrue(rows, "missing or empty task table")
                for row in rows:
                    self.assertTrue(row.well_formed and row.task_id, f"invalid row {row.line}")
                self.assertEqual(len({row.task_id for row in rows}), len(rows), "duplicate task ID")


class ProjectPackTests(unittest.TestCase):
    def test_project_sources_and_identity(self):
        from otto.config import load_workspace
        from otto.records import read_record
        workspace = load_workspace(ROOT / "dev", validate_registrations=False)
        kind = next(kind for kind in workspace.config.record_kinds if kind.name == "project")
        packs = _selected_packs()
        self.assertTrue(packs)
        for pack in packs:
            with self.subTest(project=pack.name):
                path = (pack / "plan.md").relative_to(workspace.root).as_posix()
                record, = read_record(workspace, kind, path).records
                self.assertEqual(record.ref.id, pack.name)
                self.assertTrue(record.title and record.status)
                self.assertTrue((pack / "inputs.md").read_text(encoding="utf-8").strip(),
                                "empty project inputs")


class ProjectReceiptTests(unittest.TestCase):
    def test_artifact_search_is_filtered_and_download_is_scoped_to_one_run(self):
        name = "project-ci-" + "a" * 40 + "-3.13"
        row = dict(name=name, expired=False, workflow_run={"id": 41})
        items = [dict(row, name=name + "-other", workflow_run={"id": 42}),
                 dict(row, expired=True, workflow_run={"id": 43}), row]
        with patch("subprocess.check_output", return_value=json.dumps({"artifacts": items})) as lookup, \
                patch("subprocess.run") as download:
            project_ci._download_receipt(name, "scratch")
        lookup.assert_called_once_with([
            "gh", "api", "--method", "GET", "repos/{owner}/{repo}/actions/artifacts",
            "-f", f"name={name}", "-f", "per_page=10",
        ])
        download.assert_called_once_with(
            ["gh", "run", "download", "41", "--name", name, "--dir", "scratch"], check=True)

    def test_missing_expired_or_invalid_run_never_falls_back_to_full_history(self):
        name = "project-ci-" + "b" * 40 + "-dev"
        row = dict(name=name, expired=False, workflow_run={"id": 41})
        for items in ([], [dict(row, expired=True)], [dict(row, name="different")],
                      [dict(row, workflow_run=None)], [dict(row, workflow_run={})],
                      [dict(row, workflow_run={"id": True})], [dict(row, workflow_run={"id": 0})],
                      [dict(row, workflow_run={"id": "--help"})]):
            with self.subTest(items=items), \
                    patch("subprocess.check_output", return_value=json.dumps({"artifacts": items})), \
                    patch("subprocess.run") as download:
                with self.assertRaises(ValueError):
                    project_ci._download_receipt(name, "scratch")
                download.assert_not_called()


class ProjectWorkflowTests(unittest.TestCase):
    def test_required_jobs_refuse_any_unexpected_skip(self):
        workflow = (ROOT / ".github/workflows/test.yml").read_text()
        self.assertIn("git show HEAD^1:otto/project_ci.py", workflow)
        self.assertIn('test "$(git rev-parse HEAD^2)" = "$PR_HEAD_SHA"', workflow)
        self.assertIn("vars.OTTO_PROJECT_CI == '' || vars.OTTO_PROJECT_CI == 'enabled'", workflow)
        self.assertIn('plan --github', workflow)
        self.assertIn('otto.project_ci audit', workflow)
        self.assertIn('otto.project_ci run --scope', workflow)
        self.assertIn("if: needs.classify.outputs.focused != 'true'", workflow)
        aggregate = workflow.split("\n  unittest:\n", 1)[1].split("\n  starter:", 1)[0]
        self.assertIn('python-version: ["3.11", "3.13"]', aggregate)
        script = textwrap.dedent(aggregate.split("        run: |\n", 1)[1].split("      - name:", 1)[0])

        def passes(**updates):
            env = dict(os.environ, CLASSIFY_RESULT="success", FOCUSED="true", SHARD_RESULT="skipped",
                       GITHUB_EVENT_NAME="pull_request", OTTO_CI_PROJECTS="alpha",
                       SCOPE="tasks", TREE=subprocess.check_output(
                           ["git", "rev-parse", "HEAD^{tree}"], text=True).strip(),
                       GITHUB_SHA=subprocess.check_output(
                           ["git", "rev-parse", "HEAD"], text=True).strip())
            env.update(updates)
            return subprocess.run(["bash", "-c", script], env=env, capture_output=True).returncode == 0

        self.assertTrue(passes())
        for status in ("failure", "cancelled", "skipped", ""):
            self.assertFalse(passes(CLASSIFY_RESULT=status))
            self.assertFalse(passes(FOCUSED="false", SHARD_RESULT=status))
        self.assertFalse(passes(SHARD_RESULT="failure"))
        self.assertFalse(passes(OTTO_CI_PROJECTS=""))
        self.assertFalse(passes(SCOPE="full"))
        self.assertFalse(passes(TREE="wrong"))
        self.assertFalse(passes(GITHUB_SHA="wrong"))
        self.assertFalse(passes(GITHUB_EVENT_NAME="push"))
        self.assertTrue(passes(FOCUSED="false", SHARD_RESULT="success"))
