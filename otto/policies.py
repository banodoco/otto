"""Declared branch policies, the trusted-``main`` pull-request base check, the
one attribution rule every report reader shares, and the ref-only reader for
the tool trust grant.

A workspace declares, once, which base branch each project's pull requests must
target. The declaration is read only from a trusted ref (``origin/main`` or a
supplied trusted checkout root), never from the untrusted pull-request head: a
branch that rewrites its own policy cannot widen the base it is held to. Every
input that cannot be read is refused rather than defaulted - an unknown project,
a missing or malformed declaration and a diff that edits the declaration itself
all fail closed.

The same trusted-ref shape carries the tool trust grant (pack contract §4):
:func:`read_source_trust` reads ``.otto/trust.toml`` **only** from the immutable
Git object, so a session that edits the grant in its own checkout - or moves the
local ref its checkout calls ``origin/main`` - resolves the committed answer and
never its own working tree. What the grant *means* for execution is decided by
``otto/tool_runner.py``; this module only proves the bytes came from Git.

Pure standard library; the only Otto import is the existing root-anchored
matcher, so this module adds no second glob.

Declare the policy in ``.otto/branch-policy.toml``::

    schema = 1
    trunk = "main"

    [default]
    kind = "direct-to-main"

    [projects.alpha]
    kind = "project-branch"          # base: project/alpha

    [projects.release-2]
    kind = "release-train"
    release = 2
    plan = 3                          # base: release/2/plan-03

    [projects.hotfix]
    kind = "release-train"
    pattern = "release/9/plan-*"      # base: any matching branch

    [aliases]                         # branch patterns that name a project
    "feat/search-*" = "alpha"         # (report attribution only, never a base)

A ``task/<project>/…`` head names that project unless another project's own
declared base already claims the pull request. A ``release/<N>/plan-<NN>…`` head
names the one project numbered ``NN`` unless a declared base names that head,
however many projects share the branch it targets.

Invoke it without the ``otto`` command surface::

    python3 -m otto.policies check-pr --project alpha --base project/alpha \\
        --policy-ref origin/main
"""
from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path, PurePosixPath
from types import MappingProxyType
import argparse
import json
import re
import subprocess
import sys
import tomllib

from . import exits
from .core.documents import matches as _matches


DEFAULT_POLICY_PATH = ".otto/branch-policy.toml"
DEFAULT_POLICY_REF = "origin/main"
TRUNK = "main"

#: The tool trust grant (pack contract §4). ``otto/tool_runner.py`` owns what a
#: grant *means*; this module owns only the ref-only read of its bytes.
DEFAULT_TRUST_PATH = ".otto/trust.toml"

DIRECT_TO_MAIN = "direct-to-main"
PROJECT_BRANCH = "project-branch"
RELEASE_TRAIN = "release-train"
POLICY_KINDS = (DIRECT_TO_MAIN, PROJECT_BRANCH, RELEASE_TRAIN)

SCHEMA = 1

_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
#: A release's plan branch, ``release/<N>/plan-<NN>[-<suffix>]``.
_RELEASE_PLAN = re.compile(r"release/\d+/plan-(\d+)(?:-[^/]*)?")
_NUMBERED_PROJECT = re.compile(r"project:(\d+)(?:-|$)")


class PolicyError(ValueError):
    """A declaration that cannot be trusted is refused, never defaulted."""


class PolicyMissing(PolicyError):
    """The trusted source declares no policy at all, as opposed to an unreadable one."""


def _branch_name(value, label):
    """Reject a ref git itself would refuse, so a verdict never rests on one."""
    if (not isinstance(value, str) or not value or value != value.strip()
            or value.startswith(("-", "/")) or value.endswith(("/", ".lock"))
            or "//" in value or ".." in value or "@{" in value
            or any(c in value for c in " \t\n\r~^:?*[\\")
            or any(ord(c) < 32 or ord(c) == 127 for c in value)):
        raise PolicyError(f"{label} is not a valid branch name: {value!r}")
    return value


