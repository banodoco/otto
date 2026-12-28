"""SR-1: read-only task and session history index.

The index is rebuilt from durable evidence: versioned archive manifests
(one manifest version per run attempt) and the private HB-5 usage store.
It maps versioned archive references and HB-5 invocation IDs to attempts
so a replacement can find a task's root, children and attempts across
machines after the original worker is gone.

The usage store is read as one mixed v1/v2 stream (``otto/usage.py``): a v1
row joins by ``invocation_id``/``run``/``task``/``host_binding`` exactly as
before, and a v2 row joins by the same fields while also carrying the placement
(``project``, ``lane``, ``agent_type``) the fleet reader needs. v1 semantics
are unchanged: a v1-only history reports exactly what it always did.

The index holds references only. Transcripts, prompts, patches, provider
receipts and raw token counts stay in their private stores; the index
never copies them. A lookup is read-only and refuses an ambiguous match
rather than guessing which task, attempt or generation to resume.

Inventory and design rationale live in ``tests/test_session_index.py``.
"""
from dataclasses import dataclass
from pathlib import Path
import json
import re
import sys

from .. import usage as usage_module


SCHEMA = 1
SUPPORTED_MANIFEST_VERSIONS = (1,)

#: The v2 leaf row's placement, rolled up beside the v1 grouping fields. A v1
#: row carries none of them, so the rollup appears only for a mixed or v2 store.
_PLACEMENT_KEYS = ("agent_type", "lane", "project")

_ISSUE_URL = re.compile(
    r"^https?://github\.com/(?P<repo>[^/\s]+/[^/\s]+)/issues/"
    r"(?P<number>\d+)/?(?:[#?].*)?$")
_ISSUE_SHORT = re.compile(r"^(?P<repo>[^/\s#]+/[^/\s#]+)#(?P<number>\d+)$")
_OWNER_REPO = re.compile(r"^[^/\s]+/[^/\s]+$")


class SessionIndexError(ValueError):
    """A malformed manifest, unusable index or ambiguous lookup."""


def parse_board_url(value):
    """Parse a GitHub issue URL or ``owner/repo#number`` into ``(repo, number)``."""
    text = (value or "").strip()
    match = _ISSUE_URL.match(text) or _ISSUE_SHORT.match(text)
    if not match:
        raise SessionIndexError(
            "board reference must be a GitHub issue URL or owner/repo#number: "
            f"{value!r}")
    return match.group("repo"), int(match.group("number"))


def _normalise_issue(value):
    if value is None:
        return None, None
    if isinstance(value, dict):
        repo = value.get("repo") or value.get("repository")
        number = value.get("number", value.get("issue"))
        if not isinstance(repo, str) or not _OWNER_REPO.match(repo.strip()):
            raise SessionIndexError(f"manifest issue.repo must be owner/repo: {repo!r}")
        if isinstance(number, bool) or not isinstance(number, int) or number < 1:
            raise SessionIndexError(
                f"manifest issue.number must be a positive integer: {number!r}")
        return repo.strip(), number
    if isinstance(value, str):
        try:
            return parse_board_url(value)
        except SessionIndexError as exc:
            raise SessionIndexError(f"manifest issue: {exc}") from None
    raise SessionIndexError(
        f"manifest issue must be an object, URL or owner/repo#number: {value!r}")


def _required_text(manifest, name):
    value = manifest.get(name)
    if not isinstance(value, str) or not value.strip():
        raise SessionIndexError(f"manifest field {name} must be a non-empty string")
    if any(ord(char) < 32 for char in value):
        raise SessionIndexError(f"manifest field {name} contains control characters")
    return value.strip()


def _optional_text(manifest, name):
    value = manifest.get(name)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise SessionIndexError(
            f"manifest field {name} must be a string or integer when present")
    text = str(value).strip()
    if not text:
        raise SessionIndexError(f"manifest field {name} must be non-empty when present")
    return text


def _integer(manifest, name, *, minimum=0, required=False):
    value = manifest.get(name)
    if value is None:
        if required:
            raise SessionIndexError(f"manifest field {name} is required")
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise SessionIndexError(
            f"manifest field {name} must be an integer >= {minimum}")
    return value


def _string_list(manifest, name):
    value = manifest.get(name, [])
    if value is None:
        return []
    if not isinstance(value, list) or any(
            not isinstance(item, str) or not item.strip() for item in value):
        raise SessionIndexError(
            f"manifest field {name} must be a list of non-empty strings")
    return [item.strip() for item in value]


def _turns(manifest):
    """Return the normalised model-use records inside one manifest.

    Each record is one observed invocation ("turn") with its launch, requested
    and observed binding, retries and fallback changes. The append-only file a
    writer uploads may replay or reorder these records; ordering and
    deduplication happen once the attempt identity is known.
    """
    value = manifest.get("turns", [])
    if value is None:
        return []
    if not isinstance(value, list):
        raise SessionIndexError("manifest field turns must be a list")
    turns = []
    for index, item in enumerate(value):
        if not isinstance(item, dict):
            raise SessionIndexError("each manifest turn must be an object")
        event_id = item.get("event_id")
        if not isinstance(event_id, str) or not event_id.strip():
            raise SessionIndexError("manifest turn needs a non-empty event_id")
        turn = item.get("turn", index)
        if isinstance(turn, bool) or not isinstance(turn, int) or turn < 0:
            raise SessionIndexError("manifest turn.turn must be a non-negative integer")
        retries = item.get("retries", 0)
        if isinstance(retries, bool) or not isinstance(retries, int) or retries < 0:
            raise SessionIndexError("manifest turn.retries must be a non-negative integer")
        turns.append({
            "event_id": event_id.strip(),
            "turn": turn,
            "invocation_id": _optional_text(item, "invocation_id"),
            "launch_id": _optional_text(item, "launch_id"),
            "requested_provider": _optional_text(item, "requested_provider"),
            "requested_model": _optional_text(item, "requested_model"),
            "resolved_model": _optional_text(item, "resolved_model"),
            "observed_provider": _optional_text(item, "observed_provider"),
            "observed_model": _optional_text(item, "observed_model"),
            "observed_alias": _optional_text(item, "observed_alias"),
            "effort": _optional_text(item, "effort"),
            "retries": retries,
            "fallbacks": _string_list(item, "fallbacks"),
            "status": _optional_text(item, "status") or "unknown",
            "started_at": _optional_text(item, "started_at"),
            "ended_at": _optional_text(item, "ended_at"),
            "supersedes": _optional_text(item, "supersedes"),
        })
    return turns


