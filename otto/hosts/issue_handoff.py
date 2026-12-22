"""SR-4: render an issue handoff from durable evidence.

A handoff is the few lines a person reads on the assigned issue when the
original worker is gone: the last verified revision, its proof, the unfinished
step and the safe checkpoint alias to continue from.  This module *renders*
that summary; it never posts, labels, assigns or grants anything.

Sources (durable evidence, consumed read-only):

* The committed archive manifests SR-2 writes
  (``otto/hosts/worker_checkpoint.py``): one manifest per checkpoint under
  ``manifests/<attempt_id>/``, naming its ranges and digests, the
  ``base_revision``, the ``next_step`` and the explicit ``missing`` gaps.  The
  manifest is published only after its referenced objects, so a committed
  reference is the durable evidence.
* The manifest shape SR-1 (``otto/hosts/session_index.py``) consumes, so the
  same files resolve a board URL, run and task, and the store's object check
  proves the reference is still complete.

Design decisions:

* **Resolve, never substitute.**  A lookup names an authorized board, run and
  task and selects the *latest complete* reference for it -- newest custody
  generation first, then highest sequence within an attempt, with every object
  present, a matching digest and no recorded gap.  A refusal is a result, not
  an error to hide: a stale alias, an ambiguous task, denied access or missing
  evidence is reported, and another checkpoint is never used in place of the
  requested one.
  A read error is attributed to the board, run and task it came from, so one
  scope's unreadable manifest never leaks into another request's refusal.
* **Access is checked before evidence.**  The caller's authorized boards are
  parsed first, so a denied lookup returns a reason without disclosing whether
  any manifest exists.  A copied URL confers no access.
* **A stale alias is refused.**  When the caller pins a checkpoint alias from
  an earlier handoff, the alias must still resolve to a *complete* reference;
  otherwise the handoff is refused rather than silently advanced to a newer
  checkpoint.
* **Only whitelisted, redacted fields.**  The handoff carries identity, counts
  and digests, the redacted unfinished step and the redacted proof references.
  Payload objects, prompts, provider receipts and invocation IDs stay in their
  private stores; free text passes through :class:`worker_checkpoint.Redactor`,
  so a registered secret or provider token shape never reaches the shared
  surface.
* **A fragment for the existing writer.**  Rendering returns the prose body of
  an informational ``STATUS`` message (``otto/boards.py``) and can split it
  into bounded batches, so the surviving controller can hand it to the normal
  writer at the next check-in.  This module holds no GitHub write path and
  grants no access.

Inventory and design rationale live in ``tests/test_issue_handoff.py``.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import json

from . import session_index, worker_checkpoint


SCHEMA = 1
MESSAGE_TYPE = "STATUS"
ALIAS_PREFIX = "otto-checkpoint-"

DENIED_ACCESS = "denied access"
MISSING_EVIDENCE = "missing evidence"
STALE_ALIAS = "stale checkpoint alias"
AMBIGUOUS_TASK = "ambiguous task"

_SUFFIX = " (no substitute selected)"


class HandoffError(ValueError):
    """A malformed request or an unusable evidence store."""


def checkpoint_alias(attempt_id, sequence):
    """The non-secret alias a handoff names for one committed reference."""
    return f"{ALIAS_PREFIX}{attempt_id}-{sequence}"


def parse_alias(alias):
    """Parse ``otto-checkpoint-<attempt_id>-<sequence>`` or raise."""
    if not isinstance(alias, str) or not alias.startswith(ALIAS_PREFIX):
        raise HandoffError(
            f"checkpoint alias must start with {ALIAS_PREFIX!r}: {alias!r}")
    attempt_id, separator, sequence = alias[len(ALIAS_PREFIX):].rpartition("-")
    if not separator or not attempt_id or not sequence.isdigit():
        raise HandoffError(f"checkpoint alias is malformed: {alias!r}")
    return attempt_id, int(sequence)


@dataclass(frozen=True)
class HandoffRequest:
    """One authorized lookup: a board plus the run, task and pinned alias."""

    board: str
    run: str | None = None
    task: str | None = None
    alias: str | None = None

    def __post_init__(self):
        try:
            session_index.parse_board_url(self.board)
        except session_index.SessionIndexError as exc:
            raise HandoffError(f"board: {exc}") from None


@dataclass(frozen=True)
class Evidence:
    """One committed manifest: index fields plus store-verified completeness."""

    attempt_id: str
    sequence: int
    run: str
    task: str
    repo: str | None
    issue: int | None
    generation: int | None
    host: str | None
    status: str
    uploaded_at: str | None
    digest: str | None
    revision: str
    next_step: str
    proof: tuple[str, ...]
    ranges: int
    gaps: tuple[str, ...]
    complete: bool

    def matches(self, repo, issue):
        return self.repo == repo and self.issue == issue


@dataclass(frozen=True)
class Handoff:
    """The latest complete manifest for one lookup, or an explained refusal."""

    requested_board: str
    requested_run: str | None
    requested_task: str | None
    requested_alias: str | None
    found: bool
    refused: bool
    reason: str = ""
    repo: str | None = None
    issue: int | None = None
    attempt_id: str | None = None
    run: str | None = None
    task: str | None = None
    generation: int | None = None
    host: str | None = None
    sequence: int | None = None
    revision: str | None = None
    digest: str | None = None
    uploaded_at: str | None = None
    proof: tuple[str, ...] = ()
    unfinished_step: str | None = None
    alias: str | None = None
    ranges: int = 0
    gaps: tuple[str, ...] = ()

    def to_dict(self):
        """A whitelist of identity, counts and digests; never a payload."""
        return {
            "schema": SCHEMA,
            "found": self.found,
            "refused": self.refused,
            "reason": self.reason,
            "requested": {
                "board": self.requested_board,
                "run": self.requested_run,
                "task": self.requested_task,
                "alias": self.requested_alias,
            },
            "repo": self.repo,
            "issue": self.issue,
            "attempt_id": self.attempt_id,
            "run": self.run,
            "task": self.task,
            "generation": self.generation,
            "host": self.host,
            "sequence": self.sequence,
            "revision": self.revision,
            "digest": self.digest,
            "uploaded_at": self.uploaded_at,
            "proof": list(self.proof),
            "unfinished_step": self.unfinished_step,
            "checkpoint_alias": self.alias,
            "ranges": self.ranges,
            "gaps": list(self.gaps),
        }


def _refusal(request, reason, *, redactor=worker_checkpoint.DEFAULT_REDACTOR,
             repo=None, issue=None, run=None, task=None):
    # A refusal is a shared surface: the reason names counts, statuses and
    # identity, so redact it and the identity it carries.
    return Handoff(
        requested_board=request.board, requested_run=request.run,
        requested_task=request.task, requested_alias=request.alias,
        found=False, refused=True, reason=redactor.redact(reason),
        repo=redactor.redact(repo) if repo else None, issue=issue,
        run=redactor.redact(run) if run else None,
        task=redactor.redact(task) if task else None)


def _parse_access(access):
    """Return ``(boards, repos)`` the caller already holds.

    Each entry is ``owner/repo#number`` for one issue or ``owner/repo`` for the
    whole repository.  A malformed entry is a caller error, not a wildcard.
    """
    boards, repos = set(), set()
    for entry in access or ():
        text = (entry or "").strip()
        if not text:
            raise HandoffError("an access entry cannot be blank")
        if "#" in text:
            try:
                boards.add(session_index.parse_board_url(text))
            except session_index.SessionIndexError as exc:
                raise HandoffError(f"access entry {entry!r}: {exc}") from None
        else:
            if not session_index._OWNER_REPO.match(text):
                raise HandoffError(
                    f"an access entry must be owner/repo or owner/repo#number: {entry!r}")
            repos.add(text)
    return boards, repos


def _allowed(boards, repos, repo, issue):
    if repo is None:
        return False
    return (repo, issue) in boards or repo in repos


def _evidence_from_manifest(store, manifest, source):
    """Pair one validated manifest with its store-verified completeness."""
    normalised = session_index.validate_manifest(manifest)
    attempt_id = normalised["attempt_id"]
    checkpoint = None
    for candidate in store.references(attempt_id):
        if candidate.sequence == normalised["sequence"]:
            checkpoint = candidate
            break
    if checkpoint is None:
        raise worker_checkpoint.CheckpointError(
            f"{source}: no store reference for sequence {normalised['sequence']}")
    payload = manifest.get("checkpoint") or {}
    return Evidence(
        attempt_id=attempt_id, sequence=normalised["sequence"],
        run=normalised["run"], task=normalised["task"], repo=normalised["repo"],
        issue=normalised["issue"], generation=normalised["generation"],
        host=normalised["host"], status=normalised["status"],
        uploaded_at=normalised["uploaded_at"], digest=normalised["digest"],
        revision=str(payload.get("base_revision") or ""),
        next_step=str(payload.get("next_step") or ""),
        proof=tuple(str(item) for item in payload.get("evidence", [])),
        ranges=len(payload.get("ranges", [])), gaps=checkpoint.gaps,
        complete=checkpoint.complete)


def _manifest_scope(manifest):
    """Best-effort ``(repo, issue, run, task)`` from a possibly-malformed manifest.

    A read error must be attributed to the board, run and task it came from;
    whatever identity a malformed manifest still carries is read here so a
    refusal for one scope never quotes another scope's error.
    """
    if not isinstance(manifest, dict):
        return None, None, None, None
    try:
        repo, issue = session_index._normalise_issue(manifest.get("issue"))
    except session_index.SessionIndexError:
        repo, issue = None, None
    run, task = manifest.get("run"), manifest.get("task")
    run = run.strip() if isinstance(run, str) and run.strip() else None
    task = task.strip() if isinstance(task, str) and task.strip() else None
    return repo, issue, run, task


def _error_record(attempt_id, manifest, path, exc):
    repo, issue, run, task = _manifest_scope(manifest)
    return {"attempt_id": attempt_id, "repo": repo, "issue": issue,
            "run": run, "task": task,
            "message": f"{attempt_id}/{path.name}: unusable reference: {exc}"}


def _load_evidence(root, redactor):
    """Every committed reference under the store, with scoped read errors."""
    store = worker_checkpoint.CheckpointStore(root, redactor=redactor)
    directory = Path(root) / "manifests"
    if not directory.is_dir():
        return [], [{"attempt_id": None, "repo": None, "issue": None,
                     "run": None, "task": None,
                     "message": f"no manifest directory under {directory}"}]
    evidence, errors = [], []
    for path in sorted(item for item in directory.rglob("*.json") if item.is_file()):
        attempt_id = path.parent.name
        manifest = None
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
            evidence.append(_evidence_from_manifest(store, manifest, path.name))
        except (OSError, UnicodeError, ValueError,
                worker_checkpoint.CheckpointError) as exc:
            errors.append(_error_record(attempt_id, manifest, path, exc))
    return evidence, errors


def _error_in_scope(error, scoped_ids, repo, issue, run, task):
    """True when a read error belongs to the requested board, run and task.

    A store-level error (no manifest identity) is always reported; an error
    naming another board, run or task is dropped, so one scope's unreadable
    manifest never leaks into another request's refusal.
    """
    if error["attempt_id"] is None or error["attempt_id"] in scoped_ids:
        return True
    if error["repo"] is None or (error["repo"], error["issue"]) != (repo, issue):
        return False
    if run is not None and error["run"] is not None and error["run"] != run:
        return False
    if task is not None and error["task"] is not None and error["task"] != task:
        return False
    return True


def _select_task(evidence, selector):
    """Exact task if present, else a unique prefix; several is an ambiguity."""
    tasks = sorted({item.task for item in evidence if item.task})
    if selector in tasks:
        return {selector}, None
    prefixed = [task for task in tasks if task.startswith(selector)]
    if len(prefixed) == 1:
        return {prefixed[0]}, None
    if len(prefixed) > 1:
        return None, (f"{AMBIGUOUS_TASK} {selector!r}: matches "
                      + ", ".join(prefixed) + _SUFFIX)
    return set(), None


def _latest_complete(evidence):
    """The latest complete reference, ordered across attempts by generation.

    ``sequence`` is attempt-local, so a superseded attempt with a higher local
    sequence must not outrank its successor; ``generation`` orders attempts and
    ``sequence`` orders versions within one.
    """
    return max(evidence, key=lambda item: (
        item.generation if item.generation is not None else -1,
        item.sequence, item.attempt_id))


def _handoff_from(request, item, redactor):
    attempt_id = redactor.redact(item.attempt_id)
    return Handoff(
        requested_board=request.board, requested_run=request.run,
        requested_task=request.task, requested_alias=request.alias,
        found=True, refused=False,
        repo=redactor.redact(item.repo) if item.repo else None, issue=item.issue,
        attempt_id=attempt_id, run=redactor.redact(item.run),
        task=redactor.redact(item.task),
        generation=item.generation, host=item.host, sequence=item.sequence,
        revision=item.revision, digest=item.digest, uploaded_at=item.uploaded_at,
        proof=tuple(redactor.redact(value) for value in item.proof),
        unfinished_step=redactor.redact(item.next_step),
        alias=checkpoint_alias(attempt_id, item.sequence),
        ranges=item.ranges,
        gaps=tuple(redactor.redact(value) for value in item.gaps))


def resolve_handoff(root, request, *, access, redactor=worker_checkpoint.DEFAULT_REDACTOR):
    """Resolve one authorized lookup to the latest complete manifest.

    Refusals are results: denied access, an ambiguous task, a stale alias and
    missing evidence each return a refused :class:`Handoff` naming the reason,
    and never a substitute checkpoint.
    """
    if not isinstance(request, HandoffRequest):
        raise HandoffError("resolve_handoff needs a HandoffRequest")
    repo, issue = session_index.parse_board_url(request.board)
    boards, repos = _parse_access(access)
    pinned_alias = parse_alias(request.alias) if request.alias is not None else None
    if not _allowed(boards, repos, repo, issue):
        return _refusal(request, f"{DENIED_ACCESS}: {repo}#{issue} is not authorized",
                        redactor=redactor, repo=repo, issue=issue)

    evidence, errors = _load_evidence(root, redactor)
    scoped = [item for item in evidence if item.matches(repo, issue)]
    if request.run is not None:
        scoped = [item for item in scoped if item.run == request.run]
    if request.task is not None:
        selected, error = _select_task(scoped, request.task)
        if error:
            return _refusal(request, error, redactor=redactor, repo=repo,
                            issue=issue, run=request.run, task=request.task)
        scoped = [item for item in scoped if item.task in selected]
    runs = sorted({item.run for item in scoped})
    if request.run is None and len(runs) > 1:
        return _refusal(request, f"ambiguous run: {', '.join(runs)}{_SUFFIX}",
                        redactor=redactor, repo=repo, issue=issue)
    tasks = sorted({item.task for item in scoped})
    if request.task is None and len(tasks) > 1:
        return _refusal(request, f"{AMBIGUOUS_TASK}: {', '.join(tasks)}{_SUFFIX}",
                        redactor=redactor, repo=repo, issue=issue)

    scoped_ids = {item.attempt_id for item in scoped}
    scoped_errors = [error["message"] for error in errors
                     if _error_in_scope(error, scoped_ids, repo, issue,
                                        request.run, request.task)]
    if scoped_errors:
        return _refusal(request, f"{MISSING_EVIDENCE}: " + "; ".join(scoped_errors),
                        redactor=redactor, repo=repo, issue=issue,
                        run=request.run, task=request.task)

    if pinned_alias is not None:
        attempt_id, sequence = pinned_alias
        pinned = [item for item in scoped
                  if item.attempt_id == attempt_id and item.sequence == sequence]
        if not pinned:
            return _refusal(request, f"{STALE_ALIAS} {request.alias}: no committed "
                            f"reference for it{_SUFFIX}", redactor=redactor,
                            repo=repo, issue=issue,
                            run=request.run, task=request.task)
        if not pinned[0].complete:
            return _refusal(request, f"{STALE_ALIAS} {request.alias}: status="
                            f"{pinned[0].status}, gaps={len(pinned[0].gaps)}{_SUFFIX}",
                            redactor=redactor, repo=repo, issue=issue,
                            run=request.run, task=request.task)
        return _handoff_from(request, pinned[0], redactor)

    complete = [item for item in scoped if item.complete]
    if not complete:
        if scoped:
            newest = _latest_complete(scoped)
            reason = (f"{MISSING_EVIDENCE}: the newest reference is "
                      f"{newest.status} with {len(newest.gaps)} gap(s)")
        elif evidence:
            reason = f"{MISSING_EVIDENCE}: no reference for the requested task"
        else:
            reason = f"{MISSING_EVIDENCE}: no reference was readable"
        return _refusal(request, reason + _SUFFIX, redactor=redactor, repo=repo,
                        issue=issue, run=request.run, task=request.task)
    return _handoff_from(request, _latest_complete(complete), redactor)


def resolve_handoffs(root, requests, *, access, redactor=worker_checkpoint.DEFAULT_REDACTOR):
    """Resolve a batch of lookups; one refusal never blocks the others."""
    return tuple(resolve_handoff(root, request, access=access, redactor=redactor)
                 for request in requests)


def _label(handoff):
    name = handoff.task or handoff.requested_task or "task"
    attempt = f" · attempt {handoff.sequence}" if handoff.sequence else ""
    return f"{name}{attempt}"


def render_handoff(handoff):
    """The prose fragment for the existing STATUS writer, never a write."""
    lines = []
    if handoff.found:
        lines.append(f"**{_label(handoff)} · ready to continue**")
        lines.append("")
        proof = "; ".join(handoff.proof) if handoff.proof else "none recorded"
        lines.append(f"**Verified** — revision {handoff.revision}; "
                     f"{handoff.ranges} range(s); proof: {proof}")
        lines.append(f"**Remaining** — {handoff.unfinished_step}")
        lines.append(f"**Continue** — checkpoint {handoff.alias} "
                     f"(digest {handoff.digest})")
    else:
        lines.append(f"**{_label(handoff)} · handoff refused**")
        lines.append("")
        lines.append(f"**Remaining** — {handoff.reason}")
    return "\n".join(lines)


def _split_block(block, limit):
    """Split one over-long block at line boundaries, then at spaces."""
    chunks, current = [], ""
    for line in block.splitlines(keepends=True):
        if current and len(current) + len(line) > limit:
            chunks.append(current.rstrip("\n"))
            current = ""
        while len(line) > limit:
            window = line[:limit]
            cut = window.rfind(" ")
            cut = limit if cut <= 0 else cut
            chunks.append(window[:cut])
            line = line[cut:].lstrip(" ")
        current += line
    if current:
        chunks.append(current.rstrip("\n"))
    return chunks or [block[:limit]]


def batch_fragments(handoffs, *, max_chars=2000, header=None):
    """Batch rendered handoffs into bounded fragments; nothing is dropped.

    Each returned fragment is a complete body the existing writer can send.
    Blocks pack greedily under ``max_chars``; a single block over the limit is
    split at line boundaries rather than truncated.
    """
    if isinstance(max_chars, bool) or not isinstance(max_chars, int) or max_chars < 1:
        raise HandoffError("max_chars must be an integer >= 1")
    prefix = f"{header}\n\n" if header else ""
    budget = max(max_chars - len(prefix), 1)
    fragments, current = [], ""
    for handoff in handoffs:
        for block in _split_block(render_handoff(handoff), budget):
            candidate = (current + "\n\n" + block) if current else block
            if current and len(candidate) > budget:
                fragments.append(prefix + current)
                current = block
            else:
                current = candidate
    if current or not fragments:
        fragments.append(prefix + current)
    return tuple(fragments)


def render_fragment(handoffs, *, max_chars=2000, header=None):
    """Render one fragment: the batched body of a single STATUS message."""
    return "\n\n".join(batch_fragments(handoffs, max_chars=max_chars, header=header))


def status_message(handoffs, *, max_chars=2000, header=None):
    """The fragment plus its message type, for the existing STATUS writer."""
    return {
        "schema": SCHEMA,
        "type": MESSAGE_TYPE,
        "bodies": list(batch_fragments(handoffs, max_chars=max_chars, header=header)),
    }
