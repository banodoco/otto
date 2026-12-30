#!/usr/bin/env python3
"""R1.6 — replay the pinned invocation inventory and print its before/after transcript.

Run it inside the checkout under test::

    python3 dev/projects/p3-strata-cli-and-pack-composition/evidence/p3-r1-6-pinned-invocation-replay.py

It prints one markdown row per ``(pinned invocation, door)``: the **target** the
invocation resolved, its **decision**, its **effects** (a digest of the files it
wrote), the **stdout/stderr** digests and the **status**. Run it on the base
(tree the review read) and on the candidate and paste both blocks into
``p3-r1-6-pinned-invocation-replay.md``: a pinned invocation either replays with
the same target, effects, streams and status, or refuses *before any effect*.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import runpy
import shutil
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

#: The checkout under test: this script's own checkout, or ``--repo PATH``, so
#: the same transcript can be produced for the base and the candidate.
REPO = Path(__file__).resolve().parents[4]
if "--repo" in sys.argv:
    REPO = Path(sys.argv[sys.argv.index("--repo") + 1]).resolve()
for _entry in (str(REPO), str(REPO / "tests")):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

#: A pinned invocation: the consumer's argv, the fixture it starts from, and the
#: target it resolves. ``offline`` drops ``GH_TOKEN``/``GITHUB_TOKEN`` and every
#: tool from ``PATH`` so a board read refuses on credentials instead of reaching
#: the network.
PINS = (
    ("skills install --out A --destination B (repeated destinations)",
     ["--root", "{ws}", "skills", "install", "--out", "{ws}/a", "--destination", "{ws}/b"],
     "build-skills", False),
    ("skills install --destination C (pinned spelling)",
     ["--root", "{ws}", "skills", "install", "--destination", "{ws}/c"],
     "build-skills", False),
    ("skills install --out MISSING (refusal)",
     ["--root", "{ws}", "skills", "install", "--out", "{ws}/missing"],
     "build-skills", False),
    ("routing override --state-dir DIR",
     ["routing", "override", "S", "codex-astra", "--reason", "pinned",
      "--routing", str(REPO / "dev" / "model-routing.yaml"), "--state-dir", "{tmp}/state-dir", "--json"],
     None, False),
    ("routing override --state FILE",
     ["routing", "override", "S", "codex-astra", "--reason", "pinned",
      "--routing", str(REPO / "dev" / "model-routing.yaml"), "--state", "{tmp}/state.json", "--json"],
     None, False),
    ("routing override --state FILE --state-dir DIR (both)",
     ["routing", "override", "S", "codex-astra", "--reason", "pinned",
      "--routing", str(REPO / "dev" / "model-routing.yaml"),
      "--state", "{tmp}/state.json", "--state-dir", "{tmp}/state-dir", "--json"],
     None, False),
    ("comms check-in --actor-session A --to ROLE --to-session S",
     ["--root", "{ws}", "comms", "check-in", "--actor", "orchestrator",
      "--actor-session", "sess-actor", "--role", "orchestrator", "--to", "lead",
      "--to-session", "sess-recipient", "--slot", "1", "--state", "ok",
      "--repo", "owner/repo", "--issue", "1", "--run", "run-1"],
     "workspace", True),
    ("board watch --to ROLE --to-session S",
     ["board", "watch", "--repo", "owner/repo", "--issue", "1", "--run", "run-1",
      "--to", "lead", "--to-session", "sess-recipient", "--state-dir", "{tmp}/state-dir",
      "--binding-id", "b1", "--generation", "1"],
     None, True),
    ("schedules export --format relay (pending)",
     ["--root", "{ws}", "schedules", "export", "--format", "relay"],
     "broken-workspace", False),
)

DOORS = ("library", "console", "module")


#: A rendered wall clock: not part of the contract, so it is normalised before
#: two runs are compared.
_TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")


def _normalise(text: str, root: Path) -> str:
    """The invocation's temp path, this checkout and any wall clock, normalised."""
    return _TIMESTAMP.sub("<timestamp>",
                          text.replace(str(root), "<tmp>").replace(str(REPO), "<repo>"))


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:12]


