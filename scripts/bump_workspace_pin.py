#!/usr/bin/env python3
"""Decide and prepare one workspace's Otto pin move for ``otto-pin-bump.yml``.

This script never holds a write token: ``prepare`` reads GitHub and the two
side-by-side checkouts, edits the workspace's ``otto.toml``, runs the caller's
``prove`` command without any token, and writes a plan plus a binary patch. The
workflow's publish job does every push, pull request and merge.

    prepare        select a target, edit the pin, prove it, write the plan
    check-state    judge named check runs (JSON on stdin) for the merge gate
                   with run attribution when HEAD_SHA and GITHUB_REPOSITORY are set
    checks-failed  rewrite a plan's title and body after those checks fail
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from otto.bootstrap import pin_instructions  # noqa: E402
from otto.config import set_declaration_value  # noqa: E402
from otto.core.declaration_text import parse_declaration  # noqa: E402

OTTO_REPO = "banodoco/otto"
#: Otto's required checks on ``main``. ``check (pinned)`` and ``review-limits``
#: are deliberately absent: neither says whether this commit works.
REQUIRED_CHECKS = ("unittest (3.11)", "unittest (3.13)", "check (source)")
BRANCH = "chore/otto-pin-bump"
TRAILER = "Otto-Pin-Bump"
HOLD_FILE = ".otto/pin-hold"
BLOCKED_LABEL = "otto-pin-blocked"
#: How far back from ``main`` target selection looks for a fully green commit.
MAX_CANDIDATES = 100
MAX_OUTPUT = 30_000
PROVE_TIMEOUT = 30 * 60

_SHA = re.compile(r"[0-9a-f]{40}")
_REPOSITORY = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/(?!\.{1,2}$)[A-Za-z0-9_.-]+")
_IN_PROGRESS = ("queued", "in_progress", "waiting", "pending", "requested")
_MARKER = re.compile(r"<!-- otto-pin-bump (\{.*?\}) -->")
#: Never visible to the prove command: credentials, and the runner files a
#: command could use to steer later workflow steps.
_SECRET_ENV = re.compile(r"TOKEN|SECRET|PRIVATE_KEY|PASSWORD|^ACTIONS_|"
                         r"^GITHUB_(ENV|PATH|OUTPUT|STATE|STEP_SUMMARY)$")


class PinBumpError(Exception):
    """The automation cannot proceed; the workflow run goes red."""


def git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if check and result.returncode != 0:
        raise PinBumpError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result


def is_ancestor(repo: Path, older: str, newer: str) -> bool:
    return git(repo, "merge-base", "--is-ancestor", older, newer, check=False).returncode == 0


class GitHub:
    """Read-only REST access; tests substitute any object with ``get``."""

    def __init__(self, token: str | None):
        self.token = token

    def get(self, path: str):
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        request = urllib.request.Request("https://api.github.com" + path, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.load(response)
        except urllib.error.URLError as exc:
            raise PinBumpError(f"GitHub read {path} failed: {exc}") from exc


def check_runs(github, repo: str, sha: str) -> list[dict]:
    runs: list[dict] = []
    page = 1
    while True:
        body = github.get(f"/repos/{repo}/commits/{sha}/check-runs"
                          f"?filter=latest&per_page=100&page={page}")
        runs += body["check_runs"]
        if not body["check_runs"] or len(runs) >= body["total_count"]:
            return runs
        page += 1


def latest_runs(runs: list[dict], names) -> dict[str, dict]:
    """The newest run of each named check, ignoring runs that never judged it."""
    latest: dict[str, dict] = {}
    for run in runs:
        name = run["name"]
        if name not in names or run.get("conclusion") in ("cancelled", "stale", "action_required"):
            continue
        if name not in latest or run["id"] > latest[name]["id"]:
            latest[name] = run
    return latest


def check_state(runs: list[dict], names) -> tuple[str, list[str]]:
    """``success``, ``failure`` (with the failed names) or ``pending``."""
    latest = latest_runs(runs, names)
    failed = [name for name in names if name in latest and latest[name]["status"] == "completed"
              and latest[name]["conclusion"] != "success"]
    if failed:
        return "failure", failed
    if all(name in latest and latest[name]["status"] == "completed" for name in names):
        return "success", []
    return "pending", []


def _workflow_runs(github, repository, head, suites):
    """Prove the workflow and ordering of the candidate Actions run IDs."""
    remaining = set(suites)
    resolved = {}
    order = set()
    page = 1
    while remaining:
        body = github.get(f"/repos/{repository}/actions/runs?head_sha={head}"
                          f"&per_page=100&page={page}")
        rows = body.get("workflow_runs") if isinstance(body, dict) else None
        if not isinstance(rows, list) or not rows:
            break
        for row in rows:
            if not isinstance(row, dict) or type(row.get("id")) is not int:
                raise PinBumpError("invalid workflow metadata in Actions run list")
            run_id = row.get("id")
            if run_id not in remaining:
                continue
            workflow, number = row.get("workflow_id"), row.get("run_number")
            if (row.get("head_sha") != head or type(row.get("check_suite_id")) is not int
                    or row["check_suite_id"] != suites[run_id]
                    or type(workflow) is not int or workflow <= 0
                    or type(number) is not int or number <= 0):
                raise PinBumpError(f"cannot verify workflow metadata for Actions run {run_id}")
            if (workflow, number) in order:
                raise PinBumpError(f"conflicting run numbers for workflow {workflow}")
            order.add((workflow, number))
            resolved[run_id] = (workflow, number)
            remaining.remove(run_id)
        if len(rows) < 100:
            break
        page += 1
    if remaining:
        raise PinBumpError(f"cannot find workflow metadata for Actions runs {sorted(remaining)}")
    return resolved


def waiter_check_state(runs, names, *, github, repository, head):
    """Use one Actions run per required workflow on the exact bump head."""
    if not _REPOSITORY.fullmatch(repository or "") or not _SHA.fullmatch(head or ""):
        raise PinBumpError("check-state needs GITHUB_REPOSITORY and the exact HEAD_SHA")
    action_job = re.compile(rf"https://github\.com/{re.escape(repository)}/actions/runs/"
                            r"([1-9][0-9]*)/job/([1-9][0-9]*)", re.IGNORECASE)
    jobs = {}
    suites = {}
    required = set()
    active = set()
    for row in runs:
        if not isinstance(row, dict):
            raise PinBumpError("invalid check-run data")
        named = row.get("name") in names
        row_head = row.get("head_sha")
        app = row.get("app")
        if named and (not isinstance(row_head, str) or not _SHA.fullmatch(row_head)
                      or not isinstance(app, dict) or not isinstance(app.get("slug"), str)):
            raise PinBumpError(f"cannot verify head and app for check {row['name']!r}")
        if row_head != head or not isinstance(app, dict) or app.get("slug") != "github-actions":
            continue
        status, conclusion = row.get("status"), row.get("conclusion")
        running = status in _IN_PROGRESS
        if not named and not running:
            continue
        url, check_suite = row.get("details_url"), row.get("check_suite")
        match = action_job.fullmatch(url) if isinstance(url, str) else None
        suite = check_suite.get("id") if isinstance(check_suite, dict) else None
        job_id = row.get("id")
        if (not match or type(job_id) is not int or int(match[2]) != job_id
                or type(suite) is not int or suite <= 0):
            raise PinBumpError(f"cannot verify Actions run and suite for check {row.get('name')!r}")
        run_id = int(match[1])
        if suites.setdefault(run_id, suite) != suite:
            raise PinBumpError(f"conflicting suites for Actions run {run_id}")
        jobs.setdefault(run_id, [])
        if named:
            if not ((running and conclusion is None) or
                    (status == "completed" and isinstance(conclusion, str) and conclusion)):
                raise PinBumpError(f"cannot verify status and conclusion for check {row['name']!r}")
            jobs[run_id].append(row)
            required.add(run_id)
        if running:
            active.add(run_id)
    if not required:
        return "pending", []
    if len(required) == 1:
        run_id, = required
        state = check_state(jobs[run_id], names)
        if state[0] == "pending" or not active - required:
            return state

    # Unnamed jobs can signal a replacement before the required job exists.
    # Obtain workflow identity only when several runs could affect the result.
    candidate_ids = required | active
    workflow_runs = _workflow_runs(github, repository, head,
                                   {run_id: suites[run_id] for run_id in candidate_ids})
    workflows = {}
    for run_id in required:
        workflow, _ = workflow_runs[run_id]
        for row in jobs[run_id]:
            name = row["name"]
            if workflows.setdefault(name, workflow) != workflow:
                raise PinBumpError(f"required check {name!r} belongs to multiple workflows")

    newest = {}
    for run_id, (workflow, number) in workflow_runs.items():
        if workflow not in newest or number > newest[workflow][0]:
            newest[workflow] = (number, run_id)
    selected = [row for name, workflow in workflows.items()
                for row in jobs[newest[workflow][1]] if row["name"] == name]
    return check_state(selected, names)


def select_target(github, otto: Path, current: str, main: str) -> str:
    """The newest green ``main`` commit strictly ahead of ``current``, else ``current``."""
    if not is_ancestor(otto, current, main):
        raise PinBumpError(f"pinned Otto {current} is not reachable from {OTTO_REPO} main; "
                           "pin an explicit main commit to recover")
    candidates = git(otto, "rev-list", "--first-parent", f"--max-count={MAX_CANDIDATES}",
                     f"{current}..{main}").stdout.split()
    for sha in candidates:
        if not is_ancestor(otto, current, sha):
            continue
        runs = [run for run in check_runs(github, OTTO_REPO, sha)
                if (run.get("app") or {}).get("slug") == "github-actions"]
        if check_state(runs, REQUIRED_CHECKS)[0] == "success":
            return sha
    return current


def foreign_commits(repo: Path, base: str, head: str, bot_login: str) -> list[str]:
    """Commits on the bump branch that the automation did not wholly author.

    Author, committer and trailer must all be the automation's: a person who
    amends or cherry-picks a bot commit keeps one of them but not the committer.
    """
    bot = re.compile(rf"(\d+\+)?{re.escape(bot_login)}@users\.noreply\.github\.com")
    log = git(repo, "log", f"--format=%H%x00%ae%x00%ce%x00"
              f"%(trailers:key={TRAILER},valueonly)%x00%s%x1e", f"{base}..{head}").stdout
    foreign = []
    for record in filter(str.strip, log.split("\x1e")):
        sha, author, committer, trailer, subject = record.strip("\n").split("\x00")
        if not (bot.fullmatch(author) and bot.fullmatch(committer) and trailer.strip() == "auto"):
            foreign.append(f"{sha[:8]} {subject}")
    return foreign


def verify_only(original: dict, edited: str, changes: dict[tuple[str, str], str]) -> None:
    """Refuse an edit that means anything other than exactly ``changes``."""
    expected = copy.deepcopy(original)
    for (table, key), value in changes.items():
        expected[table][key] = value
    if parse_declaration(edited)[0] != expected:
        raise PinBumpError("the pin edit would change more than "
                           + ", ".join(".".join(path) for path in changes))


def edit_declaration(text: str, changes: dict[tuple[str, str], str]) -> str:
    """Rewrite exactly the named string values, keeping every other byte."""
    data, source = parse_declaration(text)
    edited = text
    for (table, key), value in changes.items():
        if data[table][key] != value:
            edited = set_declaration_value(edited, source, (table, key), value,
                                           current=data[table][key])
    verify_only(data, edited, changes)
    return edited


def install_target(otto: Path, commit: str, scratch: Path) -> Path:
    """Install Otto at ``commit`` into its own venv and return the venv."""
    source, venv = scratch / "otto-target", scratch / "venv"
    git(otto, "worktree", "add", "--quiet", "--detach", str(source), commit)
    try:
        for command in ([sys.executable, "-m", "venv", str(venv)],
                        [str(venv / "bin/python"), "-m", "pip", "install", "--quiet", str(source)]):
            result = subprocess.run(command, capture_output=True, text=True)
            if result.returncode != 0:
                raise PinBumpError(f"cannot install Otto {commit}: {result.stderr.strip()}")
    finally:
        git(otto, "worktree", "remove", "--force", str(source), check=False)
    return venv


def target_organisation(venv: Path, name: str, root: Path) -> tuple[str, str]:
    """Resolve the same pack selections that the installed catalogue checks."""
    code = """
