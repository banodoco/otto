"""P3-2/P3-F4/P3-R1.6: the exit-code surface *and* its consumer proof.

The card's first clause is *"standardize exit codes behind one helper (no mixed
``sys.exit`` / ``return 1`` / ``argparse.error``)"*.  The first four clauses
assert that surface with ``ast`` — they never import the package, so a breaking
import cannot mask a violation:

1. no module under ``otto/`` except ``otto/exits.py`` refers to ``sys.exit`` or
   ``SystemExit`` (the P4-5a controller leaf is the one documented exception —
   its import closure is proved in ``tests/test_controller_p4_5a.py``, so it may
   not import the helper);
2. every module of the ``otto/cli/`` package reaches no ``parser.error(...)``:
   that refusal is ``otto.exits.refuse``;
3. every integer literal those modules return is a canonical ``otto.exits`` code;
4. no status is decided by a literal in the entry point, the two delegated
   command modules or the three per-noun modules R1.6 moved onto the contract
   (``otto/cli/broker.py``, ``otto/cli/docs.py``, ``otto/cli/transitions.py``):
   they name every code from ``otto/exits.py`` — the CLI siblings take it as the
   ``exits`` port the facade injects, exactly as they take the emitter — and the
   modules that still hold a literal are pinned by name so the set cannot grow.

R1.6 replaces the two *wiring* clauses the finding names with a consumer-level
proof (:class:`PinnedInvocationTests`): the pinned invocation inventory is
replayed through **every** public door — the library entry point ``main``, the
console script ``otto.cli:console`` and ``python -m otto.cli`` — and each case
asserts its **target**, **decision**, **effects/bytes** and **status**, over
success, usage, refusal and pending.  A pinned invocation either replays with
identical effects and streams or refuses before any effect with an actionable
diagnostic; the actor and recipient sessions stay distinct.
"""
from __future__ import annotations

import ast
import contextlib
import io
import json
import os
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PACKAGE = REPO_ROOT / "otto"

HELPER = "otto/exits.py"

#: Modules that may own a bare ``SystemExit``/``sys.exit``, each for a reason a
#: reviewer can re-run:
#: * ``otto/exits.py`` — the helper itself, the one home for ``SystemExit``;
#: * ``otto/controller/__main__.py`` — the P4-5a leaf is import-isolated by
#:   construction and must stay stdlib-only (proved in
#:   ``tests/test_controller_p4_5a.py``);
#: * ``otto/calibration/_ns_proxy_bridge.py`` — one stdlib file the sandbox
#:   supervisor runs by absolute path with ``-B`` inside the network namespace,
#:   so it may hold no package import at all (its own module docstring).
EXEMPT = frozenset({HELPER, "otto/controller/__main__.py",
                    "otto/calibration/_ns_proxy_bridge.py"})

#: The canonical statuses, mirrored from ``otto/exits.py`` without importing it.
CANONICAL_CODES = frozenset({0, 1, 2, 3})

#: The public entry point, the two delegated command modules and the three
#: per-noun modules R1.6 migrated: the surface the P3-F4 finding names
#: ("handlers still decide literal statuses").  Every status they return must
#: name a code from ``otto/exits.py`` — the per-noun siblings take it as the
#: ``exits`` port the facade injects, so they still import nothing from ``otto``.
ONE_DECISION_MODULES = ("otto/cli/__init__.py", "otto/plan_cli.py", "otto/dated_cli.py",
                        "otto/cli/broker.py", "otto/cli/docs.py", "otto/cli/transitions.py")

#: The ``otto/cli/`` modules that still decide a bare literal status.  R1.6
#: moved ``broker.py``, ``docs.py`` and ``transitions.py`` onto the one status
#: home (their row is deleted); the pin refuses a *new* offender and a stale
#: entry alike, so migrating one means deleting its row.
LITERAL_DECIDERS_RESIDUAL = frozenset({
    "contract.py",     # `otto contract verify`
    "gh.py",           # `otto gh read|checks`
    "graph.py",        # `otto graph resolve|capture`
})


