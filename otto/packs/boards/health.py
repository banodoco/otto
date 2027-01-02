"""Board roster and health signals (HB-4).

Implements section 7 of ``evidence/hb-1.md``: who is where (roster), and six
health signals -- quiet sessions, unanswered asks, load, merges without an
accepting review, closed lines, and moved dependencies. Thresholds are
workspace settings.

Settings come from this module's defaults, overridden by an explicit
``--settings`` JSON file (the only supported override path). The workspace
declaration schema has no health table, and no settings are read from the
declaration. Each finding names the source its threshold came from.
A review exemption needs both a non-review entry in ``review_workflows``
and an independent task-to-workflow binding in ``task_workflows``; an
assigned review cannot be waived by changing the merge body.

Live board reads go through HB-2a's ``ConditionalBoardReader`` via
``read_board`` (one shared observation, conditional requests, so an unchanged
board costs no extra quota). HB-2a's ``classification``/``reason`` verdicts
are preserved on every observation. Messages HB-2a classifies as inadmissible
for this run (wrong run, untrusted author, malformed, unknown type) are kept
only as diagnostics and never contribute to the roster or any signal;
same-run messages addressed to other participants remain eligible evidence.
HB-2a's observations carry no comment timestamp, so live time-based signals
report unknown/unevaluable coverage rather than inventing times; untimed
load observations are unevaluable, never healthy. ``--fixture`` observations
(JSON with ``observed_at``) carry real timestamps and exercise the same
signal logic exactly.

Only explicit scheduled-tick evidence (a dedicated TICK receipt or an
explicit tick start in the body or fixture metadata) serves a declared slot;
ordinary STATUS/board activity, controller heartbeat and target activity do
is reported with unknown coverage, never as conclusively quiet. The applicable
slot lateness bound, in precedence order, is the member's own
``slot_lateness_minutes``, then an explicitly configured global one, then (glaring
blockages B) **2× the member's declared cadence**, so a scheduled member is
judged rather than left unknown -- there is no second quiet-slot formula. Native
comments count toward load; each admitted logical (run, message ID) contributes
at most one event to obligation, review and tick semantics, keyed by the
reader's exact native payload digest. Opaque slot IDs are bound only by
explicit scheduled-for evidence within the same run and actor binding;
unresolved or conflicting slot identities cannot serve a slot. Tick evidence
is scoped to the current declared binding generation/ID and schedule version.
Legacy generation-one bindings without an ID or version accept unscoped tick
receipts; later generations and explicit identities require matching evidence.
An exact declared binding ID identifies its generation unless a reported
generation contradicts it. A declared schedule version must match exactly.
Historical expected slots require a member's explicit schedule_applicable_from
(ISO 8601 with UTC offset): the earliest instant at which the declared binding, schedule/version,
UTC slot table and applicable lateness bound jointly took effect. That bound is
pinned to occurrences within this declared scope; a change to any of these facts
requires a new applicability start. Previous scopes are not evaluated using the
current declaration. Historical slot-ID use still constrains the interpretation
of receipts without an explicit occurrence; it never serves a current slot.
Without applicability evidence quiet coverage is unknown, even for
a supported generation-one binding. The roster retains the applicability start.
The verified board continuation position, not the native issue number, orders
all logical events. Offline fixture arrays declare segment order by first
appearance, or explicitly via segment_position. Health evaluates one run at
a time: a valid explicit --run selects it, otherwise exactly one eligible run
must be inferable at the evaluation time. Explicit run identities use the
shared board envelope contract. Mixed-run or unscoped silent fixtures
require --run before any health report can be produced.

Exit semantics: the command exits 1 when any finding is reported, including
unknown coverage for an applicable configured signal or unevaluable load.
It exits 0 when there are no findings; without dependency expectations and
a canonical source, dependency coverage may still be unevaluable. Per-signal state (``signal_coverage`` in JSON, and the
coverage-by-signal line in text output) distinguishes ``measured-healthy``,
``measured-unhealthy`` and ``unevaluable``. Findings are produced only by the
declared ``checks`` contract -- the registry :func:`health_checks`, evaluated
through ``otto.checks.evaluate`` -- so health is a pure projection over board
state rather than a second engine, and it keeps no durable state of its own.
Health is read-only: a finding is not authority to act.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
from types import MappingProxyType

from ... import checks
from .boards import (ACTIONABLE, BoardFormatError, BoardMessage, DEFAULT_BOARD_TYPES,
                     FILTERED_BROADCAST,
                     FILTERED_MALFORMED, FILTERED_UNBOUND_SESSION,
                     FILTERED_UNKNOWN_TYPE, FILTERED_UNTRUSTED_AUTHOR,
                     FILTERED_WRONG_RECIPIENT, FILTERED_WRONG_RUN,
                     INFORMATIONAL, _payload_digest, _validate_header_value,
                     parse_message, read_board)

from ...outcomes import Refused


class HealthError(Refused):
    """A health setting, fixture or observation is malformed (P1-0b channel)."""

    def __init__(self, message: str):
        super().__init__("health-invalid", str(message))


def _validate_run_scope(run):
    """Apply the shared board envelope identity contract without normalization."""
    try:
        _validate_header_value("run", run)
    except BoardFormatError as exc:
        raise HealthError(f"board health --run: {exc}") from exc


def _frozen(value):
    """A recursively immutable copy, so a module constant cannot be mutated."""
    if isinstance(value, dict):
        return MappingProxyType({key: _frozen(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(_frozen(item) for item in value)
    return value


# In-module defaults. Precedence: --settings JSON > these defaults. The
# workspace declaration carries no health settings (see module docstring).
# Frozen: the constant is shared module state, so it must not be mutable.
DEFAULT_SETTINGS = _frozen({
    "quiet_missed_slots": 2,
    "quiet_window_hours": 48,
    "slot_lateness_minutes": None,  # None = derive 2× each member's declared cadence
    "unanswered_ask_after_hours": 24,
    "ask_types": ["REQUEST"],
    "answer_types": ["DECISION", "DONE", "ANSWER", "RULING", "NACK"],
    "supersession_types": ["REQUEST", "DECISION", "DONE", "ANSWER", "RULING"],
    "tick_types": ["TICK"],
    "load_window_hours": 24,
    "load_max_total": 50,
    "load_max_per_actor": 20,
    "merge_types": ["MERGED"],
    "review_types": ["REVIEW", "DECISION"],
    "reviewer_roles": [],
    "review_workflows": {},
    "task_workflows": {},  # independently declared task -> workflow
    "review_assignments": [],
    "close_required_fields": ["task", "head", "evidence"],
    "members": [],
    "expected_dependency_pins": {},
    "expected_dependency_releases": {},
    "expected_dependency_states": {},
    "dependency_consumers": {},
})

_INT_SETTINGS = ("quiet_missed_slots", "quiet_window_hours",
                 "slot_lateness_minutes", "unanswered_ask_after_hours",
                 "load_window_hours", "load_max_total", "load_max_per_actor")
_LIST_SETTINGS = ("ask_types", "answer_types", "supersession_types",
                  "tick_types", "merge_types", "review_types",
                  "reviewer_roles", "close_required_fields")

# HB-2a classifications that make a parsed message eligible health evidence
# for the whole board. Wrong-recipient, broadcast and unbound-session are
# recipient-relative wake verdicts: the same-run message is legitimate
# evidence for other participants. Wrong-run, untrusted-author, malformed
# and unknown-type verdicts are run/authority boundaries and are not.
_ELIGIBLE_CLASSIFICATIONS = frozenset({
    ACTIONABLE, INFORMATIONAL, FILTERED_WRONG_RECIPIENT,
    FILTERED_BROADCAST, FILTERED_UNBOUND_SESSION})
FIXTURE_CLASSIFICATION = "fixture"

# Declared custody values that mean the binding no longer holds an actor.
RETIRED_CUSTODY = frozenset({"retired", "released", "inactive", "ended",
                             "superseded"})

SCHEDULER_COVERAGES = ("supported", "unknown", "unsupported")
_NON_TICK_TYPES = frozenset(DEFAULT_BOARD_TYPES) | {"ACK"}


def _parse_time(value, *, require_offset=False):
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
    if not parsed.tzinfo or parsed.utcoffset() is None:
        if require_offset:
            raise HealthError("timestamp must identify an exact instant with a UTC offset")
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _identity_token(value):
    if not isinstance(value, str) or not re.fullmatch(r"\S+", value):
        raise HealthError("identity must be a nonempty token")
    return value


def _binding_generation(value):
    if isinstance(value, str) and re.fullmatch(r"[1-9][0-9]*", value):
        value = int(value)
    if type(value) is not int or value < 1:
        raise HealthError("binding generation must be a positive integer")
    return value


def _validate_member(raw, where):
    if not isinstance(raw, dict):
        raise HealthError(f"{where}: member must be a table")
    unknown = sorted(set(raw) - {"role", "session", "host", "binding_generation",
                                  "custody", "slots", "slot_lateness_minutes",
                                  "scheduler_coverage", "binding_id", "schedule_version",
                                  "schedule_applicable_from"})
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
    identities = {}
    for name in ("binding_id", "schedule_version"):
        value = raw.get(name)
        try:
            identities[name] = _identity_token(value) if value is not None else None
        except HealthError as exc:
            raise HealthError(f"{where}: {name}: {exc}") from None
    slots = raw.get("slots", [])
    if (not isinstance(slots, list)
            or any(type(s) is not int or not 0 <= s < 1440 for s in slots)):
        raise HealthError(f"{where}: member slots must be minutes in [0, 1440)")
    lateness = raw.get("slot_lateness_minutes")
    if lateness is not None and (type(lateness) is not int or lateness < 0):
        raise HealthError(f"{where}: member slot_lateness_minutes must be a nonnegative integer")
    # This is the start of the joint binding/schedule/deadline scope, not
    # merely the first observed post or a guessed activation date. Keep the
    # normalized string in settings so JSON output is lossless and reusable.
    try:
        applicable_from = _parse_time(raw.get("schedule_applicable_from"),
                                      require_offset=True)
    except HealthError as exc:
        raise HealthError(f"{where}: schedule_applicable_from: {exc}") from None
    # Scheduler capability is UNKNOWN unless explicitly declared known:
    # declared slots alone never produce a measured quiet verdict.
    coverage = raw.get("scheduler_coverage", "unknown")
    if coverage not in SCHEDULER_COVERAGES:
        raise HealthError(f"{where}: member scheduler_coverage must be one of "
                          f"{', '.join(SCHEDULER_COVERAGES)}")
    return {"role": role.strip(), "session": session.strip() if session else None,
            "host": host.strip() if host else None,
            "binding_generation": generation, "custody": custody.strip(),
            "slots": sorted(set(slots)), "slot_lateness_minutes": lateness,
            "scheduler_coverage": coverage, **identities,
            "schedule_applicable_from": (applicable_from.isoformat()
                                         if applicable_from is not None else None)}


def _validate_review_assignment(raw, where):
    """One declared reviewer assignment: who must review which task (and,
    when declared, which head, round and workflow). An acceptance counts
    only when it comes from the reviewer this assignment names."""
    if not isinstance(raw, dict):
        raise HealthError(f"{where}: review assignment must be a table")
    unknown = sorted(set(raw) - {"task", "head", "reviewer_role",
                                  "reviewer_session", "round", "workflow"})
    if unknown:
        raise HealthError(
            f"{where}: unknown review assignment field(s): {', '.join(unknown)}")
    cleaned = {}
    for name in ("task", "reviewer_role"):
        value = raw.get(name)
        if not isinstance(value, str) or not value.strip():
            raise HealthError(f"{where}: review assignment needs a {name}")
        cleaned[name] = value.strip()
    for name in ("head", "reviewer_session", "round", "workflow"):
        value = raw.get(name)
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise HealthError(
                f"{where}: review assignment {name} must be a nonempty string")
        cleaned[name] = value.strip() if value else None
    return cleaned


@dataclass(frozen=True)
class HealthSettings:
    values: dict = field(default_factory=lambda: dict(DEFAULT_SETTINGS))
    sources: dict = field(default_factory=dict)

    def get(self, name):
        return self.values[name]

    def source(self, name):
        return self.sources.get(name, "default (otto/health.py)")


def health_settings(mapping=None, *, source_label="health settings"):
    """Normalise a settings mapping over the in-module defaults, strictly."""
    raw = dict(mapping or {})
    unknown = sorted(set(raw) - set(DEFAULT_SETTINGS))
    if unknown:
        raise HealthError(f"unknown health setting(s): {', '.join(unknown)}")
    values = {name: list(value) if isinstance(value, (list, tuple)) else
              dict(value) if isinstance(value, Mapping) else value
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
            if name in ("answer_types", "supersession_types") \
                    and "STATUS" in value:
                raise HealthError(
                    f"health setting {name} must not include STATUS: "
                    "progress is not resolution")
            if name == "tick_types" and _NON_TICK_TYPES.intersection(value):
                raise HealthError(
                    "health setting tick_types must not include ordinary board "
                    "types: " + ", ".join(sorted(_NON_TICK_TYPES.intersection(value))))
        elif name == "review_workflows":
            if (not isinstance(value, dict)
                    or any(not isinstance(k, str) or not k.strip()
                           or v not in ("required", "not-required")
                           for k, v in value.items())):
                raise HealthError(
                    "health setting review_workflows must map workflow names "
                    "to 'required' or 'not-required'")
            value = {k.strip(): v for k, v in value.items()}
        elif name == "task_workflows":
            if (not isinstance(value, dict)
                    or any(not isinstance(k, str) or not k.strip()
                           or not isinstance(v, str) or not v.strip()
                           for k, v in value.items())):
                raise HealthError(
                    "health setting task_workflows must map task IDs to workflow names")
            value = {k.strip(): v.strip() for k, v in value.items()}
        elif name == "review_assignments":
            if not isinstance(value, list):
                raise HealthError(
                    "health setting review_assignments must be a list of tables")
            value = [_validate_review_assignment(item, f"review_assignments[{i}]")
                     for i, item in enumerate(value)]
            identities = [tuple(sorted(a.items())) for a in value]
            if len(set(identities)) != len(identities):
                raise HealthError(
                    "health setting review_assignments: duplicate assignment")
        elif name == "members":
            if not isinstance(value, list):
                raise HealthError("health setting members must be a list of tables")
            value = [_validate_member(item, f"members[{i}]")
                     for i, item in enumerate(value)]
            identities = [(m["role"], m["session"]) for m in value]
            if len(set(identities)) != len(identities):
                raise HealthError("health setting members: duplicate role/session member")
        elif name in ("expected_dependency_pins", "expected_dependency_releases",
                      "expected_dependency_states", "dependency_consumers"):
            if (not isinstance(value, dict)
                    or any(not isinstance(k, str) or not k.strip()
                           or not isinstance(v, str) or not v.strip()
                           for k, v in value.items())):
                raise HealthError(f"health setting {name} must map names to nonempty strings")
            value = {k.strip(): v.strip() for k, v in value.items()}
        values[name] = value
        sources[name] = source_label
    undeclared = set(values["task_workflows"].values()) - set(values["review_workflows"])
    if undeclared:
        raise HealthError("task_workflows names undeclared review_workflows: "
                          + ", ".join(sorted(undeclared)))
    return HealthSettings(values=values, sources=sources)


def load_settings(root=None, *, settings_file=None):
    """Effective settings: --settings JSON > in-module defaults.

    ``root`` is accepted for call-site symmetry but no health setting is
    read from the workspace declaration: the declaration schema admits no
    health table, so health defaults live here and the explicit
    ``--settings`` file is the only override path. (Workspace declared
    board *types* under ``[boards.types]`` remain supported and are read
    by ``board_type_extensions``.)
    """
    settings = health_settings()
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
    from ...config import read_declaration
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
    HB-2a reads (which carry no timestamp); fixture observations supply it.

    ``classification``/``reason`` preserve HB-2a's verdict (``fixture`` for
    curated fixture observations). Only eligible classifications contribute
    to health conclusions; inadmissible observations are diagnostics only.
    ``tick_started_at``/``scheduled_for`` are explicit scheduled-tick
    metadata when a fixture or body line supplies them."""
    message: BoardMessage | None
    comment_id: int
    segment_issue: int
    author: str | None = None
    observed_at: datetime | None = None
    url: str | None = None
    body: str = ""
    classification: str = FIXTURE_CLASSIFICATION
    reason: str = ""
    tick_started_at: datetime | None = None
    scheduled_for: datetime | None = None
    tick_metadata_invalid: bool = False
    payload_digest: str | None = None
    slot_id: str | None = None
    binding_id: str | None = None
    binding_generation: int | None = None
    schedule_version: str | None = None
    segment_position: int | None = None
    binding_metadata_invalid: bool = False

    @property
    def evidence(self):
        return self.url or f"issue {self.segment_issue} comment {self.comment_id}"

    @property
    def eligible(self):
        if self.classification == FIXTURE_CLASSIFICATION \
                or self.classification in _ELIGIBLE_CLASSIFICATIONS:
            return True
        # A parsed message whose type simply has no declared wake
        # semantics reached the classifier's fallback only after its run
        # matched; it is evidence, unlike an unparseable unknown type
        # (which carries no message at all).
        return (self.classification == FILTERED_UNKNOWN_TYPE
                and self.message is not None)


