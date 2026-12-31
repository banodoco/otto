"""``otto.runtime.brief`` — the canonical, workspace-agnostic role-launch brief.

One deterministic renderer, :func:`render_brief`, produces every worker,
reviewer and orchestrator launch prompt from four ordered layers:

1. **Static role & posture** — rendered first so the longest, most stable prefix
   sits at the top of the prompt (maximum prefix-cache hit). The role and
   posture prose is caller-supplied; a fixed **customization cascade** of
   override files is appended after it, each tagged with its source path.
2. **Scope by reference** — zero prose bloat: the exact card row (worker mode)
   or the lane's project list and focus (orchestrator mode) plus *paths* to
   ``plan.md`` / ``inputs.md`` / ``tasks.md`` / the lane brief. Never pastes a
   document. Worker mode **fails closed** on unmet dependencies, held cards and
   dirty worktrees.
3. **Live runtime envelope** — worktree, branch, ``base_sha``, the standing
   grant, the latest Lead ``RULING`` board comments, and the caller's own
   command spellings.
4. **Proof & stop contract** — the exact test command, the exact PR branch
   policy and base, the board-posting target, and the absolute safety
   boundaries.

**Lead Launch Rubric (layer 2 addition).** A ``lead`` brief also renders
:func:`render_lead_rubric` from one release page the caller read
(:class:`ReleasePage`): the recommended machine class, the release's linked
lanes and the mode each one runs in (``programmatic-dispatcher`` /
``direct-worktree`` / ``frozen/read-only``), its recorded holds and conditions,
the canonical overall brief path, and the durable central-scheduler command its
3h check-in must live on. Every value is derived from the record; the only
spelling that is not the caller's is the scheduler command in
``DEFAULT_COMMANDS["schedule_add"]``, overridable like every other command.

The module is workspace-neutral: it names no repository, workspace, board or
operator path, and reads nothing beyond the observations the caller supplies.
Core owns the mechanism; a workspace owns its role prose, its postures, its
boards and its command spellings. Standard library only (Python 3.11+).
"""

from __future__ import annotations

import hashlib
import re
import shlex
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any

from . import routing as _routing

from ..core.task_text import _task_cell
from . import context as _context
from .context import (
    ExecutionContext,
    HostDisk,
    authors_card,
    canonical_role,
    carries_release_rubric,
    escalation_role,
    fallback_role_prose,
    lane_orientation_for,
    lane_scope_for,
    match_predicate,
    parse_when_predicate,
    read_only_role,
    release_row_label,
    resolve_check_in_policy,
)

from ..task_events import (DEFAULT_REMOTE, REF_PREFIX, TaskEventUnavailableError, TaskState,
                           is_complete, live_task_states, overlay_brief_rows, releases,
                           workspace_remote)

__all__ = [
    "SCHEMA_VERSION",
    "LAYERS",
    "LAYER_TITLES",
    "load_model_routes",
    "DEFAULT_ROUTE_BY_ROLE",
    "DEFAULT_TEST_CMD",
    "DEFAULT_BRANCH_POLICY",
    "BRANCH_POLICIES",
    "PROJECT_BRANCH_TEMPLATE",
    "LANE_ROLES",
    "COORDINATING_ROLES",
    "SAFETY_BOUNDARIES",
    "TOOL_RULES",
    "render_tool_rules",
    "FALLBACK_ROLES",
    "DEFAULT_COMMANDS",
    "LEAD_MACHINE_CLASS",
    "LEAD_MACHINE_TYPE",
    "LEAD_MACHINE_RUNNING_COST",
    "LEAD_MACHINE_STOPPED_COST",
    "LEAD_MACHINE_WAKE",
    "LANE_RUN_MODES",
    "CONDITION_SECTIONS",
    "SCHEDULE_DURABILITY_NOTE",
    "LaneRef",
    "ReleaseLane",
    "ReleasePage",
    "LeadRubric",
    "classify_lane_run_mode",
    "parse_release_lane_refs",
    "parse_release_conditions",
    "build_lead_rubric",
    "render_lead_rubric",
    "brief_sha256",
    "resolve_model",
    "parse_tasks_table",
    "dep_ids",
    "cross_dep_ids",
    "is_ancestor",
    "cross_dep_status",
    "parse_branch_policy",
    "resolve_pr_base",
    "render_inbox",
    "parse_board_header",
    "render_brief",
    "UNKNOWN_STATE",
    "Recipient",
    "render_directory",
    "dedupe_held_check_ins",
    "render_held_check_ins",
    "BRIEF_ROLES",
    "ExecutionContext",
    "canonical_role",
    "match_predicate",
    "parse_when_predicate",
    "resolve_check_in_policy",
]

SCHEMA_VERSION = "brief/1"

#: The four layers, in render order. ``render_brief`` returns them under
#: ``layers`` with exactly these keys, and the rendered brief emits them in
#: this order.
LAYERS: tuple[str, ...] = ("role_posture", "scope", "envelope", "contract")

#: The ``# …`` heading rendered for each layer.
LAYER_TITLES: dict[str, str] = {
    "role_posture": "Role & posture (layer 1)",
    "scope": "Scope by reference (layer 2)",
    "envelope": "Live runtime envelope (layer 3)",
    "contract": "Proof & stop contract (layer 4)",
}

#: The two mappings Core derives from the declared role ladder
#: (:mod:`otto.runtime.context`): ``DEFAULT_ROUTE_BY_ROLE`` (structural role →
#: route-name default; the concrete model id for each route lives in a
#: workspace's ``model-routing.yaml``, never in Core) and ``FALLBACK_ROLES``
#: (the declared prose a bare launch renders). Both resolve through
#: :func:`__getattr__` on first access, so importing this module reads no pack
#: (RS3 finding 5).
_DERIVED_LADDER = frozenset({"DEFAULT_ROUTE_BY_ROLE", "FALLBACK_ROLES"})


def _derived_ladder(name: str) -> Mapping[str, str]:
    """One mapping this module derives from the declared role ladder."""
    ladder = _context.ROLE_LADDER
    if name == "DEFAULT_ROUTE_BY_ROLE":
        return MappingProxyType({role: entry.route for role, entry in ladder.items()
                                 if entry.route})
    if name == "FALLBACK_ROLES":
        return MappingProxyType({role: entry.prose for role, entry in ladder.items()
                                 if entry.prose})
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


#: The turn-1 inbox renderers this module reaches through the engine's declared
#: seam (:mod:`otto.views`). §2 forbids a pack importing a *sibling* pack, and
#: this module is the ``runtime`` pack, so the ``boards`` pack hands the pair
#: over at import and ``otto.bootstrap.composition`` imports it.
_INBOX_EXPORTS = frozenset({"inbox_view", "render_inbox"})


def _inbox_renderers():
    """The declared ``(inbox_view, render_inbox)`` pair, composed on first use."""
    from ..views import inbox_renderers
    return inbox_renderers()


def __getattr__(name: str) -> Any:
    """Resolve a declared-ladder name on first access, never at import."""
    if name in _DERIVED_LADDER:
        value = _derived_ladder(name)
        globals()[name] = value
        return value
    if name in _INBOX_EXPORTS:
        view, render = _inbox_renderers()
        return view if name == "inbox_view" else render
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


#: The inferred focused-test command for an otto-style workspace. A focused
#: file pattern, never a whole-suite ``unittest discover -s tests`` run.
DEFAULT_TEST_CMD = "python3 -m unittest discover -s tests -p 'test_<area>.py'"

#: Task PRs branch from and target ``project/<slug>`` unless a project opts out.
DEFAULT_BRANCH_POLICY = "project-branch"

#: The branch policies a ``plan.md``, a lane config or a caller may declare.
BRANCH_POLICIES: tuple[str, ...] = ("project-branch", "direct-to-main")

#: The literal per-project base rendered for a multi-project orchestrator lane.
PROJECT_BRANCH_TEMPLATE = "project/<project-slug>"

#: Non-negotiable boundaries rendered into every brief.
SAFETY_BOUNDARIES: tuple[str, ...] = (
    "Offline code, tests, local proof and pull requests ONLY.",
    "Zero paid cloud trials.",
    "Zero tags, packages, releases or consumer pins (no publication of any kind).",
    "Work happens inside your isolated worktree only; never edit outside it.",
)

#: The five operating rules rendered into the contract layer of **every** role's
#: brief, so no role has to guess a command and none may quietly work around a
#: broken one. These are rules, not a list of tools. Two tokens are filled by
#: :func:`render_tool_rules` from declared data, never from a literal:
#: ``<board_read>`` (the board-read rule's command, from the same command table
#: the envelope layer renders) and ``<escalation>`` (the declared escalation
#: recipient). Everything else is the shipped spelling;
#: :data:`DEFAULT_COMMANDS` remains the caller-overridable operator surface.
TOOL_RULES: tuple[str, ...] = (
    "**Board reading:** <board_read> — never a raw `gh api …?per_page=10` read.",
    "**Board posting and activity:** one structured `STATUS` comment "
    "per message, and every `STATUS` carries `activity: active|waiting|idle` — "
    "declare `idle` when no actionable work remains, so the host can drain and "
    "stop cleanly; declare `waiting` only with a verifiable dependency and its "
    "expiry; never claim progress you cannot evidence, and never fake it over "
    "missing telemetry. A redemption posts its machine-readable "
    "`<!-- otto:claim:<id> -->` record, not a `CLAIM`/`STATUS` comment.",
    "**Role lifecycle:** `otto launch`; `otto claim --appointment <id>`; "
    "`otto ready` for zero-token actionability.",
    "**Durable check-ins:** on a live Linux/EC2 host, `otto schedule "
    "{add,list,doctor}` (`systemd --user`, deliberately `Persistent=false`: a "
    "stopped host never replays a missed timer); for a stopped EC2 host, the "
    "central `relay-cli schedule add`.",
    "**Fail fast on a tooling, auth or quota fault:** emit one structured "
    "`TOOL-FAULT` escalation upward<escalation> naming the exact failing "
    "command, its exit code and the smallest source fix — never silently "
    "downgrade to an unauthenticated anonymous REST call, and never guess over "
    "missing telemetry; `UNKNOWN` stays `UNKNOWN`.",
)