def validate_manifest(manifest):
    """Return the normalised manifest subset SR-1 consumes, or raise."""
    if not isinstance(manifest, dict):
        raise SessionIndexError("manifest must be a JSON object")
    version = _integer(manifest, "manifest_version", minimum=1, required=True)
    if version not in SUPPORTED_MANIFEST_VERSIONS:
        raise SessionIndexError(f"unsupported manifest_version {version}")
    sequence = _integer(manifest, "sequence", minimum=0, required=True)
    run = _required_text(manifest, "run")
    task = _required_text(manifest, "task")
    attempt_id = manifest.get("attempt_id") or manifest.get("launch_id")
    if not isinstance(attempt_id, str) or not attempt_id.strip():
        raise SessionIndexError("manifest needs attempt_id or launch_id")
    attempt_id = attempt_id.strip()
    repo, issue = _normalise_issue(manifest.get("issue"))
    return {
        "manifest_version": version,
        "sequence": sequence,
        "attempt_id": attempt_id,
        "run": run,
        "task": task,
        "repo": repo,
        "issue": issue,
        "host": _optional_text(manifest, "host"),
        "host_binding": _optional_text(manifest, "host_binding"),
        "workspace": _optional_text(manifest, "workspace"),
        "generation": _integer(manifest, "generation", minimum=0),
        "launch_id": _optional_text(manifest, "launch_id") or attempt_id,
        "parent_launch_id": _optional_text(manifest, "parent_launch_id"),
        "predecessor": _optional_text(manifest, "predecessor"),
        "root_id": _optional_text(manifest, "root_id"),
        "parent_session": _optional_text(manifest, "parent_session"),
        "session": _optional_text(manifest, "session"),
        "name": _optional_text(manifest, "name"),
        "slot": _optional_text(manifest, "slot"),
        "spawn_call": _optional_text(manifest, "spawn_call"),
        "reason": _optional_text(manifest, "reason"),
        "route": _optional_text(manifest, "route"),
        "brief_digest": _optional_text(manifest, "brief_digest"),
        "status": _optional_text(manifest, "status") or "unknown",
        "dispatcher": _optional_text(manifest, "dispatcher"),
        "grant": _optional_text(manifest, "grant"),
        "machine": _optional_text(manifest, "machine"),
        "started_at": _optional_text(manifest, "started_at"),
        "ended_at": _optional_text(manifest, "ended_at"),
        "requested_model": _optional_text(manifest, "requested_model"),
        "observed_model": _optional_text(manifest, "observed_model"),
        "uploaded_at": _optional_text(manifest, "uploaded_at"),
        "last_verified_upload": _optional_text(manifest, "last_verified_upload"),
        "digest": _optional_text(manifest, "digest"),
        "missing": _string_list(manifest, "missing"),
        "invocations": _string_list(manifest, "invocations"),
        "turns": _turns(manifest),
    }


def load_manifests(path):
    """Read versioned manifests from a JSON file or a directory.

    Returns ``(entries, errors)`` where each entry is ``(source, manifest)``.
    A directory is read in sorted path order; each ``*.json`` file is one
    manifest object or a list of them.
    """
    path = Path(path)
    if path.is_dir():
        files = sorted(item for item in path.rglob("*.json") if item.is_file())
    elif path.is_file():
        files = [path]
    else:
        return [], [f"manifest source not found: {path}"]
    entries, errors = [], []
    for file in files:
        try:
            text = file.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            errors.append(f"{file}: cannot read manifest: {exc}")
            continue
        try:
            data = json.loads(text)
        except ValueError as exc:
            errors.append(f"{file}: invalid JSON: {exc}")
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            entries.append((str(file), item))
    return entries, errors


def dedupe_usage(events, *, source="<usage>"):
    """Return ``(effective_events, errors)`` with each invocation counted once.

    An identical retry (same ``event_id``) is a duplicate and is dropped. A
    correction supersedes its invocation's current event; the latest event in
    the chain is effective. A conflicting or dangling correction excludes the
    invocation and is reported instead of silently double-counting it.
    """
    by_event, order = {}, []
    for event in events:
        event_id = event.get("event_id")
        if event_id in by_event:
            continue
        by_event[event_id] = event
        order.append(event_id)
    effective, tainted, errors = {}, set(), []
    for event_id in order:
        event = by_event[event_id]
        invocation = event.get("invocation_id")
        if invocation in tainted:
            continue
        head = effective.get(invocation)
        if head is None:
            if event.get("supersedes") is not None:
                errors.append(
                    f"{source}: correction for invocation {invocation} "
                    "supersedes an unknown event; excluded")
                tainted.add(invocation)
            else:
                effective[invocation] = event
        elif event.get("supersedes") == head.get("event_id"):
            effective[invocation] = event
        else:
            errors.append(
                f"{source}: event for invocation {invocation} does not "
                "supersede the current event and is not an identical retry; "
                "excluded")
            tainted.add(invocation)
            effective.pop(invocation, None)
    return list(effective.values()), errors


def _format_usage_error(error):
    if isinstance(error, dict):
        location = error.get("location") or error.get("path") or "<usage>"
        return f"{location}: {error.get('message', 'invalid usage record')}"
    return str(error)