@dataclass(frozen=True)
class CanonicalDependency:
    """Current canonical state of one dependency, derived by
    ``dependencies_from_canonical`` from record/relationship/task readers.
    ``pin``/``release``/``state`` are the current canonical values; at
    least one is expected for the dependency to be evaluable.
    ``releases``/``lanes`` preserve every canonical release/lane the
    dependency is related to: when more than one applies, ``release``
    is None (ambiguous, never an arbitrary last-wins selection) and the
    full sets stay visible here and in ``evidence``."""
    name: str
    pin: str | None = None
    release: str | None = None
    state: str | None = None
    consumers: tuple = ()
    evidence: tuple = ()
    aliases: tuple = ()
    releases: tuple = ()
    lanes: tuple = ()

    def matches(self, key):
        return key == self.name or key in self.aliases


class Finding(str):
    """One health finding, carried as a declared ``checks`` message.

    The ``checks`` contract produces findings as messages
    (``Check.run(context) -> list[str]``); a health finding *is* that message --
    the canonical one-line rendering -- and it also carries the eleven
    structured fields the report serialises. So the declared checks are the
    only producer of findings and :meth:`to_dict` is the one pure
    ``project_finding``: no parallel record type and no second engine.
    """

    def __new__(cls, signal, subject, scope, observed, threshold, config_source,
                severity, evidence, coverage, responsible_role, next_action):
        self = super().__new__(
            cls, f"[{signal}] {subject}: {observed} "
                 f"(threshold {threshold} from {config_source}; "
                 f"coverage {coverage}); next: {next_action}")
        self.signal = signal
        self.subject = subject
        self.scope = scope
        self.observed = observed
        self.threshold = threshold
        self.config_source = config_source
        self.severity = severity
        self.evidence = evidence
        self.coverage = coverage
        self.responsible_role = responsible_role
        self.next_action = next_action
        return self

    def to_dict(self):
        return project_finding(self)


def project_finding(finding) -> dict:
    """The one pure, stateless ``Finding`` projection (P1-3).

    Both framework ``Finding`` records project through this single function:
    :class:`Finding` (health signals) and the ``otto.packs.delivery.dispatch_types.Finding``
    dispatch diagnostic — terminal at ``P3-4``: the dispatch record reads
    through this one projection rather than becoming a second ``Outcome``.
    Pure and stateless: no registry, cache, clock or I/O, and no second record
    shape is invented. Each record keeps its own serialized field names, so a
    downstream reader (``render_report``, a raw ``to_dict()`` consumer) is
    unaffected.

    Direction is deliberately one-way: ``dispatch_types.Finding`` reads through
    this home; this module never imports ``otto.packs.delivery.dispatch_types`` (the two
    positional field orders differ, so the carrier is matched structurally).
    """
    if isinstance(finding, Finding):
        return {"signal": finding.signal, "subject": finding.subject,
                "scope": finding.scope, "observed": finding.observed,
                "threshold": finding.threshold,
                "config_source": finding.config_source,
                "severity": finding.severity,
                "evidence": list(finding.evidence),
                "coverage": finding.coverage,
                "responsible_role": finding.responsible_role,
                "next_action": finding.next_action}
    if hasattr(finding, "code") and hasattr(finding, "blocking"):
        return {"code": finding.code, "source": finding.source,
                "detail": finding.detail, "owner": finding.owner,
                "action": finding.action, "task": finding.task,
                "board": finding.board, "event_id": finding.event_id,
                "blocking": finding.blocking}
    raise TypeError(f"not a framework Finding: {type(finding).__name__}")


def _body_lines(body):
    """Exact ``key: value`` lines only; a mention inside prose is not a field.

    Empty values are preserved as occurrences: an empty ``head:`` or
    ``tick-started:`` line is malformed evidence, never an absent field
    that callers may silently fall back around."""
    fields = {}
    # Match the canonical record reader's fence rules, but process fences
    # and HTML comments together: a fence inside a comment (or a comment
    # marker inside a fence) is not an independent Markdown boundary.
    fence, width = None, 0
    quoted = commented = False
    list_indent = None
    list_lazy = False
    list_fence = None
    for line in (body or "").splitlines():
        if fence is not None:
            if re.fullmatch(r" {0,3}" + re.escape(fence) + "{" + str(width)
                            + r",}[ \t]*", line):
                fence, width = None, 0
            continue
        if not commented:
            # Health forms are top-level assertions, not list content.
            # A list marker may itself open a fence (- ```), or a later
            # indented continuation may open a nested fenced example.
            # Consume the entire list item, including lazy paragraph
            # continuation, and never let a nested fence leak into fields.
            expanded = line.expandtabs(4)
            indent = len(expanded) - len(expanded.lstrip(" "))
            marker = re.match(r"^ {0,3}(?:[-+*]|[0-9]{1,9}[.)])(?: +|$)", expanded)
            if list_indent is not None:
                if not expanded.strip():
                    list_lazy = False
                    continue
                if indent >= list_indent:
                    content = expanded[list_indent:]
                    if list_fence is not None:
                        char, size = list_fence
                        if re.fullmatch(r" *" + re.escape(char) + "{" + str(size)
                                        + r",} *", content):
                            list_fence = None
                        list_lazy = False
                    else:
                        nested = re.match(r"^ *(?:(?:[-+*]|[0-9]{1,9}[.)]) +|> *)*(`{3,}|~{3,})", content)
                        if nested:
                            token = nested[1]
                            list_fence = (token[0], len(token))
                            list_lazy = False
                        else:
                            list_lazy = True
                    continue
                if marker is None and list_lazy:
                    # An unindented paragraph line can still belong to a
                    # list item. Require separation before asserting fields.
                    continue
                # Dedent ends a nested fence with its containing item.
                list_indent, list_fence, list_lazy = None, None, False
            if marker:
                bullet = re.match(r"^ {0,3}(?:[-+*]|[0-9]{1,9}[.)])", expanded)
                padding = marker.end() - bullet.end()
                list_indent = bullet.end() + (padding if 1 <= padding <= 4 else 1)
                content = expanded[marker.end():]
                nested = re.match(r"^ *(?:(?:[-+*]|[0-9]{1,9}[.)]) +|> *)*(`{3,}|~{3,})", content)
                if nested:
                    token = nested[1]
                    list_fence = (token[0], len(token))
                else:
                    list_lazy = True
                quoted = False
                continue
            opening = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
            if opening:
                marker = opening[1]
                fence, width = marker[0], len(marker)
                quoted = False
                continue
            stripped = line.lstrip(" ")
            if not stripped.strip():
                quoted = False
                continue
            if stripped.startswith(">"):
                quoted = True
            # Lazy blockquote continuations and indented code do not
            # establish fields, nor open a comment outside their block.
            if quoted or len(line) - len(stripped) >= 4 or stripped.startswith("\t"):
                continue
        # A comment can open anywhere in ordinary prose, span lines, and
        # close/reopen on the same line. Never promote text after a comment
        # to a new field: only the visible prefix can contain a field.
        inside_at_start = commented
        first_open = line.find("<!--") if not commented else -1
        cursor, visible_parts = 0, []
        while cursor < len(line):
            marker = "-->" if commented else "<!--"
            at = line.find(marker, cursor)
            if at < 0:
                if not commented:
                    visible_parts.append(line[cursor:])
                break
            if not commented:
                visible_parts.extend((line[cursor:at], " "))
            commented = not commented
            cursor = at + len(marker)
        if inside_at_start or (first_open >= 0 and not line[:first_open].strip()):
            continue
        # Keep visible suffixes too, so a comment cannot truncate a value
        # to a different exact identity. Never synthesize a field key across
        # a comment boundary; an asserted key before it still counts.
        prefix = line if first_open < 0 else line[:first_open]
        if ":" not in prefix:
            continue
        visible = "".join(visible_parts)
        key, sep, value = visible.lstrip(" ").partition(":")
        if sep and re.fullmatch(r"[a-z][a-z0-9_-]*", key.strip()):
            fields.setdefault(key.strip(), []).append(value.strip())
    return fields


def _field_value(fields, name):
    """The single exact value for ``name``, or None when absent/ambiguous.

    Repeated lines for a field are ambiguous identity evidence, never a
    first-value-wins lookup."""
    values = fields.get(name, [])
    return values[0] if len(values) == 1 and values[0] else None


def _shared_form_contract(message_type):
    """Required body fields for a message type from the shared form
    contract, when one is available through a bounded read-only interface.

    Looks only for a small declared registry on ``otto.packs.boards.boards``
    (``BOARD_BODY_FORMS`` mapping or a ``body_form_fields`` callable). No
    such registry exists on this base, so this returns None and callers
    fall back to the workspace-declared ``close_required_fields`` setting;
    health never becomes a second form registry of its own."""
    from . import boards as _boards
    registry = getattr(_boards, "BOARD_BODY_FORMS", None)
    if isinstance(registry, dict) and message_type in registry:
        fields = registry[message_type]
        if isinstance(fields, (list, tuple)) and all(
                isinstance(f, str) for f in fields):
            return tuple(fields)
        return None
    provider = getattr(_boards, "body_form_fields", None)
    if callable(provider):
        fields = provider(message_type)
        if fields is not None:
            return tuple(fields)
    return None


def _with_segment_order(observations):
    """Attach one consistent chain position to every observation.

    Live reads already carry the verified positions. A synthetic/file fixture
    with no positions declares its segment order by first appearance; native
    IDs are never used as a substitute for position. Partial or contradictory
    position declarations refuse rather than silently reorder events.
    """
    observations = list(observations)
    positions, issues = {}, {}
    for item in observations:
        pos = item.segment_position
        if pos is None:
            continue
        if (type(pos) is not int or pos < 0
                or positions.get(item.segment_issue, pos) != pos
                or issues.get(pos, item.segment_issue) != item.segment_issue):
            raise HealthError("inconsistent board continuation segment positions")
        positions[item.segment_issue] = pos
        issues[pos] = item.segment_issue
    if not positions:
        for item in observations:
            positions.setdefault(item.segment_issue, len(positions))
    elif any(item.segment_issue not in positions for item in observations):
        raise HealthError("incomplete board continuation segment positions")
    return [replace(item, segment_position=positions[item.segment_issue])
            if item.segment_position is None else item for item in observations]


def _ordered(observations):
    return sorted(_with_segment_order(observations), key=_order_key)


def _order_key(observation):
    # All board_health events have positions before any reduction.
    return (observation.segment_position if observation.segment_position is not None else 0,
            observation.comment_id)


@dataclass(frozen=True)
class _TickEvidence:
    started_at: datetime | None = None
    scheduled_for: datetime | None = None
    state: str = "invalid"
    slot_id: str | None = None
    binding_id: str | None = None
    binding_generation: int | None = None
    schedule_version: str | None = None