def _modules() -> list[Path]:
    return sorted(p for p in PACKAGE.rglob("*.py") if "__pycache__" not in p.parts)


def _cli_modules() -> list[Path]:
    """Every module of the ``otto/cli/`` package (P3-2's per-noun surface)."""
    return sorted(p for p in (PACKAGE / "cli").rglob("*.py") if "__pycache__" not in p.parts)


def _tree(path: Path) -> ast.AST:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _exit_references(tree: ast.AST) -> list[int]:
    """Lines that call ``sys.exit(...)`` or mention ``SystemExit``."""
    lines = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr == "exit" and isinstance(node.func.value, ast.Name) \
                and node.func.value.id == "sys":
            lines.append(node.lineno)
        elif isinstance(node, ast.Name) and node.id == "SystemExit":
            lines.append(node.lineno)
        elif isinstance(node, ast.Attribute) and node.attr == "SystemExit":
            lines.append(node.lineno)
    return sorted(lines)


def _parser_error_lines(tree: ast.AST) -> list[int]:
    """Lines that call ``parser.error(...)`` (argparse's own refusal)."""
    lines = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr == "error" and isinstance(node.func.value, ast.Name) \
                and node.func.value.id == "parser":
            lines.append(node.lineno)
    return sorted(lines)


def _status_constants(value: ast.expr) -> list[ast.Constant]:
    """The ``int`` constants a ``return`` uses *as its status*.

    ``return 0`` and the branch literals of ``return 0 if ok else 1`` count;
    a literal nested inside a dict/list the command returns (a file mode, say)
    does not — only the returned status is in scope, not the payload.
    """
    if isinstance(value, ast.IfExp):
        return _status_constants(value.body) + _status_constants(value.orelse)
    if isinstance(value, ast.Constant) and isinstance(value.value, int) \
            and not isinstance(value.value, bool):
        return [value]
    return []


def _integer_literal_returns(tree: ast.AST) -> list[tuple[int, int]]:
    """``(line, value)`` for every integer literal ``return`` uses as a status."""
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Return) and node.value is not None:
            found.extend((const.lineno, const.value) for const in _status_constants(node.value))
    return sorted(found)


def _declared_codes() -> dict[str, int]:
    """The status names ``otto/exits.py`` declares, read without importing it."""
    declared = {}
    for node in ast.walk(_tree(REPO_ROOT / HELPER)):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) \
                and isinstance(node.value.value, int):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id.isupper():
                    declared[target.id] = node.value.value
    return declared


def _returned_status_names(tree: ast.AST) -> dict[str, list[int]]:
    """``name -> lines`` for every ``exits.<NAME>`` a ``return`` uses as its status.

    A ``return exits.OK if ok else exits.FAILURE`` names two codes; a call
    (``exits.refuse(...)``) or a class used in ``except`` (``exits.DEFECTS``) is
    not a status and is not collected.
    """
    found: dict[str, list[int]] = {}

    def visit(value: ast.expr) -> None:
        if isinstance(value, ast.IfExp):
            visit(value.body)
            visit(value.orelse)
        elif isinstance(value, ast.Attribute) and isinstance(value.value, ast.Name) \
                and value.value.id == "exits":
            found.setdefault(value.attr, []).append(value.lineno)

    for node in ast.walk(tree):
        if isinstance(node, ast.Return) and node.value is not None:
            visit(node.value)
    return found