def dedupe_turns(turns, *, default_launch=None):
    """Return ``(effective_turns, errors)`` with each model-use turn counted once.

    A replayed ``event_id`` is dropped. A correction supersedes the current
    record for the same launch and turn. Overlapping retries that agree on
    neither are reported and excluded rather than counted twice.
    """
    by_event, order = {}, []
    for turn in turns:
        event_id = turn["event_id"]
        if event_id in by_event:
            continue
        by_event[event_id] = turn
        order.append(event_id)
    effective, tainted, errors = {}, set(), []
    for event_id in order:
        turn = by_event[event_id]
        launch = turn["launch_id"]
        if launch is not None and default_launch is not None and launch != default_launch:
            errors.append(
                f"turn {event_id} belongs to launch {launch}, not the enclosing "
                f"launch {default_launch}; excluded")
            continue
        key = (launch or default_launch, turn["turn"])
        if key in tainted:
            continue
        head = effective.get(key)
        if head is None:
            if turn["supersedes"] is not None:
                errors.append(
                    f"turn correction {event_id} supersedes an unknown event; excluded")
                tainted.add(key)
            else:
                effective[key] = turn
        elif turn["supersedes"] == head["event_id"]:
            effective[key] = turn
        else:
            errors.append(
                f"overlapping turn {event_id} for launch {key[0]} turn {key[1]} "
                "does not supersede the current record; excluded")
            tainted.add(key)
            effective.pop(key, None)
    return list(effective.values()), errors


def _turn_sort_key(record):
    return (record["turn"], record["started_at"] or "", record["event_id"])


def _model_turn(record, default_launch):
    return ModelTurn(
        turn=record["turn"],
        event_id=record["event_id"],
        launch_id=record["launch_id"] or default_launch,
        invocation_id=record["invocation_id"],
        requested_provider=record["requested_provider"],
        requested_model=record["requested_model"],
        resolved_model=record["resolved_model"],
        observed_provider=record["observed_provider"],
        observed_model=record["observed_model"],
        observed_alias=record["observed_alias"],
        effort=record["effort"],
        retries=record["retries"],
        fallbacks=tuple(record["fallbacks"]),
        status=record["status"],
        started_at=record["started_at"],
        ended_at=record["ended_at"],
    )


@dataclass(frozen=True)
class ArchiveRef:
    """One versioned archive manifest reference for an attempt."""

    attempt_id: str
    manifest_version: int
    sequence: int
    digest: str | None
    uploaded_at: str | None
    last_verified_upload: str | None
    missing: tuple[str, ...]

    def to_dict(self):
        return {
            "attempt_id": self.attempt_id,
            "manifest_version": self.manifest_version,
            "sequence": self.sequence,
            "digest": self.digest,
            "uploaded_at": self.uploaded_at,
            "last_verified_upload": self.last_verified_upload,
            "missing": list(self.missing),
        }


@dataclass(frozen=True)
class ModelTurn:
    """One observed model invocation attached to a launch."""

    turn: int
    event_id: str
    launch_id: str
    invocation_id: str | None
    requested_provider: str | None
    requested_model: str | None
    resolved_model: str | None
    observed_provider: str | None
    observed_model: str | None
    observed_alias: str | None
    effort: str | None
    retries: int
    fallbacks: tuple[str, ...]
    status: str
    started_at: str | None
    ended_at: str | None

    @property
    def requested(self):
        """The model the route asked for; a resolved binding wins."""
        return self.resolved_model or self.requested_model

    @property
    def observed(self):
        """The model the provider reported, or ``None`` when unknown."""
        return self.observed_model

    @property
    def provider_fallback(self):
        """True when the observed provider differs from the requested one."""
        if self.fallbacks:
            return True
        return (self.requested_provider is not None
                and self.observed_provider is not None
                and self.requested_provider != self.observed_provider)

    @property
    def observed_unknown(self):
        """True when only an alias was reported; upstream identity is unknown."""
        return self.observed_model is None

    def to_dict(self):
        return {
            "turn": self.turn,
            "event_id": self.event_id,
            "launch_id": self.launch_id,
            "invocation_id": self.invocation_id,
            "requested_provider": self.requested_provider,
            "requested_model": self.requested_model,
            "resolved_model": self.resolved_model,
            "requested": self.requested,
            "observed_provider": self.observed_provider,
            "observed": self.observed,
            "observed_alias": self.observed_alias,
            "observed_unknown": self.observed_unknown,
            "provider_fallback": self.provider_fallback,
            "effort": self.effort,
            "retries": self.retries,
            "fallbacks": list(self.fallbacks),
            "status": self.status,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
        }


@dataclass(frozen=True)
class Attempt:
    """One run attempt, rebuilt from its manifest versions."""

    attempt_id: str
    run: str
    task: str
    repo: str | None
    issue: int | None
    host: str | None
    host_binding: str | None
    workspace: str | None
    generation: int | None
    launch_id: str
    parent_launch_id: str | None
    predecessor: str | None
    root_id: str | None
    session: str | None
    name: str | None
    slot: str | None
    spawn_call: str | None
    status: str
    requested_model: str | None
    observed_model: str | None
    parent_session: str | None
    reason: str | None
    route: str | None
    brief_digest: str | None
    dispatcher: str | None
    grant: str | None
    machine: str | None
    started_at: str | None
    ended_at: str | None
    archive_refs: tuple[ArchiveRef, ...]
    invocation_ids: tuple[str, ...]
    missing: tuple[str, ...]
    turns: tuple[ModelTurn, ...] = ()

    @property
    def complete(self):
        return self.status == "complete" and not self.missing and bool(self.archive_refs)

    def to_dict(self):
        return {
            "attempt_id": self.attempt_id,
            "run": self.run,
            "task": self.task,
            "repo": self.repo,
            "issue": self.issue,
            "host": self.host,
            "host_binding": self.host_binding,
            "workspace": self.workspace,
            "generation": self.generation,
            "launch_id": self.launch_id,
            "parent_launch_id": self.parent_launch_id,
            "predecessor": self.predecessor,
            "root_id": self.root_id,
            "session": self.session,
            "parent_session": self.parent_session,
            "name": self.name,
            "slot": self.slot,
            "spawn_call": self.spawn_call,
            "reason": self.reason,
            "route": self.route,
            "brief_digest": self.brief_digest,
            "status": self.status,
            "dispatcher": self.dispatcher,
            "grant": self.grant,
            "machine": self.machine,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "requested_model": self.requested_model,
            "observed_model": self.observed_model,
            "manifest_versions": len(self.archive_refs),
            "archive_refs": [ref.to_dict() for ref in self.archive_refs],
            "invocation_ids": list(self.invocation_ids),
            "missing": list(self.missing),
            "turns": [turn.to_dict() for turn in self.turns],
        }


