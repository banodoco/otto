"""SR-4: prepare an issue handoff.

When a worker disappears, the person who picks the work up reads the issue, not
the machine.  This module turns the durable evidence a lost worker left behind
into the small ``STATUS`` fragment the issue handoff protocol expects
(``dev/releases/managed-workers/issues.md``): the last verified revision, the
proof, the unfinished step and one *safe* checkpoint alias.  It is a pure
renderer -- it reads durable stores and returns text.  It performs no send, no
claim, no admission and no stop, and it never writes a repository.

Sources (durable evidence, consumed read-only):

* SR-1 (``otto/hosts/session_index.py``) -- resolve an authorized board URL,
  run and task to the attempt the missing worker owned.  The index also names
  the attempt a replacement superseded, so a handoff never silently resumes the
  wrong one.
* SR-2 (``otto/hosts/worker_checkpoint.py``) -- the last *complete* checkpoint
  for that attempt: base revision, evidence references, receipts, next step and
  the archive reference digest the alias is derived from.

Design decisions:

* **Resolve, never guess.** The task, run and board come from SR-1's
  read-only lookup; an ambiguous selector is refused, not narrowed by a
  fallback.  No evidence for the request is ``no-evidence``, not an empty
  handoff.
* **An incomplete manifest is disclosed, not substituted.** SR-2 already
  restores only a complete checkpoint.  SR-4 additionally reports every newer
  committed reference that was skipped and every gap the restored checkpoint
  carries, so ``Remaining`` is honest about what is missing.
* **The alias is checkable, and a stale one is refused.** The continuation
  alias is a deterministic, non-secret name (``C<sequence>``) over the
  restored checkpoint.  ``resolve_alias`` accepts it only when it still names
  the latest complete checkpoint of *this* attempt: an alias naming a different
  or superseded checkpoint is a refusal, never a substitute selection.
* **Access is checked before any evidence is read out.** A caller that declares
  a scope (``Access``) may only receive a handoff for a board the scope covers;
  a board outside it is ``denied-access``.
* **Shared surfaces are whitelisted and redacted.** ``next_step``, evidence and
  gaps pass through SR-2's ``Redactor``; the fragment carries identity, counts
  and digests, never a payload object, a transcript or an unpushed patch.

Inventory and design rationale live in ``tests/test_issue_handoff.py``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import session_index
from . import worker_checkpoint


SCHEMA = 1

#: Refusal codes; each is a stable, greppable reason.
NO_EVIDENCE = "no-evidence"
AMBIGUOUS_TASK = "ambiguous-task"
DENIED_ACCESS = "denied-access"
MISSING_EVIDENCE = "missing-evidence"
NO_CHECKPOINT = "no-checkpoint"
UNKNOWN_ALIAS = "unknown-alias"
STALE_ALIAS = "stale-alias"
INVALID_ALIAS = "invalid-alias"

_ALIAS = re.compile(r"^C([1-9][0-9]*)$")


class HandoffError(ValueError):
    """A malformed request or unusable evidence."""


class HandoffRefused(HandoffError):
    """A handoff the evidence does not authorise.  Nothing follows it."""

    def __init__(self, code, detail):
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}")


def checkpoint_alias(sequence):
    """The non-secret continuation alias for one checkpoint sequence."""
    if isinstance(sequence, bool) or not isinstance(sequence, int) or sequence < 1:
        raise HandoffError("a checkpoint sequence must be an integer >= 1")
    return f"C{sequence}"


def parse_alias(alias):
    """Return the sequence named by a continuation alias, or raise."""
    if not isinstance(alias, str):
        raise HandoffError("an alias must be a string")
    match = _ALIAS.match(alias.strip())
    if not match:
        raise HandoffRefused(INVALID_ALIAS, f"{alias!r} is not a checkpoint alias")
    return int(match.group(1))


@dataclass(frozen=True)
class Access:
    """What a caller is authorized to read before a handoff is produced.

    ``repos`` is required and non-empty; ``issues`` narrows it to named boards.
    An empty ``issues`` permits any issue in a covered repository.
    """

    repos: tuple[str, ...]
    issues: tuple[int, ...] = ()

    def __post_init__(self):
        if not self.repos:
            raise HandoffError("access needs at least one repository")
        for repo in self.repos:
            if not isinstance(repo, str) or "/" not in repo:
                raise HandoffError(f"access repository must be owner/repo: {repo!r}")
        for issue in self.issues:
            if isinstance(issue, bool) or not isinstance(issue, int) or issue < 1:
                raise HandoffError(f"access issue must be a positive integer: {issue!r}")

    def covers(self, repo, issue):
        if repo not in self.repos:
            return False
        return not self.issues or issue in self.issues


@dataclass(frozen=True)
class Handoff:
    """One pre-rendered, redacted issue handoff for one task."""

    found: bool
    task: str | None
    run: str | None
    repo: str | None
    issue: int | None
    attempt_id: str | None
    generation: int | None
    alias: str | None
    digest: str | None
    revision: str | None
    uploaded_at: str | None
    evidence: tuple[str, ...]
    receipts: tuple[str, ...]
    next_step: str | None
    gaps: tuple[str, ...]
    superseded: tuple[str, ...]
    state: str

    def to_dict(self):
        return {
            "schema": SCHEMA,
            "found": self.found,
            "task": self.task,
            "run": self.run,
            "repo": self.repo,
            "issue": self.issue,
            "attempt_id": self.attempt_id,
            "generation": self.generation,
            "alias": self.alias,
            "digest": self.digest,
            "revision": self.revision,
            "uploaded_at": self.uploaded_at,
            "evidence": list(self.evidence),
            "receipts": list(self.receipts),
            "next_step": self.next_step,
            "gaps": list(self.gaps),
            "superseded": list(self.superseded),
            "state": self.state,
        }


@dataclass(frozen=True)
class _Selection:
    """The attempt SR-1 resolved for one selector, plus its replacements."""

    attempt: object
    superseded: tuple[str, ...]
    missing: tuple[str, ...] = field(default=())


def _latest_attempt(history):
    """The current attempt of a resolved task.

    Several attempts for one task are the history, not an ambiguity; the most
    recent generation (then the highest checkpoint sequence, then the id) is
    the one a handoff continues.  The others are reported as superseded.
    """
    attempts = list(history.attempts)
    if not attempts:
        return None, ()
    def rank(attempt):
        latest = max((ref.sequence for ref in attempt.archive_refs), default=-1)
        generation = attempt.generation if attempt.generation is not None else -1
        return (generation, latest, attempt.attempt_id)
    ordered = sorted(attempts, key=rank)
    current = ordered[-1]
    over = tuple(item.attempt_id for item in ordered[:-1])
    return current, over


def _select(index, *, repo, issue, run, task, access):
    try:
        history = session_index.resolve_history(
            index, repo=repo, issue=issue, run=run, task=task)
    except session_index.SessionIndexError as exc:
        raise HandoffRefused(AMBIGUOUS_TASK, str(exc)) from None
    if not history.found:
        raise HandoffRefused(
            NO_EVIDENCE,
            "no attempt matches the requested board, run or task")
    current, superseded = _latest_attempt(history)
    if access is not None and not access.covers(current.repo, current.issue):
        raise HandoffRefused(
            DENIED_ACCESS,
            f"the caller is not authorized for {current.repo}#{current.issue}")
    return _Selection(attempt=current, superseded=superseded,
                      missing=tuple(history.missing))


def _committed(store, attempt_id):
    try:
        return tuple(store.references(attempt_id))
    except worker_checkpoint.CheckpointError as exc:
        raise HandoffRefused(MISSING_EVIDENCE, str(exc)) from None


def resolve_alias(store, attempt_id, alias):
    """Return the committed checkpoint a continuation alias names, or refuse.

    The alias must name the *latest complete* checkpoint of this attempt.  One
    that names an earlier committed reference is ``stale-alias``; one that names
    no reference of the attempt is ``unknown-alias``.  Neither selects a
    substitute.
    """
    sequence = parse_alias(alias)
    committed = _committed(store, attempt_id)
    match = [item for item in committed if item.sequence == sequence]
    if not match:
        raise HandoffRefused(
            UNKNOWN_ALIAS,
            f"{alias} names no committed checkpoint of {attempt_id}")
    complete = [item for item in committed if item.complete]
    if not complete:
        raise HandoffRefused(
            NO_CHECKPOINT, f"{attempt_id} has no complete checkpoint")
    latest = complete[-1]
    if latest.sequence != sequence:
        raise HandoffRefused(
            STALE_ALIAS,
            f"{alias} was superseded by {checkpoint_alias(latest.sequence)}")
    return match[0]


def plan_handoff(index, *, checkpoints, repo=None, issue=None, run=None, task=None,
                 access=None, alias=None, redactor=None):
    """Render the issue handoff for a task from durable evidence.

    Pure: it reads SR-1 and SR-2 and returns a :class:`Handoff`.  It never
    writes, sends, claims or resumes.  ``alias``, when supplied, is checked
    against the resolved attempt and a stale or unknown alias is refused.
    """
    if index is None:
        raise HandoffError("plan_handoff needs an SR-1 index")
    if repo is None and issue is None and run is None and task is None:
        raise HandoffError("a handoff needs a board, run or task")
    if checkpoints is None:
        raise HandoffRefused(
            MISSING_EVIDENCE, "no checkpoint store supplied; nothing to hand over")

    selection = _select(index, repo=repo, issue=issue, run=run, task=task,
                        access=access)
    attempt = selection.attempt
    redactor = redactor or getattr(checkpoints, "redactor", None) \
        or worker_checkpoint.DEFAULT_REDACTOR

    restored = checkpoints.restore(attempt.attempt_id)
    if not getattr(restored, "found", False):
        reason = getattr(restored, "reason", "") or "no complete checkpoint"
        raise HandoffRefused(NO_CHECKPOINT, f"{attempt.attempt_id}: {reason}")

    committed = _committed(checkpoints, attempt.attempt_id)
    if alias is not None:
        resolve_alias(checkpoints, attempt.attempt_id, alias)

    gaps = list(restored.gaps) + list(selection.missing)
    for item in committed:
        if item.sequence > restored.sequence and not item.complete:
            gaps.append(
                f"newer checkpoint C{item.sequence} is incomplete and was skipped")
    gaps = tuple(dict.fromkeys(gaps))

    return Handoff(
        found=True,
        task=attempt.task,
        run=attempt.run,
        repo=attempt.repo,
        issue=attempt.issue,
        attempt_id=attempt.attempt_id,
        generation=attempt.generation,
        alias=checkpoint_alias(restored.sequence),
        digest=restored_digest(committed, restored.sequence),
        revision=restored.base_revision,
        uploaded_at=getattr(_committed_item(committed, restored.sequence),
                            "uploaded_at", None),
        evidence=tuple(redactor.redact_list(list(restored.evidence))),
        receipts=tuple(restored.receipts),
        next_step=redactor.redact(restored.next_step or ""),
        gaps=tuple(redactor.redact(item) for item in gaps),
        superseded=selection.superseded,
        state="ready" if not gaps else "incomplete",
    )


def _committed_item(committed, sequence):
    """The committed reference at ``sequence``, or ``None``."""
    for item in committed:
        if item.sequence == sequence:
            return item
    return None


def restored_digest(committed, sequence):
    """The archive-reference digest for one committed sequence, or ``None``."""
    item = _committed_item(committed, sequence)
    return item.digest if item is not None else None


def render_handoff(handoff, *, redactor=None):
    """Render one handoff as the ``STATUS`` body fragment the issue expects."""
    if not isinstance(handoff, Handoff):
        raise HandoffError("render_handoff needs a Handoff")
    r = redactor or worker_checkpoint.DEFAULT_REDACTOR
    if not handoff.found:
        return "no handoff: no evidence for the requested task\n"
    attempt = handoff.generation if handoff.generation is not None else 1
    proof = len(handoff.evidence) + len(handoff.receipts)
    lines = [
        f"**{handoff.task or 'task'} · attempt {attempt} · {handoff.state}**",
        "",
        f"**Verified** — revision {handoff.revision or 'unknown'}; "
        f"{proof} proof ref(s) at {handoff.uploaded_at or 'unknown time'}.",
        f"**Remaining** — {r.redact(str(handoff.next_step or 'none'))}.",
        f"**Continue** — checkpoint {handoff.alias}"
        f"{_digest_suffix(handoff.digest)}; see the proof and the previous handoff.",
    ]
    if handoff.gaps:
        lines.append("**Gaps** — "
                     + "; ".join(r.redact(str(gap)) for gap in handoff.gaps) + ".")
    if handoff.superseded:
        lines.append("**Supersedes** — " + ", ".join(handoff.superseded) + ".")
    return "\n".join(lines) + "\n"


def _digest_suffix(digest):
    if not digest:
        return ""
    return f" (digest {str(digest)[:12]})"


def render_handoffs(handoffs, *, redactor=None):
    """Render several handoffs as one batched ``STATUS`` fragment.

    Batching keeps one normal check-in covering every changed task instead of a
    post per machine, attempt or child.
    """
    items = list(handoffs)
    if not items:
        raise HandoffError("render_handoffs needs at least one handoff")
    for item in items:
        if not isinstance(item, Handoff):
            raise HandoffError("render_handoffs needs Handoff values")
    r = redactor or worker_checkpoint.DEFAULT_REDACTOR
    ready_count = sum(1 for item in items if item.state == "ready")
    open_count = len(items) - ready_count
    header = (f"issue handoff — {len(items)} task(s), "
              f"{ready_count} ready, {open_count} incomplete")
    body = "\n".join(r.redact(_fragment(item)) for item in items)
    return header + "\n\n" + body


def _fragment(handoff):
    return render_handoff(handoff).rstrip("\n")


__all__ = [
    "AMBIGUOUS_TASK",
    "Access",
    "DENIED_ACCESS",
    "Handoff",
    "HandoffError",
    "HandoffRefused",
    "INVALID_ALIAS",
    "MISSING_EVIDENCE",
    "NO_CHECKPOINT",
    "NO_EVIDENCE",
    "SCHEMA",
    "STALE_ALIAS",
    "UNKNOWN_ALIAS",
    "checkpoint_alias",
    "parse_alias",
    "plan_handoff",
    "render_handoff",
    "render_handoffs",
    "resolve_alias",
    "restored_digest",
]
