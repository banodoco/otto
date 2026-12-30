"""Registry contract and runner for repository checks.

Beyond the fixed built-in registry, this module hosts the **pack-check engine**
(PK-8): ``assert_backend`` / ``provider_call`` / ``for_each`` declarations and
the ``direction="raise"`` ratchet are evaluated **purely** against a recorded
result document, so ``otto check`` reads committed facts offline and makes no
call of its own. Running the out-of-process tool that produces a result is the
granted path in :mod:`otto.tool_runner` (PK-7); the governance constants and
the ratchet state live in :mod:`otto.pack_manifest`.
"""
from contextvars import ContextVar
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from functools import cache
from pathlib import Path
from typing import Callable, Literal, Mapping
import argparse
import json
import os
import posixpath
import re
from urllib.parse import unquote

from .core.task_text import LINK
from .core.documents import matches as _matches, FENCE as _FENCE
from .core.lifecycle import COMPLETION_ASSESSMENT
from .markdown import read_text, markdown_heading_anchors
from .pack_manifest import (OWNER_APPROVAL_REQUIRED, RATCHET_APPROVAL_ACTION,
                            RATCHET_PATH, ratchet_removal_scope, ratchet_scope,
                            ratchet_state, refused_review_operation)

#: The guidance pack's generated-skill-package readers, declared at import (§2
#: forbids ``engine`` from importing ``packs``).  ``(check_packages,
#: output_root, expected_packages)``; see :func:`register_skill_package_readers`.
_SKILL_PACKAGE_READERS = None


def register_skill_package_readers(check_packages, output_root, expected_packages) -> None:
    """Declare the readers the generated-skill-package check composes against.

    ``check_packages`` reports currency drift in the published packages,
    ``output_root`` locates them and ``expected_packages`` renders the expected
    sources without publishing them.  This machinery lives with the guidance
    pack and §2 forbids ``engine`` from importing ``packs``, so the pack hands
    the three readers over at import instead of being imported here.
    """
    global _SKILL_PACKAGE_READERS
    _SKILL_PACKAGE_READERS = (check_packages, output_root, expected_packages)


def _skill_package_readers():
    readers = _SKILL_PACKAGE_READERS
    if readers is None:
        # The composition root reconciles the seam; see ``otto/__init__.py``.
        import otto
        otto._compose_guidance()
        readers = _SKILL_PACKAGE_READERS
    if readers is None:
        raise RuntimeError("no generated-skill-package readers are registered")
    return readers


#: The runtime pack's ``model-routing.yaml`` and ``model-allocation.yaml``
#: readers, declared at import (§2 forbids ``engine`` from importing ``packs``).
#: ``(DEFAULT_FILENAME, REQUIRED_RUBRIC_ROUTES, load_routing,
#: missing_required_routes)`` and ``(DEFAULT_FILENAME, load_allocation)``; see
#: :func:`register_routing_readers` and :func:`register_allocation_readers`.
_ROUTING_READERS = None
_ALLOCATION_READERS = None


def register_routing_readers(default_filename, required_rubric_routes, load, missing) -> None:
    """Declare the runtime pack's routing readers.

    ``default_filename`` names the document an operator edits, and
    ``required_rubric_routes`` the bands every routing document must name;
    ``load`` parses one and ``missing`` reports the bands a table omits.  Both
    the ``model_routing`` and the ``allocation_valid`` checks read the document,
    and §2 forbids ``engine`` from importing ``packs``, so the runtime pack
    hands the four over at import instead of being imported here.
    """
    global _ROUTING_READERS
    _ROUTING_READERS = (default_filename, required_rubric_routes, load, missing)


def register_allocation_readers(default_filename, load) -> None:
    """Declare the runtime pack's allocation reader.

    ``default_filename`` names the workspace-owned sidecar ``allocation_valid``
    reads and ``load`` parses it against a routing document; the pack hands
    both over at import, for the same reason as
    :func:`register_routing_readers`.
    """
    global _ALLOCATION_READERS
    _ALLOCATION_READERS = (default_filename, load)


def _runtime_readers():
    routing, allocation = _ROUTING_READERS, _ALLOCATION_READERS
    if routing is None or allocation is None:
        # The composition root reconciles the seam; see ``otto/__init__.py``.
        import otto
        otto._compose_runtime()
        routing, allocation = _ROUTING_READERS, _ALLOCATION_READERS
    if routing is None:
        raise RuntimeError("no model-routing readers are registered")
    if allocation is None:
        raise RuntimeError("no model-allocation readers are registered")
    return routing, allocation


@dataclass(frozen=True)
class Context:
    root: Path
    base: str | None = None
    event: Path | None = None
    body_file: Path | None = None


@dataclass(frozen=True)
class Check:
    id: str
    trigger: Literal["always", "pr"]
    description: str
    run: Callable[[Context], list[str]]

    def __post_init__(self):
        if not isinstance(self.id, str) or not self.id or any(c.isspace() for c in self.id):
            raise ValueError("check id must be a nonempty token")
        if self.trigger not in ("always", "pr"):
            raise ValueError("check trigger must be always or pr")
        if (not isinstance(self.description, str) or not self.description.strip()
                or "\n" in self.description or "\r" in self.description):
            raise ValueError("check description must be one nonempty line")
        if not callable(self.run):
            raise ValueError("check must be callable")


@dataclass(frozen=True)
class CheckPolicy:
    """Optional workspace policy for one built-in check.

    Unspecified fields retain the engine's own defaults. File patterns are
    checkout-relative, slash-separated globs; ** matches zero or more path
    components. Markdown scopes select sources, never link targets.
    """
    trigger: Literal["always", "pr"] | None = None
    description: str | None = None
    files: tuple[str, ...] | None = None
    exclude: tuple[str, ...] = ()
    required_files: tuple[str, ...] = ()
    located: bool | None = None
    message: str | None = None
    changed_only: bool = False
    allow_missing_output: bool = False

    def includes(self, path: Path) -> bool:
        return ((self.files is None or any(_matches(path, p) for p in self.files))
                and not self.excludes(path))

    def excludes(self, path: Path) -> bool:
        return any(_matches(path, p) for p in self.exclude)


def _finding(message, template, **fields):
    return message if template is None else template.format(message=message, **fields)


def read(root: Path, path: Path) -> str:
    return read_text(root, path)



# An inline backtick span cannot cross a blank line, exactly as in
# otto/skills/builder.py. Masking swaps non-newline bytes for spaces so byte
# offsets and reported line numbers stay exact.
_CODE_SPAN = re.compile(r"(?<!\\)(\x60+)(?!\x60)((?:(?!\n[ \t]*\n).)*?)(?<!\x60)\1(?!\x60)", re.S)


def _blank(match):
    """Replace a match with spaces, keeping every newline in place."""
    return re.sub(r"[^\n]", " ", match.group())


_link_scans = ContextVar("link_scans", default=None)


def _live_links(root, path):
    text = read(root, path)
    if "](" not in text:
        return
    # Links, anchors and workspace adapters can visit the same document.
    # Cache only the parse, by exact text, never file or target existence.
    scans = _link_scans.get()
    if scans is None:
        yield from _scan_links(text)
    else:
        if text not in scans:
            scans[text] = tuple(_scan_links(text))
        yield from scans[text]


def _scan_links(text):
    # Keep offsets and line breaks while ignoring the same fences as the
    # compatibility checks, then inline code spans, which are masked only
    # after fenced blocks so fences are already gone.
    live = _FENCE.sub(_blank, text)
    live = _CODE_SPAN.sub(_blank, live)
    line, previous = 1, 0
    for hit in LINK.finditer(live):
        # Large task tables have thousands of links. Count each gap once.
        line += text.count("\n", previous, hit.start())
        previous = hit.start()
        yield line, hit.group(1)


def _collect_local_links(root: Path, path: Path, *, located=False, message=None):
    """Collect missing-link findings and existing resolved targets for one file."""
    missing = []
    existing = []
    for line, value in _live_links(root, path):
        target = value.strip().split(' "', 1)[0].strip('<>')
        if target.startswith(('#', '/', '//')) or re.match(r'^[a-z][\w+.-]*:', target, re.I):
            continue
        target = unquote(target.split('#', 1)[0].split('?', 1)[0])
        if not target:
            continue
        location = f"{path.as_posix()}:{line}" if located else str(path)
        resolved = root / path.parent / target
        if resolved.exists():
            existing.append((line, location, target, resolved))
        else:
            missing.append((line, _finding(f'{location}: missing link target {target}', message,
                                           path=path.as_posix(), line=line, target=target)))
    return missing, existing


def _format_local_findings(path: Path, missing, existing, ignored: set, message=None) -> list[str]:
    findings = list(missing)
    for line, location, target, resolved in existing:
        if resolved in ignored:
            findings.append((line, _finding(f'{location}: link target {target} is gitignored',
                                            message, path=path.as_posix(), line=line, target=target)))
    return [finding for _, finding in sorted(findings, key=lambda entry: entry[0])]


def local_links(root: Path, path: Path, *, located=False, message=None) -> list[str]:
    """Check paths, not GitHub-generated anchor fragments or external URLs."""
    missing, existing = _collect_local_links(root, path, located=located, message=message)
    ignored = _gitignored_targets(root, existing)
    return _format_local_findings(path, missing, existing, ignored, message=message)


def local_links_batch(root: Path, paths, *, located=False, message=None, policy=None) -> list[str]:
    """Check an ordered set of Markdown sources with one Git ignore query.

    Callers select their live sources. Missing sources produce a finding in
    place, so the remaining files still get checked.
    """
    rows = []
    targets = []
    for path in paths:
        if error := _missing_source(root, path, policy):
            missing, existing = [(0, error)], []
        else:
            try:
                missing, existing = _collect_local_links(root, path, located=located, message=message)
            except FileNotFoundError:
                missing, existing = [(0, f"{path.as_posix()}: missing Markdown source")], []
        rows.append((path, missing, existing))
        targets.extend(existing)
    ignored = _gitignored_targets(root, targets)
    return [finding for path, missing, existing in rows
            for finding in _format_local_findings(path, missing, existing, ignored, message=message)]


def _has_git_dir(root: Path) -> bool:
    current = root.resolve()
    return any((parent / ".git").exists() for parent in (current, *current.parents))