import json, sys, tomllib
from pathlib import Path
from otto import templates

root = Path(sys.argv[2])
with (root / "otto.toml").open("rb") as source:
    selected = tomllib.load(source).get("packs")
# A pre-composition package is still usable for an unlayered declaration.
# Never silently fall back to its bare catalogue for a selected pack.
options = {"packs": templates.workspace_packs(root)} if selected else {}
selection = templates.organisation_selection(sys.argv[1], **options)
print(json.dumps([selection.version, selection.sha256]))
"""
    result = subprocess.run([str(venv / "bin/python"), "-I", "-c", code, name, str(root)],
                            capture_output=True, text=True,
                            env={k: v for k, v in os.environ.items() if not _SECRET_ENV.search(k)})
    if result.returncode != 0:
        raise ValueError(f"the target Otto cannot select organisation {name!r}:\n{result.stderr}")
    version, digest = json.loads(result.stdout)
    return version, digest


def run_prove(command: str, cwd: Path, venv: Path) -> tuple[int, str]:
    env = {key: value for key, value in os.environ.items()
           if not _SECRET_ENV.search(key) and key not in ("PYTHONPATH", "PYTHONHOME", "PIN_INSTRUCTIONS")}
    env["PATH"] = f"{venv / 'bin'}{os.pathsep}{env.get('PATH', '')}"
    env["VIRTUAL_ENV"] = str(venv)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    try:
        result = subprocess.run(["bash", "-eo", "pipefail", "-c", command], cwd=cwd, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, errors="replace", timeout=PROVE_TIMEOUT)
    except subprocess.TimeoutExpired:
        return 124, f"prove did not finish within {PROVE_TIMEOUT // 60} minutes"
    return result.returncode, result.stdout


def failure_digest(code: int, output: str, *paths: Path) -> str:
    """Identify a failure across runs, ignoring colours, temp paths and timings."""
    text = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", output)
    for path in paths:
        text = text.replace(str(path.resolve()), "<path>").replace(str(path), "<path>")
    text = re.sub(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d(\.\d+)?(Z|[+-]\d\d:?\d\d)?", "<time>", text)
    text = re.sub(r"\b\d+(\.\d+)?\s?(ms|s|seconds?)\b", "<duration>", text)
    return hashlib.sha256(f"{code}\n{text}".encode()).hexdigest()


def guidance_changes(otto: Path, old: str, new: str) -> list[str]:
    diff = git(otto, "diff", "--name-status", "--no-renames", old, new, "--", "guidance/")
    return [line.replace("\t", " ") for line in diff.stdout.splitlines()]


def guidance_report(otto: Path, old: str, new: str) -> list[str]:
    # An explicit commit may recover from a pin that Otto's history no longer holds.
    if git(otto, "cat-file", "-e", f"{old}^{{commit}}", check=False).returncode:
        return ["The previous pin is not in Otto's history, so guidance changes are unknown."]
    changed = guidance_changes(otto, old, new)
    if not changed:
        return ["No guidance files changed."]
    return ["Changed guidance files:", *(f"- `{line}`" for line in changed)]


def marker_of(pr: dict | None) -> dict:
    found = _MARKER.findall((pr or {}).get("body") or "")
    return json.loads(found[-1]) if found else {}


def _fenced(output: str) -> str:
    if len(output) > MAX_OUTPUT:
        output = "… (earlier output omitted)\n" + output[-MAX_OUTPUT:]
    ticks = max((len(run) for run in re.findall("`+", output)), default=0)
    fence = "`" * max(3, ticks + 1)
    return f"{fence}text\n{output.rstrip()}\n{fence}"


# --- PK-25: the effective comparison the rolling pin PR carries --------------
#
# A pin move is not a proven no-op just because ``prove`` passed: a skipped
# release or a concurrent human edit can change what the workspace *effectively*
# activates without any declaration line moving. The comparison below is carried
# through the pin PR as advisory output, and its blocking findings stop the move
# even when every required check is green (card PK-25). Routine safe updates
# stay automatic: with no ``[[packs]]`` selected there is nothing to compare and
# the run behaves exactly as before.

#: The five blocking findings (card PK-25). Each is a reason a green run must
#: still read ``blocked`` rather than ``bump``.
COMPARISON_BLOCKS = ("hidden-fix", "conflicting-intent", "new-duty",
                     "unresolved-requirement", "legacy-selection")

#: The one plain sentence each finding contributes to the PR prose.
_FINDING = {
    "hidden-fix": "a shared file was fixed upstream behind a local replacement",
    "conflicting-intent": "the local replacement and its upstream source both changed",
    "new-duty": "the move would newly activate a contribution (a new duty or privilege)",
    "unresolved-requirement": "the target cannot satisfy a declared requirement",
    "legacy-selection": "an all-selection needs its own migration at the old pin",
}


@dataclass(frozen=True)
class Effect:
    """One pack's frozen effective ``(kind:id)`` set at one pin (PK-19).

    ``all_selection`` records that the pack's ``select`` was empty, the legacy
    all-selection that activates whatever the pack later grows — the migration
    that must be reviewed separately at the old pin, never widened silently.
    """

    pack: str
    items: tuple[str, ...]
    refusals: tuple[str, ...] = ()
    all_selection: bool = False


#: ``effective_items``/``select_refusals`` are PK-19's own rule, so the report
#: can never disagree with the composer. A pin too old to import them reports
#: ``unsupported`` and the move is held rather than guessed.
_EFFECTIVE_CODE = r"""
import json, sys, tomllib
from pathlib import Path
import otto
try:
    import otto.bootstrap  # the composition root: wires the seams config reads through
