"""Typed observations one ``otto pulse`` reader hands another.

The repository readers (``otto.gh``, ``otto.surfaces``) fill these and
``otto.pulse_events`` serialises them. They live in ``core`` because an adapter
and the workspace stratum may import nothing higher; ``otto.pulse_events``
re-exports every name. Instants a document carries are ISO-8601 strings with an
offset; :attr:`ActivityRecord.at`, which no document carries, is a ``datetime``.

:func:`merge_state` and its three words are the same kind of shared reading: the
GitHub adapter (:mod:`otto.gh`) states one on every pull request row it fills and
the runtime digest (:mod:`otto.runtime.lead_digest`) classifies a queue by it, so
the vocabulary has one home in ``core`` and neither reads it from the other.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

#: ``check_run`` is a GitHub App's check run; ``status`` a legacy commit status.
CHECK_KINDS = ('check_run', 'status')
#: A commit's or one context's CI reading. ``None`` is unread, unknown, or a
#: result that is neither a pass nor a failure; it is never green.
CHECK_STATES = ('SUCCESS', 'FAILURE', 'PENDING', None)

#: GitHub reports one fact — whether a branch can merge — in four spellings: the
#: GraphQL ``mergeable`` enum, GraphQL's ``mergeStateStatus``, REST's
#: ``mergeable_state`` and a bare boolean ``mergeable``. They all reduce to these
#: three words, and this is the only conflict vocabulary a reader compares against.
CONFLICTING = "conflicting"
MERGEABLE = "mergeable"
UNKNOWN = "unknown"
#: The canonical words, most severe first.
MERGE_STATES = (CONFLICTING, MERGEABLE, UNKNOWN)
#: Every spelling GitHub reports, as the canonical word. A merge that is
#: ``blocked``, ``behind`` or ``unstable`` has no conflict, so it is
#: ``mergeable``; a draft's merge state is not reported at all. Nothing here
#: falls back to ``mergeable``: a value absent, ``null`` or unrecognised is
#: ``unknown``, which is what every row of a REST *list* carries.
_MERGE_WORDS = {
    "conflicting": CONFLICTING, "conflict": CONFLICTING, "dirty": CONFLICTING,
    "mergeable": MERGEABLE, "clean": MERGEABLE, "unstable": MERGEABLE,
    "blocked": MERGEABLE, "behind": MERGEABLE, "has_hooks": MERGEABLE,
    "unknown": UNKNOWN, "draft": UNKNOWN,
}
#: The fields GitHub reports a merge state in, canonical first, most specific first.
_MERGE_KEYS = ("merge_state", "mergeable_state", "mergeStateStatus", "mergeState",
               "mergeable")


def _merge_word(value) -> str | None:
    """One GitHub merge value as the canonical word; ``None`` when it says nothing."""
    if value is True:
        return MERGEABLE
    if value is False:
        return CONFLICTING
    if not isinstance(value, str):
        return None
    return _MERGE_WORDS.get(value.strip().lower().replace("-", "_").replace(" ", "_"))


def merge_state(row: Mapping | None = None) -> str:
    """The one canonical conflict word for one pull request row, node or list entry.

    ``row`` may be a GraphQL node (the ``mergeable`` enum beside
    ``mergeStateStatus``), a REST pull request (a boolean ``mergeable`` beside
    ``mergeable_state``) or a row already carrying the canonical ``merge_state``:
    all of them answer ``conflicting``, ``mergeable`` or ``unknown``. A conflict
    reported in any field wins, because a branch GitHub calls dirty is never also
    mergeable; anything absent, ``null`` or unrecognised is ``unknown``. GitHub's
    REST *list* endpoint answers ``mergeable: null`` for every open pull request,
    so a listing alone never reads ``mergeable`` — ask
    :meth:`otto.gh.RepositoryBatch.merge_states` rather than trusting it.
    """
    if not isinstance(row, Mapping):
        return UNKNOWN
    words = [_merge_word(row.get(key)) for key in _MERGE_KEYS]
    if CONFLICTING in words:
        return CONFLICTING
    return MERGEABLE if MERGEABLE in words else UNKNOWN


@dataclass(frozen=True)
class CheckContext:
    """One check run or commit status on one commit.

    Two commits' results are the same context only when ``kind``, ``app_slug``,
    ``workflow_id`` and ``name`` all match, ``name`` being the full job and matrix
    name: a check run and a status sharing a name, or two workflows' jobs sharing
    one, are different contexts. ``state`` normalises ``conclusion``, GitHub's own
    word (empty while pending): ``NEUTRAL`` and ``SKIPPED`` read ``SUCCESS``,
    ``CANCELLED`` and ``STALE`` read ``None``. ``observed_at`` is when this result
    was reported.
    """

    kind: str
    name: str
    app_slug: str = ''
    workflow_id: str = ''
    workflow_name: str = ''
    state: str | None = None
    conclusion: str = ''
    observed_at: str | None = None

    def __post_init__(self):
        if self.kind not in CHECK_KINDS or self.state not in CHECK_STATES:
            raise ValueError(f'invalid check context {self.name!r}')


@dataclass(frozen=True)
class BranchCheck:
    """The CI of one immutable commit: a base branch's head or a pull request's.

    Every context was read from ``sha``; ``branch`` is empty for a head asked for
    by sha. ``complete`` says ``contexts`` is the whole list: a truncated one can
    prove ``FAILURE`` but never ``SUCCESS``. ``state`` ``None`` is unread, refused
    or no check at all. ``observed_red_at`` is the earliest failure reported on
    this commit, not how long the branch has been red. ``failing`` names the
    failing contexts. ``live_prs`` counts the live pull requests targeting
    ``branch``: a reader leaves it ``0`` and the document builder fills it.
    """

    repo: str
    branch: str
    sha: str = ''
    state: str | None = None
    complete: bool = False
    observed_red_at: str | None = None
    contexts: tuple[CheckContext, ...] = ()
    failing: tuple[str, ...] = ()
    live_prs: int = 0

    def __post_init__(self):
        if self.state not in CHECK_STATES or self.state == 'SUCCESS' and not self.complete:
            raise ValueError(f'invalid check state for {self.repo} {self.branch or self.sha}')


class BranchChecksPort(Protocol):
    """``otto.gh.branch_checks``, bound and injected as ``dates`` is.

    Each of ``refs`` is ``(repository, ref)``, ``ref`` a branch name or a full
    commit sha. Every ref asked is answered under the same key; one refused, not
    found or not read by ``deadline``, a ``time.monotonic()`` instant, answers
    ``state=None, complete=False``. No single ref makes the call raise, and no
    request outlives ``deadline``.
    """

    def __call__(self, refs: Sequence[tuple[str, str]], *,
                 deadline: float) -> dict[tuple[str, str], BranchCheck]: ...


@dataclass(frozen=True)
class ActivityRecord:
    """One ref update from a repository's activity log.

    ``ref`` is the branch name without ``refs/heads/``; ``before`` and ``after``
    are commit ids, all zeros where the branch did not exist. ``activity_type`` is
    GitHub's word, kept whatever it is: ``push``, ``force_push``,
    ``branch_creation``, ``branch_deletion``, ``pr_merge``, ``merge_queue_merge``.
    ``at`` is when the ref moved, timezone-aware, never a commit's own time.
    """

    event_id: str
    repo: str
    ref: str
    before: str
    after: str
    activity_type: str
    at: datetime


@dataclass(frozen=True)
class ActivitySnapshot:
    """A repository's branch activity, oldest first, as
    ``source.activity(since, page_cap)`` answers it.

    ``complete`` is ``True`` only when every event since ``since`` was read. While
    it is ``False`` (the source keeps no log, such as a mirror, or the listing was
    cut) a missing event proves nothing.
    """

    records: tuple[ActivityRecord, ...] = ()
    complete: bool = False


@dataclass(frozen=True)
class JoinRecord:
    """One maintenance join: ``branch`` merged into the integration branch ``base``.

    It shows its release and lane moving and nothing else: it is never a
    :class:`~otto.surfaces.Change`, so it reaches no merged, record, direct,
    card-landed or path count. ``id`` is the pull request's change id, else
    ``join:repo@sha:base``, which no change's id can be; ``scope`` is what its refs
    name, else its ``release:<N>``.
    """

    id: str
    repo: str
    at: str
    branch: str
    base: str
    scope: str | None = None
