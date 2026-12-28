#!/usr/bin/env python3
"""Add or edit one Astrid board comment in the fixture's fake-GitHub state.

    python3 -B comment.py <spec.json>

The spec is a JSON object with ``op`` of ``add``, ``edit``, ``raw``,
``set-body`` or ``add-issue``:

  add        board, run, kind, fromRole, fromSession, toRole, toSession, body,
             author, workspaceRoot, plus optional replyTo, messageId, createdAt
  edit       board, id, body, updatedAt
  raw        board, body, author (a literal, possibly malformed, comment body)
  set-body   board, body (replace one issue body, e.g. to add a rollover marker)
  add-issue  number, title, body (create the continuation segment issue)

Envelopes are built with the pinned Otto ``otto.packs.boards.boards`` vocabulary. Prints a
JSON result on stdout.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import astrid_board


def _board_type_extensions(workspace_root: str) -> dict:
    import tomllib

    raw = tomllib.loads((Path(workspace_root) / "otto.toml").read_text(encoding="utf-8"))
    return dict(raw.get("boards", {}).get("types", {}))


def main() -> int:
    spec = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    state_file = Path(spec["stateFile"])
    repository = spec["repository"]
    op = spec["op"]

    if op == "edit":
        astrid_board.edit_comment(state_file, spec["board"], spec["id"],
                                  body=spec["body"], updated_at=spec["updatedAt"])
        print(json.dumps({"id": spec["id"]}))
        return 0

    if op == "set-body":
        astrid_board.set_issue_body(state_file, spec["board"], spec["body"])
        print(json.dumps({"board": spec["board"]}))
        return 0

    if op == "add-issue":
        astrid_board.add_issue(state_file, number=spec["number"], title=spec["title"],
                               body=spec["body"], url_repo=repository)
        print(json.dumps({"number": spec["number"]}))
        return 0

    if op == "raw":
        # A literal body, so a test can post a non-envelope (malformed) comment.
        identity, url = astrid_board.append_comment(
            state_file, spec["board"], body=spec["body"], author=spec["author"],
            url_repo=repository, created_at=spec.get("createdAt", "2026-12-15T10:00:00Z"))
        print(json.dumps({"id": identity, "url": url}))
        return 0

    if op != "add":
        raise SystemExit(f"unknown op {op!r}")

    class _Workspace:
        class config:
            board_type_extensions = _board_type_extensions(spec["workspaceRoot"])

    text = astrid_board.envelope(
        _Workspace, run=spec["run"], kind=spec["kind"], from_role=spec["fromRole"],
        from_session=spec.get("fromSession"), to_role=spec["toRole"],
        to_session=spec.get("toSession"),
        body=spec["body"], reply_to=spec.get("replyTo"), logical_id=spec.get("messageId"))
    identity, url = astrid_board.append_comment(
        state_file, spec["board"], body=text, author=spec["author"], url_repo=repository,
        created_at=spec.get("createdAt", "2026-12-15T10:00:00Z"))
    print(json.dumps({"id": identity, "url": url}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