except ImportError:  # a pin that predates it has no seams to wire
    pass

root = Path(sys.argv[1])
try:
    from otto import config
    from otto.inventory import effective_items, select_refusals, resolve_pack
except Exception as exc:  # a pin that predates the selection interface
    print(json.dumps({"unsupported": f"{type(exc).__name__}: {exc}"}))
    raise SystemExit(0)

package_root = Path(otto.__file__).resolve().parent.parent
entries = config.load_workspace(root, validate_registrations=False).config.packs
found = []
for entry in entries:
    try:
        pack = resolve_pack(root, entry, package_root=package_root)
        items = [f"{kind}:{ident}"
                 for kind, ident in effective_items(pack.manifest, entry.select)]
        refusals = [f"{r.code}: {r.detail}"
                    for r in select_refusals(pack.manifest, entry.select)]
    except Exception as exc:
        found.append({"pack": entry.id, "items": [], "refusals": [str(exc)],
                      "all_selection": not entry.select})
        continue
    found.append({"pack": entry.id, "items": items, "refusals": refusals,
                  "all_selection": not entry.select})
print(json.dumps({"effects": found}))
"""


def effective_selection(venv: Path, root: Path) -> dict:
    """The workspace's frozen effective selection read by the pin in ``venv``."""
    result = subprocess.run([str(venv / "bin/python"), "-I", "-c", _EFFECTIVE_CODE, str(root)],
                            capture_output=True, text=True,
                            env={k: v for k, v in os.environ.items() if not _SECRET_ENV.search(k)})
    if result.returncode != 0:
        raise PinBumpError(f"cannot read the effective selection: {result.stderr.strip()}")
    return json.loads(result.stdout)