#: The caller's own command spellings, rendered verbatim into layer 3. A
#: workspace overrides these with its own. The shipped defaults are not
#: tool-neutral: ``schedule_add`` still names ``relay-cli`` (its retirement is
#: owned by P4-7/P4-7a).
DEFAULT_COMMANDS: dict[str, str] = {
    "board_read": "otto board read {ref} --run <run> --to <role> --tail 15",
    "board_post": (
        "otto board post --repo <owner/repo> --issue <N> --run <run-id> "
        "--actor {from_role} --actor-session <session> --message-file <path>"
    ),
    "outstanding": (
        "otto board outstanding {ref} --to <role> --run <run-id>"
    ),
    "rollup": "otto progress --group-by lane",
    "digest": "otto pulse",
    "schedule_add": (
        # Two spellings for the same check-in: the central relay scheduler, and
        # the host's own OS-backed timer on Linux / AWS EC2 (`otto schedule`).
        "relay-cli schedule add --name {name} --type interval --schedule {cadence} "
        '--action shell --command "relay-cli lead-digest --workspace {workspace} '
        '--hours 3 --sync" --notify-on always'
        "\n"
        "otto schedule add --name {name} --interval {cadence} --command "
        '"otto pulse"'
    ),
}


#: The shipped board-read rule: the long form with its relay alternative. A
#: workspace that overrides ``commands["board_read"]`` replaces both.
_DEFAULT_BOARD_READ_RULE = (
    "`otto board read --repo <owner/repo> --issue <N> --run <run> --to <role> --tail <K>` "
    "(or `relay-cli board read <owner/repo#N> --tail <K>`)"
)


def render_tool_rules(*, commands: Mapping[str, str] | None = None,
                      board_ref: str | None = None) -> tuple[str, ...]:
    """:data:`TOOL_RULES` with its tokens filled from declared data.

    The board-read rule shows ``commands["board_read"]`` when the caller
    overrides it (the same spelling the envelope layer renders), else the
    shipped rule. The escalation recipient is the role the declared role
    briefs mark ``escalation`` (:func:`otto.runtime.context.escalation_role`);
    a vocabulary that marks none renders the rule without a recipient.
    """
    override = (commands or {}).get("board_read")
    board_read = (f"`{override.format(ref=board_ref or '<ref>')}`" if override
                  else _DEFAULT_BOARD_READ_RULE)
    target = escalation_role()
    escalation = f" (`to: {target}`)" if target else ""
    return tuple(rule.replace("<board_read>", board_read).replace("<escalation>", escalation)
                 for rule in TOOL_RULES)


# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #
def brief_sha256(brief: str) -> str:
    """The lowercase hex SHA-256 of a rendered brief (encoded UTF-8).

    The brief is a pure function of the caller's inputs, so this is stable
    across processes and is the identity a reviewer pins.
    """
    return hashlib.sha256(str(brief).encode("utf-8")).hexdigest()


def load_model_routes(*, routing=None, path=None, workspace=None, env=None) -> dict[str, str]:
    """``{route: model}`` read from ``model-routing.yaml`` — never a literal table.

    Every route the file defines appears here, so adding, editing or deleting a
    route changes this mapping with no code change.
    """
    table = _routing.resolve_routing(routing=routing, path=path, workspace=workspace, env=env)
    return {name: entry["model"] for name, entry in table["routes"].items()}


def resolve_model(route: str | None, *, role: str | None = None, model: str | None = None,
                  routing=None, routing_path=None, workspace=None, env=None) -> str:
    """The exact model id for ``route``, read from the workspace's ``model-routing.yaml``.

    An explicit ``model`` wins: it resolves through the file's aliases/routes
    when it names one, and is otherwise taken as the concrete model id. Fails
    closed — an unknown route raises ``ValueError``, and no routing file at all
    raises ``FileNotFoundError``; nothing is silently substituted. ``role`` is
    the declared brief role when the caller names one, and the ladder's
    ``default_role`` otherwise (resolved here, not at import).
    """
    if role is None:
        role = _context.DEFAULT_BRIEF_ROLE
    return _routing.resolve_model(route, role=role, model=model, routing=routing,
                                  path=routing_path, workspace=workspace, env=env)


def _read_text(path) -> str | None:
    """Read UTF-8 text, or ``None`` for an absent/unreadable/non-text path."""
    if not path:
        return None
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _repo_from_ref(ref: str | None) -> str | None:
    """``owner/repo#174`` → ``owner/repo`` (the caller supplies the ref)."""
    if not ref:
        return None
    match = re.match(r"^([\w.-]+/[\w.-]+)", str(ref).strip())
    return match.group(1) if match else None


def _git_head(repo_dir) -> str | None:
    """``git -C <repo_dir> rev-parse HEAD``, or ``None`` on any failure."""
    if not repo_dir:
        return None
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_dir), "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    sha = proc.stdout.strip()
    return sha or None


def worktree_dirty(worktree) -> bool:
    """True when ``git -C <worktree> status --porcelain`` reports any change.

    A git failure reports ``False``: the caller decides what an unanswerable
    question means, and the brief's guard only refuses on a *proven* dirty tree.
    """
    if not worktree:
        return False
    try:
        proc = subprocess.run(
            ["git", "-C", str(worktree), "status", "--porcelain"],
            capture_output=True, text=True, timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    if proc.returncode != 0:
        return False
    return bool(proc.stdout.strip())


# --------------------------------------------------------------------------- #
# branch policy → PR base (task PRs never silently target `main`)
# --------------------------------------------------------------------------- #
#: ``**Branch policy:** direct-to-main`` — backticks around the value are allowed.
_BRANCH_POLICY = re.compile(
    r"\*\*\s*branch\s+policy\s*:?\s*\*\*\s*:?\s*`?\s*(project-branch|direct-to-main)\s*`?",
    re.IGNORECASE,
)


def _normalize_policy(value: str | None) -> str | None:
    """A declared policy, lower-cased and validated, or ``None``."""
    policy = (value or "").strip().lower().replace("_", "-")
    return policy if policy in BRANCH_POLICIES else None


def parse_branch_policy(text: str | None) -> str | None:
    """The ``**Branch policy:** <policy>`` declaration in a plan, or ``None``.

    Absent declaration ⇒ the caller falls back to :data:`DEFAULT_BRANCH_POLICY`
    (``project-branch``); ``direct-to-main`` is always an explicit opt-in.
    """
    if not text:
        return None
    match = _BRANCH_POLICY.search(text)
    return match.group(1).lower() if match else None


def resolve_pr_base(*, branch_policy=None, pr_base=None, project=None,
                    plan_text=None, lane=None) -> tuple[str | None, str | None]:
    """Resolve one brief's ``(branch_policy, pr_base)``.

    Precedence: an explicit ``pr_base`` wins (``pr_base="main"`` itself implies
    ``direct-to-main``). :data:`PROJECT_BRANCH_TEMPLATE` is the *default*
    spelling of ``project-branch``, not an override, so a declared
    ``direct-to-main`` policy still resolves to ``main``. Otherwise the declared
    ``branch_policy`` — the argument, else the plan text — decides, defaulting
    to ``project-branch``. A single ``project`` renders its own integration
    branch ``project/<project>``; an orchestrator ``lane`` renders the literal
    template so every project in the lane is covered. With neither there is no
    project branch to target, so ``pr_base`` is ``None`` and the contract keeps
    the bare ``gh pr create`` — ``main`` is never claimed silently.
    """
    declared = _normalize_policy(branch_policy) or parse_branch_policy(plan_text)
    explicit = (pr_base or "").strip()
    if explicit == PROJECT_BRANCH_TEMPLATE:
        explicit = ""
    if explicit:
        policy = declared or ("direct-to-main" if explicit == "main"
                              else DEFAULT_BRANCH_POLICY)
        return policy, explicit
    if declared == "direct-to-main":
        return "direct-to-main", "main"
    if project:
        return declared or DEFAULT_BRANCH_POLICY, f"project/{project}"
    if lane:
        return declared or DEFAULT_BRANCH_POLICY, PROJECT_BRANCH_TEMPLATE
    return declared, None


# --------------------------------------------------------------------------- #
# tasks.md parsing + worker scope
# --------------------------------------------------------------------------- #
_SEPARATOR = re.compile(r"^[\s:\-|]+$")


def parse_tasks_table(text: str) -> dict[str, dict]:
    """Parse the ``| Task | Route | Depends on | Scope | Proof | Progress |`` table.

    Returns ``{task_id: {id, description, route, deps, raw_status, scope, proof,
    done}}``. Header, separator and malformed rows are skipped silently.

    The leading task id is read with :func:`otto.core.task_text._task_cell`, so
    a bolded or code-spanned id (``| **P4-5a** desc |``, ``| `P4-5a` desc |``,
    ``| **P4-5a desc** |``) parses exactly as it does everywhere else; an
    unclosed or malformed marker yields ``None`` and the row is skipped.
    """
    rows: dict[str, dict] = {}
    for line in (text or "").splitlines():
        stripped = line.strip()
        if not stripped.startswith("|") or _SEPARATOR.match(stripped):
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if len(cells) < 2:
            continue
        task_id, description = _task_cell(cells[0])
        if task_id is None:
            continue
        if task_id.lower() == "task" or cells[1].lower() == "route":
            continue
        status_cell = cells[5] if len(cells) > 5 else ""
        rows[task_id] = {
            "id": task_id,
            "description": description,
            "route": cells[1] if len(cells) > 1 else "",
            "deps": cells[2] if len(cells) > 2 else "",
            "scope": cells[3] if len(cells) > 3 else "",
            "proof": cells[4] if len(cells) > 4 else "",
            "raw_status": status_cell,
            "done": is_complete(status_cell.lower()),
        }
    return rows


def dep_ids(raw: str) -> list[str]:
    """The individual dependency ids in a ``Depends on`` cell (order kept)."""
    return [d.strip() for d in re.split(r"[,\s]+", raw or "")
            if d.strip() and d.strip() != "—"]


#: A cross-project dependency written in ``Depends on``: ``<project>:<card>``.
_CROSS_DEP_RE = re.compile(r"^([A-Za-z0-9][\w.\-]*):([A-Za-z0-9][\w.\-]*)$")
#: ``commit:<sha>`` in a producer ``tasks.md``, or a bare 7–40 hex SHA on its row.
_COMMIT_REF_RE = re.compile(r"commit:([0-9a-f]{7,40})", re.IGNORECASE)
_BARE_SHA_RE = re.compile(r"\b([0-9a-f]{7,40})\b", re.IGNORECASE)


def cross_dep_ids(raw: str) -> list[tuple[str, str]]:
    """The ``<project>:<card>`` dependencies in a ``Depends on`` cell."""
    deps: list[tuple[str, str]] = []
    for token in dep_ids(raw):
        match = _CROSS_DEP_RE.match(token)
        if match:
            deps.append((match.group(1), match.group(2)))
    return deps


def _card_commit(text: str, card: str) -> str | None:
    """The ``commit:<sha>`` (else a bare SHA) on the producer's ``card`` row."""
    row_re = re.compile(rf"(?<![\w-]){re.escape(card)}(?![\w-])")
    for line in (text or "").splitlines():
        if not row_re.search(line):
            continue
        match = _COMMIT_REF_RE.search(line) or _BARE_SHA_RE.search(line)
        if match:
            return match.group(1)
    match = _COMMIT_REF_RE.search(text or "")
    return match.group(1) if match else None


def is_ancestor(repo_dir, sha: str | None, base: str | None) -> bool | None:
    """``git -C <repo_dir> merge-base --is-ancestor <sha> <base>``.

    ``True``/``False`` from git; ``None`` when the question cannot be asked —
    no repo, no SHA, no base, or git rejected the object.
    """
    if not repo_dir or not sha or not base:
        return None
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_dir), "merge-base", "--is-ancestor", str(sha), str(base)],
            capture_output=True, text=True, timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode == 0:
        return True
    if proc.returncode == 1:
        return False
    return None