def _tick_evidence(observation, settings, now=None):
    """Preserved start, scheduled time, state and ID for explicit scheduled-tick
    evidence, else None. ``state`` is ``valid`` (both timestamps that are
    present parsed cleanly and unambiguously), ``untimed`` (a tick whose
    start cannot be timed) or ``invalid`` (malformed, ambiguous,
    contradictory or future tick timestamps/slot identity). Invalid tick
    evidence never falls back to ``observed_at`` and never serves a
    slot; a tick start after the evaluation time cannot clear a slot
    that was already missed. Ordinary board activity
    (STATUS progress, heartbeat or target-activity prose) is not tick
    evidence at all."""
    message = observation.message
    if message is None:
        return None
    fields = _body_lines(message.body)
    for name in ("scheduled-for", "tick-started", "slot-id", "binding-id",
                 "binding-generation", "schedule-version"):
        alias = name.replace("-", "_")
        if alias in fields:
            fields.setdefault(name, []).extend(fields.pop(alias))
    # HB-1 names tick_started_at. Normalize all asserted aliases into the
    # same occurrence list before validation; even an identical repeated
    # alias or an empty alias is ambiguous, not a fallback to observed_at.
    for alias in ("tick_started_at", "tick-started-at"):
        if alias in fields:
            fields.setdefault("tick-started", []).extend(fields.pop(alias))
    is_tick_type = (message.message_type in settings.get("tick_types")
                    and message.message_type not in _NON_TICK_TYPES)
    has_metadata = (observation.tick_started_at is not None
                    or observation.scheduled_for is not None
                    or observation.slot_id is not None
                    or observation.binding_id is not None
                    or observation.binding_generation is not None
                    or observation.schedule_version is not None
                    or observation.binding_metadata_invalid
                    or observation.tick_metadata_invalid)
    has_body_tick = "scheduled-for" in fields or "tick-started" in fields
    if not (is_tick_type or has_metadata or has_body_tick):
        return None
    slot_id = observation.slot_id
    identity = {}
    identity_error = observation.binding_metadata_invalid
    for name, parse in (("binding_id", _identity_token),
                        ("binding_generation", _binding_generation),
                        ("schedule_version", _identity_token)):
        value = getattr(observation, name)
        body_values = fields.get(name.replace("_", "-"), [])
        try:
            if value is not None:
                value = parse(value)
            if body_values:
                if len(body_values) != 1:
                    raise HealthError("repeated tick identity")
                asserted = parse(body_values[0])
                if value is not None and value != asserted:
                    raise HealthError("contradictory tick identity")
                value = asserted
        except HealthError:
            identity_error = True
            value = None
        identity[name] = value
    body_ids = [value for name in ("slot", "slot-id")
                for value in fields.get(name, [])]
    if slot_id is None and len(set(body_ids)) == 1:
        slot_id = body_ids[0] or None
    # Invalid named evidence remains uncertain even if other receipts cover
    # all due slots; it cannot establish a definite assignment.
    if slot_id is not None and (not isinstance(slot_id, str)
                                or not re.fullmatch(r"\S+", slot_id)):
        slot_id = None
    invalid = _TickEvidence(state=("unresolved-binding" if identity_error else
                                    "unresolved-slot" if body_ids or
                                    observation.slot_id is not None else "invalid"),
                            slot_id=slot_id, **identity)
    if identity_error or observation.tick_metadata_invalid:
        return invalid
    # Ambiguous slot identity (repeated or empty tick identity lines)
    # is invalid evidence, never a first-value guess.
    for name in ("scheduled-for", "tick-started", "slot", "slot-id"):
        values = fields.get(name, [])
        if len(values) > 1 or "" in values:
            return invalid
    if "slot" in fields and "slot-id" in fields \
            and _field_value(fields, "slot") != _field_value(fields, "slot-id"):
        return invalid
    if observation.slot_id is not None and slot_id is None:
        return invalid
    if any(value != slot_id for value in body_ids):
        return invalid
    # Body timestamps are parsed whenever the line is present (an empty
    # value is malformed, above) and must not contradict explicit
    # fixture metadata: metadata never silently wins over the body.
    try:
        scheduled = _parse_time(observation.scheduled_for)
        started = _parse_time(observation.tick_started_at)
    except HealthError:
        return invalid
    if "scheduled-for" in fields:
        try:
            body_scheduled = _parse_time(_field_value(fields, "scheduled-for"))
        except HealthError:
            return invalid
        if scheduled is not None and body_scheduled != scheduled:
            return invalid
        scheduled = body_scheduled
    if "tick-started" in fields:
        try:
            body_started = _parse_time(_field_value(fields, "tick-started"))
        except HealthError:
            return invalid
        if started is not None and body_started != started:
            return invalid
        started = body_started
    elif started is None and is_tick_type and message.message_type == "TICK":
        # The dedicated TICK receipt may use its observed time. Renaming
        # an arbitrary extension type in settings cannot turn ordinary
        # traffic into execution evidence: extensions need an explicit start.
        started = observation.observed_at
    if started is None:
        return _TickEvidence(None, scheduled, "untimed", slot_id, **identity)
    # A reported execution cannot start after it was observed, even if a
    # later evaluation has caught up with that claimed future timestamp.
    if ((now is not None and started > now)
            or (observation.observed_at is not None
                and started > observation.observed_at)
            or (scheduled is not None and started < scheduled)):
        return invalid
    return _TickEvidence(started, scheduled, "valid", slot_id, **identity)


def _actor_of(observation):
    message = observation.message
    if message is None:
        return (None, None)
    return (message.from_role, message.from_session)


_HISTORICAL_TICK_STATES = frozenset({"other-binding", "other-schedule-scope"})


def _schedule_applicable_from(member):
    """The declared beginning of the joint binding/schedule/latency scope."""
    return _parse_time(member.get("schedule_applicable_from"))


def _tick_for_current_binding(item, tick, members):
    """Classify identity without borrowing it from another receipt.

    A known different binding is historical evidence, not a current tick.
    A missing or malformed identity where one is needed is uncertain.
    """
    if tick.state == "unresolved-binding":
        return tick
    actor = _actor_of(item)
    member = members.get(actor)
    if member is None:
        # An observed-only actor has no declared current binding. Do not
        # project an explicitly identified execution onto an unknown one.
        if any(value is not None for value in (tick.binding_id,
                    tick.binding_generation, tick.schedule_version)):
            return replace(tick, state="unresolved-binding")
        return tick
    if member["custody"].lower() in RETIRED_CUSTODY:
        return replace(tick, state="other-binding")
    declared = (member.get("binding_id"), member["binding_generation"],
                member.get("schedule_version"))
    reported = (tick.binding_id, tick.binding_generation, tick.schedule_version)
    exact_id = declared[0] is not None and declared[0] == reported[0]
    unknown = False
    for i, (want, got) in enumerate(zip(declared, reported)):
        if want is not None and got is not None and want != got:
            # A matching binding ID with a different generation is a
            # contradictory claim, not a resolved historical identity.
            state = "unresolved-binding" if i == 1 and exact_id else "other-binding"
            return replace(tick, state=state)
        if i == 1:
            if got is None and want != 1 and not exact_id:
                unknown = True
        elif (want is None) != (got is None):
            unknown = True
    if unknown:
        return replace(tick, state="unresolved-binding")
    # A matching declared ID resolves its generation. For legacy receipts
    # only, absence of generation has the established first-binding meaning.
    # Preserve all explicit identity evidence.
    tick = replace(tick, binding_generation=declared[1])
    # Even a receipt naming the current identity may refer to a slot before
    # this expectation became applicable (e.g. a changed lateness bound).
    # Its scheduled time takes precedence over a later start. Reject it
    # as current execution, but retain its ID as disambiguation evidence
    # for partially identified receipts. Do not mask malformed or
    # contradictory evidence this way.
    applicable_from = _schedule_applicable_from(member)
    occurrence = tick.scheduled_for or tick.started_at
    if (tick.state in ("valid", "untimed") and applicable_from is not None
            and occurrence is not None and occurrence < applicable_from):
        return replace(tick, state="other-schedule-scope")
    return tick


def _reconciled_ticks(observations, settings, now, conflicts=()):
    """Resolve opaque slot IDs before either quiet or roster consumes ticks.

    IDs are scoped to exact run/actor/session/binding/version. An explicit scheduled-for
    pairs an ID with an occurrence; arrival time alone cannot bind an ID.
    A later receipt for that ID may only serve the same occurrence. Retain
    the earliest valid start for each resolved ID, never a later duplicate
    as a different execution. Inconsistent or missing mappings are unknown.
    Prior applicability scopes constrain assignment of receipts without an
    explicit occurrence, even when the binding and version have not changed.
    """
    ticks, named, poisoned = [], {}, set()
    historical_slots = set()
    members = {(m["role"], m["session"]): m for m in settings.get("members")}

    def key(item, tick):
        return (item.message.run, *_actor_of(item), tick.binding_id,
                tick.binding_generation, tick.schedule_version, tick.slot_id)

    for group in conflicts:
        for item in group:
            tick = _tick_evidence(item, settings, now)
            if tick is not None:
                tick = _tick_for_current_binding(item, tick, members)
                if tick.slot_id and tick.state == "other-schedule-scope":
                    # Even quarantined historical claims cannot prove a
                    # current mapping unique. They never serve an occurrence.
                    historical_slots.add(key(item, tick))
                elif (tick.slot_id and tick.state not in _HISTORICAL_TICK_STATES
                        and tick.state != "unresolved-binding"):
                    poisoned.add(key(item, tick))
    for item in _ordered(observations):
        tick = _tick_evidence(item, settings, now)
        if tick is None:
            continue
        tick = _tick_for_current_binding(item, tick, members)
        if tick.state in _HISTORICAL_TICK_STATES or tick.state == "unresolved-binding":
            if tick.slot_id and tick.state == "other-schedule-scope":
                historical_slots.add(key(item, tick))
            ticks.append((item, tick))
        elif tick.slot_id:
            named.setdefault(key(item, tick), []).append((item, tick))
        else:
            ticks.append((item, tick))

    # A binding/occurrence must not have two inconsistent explicit IDs.
    ids_by_occurrence = {}
    for identity, receipts in named.items():
        for _, tick in receipts:
            if tick.scheduled_for is not None:
                ids_by_occurrence.setdefault((*identity[:-1], tick.scheduled_for), set()).add(identity)
    for identities in ids_by_occurrence.values():
        if len(identities) > 1:
            poisoned.update(identities)

    for identity, receipts in named.items():
        if identity in historical_slots:
            # This ID has evidence of use before the current applicability
            # start. A late start lacking scheduled_for could belong to that
            # scope, even if a separate receipt names a current occurrence.
            # Never lend the current mapping to such a receipt. Preserve
            # independently explicit current receipts and existing invalid/
            # conflicting evidence handling.
            explicit = []
            for item, tick in receipts:
                if tick.scheduled_for is None and tick.state in ("valid", "untimed"):
                    ticks.append((item, replace(tick, state="unresolved-schedule-scope")))
                else:
                    explicit.append((item, tick))
            receipts = explicit
            if not receipts:
                continue
        scheduled = {tick.scheduled_for for _, tick in receipts
                     if tick.scheduled_for is not None}
        bound = next(iter(scheduled)) if len(scheduled) == 1 else None
        if (bound is None or identity in poisoned
                or any(tick.state in ("invalid", "unresolved-slot") or
                       (tick.started_at is not None and tick.started_at < bound)
                       for _, tick in receipts)):
            ticks.extend((item, replace(tick, state="unresolved-slot"))
                         for item, tick in receipts)
            continue
        valid = [(item, replace(tick, scheduled_for=bound))
                 for item, tick in receipts if tick.state == "valid"]
        if valid:
            ticks.append(min(valid, key=lambda pair: (pair[1].started_at,
                                                       _order_key(pair[0]))))
        else:
            ticks.extend((item, replace(tick, scheduled_for=bound))
                         for item, tick in receipts)
    return sorted(ticks, key=lambda pair: _order_key(pair[0]))


def _declared_cadence_minutes(member):
    """The member's declared cadence in minutes, from its due-minute slots, or None.

    ``slots`` are minute-of-day values, so the cadence is the smallest positive
    gap between consecutive declared slots, wrapping midnight (a member posting
    every half hour is 30; a member declaring one daily slot is 1440). A member
    that declares no slot has no declared cadence.
    """
    slots = member.get("slots") or []
    if not slots:
        return None
    ordered = sorted(set(slots))
    if len(ordered) == 1:
        return 1440
    gaps = [b - a for a, b in zip(ordered, ordered[1:])]
    gaps.append(1440 - (ordered[-1] - ordered[0]))
    return min(gaps)


def _lateness_bound(member, settings):
    """The applicable scheduler latency bound for one member.

    Precedence: an explicit member ``slot_lateness_minutes`` > an explicitly
    configured global one > **2× the member's declared cadence** (glaring
    blockages B). The last is the patience rule the ledger uses: a member whose
    cadence is declared is overdue at 2× that cadence, so health reports a
    verdict instead of ``unknown`` -- no second quiet-slot formula. A member
    that declares no cadence still has no evidenced bound (``None``).
    """
    if member["slot_lateness_minutes"] is not None:
        return member["slot_lateness_minutes"]
    declared = settings.get("slot_lateness_minutes")
    if declared is not None:
        return declared
    cadence = _declared_cadence_minutes(member)
    return None if cadence is None else 2 * cadence


def _slot_occurrences(member, settings, now):
    """Pinned (scheduled_for, latest_expected_start) pairs in the current scope.

    Never extend the current cadence or bound back before the declared scope.
    The caller must report unknown coverage when the scope or bound is missing.
    """
    lateness = _lateness_bound(member, settings)
    applicable_from = _schedule_applicable_from(member)
    if lateness is None or applicable_from is None or applicable_from > now:
        return []
    window_start = max(applicable_from,
                       now - timedelta(hours=settings.get("quiet_window_hours")))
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


def _actor_matches(message, role, session):
    if message is None:
        return False
    if role is not None and message.from_role != role:
        return False
    return session is None or message.from_session == session


