"""The standing-permission ledger: one declared, resolvable home for authority.

A workspace declares, once, **what each role may do without asking**. The ledger
lives at ``.otto/permissions.toml`` and is read only from a trusted source - a
git checkout resolved to **one immutable commit** or an explicit git ref such as
``origin/main`` - never from the dirty working tree a session is editing, which
could widen its own authority mid-run. Both paths read the committed blob with
``git show <commit>:<path>``, so the bytes and the reported commit always agree.
It is the second instance of the pattern :mod:`otto.policies` already proves for
branch policy: an input that cannot be trusted is refused, never defaulted.

The trusted identity is one fact, never a ref name a session can move. A
checkout that already has ``origin/main`` reads **that** branch, and an enrolment
its protected branch does not carry is **refused**, never silently fallen back to
the checkout's own ``HEAD``. A host or broker may additionally attest the exact
commit with a **pin** (``--trusted-commit`` on this module's CLI, the environment
variable :data:`TRUSTED_COMMIT_ENV` on ``otto permissions``): the pinned commit
is read immutably, and a local ``origin/main`` that has moved away from it is
refused rather than trusted.

``.otto/permissions.toml`` is the **role-action** ledger only; a workspace's
**pack admission** stays in ``.otto/trust.toml``. The two boundaries share this
one verified-commit reader, so neither is ever read from an editable tree.

Two cases stay cleanly apart on the workspace declaration's top-level
``permissions = ".otto/permissions.toml"`` key: a workspace that declares no
such key is **unenrolled** and resolves the packaged defaults; a workspace that
declares one is **enrolled**, and its ledger missing, malformed or unreadable at
the trusted source is a refusal naming the responsible source.

The resolver is one strict order - ``deny > owner_only > ask_chairman >
ask_lead > go`` - with deterministic tie-breaking, expiry, ceilings and a
temporary ``supersedes`` grant. It keeps the nested pyramid honest in both
directions: an ``ask_*`` addressed to the actor's own level or below is not an
escalation and resolves to ``go + daily_flag``, and no lower role's rule ever
constrains a higher role.

Three converged bindings hold the model honest (owner, 22 December 2026):

* **S1 - broker custody.** ``owner_only`` names the owner's own authority; a
  caller is trusted to be the owner only when its custody is independently
  verified. This module models the actor, not the custody check, which stays
  with the broker.
* **S2 - bound, scoped, single grants.** A ``supersedes`` grant is bound to the
  **canonical content hash** of the rule it names and carries a **monotonic
  revision**; a changed base rule voided the binding refuses at parse. A grant
  amends its base rule only inside its own ``(actor, action)`` scope, and at most
  **one live grant per scoped rule** may govern a query. Expiry is revalidated
  against a trusted instant (``git_commit_time``), never the wall clock of the
  session under test.
* **S3 - no silent self-approval.** The fallback for an *unmatched* action may
  never be ``go``; ``coverage_findings`` lints every declared action for an
  explicit rule per role rather than trusting a broad ``*`` glob.

Pure standard library; the only Otto import is the existing root-anchored
matcher, so this module adds no second glob.

Declare the ledger in ``.otto/permissions.toml``::

    schema = 1
    default = "ask_lead"

    [[rules]]
    id = "worker-core"
    actor = "worker"
    action = "*"
    decision = "go"
    notify = "silent"

Invoke it without the ``otto`` command surface::

    python3 -m otto.permissions check --actor worker --action board.post \\
        --source origin/main --repo .
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from types import MappingProxyType
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tomllib

from . import exits
from .core.documents import matches as _matches


DEFAULT_PERMISSIONS_PATH = ".otto/permissions.toml"
DEFAULT_PERMISSIONS_REF = "origin/main"
#: The host/broker-verified commit pin a trusted host attests for the ledger.
TRUSTED_COMMIT_ENV = "OTTO_TRUSTED_PERMISSIONS_COMMIT"
#: The pack-admission boundary; role actions never live here.
TRUST_PATH = ".otto/trust.toml"
PERMISSIONS_KEY = "permissions"

SCHEMA = 1

GO = "go"
ASK_LEAD = "ask_lead"
ASK_CHAIRMAN = "ask_chairman"
OWNER_ONLY = "owner_only"
DENY = "deny"
DECISIONS = (GO, ASK_LEAD, ASK_CHAIRMAN, OWNER_ONLY, DENY)
#: S3: an unmatched action may fall back to any of these, but never to ``go``.
DEFAULT_DECISIONS = (ASK_LEAD, ASK_CHAIRMAN, OWNER_ONLY, DENY)

SILENT = "silent"
DAILY_FLAG = "daily_flag"
INTERRUPT = "interrupt"
NOTIFIES = (SILENT, DAILY_FLAG, INTERRUPT)

#: Strict order, strictest first. The numeric rank makes "the strictest matching
#: rule wins" one comparison, and is the single home of the order.
PRECEDENCE = {DENY: 4, OWNER_ONLY: 3, ASK_CHAIRMAN: 2, ASK_LEAD: 1, GO: 0}

#: How visible an act is when two rules of equal precedence both match: a
#: ``daily_flag`` rule wins over a ``silent`` one, so an act worth seeing stays
#: visible even where a broader rule would have covered it silently.
NOTIFY_RANK = {INTERRUPT: 2, DAILY_FLAG: 1, SILENT: 0}

ANY = "*"

#: The nested pyramid, lowest first: ``worker < orchestrator < lead < chairman <
#: owner``. The rank decides self-resolution - an ``ask_*`` addressed to the
#: actor's own level or below is not an escalation. These are the **shipped,
#: trusted** defaults: a caller may hand a ledger its own :class:`RoleVocabulary`
#: (so an organisation that names its roles differently resolves correctly), but
#: nothing a workspace can *select* may redefine authorization. The precedence
#: order (:data:`PRECEDENCE`), the four gates (:data:`GATES`) and this default
#: stay module constants, so an alternative vocabulary can only rename the
#: ladder - never re-rank it, widen it, or move a gate.
DEFAULT_ROLES = ("worker", "orchestrator", "lead", "chairman", "owner")
#: The level each ``ask_*`` decision addresses, in the shipped vocabulary.
DEFAULT_ASK_LEVEL = {ASK_LEAD: "lead", ASK_CHAIRMAN: "chairman"}
#: The rank each ``ask_*`` decision addresses in the shipped ladder. A rename
#: keeps them, so this is the one fact an alternative vocabulary must preserve.
DEFAULT_ASK_RANK = MappingProxyType(
    {decision: DEFAULT_ROLES.index(role) for decision, role in DEFAULT_ASK_LEVEL.items()})


@dataclass(frozen=True)
class RoleVocabulary:
    """The ordered role ladder one ledger resolves actors against.

    ``roles`` is lowest → highest; ``ask_level`` names the role each ``ask_*``
    decision addresses, and the top role holds owner custody. The declared
    *guidance* vocabulary a brief renders is a different fact, owned by the
    ``guidance`` pack (``otto.runtime.context``'s declared role ladder); this is
    the *authorization* vocabulary, and it deliberately never comes from a
    selectable pack. A vocabulary can only **rename** the ladder - a one-to-one
    relabelling that keeps every role's rank and, above all, the rank each
    ``ask_*`` addresses: re-ranking the ladder (swapping the escalation targets)
    or collapsing its custody (addressing an ``ask_*`` at the owner, or reshaping
    the ladder) is refused here. The precedence order, the four gates and the
    shipped defaults are not fields of it.
    """
    roles: tuple[str, ...] = DEFAULT_ROLES
    ask_level: Mapping[str, str] = field(default_factory=lambda: dict(DEFAULT_ASK_LEVEL))

    def __post_init__(self):
        roles = tuple(self.roles)
        if not roles or not all(isinstance(role, str) and role and role != ANY for role in roles):
            raise ValueError("role vocabulary must be a non-empty list of plain role names")
        if len(set(roles)) != len(roles):
            raise ValueError(f"role vocabulary repeats a role: {roles}")
        ask_level = dict(self.ask_level)
        if set(ask_level) != {ASK_LEAD, ASK_CHAIRMAN}:
            raise ValueError(
                f"role vocabulary must name the role {ASK_LEAD!r} and {ASK_CHAIRMAN!r} "
                f"address: {sorted(ask_level)}")
        for decision, target in ask_level.items():
            if target not in roles:
                raise ValueError(
                    f"role vocabulary: {decision!r} addresses {target!r}, which is not one "
                    f"of {roles}")
        if len(roles) != len(DEFAULT_ROLES):
            raise ValueError(
                "role vocabulary must rename the shipped ladder, not reshape it: "
                f"expected the {len(DEFAULT_ROLES)} roles {DEFAULT_ROLES}, got {roles}")
        for decision, target in ask_level.items():
            if roles.index(target) != DEFAULT_ASK_RANK[decision]:
                raise ValueError(
                    f"role vocabulary: {decision!r} addresses {target!r} at rank "
                    f"{roles.index(target)}, but the shipped ladder addresses it at rank "
                    f"{DEFAULT_ASK_RANK[decision]} ({DEFAULT_ASK_LEVEL[decision]!r}): a "
                    "rename may never re-rank or collapse the escalation")
        object.__setattr__(self, "roles", roles)
        object.__setattr__(self, "ask_level", MappingProxyType(ask_level))

    @property
    def rank(self) -> Mapping[str, int]:
        """Lowest → highest rank per role — the one home of the order."""
        return MappingProxyType({role: index for index, role in enumerate(self.roles)})

    @property
    def owner(self) -> str:
        """The role holding owner custody: the top of the ladder."""
        return self.roles[-1]

    def rank_of(self, role: str) -> int:
        """A role's rank; an undeclared actor ranks below the lowest, never above."""
        return self.rank.get(role, -1)

    def known(self, role) -> bool:
        return role in self.rank

    def rendered(self) -> str:
        """The vocabulary as prose, for a refusal that must name it."""
        return ", ".join(self.roles)


#: The one trusted shipped vocabulary. Every default below reads it, and a
#: caller that declares its own roles hands it to :func:`parse_permissions`.
SHIPPED_VOCABULARY = RoleVocabulary()
#: The shipped role ladder, lowest first (``RoleVocabulary.roles``).
ROLES: tuple[str, ...] = SHIPPED_VOCABULARY.roles
#: The shipped rank per role (``RoleVocabulary.rank``).
RANK: Mapping[str, int] = SHIPPED_VOCABULARY.rank
#: The shipped level each ``ask_*`` decision addresses.
ASK_LEVEL: Mapping[str, str] = SHIPPED_VOCABULARY.ask_level

#: The four genuine high-stakes gates, as action globs. ``owner_only`` appears at
#: exactly these and nowhere else in the shipped defaults.
GATES = (
    ("spend/billing", ("spend.*", "billing.*")),
    ("security/iam/secrets/rulesets/codeowners", ("security.*",)),
    ("publication/irreversible-deletion", ("publication.*", "deletion.*")),
    ("passive-flag/veto-or-tune", ("flag.*",)),
)
GATE_GLOBS = frozenset(glob for _, globs in GATES for glob in globs)

#: The one closed, packaged action vocabulary. Only a core change extends it; a
#: workspace may narrow it, never add to it. An action outside it is refused.
ACTIONS = (
    "board.read", "board.post",
    "work.start", "work.verify",
    "repo.branch.push", "repo.pr.open", "repo.pr.review", "repo.pr.merge",
    "lane.dispatch", "lane.sequence",
    "machinery.repair", "fleet.lifecycle",
    "guidance.change",
    "spend.commit", "billing.change",
    "security.iam", "security.secrets", "security.rulesets", "security.codeowners",
    "publication.release", "deletion.irreversible",
    "flag.veto", "flag.tune",
)
ACTION_SET = frozenset(ACTIONS)

_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_HASH = re.compile(r"[0-9a-f]{64}")
_COMMIT_ID = re.compile(r"[0-9a-fA-F]{7,64}")
_RULE_FIELDS = {"id", "actor", "action", "decision", "notify",
                "expires", "ceiling", "supersedes", "supersedes_hash", "revision"}
_TOP_FIELDS = {"schema", "default", "rules"}


class PermissionError(ValueError):
    """A ledger that cannot be trusted is refused, never defaulted."""


def _slug(value, label):
    if not isinstance(value, str) or not _SLUG.fullmatch(value):
        raise PermissionError(f"{label} must be a lowercase kebab-case slug: {value!r}")
    return value


def _positive_int(value, label):
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise PermissionError(f"{label} must be a positive whole number: {value!r}")
    return value


def _action_pattern(value, label):
    if (not isinstance(value, str) or not value or value.startswith(".")
            or value.endswith(".") or ".." in value
            or any(ord(c) < 32 or ord(c) == 127 for c in value)):
        raise PermissionError(f"{label} is not a valid action glob: {value!r}")
    if not any(_matches(PurePosixPath(action), value) for action in ACTIONS):
        raise PermissionError(
            f"{label} {value!r} matches no declared action: refusing rather than guessing")
    return value


def _timestamp(value, label):
    if not isinstance(value, str) or not value.strip():
        raise PermissionError(f"{label} must be an ISO-8601 UTC instant: {value!r}")
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        when = datetime.fromisoformat(text)
    except ValueError as exc:
        raise PermissionError(f"{label} must be an ISO-8601 UTC instant: {value!r}") from exc
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when.astimezone(timezone.utc)


def _specificity(pattern):
    """A rule's action glob, by how specific it is: literal characters win."""
    return sum(1 for char in pattern if char != "*")


@dataclass(frozen=True)
class PermissionRule:
    """One declared rule: an ``actor`` and an ``action`` glob, resolved.

    ``line`` is the declaration line when the source text is known, so a verdict
    prints the winning rule's id **and** its source line rather than a guess.

    ``supersedes``/``supersedes_hash``/``revision`` describe a temporary grant:
    the base rule it amends, the **canonical content hash** that amendment was
    authored against (S2), and a monotonic revision. ``expires`` bounds it,
    ``ceiling`` bounds a numeric amount.
    """
    id: str
    actor: str
    action: str
    decision: str
    notify: str
    expires: datetime | None = None
    ceiling: int | None = None
    supersedes: str | None = None
    supersedes_hash: str | None = None
    revision: int | None = None
    line: int = 0

    def actor_matches(self, actor: str) -> bool:
        return self.actor == ANY or self.actor == actor

    def action_matches(self, action: str) -> bool:
        return _matches(PurePosixPath(action), self.action)

    def live(self, at: datetime) -> bool:
        return self.expires is None or at < self.expires


def rule_content_hash(rule: "PermissionRule") -> str:
    """The canonical content hash of a rule's **effective** authority (S2).

    A ``supersedes`` grant names a base rule and the hash above; if the base
    rule's effective content ever changes, the hash no longer matches and the
    grant is void rather than silently widening. The grant machinery itself
    (``supersedes``/``supersedes_hash``/``revision``/``line``) is not content.
    """
    canonical = "\x1f".join((
        "id", rule.id,
        "actor", rule.actor,
        "action", rule.action,
        "decision", rule.decision,
        "notify", rule.notify,
        "expires", rule.expires.isoformat() if rule.expires else "",
        "ceiling", "" if rule.ceiling is None else str(rule.ceiling),
    ))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class PermissionLedger:
    """A whole declaration: the fallback ``default`` and the declared rules.

    ``vocabulary`` is the role ladder the rules were read against — the trusted
    shipped default unless a caller declared its own. It travels with the ledger
    so a later resolution, or a ledger a mutation derived, ranks actors exactly
    as the declaration did.
    """
    default: str
    rules: tuple[PermissionRule, ...]
    vocabulary: RoleVocabulary = SHIPPED_VOCABULARY

    def _by_id(self):
        return {rule.id: rule for rule in self.rules}

    def _live(self, at):
        return tuple(rule for rule in self.rules if rule.live(at))

    def _hidden_for(self, actor, action, *, amount=None, at=None):
        """Base-rule ids a live, binding-valid grant hides for *exactly* this query.

        A grant only amends the rule it names **inside its own ``(actor,
        action)`` scope** (S2), so a grant scoped to the worker never hides an
        actor-wide base rule from a chairman. A grant whose recorded canonical
        hash no longer matches its base rule is void (the base rule changed) and
        the base rule governs again. More than one live grant governing the same
        scoped query is refused - one live grant per scoped rule.
        """
        by_id = self._by_id()
        hidden: dict[str, list[PermissionRule]] = {}
        for grant in self.rules:
            if grant.supersedes is None or not grant.live(at):
                continue
            base = by_id.get(grant.supersedes)
            if base is None:
                continue
            if grant.supersedes_hash != rule_content_hash(base):
                continue
            if not (grant.actor_matches(actor) and grant.action_matches(action)):
                continue
            if grant.ceiling is not None and amount is not None and amount > grant.ceiling:
                continue
            hidden.setdefault(base.id, []).append(grant)
        for base_id, grants in hidden.items():
            if len(grants) > 1:
                names = ", ".join(sorted(grant.id for grant in grants))
                raise PermissionError(
                    f"rule {base_id!r} is amended by more than one live grant ({names}): "
                    "one live grant per scoped rule")
        return frozenset(hidden)

    def matching(self, actor, action, *, amount=None, at=None):
        """Every live rule that matches ``(actor, action)``, in declaration order.

        A base rule a live grant amends *for this query* is skipped; the grant
        itself is a normal candidate, so the strictest of the two still wins.
        """
        at = at or datetime.now(timezone.utc)
        hidden = self._hidden_for(actor, action, amount=amount, at=at)
        found = []
        for index, rule in enumerate(self.rules):
            if rule.id in hidden or not rule.live(at):
                continue
            if not rule.actor_matches(actor) or not rule.action_matches(action):
                continue
            if rule.ceiling is not None and amount is not None and amount > rule.ceiling:
                continue
            found.append((index, rule))
        return found

    def resolve(self, actor, action, *, amount=None, at=None) -> "Decision":
        """Resolve one ``(actor, action)`` pair through the one strict order."""
        actor = _known_actor(actor, self.vocabulary)
        action = _known_action(action)
        at = at or datetime.now(timezone.utc)

        matches = self.matching(actor, action, amount=amount, at=at)
        if matches:
            # Strictest decision wins; equal precedence breaks on the more
            # specific action glob, then on the more visible notify, then on
            # declaration order and rule id - so two matching rules of equal
            # precedence name the same rule on every run.
            chosen = min(matches, key=lambda pair: (
                -PRECEDENCE[pair[1].decision],
                -_specificity(pair[1].action),
                -NOTIFY_RANK[pair[1].notify],
                pair[0], pair[1].id))
            rule = chosen[1]
            decision, rule_id, line = rule.decision, rule.id, rule.line
            notify = rule.notify
            reason = "matched rule"
        else:
            decision, rule_id, line, notify = self.default, "(default)", 0, SILENT
            reason = "no matching rule; the declared default"

        # The pyramid resolves itself. ``owner_only`` names the owner's own
        # authority, so it is a ``go`` for the owner and a refusal for everyone
        # else. An ``ask_*`` addressed to the actor's own level or below is not
        # an escalation.
        vocabulary = self.vocabulary
        if decision == OWNER_ONLY:
            if actor == vocabulary.owner:
                decision, notify = GO, SILENT
                reason = "owner_only gate, resolved for the owner"
            else:
                notify = SILENT
        elif (decision in vocabulary.ask_level
              and vocabulary.rank_of(actor) >= vocabulary.rank_of(vocabulary.ask_level[decision])):
            decision, notify = GO, DAILY_FLAG
            reason = "ask_* addressed to the actor's own level or below; not an escalation"

        if decision == GO and notify == INTERRUPT:
            notify = SILENT

        outcome = _outcome(decision, notify)
        return Decision(actor=actor, action=action, decision=decision, notify=notify,
                        rule=rule_id, line=line, reason=reason, outcome=outcome)

    def flagged(self):
        """Every rule whose acts are visible: ``notify = daily_flag``."""
        return tuple(rule for rule in self.rules if rule.notify == DAILY_FLAG)


@dataclass(frozen=True)
class Decision:
    """One resolved answer: the outcome word, the winning rule and its origin."""
    actor: str
    action: str
    decision: str
    notify: str
    rule: str
    line: int
    reason: str
    outcome: str

    @property
    def is_flag(self) -> bool:
        """Only a ``go + daily_flag`` act writes one ``PASSIVE-FLAG`` line."""
        return self.decision == GO and self.notify == DAILY_FLAG

    def render(self) -> str:
        origin = f"{self.rule}:{self.line}" if self.line else self.rule
        return (f"{self.outcome}\t{self.actor}\t{self.action}\t"
                f"decision={self.decision}\tnotify={self.notify}\trule={origin}")


def _outcome(decision, notify):
    if decision in (DENY, OWNER_ONLY):
        return "NO-GO"
    if decision in (ASK_LEAD, ASK_CHAIRMAN):
        return "ESCALATE"
    return "ACT+FLAG" if notify == DAILY_FLAG else "GO"


def _known_actor(actor, vocabulary=None):
    vocabulary = vocabulary or SHIPPED_VOCABULARY
    if not vocabulary.known(actor):
        raise PermissionError(
            f"actor {actor!r} is outside the declared role vocabulary "
            f"{vocabulary.rendered()}")
    return actor


def _known_action(action):
    if action not in ACTION_SET:
        raise PermissionError(
            f"action {action!r} is outside the declared action vocabulary")
    return action


def _rule_source_lines(text):
    """Map each rule id to the line of its declaration in the source text."""
    lines = {}
    current = None
    for number, raw in enumerate(text.splitlines(), start=1):
        stripped = raw.strip()
        if stripped == "[[rules]]":
            current = None
            continue
        match = re.fullmatch(r'id\s*=\s*"([^"]+)"', stripped)
        if match and current is None:
            current = match.group(1)
            lines[current] = number
    return lines


def parse_permissions(data, *, source_text=None, vocabulary=None) -> PermissionLedger:
    """Read a declaration table, refusing anything unknown or malformed.

    ``vocabulary`` is the role ladder the declaration's ``actor`` fields are read
    against; ``None`` is the trusted shipped default. A caller that declares its
    own roles passes its :class:`RoleVocabulary`, and the ledger carries it so
    resolution ranks actors identically.
    """
    vocabulary = vocabulary or SHIPPED_VOCABULARY
    if not isinstance(data, dict):
        raise PermissionError("permission ledger must be a TOML table")
    unknown = set(data) - _TOP_FIELDS
    if unknown:
        raise PermissionError(f"unknown permission ledger field: {sorted(unknown)[0]!r}")
    if data.get("schema", SCHEMA) != SCHEMA:
        raise PermissionError(f"unsupported permission ledger schema: {data.get('schema')!r}")
    default = data.get("default", ASK_LEAD)
    if default not in DECISIONS:
        raise PermissionError(f"default must be one of {', '.join(DECISIONS)}: {default!r}")
    if default == GO:
        raise PermissionError(
            "default may never be 'go': an unmatched action must never self-resolve to go")
    raw_rules = data.get("rules", [])
    if not isinstance(raw_rules, list):
        raise PermissionError("rules must be an array of tables")

    lines = _rule_source_lines(source_text) if source_text else {}
    rules = []
    seen = {}
    for index, entry in enumerate(raw_rules):
        rule = _rule(entry, f"rules[{index}]", lines, vocabulary)
        if rule.id in seen:
            raise PermissionError(f"duplicate rule id {rule.id!r}")
        seen[rule.id] = rule
        rules.append(rule)

    # A ``supersedes`` names exactly one rule, never a ``deny`` or ``owner_only``
    # (expiry must always restore the base rule unchanged), and is bound to that
    # rule's canonical content hash: a base rule that changed since the grant was
    # authored makes the binding void and is refused, never widened (S2).
    for rule in rules:
        if rule.supersedes is None:
            continue
        target = seen.get(rule.supersedes)
        if target is None:
            raise PermissionError(
                f"rule {rule.id!r} supersedes unknown rule {rule.supersedes!r}")
        if target.decision in (DENY, OWNER_ONLY):
            raise PermissionError(
                f"rule {rule.id!r} supersedes {rule.supersedes!r}, "
                f"which is {target.decision} and may never be superseded")
        expected = rule_content_hash(target)
        if rule.supersedes_hash != expected:
            raise PermissionError(
                f"rule {rule.id!r} supersedes {rule.supersedes!r} bound to hash "
                f"{rule.supersedes_hash!r}, but its canonical content hash is {expected!r}: "
                "the base rule changed, refusing rather than widening the grant")
    return PermissionLedger(default, tuple(rules), vocabulary)


def _rule(entry, label, lines, vocabulary=None):
    if not isinstance(entry, dict):
        raise PermissionError(f"{label} must be a table")
    unknown = set(entry) - _RULE_FIELDS
    if unknown:
        raise PermissionError(f"{label}: unknown rule field {sorted(unknown)[0]!r}")
    for required in ("id", "actor", "action", "decision", "notify"):
        if required not in entry:
            raise PermissionError(f"{label}: missing required field {required!r}")
    rule_id = _slug(entry["id"], f"{label}.id")
    actor = entry["actor"]
    vocabulary = vocabulary or SHIPPED_VOCABULARY
    if actor != ANY and not vocabulary.known(actor):
        raise PermissionError(
            f"{label}.actor must be a role in {vocabulary.rendered()} or {ANY!r}: {actor!r}")
    action = _action_pattern(entry["action"], f"{label}.action")
    decision = entry["decision"]
    if decision not in DECISIONS:
        raise PermissionError(f"{label}.decision must be one of {', '.join(DECISIONS)}")
    notify = entry["notify"]
    if notify not in NOTIFIES:
        raise PermissionError(f"{label}.notify must be one of {', '.join(NOTIFIES)}")
    if notify == INTERRUPT and not _within_gates(action):
        raise PermissionError(
            f"{label}: notify = {INTERRUPT!r} is reserved for the four gates")
    expires = _timestamp(entry["expires"], f"{label}.expires") if "expires" in entry else None
    ceiling = _positive_int(entry["ceiling"], f"{label}.ceiling") if "ceiling" in entry else None
    supersedes = _slug(entry["supersedes"], f"{label}.supersedes") if "supersedes" in entry else None
    supersedes_hash = entry.get("supersedes_hash")
    revision = _positive_int(entry["revision"], f"{label}.revision") if "revision" in entry else None
    if supersedes is not None:
        if not isinstance(supersedes_hash, str) or not _HASH.fullmatch(supersedes_hash):
            raise PermissionError(
                f"{label}.supersedes_hash is required with supersedes: a grant is bound to "
                "the canonical content hash of the rule it names (64 lowercase hex)")
        if revision is None:
            raise PermissionError(
                f"{label}.revision is required with supersedes: a grant carries a "
                "monotonic revision")
    elif supersedes_hash is not None or revision is not None:
        raise PermissionError(
            f"{label}: supersedes_hash/revision are only valid beside supersedes")
    return PermissionRule(rule_id, actor, action, decision, notify,
                          expires=expires, ceiling=ceiling, supersedes=supersedes,
                          supersedes_hash=supersedes_hash, revision=revision,
                          line=lines.get(rule_id, 0))


def _within_gates(action):
    """True when every declared action the glob matches is a gate action."""
    matched = [candidate for candidate in ACTIONS if _matches(PurePosixPath(candidate), action)]
    if not matched:
        return False
    return all(any(_matches(PurePosixPath(candidate), glob) for glob in GATE_GLOBS)
               for candidate in matched)


def permissions_path(value=DEFAULT_PERMISSIONS_PATH) -> str:
    """Bind a caller-supplied ledger path to a safe checkout-relative one."""
    posix = PurePosixPath(str(value))
    if (not posix.parts or posix.is_absolute() or posix.as_posix() != str(value)
            or any(part in (".", "..", ".git") for part in posix.parts)):
        raise PermissionError(f"unsafe permission ledger path: {value!r}")
    return posix.as_posix()


def declaration_source(declaration, label="otto.toml"):
    """The ledger path a workspace declaration enrols, or ``None`` when unenrolled."""
    if declaration is None:
        return None
    if not isinstance(declaration, dict):
        raise PermissionError(f"{label} must be a table")
    if PERMISSIONS_KEY not in declaration:
        return None
    return permissions_path(declaration[PERMISSIONS_KEY])


def _git(root, *args):
    try:
        result = subprocess.run(["git", "-C", str(root), *args],
                                capture_output=True, text=True, check=False)
    except (FileNotFoundError, OSError) as exc:
        raise PermissionError("git is required to read a trusted permission ledger") from exc
    if result.returncode:
        detail = result.stderr.strip() or f"exit {result.returncode}"
        raise PermissionError(
            f"cannot read the trusted permission ledger ({' '.join(args)}): {detail}")
    return result.stdout


def _as_root(value):
    try:
        candidate = Path(value).expanduser()
    except TypeError:
        return None
    try:
        return candidate.resolve() if candidate.is_dir() else None
    except OSError:
        return None


def _checkout(root):
    """``(top-level, workspace-prefix)`` for a checkout-relative ``root``.

    The prefix (``""`` at the top level, ``"dev/"`` for the ``dev/`` workspace)
    is what makes a **nested** workspace's ledger resolve at ``dev/.otto/...``
    instead of the repository root.
    """
    top = _git(root, "rev-parse", "--show-toplevel").strip()
    prefix = _git(root, "rev-parse", "--show-prefix").strip()
    return top, prefix


def _work_tree(root):
    """Whether ``root`` sits inside a git work tree, without raising."""
    result = subprocess.run(["git", "-C", str(root), "rev-parse", "--show-toplevel"],
                            capture_output=True, text=True, check=False,
                            env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"})
    return result.returncode == 0


def _read_local(root, path):
    """Read an installed workspace's elected ledger from its own directory.

    Used only where there is no git work tree to resolve a protected branch
    against; a missing or unreadable declared file is refused, never defaulted.
    """
    target = Path(root) / path
    try:
        return target.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise PermissionError(f"trusted permission ledger is missing at {target}") from exc
    except (OSError, UnicodeError) as exc:
        raise PermissionError(
            f"trusted permission ledger cannot be read at {target}: {exc}") from exc


def _commit_for(root, rev):
    """The immutable commit ``rev`` names, or ``None`` when it names none."""
    result = subprocess.run(["git", "-C", str(root), "rev-parse", "--verify", "--quiet",
                             f"{rev}^{{commit}}"], capture_output=True, text=True, check=False)
    return result.stdout.strip() if not result.returncode else None


def _carries(root, commit, blob):
    """Whether ``commit`` actually carries ``blob`` in its tree."""
    result = subprocess.run(["git", "-C", str(root), "cat-file", "-e", f"{commit}:{blob}"],
                            capture_output=True, text=True, check=False)
    return result.returncode == 0


def trusted_commit_pin(value=None):
    """The host/broker-verified commit pin, from the argument or the environment.

    A pin is an **immutable commit id**, never a ref name a session can move: it
    is the identity a trusted host or broker attests for the ledger, so a
    checkout reads the exact commit it was told to trust rather than the ref its
    own ``origin/main`` now names. ``None`` (or an empty value) means no pin was
    supplied; a value that is not a commit id is refused, never guessed at.
    """
    if value is None:
        value = os.environ.get(TRUSTED_COMMIT_ENV)
    if value is None:
        return None
    value = str(value).strip()
    if not value:
        return None
    if not _COMMIT_ID.fullmatch(value):
        raise PermissionError(
            f"the trusted commit pin must be an immutable commit id: {value!r}")
    return value


def _resolve_commit(root, blob, pinned):
    """``(commit, where)`` - the one immutable commit this ledger is read from.

    A checkout that already has ``origin/main`` reads **that** protected branch
    and never silently falls back to its own ``HEAD``: an enrolment the branch
    does not carry is refused, naming the branch, rather than read from the ref
    the session is standing on. A **pin** (:func:`trusted_commit_pin`) is the
    identity a trusted host or broker attests: it reads that exact commit and
    refuses a local ``origin/main`` that has moved away from it.

    Returns ``(None, "")`` when the work tree carries **no commit at all** - a
    freshly ``git init``-ed checkout with an unborn ``HEAD`` - so the caller
    reads the declared file directly: there is no committed source to protect
    and no dirty tree a session could widen from.
    """
    protected = _commit_for(root, DEFAULT_PERMISSIONS_REF)
    if pinned is not None:
        commit = _commit_for(root, pinned)
        if commit is None:
            raise PermissionError(
                f"the pinned trusted commit {pinned!r} names no commit in this checkout")
        if protected is not None and protected != commit:
            raise PermissionError(
                f"refused: {DEFAULT_PERMISSIONS_REF} resolves to {protected}, not the "
                f"pinned trusted commit {commit}; a moved local ref is never trusted")
        return commit, f"{pinned}:{blob}"
    if protected is not None:
        if not _carries(root, protected, blob):
            raise PermissionError(
                f"trusted permission ledger is missing at "
                f"{DEFAULT_PERMISSIONS_REF}:{blob}")
        return protected, f"{DEFAULT_PERMISSIONS_REF}:{blob}"
    head = _commit_for(root, "HEAD")
    if head is None:
        return None, ""
    if not _carries(root, head, blob):
        raise PermissionError(f"trusted permission ledger is missing at HEAD:{blob}")
    return head, f"HEAD:{blob}"


def _show_blob(root, commit, blob, *, where):
    """Read ``blob`` at exactly ``commit`` - the immutable object, never the tree."""
    try:
        return _git(root, "show", f"{commit}:{blob}")
    except PermissionError as exc:
        detail = str(exc)
        if ("does not exist in" in detail or "exists on disk, but not in" in detail
                or "unknown revision" in detail or "invalid object name" in detail):
            raise PermissionError(f"trusted permission ledger is missing at {where}") from exc
        raise


def read_source_permissions(source, *, repo=None, path=DEFAULT_PERMISSIONS_PATH,
                            trusted_commit=None):
    """Return ``(text, commit)`` read from a trusted checkout or git ref.

    ``source`` is a trusted checkout root (read from its protected default
    branch, ``origin/main`` when present, else its ``HEAD``) or a git ref such as
    ``origin/main`` (read relative to ``repo``). Either way the commit is
    resolved **once** and the blob read at that immutable commit with ``git
    show``: the working tree is never consulted, so a session that edits the
    ledger still resolves the committed answer. A checkout that already has
    ``origin/main`` is never silently fallen back to its own ``HEAD``, and an
    optional ``trusted_commit`` pin - the commit a trusted host or broker attests
    - is read immutably, refusing a local ``origin/main`` that has moved away
    from it rather than trusting the ref name.
    """
    path = permissions_path(path)
    pinned = trusted_commit_pin(trusted_commit)
    root = _as_root(source)
    if root is not None:
        if not _work_tree(root):
            # A workspace installed outside any git work tree (the extracted
            # release, a wheel-installed consumer) has no protected branch to
            # read and no dirty tree a session could widen from - the hazard
            # this reader exists to close. The declared file is read directly,
            # exactly as ``otto/policies.py`` reads an installed root; the
            # missing/unreadable refusal still names the responsible source.
            return _read_local(root, path), ""
        _, prefix = _checkout(root)
        blob = f"{prefix}{path}"
        commit, where = _resolve_commit(root, blob, pinned)
        if commit is None:
            # The work tree has no commit at all (``git init`` and nothing
            # else), so there is no protected branch and no committed blob to
            # refuse against; the declared file is read directly, exactly as for
            # an installed workspace, and a missing one is still refused.
            return _read_local(root, path), ""
        return _show_blob(root, commit, blob, where=where), commit
    ref = str(source)
    base = _as_root(repo) if repo is not None else Path.cwd()
    if base is None:
        raise PermissionError(
            f"cannot read trusted ref {ref!r}: repository root {repo!r} is not a directory")
    _, prefix = _checkout(base)
    commit = _commit_for(base, ref)
    if commit is None:
        raise PermissionError(f"cannot read trusted permission ledger at {ref!r}: no such ref")
    if pinned is not None:
        pin = _commit_for(base, pinned)
        if pin is None:
            raise PermissionError(
                f"the pinned trusted commit {pinned!r} names no commit in {base}")
        if pin != commit:
            raise PermissionError(
                f"refused: {ref} resolves to {commit}, not the pinned trusted commit "
                f"{pin}; a moved local ref is never trusted")
        commit = pin
    blob = f"{prefix}{path}"
    return _show_blob(base, commit, blob, where=f"{ref}:{blob}"), commit


def git_commit_time(root, commit) -> datetime:
    """The committer instant of ``commit`` (trusted UTC).

    Expiry is revalidated against this rather than the wall clock of the session
    under test: pass ``at=git_commit_time(...)`` to :meth:`PermissionLedger.resolve`.
    """
    return _timestamp(_git(Path(root), "show", "-s", "--format=%cI", commit).strip(),
                      "commit time")


def parse_source(text, *, vocabulary=None) -> PermissionLedger:
    """Parse ledger text read from a trusted source, against one role vocabulary."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise PermissionError(f"trusted permission ledger is not valid TOML: {exc}") from exc
    return parse_permissions(data, source_text=text, vocabulary=vocabulary)


def load_permissions(source, *, repo=None, path=DEFAULT_PERMISSIONS_PATH, trusted_commit=None,
                     vocabulary=None):
    """Parse the ledger read from the trusted checkout or ref."""
    text, ledger_commit = read_source_permissions(source, repo=repo, path=path,
                                                  trusted_commit=trusted_commit)
    return parse_source(text, vocabulary=vocabulary), ledger_commit


def load_workspace_permissions(root, *, declaration=None, ref=None, trusted_commit=None,
                               vocabulary=None):
    """Resolve a workspace's ledger: packaged defaults, or its enrolled file.

    ``declaration`` is the parsed workspace declaration (a mapping with an
    optional top-level ``permissions`` key). An **unenrolled** workspace - one
    with no such key - resolves the packaged defaults. An **enrolled** workspace
    whose declared ledger is missing, malformed or unreadable is refused.
    ``trusted_commit`` is the optional host/broker-verified pin the read is bound
    to (:func:`trusted_commit_pin`). ``vocabulary`` is the role ladder the
    declaration is read against; ``None`` is the trusted shipped default, which a
    workspace can never widen by declaring packs.
    """
    root = Path(root)
    if declaration is None:
        declaration = _read_declaration(root)
    enrolled = declaration_source(declaration)
    if enrolled is None:
        return packaged_permissions(vocabulary=vocabulary), None
    if ref is not None:
        return load_permissions(ref, repo=root, path=enrolled, trusted_commit=trusted_commit,
                                vocabulary=vocabulary)
    text, commit = read_source_permissions(root, path=enrolled, trusted_commit=trusted_commit)
    return parse_source(text, vocabulary=vocabulary), commit


def _read_declaration(root):
    path = Path(root) / "otto.toml"
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
        raise PermissionError(f"cannot read the workspace declaration at {path}: {exc}") from exc


def coverage_findings(ledger) -> tuple:
    """The ``(role, action)`` pairs an explicit rule does not pin (S3 lint).

    S3: every declared action should carry an explicit rule per role rather than
    riding a broad ``*`` glob. This reports the gaps; it refuses nothing, so a
    workspace keeps resolving while an author tightens the ledger.
    """
    findings = []
    for role in ledger.vocabulary.roles:
        for action in ACTIONS:
            explicit = any(rule.action == action and rule.actor in (role, ANY)
                           for rule in ledger.rules)
            if not explicit:
                findings.append((role, action))
    return tuple(findings)


#: The shipped ledger: the nested pyramid, wide where the work is, and
#: ``owner_only`` at exactly the four gates. A workspace that declares nothing
#: resolves this and changes today's behaviour not at all.
PACKAGED_PERMISSIONS_TOML = """\
schema = 1
default = "ask_lead"

# --- the worker fence: go + silent inside its own platform surface -----------
[[rules]]
id = "worker-core"
actor = "worker"
action = "*"
decision = "go"
notify = "silent"

[[rules]]
id = "worker-merge"
actor = "worker"
action = "repo.pr.merge"
decision = "ask_lead"
notify = "silent"

# --- the orchestrator fence: sequences the lane ----------------------------
[[rules]]
id = "orchestrator-core"
actor = "orchestrator"
action = "*"
decision = "go"
notify = "silent"

[[rules]]
id = "orchestrator-guidance"
actor = "orchestrator"
action = "guidance.change"
decision = "ask_lead"
notify = "silent"

# --- the release/initiative lead: lands accepted work ----------------------
[[rules]]
id = "lead-core"
actor = "lead"
action = "*"
decision = "go"
notify = "silent"

[[rules]]
id = "lead-guidance"
actor = "lead"
action = "guidance.change"
decision = "go"
notify = "daily_flag"

# --- the chairman: the machinery surface, visible --------------------------
[[rules]]
id = "chairman-core"
actor = "chairman"
action = "*"
decision = "go"
notify = "silent"

[[rules]]
id = "chairman-machinery"
actor = "chairman"
action = "machinery.*"
decision = "go"
notify = "daily_flag"

[[rules]]
id = "chairman-fleet"
actor = "chairman"
action = "fleet.*"
decision = "go"
notify = "daily_flag"

# --- the owner: the top of the pyramid -------------------------------------
[[rules]]
id = "owner-core"
actor = "owner"
action = "*"
decision = "go"
notify = "silent"

# --- the four gates: owner_only for everyone, and nowhere else -------------
[[rules]]
id = "gate-spend"
actor = "*"
action = "spend.*"
decision = "owner_only"
notify = "interrupt"

[[rules]]
id = "gate-billing"
actor = "*"
action = "billing.*"
decision = "owner_only"
notify = "interrupt"

[[rules]]
id = "gate-security"
actor = "*"
action = "security.*"
decision = "owner_only"
notify = "interrupt"

[[rules]]
id = "gate-publication"
actor = "*"
action = "publication.*"
decision = "owner_only"
notify = "interrupt"

[[rules]]
id = "gate-deletion"
actor = "*"
action = "deletion.*"
decision = "owner_only"
notify = "interrupt"

[[rules]]
id = "gate-flag"
actor = "*"
action = "flag.*"
decision = "owner_only"
notify = "interrupt"
"""


def _renamed_packaged(vocabulary):
    """The packaged declaration table with each actor renamed to *vocabulary*'s own.

    The packaged text names the **shipped** ladder's roles (``worker`` …
    ``owner``). A trusted :class:`RoleVocabulary` is a one-to-one rename of that
    ladder, so the same policy is read by resolving each shipped actor as the role
    at the equivalent rank - never by re-authoring the ledger. ``RoleVocabulary``
    has already refused any vocabulary that is not such a rename.
    """
    data = tomllib.loads(PACKAGED_PERMISSIONS_TOML)
    rename = dict(zip(DEFAULT_ROLES, vocabulary.roles))
    for entry in data.get("rules", ()):
        if entry["actor"] != ANY:
            entry["actor"] = rename[entry["actor"]]
    return data


def packaged_permissions(*, vocabulary=None) -> PermissionLedger:
    """The shipped defaults: the nested pyramid, parsed from the packaged text.

    ``vocabulary`` is the trusted role ladder the policy is read under; ``None``
    is the shipped default, byte-for-byte. A caller that renamed its ladder hands
    its :class:`RoleVocabulary`, and the *same* packaged policy is read as that
    ladder's one-to-one rename: every actor resolves to the role holding the
    equivalent rank, so the packaged ledger - not a second, separately authored
    one - is exercised under the rename.
    """
    if vocabulary is None or vocabulary is SHIPPED_VOCABULARY:
        return parse_source(PACKAGED_PERMISSIONS_TOML, vocabulary=vocabulary)
    return parse_permissions(_renamed_packaged(vocabulary),
                             source_text=PACKAGED_PERMISSIONS_TOML, vocabulary=vocabulary)


def owner_only_gates(ledger) -> tuple:
    """Every ``owner_only`` action in the ledger, in declaration order, deduped."""
    seen = []
    for rule in ledger.rules:
        if rule.decision == OWNER_ONLY and rule.action not in seen:
            seen.append(rule.action)
    return tuple(seen)


def who_decides_what(ledger) -> str:
    """Render the *"Who decides what"* table from the ledger, outcome first."""
    rows = ["| Role | May act unasked | Acts while flagging | Owner-only gates |",
            "| --- | --- | --- | --- |"]

    def cell(items):
        return ", ".join(f"`{item}`" for item in items) or "-"

    for role in ledger.vocabulary.roles:
        go, flag, gates = [], [], []
        for rule in ledger.rules:
            if rule.actor not in (ANY, role):
                continue
            if rule.decision == OWNER_ONLY:
                gates.append(f"{rule.action} ({rule.actor})")
            elif rule.notify == DAILY_FLAG:
                flag.append(rule.action)
            elif rule.decision == GO:
                go.append(rule.action)
        rows.append(f"| `{role}` | {cell(go)} | {cell(flag)} | {cell(gates)} |")
    return "\n".join(rows)


# --------------------------------------------------------------------------- #
# SP-2 -- the Turn-1 permission block, the comms join and the ``PASSIVE-FLAG``.
#
# SP-1 decides *whether* an act needs escalation and stores **no** addressee; the
# comms pack decides *to whom* it goes. This section renders that decision as a
# four-line ``GO / ACT+FLAG / ESCALATE / NO-GO`` block beside the comms lines and
# joins the addressee through the comms resolver - reporting an unresolved
# recipient as **missing** rather than guessing one, so a miss can never
# authorize an act. It adds no second resolver, no second flag store and no
# second digest.
# --------------------------------------------------------------------------- #

#: The write-ahead stores. A record is written **before** its post, so an
#: interrupted write is recovered on retry rather than lost.
DEFAULT_FLAG_STORE = ".otto/flags.jsonl"
DEFAULT_DIGEST_STORE = ".otto/digests.jsonl"

#: The board kind an escalation line is sent as (CL-2 ``--kind``).
ESCALATION_KIND = "REQUEST"
#: The comms line purposes that reach upward, most specific first.
ESCALATION_PURPOSES = ("ask", "exception", "approve")
#: How much of a content hash names a flag.
FLAG_ID_LENGTH = 12


@dataclass(frozen=True)
class Escalation:
    """One escalation's **resolved** addressee, or a recorded miss.

    ``resolved`` is False when the role declares no escalating line or the comms
    resolver refuses it; ``reason`` then names why. A miss renders as missing and
    never as a guessed addressee, so it cannot authorize an act.
    """
    line: str = ""
    recipient: str = ""
    destination: str = ""
    kind: str = ESCALATION_KIND
    resolved: bool = False
    reason: str = ""

    def command(self, *, actor: str) -> str:
        """The exact, copyable ``otto comms send`` command for this escalation."""
        return (f"otto comms send {self.line or '<line>'} --kind {self.kind} "
                "--body-file <path> --repo <owner/name> --issue <n> --run <run> "
                f"--actor {actor} --actor-session <session> --message-id <id>")

    def describe(self, *, actor: str) -> str:
        if not self.resolved:
            return (f"unresolved (`{self.line or 'no escalating line'}`): "
                    f"{self.reason or 'no binding'} — a missing recipient never "
                    "authorizes the act")
        where = f" (board `{self.destination}`)" if self.destination else ""
        return f"`{self.recipient}`{where}; run: `{self.command(actor=actor)}`"

    def to_dict(self):
        return {"line": self.line, "recipient": self.recipient,
                "destination": self.destination, "kind": self.kind,
                "resolved": self.resolved, "reason": self.reason}


def _outcomes_for(ledger, actor, *, amount=None, at=None):
    """Bucket the closed action vocabulary by the outcome it resolves to."""
    counts: dict[str, int] = {}
    rules: dict[str, list[str]] = {}
    for action in ACTIONS:
        decision = ledger.resolve(actor, action, amount=amount, at=at)
        counts[decision.outcome] = counts.get(decision.outcome, 0) + 1
        named = rules.setdefault(decision.outcome, [])
        if decision.rule not in named:
            named.append(decision.rule)
    return counts, rules


def _named_rules(rules, outcome):
    named = [rule for rule in rules.get(outcome, []) if rule != "(default)"]
    return ", ".join(f"`{rule}`" for rule in named) or "_(none)_"


def permission_block(ledger, *, actor, commit=None, escalation=None,
                     amount=None, at=None) -> str:
    """Render the 4-line Turn-1 ``GO / ACT+FLAG / ESCALATE / NO-GO`` block.

    Outcome word first on every line. The ``GO`` line is a **compact summary**
    that points the reader at ``otto permissions show`` rather than restating the
    ledger; the ``ESCALATE`` line carries the **resolved** addressee and the
    exact ``otto comms send`` command. Pure and offline: identical inputs give
    identical output, and the caller supplies the ledger it trusted.
    """
    counts, rules = _outcomes_for(ledger, actor, amount=amount, at=at)
    total = len(ACTIONS)
    pointer = f" (ledger commit `{commit}`)" if commit else ""
    if counts.get("ESCALATE"):
        addressee = escalation or Escalation(
            reason="no comms resolver supplied")
        escalate = (f"- **ESCALATE** — {_named_rules(rules, 'ESCALATE')}: send upward to "
                    + addressee.describe(actor=actor) + ".")
    else:
        escalate = ("- **ESCALATE** — _(none declared)_: nothing this role does "
                    "reaches upward.")
    return "\n".join([
        f"- **GO** — {counts.get('GO', 0)}/{total} declared actions may be taken "
        f"unasked{pointer}; run `otto permissions show` for the rules.",
        f"- **ACT+FLAG** — allowed while writing one `PASSIVE-FLAG`: "
        f"{_named_rules(rules, 'ACT+FLAG')}.",
        escalate,
        f"- **NO-GO** — never: {_named_rules(rules, 'NO-GO')}.",
    ]) + "\n"


def escalation_for(ledger, *, actor, config=None, resolve=None, amount=None, at=None):
    """Resolve this role's escalation through the **comms** side, or record a miss.

    The ledger decides that an escalation exists; the comms side decides to whom
    it goes. ``config`` is the workspace's comms declaration, read duck-typed so
    this module imports nothing from the comms stratum; ``resolve`` is the comms
    side's own resolver - ``otto.packs.boards.correspondence.resolve_declared_line``, bound by
    the caller to the same config, role and binding - called with the line name
    this join selects. A role with no ``ask_*`` act returns ``None``; a role whose
    escalating line is undeclared, unbound or ambiguous returns an unresolved
    :class:`Escalation` naming why - never a guessed addressee.
    """
    counts, _ = _outcomes_for(ledger, actor, amount=amount, at=at)
    if not counts.get("ESCALATE"):
        return None
    declared = tuple(getattr(config, "lines", {}).get(actor) or ())
    chosen = None
    for purpose in ESCALATION_PURPOSES:
        for line in declared:
            if getattr(line, "purpose", None) == purpose:
                chosen = line
                break
        if chosen is not None:
            break
    if chosen is None:
        named = ", ".join(sorted(getattr(line, "name", "?") for line in declared)) or "none"
        return Escalation(reason=f"role `{actor}` declares no escalating line "
                                 f"(declared: {named})")
    if resolve is None:
        return Escalation(line=chosen.name,
                          reason="no comms resolver is bound to this session")
    try:
        resolved = resolve(chosen.name)
    except ValueError as exc:
        return Escalation(line=chosen.name, reason=str(exc))
    return Escalation(line=resolved.name, recipient=resolved.recipient,
                      destination=resolved.destination, resolved=True)


def permission_block_for(root, *, actor, declaration=None, config=None, resolve=None,
                         ref=None) -> str | None:
    """The Turn-1 block for a workspace, or ``None`` when it declares no ledger.

    An **unenrolled** workspace (no top-level ``permissions`` key) returns
    ``None`` so the live envelope renders exactly as it did before SP-2; an
    enrolled workspace whose declared ledger is missing, malformed or unreadable
    is **refused** (``PermissionError``), never defaulted. ``config`` is the
    workspace's comms declaration and ``resolve`` the comms resolver the
    escalation joins through (see :func:`escalation_for`).
    """
    ledger, commit = load_workspace_permissions(root, declaration=declaration, ref=ref)
    if declaration is None:
        declaration = _read_declaration(Path(root))
    if declaration_source(declaration) is None:
        return None
    escalation = escalation_for(ledger, actor=actor, config=config, resolve=resolve)
    return permission_block(ledger, actor=actor, commit=commit, escalation=escalation)


def flag_id(*, rule, actor, action, undo, ref) -> str:
    """The **stable** id of one flagged act: a content hash of the act it names."""
    canonical = "\x1f".join(("rule", rule, "actor", actor, "action", action,
                             "undo", undo, "ref", ref))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:FLAG_ID_LENGTH]


@dataclass(frozen=True)
class Flag:
    """One ``PASSIVE-FLAG`` line: ``id | rule | actor | action | undo | ref``."""
    id: str
    rule: str
    actor: str
    action: str
    undo: str
    ref: str
    posted: bool = False
    created: str = ""

    def line(self) -> str:
        return (f"id={self.id} | rule={self.rule} | actor={self.actor} | "
                f"action={self.action} | undo={self.undo} | ref={self.ref}")

    def to_dict(self):
        return {"id": self.id, "rule": self.rule, "actor": self.actor,
                "action": self.action, "undo": self.undo, "ref": self.ref,
                "posted": self.posted, "created": self.created}

    def with_posted(self, posted=True):
        return Flag(self.id, self.rule, self.actor, self.action, self.undo,
                    self.ref, posted, self.created)


def flag_for_act(ledger, *, actor, action, undo, ref, amount=None, at=None,
                 id=None) -> Flag:
    """Build the flag one act earns, refusing any act that is not ``ACT+FLAG``.

    Only a ``go + daily_flag`` act flags: a ``go + silent`` act writes **no**
    flag, an escalation is the comms side's business and a ``NO-GO`` act is
    refused - each with its own reason, never a silent no-op.
    """
    decision = ledger.resolve(actor, action, amount=amount, at=at)
    if decision.outcome != "ACT+FLAG":
        raise PermissionError(
            f"{actor} {action} resolves to {decision.outcome}, not ACT+FLAG "
            f"(rule {decision.rule}): only a `go + daily_flag` act writes a "
            "PASSIVE-FLAG")
    resolved_id = id or flag_id(rule=decision.rule, actor=actor, action=action,
                                undo=undo, ref=ref)
    return Flag(id=resolved_id, rule=decision.rule, actor=actor, action=action,
                undo=undo, ref=ref, posted=False,
                created=datetime.now(timezone.utc).replace(microsecond=0).isoformat())


class FlagStore:
    """An append-only, write-ahead JSONL store: one record per stable flag id.

    A record is written **before** it is posted, so an interrupted post is
    recovered on retry (``posted`` stays False and the same id is re-posted
    rather than written twice) and a repeat of a posted id is a duplicate.
    """

    def __init__(self, path):
        self.path = Path(path)

    def entries(self):
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return ()
        except (OSError, UnicodeError) as exc:
            raise PermissionError(f"cannot read the flag store at {self.path}: {exc}") from exc
        flags = []
        for number, raw in enumerate(text.splitlines(), start=1):
            if not raw.strip():
                continue
            try:
                flags.append(Flag(**json.loads(raw)))
            except (ValueError, TypeError) as exc:
                raise PermissionError(
                    f"the flag store at {self.path}:{number} is malformed: {exc}") from exc
        return tuple(flags)

    def get(self, flag_id_value):
        for flag in self.entries():
            if flag.id == flag_id_value:
                return flag
        return None

    def record(self, flag):
        """Record ``flag`` once: ``("new"|"duplicate"|"recovered", Flag)``."""
        existing = self.get(flag.id)
        if existing is not None:
            return ("duplicate" if existing.posted else "recovered", existing)
        self._append(flag)
        return ("new", flag)

    def mark_posted(self, flag_id_value):
        """Mark one recorded flag posted, rewriting the store atomically."""
        flags = list(self.entries())
        found = None
        for index, flag in enumerate(flags):
            if flag.id == flag_id_value:
                found = flags[index] = flag.with_posted(True)
        if found is None:
            raise PermissionError(f"no recorded flag {flag_id_value!r} to mark posted")
        self._rewrite(flags)
        return found

    def _append(self, flag):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(flag.to_dict(), sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())

    def _rewrite(self, flags):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        with open(temporary, "w", encoding="utf-8") as handle:
            for flag in flags:
                handle.write(json.dumps(flag.to_dict(), sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, self.path)


def digest_id(day, flags) -> str:
    """The **stable** id of one day's roll-up: a content hash of the day's acts."""
    canonical = "\x1f".join((str(day),) + tuple(sorted(flag.id for flag in flags)))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:FLAG_ID_LENGTH]


def render_digest(flags, *, day) -> str:
    """Render one Owner Digest entry rolling up a day's flags - never one each."""
    flags = tuple(flags)
    noun = "act" if len(flags) == 1 else "acts"
    lines = [f"**Owner Digest — {day}** ({len(flags)} flagged {noun}; "
             f"digest `{digest_id(day, flags)}`)", ""]
    for flag in flags:
        lines.append(f"- {flag.line()} — `revert #{flag.id}` undoes it")
    return "\n".join(lines) + "\n"


def flags_for_day(flags, *, day) -> tuple:
    """The day's flags, deduplicated by stable id (a retry is not a second act)."""
    day = str(day)
    seen = set()
    ordered = []
    for flag in flags:
        if not flag.created.startswith(day) or flag.id in seen:
            continue
        seen.add(flag.id)
        ordered.append(flag)
    return tuple(ordered)


class DigestStore:
    """The once-a-day roll-up store: one record per digest id, deduplicated."""

    def __init__(self, path):
        self.path = Path(path)

    def digests(self):
        """Every digest id already rolled up, in the order it was recorded."""
        return tuple(entry.get("id") for entry in self._entries_raw())

    def record_digest(self, digest, *, day):
        existing = set(self.digests())
        if digest in existing:
            return False
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps({"id": digest, "day": str(day)}, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        return True

    def _entries_raw(self):
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return ()
        except (OSError, UnicodeError) as exc:
            raise PermissionError(
                f"cannot read the digest store at {self.path}: {exc}") from exc
        records = []
        for number, raw in enumerate(text.splitlines(), start=1):
            if not raw.strip():
                continue
            try:
                records.append(json.loads(raw))
            except ValueError as exc:
                raise PermissionError(
                    f"the digest store at {self.path}:{number} is malformed: {exc}") from exc
        return tuple(records)


# --------------------------------------------------------------------------- #
# SP-3 -- audited ``grant``, ``revoke`` and ``tighten``, and ``--verify-fences``.
#
# No write path mints authority from a command line (``otto/dispatch_commands``).
# Every mutation is compared with the acting role's **effective authority at the
# trusted base**: a mutation may never write a rule for a role above its own,
# never widen beyond the authority it already holds, and never touch the
# ``owner_only`` surface or move a trusted ref unless the caller is the
# independently verified human owner (S1). The ledger is still read from the
# protected branch, so writing the working tree changes nothing until a reviewed
# change lands.
# --------------------------------------------------------------------------- #

#: The three audited mutations.
MUTATIONS = ("grant", "revoke", "tighten")

#: The write-ahead store of spent single-use approvals (the S1 replay guard).
DEFAULT_APPROVAL_STORE = ".otto/approvals.jsonl"

#: Every declared action the four gates fence, so a grant can be refused for
#: proposing anything wider than ``owner_only`` over a gate.
_GATE_ACTIONS = frozenset(
    action for action in ACTIONS
    if any(_matches(PurePosixPath(action), glob) for glob in GATE_GLOBS))


@dataclass(frozen=True)
class Approval:
    """One independently authenticated human approval, bound and single-use (S1).

    A shared GitHub login **alone** never authenticates an ``owner_only`` write.
    ``custody`` is the login the broker's own ``verify`` named as the human owner;
    ``owner`` is the login this record claims, and the two must agree. ``token``
    is the single-use replay guard; ``action``, ``scope``, ``revision`` and
    ``expires`` bind the approval to exactly the mutation it authorizes.
    """
    owner: str
    token: str
    action: str
    scope: str
    revision: str
    expires: datetime
    custody: str = ""

    def live(self, at):
        return at < self.expires

    def to_dict(self):
        return {"owner": self.owner, "token": self.token, "action": self.action,
                "scope": self.scope, "revision": self.revision,
                "expires": self.expires.isoformat(), "custody": self.custody}

    @classmethod
    def from_dict(cls, data):
        """Read one approval record, refusing anything unbound or malformed."""
        if not isinstance(data, dict):
            raise PermissionError("the approval record must be a table")
        try:
            return cls(owner=str(data["owner"]), token=str(data["token"]),
                       action=str(data["action"]), scope=str(data["scope"]),
                       revision=str(data["revision"]),
                       expires=_timestamp(data["expires"], "approval.expires"),
                       custody=str(data.get("custody", "")))
        except KeyError as exc:
            raise PermissionError(f"the approval record is missing {exc.args[0]!r}") from exc


class ApprovalStore:
    """The single-use replay guard: one line per **spent** approval token."""

    def __init__(self, path):
        self.path = Path(path)

    def spent(self):
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return frozenset()
        except (OSError, UnicodeError) as exc:
            raise PermissionError(f"cannot read the approval store at {self.path}: {exc}") from exc
        tokens = []
        for number, raw in enumerate(text.splitlines(), start=1):
            if not raw.strip():
                continue
            try:
                tokens.append(json.loads(raw)["token"])
            except (ValueError, KeyError, TypeError) as exc:
                raise PermissionError(
                    f"the approval store at {self.path}:{number} is malformed: {exc}") from exc
        return frozenset(tokens)

    def spend(self, token):
        """Consume ``token`` once: ``True`` when newly spent, ``False`` when replayed."""
        if token in self.spent():
            return False
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps({"token": token}, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        return True


@dataclass(frozen=True)
class MutationRequest:
    """One requested ledger change, before it is compared with authority."""
    kind: str
    rule_id: str
    actor: str = ANY
    action: str = "*"
    decision: str = GO
    notify: str = SILENT
    expires: datetime | None = None
    ceiling: int | None = None
    supersedes: str | None = None
    revision: int | None = None
    #: The policy revision (the trusted ledger commit) the change is authored on.
    policy_revision: str = ""
    #: When set, the mutation would move the workspace's trusted ref to this value.
    trusted_ref: str | None = None


def _matched_actions(pattern):
    """Every declared action a rule's glob matches, in declaration order."""
    return tuple(action for action in ACTIONS if _matches(PurePosixPath(action), pattern))


def _rule_from_request(ledger, request, *, label=None):
    """Build and validate the rule a ``grant`` (or ``tighten``) proposes.

    Validated by the same ``_rule`` the reader uses, so a mutation cannot mint a
    rule the parse would have refused. A ``supersedes`` grant is bound here to
    the base rule's **canonical content hash** and carries its monotonic revision.
    """
    entry = {"id": request.rule_id, "actor": request.actor, "action": request.action,
             "decision": request.decision, "notify": request.notify}
    if request.expires is not None:
        entry["expires"] = request.expires.isoformat()
    if request.ceiling is not None:
        entry["ceiling"] = request.ceiling
    if request.supersedes is not None:
        base = ledger._by_id().get(request.supersedes)
        if base is None:
            raise PermissionError(
                f"rule {request.rule_id!r} supersedes unknown rule {request.supersedes!r}")
        if base.decision in (DENY, OWNER_ONLY):
            raise PermissionError(
                f"rule {request.rule_id!r} supersedes {request.supersedes!r}, "
                f"which is {base.decision} and may never be superseded")
        entry["supersedes"] = request.supersedes
        entry["supersedes_hash"] = rule_content_hash(base)
        entry["revision"] = request.revision
    return _rule(entry, label or f"{request.kind} {request.rule_id}", {},
                 ledger.vocabulary)


def _raises_ceiling(ledger, request):
    """Whether this mutation raises a declared ``ceiling`` (owner-only, S1)."""
    if request.kind == "grant":
        if request.ceiling is None:
            return False
        base = ledger._by_id().get(request.supersedes or "")
        return base is None or base.ceiling is None or request.ceiling > base.ceiling
    if request.kind == "tighten":
        base = ledger._by_id().get(request.rule_id)
        if base is None or request.ceiling is None:
            return False
        return base.ceiling is None or request.ceiling > base.ceiling
    return False


def _touches_owner_only(ledger, request):
    """Whether this mutation writes, revokes or loosens anything ``owner_only``."""
    if request.kind == "grant":
        if request.decision == OWNER_ONLY:
            return True
        return any(action in _GATE_ACTIONS for action in _matched_actions(request.action))
    if request.kind == "revoke":
        target = ledger._by_id().get(request.rule_id)
        return target is not None and target.decision == OWNER_ONLY
    if request.kind == "tighten":
        base = ledger._by_id().get(request.rule_id)
        return base is not None and base.decision == OWNER_ONLY
    return False


def verify_owner_approval(approval, *, action, scope, revision, at,
                          approval_store=None):
    """S1: verify one independently authenticated owner approval for one act.

    The **one home** of the owner-approval rules. ``mutate`` calls this for a
    ledger write; the packs-ratchet check calls it for a floor change, so an
    approval is honoured only when the ledger's own owner-check would accept it:
    broker ``custody`` names the same human the record claims, the approval is
    live at the trusted instant ``at``, its ``action``/``scope``/``revision`` bind
    it to exactly this act (``revision`` being the exact head SHA for a ratchet
    lowering, D-1), and its single-use ``token`` is not already spent.
    """
    if approval is None:
        raise PermissionError(
            "refused (owner): an owner_only act needs an independently authenticated "
            "human approval; a bare shared GitHub login never authenticates one")
    if not approval.custody:
        raise PermissionError(
            "refused (owner): broker custody is not verified; a shared GitHub login "
            "alone never authenticates an owner_only act (S1)")
    if approval.custody != approval.owner:
        raise PermissionError(
            f"refused (owner): broker custody names {approval.custody!r}, but the "
            f"approval claims {approval.owner!r}")
    if not approval.live(at):
        raise PermissionError(
            f"refused (owner): the approval expired at {approval.expires.isoformat()}")
    if approval.action != action:
        raise PermissionError(
            f"refused (owner): the approval is bound to action {approval.action!r}, "
            f"not {action!r}")
    if approval.scope != scope:
        raise PermissionError(
            f"refused (owner): the approval is bound to scope {approval.scope!r}, "
            f"not {scope!r}")
    if approval.revision != revision:
        raise PermissionError(
            f"refused (owner): the approval is bound to policy revision "
            f"{approval.revision!r}, not {revision!r}")
    if approval_store is not None and approval.token in approval_store.spent():
        raise PermissionError(
            f"refused (owner): the approval token {approval.token!r} has already been "
            "spent (single-use replay guard)")


#: The out-of-band channel a host/broker attests a verified ratchet approval on.
#: The **host's obligation**: point it at a record the host produced (or a
#: location the pull request cannot write). A record that resolves inside the
#: workspace root is the pull request's own bytes and is refused (B1), so a
#: repository-relative path — the shape the neighbouring ``--approval-file``
#: surface takes — re-opens the spoof by misconfiguration. The record is a JSON
#: :class:`Approval` bound to the exact action, scope and head SHA.
RATCHET_APPROVAL_ENV = "OTTO_TRUSTED_RATCHET_APPROVAL"


def head_revision(root) -> str:
    """The exact commit a checkout stands on (the D-1 head binding), or ``""``."""
    try:
        result = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(root),
                                text=True, capture_output=True, check=False)
    except OSError:
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


def verified_ratchet_approval(root, *, action, scope):
    """The broker-verified owner approval for exactly this scoped act, or ``None``.

    The one home for the out-of-band ratchet channel, read by **both** the
    ``packs-ratchet`` check and the ``otto packs ratchet`` verb so the two can
    never drift: a floor change is written or honoured only when a record the
    host attests on ``OTTO_TRUSTED_RATCHET_APPROVAL`` passes
    :func:`verify_owner_approval` against the exact ``action``, ``scope`` and
    head SHA. A missing channel, a record that resolves inside the workspace, an
    unreadable record or a failed binding is a plain refusal, never a fallback.
    """
    path = os.environ.get(RATCHET_APPROVAL_ENV)
    if not path:
        return None
    try:
        record_path = Path(path).resolve()
        workspace = Path(root).resolve()
        if record_path == workspace or workspace in record_path.parents:
            return None  # inside the tree is the pull request's own bytes, not a host attestation
        record = Approval.from_dict(
            json.loads(record_path.read_text(encoding="utf-8")))
        verify_owner_approval(
            record, action=action, scope=scope, revision=head_revision(workspace),
            at=datetime.now(timezone.utc),
            approval_store=ApprovalStore(workspace / DEFAULT_APPROVAL_STORE))
    except (OSError, ValueError):
        return None
    return record


def _check_owner_write(ledger, request, approval, *, at, approval_store):
    """S1: an ``owner_only`` write needs broker custody and a bound approval."""
    verify_owner_approval(approval, action=request.action, scope=request.rule_id,
                          revision=request.policy_revision, at=at,
                          approval_store=approval_store)


def _check_chairman_write(ledger, request, *, at):
    """The Chairman's machinery write: temporary, expiring, bounded, lower role."""
    if request.kind == "revoke":
        target = ledger._by_id().get(request.rule_id)
        if target is None:
            raise PermissionError(
                f"refused (chairman): no rule {request.rule_id!r} to revoke")
        if target.decision in (DENY, OWNER_ONLY):
            raise PermissionError(
                f"refused (chairman): may not revoke the restrictive rule "
                f"{request.rule_id!r} ({target.decision})")
        raise PermissionError(
            "refused (chairman): the Chairman may not revoke a rule")
    if request.kind == "tighten":
        raise PermissionError("refused (chairman): the Chairman may not tighten a rule")
    vocabulary = ledger.vocabulary
    # (the chairman is the role an ``ask_chairman`` escalates to, never a name)
    if (request.actor == ANY
            or vocabulary.rank_of(request.actor)
            >= vocabulary.rank_of(vocabulary.ask_level[ASK_CHAIRMAN])):
        raise PermissionError(
            f"refused (chairman): may not grant to itself ({request.actor!r}); a "
            "Chairman grant must be to a strictly lower role")
    if request.supersedes is None:
        raise PermissionError(
            "refused (chairman): a Chairman grant must supersede exactly one named rule")
    if request.expires is None:
        raise PermissionError(
            "refused (chairman): a Chairman grant must be temporary and expire")
    base = ledger._by_id().get(request.supersedes)
    if base is None:
        raise PermissionError(
            f"refused (chairman): supersedes unknown rule {request.supersedes!r}")
    if base.decision in (DENY, OWNER_ONLY):
        raise PermissionError(
            f"refused (chairman): may not supersede {request.supersedes!r} ({base.decision})")
    if base.actor != request.actor:
        raise PermissionError(
            f"refused (chairman): the grant's actor {request.actor!r} is not the base "
            f"rule's {base.actor!r}")
    if base.ceiling is None:
        raise PermissionError(
            f"refused (chairman): {request.supersedes!r} declares no ceiling; a Chairman "
            "grant must be bounded strictly inside an existing ceiling")
    if request.ceiling is None or request.ceiling > base.ceiling:
        raise PermissionError(
            f"refused (chairman): a Chairman grant must stay strictly inside the existing "
            f"ceiling {base.ceiling}")
    if request.revision is None:
        raise PermissionError(
            "refused (chairman): a Chairman grant must carry a monotonic revision")


def _check_bounded_write(ledger, request, *, by, at):
    """A worker/orchestrator/lead write: never above its own rank, never wider.

    A mutation may only ever **narrow** the writer's own effective authority (the
    plan's invariant). A ``revoke`` of a restrictive rule is refused - matching
    :func:`_check_chairman_write`, which never lets the Chairman revoke one - and
    any ``revoke`` that would leave the writer a wider answer than it holds at the
    trusted base is refused too, so a write can widen authority by no route.
    """
    if request.kind == "revoke":
        target = ledger._by_id().get(request.rule_id)
        if target is None:
            raise PermissionError(f"refused ({by}): no rule {request.rule_id!r} to revoke")
        vocabulary = ledger.vocabulary
        if target.actor != ANY and vocabulary.rank_of(target.actor) > vocabulary.rank_of(by):
            raise PermissionError(
                f"refused ({by}): may not revoke a rule written for the higher role "
                f"{target.actor!r}")
        if target.decision in (DENY, OWNER_ONLY):
            raise PermissionError(
                f"refused ({by}): may not revoke the restrictive rule "
                f"{request.rule_id!r} ({target.decision})")
        kept = PermissionLedger(ledger.default,
                                tuple(rule for rule in ledger.rules if rule.id != target.id),
                                vocabulary)
        for action in _matched_actions(target.action):
            before = ledger.resolve(by, action, at=at)
            after = kept.resolve(by, action, at=at)
            if PRECEDENCE[after.decision] < PRECEDENCE[before.decision]:
                raise PermissionError(
                    f"refused ({by}): revoking {request.rule_id!r} would widen {by}'s "
                    f"own effective authority for {action!r} "
                    f"({before.decision!r} -> {after.decision!r}); a write may only "
                    "ever narrow")
        return
    proposed = _rule_from_request(ledger, request)
    if (proposed.actor != ANY
            and ledger.vocabulary.rank_of(proposed.actor) > ledger.vocabulary.rank_of(by)):
        raise PermissionError(
            f"refused ({by}): may not write a rule for the higher role {proposed.actor!r}")
    for action in _matched_actions(proposed.action):
        own = ledger.resolve(by, action, amount=request.ceiling, at=at)
        if PRECEDENCE[proposed.decision] < PRECEDENCE[own.decision]:
            raise PermissionError(
                f"refused ({by}): {proposed.decision!r} is wider than {by}'s own "
                f"effective authority ({own.decision!r}, rule {own.rule}) for {action!r}")


def _normalize(ledger, request):
    """Fill a ``tighten``/``revoke`` request's actor, action and bounds from its rule."""
    if request.kind not in ("tighten", "revoke"):
        return request
    base = ledger._by_id().get(request.rule_id)
    if base is None:
        return request
    return replace(
        request, actor=base.actor, action=base.action,
        decision=request.decision or base.decision,
        notify=request.notify or base.notify,
        ceiling=request.ceiling if request.ceiling is not None else base.ceiling)


def _check_authority(ledger, request, *, by, approval, at, approval_store):
    """Compare one mutation with the acting role's authority at the trusted base."""
    if request.kind not in MUTATIONS:
        raise PermissionError(
            f"unknown mutation {request.kind!r}: expected one of {MUTATIONS}")
    _known_actor(by, ledger.vocabulary)
    request = _normalize(ledger, request)
    # Custody levels are read from the ledger's own vocabulary, never a name: the
    # owner holds custody and the chairman is the role ``ask_chairman`` escalates
    # to, so renaming the ladder renames both without moving an authority.
    owner = ledger.vocabulary.owner
    chairman = ledger.vocabulary.ask_level[ASK_CHAIRMAN]

    # Moving a trusted ref is owner-only, whatever the mutation is.
    if request.trusted_ref is not None and by != owner:
        raise PermissionError(
            f"refused ({by}): only the owner may move the trusted ref "
            f"{DEFAULT_PERMISSIONS_REF!r} (to {request.trusted_ref!r})")

    if _raises_ceiling(ledger, request) and by != owner:
        raise PermissionError(
            f"refused ({by}): only the owner may raise a declared ceiling")
    if _touches_owner_only(ledger, request) and by != owner:
        raise PermissionError(
            f"refused ({by}): only the owner may write, revoke or loosen an owner_only rule")

    if by == owner:
        _check_owner_write(ledger, request, approval, at=at, approval_store=approval_store)
        return
    if by == chairman:
        _check_chairman_write(ledger, request, at=at)
        return
    _check_bounded_write(ledger, request, by=by, at=at)


def _same_rule(left, right):
    """Whether two rules are the same audited change (so a re-run is idempotent)."""
    return (rule_content_hash(left) == rule_content_hash(right)
            and left.supersedes == right.supersedes
            and left.supersedes_hash == right.supersedes_hash
            and left.revision == right.revision)


def mutate(ledger, request, *, by, approval=None, approval_store=None, at=None):
    """Apply one audited mutation: ``(new_ledger, status)``.

    ``status`` is ``"applied"`` or ``"idempotent"`` (a re-run of one ``grant`` for
    one ``rule`` is idempotent rather than additive). Every refusal raises
    :class:`PermissionError` and changes nothing.
    """
    at = at or datetime.now(timezone.utc)
    _check_authority(ledger, request, by=by, approval=approval, at=at,
                     approval_store=approval_store)
    if by == ledger.vocabulary.owner and approval is not None and approval_store is not None:
        if not approval_store.spend(approval.token):
            raise PermissionError(
                f"refused (owner): the approval token {approval.token!r} has already "
                "been spent (single-use replay guard)")

    if request.kind == "grant":
        proposed = _rule_from_request(ledger, request)
        existing = ledger._by_id().get(proposed.id)
        if existing is not None:
            if _same_rule(existing, proposed):
                return ledger, "idempotent"
            raise PermissionError(
                f"refused: rule {proposed.id!r} already exists with different content; "
                "a grant is idempotent, not additive")
        return PermissionLedger(ledger.default, ledger.rules + (proposed,),
                                ledger.vocabulary), "applied"

    if request.kind == "revoke":
        kept = tuple(rule for rule in ledger.rules if rule.id != request.rule_id)
        if len(kept) == len(ledger.rules):
            raise PermissionError(f"refused: no rule {request.rule_id!r} to revoke")
        return PermissionLedger(ledger.default, kept, ledger.vocabulary), "applied"

    base = ledger._by_id().get(request.rule_id)
    if base is None:
        raise PermissionError(f"refused: no rule {request.rule_id!r} to tighten")
    if base.supersedes is not None:
        raise PermissionError(
            f"refused: {request.rule_id!r} is a temporary grant; tighten its base rule")
    decision = request.decision or base.decision
    notify = request.notify or base.notify
    if PRECEDENCE[decision] < PRECEDENCE[base.decision]:
        raise PermissionError(
            f"refused: a tighten may not widen {base.id!r} from {base.decision!r} "
            f"to {decision!r}")
    if NOTIFY_RANK[notify] < NOTIFY_RANK[base.notify]:
        raise PermissionError(
            f"refused: a tighten may not lower the visibility of {base.id!r}")
    entry = {"id": base.id, "actor": base.actor, "action": base.action,
             "decision": decision, "notify": notify}
    if base.expires is not None:
        entry["expires"] = base.expires.isoformat()
    if base.ceiling is not None:
        entry["ceiling"] = base.ceiling
    tightened = _rule(entry, f"tighten {base.id}", {})
    tightened = PermissionRule(
        tightened.id, tightened.actor, tightened.action, tightened.decision,
        tightened.notify, expires=tightened.expires, ceiling=tightened.ceiling,
        line=base.line)
    replaced = tuple(tightened if rule.id == base.id else rule for rule in ledger.rules)
    return PermissionLedger(ledger.default, replaced, ledger.vocabulary), "applied"


def render_ledger(ledger, *, note=None):
    """Render a ledger back to TOML, round-tripping through :func:`parse_source`."""
    lines = []
    if note:
        lines.extend(f"# {line}" for line in note.splitlines())
    lines.append(f"schema = {SCHEMA}")
    lines.append(f'default = "{ledger.default}"')
    for rule in ledger.rules:
        lines.append("")
        lines.append("[[rules]]")
        lines.append(f'id = "{rule.id}"')
        lines.append(f'actor = "{rule.actor}"')
        lines.append(f'action = "{rule.action}"')
        lines.append(f'decision = "{rule.decision}"')
        lines.append(f'notify = "{rule.notify}"')
        if rule.expires is not None:
            lines.append(f'expires = "{rule.expires.isoformat()}"')
        if rule.ceiling is not None:
            lines.append(f"ceiling = {rule.ceiling}")
        if rule.supersedes is not None:
            lines.append(f'supersedes = "{rule.supersedes}"')
            lines.append(f'supersedes_hash = "{rule.supersedes_hash}"')
            lines.append(f"revision = {rule.revision}")
    return "\n".join(lines) + "\n"


def apply_mutation_text(text, request, *, by, approval=None, approval_store=None,
                        at=None, note=None, vocabulary=None):
    """Read ``text``, apply one mutation, and return ``(new_text, status)``.

    ``vocabulary`` is the trusted role ladder ``text`` is written in; ``None`` is
    the shipped default. A caller whose ladder is renamed passes it so the text is
    reparsed - and the mutation authorized - under that same rename, never the
    default.
    """
    ledger = parse_source(text, vocabulary=vocabulary)
    new_ledger, status = mutate(ledger, request, by=by, approval=approval,
                                approval_store=approval_store, at=at)
    return render_ledger(new_ledger, note=note), status


@dataclass(frozen=True)
class LiveFence:
    """One live source a ledger is checked against: platform fences or broker lists.

    ``covered`` is the set of declared actions this source is accountable for;
    ``actions`` is the subset it actually permits. A source that is unavailable,
    or a rule outside every source's declared coverage, is refused rather than
    guessed at.
    """
    name: str
    covered: frozenset = frozenset()
    actions: frozenset = frozenset()
    available: bool = True


@dataclass(frozen=True)
class FenceFinding:
    """One drift finding: an over-claim (refused), an under-claim or a miss."""
    kind: str
    rule: str
    action: str
    detail: str

    def render(self):
        return f"{self.kind}\t{self.rule}\t{self.action}\t{self.detail}"


def verify_fences(ledger, *, platform, broker):
    """Compare the declared ledger against the live fences (``--verify-fences``).

    An **over-claim** - a ``go`` rule over an action the live source actually
    blocks - is reported and refused. A workspace that legitimately **tightens**
    narrower than the packaged defaults is reported as an under-claim and passes.
    A source that is unavailable, or a rule outside every source's declared
    coverage, is refused rather than guessed at, so offline fixture validation
    stays separate from an authenticated live check.

    The comparison is read under the **ledger's own** vocabulary: the packaged
    default is resolved as the same one-to-one rename, and a wildcard rule's
    fallback is the lowest role of that ladder (``worker`` in the shipped one) -
    never the shipped default and never a literal ``worker``.
    """
    findings = []
    vocabulary = ledger.vocabulary
    sources = (platform, broker)
    for source in sources:
        if not source.available:
            findings.append(FenceFinding(
                "unavailable", "(source)", "*",
                f"{source.name} is unavailable: refusing rather than guessing"))
    if findings:
        return tuple(findings)

    packaged = packaged_permissions(vocabulary=vocabulary)
    for rule in ledger.rules:
        if rule.supersedes is not None:
            continue
        matched = _matched_actions(rule.action)
        uncovered = [action for action in matched
                     if not any(action in source.covered for source in sources)]
        if uncovered:
            findings.append(FenceFinding(
                "unavailable", rule.id, uncovered[0],
                f"rule {rule.id!r} names {uncovered[0]!r}, outside every live "
                "source's declared coverage: refusing rather than guessing"))
            continue
        if rule.decision == GO:
            for action in matched:
                blocking = [source for source in sources
                            if action in source.covered and action not in source.actions]
                if blocking:
                    findings.append(FenceFinding(
                        "over_claim", rule.id, action,
                        f"rule {rule.id!r} grants {action!r}, which {blocking[0].name} "
                        "actually blocks"))
        for action in matched:
            fallback = vocabulary.roles[0]
            default = packaged.resolve(rule.actor if rule.actor != ANY else fallback, action)
            if (default.decision == GO and rule.decision != GO
                    and rule.decision != OWNER_ONLY):
                findings.append(FenceFinding(
                    "under_claim", rule.id, action,
                    f"rule {rule.id!r} tightens {action!r} below the packaged default "
                    f"({rule.decision})"))
    return tuple(findings)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Read, show and resolve the standing-permission ledger.")
    commands = parser.add_subparsers(dest="command", required=True)
    show = commands.add_parser("show", help="print the ledger's rules")
    show.add_argument("--source", default=DEFAULT_PERMISSIONS_REF)
    show.add_argument("--repo")
    show.add_argument("--path", default=DEFAULT_PERMISSIONS_PATH)
    show.add_argument("--trusted-commit",
                      help="the host/broker-verified commit this read is pinned to")
    show.add_argument("--json", action="store_true")
    check = commands.add_parser("check", help="resolve one (actor, action) pair")
    check.add_argument("--actor", required=True)
    check.add_argument("--action", required=True)
    check.add_argument("--amount", type=int)
    check.add_argument("--source", default=DEFAULT_PERMISSIONS_REF)
    check.add_argument("--repo")
    check.add_argument("--path", default=DEFAULT_PERMISSIONS_PATH)
    check.add_argument("--trusted-commit",
                       help="the host/broker-verified commit this read is pinned to")
    check.add_argument("--json", action="store_true")
    return parser


def main(argv=None) -> int:
    """Entry point: print the ledger or one verdict, exit 0 on ``go``/``show``."""
    args = _parser().parse_args(argv)
    try:
        ledger, commit = load_permissions(args.source, repo=args.repo, path=args.path,
                                          trusted_commit=args.trusted_commit)
    except PermissionError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if args.command == "show":
        if args.json:
            print(json.dumps({"commit": commit, "default": ledger.default,
                              "rules": [_rule_json(rule) for rule in ledger.rules]},
                             sort_keys=True))
        else:
            print(f"default\t{ledger.default}\tcommit={commit or '-'}")
            for rule in ledger.rules:
                print(f"{rule.id}\t{rule.actor}\t{rule.action}\t"
                      f"{rule.decision}\t{rule.notify}\tline={rule.line}")
        return 0
    try:
        decision = ledger.resolve(args.actor, args.action, amount=args.amount)
    except PermissionError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(_decision_json(decision), sort_keys=True))
    else:
        print(decision.render())
    return 0 if decision.outcome != "NO-GO" else 1


def _rule_json(rule):
    return {"id": rule.id, "actor": rule.actor, "action": rule.action,
            "decision": rule.decision, "notify": rule.notify, "line": rule.line,
            "expires": rule.expires.isoformat() if rule.expires else None,
            "ceiling": rule.ceiling, "supersedes": rule.supersedes,
            "supersedes_hash": rule.supersedes_hash, "revision": rule.revision}


def _decision_json(decision):
    return {"actor": decision.actor, "action": decision.action,
            "decision": decision.decision, "notify": decision.notify,
            "rule": decision.rule, "line": decision.line, "outcome": decision.outcome,
            "flag": decision.is_flag, "reason": decision.reason}


if __name__ == "__main__":
    exits.run(main)
