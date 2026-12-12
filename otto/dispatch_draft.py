"""Read back an existing draft after one independently authorized task push."""
from collections.abc import Callable
from dataclasses import dataclass, replace
import math
import re
import time


class DraftError(ValueError):
    """Reconcile the original draft and push before taking further action."""


@dataclass(frozen=True)
class Draft:
    """One provider observation. The adapter verifies repo for both refs."""

    repo: str
    number: int
    branch: str
    base_branch: str
    base_sha: str
    head_sha: str
    state: str
    draft: bool


def _check(row):
    if (type(row) is not Draft or type(row.number) is not int or row.number < 1
            or row.state != "open" or row.draft is not True
            or not isinstance(row.repo, str) or not re.fullmatch(r"[^/\s]+/[^/\s]+", row.repo)
            or row.branch == row.base_branch
            or not all(isinstance(s, str) and re.fullmatch(r"\S+", s)
                       for s in (row.branch, row.base_branch))
            or not all(isinstance(s, str) and re.fullmatch(r"[0-9a-f]{40}", s)
                       for s in (row.base_sha, row.head_sha))):
        raise DraftError("expected an exact open draft with both commit IDs")


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def wait_for_draft(before: Draft, new_head: str, *,
                   read: Callable[[float], list[Draft] | tuple[Draft, ...]],
                   deadline: float, delays: tuple[float, ...] = (),
                   clock=time.monotonic, sleep=time.sleep) -> Draft:
    """Require the original draft at the exact pushed head before the deadline.

    The host checks the pre-push draft against its grant, and verifies the Git
    destination independently. The observed PR base can lag that destination.
    Pass a read-only query returning all matches, honoring the supplied absolute
    monotonic deadline. Each delay permits one extra read of the same draft
    after seeing its exact old head. Omit delays for a strict proof recheck.
    """
    _check(before)
    expected = replace(before, head_sha=new_head)
    _check(expected)
    if before == expected:
        raise DraftError("expected a changed head after refresh")
    if (not _finite(deadline) or type(delays) is not tuple
            or not all(_finite(d) and d >= 0 for d in delays)):
        raise DraftError("expected a finite deadline and bounded retry delays")

    def remaining():
        now = clock()
        if not _finite(now) or now >= deadline:
            raise DraftError("draft readback deadline expired")
        return deadline - now

    remaining()
    for attempt in range(len(delays) + 1):
        rows = read(deadline)
        left = remaining()
        if type(rows) not in (tuple, list) or len(rows) != 1:
            raise DraftError("expected one matching draft")
        row = rows[0]
        _check(row)
        if row == expected:
            return row
        if row != before:
            raise DraftError("draft identity, base or head changed")
        if attempt == len(delays):
            raise DraftError("draft still reports its pre-push head")
        sleep(min(delays[attempt], left))
        remaining()
