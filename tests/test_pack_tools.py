"""PK-7: ``otto tool``, the ref-only trust grant and the child env allowlist.

Every test here spies on the process boundary (``subprocess.Popen``, as the
runner resolves it through its own module namespace) or injects a fake runner:
**nothing in this file executes a real external tool**. The git reads the runner
performs *are* real, because the ref-only read is the behaviour under test — but
the assertion is always on the recorded argv/environment, never on a side effect.
"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from otto import tool_runner
from otto.cli import main
from otto.pack_manifest import load_pack, pack_digest
from otto.tool_runner import ToolDecl, ToolRefused

WORKSPACE = 'version = 1\n[workspace]\nname = "demo"\nskill_namespace = "demo-"\n'
SELECTION = ('[[packs]]\nid = "demo-pack"\norigin = "local"\n'
             'path = ".otto/packs/demo-pack"\n')
PACK = ('version = 1\nid = "demo-pack"\nname = "Demo"\napplies_to = "*"\n'
        '[[contributes.tools]]\nid = "reconcile"\n'
        'operations = ["compare-windows", "import-snapshot"]\n')
TRUST_REF = "origin/main"
HEX = "a" * 64


class PopenSpy:
    """A stand-in for ``subprocess.Popen``: records the call, executes nothing."""

    def __init__(self, status: int = 0) -> None:
        self.calls: list[tuple[list[str], dict]] = []
        self.status = status

    def __call__(self, argv, **kwargs):
        self.calls.append((list(argv), kwargs))
        return self

    def wait(self) -> int:
        return self.status


class ToolCase(unittest.TestCase):
    """A workspace selecting one ``local`` pack that declares one tool."""

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        (self.root / "otto.toml").write_text(WORKSPACE + SELECTION, encoding="utf-8")
        self.pack = self.root / ".otto" / "packs" / "demo-pack"
        self.pack.mkdir(parents=True)
        (self.pack / "pack.toml").write_text(PACK, encoding="utf-8")
        (self.pack / "tool.py").write_text("print('ok')\n", encoding="utf-8")
        self.digest = pack_digest(self.pack)
        self.git("init", "-q")

    # -- the git fixture the ref-only read needs --------------------------- #
    def git(self, *argv: str) -> str:
        return subprocess.run(
            ("git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@t", *argv),
            check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, message: str = "trust") -> None:
        self.git("add", "-f", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)
        self.git("update-ref", "refs/remotes/origin/main", self.git("rev-parse", "HEAD"))

    def grant(self, *, origin: str = "local", digest: str | None = None,
              tool: str = "reconcile", pack: str = "demo-pack",
              executable: str = "python3", operations: str = "") -> str:
        return ("schema = 1\n\n[[grant]]\n"
                f'tool = "{tool}"\npack = "{pack}"\norigin = "{origin}"\n'
                f'sha256 = "{digest or self.digest}"\n'
                f'executable = "{executable}"\n{operations}')

    def commit_trust(self, text: str | None = None, message: str = "trust") -> str:
        """Commit ``.otto/trust.toml`` and publish the commit as ``origin/main``."""
        (self.root / ".otto" / "trust.toml").write_text(
            self.grant() if text is None else text, encoding="utf-8")
        self.commit(message)
        return TRUST_REF

    def dirty_trust(self, text: str) -> None:
        """Write an uncommitted ``.otto/trust.toml`` (the working tree's own)."""
        (self.root / ".otto" / "trust.toml").write_text(text, encoding="utf-8")

    # -- the one process boundary ------------------------------------------ #
    @contextmanager
    def spawning(self, status: int = 0):
        """Patch the runner's *view* of ``subprocess`` so the git read still works."""
        spy = PopenSpy(status)
        with mock.patch.object(tool_runner, "subprocess", SimpleNamespace(Popen=spy)):
            yield spy

    def declared(self) -> ToolDecl:
        (declaration,) = tool_runner.declared_tools(
            load_pack(self.pack).contributes, pack="demo-pack")
        return declaration

    def invoke(self, *argv: str):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = main(["--root", str(self.root), "tool", *argv])
        return status, out.getvalue(), err.getvalue()

    def execute(self, operation: str = "compare-windows", *, spawn=None, root: str = ".",
            outputs: tuple[str, ...] = (), trust: str | None = None,
            declared: ToolDecl | None = None):
        if trust is not None:
            self.commit_trust(trust)
        return tool_runner.run_tool(
            "reconcile", operation, declared=declared or self.declared(),
            pack_root=self.pack, workspace=self.root, root=root, outputs=outputs,
            spawn=spawn)


class RefusalTests(ToolCase):
    def test_an_ungranted_tool_is_refused_without_spawning(self):
        with self.spawning() as spy:
            with self.assertRaises(ToolRefused) as caught:
                self.execute(trust="schema = 1\ngrant = []\n")
        self.assertEqual(caught.exception.code, "untrusted-tool")
        self.assertIn("untrusted tool", str(caught.exception))
        self.assertEqual(spy.calls, [])

    def test_a_missing_grant_file_is_refused_without_spawning(self):
        self.commit("workspace")
        with self.spawning() as spy:
            with self.assertRaises(ToolRefused) as caught:
                self.execute()
        self.assertEqual(caught.exception.code, "untrusted-tool")
        self.assertEqual(spy.calls, [])

    def test_an_undeclared_operation_is_refused_before_spawning(self):
        with self.spawning() as spy:
            with self.assertRaises(ToolRefused) as caught:
                self.execute("wipe-everything", trust=self.grant())
        self.assertEqual(caught.exception.code, "operation-not-declared")
        self.assertIn("operation not declared", str(caught.exception))
        self.assertEqual(spy.calls, [])

    def test_a_grant_that_narrows_the_operations_is_enforced(self):
        narrowing = self.grant(operations='operations = ["import-snapshot"]\n')
        with self.spawning() as spy:
            status = self.execute("import-snapshot", trust=narrowing)
        self.assertEqual(status, 0)
        self.assertEqual(len(spy.calls), 1)
        with self.spawning() as spy:
            with self.assertRaises(ToolRefused) as caught:
                self.execute("compare-windows", trust=narrowing)
        self.assertEqual(caught.exception.code, "operation-not-declared")
        self.assertEqual(spy.calls, [])

    def test_a_free_form_passthrough_is_refused_by_the_cli(self):
        self.commit_trust()
        with self.spawning() as spy:
            status, out, err = self.invoke("reconcile", "--", "pass-through-anything")
        self.assertEqual(status, 1)
        self.assertEqual(out, "")
        self.assertIn("operation not declared", err)
        self.assertEqual(spy.calls, [])

    def test_extra_positional_arguments_are_refused(self):
        self.commit_trust()
        with self.spawning() as spy:
            status, out, err = self.invoke("reconcile", "compare-windows", "--", "extra")
        self.assertEqual((status, out), (1, ""))
        self.assertIn("operation not declared", err)
        self.assertEqual(spy.calls, [])

    def test_tampered_bytes_are_refused_before_spawning(self):
        granted = self.grant()
        (self.pack / "tool.py").write_text("print('tampered')\n", encoding="utf-8")
        with self.spawning() as spy:
            with self.assertRaises(ToolRefused) as caught:
                self.execute(trust=granted)
        self.assertEqual(caught.exception.code, "untrusted-bytes")
        self.assertEqual(spy.calls, [])

    def test_a_grant_for_another_pack_is_refused(self):
        with self.spawning() as spy:
            with self.assertRaises(ToolRefused) as caught:
                self.execute(trust=self.grant(pack="some-other-pack"))
        self.assertEqual(caught.exception.code, "untrusted-tool")
        self.assertEqual(spy.calls, [])

    def test_declared_paths_must_stay_inside_the_workspace(self):
        self.commit_trust()
        for root, outputs in (("/etc", ()), (".", ("../escape.json",)),
                              (".", ("/etc/passwd",)), ("", ())):
            with self.subTest(root=root, outputs=outputs):
                with self.spawning() as spy:
                    with self.assertRaises(ToolRefused) as caught:
                        self.execute(root=root, outputs=outputs)
                self.assertEqual(caught.exception.code, "escape")
                self.assertEqual(spy.calls, [])


class ExecutableResolutionTests(ToolCase):
    """A granted *relative* executable resolves inside the byte-checked pack root.

    The digest check hashes ``pack_root``, so the artifact executed has to be the
    one those bytes name — never the workspace's same-named file, which the byte
    check never approved.
    """

    def pack_tool(self, relative: str = "tools/reconcile") -> Path:
        path = self.pack / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        return path

    def test_a_relative_executable_resolves_against_the_pack_root(self):
        in_pack = self.pack_tool()
        # The workspace carries a same-named file: it must never be the one run.
        decoy = self.root / "tools"
        decoy.mkdir()
        (decoy / "reconcile").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        with self.spawning() as spy:
            status = self.execute(trust=self.grant(executable="tools/reconcile",
                                                   digest=pack_digest(self.pack)))
        self.assertEqual(status, 0)
        (argv, kwargs), = spy.calls
        self.assertEqual(argv, [str(in_pack), "compare-windows", "--root", "."])
        self.assertEqual(kwargs["cwd"], str(self.root))

    def test_a_dot_slash_executable_resolves_under_the_pack_root(self):
        # ``PurePosixPath("./reconcile").parent`` normalizes to ``PurePosixPath()``,
        # so ``./reconcile`` must not be mistaken for a bare ``PATH`` name: it
        # names a pack-relative file and has to run the bytes the check approved.
        in_pack = self.pack_tool("reconcile")
        # The workspace cwd carries a same-named decoy: it must never be run.
        decoy = self.root / "reconcile"
        decoy.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        with self.spawning() as spy:
            status = self.execute(trust=self.grant(executable="./reconcile",
                                                   digest=pack_digest(self.pack)))
        self.assertEqual(status, 0)
        (argv, _), = spy.calls
        self.assertEqual(argv, [str(in_pack), "compare-windows", "--root", "."])
        self.assertNotEqual(argv[0], str(decoy))

    def test_an_absolute_or_bare_executable_is_used_verbatim(self):
        for executable in ("/usr/bin/python3", "python3"):
            with self.subTest(executable=executable):
                with self.spawning() as spy:
                    status = self.execute(trust=self.grant(executable=executable))
                self.assertEqual(status, 0)
                self.assertEqual(spy.calls[0][0][0], executable)

    def test_an_executable_that_climbs_out_of_the_pack_is_refused(self):
        for executable in ("../outside/reconcile", "tools/../../escape"):
            with self.subTest(executable=executable):
                with self.spawning() as spy:
                    with self.assertRaises(ToolRefused) as caught:
                        self.execute(trust=self.grant(executable=executable))
                self.assertEqual(caught.exception.code, "escape")
                self.assertEqual(spy.calls, [])


class RefOnlyGrantTests(ToolCase):
    """``.otto/trust.toml`` is read at the immutable Git OID, never the tree."""

    def test_the_committed_grant_wins_over_a_dirty_working_tree(self):
        self.commit_trust()
        self.dirty_trust("schema = 1\ngrant = []\n")  # a self-serving empty grant
        with self.spawning() as spy:
            status = self.execute()
        self.assertEqual(status, 0)
        self.assertEqual(len(spy.calls), 1)

    def test_a_dirty_working_tree_cannot_grant_what_the_commit_refuses(self):
        self.commit_trust(self.grant(digest="0" * 64))
        self.dirty_trust(self.grant())  # the working tree "fixes" the digest
        with self.spawning() as spy:
            with self.assertRaises(ToolRefused) as caught:
                self.execute()
        self.assertEqual(caught.exception.code, "untrusted-bytes")
        self.assertIn("0" * 64, str(caught.exception))
        self.assertEqual(spy.calls, [])

    def test_a_grant_committed_after_the_child_is_not_seen(self):
        """The grant is a fact about a commit, not about the checkout on disk."""
        self.commit_trust("schema = 1\ngrant = []\n")
        self.dirty_trust(self.grant())
        with self.spawning() as spy:
            with self.assertRaises(ToolRefused) as caught:
                self.execute()
        self.assertEqual(caught.exception.code, "untrusted-tool")
        self.assertEqual(spy.calls, [])


class IsolationTests(ToolCase):
    def test_the_fake_runner_gets_the_declared_argv_and_cwd(self):
        with self.spawning(status=7) as spy:
            status = self.execute(root="src", outputs=("reports/out.json",), trust=self.grant())
        self.assertEqual(status, 7)
        (argv, kwargs), = spy.calls
        self.assertEqual(argv, ["python3", "compare-windows", "--root", "src",
                                "--out", "reports/out.json"])
        self.assertEqual(kwargs["cwd"], str(self.root / "src"))

    def test_no_secret_reaches_the_child_environment(self):
        environ = {
            "PATH": "/usr/bin", "HOME": "/home/tester", "LANG": "C",
            "GITHUB_TOKEN": "ghp_secret", "AWS_SECRET_ACCESS_KEY": "aws_secret",
            "SSH_AUTH_SOCK": "/tmp/agent.sock", "OTTO_TOKEN": "otto_secret",
            "VIRTUAL_ENV": "/otto/.venv", "PYTHONPATH": "/otto",
        }
        self.commit_trust()
        with self.spawning() as spy:
            status = tool_runner.run_tool(
                "reconcile", "compare-windows", declared=self.declared(), pack_root=self.pack,
                workspace=self.root, spawn=None, environ=environ, trust_ref=TRUST_REF)
        self.assertEqual(status, 0)
        _, kwargs = spy.calls[0]
        self.assertEqual(kwargs["env"], {"HOME": "/home/tester", "LANG": "C",
                                         "PATH": "/usr/bin"})

    def test_the_environment_allowlist_is_closed(self):
        environment = tool_runner.child_environment({
            "PATH": "/usr/bin", "LANG": "C", "GITHUB_TOKEN": "x",
            "VIRTUAL_ENV": "/venv", "PYTHONPATH": "/otto", "PIP_INDEX_URL": "x",
            "SSH_AUTH_SOCK": "/sock", "AWS_PROFILE": "prod",
        })
        self.assertEqual(environment, {"LANG": "C", "PATH": "/usr/bin"})
        for name in ("VIRTUAL_ENV", "PYTHONPATH", "GITHUB_TOKEN", "SSH_AUTH_SOCK"):
            self.assertNotIn(name, tool_runner.ENV_ALLOWLIST)

    def test_otto_environment_and_venv_are_unchanged(self):
        before = dict(os.environ), list(sys.path), sys.prefix
        with self.spawning() as spy:
            self.execute(trust=self.grant())
        self.assertEqual(dict(os.environ), before[0])
        self.assertEqual(list(sys.path), before[1])
        self.assertEqual(sys.prefix, before[2])
        self.assertEqual(len(spy.calls), 1)

    def test_no_ambient_policy_directory_is_read(self):
        ambient = self.root / ".desloppify" / "policy.toml"
        ambient.parent.mkdir()
        ambient.write_text('rule = "ambient"\n', encoding="utf-8")
        opened: list[str] = []
        real_open = io.open

        def spy_open(file, *args, **kwargs):
            opened.append(str(file))
            return real_open(file, *args, **kwargs)

        with mock.patch("io.open", spy_open), self.spawning() as spy:
            status = self.execute(trust=self.grant())
        self.assertEqual(status, 0)
        self.assertEqual(len(spy.calls), 1)
        self.assertFalse([path for path in opened if ".desloppify" in path], opened)
        argv, kwargs = spy.calls[0]
        self.assertNotIn(".desloppify", " ".join(argv))
        self.assertNotIn(".desloppify", str(kwargs["cwd"]))


class WheelPinTests(ToolCase):
    """A wheel pin is never implicit execution authority (pack contract §1)."""

    def declaration(self) -> ToolDecl:
        return ToolDecl("reconcile", ("compare-windows",), "delivery")

    def run_wheel(self, trust: str, *, spawn=None):
        return tool_runner.run_tool(
            "reconcile", "compare-windows", declared=self.declaration(),
            pack_root=self.pack, workspace=self.root, spawn=spawn, trust_ref=self.commit_trust(trust))

    def test_a_wheel_tool_without_a_grant_is_refused_without_spawning(self):
        with self.spawning() as spy:
            with self.assertRaises(ToolRefused) as caught:
                self.run_wheel("schema = 1\ngrant = []\n")
        self.assertEqual(caught.exception.code, "untrusted-tool")
        self.assertEqual(spy.calls, [])

    def test_a_wheel_grant_still_needs_the_byte_check(self):
        with self.spawning() as spy:
            with self.assertRaises(ToolRefused) as caught:
                self.run_wheel(self.grant(origin="wheel", pack="delivery", digest="0" * 64))
        self.assertEqual(caught.exception.code, "untrusted-bytes")
        self.assertEqual(spy.calls, [])

    def test_a_matching_wheel_grant_runs_the_byte_checked_bytes(self):
        with self.spawning() as spy:
            status = self.run_wheel(self.grant(origin="wheel", pack="delivery"))
        self.assertEqual(status, 0)
        self.assertEqual(len(spy.calls), 1)


class CliTests(ToolCase):
    def test_the_cli_runs_a_declared_tool_and_reports_the_exit_status(self):
        self.commit_trust()
        with self.spawning(status=3) as spy:
            status, out, err = self.invoke("reconcile", "compare-windows", "--json")
        self.assertEqual((status, err), (3, ""))
        self.assertEqual(json.loads(out), {"tool": "reconcile", "operation": "compare-windows",
                                           "root": ".", "outputs": [], "exit": 3})
        self.assertEqual(len(spy.calls), 1)

    def test_the_cli_refuses_a_tool_no_selected_pack_declares(self):
        self.commit_trust()
        with self.spawning() as spy:
            status, out, err = self.invoke("ghost", "compare-windows")
        self.assertEqual((status, out), (1, ""))
        self.assertIn("unknown tool", err)
        self.assertEqual(spy.calls, [])

    def test_the_cli_refuses_two_packs_declaring_one_tool(self):
        second = self.root / ".otto" / "packs" / "demo-two"
        second.mkdir()
        (second / "pack.toml").write_text(
            PACK.replace('id = "demo-pack"', 'id = "demo-two"'), encoding="utf-8")
        (self.root / "otto.toml").write_text(
            WORKSPACE + SELECTION + '[[packs]]\nid = "demo-two"\norigin = "local"\n'
                                    'path = ".otto/packs/demo-two"\n', encoding="utf-8")
        self.commit_trust()
        with self.spawning() as spy:
            status, out, err = self.invoke("reconcile", "compare-windows")
        self.assertEqual((status, out), (1, ""))
        self.assertIn("ambiguous tool", err)
        self.assertEqual(spy.calls, [])

    def test_the_cli_refuses_a_tool_the_grant_does_not_name(self):
        self.commit_trust(self.grant(tool="other-tool"))
        with self.spawning() as spy:
            status, out, err = self.invoke("reconcile", "compare-windows")
        self.assertEqual((status, out), (1, ""))
        self.assertIn("untrusted tool", err)
        self.assertEqual(spy.calls, [])


class DeclarationTests(unittest.TestCase):
    def test_parse_trust_refuses_unknown_keys_and_bad_values(self):
        cases = {
            "unknown-top-level": 'schema = 1\nfoo = 1\ngrant = []\n',
            "schema": 'schema = 2\ngrant = []\n',
            "missing-grant": 'schema = 1\n',
            "grant-not-a-list": 'schema = 1\ngrant = "x"\n',
            "unknown-grant-key": f'schema = 1\n[[grant]]\ntool = "t"\npack = "p"\n'
                                 f'origin = "git"\nsha256 = "{HEX}"\nexecutable = "x"\nnope = 1\n',
            "origin": f'schema = 1\n[[grant]]\ntool = "t"\npack = "p"\norigin = "ftp"\n'
                      f'sha256 = "{HEX}"\nexecutable = "x"\n',
            "digest": 'schema = 1\n[[grant]]\ntool = "t"\npack = "p"\norigin = "git"\n'
                      'sha256 = "abc"\nexecutable = "x"\n',
            "missing-key": f'schema = 1\n[[grant]]\ntool = "t"\npack = "p"\norigin = "git"\n'
                           f'sha256 = "{HEX}"\n',
            "executable": f'schema = 1\n[[grant]]\ntool = "t"\npack = "p"\norigin = "git"\n'
                          f'sha256 = "{HEX}"\nexecutable = "  "\n',
            "duplicate": f'schema = 1\n[[grant]]\ntool = "t"\npack = "p"\n'
                         f'origin = "git"\nsha256 = "{HEX}"\nexecutable = "x"\n'
                         f'[[grant]]\ntool = "t"\npack = "p"\norigin = "git"\n'
                         f'sha256 = "{HEX}"\nexecutable = "x"\n',
        }
        for label, text in cases.items():
            with self.subTest(label=label):
                with self.assertRaises(ToolRefused) as caught:
                    tool_runner.parse_trust(tomllib.loads(text))
                self.assertEqual(caught.exception.code, "trust")

    def test_an_empty_grant_array_trusts_nothing(self):
        grants = tool_runner.parse_trust({"schema": 1, "grant": []}, commit="c" * 40)
        self.assertEqual(grants.grants, ())
        self.assertIsNone(grants.for_tool("reconcile"))

    def test_parse_trust_reads_the_approved_digest_and_narrowing(self):
        grants = tool_runner.parse_trust(tomllib.loads(
            f'schema = 1\n[[grant]]\ntool = "reconcile"\npack = "demo-pack"\n'
            f'origin = "git"\nsha256 = "{HEX}"\nexecutable = "python3"\n'
            f'operations = ["compare-windows"]\n'), commit="c" * 40)
        self.assertEqual(grants.commit, "c" * 40)
        grant = grants.for_tool("reconcile")
        self.assertEqual((grant.executable, grant.origin, grant.sha256),
                         ("python3", "git", HEX))
        self.assertTrue(grant.approves("compare-windows"))
        self.assertFalse(grant.approves("import-snapshot"))
        self.assertIsNone(grants.for_tool("other"))

    def test_declared_tools_refuse_a_malformed_contribution(self):
        for contributes in ({"tools": [{"id": "Bad", "operations": ["x"]}]},
                            {"tools": [{"id": "ok", "operations": []}]},
                            {"tools": [{"id": "ok", "operations": ["x"], "extra": 1}]},
                            {"tools": "not-a-list"}):
            with self.subTest(contributes=contributes):
                with self.assertRaises(ToolRefused) as caught:
                    tool_runner.declared_tools(contributes, pack="demo-pack")
                self.assertEqual(caught.exception.code, "tool-declaration")

    def test_declared_tools_carry_the_declaring_pack(self):
        (declaration,) = tool_runner.declared_tools(
            {"tools": [{"id": "reconcile", "operations": ["compare-windows"]}]},
            pack="demo-pack")
        self.assertEqual(declaration, ToolDecl("reconcile", ("compare-windows",), "demo-pack"))

    def test_build_argv_is_the_declared_shape(self):
        grant = tool_runner.ToolGrant("reconcile", "demo-pack", "local", HEX, "python3")
        self.assertEqual(
            tool_runner.build_argv(grant, "compare-windows", root="src", outputs=("a", "b")),
            ("python3", "compare-windows", "--root", "src", "--out", "a", "--out", "b"))

    def test_a_refusal_never_spawns_and_is_a_value_error(self):
        with self.assertRaises(ValueError):
            tool_runner.declared_tools({"tools": "not-a-list"})


if __name__ == "__main__":
    unittest.main()