def _files(root: Path) -> str:
    """A digest of the tree: a file's bytes, or a symlink's target.

    ``Path.rglob`` does not descend a symlinked directory, and ``is_file``
    follows the link, so a link is recorded by its target instead.
    """
    payload = []
    for path in sorted(root.rglob("*")):
        relative = str(path.relative_to(root))
        if path.is_symlink():
            payload.append(("link", relative, _normalise(os.readlink(path), root)))
        elif path.is_file():
            payload.append(("file", relative,
                            hashlib.sha256(_normalise(
                                path.read_bytes().decode("utf-8", "replace"),
                                root).encode()).hexdigest()))
    return _digest(json.dumps(payload))


def _fixture(kind: str, tmp: Path) -> Path:
    workspace = tmp / "ws"
    if kind == "broken-workspace":
        workspace.mkdir(parents=True)
        (workspace / "otto.toml").write_text("version = [\n", encoding="utf-8")
        return workspace
    if kind == "workspace":
        workspace.mkdir(parents=True)
        (workspace / "otto.toml").write_text(
            'version = 1\n[workspace]\nname = "example"\nskill_namespace = "example-"\n',
            encoding="utf-8")
        return workspace
    workspace.mkdir(parents=True)
    (workspace / "otto.toml").write_text(
        'version = 1\n[workspace]\nname = "example"\nskill_namespace = "example-"\n',
        encoding="utf-8")
    _run("library", ["--root", str(workspace), "skills", "build"], root=tmp, env=_env(False))
    for name in ("a", "b", "c"):
        (workspace / name).mkdir(exist_ok=True)
    return workspace


def _env(offline: bool) -> dict:
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([str(REPO), str(REPO / "tests")])
    if offline:
        for name in ("GH_TOKEN", "GITHUB_TOKEN"):
            env.pop(name, None)
        empty = tempfile.mkdtemp(prefix="otto-r16-bin-")
        env["PATH"] = empty
    return env


def _run(door: str, argv: list, *, root: Path, env: dict):
    from otto.cli import console, main

    stdout, stderr = io.StringIO(), io.StringIO()
    previous_dir, previous_env, previous_argv = os.getcwd(), dict(os.environ), sys.argv
    os.chdir(root)
    os.environ.clear()
    os.environ.update(env)
    sys.argv = ["otto", *argv]
    try:
        with redirect_stdout(stdout), redirect_stderr(stderr):
            try:
                if door == "library":
                    status = main(list(argv))
                elif door == "console":
                    console()
                else:
                    runpy.run_module("otto.cli.__main__", run_name="__main__")
                    status = None
            except SystemExit as exc:
                status = exc.code
    finally:
        os.chdir(previous_dir)
        os.environ.clear()
        os.environ.update(previous_env)
        sys.argv = previous_argv
    return status, stdout.getvalue(), stderr.getvalue()


def main() -> int:
    print("| # | Pinned invocation | Door | Target | Decision | Effects | stdout | stderr | Status |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for index, (label, argv, fixture, offline) in enumerate(PINS, start=1):
        for door in DOORS:
            tmp = Path(tempfile.mkdtemp(prefix="otto-r16-"))
            try:
                workspace = _fixture(fixture, tmp) if fixture else None
                resolved = [part.format(ws=workspace, tmp=tmp) for part in argv]
                env = _env(offline)
                before = _files(tmp)
                status, out, err = _run(door, resolved, root=tmp, env=env)
                out, err = _normalise(out, tmp), _normalise(err, tmp)
                after = _files(tmp)
                target = (workspace if workspace is not None else tmp)
                decision = "refused" if status not in (0, 3) else ("pending" if status == 3 else "effected")
                spelling = " ".join(x.replace(str(tmp), "<tmp>").replace(str(REPO), "<repo>")
                                   for x in resolved)
                print(f"| {index} | `{spelling}` "
                      f"| {door} | `{str(target).replace(str(tmp), '<tmp>')}` | {decision} "
                      f"| `{after}` ({'unchanged' if after == before else 'changed'}) "
                      f"| `{_digest(out)}` ({out.splitlines()[0][:60] if out else 'empty'!r}) "
                      f"| `{_digest(err)}` ({err.splitlines()[0][:60] if err else 'empty'!r}) "
                      f"| {status} |")
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
