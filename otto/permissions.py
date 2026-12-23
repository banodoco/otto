"""The standing-permission ledger: one declared, resolvable home for authority.

A workspace declares, once, **what each role may do without asking**. The ledger
lives at ``.otto/permissions.toml`` and is read only from a trusted source - a
git checkout resolved to **one immutable commit** (``origin/main`` when the
checkout has it, else its ``HEAD``) or an explicit git ref such as
``origin/main`` - never from the dirty working tree a session is editing, which
could widen its own authority mid-run. Both paths read the committed blob with
``git show <commit>:<path>``, so the bytes and the reported commit always agree.
It is the second instance of the pattern :mod:`otto.policies` already proves for
branch policy: an input that cannot be trusted is refused, never defaulted.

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

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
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

#: The nested pyramid, lowest first: ``worker < orchestrator < lead < chairman <
#: owner``. The rank decides self-resolution - an ``ask_*`` addressed to the
#: actor's own level or below is not an escalation.
ROLES = ("worker", "orchestrator", "lead", "chairman", "owner")
RANK = {role: index for index, role in enumerate(ROLES)}
ANY = "*"

#: The level each ``ask_*`` decision addresses.
ASK_LEVEL = {ASK_LEAD: "lead", ASK_CHAIRMAN: "chairman"}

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
    """A whole declaration: the fallback ``default`` and the declared rules."""
    default: str
    rules: tuple[PermissionRule, ...]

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
        actor = _known_actor(actor)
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
        if decision == OWNER_ONLY:
            if actor == "owner":
                decision, notify = GO, SILENT
                reason = "owner_only gate, resolved for the owner"
            else:
                notify = SILENT
        elif decision in ASK_LEVEL and RANK[actor] >= RANK[ASK_LEVEL[decision]]:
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
    if decision in ASK_LEVEL:
        return "ESCALATE"
    return "ACT+FLAG" if notify == DAILY_FLAG else "GO"


def _known_actor(actor):
    if actor not in RANK:
        raise PermissionError(
            f"actor {actor!r} is outside the declared role vocabulary {ROLES}")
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


def parse_permissions(data, *, source_text=None) -> PermissionLedger:
    """Read a declaration table, refusing anything unknown or malformed."""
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
        rule = _rule(entry, f"rules[{index}]", lines)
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
    return PermissionLedger(default, tuple(rules))


def _rule(entry, label, lines):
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
    if actor != ANY and actor not in RANK:
        raise PermissionError(
            f"{label}.actor must be a role in {ROLES} or {ANY!r}: {actor!r}")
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


def _trusted_ref(root, blob):
    """The protected default branch this checkout trusts, else its ``HEAD``.

    ``origin/main`` is preferred only when its tree **actually carries** the
    declared ``blob``. A workspace that enrols a ledger in the change under test
    has not landed it on ``origin/main`` yet, so preferring the branch blindly
    would refuse every such change as a missing ledger; the checkout's own
    ``HEAD`` - the commit the author is on - is the trusted source in that case.
    The working tree is still never consulted: either way the blob is read with
    ``git show <commit>:<blob>``.

    Returns ``None`` when the work tree carries **no commit at all** - a freshly
    ``git init``-ed checkout with an unborn ``HEAD`` - so the caller reads the
    declared file directly: there is no committed source to protect and no dirty
    tree a session could widen from.
    """
    for candidate in (DEFAULT_PERMISSIONS_REF, "HEAD"):
        try:
            commit = _git(root, "rev-parse", "--verify", "--quiet",
                          f"{candidate}^{{commit}}").strip()
        except PermissionError:
            continue
        try:
            _git(root, "cat-file", "-e", f"{commit}:{blob}")
        except PermissionError:
            continue
        return candidate
    # Neither ref carries the blob. Distinguish the two cases the caller must
    # treat differently: a ``HEAD`` that resolves is still the trusted commit to
    # refuse *against* (an enrolment not yet committed), while a work tree with
    # no commit has nothing to refuse against.
    try:
        _git(root, "rev-parse", "--verify", "--quiet", "HEAD^{commit}")
    except PermissionError:
        return None
    return "HEAD"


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


def read_source_permissions(source, *, repo=None, path=DEFAULT_PERMISSIONS_PATH):
    """Return ``(text, commit)`` read from a trusted checkout or git ref.

    ``source`` is a trusted checkout root (read from its protected default
    branch, ``origin/main`` when present, else its ``HEAD``) or a git ref such as
    ``origin/main`` (read relative to ``repo``). Either way the commit is
    resolved **once** and the blob read at that immutable commit with ``git
    show``: the working tree is never consulted, so a session that edits the
    ledger - or moves the local ref its checkout calls ``origin/main`` - still
    resolves the committed answer, and a caller can pin the returned commit.
    """
    path = permissions_path(path)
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
        ref = _trusted_ref(root, blob)
        if ref is None:
            # The work tree has no commit at all (``git init`` and nothing
            # else), so there is no protected branch and no committed blob to
            # refuse against; the declared file is read directly, exactly as for
            # an installed workspace, and a missing one is still refused.
            return _read_local(root, path), ""
        commit = _git(root, "rev-parse", f"{ref}^{{commit}}").strip()
        return _show_blob(root, commit, blob, where=f"{ref}:{blob}"), commit
    ref = str(source)
    base = _as_root(repo) if repo is not None else Path.cwd()
    if base is None:
        raise PermissionError(
            f"cannot read trusted ref {ref!r}: repository root {repo!r} is not a directory")
    _, prefix = _checkout(base)
    commit = _git(base, "rev-parse", f"{ref}^{{commit}}").strip()
    blob = f"{prefix}{path}"
    return _show_blob(base, commit, blob, where=f"{ref}:{blob}"), commit


def git_commit_time(root, commit) -> datetime:
    """The committer instant of ``commit`` (trusted UTC).

    Expiry is revalidated against this rather than the wall clock of the session
    under test: pass ``at=git_commit_time(...)`` to :meth:`PermissionLedger.resolve`.
    """
    return _timestamp(_git(Path(root), "show", "-s", "--format=%cI", commit).strip(),
                      "commit time")


def parse_source(text) -> PermissionLedger:
    """Parse ledger text read from a trusted source."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise PermissionError(f"trusted permission ledger is not valid TOML: {exc}") from exc
    return parse_permissions(data, source_text=text)