def _attempt_sort_key(attempt):
    latest = max((ref.sequence for ref in attempt.archive_refs), default=-1)
    generation = attempt.generation if attempt.generation is not None else -1
    return (attempt.run, attempt.task, generation, latest, attempt.attempt_id)


def _join_candidates(identities, event):
    run = event.get("run")
    task = event.get("task")
    binding = event.get("host_binding")
    candidates = set()
    for attempt_id, identity in identities.items():
        if identity["run"] != run or identity["task"] != task:
            continue
        if binding is not None and identity["host_binding"] not in (None, binding):
            continue
        candidates.add(attempt_id)
    return candidates


class SessionIndex:
    """A rebuildable, read-only map from references to attempts."""

    def __init__(self, attempts, receipts, unattached, ambiguous,
                 missing_receipts, errors):
        self.attempts = tuple(attempts)
        self.receipts = dict(receipts)
        self.unattached = tuple(unattached)
        self.ambiguous = tuple(ambiguous)
        self.missing_receipts = tuple(missing_receipts)
        self.errors = tuple(errors)
        self._by_id = {attempt.attempt_id: attempt for attempt in self.attempts}
        self._ref_index = {}
        self._inv_index = {}
        for attempt in self.attempts:
            for ref in attempt.archive_refs:
                self._ref_index[
                    (ref.attempt_id, ref.manifest_version, ref.sequence)] = attempt.attempt_id
            for invocation in attempt.invocation_ids:
                self._inv_index[invocation] = attempt.attempt_id

    def attempt_for_invocation(self, invocation_id):
        owner = self._inv_index.get(invocation_id)
        return self._by_id.get(owner) if owner else None

    def attempt_for_archive_ref(self, attempt_id, manifest_version, sequence):
        owner = self._ref_index.get((attempt_id, manifest_version, sequence))
        return self._by_id.get(owner) if owner else None


def build_index(manifest_entries, usage_events=(), *, usage_errors=()):
    """Rebuild a :class:`SessionIndex` from manifests and HB-5 events."""
    errors = [_format_usage_error(error) for error in usage_errors]
    normalised = []
    for entry in manifest_entries:
        if isinstance(entry, tuple) and len(entry) == 2:
            source, manifest = entry
        else:
            source, manifest = "<manifest>", entry
        try:
            normalised.append((source, validate_manifest(manifest)))
        except SessionIndexError as exc:
            errors.append(f"{source}: {exc}")
    groups = {}
    for source, item in normalised:
        groups.setdefault(item["attempt_id"], []).append((source, item))
    identities = {}
    rejected = []
    for attempt_id, records in groups.items():
        identity = {(item["run"], item["task"], item["repo"], item["issue"])
                    for _source, item in records}
        sequences = [item["sequence"] for _source, item in records]
        if len(identity) != 1 or len(sequences) != len(set(sequences)):
            errors.append(f"conflicting manifest identity or sequence for attempt {attempt_id}")
            rejected.append(attempt_id)
            continue
        records.sort(key=lambda pair: pair[1]["sequence"])
        identities[attempt_id] = records[-1][1]
    for attempt_id in rejected:
        del groups[attempt_id]

    declared = {}
    for attempt_id, records in groups.items():
        for _source, item in records:
            for invocation in item["invocations"]:
                declared.setdefault(invocation, set()).add(attempt_id)

    effective, dedup_errors = dedupe_usage(usage_events)
    errors.extend(dedup_errors)

    owners, receipts, unattached, ambiguous = {}, {}, [], []
    for invocation, attempt_ids in declared.items():
        if len(attempt_ids) == 1:
            owners[invocation] = next(iter(attempt_ids))
        else:
            ambiguous.append((invocation, tuple(sorted(attempt_ids))))
    for event in effective:
        invocation = event["invocation_id"]
        receipts[invocation] = event
        if invocation in owners:
            identity = identities[owners[invocation]]
            if (event.get("run") != identity["run"] or event.get("task") != identity["task"]
                    or (event.get("host_binding") and identity["host_binding"]
                        and event["host_binding"] != identity["host_binding"])):
                errors.append(f"usage identity conflicts with manifest for invocation {invocation}")
                del owners[invocation]
                ambiguous.append((invocation, ()))
            continue
        if any(inv == invocation for inv, _ in ambiguous):
            continue
        candidates = _join_candidates(identities, event)
        if not candidates:
            unattached.append(invocation)
        elif len(candidates) > 1:
            ambiguous.append((invocation, tuple(sorted(candidates))))
        else:
            owners[invocation] = next(iter(candidates))

    missing_receipts = sorted(inv for inv in owners if inv not in receipts)

    inv_by_attempt = {attempt_id: set() for attempt_id in identities}
    for invocation, owner in owners.items():
        inv_by_attempt[owner].add(invocation)

    attempts = []
    for attempt_id, identity in identities.items():
        refs, missing = [], []
        for _source, item in groups[attempt_id]:
            refs.append(ArchiveRef(
                attempt_id=attempt_id,
                manifest_version=item["manifest_version"],
                sequence=item["sequence"],
                digest=item["digest"],
                uploaded_at=item["uploaded_at"],
                last_verified_upload=item["last_verified_upload"],
                missing=tuple(item["missing"]),
            ))
            missing.extend(item["missing"])
        refs.sort(key=lambda ref: (ref.manifest_version, ref.sequence))
        turn_records = []
        for _source, item in groups[attempt_id]:
            turn_records.extend(item["turns"])
        effective_turns, turn_errors = dedupe_turns(
            turn_records, default_launch=identity["launch_id"])
        for error in turn_errors:
            errors.append(f"{attempt_id}: {error}")
        effective_turns.sort(key=_turn_sort_key)
        attempts.append(Attempt(
            attempt_id=attempt_id,
            run=identity["run"],
            task=identity["task"],
            repo=identity["repo"],
            issue=identity["issue"],
            host=identity["host"],
            host_binding=identity["host_binding"],
            workspace=identity["workspace"],
            generation=identity["generation"],
            launch_id=identity["launch_id"],
            parent_launch_id=identity["parent_launch_id"],
            predecessor=identity["predecessor"],
            root_id=identity["root_id"],
            session=identity["session"],
            name=identity["name"],
            slot=identity["slot"],
            spawn_call=identity["spawn_call"],
            status=identity["status"],
            requested_model=identity["requested_model"],
            observed_model=identity["observed_model"],
            parent_session=identity["parent_session"],
            reason=identity["reason"],
            route=identity["route"],
            brief_digest=identity["brief_digest"],
            dispatcher=identity["dispatcher"],
            grant=identity["grant"],
            machine=identity["machine"],
            started_at=identity["started_at"],
            ended_at=identity["ended_at"],
            archive_refs=tuple(refs),
            invocation_ids=tuple(sorted(inv_by_attempt[attempt_id])),
            missing=tuple(sorted(set(missing))),
            turns=tuple(_model_turn(record, identity["launch_id"])
                        for record in effective_turns),
        ))
    attempts.sort(key=_attempt_sort_key)
    return SessionIndex(attempts, receipts, unattached, ambiguous,
                        missing_receipts, errors)