def _quiet_findings(members, observations, settings, now, scope=None,
                    conflicts=(), tick_receipts=None):
    if tick_receipts is None:
        tick_receipts = _reconciled_ticks(observations, settings, now, conflicts)
    findings = []
    threshold = settings.get("quiet_missed_slots")
    for member in members:
        if not member["slots"]:
            continue
        if member["custody"].lower() in RETIRED_CUSTODY:
            # A retired binding receives no active quiet finding.
            continue
        subject = member["role"] + (f"/{member['session']}" if member["session"] else "")
        actor = (member["role"], member["session"])
        own = [o for o in observations if _actor_of(o) == actor]
        evidence = tuple(o.evidence for o in own) or (f"declared member {subject}",)
        member_scope = scope or settings_run_scope(observations)
        lateness = _lateness_bound(member, settings)
        applicable_from = _schedule_applicable_from(member)
        scope_start = applicable_from.isoformat() if applicable_from else "unknown"
        threshold_text = (
            f"quiet_missed_slots={threshold}; "
            f"quiet_window_hours={settings.get('quiet_window_hours')}; "
            f"slot_lateness_minutes={lateness if lateness is not None else 'unknown'}; "
            f"schedule_applicable_from={scope_start}")
        if member.get("scheduler_coverage", "unknown") != "supported":
            findings.append(Finding(
                "quiet", subject, member_scope,
                f"scheduler coverage is {member.get('scheduler_coverage')}; "
                "declared slots cannot be judged conclusively quiet",
                threshold_text,
                settings.source("quiet_missed_slots"), "warning",
                evidence, "unknown", member["role"],
                "declare evidenced scheduler coverage for this member, "
                "or supply scheduled-tick receipts from its host"))
            continue
        if lateness is None:
            findings.append(Finding(
                "quiet", subject, member_scope,
                "scheduler latency bound is unknown; due slots cannot be measured",
                threshold_text, settings.source("slot_lateness_minutes"),
                "warning", evidence, "unknown", member["role"],
                "configure an evidenced applicable slot lateness bound"))
            continue
        if applicable_from is None or applicable_from > now:
            # Supported capability and a numerical bound alone do not
            # establish historical applicability, including generation one.
            observed = ("binding/schedule applicability start is unknown"
                        if applicable_from is None else
                        "declared binding/schedule scope has not begun at evaluation time")
            findings.append(Finding(
                "quiet", subject, member_scope,
                observed + "; historical slot expectations are unevaluable",
                threshold_text, settings.source("members"), "warning",
                evidence, "unknown", member["role"],
                "declare when this binding, schedule and lateness bound jointly took effect"))
            continue
        evidence = (*evidence, f"{settings.source('members')}: {subject} "
                    f"binding generation {member['binding_generation']}, "
                    f"binding {member.get('binding_id') or 'unversioned'}, "
                    f"schedule {member.get('schedule_version') or 'unversioned'}, "
                    f"applicable from {scope_start}; pinned delay {lateness} minutes")
        # Only explicit scheduled-tick evidence serves a slot. Ordinary
        # posts from the member are activity, not ticks. A conflicting
        # logical tick is uncertain evidence, not an additional execution.
        ticks = []
        untimed_tick = False
        unresolved_slot = False
        conflicting_ticks = []
        for group in conflicts:
            for item in group:
                if _actor_of(item) != actor:
                    continue
                tick = _tick_evidence(item, settings, now)
                if tick is not None:
                    tick = _tick_for_current_binding(item, tick, {actor: member})
                    if tick.state not in _HISTORICAL_TICK_STATES:
                        conflicting_ticks.append((item, tick))
        invalid_tick = bool(conflicting_ticks)
        unresolved_slot = any(tick.slot_id or tick.state in
                              ("unresolved-slot", "unresolved-binding")
                              for _, tick in conflicting_ticks)
        evidence = (*evidence, *(o.evidence for o, _ in conflicting_ticks))
        for item, tick in tick_receipts:
            if _actor_of(item) != actor or tick.state in _HISTORICAL_TICK_STATES:
                continue
            if tick.state in ("unresolved-slot", "unresolved-binding"):
                unresolved_slot = True
            elif tick.state == "invalid":
                invalid_tick = True
            elif (tick.state in ("untimed", "unresolved-schedule-scope")
                  or tick.started_at is None):
                # Ambiguous cross-scope receipts cannot serve a current slot.
                # They make missing execution uncertain, but cannot undo
                # independent proof of an already served current occurrence.
                untimed_tick = True
            else:
                ticks.append((tick.started_at, tick.scheduled_for))
        occurrences = _slot_occurrences(member, settings, now)
        due = [(s, d) for s, d in occurrences if d <= now]
        missed = []
        for scheduled, deadline in due:
            later = [s for s, _d in occurrences if s > scheduled]
            following = later[0] if later else None
            served = False
            for started, scheduled_for in ticks:
                if scheduled_for is not None:
                    # Explicitly bound tick evidence serves only its slot.
                    if scheduled_for == scheduled and started >= scheduled:
                        served = True
                        break
                elif started >= scheduled and (following is None or started < following):
                    # A late tick still serves the slot it owns.
                    served = True
                    break
            if not served:
                missed.append((scheduled, deadline))
        untimed_own = [o for o in own if o.observed_at is None
                       and o.tick_started_at is None]
        if unresolved_slot or (missed and (invalid_tick or untimed_tick
                                          or (untimed_own and not ticks))):
            # Untimed or malformed live evidence may contain the missing
            # ticks; never claim slots were conclusively missed from
            # timing or identity we lack.
            findings.append(Finding(
                "quiet", subject, member_scope,
                "slot tick evidence is untimed, malformed, contradictory, "
                "future-dated or has unresolved slot/binding/schedule-scope identity and cannot be timed conclusively",
                threshold_text,
                settings.source("quiet_missed_slots"), "warning",
                evidence, "unknown", member["role"],
                "supply timestamped tick evidence to judge quiet between live reads"))
        elif len(missed) >= threshold:
            findings.append(Finding(
                "quiet", subject, member_scope,
                f"missed {len(missed)} of {len(due)} due slot(s) in window; "
                f"last missed {missed[-1][0].isoformat()} "
                f"(pinned deadline {missed[-1][1].isoformat()})",
                threshold_text,
                settings.source("quiet_missed_slots"), "warning",
                evidence, "complete", member["role"],
                "check the session host/schedule, then confirm its next tick"))
    return findings


def _next_slot(member, settings, now):
    """Next scheduled slot deadline only with known applicable scope/bound."""
    lateness = _lateness_bound(member, settings)
    applicable_from = _schedule_applicable_from(member)
    if (member.get("scheduler_coverage") != "supported" or lateness is None
            or applicable_from is None or applicable_from > now):
        return None
    day = now.date()
    for _ in range(370):
        for minute in member["slots"]:
            scheduled = datetime(day.year, day.month, day.day, tzinfo=timezone.utc) \
                + timedelta(minutes=minute)
            if scheduled >= now:
                return scheduled + timedelta(minutes=lateness)
        day += timedelta(days=1)
    return None


def settings_run_scope(observations, *, expected_run=None, logical_board=None):
    """Requested scope first: an explicitly named run/logical board
    survives even when nobody has posted; observed runs only fill in
    when no run was requested."""
    if expected_run is not None:
        scope = f"run {expected_run}"
    else:
        runs = {o.message.run for o in observations if o.message is not None}
        scope = ",".join(sorted(runs)) or "unknown run"
    if logical_board:
        scope = f"{scope} board {logical_board}"
    return scope


def _ask_reply_targets(ask):
    targets = {ask.message.message_id}
    if ask.comment_id is not None:
        targets.add(str(ask.comment_id))
    return targets


def _superseded_by(ordered, ask, settings):
    # Only an explicit supersession/withdrawal by the original asker, in a
    # declared supersession type, with exact actor, request and run scope
    # resolves an ask. Incidental supersession text in a STATUS (or any
    # other message type) does not. ``ordered`` is :func:`_ordered` output.
    targets = _ask_reply_targets(ask)
    for other in ordered:
        if other.message is None or _order_key(other) <= _order_key(ask):
            continue
        if other.message.message_type not in settings.get("supersession_types"):
            continue
        if other.message.run != ask.message.run:
            continue
        if not _actor_matches(other.message, ask.message.from_role,
                              ask.message.from_session):
            continue
        if _field_value(_body_lines(other.message.body), "supersedes") in targets:
            return other
    return None


def _answered_by(ordered, ask, settings):
    # Only a declared answer type from the exact addressed actor, replying
    # to the exact ask (by message_id or comment_id) in the same run AND
    # addressed back to the original asker, answers it. An addressed actor's
    # answer sent to an unrelated participant or wrong concrete session does
    # not discharge the asker's obligation, and STATUS/progress with a
    # matching reply_to is not an answer. ``ordered`` is :func:`_ordered`
    # output.
    targets = _ask_reply_targets(ask)
    for other in ordered:
        if other.message is None or _order_key(other) <= _order_key(ask):
            continue
        message = other.message
        if message.message_type not in settings.get("answer_types"):
            continue
        if message.reply_to not in targets:
            continue
        if message.run != ask.message.run:
            continue
        expected_role = None if ask.message.to_role == "all" else ask.message.to_role
        expected_session = None if ask.message.to_session == "all" else ask.message.to_session
        if not _actor_matches(message, expected_role, expected_session):
            continue
        if message.to_role != ask.message.from_role:
            continue
        if ask.message.from_session is not None \
                and message.to_session not in (ask.message.from_session, "all"):
            continue
        return other
    return None


@dataclass(frozen=True)
class AskThread:
    """One opening ask joined to its declared answer and supersession.

    Read-only projection shared by board health and the assignment reader
    (OC-3), so the ordinary answer/supersession predicates stay in one place.
    ``answer``/``supersession`` are the observations that discharge the ask
    under the current settings, or None while it remains open."""

    opener: ObservedMessage
    answer: ObservedMessage | None = None
    supersession: ObservedMessage | None = None

    @property
    def open(self):
        return self.answer is None and self.supersession is None


def ask_threads(observations, settings):
    """Every declared ask joined to its declared answer and supersession.

    Strictly read-only. The same ``_answered_by``/``_superseded_by`` rules that
    drive ``_ask_findings`` decide which asks are discharged, so a caller never
    re-derives them. An observation with no parsed message is not an ask."""
    ordered = _ordered(observations)
    # Restrict the scans to exact references, retaining the original order and
    # the usual actor, session, timing and Markdown checks in both predicates.
    answers, supersessions = defaultdict(list), defaultdict(list)
    for item in ordered:
        message = item.message
        if message is None:
            continue
        if message.message_type in settings.get("answer_types"):
            answers[message.run, message.reply_to].append(item)
        if (message.message_type in settings.get("supersession_types")
                and "supersedes" in (message.body or "")):
            target = _field_value(_body_lines(message.body), "supersedes")
            if target:
                supersessions[message.run, target].append(item)
    def _candidates(index, run, targets):
        found = []
        seen = set()
        for target in targets:
            for item in index.get((run, target), ()):
                marker = id(item)
                if marker not in seen:
                    seen.add(marker)
                    found.append(item)
        if len(found) > 1:
            found.sort(key=_order_key)
        return found

    threads = []
    for ask in ordered:
        message = ask.message
        if message is None or message.message_type not in settings.get("ask_types"):
            continue
        targets = _ask_reply_targets(ask)
        threads.append(AskThread(
            ask,
            _answered_by(_candidates(answers, message.run, targets), ask, settings),
            _superseded_by(_candidates(supersessions, message.run, targets), ask, settings)))
    return tuple(threads)


def _ask_findings(observations, settings, now):
    findings = []
    threshold_hours = settings.get("unanswered_ask_after_hours")
    threshold = f"unanswered_ask_after_hours={threshold_hours}"
    for thread in ask_threads(observations, settings):
        if not thread.open:
            continue
        ask = thread.opener
        message = ask.message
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


def session_activity_findings(sessions, *, now=None, assess=None):
    """The ``no-output-delta`` findings for measured sessions (OTTO-IDLE-1).

    ``sessions`` is an iterable of ``(subject, health, progress_samples)`` -- a
    session label, one :class:`otto.hosts.worker_health.WorkerHealth` and the
    ordered :class:`otto.idle_detection.ProgressSample` stream for one live
    session.
    ``assess`` is the :func:`otto.idle_detection.assess_session_activity`
    detector, injected by the caller rather than imported: ``health`` is the
    ``packs:boards`` stratum and ``idle_detection`` the ``packs:runtime`` one, so
    a direct import would be a sibling-pack backedge (``tests/test_strata_dag``).
    Each session is classified by ``assess`` and a session whose product output
    has stalled (``STALLED_CHATTER``) becomes a ``no-output-delta`` finding,
    carrying the detector's own reason and the ``records-only`` flag so a reader
    can tell a busy-on-the-board session from a genuinely idle one.

    This is the one home that shapes the finding: :func:`board_health` and the
    pulse/health renderers call it rather than re-deriving progress, so the
    three-axis verdict is never dead code."""
    if assess is None:
        return []

    moment = now if isinstance(now, (int, float)) and not isinstance(now, bool) \
        else (now or datetime.now(timezone.utc))
    epoch = moment if isinstance(moment, (int, float)) else moment.timestamp()
    findings = []
    for subject, health, progress in sessions:
        assessment = assess(health=health, progress=tuple(progress), now=epoch)
        if assessment.state == "unknown":
            findings.append(Finding(
                "no-output-delta", str(subject), "session activity", assessment.reason,
                "material output inside the window", "otto/idle_detection.py",
                "warning", tuple(), "unknown", "lead", "observe session activity"))
            continue
        if assessment.progress != "no-output-delta":
            continue
        kind = "records-only chatter" if assessment.records_only_chatter \
            else "zero product output"
        findings.append(Finding(
            "no-output-delta", str(subject), "session activity",
            f"{assessment.reason} ({kind}; {assessment.zero_output_intervals} "
            "silent interval(s))",
            "material output inside the window", "otto/idle_detection.py",
            "warning", tuple(), "complete", "lead",
            "probe the lane and decide (the lead or chairman owns this)"))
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
    threshold_both = (f"load_max_total={total_max}; "
                      f"load_max_per_actor={per_actor_max}; "
                      f"load_window_hours={settings.get('load_window_hours')}")
    if len(timed) > total_max:
        findings.append(Finding(
            "load", "board", settings_run_scope(observations),
            f"{len(timed)} timed message(s) in last {settings.get('load_window_hours')}h "
            f"({len(untimed)} untimed excluded)",
            threshold_both, settings.source("load_max_total"),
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
                f"{count} timed message(s) in last {settings.get('load_window_hours')}h",
                threshold_both,
                settings.source("load_max_per_actor"), "warning",
                tuple(o.evidence for o in timed
                      if o.message is not None and o.message.from_role == actor)[:5],
                coverage, actor,
                "reduce posting rate, or raise load_max_per_actor in settings"))
    if untimed and not findings:
        # Untimed observations cannot be placed in the window, so load is
        # unevaluable -- never measured healthy. One finding records that;
        # it drives the nonzero exit exactly like a measured excess.
        findings.append(Finding(
            "load", "board", settings_run_scope(observations),
            f"{len(untimed)} untimed message(s) cannot be placed in the "
            f"last {settings.get('load_window_hours')}h load window; "
            "load is unevaluable",
            threshold_both, settings.source("load_max_total"),
            "warning", tuple(o.evidence for o in untimed[:5]), "unevaluable",
            "manager",
            "supply timestamped observations to evaluate load; "
            "untimed posts are never counted as acceptable load"))
    return findings


