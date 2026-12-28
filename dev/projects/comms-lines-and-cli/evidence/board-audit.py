#!/usr/bin/env python3
"""BC-0 — a reproducible, read-only 24-hour board baseline.

This is the audit the board-signal amendment is measured against
(``dev/projects/comms-lines-and-cli/tasks.md`` row ``BC-0``), and the same
program ``BC-5`` runs unchanged against a post-cutover sample. It reads board
comments over a **declared coverage** and a **declared sample window**, using
the provider's own timestamps, comment IDs and full bodies, and prints raw
denominators for every class it can verify. It is **read-only**: the only
subprocess it issues is an authenticated ``gh api --method GET``; it never
writes a board, a store, a cursor or a ledger, and it writes nothing to disk
except stdout.

Honesty rule (see the card).  The §1 table in
``evidence/sense-check-board-comms-opus-astra.md`` is a **hand count** over a
pasted corpus the sense-check read without opening the repos ("84 shown
comments", "340 sampled").  This program re-derives the same *quantities* from
the live boards; it never invents a value it cannot verify and it never rounds
a measurement to match the record.  Where a measure cannot be reproduced it is
printed with its exact deviation, and anything the sample cannot establish is
kept in its own ``unknown`` bucket rather than inferred into a class.

Determinism.  Given the same revision, coverage and window the output is
byte-identical: comments are ordered by ``(repo, issue, comment_id)``, the
report carries a sha256 digest of the canonical sample, and nothing reads the
wall clock.  Two runs on one revision therefore print identical counts.

Reuse.  The ask vocabulary and the check-in grammar are not re-declared here:
``INTERRUPT_TYPES``/``parse_message`` come from :mod:`otto.packs.boards.boards` and
``parse_checkin`` from :mod:`otto.packs.boards.checkin` — the same readers ``otto board
read`` and ``otto comms`` use.

Usage
-----
::

    # default sample: the recorded coverage rule, window and revision
    python3 dev/projects/comms-lines-and-cli/evidence/board-audit.py

    # explicit coverage and window, pinned
    python3 .../board-audit.py --repo banodoco/otto \\
        --issues 174,176,175,590 --since 2026-12-23T00:00:00Z \\
        --until 2026-12-24T00:00:00Z --revision 7899f33f

    # offline, fully deterministic: read a captured gh dump instead of GitHub
    python3 .../board-audit.py --snapshot /tmp/gh-comments.json

    # print the read plan (GET endpoints only) and stop; issues no request
    python3 .../board-audit.py --list-reads
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

# --- reuse the existing readers rather than re-declaring the vocabulary -----

def _repo_root() -> Path:
    """The checkout root, found by walking up to ``otto/boards.py``."""
    for parent in Path(__file__).resolve().parents:
        if (parent / "otto" / "boards.py").is_file():
            return parent
    raise SystemExit("board-audit: cannot locate the otto package above this file")


_REPO_ROOT = _repo_root()
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from otto.packs.boards.boards import INTERRUPT_TYPES, BoardFormatError, parse_message
from otto.packs.boards.checkin import parse_checkin

__all__ = ["analyse", "classify", "main", "S1_RECORDED"]

# --- the recorded baseline (verbatim from the sense-check record §1) --------
# dev/projects/comms-lines-and-cli/evidence/sense-check-board-comms-opus-astra.md
# measure -> (numerator, denominator or None).  Never edited to match a run.
S1_RECORDED: dict[str, tuple[int, int | None]] = {
    "could_go_with_no_loss": (34, 84),
    "standalone_claim": (19, None),
    "no_change_report": (9, None),
    "copy_digest_correction": (6, None),
    "beacon_bytes": (34400, None),   # "~34.4 KB over three posts"
    "beacon_posts": (3, None),
    "untyped": (93, 340),
    "checkin_headers": (23, None),
    "checkin_state_ok": (22, 23),
    "checkin_valid_next": (1, 23),
}

# --- the recorded window and revision (documented defaults) ----------------
# §1 is "the 22-board mechanical sample (2026-12-24)" and the record is written
# against ``origin/main`` ``7899f33f`` (24 December 2026).  The defaults pin the
# 24 hours ending at the sample date so a bare run reproduces one window; pass
# ``--since``/``--until``/``--revision`` to move them.
DEFAULT_REPO = "banodoco/otto"
DEFAULT_SINCE = "2026-12-23T00:00:00Z"
DEFAULT_UNTIL = "2026-12-24T00:00:00Z"
DEFAULT_REVISION = "7899f33f"
PAGE_SIZE = 100

# --- mechanical readers (only what can be verified) -------------------------
# The strict draft grammar (otto.packs.boards.checkin.CHECK_IN) rejects a prose ``next=``;
# the sample has to *see* those to count them, so the loose form is read here
# and every capture is still validated before it is used.
_CHECKIN_LOOSE = re.compile(
    r"^check-in: (ok|idle|blocked|failed) \| slot=(\S+) \| did=(\d+) \| blocked=(\d+)"
    r" \| ack=(\S+) \| next=(.*)$", re.M)
_NEXT_VALID = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\dZ$")
_CLAIM_LINE = re.compile(r"^CLAIM\b")
_STATUS_LINE = re.compile(r"^STATUS\b")
_HEADER_FIELD = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*: (.*)$")
_TYPE_FIELD = re.compile(r"^type: (\S+)$", re.M)
_MESSAGE_ID = re.compile(r"^message_id: (\S+)$", re.M)
_CORRECTION = re.compile(r"^\s*(?:\*\*)?correction\b", re.I | re.M)
_BEACON_HEAD = re.compile(r"^\s*(?:\*\*)?beacon\b", re.I | re.M)
_EVIDENCE_LINE = re.compile(r"^(did-ref|gate|ask): (.*)$", re.M)
_REF = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/(?:pull|issues)/(\d+)")

#: partition class -> nothing else; exactly one per comment.
CLASSES = ("beacon", "standalone_claim", "no_change_report", "routine_check_in",
           "ask", "copy_correction", "other_typed", "untyped")


def _utc(value: str) -> datetime:
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _provider_time(value) -> datetime | None:
    """A GitHub ``created_at``/``updated_at`` value as UTC, or ``None``."""
    if not isinstance(value, str) or not re.fullmatch(
            r"\d{4}-\d{2}-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z", value):
        return None
    try:
        return _utc(value)
    except ValueError:
        return None


def _norm_body(body: str) -> str:
    """Whitespace-normalized, NFC body — the copy/digest comparison key."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", body or "")).strip()