class ExitSurfaceTests(unittest.TestCase):
    def test_only_the_helper_exits_via_sys_exit_or_system_exit(self):
        offenders = {}
        for path in _modules():
            name = path.relative_to(REPO_ROOT).as_posix()
            if name in EXEMPT:
                continue
            lines = _exit_references(_tree(path))
            if lines:
                offenders[name] = lines
        self.assertEqual({}, offenders,
                         "route every process exit through otto.exits.run/refuse, "
                         "or add the module to EXEMPT with its reason")

    def test_each_exempt_module_still_exists_and_carries_its_reason(self):
        # The exemptions are pinned so a rename or delete cannot silently widen
        # the surface; each is a file a reviewer can re-check.
        for name in EXEMPT:
            self.assertTrue((REPO_ROOT / name).exists(), f"{name} is exempt but absent")

    def test_cli_reaches_no_parser_error(self):
        # P3-2 tore ``otto/cli.py`` into the ``otto/cli/`` package, so the
        # refusal surface is every module of the package, not one file.
        offenders = {path.name: _parser_error_lines(_tree(path))
                     for path in _cli_modules()}
        offenders = {name: lines for name, lines in offenders.items() if lines}
        self.assertEqual({}, offenders,
                         "otto/cli/** refuses through otto.exits.refuse, not parser.error")

    def test_every_cli_integer_return_is_a_canonical_code(self):
        offenders = [(path.name, entry) for path in _cli_modules()
                     for entry in _integer_literal_returns(_tree(path))
                     if entry[1] not in CANONICAL_CODES]
        self.assertEqual([], offenders,
                         "name the code in otto.exits; a bare literal outside "
                         f"{sorted(CANONICAL_CODES)} has no home")

    def test_the_helper_and_this_test_agree_on_the_codes(self):
        # Read the codes straight out of ``otto/exits.py`` (no import), so a code
        # added there without this mirror fails loudly.
        declared = _declared_codes()
        self.assertEqual(CANONICAL_CODES, set(declared.values()), declared)
        self.assertEqual({"OK", "FAILURE", "USAGE", "PENDING"}, set(declared))

    def test_the_entry_point_and_delegated_commands_decide_no_literal_status(self):
        # The finding's clause: "handlers still decide literal statuses".  These
        # three modules name the code instead, so the four statuses have exactly
        # one home rather than a number re-decided at each return.
        offenders = {name: _integer_literal_returns(_tree(REPO_ROOT / name))
                     for name in ONE_DECISION_MODULES}
        offenders = {name: lines for name, lines in offenders.items() if lines}
        self.assertEqual({}, offenders,
                         "name the code in otto/exits; a bare literal return is a "
                         "second status decision")

    def test_those_modules_name_no_code_the_helper_does_not_declare(self):
        declared = set(_declared_codes())
        seen: dict[str, list[str]] = {}
        for name in ONE_DECISION_MODULES:
            for attr, lines in _returned_status_names(_tree(REPO_ROOT / name)).items():
                seen.setdefault(attr, []).extend(f"{name}:{line}" for line in lines)
        self.assertTrue(seen, "the handlers must reach the one status decision")
        self.assertEqual([], sorted(set(seen) - declared),
                         "a status name otto/exits.py does not declare")

    def test_the_modules_still_deciding_a_literal_status_are_pinned(self):
        found = sorted(path.name for path in _cli_modules()
                       if _integer_literal_returns(_tree(path)))
        self.assertEqual(sorted(LITERAL_DECIDERS_RESIDUAL), found,
                         "a module started deciding a bare literal status, or a "
                         "migrated one kept its pin")

    def test_both_doors_reach_the_one_epilogue(self):
        # The console script used to name ``main``, leaving setuptools' own
        # ``sys.exit(main())`` as a second decision beside ``otto.exits.run``.
        script = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual("otto.cli:console", script["project"]["scripts"]["otto"])
        calls = {node.func.attr if isinstance(node.func, ast.Attribute) else node.func.id
                 for node in ast.walk(_tree(REPO_ROOT / "otto/cli/__main__.py"))
                 if isinstance(node, ast.Call)
                 and isinstance(node.func, (ast.Attribute, ast.Name))}
        self.assertEqual({"console"}, calls,
                         "``python -m otto.cli`` must run the same door as the script")

    def test_console_routes_the_status_through_the_helper(self):
        tree = _tree(REPO_ROOT / "otto/cli/__init__.py")
        console = next(node for node in tree.body
                       if isinstance(node, ast.FunctionDef) and node.name == "console")
        reached = [node.func.attr for node in ast.walk(console)
                   if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                   and isinstance(node.func.value, ast.Name) and node.func.value.id == "exits"]
        self.assertEqual(["run"], reached,
                         "both doors must set the status through otto.exits.run")


# --------------------------------------------------------------------------- #
# R1.6: the pinned invocation inventory, replayed through every public door.
# --------------------------------------------------------------------------- #

