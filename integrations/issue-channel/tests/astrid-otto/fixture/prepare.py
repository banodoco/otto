#!/usr/bin/env python3
"""Create an isolated Astrid Dev workspace and its real plan-claim board.

Runs the Astrid Dev workflow-transition harness (see
``astrid-dev/scripts/test_dev_transitions.py``) with the pinned Otto, exercises
``plan-claim``, and writes a manifest describing the canonical board so the
current-Otto watcher can read it. No network, no real GitHub: all writes land in
the shared fake-GitHub JSON state used by the harness.

    python3 -B prepare.py <persist-dir>

The manifest is written to ``<persist-dir>/manifest.json`` and echoed to stdout.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import astrid_board


def main() -> int:
    persist = Path(sys.argv[1]).resolve()
    persist.mkdir(parents=True, exist_ok=True)

    import test_dev_transitions as tdt

    class _KeepDirectory:
        """A TemporaryDirectory that points at the caller's persistent dir."""

        def __init__(self, *args, **kwargs):
            self.name = str(persist)

        def cleanup(self):
            return None

    class Harness(tdt.DevWorkflowTransitionsTests):
        def runTest(self):
            return None

    real_tempdir = tempfile.TemporaryDirectory
    tempfile.TemporaryDirectory = _KeepDirectory
    harness = Harness("runTest")
    try:
        harness.setUp()
    finally:
        tempfile.TemporaryDirectory = real_tempdir
    # The documentation gate spawns a subprocess; it is unrelated to the board
    # transport under test, so skip it to keep the fixture fast and hermetic.
    harness.check = lambda: None
    harness.define()

    claim = harness.invoke("plan-claim", harness.plan, "--session", harness.LEAD,
                           "--manager", harness.MANAGER)
    if not claim.ok:
        sys.stderr.write(claim.render() if hasattr(claim, "render") else str(claim))
        return 1

    home = Path(persist)
    state_file = home / "github.json"
    state = astrid_board.load_state(state_file)
    board = state["issues"][0]
    run = astrid_board.board_run(harness.workspace, board["body"])

    # A correctly addressed REQUEST that predates the watcher: the baseline
    # must swallow it, so the transport never wakes on pre-existing traffic.
    stale = astrid_board.envelope(
        harness.workspace, run=run, kind="REQUEST", from_role="lead",
        from_session=harness.LEAD, to_role="manager", to_session=harness.MANAGER,
        body="Please confirm the scratch run scope.", logical_id="stale-request-1")
    stale_id, _ = astrid_board.append_comment(
        state_file, board["number"], body=stale, author="alice",
        url_repo=harness.REPOSITORY, created_at="2026-12-15T09:00:00Z")

    manifest = {
        "repository": harness.REPOSITORY,
        "board": board["number"],
        "run": run,
        "title": board["title"],
        "manager": harness.MANAGER,
        "lead": harness.LEAD,
        "worker": harness.WORKER,
        "reviewer": harness.REVIEWER,
        "plan": harness.plan,
        "workspaceRoot": str(home / "repo"),
        "stateFile": str(state_file),
        "ottoToml": str(home / "repo" / "otto.toml"),
        "baselineCommentId": stale_id,
    }
    (home / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(manifest))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