@dataclass(frozen=True)
class History:
    """A read-only view of one task's attempts and usage."""

    repo: str | None
    issue: int | None
    run: str | None
    task: str | None
    attempts: tuple[Attempt, ...]
    root_attempt_id: str | None
    children: dict
    receipts: tuple[dict, ...]
    usage: dict
    missing: tuple[str, ...]
    found: bool


def _select_task(candidates, selector):
    task_ids = sorted({attempt.task for attempt in candidates})
    if selector in task_ids:
        return {selector}, None
    prefixed = [task_id for task_id in task_ids if task_id.startswith(selector)]
    if len(prefixed) == 1:
        return {prefixed[0]}, None
    if len(prefixed) > 1:
        return None, (f"ambiguous task {selector!r}; matches: "
                      + ", ".join(prefixed))
    return set(), None


def _tree(attempts):
    by_launch = {attempt.launch_id: attempt.attempt_id for attempt in attempts}
    if len(by_launch) != len(attempts):
        raise SessionIndexError("ambiguous launch identity in task history")
    children, roots = {}, []
    for attempt in attempts:
        parent = attempt.parent_launch_id
        if parent and parent in by_launch:
            children.setdefault(by_launch[parent], []).append(attempt.attempt_id)
        else:
            roots.append(attempt.attempt_id)
    root = None
    for attempt in attempts:
        if attempt.root_id and attempt.root_id == attempt.launch_id:
            root = attempt.attempt_id
            break
    if root is None and roots:
        root = roots[0]
    return root, {key: tuple(value) for key, value in children.items()}


def _attempt_gaps(index, attempt, launch_ids):
    """Evidence gaps recorded for one attempt, without the attempt prefix."""
    gaps = []
    if attempt.parent_launch_id and attempt.parent_launch_id not in launch_ids:
        gaps.append(f"parent launch {attempt.parent_launch_id} has no manifest")
    if attempt.root_id and attempt.root_id not in launch_ids:
        gaps.append(f"root launch {attempt.root_id} has no manifest")
    if attempt.missing:
        gaps.append("manifest reports missing files: " + ", ".join(attempt.missing))
    if not attempt.archive_refs:
        gaps.append("no archive reference")
    for invocation in attempt.invocation_ids:
        if invocation not in index.receipts:
            gaps.append(f"invocation {invocation} has no receipt")
    return gaps


def _missing_evidence(index, attempts):
    launch_ids = {attempt.launch_id for attempt in attempts}
    return tuple(
        f"{attempt.attempt_id}: {gap}"
        for attempt in attempts
        for gap in _attempt_gaps(index, attempt, launch_ids))


def _usage_summary(receipts):
    """The public usage rollup for a resolved history.

    v1 fields are grouped exactly as before. A v2 row additionally carries the
    placement the fleet reader joins on (``project``, ``lane``, ``agent_type``),
    so that rollup is reported *beside* the v1 one — and only when a v2 row is
    present, so a v1-only history reports exactly what it always did.
    """
    by_basis, by_route, by_role = {}, {}, {}
    placement = {}
    tokens = {"input": 0, "output": 0, "total": 0, "unknown": 0}
    for event in receipts:
        basis = event.get("basis") or "unknown"
        by_basis[basis] = by_basis.get(basis, 0) + 1
        route = event.get("route") or "unknown"
        by_route[route] = by_route.get(route, 0) + 1
        role = event.get("role") or "unknown"
        by_role[role] = by_role.get(role, 0) + 1
        if event.get("schema") == usage_module.SCHEMA_V2:
            for name in _PLACEMENT_KEYS:
                value = event.get(name)
                if value:
                    counts = placement.setdefault(name, {})
                    counts[value] = counts.get(value, 0) + 1
        token = event.get("tokens")
        if not token:
            tokens["unknown"] += 1
            continue
        for key in ("input", "output", "total"):
            value = token.get(key)
            if isinstance(value, int) and not isinstance(value, bool):
                tokens[key] += value
    summary = {
        "total_invocations": len(receipts),
        "by_basis": by_basis,
        "by_route": by_route,
        "by_role": by_role,
        "tokens": tokens,
    }
    summary.update({f"by_{name}": counts for name, counts in sorted(placement.items())})
    return summary