def _first_line(body: str) -> str:
    for line in (body or "").split("\n"):
        if line.strip():
            return line.strip()
    return ""


def _beacon_bytes(body: str) -> int | None:
    """Beacon bytes when the body is a relay rollup, else ``None``.

    A beacon is the relay's machine rollup, not a message: it is recognised by
    its own marker line or by a JSON object carrying a ``hosts`` mapping.  A
    body matching neither is *not* counted as a beacon rather than guessed.
    """
    text = body or ""
    if _BEACON_HEAD.match(text):
        return len(text.encode("utf-8"))
    stripped = text.strip()
    if stripped.startswith("{"):
        try:
            payload = json.loads(stripped)
        except ValueError:
            return None
        if isinstance(payload, dict) and isinstance(payload.get("hosts"), (dict, list)):
            return len(text.encode("utf-8"))
    return None


def _typed_message(body: str):
    """A parsed :class:`otto.packs.boards.boards.BoardMessage`, or ``None`` when unparseable."""
    try:
        return parse_message(body)
    except (BoardFormatError, ValueError, TypeError):
        return None


def classify(body: str) -> tuple[str, dict]:
    """The one partition class of a comment body, plus the facts read off it.

    Priority is fixed, so the partition is deterministic: ``beacon`` >
    ``standalone_claim`` > ``no_change_report``/``routine_check_in`` > ``ask`` >
    ``copy_correction`` > ``other_typed`` > ``untyped``.  ``copy_correction``
    needs a *verified* duplicate (an identical normalized body elsewhere in the
    sample, or one ``message_id`` on two boards) or a declared correction; a
    mere resemblance is never counted and stays in the ``unknown`` bucket.
    """
    text = body or ""
    facts: dict = {"is_claim": False, "checkin": None, "declared_type": None,
                   "message_id": None, "correction_declared": bool(_CORRECTION.search(text[:2000])),
                   "evidence_lines": dict(_EVIDENCE_LINE.findall(text))}

    beacon = _beacon_bytes(text)
    if beacon is not None:
        return "beacon", {**facts, "beacon_bytes": beacon}

    if _CLAIM_LINE.match(_first_line(text)):
        return "standalone_claim", {**facts, "is_claim": True}

    checkin = _CHECKIN_LOOSE.search(text)
    if checkin:
        pulse = {"state": checkin.group(1), "slot": checkin.group(2),
                 "did": int(checkin.group(3)), "blocked": int(checkin.group(4)),
                 "ack": [] if checkin.group(5) == "none" else checkin.group(5).split(","),
                 "next": None if checkin.group(6) == "none" else checkin.group(6)}
        zero = pulse["did"] == 0 and pulse["blocked"] == 0 and not pulse["ack"]
        facts["checkin"] = pulse
        facts["zero_delta"] = zero
        facts["declared_type"] = "STATUS"
        facts["message_id"] = (m.group(1) if (m := _MESSAGE_ID.search(text)) else None)
        return ("no_change_report" if zero else "routine_check_in"), facts

    facts["message_id"] = (m.group(1) if (m := _MESSAGE_ID.search(text)) else None)
    facts["declared_type"] = (m.group(1) if (m := _TYPE_FIELD.search(text)) else None)

    if _STATUS_LINE.match(_first_line(text)) or facts["declared_type"] == "STATUS":
        return "routine_check_in", facts

    message = _typed_message(text)
    facts["parsed"] = message is not None
    if message is not None:
        facts["declared_type"] = message.message_type
        if message.message_type in INTERRUPT_TYPES:
            return "ask", {**facts, "ask_type": message.message_type}
        return "other_typed", facts

    if _HEADER_FIELD.match(_first_line(text)):
        return "other_typed", facts

    return "untyped", facts