def _gitignored_targets(root: Path, existing) -> set:
    """Return the resolved link targets Git ignores, checked in one batch.

    A missing git, a non-repository root or a Git error is treated as "nothing
    is ignored" so a local run never fails harder than the environment allows.
    """
    if not existing:
        return set()
    root = Path(root)
    if not _has_git_dir(root):
        return set()
    import subprocess
    resolved_root = root.resolve()
    names = {}
    # A large project table may link to the same file hundreds of times.
    for resolved in dict.fromkeys(row[3] for row in existing):
        try:
            name = resolved.resolve().relative_to(resolved_root).as_posix()
        except (OSError, ValueError):
            continue
        names.setdefault(name, []).append(resolved)
    if not names:
        return set()
    payload = b"".join(name.encode("utf-8") + b"\0" for name in names)
    try:
        done = subprocess.run(
            ["git", "-C", str(resolved_root), "check-ignore", "--stdin", "-z"],
            input=payload, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except OSError:
        return set()
    if done.returncode not in (0, 1):
        return set()
    ignored = set()
    for name in done.stdout.decode("utf-8", errors="replace").split("\0"):
        ignored.update(names.get(name, ()))
    return ignored

def _markdown_paths(root, excluded=None):
    # Prune generated and Git trees before traversing them. A checkout can
    # contain thousands of generated files and a complete Git history.
    paths = []
    for directory, folders, files in os.walk(root):
        here = Path(directory)
        if excluded is not None and here.is_relative_to(excluded):
            folders.clear()
            continue
        folders[:] = [name for name in folders if name not in (".git", ".generated")
                      and here / name != excluded]
        relative = here.relative_to(root)
        paths.extend(relative / name for name in (*folders, *files) if name.endswith(".md")
                     and here / name != excluded)
    return sorted(paths)


def _source_paths(root, excluded, policy):
    """Select Markdown sources, union required literal paths, exclude history.

    The default discovery and errors are deliberately unchanged. Required
    sources are reported separately even if missing; an exclusion cannot
    silently hide a required source.
    """
    discovered = _markdown_paths(root, excluded)
    if not policy:
        return discovered
    selected = {path for path in discovered if policy.includes(path)}
    required = {Path(path) for path in policy.required_files}
    for path in required:
        if (policy.excludes(path) or ".git" in path.parts or ".generated" in path.parts
                or (excluded is not None and (root / path).is_relative_to(excluded))):
            raise ValueError(f"{path.as_posix()}: required Markdown source is excluded")
    return sorted(selected | required)


def _missing_source(root, path, policy):
    if policy and path.as_posix() in policy.required_files:
        if not (root / path).resolve().is_relative_to(root.resolve()):
            return f"{path.as_posix()}: required Markdown source is outside the workspace"
        if not (root / path).is_file():
            return f"{path.as_posix()}: missing Markdown source"
    return None


def _link_anchors(context, target_pattern=None, *, located=False, excluded=None,
                  markdown_only=False, policy=None):
    """A relative Markdown link with a fragment must name a heading in its target.

    Direct callers retain the historical explicit-pattern domain. Workspace
    declarations can only narrow the default Markdown target domain.
    """
    root = context.root

    @cache  # Only for this pass. A later check may see refreshed views.
    def anchors(relative):
        return {anchor for _, _, anchor in markdown_heading_anchors(read(root, relative))}

    errors = []
    for path in _source_paths(root, excluded, policy):
        if missing := _missing_source(root, path, policy):
            errors.append(missing)
            continue
        for line, value in _live_links(root, path):
            address, _, fragment = value.strip().split(' "', 1)[0].strip("<>").partition("#")
            if not fragment or re.match(r"^([a-z][\w+.-]*:|/)", address, re.I):
                continue
            target = posixpath.normpath((path.parent / (address or path.name)).as_posix())
            if (markdown_only or target_pattern is None) and not target.endswith(".md"):
                continue
            if (target_pattern is not None and not re.fullmatch(target_pattern, target)):
                continue
            if (root / target).is_file() and fragment not in anchors(Path(target)):
                location = f"{path.as_posix()}:{line}" if located else path.as_posix()
                errors.append(_finding(
                    f"{location}: link to {target}#{fragment} matches no heading in that file; point the link at a heading that exists",
                    policy.message if policy else None, path=path.as_posix(), line=line,
                    target=target, fragment=fragment))
    return errors


def _body(context):
    if context.body_file:
        return context.body_file.read_text(encoding='utf-8')
    if context.event:
        return json.loads(context.event.read_text(encoding='utf-8')).get('pull_request', {}).get('body') or ''
    return ''


# Software template only. Workspaces opt in from their checks.register factory.
def software_decision_checks(workspace, *, assess, reviews, approvals):
    """Bind the software PR checks to three named local readers.

    assess(check, record, before, after, body) returns a Record of verified
    evidence for this ref, or raises ValueError with the local objection.
    before/after map document names to text. The binding owns body syntax,
    materiality, reasoning, source verification and pending decision identity.
    For a non-material edit to an existing gap it may return None. A gap
    retirement has an empty after mapping. Mark unresolved planning items
    with pending and give the actual next-decision.

    reviews(ref, documents) reads the declared stops and authenticated ledger
    projections as {row: (limit, ((receipt, ReviewRequest or ReviewReport), ...))}.
    Include reservations and every independent round, including HOLDs.

    approvals(context) returns the required decisions from trusted policy,
    keyed by (purpose, RecordRef). Each StateRead supplies the current DT
    decision, subject, purpose, actor, allowed actors and approved Git head.
    A missing/withdrawn decision remains required, with MissingDecision.
    The binding resolves provider identity and supersession on each read.
    No review stop or approval is implicit in a route or a PR body.
    """
    def local(name):
        return workspace.local_hook(name, declaration=("checks", "register"))

    assess, reviews, approvals = local(assess), local(reviews), local(approvals)

    def entry(name, description):
        def run(context):
            try:
                if (context.root.resolve() != workspace.root or not context.base
                        or bool(context.event) == bool(context.body_file)):
                    raise ValueError("supply the workspace, trusted base and one PR body source")
                body = _body(context)
                if not isinstance(body, str):
                    raise ValueError("expected a text PR body")
                return _software_findings(workspace, context, name, body, assess, reviews, approvals)
            except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
                return [f"cannot verify {name}: {exc}"]
        return Check(name, "pr", description, run)

    return (
        entry(COMPLETION_ASSESSMENT, "Check integrated completion and linked gap dispositions"),
        entry("gap-boundary", "Check the problem, intended result and independent closure"),
        entry("planning-evidence", "Check planning sources, decisions and testable completion"),
        entry("review-budget", "Preserve agreed review stops and consumed rounds"),
        entry("current-approval", "Check current authority on the approved record bytes"),
    )


def _removed_sources(workspace, kind, tracked, subjects):
    directory = workspace.paths[kind.root].relative_to(workspace.root)
    present = {item.source.path for item in subjects}
    for path in sorted(tracked - present):
        if Path(path).is_relative_to(directory):
            relative = Path(path).relative_to(directory)
            if any(_matches(relative, pattern) for pattern in kind.files):
                yield path


def _software_changes(workspace, base, batch, name):
    """Yield the affected canonical records and the two document versions."""
    from . import records, templates
    from .core.records import Record
    from .ids import RecordRef, SourceLocation, identity_from_path

    root = workspace.root
    # Compare against a pinned tree, never executing an adapter from history.
    # Include additions outside the index and records absent from the candidate.
    tracked = set(templates._git(root, "ls-tree", "-r", "--name-only", "-z",
                                 base, "--", ".").split("\0"))
    changed = set(templates._git(root, "diff", "--relative", "--no-renames",
                                 "--name-only", "-z", base, "--", ".").split("\0"))
    kind = "gap" if name == "gap-boundary" else "project"
    subjects = [item for item in batch.records if item.ref.kind == kind]
    declaration = next((k for k in workspace.record_kinds if k.name == kind), None)
    if declaration is None:
        return
    removed = set()
    if name in ("review-budget", "gap-boundary"):
        removed = set(_removed_sources(workspace, declaration, tracked, subjects))
        for path in sorted(removed):
            ref = RecordRef(kind, identity_from_path(kind, workspace.ids[kind], path))
            subjects.append(Record(ref, SourceLocation(path, 1)))

    for record in subjects:
        path = record.source.path
        files = templates.COMMON if kind == "project" else (Path(path).name,)
        paths = {file: Path(path).with_name(file).as_posix() for file in files}
        if path not in removed and all(p in tracked and p not in changed for p in paths.values()):
            continue
        after = {} if path in removed else {
            file: records._read_source(workspace, p) for file, p in paths.items()}
        before = {file: templates._git(root, "cat-file", "blob", f"{base}:./{p}")
                  for file, p in paths.items() if p in tracked}
        yield declaration, record, before, after


def _software_findings(workspace, context, name, body, assess, reviews, approvals):
    from . import records, templates
    from .core import lifecycle
    from .core.delivery import _state
    from .core.records import Record
    from .transitions import _project_done

    base = templates._base_commit(workspace.root, context.base)
    context = replace(context, base=base)
    batch = records.load_records(workspace)
    if name == "current-approval":
        return _approval_errors(workspace, context, batch, approvals)

    errors = []
    for declaration, record, before, after in _software_changes(workspace, base, batch, name):
        location = f"{record.source.path}:{record.source.line}"
        try:
            if name == "review-budget":
                if not after:
                    raise ValueError("restore the project and its review history")
                if not _review_amended(record.ref, before, after, reviews):
                    continue
                required = ["amendment"]
            elif name == COMPLETION_ASSESSMENT:
                needs = lifecycle.requiring(COMPLETION_ASSESSMENT)
                status = "status" if declaration.reader == "frontmatter" else "Status"
                state = batch.category(record.ref, status) or _state(record)
                if state not in needs:
                    continue
                old_status, _, gaps = _previous_project(declaration, record, before)
                if old_status in needs:
                    continue
                errors.extend(_project_done(workspace, replace(record, status=state)))
                gaps.update(str(row.target) for row in batch.relationships
                            if row.source == record.ref and row.target.kind == "gap")
                required = ["landing", "focused-proof", "remaining-claims", "review-disposition",
                            *sorted(gaps or {"gap-disposition"})]
            elif name == "planning-evidence":
                if not _planning_changed(declaration, record, before, after):
                    continue
                required = ["prior-art", "approach", "decision-source", "challenge", "completion"]
            else:
                required = ["problem", "intended-result", "closure", "boundary"]
            evidence = assess(name, record, before, after, body)
            if evidence is None and name == "gap-boundary" and before and after:
                continue
            if not body.strip():
                raise ValueError("supply the PR assessment")
            if not isinstance(evidence, Record) or evidence.ref != record.ref:
                raise ValueError(f"supply verified evidence for {record.ref}")
            if name == "planning-evidence" and "pending" in evidence.fields:
                required.append("next-decision")
            _require_evidence(evidence, required)
            if name == "review-budget":
                amendment = evidence.fields["amendment"]
                if amendment not in body:
                    raise ValueError("disclose the authorised review amendment in the PR body")
                errors.extend(_approval_errors(workspace, context, batch, approvals,
                                               required=(record.ref, amendment)))
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            errors.append(f"{location}: {record.ref}: {exc}")
    return errors


def _previous_project(kind, record, before):
    """Use the record reader's metadata and edges, including removed gap links."""
    from . import records
    if "plan.md" not in before:
        return None, None, set()
    text, path = before["plan.md"], record.source.path
    live = records.live_lines(text)
    fields, locations, offset = {}, {}, 0
    if kind.reader == "frontmatter":
        fields, locations, offset = records._frontmatter(text, path)
    _, title = records._title(live, offset, path)
    records._header_fields(live, title, path, fields, locations)
    rows = records._relationship_rows(text, live, path, record.ref, title)
    key = "status" if offset else "Status"
    status = fields.get(key, "")
    binding = kind.field_bindings.get(key)
    category = binding.categories.get(status) if binding else None
    return (category or status.strip().lower(), locations.get(key),
            {str(row.target) for row in rows if row.target.kind == "gap"})


def _planning_changed(kind, record, before, after):
    from .templates import read_task_rows

    def scope(documents):
        return tuple(replace(row, progress="", line=0)
                     for row in read_task_rows(documents.get("tasks.md", "")))

    if before.get("inputs.md") != after["inputs.md"] or scope(before) != scope(after):
        return True
    if before.get("plan.md") == after["plan.md"]:
        return False
    # A status-only transition has its own gates. Do not require the author
    # to restate unchanged planning decisions just to record completion.
    _, previous, _ = _previous_project(kind, record, before)
    if previous is None or record.status_location != previous:
        return True
    old, new = before["plan.md"].splitlines(), after["plan.md"].splitlines()
    line = previous.line
    return old[:line - 1] != new[:line - 1] or old[line:] != new[line:]


def _require_evidence(record, required):
    from .builtins import guard
    from .core.delivery import PLACEHOLDERS
    from .declarations import RecordHandle
    from .markdown import is_placeholder

    source = record.source.path
    handle = RecordHandle("evidence", record.ref, source, "", record)
    for field in required:
        value = record.fields.get(field)
        if (guard("field-present", {"record": handle, "field": field}, source)
                or not isinstance(value, str)
                or is_placeholder(value, PLACEHOLDERS | {"todo", "placeholder"})):
            raise ValueError(f"supply verified {field} evidence")


def _review_amended(ref, before, after, reviews):
    from .core.review import MultiRepositoryReviewRequest, ReviewReport, ReviewRequest

    def ledger(documents):
        stops = reviews(ref, documents)
        receipts = set()
        for row, (limit, rounds) in stops.items():
            if (not isinstance(row, str) or not row.strip()
                    or type(limit) is not int or not isinstance(rounds, tuple)
                    or len(rounds) > limit):
                raise ValueError(f"{row}: expected a finite allowance covering all rounds")
            for number, (receipt, result) in enumerate(rounds, 1):
                request = result
                if isinstance(result, ReviewReport):
                    result.evidence(receipt)
                    request = result.request
                if (not isinstance(request, (ReviewRequest, MultiRepositoryReviewRequest))
                        or (request.project, request.row, request.round) != (ref.id, row, number)
                        or not isinstance(receipt, str) or not receipt.strip() or receipt in receipts):
                    raise ValueError(f"{row}: reconcile the original review reservation")
                receipts.add(receipt)
        return stops

    old = ledger(before) if before else {}
    new = ledger(after)
    for row, (_, history) in old.items():
        current = new.get(row, (0, ()))[1]
        for index, (receipt, result) in enumerate(history):
            if index < len(current):
                key, updated = current[index]
                if isinstance(updated, ReviewReport) and not isinstance(result, ReviewReport):
                    updated = updated.request
                if key == receipt and updated == result:
                    continue
            raise ValueError(f"{row}: restore the original consumed review round {index + 1}")
    def allowances(stops):
        return {row: limit for row, (limit, _) in stops.items()}

    return bool(before) and allowances(old) != allowances(new)


def _approval_errors(workspace, context, batch, approvals, required=None):
    from .builtins import guard
    from .core.delivery import _present, _sha
    from .declarations import DecisionEvidence, StateRead
    from .templates import COMMON

    def observe():
        # Capture immutable identities before resolving any approved content.
        observed = {}
        for (purpose, ref), state in approvals(context).items():
            if not isinstance(state, StateRead) or state.findings:
                raise ValueError(f"{ref}: reconcile the required {purpose} decision")
            values = state.values
            decision = values.get("decision")
            actor, head = values.get("actor"), values.get("head")
            if (not isinstance(decision, DecisionEvidence) or decision.found is not True
                    or not _present(decision.evidence) or values.get("subject") != ref
                    or not _present(purpose) or values.get("purpose") != purpose
                    or not _present(actor) or guard("actor-allowed", values, str(ref))
                    or not _sha(head)):
                raise ValueError(f"{ref}: obtain current authorised {purpose} approval "
                                 "on the exact head")
            observed[purpose, ref] = (decision.evidence, actor, head)
        return observed

    decisions = observe()
    if required:
        ref, amendment = required
        if decisions.get(("review-budget", ref), (None,))[0] != amendment:
            return [f"{ref}: supply the owner's current review budget amendment"]
    records = {record.ref: record for record in batch.records}
    errors = []
    boundaries = []
    for (purpose, ref), (_, _, head) in decisions.items():
        if ref not in records:
            errors.append(f"{ref}: restore the approved record")
            continue
        path = Path(records[ref].source.path)
        paths = [path.with_name(name) for name in COMMON] if ref.kind == "project" else [path]
        boundaries.append((purpose, paths, GrandfatherBoundary.from_base(workspace.root, head, paths)))
    # Resolve the original immutable blobs first. Recheck mutable authority,
    # then compare the actual merge bytes after the last external observation.
    if decisions != observe():
        errors.append("approval changed during verification, obtain a current decision")
    for purpose, paths, approved in boundaries:
        for source in paths:
            if approved.requires_check(source):
                errors.append(f"{source}: {purpose} approval does not cover these bytes")
    return errors


def skill_config(workspace):
    """Return the workspace's single resolved immutable skill configuration."""
    return workspace.skill_config


def _skill_findings(workspace, *, allow_missing_output=False, composed=None):
    check_packages, output_root, expected_packages = _skill_package_readers()
    config = skill_config(workspace)
    if allow_missing_output:
        # A clean checkout can declare generated output optional until built.
        # Still validate source rendering and the output path's safety. An
        # existing (even empty) output must pass the full currency check.
        try:
            if not output_root(workspace.root, config).exists():
                expected_packages(workspace.root, config, composed=composed)
                return []
        except (OSError, UnicodeError, ValueError) as exc:
            return [str(exc)]
    errors = check_packages(workspace.root, config, composed=composed)
    # The engine identifies the package and the affected file in these two
    # drift diagnostics. Attach that real path, never an invented line.
    located = []
    for message in errors:
        name, sep, detail = message.partition(": ")
        if sep and name.startswith(config.namespace) and re.fullmatch(r"[a-z0-9-]+", name):
            filename = {"generated SKILL.md is stale": "SKILL.md",
                        "ownership/source marker is stale": config.marker}.get(detail)
            if filename:
                message = f"{(config.output / name / filename).as_posix()}: {message}"
        located.append(message)
    return located


# --- Declared table checks and validated emission (DS-4a) ------------------
# The sole validated-emission integration: one evaluation validates located
# rows (types, states, keys through the DS-3 selector, references) and the
# same evaluation decides emission. Row relations are built exactly in the
# direction the declaration names and wired into the batch the graph
# serves; no second emission path exists. DS-2's FieldBinding and graph
# types and DS-3's selector are consumed read-only.

_ROW_REF_EMPTY = frozenset({"", "—", "–", "-", "none"})
_ROW_EMPTY = frozenset({"", "—", "–"})
_ISSUE_URL = re.compile(r"^https?://github\.com/([^/]+)/([^/]+)/issues/(\d+)/?$")


@dataclass(frozen=True)
class RowRelation:
    """One named direction a declared row column may emit.

    ``direction="out"`` emits owner -> target; ``direction="in"`` emits
    target -> owner (for example an issue row of a release ledger).
    ``ref`` overrides the column binding's target kind when given.
    """

    column: str
    relation: str
    role: str
    direction: str = "out"
    ref: str | None = None

    def __post_init__(self):
        for label, value in (("column", self.column), ("relation", self.relation)):
            if not isinstance(value, str) or not value or value != value.strip():
                raise ValueError(f"row relation {label} must be a nonempty string")
        if not isinstance(self.role, str) or not self.role or self.role != self.role.strip():
            raise ValueError("row relation role must be a nonempty string")
        if self.direction not in ("out", "in"):
            raise ValueError("row relation direction must be 'out' or 'in'")
        if self.ref is not None and (not isinstance(self.ref, str) or not self.ref):
            raise ValueError("row relation ref must be a nonempty kind name")


@dataclass(frozen=True)
class DeclaredTable:
    """Declaration of one logical table checked on every matching owner.

    ``columns`` are DS-2 ``FieldBinding`` objects naming the authored cell
    shapes; a ``ref`` column without a matching ``RowRelation`` is
    validation-only. ``owner_when`` pairs of (field, value) restrict the
    declaration to owners whose authored fields match (the witnessed
    series field choosing between Posts layouts). Emission additionally
    requires, when declared, the owner's status in
    ``owner_emit_states``, the row's ``row_state_column`` value in
    ``row_emit_states``, and a truthy ``gate`` hook result. ``gate`` is a
    ``local:<name>`` declaration resolved through DS-6's lookup.
    """

    name: str
    header: tuple[str, ...]
    owner_kind: str
    document: str = "."
    heading: str | None = None
    heading_level: int = 2
    match: str = "one"
    layout: str = "exclusive"
    key_column: str | None = None
    leading_token: bool = False
    holder_column: str | None = None
    columns: tuple = ()
    relations: tuple = ()
    unset: str | None = None
    owner_emit_states: tuple[str, ...] | None = None
    row_state_column: str | None = None
    row_emit_states: tuple[str, ...] | None = None
    owner_when: tuple = ()
    gate: str | None = None

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name or self.name != self.name.strip():
            raise ValueError("declared table name must be a nonempty string")
        if not isinstance(self.owner_kind, str) or not self.owner_kind:
            raise ValueError("declared table owner_kind must be a nonempty string")
        header = tuple(self.header)
        if (not header or not all(isinstance(c, str) and c for c in header)
                or len(set(header)) != len(header)):
            raise ValueError("declared table header must be unique nonempty columns")
        object.__setattr__(self, "header", header)
        if self.match not in ("one", "all"):
            raise ValueError("declared table match must be 'one' or 'all'")
        if self.layout not in ("exclusive", "omit"):
            raise ValueError("declared table layout must be 'exclusive' or 'omit'")
        columns = tuple(self.columns)
        names = [column.name for column in columns]
        if len(set(names)) != len(names):
            raise ValueError("declared table column names must be unique")
        unknown = [name for name in names if name not in header]
        if unknown:
            raise ValueError(f"declared table columns not in header: {unknown!r}")
        object.__setattr__(self, "columns", columns)
        relations = tuple(self.relations)
        by_name = {column.name: column for column in columns}
        for relation in relations:
            if not isinstance(relation, RowRelation):
                raise ValueError("declared table relations must be RowRelation values")
            column = by_name.get(relation.column)
            if column is None or column.type != "ref":
                raise ValueError(
                    f"row relation column {relation.column!r} must name a declared ref column")
        object.__setattr__(self, "relations", relations)
        if self.key_column is not None and self.key_column not in header:
            raise ValueError(f"unknown table key column {self.key_column!r}")
        if self.holder_column is not None and self.holder_column not in header:
            raise ValueError(f"unknown table holder column {self.holder_column!r}")
        if self.row_state_column is not None and self.row_state_column not in header:
            raise ValueError(f"unknown table state column {self.row_state_column!r}")
        if (self.row_state_column is None) != (self.row_emit_states is None):
            raise ValueError("row_state_column and row_emit_states must be declared together")
        for label, values in (("owner_emit_states", self.owner_emit_states),
                              ("row_emit_states", self.row_emit_states)):
            if values is not None:
                values = tuple(values)
                if not values or not all(isinstance(v, str) and v for v in values):
                    raise ValueError(f"{label} must be nonempty declared state words")
                object.__setattr__(self, label, values)
        pairs = []
        for pair in self.owner_when:
            field_name, value = pair
            if not isinstance(field_name, str) or not field_name or not isinstance(value, str):
                raise ValueError("owner_when pairs must be (field, value) strings")
            pairs.append((field_name, value))
        object.__setattr__(self, "owner_when", tuple(pairs))

    def applies_to(self, record) -> bool:
        return (record.ref.kind == self.owner_kind
                and all(record.fields.get(field) == value
                        for field, value in self.owner_when))


def _cell_is_empty(value: str, binding) -> bool:
    text = value.strip()
    if binding.type == "ref":
        return text.casefold() in _ROW_REF_EMPTY
    return text in _ROW_EMPTY


def _resolve_issue_cell(label, target, binding, workspace, location):
    """Canonical issue ref for one cell token; raises LocatedError."""
    from .records import canonical_issue_id
    from .ids import LocatedError, RecordRef
    repository = workspace.config.issue_repository
    if target is not None:
        url = _ISSUE_URL.match(target)
        if not url:
            raise LocatedError(location,
                               f"column {binding.name!r} issue link {target!r} "
                               "is not a GitHub issue URL")
        canonical = f"{url.group(1)}/{url.group(2)}#{int(url.group(3))}"
        label_text = label.strip()
        if re.fullmatch(r"([A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-]+#\d+|#\d+|\d+)", label_text):
            try:
                labelled = canonical_issue_id(label_text, repository)
            except ValueError:
                labelled = None
            if labelled != canonical:
                raise LocatedError(location,
                                   f"issue label {label!r} disagrees with its URL {target!r}")
    else:
        try:
            canonical = canonical_issue_id(label, repository)
        except ValueError as exc:
            raise LocatedError(location, f"column {binding.name!r}: {exc}") from exc
    inventory = workspace.config.issue_inventory
    if inventory is not None and canonical not in inventory:
        raise LocatedError(location,
                           f"unknown issue issue:{canonical} outside the closed inventory")
    return RecordRef("issue", canonical)


def _resolve_ref_cell(record, row, document, table, binding, text, target,
                      workspace, refs, by_path):
    """Resolve one non-issue ref token to its canonical RecordRef."""
    from .ids import LocatedError, RecordRef
    location = row.source

    def by_target_path(raw):
        path_part, _, fragment = raw.partition("#")
        joined = posixpath.normpath(
            posixpath.join(posixpath.dirname(document), path_part))
        candidates = list(by_path.get(joined, ()))
        if fragment:
            anchored = [r for r in candidates if by_path.sources[r].anchor == fragment]
            if anchored:
                candidates = anchored
        typed = [r for r in candidates if r.kind == binding.ref]
        if len(typed) == 1:
            return typed[0]
        if not candidates:
            raise LocatedError(location,
                               f"column {binding.name!r} names unknown {binding.ref} "
                               f"at {raw!r}")
        raise LocatedError(location,
                           f"column {binding.name!r} reference {raw!r} is ambiguous "
                           "or names the wrong kind")

    if target is not None:
        return by_target_path(target)
    typed = re.fullmatch(r"([a-z0-9]+(?:-[a-z0-9]+)*):(.+)", text)
    if typed:
        if typed.group(1) != binding.ref:
            raise LocatedError(location,
                               f"column {binding.name!r} names kind {typed.group(1)!r}, "
                               f"expected {binding.ref!r}")
        resolved = RecordRef(binding.ref, typed.group(2))
    elif text.endswith(".md"):
        return by_target_path(text)
    else:
        resolved = RecordRef(binding.ref, text)
    if resolved not in refs:
        raise LocatedError(location,
                           f"column {binding.name!r} names unknown {resolved}")
    return resolved


def _validate_row(table, owner, row, document, workspace, refs, by_path):
    """Validate one row; return (errors, {column: [(ref, authored_role)]}).

    A required singleton ref is exactly one actual value: blank and
    em-dash spellings are located refusals here, never a vacuous pass
    over an empty list.
    """
    from .records import _value_tokens
    from .ids import LocatedError as _LocatedError
    errors = []
    resolved_refs: dict[str, list] = {}
    for binding in table.columns:
        value = row.cells.get(binding.name, "")
        if _cell_is_empty(value, binding):
            if binding.allow_empty:
                continue
            if binding.required:
                errors.append(f"{row.source.path}:{row.source.line}: column "
                              f"{binding.name!r} is required and empty in table "
                              f"{table.name!r}")
            else:
                errors.append(f"{row.source.path}:{row.source.line}: column "
                              f"{binding.name!r} is empty in table {table.name!r}; "
                              "declare allow_empty to permit an empty value")
            continue
        try:
            if binding.type == "text":
                continue
            if binding.type == "one_of":
                candidate = value.split(";", 1)[0].strip()
                if candidate not in binding.one_of:
                    raise _LocatedError(row.source,
                                        f"column {binding.name!r} value {candidate!r} is not "
                                        f"one of {', '.join(binding.one_of)}")
            elif binding.type == "url":
                from urllib.parse import urlparse
                parsed = urlparse(value.strip())
                if parsed.scheme not in ("http", "https") or not parsed.netloc:
                    raise _LocatedError(row.source,
                                        f"column {binding.name!r} value {value!r} is not an "
                                        "http(s) URL")
            elif binding.type == "lifecycle":
                if value.strip() not in binding.categories:
                    raise _LocatedError(row.source,
                                        f"column {binding.name!r} value {value.strip()!r} is "
                                        "not a declared state word")
            elif binding.type == "date":
                from .core.lifecycle import parse_declared_date
                parse_declared_date(value, roles=(binding.date_role,),
                                    unset=table.unset)
            elif binding.type == "date-range":
                from .core.lifecycle import parse_declared_date_range
                parse_declared_date_range(value, unset=table.unset)
            elif binding.type == "ref":
                tokens = _value_tokens(value)
                if not binding.many and len(tokens) != 1:
                    raise _LocatedError(row.source,
                                        f"column {binding.name!r} takes exactly one value, "
                                        f"found {len(tokens)}")
                if not tokens:
                    raise _LocatedError(row.source,
                                        f"column {binding.name!r} is required and empty in "
                                        f"table {table.name!r}")
                seen = []
                for text, target, authored_role in tokens:
                    if binding.ref == "issue":
                        resolved = _resolve_issue_cell(text, target, binding,
                                                       workspace, row.source)
                    else:
                        resolved = _resolve_ref_cell(owner, row, document, table,
                                                     binding, text, target, workspace,
                                                     refs, by_path)
                    if (resolved, authored_role) not in seen:
                        seen.append((resolved, authored_role))
                resolved_refs[binding.name] = seen
            else:  # pragma: no cover - config owns the closed type vocabulary
                raise _LocatedError(row.source,
                                    f"column {binding.name!r} has unknown type "
                                    f"{binding.type!r}")
        except _LocatedError as exc:
            errors.append(str(exc))
        except ValueError as exc:
            errors.append(f"{row.source.path}:{row.source.line}: column "
                          f"{binding.name!r}: {exc}")
    return errors, resolved_refs


@dataclass(frozen=True)
class _DeclaredFinding:
    # The table ordinal (not its name or equality) and owner identify the
    # declaration occurrence, even when two findings render identically.
    table: int
    owner: object
    message: str
    source: object = None
    outside_gate: bool = False


@dataclass(frozen=True)
class _DeclaredEvaluation:
    findings: tuple
    emitted: tuple
    external: frozenset
    accepted_rows: tuple
    documents: frozenset
    # Preserve the selected occurrences for coordinate-only relocation,
    # including refused and gated rows and their physical header provenance.
    located_tables: tuple = ()
    unresolved_paths: frozenset = frozenset()
    coordinate_independent_gates: frozenset = frozenset()

    @property
    def errors(self):
        return [finding.message for finding in self.findings]


def _select_declared_table(table, owner, text):
    from .tables import select_table
    return select_table(
        text, owner=owner, table=table.name, header=table.header,
        document=table.document, heading=table.heading,
        heading_level=table.heading_level, match=table.match,
        layout=table.layout, key_column=table.key_column,
        leading_token=table.leading_token, holder_column=table.holder_column)


def _evaluate_declared_tables(workspace, batch, tables):
    """One validation pass deciding refusal, emission and projection eligibility.

    Keep structured occurrence diagnostics, including gate exceptions' actual
    sources, for grandfathering; never infer scope from rendered messages. A row
    emits only when this validation reports no error for it, the owner
    and row state gates pass, and any named local gate hook accepts it.
    Invalid or gated rows emit nothing and materialize no record.
    """
    from .core.records import RelationshipRow
    from .ids import LocatedError
    from .tables import resolve_document
    tables = tuple(tables)
    for table in tables:
        if not isinstance(table, DeclaredTable):
            raise ValueError("declared tables must be DeclaredTable values")
    findings = []
    documents = set()
    located_tables = []
    unresolved_paths = set()
    emitted: list = []
    emitted_keys = set()
    external = set()
    accepted_rows = []
    coordinate_independent_gates = set()
    refs = {record.ref for record in batch.records}
    by_path: dict[str, list] = {}

    class _ByPath(dict):
        pass

    by_path = _ByPath()
    by_path.sources = {}
    for record in batch.records:
        by_path.setdefault(record.source.path, []).append(record.ref)
        by_path.sources[record.ref] = record.source
    for ordinal, table in enumerate(tables):
        owners = [record for record in batch.records if table.applies_to(record)]
        if not owners:
            continue

        def report(message, owner=None, source=None, *, outside_gate=False):
            findings.append(_DeclaredFinding(
                ordinal, owner.ref if owner is not None else None,
                message, source, outside_gate))

        hook = None
        hook_failed = False
        if table.gate is not None:
            try:
                registration = getattr(workspace.config, "adapters", None)
                declaration = (("adapters", "tables")
                               if getattr(registration, "tables", None) is not None
                               else ("checks", "register"))
                hook = workspace.local_hook(table.gate, declaration=declaration)
                # This is the named callable's explicit semantic contract,
                # not an inference from its result or a second invocation.
                try:
                    independent = getattr(hook, "otto_coordinate_independent", False) is True
                except Exception:
                    independent = False
                if independent:
                    coordinate_independent_gates.add(ordinal)
            except LocatedError as exc:
                report(str(exc), source=exc.source)
                hook_failed = True
        for owner in owners:
            document = None
            try:
                document = resolve_document(owner.source.path, table.document)
                documents.add(document)
                text = read(workspace.root, Path(document))
            except LocatedError as exc:
                unresolved_paths.add(owner.source.path)
                if document is not None:
                    unresolved_paths.add(document)
                report(str(exc), owner, exc.source)
                continue
            except (OSError, UnicodeError, ValueError) as exc:
                unresolved_paths.add(owner.source.path)
                if document is not None:
                    unresolved_paths.add(document)
                report(f"{owner.source.path}:{owner.source.line}: cannot read "
                       f"declared table document for {table.name!r}: {exc}",
                       owner, owner.source)
                continue
            try:
                located = _select_declared_table(table, owner, text)
            except LocatedError as exc:
                unresolved_paths.update((owner.source.path, document))
                report(str(exc), owner, exc.source)
                continue
            located_tables.append((ordinal, owner.ref, located))
            owner_gate = (table.owner_emit_states is None
                          or owner.status in table.owner_emit_states)
            for row in located.rows:
                row_errors, resolved_refs = _validate_row(
                    table, owner, row, located.document, workspace, refs, by_path)
                for message in row_errors:
                    report(message, owner, row.source)
                if row_errors or hook_failed or not owner_gate:
                    continue
                if (table.row_state_column is not None
                        and row.cells.get(table.row_state_column, "").strip()
                        not in table.row_emit_states):
                    continue
                if hook is not None:
                    try:
                        accepted = hook(owner, row)
                    except LocatedError as exc:
                        report(str(exc), owner, exc.source, outside_gate=True)
                        continue
                    except Exception as exc:
                        report(f"{row.source.path}:{row.source.line}: local gate "
                               f"{table.gate!r} failed: {exc}", owner, row.source)
                        continue
                    if not accepted:
                        continue
                # Stage the whole row. A late role disagreement must not
                # leak any earlier edge or external endpoint.
                staged = []
                staged_external = set()
                role_errors = []
                for relation in table.relations:
                    binding = {c.name: c for c in table.columns}[relation.column]
                    target_kind = relation.ref or binding.ref
                    for target, authored_role in resolved_refs.get(relation.column, ()):
                        if target_kind != binding.ref or target.kind != target_kind:
                            continue
                        if authored_role and authored_role != relation.role:
                            role_errors.append(
                                f"{row.source.path}:{row.source.line}: column "
                                f"{relation.column!r} role {authored_role!r} disagrees "
                                f"with declared role {relation.role!r}")
                            continue
                        if relation.direction == "out":
                            source, dest = owner.ref, target
                        else:
                            source, dest = target, owner.ref
                        emitted_row = RelationshipRow(
                            source, relation.relation, dest, relation.role,
                            row.source.path, row.source.line,
                            declared_membership=True)
                        staged.append(emitted_row)
                        if target.kind == "issue":
                            staged_external.add(target)
                        if source.kind == "issue":
                            staged_external.add(source)
                if role_errors:
                    for message in role_errors:
                        report(message, owner, row.source)
                    continue
                accepted_rows.append((table, row))
                for emitted_row in staged:
                    key = (emitted_row.source, emitted_row.kind,
                           emitted_row.target, emitted_row.role,
                           emitted_row.source_path, emitted_row.source_line)
                    if key not in emitted_keys:
                        emitted_keys.add(key)
                        emitted.append(emitted_row)
                external.update(staged_external)
    return _DeclaredEvaluation(tuple(findings), tuple(emitted), frozenset(external),
                               tuple(accepted_rows), frozenset(documents),
                               tuple(located_tables), frozenset(unresolved_paths),
                               frozenset(coordinate_independent_gates))


def check_declared_tables(workspace, batch, tables) -> list[str]:
    """Located refusals for declared tables on the bound batch.

    This is the same validation that decides emission: a row refused
    here emits no relation.
    """
    provider = getattr(workspace, "_declared_provider", None)
    if provider is not None:
        ordinals = _registered_table_ordinals(provider.tables, tuple(tables))
        if batch is not provider.verified_batch():
            raise DeclaredTableSubsetError("registered checks require the current canonical batch")
        return [finding.message for ordinal in ordinals
                for finding in provider._evaluation.findings if finding.table == ordinal]
    return _evaluate_declared_tables(workspace, batch, tables).errors


def emit_declared_tables(workspace, batch, tables, *, _evaluated=None):
    """Return the bound batch with validated row relations wired in.

    Only rows passing the check's own validation (and the declared
    state/local gates) emit; repeated located memberships keep their
    own edge and source, while the external issue identity is recorded
    once in ``external_refs``. No record is materialized for an issue.
    """
    provider = getattr(workspace, "_declared_provider", None)
    if provider is not None:
        ordinals = _registered_table_ordinals(provider.tables, tuple(tables))
        if (_evaluated is not None or batch is not provider.verified_batch()
                or ordinals != tuple(range(len(provider.tables)))):
            raise DeclaredTableSubsetError(
                "registered emission requires the current canonical batch and full declaration order")
        return batch
    result = (_evaluate_declared_tables(workspace, batch, tables)
              if _evaluated is None else _evaluated)
    return _emit_evaluated(batch, result)


def _emit_evaluated(batch, result):
    from .records import RecordBatch
    relationships = tuple(batch.relationships)
    # Exact repeated emission of one located membership is idempotent.
    # An ordinary authored edge is not that membership, even when its
    # endpoints and role coincide. Preserve both provenance classes.
    def occurrence_key(row):
        return (row.source, row.kind, row.target, row.role,
                row.source_path, row.source_line, row.declared_membership)

    known = {occurrence_key(row) for row in relationships}
    merged = list(relationships)
    for row in result.emitted:
        key = occurrence_key(row)
        if key not in known:
            known.add(key)
            merged.append(row)
    external_refs = tuple(sorted(set(batch.external_refs) | result.external))
    return RecordBatch(tuple(batch.records), tuple(merged),
                       batch.categories, batch.dates, external_refs, result.accepted_rows)


# --- Grandfathering (DS-4b) ------------------------------------------------


def _grandfather_path(path):
    """Require a canonical, workspace-relative authored path, not an alias."""
    from pathlib import PurePosixPath
    if isinstance(path, Path):
        path = path.as_posix()
    if (not isinstance(path, str) or not path or "\\" in path
            or any(ord(char) < 32 or ord(char) == 127 for char in path)):
        raise ValueError(f"invalid grandfathering path {path!r}")
    parsed = PurePosixPath(path)
    if (parsed.is_absolute() or path == "." or ".." in parsed.parts
            or parsed.as_posix() != path):
        raise ValueError(f"invalid grandfathering path {path!r}")
    return path


@dataclass(frozen=True)
class GrandfatherBoundary:
    """An explicit adoption boundary: eligible path -> exact byte SHA-256.

    The inventory is scoped to authored sources admitted by the caller, not
    every file in the repository. New/unlisted, renamed, missing, nonregular
    or byte-changed sources need checking regardless of lifecycle state.
    Base mode snapshots the same inventory from a pinned Git commit; neither
    mode reads the index or follows renames. No records or targets are removed.
    """

    root: Path
    inventory: object

    def __post_init__(self):
        from collections.abc import Mapping
        from types import MappingProxyType
        root = Path(self.root).resolve(strict=True)
        if not root.is_dir():
            raise ValueError(f"grandfathering root is not a directory: {root}")
        if not isinstance(self.inventory, Mapping):
            raise ValueError("grandfathering inventory must map paths to SHA-256 digests")
        admitted = {}
        for path, digest in self.inventory.items():
            path = _grandfather_path(path)
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise ValueError(f"invalid grandfathering SHA-256 for {path!r}")
            if path in admitted:
                raise ValueError(f"duplicate grandfathering path {path!r}")
            admitted[path] = digest
        object.__setattr__(self, "root", root)
        object.__setattr__(self, "inventory", MappingProxyType(admitted))

    @classmethod
    def from_base(cls, root, base, paths):
        """Snapshot eligible paths from the immutable commit, not the checkout.

        Paths are relative to the workspace root, which may be inside the
        repository. Missing paths, trees, symlinks and gitlinks are not admitted.
        An unreadable/invalid base is an error, never an empty inventory.
        """
        import hashlib
        import os
        import subprocess
        root = Path(root).resolve(strict=True)
        if not isinstance(base, str) or not base:
            raise ValueError("grandfathering requires a Git base commit")
        if isinstance(paths, (str, bytes)):
            raise ValueError("grandfathering paths must be an iterable of paths")
        eligible = sorted({_grandfather_path(path) for path in paths})

        def git(*args):
            try:
                return subprocess.run(
                    ["git", "--no-replace-objects", "--literal-pathspecs", "-C", str(root), *args],
                    check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout
            except subprocess.CalledProcessError as exc:
                detail = exc.stderr.decode("utf-8", errors="replace").strip()
                raise ValueError(f"cannot read grandfathering base {base!r}: {detail}") from exc

        commit = git("rev-parse", "--verify", "--end-of-options",
                     base + "^{commit}").decode("ascii").strip()
        admitted = {}
        for path in eligible:
            entries = git("ls-tree", "-z", commit, "--", path)
            for entry in entries.split(b"\0"):
                if not entry:
                    continue
                info, name = entry.split(b"\t", 1)
                mode, kind, oid = info.split()
                if (os.fsdecode(name) == path and kind == b"blob"
                        and mode in (b"100644", b"100755")):
                    content = git("cat-file", "blob", oid.decode("ascii"))
                    admitted[path] = hashlib.sha256(content).hexdigest()
        return cls(root, admitted)

    def _current_digest(self, path):
        """Digest a regular authored file; aliases and unreadable files cannot pass."""
        import hashlib
        import stat
        target = self.root
        parts = path.split("/")
        try:
            for index, part in enumerate(parts):
                target = target / part
                mode = target.lstat().st_mode
                if index == len(parts) - 1:
                    if not stat.S_ISREG(mode):
                        return None
                elif not stat.S_ISDIR(mode):
                    return None
            return hashlib.sha256(target.read_bytes()).hexdigest()
        except OSError:
            return None

    def requires_check(self, path):
        """Only the same regular file at the same path with the same bytes passes."""
        path = _grandfather_path(path)
        return (path not in self.inventory
                or self._current_digest(path) != self.inventory[path])


def _check_grandfather_boundary(workspace, boundary):
    if not isinstance(boundary, GrandfatherBoundary):
        raise ValueError("expected a GrandfatherBoundary")
    if Path(workspace.root).resolve(strict=True) != boundary.root:
        raise ValueError("grandfathering boundary belongs to another workspace")


class _GrandfatherRecordReader:
    """Bind the registry's one lazy record load to its actual source snapshot.

    Check for changes before/after loading and whenever reusing that batch.
    Contained aliases may be record inputs but never earn a grandfathering
    exemption. An unprovable snapshot is an explicit refusal, not a pass.
    Like the ordinary registry, callers must hold discovery and declarations
    fixed for the lifetime of the workspace and must not edit during a check.
    """

    def __init__(self, workspace, reader):
        self.root = Path(workspace.root).resolve(strict=True)
        self.paths = tuple(sorted({path for paths in workspace.sources.values()
                                   for path in paths}))
        self.reader = reader
        self.loaded = None
        self.batch = None
        self.failure = None

    def _snapshot(self):
        import hashlib
        result = {}
        for path in self.paths:
            try:
                resolved = (self.root / path).resolve(strict=True)
                relative = resolved.relative_to(self.root).as_posix()
                if not resolved.is_file():
                    raise ValueError("not a regular record source")
                result[path] = (relative, hashlib.sha256(resolved.read_bytes()).hexdigest())
            except (OSError, RuntimeError, ValueError):
                result[path] = None
        return result

    def verify_current(self):
        if self.failure is not None:
            raise ValueError(self.failure)
        if self.loaded is None:
            raise ValueError("grandfathering has no bound record snapshot")
        current = self._snapshot()
        for path, fingerprint in self.loaded.items():
            if fingerprint is None or current[path] != fingerprint:
                self.failure = (f"{path}:1: inconsistent grandfathering record snapshot; "
                                "reload the workspace and registry")
                raise ValueError(self.failure)

    def advance_generated_sources(self, paths):
        """Advance only known generated writes, never bless another edit."""
        current = self._snapshot()
        for path, fingerprint in self.loaded.items():
            if (current[path] is None or
                    (path not in paths and current[path] != fingerprint)):
                self.failure = (f"{path}:1: inconsistent grandfathering record snapshot; "
                                "reload the workspace and registry")
                raise ValueError(self.failure)
        self.loaded = current

    def __call__(self):
        if self.loaded is not None:
            self.verify_current()
            return self.batch
        before = self._snapshot()
        batch = self.reader()
        if batch is not None:
            self.loaded = before
            self.batch = batch
            self.verify_current()
        return batch


def _grandfather_owner_inputs(workspace, owner, table):
    """Return the located owner-field inputs of this occurrence, or refuse a waiver.

    Use the bound record's provenance, not its primary document as a proxy.
    An ordinary declaration reads only its named applicability fields; a
    local gate can inspect the whole owner. An asserted state used by a state
    or local gate must have explicit matching field provenance, not a guessed
    location. All field sources must belong to the record's discovered kind,
    so the same record snapshot verification also covers these inputs.
    """
    from .ids import SourceLocation
    names = {name for name, _ in table.owner_when}
    if table.gate is not None:
        names.update(owner.fields)
        names.update(owner.field_locations)
    if ((table.owner_emit_states is not None or table.gate is not None)
            and owner.status is not None):
        status_names = {name for name in ("status", "Status")
                        if owner.fields.get(name) == owner.status}
        if not status_names:
            return None
        names.update(status_names)
    inputs = set()
    for name in names:
        location = owner.field_locations.get(name)
        if (not isinstance(location, SourceLocation)
                or type(location.line) is not int or location.line < 1):
            return None
        try:
            path = _grandfather_path(location.path)
        except ValueError:
            return None
        if path not in workspace.sources.get(owner.ref.kind, ()):
            return None
        inputs.add(path)
    return inputs


@dataclass(frozen=True)
class _GrandfatherSelection:
    """One adoption decision per declaration ordinal and owner occurrence."""

    boundary: GrandfatherBoundary
    exemptions: dict
    digests: dict

    def verify(self, verify_records):
        verify_records()
        paths = {path for inputs in self.exemptions.values() for path in inputs}
        for path in sorted(paths):
            if self.boundary._current_digest(path) != self.digests[path]:
                raise ValueError(f"{path}:1: inconsistent grandfathering authored snapshot; "
                                 "rerun the check")

    def findings(self, evaluation, *, ordinals=None):
        errors = []
        findings = evaluation.findings
        if ordinals is not None:
            # Retain the requested declaration order, but use the original
            # occurrence ordinals for both diagnostics and exemptions.
            findings = (finding for ordinal in ordinals
                        for finding in evaluation.findings if finding.table == ordinal)
        for finding in findings:
            inputs = self.exemptions.get((finding.table, finding.owner))
            # Global declaration failures and gate errors with structured
            # primary sources outside the exempt inputs are never waived.
            if (inputs is None or finding.outside_gate
                    and (finding.source is None or finding.source.path not in inputs)):
                errors.append(finding.message)
        return errors


def _grandfather_selection(workspace, batch, tables, boundary, verify_records, *, ordinals=None):
    """Select exact-byte owner/document/field exemptions for original occurrences."""
    from .tables import resolve_document
    verify_records()
    digests = {}
    exemptions = {}
    selected = (range(len(tables)) if ordinals is None else ordinals)
    for ordinal in selected:
        table = tables[ordinal]
        for owner in batch.records:
            if not table.applies_to(owner):
                continue
            try:
                path = _grandfather_path(owner.source.path)
                document = _grandfather_path(resolve_document(path, table.document))
            except ValueError:
                # The authoritative evaluation reports the actual read refusal.
                continue
            field_inputs = _grandfather_owner_inputs(workspace, owner, table)
            if field_inputs is None:
                continue
            inputs = {path, document} | field_inputs
            if not inputs.issubset(boundary.inventory):
                continue
            for source in inputs:
                if source not in digests:
                    digests[source] = boundary._current_digest(source)
            if all(digests[source] == boundary.inventory[source] for source in inputs):
                exemptions[(ordinal, owner.ref)] = frozenset(inputs)
    return _GrandfatherSelection(boundary, exemptions, digests)


def _check_grandfathered_batch(workspace, batch, tables, boundary, verify_records):
    """Standalone check: one evaluation, then occurrence-specific suppression."""
    tables = tuple(tables)
    if not all(isinstance(table, DeclaredTable) for table in tables):
        raise ValueError("declared tables must be DeclaredTable values")
    selection = _grandfather_selection(workspace, batch, tables, boundary, verify_records)
    evaluation = _evaluate_declared_tables(workspace, batch, tables)
    selection.verify(verify_records)
    return selection.findings(evaluation)


class DeclaredTableSubsetError(ValueError):
    """The request cannot name unique registered declaration occurrences."""


def _registered_table_ordinals(registered, requested):
    """Resolve a subset to original ordinals, not newly evaluated declarations.

    Exact object identity distinguishes equal declarations at different
    ordinals. A separately constructed equal declaration is supported only
    when it uniquely identifies an occurrence. The complete original tuple
    (including repeated objects) retains its positional meaning.
    """
    if (len(requested) == len(registered)
            and all(a is b for a, b in zip(requested, registered))):
        return tuple(range(len(registered)))
    ordinals = []
    for table in requested:
        if not isinstance(table, DeclaredTable):
            raise DeclaredTableSubsetError("expected a registered DeclaredTable occurrence")
        matches = [i for i, candidate in enumerate(registered) if candidate is table]
        if not matches:
            matches = [i for i, candidate in enumerate(registered) if candidate == table]
        if len(matches) != 1:
            reason = "ambiguous" if matches else "unsupported"
            raise DeclaredTableSubsetError(
                f"{reason} registered declared-table occurrence {table.name!r}")
        ordinal = matches[0]
        if ordinal in ordinals:
            raise DeclaredTableSubsetError(
                f"repeated registered declared-table occurrence {table.name!r}")
        ordinals.append(ordinal)
    return tuple(ordinals)


def check_grandfathered_tables(workspace, tables, boundary):
    """Filter registered outcomes, or bind a genuinely standalone snapshot."""
    from .records import load_records
    _check_grandfather_boundary(workspace, boundary)
    tables = tuple(tables)
    provider = getattr(workspace, "_declared_provider", None)
    if provider is not None:
        # Never route a registered workspace to the standalone evaluator:
        # even an unsupported request must not execute a second gate.
        ordinals = _registered_table_ordinals(provider.tables, tables)
        provider.verified_batch()
        if boundary == provider.boundary and provider._selection is not None:
            selection = provider._selection
        else:
            from .core.inputs import suspend_workspace_input_capture
            with suspend_workspace_input_capture():
                selection = _grandfather_selection(
                    workspace, provider._raw, provider.tables, boundary,
                    provider.verify_current, ordinals=ordinals)
                selection.verify(provider.verify_current)
        return selection.findings(provider._evaluation, ordinals=ordinals)
    records = _GrandfatherRecordReader(workspace, lambda: load_records(workspace))
    return _check_grandfathered_batch(workspace, records(), tables, boundary,
                                      records.verify_current)


def _grandfather_registry(registry, boundary):
    """Keep the original context-root guard around the shared outcome runner."""
    if sum(entry.id == "declared-tables" for entry in registry) != 1:
        raise ValueError("grandfathering requires exactly one declared-tables check")

    def wrap(entry):
        def run(context):
            if Path(context.root).resolve(strict=True) != boundary.root:
                raise ValueError("grandfathering boundary belongs to another workspace")
            return entry.run(context)
        return replace(entry, run=run)

    return tuple(wrap(entry) if entry.id == "declared-tables" else entry
                 for entry in registry)


def grandfather_declared_registry(workspace, boundary, *, declared_tables, **options):
    """Assemble an opted-in real registry; never accept external source groups.

    The registry owns the bound batch and its snapshot. Existing PR triggers,
    Final guards, relationship checks and generated views keep their runners.
    """
    _check_grandfather_boundary(workspace, boundary)
    return workspace_registry(workspace, declared_tables=declared_tables,
                              grandfather_boundary=boundary, **options)


def _source_shape(text):
    """Conservative syntax witness, not a second identity or field load.

    Prose may move unchanged authored occurrences. Changes to live heading
    boundaries, header fields, frontmatter, fences or relationship bodies
    cannot be certified as coordinate-only by that witness.
    """
    from .records import live_lines
    original = text.splitlines()
    live = live_lines(text)
    tokens = []
    offset = 0
    if original and original[0].strip() == "---":
        offset = next((i + 1 for i, line in enumerate(original[1:], 1)
                       if line.strip() == "---"), len(original))
        tokens.append(("frontmatter", tuple(original[:offset])))
    tokens.append(("first", next((line for line in live[offset:] if line.strip()), None)))
    header = True
    relationships = False
    for raw, line in zip(original[offset:], live[offset:]):
        headings = markdown_heading_anchors(line)
        if headings:
            tokens.append(("heading", tuple(headings)))
            for level, title, _ in headings:
                if level == 2:
                    header = False
                    relationships = title == "Relationships"
        elif relationships and raw.strip():
            tokens.append(("relationship-body", raw))
        if header and line.lstrip().startswith("**"):
            tokens.append(("header-field", line))
        if re.match(r"^ {0,3}(`{3,}|~{3,})", raw):
            tokens.append(("fence", raw))
    return tuple(tokens)


class _DeclaredBatchProvider:
    """The opted-in workspace's one canonical identity and emission snapshot.

    Grandfathering filters the same evaluation's structured diagnostics;
    it never reruns a cell validator or gate. Read-only checks reverify
    the grandfathered snapshot. Generation may relocate provenance after
    generated region edits without reloading identities or evaluating rows.
    """

    def __init__(self, workspace):
        self.workspace = workspace
        self.tables = None
        self.boundary = None
        self._reader = None
        self._raw = None
        self._batch = None
        self._evaluation = None
        self._selection = None
        self._certified_findings = None
        self._loading = False
        self._failure = None

    def _export(self, key, validate):
        workspace = self.workspace
        declaration = ("adapters", key)
        name = getattr(workspace.config.adapters, key)
        factory = workspace.export(name, declaration=declaration)
        try:
            value = factory(workspace)
            validate(value)
        except Exception as exc:
            raise workspace.source_map.error(
                declaration, f"adapter export {name!r}: {exc}") from exc
        return value

    def load_declarations(self):
        def validate_tables(value):
            if (not isinstance(value, tuple)
                    or not all(isinstance(table, DeclaredTable) for table in value)):
                raise ValueError("expected a tuple of DeclaredTable values")

        self.tables = self._export("tables", validate_tables)
        if self.workspace.config.adapters.grandfather is not None:
            self.boundary = self._export(
                "grandfather", lambda boundary: _check_grandfather_boundary(
                    self.workspace, boundary))
        from .records import _load_bound_records
        reader = lambda: _load_bound_records(self.workspace)
        self._reader = (_GrandfatherRecordReader(self.workspace, reader)
                        if self.boundary is not None else reader)

    def served(self):
        if self._reader is None or self._loading:
            raise ValueError("declared batch cannot be read recursively during its construction")
        if self._failure is not None:
            raise self._failure
        if self._batch is None:
            from .core.inputs import suspend_workspace_input_capture
            self._loading = True
            try:
                # The canonical record/evaluation read is not an adapter
                # registration capture; its provenance is separately owned.
                with suspend_workspace_input_capture():
                    self._raw = self._reader()
                    if self.boundary is not None:
                        self._selection = _grandfather_selection(
                            self.workspace, self._raw, self.tables, self.boundary,
                            self._reader.verify_current)
                    self._evaluation = _evaluate_declared_tables(
                        self.workspace, self._raw, self.tables)
                    if self._selection is not None:
                        self._selection.verify(self._reader.verify_current)
                    self._batch = _emit_evaluated(self._raw, self._evaluation)
                    self._remember_certified_findings(self._evaluation)
            except Exception as exc:
                self._failure = exc
                raise
            finally:
                self._loading = False
        return self._batch

    def verify_current(self):
        from .core.inputs import suspend_workspace_input_capture
        with suspend_workspace_input_capture():
            if self._selection is not None:
                self._selection.verify(self._reader.verify_current)
            elif self.boundary is not None:
                self._reader.verify_current()

    def verified_batch(self):
        batch = self.served()
        self.verify_current()
        return batch

    def findings(self):
        self.verified_batch()
        return (self._evaluation.errors if self._selection is None
                else self._selection.findings(self._evaluation))

    def _remember_certified_findings(self, evaluation):
        self._certified_findings = tuple(
            evaluation.errors if self._selection is None
            else self._selection.findings(evaluation))

    def certified_findings(self):
        """Last certified diagnostic provenance, even after settlement refusal.

        This is a diagnostic-only snapshot, not permission to serve a failed
        batch or to evaluate rows again. None means no snapshot was certified.
        A private layout retains real-root diagnostics until publication.
        """
        return self._certified_findings

    def authored_paths(self):
        """Source targets which must settle before projections are rendered."""
        self.served()
        paths = set(self._evaluation.documents)
        paths.update(path for sources in self.workspace.sources.values() for path in sources)
        for record in self._raw.records:
            paths.add(record.source.path)
            paths.update(location.path for location in record.field_locations.values())
        paths.update(edge.source_path for edge in self._raw.relationships)
        paths.update(f.source.path for f in self._evaluation.findings
                     if f.source is not None)
        return frozenset(paths)

    def uncertified_coordinate_paths(self):
        """Authored paths whose movement could invalidate an unmarked gate."""
        self.served()
        owners = {record.ref: record for record in self._raw.records}
        paths = set()
        for ordinal, owner, selected in self._evaluation.located_tables:
            if (self.tables[ordinal].gate is None
                    or ordinal in self._evaluation.coordinate_independent_gates
                    or not selected.rows):
                continue
            record = owners[owner]
            paths.add(record.source.path)
            paths.update(location.path for location in record.field_locations.values())
            for row in selected.rows:
                paths.update((row.source.path, row.header.path))
        return frozenset(paths)

    def preview_relocation(self, edits):
        """Relocate exactly the existing provenance; never load or validate rows.

        Each edit is a line mapping proved by the generator from its actual
        before/after region bytes. Compose mappings in write order.
        """
        from .ids import LocatedError, SourceLocation

        for path, _ in edits:
            if path in self._evaluation.unresolved_paths:
                raise ValueError(f"{path}: cannot relocate an unresolved declared table; "
                                 "fix its located refusal before generating into this source")

        def location(source):
            if source is None:
                return None
            line = source.line
            for path, relocate in edits:
                if path == source.path:
                    line = relocate(line)
            return replace(source, line=line) if line != source.line else source

        def edge(row):
            source = location(SourceLocation(row.source_path, row.source_line))
            return replace(row, source_line=source.line) if source.line != row.source_line else row

        def record(item):
            source = location(item.source)
            fields = {name: location(where) for name, where in item.field_locations.items()}
            return replace(item, source=source, field_locations=fields)

        # A selected row object is the occurrence token, not its structural
        # value. Both the accepted pairs and selected tables must refer to the
        # same relocated object, including equal declarations or repeated
        # declaration objects. Keep unchanged occurrence objects unchanged.
        relocated_rows = {}

        def row_location(row):
            key = id(row)
            if key not in relocated_rows:
                source, header = location(row.source), location(row.header)
                relocated_rows[key] = (row if (source, header) == (row.source, row.header)
                                       else replace(row, source=source, header=header))
            return relocated_rows[key]

        def accepted(pair):
            table, row = pair
            return table, row_location(row)

        def selected(occurrence):
            ordinal, owner, table = occurrence
            return ordinal, owner, replace(
                table, owner_source=location(table.owner_source),
                scope_location=location(table.scope_location),
                matched_headers=tuple(location(s) for s in table.matched_headers),
                omitted_headers=tuple(location(s) for s in table.omitted_headers),
                rows=tuple(row_location(row) for row in table.rows))

        def finding(item):
            source = location(item.source)
            if source == item.source:
                return item
            # The primary location is structured, not recovered by splitting
            # a rendered path (paths may themselves contain colons).
            old = f"{item.source.path}:{item.source.line}: "
            new = f"{source.path}:{source.line}: "
            message = item.message
            if message.startswith(old):
                message = new + message[len(old):]
            return replace(item, message=message, source=source)

        raw = replace(self._raw, records=tuple(record(r) for r in self._raw.records),
                      relationships=tuple(edge(r) for r in self._raw.relationships))
        evaluation = replace(
            self._evaluation, findings=tuple(finding(f) for f in self._evaluation.findings),
            emitted=tuple(edge(r) for r in self._evaluation.emitted),
            accepted_rows=tuple(accepted(p) for p in self._evaluation.accepted_rows),
            located_tables=tuple(selected(t) for t in self._evaluation.located_tables))
        old_owners = {record.ref: record for record in self._raw.records}
        new_owners = {record.ref: record for record in raw.records}
        for old, new in zip(self._evaluation.located_tables, evaluation.located_tables):
            ordinal, owner, original = old
            table = self.tables[ordinal]
            if table.gate is None or ordinal in evaluation.coordinate_independent_gates:
                continue
            for previous, relocated in zip(original.rows, new[2].rows):
                if (previous != relocated or old_owners[owner] != new_owners[owner]):
                    raise LocatedError(
                        previous.source, f"local gate {table.gate!r} has no explicit "
                        "otto_coordinate_independent=True capability; cannot relocate governed row")
        return raw, evaluation

    def validate_source_edit(self, path, before, after, edits):
        """Prove supported source semantics before writing the proposed edit."""
        from .ids import LocatedError, SourceLocation
        raw, evaluation = self.preview_relocation(edits)
        # Adapter record readers may interpret arbitrary bytes. No additional
        # identity load or speculative invocation can prove those edits safe.
        if any(kind.reader == "adapter" and path in self.workspace.sources[kind.name]
               for kind in self.workspace.record_kinds):
            raise LocatedError(SourceLocation(path, 1),
                               "cannot certify generated edits to an adapter record source")
        if _source_shape(before) != _source_shape(after):
            raise LocatedError(SourceLocation(path, 1),
                               "generated region changed authored source semantics")
        owners = {record.ref: record for record in raw.records}
        for ordinal, owner, expected in evaluation.located_tables:
            if expected.document != path:
                continue
            actual = _select_declared_table(self.tables[ordinal], owners[owner], after)
            if actual != expected:
                raise LocatedError(SourceLocation(path, 1),
                                   f"generated regions changed the authored occurrences of table {expected.table!r}")
        return raw != self._raw or evaluation != self._evaluation

    def relocation_moves(self, edits):
        raw, evaluation = self.preview_relocation(edits)
        return raw != self._raw or evaluation != self._evaluation

    def apply_relocation(self, edits, *, provisional_witness=None):
        """Publish the coordinate-rebased immutable snapshot after source writes.

        The original accepted/refused decisions, identities and gates remain
        authoritative. A byte-exempt source that generation changed is no
        longer exempt; only the boundary is reconsidered on final bytes.
        """
        if not edits:
            return False
        raw, evaluation = self.preview_relocation(edits)
        paths = {path for path, _ in edits}
        # Re-resolve coordinates with DS-3's selector only, never DS-4a's
        # validation or gates. This guards against a generated heading or
        # table changing the selected authored occurrences despite an exact
        # prefix/suffix edit. Acceptance remains the original outcome.
        owners = {record.ref: record for record in raw.records}
        for ordinal, owner, expected in evaluation.located_tables:
            if expected.document in paths or expected.owner_source.path in paths:
                actual = _select_declared_table(
                    self.tables[ordinal], owners[owner],
                    read(self.workspace.root, Path(expected.document)))
                if actual != expected:
                    raise ValueError(f"{expected.document}: generated regions changed "
                                     f"the authored occurrences of table {expected.table!r}")
        moved = raw != self._raw or evaluation != self._evaluation
        if self.boundary is not None:
            # All old exempt inputs not written by this generator must still
            # have exactly their old bytes, including sibling table sources.
            exempted = {path for inputs in self._selection.exemptions.values()
                        for path in inputs}
            for path in sorted(exempted - paths):
                if self.boundary._current_digest(path) != self._selection.digests[path]:
                    raise ValueError(f"{path}:1: inconsistent grandfathering authored snapshot; "
                                     "rerun the check")
            self._reader.advance_generated_sources(paths)
            self._reader.batch = self._raw
            self._selection = _grandfather_selection(
                self.workspace, self._raw, self.tables, self.boundary,
                self._reader.verify_current)
            self._selection.verify(self._reader.verify_current)
        # The published source transition and its byte boundary are now
        # certified, even if a later consistency witness refuses output.
        # Report relocated provenance without serving a failed batch.
        self._remember_certified_findings(evaluation)
        # All source transitions have passed the exact-byte and shape
        # witnesses. A read-only registration witness can now observe final
        # content (including the current byte boundary) while still serving
        # the provisional coordinates. It cannot repair a content dependency
        # under cover of rebinding coordinates.
        if moved and provisional_witness is not None:
            provisional_witness()
        if moved:
            self._raw, self._evaluation = raw, evaluation
            self._batch = _emit_evaluated(raw, evaluation)
            if self.boundary is not None:
                self._reader.batch = raw
        return moved


def _load_checks(workspace, generic_ids):
    registration = workspace.config.checks
    if registration is None:
        return ()
    declaration = ("checks", "register")
    error = lambda message: workspace.source_map.error(declaration, message)
    factory = workspace.export(registration.register, declaration=declaration)
    try:
        entries = factory(workspace)
    except ValueError as exc:
        if str(exc) in ("check id must be a nonempty token",
                       "check trigger must be always or pr",
                       "check description must be one nonempty line",
                       "check must be callable"):
            raise error(str(exc)) from exc
        raise error(f"cannot load adapter {workspace.config.adapters.module}: {exc}") from exc
    except Exception as exc:
        raise error(f"cannot load adapter {workspace.config.adapters.module}: {exc}") from exc
    invalid = f"adapter export {registration.register!r} returned an invalid check registry"
    if not isinstance(entries, tuple) or not all(isinstance(entry, Check) for entry in entries):
        raise error(invalid)
    ids = set(generic_ids)
    for entry in entries:
        if entry.id in ids:
            raise error(f"duplicate check id {entry.id!r}")
        ids.add(entry.id)
    return entries


def _ordered(messages):
    """Sort located findings by path and numerical line; retain unlocated bodies."""
    def key(message):
        match = re.match(r"^(.+?):([1-9]\d*): (.*)$", message, re.S)
        return (0, match[1], int(match[2]), match[3]) if match else (1, "", 0, message)
    return sorted(messages, key=key)


def _apply_policies(workspace, generic):
    """Apply declarations to the existing registry, never replace a check."""
    policies = workspace.config.check_policies
    by_id = {entry.id: entry for entry in generic}
    for id, policy in policies.items():
        key = ("check_policies", id)
        entry = by_id.get(id)
        if entry is None:
            raise workspace.source_map.error(key, f"unknown generic check id {id!r}")
        markdown = id in ("markdown-links", "link-anchors")
        scoped = markdown or id == "generated-views"
        for field, invalid in (
            ("files", policy.files is not None and not scoped),
            ("exclude", bool(policy.exclude) and not scoped),
            ("required_files", bool(policy.required_files) and not markdown),
            ("located", policy.located is not None and not markdown),
            ("changed_only", policy.changed_only and
             (id != "generated-views" or (policy.trigger or entry.trigger) != "pr")),
            ("allow_missing_output", policy.allow_missing_output and id != "skill-packages-current"),
        ):
            if invalid:
                raise workspace.source_map.error(key + (field,),
                                                 f"{field} is not supported by check {id!r}")

    def apply(entry):
        policy = policies.get(entry.id)
        if policy is None:
            return entry
        run = entry.run
        if policy.message is not None and entry.id not in ("markdown-links", "link-anchors"):
            def run(context):
                return [_finding(message, policy.message) for message in entry.run(context)]
        return replace(entry, trigger=policy.trigger or entry.trigger,
                       description=policy.description or entry.description, run=run)

    return tuple(apply(entry) for entry in generic)


# The executable-prose floor (P1-7). Every `` `otto ...` `` code span in the
# shipped guidance, the shipped templates and the CLI's own epilog must name a
# command the live argparse tree actually resolves, so prose the agents execute
# cannot drift from the parser. The scan is read-only over those three sources.
PROSE_COMMAND = re.compile(r"`otto((?:\s+[^\s`]+)*)`")
_PROSE_VERB = re.compile(r"[a-z][a-z0-9-]*\Z")
PROSE_SOURCES = ("guidance", "templates")


def _subcommands(parser):
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return action.choices
    return {}


def _options(parser):
    return {option for action in parser._actions for option in action.option_strings}


def _all_options(parser):
    options = _options(parser)
    for child in _subcommands(parser).values():
        options |= _all_options(child)
    return options


def _accepts_remainder(parser):
    """A parser with a passthrough positional accepts any trailing flag."""
    return any(action.nargs in (argparse.REMAINDER, argparse.PARSER)
               for action in parser._actions if not action.option_strings)


def command_drift(text, path, *, verbs, global_options):
    """Dead verbs and dead flags in one document's ``otto ...`` code spans.

    ``verbs`` maps each top-level verb to its parser; flags are resolved against
    the verb's own subcommand path, so a flag that belongs to a nested
    subcommand (``otto transition release-finalize --release``) is not a finding.
    """
    findings = []
    for match in PROSE_COMMAND.finditer(text):
        command = match.group(0)[1:-1]
        line = text.count("\n", 0, match.start()) + 1
        tokens = match.group(1).split()
        index = 0
        while index < len(tokens) and tokens[index].startswith("-"):
            index += 1
        if index >= len(tokens) or not _PROSE_VERB.match(tokens[index]):
            continue
        verb = tokens[index]
        index += 1
        if verb not in verbs:
            findings.append(f"{path}:{line}: `{command}` names no top-level verb {verb!r}")
            continue
        parser = verbs[verb]
        while index < len(tokens) and tokens[index] in _subcommands(parser):
            parser = _subcommands(parser)[tokens[index]]
            index += 1
        if _accepts_remainder(parser):
            continue
        allowed = global_options | _all_options(parser)
        for token in tokens[index:]:
            flag = token.split("=", 1)[0]
            if token.startswith("--") and flag not in allowed:
                findings.append(f"{path}:{line}: `{command}` names no flag {flag!r} on {verb!r}")
    return findings


def prose_floor(context, parser):
    """Fail closed on any prose command ``parser`` (the live tree) cannot resolve.

    The composition root builds the tree, since §2 forbids ``engine`` from
    importing ``bootstrap``; this reads only the shipped prose sources.
    """
    from .templates import PACKAGE_ROOT
    verbs = _subcommands(parser)
    global_options = _options(parser)
    root = Path(PACKAGE_ROOT)
    findings = []
    for name in PROSE_SOURCES:
        directory = root / name
        if not directory.is_dir():
            continue
        for path in sorted(directory.rglob("*.md")):
            findings += command_drift(
                path.read_text(encoding="utf-8"), path.relative_to(root).as_posix(),
                verbs=verbs, global_options=global_options)
    findings += command_drift(parser.epilog or "", "otto/cli.py",
                              verbs=verbs, global_options=global_options)
    return findings


def _workstream_refs(name):
    stem = name[:-3]
    return {f"agent/shared/workstreams/{name}", f"otto:workstreams/{stem}"}


def _case_covers(text):
    match = re.search(r"covers:\n((?:[ \t]+-[^\n]*\n?)+)", text)
    if not match:
        return []
    return [line.strip().lstrip("-").strip() for line in match.group(1).splitlines()]


def workstream_coverage(root):
    """Tested and untested workstreams, by the rule Surface B(b) measured.

    A workstream is covered when a committed case names it under ``covers`` (as
    ``agent/shared/workstreams/<file>`` or ``otto:workstreams/<stem>``) or shares
    its id. Read-only; a checkout with no cases directory has nothing measured.
    """
    ws_dir = root / "guidance" / "workstreams"
    cases_dir = root / "dev" / "agent-tests" / "cases"
    workstreams = sorted(path.name for path in ws_dir.glob("*.md"))
    cases = {path.name: _case_covers(path.read_text(encoding="utf-8"))
             for path in cases_dir.glob("*.md")}
    tested, untested = {}, []
    for name in workstreams:
        refs = _workstream_refs(name)
        stem = name[:-3]
        hits = []
        for case, covers in cases.items():
            named = any(cover.split("#", 1)[0] in refs
                        or cover.split("#", 1)[0].rstrip("/").endswith(f"workstreams/{name}")
                        or cover.split("#", 1)[0] == f"otto:workstreams/{stem}"
                        for cover in covers)
            if named or case[:-3] == stem:
                hits.append(case)
        if hits:
            tested[name] = hits
        else:
            untested.append(name)
    return tested, untested


# The agent-test coverage ratchet (P1-7). Surface B(b) measured 11 of 28
# workstreams covered by the committed cases; the manifest pins that floor and
# the workstreams allowed to stay uncovered, so a workstream that loses its case
# or a newly added workstream with no case both fail closed. It is committed
# beside the cases it describes, so the floor travels with them.
COVERAGE_MANIFEST = "dev/agent-tests/coverage-floor.json"


def coverage_floor_findings(root):
    """Coverage regressions in one checkout, against its committed floor."""
    root = Path(root)
    manifest = root / COVERAGE_MANIFEST
    if not manifest.is_file() or not (root / "guidance" / "workstreams").is_dir():
        return []
    try:
        floor = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [f"{COVERAGE_MANIFEST}: {exc}"]
    floor_tested = set(floor.get("tested_workstreams", ()))
    allowed = set(floor.get("allowed_untested", ()))
    tested, untested = workstream_coverage(root)
    findings = [f"{COVERAGE_MANIFEST}: workstream {name} lost its covering case"
                for name in sorted(floor_tested - set(tested))]
    findings += [f"{COVERAGE_MANIFEST}: workstream {name} has no covering case"
                 for name in sorted(set(untested) - allowed - floor_tested)]
    return findings


def coverage_floor(context):
    """Fail closed when coverage regresses below the committed floor."""
    from .templates import PACKAGE_ROOT
    return coverage_floor_findings(PACKAGE_ROOT)


def _permissions_findings(workspace):
    """SP-1: the workspace's declared ledger must load, or it is refused.

    An **unenrolled** workspace resolves the packaged nested-pyramid defaults and
    passes; an **enrolled** workspace whose declared ledger is missing, malformed
    or unreadable is refused, naming the responsible source.
    """
    from .permissions import (DEFAULT_PERMISSIONS_PATH, PermissionError,
                              load_workspace_permissions)

    declaration = ({"permissions": workspace.config.permissions}
                   if workspace.config.permissions else None)
    try:
        load_workspace_permissions(workspace.root, declaration=declaration)
    except PermissionError as exc:
        return [f"{workspace.config.permissions or DEFAULT_PERMISSIONS_PATH}: {exc}"]
    return []


def _packs_current_findings(workspace):
    """PK-4a: every ``[[packs]]`` entry's bytes are the bytes it records.

    A ``git`` pack's vendored tree must hash to the recorded ``sha256``; a
    ``local`` pack must be present and valid; a symlink or escape is refused.
    A workspace that selects no pack passes, and nothing is fetched or spawned.
    """
    from .pack_manifest import verify_selection

    return [f"{refusal.detail} [{refusal.code}]"
            for selection in workspace.config.packs
            for refusal in verify_selection(workspace.root, selection)]


# --------------------------------------------------------------------------- #
# PK-8: pack checks — ``assert_backend``, ``provider_call``, ``for_each`` and
# the ``direction="raise"`` ratchet.
# --------------------------------------------------------------------------- #
#
# A pack declares its assertions as inert data (``[[contributes.checks]]``,
# :mod:`otto.pack_manifest`); running the out-of-process tool that produces a
# result is the granted path (:mod:`otto.tool_runner`, PK-7) and never happens
# here. This engine is *pure*: it evaluates a **recorded result document**
# against a floor and a ratchet, so ``otto check`` reads committed facts
# offline and makes no call of its own (plan invariant 3). Every closed surface
# fails closed — a forbidden operation, a timed-out call, non-JSON output, a
# below-floor score and a lowered ratchet each surface as a finding.


#: Where a governed route records one check's result document.
RESULTS_DIR = ".otto/checks"


#: The finding codes this engine raises.
BELOW_FLOOR = "below-floor"
BAD_RESULT = "bad-result"
TIMEOUT = "timeout"
MISSING_BACKEND = "missing-backend"
BAD_BOOTSTRAP = "bad-bootstrap"

#: The one CI bootstrap action that installs the isolated, verified offline tool
#: bundle (plan, "Robustness repairs"). A pack's tools run from the pinned
#: bundle, **not** from an ad-hoc ``uvx --isolated`` fetch, so a bootstrap that
#: omits this action, or reaches for ``uvx --isolated``, is refused by name.
CI_BOOTSTRAP_ACTION = "astral-sh/setup-uv"
CI_BOOTSTRAP_FORBIDDEN = "uvx --isolated"


def parse_result(text: str) -> tuple[dict | None, list[str]]:
    """Parse one recorded result document; non-JSON output fails closed."""
    try:
        data = json.loads(text or "null")
    except (ValueError, TypeError) as exc:
        return None, [f"result is not valid JSON [{BAD_RESULT}]: {exc}"]
    if not isinstance(data, dict):
        return None, [f"result is not a JSON object [{BAD_RESULT}]"]
    return data, []


def check_ci_bootstrap(text: str) -> list[str]:
    """Assert a pack's CI bootstrap installs the offline tool bundle.

    The bootstrap must declare :data:`CI_BOOTSTRAP_ACTION` (``astral-sh/setup-uv``)
    and must not reach for :data:`CI_BOOTSTRAP_FORBIDDEN` (``uvx --isolated``),
    which would fetch a tool outside the verified bundle. A missing action or a
    forbidden fetch is refused by name; empty text fails closed.
    """
    if not text.strip():
        return [f"CI bootstrap is empty [{BAD_BOOTSTRAP}]"]
    if CI_BOOTSTRAP_ACTION not in text:
        return [f"CI bootstrap must install the offline tool bundle with "
                f"{CI_BOOTSTRAP_ACTION!r} [{BAD_BOOTSTRAP}]"]
    if CI_BOOTSTRAP_FORBIDDEN in text:
        return [f"CI bootstrap must not fetch a tool with {CI_BOOTSTRAP_FORBIDDEN!r}; "
                f"use the verified offline bundle [{BAD_BOOTSTRAP}]"]
    return []


def evaluate_check(decl, data: Mapping, *, baseline: float | None = None,
                   approval: str | None = None) -> list[str]:
    """Evaluate one declared pack check against its parsed result document.

    ``decl`` is an :class:`otto.pack_manifest.CheckDecl`. A forbidden operation
    is refused before anything is read; a recorded ``timed_out`` fails closed; a
    ``score`` below the declared ``floor`` is a below-floor finding; and a
    ``direction="raise"`` ratchet refuses a score under its recorded baseline
    unless an owner approval is named.
    """
    label = f"{decl.pack}.{decl.id}" if decl.pack else decl.id
    refusal = refused_review_operation(decl.operation)
    if refusal is not None:
        return [f"{label}: {refusal}"]
    if data.get("timed_out"):
        return [f"{label}: provider call timed out [{TIMEOUT}]"]
    if decl.kind == "assert_backend":
        backend = data.get("backend")
        if not backend:
            return [f"{label}: no backend named in the result [{MISSING_BACKEND}]"]
        if decl.operation and str(backend) != decl.operation:
            return [f"{label}: backend {backend!r} is not the declared "
                    f"{decl.operation!r} [{MISSING_BACKEND}]"]
        if "bootstrap" in data:
            bootstrap = [f"{label}: {message}"
                         for message in check_ci_bootstrap(str(data["bootstrap"]))]
            if bootstrap:
                return bootstrap
    score = data.get("score")
    if score is None:
        return []
    if not isinstance(score, (int, float)) or isinstance(score, bool):
        return [f"{label}: score is not a number [{BAD_RESULT}]: {score!r}"]
    score = float(score)
    if decl.floor is not None and score < decl.floor:
        return [f"{label}: objective_score {score:g} is below the floor "
                f"{decl.floor:g} [{BELOW_FLOOR}]"]
    if decl.direction == "raise" and baseline is not None and score < baseline:
        covered = getattr(approval, "covers", None)
        if not (callable(covered) and covered(baseline, score)):
            return [f"{label}: objective_score {score:g} lowers the ratchet from "
                    f"{baseline:g}; a bound owner approval naming "
                    f"{decl.pack}.{decl.id} {baseline:g}->{score:g} is required "
                    f"[{OWNER_APPROVAL_REQUIRED}]"]
    return []


def evaluate_document(decl, text: str, *, baseline: float | None = None,
                      approval=None) -> list[str]:
    """Parse and evaluate one recorded result document (bad JSON fails closed)."""
    label = f"{decl.pack}.{decl.id}" if decl.pack else decl.id
    refusal = refused_review_operation(decl.operation)
    if refusal is not None:
        return [f"{label}: {refusal}"]
    data, findings = parse_result(text)
    if data is None:
        return [f"{label}: {message}" for message in findings]
    return evaluate_check(decl, data, baseline=baseline, approval=approval)


def select_results(decl, results: Mapping[str, str], *,
                   changed: "set[str] | None" = None) -> tuple[str, ...]:
    """The result keys one ``for_each`` check evaluates, changed-only when set."""
    matched = [path for path in sorted(results)
               if any(_matches(Path(path), pattern) for pattern in decl.for_each)]
    if decl.only_changed and changed is not None:
        matched = [path for path in matched if posixpath.normpath(path) in changed
                   or path in changed]
    return tuple(matched)


def evaluate_for_each(decl, documents: Mapping[str, str], *,
                      baseline: float | None = None, approval=None,
                      changed: "set[str] | None" = None) -> list[str]:
    """Evaluate a ``for_each`` check once per matched, changed document.

    The check's one ratchet ``baseline`` (and its bound ``approval``) applies to
    every matched file; ``only_changed`` keeps only the paths in ``changed``.
    """
    findings = []
    for key in select_results(decl, documents, changed=changed):
        findings.extend(f"{key}: {message}" for message in evaluate_document(
            decl, documents[key], baseline=baseline, approval=approval))
    return findings


@dataclass(frozen=True)
class CandidateRounds:
    """The governed allowance; only Otto's review lifecycle may move it."""

    total: int
    spent: int = 0

    @property
    def remaining(self) -> int:
        return self.total - self.spent

    def spend(self) -> "CandidateRounds":
        return replace(self, spent=self.spent + 1)

    def clear(self) -> "CandidateRounds":
        return replace(self, total=0, spent=0)


@dataclass(frozen=True)
class ScoreImport:
    """One validated scoring import: evidence, never an Otto verdict."""

    data: tuple[dict, ...]
    findings: tuple[str, ...]


def import_scores(document: str, *, rounds: CandidateRounds | None = None
                  ) -> tuple[ScoreImport, CandidateRounds | None]:
    """Import a scoring document **purely**.

    Importing evidence never spends or clears a candidate round: the ``rounds``
    object is returned untouched, and only ``review-start``/``review-verdict``
    may move it. Non-JSON, or JSON that is not an array of objects, fails closed.
    """
    try:
        data = json.loads(document or "[]")
    except (ValueError, TypeError) as exc:
        return ScoreImport((), (f"scoring import is not valid JSON [{BAD_RESULT}]: {exc}",)), rounds
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
        return ScoreImport((), (f"scoring import is not a JSON array of objects "
                                f"[{BAD_RESULT}]",)), rounds
    return ScoreImport(tuple(data), ()), rounds


def _pack_bytes_root(root: Path, selection) -> Path:
    """Where one selected pack's bytes live — the one canonical resolver's answer.

    :func:`otto.inventory.resolve_pack` is the resolver every reader uses
    (PK-5b): a ``wheel`` pack's bytes are ``<package_root>/packs/<id>`` (via
    :data:`otto.templates.PACKAGE_ROOT`) and a ``git``/``local`` pack's are
    vendored under its recorded workspace-relative path. ``<otto package
    dir>/otto/packs/<id>`` names nothing and is never consulted.
    """
    from .inventory import resolve_pack
    from .templates import PACKAGE_ROOT

    return resolve_pack(root, selection, package_root=PACKAGE_ROOT).root



def recorded_results(root: Path, pack: str) -> dict[str, str]:
    """Every recorded result document for one pack, keyed by check id."""
    directory = root / RESULTS_DIR / pack
    documents: dict[str, str] = {}
    if not directory.is_dir():
        return documents
    for path in sorted(directory.glob("*.json")):
        try:
            documents[path.stem] = path.read_text(encoding="utf-8")
        except OSError:
            continue
    return documents


def _base_ratchet(root: Path, base: str) -> dict[str, float]:
    """The pack floors as they stand at ``base``, read through the engine seam.

    A hand-edited ``.otto/ratchet.toml`` in the same pull request must not lower
    a floor, so the recorded baseline is taken from the committed ref (the same
    discipline PK-7 applies to ``.otto/trust.toml``); the working tree is only
    consulted when there is no base.
    """
    if not base:
        return {}
    from . import templates
    from .pack_manifest import parse_ratchet_state

    try:
        text = templates._git(root, "show", f"{base}:{RATCHET_PATH}")
    except (OSError, ValueError):
        return {}
    state, _ = parse_ratchet_state(text)
    return {f"{pack}.{check}": floor
            for pack, floors in state.items() for check, floor in floors.items()}


def _workspace_prefix(root: Path) -> str:
    """The workspace root's path prefix inside its Git repository, or ``""``.

    The workspace is ``dev/`` inside the repository in this project, so Git
    reports diff paths and blob names repository-relative (``dev/otto.toml``)
    while every name a check compares against is workspace-relative. A root
    outside any repository, or a broken Git, degrades to ``""`` — the
    repository-root case — so nothing here can crash a check.
    """
    from . import templates

    try:
        return templates._git(root, "rev-parse", "--show-prefix").strip()
    except (OSError, ValueError):
        return ""


def _changed_paths(root: Path, base: str) -> "set[str] | None":
    """The workspace-relative paths changed against ``base``, or ``None``.

    ``None`` still marks a missing base or a diff Git could not run. On a
    nested workspace root each repository-relative diff path is stripped of the
    workspace prefix, and a path outside the workspace is dropped, so the names
    compared against are the ones the checks read under the workspace root.
    """
    if not base:
        return None
    from . import templates

    try:
        diff = templates._git(root, "diff", "--name-only", "--no-color", f"{base}...HEAD")
    except (OSError, ValueError):
        return None
    prefix = _workspace_prefix(root)
    paths = (line.strip() for line in diff.splitlines() if line.strip())
    if not prefix:
        return set(paths)
    return {path[len(prefix):] for path in paths if path.startswith(prefix)}


def _packs_ratchet_findings(workspace, base: str | None = None) -> list[str]:
    """PK-8: evaluate every **selected** pack's declared checks against its results.

    A workspace that selects no pack, or whose packs record no result document,
    passes; nothing is fetched or spawned. A recorded result is evaluated purely,
    so a below-floor score, bad JSON, a timeout and a floor change all surface
    here without a call. Selection narrows activation (``[[packs]].select``), a
    hand-edit that lowers **or removes** a floor is caught against the base ref,
    and a ``for_each`` check fans out over its own recorded per-file directory.
    """
    from . import permissions
    from .pack_manifest import PackRefused, declared_checks, load_pack

    root = workspace.root
    state, findings = ratchet_state(root)
    base_floors = _base_ratchet(root, base or "")
    changed = None
    for selection in workspace.config.packs:
        try:
            manifest = load_pack(_pack_bytes_root(root, selection))
        except PackRefused as exc:
            # A selected pack whose bytes cannot be resolved is a *finding*, never
            # a skip: the bytes are exactly what the selection promised, and a
            # wheel pack resolved through the canonical root must be read here
            # (contract §3). ``exc`` already names the reason.
            findings.append(f"{selection.id}: {exc.detail or exc.code} [{exc.code}]")
            continue
        selected = set(selection.select or ())
        for decl in declared_checks(manifest.contributes, pack=manifest.id):
            if selected and decl.id not in selected:
                continue  # unselected data contributes nothing (contract §3)
            committed = base_floors.get(f"{manifest.id}.{decl.id}")
            tree = state.get(manifest.id, {}).get(decl.id)
            baseline = committed if committed is not None else tree
            # D-1/D-2: the only gate that may honour a floor change is the
            # trusted approval verifier - a record the host attests out of band
            # and binds to this exact change and head SHA. Free text in the pull
            # request's own tree is never consulted. A floor recorded at the base
            # may be lowered but never silently removed: a deletion would erase
            # the ratchet and hand the next change a free floor, so it is the
            # same floor change and needs the same approval.
            approval = _RatchetApprovalGate(root, manifest.id, decl.id)
            if committed is not None:
                if tree is None:
                    if not approval.covers_removal(committed):
                        findings.append(
                            f"{manifest.id}.{decl.id}: {RATCHET_PATH} removes the "
                            f"committed floor {committed:g} in this change; a floor may "
                            f"be lowered only through a broker-verified owner approval "
                            f"binding head {permissions.head_revision(root) or 'HEAD'} "
                            f"[{OWNER_APPROVAL_REQUIRED}]")
                elif tree < committed and not approval.covers(committed, tree):
                    findings.append(
                        f"{manifest.id}.{decl.id}: {RATCHET_PATH} lowers the ratchet "
                        f"from {committed:g} to {tree:g} in this change; no "
                        f"broker-verified owner approval binds it to head "
                        f"{permissions.head_revision(root) or 'HEAD'} "
                        f"[{OWNER_APPROVAL_REQUIRED}]")
            if decl.for_each:
                per_file = _result_documents(root, manifest.id, decl.id)
                if not per_file:
                    continue
                if changed is None and base:
                    changed = _changed_paths(root, base)
                findings.extend(evaluate_for_each(
                    decl, per_file, baseline=baseline, approval=approval,
                    changed=changed if decl.only_changed else None))
                continue
            document = recorded_results(root, manifest.id).get(decl.id)
            if document is None:
                continue
            findings.extend(evaluate_document(
                decl, document, baseline=baseline, approval=approval))
    return findings


# --------------------------------------------------------------------------- #
# PK-12: the Semantic-PR isolation checks — ``packs-isolation`` and
# ``adapt-facts`` (contract §12/§14).
# --------------------------------------------------------------------------- #
#
# Both are ``pr`` checks: they judge a pull request against its base, from the
# tracked ``.otto/provenance/`` shards the pass recorded, and they never reach
# the network or spawn anything. ``packs-isolation`` refuses a foreign-span
# edit, an out-of-target edit and a shard transition on a non-adaptation PR;
# ``adapt-facts`` refuses an edited Facts block and a false fact branch. The
# generator and the packet live in :mod:`otto.adaptations` — there is one of
# each.

#: The finding codes these two checks raise (contract §14).
FOREIGN_SPAN = "foreign-span"
OUT_OF_TARGET = "out-of-target"
SHARD_TRANSITION = "shard-transition"
FORGED_FACTS = "forged-facts"

#: The one workspace-relative root the vendored ``git`` pack bytes live under.
PACK_VENDOR_ROOT = ".otto/packs"


def _provenance_path(path: str) -> bool:
    """Whether a diff path is a tracked provenance shard."""
    from . import adaptations

    return (path.startswith(adaptations.PROVENANCE_ROOT + "/")
            and path.endswith(".toml"))


def _changed_shards(root: Path, changed) -> "list[tuple[str, object, str]]":
    """Every changed shard as ``(path, shard or None, refusal or "")``.

    A shard whose bytes do not match its digest, or that binds no trusted prior
    state, is reported rather than skipped: corruption can never hide a pass.
    """
    from . import adaptations

    found = []
    for path in sorted(changed):
        if not _provenance_path(path):
            continue
        try:
            shard = adaptations.verify_shard(adaptations.parse_shard(
                (root / path).read_text(encoding="utf-8")))
        except (OSError, adaptations.AdaptationRefused) as exc:
            detail = getattr(exc, "detail", "") or str(exc)
            found.append((path, None, f"{detail} [{getattr(exc, 'code', 'shard')}]"))
            continue
        found.append((path, shard, ""))
    return found


def _base_text(root: Path, base: str, path: str) -> str:
    """The bytes of ``path`` at ``base``; a path absent there is the empty text.

    ``path`` is workspace-relative, so the workspace prefix is restored before
    Git resolves the blob in the repository.
    """
    from . import templates

    try:
        return templates._git(root, "show", f"{base}:{_workspace_prefix(root)}{path}")
    except (OSError, ValueError):
        return ""


def _packet_relative(root: Path, shard) -> str:
    """The workspace-relative Semantic PR document path for one shard."""
    from . import adaptations

    return adaptations.packet_path(
        root, shard.pack, shard.semantic).relative_to(root).as_posix()


def _view_targets(workspace) -> set[str]:
    """The workspace's declared generated-view targets, as workspace paths."""
    from . import views

    try:
        declared, _preflight = views.load_views(workspace)
    except (OSError, ValueError):
        return set()
    return {view.target for view in declared}


def _pin_paths(workspace, changed) -> "set[str] | None":
    """The paths a pin PR may touch, or ``None`` when this is not a pin PR.

    A pin PR is classified by the **vendored bytes** it moves (plan: "Pin PRs
    touch only the pin, vendor tree and generated views"): a change under
    ``.otto/packs/`` is a pin move, an ordinary feature PR is not this check's
    concern at all.
    """
    if not any(path == PACK_VENDOR_ROOT or path.startswith(PACK_VENDOR_ROOT + "/")
               for path in changed):
        return None
    return ({"otto.toml", RATCHET_PATH, ".otto/trust.toml"} | _view_targets(workspace)
            | {path for path in changed
               if path.startswith(PACK_VENDOR_ROOT + "/")})


def _packs_isolation_findings(workspace, base: str | None = None) -> list[str]:
    """PK-12: a pack PR proves its scope from its own record (contract §12).

    An **adaptation PR** carries its trigger in a tracked shard, touches only
    the targets its intent spans declare (plus the shard and its Semantic PR),
    and edits only *inside* those spans. A **pin PR** touches only the pin, the
    vendor tree and the generated views. Anything else is refused: a
    ``foreign-span`` edit, an ``out-of-target`` edit, or a ``shard-transition``
    on a PR that carries no adaptation trigger.
    """
    if not base:
        return []
    from . import adaptations

    root = workspace.root
    changed = _changed_paths(root, base)
    if changed is None:
        return []
    findings: list[str] = []
    shards: list[tuple[str, object]] = []
    declared: dict[str, list[object]] = {}
    for path, shard, refusal in _changed_shards(root, changed):
        if shard is None:
            findings.append(f"{path}: {refusal}")
            continue
        shards.append((path, shard))
        if not shard.triggers:
            findings.append(
                f"{path}: a provenance shard changed on a PR with no adaptation "
                f"trigger [{SHARD_TRANSITION}]")
        for span in shard.spans:
            declared.setdefault(span.target, []).append(span)
    if shards:
        allowed = {path for path, _ in shards}
        allowed.update(_packet_relative(root, shard) for _, shard in shards)
        for path in sorted(changed):
            if path in allowed:
                continue
            if path not in declared:
                findings.append(
                    f"{path}: a PR edits a file outside its declared targets "
                    f"[{OUT_OF_TARGET}]")
                continue
            after = (root / path).read_text(encoding="utf-8")
            for start, end in adaptations.foreign_regions(
                    _base_text(root, base, path), after, declared[path]):
                findings.append(
                    f"{path}: the edit at bytes {start}..{end} is outside every "
                    f"intent span this pass owns [{FOREIGN_SPAN}]")
        return findings
    pin = _pin_paths(workspace, changed)
    if pin is None:
        return findings
    for path in sorted(changed):
        if path not in pin:
            findings.append(
                f"{path}: a pin PR touches only the pin, the vendor tree and the "
                f"generated views [{OUT_OF_TARGET}]")
    return findings


def _adapt_facts_findings(workspace, base: str | None = None) -> list[str]:
    """PK-12: a Semantic PR's Facts block bytes match the recorded digest (§12).

    The shard records the **Facts digest** over the generated block's bytes and
    the **chunk digest** over the changed targets' bytes, so an edited or forged
    block (its bytes no longer hash to the recorded digest) and a false fact
    branch (the block's ``chunk`` contradicts the tree) are both refused. A
    shard that makes no Facts claim — a reopen or a decline — has nothing to
    prove here and passes.
    """
    if not base:
        return []
    from . import adaptations

    root = workspace.root
    changed = _changed_paths(root, base)
    if changed is None:
        return []
    findings: list[str] = []
    proved: set[str] = set()
    for path, shard, refusal in _changed_shards(root, changed):
        if shard is None:
            findings.append(f"{path}: {refusal}")
            continue
        if not shard.triggers:
            continue  # not an adaptation record; ``packs-isolation`` owns it
        document = _packet_relative(root, shard)
        if document in proved:
            continue
        recorded = adaptations.recorded_fact(shard, adaptations.FACTS_FACT)
        if recorded is None and not (root / document).is_file():
            continue
        proved.add(document)
        if recorded is None:
            findings.append(
                f"{document}: the shard records no Facts digest for the block it "
                f"carries [{FORGED_FACTS}]")
            continue
        try:
            text = (root / document).read_text(encoding="utf-8")
        except OSError as exc:
            findings.append(
                f"{document}: no Semantic PR document to prove the Facts block "
                f"against ({exc}) [{FORGED_FACTS}]")
            continue
        try:
            adaptations.verify_facts(
                adaptations.facts_block(text), expected=recorded,
                chunk=adaptations.tree_chunk(
                    root, (span.target for span in shard.spans)))
        except adaptations.AdaptationRefused as exc:
            findings.append(f"{document}: {exc.detail} [{exc.code}]")
    return findings


@dataclass(frozen=True)
class _RatchetApprovalGate:
    """D-1: the only gate that may honour a floor change for one ``pack.check``.

    Built for **exactly** one ``(pack, check)``; ``covers``/``covers_removal``
    ask the **distinct trusted approval verifier** for that pair, so a gate built
    for A never covers B. The verifier is
    :func:`otto.permissions.verified_ratchet_approval`: it reads a record
    out-of-band from the host/broker-attested file named by
    ``OTTO_TRUSTED_RATCHET_APPROVAL`` and checks it through
    :func:`otto.permissions.verify_owner_approval` against action
    ``pack.ratchet``, the exact ``pack.check`` scope, the **exact head SHA**,
    broker ``custody`` and a single-use ``token``. No approval read from the pull
    request's own tree is consulted, so free text in ``.otto/ratchet.toml`` can
    never move a floor.
    """

    root: Path
    pack: str
    check: str

    def covers(self, current: float, proposed: float) -> bool:
        """Whether a verified approval covers lowering this floor exactly."""
        return self._verified(ratchet_scope(self.pack, self.check, current, proposed))

    def covers_removal(self, current: float) -> bool:
        """Whether a verified approval covers removing this floor outright."""
        return self._verified(ratchet_removal_scope(self.pack, self.check, current))

    def _verified(self, scope: str):
        from . import permissions

        return permissions.verified_ratchet_approval(
            self.root, action=RATCHET_APPROVAL_ACTION, scope=scope)


def _result_documents(root: Path, pack: str, check_id: str) -> dict[str, str]:
    """Per-file documents for one ``for_each`` check, keyed by **source** path.

    The recorder writes ``<source path>.json``; the key strips that suffix so a
    declaration may name the natural source glob (``src/**/*.py``).
    """
    directory = root / RESULTS_DIR / pack / check_id
    documents: dict[str, str] = {}
    if not directory.is_dir():
        return documents
    for path in sorted(directory.rglob("*.json")):
        try:
            key = path.relative_to(directory).with_suffix("").as_posix()
            documents[key] = path.read_text(encoding="utf-8")
        except OSError:
            continue
    return documents


def workspace_registry(workspace, *, listing=False, include_prerequisite_errors=False,
                       composed=None,
                       _check_delivery_clashes=True, declared_tables=(),
                       grandfather_boundary=None):
    """Assemble the fixed checks and local registrations around one workspace.

    Record and graph validation are lazy, shared between dependent checks, and
    report a failed upstream stage only at relationship-validity by default.
    Isolated check selection can opt in to its own prerequisite diagnostics.
    """
    from . import views
    from .conformance import PIPELINE_CONFORMANCE, check_pipeline_conformance
    from .records import load_records
    from .relationships import RelationshipIndex, RelationshipSchema
    from .templates import check_pack_shape

    provider = getattr(workspace, "_declared_provider", None)
    if provider is not None and (declared_tables or grandfather_boundary is not None):
        raise ValueError("use the workspace's registered declared-table provider")
    if grandfather_boundary is not None:
        _check_grandfather_boundary(workspace, grandfather_boundary)
        declared_tables = tuple(declared_tables)

    root = workspace.root
    excluded = workspace.paths["skills_output"]
    policies = workspace.config.check_policies
    links_policy = policies.get("markdown-links")
    anchors_policy = policies.get("link-anchors")
    views_policy = policies.get("generated-views")
    skills_policy = policies.get("skill-packages-current")
    not_loaded = object()
    batch = schema = index = not_loaded
    record_errors = []
    graph_errors = []

    def records():
        nonlocal batch
        if batch is not_loaded:
            try:
                batch = (provider.verified_batch() if provider is not None
                         else load_records(workspace))
            except (OSError, ValueError) as exc:
                record_errors.append(str(exc))
                batch = None
        if provider is not None and batch is not None:
            provider.verify_current()
        return batch

    if grandfather_boundary is not None:
        records = _GrandfatherRecordReader(workspace, records)

    # Compatibility callers supplying tables explicitly also share their
    # one evaluation between relationship-validity and declared-tables.
    evaluation = selection = None

    def evaluated(current):
        nonlocal evaluation, selection
        if evaluation is None:
            if grandfather_boundary is not None:
                selection = _grandfather_selection(
                    workspace, current, declared_tables, grandfather_boundary,
                    records.verify_current)
            evaluation = _evaluate_declared_tables(workspace, current, declared_tables)
        if selection is not None:
            selection.verify(records.verify_current)
        return evaluation

    def graph():
        nonlocal schema, index
        if index is not_loaded:
            current = records()
            if current is None:
                index = None
            else:
                try:
                    schema = RelationshipSchema.from_workspace(workspace)
                    # DS-4a's sole validated-emission integration: rows the
                    # same validation passes are wired into the very batch
                    # this graph serves; invalid or gated rows emit none.
                    served = (emit_declared_tables(
                        workspace, current, declared_tables, _evaluated=evaluated(current))
                        if declared_tables else current)
                    index = RelationshipIndex.from_batch(served, schema=schema)
                except (OSError, ValueError) as exc:
                    graph_errors.append(str(exc))
                    index = None
        return index

    def declared(context):
        current = records()
        if current is None:
            return list(record_errors) if include_prerequisite_errors else []
        if provider is not None:
            return provider.findings()
        result = evaluated(current)
        return result.errors if selection is None else selection.findings(result)

    def pack(context):
        current = records()
        if current is None:
            return list(record_errors) if include_prerequisite_errors else []
        return check_pack_shape(workspace, current, base=context.base, composed=composed)

    def relations(context):
        graph()
        return record_errors + graph_errors

    def conformance(context):
        current = graph()
        if current is None:
            return record_errors + graph_errors if include_prerequisite_errors else []
        return check_pipeline_conformance(
            workspace, schema=schema, batch=batch, index=current, composed=composed)

    def markdown_links(context):
        located = (True if links_policy is None or links_policy.located is None
                   else links_policy.located)
        msg = links_policy.message if links_policy else None
        return local_links_batch(root, _source_paths(root, excluded, links_policy),
                                 located=located, message=msg, policy=links_policy)

    view_error = None
    declared_views, preflight = (), []
    try:
        declared_views, preflight = views.load_views(workspace, composed=composed)
    except ValueError as exc:
        if listing:
            raise
        view_error = str(exc)
    if listing and preflight:
        raise ValueError("; ".join(preflight))

    def generated_views(context):
        if view_error is not None:
            return [view_error]
        if provider is not None:
            if records() is None:
                return record_errors if include_prerequisite_errors else []
            provider.verify_current()
        if not views_policy or preflight:
            return views.check_registered(workspace, declared_views, preflight)
        # Keep the safety guard over all declarations, even those out of scope.
        try:
            views._safe_targets(root, declared_views)
        except (OSError, ValueError) as exc:
            return [str(exc)]
        selected, errors = [], []
        for view in declared_views:
            if not views_policy.includes(Path(view.target)):
                continue
            try:
                if not views_policy.changed_only or (context.base and views.touched(view, root, context.base)):
                    selected.append(view)
            except (OSError, ValueError) as exc:
                errors.append(str(exc))
        return errors + views.check_registered(workspace, selected, [])

    def model_routing(context):
        routing, _ = _runtime_readers()
        (DEFAULT_FILENAME, REQUIRED_RUBRIC_ROUTES, load_routing,
         missing_required_routes) = routing
        path = root / DEFAULT_FILENAME
        if not path.is_file():
            return []
        try:
            table = load_routing(path=path)
        except (OSError, ValueError) as exc:
            return [f"{DEFAULT_FILENAME}: {exc}"]
        missing = missing_required_routes(table)
        if missing:
            return [f"{DEFAULT_FILENAME}: no route names rubric band(s) "
                    f"{', '.join(missing)}; name a route for each of "
                    f"{', '.join(REQUIRED_RUBRIC_ROUTES)}"]
        return []

    def allocation_valid(context):
        routing, allocation = _runtime_readers()
        ROUTING_FILE, _, load_routing, _ = routing
        ALLOCATION_FILE, load_allocation = allocation
        # Workspace files only: a sidecar is read against the workspace's own
        # routing document and never the operator's agent directory. The sidecar
        # is opt-in, so a workspace without one passes; but a sidecar that is
        # there must be reachable and readable beside a routing document that
        # loads. Only "nothing at that path" is silent: an unreadable path, or
        # something that is not a regular file (a broken symlink, a directory),
        # fails closed.
        path = root / ALLOCATION_FILE
        try:
            path.lstat()
        except FileNotFoundError:
            return []
        except OSError as exc:
            return [f"{ALLOCATION_FILE}: {exc}"]
        if not path.is_file():
            return [f"{ALLOCATION_FILE}: not a regular file"]
        routing_path = root / ROUTING_FILE
        try:
            routing = load_routing(path=routing_path)
        except (OSError, ValueError) as exc:
            return [f"{ROUTING_FILE}: {exc}"]
        try:
            load_allocation(path=path, routing=routing)
        except (OSError, ValueError) as exc:
            return [f"{ALLOCATION_FILE}: {exc}"]
        return []

    def shrinkage(context):
        """PR-only: flag a diff that deletes tests, adds skips or weakens criteria.

        Reads ``git diff <base>...HEAD`` for the workspace repository and runs
        the pure analyzer in :mod:`otto.shrinkage`. Only a real shrink move
        reports; a normal edit is clean. With no ``--base`` the check is a
        no-op (the runner skips ``pr`` triggers without a base anyway).

        The diff is read through the engine's own ``templates._git`` seam (the
        same one :func:`_task_rows` and :func:`_pack_paths` use) rather than
        ``otto.git``: this module is the ``engine`` stratum and ``otto.git`` the
        ``adapters`` one, so importing it here would be an upward edge
        (``tests/test_strata_dag``)."""
        if not context.base:
            return []
        from . import templates
        from .shrinkage import analyze_diff
        try:
            diff = templates._git(context.root, "diff", "--no-color", "--no-ext-diff",
                                  f"{context.base}...HEAD")
        except ValueError as exc:
            return [f"shrinkage: cannot read the diff against {context.base!r}: {exc}"]
        report = analyze_diff(diff)
        return [f"shrinkage: {finding.kind} in {finding.path}: {finding.line} "
                f"({finding.detail})" for finding in report.findings]

    generic = [
        Check("markdown-links", "always", "Check relative Markdown links", markdown_links),
        Check("link-anchors", "always", "Check relative Markdown headings",
              lambda context: _link_anchors(
                  context, workspace.config.link_anchor_target_pattern,
                  located=(True if anchors_policy is None or anchors_policy.located is None
                           else anchors_policy.located),
                  excluded=excluded, markdown_only=True, policy=anchors_policy)),
        Check("pack-shape", "always", "Check pack shape and templates", pack),
        Check("relationship-validity", "always", "Check declared relationships", relations),
    ]
    if declared_tables or provider is not None:
        generic.append(Check("declared-tables", "always",
                             "Check declared tables and validated row relations", declared))
    generic += [
        Check(PIPELINE_CONFORMANCE.id, PIPELINE_CONFORMANCE.trigger,
              PIPELINE_CONFORMANCE.description, conformance),
        Check("skill-packages-current", "always", "Check generated skill packages",
              lambda context: _skill_findings(
                  workspace, composed=composed,
                  allow_missing_output=bool(skills_policy and skills_policy.allow_missing_output))),
        Check("generated-views", "always", "Check generated views", generated_views),
        Check("shrinkage", "pr",
              "Check the diff deletes no test, adds no skip and weakens no criterion",
              shrinkage),
        Check("model-routing", "always", "Check the workspace routing table",
              model_routing),
        Check("allocation-valid", "always", "Check the workspace allocation sidecar",
              allocation_valid),
        Check("permissions-ledger", "always",
              "Check the workspace standing-permission ledger (SP-1)",
              lambda context: _permissions_findings(workspace)),
        Check("packs-current", "always",
              "Check every [[packs]] entry's bytes match what it records (PK-4a)",
              lambda context: _packs_current_findings(workspace)),
        Check("packs-ratchet", "always",
              "Check selected packs' declared checks and the objective_score ratchet (PK-8)",
              lambda context: _packs_ratchet_findings(workspace, context.base)),
        Check("packs-isolation", "pr",
              "Check an adaptation PR edits only its declared targets and owned spans (PK-12)",
              lambda context: _packs_isolation_findings(workspace, context.base)),
        Check("adapt-facts", "pr",
              "Check a Semantic PR's Facts block bytes match its recorded digest (PK-12)",
              lambda context: _adapt_facts_findings(workspace, context.base)),
        Check("agent-test-coverage-floor", "always",
              "Check agent-test coverage has not regressed below its floor",
              coverage_floor),
    ]
    if grandfather_boundary is not None:
        generic = _grandfather_registry(generic, grandfather_boundary)
    generic = _apply_policies(workspace, tuple(generic))
    local = _load_checks(workspace, (entry.id for entry in generic))
    from . import transitions
    from .transitions import delivery_selected, inactive_checks, register_checks
    if not delivery_selected(workspace):
        local_ids = {entry.id for entry in local}
        return generic + local + tuple(entry for entry in inactive_checks(workspace)
                                       if entry.id not in local_ids)
    common = register_checks(workspace, composed=composed)
    common_ids = {entry.id for entry in common}
    local_ids = {entry.id for entry in local}
    local = tuple(replace(entry, description=f"{entry.description} [adapter: {workspace.config.adapters.module}]")
                  if entry.id in common_ids else entry for entry in local)
    common = tuple(replace(entry, description=f"{entry.description} [package: otto.packs.delivery.delivery_guards]")
                   for entry in common if entry.id not in local_ids)
    entries = generic + local + common
    if _check_delivery_clashes:
        transitions.workspace_registry(workspace, composed=composed,
                                       _check_ids={entry.id for entry in entries})
    return entries


def list_registry(registry):
    for entry in registry:
        print(f"{entry.id} {entry.trigger} {entry.description}")
    return 0


def _applicable(context, entry):
    """Whether a registry entry runs for this context (a PR check needs a base)."""
    return entry.trigger == "always" or bool(context.base)


def _messages(context, entry, *, ordered=False):
    """Run one check and return its findings, tolerating failure when ordered."""
    try:
        messages = entry.run(context)
    except (OSError, ValueError) as exc:
        if not ordered:
            raise
        messages = [str(exc)]
    return tuple(_ordered(messages) if ordered else messages)


def run_registry(context, registry, *, ordered=False):
    failed = False
    token = _link_scans.set({})
    try:
        for entry in registry:
            if _applicable(context, entry):
                for message in _messages(context, entry, ordered=ordered):
                    print(f"ERROR {entry.id}: {message}")
                    failed = True
    finally:
        _link_scans.reset(token)
    return int(failed)


def evaluate(context, registry, *, ordered=False) -> tuple[tuple[str, str], ...]:
    """Return every applicable check's findings over the read model, writing nothing.

    The pure counterpart to ``run_registry``: it selects the same entries (an
    ``always`` check runs, a ``pr`` check runs only when ``context.base`` is
    set) but returns the messages as ``(check_id, message)`` pairs in registry
    order instead of printing them. Checks only read the repository, so nothing
    is created, modified or removed. ``ordered`` sorts located findings the same
    way the CLI does and, as there, turns a check's own ``OSError``/``ValueError``
    into a finding rather than aborting the run.
    """
    findings = []
    for entry in registry:
        if _applicable(context, entry):
            findings.extend((entry.id, message)
                            for message in _messages(context, entry, ordered=ordered))
    return tuple(findings)


def main(argv=None, *, root=None, registry=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="List each check's id, trigger and description")
    check = commands.add_parser("check", help="Run applicable checks")
    check.add_argument("--base")
    body = check.add_mutually_exclusive_group()
    body.add_argument("--event", type=Path)
    body.add_argument("--body-file", type=Path)
    args = parser.parse_args(argv)
    entries = () if registry is None else registry
    if args.command == "list":
        return list_registry(entries)
    if bool(args.base) != bool(args.event or args.body_file):
        parser.error("--base and one of --event or --body-file must be supplied together")
    context = Context(Path.cwd() if root is None else Path(root), args.base, args.event, args.body_file)
    return run_registry(context, entries)
