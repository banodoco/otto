"""``otto.worker_brief`` — render one self-contained worker launch brief (WS-1a).

A worker brief is rendered from authorized records, never from prose: the
creator and its reply destination, the role and lane instructions at their fixed
revisions, exactly one outcome, the allowed and excluded paths, the base SHA and
the branch/commit policy, the focused proof, the escalation and stop rules, and
the helper policy.  The renderer refuses — before any launch — when required
information is absent (a missing authority or unavailable role text) rather than
emitting a brief with holes.

:func:`render_brief` returns the exact text together with its SHA-256 so the
caller can store the rendered text privately beside its source revisions and the
delivery record.  A brief binds one target repository, so a retry aimed at a
different repository is a different brief (a different digest), never a re-use of
the first.

Core owns the mechanism; a workspace supplies the records.  Nothing here names a
repository, workspace, board or operator path, and nothing reads beyond its
arguments.  Standard library only (Python 3.11+).
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Iterable, Sequence

__all__ = ["BriefError", "WorkerBrief", "brief_digest", "render_brief"]

#: A full Git object name: the base a worker patch must apply to.
_SHA = re.compile(r"\A[0-9a-f]{40}\Z")


class BriefError(ValueError):
    """A worker brief cannot be rendered from the records supplied."""


@dataclass(frozen=True)
class WorkerBrief:
    """The exact rendered brief, its SHA-256, and the revisions it consumed."""

    text: str
    sha256: str
    sources: tuple[tuple[str, str], ...]

    def __post_init__(self) -> None:
        if not self.text:
            raise BriefError("a rendered brief may not be empty")
        if self.sha256 != brief_digest(self.text):
            raise BriefError("brief sha256 does not match its exact text")


def brief_digest(text: str) -> str:
    """The SHA-256 of one exact rendered brief."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _text(name: str, value: object) -> str:
    """A required non-empty single-line value, or a refusal naming the field."""
    if not isinstance(value, str) or not value.strip():
        raise BriefError(f"missing required brief field: {name}")
    if "\n" in value.strip():
        raise BriefError(f"{name} must be a single line")
    return value.strip()


def _role_text(name: str, value: object) -> str:
    """Required verbatim prose (multi-line); absent leaves the brief unrenderable."""
    if not isinstance(value, str) or not value.strip():
        raise BriefError(f"unavailable role text: {name}")
    return value.strip()


def _lines(name: str, values: object) -> tuple[str, ...]:
    if isinstance(values, str) or not isinstance(values, Iterable):
        raise BriefError(f"{name} must be a sequence of lines")
    out = []
    for value in values:
        line = _text(name, value)
        out.append(line)
    return tuple(out)


def _section(title: str, lines: Sequence[str]) -> str:
    body = "\n".join(f"- {line}" for line in lines)
    return f"## {title}\n{body}\n"


def render_brief(
    *,
    creator: str,
    reply_to: str,
    outcome: str,
    repository: str,
    base_sha: str,
    branch: str,
    commit_policy: str,
    proof: Sequence[str],
    role_ref: str,
    role_revision: str,
    role_text: str,
    lane_ref: str,
    lane_revision: str,
    lane_text: str,
    allowed_paths: Sequence[str] = (),
    excluded_paths: Sequence[str] = (),
    escalation: str,
    stop_rules: str,
    helper_policy: str,
) -> WorkerBrief:
    """Render one versioned brief per attempt from the authorized records.

    Refuses (``BriefError``) when the creator or reply destination is absent (no
    authority to render) or the role/lane text is unavailable, and when the base
    is not a full Git object name — before any launch.
    """
    # Authority first: a brief with no creator or reply destination is not
    # renderable, whatever else is present.
    creator = _text("creator", creator)
    reply_to = _text("reply_to", reply_to)
    outcome = _text("outcome", outcome)
    repository = _text("repository", repository)
    base_sha = _text("base_sha", base_sha)
    if not _SHA.match(base_sha):
        raise BriefError("base_sha must be a full 40-character object name")
    branch = _text("branch", branch)
    commit_policy = _text("commit_policy", commit_policy)
    role_ref = _text("role_ref", role_ref)
    role_revision = _text("role_revision", role_revision)
    lane_ref = _text("lane_ref", lane_ref)
    lane_revision = _text("lane_revision", lane_revision)
    # The role and lane prose is the worker's instructions; without it there is
    # nothing to run.
    role_body = _role_text("role_text", role_text)
    lane_body = _role_text("lane_text", lane_text)
    proof_lines = _lines("proof", proof)
    if not proof_lines:
        raise BriefError("missing required brief field: proof")
    allowed = _lines("allowed_paths", allowed_paths)
    excluded = _lines("excluded_paths", excluded_paths)
    escalation = _role_text("escalation", escalation)
    stop_rules = _role_text("stop_rules", stop_rules)
    helper_policy = _role_text("helper_policy", helper_policy)

    blocks = [
        f"# Worker brief — {role_ref} @ {role_revision}\n",
        f"**Outcome:** {outcome}\n",
        f"**Repository:** {repository}\n",
        f"**Base:** {base_sha}\n",
        f"**Branch:** {branch}\n",
        f"**Commit policy:** {commit_policy}\n",
        f"**Creator:** {creator}\n",
        f"**Reply to:** {reply_to}\n",
        f"\n## Role instructions ({role_ref} @ {role_revision})\n{role_body}\n",
        f"\n## Lane instructions ({lane_ref} @ {lane_revision})\n{lane_body}\n",
        "\n" + _section("Allowed paths", allowed),
        "\n" + _section("Excluded paths", excluded),
        "\n" + _section("Focused proof", proof_lines),
        f"\n## Escalation\n{escalation}\n",
        f"\n## Stop rules\n{stop_rules}\n",
        f"\n## Helper policy\n{helper_policy}\n",
    ]
    text = "".join(blocks)
    sources = (
        ("role", f"{role_ref}@{role_revision}"),
        ("lane", f"{lane_ref}@{lane_revision}"),
        ("base", base_sha),
    )
    return WorkerBrief(text=text, sha256=brief_digest(text), sources=sources)