# --- read transport (GET only, never a write) -------------------------------

def _gh_get(endpoint: str) -> object:
    """One authenticated, read-only ``gh api --method GET``."""
    command = ["gh", "api", "--method", "GET",
               "-H", "Accept: application/vnd.github+json", endpoint]
    if command[1:4] != ["api", "--method", "GET"]:  # never a mutating verb
        raise AssertionError(command)
    result = subprocess.run(command, capture_output=True, encoding="utf-8",
                            timeout=120, check=False)
    if result.returncode:
        detail = (result.stderr or "").strip().splitlines()
        raise SystemExit(f"board-audit: GET {endpoint} failed: "
                         f"{detail[0] if detail else 'gh api exited non-zero'}")
    try:
        return json.loads(result.stdout or "null")
    except ValueError as exc:
        raise SystemExit(f"board-audit: GET {endpoint} returned invalid JSON") from exc


def _gh_pages(endpoint: str) -> list:
    """Every page of one list endpoint, by page number (deterministic order)."""
    separator = "&" if "?" in endpoint else "?"
    rows: list = []
    page = 1
    while True:
        payload = _gh_get(f"{endpoint}{separator}per_page={PAGE_SIZE}&page={page}")
        if not isinstance(payload, list):
            raise SystemExit(f"board-audit: {endpoint} did not return a list")
        rows.extend(payload)
        if len(payload) < PAGE_SIZE:
            return rows
        page += 1


def discover_issues(repo: str, since: datetime) -> list[int]:
    """Every issue in ``repo`` updated at or after ``since``, ascending."""
    rows = _gh_pages(f"/repos/{repo}/issues?state=all&sort=created&direction=asc"
                     f"&since={since.strftime('%Y-%m-%dT%H:%M:%SZ')}")
    numbers = {row["number"] for row in rows if isinstance(row, dict) and "number" in row}
    return sorted(numbers)


def read_live(repo: str, issues: list[int], *, log) -> list[dict]:
    """Every comment on each declared board, stamped with its (repo, issue)."""
    comments: list[dict] = []
    for number in issues:
        rows = _gh_pages(f"/repos/{repo}/issues/{number}/comments")
        for row in rows:
            row.setdefault("_repo", repo)
            row.setdefault("_issue", number)
        comments.extend(rows)
        log(f"read {repo}#{number}: {len(rows)} comments")
    return comments


