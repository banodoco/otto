"""Supervised, independent reviews using the workspace's existing round ledger.

The trusted authorize(request) checks live GO, exact range, reviewer binding and
capacity and returns the canonical author session IDs (per repository for
a bundle). The record adapter has the signature of scripts.review_budget.run
and owns all durable budget checks.
Only the parent sees receipts. A reviewer gets no author workspace or permit.
"""
from dataclasses import asdict, dataclass
import re

from .dispatch_admission import evaluate_admission
from .dispatch_events import repository, sha


def _identity(request):
    if (type(request.round) is not int or request.round < 1
            or not all(isinstance(s, str) and re.fullmatch(r"\S+", s)
                       for s in (request.project, request.row, request.reviewer))):
        raise ValueError("expected an exact review identity")


def _commits(base, head):
    if sha(base, "base") == sha(head, "head"):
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
        name = repository(self.repository, "repository").lower()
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


_REQUESTS = (ReviewRequest, MultiRepositoryReviewRequest)


def _payload(request):
    fields = asdict(request)
    if type(request) is MultiRepositoryReviewRequest:
        # Keep the ledger payload stable through a JSON round trip.
        fields["ranges"] = list(fields["ranges"])
    return fields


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


def _authorize(request, authorize):
    if type(request) not in _REQUESTS or request.read_only is not True:
        raise ValueError("expected a read-only review request")
    authors = authorize(request)
    if type(request) is MultiRepositoryReviewRequest:
        if not isinstance(authors, dict) or set(authors) != {r.repository for r in request.ranges}:
            raise ValueError("expected verified authors for every repository")
        for group in authors.values():
            _independent(group, request.reviewer)
    else:
        _independent(authors, request.reviewer)


def _independent(authors, reviewer):
    if (not isinstance(authors, (set, frozenset, tuple)) or not authors or
            not all(isinstance(a, str) and re.fullmatch(r"\S+", a) for a in authors)
            or reviewer in authors):
        raise ValueError("independent reviewer and verified authors required")


def _record(record, action, request, evidence):
    row = record(action, _payload(request), dict(evidence))
    incompatible = (("base", "head", "repository") if type(request) is MultiRepositoryReviewRequest
                    else ("ranges",))
    if (not isinstance(row, dict) or type(row.get("launch")) is not bool
            or type(row.get("round")) is not int
            or not isinstance(row.get("receipt"), str) or not row["receipt"].strip()
            or any(key in row for key in incompatible)
            or any(row.get(k) != v for k, v in {**_payload(request), **evidence}.items())
            or (row["launch"] and action != "start")
            or (action == "reserved" and not {"result", "report"} <= row.keys())
            or ((row["launch"] or action == "reserved")
                and (row.get("result") is not None or row.get("report") is not None))):
        raise ValueError("review ledger response mismatch, reconcile the original round")
    return row


def start_review(request, *, authorize, record, launch):
    """Return the parent receipt. On retry recover it without launching again."""
    _authorize(request, authorize)
    row = _record(record, "start", request, {})
    if row["launch"]:
        _authorize(request, authorize)
        # A board acknowledgement is not proof of a committed round. Reopen
        # the same ledger after the last external wait, without reserving again.
        _record(record, "reserved", request, {"receipt": row["receipt"]})
        launch(request)
    return row["receipt"]


def record_verdict(request, receipt, *, authorize, record, read_report):
    """Read an authenticated report from the named reviewer. Missing means wait."""
    _authorize(request, authorize)
    report = read_report(request)
    if type(report) is not ReviewReport or report.request != request:
        raise ValueError("missing or mismatched review report, reconcile without relaunch")
    _authorize(request, authorize)
    _record(record, "verdict", request, report.evidence(receipt))
    return report


def admitted_repairs(report, receipt, *, record, refresh):
    """Preview linked fixes in ordinary admission order after their rows land."""
    if type(report) is not ReviewReport or type(report.request) not in _REQUESTS or report.result != "HOLD":
        raise ValueError("expected a recorded HOLD")
    _record(record, "verify", report.request, report.evidence(receipt))
    snapshot, context = refresh()
    plan = evaluate_admission(snapshot, context)
    return tuple(c.task for c in plan.admitted
                 if snapshot.scope.project_of(c.task) == "project:" + report.request.project
                 and snapshot.tasks[c.task].card.fields.get("review_report") == report.report)
