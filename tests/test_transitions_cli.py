"""WF-1 public command tests: real adapter, scratch files, no live services."""
from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
import tempfile
import unittest

from otto.cli import main


BASE = 'version = 1\n[workspace]\nname = "example"\nskill_namespace = "example-"\n'
REGISTER = ('[adapters]\nmodule = "adapter.py"\n'
            '[checks]\nregister = "register_checks"\n'
            '[transitions]\nregister = "register_transitions"\n')
ADAPTER = '''from otto.checks import Check
from otto.transitions import Transition, Guard, Effect

def arguments(parser):
    parser.add_argument("slug", choices=("alpha", "beta"))
    parser.add_argument("--text", required=True)

def register_checks(workspace):
    return (Check("ready", "always", "Ready",
                  lambda c: [] if (c.root / "approval").exists() else
                  ["record owner approval", "attach focused proof"]),)

def effects(workspace, args):
    record = workspace.root / (args.slug + ".md")
    marker = workspace.root / (args.slug + ".post")
    def write():
        record.write_text(args.text, encoding="utf-8")
        return record.name
    def post():
        marker.write_text("posted", encoding="utf-8")
        return "https://example.invalid/board#" + args.slug
    return (Effect(record.name, "change",
                   lambda: not record.exists() or record.read_text(encoding="utf-8") != args.text,
                   write),
            Effect("post " + args.slug, "post", lambda: not marker.exists(), post))

def register_transitions(workspace):
    return (Transition("publish", "Publish a sample record", arguments=arguments,
                       guards=(Guard.from_check("ready"),), effects=effects),)
'''


class TransitionCliTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        (self.root / "otto.toml").write_text(BASE + REGISTER, encoding="utf-8")
        (self.root / "adapter.py").write_text(ADAPTER, encoding="utf-8")

    def invoke(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                status = main(["--root", str(self.root), *args])
            except SystemExit as exc:
                status = exc.code
        return status, out.getvalue(), err.getvalue()

    def approve(self):
        (self.root / "approval").write_text("approved", encoding="utf-8")

    def snapshot(self):
        return {p.relative_to(self.root).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns)
                for p in self.root.rglob("*") if p.is_file()}

    def test_command_dry_run_refusal_apply_and_repeat(self):
        command = ("transition", "publish", "alpha", "--text", "# Hello\n")
        before = self.snapshot()
        status, output, error = self.invoke(*command)
        self.assertEqual((status, error), (1, ""))
        self.assertIn("ready: record owner approval", output)
        self.assertIn("ready: attach focused proof", output)
        self.assertEqual(self.snapshot(), before)
        self.approve()
        before = self.snapshot()
        status, output, error = self.invoke(*command, "--dry-run")
        self.assertEqual((status, error), (0, ""))
        self.assertIn("would change:\n- alpha.md", output)
        self.assertIn("would post:\n- post alpha", output)
        self.assertEqual(self.snapshot(), before)
        status, output, error = self.invoke(*command)
        self.assertEqual((status, error), (0, ""))
        self.assertIn("checked:\n- ready", output)
        self.assertIn("changed:\n- alpha.md", output)
        self.assertIn("posted:\n- https://example.invalid/board#alpha", output)
        self.assertEqual((self.root / "alpha.md").read_text(encoding="utf-8"), "# Hello\n")
        before = self.snapshot()
        status, output, error = self.invoke(*command)
        self.assertEqual((status, error), (0, ""))
        self.assertIn("transition publish: no-op", output)
        self.assertEqual(self.snapshot(), before)

    def test_argument_validation_and_help_never_apply_effects(self):
        self.approve()
        before = self.snapshot()
        for args in (("publish",), ("publish", "gamma", "--text", "x"),
                     ("publish", "alpha", "--text", "x", "--unexpected")):
            with self.subTest(args=args):
                status, output, error = self.invoke("transition", *args)
                self.assertEqual(status, 2)
                self.assertIn("otto transition publish", error)
                self.assertEqual(self.snapshot(), before)
        status, output, error = self.invoke("transition", "publish", "--help")
        self.assertEqual((status, error), (0, ""))
        for item in ("Publish a sample record", "--dry-run", "--text", "alpha", "beta"):
            self.assertIn(item, output)
        self.assertEqual(self.snapshot(), before)

    def test_dry_run_before_name_and_before_positional_arguments(self):
        self.approve()
        before = self.snapshot()
        for args in (("--dry-run", "publish", "alpha", "--text", "x"),
                     ("publish", "--dry-run", "alpha", "--text", "x")):
            with self.subTest(args=args):
                status, output, error = self.invoke("transition", *args)
                self.assertEqual((status, error), (0, ""))
                self.assertIn("would change:", output)
                self.assertEqual(self.snapshot(), before)

    def test_arguments_and_target_state_control_idempotence_not_a_transition_wide_marker(self):
        self.approve()
        for slug in ("alpha", "beta"):
            status, _, error = self.invoke("transition", "publish", slug, "--text", slug)
            self.assertEqual((status, error), (0, ""))
            self.assertEqual((self.root / f"{slug}.md").read_text(encoding="utf-8"), slug)
        status, output, error = self.invoke("transition", "publish", "alpha", "--text", "updated")
        self.assertEqual((status, error), (0, ""))
        self.assertIn("changed:\n- alpha.md", output)
        self.assertIn("skipped:\n- post alpha", output)

    def test_missing_registration_and_unknown_name_are_clear_errors(self):
        (self.root / "otto.toml").write_text(BASE, encoding="utf-8")
        status, output, error = self.invoke("transition", "absent")
        self.assertEqual((status, output), (1, ""))
        self.assertIn("unknown transition 'absent'", error)
        (self.root / "otto.toml").write_text(BASE + REGISTER, encoding="utf-8")
        status, output, error = self.invoke("transition", "absent")
        self.assertEqual((status, output), (1, ""))
        self.assertIn("publish", error)

    def test_unused_bad_transition_export_does_not_break_other_commands(self):
        (self.root / "adapter.py").write_text(
            'def register_checks(w): return ()\nregister_transitions = None\n', encoding="utf-8")
        self.assertEqual(self.invoke("pipeline", "list"), (0, "", ""))
        self.assertEqual(self.invoke("skills", "check"), (0, "", ""))
        self.assertEqual(self.invoke("views", "generate"), (0, "", ""))
        self.assertEqual(self.invoke("check"), (0, "", ""))
        self.assertEqual(self.invoke("list")[0], 0)
        status, output, error = self.invoke("transition", "publish")
        self.assertEqual((status, output), (1, ""))
        self.assertIn("missing or not callable", error)

    def test_global_and_transition_help_do_not_need_a_workspace(self):
        (self.root / "otto.toml").unlink()
        for args in (("--help",), ("transition", "--help")):
            with self.subTest(args=args):
                status, output, error = self.invoke(*args)
                self.assertEqual((status, error), (0, ""))
                self.assertIn("transition", output)

    def test_dry_run_switch_is_reserved_for_the_runner(self):
        (self.root / "adapter.py").write_text(
            'from otto.transitions import Transition\n'
            'def register_checks(w): return ()\n'
            'def args(p): p.add_argument("--dry-run")\n'
            'def register_transitions(w): return (Transition("bad", "Bad", arguments=args),)\n',
            encoding="utf-8")
        status, output, error = self.invoke("transition", "bad")
        self.assertEqual((status, output), (1, ""))
        self.assertIn("--dry-run", error)


if __name__ == "__main__":
    unittest.main()