def _slug(value, label):
    if not isinstance(value, str) or not _SLUG.fullmatch(value):
        raise PolicyError(f"{label} must be a lowercase kebab-case slug: {value!r}")
    return value


def _positive_int(value, label):
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise PolicyError(f"{label} must be a positive whole number: {value!r}")
    return value


def _pattern(value, label):
    if (not isinstance(value, str) or not value or value.startswith("/")
            or value.endswith("/") or "//" in value or ".." in value
            or any(ord(c) < 32 or ord(c) == 127 for c in value)):
        raise PolicyError(f"{label} is not a valid branch pattern: {value!r}")
    return value


@lru_cache(maxsize=32768)
def _branch_matches(branch: str, pattern: str) -> bool:
    """Share only the pure glob result. Each read still loads its own trusted policy."""
    return _matches(PurePosixPath(branch), pattern)


@dataclass(frozen=True)
class BranchPolicy:
    """One project's declared base branch.

    ``base`` is the exact branch for a literal policy, or the glob pattern for a
    ``release-train`` that configured one. ``matches`` is the single place a
    base is decided, so the caller cannot drift from the declaration.
    """
    kind: str
    base: str
    slug: str | None = None
    release: int | None = None
    plan: int | None = None
    pattern: str | None = None

    def matches(self, base_ref: str) -> bool:
        if self.pattern is not None:
            return _branch_matches(base_ref, self.pattern)
        return base_ref == self.base


@dataclass(frozen=True)
class BranchPolicySet:
    """A whole declaration: the trunk, an optional default, named projects and
    ``aliases``, branch patterns that name a project by another word."""
    trunk: str
    default: BranchPolicy | None
    projects: Mapping[str, BranchPolicy]
    aliases: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))

    def alias_for(self, branch: str) -> str | None:
        """The one project the aliases give ``branch``; ``None`` if none or several."""
        named = {slug for pattern, slug in self.aliases.items()
                 if _branch_matches(branch, pattern)}
        return named.pop() if len(named) == 1 else None

    def resolve(self, project_slug):
        """The concrete policy for ``project_slug``, or a refusal when none exists."""
        slug = _slug(project_slug, "project_slug")
        policy = self.policy_for(slug)
        if policy is None:
            raise PolicyError(
                f"no declared policy for project {slug!r} and no default: refusing rather than guessing")
        return slug, policy

    def policy_for(self, slug):
        """``resolve`` for readers that report rather than refuse: ``None`` when undeclared.

        A ``project-branch`` with no slug is a template: a ``[default]`` entry
        that gives every unnamed project the base ``project/<slug>``.
        """
        policy = self.projects.get(slug) or self.default
        if policy is not None and policy.kind == PROJECT_BRANCH and policy.slug is None:
            return BranchPolicy(PROJECT_BRANCH, f"project/{slug}", slug=slug)
        return policy

    def integrates(self, branch: str) -> bool:
        """Whether ``branch`` is a declared integration base other than the trunk.

        This says a merge into it is legitimate, not whose it is: several
        projects may share one base (see :func:`claimants`).
        """
        if branch == self.trunk:
            return False
        if any(policy.matches(branch) for policy in self.projects.values()):
            return True
        if self.default is None:
            return False
        if self.default.kind == PROJECT_BRANCH and self.default.slug is None:
            prefix, _, slug = branch.partition("/")
            return prefix == "project" and slug not in self.projects and bool(_SLUG.fullmatch(slug))
        return self.default.matches(branch)


def branch_in_scope(branch: str, slug: str) -> bool:
    """Whether ``branch`` names ``slug`` by the conventions a workspace writes.

    The scope itself, or a lane, project, records or review branch under it: a
    project's records branch and its reviews are its own work even though the
    card they carry lives on the task event ref, not in the branch name.
    """
    branch = branch.removeprefix("refs/heads/")
    return bool(slug) and any(branch == prefix or branch.startswith(prefix + "/")
                              for prefix in (slug, f"lane/{slug}", f"project/{slug}",
                                             f"records/{slug}", f"review/{slug}"))


