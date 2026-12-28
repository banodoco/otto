"""One outcome and refusal channel (P1-0b).

The framework previously grew several refusal and diagnostic shapes at once:
built-in preconditions raise ``builtins.Refusal``, located diagnostics raise
``ids.LocatedError``, health reports ``health.Finding`` records, and the
dispatch carriers kept their own ``dispatch_state.Refusal``. This module is the
one home for all of them and the catchability rule that binds them: a refusal
is a ``Refused`` (and so a ``ValueError``), a resolved seam result is an
``Outcome``, and the code a refusal carries is a bare token from the ``CODES``
registry — never a prefix buried in a message string (no
``"missing-authority:"`` convention).

The P3-4 carrier migration has landed: ``dispatch_state.Refusal`` — the
secondary ``Refusal(ValueError)`` copy — is gone, and the dispatch modules
raise and catch this module's ``Refused`` directly. ``builtins.Refusal``
remains the *named* built-in carrier (it carries its ``Gate``), but it is now
raised and caught as itself, with no ``_GateFailure(gate)`` effect-path
translation and no ``ValueError(gate.message)`` record-path translation: both
were removed atomically at ``P3-4``. ``dispatch_types.Finding`` stays the
dispatch pack's own collected diagnostic record; it reads through the one
``health.project_finding`` projection, and it is *not* folded into ``Outcome``
because ``Outcome``'s own invariant (``ok`` iff no ``code``) contradicts a
non-blocking finding that still names a code.

This module imports nothing from the rest of ``otto`` so every seam can depend
on it without a cycle: an identified location is duck-typed as ``.path`` /
``.line`` (``ids.SourceLocation`` satisfies it).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Mapping

__all__ = [
    "CODES",
    "CodeRegistry",
    "Outcome",
    "REQUIRED_CODES",
    "Refused",
]


#: The codes this card owns. The Pass 0 break-test (Seam 2) caught a closed
#: constructor that raised ``TypeError`` on the first four and omitted the
#: last two; the registry must carry all six or composition is a hard error.
REQUIRED_CODES = (
    "custody-identity",
    "known-red-conflict",
    "known-red-unowned",
    "list-empty",
    "list-invalid-element",
    "unresolved-binding",
)


def _token(value, what: str) -> str:
    """A code is one nonempty token; its detail is the human message."""
    text = str(value)
    if not text or text != text.strip() or any(c.isspace() for c in text):
        raise ValueError(f"{what} must be one nonempty token: {text!r}")
    return text


class Refused(ValueError):
    """The one refusal on the channel: a code plus its resolved detail.

    A refusal is a ``ValueError`` so a caller guarding only against malformed
    input still catches it, and a caller that needs to tell a refusal apart
    catches ``Refused`` (or a named carrier that subclasses it) *before* a
    broad ``except ValueError``. ``where`` renders ``path:line: body`` when a
    located source is supplied, and the message alone otherwise.
    """

    def __init__(self, code: str, detail: str = "", *, where=None, **extra):
        self.code = _token(code, "refusal code")
        self.detail = str(detail)
        self.where = where
        self.extra = dict(extra)
        super().__init__(self.render())

    def render(self) -> str:
        body = self.detail or self.code
        if self.where is not None:
            return f"{self.where.path}:{self.where.line}: {body}"
        return body

    def to_dict(self) -> dict:
        out = {"code": self.code, "detail": self.detail}
        if self.where is not None:
            out["where"] = {"path": self.where.path, "line": self.where.line}
        out.update(self.extra)
        return out


class CodeRegistry:
    """Owned codes validated once at composition; open codes pass opaquely.

    ``compose`` unions the base owned set with codes computed from signals and
    contributed by selected verified packs, then validates that every required
    code is present — a missing owned code is a composition error
    (``TypeError``), never a silent gap. A code the registry does not own is
    an *external* code: it is preserved as an opaque value, never renamed and
    never rejected, because a verified pack's vocabulary is pinned elsewhere.
    An owned code carries no ``prefix:`` — the code is the token and its
    detail is the message.
    """

    def __init__(self, owned: Iterable[str] = (), external: Iterable[str] = ()):
        self._owned = frozenset(_token(c, "owned code") for c in owned)
        self._external = frozenset(_token(c, "external code") for c in external)
        missing = frozenset(REQUIRED_CODES) - self._owned
        if missing:
            raise TypeError("owned codes missing at composition: "
                            + ", ".join(sorted(missing)))
        prefixed = sorted(c for c in self._owned if ":" in c)
        if prefixed:
            raise TypeError("owned code embeds a prefix (the code is the token, "
                            "the detail is the message): " + ", ".join(prefixed))

    @property
    def owned(self) -> frozenset:
        return self._owned

    @property
    def external(self) -> frozenset:
        return self._external

    def is_owned(self, code) -> bool:
        return str(code) in self._owned

    def validate(self, code) -> str:
        """Return ``code`` unchanged: owned, else preserved as opaque external."""
        return _token(code, "code")

    @classmethod
    def compose(cls, *, signals: Iterable[str] = (), packs: Iterable[Iterable[str]] = (),
                external: Iterable[str] = ()) -> "CodeRegistry":
        """Owned codes include every computed signal's and selected pack's."""
        owned = set(REQUIRED_CODES)
        owned.update(_token(c, "signal code") for c in signals)
        for pack in packs:
            owned.update(_token(c, "pack code") for c in pack)
        return cls(owned=owned, external=external)


#: The composition-time registry every seam resolves its codes against.
CODES = CodeRegistry.compose()


@dataclass(frozen=True)
class Outcome:
    """A seam's non-exceptional result: resolved, or a refusal *not* raised.

    ``ok`` is the outcome's own verdict and nothing else. A caller that also
    computes a process exit code (health, for one) must not fold that code
    into ``ok``: ``resolution['ok']`` stays independent of the exit status.
    """

    ok: bool
    code: str | None = None
    detail: str = ""
    where: object | None = None
    values: Mapping = field(default_factory=dict)

    def __post_init__(self):
        if not self.ok and not self.code:
            raise ValueError("a refused outcome must name its code")
        if self.ok and self.code:
            raise ValueError("a resolved outcome carries no refusal code")

    def __bool__(self) -> bool:
        return self.ok

    @classmethod
    def resolved(cls, **values) -> "Outcome":
        return cls(ok=True, values=dict(values))

    @classmethod
    def refused(cls, code: str, detail: str = "", *, where=None,
                **values) -> "Outcome":
        return cls(ok=False, code=_token(code, "refusal code"),
                   detail=str(detail), where=where, values=dict(values))

    @classmethod
    def from_refused(cls, exc: "Refused") -> "Outcome":
        return cls(ok=False, code=exc.code, detail=exc.detail, where=exc.where,
                   values=dict(exc.extra))

    def raise_if_refused(self) -> "Outcome":
        """Turn a refused outcome back into the one raised refusal."""
        if not self.ok:
            exc = Refused(self.code, self.detail, where=self.where)
            exc.extra = dict(self.values)
            raise exc
        return self

    def to_dict(self) -> dict:
        out = {"ok": self.ok}
        if not self.ok:
            out["code"] = self.code
            out["detail"] = self.detail
            if self.where is not None:
                out["where"] = {"path": self.where.path, "line": self.where.line}
        out.update(self.values)
        return out
