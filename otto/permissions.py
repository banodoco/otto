"""The standing-permission ledger: one declared, resolvable home for authority.

A workspace declares, once, **what each role may do without asking**. The ledger
lives at ``.otto/permissions.toml`` and is read only from a trusted source (a
supplied trusted checkout root, or a trusted git ref such as ``origin/main``) -
never from the dirty working tree a session is editing, which could widen its
own authority mid-run. It is the second instance of the pattern
:mod:`otto.policies` already proves for branch policy: an input that cannot be
trusted is refused, never defaulted.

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
import json
import re
import subprocess
import sys
import tomllib

from .core.documents import matches as _matches


DEFAULT_PERMISSIONS_PATH = ".otto/permissions.toml"
DEFAULT_PERMISSIONS_REF = "origin/main"
PERMISSIONS_KEY = "permissions"

SCHEMA = 1

GO = "go"
ASK_LEAD = "ask_lead"
ASK_CHAIRMAN = "ask_chairman"
OWNER_ONLY = "owner_only"
DENY = "deny"
DECISIONS = (GO, ASK_LEAD, ASK_CHAIRMAN, OWNER_ONLY, DENY)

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
_RULE_FIELDS = {"id", "actor", "action", "decision", "notify",
                "expires", "ceiling", "supersedes"}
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
    """
    id: str
    actor: str
    action: str
    decision: str
    notify: str
    expires: datetime | None = None
    ceiling: int | None = None
    supersedes: str | None = None
    line: int = 0

    def actor_matches(self, actor: str) -> bool:
        return self.actor == ANY or self.actor == actor

    def action_matches(self, action: str) -> bool:
        return _matches(PurePosixPath(action), self.action)

    def live(self, at: datetime) -> bool:
        return self.expires is None or at < self.expires


@dataclass(frozen=True)
class PermissionLedger:
    """A whole declaration: the fallback ``default`` and the declared rules."""
    default: str
    rules: tuple[PermissionRule, ...]

    def _live(self, at):
        return tuple(rule for rule in self.rules if rule.live(at))

    def superseded(self, at) -> frozenset:
        """The rule ids a live temporary grant names (the ledger's whole scope)."""
        return frozenset(rule.supersedes for rule in self._live(at)
                         if rule.supersedes is not None)

    def _covers(self, rule, actor, action, amount):
        """A rule covers an act only where its own actor, action and ceiling do."""
        if not rule.actor_matches(actor) or not rule.action_matches(action):
            return False
        return not (rule.ceiling is not None and amount is not None
                    and amount > rule.ceiling)

    def _hidden_for(self, actor, action, amount, at) -> frozenset:
        """The base rule ids hidden *for this act* by a live grant that covers it.

        A temporary grant supersedes the rule it names only within its own
        scope: a grant for one actor, action or amount must never hide the base
        rule from an act the grant itself does not cover.
        """
        return frozenset(
            rule.supersedes for rule in self._live(at)
            if rule.supersedes is not None
            and self._covers(rule, actor, action, amount))

    def matching(self, actor, action, *, amount=None, at=None):
        """Every live rule that matches ``(actor, action)``, in declaration order."""
        at = at or datetime.now(timezone.utc)
        hidden = self._hidden_for(actor, action, amount, at)
        found = []
        for index, rule in enumerate(self.rules):
            if rule.id in hidden or not rule.live(at):
                continue
            if not self._covers(rule, actor, action, amount):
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

    # A ``supersedes`` names exactly one rule, and never a ``deny`` or an
    # ``owner_only``: expiry must always restore the base rule unchanged.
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
    return PermissionRule(rule_id, actor, action, decision, notify,
                          expires=expires, ceiling=ceiling, supersedes=supersedes,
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


def _committed_blob(root, commit, path):
    """The ledger's committed bytes at ``commit``, never the editable working tree.

    The path is resolved relative to the *workspace root*, so a workspace that is
    a subdirectory of its git repository (for example ``dev/``) reads
    ``dev/.otto/permissions.toml`` rather than the repository root's file, which
    may not exist.
    """
    prefix = _git(root, "rev-parse", "--show-prefix").strip()
    git_path = f"{prefix}{path}" if prefix else path
    try:
        return _git(root, "show", f"{commit}:{git_path}")
    except PermissionError as exc:
        if "does not exist in" in str(exc) or "exists on disk, but not in" in str(exc):
            raise PermissionError(
                f"trusted permission ledger is missing at {commit}:{git_path}") from exc
        raise


def read_source_permissions(source, *, repo=None, path=DEFAULT_PERMISSIONS_PATH):
    """Return ``(text, commit)`` read from a trusted root or git ref.

    ``source`` is a trusted checkout root (an existing directory, read at its
    committed ``HEAD``) or a git ref such as ``origin/main`` (read relative to
    ``repo``). Either way the ledger is read from **committed bytes at one
    resolved commit identity** - never the editable working tree, and never a ref
    name a later move could change: the ref is resolved to its commit first, then
    that commit's bytes are read. A session that edits the ledger, or moves the
    local ref its checkout calls ``origin/main``, therefore resolves the
    committed answer and cannot widen its own authority.
    """
    path = permissions_path(path)
    root = _as_root(source)
    if root is not None:
        commit = _git(root, "rev-parse", "HEAD").strip()
        return _committed_blob(root, commit, path), commit
    ref = str(source)
    base = _as_root(repo) if repo is not None else Path.cwd()
    if base is None:
        raise PermissionError(
            f"cannot read trusted ref {ref!r}: repository root {repo!r} is not a directory")
    commit = _git(base, "rev-parse", f"{ref}^{{commit}}").strip()
    return _committed_blob(base, commit, path), commit


def parse_source(text) -> PermissionLedger:
    """Parse ledger text read from a trusted source."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise PermissionError(f"trusted permission ledger is not valid TOML: {exc}") from exc
    return parse_permissions(data, source_text=text)


def load_permissions(source, *, repo=None, path=DEFAULT_PERMISSIONS_PATH):
    """Parse the ledger read from the trusted root or ref."""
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
            "ceiling": rule.ceiling, "supersedes": rule.supersedes}


def _decision_json(decision):
    return {"actor": decision.actor, "action": decision.action,
            "decision": decision.decision, "notify": decision.notify,
            "rule": decision.rule, "line": decision.line, "outcome": decision.outcome,
            "flag": decision.is_flag, "reason": decision.reason}


if __name__ == "__main__":
    sys.exit(main())