def resolve_history(index, *, repo=None, issue=None, run=None, task=None):
    """Resolve a read-only history; refuse an ambiguous match.

    At least one selector is required. ``repo`` and ``issue`` come together
    from a board URL. Several distinct tasks in the result is an ambiguity;
    several attempts for one task is the history, not an ambiguity.
    """
    if repo is None and issue is None and run is None and task is None:
        raise SessionIndexError("a lookup needs a board URL, run or task")
    if (repo is None) != (issue is None):
        raise SessionIndexError("a board lookup needs both a repository and an issue number")
    candidates = list(index.attempts)
    if repo is not None:
        candidates = [attempt for attempt in candidates if attempt.repo == repo]
    if issue is not None:
        candidates = [attempt for attempt in candidates if attempt.issue == issue]
    if run is not None:
        candidates = [attempt for attempt in candidates if attempt.run == run]
    if task is not None:
        selected, error = _select_task(candidates, task)
        if error:
            raise SessionIndexError(error)
        candidates = [attempt for attempt in candidates if attempt.task in selected]
    tasks = sorted({attempt.task for attempt in candidates})
    if len(tasks) > 1:
        raise SessionIndexError(
            "ambiguous lookup: " + ", ".join(tasks)
            + "; narrow it with --run and --task")
    runs = {attempt.run for attempt in candidates}
    if len(runs) > 1:
        raise SessionIndexError("ambiguous run; narrow the lookup with --run")
    boards = {(attempt.repo, attempt.issue) for attempt in candidates
              if attempt.repo is not None or attempt.issue is not None}
    if len(boards) > 1:
        raise SessionIndexError("ambiguous board; narrow the lookup with --board")
    attempts = tuple(candidates)
    root_attempt_id, children = _tree(attempts)
    receipts = tuple(
        index.receipts[invocation]
        for attempt in attempts
        for invocation in attempt.invocation_ids
        if invocation in index.receipts)
    return History(
        repo=repo,
        issue=issue,
        run=run,
        task=tasks[0] if tasks else task,
        attempts=attempts,
        root_attempt_id=root_attempt_id,
        children=children,
        receipts=receipts,
        usage=_usage_summary(receipts),
        missing=_missing_evidence(index, attempts),
        found=bool(attempts),
    )


def _history_payload(history):
    return {
        "schema": SCHEMA,
        "found": history.found,
        "repo": history.repo,
        "issue": history.issue,
        "run": history.run,
        "task": history.task,
        "root_attempt_id": history.root_attempt_id,
        "attempts": [attempt.to_dict() for attempt in history.attempts],
        "children": {key: list(value) for key, value in history.children.items()},
        "usage": history.usage,
        "missing": list(history.missing),
    }


def render_history(history):
    """Render a read-only text history."""
    lines = []
    if not history.found:
        lines.append("no history found for the requested task")
    else:
        lines.append(f"run: {history.run or 'any'}")
        lines.append(f"task: {history.task or 'any'}")
        if history.repo:
            lines.append(f"board: {history.repo}#{history.issue}")
        lines.append(f"attempts: {len(history.attempts)}")
        lines.append(f"root: {history.root_attempt_id or 'unknown'}")
        for attempt in history.attempts:
            generation = attempt.generation if attempt.generation is not None else "unknown"
            lines.append(
                f"- {attempt.attempt_id} [{attempt.status}] "
                f"host={attempt.host or 'unknown'} generation={generation} "
                f"refs={len(attempt.archive_refs)} "
                f"invocations={len(attempt.invocation_ids)}")
            for child in history.children.get(attempt.attempt_id, ()):
                lines.append(f"    child: {child}")
        lines.append(f"usage: {history.usage['total_invocations']} invocation(s)")
        placement = [name for name in _PLACEMENT_KEYS
                     if f"by_{name}" in history.usage]
        for name in placement:
            counts = history.usage[f"by_{name}"]
            lines.append(f"  by {name}: " + ", ".join(
                f"{value} ({count})" for value, count in sorted(counts.items())))
    if history.missing:
        lines.append("missing evidence:")
        for item in history.missing:
            lines.append(f"  - {item}")
    return "\n".join(lines) + "\n"


TERMINAL_STATUSES = frozenset({
    "complete", "completed", "failed", "cancelled", "canceled",
    "abandoned", "lost", "superseded",
})


@dataclass(frozen=True)
class AgentNode:
    """One launch in the agent tree with its model history and gaps."""

    attempt: Attempt
    turns: tuple[ModelTurn, ...]
    parent_attempt_id: str | None
    predecessor_attempt_id: str | None
    children: tuple[str, ...]
    gaps: tuple[str, ...]
    name_reused: bool
    call_reused: bool
    predecessor_overlaps: bool

    @property
    def attempt_id(self):
        return self.attempt.attempt_id

    @property
    def status(self):
        return self.attempt.status

    @property
    def session(self):
        return self.attempt.session

    def to_dict(self):
        attempt = self.attempt
        return {
            "attempt_id": attempt.attempt_id,
            "launch_id": attempt.launch_id,
            "name": attempt.name,
            "slot": attempt.slot,
            "spawn_call": attempt.spawn_call,
            "reason": attempt.reason,
            "route": attempt.route,
            "status": attempt.status,
            "session": attempt.session,
            "parent_session": attempt.parent_session,
            "started_at": attempt.started_at,
            "ended_at": attempt.ended_at,
            "host": attempt.host,
            "generation": attempt.generation,
            "parent_attempt_id": self.parent_attempt_id,
            "parent_launch_id": attempt.parent_launch_id,
            "predecessor": self.predecessor_attempt_id,
            "root_id": attempt.root_id,
            "children": list(self.children),
            "turns": [turn.to_dict() for turn in self.turns],
            "archive_refs": [ref.to_dict() for ref in attempt.archive_refs],
            "gaps": list(self.gaps),
            "name_reused": self.name_reused,
            "call_reused": self.call_reused,
            "predecessor_overlaps": self.predecessor_overlaps,
            "complete": attempt.complete,
        }