def cross_dep_status(
    producer_tasks_text: str | None,
    card: str,
    *,
    repo_dir=None,
    integration_base: str | None = None,
    cross_dep_commits: Mapping[str, str] | None = None,
    producer: str | None = None,
    event_states: Mapping[str, TaskState] | None = None,
) -> str:
    """``"missing"`` | ``"open"`` | ``"off-base"`` | ``"ok"`` for a cross-project dep.

    A producer card whose review round ended in ``HOLD`` stays open until its
    fix rows are ticked. A producer card that is ``[x]`` is only *usable* once
    its commit is proven to be an ancestor of the consumer's integration base
    (``pr_base``): a dependency "done" on a branch the consumer cannot see is
    not done for the consumer. An unprovable SHA fails closed (``"off-base"``).
    """
    if producer_tasks_text is None:
        return "missing"
    rows = parse_tasks_table(producer_tasks_text)
    if event_states:
        rows = overlay_brief_rows(rows, event_states, producer or "")
    row = rows.get(card)
    if row is None:
        return "missing"
    if not releases({key: value["raw_status"] for key, value in rows.items()}, card):
        return "open"
    sha = None
    if cross_dep_commits:
        sha = (cross_dep_commits.get(f"{producer}:{card}") if producer else None) \
            or cross_dep_commits.get(card)
    if not sha:
        sha = row.get("commit") or _card_commit(producer_tasks_text, card)
    if not sha or not integration_base:
        return "off-base"
    return "ok" if is_ancestor(repo_dir, sha, integration_base) else "off-base"


# --------------------------------------------------------------------------- #
# Layer 1 — role, posture, customization cascade
# --------------------------------------------------------------------------- #
_FRONTMATTER = re.compile(r"\A---\r?\n.*?\r?\n---\r?\n?", re.DOTALL)


def _strip_frontmatter(text: str) -> str:
    """Drop a leading YAML ``---`` frontmatter block; it is not role prose."""
    return _FRONTMATTER.sub("", text, count=1).lstrip("\n")


def _render_layer_role_posture(role: str, route: str, role_text: str | None,
                               posture_text: str | None,
                               customization_files: Sequence) -> tuple[str, list[str]]:
    """Layer 1: caller role prose, caller posture prose, then the cascade."""
    applied: list[str] = []
    if role_text is not None:
        parts = [_strip_frontmatter(role_text).rstrip("\n")]
        applied.append("role:inline")
    else:
        parts = [fallback_role_prose(role).rstrip("\n")]
    if posture_text is not None:
        prose = _strip_frontmatter(posture_text).rstrip("\n")
        parts.append(f"# Posture `{route}`\n\n{prose}")
        applied.append("posture:inline")
    else:
        parts.append(f"# Posture `{route}`\n\n(no posture supplied for route `{route}`)")
    for entry in customization_files or ():
        path = Path(entry)
        text = _read_text(path)
        if text is None:
            continue
        parts.append(f"<!-- customization: {path} -->\n{text.rstrip()}")
        applied.append(str(path))
    return "\n\n".join(parts).rstrip("\n") + "\n", applied


# --------------------------------------------------------------------------- #
# Layer 2 — worker scope (fail-closed)
# --------------------------------------------------------------------------- #
def _project_path(projects_root, project: str, name: str) -> Path | None:
    """``<projects_root>/<project>/<name>`` when it exists, else ``None``."""
    if not projects_root or not project:
        return None
    candidate = Path(projects_root) / str(project) / name
    return candidate if candidate.is_file() else None


def _task_event_home(projects_root) -> tuple[Path | None, str | None]:
    """The planning checkout holding ``projects_root`` and its task event remote.

    The nearest ``otto.toml`` up to the repository root declares the remote
    (``None``: local only); a checkout without one uses the default remote.
    """
    if not projects_root:
        return None, None
    start = Path(projects_root).resolve()
    for root in (start, *start.parents):
        if (root / "otto.toml").is_file():
            from ..config import load_workspace
            return root, workspace_remote(load_workspace(root, validate_registrations=False))
        if (root / ".git").exists():
            return root, DEFAULT_REMOTE
    return None, None


def _current_states(projects_root, project, remote, reasons) -> dict[str, TaskState]:
    """``project``'s states as ``remote`` holds them now, failing closed."""
    try:
        return live_task_states(projects_root, project, remote=remote) or {}
    except TaskEventUnavailableError as exc:
        reasons.append(f"task events for {project} cannot be verified: {exc}")
        return {}


def _worker_scope(*, projects_root, project, task, lane, lane_brief, tasks, held_cards,
                  allow_unmet_deps, override_hold, worktree, allow_dirty, repo_dir=None,
                  integration_base=None, cross_dep_commits=None,
                  producer_tasks=None, events_remote=None) -> tuple[str, dict, list[str]]:
    """Render layer 2 for worker/reviewer mode. Returns ``(text, task_info, reasons)``."""
    reasons: list[str] = []
    tasks_path = _project_path(projects_root, project, "tasks.md")
    states = _current_states(projects_root, project, events_remote, reasons)
    tasks = overlay_brief_rows(tasks or {}, states, project)
    row = tasks.get(task)

    if row is None:
        reasons.append(f"card {task!r} not found in tasks.md for project {project!r}")
        row = {"id": task, "description": "", "route": "", "deps": "", "scope": "",
               "proof": "", "raw_status": "", "done": False}

    # Fail closed: unmet dependencies. A ``<project>:<card>`` dependency is
    # cross-project: the producer must be in a terminal state (its recorded events
    # overlaid on its tasks.md, so a stale ``[ ]`` row does not hold it) *and* its
    # commit proven an ancestor of this brief's integration base (``pr_base``).
    unmet: list[str] = []
    off_base: list[str] = []
    cells = {key: value.get("raw_status", "") for key, value in tasks.items()}
    for dep in dep_ids(row.get("deps", "")):
        cross = _CROSS_DEP_RE.match(dep)
        if cross:
            producer, card = cross.group(1), cross.group(2)
            text = None if producer_tasks is None else producer_tasks.get(producer)
            if text is None and producer_tasks is None:
                text = _read_text(_project_path(projects_root, producer, "tasks.md"))
            status = cross_dep_status(
                text, card, repo_dir=repo_dir, integration_base=integration_base,
                cross_dep_commits=cross_dep_commits, producer=producer,
                event_states=_current_states(projects_root, producer, events_remote, reasons),
            )
            if status == "off-base":
                off_base.append(dep)
            elif status != "ok":
                unmet.append(dep)
            continue
        if dep not in cells or not releases(cells, dep, task):
            unmet.append(dep)
    if unmet and not allow_unmet_deps:
        reasons.append(f"unmet dependencies for {task}: {', '.join(unmet)}")
    if off_base and not allow_unmet_deps:
        reasons.append("dependency_not_on_integration_base")

    # Fail closed: explicitly held card.
    if held_cards and task in set(held_cards) and not override_hold:
        reasons.append(f"card {task} is held (owner hold) and override_hold is not set")
    state = states.get(task)
    if state is not None and state.held and not override_hold:
        reasons.append(f"card {task} is held on {REF_PREFIX}{project}"
                       + (f" ({state.hold_reason})" if state.hold_reason else "")
                       + " and override_hold is not set")

    # Fail closed: dirty worktree.
    if worktree and worktree_dirty(worktree) and not allow_dirty:
        reasons.append(f"worktree {worktree} has uncommitted changes")

    paths = {
        "tasks": tasks_path,
        "plan": _project_path(projects_root, project, "plan.md"),
        "inputs": _project_path(projects_root, project, "inputs.md"),
        "lane_brief": Path(lane_brief) if lane_brief else None,
    }
    lines = [
        f"- **Card:** `{row['id']}` {row['description']}".rstrip(),
        f"- **Route:** `{row.get('route') or '—'}`",
        f"- **Status:** `{row.get('raw_status') or '[ ]'}`"
        + (" — **done**" if row.get("done") else " — open"),
        f"- **Depends on:** {row.get('deps') or '—'}"
        + (f" (unmet: {', '.join(unmet)})" if unmet
           else (f" (off integration base: {', '.join(off_base)})" if off_base else "")),
    ]
    for label, key in (("tasks.md", "tasks"), ("plan.md", "plan"),
                       ("inputs.md", "inputs"), ("lane brief", "lane_brief")):
        path = paths.get(key)
        lines.append(f"- **{label}:** `{path}`" if path else f"- **{label}:** _(not found)_")
    if row.get("claimer"):
        lines.append(f"- **Claimed by:** `{row['claimer']}`")
    if row.get("board_ref"):
        lines.append(f"- **Board:** {row['board_ref']}")
    if row.get("scope"):
        lines.append(f"- **Scope:** {row['scope']}")
    if row.get("proof"):
        lines.append(f"- **Focused proof:** {row['proof']}")
    if lane:
        lines.append(f"- **Lane:** `{lane}`")
    return "\n".join(lines) + "\n", row, reasons


