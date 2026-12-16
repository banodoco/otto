"""Verify one Otto development GO and its exact, later reservation.

The caller supplies fresh REST readbacks and the independently checked dispatcher
binding. Shared-account signatures identify roles by convention. They do not
establish liveness, exclusivity, an unrevoked grant or remaining capacity.
"""
from datetime import datetime
import re
from uuid import UUID


_TD = "transitions-dispatch-manager"
_HB = "boards-hosts-manager"
_TM = "templates-dispatcher"
_FL = "fleet-dispatcher"
_ORCHESTRATORS = {
    _TM: ("templates-orchestrator", "01a2673b-17db-7000-ae63-eccd12037efb"),
    _TD: ("transitions-dispatch-orchestrator", "01a25cfd-cf2a-7000-be7e-5353971b4a59"),
    _HB: ("boards-hosts-orchestrator", "01a25cfd-ed6c-7000-a818-81eec1cb2184"),
    _FL: ("fleet-orchestrator", "claude-cloud session_011EzfW3AaaEnc8tuH4AHCG4"),
}
_BOARDS = {131: _TD, 177: _TD, 130: _HB, 132: _HB, 134: _TM, 135: _TM,
           422: _FL, 423: _FL, 424: _FL, 425: _FL, 426: _FL, 427: _FL, 428: _FL, 429: _FL}
_LABEL = " (OMP session on the owner's computer; no public session URL)"
_FIELDS = {"run", "message_id", "from", "from_session", "to", "to_session",
           "type", "task", "route", "base", "packet_sha256", "reply_to"}


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _comment(raw, board):
    _require(isinstance(raw, dict), "missing comment")
    ident = raw.get("id")
    _require(type(ident) is int and ident > 0, "invalid comment id")
    issue = f"banodoco/otto/issues/{board}"
    _require(raw.get("issue_url") == f"https://api.github.com/repos/{issue}" and
             raw.get("html_url") == f"https://github.com/{issue}#issuecomment-{ident}",
             "wrong issue or comment URL")
    author = raw.get("user")
    _require(isinstance(author, dict) and author.get("login") == "peteromallet",
             "unexpected comment author")
    created = raw.get("created_at")
    _require(isinstance(created, str) and created == raw.get("updated_at") and
             re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", created),
             "edited or undated comment")
    body = raw.get("body")
    _require(isinstance(body, str), "missing comment body")
    header, sep, rest = body.replace("\r\n", "\n").partition("\n\n")
    _require(sep, "missing header boundary")
    fields = {}
    for line in header.split("\n"):
        name, delim, value = line.partition(": ")
        _require(delim and name in _FIELDS and name not in fields and value and
                 value.strip() == value and value.isprintable(), "invalid or repeated header")
        fields[name] = value
    _require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", fields.get("message_id", "")),
             "missing or invalid message id")
    lines = rest.rstrip("\n").splitlines()
    _require(lines and lines[-1] == "Signed: " + fields.get("from", ""), "incorrect role signature")
    for line in lines[:-1]:
        name, colon, _ = line.partition(":")
        _require(not colon or name.strip().lower() not in _FIELDS | {"signed"},
                 "ambiguous fields outside header")
    return fields, datetime.fromisoformat(created)


def verify_grant(go, reserve, *, board: int, role: str, session: str,
                 task: str, route: str, base: str, packet: str) -> None:
    """Check exact dispatcher, short task ID, commit and packet SHA-256 digest."""
    _require(type(board) is int and board in _BOARDS and _BOARDS[board] == role,
             "wrong lane or board")
    _require(all(isinstance(x, str) for x in (session, task, route, base, packet)) and
             str(UUID(session)) == session and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", task)
             and task.upper() not in ("R", "RS1") and route in ("N", "X", "S")
             and re.fullmatch("[0-9a-f]{40}", base) and re.fullmatch("[0-9a-f]{64}", packet),
             "invalid ordinary author grant inputs")
    start, issued = _comment(go, board)
    claim, taken = _comment(reserve, board)
    _require(taken > issued and reserve["id"] != go["id"] and
             start["message_id"] != claim["message_id"] and
             claim.get("reply_to") == go["html_url"], "reservation must answer this earlier GO")
    orch, uuid = _ORCHESTRATORS[role]
    sessions = {uuid}
    dispatchers = {session}
    if role == _TD:
        sessions.update((orch, orch + _LABEL))
        dispatchers.add(role + _LABEL + " session " + session)
    elif role == _HB:
        sessions.add("omp-local-boards-hosts-orchestrator-20261210")
    _require(start.get("from_session") in sessions and start.get("to_session") == session
             and claim.get("from_session") in dispatchers and claim.get("to_session") in sessions,
             "wrong orchestrator or dispatcher session")
    for row, kind, sender, target in ((start, "GO", orch, role), (claim, "RESERVE", role, orch)):
        expected = {"run": "otto-organisations-2026-12", "from": sender, "to": target,
                    "type": kind, "task": task, "route": route, "base": base,
                    "packet_sha256": packet}
        for key, value in expected.items():
            _require(row.get(key) == value, f"{kind} {key} mismatch")