def _acceptance_required(merge_fields, settings):
    """Only an independently declared task/workflow binding can waive review.

    Any reviewer assignment for that task prevents self-exemption, including
    when the close omits or changes its assigned candidate/round/workflow.
    A contradictory declaration is conservative: review remains required.
    """
    task = _field_value(merge_fields, "task")
    head = _field_value(merge_fields, "head")
    workflow = _field_value(merge_fields, "workflow")
    if not task or not head or not workflow:
        return True
    if "round" in merge_fields and _field_value(merge_fields, "round") is None:
        return True
    if any(a["task"] == task for a in settings.get("review_assignments")):
        return True
    return not (settings.get("task_workflows").get(task) == workflow
                and settings.get("review_workflows").get(workflow) == "not-required")


def _assignment_matches(assignment, message, task, head, workflow, review_round):
    if assignment["task"] != task:
        return False
    if assignment["head"] is not None and assignment["head"] != head:
        return False
    if assignment["workflow"] is not None \
            and assignment["workflow"] != workflow:
        return False
    if assignment["round"] is not None \
            and assignment["round"] != review_round:
        return False
    if message.from_role != assignment["reviewer_role"]:
        return False
    if assignment["reviewer_session"] is not None \
            and message.from_session != assignment["reviewer_session"]:
        return False
    return True


def _accepting_review(observations, merge, settings):
    """A review discharges a merge only when it is bound to the declared
    review context, not merely to the same task/head strings.

    Required: exact task/head/verdict ACCEPT lines in the merge's run, a
    valid review receipt (exactly one ``receipt:`` line), independence
    from the merger, and reviewer authority -- the reviewer named by a
    declared ``review_assignments`` entry for this task (with its head,
    round and workflow bounds), or, for the legacy unscoped context with
    no assignments, a configured ``reviewer_roles`` role. Workflow and
    round must agree exactly on both sides, including absence. Prose ACCEPT
    is not enough; a valid review may precede or follow the merge.
    Missing or ambiguous identity on either side cannot verify, and an
    empty ``reviewer_roles`` with no assignment authorises nobody."""
    merge_fields = _body_lines(merge.message.body)
    task = _field_value(merge_fields, "task")
    head = _field_value(merge_fields, "head")
    if not task or not head:
        return None
    # Ambiguous merge round/workflow context (repeated lines) cannot be
    # matched by an accepting review: refuse rather than treating an
    # ambiguous value as absent and skipping the comparison, which
    # would let a review for one of the claimed rounds clear the merge.
    if len(merge_fields.get("round", [])) > 1 \
            or len(merge_fields.get("workflow", [])) > 1 \
            or "" in merge_fields.get("round", []) \
            or "" in merge_fields.get("workflow", []):
        return None
    workflow = _field_value(merge_fields, "workflow")
    declared_workflow = settings.get("task_workflows").get(task)
    if declared_workflow is not None and declared_workflow != workflow:
        return None
    merge_round = _field_value(merge_fields, "round")
    reviewers = set(settings.get("reviewer_roles"))
    assignments = settings.get("review_assignments") or []
    if not assignments and not reviewers:
        return None
    for other in _ordered(observations):
        message = other.message
        if message is None or message.message_type not in settings.get("review_types"):
            continue
        if message.run != merge.message.run:
            continue
        if message.from_role == merge.message.from_role \
                and (merge.message.from_session is None
                     or message.from_session == merge.message.from_session):
            continue
        fields = _body_lines(message.body)
        if _field_value(fields, "verdict") != "ACCEPT":
            continue
        if _field_value(fields, "task") != task:
            continue
        if _field_value(fields, "head") != head:
            continue
        receipt = _field_value(fields, "receipt")
        if receipt is None or not re.fullmatch(r"\S+", receipt):
            continue
        # Present-but-empty and repeated context are not absent context.
        if any(name in fields and _field_value(fields, name) is None
               for name in ("round", "workflow")):
            continue
        review_workflow = _field_value(fields, "workflow")
        review_round = _field_value(fields, "round")
        # Context must agree on both sides, including absence. An assigned
        # round cannot be inferred solely from the review being checked.
        if review_workflow != workflow or review_round != merge_round:
            continue
        if assignments:
            if not any(_assignment_matches(a, message, task, head,
                                           workflow, merge_round)
                       for a in assignments):
                continue
        elif (message.from_role not in reviewers or workflow is not None
              or merge_round is not None):
            # A global role is the legacy unscoped authority only. Named
            # workflow/round contexts require an actual assignment.
            continue
        return other
    return None


def _merge_findings(observations, settings):
    findings = []
    merge_types = set(settings.get("merge_types"))
    for merge in _ordered(observations):
        message = merge.message
        if message is None or message.message_type not in merge_types:
            continue
        fields = _body_lines(message.body)
        # Shared form contract when available; otherwise the declared
        # close_required_fields setting. Either way validation is strict:
        # every required field exactly once, and repeated identity fields
        # (task/head) are ambiguous even when not otherwise required.
        required = _shared_form_contract(message.message_type)
        required_source = "shared form contract"
        if required is None:
            required = tuple(settings.get("close_required_fields"))
            required_source = settings.source("close_required_fields")
        # Task/head identity is mandatory independently of the
        # configurable required-fields list: a close naming no candidate
        # can never pass, even when a workspace omits head from its
        # settings. This is a bounded union with the shared/configured
        # form, not a second form registry.
        effective_required = tuple(dict.fromkeys(
            (*required, "task", "head")))
        required = effective_required
        missing = [name for name in required if name not in fields]
        # Optional context is not required by every close form, but when
        # supplied it must be just as unambiguous as mandatory identity.
        checked = tuple(dict.fromkeys((*required, "round", "workflow")))
        ambiguous = [name for name in checked
                     if len(fields.get(name, [])) > 1]
        # Presence alone is not validity: a preserved empty occurrence
        # (``head:`` with no value, alone or after a valid line) fails
        # as an invalid field and, when repeated, as ambiguous too.
        empty = [name for name in checked if "" in fields.get(name, [])]
        task_label = _field_value(fields, "task") or "unknown"
        if missing or ambiguous or empty:
            detail = []
            if missing:
                detail.append(
                    f"missing required field(s): {', '.join(missing)}")
            if empty:
                detail.append(
                    f"invalid empty field(s): {', '.join(empty)}")
            if ambiguous:
                detail.append(
                    "ambiguous repeated field(s): " + ", ".join(ambiguous))
            findings.append(Finding(
                "closed-line", message.message_id,
                f"task {task_label}",
                "close post is invalid: " + "; ".join(detail)
                + " (historical invalid closes retain this diagnostic)",
                f"close_required_fields={','.join(required)}",
                required_source,
                "warning",
                (merge.evidence,), "complete", message.from_role,
                "post a corrected close naming every required field exactly "
                "once; health never rewrites the record"))
        if _acceptance_required(fields, settings) \
                and _accepting_review(observations, merge, settings) is None:
            findings.append(Finding(
                "merge-without-review", message.message_id,
                f"task {task_label}",
                "no accepting review bound to the declared reviewer "
                "assignment, round and workflow, with exact "
                "task/head/verdict lines and a valid receipt, from an "
                "authorised reviewer independent of the merger",
                "review_types=" + ",".join(settings.get("review_types"))
                + "; reviewer_roles=" + ",".join(settings.get("reviewer_roles"))
                + "; review_assignments="
                + ",".join(a["reviewer_role"]
                           for a in settings.get("review_assignments") or []),
                settings.source("review_types"), "warning",
                (merge.evidence,), "complete", message.from_role,
                "obtain an accepting review naming the same task and head, "
                "or establish a non-review workflow in the declared task settings"))
    return findings


def _moved_dependency_findings(dependencies, settings):
    """Moved dependencies from CURRENT canonical state only.

    ``dependencies`` is None when no canonical source was supplied (the
    signal is then unevaluable, reported in coverage; configured
    expectations still produce unknown-coverage findings rather than a
    silent pass), or a sequence of ``CanonicalDependency`` derived from
    record/relationship/task readers. Arbitrary historical board text
    (``dependency-pin:`` lines) is never authoritative and is ignored.
    """
    findings = []
    consumers_setting = settings.get("dependency_consumers")
    # Pin, release and state are independent facts, each with its own
    # expectation setting: a movement in one is reported even when
    # another fact still matches its expectation. No priority-selected
    # "canonical value" stands in for the three facts.
    expectations = (
        ("pin", settings.get("expected_dependency_pins")),
        ("release", settings.get("expected_dependency_releases")),
        ("state", settings.get("expected_dependency_states")),
    )
    names = sorted({name for _fact, table in expectations for name in table})
    if not names:
        return findings
    for name in names:
        wanted = {fact: table[name] for fact, table in expectations
                  if name in table}
        threshold = "; ".join(
            f"expected_dependency_{fact}s[{name}]={want}"
            for fact, want in wanted.items())
        if dependencies is None:
            findings.append(Finding(
                "moved-dependency", name,
                f"consumer {consumers_setting.get(name, 'unknown consumer')}",
                "no canonical record/relationship/task source supplied; "
                "dependency movement is unevaluable",
                threshold,
                settings.source("expected_dependency_pins"), "warning",
                (f"expected dependency {name}",), "unknown",
                consumers_setting.get(name, "manager"),
                "supply canonical records to evaluate moved dependencies"))
            continue
        matches = [d for d in dependencies if d.matches(name)]
        # A kind-qualified identity is exact. A bare alias may denote
        # several records or tasks: never choose the first matching row.
        exact = [d for d in matches if d.name == name]
        if ":" in name and exact:
            matches = exact
        configured_consumers = consumers_setting.get(name)
        if len(matches) > 1:
            candidates = sorted(d.name for d in matches)
            consumers = sorted({c for d in matches for c in d.consumers}
                               | ({configured_consumers} if configured_consumers else set()))
            role = configured_consumers or (consumers[0] if consumers else "manager")
            findings.append(Finding(
                "moved-dependency", name,
                "consumers: " + ", ".join(consumers or ["unknown consumer"]),
                "ambiguous canonical dependency identity: " + ", ".join(candidates),
                threshold, settings.source("expected_dependency_pins"), "warning",
                tuple(sorted({e for d in matches for e in d.evidence}))
                or tuple(candidates), "unknown", role,
                "identify the dependency by its canonical kind-qualified identity"))
            continue
        dependency = matches[0] if matches else None
        if dependency is None:
            findings.append(Finding(
                "moved-dependency", name,
                f"consumer {configured_consumers or 'unknown consumer'}",
                f"dependency {name} is absent from canonical records",
                threshold,
                settings.source("expected_dependency_pins"), "warning",
                (f"expected dependency {name}",), "unknown",
                configured_consumers or "manager",
                "restore the canonical dependency record or update the "
                "expected pin/release/state in settings"))
            continue
        consumers = list(dependency.consumers)
        if configured_consumers and configured_consumers not in consumers:
            consumers.append(configured_consumers)
        if not consumers:
            consumers = ["unknown consumer"]
        subject = dependency.name
        for fact, want in wanted.items():
            value = getattr(dependency, fact)
            source = settings.source(f"expected_dependency_{fact}s")
            if value is None:
                if fact == "release" and len(dependency.releases) > 1:
                    observed = (
                        f"canonical release of dependency {name} is "
                        f"ambiguous ({', '.join(dependency.releases)}); "
                        f"settings expect {want}")
                else:
                    observed = (
                        f"canonical {fact} of dependency {name} is unknown; "
                        f"settings expect {want}")
                findings.append(Finding(
                    "moved-dependency", subject,
                    "consumers: " + ", ".join(consumers),
                    observed,
                    threshold, source, "warning",
                    dependency.evidence or (f"canonical dependency {name}",),
                    "unknown", consumers[0],
                    f"{consumers[0]} re-checks {name} ({fact}) "
                    "before building on it"))
            elif value != want:
                findings.append(Finding(
                    "moved-dependency", subject,
                    "consumers: " + ", ".join(consumers),
                    f"canonical {fact} of {name} is {value}; "
                    f"settings expect {want}",
                    threshold, source, "warning",
                    dependency.evidence or (f"canonical dependency {name}",),
                    "complete", consumers[0],
                    f"{consumers[0]} re-checks against {name} {fact}={value} "
                    "before building on it"))
    return findings


_PIN_FIELDS = ("pin", "pinned", "pinned-head", "head", "base")


def _record_field(record, names):
    lowered = {str(k).lower(): v for k, v in dict(record.fields).items()}
    for name in names:
        value = lowered.get(name)
        if value:
            return value
    return None