def read_snapshot(path: Path) -> list[dict]:
    """Comments from a captured ``gh api`` dump (one array, or pages of them).

    A comment carries its board in ``_repo``/``_issue`` or in the provider's own
    ``issue_url``; a comment naming neither is an error, never a guess.
    """
    text = path.read_text(encoding="utf-8")
    decoder = json.JSONDecoder()
    payload: list = []
    index = 0
    while index < len(text):
        while index < len(text) and text[index] in " \r\n\t":
            index += 1
        if index >= len(text):
            break
        chunk, index = decoder.raw_decode(text, index)
        payload.extend(chunk if isinstance(chunk, list) else [chunk])
    comments = []
    for row in payload:
        if not isinstance(row, dict):
            raise SystemExit(f"board-audit: {path} holds a non-object comment")
        repo, issue = row.get("_repo"), row.get("_issue")
        if repo is None or issue is None:
            match = re.match(r"https://api\.github\.com/repos/([\w.-]+/[\w.-]+)/issues/(\d+)",
                             row.get("issue_url") or "")
            if not match:
                raise SystemExit(
                    f"board-audit: snapshot comment {row.get('id')} names no repository/issue")
            repo, issue = match.group(1), int(match.group(2))
        comments.append({**row, "_repo": repo, "_issue": int(issue)})
    return comments


# --- the sample ------------------------------------------------------------

