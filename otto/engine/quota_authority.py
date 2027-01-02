"""MQ-2: who may ask for a machine, why a request was refused, and what to do next.

:mod:`otto.core.machine_quotas` counts machines and refuses on limits. It cannot
know what a workspace's *standing permissions* say. This module joins the two,
read-only, on top of both public APIs and changes neither:

* **Explicit allocation eligibility.** A role may start machines only where the
  trusted permission ledger (:mod:`otto.permissions`) carries a ``go`` rule that
  names that role *and* :data:`ALLOCATION_ACTION` exactly. A wildcard actor
  (``*``), a wildcard action (``*``, ``fleet.*``), a self-resolving ``ask_*`` or
  the packaged defaults alone never qualify -- ``wildcard-only-refused``.
* **Trusted role mapping.** The authority is the live appointment, never a label
  or a post. One permission role name (``lead``) can be held at workspace level
  (Initiative Lead) and at release level (Release Lead); the *scope level of the
  appointment* decides which, and a request is refused unless that scope covers
  the target (``out-of-scope``). A Release Lead for ``r1`` cannot act for ``r2``
  or as the Initiative Lead (RS1-6: ``cross-release-refused`` unless the trusted
  appointment declares cross-release authority for that release).
* **Fail closed on a stale policy.** The ledger must have been read from the
  immutable commit the host attested, with a clean ledger path and an unexpired
  read. Otherwise nothing is granted (``stale-policy``).
* **Owner-only fences stay owner-only.** Ceilings, spend, billing and policy are
  the owner's. This module has no write path: a board message, a self-approval
  or an unsupported request resolves to a refusal and changes no grant.
* **Manual escalation.** The four steps of ``allocation.md#when-capacity-runs-out``
  as addressed board messages and a consultation record. A reply is a record; no
  software reads it as a grant.
* **Operator view.** One explanation of every decision: a heading that says the
  request is not queued, the limiting reason and its support code, usage
  (workspace-qualified when more than one workspace appears), pending cleanup on
  the machine's own row, and numbered next safe actions.

Nothing here reserves, launches, sends or writes. Session, generation and
holder-epoch fencing stay with :class:`~otto.core.machine_quotas.QuotaController`
under its own lock; this layer only decides whether the request may reach it.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
import textwrap
import tomllib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import Callable, Iterable, Mapping

from .. import permissions as perms
from ..core import machine_quotas as mq
from ..core.board_codec import BoardMessage, format_message
from ..core.documents import matches

ALLOCATION_ACTION = "fleet.lifecycle"
"""The one declared action that stands for starting a machine for an approved run.