# --------------------------------------------------------------------------- #
# Layer 2 — orchestrator scope (lane mode)
# --------------------------------------------------------------------------- #
def _orchestrator_scope(*, lane, board, lead_board, release, lane_brief, projects, focus,
                        owner_holds, role, model, otto_dir, context_path, lane_role=None,
                        pr_base=None, branch_policy=None, commands=None, routing=None,
                        role_guidance=()) -> str:
    """Render layer 2 for a multi-project orchestrator lane."""
    cmds = {**DEFAULT_COMMANDS, **(commands or {})}
    base = pr_base or PROJECT_BRANCH_TEMPLATE
    direct = branch_policy == "direct-to-main"
    from_role = lane_role or role
    projects_line = ", ".join(projects) if projects else "(see the lane brief)"
    focus_items = list(focus) or ["(see the brief: its cut line and coordination)"]
    hold_items = list(owner_holds) or ["(none recorded)"]
    focus_lines = "\n".join(f"  - {item}" for item in focus_items)
    hold_lines = "\n".join(f"  - {item}" for item in hold_items)
    guidance = list(role_guidance) or list(lane_orientation_for(role))

    parts = [
        f"You are the {role} for lane `{lane}`.",
        "",
        f"Board: {board or '—'}",
        f"Lead (escalate real decisions/blockers here): {lead_board or '—'}",
        f"Release: {release or '—'}",
        f"Brief: {lane_brief or '—'}",
        f"Projects in this lane: {projects_line}",
        f"Preflight digest (just gathered): {context_path or '—'}",
        "",
        "ORIENT — read these first, then act:",
    ]
    parts.extend(f"  - {item}" for item in guidance)
    parts.extend([
        f"  - your lane brief: {lane_brief or '—'}",
        f"  - your preflight digest: {context_path or '—'}",
        f"  - the Lead's ruling tail: `{cmds['board_read'].format(ref=lead_board or '<ref>')}`",
        "",
        "EXECUTE AUTONOMOUSLY — DO THE WORK NOW. If any offline card below is",
        "unblocked, or a green-test fix is available, start it in THIS pass: do not",
        "idle, do not wait for another wake, and do not hand a runnable task back.",
        "  1. Fetch, then ensure the integration branch exists (idempotent — this",
        "     lane's task PRs never branch from or target a bare `main`):",
        "       git fetch origin main",
        f"       git ls-remote --exit-code --heads origin refs/heads/{base} "
        f"|| git push origin origin/main:refs/heads/{base}",
        "  2. Create an isolated worktree off that integration branch — never off `main`:",
        f"       git -C {otto_dir} worktree add ../worktrees/{lane}-<task> "
        f"-b {lane}/<task> origin/{base}",
        "  3. Do the work directly — write the code and run the focused tests yourself —",
        f"     or spawn one focused worker for it: `omp -p --model {model}`.",
        "  4. Verify the focused suite passes 100% before you call the change done.",
        "  5. Push the branch and open a clean, focused PR: `gh pr create"
        + ("`" if direct else f" --base {base}`") + ".",
        f"     Branch policy `{branch_policy or DEFAULT_BRANCH_POLICY}`: "
        + ("this lane's projects opted into `main` directly."
           if direct else
           f"each project integrates on `{base}`; "
           f"only a completed, reviewed project merges `{base}` -> `main`."),
        "",
        "MODEL ROUTING — every route below is read from the routing file, never from code:",
        *(_routing.route_summary_lines(routing) if routing else
          ["  - (no routing file found: pass routing=/routing_path=/workspace= "
           "or set " + _routing.ENV_VAR + ")"]),
        "  Give a child its route: `omp -p --route <route>` at a route name above.",
        "  Add, change or delete a route by editing that YAML — never patch Otto.",
        "",
        "COMMUNICATE CLEANLY — one board message, only when state actually changed:",
        "  - `" + cmds["board_post"].format(
            ref=board or "<ref>", from_role=from_role) + "`",
        "  - Post ONLY when you opened a PR, finished a review, or hit a genuine",
        f"    blocker that needs the Lead (`{cmds['board_read'].format(ref=lead_board or '<ref>')}`).",
        '    NEVER post empty "still waiting" chatter.',
        "",
        "Keep this lane's never-slips work moving:",
        focus_lines,
        "",
        "Owner holds — never violate, never spin on:",
        hold_lines,
        "  For a held card, prepare a crisp readiness summary plus the exact decision",
        "  needed and post it to the Lead. Open no GO, worker, PR or migration for a",
        "  held card, and do not re-litigate the hold.",
    ])
    return "\n".join(parts).rstrip("\n") + "\n"


def _reference_scope(reference_docs, *, role, lane, board) -> str:
    """Bare scope for a generic role spawn: paths only, no prose bloat."""
    lines = [
        f"- **Role:** `{role}`" + (f"  •  **Lane:** `{lane}`" if lane else ""),
        f"- **Board:** `{board or '—'}`",
        "- **Documents (read from disk, no prose pasted here):**",
    ]
    if isinstance(reference_docs, Mapping):
        items = [(str(label), str(path)) for label, path in reference_docs.items()]
    else:
        items = [(Path(p).name, str(p)) for p in (reference_docs or [])]
    if items:
        lines.extend(f"  - `{rel}` → `{path}`" for rel, path in items)
    else:
        lines.append("  - _(no documents supplied)_")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- #
# Layer 2 — execution context (scoped policy, per-project, fail-closed)
# --------------------------------------------------------------------------- #
def _binding_label(binding) -> str:
    """``**Title** (`origin:path#anchor`)`` for a duck-typed role binding."""
    title = getattr(binding, "title", None) or "(untitled)"
    document = getattr(binding, "document", None)
    canonical = getattr(document, "canonical_id", None)
    anchor = getattr(binding, "anchor", None)
    ref = f" (`{canonical}#{anchor}`)" if canonical and anchor else ""
    return f"**{title}**{ref}"


def _matched_conditional_clauses(role, context, role_bindings):
    """Split matching conditional bindings into context-wide and per-project.

    A binding is conditional only when it carries a ``when`` predicate; the
    unconditional ones are already surfaced by the generated role views, so the
    brief adds exactly the clauses the live context switches on. A project-scoped
    predicate is evaluated per project, so a ``loop`` clause lands on the ``loop``
    project alone and never on its siblings.
    """
    roles_wanted = {role, canonical_role(role)}
    context_wide: list[tuple[object, str]] = []
    per_project: dict[str, list[tuple[object, str]]] = {}
    for binding in role_bindings or ():
        if not roles_wanted.intersection(getattr(binding, "roles", ()) or ()):
            continue
        when = getattr(binding, "when", None)
        if not when:
            continue
        parsed = parse_when_predicate(when)
        if parsed.scope == "project":
            for project_id in context.project_ids():
                if match_predicate(parsed, context, project_id):
                    per_project.setdefault(project_id, []).append((binding, parsed.render()))
        elif match_predicate(parsed, context):
            context_wide.append((binding, parsed.render()))
    return context_wide, per_project


def _interpolate_dispatcher(command: str | None, *, lane, otto_dir) -> str:
    """Substitute the declarative ``{lane}`` / ``{otto_dir}`` placeholders only.

    The command string is trusted configuration; no shell expansion or
    evaluation happens here, and nothing is read from lane or project prose.
    """
    out = command or ""
    if lane:
        out = out.replace("{lane}", str(lane))
    if otto_dir:
        out = out.replace("{otto_dir}", str(otto_dir))
    return out.strip()