def load_permissions(source, *, repo=None, path=DEFAULT_PERMISSIONS_PATH):
    """Parse the ledger read from the trusted checkout or ref."""
    text, ledger_commit = read_source_permissions(source, repo=repo, path=path)
    return parse_source(text), ledger_commit


def load_workspace_permissions(root, *, declaration=None, ref=None):
    """Resolve a workspace's ledger: packaged defaults, or its enrolled file.

    ``declaration`` is the parsed workspace declaration (a mapping with an
    optional top-level ``permissions`` key). An **unenrolled** workspace - one
    with no such key - resolves the packaged defaults. An **enrolled** workspace
    whose declared ledger is missing, malformed or unreadable is refused.
    """
    root = Path(root)
    if declaration is None:
        declaration = _read_declaration(root)
    enrolled = declaration_source(declaration)
    if enrolled is None:
        return packaged_permissions(), None
    if ref is not None:
        return load_permissions(ref, repo=root, path=enrolled)
    text, commit = read_source_permissions(root, path=enrolled)
    return parse_source(text), commit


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
    for role in ROLES:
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


def packaged_permissions() -> PermissionLedger:
    """The shipped defaults: the nested pyramid, parsed from the packaged text."""
    return parse_source(PACKAGED_PERMISSIONS_TOML)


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

    for role in ROLES:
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
    side's own resolver - ``otto.correspondence.resolve_declared_line``, bound by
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


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Read, show and resolve the standing-permission ledger.")
    commands = parser.add_subparsers(dest="command", required=True)
    show = commands.add_parser("show", help="print the ledger's rules")
    show.add_argument("--source", default=DEFAULT_PERMISSIONS_REF)
    show.add_argument("--repo")
    show.add_argument("--path", default=DEFAULT_PERMISSIONS_PATH)
    show.add_argument("--json", action="store_true")
    check = commands.add_parser("check", help="resolve one (actor, action) pair")
    check.add_argument("--actor", required=True)
    check.add_argument("--action", required=True)
    check.add_argument("--amount", type=int)
    check.add_argument("--source", default=DEFAULT_PERMISSIONS_REF)
    check.add_argument("--repo")
    check.add_argument("--path", default=DEFAULT_PERMISSIONS_PATH)
    check.add_argument("--json", action="store_true")
    return parser


def main(argv=None) -> int:
    """Entry point: print the ledger or one verdict, exit 0 on ``go``/``show``."""
    args = _parser().parse_args(argv)
    try:
        ledger, commit = load_permissions(args.source, repo=args.repo, path=args.path)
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
