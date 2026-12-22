"""IL-6: ``otto new project <slug>`` exposes the pack creation seam.

Focused proof for chunk C4 (``dev/projects/live-improvement-loop/chunks/``
``C4-new-project-template.md``): the shipped ``standard`` and ``loop`` packs are
created by command inside a fresh ``--template software`` workspace, every
creation refusal keeps a clean non-zero exit and writes nothing, and workspace
creation through ``otto new <dir>`` is still the thing it was.
"""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
import unittest

from otto import cli
from otto.config import load_workspace
from otto.records import load_records


class NewProjectCommandTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.outer = Path(scratch.name).resolve()
        self.root = self.outer / "workspace"

    def command(self, *args, status=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main([str(argument) for argument in args])
        self.assertEqual(code, status, (args, out.getvalue(), err.getvalue()))
        return out.getvalue() + err.getvalue()

    def workspace(self, organisation="software"):
        self.command("new", self.root, "--template", organisation, "--name", "probe")

    def pack(self, slug, *extra):
        return self.command("--root", self.root, "new", "project", slug, *extra)

    def names(self, folder):
        return sorted(path.name for path in folder.iterdir())

    def test_loop_pack_is_created_by_command_and_passes_check(self):
        self.workspace()
        output = self.pack("my-loop", "--template", "loop")
        project = self.root / "projects/my-loop"
        self.assertIn(str(project), output)
        self.assertEqual(self.names(project), ["inputs.md", "plan.md", "rounds.md", "tasks.md"])
        plan = (project / "plan.md").read_text(encoding="utf-8")
        self.assertIn("**Template:** loop\n", plan)
        self.assertIn("**Project:** my-loop\n", plan)
        self.assertIn("LOOP-1", (project / "tasks.md").read_text(encoding="utf-8"))
        self.assertIn("**Standing task:** LOOP-1",
                      (project / "rounds.md").read_text(encoding="utf-8"))
        self.assertIn("sha256", (project / "inputs.md").read_text(encoding="utf-8"))
        records = {str(record.ref) for record in load_records(load_workspace(self.root)).records}
        self.assertIn("project:my-loop", records)
        self.command("--root", self.root, "check")

    def test_standard_pack_is_the_default_and_passes_check(self):
        self.workspace()
        self.pack("my-std")
        project = self.root / "projects/my-std"
        self.assertEqual(self.names(project), ["inputs.md", "plan.md", "tasks.md"])
        self.assertNotIn("**Template:**", (project / "plan.md").read_text(encoding="utf-8"))
        self.command("--root", self.root, "check")
        # An explicit title renames the project; the slug still names the identity.
        self.pack("titled", "--title", "Titled work")
        self.assertIn("**Project:** Titled work\n",
                      (self.root / "projects/titled/plan.md").read_text(encoding="utf-8"))
        self.command("--root", self.root, "check")

    def test_workspace_creation_is_unchanged(self):
        self.workspace("projects")
        self.assertTrue((self.root / "otto.toml").is_file())
        self.assertEqual(self.names(self.root / "projects"), ["README.md"])
        self.command("--root", self.root, "check")
        # A workspace directory that only ends in 'project' is still a workspace.
        nested = self.outer / "project"
        self.command("new", nested, "--name", "nested")
        self.assertTrue((nested / "otto.toml").is_file())
        self.assertFalse((nested / "projects/nested").exists())

    def test_creation_refusals_are_clean_and_write_nothing(self):
        self.workspace()
        for args, message in (
            (("new", "project", "my-loop", "--template", "absent"), "unknown project template"),
            (("new", "project", "../escaped"), "single safe path component"),
            (("new", "project", "nested/slug"), "single safe path component"),
            (("new", "project", "my-loop", "--preview"), "do not apply to a project pack"),
            (("new", "project"), "needs its slug"),
            (("new", str(self.outer / "plain"), "extra"), "takes the literal 'project' first"),
        ):
            with self.subTest(args=args):
                self.assertIn(message, self.command("--root", self.root, *args, status=1))
        self.assertFalse((self.outer / "plain").exists())
        self.assertEqual(self.names(self.root / "projects"), ["README.md"])

    def test_a_directory_without_a_declaration_is_refused(self):
        self.assertIn("requires a workspace declaring otto.toml",
                      self.command("--root", self.outer, "new", "project", "my-loop", status=1))
        self.assertFalse((self.outer / "projects").exists())

    def test_duplicate_slug_is_refused_without_touching_the_pack(self):
        self.workspace()
        self.pack("my-loop", "--template", "loop")
        project = self.root / "projects/my-loop"
        before = {path.name: path.read_bytes() for path in project.iterdir()}
        output = self.command("--root", self.root, "new", "project", "my-loop",
                              "--template", "standard", status=1)
        self.assertIn("already exists", output)
        self.assertEqual({path.name: path.read_bytes() for path in project.iterdir()}, before)

    def test_the_workspace_root_comes_from_the_flag(self):
        self.workspace()
        self.command("--root", self.root, "new", "project", "from-global")
        self.assertTrue((self.root / "projects/from-global" / "plan.md").is_file())
        self.command("new", "project", "from-flag", "--root", self.root)
        self.assertTrue((self.root / "projects/from-flag" / "plan.md").is_file())
        self.command("--root", self.root, "check")


if __name__ == "__main__":
    unittest.main()