def dependencies_from_canonical(batch, task_texts=None, *, task_states=None):
    """Project current dependency facts from canonical records and task rows.

    Keep record identities kind-qualified and resolve task ownership before
    joining state, release and pin. Multiple possible owners or releases
    remain unknown; neither record order nor a stale record value breaks ties.
    """
    from ...task_events import overlay_task_rows
    from ...templates import read_task_rows

    task_states = task_states or {}
    records = sorted(getattr(batch, "records", ()) or (),
                     key=lambda r: (str(r.ref), r.source.path, r.source.line))
    edges = list(getattr(batch, "relationships", ()) or ())
    task_texts = {str(key): value for key, value in (task_texts or {}).items()}

    lanes_of_project, releases_of_lane, incoming = {}, {}, {}
    for edge in edges:
        incoming.setdefault(edge.target, []).append(edge)
        if edge.kind == "includes-project":  # lane -> project
            lanes_of_project.setdefault(edge.target, set()).add(edge.source)
        elif edge.kind == "has-lane":  # release -> lane
            releases_of_lane.setdefault(edge.target, set()).add(edge.source)

    def topology_for(ref):
        lanes = lanes_of_project.get(ref, set())
        if ref in releases_of_lane:
            lanes = lanes | {ref}
        releases = {str(r) for lane in lanes
                    for r in releases_of_lane.get(lane, set())}
        return tuple(sorted(releases)), tuple(sorted(map(str, lanes)))

    def one(values):
        return values[0] if len(values) == 1 else None

    def unique(values):
        return tuple(sorted(set(values)))

    deps = {}
    for record in records:
        ref = record.ref
        releases, lanes = topology_for(ref)
        field_release = _record_field(record, ("release",))
        if field_release:
            releases = unique((*releases, field_release))
        pin = _record_field(record, _PIN_FIELDS)
        evidence = [f"{record.source.path}:{record.source.line}"]
        evidence.extend(f"{edge.source_path}:{edge.source_line}"
                        for edge in incoming.get(ref, ()))
        location = record.field_locations.get("Pin") or record.field_locations.get("pin")
        if location is not None:
            evidence.append(f"{location.path}:{location.line}")
        if len(lanes) > 1:
            evidence.append(f"canonical lanes for {ref}: {', '.join(lanes)}")
        if len(releases) > 1:
            evidence.append(f"ambiguous releases for {ref}: {', '.join(releases)}")
        deps[str(ref)] = CanonicalDependency(
            name=str(ref), pin=pin, release=one(releases),
            state=record.status or _record_field(record, ("state",)),
            consumers=unique(str(edge.source) for edge in incoming.get(ref, ())),
            evidence=unique(evidence), aliases=(ref.id,),
            releases=releases, lanes=lanes)

    # Keep the canonical record projections separate from task projections:
    # an owner record must never inherit a previous task join by iteration.
    record_deps = dict(deps)

    def task_text_for(record):
        # The exact canonical sibling tasks.md takes precedence over
        # fixture aliases. No arbitrary same-directory text is a task pack.
        path = (Path(record.source.path).parent / "tasks.md").as_posix()
        if path in task_texts:
            return path, task_texts[path]
        aliases = [(k, task_texts[k]) for k in
                   (record.source.path, str(record.ref)) if k in task_texts]
        if aliases and all(value == aliases[0][1] for _, value in aliases):
            return aliases[0]
        return None, None

    def depends_on_ids(row):
        if row.depends_on in ("", "-", "—"):
            return ()
        ids = []
        for raw in row.depends_on.split(","):
            token = raw.strip().strip("*" + chr(96))
            dep_id = token.split()[0] if token.split() else ""
            if dep_id and dep_id != row.task_id:
                ids.append(dep_id)
        return tuple(ids)

    # One physical canonical task table may be associated with several
    # records (for example a dependency record beside its project plan).
    # Read each table once, retaining every associated canonical identity.
    definitions, task_consumers, pack_records, pack_texts = {}, {}, {}, {}
    for record in records:
        key, body = task_text_for(record)
        if key is None:
            continue
        pack_records.setdefault(key, []).append(record)
        pack_texts[key] = body
    # A present key with None means a canonical task source could not be
    # read, not that it has no task definitions.
    unreadable = {key for key, body in pack_texts.items() if body is None}
    for key, body in sorted(pack_texts.items()):
        if key in unreadable:
            continue
        for row in overlay_task_rows(read_task_rows(body), task_states.get(key, {}),
                                     Path(key).parent.name):
            if not row.task_id:
                continue
            definitions.setdefault(row.task_id, {}).setdefault(key, []).append(row)
            for dep_id in depends_on_ids(row):
                task_consumers.setdefault(dep_id, []).append((key, row))

    def task_dependency(task_id):
        # An explicit task/dependency record may carry the task pin.
        # An unrelated kind with the same bare ID must never inherit its
        # state. If several typed candidates exist, keep a separate task
        # projection and report the unqualified identity as ambiguous.
        candidates = [d for d in deps.values()
                      if task_id in d.aliases
                      and d.name.split(":", 1)[0] in ("task", "dependency")]
        if len(candidates) == 1:
            return candidates[0]
        name = f"task-table:{task_id}" if any(
            d.matches(task_id) for d in deps.values()) else task_id
        return CanonicalDependency(name=name, aliases=(task_id,))

    def resolve_owner(task_id, dep):
        by_pack = definitions.get(task_id, {})
        direct = {key for key, records in pack_records.items()
                  if any(str(record.ref) == dep.name for record in records)}
        # Different typed task/dependency records are different identities.
        # A bare task ID cannot borrow another typed record's definition.
        competing = {name for name, fact in record_deps.items()
                     if name != dep.name and task_id in fact.aliases
                     and name.split(":", 1)[0] in ("task", "dependency")}
        foreign = {key for key, records in pack_records.items()
                   if any(str(record.ref) in competing for record in records)}
        direct_definitions = set(by_pack) & direct
        direct_unreadable = direct & unreadable
        if direct_unreadable or direct_definitions & foreign:
            return None, True
        if direct_definitions:
            candidates = direct_definitions
        else:
            # Without direct ownership evidence, a competing typed identity
            # or any potentially defining unreadable table prevents inference.
            if unreadable or (competing and by_pack):
                return None, True
            candidates = set(by_pack) - foreign
        if not candidates:
            return None, bool(by_pack)
        if len(candidates) != 1:
            return None, True
        key = next(iter(candidates))
        rows = by_pack[key]
        if len(rows) != 1 or not rows[0].well_formed:
            return None, True
        return (key, rows[0]), False

    # Table references resolve by the existing unqualified-ID rules. An
    # edge, by contrast, already names an exact typed dependency and must
    # join that record even when no task row repeats the relationship.
    projections = {}
    for task_id, uses in task_consumers.items():
        dep = task_dependency(task_id)
        projections[dep.name] = (task_id, dep, uses)
    for edge in edges:
        name = str(edge.target)
        if edge.target.kind in ("task", "dependency") and name in record_deps:
            projections.setdefault(name, (edge.target.id, record_deps[name], ()))

    # Exact typed task/dependency records may also be selected by settings
    # even if no readable consumer table or relationship names them yet.
    for record in records:
        name = str(record.ref)
        if record.ref.kind in ("task", "dependency"):
            projections.setdefault(name, (record.ref.id, record_deps[name], ()))

    for _, (task_id, dep, uses) in sorted(projections.items()):
        owner, ambiguous = resolve_owner(task_id, dep)
        consumers = unique((*dep.consumers, *(
            f"{record.ref} task {row.task_id}" for key, row in uses
            for record in pack_records[key])))
        evidence = list(dep.evidence) + [f"{key}:{row.line}" for key, row in uses]
        state, release, releases, lanes = dep.state, dep.release, dep.releases, dep.lanes
        if owner is not None:
            key, row = owner
            progress = row.progress or ""
            match = re.search(r"\[(?!x\]| \])([A-Za-z][A-Za-z-]*)\]", progress)
            state = (match.group(1) if match else
                     "done" if progress.startswith("[x]") else
                     "open" if progress.startswith("[ ]") else None)
            evidence.append(f"{key}:{row.line}")
            for record in pack_records[key]:
                owner_facts = record_deps[str(record.ref)]
                releases = unique((*releases, *owner_facts.releases))
                lanes = unique((*lanes, *owner_facts.lanes))
            release = one(releases)
            if len(releases) > 1:
                evidence.append(
                    f"ambiguous releases for {task_id}: {', '.join(releases)}")
        elif ambiguous:
            locations = unique(
                f"{key}:{row.line}"
                for key, rows in definitions.get(task_id, {}).items()
                for row in rows)
            evidence.append(f"ambiguous task ownership for {task_id}: "
                            + ", ".join(locations))
            evidence.extend(f"unreadable canonical task source: {key}"
                            for key in sorted(unreadable))
            # Never keep a stale scalar from the dependency record when
            # the task's current owner is ambiguous. Pin stays independent.
            state = release = None
            for key in definitions.get(task_id, {}):
                for record in pack_records[key]:
                    possible = record_deps[str(record.ref)]
                    releases = unique((*releases, *possible.releases))
                    lanes = unique((*lanes, *possible.lanes))
        deps[dep.name] = CanonicalDependency(
            name=dep.name, pin=dep.pin, release=release, state=state,
            consumers=consumers, evidence=unique(evidence), aliases=dep.aliases,
            releases=releases, lanes=lanes)
    return [deps[name] for name in sorted(deps)]


def canonical_dependencies(root):
    """Current canonical dependencies for a workspace root, or None when
    the root is not a loadable workspace (no canonical source supplied)."""
    if root is None:
        return None
    try:
        from ...config import load_workspace
        from ...records import load_records
        workspace = load_workspace(root, validate_registrations=False)
        batch = load_records(workspace)
    except Exception:
        return None
    from ...task_events import live_task_states
    task_texts, task_states = {}, {}
    for record in batch.records:
        directory = Path(record.source.path).parent
        candidate = Path(workspace.root) / directory / "tasks.md"
        key = candidate.relative_to(Path(workspace.root)).as_posix()
        if key in task_texts:
            continue
        try:
            candidate.stat()
        except FileNotFoundError:
            continue  # no canonical sibling task table
        except OSError:
            task_texts[key] = None
            continue
        try:
            task_texts[key] = candidate.read_text(encoding="utf-8")
            task_states[key] = live_task_states(candidate.parent, directory.name) or {}
        except (OSError, ValueError):
            task_texts[key] = None
    return dependencies_from_canonical(batch, task_texts=task_texts, task_states=task_states)


def _blank_entry(role, session):
    subject = role + (f"/{session}" if session else "")
    return {"role": role, "session": session, "subject": subject,
            "host": "unknown", "binding_generation": None, "binding_id": None,
            "schedule_version": None, "schedule_applicable_from": None,
            "custody": "unknown", "declared": False, "slots": [],
            "scheduler_coverage": "unknown", "slot_lateness_minutes": None,
            "runs": [], "segments": [], "boards": [],
            "last_post_at": None, "last_comment_id": None,
            "last_tick_at": None, "last_tick_slot_id": None,
            "last_tick_binding_id": None, "last_tick_binding_generation": None,
            "last_tick_schedule_version": None,
            "last_tick_scheduled_for": None, "next_expected_tick": None,
            "last_target_activity_at": None, "last_controller_heartbeat_at": None,
            "waiting_on": [], "evidence": [],
            "coverage": {"host": "unknown", "target_activity": "unknown",
                         "controller_heartbeat": "unknown",
                         "scheduler": "unknown", "scheduler_latency": "unknown",
                         "schedule_applicability": "unknown",
                         "tick_slot": "unknown"}}


def build_roster(members, observations, settings, now, *,
                 expected_run=None, logical_board=None, activity_observations=None,
                 tick_receipts=None):
    """Who runs where: declared members joined to exact board activity.

    The complete roster (declared members plus every observed actor) is
    built BEFORE waiting obligations are resolved, so an actor first seen
    later in board history still carries obligations addressed to it.
    Declared custody, bindings, host and scheduler coverage are preserved;
    unobserved host/target activity is explicit ``unknown`` coverage, never
    inferred. A declared member with no activity stays visible."""
    entries = {}
    declared = {}
    for member in members:
        key = (member["role"], member["session"])
        declared[key] = member
        entry = _blank_entry(member["role"], member["session"])
        applicable_from = _schedule_applicable_from(member)
        entry.update({
            "host": member["host"] or "unknown",
            "binding_generation": member["binding_generation"],
            "binding_id": member.get("binding_id"),
            "schedule_version": member.get("schedule_version"),
            "schedule_applicable_from": member.get("schedule_applicable_from"),
            "custody": member["custody"],
            "declared": True, "slots": list(member["slots"]),
            # The explicitly requested run/board scope is declared
            # scope, preserved even for a member that never posts.
            "runs": [expected_run] if expected_run is not None else [],
            "boards": [logical_board] if logical_board else [],
            "scheduler_coverage": member.get("scheduler_coverage", "unknown"),
            "slot_lateness_minutes": _lateness_bound(member, settings)})
        entry["coverage"] = {
            "host": "declared" if member["host"] else "unknown",
            "target_activity": "unknown",
            "controller_heartbeat": "unknown",
            "scheduler": member.get("scheduler_coverage", "unknown"),
            "scheduler_latency": ("declared" if _lateness_bound(member, settings)
                                  is not None else "unknown"),
            "schedule_applicability": ("declared" if applicable_from is not None
                                       and applicable_from <= now else "unknown"),
            "tick_slot": "unknown"}
        entries[key] = entry
    # Pass 1: complete actor/activity roster. last_tick_at comes only from
    # explicit scheduled-tick evidence; ordinary posts are last_post only.
    activity = observations if activity_observations is None else activity_observations
    for item in _ordered(activity):
        message = item.message
        if message is None:
            continue
        key = (message.from_role, message.from_session)
        entry = entries.get(key)
        if entry is None:
            entry = _blank_entry(message.from_role, message.from_session)
            entries[key] = entry
        if expected_run is not None and expected_run not in entry["runs"]:
            entry["runs"].append(expected_run)
        if logical_board and logical_board not in entry["boards"]:
            entry["boards"].append(logical_board)
        entry["last_comment_id"] = item.comment_id
        if message.run not in entry["runs"]:
            entry["runs"].append(message.run)
        if item.segment_issue not in entry["segments"]:
            entry["segments"].append(item.segment_issue)
        if item.observed_at is not None and (entry["last_post_at"] is None
                or item.observed_at >= _parse_time(entry["last_post_at"])):
            entry["last_post_at"] = item.observed_at.isoformat()
        entry["evidence"].append(item.evidence)
    # Use the same slot reconciliation as quiet: a replay or an unresolved
    # ID cannot set last_tick_at or manufacture a new slot in the roster.
    if tick_receipts is None:
        tick_receipts = _reconciled_ticks(observations, settings, now)
    uncertain_actors = set()
    for item, tick in tick_receipts:
        actor = _actor_of(item)
        entry = entries[actor]
        if tick.state in ("unresolved-slot", "unresolved-binding", "unresolved-schedule-scope"):
            uncertain_actors.add(actor)
        if tick.state == "valid" and tick.started_at is not None and (
                entry["last_tick_at"] is None
                or tick.started_at >= _parse_time(entry["last_tick_at"])):
            entry["last_tick_at"] = tick.started_at.isoformat()
            entry["last_tick_slot_id"] = tick.slot_id
            entry["last_tick_binding_id"] = tick.binding_id
            entry["last_tick_binding_generation"] = tick.binding_generation
            entry["last_tick_schedule_version"] = tick.schedule_version
            entry["last_tick_scheduled_for"] = (tick.scheduled_for.isoformat()
                                                if tick.scheduled_for else None)
            entry["coverage"]["tick_slot"] = ("resolved" if tick.scheduled_for
                                                else "unknown")
    for actor in uncertain_actors:
        entries[actor]["coverage"]["tick_slot"] = "unknown"
    # Pass 2: resolve waiting obligations against the complete roster.
    ordered = _ordered(observations)
    for item in ordered:
        message = item.message
        if message is None or message.message_type not in settings.get("ask_types"):
            continue
        if _answered_by(ordered, item, settings) is not None \
                or _superseded_by(ordered, item, settings) is not None:
            continue
        key = (message.to_role, message.to_session)
        target = entries.get(key)
        # Never substitute a generic role entry for a named session.
        # Role-only addressing already has its own exact (role, None) key.
        if target is None:
            target = _blank_entry(message.to_role, message.to_session)
            if logical_board:
                target["boards"].append(logical_board)
            entries[key] = target
        if message.run not in target["runs"]:
            target["runs"].append(message.run)
        if item.segment_issue not in target["segments"]:
            target["segments"].append(item.segment_issue)
        if message.message_id not in target["waiting_on"]:
            target["waiting_on"].append(message.message_id)
    segment_order = {item.segment_issue: item.segment_position
                     for item in _with_segment_order(activity)}
    for entry in entries.values():
        entry["runs"] = sorted(entry["runs"])
        entry["segments"] = sorted(entry["segments"], key=segment_order.__getitem__)
        member = declared.get((entry["role"], entry["session"]))
        if member is not None and member["slots"] \
                and member["custody"].lower() not in RETIRED_CUSTODY:
            upcoming = _next_slot(member, settings, now)
            entry["next_expected_tick"] = upcoming.isoformat() if upcoming else None
    return [entries[key] for key in sorted(entries, key=lambda k: (k[0], k[1] or ""))]