The action vocabulary is closed and only core extends it, so allocation reuses the
fleet action. Eligibility is an *exact* ``(role, action)`` rule: ``fleet.*`` and
``*`` are wildcards and never count.
"""

ASK_ONCE_RULINGS = ("decline", "wait", "release-eligible-work", "assign-spare-capacity", "refer-to-owner")
"""What the Chairman and the Lead may rule. Recorded, never executed, by this module."""

OPERATIONS = ("reserve", "transfer", "appoint_lane", "approve_dispatcher", "cancel", "stop", "release",
              "expand_storage", "renew")
"""The privileged Fleet operations :meth:`QuotaAuthorityResolver.authorize_operation` judges."""

_CLEANUP_OPERATIONS = frozenset({"cancel", "stop", "release"})


# --------------------------------------------------------------------------- #
# Refusals this layer adds. ``machine_quotas.REFUSALS`` stays the one table for
# the controller's own codes; these never reach the controller.
# --------------------------------------------------------------------------- #

_OWNER = ("Nothing in the quota system can change this. Ask the Owner for a ruling in protected policy.",
          "The Owner applies any change. A board message, comment or approval from anyone else changes nothing.")

AUTHORITY_REFUSALS: Mapping[str, tuple[str, tuple[str, ...]]] = MappingProxyType({
    "stale-policy": (mq.POLICY, (
        "Do not retry from this session. Editing the working tree cannot make this ledger current.",
        "Have the policy owner land the ledger on the protected branch and re-attest its commit, "
        "then reload the trusted ledger.",
        "Retry with the same operation ID ({operation}) once the pinned commit and the ledger agree.")),
    "owner-fence-broken": (mq.POLICY, (
        "Do not use this ledger for allocation. It lets a role act inside an owner-only gate: {detail}",
        "Ask the policy owner to restore the owner_only rules, then reload the trusted ledger.",
        "Retry with the same operation ID ({operation}) afterwards.")),
    "unknown-actor": (mq.AUTHORITY, (
        "Get an appointment for {actor} in this role recorded by the appointment authority.",
        "Request again from the live session, under a role that is mapped for allocation.")),
    "out-of-scope": (mq.AUTHORITY, (
        "Have the role accountable for {target} make the request.",
        "An appointment covers only its own scope. Another level or another scope cannot be borrowed.")),
    "cross-release-refused": (mq.AUTHORITY, (
        "Request against the release this appointment covers, or have the Initiative Lead make the request.",
        "For work in another release, have the trusted appointment record cross-release authority for it.",
        "Then retry with the same operation ID ({operation}).")),
    "wildcard-only-refused": (mq.AUTHORITY, (
        "A wildcard rule is never allocation eligibility. No rule names {role} and " + ALLOCATION_ACTION
        + " together.",
        "Ask the policy owner to commit an explicit {role} rule for " + ALLOCATION_ACTION
        + " on the protected branch.",
        "Retry with the same operation ID ({operation}) after the pinned ledger commit changes.")),
    "not-eligible": (mq.AUTHORITY, (
        "{detail}",
        "Use an assigned machine under its existing permit, or have an eligible accountable role request one.")),
    "owner-only": (mq.POLICY, _OWNER),
    "self-approval-refused": (mq.AUTHORITY, (
        "Ask a different approver who is not party to this request.",
        "An unavailable or conflicted approver cannot approve their own request.")),
    "board-message-refused": (mq.AUTHORITY, (
        "A board message records a discussion. It is never a grant and changes no limit or permission.",
        "Have the authorised role or operator apply any change through the protected Fleet controls.",
        "Then retry with the same operation ID ({operation}).")),
    "unsupported-request": (mq.AUTHORITY, (
        "This kind of request is not part of the allocation contract. The supported request is one machine "
        "for an approved run.",
        "Ask the role that owns the matter. Nothing was changed.")),
})

#: Change requests that reach an owner-only gate, and the declared gate action each one is.
OWNER_FENCED_CHANGES: Mapping[str, str] = MappingProxyType({
    "raise-ceiling": "spend.commit", "raise-budget": "spend.commit", "change-spend-cap": "spend.commit",
    "change-policy": "spend.commit", "change-delegation": "spend.commit", "change-billing": "billing.change",
})

_LEVELS = mq.LEVELS
_HEADINGS = MappingProxyType({
    "within-limits": "WITHIN LIMITS: this run may request a machine",
    "no-room": "NO ROOM: this request is not queued",
    "authority": "AUTHORITY REFUSED: this caller may not make this request",
    "not-eligible": "NOT ELIGIBLE: this project run cannot take a machine yet",
    "settle-first": "SETTLE FIRST: this run's existing allocation needs attention",
    "refused": "REFUSED: this request cannot proceed as stated",
    "existing": "ALREADY ALLOCATED: this run holds a slot",
    "inventory": "MACHINES HELD",
})
_NOT_QUEUED = "Nothing was reserved, started or sent. This request is not queued."
_NO_AUTOMATIC = "Nothing retries, upgrades or evicts automatically."


def _stamp(at: float | None) -> str:
    return "none" if at is None else datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%d %H:%MZ")


def _duration(seconds: float) -> str:
    hours, minutes = divmod(int(seconds) // 60, 60)
    return f"{hours}h{minutes:02d}m" if hours else f"{minutes}m"


def _hours(seconds: float) -> str:
    return f"{round(seconds / 3600, 1):g}"


def _key_parts(key: str) -> tuple[str, str | None, str]:
    """``(level, workspace or None, name)`` of a canonical scope key."""

    level, _, rest = key.partition(":")
    parts = rest.split("/")
    return level, (None if level == "portfolio" else parts[0]), parts[-1]


def _place(key: str, qualify: bool = False) -> str:
    level, workspace, name = _key_parts(key)
    base = f"{level} {name}"
    return f"{base} in {workspace}" if qualify and workspace and level in ("release", "lane") else base


# --------------------------------------------------------------------------- #
# The trusted ledger read, and what a ledger says about allocation
# --------------------------------------------------------------------------- #

def _declaration(root: Path) -> dict | None:
    try:
        return tomllib.loads((root / "otto.toml").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
        raise perms.PermissionError(f"cannot read the workspace declaration at {root / 'otto.toml'}: {exc}") from exc


def inspect_ledger_path(root: str | Path, path: str) -> tuple[bool, str | None]:
    """``(not trusted clean, why inspection failed)`` for the working tree's ledger file.

    Cleanliness is only ever *proved*: a ``git status`` that cannot run, exits
    non-zero or prints nothing readable is a failed inspection, which is reported
    as not clean -- never as clean.
    """

    try:
        result = subprocess.run(["git", "-C", str(root), "status", "--porcelain", "--", path],
                                capture_output=True, text=True, check=False)
    except (OSError, UnicodeError, subprocess.SubprocessError) as error:
        return True, f"git status could not run: {type(error).__name__}"
    if result.returncode != 0:
        return True, f"git status exited {result.returncode}"
    return bool(result.stdout.strip()), None


def ledger_path_is_dirty(root: str | Path, path: str) -> bool:
    """True unless the working tree's ledger file is *verifiably* identical to what is committed.

    A dirty ledger is never what is trusted -- the committed blob is -- but a
    session that edited it has attempted to widen its own authority, so allocation
    refuses until the tree is clean. A cleanliness check that fails to run is
    treated as dirty (fail closed).
    """

    return inspect_ledger_path(root, path)[0]


@dataclass(frozen=True)
class TrustedLedger:
    """One ledger read from its trusted source, and the facts that bound its freshness.

    ``commit`` is the immutable commit it was read from (``None`` for the packaged
    defaults, ``""`` for an enrolled ledger read outside any commit).
    """

    ledger: perms.PermissionLedger
    commit: str | None
    source: str                                 # "packaged" | "enrolled"
    path: str | None = None
    dirty: bool = False
    expires_at: datetime | None = None
    inspection_error: str | None = None         # why cleanliness could not be proved; ``dirty`` is then true

    @property
    def digest(self) -> str:
        """A canonical content digest: byte-identical text, byte-identical digest."""

        return hashlib.sha256(perms.render_ledger(self.ledger).encode("utf-8")).hexdigest()


def read_trusted_ledger(root: str | Path, *, declaration: Mapping | None = None, ref: str | None = None,
                        trusted_commit: str | None = None, vocabulary: perms.RoleVocabulary | None = None,
                        expires_at: datetime | None = None) -> TrustedLedger:
    """Read the workspace's ledger exactly as :func:`otto.permissions.load_workspace_permissions` does.

    Adds only what allocation needs to judge freshness: the source, the ledger path
    and whether that path is dirty in the working tree.
    """

    root = Path(root)
    declaration = declaration if declaration is not None else _declaration(root)
    ledger, commit = perms.load_workspace_permissions(
        root, declaration=declaration, ref=ref, trusted_commit=trusted_commit, vocabulary=vocabulary)
    path = perms.declaration_source(declaration)
    if path is None:
        return TrustedLedger(ledger, None, "packaged", expires_at=expires_at)
    dirty, error = inspect_ledger_path(root, path)
    return TrustedLedger(ledger, commit, "enrolled", path, dirty, expires_at, error)


@dataclass(frozen=True)
class Eligibility:
    """What one ledger says about one role starting machines."""

    role: str
    eligible: bool
    code: str | None
    detail: str
    decision: str | None = None
    rule: str | None = None             # the rule that governs the ledger's answer
    explicit_rule: str | None = None    # the rule that names this role and the action exactly


def allocation_eligibility(ledger: perms.PermissionLedger, role: str, *, at: datetime) -> Eligibility:
    """Is ``role`` explicitly eligible to start machines under ``ledger``?

    Two things must hold: the ledger's strict order resolves ``(role, fleet.lifecycle)``
    to ``go``, and a live ``go`` rule names that role and that action exactly. A rule
    reached only through ``actor = "*"``, ``action = "*"`` or ``fleet.*`` is not that.
    """

    try:
        decision = ledger.resolve(role, ALLOCATION_ACTION, at=at)
        matched = ledger.matching(role, ALLOCATION_ACTION, at=at)
    except perms.PermissionError as error:
        text = str(error)
        code = "unknown-actor" if "role vocabulary" in text else "not-eligible"
        return Eligibility(role, False, code, f"the ledger cannot resolve {role}: {text}")
    if decision.decision != perms.GO:
        how = {perms.DENY: "denies it", perms.OWNER_ONLY: "reserves it to the owner",
               perms.ASK_LEAD: "requires asking a Lead first",
               perms.ASK_CHAIRMAN: "requires asking the Chairman first"}[decision.decision]
        return Eligibility(role, False, "not-eligible",
                           f"the ledger {how} for {role} ({ALLOCATION_ACTION}, rule {decision.rule})",
                           decision.decision, decision.rule)
    exact = [rule for _, rule in matched if rule.actor == role and rule.action == ALLOCATION_ACTION]
    explicit = next((rule for rule in exact if rule.decision == perms.GO), None)
    if explicit is None and exact:
        return Eligibility(role, False, "not-eligible",
                           f"rule {exact[0].id} names {role} and {ALLOCATION_ACTION} but is {exact[0].decision}, which "
                           "only resolves to go by self-approval; allocation needs an explicit go rule",
                           decision.decision, exact[0].id)
    if explicit is None:
        return Eligibility(role, False, "wildcard-only-refused",
                           f"{role} reaches {ALLOCATION_ACTION} only through rule {decision.rule}, a wildcard or "
                           f"default; allocation needs a rule naming {role} and {ALLOCATION_ACTION} exactly",
                           decision.decision, decision.rule)
    return Eligibility(role, True, None, f"explicit rule {explicit.id}", decision.decision, decision.rule, explicit.id)


def fence_findings(ledger: perms.PermissionLedger, *, at: datetime, platform: perms.LiveFence | None = None,
                   broker: perms.LiveFence | None = None) -> tuple[str, ...]:
    """Every way ``ledger`` lets a non-owner act inside an owner-only gate, or drifts from live fences.

    Static: each non-owner role must resolve every gate action to ``NO-GO``. Live
    (only when both sources are given): the over-claims and unavailable sources that
    :func:`otto.permissions.verify_fences` reports.
    """

    gates = [action for action in perms.ACTIONS
             if any(matches(PurePosixPath(action), glob) for glob in perms.GATE_GLOBS)]
    findings = []
    for role in ledger.vocabulary.roles[:-1]:
        for action in gates:
            decision = ledger.resolve(role, action, at=at)
            if decision.outcome != "NO-GO":
                findings.append(f"{role} may {decision.outcome} {action} (rule {decision.rule})")
    if platform is not None and broker is not None:
        findings.extend(f"{found.kind}: {found.detail}"
                        for found in perms.verify_fences(ledger, platform=platform, broker=broker)
                        if found.kind in ("over_claim", "unavailable"))
    return tuple(findings)


# --------------------------------------------------------------------------- #
# Packaged vs enrolled
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class RoleComparison:
    role: str
    packaged: Eligibility
    enrolled: Eligibility

    @property
    def changed(self) -> bool:
        return self.packaged.eligible != self.enrolled.eligible or self.packaged.code != self.enrolled.code


@dataclass(frozen=True)
class LedgerComparison:
    """The exact difference between the packaged defaults and a workspace's enrolled ledger."""

    source: str
    commit: str | None
    packaged_digest: str
    enrolled_digest: str
    roles: tuple[RoleComparison, ...]
    rules_added: tuple[str, ...]
    rules_removed: tuple[str, ...]
    rules_changed: tuple[str, ...]
    packaged_default: str
    enrolled_default: str
    packaged_gates: tuple[str, ...]
    enrolled_gates: tuple[str, ...]
    fence_findings: tuple[str, ...]

    @property
    def identical(self) -> bool:
        return self.packaged_digest == self.enrolled_digest

    @property
    def gained(self) -> tuple[str, ...]:
        return tuple(r.role for r in self.roles if r.enrolled.eligible and not r.packaged.eligible)

    @property
    def lost(self) -> tuple[str, ...]:
        return tuple(r.role for r in self.roles if r.packaged.eligible and not r.enrolled.eligible)

    @property
    def fences_preserved(self) -> bool:
        return not self.fence_findings and self.enrolled_gates == self.packaged_gates

    def render(self) -> str:
        lines = [f"Allocation eligibility ({ALLOCATION_ACTION}): packaged defaults vs {self.source} ledger"
                 + (f" at {self.commit}" if self.commit else ""),
                 "Packaged and enrolled ledgers are identical." if self.identical
                 else f"Rules: +{len(self.rules_added)} added, -{len(self.rules_removed)} removed, "
                      f"~{len(self.rules_changed)} changed",
                 f"Default: {self.packaged_default} -> {self.enrolled_default} (never go)",
                 f"Owner-only gates: {'preserved' if self.fences_preserved else 'BROKEN'} "
                 f"({', '.join(self.enrolled_gates) or 'none'})"]
        for item in self.roles:
            was = "eligible" if item.packaged.eligible else f"refused [{item.packaged.code}]"
            now = "eligible" if item.enrolled.eligible else f"refused [{item.enrolled.code}]"
            lines.append(f"  {item.role:<14} packaged {was:<28} enrolled {now}")
        lines.extend(f"  FENCE {finding}" for finding in self.fence_findings)
        return "\n".join(lines) + "\n"


