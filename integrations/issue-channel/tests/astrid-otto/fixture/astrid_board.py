#!/usr/bin/env python3
"""Shared helpers for the Astrid-Dev / Otto board fixture (pinned Otto).

These build genuine Astrid board envelopes with the *pinned* Otto vocabulary
(``otto.packs.boards.boards``) and write them into the same fake-GitHub JSON state the
Astrid Dev plan-claim transition uses. Nothing here re-implements Otto's
parser or grammar; it calls it.
"""
from __future__ import annotations

import json
import uuid
from pathlib import Path


def load_state(state_file: Path) -> dict:
    return json.loads(Path(state_file).read_text(encoding="utf-8"))


def save_state(state_file: Path, state: dict) -> None:
    Path(state_file).write_text(json.dumps(state, sort_keys=True), encoding="utf-8")


def board_run(workspace, board_body: str) -> str:
    """The run recorded in the board issue body, read with the pinned parser."""
    from otto.packs.boards.boards import parse_message

    extra = workspace.config.board_type_extensions
    return parse_message(board_body, extra_types=extra).run


def message_id(run: str, kind: str, marker: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{run}:{kind}:{marker}"))


def envelope(workspace, *, run, kind, from_role, from_session, to_role, to_session,
             body, reply_to=None, logical_id=None) -> str:
    from otto.packs.boards.boards import BoardMessage, format_message

    extra = workspace.config.board_type_extensions
    return format_message(BoardMessage(
        run=run, message_id=logical_id or message_id(run, kind, body),
        from_role=from_role, to_role=to_role, message_type=kind, reply_to=reply_to,
        body=body, from_session=from_session, to_session=to_session), extra_types=extra)


def append_comment(state_file, board, *, body, author, url_repo, created_at, updated_at=None):
    state = load_state(state_file)
    identity = state["next_comment"]
    state["next_comment"] += 1
    link = f"https://github.com/{url_repo}/issues/{board}#issuecomment-{identity}"
    state.setdefault("comments", {}).setdefault(str(board), []).append({
        "id": identity, "body": body, "html_url": link,
        "user": {"login": author},
        "created_at": created_at, "updated_at": updated_at or created_at,
    })
    save_state(state_file, state)
    return identity, link


def edit_comment(state_file, board, identity, *, body, updated_at):
    state = load_state(state_file)
    for item in state["comments"][str(board)]:
        if item["id"] == identity:
            item["body"] = body
            item["updated_at"] = updated_at
            save_state(state_file, state)
            return
    raise SystemExit(f"comment {identity} not found on board {board}")


def set_issue_body(state_file, number, body):
    """Replace one issue body in the fake-GitHub state (e.g. to add a rollover marker)."""
    state = load_state(state_file)
    for item in state["issues"]:
        if item["number"] == number:
            item["body"] = body
            save_state(state_file, state)
            return
    raise SystemExit(f"issue {number} not found")


def add_issue(state_file, *, number, title, body, url_repo):
    """Create (or overwrite) one issue, so a rollover has a continuation segment."""
    state = load_state(state_file)
    for item in state["issues"]:
        if item["number"] == number:
            item["title"], item["body"] = title, body
            save_state(state_file, state)
            return
    state["issues"].append({
        "number": number, "title": title, "body": body, "state": "open",
        "html_url": f"https://github.com/{url_repo}/issues/{number}",
    })
    save_state(state_file, state)