def _effects(payload: dict) -> tuple[Effect, ...]:
    if payload.get("unsupported"):
        raise PinBumpError(payload["unsupported"])
    return tuple(Effect(row["pack"], tuple(row["items"]), tuple(row["refusals"]),
                        bool(row["all_selection"]))
                 for row in payload["effects"])


def replaced_sources(data: dict) -> dict[str, str]:
    """``otto:source → workspace:target`` for every ``[guidance.replacements]``."""
    return dict((data.get("guidance", {}) or {}).get("replacements", {}) or {})


def _source_digest(otto: Path, commit: str, relative: str) -> str:
    result = git(otto, "show", f"{commit}:{relative}", check=False)
    return (hashlib.sha256(result.stdout.encode()).hexdigest()
            if result.returncode == 0 else "<absent>")


def _local_replacement(root: Path, target: str) -> Path | None:
    """The one workspace file a ``workspace:...`` replacement names, if unique."""
    relative = target.split(":")[-1]
    matches = sorted(path for path in root.rglob(f"{relative}.md") if path.is_file())
    return matches[0] if len(matches) == 1 else None


def replacement_findings(otto: Path, old: str, new: str, root: Path,
                         replaced: dict[str, str]) -> tuple[list[str], list[str]]:
    """Classify a replaced shared file that moved between the two pins.

    An unchanged local copy masking a changed upstream source is a **hidden
    fix** to port; a local copy that also changed is **conflicting intent**
    (both sides changed the same instruction). Comparing the source digests —
    not the version number — is what surfaces a same-version move.
    """
    hidden: list[str] = []
    conflicts: list[str] = []
    for source, target in sorted(replaced.items()):
        if not source.startswith("otto:"):
            continue
        relative = f"guidance/{source[len('otto:'):]}.md"
        if _source_digest(otto, old, relative) == _source_digest(otto, new, relative):
            continue
        local = _local_replacement(root, target)
        old_bytes = git(otto, "show", f"{old}:{relative}", check=False)
        if local is not None and old_bytes.returncode == 0 \
                and local.read_bytes() == old_bytes.stdout.encode():
            hidden.append(f"{source}: the local copy still equals the old {relative}")
        else:
            conflicts.append(f"{source}: the local replacement and {relative} both changed")
    return hidden, conflicts