def analyse(comments: list[dict], *, since: datetime, until: datetime,
            repo: str, revision: str, source: str) -> dict:
    """The full deterministic report for one sample window."""
    in_window = []
    for row in comments:
        created = _provider_time(row.get("created_at"))
        if created is None or not (since <= created < until):
            continue
        in_window.append((row["_repo"], row["_issue"], int(row["id"]), created, row))
    in_window.sort(key=lambda item: (item[0], item[1], item[2]))

    # Sample digest over the provider bytes actually counted: two runs can be
    # compared byte-for-byte without trusting the counts alone.
    digest = hashlib.sha256()
    for owner, issue, comment_id, created, row in in_window:
        digest.update(f"{owner}#{issue}:{comment_id}\t{created.isoformat()}\t"
                      f"{hashlib.sha256((row.get('body') or '').encode('utf-8')).hexdigest()}\n"
                      .encode("utf-8"))

    bodies = [_norm_body(row.get("body") or "") for _, _, _, _, row in in_window]
    body_counts: dict[str, int] = {}
    for body in bodies:
        if body:
            body_counts[body] = body_counts.get(body, 0) + 1
    ids_on_boards: dict[str, set] = {}
    for _, issue, _, _, row in in_window:
        if (match := _MESSAGE_ID.search(row.get("body") or "")):
            ids_on_boards.setdefault(match.group(1), set()).add(issue)

    classes: dict[str, dict] = {name: {"count": 0, "bytes": 0} for name in CLASSES}
    states: dict[str, int] = {}
    asks_by_type: dict[str, int] = {}
    slots: dict[str, int] = {}
    settled_slots: set[str] = set()
    ack_ids: set[str] = set()
    gate_asks = 0
    raw = {"standalone_claim": 0, "copy_digest_correction": 0, "checkin_headers": 0,
           "checkin_state_ok": 0, "checkin_blocked_ge1": 0, "checkin_did_zero": 0,
           "checkin_next_valid": 0, "checkin_next_none": 0, "checkin_next_prose": 0,
           "checkin_canonical": 0, "beacon_posts": 0, "beacon_bytes": 0,
           "no_change_report": 0, "no_change_report_bytes": 0}
    unattributed = refs = prose_population = 0
    near_dupes = 0

    for index, (_, _, _, _, row) in enumerate(in_window):
        body = row.get("body") or ""
        size = len(body.encode("utf-8"))
        klass, facts = classify(body)

        duplicate = body_counts.get(bodies[index], 0) > 1
        message_id = facts.get("message_id")
        if message_id and len(ids_on_boards.get(message_id, ())) > 1:
            duplicate = True
        copied = duplicate or facts["correction_declared"]
        if copied:
            klass = "copy_correction"

        classes[klass]["count"] += 1
        classes[klass]["bytes"] += size

        if facts["is_claim"]:
            raw["standalone_claim"] += 1
        if copied:
            raw["copy_digest_correction"] += 1
        if klass == "beacon":
            raw["beacon_posts"] += 1
            raw["beacon_bytes"] += facts.get("beacon_bytes") or 0
        if klass == "ask" and facts.get("ask_type"):
            asks_by_type[facts["ask_type"]] = asks_by_type.get(facts["ask_type"], 0) + 1

        pulse = facts["checkin"]
        if pulse is not None:
            raw["checkin_headers"] += 1
            states[pulse["state"]] = states.get(pulse["state"], 0) + 1
            if pulse["state"] == "ok":
                raw["checkin_state_ok"] += 1
            if pulse["blocked"] >= 1:
                raw["checkin_blocked_ge1"] += 1
            if pulse["did"] == 0:
                raw["checkin_did_zero"] += 1
            if pulse["next"] is None:
                raw["checkin_next_none"] += 1
            elif _NEXT_VALID.match(pulse["next"]):
                raw["checkin_next_valid"] += 1
            else:
                raw["checkin_next_prose"] += 1
            slots[pulse["slot"]] = slots.get(pulse["slot"], 0) + 1
            ack_ids.update(pulse["ack"])
            # A slot is *settled* only under the delivered grammar (otto.packs.boards.checkin):
            # a line the relay's own parser would refuse settles nothing.
            if parse_checkin(body) is not None:
                raw["checkin_canonical"] += 1
                settled_slots.add(pulse["slot"])
            if pulse["did"] == 0 and pulse["blocked"] == 0 and not pulse["ack"]:
                raw["no_change_report"] += 1
                raw["no_change_report_bytes"] += size
        evidence = facts["evidence_lines"]
        gate_asks += sum(1 for key in ("gate", "ask") if evidence.get(key, "none") != "none")

        if not message_id:
            unattributed += 1
        if _REF.search(body):
            refs += 1
        if klass not in ("ask", "standalone_claim", "beacon") and pulse is None:
            prose_population += 1

    # Near (but not exact) duplicates: refused as copies, counted as unknown.
    buckets: dict[tuple, int] = {}
    for body in bodies:
        if body:
            key = (body[:60], len(body) // 50)
            buckets[key] = buckets.get(key, 0) + 1
    for body in bodies:
        if body and body_counts.get(body, 0) == 1 and buckets[(body[:60], len(body) // 50)] > 1:
            near_dupes += 1

    total = len(in_window)
    total_bytes = sum(len((row.get("body") or "").encode("utf-8"))
                      for _, _, _, _, row in in_window)
    no_loss = raw["standalone_claim"] + raw["no_change_report"] + raw["copy_digest_correction"]

    report = {
        "revision": revision,
        "repo": repo,
        "source": source,
        "window": {"since": since.strftime("%Y-%m-%dT%H:%M:%SZ"),
                   "until": until.strftime("%Y-%m-%dT%H:%M:%SZ")},
        "sample": {"comments": total, "bytes": total_bytes,
                   "digest_sha256": digest.hexdigest()},
        "coverage": sorted({(r[0], r[1]) for r in in_window}),
        "classes": {name: classes[name] for name in CLASSES},
        "measures": {
            "comments": total,
            "comments_bytes": total_bytes,
            "could_go_with_no_loss": no_loss,
            "standalone_claim": raw["standalone_claim"],
            "no_change_report": raw["no_change_report"],
            "no_change_report_bytes": raw["no_change_report_bytes"],
            "copy_digest_correction": raw["copy_digest_correction"],
            "beacon_posts": raw["beacon_posts"],
            "beacon_bytes": raw["beacon_bytes"],
            "untyped": classes["untyped"]["count"],
            "asks": classes["ask"]["count"],
            "asks_by_type": dict(sorted(asks_by_type.items())),
            "checkin_headers": raw["checkin_headers"],
            "checkin_states": dict(sorted(states.items())),
            "checkin_state_ok": raw["checkin_state_ok"],
            "checkin_blocked_ge1": raw["checkin_blocked_ge1"],
            "checkin_did_zero": raw["checkin_did_zero"],
            "checkin_next_valid": raw["checkin_next_valid"],
            "checkin_next_none": raw["checkin_next_none"],
            "checkin_next_prose": raw["checkin_next_prose"],
            "checkin_canonical": raw["checkin_canonical"],
            "scheduled_slots": len(slots),
            "slots_settled": len(settled_slots),
            "slots_unsettled": len(set(slots) - settled_slots),
            "declared_ack_ids": len(ack_ids),
            "structured_gate_or_ask_lines": gate_asks,
        },
        "unknown": {
            "provenance_unattributed": unattributed,
            "copy_candidates_unverified": near_dupes,
            "merge_state_unresolved": refs,
            "next_intent_prose": raw["checkin_next_prose"],
            "prose_ask_intent_unverifiable": prose_population,
        },
    }
    return report


# --- rendering -------------------------------------------------------------

def _deviation(measured: int, recorded: int, recorded_den: int | None,
               measured_den: int | None) -> str:
    if recorded_den is not None and measured_den is not None and recorded_den != measured_den:
        return f"denominator differs (recorded {recorded_den}, measured {measured_den})"
    delta = measured - recorded
    return "match" if delta == 0 else f"{delta:+d} vs §1"


def render_text(report: dict) -> str:
    lines: list[str] = []
    add = lines.append
    add("BC-0 board baseline — read-only audit")
    add(f"revision: {report['revision']}")
    add(f"window:   {report['window']['since']} .. {report['window']['until']} (UTC, half-open)")
    add(f"source:   {report['source']}")
    coverage = ", ".join(f"{r}#{i}" for r, i in report["coverage"]) or "(none)"
    add(f"coverage: {len(report['coverage'])} board(s): {coverage}")
    sample = report["sample"]
    add(f"sample:   {sample['comments']} comment(s), {sample['bytes']} B, "
        f"digest_sha256={sample['digest_sha256']}")
    add("reads:    GET only; no board, store, cursor or ledger is written")
    add("")
    add("CLASSES (exactly one per comment)")
    for name, entry in report["classes"].items():
        add(f"  {name:<20} {entry['count']:>6}  {entry['bytes']:>9} B")
    add(f"  {'total':<20} {report['measures']['comments']:>6}  "
        f"{report['measures']['comments_bytes']:>9} B")
    add("")
    add("§1 MEASURES (raw denominators)")
    m = report["measures"]
    rows = [
        ("could_go_with_no_loss", m["could_go_with_no_loss"], m["comments"]),
        ("standalone_claim", m["standalone_claim"], None),
        ("no_change_report", m["no_change_report"], None),
        ("copy_digest_correction", m["copy_digest_correction"], None),
        ("beacon_posts", m["beacon_posts"], None),
        ("beacon_bytes", m["beacon_bytes"], None),
        ("untyped", m["untyped"], m["comments"]),
        ("checkin_headers", m["checkin_headers"], None),
        ("checkin_state_ok", m["checkin_state_ok"], m["checkin_headers"]),
        ("checkin_valid_next", m["checkin_next_valid"], m["checkin_headers"]),
    ]
    add(f"  {'measure':<24} {'measured':>12} {'§1':>10}   deviation")
    for name, value, den in rows:
        recorded = S1_RECORDED[name]
        measured_text = f"{value}/{den}" if den is not None else str(value)
        recorded_text = (f"{recorded[0]}/{recorded[1]}" if recorded[1] is not None
                         else str(recorded[0]))
        add(f"  {name:<24} {measured_text:>12} {recorded_text:>10}   "
            f"{_deviation(value, recorded[0], recorded[1], den)}")
    add("")
    add("DERIVED (verifiable only)")
    add(f"  asks by INTERRUPT_TYPES type: {m['asks_by_type'] or '{}'}")
    add(f"  check-in states:              {m['checkin_states'] or '{}'}")
    add(f"  blocked>=1 / did=0:           {m['checkin_blocked_ge1']} / {m['checkin_did_zero']}")
    add(f"  next= valid/none/prose:       {m['checkin_next_valid']} / "
        f"{m['checkin_next_none']} / {m['checkin_next_prose']}")
    add(f"  lines the delivered grammar settles: {m['checkin_canonical']}")
    add(f"  distinct scheduled slots:     {m['scheduled_slots']} "
        f"(settled {m['slots_settled']} / unsettled {m['slots_unsettled']})")
    add(f"  distinct declared ack ids:    {m['declared_ack_ids']}")
    add(f"  structured gate/ask lines:    {m['structured_gate_or_ask_lines']}")
    add("")
    add("UNKNOWN PROVENANCE (own bucket — never inferred into a class)")
    for name, value in report["unknown"].items():
        add(f"  {name:<32} {value}")
    return "\n".join(lines) + "\n"


# --- CLI -------------------------------------------------------------------

def _parse_args(argv):
    parser = argparse.ArgumentParser(
        prog="board-audit.py",
        description="Reproducible, read-only 24-hour board baseline (BC-0).")
    parser.add_argument("--repo", default=DEFAULT_REPO,
                        help=f"declared board repository (default: {DEFAULT_REPO})")
    parser.add_argument("--issues", default="all",
                        help="declared coverage: 'all' (discover in the window), "
                             "or a comma-separated issue list")
    parser.add_argument("--issues-file", type=Path,
                        help="JSON file holding the declared issue list")
    parser.add_argument("--since", default=DEFAULT_SINCE,
                        help=f"window start, inclusive (default: {DEFAULT_SINCE})")
    parser.add_argument("--until", default=DEFAULT_UNTIL,
                        help=f"window end, exclusive (default: {DEFAULT_UNTIL})")
    parser.add_argument("--revision", default=DEFAULT_REVISION,
                        help=f"revision the sample is pinned to (default: {DEFAULT_REVISION})")
    parser.add_argument("--snapshot", type=Path,
                        help="read a captured gh dump instead of GitHub "
                             "(offline and byte-deterministic)")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--list-reads", action="store_true",
                        help="print the read plan (GET endpoints) and stop")
    parser.add_argument("--verbose", action="store_true",
                        help="log each board read to stderr")
    return parser.parse_args(argv)


def _resolve_issues(args, since: datetime) -> list[int]:
    if args.issues_file is not None:
        payload = json.loads(args.issues_file.read_text(encoding="utf-8"))
        return sorted(int(item) for item in payload)
    if args.issues != "all":
        return sorted(int(part) for part in args.issues.replace(" ", "").split(",") if part)
    return discover_issues(args.repo, since)


def main(argv=None) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    since, until = _utc(args.since), _utc(args.until)
    if until <= since:
        raise SystemExit("board-audit: --until must be later than --since")

    if args.list_reads:
        planned = ([f"GET /repos/{args.repo}/issues?state=all&sort=created&direction=asc"
                    f"&since={since.strftime('%Y-%m-%dT%H:%M:%SZ')}"
                    f"&per_page={PAGE_SIZE}&page=<n>  # only when --issues all"]
                   if args.issues == "all" and args.issues_file is None else [])
        for number in ([] if args.issues == "all" else
                       sorted(int(p) for p in args.issues.replace(" ", "").split(",") if p)):
            planned.append(f"GET /repos/{args.repo}/issues/{number}/comments"
                           f"?per_page={PAGE_SIZE}&page=<n>")
        for line in planned or ["(no plan: --issues all discovers boards at run time)"]:
            print(line)
        print("reads: GET only; no POST, PATCH, PUT or DELETE is ever issued")
        return 0

    log = (lambda text: print(f"[board-audit] {text}", file=sys.stderr)) \
        if args.verbose else (lambda text: None)

    if args.snapshot is not None:
        comments = read_snapshot(args.snapshot)
        source = f"snapshot {args.snapshot}"
    else:
        comments = read_live(args.repo, _resolve_issues(args, since), log=log)
        source = "live gh api --method GET (read-only)"

    report = analyse(comments, since=since, until=until, repo=args.repo,
                     revision=args.revision, source=source)
    if args.format == "json":
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(render_text(report), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