# OTTO-IDLE-1: ``no-output-delta`` is the vocabulary name for the advisory
# signal produced by :mod:`otto.idle_detection` (scheduled intervals with zero
# material output). It is a first-class signal name here so board-health output
# and the detector share one vocabulary.
SIGNAL_NAMES = ("quiet", "unanswered-ask", "load", "merge-without-review",
                "closed-line", "moved-dependency", "no-output-delta")


def _signal_coverage(findings, observations, settings, dependencies, *, activity_measured):
    """Per-signal measured/unevaluable state for both output formats."""
    timed = sum(1 for o in observations if o.observed_at is not None)
    untimed = len(observations) - timed
    coverage = {}
    for name in SIGNAL_NAMES:
        own = [f for f in findings if f.signal == name]
        if own and any(f.coverage in ("unknown", "unevaluable") for f in own):
            state, cov = "unevaluable", (
                "unevaluable" if any(f.coverage == "unevaluable" for f in own)
                else "unknown")
        elif own:
            state = "measured-unhealthy"
            cov = "partial" if untimed else "complete"
        elif ((name == "moved-dependency" and dependencies is None)
              or (name == "no-output-delta" and not activity_measured)):
            state, cov = "unevaluable", "unknown"
        else:
            state = "measured-healthy"
            cov = "partial" if untimed else "complete"
        coverage[name] = {"state": state, "coverage": cov,
                          "findings": len(own),
                          "timed_observations": timed,
                          "untimed_observations": untimed}
    return coverage


def _reconcile_logical(observations, diagnostics):
    """Keep first admitted receipt per run/ID; quarantine conflicting groups.

    Native arrival times are not logical payload. Live and file fixtures
    carry the reader's exact payload digest, never parsed-envelope equality.
    Directly constructed in-memory fixture objects have no native bytes;
    equality is meaningful only between those synthetic observations.
    Explicit tick metadata must agree in either case.
    """
    groups = {}
    for item in _ordered(observations):
        if item.message is not None:
            groups.setdefault((item.message.run, item.message.message_id), []).append(item)
    logical, activity, conflicts = [], [], []
    for group in groups.values():
        first = group[0]
        def payload(item):
            if item.payload_digest is not None:
                identity = ("native", item.payload_digest)
            elif item.classification == FIXTURE_CLASSIFICATION:
                identity = ("synthetic", item.message)
            else:
                # Missing provenance cannot prove replay equality.
                identity = ("unverified", item.segment_issue, item.comment_id)
            return (identity, item.tick_started_at, item.scheduled_for,
                    item.slot_id, item.binding_id, item.binding_generation,
                    item.schedule_version, item.tick_metadata_invalid,
                    item.binding_metadata_invalid)
        missing_digest = any(item.payload_digest is None
                             and item.classification != FIXTURE_CLASSIFICATION
                             for item in group)
        conflict = (len(group) > 1 and missing_digest) or any(
            payload(item) != payload(first) for item in group[1:])
        if conflict:
            conflicts.append(group)
        else:
            logical.append(first)
            activity.extend(group)
        for item in group if conflict else group[1:]:
            diagnostics.append({
                "comment_id": item.comment_id, "segment_issue": item.segment_issue,
                "segment_position": item.segment_position,
                "classification": "logical-conflict" if conflict else "logical-replay",
                "observation_classification": item.classification,
                "observation_reason": item.reason,
                "payload_digest": item.payload_digest,
                "reason": ("conflicting payloads under one logical message ID" if conflict
                           else f"replay of {first.evidence}"),
                "evidence": item.evidence, "message_id": item.message.message_id,
                "run": item.message.run})
    return logical, activity, conflicts


def _logical_conflict_findings(conflicts, settings):
    """A quarantined ask or close cannot silently turn into healthy coverage."""
    findings = []
    for group in conflicts:
        first = group[0].message
        kinds = {item.message.message_type for item in group}
        affected = []
        if kinds.intersection(settings.get("ask_types")):
            affected.append(("unanswered-ask", "ask_types"))
        if kinds.intersection(settings.get("merge_types")):
            affected.extend((("closed-line", "merge_types"),
                             ("merge-without-review", "merge_types")))
        for signal, setting in affected:
            findings.append(Finding(
                signal, first.message_id, f"run {first.run}",
                "conflicting logical message payloads; obligation or close is unknown",
                setting, settings.source(setting), "warning",
                tuple(item.evidence for item in group), "unknown", "manager",
                "reconcile the conflicting logical message with its author"))
    return findings


@dataclass(frozen=True)
class BoardState(checks.Context):
    """The declared ``checks.Context`` read model for one board state.

    ``board_health`` builds this context and evaluates its declared checks
    against it, so every finding is a pure function of the normalised board
    state and nothing else. Board health reads no file, so the inherited
    ``root`` is the empty path.
    """
    root: Path = Path(".")
    observations: tuple = ()
    eligible: tuple = ()
    settings: object = None
    now: object = None
    scope: str = ""
    conflicts: tuple = ()
    receipts: tuple = ()
    canonical_dependencies: object = None
    activity_samples: tuple = ()
    activity_assessor: object = None


def health_checks(state):
    """The declared ``checks`` registry over one board state.

    One ``checks.Check`` per signal producer, exactly as
    ``checks.workspace_registry`` declares the workspace's checks over its read
    model. ``board_health`` evaluates this registry through ``checks.evaluate``
    and projects the findings it returns; nothing else produces a finding, so
    health is a view of the declared checks rather than a second engine.
    ``state`` is the :class:`BoardState` read model the checks read from.
    """
    def declared(check_id, description, produce):
        return checks.Check(check_id, "always", description, produce)

    return (
        declared(
            "quiet", "Declared members missed scheduled slots in their window",
            lambda state: _quiet_findings(
                state.settings.get("members"), state.observations, state.settings,
                state.now, scope=state.scope, conflicts=state.conflicts,
                tick_receipts=state.receipts)),
        declared(
            "unanswered-ask", "Declared asks are unanswered past their threshold",
            lambda state: _ask_findings(state.observations, state.settings, state.now)),
        declared(
            "no-output-delta", "A measured session shows no material output delta",
            lambda state: session_activity_findings(
                state.activity_samples, now=state.now, assess=state.activity_assessor)),
        declared(
            "load", "Board load exceeds its declared window thresholds",
            lambda state: _load_findings(state.eligible, state.settings, state.now)),
        declared(
            "logical-conflict", "A quarantined logical message hides an obligation or close",
            lambda state: _logical_conflict_findings(state.conflicts, state.settings)),
        declared(
            "merge-without-review", "A merge landed without an accepting review",
            lambda state: _merge_findings(state.observations, state.settings)),
        declared(
            "moved-dependency", "A canonical dependency moved without its consumers",
            lambda state: _moved_dependency_findings(
                state.canonical_dependencies, state.settings)),
    )