def compare_effects(before: tuple[Effect, ...], after: tuple[Effect, ...], *,
                    hidden=(), conflicts=(), unsupported: str = "") -> dict:
    """The advisory effective comparison and its blocking findings (pure).

    Returns the old and new frozen sets, their difference, the target's
    refusals, the packs still on the legacy all-selection, the digest that ties
    an approval to this exact comparison, and the blocking findings a green run
    must still report (card PK-25). No I/O; order-independent.
    """
    old = {f"{effect.pack}/{item}" for effect in before for item in effect.items}
    new = {f"{effect.pack}/{item}" for effect in after for item in effect.items}
    added, removed = sorted(new - old), sorted(old - new)
    refusals = sorted(f"{effect.pack}: {refusal}"
                      for effect in after for refusal in effect.refusals)
    legacy = sorted(effect.pack for effect in before if effect.all_selection)
    extra = {
        "hidden-fix": sorted(f"{item}" for item in hidden),
        "conflicting-intent": sorted(f"{item}" for item in conflicts),
        "new-duty": added,
        "unresolved-requirement": ([unsupported] if unsupported else []) + refusals,
        "legacy-selection": legacy,
    }
    blocks = [{"code": code, "detail": "; ".join(details)}
              for code, details in extra.items() if details]
    advisory = [f"newly active: {', '.join(added)}" if added
                else "no contribution is newly activated",
                f"no longer active: {', '.join(removed)}" if removed
                else "no contribution is dropped",
                *(_FINDING[code] + f" ({'; '.join(details)})"
                  for code, details in extra.items() if details)]
    document = {"old": sorted(old), "new": sorted(new), "added": added, "removed": removed,
                "refusals": refusals, "legacy": legacy, "hidden": extra["hidden-fix"],
                "conflicts": extra["conflicting-intent"], "unsupported": unsupported}
    document["digest"] = hashlib.sha256(
        json.dumps(document, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    document["advisory"] = advisory
    document["blocks"] = blocks
    return document


def comparison_report(comparison: dict) -> list[str]:
    """The PR prose for one comparison: the advisory lines, then any block."""
    lines = ["### Effective comparison (advisory)", "",
             *[f"- {line}" for line in comparison["advisory"]]]
    if comparison["blocks"]:
        lines += ["", "**Held for review even though the checks are green:**",
                  *[f"- {_FINDING[block['code']]}: {block['detail']}"
                    for block in comparison["blocks"]]]
    return lines

@dataclass(frozen=True)
class Request:
    workspace: Path  # the consumer checkout, on its default branch with all branches
    workspace_root: str
    otto: Path  # a full banodoco/otto checkout
    repository: str  # consumer owner/name
    default_branch: str
    commit: str  # "", "latest" or a 40-hex commit
    prove: str
    checks: tuple[str, ...]
    out: Path
    bot_login: str = "github-actions[bot]"
    actor: str = ""
    dispatch: str = ""
    instructions: str = ""


def _update_instructions(request: Request, root: Path, target: str) -> str:
    """Bind the selected green commit's guidance and optional workspace note to the new pin."""
    name = "pin-instructions.md"
    source = f"{target}:{name}"
    path = root / pin_instructions.RELATIVE
    shared = ""
    entry = git(request.otto, "ls-tree", target, "--", name).stdout
    try:
        if entry:
            if not entry.startswith("100644 blob "):
                raise PinBumpError(f"{name} must be a regular text file")
            if int(git(request.otto, "cat-file", "-s", source).stdout) > pin_instructions.MAX_BYTES:
                raise PinBumpError(f"{name} exceeds {pin_instructions.MAX_BYTES} bytes")
            shared = git(request.otto, "show", source).stdout
        parts = (pin_instructions.validate(s.replace("\r\n", "\n")) for s in (shared, request.instructions))
        text = pin_instructions.validate("\n\n".join(filter(None, parts)))
        # Check the prior record while otto.toml still names its original commit.
        old = pin_instructions.read(root)
    except (ValueError, OSError) as exc:
        raise PinBumpError(f"invalid pin instructions: {exc}") from exc
    if text:
        if path.parent.is_symlink():
            raise PinBumpError("refusing a linked pin instruction directory")
        path.parent.mkdir(exist_ok=True)
        record = {"commit": target, "instructions": text}
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    elif old:
        path.unlink()
    return text


def prepare(request: Request, github, *, install=install_target,
            organisation=target_organisation, effective=effective_selection,
            now: datetime | None = None) -> dict:
    """Return the plan, writing ``changes.patch`` and message files when publishing."""
    commit = request.commit.strip().lower()
    if commit not in ("", "latest") and not _SHA.fullmatch(commit):
        raise PinBumpError(f"commit must be blank, 'latest' or a 40-character SHA, not {commit!r}")
    scheduled, explicit = commit == "", bool(_SHA.fullmatch(commit))
    workspace = request.workspace.resolve()
    root = (workspace / request.workspace_root).resolve()
    if not root.is_relative_to(workspace):
        raise PinBumpError(f"workspace_root {request.workspace_root!r} leaves the checkout")
    toml_path, hold_path = root / "otto.toml", root / HOLD_FILE
    hold_relative = hold_path.relative_to(workspace).as_posix()

    text = toml_path.read_text(encoding="utf-8")
    data, _ = parse_declaration(text)
    pin = data.get("otto")
    if not isinstance(pin, dict) or not _SHA.fullmatch(str(pin.get("commit", ""))):
        raise PinBumpError("[otto] must declare a 40-character commit")
    if "tag" in pin:
        raise PinBumpError(f"[otto] declares tag {pin['tag']!r}; tagged pins are moved by hand")
    current = pin["commit"]
    plan = {"current": current, "target": current, "default_branch": request.default_branch,
            "base_sha": git(workspace, "rev-parse", "HEAD").stdout.strip(),
            "branch_sha": "", "pr_number": None, "hold": explicit, "comparison": ""}

    def stop(status: str, message: str) -> dict:
        return {**plan, "status": status, "message": message}

    if scheduled and hold_path.exists():
        return stop("held", f"{hold_relative} holds the pin at {current[:8]}; run with "
                            f"commit=latest to resume.\n{hold_path.read_text(encoding='utf-8')}")

    owner = request.repository.split("/")[0]
    pulls = github.get(f"/repos/{request.repository}/pulls?head={owner}:{BRANCH}"
                       "&state=all&sort=created&direction=desc&per_page=30")
    open_pr = next((pr for pr in pulls if pr["state"] == "open"), None)
    ref = git(workspace, "rev-parse", "--verify", "--quiet",
              f"refs/remotes/origin/{BRANCH}", check=False)
    branch_sha = ref.stdout.strip() if ref.returncode == 0 else ""
    plan.update(branch_sha=branch_sha, pr_number=open_pr["number"] if open_pr else None)
    pending_hold = bool(open_pr and branch_sha) and git(
        workspace, "cat-file", "-e", f"{branch_sha}:{hold_relative}", check=False).returncode == 0

    if scheduled and pending_hold:
        return stop("held", f"open pull request #{open_pr['number']} holds the pin; merge or "
                            "close it, or run with commit=latest")
    # A branch whose tip was already merged holds nothing that could be lost.
    merged = any(pr.get("merged_at") and pr["head"]["sha"] == branch_sha for pr in pulls)
    if branch_sha and not merged:
        foreign = foreign_commits(workspace, f"refs/remotes/origin/{request.default_branch}",
                                  branch_sha, request.bot_login)
        if foreign:
            return stop("human_commits", f"{BRANCH} has commits the automation did not make, so it "
                        "is left alone (merge it, or delete the branch):\n" + "\n".join(foreign))
    if scheduled and open_pr:
        running = latest_runs(check_runs(github, request.repository, open_pr["head"]["sha"]),
                              request.checks)
        if any(run["status"] != "completed" for run in running.values()):
            return stop("in_progress", f"checks are still running on #{open_pr['number']}")

    main = "refs/remotes/origin/main"
    if explicit:
        if git(request.otto, "cat-file", "-e", f"{commit}^{{commit}}", check=False).returncode \
                or not is_ancestor(request.otto, commit, main):
            raise PinBumpError(f"{commit} is not reachable from {OTTO_REPO} main")
        target = commit
    else:
        target = select_target(github, request.otto, current, main)
    plan["target"] = target
    if target == current and request.instructions.strip():
        raise PinBumpError("instructions require a change of Otto pin")

    resume = commit == "latest" and hold_path.exists()
    already_held = hold_path.exists() and f'commit = "{commit}"' in hold_path.read_text("utf-8")
    if target == current and not resume and not (explicit and not already_held):
        if commit == "latest" and pending_hold:
            return stop("close", f"closing #{open_pr['number']}, which would have held the pin")
        return stop("current", f"no newer green Otto than {current[:8]}" if not explicit
                    else f"already held at {current[:8]}")
    marker = marker_of(open_pr)



    with tempfile.TemporaryDirectory(prefix="otto-pin-bump-") as scratch_name:
        scratch = Path(scratch_name)
        if "organisation" in data or "packs" in data:
            # Authenticate both ends against the same local pack choices: never
            # repair a mismatched old catalogue by silently replacing its digest.
            if not is_ancestor(request.otto, current, main):
                raise PinBumpError("cannot verify the pinned catalogue against an unreachable pin")
            previous = scratch / "previous"
            previous.mkdir()
            old_venv = install(request.otto, current, previous)
        if "organisation" in data:
            pinned = data["organisation"]
            if not isinstance(pinned, dict) or not all(
                    isinstance(pinned.get(field), str) for field in ("name", "version", "sha256")):
                raise PinBumpError("[organisation] needs an exact name, version and sha256")
            try:
                old = organisation(old_venv, pinned["name"], root)
            except ValueError as exc:
                raise PinBumpError(f"cannot verify the pinned organisation: {exc}") from exc
            if old != (pinned["version"], pinned["sha256"]):
                raise PinBumpError("organisation does not match the pinned catalogue")
        venv = install(request.otto, target, scratch)
        changes = {("otto", "commit"): target}
        code, output = 0, ""
        if "organisation" in data:
            try:
                version, digest = organisation(venv, data["organisation"]["name"], root)
                changes[("organisation", "version")] = version
                changes[("organisation", "sha256")] = digest
            except ValueError as exc:
                code, output = 1, str(exc)
        instructions = _update_instructions(request, root, target) if current != target else ""
        # PK-25: carry the *effective* comparison — what the workspace actually
        # activates at the old pin versus the target — through the PR. An
        # unchanged local replacement masking a moved upstream source is a
        # hidden fix; a local copy that also changed is conflicting intent.
        #
        # The old pin reads the *pre-bump* declaration; the target pin reads the
        # declaration this run writes, so the write lands between the two reads.
        # A target Otto that moved the organisation's catalogue digest would
        # otherwise be read against the stale pin still on disk and refused
        # (astrid-dev#6663); the declaration move and the catalogue move must
        # reach the target reader together.
        comparison = None
        comparing = "packs" in data and current != target
        before = after = ()
        unsupported = ""
        if comparing:
            try:
                before = _effects(effective(old_venv, root))
            except PinBumpError as exc:
                before, after, unsupported = (), (), str(exc)
        toml_path.write_text(edit_declaration(text, changes), encoding="utf-8")
        if comparing:
            if not unsupported:
                try:
                    after = _effects(effective(venv, root))
                except PinBumpError as exc:
                    before, after, unsupported = (), (), str(exc)
            hidden, conflicts = replacement_findings(
                request.otto, current, target, root, replaced_sources(data))
            comparison = compare_effects(before, after, hidden=hidden, conflicts=conflicts,
                                         unsupported=unsupported)
        plan["comparison"] = comparison["digest"] if comparison else ""
        held = bool(comparison and comparison["blocks"])
        if explicit:
            moment = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
            reason = f"commit={commit} requested" + (f" by {request.actor}" if request.actor else "")
            hold_path.parent.mkdir(exist_ok=True)
            hold_path.write_text(f'commit = "{target}"\nreason = {json.dumps(reason)}\n'
                                 f'held_at = "{moment}"\n', encoding="utf-8")
        elif resume:
            hold_path.unlink()
        if code == 0:
            code, output = run_prove(request.prove, root, venv)
        digest_of_failure = failure_digest(code, output, scratch, workspace) if code else ""

    if code and marker.get("target") == target and marker.get("failure") == digest_of_failure \
            and marker.get("hold") == explicit:
        return stop("unchanged_blocked", f"#{open_pr['number']} already reports this failure")
    # A changed base, head or target invalidates any prior approval: the marker
    # must agree on the target, the workspace base *and* this exact comparison.
    if scheduled and marker.get("checks_failed") and marker.get("target") == target \
            and marker.get("base") == plan["base_sha"] \
            and marker.get("comparison") == plan["comparison"]:
        return stop("unchanged_blocked", f"#{open_pr['number']} already reports these failed checks")

    old8, new8 = current[:8], target[:8]
    if old8 != new8:
        subject = f"Otto pin: {old8} → {new8}"
    else:
        subject = f"Otto pin: hold at {new8}" if explicit else f"Otto pin: resume from {new8}"
    context = [f"Compare: https://github.com/{OTTO_REPO}/compare/{current}...{target}", "",
               *guidance_report(request.otto, current, target)]
    if instructions:
        context += ["", "### Instructions for active roles", "", _fenced(instructions)]
    if explicit:
        context += ["", f"Writes `{hold_relative}`: scheduled bumps stop until a run "
                        "with `commit=latest`."]
    elif resume:
        context += ["", f"Removes `{hold_relative}`: scheduled bumps resume."]
    if comparison:
        context += ["", *comparison_report(comparison)]
    if code:
        lines = [f"`prove` exited {code} with Otto `{target}`:", "", _fenced(output), "", *context,
                 "", "Fix the workspace on its default branch and the next run retries. Or push a "
                     "fix to this branch and merge it yourself: the automation never touches a "
                     "branch holding someone else's commit."]
        title = f"Blocked: Otto {new8} fails otto check"
    elif held:
        lines = [f"`prove` passed with Otto `{target}`, but the effective comparison found work "
                 "that must be reviewed before this pin moves.", "", *context]
        title = f"Blocked: Otto {new8} needs review"
    else:
        lines = [f"Moves `[otto].commit` from `{current}` to `{target}`.", "", *context]
        if request.dispatch:
            lines += ["", f"Checks run by dispatching `{request.dispatch}` on this branch. Ignore "
                          "GitHub's “approve workflows” banner, if it appears."]
        title = subject
    state = {"target": target, "base": plan["base_sha"], "failure": digest_of_failure,
             "hold": explicit, "comparison": plan["comparison"]}
    lines += ["", f"<!-- otto-pin-bump {json.dumps(state)} -->"]

    git(workspace, "add", "--all")
    if instructions:
        path = (root / pin_instructions.RELATIVE).relative_to(workspace).as_posix()
        git(workspace, "add", "--force", "--", path)
    if hold_path.exists():
        git(workspace, "add", "--force", "--", hold_relative)
    request.out.mkdir(parents=True, exist_ok=True)
    patch = subprocess.run(["git", "-C", str(workspace), "diff", "--cached", "--binary",
                            "--no-renames", plan["base_sha"]], capture_output=True, check=True)
    (request.out / "changes.patch").write_bytes(patch.stdout)
    (request.out / "body.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (request.out / "commit.txt").write_text(f"{subject}\n\n{TRAILER}: auto\n", encoding="utf-8")
    plan["title"] = title
    return stop("blocked" if code or held else "bump", title)


def checks_failed(plan: dict, body: str, repository: str, head: str,
                  failed: str) -> tuple[str, str]:
    """Title and body for a pin that proved locally but failed the caller's checks."""
    title = f"Blocked: Otto {plan['target'][:8]} fails {failed}"
    state = {"target": plan["target"], "base": plan["base_sha"], "checks_failed": True,
             "hold": plan["hold"], "comparison": plan.get("comparison", "")}
    return title, (f"`prove` passed, but required checks failed ({failed}): "
                   f"https://github.com/{repository}/commit/{head}/checks\n\n"
                   f"{_MARKER.sub('', body).rstrip()}\n\n<!-- otto-pin-bump {json.dumps(state)} -->\n")


def parse_checks(raw: str) -> tuple[str, ...]:
    try:
        names = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise PinBumpError(f"checks must be a JSON array of check names: {exc}") from exc
    if not isinstance(names, list) or not names \
            or not all(isinstance(name, str) and name for name in names):
        raise PinBumpError("checks must be a non-empty JSON array of check names")
    return tuple(names)


def _json_stream(text: str):
    """Each JSON value in ``text``; ``gh api --paginate`` concatenates one per page."""
    decoder, index = json.JSONDecoder(), 0
    text = text.strip()
    while index < len(text):
        value, index = decoder.raw_decode(text, index)
        yield value
        while index < len(text) and text[index].isspace():
            index += 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    plan_parser = commands.add_parser("prepare")
    for name in ("workspace", "otto", "out", "repository", "default-branch", "prove", "checks"):
        plan_parser.add_argument(f"--{name}", required=True)
    for name, default in (("workspace-root", "."), ("commit", ""), ("actor", ""),
                          ("bot-login", "github-actions[bot]"), ("dispatch", "")):
        plan_parser.add_argument(f"--{name}", default=default)
    state_parser = commands.add_parser("check-state")
    state_parser.add_argument("--checks", required=True)
    failed_parser = commands.add_parser("checks-failed")
    for name in ("out", "repository", "head", "failed"):
        failed_parser.add_argument(f"--{name}", required=True)
    args = parser.parse_args(argv)

    try:
        if args.command == "check-state":
            runs = [run for page in _json_stream(sys.stdin.read()) for run in page]
            names = parse_checks(args.checks)
            if "HEAD_SHA" in os.environ:
                state, failed = waiter_check_state(
                    runs, names, github=GitHub(os.environ.get("GH_TOKEN")),
                    repository=os.environ.get("GITHUB_REPOSITORY"), head=os.environ["HEAD_SHA"])
            else:
                state, failed = check_state(runs, names)
            print(state)
            print(", ".join(failed))
            return 0
        out = Path(args.out)
        if args.command == "checks-failed":
            plan = json.loads((out / "plan.json").read_text(encoding="utf-8"))
            title, body = checks_failed(plan, (out / "body.md").read_text(encoding="utf-8"),
                                        args.repository, args.head, args.failed)
            (out / "plan.json").write_text(json.dumps({**plan, "title": title}), encoding="utf-8")
            (out / "body.md").write_text(body, encoding="utf-8")
            return 0
        request = Request(
            workspace=Path(args.workspace), workspace_root=args.workspace_root,
            otto=Path(args.otto).resolve(), repository=args.repository,
            default_branch=args.default_branch, commit=args.commit, prove=args.prove,
            checks=parse_checks(args.checks), out=out, bot_login=args.bot_login,
            actor=args.actor, dispatch=args.dispatch, instructions=os.environ.get("PIN_INSTRUCTIONS", ""))
        plan = prepare(request, GitHub(os.environ.get("GH_TOKEN")))
    except PinBumpError as error:
        print(f"::error::bump_workspace_pin: {error}", file=sys.stderr)
        return 1

    out.mkdir(parents=True, exist_ok=True)
    (out / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    print(json.dumps(plan, indent=2))
    if plan["status"] == "human_commits":
        print(f"::warning::{BRANCH} holds someone else's commits; the pin was not moved")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as handle:
            handle.write(f"status={plan['status']}\nbase_sha={plan['base_sha']}\n")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as handle:
            handle.write(f"**{plan['status']}**: {plan['message']}\n")
    # An operator's explicit request that was not carried out must not look green.
    if plan["status"] == "human_commits" and _SHA.fullmatch(args.commit.strip().lower()):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