def numbered_project(scopes, number: int) -> str | None:
    """The one ``project:<number>[-…]`` among ``scopes``; ``None`` when none or several are."""
    found = [scope for scope in scopes
             if (match := _NUMBERED_PROJECT.match(scope)) and int(match[1]) == number]
    return found[0] if len(found) == 1 else None


def plan_project(branch: str, scopes) -> str | None:
    """The one project of ``scopes`` whose number the plan branch ``branch`` carries."""
    found = _RELEASE_PLAN.fullmatch(branch.removeprefix("refs/heads/"))
    return numbered_project(scopes, int(found[1])) if found else None


def claimants(policies: BranchPolicySet | None, scopes, base: str, head: str, *,
              local: bool = True) -> tuple[str, ...]:
    """Which of ``scopes`` (``project:x``, ``lane:y``) a pull request's branches name.

    The one precedence every reader uses. A project's declared integration base
    claims a pull request by its base or head; a claim several projects share is
    narrowed by the head. A head on a numbered plan branch names that plan's
    project over any shared base; ``local=False`` (a fork's head) ignores that
    number. With no declared claim the head's slug prefix decides. One entry is
    attribution, several are shared (attributed to no one of them), none is
    unassigned. Titles are never read.
    """
    declared, by_head = [], []
    if policies is not None:
        for scope in scopes:
            kind, _, slug = scope.partition(":")
            policy = policies.policy_for(slug) if kind == "project" else None
            if policy is None or policy.base == policies.trunk:
                continue
            if policy.matches(head):
                by_head.append(scope)
                declared.append(scope)
            elif policy.matches(base):
                declared.append(scope)
    if len(declared) == 1:
        return tuple(declared)
    kind, _, rest = head.removeprefix("refs/heads/").partition("/")
    task_project = "project:" + rest.partition("/")[0]
    if kind == "task" and "/" in rest and task_project in scopes:
        return (task_project,)
    if local and not by_head and (planned := plan_project(head, scopes)):
        return (planned,)
    named = [scope for scope in scopes if branch_in_scope(head, scope.partition(":")[2])]
    if declared:
        return tuple(by_head or [scope for scope in declared if scope in named] or declared)
    return tuple(named)


def resolve_project_lane(project_scope: str, *, release_scope: str | None = None,
                         lane_projects: Mapping[str, Collection[str]],
                         release_lanes: Mapping[str, Collection[str]],
                         active_lanes: Collection[str]) -> str | None:
    """The lane that work of ``project_scope`` belongs to; ``None`` when no one lane does.

    ``release_scope`` is the work's own release, when it names one: a lane of it
    that carries the project wins, finished or not. Otherwise only
    ``active_lanes`` (those not retired, closed or yet to start) count. None or
    several of them name no lane: one is never picked by name.
    """
    carrying = [lane for lane, projects in lane_projects.items() if project_scope in projects]
    if release_scope:
        released = release_lanes.get(release_scope, ())
        if within := [lane for lane in carrying if lane in released]:
            if len(within) == 1:
                return within[0]
            carrying = within
    active = [lane for lane in carrying if lane in active_lanes]
    return active[0] if len(active) == 1 else None


