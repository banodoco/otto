"""SR-1: read-only task and session history index.

The index is rebuilt from durable evidence: versioned archive manifests
(one manifest version per run attempt) and the private HB-5 usage store.
It maps versioned archive references and HB-5 invocation IDs to attempts
so a replacement can find a task's root, children and attempts across
machines after the original worker is gone.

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
        "session": _optional_text(manifest, "session"),
        "name": _optional_text(manifest, "name"),
        "slot": _optional_text(manifest, "slot"),
        "spawn_call": _optional_text(manifest, "spawn_call"),
        "status": _optional_text(manifest, "status") or "unknown",
        "requested_model": _optional_text(manifest, "requested_model"),
        "observed_model": _optional_text(manifest, "observed_model"),
        "uploaded_at": _optional_text(manifest, "uploaded_at"),
        "last_verified_upload": _optional_text(manifest, "last_verified_upload"),
        "digest": _optional_text(manifest, "digest"),
        "missing": _string_list(manifest, "missing"),
        "invocations": _string_list(manifest, "invocations"),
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
    archive_refs: tuple[ArchiveRef, ...]
    invocation_ids: tuple[str, ...]
    missing: tuple[str, ...]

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
            "name": self.name,
            "slot": self.slot,
            "spawn_call": self.spawn_call,
            "status": self.status,
            "requested_model": self.requested_model,
            "observed_model": self.observed_model,
            "manifest_versions": len(self.archive_refs),
            "archive_refs": [ref.to_dict() for ref in self.archive_refs],
            "invocation_ids": list(self.invocation_ids),
            "missing": list(self.missing),
            "complete": self.complete,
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
            archive_refs=tuple(refs),
            invocation_ids=tuple(sorted(inv_by_attempt[attempt_id])),
            missing=tuple(sorted(set(missing))),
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


def _missing_evidence(index, attempts):
    launch_ids = {attempt.launch_id for attempt in attempts}
    missing = []
    for attempt in attempts:
        if attempt.parent_launch_id and attempt.parent_launch_id not in launch_ids:
            missing.append(
                f"{attempt.attempt_id}: parent launch "
                f"{attempt.parent_launch_id} has no manifest")
        if attempt.root_id and attempt.root_id not in launch_ids:
            missing.append(
                f"{attempt.attempt_id}: root launch {attempt.root_id} has no manifest")
        if attempt.missing:
            missing.append(
                f"{attempt.attempt_id}: manifest reports missing files: "
                + ", ".join(attempt.missing))
        if not attempt.archive_refs:
            missing.append(f"{attempt.attempt_id}: no archive reference")
        for invocation in attempt.invocation_ids:
            if invocation not in index.receipts:
                missing.append(
                    f"{attempt.attempt_id}: invocation {invocation} has no receipt")
    return tuple(missing)


def _usage_summary(receipts):
    by_basis, by_route, by_role = {}, {}, {}
    tokens = {"input": 0, "output": 0, "total": 0, "unknown": 0}
    for event in receipts:
        basis = event.get("basis") or "unknown"
        by_basis[basis] = by_basis.get(basis, 0) + 1
        route = event.get("route") or "unknown"
        by_route[route] = by_route.get(route, 0) + 1
        role = event.get("role") or "unknown"
        by_role[role] = by_role.get(role, 0) + 1
        token = event.get("tokens")
        if not token:
            tokens["unknown"] += 1
            continue
        for key in ("input", "output", "total"):
            value = token.get(key)
            if isinstance(value, int) and not isinstance(value, bool):
                tokens[key] += value
    return {
        "total_invocations": len(receipts),
        "by_basis": by_basis,
        "by_route": by_route,
        "by_role": by_role,
        "tokens": tokens,
    }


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
    if history.missing:
        lines.append("missing evidence:")
        for item in history.missing:
            lines.append(f"  - {item}")
    return "\n".join(lines) + "\n"


def run_session_command(args):
    """``otto session history ...`` (SR-1). Exit 0 resolved, 1 refused, 3 missing."""
    if args.session_command != "history":
        raise SessionIndexError(f"unknown session command: {args.session_command}")
    entries, load_errors = load_manifests(args.manifests)
    usage_events, usage_errors = [], []
    if args.usage:
        usage_events, usage_errors = usage_module.read_records(args.usage)
    index = build_index(entries, usage_events,
                        usage_errors=list(load_errors) + list(usage_errors))
    repo = issue = None
    if args.board:
        repo, issue = parse_board_url(args.board)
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
        if index.errors:
            sys.stderr.write("index errors:\n")
            for error in index.errors:
                sys.stderr.write(f"  - {error}\n")
    if index.ambiguous:
        return 1
    if not history.found or index.errors:
        return 3
    return 0