def _render_context_scope(*, role, context: ExecutionContext, role_bindings,
                          lane=None, otto_dir="otto") -> str:
    """Layer 2 addition: the per-project execution policies for one role.

    Rendered only when a caller supplies an ``ExecutionContext``. For a
    coordinating role (``lead``/``orchestrator``/``manager``) it states each
    project's exact dispatch mode, template, branch policy, PR base and holds,
    and names which projects ride the trusted dispatcher entrypoint. Every role
    then gets its matching conditional clauses — a project-scoped clause under
    its own project — and its check-in contract. Programmatic scopes without a
    trusted entrypoint are refused earlier, so this never renders an unbacked
    programmatic policy.
    """
    coordinates = canonical_role(role) in _context.COORDINATING_ROLES
    lines = [
        "## Execution context — scoped policy",
        "",
        f"- **Role:** `{role}`  •  **Workspace:** `{context.workspace.name or '—'}`"
        f"  •  **Release:** `{context.release.name if context.release else '—'}`"
        f"  •  **Lane:** `{context.lane.name if context.lane else '—'}`"
        f"  •  **Assignment:** `{context.assignment or '—'}`",
    ]
    if coordinates:
        dispatcher = _interpolate_dispatcher(context.dispatcher_command,
                                             lane=lane, otto_dir=otto_dir)
        programmatic = context.programmatic_projects()
        manual = context.manual_projects()
        lines += [
            f"- **Lane dispatch mode:** "
            f"`{context.lane.dispatch_mode if context.lane else 'manual'}`",
            "- **Trusted dispatcher entrypoint:** "
            + (f"`{dispatcher}`" if dispatcher
               else "_(none configured — no project or lane may dispatch programmatically)_"),
            "- **Projects on the trusted dispatcher:** "
            + (", ".join(f"`{pid}`" for pid in programmatic) if programmatic else "_(none)_"),
            "- **Projects without a dispatcher (manual):** "
            + (", ".join(f"`{pid}`" for pid in manual) if manual else "_(none)_"),
            "",
            "| Project | Dispatch mode | Template | Branch policy | PR base | Holds |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for project_id in context.project_ids():
            project = context.projects[project_id]
            is_programmatic = project.dispatch_mode == "programmatic"
            mode = ("`programmatic` (trusted dispatcher)" if is_programmatic
                    else f"`{project.dispatch_mode}`")
            holds = ", ".join(f"`{hold}`" for hold in context.project_holds(project_id))
            lines.append(
                f"| `{project_id}` | {mode} | `{project.template or '—'}` | "
                f"`{project.branch_policy or '—'}` | `{project.pr_base or '—'}` | "
                f"{holds or '(none)'} |")

    accumulated = context.effective_holds()
    lines += ["", "Accumulated holds — narrower scopes never weaken these:"]
    lines += ([f"  - `{hold}`" for hold in accumulated] if accumulated
              else ["  - (none recorded)"])

    context_wide, per_project = _matched_conditional_clauses(role, context, role_bindings)
    if context_wide or per_project:
        lines += ["", f"### Conditional guidance (matched for `{role}`)", ""]
        if context_wide:
            lines.append("Context-wide:")
            lines += [f"  - {_binding_label(b)} — `when: {when}`"
                      for b, when in context_wide]
        for project_id in context.project_ids():
            entries = per_project.get(project_id)
            if not entries:
                continue
            lines.append(f"Project `{project_id}`:")
            lines += [f"  - {_binding_label(b)} — `when: {when}`"
                      for b, when in entries]

    policy = resolve_check_in_policy(role, context)
    if policy is not None:
        lines += ["", "### Check-in contract", "", policy.render().rstrip("\n")]
    return "\n".join(lines).rstrip("\n") + "\n"


def _context_summary(context: ExecutionContext | None) -> dict | None:
    """A compact, JSON-safe view of the context, for the result payload."""
    if context is None:
        return None
    return {
        "workspace": context.workspace.name,
        "release": context.release.name if context.release else None,
        "lane": context.lane.name if context.lane else None,
        "lane_dispatch_mode": context.lane.dispatch_mode if context.lane else None,
        "assignment": context.assignment,
        "dispatcher_command": context.dispatcher_command,
        "schedule_verified": context.schedule_verified,
        "projects": {
            pid: {
                "dispatch_mode": context.projects[pid].dispatch_mode,
                "template": context.projects[pid].template,
                "branch_policy": context.projects[pid].branch_policy,
                "pr_base": context.projects[pid].pr_base,
                "holds": list(context.project_holds(pid)),
            }
            for pid in context.project_ids()
        },
        "effective_holds": list(context.effective_holds()),
        "missing_dispatcher": list(context.missing_dispatcher()),
    }


# --------------------------------------------------------------------------- #
# Lead Launch Rubric — release scope, lanes, holds and the durable schedule
# --------------------------------------------------------------------------- #
#: The Lead's recommended host class. A Lead supervises rather than computes, so
#: the smallest EC2 size keeps a 24/7 Lead affordable, wakes in seconds and
#: costs nothing while stopped. It is printed in the launch header *and* in the
#: brief, so a Lead launch never leaves its machine class implicit.
LEAD_MACHINE_CLASS = "small"
LEAD_MACHINE_TYPE = "t3.small"
LEAD_MACHINE_RUNNING_COST = "$0.50/day running 24/7"
LEAD_MACHINE_STOPPED_COST = "$0 stopped"
LEAD_MACHINE_WAKE = "~16s"

#: How a lane is executed, and therefore what a Lead must expect of it.
LANE_RUN_MODES: tuple[str, ...] = (
    "programmatic-dispatcher",
    "direct-worktree",
    "frozen/read-only",
)

#: Release-page sections whose bullets are conditions the Lead must keep. A
#: heading matches by exact name or by prefix, so ``Joins`` catches both
#: ``Joins with the dispatch mechanism`` and ``Joins between lanes``.
CONDITION_SECTIONS: tuple[str, ...] = ("Cut line", "Joins")

#: Why a durable check-in cannot be an in-session ``/schedule`` on a cloud
#: worker, and the two durable homes that replace it: the central relay
#: scheduler, or the host's own OS-backed timer on Linux / AWS EC2.
SCHEDULE_DURABILITY_NOTE = (
    "AWS EC2 `omp -p` workers run with `--no-session --no-extensions`: there is "
    "no interactive session, so they do NOT support the in-session `/schedule` "
    "command. Durable 3h check-ins MUST live on the central scheduler above, "
    "which keeps firing across session and host restarts. On a Linux or AWS EC2 "
    "host Otto can also install the same check-in natively — "
    "`otto schedule add --name <schedule> --interval 3h --command '<digest>'` "
    "writes a `systemd --user` timer (or a managed `flock`-wrapped cron entry) "
    "that survives logout and reboot, needs no root and no relay, and reports "
    "its state through `otto schedule doctor`."
)

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
_CODE_RE = re.compile(r"`([^`]+)`")

#: A ``**Dispatcher:**`` value carrying one of these declares no dispatcher.
_NO_DISPATCHER = ("none", "n/a", "—", "-", "no dispatcher", "not applicable",
                  "pending", "tbd")
#: A ``**Status:**`` value carrying one of these freezes the lane.
_FROZEN_STATUS = ("frozen", "read-only", "readonly", "retired", "closed")
#: A dispatcher/orchestrator value carrying one of these is declared, not started.
_UNSTARTED = ("not yet launched", "not launched", "no session", "pending",
              "not started", "unlaunched", "tbd")


def _command_slug(value: str | None) -> str:
    """A stable lowercase ``-``-joined token for a schedule name."""
    return _SLUG_RE.sub("-", str(value or "").strip().lower()).strip("-") or "workspace"


def _bold_field(text: str | None, key: str) -> str | None:
    """The value of a leading ``**Key:** value`` line, or ``None``."""
    if not text:
        return None
    match = re.search(r"^\*\*" + re.escape(key) + r":\*\*[ \t]*(\S.*?)[ \t]*$",
                      text, re.MULTILINE)
    return match.group(1).strip() if match else None


def _sections(text: str | None) -> dict[str, list[str]]:
    """``{heading: [body lines]}`` for each ``##`` heading (first occurrence wins)."""
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in (text or "").splitlines():
        match = re.match(r"^##[ \t]+(.*?)[ \t]*$", line)
        if match:
            current = match.group(1).strip()
            sections.setdefault(current, [])
        elif current is not None:
            sections[current].append(line)
    return sections


def _table_rows(lines: Sequence[str]) -> list[list[str]]:
    """The data rows of the markdown table in ``lines`` (header and rule dropped)."""
    rows = [[cell.strip() for cell in line.strip()[1:-1].split("|")]
            for line in lines
            if line.strip().startswith("|") and line.strip().endswith("|")
            and len(line.strip()) > 1]
    if len(rows) < 2:
        return []
    if all(re.fullmatch(r":?-{2,}:?", cell) for cell in rows[1]):
        return rows[2:]
    return rows[1:]


def _link_target(cell: str | None) -> str | None:
    match = _LINK_RE.search(cell or "")
    return match.group(1).strip() if match else None


def _first_code(cell: str | None) -> str | None:
    match = _CODE_RE.search(cell or "")
    return match.group(1).strip() if match else None


def _as_code(value: str | None) -> str:
    return f"`{value}`" if value else "—"


@dataclass(frozen=True)
class LaneRef:
    """One lane a release page names, before its brief is read."""

    lane: str
    projects: str = ""
    brief: str | None = None
    board: str | None = None
    orchestrator: str | None = None


@dataclass(frozen=True)
class ReleaseLane:
    """One lane of a release, with the mode it actually runs in."""

    lane: str
    projects: str
    run_mode: str
    brief: str | None = None
    board: str | None = None
    orchestrator: str | None = None
    note: str | None = None

    def render_row(self) -> str:
        return (f"| `{self.lane}` | {self.projects or '—'} | `{self.run_mode}` | "
                f"{_as_code(self.brief)} | {self.board or '—'} | {self.note or '—'} |")


@dataclass(frozen=True)
class ReleasePage:
    """One release page read from disk, with the lane briefs it links.

    Paths are workspace-relative so the rendered brief names a document the
    reader can open from the workspace root; the texts are what was actually
    read, so a rendered lane row can never describe a brief that is not there.
    """

    path: str
    text: str = ""
    directory: str = ""
    lane_briefs: Mapping[str, str] = field(default_factory=dict)
    lane_texts: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class LeadRubric:
    """Every field the Lead Launch Rubric requires, derived from the records."""

    workspace: str
    target: str
    release: str
    brief_path: str | None = None
    lanes: tuple[ReleaseLane, ...] = ()
    holds: tuple[str, ...] = ()
    conditions: tuple[str, ...] = ()
    cadence: str | None = None
    machine_class: str = LEAD_MACHINE_CLASS
    machine_type: str = LEAD_MACHINE_TYPE
    machine_running: str = LEAD_MACHINE_RUNNING_COST
    machine_stopped: str = LEAD_MACHINE_STOPPED_COST
    machine_wake: str = LEAD_MACHINE_WAKE

    @property
    def schedule_name(self) -> str:
        return (f"{_command_slug(self.workspace)}-{_command_slug(self.target)}"
                f"-lead-{self.cadence}")

    def schedule_command(self, template: str | None = None) -> str:
        """The exact central-scheduler line that installs the durable 3h check-in."""
        return (template or DEFAULT_COMMANDS["schedule_add"]).format(
            name=self.schedule_name, workspace=_command_slug(self.workspace),
            cadence=self.cadence)

    def summary(self) -> dict:
        """A compact, JSON-safe view of the rubric, for the result payload."""
        return {
            "release": self.release,
            "brief_path": self.brief_path,
            "machine_class": self.machine_class,
            "machine_type": self.machine_type,
            "lanes": [{"lane": lane.lane, "run_mode": lane.run_mode}
                      for lane in self.lanes],
            "holds": list(self.holds),
            "conditions": list(self.conditions),
            "schedule_name": self.schedule_name,
            "schedule_command": self.schedule_command(),
        }


def classify_lane_run_mode(*, brief_text: str | None,
                           orchestrator_cell: str | None = None) -> str:
    """How one lane runs: dispatcher-driven, direct worktree, or frozen.

    The lane brief is authoritative when it exists: a declared
    ``**Dispatcher:**`` means the lane runs programmatically, a declared
    ``**Orchestrator:**`` alone means the orchestrator works its cards directly,
    and a frozen/read-only status means nothing runs. With no brief, the release
    page's orchestrator cell decides, and an empty cell means nothing runs.
    """
    if brief_text:
        status = (_bold_field(brief_text, "Status") or "").lower()
        if any(marker in status for marker in _FROZEN_STATUS):
            return "frozen/read-only"
        dispatcher = _bold_field(brief_text, "Dispatcher")
        if dispatcher is not None and dispatcher.strip().lower() not in _NO_DISPATCHER:
            return "programmatic-dispatcher"
        if _bold_field(brief_text, "Orchestrator"):
            return "direct-worktree"
    cell = (orchestrator_cell or "").strip()
    if cell and cell not in ("—", "-"):
        return ("programmatic-dispatcher" if "dispatcher" in cell.lower()
                else "direct-worktree")
    return "frozen/read-only"


def _lane_note(*, brief_text: str | None, orchestrator_cell: str | None) -> str | None:
    """``"declared; not started yet"`` when the lane is recorded but not running."""
    values = [_bold_field(brief_text or "", "Dispatcher"),
              _bold_field(brief_text or "", "Orchestrator"), orchestrator_cell]
    for value in values:
        low = (value or "").lower()
        if any(marker in low for marker in _UNSTARTED):
            return "declared; not started yet"
    return None


def parse_release_lane_refs(text: str) -> tuple[LaneRef, ...]:
    """The lanes a release page declares, in release order.

    Lane identity comes from the ``Relationships`` ``has-lane`` rows — the
    canonical typed edge — while the ``Lanes`` table supplies each lane's
    projects, brief, board and orchestrator cell. The Lead's own row is not a
    lane, so it is never listed. A page with neither still yields ``()``.
    """
    sections = _sections(text)
    table: dict[str, LaneRef] = {}
    order: list[str] = []
    for row in _table_rows(sections.get("Lanes", [])):
        if not row or not row[0]:
            continue
        lane = _first_code(row[0]) or row[0].strip()
        if not lane or lane.lower() == release_row_label() or lane in table:
            continue
        table[lane] = LaneRef(
            lane=lane,
            projects=row[1].strip() if len(row) > 1 else "",
            brief=_link_target(row[2]) if len(row) > 2 else None,
            board=_link_target(row[3]) if len(row) > 3 else None,
            orchestrator=row[4].strip() if len(row) > 4 else None,
        )
        order.append(lane)
    for row in _table_rows(sections.get("Relationships", [])):
        if len(row) < 2 or row[0].strip() != "has-lane":
            continue
        lane = row[1].split(":", 1)[-1].strip()
        if not lane or lane.lower() == release_row_label() or lane in table:
            continue
        table[lane] = LaneRef(lane=lane)
        order.append(lane)
    return tuple(table[lane] for lane in order)


def parse_release_conditions(text: str) -> tuple[str, ...]:
    """The holds and conditions a release page states, in document order.

    Every bullet under a :data:`CONDITION_SECTIONS` heading is one condition,
    with its nesting preserved so a ``Never slips`` group stays one group; the
    page's own ``Status`` line is the release-level gate.
    """
    sections = _sections(text)
    conditions: list[str] = []
    status = _bold_field(text, "Status")
    if status:
        conditions.append(f"release status: {status}")
    for name, lines in sections.items():
        if not any(name == wanted or name.startswith(wanted)
                   for wanted in CONDITION_SECTIONS):
            continue
        for line in lines:
            stripped = line.strip()
            if not stripped.startswith(("- ", "* ")):
                continue
            item = " ".join(stripped[2:].split())
            if not item or item in conditions:
                continue
            depth = "  " if line[:1].isspace() else ""
            conditions.append(f"{depth}{item}")
    return tuple(conditions)


def build_lead_rubric(*, workspace: str, target: str, release: str,
                      page: ReleasePage | None, holds: Sequence[str] = (),
                      cadence: str | None = None) -> LeadRubric:
    """Assemble the Lead rubric from one release page and its lane briefs.

    ``cadence`` defaults to the declared release-rubric role's cadence, resolved
    from the pack on demand rather than installed at import (RS3 finding 5).
    """
    if cadence is None:
        cadence = _context.RELEASE_RUBRIC_CADENCE
    if page is None:
        return LeadRubric(workspace=workspace, target=target, release=release,
                          lanes=(), holds=tuple(holds), conditions=(),
                          cadence=cadence)
    lanes = []
    for ref in parse_release_lane_refs(page.text):
        href = page.lane_briefs.get(ref.lane) or (
            f"{page.directory}/{ref.brief}" if page.directory and ref.brief
            else ref.brief)
        lanes.append(ReleaseLane(
            lane=ref.lane, projects=ref.projects, brief=href, board=ref.board,
            run_mode=classify_lane_run_mode(brief_text=page.lane_texts.get(ref.lane),
                                            orchestrator_cell=ref.orchestrator),
            orchestrator=_first_code(ref.orchestrator) or ref.orchestrator,
            note=_lane_note(brief_text=page.lane_texts.get(ref.lane),
                            orchestrator_cell=ref.orchestrator)))
    return LeadRubric(workspace=workspace, target=target, release=release,
                      brief_path=page.path, lanes=tuple(lanes), holds=tuple(holds),
                      conditions=parse_release_conditions(page.text), cadence=cadence)


def _render_condition(condition: str) -> str:
    """One hold/condition bullet, one nesting step deeper when the record nests it."""
    return f"    - {condition.strip()}" if condition.startswith("  ") \
        else f"  - {condition}"


def render_lead_rubric(rubric: LeadRubric, *, schedule_template: str | None = None) -> str:
    """The six-item Lead Launch Rubric, rendered as one scope section."""
    lines = [
        "## Lead Launch Rubric — all six items, from the records",
        "",
        f"- **(a) Recommended machine class:** `{rubric.machine_class}` "
        f"(`{rubric.machine_type}`) — {rubric.machine_running}, "
        f"{rubric.machine_stopped}, {rubric.machine_wake} wake.",
        f"- **(b) Release scope:** `{rubric.release}` — {len(rubric.lanes)} linked "
        "lane(s), each with the mode it runs in, below.",
        "- **(c) Check-in policy:** the four bias-to-action questions in the "
        "Check-in contract above; answer all four, then act in this pass.",
        f"- **(d) Special holds and conditions:** {len(rubric.holds)} owner hold(s) "
        f"and {len(rubric.conditions)} recorded condition(s), below.",
        "- **(e) Overall brief:** "
        + (f"`{rubric.brief_path}`" if rubric.brief_path
           else "_(no release page resolved — point `--target` at a release record)_"),
        f"- **(f) Durable check-in:** `{rubric.schedule_name}` on the central "
        "scheduler — never an in-session `/schedule`, below.",
        "",
        "### (b) Linked lanes and how each one runs",
        "",
        "| Lane | Projects, in order | Runs as | Brief | Board | Note |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    lines += ([lane.render_row() for lane in rubric.lanes]
              or ["| _(no lane declared by this release page)_ | — | — | — | — | — |"])
    lines += [
        "",
        "`programmatic-dispatcher` — a dispatcher launches every worker; "
        "`direct-worktree` — the orchestrator works its cards directly; "
        "`frozen/read-only` — nothing runs, planning only.",
        "",
        "### (d) Special holds and conditions",
        "",
    ]
    lines += ([_render_condition(item) for item in rubric.holds]
              + [_render_condition(item) for item in rubric.conditions]
              or ["  - (none recorded)"])
    lines += [
        "",
        "### (f) Durable 3h check-in — central scheduler or this host's own timer",
        "",
        "Install the Lead's durable check-in exactly once: on the central "
        "scheduler, or natively on a Linux / AWS EC2 host.",
        "",
        "```text",
        rubric.schedule_command(schedule_template),
        f"relay-cli schedule list   # confirm `{rubric.schedule_name}` is listed",
        "otto schedule list        # Linux/EC2: confirm the native timer is installed",
        "```",
        "",
        f"  {SCHEDULE_DURABILITY_NOTE}",
    ]
    return "\n".join(lines).rstrip("\n") + "\n"


# --------------------------------------------------------------------------- #
# Layer 3 — live runtime envelope
# --------------------------------------------------------------------------- #
def parse_board_header(body: str) -> dict | None:
    """Parse a leading RFC-822 ``key: value`` block, then a blank line.

    ``{"from_role", "to_role", "msg_type", "body"}`` when ``from``, ``to`` and
    ``type`` are all present, else ``None``. This is core's own minimal parser;
    a workspace with a richer board format injects its own via ``header_parser``.
    """
    if not isinstance(body, str):
        return None
    lines = body.lstrip("\n").splitlines()
    header: dict[str, str] = {}
    rest = ""
    for index, line in enumerate(lines):
        if not line.strip():
            rest = "\n".join(lines[index + 1:])
            break
        key, colon, value = line.partition(":")
        normalized = key.strip().lower().replace("-", "_")
        if not colon or not re.fullmatch(r"[a-z][a-z0-9_]*", normalized):
            return None
        header[normalized] = value.strip()
    else:
        return None
    if not {"from", "to", "type"} <= set(header):
        return None
    return {"from_role": header.get("from"), "to_role": header.get("to"),
            "msg_type": header.get("type"), "body": rest}


def _parse_lead_rulings(comments, *, header_parser=parse_board_header, limit: int = 3) -> list[str]:
    """Latest 1–``limit`` Lead ``RULING``/``DECISION`` posts, newest last."""
    rulings: list[str] = []
    for comment in comments or ():
        body = comment.get("body") if isinstance(comment, Mapping) else comment
        if not isinstance(body, str) or not body.strip():
            continue
        parsed = header_parser(body)
        if not parsed:
            continue
        msg_type = str(parsed.get("msg_type") or parsed.get("type") or "").upper()
        text = str(parsed.get("body") or "").strip()
        if "RULING" in msg_type or "RULING" in text.upper() or "DECISION" in msg_type:
            summary = " ".join(text.split()) or body.strip()
            if len(summary) > 320:
                summary = summary[:319].rstrip() + "…"
            rulings.append(f"[{msg_type or 'RULING'}] {summary}")
    return rulings[-limit:] if limit and limit > 0 else rulings


def _standing_grant_summary(path) -> str | None:
    text = _read_text(path)
    if text is None:
        return None
    first = " ".join(text.strip().split())
    return first[:280] or None


# --------------------------------------------------------------------------- #
# Phase B invariant 3 — the reachability directory and held check-ins
# --------------------------------------------------------------------------- #
#: Shown for any directory recipient the live delivery-state map does not name.
UNKNOWN_STATE = "UNKNOWN"


@dataclass(frozen=True)
class Recipient:
    """One reachable recipient in a role's directory (a declared route row)."""

    role: str
    board: str = ""
    wake_owner: str = ""
    session: str = ""


def _recipient(row) -> Recipient:
    if isinstance(row, Recipient):
        return row
    if isinstance(row, Mapping):
        return Recipient(
            role=str(row.get("role", "") or ""),
            board=str(row.get("board", "") or ""),
            wake_owner=str(row.get("wake_owner", "") or ""),
            session=str(row.get("session", "") or ""),
        )
    raise TypeError(f"a directory row must be a mapping or Recipient, not {type(row).__name__}")


def render_directory(rows, delivery_state: Mapping | None = None) -> str:
    """Render a role's **Who you can message** directory from structured rows.

    Each row names one reachable recipient (its role, board, wake owner and
    mailbox label). ``delivery_state`` maps a mailbox label or role to a live
    delivery state; any recipient the map does not name degrades cleanly to
    ``UNKNOWN``, so the render is pure and correct offline. The directory is
    drawn from the declared rows alone — no issue numbers are hardcoded here.
    """
    states = {str(key): str(value) for key, value in (delivery_state or {}).items()}
    recipients = sorted((_recipient(row) for row in rows or ()), key=lambda r: r.role)
    lines = ["**Who you can message** (rendered from the declared directory):"]
    if not recipients:
        lines.append("  - _(none declared)_")
        return "\n".join(lines) + "\n"
    for recipient in recipients:
        state = (states.get(recipient.session) or states.get(recipient.role)
                 or UNKNOWN_STATE)
        detail = [f"`{recipient.role}`"]
        if recipient.board:
            detail.append(f"board `{recipient.board}`")
        if recipient.wake_owner:
            detail.append(f"wake owner `{recipient.wake_owner}`")
        detail.append(f"state `{state}`")
        lines.append("  - " + " — ".join(detail))
    return "\n".join(lines) + "\n"


def dedupe_held_check_ins(entries) -> list[dict]:
    """Held ``STATUS``/``CLAIM`` check-ins, deduplicated by (repo, issue, comment_id).

    One held post observed by many reads is one entry: the first occurrence wins
    and the input order is preserved, so a wake never lists the same held
    check-in twice.
    """
    seen: set[tuple] = set()
    ordered: list[dict] = []
    for entry in entries or ():
        if not isinstance(entry, Mapping):
            continue
        key = (str(entry.get("repo", "")), entry.get("issue"), entry.get("comment_id"))
        if key in seen:
            continue
        seen.add(key)
        ordered.append(dict(entry))
    return ordered


def render_held_check_ins(entries) -> str:
    """Render held check-ins deduplicated by ``(repo, issue, comment_id)``."""
    lines = ["**Held check-ins** (deduplicated by `(repo, issue, comment_id)`):"]
    unique = dedupe_held_check_ins(entries)
    if not unique:
        lines.append("  - _(none held)_")
        return "\n".join(lines) + "\n"
    for entry in unique:
        reference = f"{entry.get('repo', '')}#{entry.get('issue', '')}".strip("#")
        kind = entry.get("type") or entry.get("message_type") or "STATUS"
        sender = entry.get("from") or entry.get("from_role") or "unknown"
        lines.append(f"  - `{reference}` comment `{entry.get('comment_id')}` — "
                     f"`{kind}` from `{sender}`")
    return "\n".join(lines) + "\n"


def _render_layer_envelope(*, role, route, worktree, branch, repo_dir, base_sha,
                           standing_grant, lead_board, rulings, board, lane, model,
                           commands=None, run_id=None, directory_rows=(),
                           delivery_state=None, held=(), inbox_block=None,
                           permission_block=None, host_disk=None) -> str:
    cmds = {**DEFAULT_COMMANDS, **(commands or {})}
    sha = base_sha or _git_head(repo_dir) or "(unknown — pass base_sha or repo_dir)"
    grant = _standing_grant_summary(standing_grant)
    lines = [
        f"- **Role:** `{role}`  •  **Route:** `{route}`  •  **Model:** "
        f"`{model or '(unbound — no routing file found)'}`",
        f"- **Worktree:** `{worktree or '(unset — create worktrees/<lane>-<task>)'}`",
        f"- **Branch:** `{branch or '(unset)'}`",
        f"- **Base SHA:** `{sha}`",
        f"- **Standing grant:** {grant or '_(none)_'}",
    ]
    if run_id:
        lines.append(f"- **Run id:** `{run_id}`")
    lines.extend(["", "**Lead rulings (newest last; act on the latest):**"])
    if rulings:
        lines.extend(f"  - {ruling}" for ruling in rulings)
    else:
        lines.append("  - _(none parsed — read the board tail below)_")
    lines.extend([
        "",
        "**Exact tool commands:**",
        f"  - Read the board: `{cmds['board_read'].format(ref=lead_board or board or '<ref>')}`",
        f"  - Post to the board: `{cmds['board_post'].format(ref=board or '<ref>', from_role=role)}`",
        f"  - Organisation rollup: `{cmds['rollup']}`",
        f"  - The Lead's check-in: `{cmds['digest']}`",
        f"  - Your outstanding mail (read-only): "
        f"`{cmds['outstanding'].format(ref=board or '<ref>')}`",
        "",
    ])
    if inbox_block:
        # CL-3: the Turn-1 inbox renders at the top of the live envelope layer,
        # above the communication lines table -- the one block a session both is
        # woken with (wake.py) and then reads (this layer).
        lines.append(inbox_block.rstrip("\n"))
        lines.append("")
    if permission_block:
        # SP-2: the Turn-1 GO / ACT+FLAG / ESCALATE / NO-GO block renders at the
        # top of the live envelope layer, beside the comms lines. A workspace that
        # declares no ledger passes nothing, so its envelope is byte-identical.
        lines.append(permission_block.rstrip("\n"))
        lines.append("")
    if host_disk is not None:
        # Disk hygiene: the host-disk facts the wake observed, rendered where a
        # role reads them before starting work. ``None`` (no facts supplied)
        # leaves the envelope byte-identical, so a workspace that observes no
        # disk is unaffected.
        lines.append(host_disk.render().rstrip("\n"))
        lines.append("")
    lines.append(render_directory(directory_rows, delivery_state).rstrip("\n"))
    lines.append("")
    lines.append(render_held_check_ins(held).rstrip("\n"))
    return "\n".join(lines).rstrip("\n") + "\n"


# --------------------------------------------------------------------------- #
# Layer 4 — proof & stop contract
# --------------------------------------------------------------------------- #
def _render_layer_contract(*, role, route, test_cmd, repo, board, lead_board, lane,
                           pr_base=None, branch_policy=None, worker=False,
                           project=None, task=None, events_root=None, commands=None) -> str:
    open_pr = "`gh pr create" + (f" -R {repo}" if repo else "") \
        + (f" --base {pr_base}`" if pr_base else "`")
    lines = [
        f"- **Focused tests:** `{test_cmd or DEFAULT_TEST_CMD}` — must be 100% green.",
        f"- **Open the PR:** {open_pr} (one focused PR; push the branch first).",
    ]
    if worker:
        # ``--root`` names the planning checkout, whose declaration picks the
        # remote (or local only) wherever the worker runs this from.
        otto = f"otto --root {shlex.quote(str(events_root))}" if events_root else "otto"
        lines.append(
            "- **Record your PR as a submission on the task event ref, never in tasks.md:** "
            f"`{otto} task-events emit --plan {project or '<plan>'} --task {task or '<task>'} "
            "--kind evidence --actor <you> --commit <sha> "
            "--meta '{\"status\":\"[ ] [PR](<pr url>)\"}'`. An open PR does "
            "not complete your card: never tick it; acceptance records that after the merge.")
    policy = branch_policy or DEFAULT_BRANCH_POLICY
    if pr_base and policy == "direct-to-main":
        lines.append(
            f"- **Branch policy:** `direct-to-main` (explicit opt-in) — this PR targets "
            f"`{pr_base}` itself; there is no integration branch to review first.")
    elif pr_base:
        lines.extend([
            f"- **Branch policy:** `project-branch` — the PR branches from and targets "
            f"`{pr_base}`, never `main`.",
            f"- **Base branch:** ensure `{pr_base}` exists on origin before pushing "
            "(idempotent; creates it from `origin/main` when absent): "
            f"`git fetch origin main && git ls-remote --exit-code --heads origin "
            f"refs/heads/{pr_base} >/dev/null 2>&1 || git push origin "
            f"origin/main:refs/heads/{pr_base}`",
            f"- **Merge to main:** only once the project is complete and reviewed, merge "
            f"`{pr_base}` -> `main`.",
        ])
    lines.extend([
        f"- **Board target:** `{board or lead_board or '<ref>'}` — post the full header set.",
        "- **Stop cleanly** on exactly one terminal state: `DONE` (finished), "
        "`READY-PROOF` (change complete, proof attached) or `BLOCKED` (needs a decision).",
        "- **Report** where each project now stands and who must act next, then stop.",
        "",
        "**Canonical tools & fail-fast:**",
    ])
    lines.extend(f"  - {rule}" for rule in render_tool_rules(
        commands=commands, board_ref=lead_board or board))
    lines.extend([
        "",
        "**Safety boundaries — absolute:**",
    ])
    lines.extend(f"  - {boundary}" for boundary in SAFETY_BOUNDARIES)
    if read_only_role(role):
        lines.append("  - Read-only: never edit files, never run commands, never launch tools.")
    return "\n".join(lines).rstrip("\n") + "\n"


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def render_brief(
    *,
    role: str | None = None,
    route: str | None = None,
    model: str | None = None,
    binding: Mapping[str, Any] | None = None,
    role_text: str | None = None,
    posture_text: str | None = None,
    customization_files: Sequence = (),
    # Layer 2 — scope.
    lane: str | None = None,
    lane_role: str | None = None,
    project: str | None = None,
    task: str | None = None,
    projects_root=None,
    tasks_text: str | None = None,
    producer_tasks: Mapping[str, str] | None = None,
    projects: Sequence[str] = (),
    focus: Sequence[str] = (),
    owner_holds: Sequence[str] = (),
    role_guidance: Sequence[str] = (),
    lane_brief=None,
    reference_docs=None,
    role_bindings: Sequence = (),
    # Layer 2 — scoped execution context (conditional policy, per-project).
    context: ExecutionContext | None = None,
    # Layer 3 — envelope.
    worktree=None,
    branch=None,
    base_sha=None,
    repo_dir=None,
    standing_grant=None,
    board=None,
    lead_board=None,
    lead_comments: Sequence = (),
    header_parser=parse_board_header,
    release=None,
    run_id: str | None = None,
    context_path=None,
    otto_dir: str = "otto",
    commands: Mapping[str, str] | None = None,
    # Routing — the workspace's ``model-routing.yaml`` (never a literal table).
    routing=None,
    routing_path=None,
    workspace=None,
    env: Mapping[str, str] | None = None,
    # Layer 2 — the Lead Launch Rubric's release page (Lead launches only).
    release_page: ReleasePage | None = None,
    cadence: str | None = None,
    # Layer 4 — contract.
    test_cmd: str | None = None,
    repo: str | None = None,
    branch_policy: str | None = None,
    pr_base: str | None = None,
    plan_text: str | None = None,
    # Fail-closed switches.
    held_cards: Sequence[str] = (),
    allow_unmet_deps: bool = False,
    override_hold: bool = False,
    allow_dirty: bool = False,
    cross_dep_commits: Mapping[str, str] | None = None,
    # Layer 3 — reachability (phase B invariant 3).
    directory: Sequence = (),
    delivery_state: Mapping | None = None,
    held_check_ins: Sequence = (),
    # Layer 3 — the Turn-1 inbox (CL-3): a projection of the board, rendered at
    # the top of the envelope layer from the same block the wake seam prints.
    inbox_rows: Sequence = (),
    inbox_board_url: str | None = None,
    inbox_readable: bool = True,
    inbox_now=None,
    # The live projection (CL-3): the recipient-unfiltered board read and the
    # disposable hosts.json store. When both are given, ``inbox_rows`` is built
    # here by :func:`otto.packs.boards.comms_inbox.inbox_view` (which calls ``project_inbox``)
    # rather than passed in, so the projection is never dead code.
    inbox_messages: Sequence | None = None,
    inbox_store=None,
    inbox_role: str | None = None,
    inbox_session: str | None = None,
    inbox_generation: int = 0,
    inbox_reply_windows: Mapping | None = None,
    # Layer 3 — the Turn-1 permission block (SP-2): pre-rendered beside the comms
    # lines. ``None`` (an unenrolled workspace) leaves the envelope byte-identical.
    permission_block: str | None = None,
    # Layer 3 — host-disk hygiene: the observed facts a wake carries into its
    # check-in. ``None`` (no facts supplied) leaves the envelope byte-identical.
    host_disk: HostDisk | None = None,
) -> dict:
    """Render the canonical 4-layer brief. See the module docstring for the layers.

    Scope selection: any coordinating ``role`` (``lead``, ``orchestrator``,
    ``manager``) with ``lane`` renders lane scope; otherwise ``project`` +
    ``task`` renders worker scope and **fails closed** — an unmet dependency, a
    held card or a dirty worktree returns ``{"ok": False, "refused": True,
    "reasons": [...]}`` unless the matching ``allow_*`` switch is set. With
    neither, ``reference_docs`` renders a bare list of paths.

    Execution context: when ``context`` is an :class:`ExecutionContext`, the
    scope carries that run's scoped policy. A ``lead``/``orchestrator``/
    ``manager`` brief gains a **Per-Project Execution Policies** breakdown naming
    each project's exact ``dispatch_mode`` (and which projects ride the trusted
    dispatcher entrypoint), ``template``, ``branch_policy``, ``pr_base`` and
    accumulated holds; every matching ``when:`` clause in ``role_bindings`` is
    rendered (a project-scoped clause under its own project); and each continuing
    role carries its check-in contract. A programmatic project or lane with no
    trusted ``dispatcher_command`` **fails closed**
    (``"missing_dispatcher_command"``) rather than hand-picking one card.

    Routing: route → model, effort, transport and intent are read from the
    routing document named by ``routing`` (an already-loaded document or YAML
    text), else ``routing_path``, else ``OTTO_MODEL_ROUTING``, else
    ``<workspace|otto_dir>/model-routing.yaml``, else the operator's
    ``~/.omp/agent/model-routing.yaml``. With none of those, the model is
    reported as unbound rather than invented. An explicit ``model`` always
    wins, so a caller may pin one concrete id. A caller that already froze the
    decision passes ``binding`` instead: the brief then renders that binding's
    own ``role`` and ``model`` directly, so it can never drift from the
    appointment and the delivery command drawn from the same decision.

    Cross-project dependencies: a ``Depends on`` entry ``<project>:<card>`` is
    resolved against the producer project's ``tasks.md`` (under
    ``projects_root``, or supplied directly in ``producer_tasks``) and its
    commit's presence on ``pr_base`` (via ``git merge-base --is-ancestor``,
    using ``repo_dir``). A producer card ticked ``[x]`` whose commit is not yet
    on the consumer's integration base fails closed
    (``"dependency_not_on_integration_base"``) unless ``allow_unmet_deps`` is
    set. ``cross_dep_commits`` maps ``"<project>:<card>"`` (or bare ``"<card>"``)
    to a SHA when it is not written into the producer's ``tasks.md``.

    Task event refs: a worker or reviewer brief reads ``refs/otto/tasks/<project>``
    (and each cross-project producer's) from the remote the planning
    ``otto.toml`` above ``projects_root`` declares, ``origin`` without one, or
    the local ref with ``[task_events] local = true``; an unavailable remote
    refuses. Recorded completion, route override, hold, claim and board link
    overlay the ``tasks.md`` rows (see :mod:`otto.task_events`); a held card
    fails closed unless ``override_hold``.

    The renderer writes nothing, not even a ref (a read may fetch objects):
    identical inputs, including those events, give an identical brief and an
    identical :func:`brief_sha256`.
    """
    if role is None:
        # The declared default role, resolved from the pack on demand rather
        # than installed at import (RS3 finding 5).
        role = _context.DEFAULT_BRIEF_ROLE
    routing_table = _routing.optional_routing(routing=routing, path=routing_path,
                                              workspace=workspace or otto_dir, env=env)
    if binding is not None:
        # A frozen decision: render straight from it rather than resolving the
        # route a second time, so the brief can never disagree with the
        # appointment or the delivered command about route, model or effort.
        resolved_route = str(binding["role"])
        resolved_model = str(binding["model"])
    else:
        try:
            resolved = _routing.resolve_route(
                route, role=role, model=model, routing=routing_table,
                path=routing_path, workspace=workspace or otto_dir, env=env)
        except FileNotFoundError:
            # No routing document anywhere: report the binding as unbound instead
            # of naming a model that no workspace accepted. An unknown route still
            # raises, because that is a real configuration error.
            resolved_route = route or _derived_ladder("DEFAULT_ROUTE_BY_ROLE").get(role, "")
            resolved_model = str(model) if model else ""
        else:
            # The label the file chose (``defaults_by_role`` → ``default_route``).
            resolved_route = resolved["role"]
            resolved_model = resolved["model"]
    resolved_repo = repo or _repo_from_ref(lead_board) or _repo_from_ref(board)
    # A declared lane role with a lane gets lane scope; a spawn that passes
    # reference_docs keeps the bare reference view unless the ladder declares the
    # role ``lane_always`` (both facts live in the pack, never here).
    is_lane = bool(lane and lane_scope_for(role, reference_docs=reference_docs))
    if plan_text is None and project and not is_lane:
        plan_text = _read_text(_project_path(projects_root, project, "plan.md"))
    branch_policy, pr_base = resolve_pr_base(
        branch_policy=branch_policy, pr_base=pr_base,
        project=None if is_lane else project, plan_text=plan_text,
        lane=lane if is_lane else None,
    )

    role_posture, customizations = _render_layer_role_posture(
        role, resolved_route, role_text, posture_text, customization_files,
    )

    reasons: list[str] = []
    task_info: dict | None = None
    events_root = None

    if is_lane:
        scope = _orchestrator_scope(
            lane=lane, board=board, lead_board=lead_board, release=release,
            lane_brief=lane_brief, projects=list(projects), focus=list(focus),
            owner_holds=list(owner_holds), role=role, model=resolved_model,
            otto_dir=otto_dir, context_path=context_path, lane_role=lane_role,
            pr_base=pr_base, branch_policy=branch_policy, commands=commands,
            routing=routing_table, role_guidance=role_guidance,
        )
    elif project and task:
        if tasks_text is None:
            tasks_text = _read_text(_project_path(projects_root, project, "tasks.md"))
        tasks = parse_tasks_table(tasks_text or "")
        try:
            events_root, events_remote = _task_event_home(projects_root)
        except (OSError, ValueError) as exc:
            events_remote = None
            reasons.append(f"task event destination cannot be read: {exc}")
        scope, task_info, scope_reasons = _worker_scope(
            projects_root=projects_root, project=project, task=task, lane=lane,
            lane_brief=lane_brief, tasks=tasks, held_cards=held_cards,
            allow_unmet_deps=allow_unmet_deps, override_hold=override_hold,
            worktree=worktree, allow_dirty=allow_dirty, repo_dir=repo_dir,
            integration_base=pr_base, cross_dep_commits=cross_dep_commits,
            producer_tasks=producer_tasks, events_remote=events_remote,
        )
        reasons += scope_reasons
    elif reference_docs is not None:
        scope = _reference_scope(reference_docs, role=role, lane=lane, board=board)
    else:
        reasons.append(
            "brief needs a lane (orchestrator) or a project + task card (worker/reviewer)")
        scope = "## Scope\n\n_(no lane and no project/task given)_\n"

    if context is not None:
        # Fail closed before rendering: a programmatic scope with no trusted
        # dispatcher entrypoint must never silently fall back to hand-picking.
        if context.missing_dispatcher():
            reasons.append("missing_dispatcher_command")
        scope = (scope.rstrip("\n") + "\n\n"
                 + _render_context_scope(role=role, context=context,
                                         role_bindings=role_bindings,
                                         lane=lane, otto_dir=otto_dir))

    rubric = None
    if carries_release_rubric(role):
        rubric = build_lead_rubric(
            workspace=otto_dir, target=str(release or lane or otto_dir),
            release=str(release or ""), page=release_page,
            holds=owner_holds, cadence=cadence or _context.RELEASE_RUBRIC_CADENCE)
        scope = (scope.rstrip("\n") + "\n\n"
                 + render_lead_rubric(
                     rubric, schedule_template=(commands or {}).get("schedule_add")))
    if reasons:
        return {"ok": False, "refused": True, "brief": None, "brief_sha256": None,
                "reasons": reasons, "role": role, "route": resolved_route,
                "model": resolved_model, "branch_policy": branch_policy,
                "pr_base": pr_base, "task": task_info,
                "customizations_applied": customizations, "layers": None,
                "execution_context": _context_summary(context),
                "lead_rubric": None}

    rulings = _parse_lead_rulings(lead_comments, header_parser=header_parser)

    inbox_url = inbox_board_url or board or ""
    inbox_view, render_inbox = _inbox_renderers()
    if inbox_messages is not None and inbox_store is not None:
        # The live path: build the rows from the board read through the one
        # projection (``inbox_view`` -> ``project_inbox``), so a resolved ask is
        # dropped and the ordering is the projection's own, not the caller's.
        inbox_block = inbox_view(
            inbox_messages, inbox_store, role=inbox_role or role,
            session=inbox_session or "", generation=inbox_generation,
            board_url=inbox_url, now=inbox_now,
            reply_windows=inbox_reply_windows)
    else:
        inbox_block = render_inbox(inbox_rows, board_url=inbox_url,
                                   readable=inbox_readable, now=inbox_now)

    envelope = _render_layer_envelope(
        role=role, route=resolved_route, worktree=worktree, branch=branch,
        repo_dir=repo_dir, base_sha=base_sha, standing_grant=standing_grant,
        lead_board=lead_board, rulings=rulings, board=board, lane=lane,
        model=resolved_model, commands=commands, run_id=run_id,
        directory_rows=directory, delivery_state=delivery_state, held=held_check_ins,
        inbox_block=inbox_block, permission_block=permission_block,
        host_disk=host_disk,
    )
    contract = _render_layer_contract(
        role=role, route=resolved_route, test_cmd=test_cmd, repo=resolved_repo,
        board=board, lead_board=lead_board, lane=lane,
        pr_base=pr_base, branch_policy=branch_policy, worker=authors_card(role),
        project=project, task=task, events_root=events_root, commands=commands,
    )

    layers = {
        "role_posture": role_posture,
        "scope": scope,
        "envelope": envelope,
        "contract": contract,
    }
    brief = "\n".join(
        part
        for name in LAYERS
        for part in (f"# {LAYER_TITLES[name]}", "", layers[name].rstrip("\n"), "")
    ) + "\n"

    return {
        "ok": True,
        "refused": False,
        "brief": brief,
        "brief_sha256": brief_sha256(brief),
        "role": role,
        "route": resolved_route,
        "model": resolved_model,
        "branch_policy": branch_policy,
        "pr_base": pr_base,
        "task": task_info,
        "customizations_applied": customizations,
        "layers": layers,
        "execution_context": _context_summary(context),
        "lead_rubric": rubric,
        "directory": list(directory or ()),
        "held_check_ins": dedupe_held_check_ins(held_check_ins),
        "inbox": inbox_block,
    }