def compare_packaged_and_enrolled(trusted: TrustedLedger, *, at: datetime) -> LedgerComparison:
    """Show what enrolment changes about allocation, never trusting either side blindly.

    The packaged side is the shipped ledger read under the enrolled ledger's own
    vocabulary. Both sides are judged by the same :func:`allocation_eligibility`,
    so the packaged defaults must come out refused (they grant allocation only
    through wildcards) and an enrolled ledger only gains eligibility by explicit rule.
    """

    enrolled = trusted.ledger
    packaged = perms.packaged_permissions(vocabulary=enrolled.vocabulary)
    before = {rule.id: perms.rule_content_hash(rule) for rule in packaged.rules}
    after = {rule.id: perms.rule_content_hash(rule) for rule in enrolled.rules}
    return LedgerComparison(
        source=trusted.source, commit=trusted.commit,
        packaged_digest=hashlib.sha256(perms.render_ledger(packaged).encode("utf-8")).hexdigest(),
        enrolled_digest=trusted.digest,
        roles=tuple(RoleComparison(role, allocation_eligibility(packaged, role, at=at),
                                   allocation_eligibility(enrolled, role, at=at))
                    for role in enrolled.vocabulary.roles),
        rules_added=tuple(sorted(set(after) - set(before))),
        rules_removed=tuple(sorted(set(before) - set(after))),
        rules_changed=tuple(sorted(i for i in set(before) & set(after) if before[i] != after[i])),
        packaged_default=packaged.default, enrolled_default=enrolled.default,
        packaged_gates=perms.owner_only_gates(packaged), enrolled_gates=perms.owner_only_gates(enrolled),
        fence_findings=fence_findings(enrolled, at=at))


# --------------------------------------------------------------------------- #
# Trusted role mapping
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class MappedRole:
    """What one ``(appointed role, level)`` means for allocation."""

    ledger_role: str        # the permission role whose rules govern it
    title: str              # the responsibility it is held as
    provisions: bool = True


@dataclass(frozen=True)
class RoleMap:
    """``(appointed role name, scope level) -> MappedRole``. Keyed by level on purpose.

    One role name used at two levels is two entries, so ``lead`` at workspace
    level is an Initiative Lead and ``lead`` at release level is a Release Lead.
    An absent entry is an unmapped role and is refused.
    """

    entries: Mapping[tuple[str, str], MappedRole]

    def get(self, role: str, level: str) -> MappedRole | None:
        return self.entries.get((role, level))

    @classmethod
    def for_vocabulary(cls, vocabulary: perms.RoleVocabulary | None = None) -> "RoleMap":
        """The shipped ladder: chairman at the portfolio, lead at workspace and release, orchestrator at the lane."""

        roles = (vocabulary or perms.SHIPPED_VOCABULARY).roles
        worker, orchestrator, lead, chairman = roles[0], roles[1], roles[2], roles[3]
        return cls(MappingProxyType({
            (chairman, "portfolio"): MappedRole(chairman, "Chairman"),
            (lead, "workspace"): MappedRole(lead, "Initiative Lead"),
            (lead, "release"): MappedRole(lead, "Release Lead"),
            (orchestrator, "lane"): MappedRole(orchestrator, "Orchestrator"),
            (worker, "lane"): MappedRole(worker, "Worker", provisions=False)}))

    @classmethod
    def of(cls, entries: Mapping[tuple[str, str], MappedRole]) -> "RoleMap":
        for (role, level), mapped in entries.items():
            if level not in _LEVELS:
                raise ValueError(f"unknown level {level!r} for role {role!r}")
            if not isinstance(mapped, MappedRole):
                raise ValueError(f"{role!r}@{level} must map to a MappedRole")
        return cls(MappingProxyType(dict(entries)))


