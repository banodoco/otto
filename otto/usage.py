"""Private append-only model-usage recorder and public summary (HB-5).

One private event is appended per meaningful invocation. A correction is a
new event that supersedes the invocation's current event; history is never
overwritten. Retrying an identical event (same invocation ID and payload)
is a duplicate and appends nothing, so it cannot inflate counts.

The store is a private JSONL file written under an exclusive lock where the
platform provides one; a single writer owns a store. Provider, model and
override details, evidence references and raw token counts stay in the
private record. The public summary groups invocations by route, role, task
and basis only, never exports those private fields, and reports malformed
or truncated lines as errors with their location instead of presenting an
incomplete ledger as complete. Unknown token usage is reported as unknown,
never as zero.

``runtime-observed`` requires an evidence receipt/reference tied to the
invocation. This module validates that such a reference is present; it does
not authenticate the claim, and a planned route or model setting is never
evidence that an invocation ran.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path


SCHEMA = 1
BASIS_RUNTIME_OBSERVED = "runtime-observed"
BASIS_SELF_REPORTED = "self-reported"
BASES = (BASIS_RUNTIME_OBSERVED, BASIS_SELF_REPORTED)
TOKEN_KEYS = ("input", "output", "total")

# Public grouping fields plus the binding/identity fields every private
# event carries. Provider/model/override are private-only.
REQUIRED_FIELDS = ("invocation_id", "run", "actor", "host_binding",
                   "observed_at", "route", "role", "task", "basis")
OPTIONAL_FIELDS = ("reasoning_effort", "evidence", "tokens",
                   "provider", "model", "override")
EVENT_FIELDS = REQUIRED_FIELDS + OPTIONAL_FIELDS + ("supersedes",)
STORED_FIELDS = EVENT_FIELDS + ("schema", "event_id")


class UsageError(ValueError):
    """A usage record or store condition that must refuse or be reported."""


@dataclass(frozen=True)
class AppendOutcome:
    event: dict
    created: bool


def _text(record, name, *, required=True):
    value = record.get(name)
    if value is None:
        if required:
            raise UsageError(f"usage record: missing field {name}")
        return None
    if not isinstance(value, str) or not value.strip():
        raise UsageError(f"usage record: field {name} must be a non-empty string")
    if any(ord(char) < 32 for char in value):
        raise UsageError(f"usage record: field {name} contains control characters")
    return value.strip()


def _observed_at(record):
    value = _text(record, "observed_at")
    candidate = value[:-1] + "+00:00" if value.endswith(("Z", "z")) else value
    try:
        datetime.fromisoformat(candidate)
    except ValueError:
        raise UsageError(
            f"usage record: observed_at must be an ISO 8601 timestamp: {value!r}") from None
    return value


def _tokens(record):
    value = record.get("tokens")
    if value is None:
        return None
    if not isinstance(value, dict) or not value:
        raise UsageError("usage record: tokens must be a non-empty object")
    unknown = sorted(set(value) - set(TOKEN_KEYS))
    if unknown:
        raise UsageError(f"usage record: unknown token fields: {', '.join(unknown)}")
    result = {}
    for key in TOKEN_KEYS:
        if key not in value:
            continue
        count = value[key]
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise UsageError(f"usage record: tokens.{key} must be a non-negative integer")
        result[key] = count
    return result


def validate_record(record):
    """Return the normalised private record fields, or raise UsageError."""
    if not isinstance(record, dict):
        raise UsageError("usage record must be a JSON object")
    unknown = sorted(set(record) - set(EVENT_FIELDS))
    if unknown:
        raise UsageError(f"usage record: unknown field(s): {', '.join(unknown)}")
    basis = _text(record, "basis")
    if basis not in BASES:
        raise UsageError(
            f"usage record: basis must be one of {', '.join(BASES)}: {basis!r}")
    if basis == BASIS_RUNTIME_OBSERVED and (
            record.get("evidence") is None
            or (isinstance(record.get("evidence"), str)
                and not record.get("evidence").strip())):
        raise UsageError(
            "usage record: runtime-observed basis requires an evidence "
            "receipt/reference tied to the invocation")
    evidence = _text(record, "evidence", required=False)
    supersedes = record.get("supersedes")
    if supersedes is not None:
        if (not isinstance(supersedes, str) or len(supersedes) != 64
                or any(char not in "0123456789abcdef" for char in supersedes)):
            raise UsageError("usage record: supersedes must be a prior event ID")
    normalised = {name: _text(record, name) for name in REQUIRED_FIELDS
                  if name != "observed_at"}
    normalised["observed_at"] = _observed_at(record)
    normalised["reasoning_effort"] = (
        _text(record, "reasoning_effort", required=False) or "unknown")
    normalised["evidence"] = evidence
    normalised["tokens"] = _tokens(record)
    for name in ("provider", "model", "override"):
        normalised[name] = _text(record, name, required=False)
    normalised["supersedes"] = supersedes
    return normalised


def _event_id(normalised):
    canonical = json.dumps(normalised, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False)
    return sha256(canonical.encode("utf-8")).hexdigest()


def make_record(*, invocation_id, run, actor, host_binding, route, role, task,
                basis, observed_at=None, reasoning_effort=None, evidence=None,
                tokens=None, provider=None, model=None, override=None,
                supersedes=None):
    """Build one normalised private usage event ready for append_record."""
    record = {"invocation_id": invocation_id, "run": run, "actor": actor,
              "host_binding": host_binding, "route": route, "role": role,
              "task": task, "basis": basis, "evidence": evidence,
              "tokens": tokens, "provider": provider, "model": model,
              "override": override, "supersedes": supersedes,
              "observed_at": observed_at or datetime.now(timezone.utc).isoformat(),
              "reasoning_effort": reasoning_effort}
    normalised = validate_record(record)
    return {"schema": SCHEMA, "event_id": _event_id(normalised), **normalised}


def _error(path, line, message):
    return {"location": f"{path}:{line}" if line else str(path),
            "path": str(path), "line": line, "message": message}


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise UsageError(f"duplicate key {key}")
        result[key] = value
    return result


def _validate_stored(event):
    if not isinstance(event, dict):
        raise UsageError("usage record must be a JSON object")
    unknown = sorted(set(event) - set(STORED_FIELDS))
    if unknown:
        raise UsageError(f"usage record: unknown field(s): {', '.join(unknown)}")
    missing = sorted(set(STORED_FIELDS) - set(event))
    if missing:
        raise UsageError(f"usage record: missing field(s): {', '.join(missing)}")
    if event["schema"] != SCHEMA or isinstance(event["schema"], bool):
        raise UsageError(f"usage record: unsupported schema {event['schema']!r}")
    normalised = validate_record({name: event[name] for name in EVENT_FIELDS})
    if event["event_id"] != _event_id(normalised):
        raise UsageError("usage record: event_id does not match record content")
    return {"schema": SCHEMA, "event_id": event["event_id"], **normalised}


def _parse_lines(path, lines):
    entries, errors = [], []
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            errors.append(_error(path, number, "usage record is blank"))
            continue
        try:
            parsed = json.loads(line, object_pairs_hook=_unique_pairs)
            entries.append((number, _validate_stored(parsed)))
        except (UsageError, ValueError) as exc:
            errors.append(_error(path, number, str(exc)))
    return entries, errors


def _read_entries(path):
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return [], [_error(path, None, "usage store not found")]
    except (OSError, UnicodeError) as exc:
        return [], [_error(path, None, f"usage store cannot be read: {exc}")]
    entries, errors = _parse_lines(path, text.splitlines())
    if text and not text.endswith("\n") and text.splitlines():
        # A final unterminated line may be truncated; it is already parsed
        # above when complete JSON, so flag the missing terminator itself.
        if not any(error["line"] == len(text.splitlines()) for error in errors):
            errors.append(_error(path, len(text.splitlines()),
                                   "usage record is truncated (no final newline)"))
    return entries, errors


def read_records(path):
    """Return (events, errors); malformed lines keep their location."""
    entries, errors = _read_entries(path)
    return [event for _, event in entries], errors


def _effective(entries, path):
    """Latest superseding event per invocation, plus conflict errors."""
    effective, errors, duplicates = {}, [], 0
    seen_events = set()
    tainted = set()
    for line, event in entries:
        if event["event_id"] in seen_events:
            duplicates += 1
            continue
        seen_events.add(event["event_id"])
        invocation = event["invocation_id"]
        if invocation in tainted:
            continue
        head = effective.get(invocation)
        if head is None:
            if event["supersedes"] is not None:
                errors.append(_error(
                    path, line,
                    f"correction for invocation {invocation} supersedes an "
                    "unknown event; excluded from summary"))
                tainted.add(invocation)
            else:
                effective[invocation] = event
        elif event["supersedes"] == head["event_id"]:
            effective[invocation] = event
        else:
            errors.append(_error(
                path, line,
                f"event for invocation {invocation} does not supersede the "
                "current event and is not an identical retry; invocation "
                "excluded from summary"))
            tainted.add(invocation)
            del effective[invocation]
    return list(effective.values()), errors, duplicates


def _normalise_event(record):
    """Accept a make_record event or a raw record dict; return the event."""
    if not isinstance(record, dict):
        raise UsageError("usage record must be a JSON object")
    candidate = dict(record)
    candidate.pop("schema", None)
    candidate.pop("event_id", None)
    normalised = validate_record(candidate)
    return {"schema": SCHEMA, "event_id": _event_id(normalised), **normalised}


def append_record(path, record):
    """Append one event unless it is an identical retry.

    A new invocation appends directly. A changed payload for a known
    invocation must supersede its current event ID, otherwise it refuses
    and nothing is written. An identical retry returns the stored event
    with created=False and appends nothing.
    """
    path = Path(path)
    event = _normalise_event(record)
    path.parent.mkdir(parents=True, exist_ok=True)
    import os
    descriptor = os.open(path, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o600)
    lock = None
    try:
        try:
            import fcntl
            fcntl.flock(descriptor, fcntl.LOCK_EX)
            lock = fcntl
        except (ImportError, OSError):
            lock = None
        with os.fdopen(os.dup(descriptor), "r+", encoding="utf-8") as stream:
            content = stream.read()
            if content and not content.endswith("\n"):
                line = len(content.splitlines())
                raise UsageError(
                    f"{path}:{line}: usage record is truncated "
                    "(no final newline); refusing to append")
            entries, errors = _parse_lines(path, content.splitlines())
            if errors:
                first = errors[0]
                raise UsageError(
                    f"usage store has a malformed record at {first['location']}: "
                    f"{first['message']}; refusing to append")
            effective, conflicts, _ = _effective(entries, path)
            if conflicts:
                first = conflicts[0]
                raise UsageError(
                    f"usage store has a conflicting record at "
                    f"{first['location']}: {first['message']}; "
                    "refusing to append")
            heads = {item["invocation_id"]: item for item in effective}
            for _, stored in entries:
                if stored["event_id"] == event["event_id"]:
                    return AppendOutcome(stored, created=False)
            head = heads.get(event["invocation_id"])
            if head is not None and event["supersedes"] != head["event_id"]:
                raise UsageError(
                    f"invocation {event['invocation_id']} is already recorded; "
                    "append a correction superseding its current event "
                    f"{head['event_id']} instead of a new record")
            if head is None and event["supersedes"] is not None:
                raise UsageError(
                    f"invocation {event['invocation_id']} has no recorded "
                    "event to supersede")
            line = json.dumps(event, sort_keys=True, separators=(",", ":"),
                              ensure_ascii=False) + "\n"
            stream.seek(0, os.SEEK_END)
            stream.write(line)
            stream.flush()
            os.fsync(stream.fileno())
            return AppendOutcome(event, created=True)
    finally:
        if lock is not None:
            try:
                lock.flock(descriptor, lock.LOCK_UN)
            except OSError:
                pass
        os.close(descriptor)


def _token_summary(events):
    result = {"known_invocations": 0, "unknown_invocations": 0}
    for key in TOKEN_KEYS:
        known = [event["tokens"][key] for event in events
                 if event["tokens"] and key in event["tokens"]]
        if events and len(known) == len(events):
            result[key] = sum(known)
            result[f"{key}_state"] = "complete"
        elif known:
            result[key] = None
            result[f"{key}_state"] = "partial"
        else:
            result[key] = None
            result[f"{key}_state"] = "unknown"
    for event in events:
        if event["tokens"]:
            result["known_invocations"] += 1
        else:
            result["unknown_invocations"] += 1
    return result


def summarize(path):
    """Public summary: route/role/task/basis groups, no private fields."""
    path = Path(path)
    entries, errors = _read_entries(path)
    effective, conflicts, duplicates = _effective(entries, path)
    errors = errors + conflicts
    groups = {}
    for event in effective:
        key = (event["route"], event["role"], event["task"], event["basis"])
        group = groups.setdefault(key, {
            "route": event["route"], "role": event["role"],
            "task": event["task"], "basis": event["basis"],
            "invocations": 0, "effort_known": 0, "effort_unknown": 0})
        group["invocations"] += 1
        if event["reasoning_effort"] == "unknown":
            group["effort_unknown"] += 1
        else:
            group["effort_known"] += 1
    by_basis = {basis: 0 for basis in BASES}
    for event in effective:
        by_basis[event["basis"]] += 1
    return {
        "schema": SCHEMA,
        "coverage": "incomplete" if errors else "complete",
        "errors": errors,
        "total_invocations": len(effective),
        "duplicate_retries_ignored": duplicates,
        "by_basis": by_basis,
        "groups": [groups[key] for key in sorted(groups)],
        "token_counts": _token_summary(effective),
    }


def render_summary(summary):
    lines = [f"model usage: {summary['total_invocations']} invocation(s) "
             f"({summary['by_basis'][BASIS_RUNTIME_OBSERVED]} runtime-observed, "
             f"{summary['by_basis'][BASIS_SELF_REPORTED]} self-reported); "
             f"coverage: {summary['coverage']}"]
    if summary["errors"]:
        lines.append("errors:")
        lines.extend(f"- {error['location']}: {error['message']}"
                     for error in summary["errors"])
    lines.append("groups (route role task basis):")
    if not summary["groups"]:
        lines.append("- none")
    for group in summary["groups"]:
        lines.append(
            f"- {group['route']} {group['role']} {group['task']} "
            f"{group['basis']}: {group['invocations']} invocation(s), "
            f"effort known {group['effort_known']}, "
            f"effort unknown {group['effort_unknown']}")
    tokens = summary["token_counts"]
    lines.append(
        f"token counts: input={tokens['input']} ({tokens['input_state']}), "
        f"output={tokens['output']} ({tokens['output_state']}), "
        f"total={tokens['total']} ({tokens['total_state']}); "
        f"known invocations {tokens['known_invocations']}, "
        f"unknown invocations {tokens['unknown_invocations']}")
    return "\n".join(lines) + "\n"


def add_arguments(parser):
    commands = parser.add_subparsers(dest="usage_command", required=True)
    record = commands.add_parser(
        "record", help="append one private usage event (idempotent on retry)")
    record.add_argument("--store", type=Path, required=True,
                        help="private append-only JSONL usage store")
    record.add_argument("--invocation-id", required=True,
                        help="stable invocation ID; retrying it never double-counts")
    record.add_argument("--run", required=True)
    record.add_argument("--actor", required=True)
    record.add_argument("--host-binding", required=True)
    record.add_argument("--observed-at",
                        help="ISO 8601 observation time (default: now, UTC)")
    record.add_argument("--route", required=True)
    record.add_argument("--role", required=True)
    record.add_argument("--task", required=True)
    record.add_argument("--reasoning-effort",
                        help="reasoning effort, or unknown (default: unknown)")
    record.add_argument("--basis", required=True, choices=BASES,
                        help="runtime-observed needs --evidence; self-reported does not")
    record.add_argument("--evidence",
                        help="evidence receipt/reference tied to this invocation")
    record.add_argument("--input-tokens", type=int)
    record.add_argument("--output-tokens", type=int)
    record.add_argument("--total-tokens", type=int)
    record.add_argument("--provider", help="private provider detail; never summarised")
    record.add_argument("--model", help="private model detail; never summarised")
    record.add_argument("--override", help="private override detail; never summarised")
    record.add_argument("--supersedes", metavar="EVENT_ID",
                        help="current event ID this correction supersedes")
    record.add_argument("--json", action="store_true")
    summary = commands.add_parser(
        "summary", help="public summary by route, role, task and basis")
    summary.add_argument("--store", type=Path, required=True,
                         help="private append-only JSONL usage store")
    summary.add_argument("--json", action="store_true")


def run_usage_command(args):
    if args.usage_command == "record":
        tokens = {}
        for name, key in (("input_tokens", "input"),
                          ("output_tokens", "output"),
                          ("total_tokens", "total")):
            if getattr(args, name) is not None:
                tokens[key] = getattr(args, name)
        event = make_record(
            invocation_id=args.invocation_id, run=args.run, actor=args.actor,
            host_binding=args.host_binding, observed_at=args.observed_at,
            route=args.route, role=args.role, task=args.task,
            reasoning_effort=args.reasoning_effort, basis=args.basis,
            evidence=args.evidence, tokens=tokens or None,
            provider=args.provider, model=args.model, override=args.override,
            supersedes=args.supersedes)
        outcome = append_record(args.store, event)
        if args.json:
            print(json.dumps({"event_id": outcome.event["event_id"],
                              "invocation_id": outcome.event["invocation_id"],
                              "created": outcome.created,
                              "duplicate": not outcome.created},
                             sort_keys=True))
        elif outcome.created:
            print(f"recorded invocation {outcome.event['invocation_id']} "
                  f"as event {outcome.event['event_id']}")
        else:
            print(f"duplicate invocation {outcome.event['invocation_id']}: "
                  f"already recorded as event {outcome.event['event_id']}; "
                  "nothing appended")
        return 0
    summary = summarize(args.store)
    if args.json:
        print(json.dumps(summary, indent=2, sort_keys=True))
    else:
        print(render_summary(summary), end="")
    return 1 if summary["errors"] else 0