def board_health(observations, settings, *, now=None, expected_run=None,
                 logical_board=None, canonical_dependencies=None, tick_receipts=None,
                 activity_samples=(), activity_assessor=None):
    """Roster plus findings for one normalised board observation.

    Inadmissible observations (HB-2a classification boundaries, a run other
    than ``expected_run`` when given, or timestamps after the evaluation
    time) never contribute to signals or the roster; they are listed under
    ``diagnostics`` with their classification/reason. ``canonical_dependencies``
    is None when no canonical source was supplied, else the sequence from
    ``dependencies_from_canonical``/``canonical_dependencies``. Without an
    explicit run, only a unique run among admitted, as-of observations may
    establish the scope. Refuse mixed or absent run identity before reducing
    any scheduled execution, obligations, load or roster state. ``tick_receipts``
    is an optional sequence of out-of-band scheduled-slot receipts
    (``read_ledger_receipts``); each is scoped to ``expected_run`` and reconciled
    through the same tick pipeline, so a relay ledger export informs the quiet
    signal with no second slot formula. ``activity_samples`` is an optional
    sequence of ``(subject, health, progress_samples)`` triples and
    ``activity_assessor`` the injected :func:`otto.idle_detection.assess_session_activity`
    detector (the caller supplies it, so this ``packs:boards`` module never
    imports the ``packs:runtime`` one); each sample is run through
    :func:`session_activity_findings` (OTTO-IDLE-1) so a session whose product
    output has stalled adds a ``no-output-delta`` finding -- the one home that
    shapes the detector's verdict, so it is never dead code."""
    # An explicitly supplied invalid identity is not an omitted scope or a
    # valid silent board. Reject it before consuming/filtering observations.
    if expected_run is not None:
        _validate_run_scope(expected_run)
    now = _parse_time(now) if now is not None else datetime.now(timezone.utc)
    diagnostics = []
    eligible = []
    for item in _ordered(observations):
        reason = item.reason
        if not item.eligible:
            reason = reason or item.classification
        elif expected_run is not None and item.message is not None \
                and item.message.run != expected_run:
            reason = f"run {item.message.run!r} does not match {expected_run!r}"
        elif item.observed_at is not None and item.observed_at > now:
            reason = "observed after the evaluation time"
        else:
            eligible.append(item)
            continue
        diagnostics.append({
            "comment_id": item.comment_id, "segment_issue": item.segment_issue,
            "segment_position": item.segment_position,
            "classification": item.classification or "inadmissible",
            "reason": reason, "evidence": item.evidence,
            "payload_digest": item.payload_digest,
            "message_id": item.message.message_id if item.message else None,
            "run": item.message.run if item.message else None})
    # Resolve scope after eligibility and as-of filtering, but before any
    # logical-message, tick or roster reduction. A member declaration is
    # scoped to one run; matching role/session across runs is not identity.
    if expected_run is None:
        runs = {item.message.run for item in eligible if item.message is not None}
        if len(runs) != 1:
            detail = ("multiple eligible runs (" + ", ".join(sorted(runs)) + ")"
                      if runs else "no eligible observations establish a run")
            raise HealthError(f"board health: {detail}; specify --run to evaluate one run")
        expected_run = next(iter(runs))
        _validate_run_scope(expected_run)
    observations, activity, conflicts = _reconcile_logical(eligible, diagnostics)
    members = settings.get("members")
    scope = settings_run_scope(eligible, expected_run=expected_run,
                               logical_board=logical_board)
    receipts = _reconciled_ticks(observations, settings, now, conflicts)
    # Out-of-band receipts (``read_ledger_receipts``) are scoped to the run under
    # evaluation, then reconciled through the *same* pipeline as board ticks, so
    # the quiet signal keeps exactly one slot formula (never a second one).
    ledger = [extra for extra in tick_receipts or ()
              if not (expected_run and extra.message is not None
                      and extra.message.run and extra.message.run != expected_run)]
    if ledger:
        receipts.extend(_reconciled_ticks(ledger, settings, now))
        receipts.sort(key=lambda pair: _order_key(pair[0]))
    for item, tick in receipts:
        if (tick.state in _HISTORICAL_TICK_STATES
                or tick.state in ("unresolved-slot", "unresolved-binding",
                                  "unresolved-schedule-scope")):
            diagnostics.append({
                "comment_id": item.comment_id, "segment_issue": item.segment_issue,
                "segment_position": item.segment_position,
                "classification": tick.state, "reason": {
                    "unresolved-slot": "explicit slot identity has no unique consistent scheduled occurrence",
                    "unresolved-binding": "tick cannot be bound to the declared binding and schedule",
                    "other-binding": "tick belongs to a different or retired binding/schedule",
                    "other-schedule-scope": "tick precedes the declared schedule applicability start",
                    "unresolved-schedule-scope": ("slot ID also has historical use; receipt lacks "
                                                  "an explicit occurrence to establish its scope"),
                }[tick.state],
                "slot_id": tick.slot_id, "binding_id": tick.binding_id,
                "binding_generation": tick.binding_generation,
                "schedule_version": tick.schedule_version, "evidence": item.evidence,
                "scheduled_for": tick.scheduled_for.isoformat() if tick.scheduled_for else None,
                "tick_started_at": tick.started_at.isoformat() if tick.started_at else None,
                "payload_digest": item.payload_digest,
                "message_id": item.message.message_id, "run": item.message.run})
    # One declared ``checks`` registry over this board state; every finding is
    # produced by ``checks.evaluate`` over it, so there is no second engine.
    state = BoardState(
        observations=tuple(observations), eligible=tuple(eligible),
        settings=settings, now=now, scope=scope, conflicts=tuple(conflicts),
        receipts=tuple(receipts), canonical_dependencies=canonical_dependencies,
        activity_samples=tuple(activity_samples),
        activity_assessor=activity_assessor)
    findings = [finding for _check_id, finding
                in checks.evaluate(state, health_checks(state))]
    findings.sort(key=lambda f: (f.signal, f.subject))
    signal_coverage = _signal_coverage(
        findings, eligible, settings, canonical_dependencies,
        activity_measured=bool(state.activity_samples and activity_assessor is not None))
    return {"schema": 1, "observed_at": now.isoformat(),
            "settings": {name: {"value": settings.get(name), "source": settings.source(name)}
                         for name in sorted(settings.values)},
            "scope": scope,
            "coverage": "complete" if not conflicts and all(
                o.observed_at is not None for o in eligible) else "partial",
            "signal_coverage": signal_coverage,
            "unevaluable_signals": [name for name in SIGNAL_NAMES
                                    if signal_coverage[name]["state"] == "unevaluable"],
            "diagnostics": sorted(diagnostics, key=lambda d: (d["segment_position"], d["comment_id"])),
            "signals": {name: signal_coverage[name]["findings"]
                        for name in SIGNAL_NAMES},
            "roster": build_roster(members, observations, settings, now,
                                   expected_run=expected_run,
                                   logical_board=logical_board,
                                   activity_observations=activity,
                                   tick_receipts=receipts),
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
    # Preserve HB-2a's classification/reason verbatim. board_health keeps
    # inadmissible observations as diagnostics only; recipient-relative
    # verdicts for same-run messages to other participants stay eligible.
    positions = {issue: position for position, issue in enumerate(result.segments)}
    if len(positions) != len(result.segments) or any(
            m.segment_issue not in positions for m in result.messages):
        raise HealthError("reader returned inconsistent continuation segments")
    observations = [ObservedMessage(
        message=m.message, comment_id=m.comment_id,
        segment_position=positions[m.segment_issue],
        segment_issue=m.segment_issue, author=m.author,
        observed_at=None, url=m.url, body=m.body,
        classification=m.classification, reason=m.reason, payload_digest=m.digest)
        for m in result.messages]
    return observations, result.cache_stats


def load_fixture(path, *, extra_types=None):
    """Timestamped fixture board in declared continuation order.

    Segment positions are explicit when supplied, otherwise the first
    appearance of a segment in the JSON array establishes its position.
    """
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
        tick = item.get("tick", {})
        tick_invalid = not isinstance(tick, dict)
        if tick_invalid:
            tick = {}

        def tick_field(nested, flat, parse=_parse_time, *, nested_aliases=()):
            # Preserve explicit malformed or contradictory observations;
            # never use truthiness to discard an empty conflicting value.
            values = []
            nested_keys = (nested, *nested_aliases)
            # Repeated aliases within the same fixture source are
            # ambiguous; equal explicit nested/flat sources may agree.
            invalid = sum(key in tick for key in nested_keys) > 1
            for source, key in (*((tick, key) for key in nested_keys), (item, flat)):
                if key not in source:
                    continue
                try:
                    parsed = parse(source[key])
                    if parsed is None:
                        invalid = True
                    else:
                        values.append(parsed)
                except HealthError:
                    invalid = True
            return (values[0] if values else None,
                    invalid or len(set(values)) > 1)

        started, invalid_start = tick_field("started_at", "tick_started_at",
                                            nested_aliases=("tick_started_at",))
        scheduled, invalid_slot = tick_field("scheduled_for", "scheduled_for")

        def parse_slot_id(value):
            if not isinstance(value, str) or not re.fullmatch(r"\S+", value):
                raise HealthError("fixture slot_id must be a nonempty token")
            return value

        slot_id, invalid_id = tick_field("slot_id", "slot_id", parse_slot_id)
        binding_id, invalid_binding = tick_field("binding_id", "binding_id", _identity_token)
        generation, invalid_generation = tick_field("binding_generation", "binding_generation", _binding_generation)
        version, invalid_version = tick_field("schedule_version", "schedule_version", _identity_token)
        observations.append(ObservedMessage(
            message=message,
            comment_id=int(item.get("comment_id", index + 1)),
            segment_issue=int(item.get("segment_issue", 1)),
            segment_position=item.get("segment_position"),
            author=item.get("author"),
            observed_at=_parse_time(item.get("observed_at")),
            url=item.get("url"), body=message.body,
            tick_started_at=started, scheduled_for=scheduled,
            slot_id=slot_id, payload_digest=_payload_digest(item["message"]),
            binding_id=binding_id, binding_generation=generation, schedule_version=version,
            tick_metadata_invalid=(tick_invalid or invalid_start or invalid_slot or invalid_id),
            binding_metadata_invalid=(invalid_binding or invalid_generation or invalid_version)))
    return _with_segment_order(observations)


#: The relay's ``slot:`` obligation prefix (``slot:<owner>@<scheduled-Z>``); a
#: ``close`` on one is a served scheduled slot (reliability architecture §3.2).
LEDGER_SLOT_PREFIX = "slot:"


def _ledger_field(row, data, name):
    """The first of ``data``/``row`` that declares ``name`` (never a guess)."""
    if name in data:
        return data[name]
    return row.get(name)


def _ledger_receipt(index, row):
    """One served ``slot:`` ledger row as a ``TICK`` observation (or raise)."""
    data = row.get("data")
    data = data if isinstance(data, dict) else {}
    role = _ledger_field(row, data, "role")
    if not isinstance(role, str) or not role.strip():
        raise HealthError(f"ledger line {index}: a slot receipt needs data.role")
    session = _ledger_field(row, data, "session")
    if session is not None and (not isinstance(session, str) or not session.strip()):
        raise HealthError(f"ledger line {index}: session must be a nonempty string")
    run = _ledger_field(row, data, "run")
    if run is None:
        run = ""
    elif not isinstance(run, str):
        raise HealthError(f"ledger line {index}: run must be a string")
    ob = str(row.get("ob") or "")
    scheduled = _parse_time(_ledger_field(row, data, "scheduled_for"))
    if scheduled is None and "@" in ob:
        scheduled = _parse_time(ob.split("@", 1)[1])
    started = _parse_time(row.get("ts"))
    reference = str(row.get("ref") or "")
    message = BoardMessage(
        run=run, message_id=f"ledger:{row.get('id') or index}", from_role=role,
        to_role=role, message_type="TICK", reply_to=None, body="",
        from_session=session, to_session=session)
    # ``observed_at`` is the close time, so a receipt can never read as its own
    # future: the close must not precede the occurrence it serves.
    return ObservedMessage(
        message=message, comment_id=int(row.get("comment_id") or index),
        segment_issue=int(row.get("segment_issue") or 0),
        observed_at=started or scheduled, url=reference or None, body="",
        tick_started_at=started, scheduled_for=scheduled, slot_id=ob,
        binding_id=_ledger_field(row, data, "binding_id"),
        binding_generation=_ledger_field(row, data, "generation"),
        schedule_version=_ledger_field(row, data, "schedule_version"),
        payload_digest=_payload_digest(json.dumps(row, sort_keys=True)))


def read_ledger_receipts(path):
    """Scheduled-slot receipts from one relay ledger export (JSONL), as observations.

    The relay writes one JSON object per line (its ``event`` row: ``ts``, ``ob``,
    ``kind``, ``owner``, ``actor``, ``why``, ``ref``, ``data``). Only a ``close``
    on a ``slot:`` obligation is a *served* slot -- a missed one leaves no row, and
    health's own quiet computation is what makes it visible, so there is no second
    quiet-slot formula here. Each served row becomes a ``TICK`` observation whose
    ``role``/``session``/``run`` (in ``data``) and tick metadata bind it to the
    declared member, so it flows through ``_reconciled_ticks`` into the existing
    ``tick_receipts`` input. A row that cannot be bound (no ``role``) is refused
    rather than silently dropped.
    """
    text = Path(path).read_text(encoding="utf-8")
    observations = []
    for index, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError as exc:
            raise HealthError(f"ledger line {index} is not JSON: {exc}") from exc
        if not isinstance(row, dict):
            raise HealthError(f"ledger line {index} is not an object")
        if (row.get("kind") != "close"
                or not str(row.get("ob") or "").startswith(LEDGER_SLOT_PREFIX)):
            continue
        observations.append(_ledger_receipt(index, row))
    return _with_segment_order(observations)


def render_report(report):
    lines = [f"board health ({report['scope']}): {len(report['findings'])} finding(s); "
             f"coverage: {report['coverage']}; observed at {report['observed_at']}"]
    signal_coverage = report.get("signal_coverage") or {}
    if signal_coverage:
        lines.append("signal coverage: " + "; ".join(
            f"{name}={signal_coverage[name]['state']}"
            f" ({signal_coverage[name]['coverage']})"
            for name in SIGNAL_NAMES if name in signal_coverage))
    lines.append("roster (who runs where):")
    if not report["roster"]:
        lines.append("- none declared or observed")
    for entry in report["roster"]:
        lines.append(
            f"- {entry['subject']} host={entry['host']} "
            f"custody={entry.get('custody', 'unknown')} "
            f"binding={entry['binding_generation'] or 'unknown'} "
            f"binding_id={entry['binding_id'] or 'unknown'} "
            f"schedule_version={entry['schedule_version'] or 'unknown'} "
            f"schedule_applicable_from={entry.get('schedule_applicable_from') or 'unknown'} "
            f"last_post={entry['last_post_at'] or entry['last_comment_id'] or 'never'} "
            f"run={','.join(entry['runs']) or 'unknown'} "
            f"board={','.join(entry['boards']) or 'unknown'} "
            f"target_activity={entry.get('last_target_activity_at') or 'unknown'} "
            f"controller_heartbeat={entry.get('last_controller_heartbeat_at') or 'unknown'} "
            f"last_tick={entry.get('last_tick_at') or 'unknown'} "
            f"last_tick_slot={entry.get('last_tick_slot_id') or 'unknown'} "
            f"last_tick_binding={entry.get('last_tick_binding_id') or 'unknown'} "
            f"last_tick_generation={entry.get('last_tick_binding_generation') or 'unknown'} "
            f"last_tick_schedule_version={entry.get('last_tick_schedule_version') or 'unknown'} "
            f"last_tick_scheduled_for={entry.get('last_tick_scheduled_for') or 'unknown'} "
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
    if report.get("diagnostics"):
        lines.append("observation diagnostics:")
        for item in report["diagnostics"]:
            identity = "".join(f" {label}={item[name]}" for label, name in (
                ("slot", "slot_id"), ("binding", "binding_id"),
                ("generation", "binding_generation"), ("schedule", "schedule_version"))
                if item.get(name) is not None)
            lines.append(f"- [{item['classification']}] {item['evidence']}{identity}: "
                         f"{item['reason']}")
    return "\n".join(lines) + "\n"


def add_arguments(parser):
    parser.add_argument("--repo", help="owner/name (live board mode)")
    parser.add_argument("--issue", type=int, help="root board issue number")
    parser.add_argument("--run", help="expected run in the board envelope; required for live "
                        "reads or fixtures without exactly one eligible run")
    parser.add_argument("--board", help="logical board id, when the chain declares one")
    parser.add_argument("--cache-dir", type=Path,
                        help="conditional-request cache directory (live mode)")
    parser.add_argument("--trusted-author", action="append",
                        help="allowlisted GitHub login; repeat as needed")
    parser.add_argument("--fixture", type=Path,
                        help="JSON fixture board with observed_at times (offline mode)")
    parser.add_argument("--settings", type=Path,
                        help="JSON health settings overriding the in-module defaults")
    parser.add_argument("--now", help="ISO 8601 evaluation time (default: now, UTC)")
    parser.add_argument("--tick-receipts", type=Path,
                        help="relay ledger export (JSONL) whose served slot: "
                             "obligations are read as scheduled-slot receipts")
    parser.add_argument("--json", action="store_true")


def run_health_command(args):
    expected_run = getattr(args, "run", None)
    if expected_run is not None:
        _validate_run_scope(expected_run)
    root = getattr(args, "root", None)
    if root is not None and not Path(root).is_dir():
        # A ``--root`` that does not exist would otherwise be read as a workspace
        # declaring no board types of its own, silently dropping the declared
        # types its boards post with instead of naming the missing directory.
        raise HealthError(f"workspace root is not an existing directory: {root}")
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
        reader = default_board_reader(cache_dir=args.cache_dir,
                                      repository=args.repo,
                                      cwd=getattr(args, "root", None))
        observations, cache_stats = collect_from_board(
            reader, repository=args.repo, root_issue=args.issue, run=args.run,
            logical_board=args.board, extra_types=extra_types,
            trusted_authors=args.trusted_author)
    # Moved dependencies come from current canonical records when the root
    # is a loadable workspace; otherwise the signal stays unevaluable.
    dependencies = canonical_dependencies(args.root)
    receipts = (read_ledger_receipts(args.tick_receipts)
                if getattr(args, "tick_receipts", None) is not None else None)
    report = board_health(observations, settings, now=args.now,
                          expected_run=expected_run,
                          logical_board=getattr(args, "board", None),
                          canonical_dependencies=dependencies,
                          tick_receipts=receipts)
    if cache_stats is not None:
        report["cache"] = cache_stats
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(render_report(report), end="")
        if cache_stats is not None:
            print(f"cache: requests={cache_stats['requests']} "
                  f"hits={cache_stats['cache_hits']} misses={cache_stats['cache_misses']}")
    # Nonzero when any finding exists -- including unevaluable load, which
    # is reported as a finding -- and never healthy on unevaluable load.
    load_state = report["signal_coverage"]["load"]["state"]
    return 1 if report["findings"] or load_state == "unevaluable" else 0
