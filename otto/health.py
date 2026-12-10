"""Board roster and health signals (HB-4).

Implements section 7 of ``evidence/hb-1.md``: who is where (roster), and six
health signals -- quiet sessions, unanswered asks, load, merges without an
accepting review, closed lines, and moved dependencies. Thresholds are
workspace settings.

Settings live under ``[boards.health]`` in the workspace declaration
(``otto.toml``). They are read with the raw declaration reader
(``otto.config.read_declaration``), the same seam ``otto/runs.py`` uses for
``[delivery]``, because the closed declaration validator does not yet admit
a ``boards.health`` table; adding that admission is a ``config.py`` change
outside this card. Every setting therefore also has an in-module default
below, used when the declaration carries no health table (as ``dev/otto.toml``
does not today). A ``--settings`` JSON file, when given, overrides the
declaration, which overrides the defaults; each finding names the source its
threshold came from.

Live board reads go through HB-2a's ``ConditionalBoardReader`` via
``read_board`` (one shared observation, conditional requests, so an unchanged
board costs no extra quota). HB-2a's observations carry no comment timestamp,
so live time-based signals report ``coverage: unknown`` for age rather than
inventing times; ``--fixture`` observations (JSON with ``observed_at``) carry
real timestamps and exercise the same signal logic exactly. Health is
read-only: a finding is not authority to act.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re

from .boards import BoardMessage, parse_message, read_board


class HealthError(ValueError):
    """A health setting, fixture or observation is malformed."""


# In-module defaults for every setting not declared in dev/otto.toml.
# Precedence: --settings JSON > [boards.health] in otto.toml > these defaults.
DEFAULT_SETTINGS = {
    "quiet_missed_slots": 2,
    "quiet_window_hours": 48,
    "slot_lateness_minutes": 10,
    "unanswered_ask_after_hours": 24,
    "ask_types": ["REQUEST"],
    "load_window_hours": 24,
    "load_max_total": 50,
    "load_max_per_actor": 20,
    "merge_types": ["MERGED"],
    "review_types": ["REVIEW", "DECISION"],
    "reviewer_roles": [],
    "close_required_fields": ["task", "head", "evidence"],
    "members": [],
    "expected_dependency_pins": {},
    "dependency_consumers": {},
}

_INT_SETTINGS = ("quiet_missed_slots", "quiet_window_hours",
                 "slot_lateness_minutes", "unanswered_ask_after_hours",
                 "load_window_hours", "load_max_total", "load_max_per_actor")
_LIST_SETTINGS = ("ask_types", "merge_types", "review_types",
                  "reviewer_roles", "close_required_fields")


def _parse_time(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        candidate = value[:-1] + "+00:00" if value.endswith(("Z", "z")) else value
        try:
            parsed = datetime.fromisoformat(candidate)
        except ValueError:
            raise HealthError(f"health timestamp must be ISO 8601: {value!r}") from None
    else:
        raise HealthError(f"health timestamp must be ISO 8601: {value!r}")
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _validate_member(raw, where):
    if not isinstance(raw, dict):
        raise HealthError(f"{where}: member must be a table")
    unknown = sorted(set(raw) - {"role", "session", "host", "binding_generation",
                                  "custody", "slots", "slot_lateness_minutes"})
    if unknown:
        raise HealthError(f"{where}: unknown member field(s): {', '.join(unknown)}")
    role, session = raw.get("role"), raw.get("session")
    if not isinstance(role, str) or not role.strip():
        raise HealthError(f"{where}: member needs a role")
    if session is not None and (not isinstance(session, str) or not session.strip()):
        raise HealthError(f"{where}: member session must be a nonempty string")
    host = raw.get("host")
    if host is not None and (not isinstance(host, str) or not host.strip()):
        raise HealthError(f"{where}: member host must be a nonempty string")
    custody = raw.get("custody", "unknown")
    if not isinstance(custody, str) or not custody.strip():
        raise HealthError(f"{where}: member custody must be a nonempty string")
    generation = raw.get("binding_generation", 1)
    if type(generation) is not int or generation < 1:
        raise HealthError(f"{where}: member binding_generation must be a positive integer")
    slots = raw.get("slots", [])
    if (not isinstance(slots, list)
            or any(type(s) is not int or not 0 <= s < 1440 for s in slots)):
        raise HealthError(f"{where}: member slots must be minutes in [0, 1440)")
    lateness = raw.get("slot_lateness_minutes")
    if lateness is not None and (type(lateness) is not int or lateness < 0):
        raise HealthError(f"{where}: member slot_lateness_minutes must be a nonnegative integer")
    return {"role": role.strip(), "session": session.strip() if session else None,
            "host": host.strip() if host else None,
            "binding_generation": generation, "custody": custody.strip(),
            "slots": sorted(set(slots)), "slot_lateness_minutes": lateness}


@dataclass(frozen=True)
class HealthSettings:
    values: dict = field(default_factory=lambda: dict(DEFAULT_SETTINGS))
    sources: dict = field(default_factory=dict)

    def get(self, name):
        return self.values[name]

    def source(self, name):
        return self.sources.get(name, "default (otto/health.py)")


def health_settings(mapping=None, *, source_label="boards.health"):
    """Normalise a settings mapping over the in-module defaults, strictly."""
    raw = dict(mapping or {})
    unknown = sorted(set(raw) - set(DEFAULT_SETTINGS))
    if unknown:
        raise HealthError(f"unknown health setting(s): {', '.join(unknown)}")
    values = {name: list(value) if isinstance(value, list) else
              dict(value) if isinstance(value, dict) else value
              for name, value in DEFAULT_SETTINGS.items()}
    sources = {}
    for name, value in raw.items():
        if value is None:
            continue
        if name in _INT_SETTINGS:
            if type(value) is not int or value < 0:
                raise HealthError(f"health setting {name} must be a nonnegative integer")
            if name in ("quiet_missed_slots", "quiet_window_hours", "load_window_hours") \
                    and value < 1:
                raise HealthError(f"health setting {name} must be at least 1")
        elif name in _LIST_SETTINGS:
            if (not isinstance(value, list)
                    or any(not isinstance(v, str) or not v.strip() for v in value)):
                raise HealthError(f"health setting {name} must be a list of nonempty strings")
            value = [v.strip() for v in value]
        elif name == "members":
            if not isinstance(value, list):
                raise HealthError("health setting members must be a list of tables")
            value = [_validate_member(item, f"members[{i}]")
                     for i, item in enumerate(value)]
            identities = [(m["role"], m["session"]) for m in value]
            if len(set(identities)) != len(identities):
                raise HealthError("health setting members: duplicate role/session member")
        elif name in ("expected_dependency_pins", "dependency_consumers"):
            if (not isinstance(value, dict)
                    or any(not isinstance(k, str) or not k.strip()
                           or not isinstance(v, str) or not v.strip()
                           for k, v in value.items())):
                raise HealthError(f"health setting {name} must map names to nonempty strings")
            value = {k.strip(): v.strip() for k, v in value.items()}
        values[name] = value
        sources[name] = source_label
    return HealthSettings(values=values, sources=sources)


def load_settings(root=None, *, settings_file=None):
    """Effective settings: --settings JSON > [boards.health] > defaults."""
    merged, label = {}, "boards.health"
    if root is not None:
        declaration_path = Path(root) / "otto.toml"
        if declaration_path.is_file():
            from .config import read_declaration
            declaration, _ = read_declaration(declaration_path)
            boards_table = declaration.get("boards", {})
            if not isinstance(boards_table, dict):
                raise HealthError("boards declaration must be a table")
            health_table = boards_table.get("health", {})
            if not isinstance(health_table, dict):
                raise HealthError("boards.health declaration must be a table")
            merged = dict(health_table)
    settings = health_settings(merged, source_label=label)
    if settings_file is not None:
        data = json.loads(Path(settings_file).read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise HealthError("health settings file must be a JSON object")
        override = health_settings(data, source_label="--settings file")
        merged_values = dict(settings.values)
        merged_sources = dict(settings.sources)
        for name in data:
            if data[name] is not None:
                merged_values[name] = override.values[name]
                merged_sources[name] = override.sources[name]
        settings = HealthSettings(values=merged_values, sources=merged_sources)
    return settings


def board_type_extensions(root):
    """Workspace board type extensions from the raw declaration."""
    if root is None:
        return {}
    declaration_path = Path(root) / "otto.toml"
    if not declaration_path.is_file():
        return {}
    from .config import read_declaration
    declaration, _ = read_declaration(declaration_path)
    boards_table = declaration.get("boards", {})
    types = boards_table.get("types", {}) if isinstance(boards_table, dict) else {}
    if not isinstance(types, dict) or any(
            not isinstance(k, str) or not isinstance(v, str) for k, v in types.items()):
        raise HealthError("boards.types declaration must map names to descriptions")
    return dict(types)


@dataclass(frozen=True)
class ObservedMessage:
    """One board comment as health sees it. ``observed_at`` is None for live
    HB-2a reads (which carry no timestamp); fixture observations supply it."""
    message: BoardMessage | None
    comment_id: int
    segment_issue: int
    author: str | None = None
    observed_at: datetime | None = None
    url: str | None = None
    body: str = ""

    @property
    def evidence(self):
        return self.url or f"issue {self.segment_issue} comment {self.comment_id}"


@dataclass(frozen=True)
class Finding:
    signal: str
    subject: str
    scope: str
    observed: str
    threshold: str
    config_source: str
    severity: str
    evidence: tuple
    coverage: str
    responsible_role: str
    next_action: str

    def to_dict(self):
        return {"signal": self.signal, "subject": self.subject, "scope": self.scope,
                "observed": self.observed, "threshold": self.threshold,
                "config_source": self.config_source, "severity": self.severity,
                "evidence": list(self.evidence), "coverage": self.coverage,
                "responsible_role": self.responsible_role,
                "next_action": self.next_action}


def _body_lines(body):
    """Exact ``key: value`` lines only; a mention inside prose is not a field."""
    fields = {}
    for line in (body or "").splitlines():
        key, sep, value = line.partition(":")
        if sep and value.strip() and re.fullmatch(r"[a-z][a-z0-9-]*", key.strip()):
            fields.setdefault(key.strip(), []).append(value.strip())
    return fields


def _ordered(observations):
    return sorted(observations, key=lambda o: (o.segment_issue, o.comment_id))


def _actor_of(observation):
    message = observation.message
    if message is None:
        return (None, None)
    return (message.from_role, message.from_session)


def _slot_occurrences(member, settings, now):
    """(scheduled_for, latest_expected_start) pairs in the quiet window."""
    lateness = member["slot_lateness_minutes"]
    if lateness is None:
        lateness = settings.get("slot_lateness_minutes")
    window_start = now - timedelta(hours=settings.get("quiet_window_hours"))
    occurrences = []
    day = window_start.date() - timedelta(days=1)
    while day <= now.date():
        for minute in member["slots"]:
            scheduled = datetime(day.year, day.month, day.day, tzinfo=timezone.utc) \
                + timedelta(minutes=minute)
            if window_start <= scheduled <= now:
                occurrences.append((scheduled, scheduled + timedelta(minutes=lateness)))
        day += timedelta(days=1)
    return sorted(occurrences)


def _quiet_findings(members, observations, settings, now):
    findings = []
    threshold = settings.get("quiet_missed_slots")
    for member in members:
        if not member["slots"]:
            continue
        tick_starts = [o.observed_at for o in observations
                       if _actor_of(o) == (member["role"], member["session"])
                       and o.observed_at is not None] \
            if member["session"] else \
            [o.observed_at for o in observations
             if o.message is not None and o.message.from_role == member["role"]
             and o.observed_at is not None]
        subject = member["role"] + (f"/{member['session']}" if member["session"] else "")
        occurrences = _slot_occurrences(member, settings, now)
        due = [(s, d) for s, d in occurrences if d <= now]
        # A tick serves its slot when it starts at or after the slot time and
        # before the next slot; a late tick still serves the slot it owns.
        missed = []
        for scheduled, deadline in due:
            later = [s for s, _d in occurrences if s > scheduled]
            following = later[0] if later else None
            served = any(tick >= scheduled and (following is None or tick < following)
                         for tick in tick_starts)
            if not served:
                missed.append((scheduled, deadline))
        unknown_time = any(o.message is not None
                           and o.message.from_role == member["role"]
                           and o.observed_at is None for o in observations)
        if unknown_time and not tick_starts:
            # Untimed live posts may be the missing ticks; never claim the
            # slots were conclusively missed from timing we do not have.
            findings.append(Finding(
                "quiet", subject, settings_run_scope(observations),
                "slot ticks cannot be timed from live board reads (no timestamps)",
                f"quiet_missed_slots={threshold}",
                settings.source("quiet_missed_slots"), "warning",
                tuple(o.evidence for o in observations
                      if o.message is not None and o.message.from_role == member["role"]),
                "unknown", member["role"],
                "supply timestamped tick evidence to judge quiet between live reads"))
        elif len(missed) >= threshold:
            findings.append(Finding(
                "quiet", subject, settings_run_scope(observations),
                f"missed {len(missed)} of {len(due)} due slot(s) in window; "
                f"last missed {missed[-1][0].isoformat()}",
                f"quiet_missed_slots={threshold}",
                settings.source("quiet_missed_slots"), "warning",
                tuple(o.evidence for o in observations
                      if o.message is not None and o.message.from_role == member["role"]),
                "complete", member["role"],
                "check the session host/schedule, then confirm its next tick"))
    return findings


def _next_slot(member, settings, now):
    """Next scheduled slot at or after now (deadline uses lateness)."""
    lateness = member["slot_lateness_minutes"]
    if lateness is None:
        lateness = settings.get("slot_lateness_minutes")
    day = now.date()
    for _ in range(370):
        for minute in member["slots"]:
            scheduled = datetime(day.year, day.month, day.day, tzinfo=timezone.utc) \
                + timedelta(minutes=minute)
            if scheduled >= now:
                return scheduled + timedelta(minutes=lateness)
        day += timedelta(days=1)
    return None


def settings_run_scope(observations):
    runs = {o.message.run for o in observations if o.message is not None}
    return ",".join(sorted(runs)) or "unknown run"


def _superseded_by(observations, ask):
    for other in _ordered(observations):
        if other.message is None or other.comment_id <= ask.comment_id:
            continue
        if (other.message.from_role, other.message.from_session) != \
                (ask.message.from_role, ask.message.from_session):
            continue
        if ask.message.message_id in _body_lines(other.message.body).get("supersedes", []):
            return other
    return None


def _answered_by(observations, ask):
    answerer = (ask.message.to_role, ask.message.to_session)
    for other in _ordered(observations):
        if other.message is None or other.comment_id <= ask.comment_id:
            continue
        if other.message.reply_to != ask.message.message_id:
            continue
        if answerer[1] is not None and \
                (other.message.from_role, other.message.from_session) != answerer:
            continue
        if other.message.from_role != ask.message.to_role:
            continue
        return other
    return None


def _ask_findings(observations, settings, now):
    findings = []
    ask_types = set(settings.get("ask_types"))
    threshold_hours = settings.get("unanswered_ask_after_hours")
    threshold = f"unanswered_ask_after_hours={threshold_hours}"
    for ask in _ordered(observations):
        message = ask.message
        if message is None or message.message_type not in ask_types:
            continue
        if _superseded_by(observations, ask) is not None:
            continue
        if _answered_by(observations, ask) is not None:
            continue
        if ask.observed_at is None:
            coverage = "unknown"
            observed = f"ask {message.message_id} has no timing evidence"
        else:
            age_hours = (now - ask.observed_at).total_seconds() / 3600
            if age_hours < threshold_hours:
                continue
            coverage = "complete"
            observed = f"ask {message.message_id} unanswered for {age_hours:.1f}h"
        findings.append(Finding(
            "unanswered-ask", message.message_id,
            f"{message.from_role} -> {message.to_role}",
            observed, threshold, settings.source("unanswered_ask_after_hours"),
            "warning", (ask.evidence,), coverage, message.to_role,
            f"{message.to_role} answers {message.message_id} (reply_to it), "
            "or the asker supersedes it explicitly"))
    return findings


def _load_findings(observations, settings, now):
    findings = []
    window = timedelta(hours=settings.get("load_window_hours"))
    start = now - window
    timed = [o for o in observations if o.observed_at is not None and o.observed_at >= start]
    untimed = [o for o in observations if o.observed_at is None]
    total_max = settings.get("load_max_total")
    per_actor_max = settings.get("load_max_per_actor")
    coverage = "partial" if untimed else "complete"
    if len(timed) > total_max:
        findings.append(Finding(
            "load", "board", settings_run_scope(observations),
            f"{len(timed)} message(s) in last {settings.get('load_window_hours')}h "
            f"({len(untimed)} untimed excluded)",
            f"load_max_total={total_max}", settings.source("load_max_total"),
            "warning", tuple(o.evidence for o in timed[:5]), coverage,
            "manager", "shed or batch load, or raise load_max_total in settings"))
    by_actor = {}
    for item in timed:
        if item.message is not None:
            by_actor[item.message.from_role] = by_actor.get(item.message.from_role, 0) + 1
    for actor, count in sorted(by_actor.items()):
        if count > per_actor_max:
            findings.append(Finding(
                "load", actor, settings_run_scope(observations),
                f"{count} message(s) in last {settings.get('load_window_hours')}h",
                f"load_max_per_actor={per_actor_max}",
                settings.source("load_max_per_actor"), "warning",
                tuple(o.evidence for o in timed
                      if o.message is not None and o.message.from_role == actor)[:5],
                coverage, actor,
                "reduce posting rate, or raise load_max_per_actor in settings"))
    return findings


def _accepting_review(observations, merge, settings):
    """A review discharges a merge only with exact task/head/verdict lines
    from an authorised reviewer role. Prose containing ACCEPT is not enough."""
    merge_fields = _body_lines(merge.message.body)
    task = merge_fields.get("task", [None])[0]
    head = merge_fields.get("head", [None])[0]
    reviewers = set(settings.get("reviewer_roles"))
    for other in _ordered(observations):
        message = other.message
        if message is None or message.message_type not in settings.get("review_types"):
            continue
        if (other.segment_issue, other.comment_id) <= \
                (merge.segment_issue, merge.comment_id):
            continue
        fields = _body_lines(message.body)
        if fields.get("verdict", [None])[0] != "ACCEPT":
            continue
        if task is not None and fields.get("task", [None])[0] != task:
            continue
        if head is not None and fields.get("head", [None])[0] != head:
            continue
        if reviewers and message.from_role not in reviewers:
            continue
        if message.from_role == merge.message.from_role:
            continue
        return other
    return None


def _merge_findings(observations, settings):
    findings = []
    merge_types = set(settings.get("merge_types"))
    required = settings.get("close_required_fields")
    for merge in _ordered(observations):
        message = merge.message
        if message is None or message.message_type not in merge_types:
            continue
        fields = _body_lines(message.body)
        missing = [name for name in required if name not in fields]
        if missing:
            findings.append(Finding(
                "closed-line", message.message_id,
                f"task {fields.get('task', ['unknown'])[0]}",
                f"close post is missing required field(s): {', '.join(missing)}",
                f"close_required_fields={','.join(required)}",
                settings.source("close_required_fields"), "warning",
                (merge.evidence,), "complete", message.from_role,
                "post a corrected close naming every required field; "
                "health never rewrites the record"))
        if _accepting_review(observations, merge, settings) is None:
            findings.append(Finding(
                "merge-without-review", message.message_id,
                f"task {fields.get('task', ['unknown'])[0]}",
                "no accepting review with exact task/head/verdict lines "
                "from an authorised reviewer",
                "review_types=" + ",".join(settings.get("review_types")),
                settings.source("review_types"), "warning",
                (merge.evidence,), "complete", message.from_role,
                "obtain an accepting review naming the same task and head, "
                "or record why acceptance is not required"))
    return findings


def _moved_dependency_findings(observations, settings):
    findings = []
    expected = settings.get("expected_dependency_pins")
    consumers = settings.get("dependency_consumers")
    if not expected:
        return findings
    for item in _ordered(observations):
        if item.message is None:
            continue
        for pin in _body_lines(item.message.body).get("dependency-pin", []):
            name, sep, observed_pin = pin.partition("=")
            name, observed_pin = name.strip(), observed_pin.strip()
            if not sep or name not in expected:
                continue
            if observed_pin == expected[name]:
                continue
            consumer = consumers.get(name, "unknown consumer")
            findings.append(Finding(
                "moved-dependency", name,
                f"consumer {consumer}",
                f"board pins {name}={observed_pin}; settings expect {expected[name]}",
                f"expected_dependency_pins[{name}]={expected[name]}",
                settings.source("expected_dependency_pins"), "warning",
                (item.evidence,), "complete", consumer,
                f"{consumer} re-checks against {name}={observed_pin} "
                "before building on it"))
    return findings


def build_roster(members, observations, settings, now):
    """Who runs where: declared members joined to exact board activity.

    Actors seen on the board but not declared are listed with host
    ``unknown``; nothing is inferred from a session-shaped string. A declared
    member with no activity stays visible."""
    entries = {}
    for member in members:
        key = (member["role"], member["session"])
        subject = member["role"] + (f"/{member['session']}" if member["session"] else "")
        entries[key] = {"role": member["role"], "session": member["session"],
                        "subject": subject,
                        "host": member["host"] or "unknown",
                        "binding_generation": member["binding_generation"],
                        "declared": True, "slots": list(member["slots"]),
                        "last_post_at": None, "last_comment_id": None,
                        "last_tick_at": None, "next_expected_tick": None,
                        "waiting_on": [], "evidence": []}
    for item in _ordered(observations):
        message = item.message
        if message is None:
            continue
        key = (message.from_role, message.from_session)
        entry = entries.get(key)
        if entry is None:
            entry = {"role": message.from_role, "session": message.from_session,
                     "subject": message.from_role +
                     (f"/{message.from_session}" if message.from_session else ""),
                     "host": "unknown", "binding_generation": None,
                     "declared": False, "slots": [],
                     "last_post_at": None, "last_comment_id": None,
                     "last_tick_at": None, "next_expected_tick": None,
                     "waiting_on": [], "evidence": []}
            entries[key] = entry
        entry["last_comment_id"] = item.comment_id
        if item.observed_at is not None and (entry["last_post_at"] is None
                or item.observed_at >= _parse_time(entry["last_post_at"])):
            entry["last_post_at"] = item.observed_at.isoformat()
            entry["last_tick_at"] = item.observed_at.isoformat()
        entry["evidence"].append(item.evidence)
        if message.message_type in settings.get("ask_types"):
            target = entries.get((message.to_role, message.to_session))
            if target is not None and _answered_by(observations, item) is None \
                    and _superseded_by(observations, item) is None:
                target["waiting_on"].append(message.message_id)
    for entry in entries.values():
        member = next((m for m in members
                       if (m["role"], m["session"]) == (entry["role"], entry["session"])),
                      None)
        if member is not None and member["slots"]:
            upcoming = _next_slot(member, settings, now)
            entry["next_expected_tick"] = upcoming.isoformat() if upcoming else None
    return [entries[key] for key in sorted(entries, key=lambda k: (k[0], k[1] or ""))]


def board_health(observations, settings, *, now=None):
    """Roster plus findings for one normalised board observation."""
    now = _parse_time(now) if now is not None else datetime.now(timezone.utc)
    observations = list(observations)
    members = settings.get("members")
    findings = []
    findings.extend(_quiet_findings(members, observations, settings, now))
    findings.extend(_ask_findings(observations, settings, now))
    findings.extend(_load_findings(observations, settings, now))
    findings.extend(_merge_findings(observations, settings))
    findings.extend(_moved_dependency_findings(observations, settings))
    findings.sort(key=lambda f: (f.signal, f.subject))
    signals = ("quiet", "unanswered-ask", "load", "merge-without-review",
               "closed-line", "moved-dependency")
    return {"schema": 1, "observed_at": now.isoformat(),
            "settings": {name: {"value": settings.get(name), "source": settings.source(name)}
                         for name in sorted(settings.values)},
            "scope": settings_run_scope(observations),
            "coverage": "complete" if all(o.observed_at is not None for o in observations)
                        else "partial",
            "signals": {name: sum(1 for f in findings if f.signal == name)
                        for name in signals},
            "roster": build_roster(members, observations, settings, now),
            "findings": [finding.to_dict() for finding in findings]}


def collect_from_board(reader, *, repository, root_issue, run, logical_board=None,
                       extra_types=None, trusted_authors=None):
    """One HB-2a read shared by every signal; unchanged boards hit its cache.

    HB-2a observations carry no timestamp, so ``observed_at`` stays None and
    time-based findings report unknown coverage instead of guessing."""
    result = read_board(reader, repository=repository, root_issue=root_issue,
                        run=run, logical_board=logical_board,
                        recipient_role="all",
                        extra_types=extra_types,
                        trusted_authors=trusted_authors)
    observations = [ObservedMessage(message=m.message, comment_id=m.comment_id,
                                    segment_issue=m.segment_issue, author=m.author,
                                    observed_at=None, url=m.url, body=m.body)
                    for m in result.messages]
    return observations, result.cache_stats


def load_fixture(path, *, extra_types=None):
    """Timestamped fixture board: a JSON list of comment observations."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise HealthError("fixture board must be a JSON list of observations")
    observations = []
    for index, item in enumerate(data):
        if not isinstance(item, dict) or "message" not in item:
            raise HealthError(f"fixture observation {index} needs a message text")
        try:
            message = parse_message(item["message"], extra_types=extra_types)
        except Exception as exc:
            raise HealthError(f"fixture observation {index} does not parse: {exc}") from exc
        observations.append(ObservedMessage(
            message=message,
            comment_id=int(item.get("comment_id", index + 1)),
            segment_issue=int(item.get("segment_issue", 1)),
            author=item.get("author"),
            observed_at=_parse_time(item.get("observed_at")),
            url=item.get("url"), body=message.body))
    return observations


