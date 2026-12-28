"""Backward-compatible alias for :mod:`otto.packs.delivery.dispatch_review` (P3-4b).

P3-4 co-located the first-party packs under ``otto/packs/**``; this module
keeps the pre-move flat path ``otto.dispatch_review`` importable for the ``dev/`` workspace,
which must also run under the pinned released Otto (where the flat module is
native). It re-exports and defines nothing of its own.
"""
from otto.packs.delivery.dispatch_review import (  # noqa: F401
    MultiRepositoryReviewRequest,
    ReviewRange,
    ReviewReport,
    ReviewRequest,
    admitted_repairs,
    asdict,
    dataclass,
    evaluate_admission,
    re,
    record_verdict,
    repository,
    sha,
    start_review,
)
