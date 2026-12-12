"""Supervised, independent reviews using the workspace's existing round ledger.

The trusted authorize(request) checks live GO, exact range, reviewer binding and
capacity and returns the canonical author session IDs. The record adapter has
the signature of scripts.review_budget.run and owns all durable budget checks.
Only the parent sees receipts. A reviewer gets no author workspace or permit.
"""
from dataclasses import asdict, dataclass
import re

from .dispatch_admission import evaluate_admission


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
        if (type(self.round) is not int or self.round < 1 or self.base == self.head
                or not all(isinstance(s, str) and re.fullmatch(r"[0-9a-f]{40}", s)
                           for s in (self.base, self.head))
                or not all(isinstance(s, str) and re.fullmatch(r"\S+", s)
                           for s in (self.project, self.row, self.reviewer))):
            raise ValueError("expected an exact review identity and nonempty commit range")


@dataclass(frozen=True)
class ReviewReport:
    request: ReviewRequest
    result: str
    report: str

    def evidence(self, receipt):
        if (self.result not in ("ACCEPT", "HOLD") or
                not all(isinstance(s, str) and s.strip() for s in (self.report, receipt))):
            raise ValueError("missing receipt, verdict or report")
        return dict(receipt=receipt, result=self.result, report=self.report)


def _authorize(request, authorize):
    if type(request) is not ReviewRequest or request.read_only is not True:
        raise ValueError("expected a read-only review request")
    authors = authorize(request)
    if (not isinstance(authors, (set, frozenset, tuple)) or not authors or
            not all(isinstance(a, str) and re.fullmatch(r"\S+", a) for a in authors)
            or request.reviewer in authors):
        raise ValueError("independent reviewer and verified authors required")


def _record(record, action, request, evidence):
    row = record(action, asdict(request), dict(evidence))
    if (not isinstance(row, dict) or type(row.get("launch")) is not bool
            or not isinstance(row.get("receipt"), str) or not row["receipt"].strip()
            or any(row.get(k) != v for k, v in {**asdict(request), **evidence}.items())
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
    if type(report) is not ReviewReport or type(report.request) is not ReviewRequest or report.result != "HOLD":
        raise ValueError("expected a recorded HOLD")
    _record(record, "verify", report.request, report.evidence(receipt))
    snapshot, context = refresh()
    plan = evaluate_admission(snapshot, context)
    return tuple(c.task for c in plan.admitted
                 if snapshot.scope.project_of(c.task) == "project:" + report.request.project
                 and snapshot.tasks[c.task].card.fields.get("review_report") == report.report)