@dataclass(frozen=True)
class AuthorityVerdict:
    """Whether one request may reach the controller, and on whose authority."""

    eligible: bool
    code: str | None
    detail: str
    claim_role: str
    target: str
    title: str | None = None
    ledger_role: str | None = None
    level: str | None = None
    granted_scope: str | None = None
    rule: str | None = None
    ledger_commit: str | None = None
    policy_digest: str | None = None

    @property
    def kind(self) -> str | None:
        return AUTHORITY_REFUSALS[self.code][0] if self.code else None

    @property
    def authority_line(self) -> str:
        if not self.eligible:
            return f"REFUSED [{self.code}]"
        place = _place(self.granted_scope)
        pinned = f" @ {self.ledger_commit[:12]}" if self.ledger_commit else ""
        return f"{self.title} ({place}), ledger rule {self.rule}{pinned}"


@dataclass(frozen=True)
class _Resolved:
    """The one live appointment a request was resolved to, and the facts to report about it."""

    grant: mq.RoleGrant
    role: MappedRole
    facts: Mapping[str, str]


_OBJECT_ID = re.compile(r"[0-9a-f]{40}")


def _is_object_id(value: object) -> bool:
    """An exact, lowercase, 40-character hexadecimal Git object id. No prefix, no case folding, no trimming."""

    return isinstance(value, str) and _OBJECT_ID.fullmatch(value) is not None


