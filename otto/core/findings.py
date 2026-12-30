"""The one framework ``Finding`` record and its projection (P3-R1.2).

A declared ``checks`` run produces findings as messages
(``Check.run(context) -> list[str]``).  :class:`Finding` *is* that message —
the canonical one-line rendering — and it also carries the eleven structured
fields a report serialises; :func:`project_finding` is the one pure, stateless
projection of either framework record (a health signal, or the ``delivery``
pack's code-bearing dispatch diagnostic) into a plain ``dict``.

Both records read through this one home, so it sits in ``core``: the
``boards`` pack's health signals and the ``delivery`` pack's dispatch records
reach it without a sibling-pack edge, and the ``engine`` reads it the same way.
:mod:`otto.packs.boards.health` re-exports both names, so existing importers
are unchanged.
"""
from __future__ import annotations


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