@dataclass(frozen=True)
class AgentTree:
    """A read-only agent tree for one task, with its model history."""

    repo: str | None
    issue: int | None
    run: str | None
    task: str | None
    nodes: tuple[AgentNode, ...]
    root_attempt_id: str | None
    starter: dict
    replacements: tuple[tuple[str, str], ...]
    gaps: tuple[str, ...]
    found: bool

    def to_dict(self):
        return {
            "schema": SCHEMA,
            "found": self.found,
            "repo": self.repo,
            "issue": self.issue,
            "run": self.run,
            "task": self.task,
            "root_attempt_id": self.root_attempt_id,
            "starter": dict(self.starter),
            "replacements": [list(item) for item in self.replacements],
            "nodes": [node.to_dict() for node in self.nodes],
            "gaps": list(self.gaps),
        }


def _overlaps(first, second):
    """True when two attempts' recorded intervals intersect.

    Timestamps are ISO-8601 UTC strings, so a lexical comparison orders them.
    A missing end is treated as still open.
    """
    if not first.started_at or not second.started_at:
        return False
    open_end = "9999-12-31T23:59:59Z"
    return (first.started_at < (second.ended_at or open_end)
            and second.started_at < (first.ended_at or open_end))


def _node_gaps(index, attempt, launch_ids, predecessor):
    gaps = list(_attempt_gaps(index, attempt, launch_ids))
    if attempt.session and not attempt.started_at:
        gaps.append("no session start recorded")
    if attempt.session and not attempt.ended_at:
        gaps.append("no session end recorded")
    if attempt.status not in TERMINAL_STATUSES:
        gaps.append(f"non-terminal status: {attempt.status}")
    if attempt.predecessor and predecessor is None:
        gaps.append(f"predecessor {attempt.predecessor} has no manifest")
    if predecessor is not None and attempt.parent_launch_id == predecessor.launch_id:
        gaps.append(
            f"replacement {predecessor.attempt_id} is also recorded as a child")
    if predecessor is not None and _overlaps(attempt, predecessor):
        gaps.append(
            f"overlaps predecessor {predecessor.attempt_id} (retry in flight)")
    return tuple(gaps)


def build_agent_tree(history, index):
    """Rebuild the agent tree and model history for a resolved task."""
    attempts = tuple(history.attempts)
    by_launch = {attempt.launch_id: attempt for attempt in attempts}
    by_id = {attempt.attempt_id: attempt for attempt in attempts}
    launch_ids = set(by_launch)
    name_counts, call_counts = {}, {}
    for attempt in attempts:
        if attempt.name:
            name_counts[attempt.name] = name_counts.get(attempt.name, 0) + 1
        if attempt.spawn_call:
            call_counts[attempt.spawn_call] = call_counts.get(attempt.spawn_call, 0) + 1
    nodes, replacements, gaps = [], [], []
    for attempt in attempts:
        parent = (by_launch.get(attempt.parent_launch_id)
                  if attempt.parent_launch_id else None)
        predecessor = None
        if attempt.predecessor:
            predecessor = (by_launch.get(attempt.predecessor)
                           or by_id.get(attempt.predecessor))
        children = history.children.get(attempt.attempt_id, ())
        node_gaps = _node_gaps(index, attempt, launch_ids, predecessor)
        nodes.append(AgentNode(
            attempt=attempt,
            turns=attempt.turns,
            parent_attempt_id=parent.attempt_id if parent else None,
            predecessor_attempt_id=predecessor.attempt_id if predecessor else None,
            children=tuple(children),
            gaps=node_gaps,
            name_reused=bool(attempt.name) and name_counts[attempt.name] > 1,
            call_reused=(bool(attempt.spawn_call)
                         and call_counts[attempt.spawn_call] > 1),
            predecessor_overlaps=(predecessor is not None
                                  and _overlaps(attempt, predecessor)),
        ))
        gaps.extend(f"{attempt.attempt_id}: {gap}" for gap in node_gaps)
        if predecessor is not None:
            replacements.append((attempt.attempt_id, predecessor.attempt_id))
    root = by_id.get(history.root_attempt_id) if history.root_attempt_id else None
    starter = {
        "attempt_id": root.attempt_id if root else None,
        "launch_id": root.launch_id if root else None,
        "dispatcher": root.dispatcher if root else None,
        "grant": root.grant if root else None,
        "machine": root.machine if root else None,
    }
    return AgentTree(
        repo=history.repo,
        issue=history.issue,
        run=history.run,
        task=history.task,
        nodes=tuple(nodes),
        root_attempt_id=history.root_attempt_id,
        starter=starter,
        replacements=tuple(sorted(replacements)),
        gaps=tuple(gaps),
        found=history.found,
    )


def resolve_agent_tree(index, *, repo=None, issue=None, run=None, task=None):
    """Resolve a board URL, run and task to a read-only agent tree."""
    history = resolve_history(index, repo=repo, issue=issue, run=run, task=task)
    return build_agent_tree(history, index)