class QuotaAuthorityResolver:
    """Resolve one request against the trusted ledger and the live appointment.

    Everything it reads is injected and read-only: the :class:`AuthorityReader`
    (the same port the controller uses), one :class:`TrustedLedger`, a
    :class:`RoleMap`, the host-attested ``pinned_commit`` and the clock. It has no
    method that writes a ledger, a policy, a grant or a reservation.

    ``cross_release`` is the trusted appointment's own declaration of cross-release
    authority: ``{role slot: releases}`` (``slot`` as in ``RoleGrant.slot``, e.g.
    ``"lead@release:studio/r1"``). Absent means the appointment covers its own
    release only.
    """

    def __init__(self, authority: mq.AuthorityReader, trusted: TrustedLedger, role_map: RoleMap, *,
                 pinned_commit: str | None = None,
                 cross_release: Mapping[str, Iterable[str]] | None = None,
                 clock: Callable[[], datetime] | None = None,
                 platform: perms.LiveFence | None = None, broker: perms.LiveFence | None = None) -> None:
        self.authority, self.trusted, self.role_map = authority, trusted, role_map
        self.pinned_commit = pinned_commit
        self._cross = {slot: frozenset(releases) for slot, releases in (cross_release or {}).items()}
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._live = (platform, broker)

    def with_pinned_commit(self, commit: str | None) -> "QuotaAuthorityResolver":
        """The same resolver under a newer host attestation. The ledger read is not refreshed."""

        other = QuotaAuthorityResolver(self.authority, self.trusted, self.role_map, pinned_commit=commit,
                                       clock=self._clock, platform=self._live[0], broker=self._live[1])
        other._cross = self._cross
        return other

    # ----- policy freshness ------------------------------------------------

    def stale_reason(self, at: datetime | None = None) -> str | None:
        """Why the ledger cannot be relied on right now, or ``None``."""

        at, trusted = at or self._clock(), self.trusted
        if trusted.dirty:
            if trusted.inspection_error is not None:
                return (f"the working tree's {trusted.path} could not be proved identical to the committed "
                        f"ledger ({trusted.inspection_error}); an unverifiable tree is never treated as clean")
            return (f"the working tree's {trusted.path} differs from the committed ledger; "
                    "the committed ledger is read, but a session has edited the file")
        if trusted.expires_at is not None and at >= trusted.expires_at:
            return f"the ledger read expired at {trusted.expires_at.isoformat()}"
        if trusted.source == "enrolled":
            if not trusted.commit:
                return "the enrolled ledger was not read from an immutable commit"
            if not _is_object_id(trusted.commit):
                return "the enrolled ledger's commit is not an exact lowercase 40-character commit id"
            if self.pinned_commit is None:
                return "no host-attested trusted commit pin was supplied for the enrolled ledger"
            if not _is_object_id(self.pinned_commit):
                return ("the host-attested commit pin is not an exact lowercase 40-character commit id; "
                        "a prefix, ref name or malformed pin is never matched")
            if trusted.commit != self.pinned_commit:
                return (f"the ledger was read at {trusted.commit[:12]}, but the trusted pinned commit "
                        f"is {self.pinned_commit[:12]}")
        return None

    # ----- the decision ----------------------------------------------------

    def _verdict(self, claim: mq.ActorClaim, target: str, code: str | None, detail: str,
                 **facts) -> AuthorityVerdict:
        return AuthorityVerdict(code is None, code, detail, claim.role, target,
                                ledger_commit=self.trusted.commit, policy_digest=self.trusted.digest, **facts)

    def _declared(self, grant: mq.RoleGrant, release: str | None) -> bool:
        return release is not None and release in self._cross.get(grant.slot, frozenset())

    def _reaches(self, grant: mq.RoleGrant, target: mq.ScopePath) -> bool:
        """Does this grant cover ``target``: by its own scope, or by a declared cross-release authority."""

        return grant.scope.key in target.keys().values() or (
            self._declared(grant, target.release) and grant.scope.level == "release"
            and grant.scope.workspace == target.workspace)

    def _sponsor_failure(self, grant: mq.RoleGrant, target: mq.ScopePath, at: datetime,
                         seen: frozenset[str] = frozenset()) -> tuple[str, str] | None:
        """Why ``grant``'s delegation cannot be relied on for ``target``, or ``None``.

        Applies to **every** delegated grant, a declared cross-release one included: a
        declaration says which releases the appointment may reach, never that the
        sponsor still stands behind it. The sponsor must be a live appointee holding a
        strictly broader grant that reaches ``target``, mapped for allocation and
        explicitly eligible under the trusted ledger, and its own sponsor chain must
        hold the same way.
        """

        sponsor_id = grant.delegated_by
        if sponsor_id in seen:
            return "unknown-actor", f"the delegation chain of {grant.slot} loops back to {sponsor_id}"
        sponsor = self.authority.binding(sponsor_id)
        if sponsor is None or sponsor.actor_id != sponsor_id:
            return "unknown-actor", f"delegating actor {sponsor_id} has no recorded appointment"
        broader = [s for s in sponsor.roles if _LEVELS.index(s.scope.level) < _LEVELS.index(grant.scope.level)]
        reaching = [s for s in broader if self._reaches(s, target)]
        if not reaching:
            code = "cross-release-refused" if any(s.scope.level == "release" for s in broader) else "out-of-scope"
            return code, (f"{sponsor_id}'s delegation does not reach {target.key}: it covers "
                          f"only {', '.join(sorted(s.scope.key for s in broader)) or 'nothing broader'} "
                          "and no cross-release authority is declared")
        failure = None
        for sponsoring in reaching:
            mapped = self.role_map.get(sponsoring.role, sponsoring.scope.level)
            if mapped is None or not mapped.provisions:
                failure = failure or ("not-eligible", f"delegating actor {sponsor_id} holds {sponsoring.slot}, which "
                                                      "has no allocation authority to delegate")
                continue
            eligibility = allocation_eligibility(self.trusted.ledger, mapped.ledger_role, at=at)
            if not eligibility.eligible:
                failure = failure or (eligibility.code, f"delegating actor {sponsor_id}'s {mapped.title} is not "
                                                        f"eligible: {eligibility.detail}")
                continue
            if sponsoring.delegated_by is None:
                return None
            onward = self._sponsor_failure(sponsoring, target, at, seen | {sponsor_id})
            if onward is None:
                return None
            failure = failure or onward
        return failure

    def _resolve(self, claim: mq.ActorClaim, target: mq.ScopePath, at: datetime,
                 presented_slot: str | None) -> "AuthorityVerdict | _Resolved":
        """The one appointment that stands for ``claim`` at ``target``, or the refusal.

        Freshness, the owner fences, the live appointment, scope coverage and the
        delegation chain. With ``presented_slot`` only that slot is evaluated: another
        appointment the same actor holds is never borrowed.
        """

        refuse = lambda code, detail, **facts: self._verdict(claim, target.key, code, detail, **facts)  # noqa: E731

        stale = self.stale_reason(at)
        if stale is not None:
            return refuse("stale-policy", stale)
        broken = fence_findings(self.trusted.ledger, at=at, platform=self._live[0], broker=self._live[1])
        if broken:
            return refuse("owner-fence-broken", broken[0])

        binding = self.authority.binding(claim.actor_id)
        if binding is None or binding.actor_id != claim.actor_id:
            return refuse("unknown-actor", f"{claim.actor_id} has no recorded appointment")
        if presented_slot is None:
            held = [g for g in binding.roles if g.role == claim.role]
        else:
            presented = [g for g in binding.roles if g.slot == presented_slot]
            if not presented:
                return refuse("unknown-actor", f"{claim.actor_id} does not hold the presented appointment "
                                               f"{presented_slot}")
            held = [g for g in presented if g.role == claim.role]
            if not held:
                return refuse("unknown-actor", f"the presented appointment {presented_slot} is not the role "
                                               f"{claim.role} the request claims")
        if not held:
            return refuse("unknown-actor", f"{claim.actor_id} does not hold the role {claim.role}")
        at_level = [g for g in held if claim.level in (None, g.scope.level)]
        if not at_level:
            levels = ", ".join(sorted({g.scope.level for g in held}))
            return refuse("out-of-scope", f"{claim.actor_id} holds {claim.role} at {levels} level only; "
                                          f"the request claims {claim.level} level")
        mapped = [(g, m) for g in at_level if (m := self.role_map.get(g.role, g.scope.level)) is not None]
        if not mapped:
            return refuse("unknown-actor", f"{claim.role} at {at_level[0].scope.level} level has no allocation role mapping")

        covering = [(g, m) for g, m in mapped if self._reaches(g, target)]
        if not covering:
            other = next((g for g, _ in mapped if g.scope.level == "release" and target.release is not None
                          and g.scope.workspace == target.workspace and g.scope.release != target.release), None)
            title = mapped[0][1].title
            if other is not None:
                return refuse("cross-release-refused",
                              f"{title} for release {other.scope.release} cannot act for release {target.release}: "
                              "the appointment declares no cross-release authority", title=title, level="release")
            return refuse("out-of-scope", f"{title}'s appointment covers {mapped[0][0].scope.key}, not {target.key}",
                          title=title, level=mapped[0][0].scope.level)
        grant, role = max(covering, key=lambda pair: _LEVELS.index(pair[0].scope.level))
        facts = dict(title=role.title, ledger_role=role.ledger_role, level=grant.scope.level,
                     granted_scope=grant.scope.key)

        release = target.release
        if release is not None and not self._declared(grant, release) and grant.scope.release not in (None, release):
            return refuse("cross-release-refused",
                          f"{role.title}'s appointment is bound to release {grant.scope.release}; the work is in "
                          f"release {release} and no cross-release authority is declared", **facts)
        if grant.delegated_by is not None:
            failure = self._sponsor_failure(grant, target, at)
            if failure is not None:
                return refuse(failure[0], failure[1], **facts)
        return _Resolved(grant, role, facts)

    def _provision(self, claim: mq.ActorClaim, target: mq.ScopePath, found: "_Resolved", at: datetime,
                   what: str = "provision independently") -> AuthorityVerdict:
        """The role must be a provisioning one, and the trusted ledger must explicitly allow it."""

        role, facts = found.role, found.facts
        if not role.provisions:
            return self._verdict(claim, target.key, "not-eligible",
                                 f"{role.title} may use assigned machines under the existing permit but may not {what}",
                                 **facts)
        eligibility = allocation_eligibility(self.trusted.ledger, role.ledger_role, at=at)
        if not eligibility.eligible:
            return self._verdict(claim, target.key, eligibility.code, eligibility.detail, **facts)
        return self._verdict(claim, target.key, None, f"{role.title} is explicitly eligible",
                             rule=eligibility.explicit_rule, **facts)

    def authorize(self, request: mq.QuotaRequest, *, at: datetime | None = None,
                  presented_slot: str | None = None) -> AuthorityVerdict:
        """May this request go to the controller? Reads only; refusals change nothing.

        ``presented_slot`` is the ``RoleGrant.slot`` of the one appointment the caller
        presented (e.g. ``"lead@release:studio/r1"``). When given, only that appointment
        is evaluated: a same-person grant for another release or level is never borrowed.
        """

        at = at or self._clock()
        found = self._resolve(request.claim, request.scope, at, presented_slot)
        if isinstance(found, AuthorityVerdict):
            return found
        return self._provision(request.claim, request.scope, found, at)

    def authorize_operation(self, claim: mq.ActorClaim, action: str, scope: mq.ScopePath, *,
                            presented_slot: str | None = None, donor_scope: mq.ScopePath | None = None,
                            cleanup_owner: str | None = None, at: datetime | None = None) -> AuthorityVerdict:
        """May this actor perform this privileged Fleet operation here, now? Reads only.

        ``action`` is one of :data:`OPERATIONS`. Covering the scope is never enough:

        * ``reserve``, ``transfer`` (both ``scope`` and ``donor_scope`` must pass),
          ``appoint_lane``, ``approve_dispatcher``, ``expand_storage`` and ``renew`` need a role
          that provisions (Chairman, Initiative or Release Lead, Orchestrator) *and*
          an explicit ledger rule for it. A Worker, helper, dispatcher or manager
          appointment is refused.
        * ``cancel``, ``stop`` and ``release`` need that same authority, or the actor
          must be ``cleanup_owner``. ``cleanup_owner`` must be read from the trusted
          allocation record, never from the caller's own request; the actor must still
          hold a live appointment that covers the scope.

        ``presented_slot`` pins the evaluation to one appointment, as in :meth:`authorize`.
        """

        at = at or self._clock()
        if action not in OPERATIONS:
            return self._verdict(claim, scope.key, "unsupported-request",
                                 f"{action!r} is not a privileged Fleet operation ({', '.join(OPERATIONS)})")
        sides = (scope,)
        if action == "transfer":
            if donor_scope is None:
                return self._verdict(claim, scope.key, "out-of-scope", "a transfer names its donor")
            sides = (scope, donor_scope)
        verdicts = []
        for side in sides:
            found = self._resolve(claim, side, at, presented_slot)
            if isinstance(found, AuthorityVerdict):
                return found
            if action in _CLEANUP_OPERATIONS and cleanup_owner is not None and claim.actor_id == cleanup_owner:
                verdict = self._verdict(claim, side.key, None, f"{claim.actor_id} is the recorded cleanup owner",
                                        **found.facts)
            else:
                verdict = self._provision(claim, side, found, at, what=f"{action.replace('_', ' ')}")
            if not verdict.eligible:
                return verdict
            verdicts.append(verdict)
        return verdicts[0]

    # ----- changes this layer can never make --------------------------------

    def refuse_change(self, claim: mq.ActorClaim, kind: str, *, evidence: BoardMessage | None = None,
                      approver: str | None = None, at: datetime | None = None) -> AuthorityVerdict:
        """Answer a request to *change* authority. The answer is always a refusal, and nothing is written.

        Ceilings, spend, billing, policy and delegations are the owner's (a gate
        in the ledger); a self-approval is refused; a board message is evidence of
        a discussion, never a grant; anything else is unsupported.
        """

        at = at or self._clock()
        made = lambda code, detail: AuthorityVerdict(  # noqa: E731
            False, code, detail, claim.role, kind, ledger_commit=self.trusted.commit, policy_digest=self.trusted.digest)
        if self.authority.binding(claim.actor_id) is None:
            return made("unknown-actor", f"{claim.actor_id} has no recorded appointment")
        source = f" (board message {evidence.message_id} from {evidence.from_role})" if evidence else ""
        if kind in OWNER_FENCED_CHANGES:
            action = OWNER_FENCED_CHANGES[kind]
            mapped = next((m for g in (self.authority.binding(claim.actor_id).roles) if g.role == claim.role
                           and (m := self.role_map.get(g.role, g.scope.level))), None)
            role = mapped.ledger_role if mapped else claim.role
            try:
                decision = self.trusted.ledger.resolve(role, action, at=at)
                how = f"{decision.outcome} via rule {decision.rule}"
            except perms.PermissionError as error:
                how = str(error)
            return made("owner-only", f"{kind} is the owner's: {action} is {how} for {role}{source}")
        if kind == "self-approval" or (approver is not None and approver == claim.actor_id):
            return made("self-approval-refused", f"{claim.actor_id} cannot approve their own request{source}")
        if kind == "board-message":
            return made("board-message-refused", f"a board message is not a grant{source}")
        return made("unsupported-request", f"{kind!r} is not an allocation request{source}")