#: The three public doors to one command.  ``library`` is the importable entry
#: point; ``console`` is exactly what ``otto = otto.cli:console`` runs
#: (``sys.exit(console())``); ``module`` is ``python -m otto.cli``.
DOORS = ("library", "console", "module")

#: A timestamp in a rendered state document.  A wall clock is not part of the
#: contract, so it is normalised before two doors' bytes are compared.
_TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")

#: A path with no ``gh`` on it, for the pins whose refusal must not depend on
#: the host's GitHub credentials or reach the network.
_NO_TOOLS = Path(tempfile.mkdtemp(prefix="otto-door-bin-"))


def _env() -> dict:
    """The environment a door runs with: this checkout on ``PYTHONPATH``."""
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        [str(REPO_ROOT), str(REPO_ROOT / "tests"), env.get("PYTHONPATH", "")]).strip(os.pathsep)
    return env


def _offline_env() -> dict:
    """The env for a pin that must refuse on credentials: no token, no ``gh``."""
    env = _env()
    for name in ("GH_TOKEN", "GITHUB_TOKEN"):
        env.pop(name, None)
    env["PATH"] = str(_NO_TOOLS)
    return env


def _normalise(text: str) -> str:
    return _TIMESTAMP.sub("<timestamp>", text)


def _document(text: str) -> str:
    """A written state document with every wall-clock value normalised."""
    return _normalise(json.dumps(json.loads(text), sort_keys=True))


@contextlib.contextmanager
def _in(root: Path, env: dict, argv: list[str]):
    """Run as the process a door is: ``cwd``, ``env`` and ``sys.argv[0] == otto``.

    ``sys.argv`` matters for the two process doors: ``python -m otto.cli`` and the
    console script both read it, so a door never parses the test runner's own
    arguments.
    """
    previous_dir, previous_env, previous_argv = os.getcwd(), dict(os.environ), sys.argv
    os.chdir(root)
    os.environ.clear()
    os.environ.update(env)
    sys.argv = ["otto", *argv]
    try:
        yield
    finally:
        os.chdir(previous_dir)
        os.environ.clear()
        os.environ.update(previous_env)
        sys.argv = previous_argv


def _run_in_process(door: str, argv: list[str], *, root: Path, env: dict) -> tuple:
    """Run one invocation through one door in this interpreter.

    ``otto.cli`` is imported here, not at module scope: the surface clauses above
    must keep working on a tree whose import is broken, so a breaking import can
    never mask the ``ast`` assertions.
    """
    from otto.cli import console, main

    stdout, stderr = io.StringIO(), io.StringIO()
    with _in(root, env, argv), redirect_stdout(stdout), redirect_stderr(stderr):
        try:
            if door == "library":
                status = main(list(argv))
            elif door == "console":
                console()
            else:
                runpy.run_module("otto.cli.__main__", run_name="__main__")
                status = None  # unreachable: the module door always exits
        except SystemExit as exc:
            status = exc.code
    return status, stdout.getvalue(), stderr.getvalue()


def _run_process(door: str, argv: list[str], *, root: Path, env: dict) -> tuple:
    """Run one invocation through one door as a real process."""
    if door == "module":
        command = [sys.executable, "-m", "otto.cli", *argv]
    else:
        command = [sys.executable, "-c", "from otto.cli import console; console()", *argv]
    done = subprocess.run(command, cwd=root, env=env, capture_output=True, text=True)
    return done.returncode, done.stdout, done.stderr