def _policy(entry, label, key_slug, trunk):
    if not isinstance(entry, dict):
        raise PolicyError(f"{label} policy must be a table")
    unknown = set(entry) - {"kind", "slug", "release", "plan", "pattern"}
    if unknown:
        raise PolicyError(f"{label}: unknown policy field {sorted(unknown)[0]!r}")
    kind = entry.get("kind")
    if kind not in POLICY_KINDS:
        raise PolicyError(f"{label}: kind must be one of {', '.join(POLICY_KINDS)}")
    if kind == DIRECT_TO_MAIN:
        if set(entry) - {"kind"}:
            raise PolicyError(f"{label}: direct-to-main names only its kind")
        return BranchPolicy(kind, trunk)
    if kind == PROJECT_BRANCH:
        if set(entry) - {"kind", "slug"}:
            raise PolicyError(f"{label}: project-branch names only a slug")
        if "slug" in entry:
            slug = _slug(entry["slug"], f"{label}.slug")
            if key_slug is not None and slug != key_slug:
                raise PolicyError(f"{label}: slug {slug!r} disagrees with its project key {key_slug!r}")
        elif key_slug is not None:
            slug = key_slug
        else:
            slug = None  # a default template; the base is derived from the project
        return BranchPolicy(kind, f"project/{slug}" if slug else "project/*", slug=slug)
    # release-train: a configured pattern, or an exact release/plan pair.
    if set(entry) - {"kind", "release", "plan", "pattern"}:
        raise PolicyError(f"{label}: release-train names only release, plan or pattern")
    if "pattern" in entry:
        if set(entry) & {"release", "plan"}:
            raise PolicyError(f"{label}: release-train names a pattern or a release and plan, not both")
        pattern = _pattern(entry["pattern"], f"{label}.pattern")
        return BranchPolicy(kind, pattern, pattern=pattern)
    if "release" not in entry or "plan" not in entry:
        raise PolicyError(f"{label}: release-train needs a release and a plan, or a pattern")
    release = _positive_int(entry["release"], f"{label}.release")
    plan = _positive_int(entry["plan"], f"{label}.plan")
    return BranchPolicy(kind, f"release/{release}/plan-{plan:02d}", release=release, plan=plan)


def parse_policy(data) -> BranchPolicySet:
    """Read a declaration table, refusing anything unknown or malformed."""
    if not isinstance(data, dict):
        raise PolicyError("branch policy must be a TOML table")
    unknown = set(data) - {"schema", "trunk", "default", "projects", "aliases"}
    if unknown:
        raise PolicyError(f"unknown branch policy field: {sorted(unknown)[0]!r}")
    if data.get("schema", SCHEMA) != SCHEMA:
        raise PolicyError(f"unsupported branch policy schema: {data.get('schema')!r}")
    trunk = _branch_name(data.get("trunk", TRUNK), "trunk")
    default = _policy(data["default"], "default", None, trunk) if "default" in data else None
    raw_projects = data.get("projects", {})
    if not isinstance(raw_projects, dict):
        raise PolicyError("projects must be a table of project slug to policy")
    projects = {}
    for key, entry in raw_projects.items():
        slug = _slug(key, "project slug")
        projects[slug] = _policy(entry, f"projects.{key}", slug, trunk)
    raw_aliases = data.get("aliases", {})
    if not isinstance(raw_aliases, dict):
        raise PolicyError("aliases must be a table of branch pattern to project slug")
    aliases = {_pattern(pattern, "alias"): _slug(slug, f"aliases.{pattern}")
               for pattern, slug in raw_aliases.items()}
    return BranchPolicySet(trunk, default, MappingProxyType(projects), MappingProxyType(aliases))


def policy_path(value=DEFAULT_POLICY_PATH) -> str:
    """Bind a caller-supplied declaration path to a safe checkout-relative one."""
    posix = PurePosixPath(str(value))
    if (not posix.parts or posix.is_absolute() or posix.as_posix() != str(value)
            or any(part in (".", "..", ".git") for part in posix.parts)):
        raise PolicyError(f"unsafe branch policy path: {value!r}")
    return posix.as_posix()


def _git(root, *args):
    try:
        result = subprocess.run(["git", "-C", str(root), *args],
                                capture_output=True, text=True, check=False)
    except (FileNotFoundError, OSError) as exc:
        raise PolicyError("git is required to read a trusted branch policy") from exc
    if result.returncode:
        detail = result.stderr.strip() or f"exit {result.returncode}"
        raise PolicyError(f"cannot read the trusted branch policy ({' '.join(args)}): {detail}")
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


