"""The supervised-review vocabulary: the request, report and run-sheet shapes.

The review round's request and report are pure data — ``dataclasses`` and ``re``
over the exact reviewed identity — read by the ``engine`` ``checks`` module
(``_review_amended`` reconciles the round ledger) *and* by the ``delivery``
pack's review ledger.  Philosophy §2 gives them one home in ``core``, as P3-F1a
did for the project lifecycle; the pack imports and re-exports them so existing
importers are unchanged.

``RUN_SECTIONS`` — the sections a supervised round's card carries, in order —
has the same one home (P3-R1.2): the ``guidance`` pack's agent-test reader and
the ``calibration`` pack's card builder both read this one tuple rather than
reaching each other sideways.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

#: The run-sheet sections a supervised review's card carries, in order.
RUN_SECTIONS = ("Governing finding", "Round 1", "Synthesis", "Changes", "Round 2", "Owner questions", "Next")


def _identity(request):
    if (type(request.round) is not int or request.round < 1
            or not all(isinstance(s, str) and re.fullmatch(r"\S+", s)
                       for s in (request.project, request.row, request.reviewer))):
        raise ValueError("expected an exact review identity")


def _sha(value, path):
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{40}", value):
        raise ValueError(f"{path}: expected full 40-digit commit SHA")
    return value


def _repository(value, path):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", value):
        raise ValueError(f"{path}: expected owner/repository")
    return value


def _commits(base, head):
    if _sha(base, "base") == _sha(head, "head"):
        raise ValueError("expected a nonempty commit range")


@dataclass(frozen=True)
class ReviewRequest:
    project: str
    row: str
    round: int
    reviewer: str
    base: str
    head: str
    read_only = True

    def __post_init__(self):
        _identity(self)
        _commits(self.base, self.head)


@dataclass(frozen=True, order=True)
class ReviewRange:
    repository: str
    base: str
    head: str

    def __post_init__(self):
        name = _repository(self.repository, "repository").lower()
        if any(part in (".", "..") for part in name.split("/")):
            raise ValueError("expected owner/repository")
        object.__setattr__(self, "repository", name)
        _commits(self.base, self.head)


@dataclass(frozen=True)
class MultiRepositoryReviewRequest:
    """One indivisible round. The consumer verifies coverage against the project."""
    project: str
    row: str
    round: int
    reviewer: str
    ranges: tuple[ReviewRange, ...]
    read_only = True

    def __post_init__(self):
        _identity(self)
        if (type(self.ranges) is not tuple or len(self.ranges) < 2
                or any(type(r) is not ReviewRange for r in self.ranges)
                or len({r.repository for r in self.ranges}) != len(self.ranges)):
            raise ValueError("expected at least two distinct repository ranges")
        object.__setattr__(self, "ranges", tuple(sorted(self.ranges)))


@dataclass(frozen=True)
class ReviewReport:
    request: ReviewRequest | MultiRepositoryReviewRequest
    result: str
    report: str

    def evidence(self, receipt):
        if (self.result not in ("ACCEPT", "HOLD") or
                not all(isinstance(s, str) and s.strip() for s in (self.report, receipt))):
            raise ValueError("missing receipt, verdict or report")
        return dict(receipt=receipt, result=self.result, report=self.report)