def _workspace(root: Path) -> Path:
    """One throwaway workspace, built before the invocation under test."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "otto.toml").write_text(
        'version = 1\n[workspace]\nname = "example"\nskill_namespace = "example-"\n',
        encoding="utf-8")
    return root


def _raw(root: Path) -> dict:
    """Every file under ``root`` as ``relative path -> its exact bytes``."""
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in sorted(root.rglob("*")) if path.is_file()}


def _files(root: Path) -> dict:
    """Every file under ``root`` as ``relative path -> normalised text``.

    A wall clock is not part of the contract, so a rendered timestamp is
    normalised; everything else is compared byte-for-byte.
    """
    return {relative: _normalise(data.decode(errors="replace"))
            for relative, data in _raw(root).items()}


class PinnedInvocationTests(unittest.TestCase):
    """The pinned invocation inventory, with target, effects, stream bytes and status.

    Each case builds a throwaway workspace, runs the *same* consumer argv through
    every public door and asserts:

    * the **target** the invocation resolved (a destination, a state file, a
      declaration) and the **decision** it made;
    * the **effects** — the real file tree, never a mock — or that none occurred;
    * the **stream bytes** and the **status**, identical across the doors.

    A pinned spelling whose canonical form moved still replays byte-for-byte, or
    refuses *before any effect* naming the flag it cannot combine.
    """

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="otto-pinned-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        # The built-skill bytes are built once and copied per door, so the
        # fixture is cheap and identical for every door.
        self.template_dir = Path(tempfile.mkdtemp(prefix="otto-pinned-template-"))
        self.addCleanup(shutil.rmtree, self.template_dir, True)

    def _reset(self):
        for entry in sorted(self.root.iterdir()):
            shutil.rmtree(entry) if entry.is_dir() else entry.unlink()

    def _fresh(self, fixture):
        """Wipe the case directory and rebuild the case's starting state."""
        self._reset()
        fixture()
        return _files(self.root)

    def _doors(self, argv, *, fixture, env):
        """Run ``argv`` through every door from the *same* starting state.

        Each door rebuilds the fixture first, so a door that mutates the
        workspace cannot make the next door's bytes or effects differ: a
        difference is the door, not the order.  Returns
        ``(status, stdout, stderr)``; the effects of the last door are kept.
        """
        self.before = self._fresh(fixture)
        runs, effects = {}, {}
        for door in DOORS:
            fixture_again = self._fresh(fixture)
            self.assertEqual(fixture_again, self.before, "the fixture is not deterministic")
            runs[door] = _run_in_process(door, argv, root=self.root, env=env)
            effects[door] = _files(self.root)
        first = runs[DOORS[0]]
        for door, run in runs.items():
            self.assertEqual((run[0], _normalise(run[1]), _normalise(run[2])),
                             (first[0], _normalise(first[1]), _normalise(first[2])),
                             f"door {door!r} disagreed on status/streams")
            self.assertEqual(effects[door], effects[DOORS[0]],
                             f"door {door!r} disagreed on effects")
        self.after = effects[DOORS[0]]
        return first

    def _one(self, door, argv, *, fixture, env):
        """Run ``argv`` through one door only, from a fresh fixture."""
        self._fresh(fixture)
        return _run_in_process(door, argv, root=self.root, env=env)

    # -- success: repeated destinations, both spellings -------------------- #

    def _skill_workspace(self, *destinations):
        """A workspace whose skills are built, with the named destinations ready.

        The build runs once; every door then starts from a copy of the same
        bytes, so a difference between doors is the door, not the build.
        """
        if not (self.template_dir / ".generated" / "skills").is_dir():
            _workspace(self.template_dir)
            status, _, err = _run_in_process(
                "library", ["--root", str(self.template_dir), "skills", "build"],
                root=self.template_dir, env=_env())
            self.assertEqual(status, 0, err)
        workspace = self.root / "ws"
        # A built skill package is a symlink tree; the copy keeps the links
        # (``symlinks=True``) so ``install`` sees the same canonical shape.
        shutil.copytree(self.template_dir, workspace, symlinks=True)
        for target in destinations:
            target.mkdir(parents=True, exist_ok=True)

    def test_repeated_skill_destinations_install_into_every_target(self):
        workspace = self.root / "ws"
        first, second = workspace / "first", workspace / "second"
        status, stdout, stderr = self._doors(
            ["--root", str(workspace), "skills", "install",
             "--out", str(first), "--destination", str(second)],
            fixture=lambda: self._skill_workspace(first, second), env=_env())
        self.assertEqual(status, 0, stderr)
        self.assertEqual(stderr, "")
        # target + effects: the one built package landed in *both* destinations.
        self.assertEqual(sorted(p.name for p in first.iterdir()), ["otto-stand-up"])
        self.assertEqual(sorted(p.name for p in second.iterdir()), ["otto-stand-up"])
        # The same package landed in both, byte for byte.
        self.assertEqual(sorted(p.relative_to(first).as_posix() for p in first.rglob("*")),
                         sorted(p.relative_to(second).as_posix() for p in second.rglob("*")))
        self.assertEqual(_files(first), _files(second))
        self.assertEqual(stdout.splitlines(),
                         [f"linked {first / 'otto-stand-up'}", f"linked {second / 'otto-stand-up'}"])

    def test_the_canonical_spelling_replays_the_pinned_one(self):
        # ``--destination`` is the pinned spelling; ``--out`` is the canonical one
        # the collapse keeps. One destination each, and the same bytes land.
        pinned, canonical = self.root / "ws" / "pinned", self.root / "ws" / "canonical"
        workspace = str(self.root / "ws")
        pinned_run = self._one(
            "library", ["--root", workspace, "skills", "install", "--destination", str(pinned)],
            fixture=lambda: self._skill_workspace(pinned), env=_env())
        pinned_files = _files(pinned)
        canonical_run = self._one(
            "library", ["--root", workspace, "skills", "install", "--out", str(canonical)],
            fixture=lambda: self._skill_workspace(canonical), env=_env())
        self.assertEqual((pinned_run[0], pinned_run[2]), (0, ""))
        self.assertEqual(pinned_run[1], f"linked {pinned / 'otto-stand-up'}\n")
        self.assertEqual((canonical_run[0], canonical_run[2]), (0, ""))
        self.assertEqual(canonical_run[1], f"linked {canonical / 'otto-stand-up'}\n")
        # migrated parity: the two spellings install the same bytes.
        self.assertEqual(pinned_files, _files(canonical))

    def test_a_missing_destination_refuses_before_any_effect(self):
        missing = self.root / "ws" / "not-a-directory"
        status, stdout, stderr = self._doors(
            ["--root", str(self.root / "ws"), "skills", "install", "--out", str(missing)],
            fixture=self._skill_workspace, env=_env())
        # An actionable refusal: it names the target and the required state, and
        # nothing was created.
        self.assertEqual(status, 1)
        self.assertEqual(stdout, "")
        self.assertEqual(stderr,
                         f"destination must already be a real directory: {missing}\n")
        self.assertEqual(self.before, self.after)

    # -- the state cluster: file versus directory versus both -------------- #

    def _routing(self, *extra):
        return ["routing", "override", "S", "codex-astra", "--reason", "pinned-by-test",
                "--routing", str(REPO_ROOT / "dev" / "model-routing.yaml"), *extra]

    def _routing_env(self):
        env = _env()
        for name in ("OTTO_MODEL_ROUTING", "OTTO_MODEL_ALLOCATION", "OTTO_ROUTING_STATE"):
            env.pop(name, None)
        return env

    def test_the_state_directory_resolves_the_same_document_the_state_file_names(self):
        directory = self.root / "state-dir"
        status, stdout, stderr = self._doors(
            self._routing("--state-dir", str(directory), "--json"),
            fixture=lambda: None, env=self._routing_env())
        self.assertEqual(status, 0, stderr)
        # target: the directory resolves its own state.json beside the lock file.
        self.assertEqual(sorted(p.name for p in directory.iterdir()),
                         ["state.json", "state.json.lock"])
        self.assertEqual(json.loads(stdout)["target"], "codex-astra")
        resolved = (directory / "state.json").read_bytes()

        state_file = self.root / "state.json"
        status, stdout, stderr = self._doors(
            self._routing("--state", str(state_file), "--json"),
            fixture=lambda: None, env=self._routing_env())
        self.assertEqual(status, 0, stderr)
        # target: the file spelling writes that exact file (the pinned compat form).
        self.assertEqual(sorted(_files(self.root)), ["state.json", "state.json.lock"])
        self.assertEqual(_document(state_file.read_text()), _document(resolved.decode()))

    def test_passing_both_state_spellings_refuses_before_any_effect(self):
        directory, state_file = self.root / "state-dir", self.root / "state.json"
        status, stdout, stderr = self._doors(
            self._routing("--state", str(state_file), "--state-dir", str(directory), "--json"),
            fixture=lambda: None, env=self._routing_env())
        self.assertEqual((status, stdout), (2, ""))
        self.assertIn("argument --state-dir: not allowed with argument --state", stderr)
        # An actionable pre-effect refusal: neither target was created.
        self.assertEqual(self.after, {})

    # -- the recipient cluster: actor and recipient stay distinct ----------- #

    def _comms_args(self, root):
        return ["--root", str(root), "comms", "check-in",
                "--actor", "orchestrator", "--actor-session", "sess-actor",
                "--role", "orchestrator", "--to", "lead", "--to-session", "sess-recipient",
                "--slot", "1", "--state", "ok", "--repo", "owner/repo", "--issue", "1",
                "--run", "run-1"]

    def test_the_actor_and_recipient_sessions_stay_distinct(self):
        from otto.cli import _parser

        workspace = _workspace(self.root / "ws")
        # The Lead's split (RS3): ``--actor-session`` is not the recipient flag.
        # The decision is read from the one parser every door parses with.
        args = _parser().parse_args(self._comms_args(workspace))
        self.assertEqual(args.actor_session, "sess-actor")
        self.assertEqual(args.to, "lead")
        self.assertEqual(args.to_session, "sess-recipient")
        self.assertEqual(len({args.actor_session, args.to, args.to_session}), 3,
                         "the three identities must not collapse onto one dest")
        # The send path refuses before any effect on a host with no credential
        # context, and never reaches the network.
        status, stdout, stderr = self._doors(
            self._comms_args(workspace),
            fixture=lambda: _workspace(workspace), env=_offline_env())
        self.assertEqual((status, stdout), (1, ""))
        self.assertIn("credential", stderr)
        self.assertEqual(self.before, self.after)

    def test_the_recipient_session_is_read_before_the_reader_is_opened(self):
        state_dir = self.root / "state-dir"
        status, stdout, stderr = self._doors(
            ["board", "watch", "--repo", "owner/repo", "--issue", "1", "--run", "run-1",
             "--to", "lead", "--to-session", "sess-recipient",
             "--state-dir", str(state_dir), "--binding-id", "b1", "--generation", "1"],
            fixture=lambda: state_dir.mkdir(parents=True, exist_ok=True), env=_offline_env())
        self.assertEqual((status, stdout), (1, ""))
        self.assertIn("credential", stderr)
        self.assertEqual(self.before, self.after)

    # -- the two entry points, as the processes they really are ------------- #

    def test_both_public_entry_points_run_as_processes(self):
        # ``python -m otto.cli`` (``otto/cli/__main__.py``) and the console
        # script (``otto = otto.cli:console``, which setuptools wraps in
        # ``sys.exit``) must agree with the library door on status and bytes.
        argv = ["--root", str(self.root / "ws"), "skills", "install", "--out",
                str(self.root / "missing")]
        for door in ("module", "console"):
            with self.subTest(door=door):
                self._fresh(self._skill_workspace)
                process = _run_process(door, argv, root=self.root, env=_env())
                library = self._one("library", argv, fixture=self._skill_workspace, env=_env())
                self.assertEqual(process, library)
                self.assertEqual(process[0], 1)

    # -- pending: a gated prerequisite is outstanding ----------------------- #

    def test_an_unreadable_declaration_is_pending_not_a_silent_pass(self):
        workspace = self.root / "ws"

        def broken():
            _workspace(workspace)
            (workspace / "otto.toml").write_text("version = [\n", encoding="utf-8")

        status, stdout, stderr = self._doors(
            ["--root", str(workspace), "schedules", "export", "--format", "relay"],
            fixture=broken, env=_env())
        self.assertEqual((status, stdout), (3, ""))
        self.assertIn("the workspace declaration is invalid", stderr)
        self.assertEqual(self.before, self.after)


if __name__ == "__main__":
    unittest.main()