# --------------------------------------------------------------------------- #
# Guarded use of the controller
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class GuardedOutcome:
    """``decision`` is ``None`` exactly when the authority refused: the controller was never called."""

    verdict: AuthorityVerdict
    decision: mq.QuotaDecision | None


def request_machine(controller: mq.QuotaController, resolver: QuotaAuthorityResolver,
                    request: mq.QuotaRequest) -> GuardedOutcome:
    """Request through the controller only where the ledger and appointment allow it."""

    verdict = resolver.authorize(request)
    return GuardedOutcome(verdict, controller.request(request) if verdict.eligible else None)


def inspect_for_operator(controller: mq.QuotaController, resolver: QuotaAuthorityResolver,
                         request: mq.QuotaRequest) -> "OperatorDecision":
    """The read-only operator view of one request: authority first, then limits."""

    return explain_decision(controller.inspect(request), verdict=resolver.authorize(request))


# --------------------------------------------------------------------------- #
# The operator view
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class OperatorDecision:
    """One decision, explained. ``steps`` always holds at least one numbered next action."""

    outcome: str
    heading: str
    code: str | None
    reason: str
    steps: tuple[str, ...]
    usage: tuple[str, ...]
    limiting_usage: str | None
    machines: tuple[str, ...]
    text: str

    def __str__(self) -> str:
        return self.text


_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")