def render_report(report):
    lines = [f"board health ({report['scope']}): {len(report['findings'])} finding(s); "
             f"coverage: {report['coverage']}; observed at {report['observed_at']}"]
    lines.append("roster (who runs where):")
    if not report["roster"]:
        lines.append("- none declared or observed")
    for entry in report["roster"]:
        lines.append(
            f"- {entry['subject']} host={entry['host']} "
            f"binding={entry['binding_generation'] or 'unknown'} "
            f"last_post={entry['last_post_at'] or entry['last_comment_id'] or 'never'} "
            f"next_tick={entry['next_expected_tick'] or 'unknown'} "
            f"waiting_on={','.join(entry['waiting_on']) or '-'}")
    lines.append("findings:")
    if not report["findings"]:
        lines.append("- none")
    for finding in report["findings"]:
        lines.append(
            f"- [{finding['signal']}] {finding['subject']}: {finding['observed']} "
            f"(threshold {finding['threshold']} from {finding['config_source']}; "
            f"coverage {finding['coverage']}); next: {finding['next_action']}")
    return "\n".join(lines) + "\n"


def add_arguments(parser):
    parser.add_argument("--repo", help="owner/name (live board mode)")
    parser.add_argument("--issue", type=int, help="root board issue number")
    parser.add_argument("--run", help="expected run in the board envelope")
    parser.add_argument("--board", help="logical board id, when the chain declares one")
    parser.add_argument("--cache-dir", type=Path,
                        help="conditional-request cache directory (live mode)")
    parser.add_argument("--trusted-author", action="append",
                        help="allowlisted GitHub login; repeat as needed")
    parser.add_argument("--fixture", type=Path,
                        help="JSON fixture board with observed_at times (offline mode)")
    parser.add_argument("--settings", type=Path,
                        help="JSON health settings overriding otto.toml and defaults")
    parser.add_argument("--now", help="ISO 8601 evaluation time (default: now, UTC)")
    parser.add_argument("--json", action="store_true")


def run_health_command(args):
    settings = load_settings(args.root, settings_file=args.settings)
    extra_types = board_type_extensions(args.root)
    cache_stats = None
    if getattr(args, "fixture", None) is not None:
        observations = load_fixture(args.fixture, extra_types=extra_types)
    else:
        if not (args.repo and args.issue and args.run):
            raise HealthError(
                "board health needs --repo/--issue/--run, or --fixture for offline mode")
        from .boards import default_board_reader
        reader = default_board_reader(cache_dir=args.cache_dir)
        observations, cache_stats = collect_from_board(
            reader, repository=args.repo, root_issue=args.issue, run=args.run,
            logical_board=args.board, extra_types=extra_types,
            trusted_authors=args.trusted_author)
    report = board_health(observations, settings, now=args.now)
    if cache_stats is not None:
        report["cache"] = cache_stats
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(render_report(report), end="")
        if cache_stats is not None:
            print(f"cache: requests={cache_stats['requests']} "
                  f"hits={cache_stats['cache_hits']} misses={cache_stats['cache_misses']}")
    return 1 if report["findings"] else 0