def read_source_policy(source, *, repo=None, path=DEFAULT_POLICY_PATH):
    """Return ``(text, commit)`` read from a trusted root or git ref.

    ``source`` is a trusted checkout root (an existing directory, read from
    disk) or a git ref such as ``origin/main`` (read with ``git show``,
    relative to ``repo``). The pull-request head is never consulted: that is
    the whole point of the mechanism.
    """
    path = policy_path(path)
    root = _as_root(source)
    if root is not None:
        target = root / path
        try:
            text = target.read_text(encoding="utf-8")
        except FileNotFoundError as exc:
            raise PolicyMissing(f"trusted branch policy is missing at {target}") from exc
        except (OSError, UnicodeError) as exc:
            raise PolicyError(f"trusted branch policy cannot be read at {target}: {exc}") from exc
        return text, _git(root, "rev-parse", "HEAD").strip()
    ref = str(source)
    base = _as_root(repo) if repo is not None else Path.cwd()
    if base is None:
        raise PolicyError(f"cannot read trusted ref {ref!r}: repository root {repo!r} is not a directory")
    try:
        text = _git(base, "show", f"{ref}:{path}")
    except PolicyError as exc:
        if "does not exist in" in str(exc) or "exists on disk, but not in" in str(exc):
            raise PolicyMissing(f"trusted branch policy is missing at {ref}:{path}") from exc
        raise
    return text, _git(base, "rev-parse", f"{ref}^{{commit}}").strip()


def load_policy(source, *, repo=None, path=DEFAULT_POLICY_PATH):
    """Parse the declaration read from the trusted root or ref."""
    text, policy_commit = read_source_policy(source, repo=repo, path=path)
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise PolicyError(f"trusted branch policy is not valid TOML: {exc}") from exc
    return parse_policy(data), policy_commit