class _Defaults(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def _sentences(text: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in _SENTENCE.split(text.strip()) if part.strip()) or (text.strip() or "None.",)


def _wrap(text: str, indent: str = "") -> str:
    return textwrap.fill(text, 92, initial_indent=indent, subsequent_indent=indent + "   " if indent else "",
                         break_long_words=False, break_on_hyphens=False)


def _numbered(steps: Iterable[str]) -> tuple[str, ...]:
    return tuple(f"{number}. {step}" for number, step in enumerate(steps, start=1))


def _outcome_for(view: mq.InspectionView, verdict: AuthorityVerdict | None) -> str:
    decision = view.decision
    if verdict is not None and not verdict.eligible:
        return "authority"
    if decision is None:
        return "inventory"
    if decision.outcome == "granted":
        return "within-limits"
    if decision.outcome == "existing":
        reservation = decision.reservation
        troubled = {c.reservation_id for c in view.pending_cleanup}
        if reservation.lease_ended(view.at) or reservation.reservation_id in troubled or decision.code:
            return "settle-first"
        return "existing"
    kind = view.kind
    if kind in (mq.CAPACITY, mq.BUDGET):
        return "no-room"
    if kind in (mq.AUTHORITY, mq.POLICY):
        return "authority"
    if kind == mq.PROJECT:
        return "not-eligible"
    if kind == mq.CUSTODY:
        return "settle-first"
    return "refused"


def _qualified(view: mq.InspectionView) -> bool:
    spaces = {_key_parts(level.scope)[1] for level in view.levels} - {None}
    spaces |= {r.scope.workspace for r in view.allocations if r.scope.workspace}
    if view.request is not None and view.request.scope.workspace:
        spaces.add(view.request.scope.workspace)
    return len(spaces) > 1


def _usage_label(level: mq.LevelUsage, qualify: bool) -> str:
    limit = "unset" if level.limit is None else level.limit
    if not qualify:
        return f"{level.label} {level.used}/{limit}"
    kind, workspace, name = _key_parts(level.scope)
    label = {"portfolio": f"portfolio {name}", "workspace": f"workspace {workspace}"}.get(
        kind, f"{workspace} {kind} {name}")
    return f"{label} {level.used}/{limit}"


def _machine_rows(view: mq.InspectionView, qualify: bool) -> tuple[str, ...]:
    """Machines needing action first, each with its pending cleanup on its own row."""

    pending = {c.reservation_id: c for c in view.pending_cleanup}
    rows = sorted(view.allocations, key=lambda r: r.reservation_id not in pending)   # stable
    lines = []
    for r in rows:
        if not r.counted:
            status = f"released {_stamp(r.released_at)}, holds no slot"
        else:
            lease = ("no lease yet" if r.lease_expires_at is None
                     else f"lease EXPIRED {_stamp(r.lease_expires_at)}" if r.lease_ended(view.at)
                     else f"lease ends {_stamp(r.lease_expires_at)}")
            status = f"{r.state.replace('_', ' ')}, {lease}, lifetime ends {_stamp(r.lifetime_expires_at)}"
        lines.append(f"  {r.reservation_id}  {_place(r.scope.key, qualify)}, run {r.demand.project_run}, {status}")
        if r.reservation_id in pending:
            item = pending[r.reservation_id]
            lines.append(f"    NEEDS ACTION: {item.reason}; ask {item.owner}")
        asked = "" if r.requester == r.holder else f"requested by {r.requester}, "
        lines.append(f"    {'held' if r.counted else 'last held'} by {r.holder}, {asked}cleanup by {r.cleanup_owner}")
    return tuple(lines)


def _authority_steps(verdict: AuthorityVerdict, view: mq.InspectionView) -> tuple[str, ...]:
    request = view.request
    facts = _Defaults(operation=request.identity if request else "this request", actor=request.claim.actor_id
                      if request else "the caller", role=verdict.ledger_role or verdict.claim_role,
                      target=_place(verdict.target), detail=verdict.detail)
    return tuple(step.format_map(facts) for step in AUTHORITY_REFUSALS[verdict.code][1])


def _steps(outcome: str, view: mq.InspectionView, verdict: AuthorityVerdict | None) -> tuple[str, ...]:
    if verdict is not None and not verdict.eligible:
        return _authority_steps(verdict, view)
    steps = _sentences(view.next_action)
    if outcome == "no-room" and not any("same operation ID" in s for s in steps) and view.request is not None:
        steps += (f"Retry with the same operation ID ({view.request.identity}).",)
    return steps


def explain_decision(view: mq.InspectionView, *, verdict: AuthorityVerdict | None = None) -> OperatorDecision:
    """Explain one inspected decision. Reads ``view`` and ``verdict`` only.

    ``verdict`` is the authority layer's answer for the same request. When it
    refuses, it governs: the controller's own limits are shown as context but the
    heading and the next steps are about authority.
    """

    outcome, decision, request = _outcome_for(view, verdict), view.decision, view.request
    qualify = _qualified(view)
    usage = tuple(_usage_label(level, qualify) for level in view.levels)
    limiting = None
    if view.current_usage is not None:
        limiting = _usage_label(view.current_usage, qualify)

    if verdict is not None and not verdict.eligible:
        code, reason = verdict.code, verdict.detail
    elif decision is not None and decision.code is not None:
        where = f"{_place(decision.limiting_scope, qualify)}: " if decision.limiting_scope else ""
        code, reason = decision.code, f"{where}{decision.detail}"
    else:
        code, reason = None, ""
    steps = _steps(outcome, view, verdict)

    lines = [_HEADINGS[outcome]]
    lines.append("Preview only. Nothing was reserved, started or sent." if outcome in ("within-limits", "inventory",
                                                                                         "existing")
                 else _NOT_QUEUED)
    if request is not None:
        claim, ask = request.claim, request.ask
        lines += ["", f"Request     run {request.demand.project_run} in {_place(request.scope.key, qualify)}, "
                      f"from {claim.actor_id} as {claim.role}",
                  f"Operation   {request.identity}"]
        if verdict is not None:
            lines.append(f"Authority   {verdict.authority_line}")
        if outcome == "within-limits":
            price = "" if view.ask_usd is None else f" (${view.ask_usd:.2f})"
            lines.append(f"Would cost  up to {_hours(ask.lifetime_seconds)} machine-hours{price} and "
                         f"{ask.storage_gib} GiB, on one {ask.host_class} host")
        elif outcome in ("existing", "settle-first") and decision is not None and decision.reservation is not None:
            lines.append(f"Existing    {decision.reservation.reservation_id}, recorded "
                         f"{decision.reservation.state.replace('_', ' ')}; no further cost")
    if reason:
        lines.append(f"Why         {reason} [{code}]")
    if limiting is not None and outcome == "no-room":
        lines.append(f"Limit hit   {limiting}")
    lines += ["", "Next safe action"] + ["  " + _wrap(step, "  ").lstrip() for step in _numbered(steps)]
    lines.append(_NO_AUTOMATIC)

    lines += ["", f"Held        {', '.join(usage) or 'no ceilings are set'}"]
    states = [f"{count} {name.replace('_', ' ')}" for name, count in view.by_state.items()
              if count and name != "pending_cleanup"]
    lines.append(f"By state    {', '.join(states) or 'nothing held'}")
    machines = _machine_rows(view, qualify)
    lines.append("Machines    " + ("needing action first" if view.pending_cleanup else "none need action")
                 if machines else "Machines    none held")
    lines.extend(machines)
    if view.machine_hours_limit is not None:
        lines += [f"Budget      all workspaces, cumulative: {_hours(view.machine_hours_committed * 3600)} of "
                  f"{view.machine_hours_limit:g} machine-hours committed (${view.compute_committed_usd:.2f})",
                  f"            all workspaces, cumulative: {view.storage_gib_committed} of "
                  f"{view.storage_gib_limit} GiB committed (${view.storage_month_usd:.2f} a month)"]
    expired = sum(1 for r in view.allocations if r.lease_ended(view.at))
    upcoming = None if view.next_wake is None else f"{_stamp(view.next_wake)}, when the next lease ends"
    if expired:
        now = f"now: {expired} {'lease' if expired == 1 else 'leases'} expired"
        upcoming = now if upcoming is None else f"{now}; then {upcoming}"
    lines.append(f"Next check  {upcoming or 'none'}")
    lines.append(f"Inventory   {'complete' if view.inventory_complete else 'INCOMPLETE'}; "
                 f"machines outside this quota: {view.unmanaged_hosts}")
    policy = ("none active" if view.policy_version is None
              else f"version {view.policy_version}, expires {_stamp(view.policy_expires_at)}")
    lines.append(f"Policy      {policy}")
    lines.append(f"As of       {_stamp(view.at)}, store revision {view.store_revision}")
    return OperatorDecision(outcome, _HEADINGS[outcome], code, reason, _numbered(steps), usage, limiting, machines,
                            "\n".join(lines) + "\n")


def explain_refusal(refusal: mq.QuotaRefused) -> OperatorDecision:
    """Explain a refused lifecycle step (release, cancel, hand-over, ...). Always at least one numbered action."""

    outcome = {mq.CAPACITY: "no-room", mq.BUDGET: "no-room", mq.AUTHORITY: "authority", mq.POLICY: "authority",
               mq.PROJECT: "not-eligible", mq.CUSTODY: "settle-first"}.get(refusal.kind, "refused")
    scope = _place(refusal.scope) if refusal.scope else "the scope concerned"
    advice = mq.REFUSALS[refusal.code][1].format_map(
        _Defaults(scope=scope, approver="the approver", consult="the responsible Lead",
                  run="the run", operation="the original operation"))
    steps = _numbered(_sentences(advice))
    lines = [_HEADINGS[outcome], "Nothing was changed.", "",
             f"Why         {refusal.detail} [{refusal.code}]", "", "Next safe action"]
    lines += ["  " + _wrap(step, "  ").lstrip() for step in steps]
    lines.append(_NO_AUTOMATIC)
    return OperatorDecision(outcome, _HEADINGS[outcome], refusal.code, refusal.detail, steps, (), None, (),
                            "\n".join(lines) + "\n")


def render_operator_decision(view: mq.InspectionView, *, verdict: AuthorityVerdict | None = None) -> str:
    """The operator text for one inspected decision."""

    return explain_decision(view, verdict=verdict).text


# --------------------------------------------------------------------------- #
# Manual escalation: ask once, consult, rule, retry
# --------------------------------------------------------------------------- #

class EscalationNotApplicable(ValueError):
    """Only a request that is waiting on capacity or budget can ask for more."""


def _message_id(operation: str, step: str) -> str:
    return f"mq-{step}-{hashlib.sha256(operation.encode('ascii', 'replace')).hexdigest()[:10]}"


@dataclass(frozen=True)
class EscalationRequest:
    """Step 2: one addressed REQUEST. It carries everything the Chairman needs and grants nothing."""

    message: BoardMessage
    operation: str
    run: str
    shortfall: str
    duration_seconds: int
    reason: str
    pending_cleanup: tuple[str, ...]

    @property
    def text(self) -> str:
        return format_message(self.message)


def _shortfall(view: mq.InspectionView, request: mq.QuotaRequest) -> str:
    decision, usage = view.decision, view.current_usage
    if usage is not None and usage.limit is not None:
        return (f"{_place(decision.limiting_scope)} holds {usage.used} of {usage.limit}; "
                f"this run needs {usage.used + 1 - usage.limit} more")
    return decision.detail


def build_escalation_request(view: mq.InspectionView, *, approver: str, message_id: str | None = None,
                             board_run: str | None = None, reason: str | None = None,
                             from_session: str | None = None, to_session: str | None = None) -> EscalationRequest:
    """Step 2 of ``allocation.md#when-capacity-runs-out``: ask once, addressed to the approver.

    Valid only for a request that is *waiting* (capacity or budget). The message
    names the run, shortfall, duration, reason, operation and pending cleanup. It
    is a plain board REQUEST: posting it creates no machine, reservation or grant.
    """

    request, decision = view.request, view.decision
    if request is None or decision is None or decision.outcome != "waiting":
        raise EscalationNotApplicable("only a request waiting on capacity or budget can be escalated")
    operation, run = request.identity, request.demand.project_run
    shortfall = _shortfall(view, request)
    why = reason or request.purpose or f"{decision.code}: {decision.detail}"
    pending = tuple(f"{c.reservation_id} ({c.owner}): {c.reason}" for c in view.pending_cleanup)
    body = "\n".join([
        f"run: {run}", f"shortfall: {shortfall}",
        f"duration: {_duration(request.ask.lifetime_seconds)} (lease {_duration(request.ask.lease_seconds)})",
        f"reason: {why}", f"operation: {operation}",
        "pending cleanup: " + ("; ".join(pending) if pending else "none"),
        "",
        "This request grants nothing. Any change is applied only through the protected Fleet controls "
        "by the authorised role or operator. Reply as a DECISION linked to this message."])
    message = BoardMessage(
        run=board_run or run, message_id=message_id or _message_id(operation, "ask"),
        from_role=request.claim.role, to_role=approver, message_type="REQUEST", reply_to=None,
        body=body, from_session=from_session, to_session=to_session)
    format_message(message)     # Refuse a message the board codec would not accept, before anyone posts it.
    return EscalationRequest(message, operation, run, shortfall, request.ask.lifetime_seconds, why, pending)


@dataclass(frozen=True)
class ConsultationRecord:
    """Step 3: the Chairman's consultation with the responsible Lead, and the ruling.

    It is a record of a conversation. ``grants`` is always empty and nothing reads
    ``ruling`` as an instruction: whoever is authorised applies a change through the
    protected Fleet controls, and the retry rechecks every limit and permission.
    """

    operation: str
    run: str
    chairman: str
    consulted: str
    consulted_title: str
    consult_message: BoardMessage
    reply_message: BoardMessage
    ruling_message: BoardMessage
    ruling: str
    scope: str
    rationale: str
    applied_via: str
    grants: tuple = ()


@dataclass(frozen=True)
class ChairmanConsultation:
    """All four steps of one manual escalation, with the explicit retry."""

    explanation: OperatorDecision
    escalation: EscalationRequest
    consultation: ConsultationRecord
    retry_request: mq.QuotaRequest

    @property
    def steps(self) -> tuple[str, ...]:
        return ("1. Explain the refusal", "2. Ask once", "3. Choose deliberately", "4. Retry explicitly")

    @property
    def retry_operation(self) -> str:
        return self.retry_request.identity


def rehearse_chairman_consultation(
        view: mq.InspectionView, *, chairman: str, chairman_role: str, consulted: str, consulted_title: str,
        lead_role: str, lead_reply: str, ruling: str, rationale: str, scope: str | None = None,
        applied_via: str = "protected Fleet controls, applied by the authorised role or operator",
        board_run: str | None = None) -> ChairmanConsultation:
    """Walk ``allocation.md#when-capacity-runs-out`` for one waiting request and record each step.

    The requester posts one addressed REQUEST; the Chairman asks the responsible
    Lead; they record a ruling; the requester retries with the *same* operation ID.
    Nothing here applies the ruling. A conflicted approver cannot approve their own
    request: neither the Chairman nor the consulted Lead may be the requester.
    """

    request = view.request
    explanation = explain_decision(view)
    escalation = build_escalation_request(view, approver=chairman_role, board_run=board_run)
    requester = request.claim.actor_id
    if requester in (chairman, consulted):
        raise ValueError(f"{requester} is party to this request and cannot approve or be consulted on their own request")
    if ruling not in ASK_ONCE_RULINGS:
        raise ValueError(f"ruling must be one of {', '.join(ASK_ONCE_RULINGS)}")
    if not rationale.strip():
        raise ValueError("a ruling needs a recorded rationale")
    ask = escalation.message
    consult = BoardMessage(
        run=ask.run, message_id=_message_id(escalation.operation, "consult"), from_role=chairman_role,
        to_role=lead_role, message_type="REQUEST", reply_to=ask.message_id,
        body=f"{request.claim.actor_id} asks for one more machine for {escalation.run} "
             f"({escalation.shortfall}). Priority and available capacity?")
    reply = BoardMessage(
        run=ask.run, message_id=_message_id(escalation.operation, "lead"), from_role=lead_role,
        to_role=chairman_role, message_type="STATUS", reply_to=consult.message_id, body=lead_reply)
    decided = BoardMessage(
        run=ask.run, message_id=_message_id(escalation.operation, "ruling"), from_role=chairman_role,
        to_role=ask.from_role, message_type="DECISION", reply_to=ask.message_id,
        body=f"ruling: {ruling}\nscope: {scope or view.limiting_scope or request.scope.key}\n"
             f"rationale: {rationale}\napplied via: {applied_via}\n"
             "This record is not a grant. Retry with the same operation ID; every limit is rechecked.")
    for message in (consult, reply, decided):
        format_message(message)
    record = ConsultationRecord(escalation.operation, escalation.run, chairman, consulted, consulted_title, consult,
                                reply, decided, ruling, scope or view.limiting_scope or request.scope.key,
                                rationale, applied_via)
    return ChairmanConsultation(explanation, escalation, record, request)


__all__ = [
    "ALLOCATION_ACTION", "ASK_ONCE_RULINGS", "AUTHORITY_REFUSALS", "AuthorityVerdict", "ChairmanConsultation",
    "ConsultationRecord", "Eligibility", "EscalationNotApplicable", "EscalationRequest", "GuardedOutcome",
    "LedgerComparison", "MappedRole", "OPERATIONS", "OWNER_FENCED_CHANGES", "OperatorDecision",
    "QuotaAuthorityResolver",
    "RoleComparison", "RoleMap", "TrustedLedger", "allocation_eligibility", "build_escalation_request",
    "compare_packaged_and_enrolled", "explain_decision", "explain_refusal", "fence_findings",
    "inspect_for_operator", "inspect_ledger_path", "ledger_path_is_dirty", "read_trusted_ledger",
    "render_operator_decision",
    "rehearse_chairman_consultation", "request_machine"]
