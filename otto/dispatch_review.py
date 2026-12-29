"""Backward-compatible alias for :mod:`otto.packs.delivery.dispatch_review` (P3-4b, P3-F1b).

P3-4 co-located the first-party packs under ``otto/packs/**`` and P3-F1b lifted
the request/report vocabulary into :mod:`otto.core.review`; this module keeps the
pre-move flat path ``otto.dispatch_review`` importable for the ``dev/``
workspace, which must also run under the pinned released Otto (where the flat
module is native). It re-exports and defines nothing of its own.
"""
from otto.core.review import (  # noqa: F401
    MultiRepositoryReviewRequest,
    ReviewRange,
    ReviewReport,
    ReviewRequest,
)
from otto.packs.delivery.dispatch_admission import evaluate_admission  # noqa: F401
from otto.packs.delivery.dispatch_events import repository, sha  # noqa: F401
from otto.packs.delivery.dispatch_review import (  # noqa: F401
    admitted_repairs,
    record_verdict,
    start_review,
)