def _resolves(root, ref):
    try:
        _git(root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
    except PolicyError:
        return False
    return True


def trusted_policies(root, *, path=DEFAULT_POLICY_PATH) -> BranchPolicySet | None:
    """The declaration governing the workspace at ``root``, as committed on the trusted ref.

    The ref is ``origin/main``, or the remote's default branch where there is no
    ``main``. ``None`` when that ref declares no policy. The working tree never
    supplies one: a declaration sitting there with no readable trusted ref is
    refused rather than applied or silently dropped.
    """
    root, path = Path(root), policy_path(path)
    ref = next((ref for ref in (DEFAULT_POLICY_REF, "origin/HEAD") if _resolves(root, ref)), None)
    if ref is None:
        if (root / path).is_file():
            raise PolicyError(f"{path} cannot be trusted: no {DEFAULT_POLICY_REF} to read it from")
        return None
    prefix = _git(root, "rev-parse", "--show-prefix").strip()
    try:
        return load_policy(ref, repo=root, path=prefix + path)[0]
    except PolicyMissing:
        return None


def read_source_trust(source, *, repo=None, path=DEFAULT_TRUST_PATH):
    """Return ``(text, commit)`` for the tool trust grant, read only from Git.

    ``.otto/trust.toml`` is **ref-only** (pack contract §4): the grant is the
    one fact that authorizes running a pack's code, so it is read from the
    immutable Git object and never from the working tree of the checkout asking.
    A dirty tree, or a checkout whose own ``origin/main`` was moved, therefore
    resolves the committed answer rather than the session's own edit.

    ``source`` is a git ref such as ``origin/main`` (relative to ``repo``, or
    the current directory) or a checkout root, which is resolved to its
    committed ``HEAD`` OID first; either way the bytes come from ``git show``.
    """
    path = policy_path(path)
    root = _as_root(source)
    if root is not None:
        base, commit = root, _git(root, "rev-parse", "HEAD").strip()
    else:
        ref = str(source)
        base = _as_root(repo) if repo is not None else Path.cwd()
        if base is None:
            raise PolicyError(
                f"cannot read trusted ref {ref!r}: repository root {repo!r} is not a directory")
        commit = _git(base, "rev-parse", f"{ref}^{{commit}}").strip()
    try:
        text = _git(base, "show", f"{commit}:{path}")
    except PolicyError as exc:
        if "does not exist in" in str(exc) or "exists on disk, but not in" in str(exc):
            raise PolicyError(f"trusted tool trust grant is missing at {commit}:{path}") from exc
        raise
    return text, commit


def _touches_policy(changed_files, path):
    return any(_matches(PurePosixPath(str(change).strip()), path)
               for change in (changed_files or ()))


def check_pr_base(source, project_slug, base_ref, head_ref=None,
                  changed_files=(), *, repo=None, path=DEFAULT_POLICY_PATH):
    """Verify a pull-request base against the policy declared on trusted ``main``.

    ``source`` is a trusted checkout root or a git ref; the declaration is read
    only from there, so a head branch that rewrites its own policy cannot change
    the base it is held to. The verdict carries the declaration's ``trusted_sha``
    (the commit it was read from). A refusal is the returned verdict, never an
    exception, so the caller can print it verbatim.
    """
    def verdict(ok, reason, *, policy=None, expected=None, policy_commit="", tampered=False):
        return {"ok": ok, "policy": policy, "expected_base": expected,
                "actual_base": base_ref, "reason": reason, "trusted_sha": policy_commit,
                "project": project_slug, "head_ref": head_ref, "tampered": tampered}

    try:
        path = policy_path(path)
        policies, policy_commit = load_policy(source, repo=repo, path=path)
        slug, policy = policies.resolve(project_slug)
    except PolicyError as exc:
        return verdict(False, str(exc))
    if _touches_policy(changed_files, path):
        return verdict(False, f"pull request modifies the trusted branch policy {path}",
                       policy=policy.kind, expected=policy.base, policy_commit=policy_commit,
                       tampered=True)
    try:
        _branch_name(base_ref, "base_ref")
    except PolicyError as exc:
        return verdict(False, str(exc), policy=policy.kind, expected=policy.base,
                       policy_commit=policy_commit)
    if not policy.matches(base_ref):
        return verdict(False,
                       f"base {base_ref!r} does not match the declared {policy.kind} base "
                       f"{policy.base!r} for project {slug!r}",
                       policy=policy.kind, expected=policy.base, policy_commit=policy_commit)
    return verdict(True, f"{slug}: base {base_ref!r} matches the declared {policy.kind} base",
                   policy=policy.kind, expected=policy.base, policy_commit=policy_commit)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m otto.policies",
        description="Resolve a declared branch policy from trusted `main` and check a pull-request base.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check-pr", help="check a pull-request base against the trusted policy")
    check.add_argument("--project", required=True, help="project slug whose policy applies")
    check.add_argument("--base", dest="base_ref", required=True, help="the pull request's base branch")
    check.add_argument("--head", dest="head_ref", help="the pull request's head branch, for the record")
    check.add_argument("--repo", type=Path, help="repository to read the trusted ref from (default: cwd)")
    check.add_argument("--policy-ref", default=DEFAULT_POLICY_REF,
                       help=f"trusted ref the policy is read from (default: {DEFAULT_POLICY_REF})")
    check.add_argument("--policy-root", type=Path,
                       help="trusted checkout root; overrides --policy-ref")
    check.add_argument("--policy-path", default=DEFAULT_POLICY_PATH, metavar="PATH",
                       help=f"checkout-relative declaration path (default: {DEFAULT_POLICY_PATH})")
    check.add_argument("--changed-file", action="append", default=[], metavar="PATH",
                       help="a path in the pull-request diff; repeat as needed")
    return parser


def main(argv=None) -> int:
    """Entry point: print the verdict as JSON, exit 0 on a pass and 2 on a refusal."""
    args = _parser().parse_args(argv)
    source = args.policy_root if args.policy_root is not None else args.policy_ref
    try:
        result = check_pr_base(source, args.project, args.base_ref, args.head_ref,
                               args.changed_file, repo=args.repo, path=args.policy_path)
    except PolicyError as exc:
        result = {"ok": False, "reason": str(exc), "actual_base": args.base_ref,
                  "project": args.project}
    print(json.dumps(result, sort_keys=True))
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    exits.run(main)