def _render_turn(turn):
    requested = turn.requested or "unknown"
    if turn.observed_unknown and turn.observed_alias:
        observed = f"alias:{turn.observed_alias} (upstream unknown)"
    elif turn.observed_unknown:
        observed = "unknown"
    else:
        observed = turn.observed
    parts = [
        f"turn {turn.turn} requested={requested} observed={observed}",
        f"provider={turn.observed_provider or 'unknown'}",
    ]
    if turn.provider_fallback:
        parts.append("provider-fallback")
    if turn.retries:
        parts.append(f"retries={turn.retries}")
    if turn.effort:
        parts.append(f"effort={turn.effort}")
    parts.append(f"status={turn.status}")
    return " ".join(parts)


def render_agent_tree(tree):
    """Render the read-only operator view: the exact tree and model history."""
    if not tree.found:
        return "no history found for the requested task\n"
    lines = []
    lines.append(f"run: {tree.run or 'any'}")
    lines.append(f"task: {tree.task or 'any'}")
    if tree.repo:
        lines.append(f"board: {tree.repo}#{tree.issue}")
    starter = tree.starter
    lines.append(
        f"starter: {starter['attempt_id'] or 'unknown'} "
        f"dispatcher={starter['dispatcher'] or 'unknown'} "
        f"grant={starter['grant'] or 'unknown'} "
        f"machine={starter['machine'] or 'unknown'}")
    lines.append(f"attempts: {len(tree.nodes)}")
    lines.append(f"root: {tree.root_attempt_id or 'unknown'}")
    for node in tree.nodes:
        attempt = node.attempt
        parent = node.parent_attempt_id or attempt.parent_launch_id or "none"
        generation = attempt.generation if attempt.generation is not None else "unknown"
        lines.append(
            f"- {attempt.attempt_id} [{attempt.status}] "
            f"launch={attempt.launch_id} name={attempt.name or 'unknown'} "
            f"call={attempt.spawn_call or 'none'} parent={parent} "
            f"children={','.join(node.children) or 'none'} "
            f"host={attempt.host or 'unknown'} generation={generation}")
        lines.append(
            f"    session={attempt.session or 'none'} "
            f"parent_session={attempt.parent_session or 'none'} "
            f"route={attempt.route or 'unknown'} "
            f"reason={attempt.reason or 'none'} "
            f"brief={attempt.brief_digest or 'none'}")
        if node.parent_attempt_id is None and attempt.parent_launch_id:
            lines.append(
                f"    parent launch {attempt.parent_launch_id} has no manifest")
        if node.predecessor_attempt_id:
            lines.append(f"    replacement for: {node.predecessor_attempt_id}")
        if node.name_reused or node.call_reused:
            lines.append(
                f"    reused identity: name={node.name_reused} "
                f"call={node.call_reused}")
        for turn in node.turns:
            lines.append("    " + _render_turn(turn))
        for gap in node.gaps:
            lines.append(f"    gap: {gap}")
    if tree.replacements:
        lines.append("replacements:")
        for attempt_id, predecessor in tree.replacements:
            lines.append(f"  - {attempt_id} replaces {predecessor}")
    return "\n".join(lines) + "\n"


def render_board_summary(tree):
    """Render the redacted, board-safe summary of an agent tree.

    Status and counts only. No model or provider identity, invocation or
    receipt reference, brief digest, session UUID, prompt or transcript text.
    """
    if not tree.found:
        return "no history found for the requested task\n"
    complete = sum(1 for node in tree.nodes if node.attempt.complete)
    open_nodes = len(tree.nodes) - complete
    helpers = max(len(tree.nodes) - 1, 0)
    retries = len(tree.replacements)
    state = "complete" if open_nodes == 0 and not tree.gaps else "in progress"
    lines = [
        f"**{tree.task or 'task'} · {tree.run or 'run'} · "
        f"{len(tree.nodes)} attempt(s) · {state}**",
        f"Status — {complete} complete, {open_nodes} open; "
        f"{helpers} helper(s); {retries} retry(ies).",
        (f"Gaps — {len(tree.gaps)} item(s) need evidence." if tree.gaps
         else "Gaps — none."),
    ]
    return "\n".join(lines) + "\n"


def _report_index_errors(index):
    if not index.errors:
        return
    sys.stderr.write("index errors:\n")
    for error in index.errors:
        sys.stderr.write(f"  - {error}\n")


def run_session_command(args):
    """``otto session history|tree ...``. Exit 0 resolved, 1 refused, 3 missing."""
    command = getattr(args, "session_command", None)
    if command not in ("history", "tree"):
        raise SessionIndexError(f"unknown session command: {command}")
    entries, load_errors = load_manifests(args.manifests)
    usage_events, usage_errors = [], []
    if args.usage:
        usage_events, usage_errors = usage_module.read_records(args.usage)
    index = build_index(entries, usage_events,
                        usage_errors=list(load_errors) + list(usage_errors))
    repo = issue = None
    if args.board:
        repo, issue = parse_board_url(args.board)
    if command == "history":
        history = resolve_history(index, repo=repo, issue=issue,
                                  run=args.run, task=args.task)
        if args.json:
            payload = _history_payload(history)
            payload["errors"] = list(index.errors)
            payload["unattached"] = list(index.unattached)
            payload["ambiguous"] = [list(item) for item in index.ambiguous]
            print(json.dumps(payload, indent=2, sort_keys=True))
        else:
            sys.stdout.write(render_history(history))
            _report_index_errors(index)
        if index.ambiguous:
            return 1
        if not history.found or index.errors:
            return 3
        return 0
    tree = resolve_agent_tree(index, repo=repo, issue=issue,
                              run=args.run, task=args.task)
    if getattr(args, "summary", False):
        sys.stdout.write(render_board_summary(tree))
    elif args.json:
        payload = tree.to_dict()
        payload["errors"] = list(index.errors)
        payload["unattached"] = list(index.unattached)
        payload["ambiguous"] = [list(item) for item in index.ambiguous]
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        sys.stdout.write(render_agent_tree(tree))
        _report_index_errors(index)
    if index.ambiguous:
        return 1
    if not tree.found or index.errors:
        return 3
    return 0
