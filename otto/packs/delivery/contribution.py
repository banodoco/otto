"""Read-only contribution decisions and an explicitly scoped PR inventory.

The caller supplies trusted, already resolved workspace records and source identity.
Nothing in this module discovers a workspace, imports an adapter, runs PR code,
approves a PR, or enables/cancels a request. Passing the precheck is not authority.
"""
from __future__ import annotations

import base64
import copy
from dataclasses import dataclass
import difflib
import hashlib
import re
from types import MappingProxyType
from typing import Callable, Iterable, Mapping
from urllib.parse import quote

from ...core.board_vocabulary import FILTERED_MALFORMED, FILTERED_UNKNOWN_TYPE
from ... import markdown
from ...config import Workspace
from ...effects import _repository, github_api
from ...ids import RecordRef, identity_from_path, validate_identity, _IDENTITY_PATTERNS
from ...markdown import key_value_lines
from ...records import RecordBatch

UNUSUAL_LINE_BREAKS = frozenset("\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029")


# --- Unparsed REQUEST detection (chunk C11, invariant (b)) ------------------
#
# The board reader classifies each comment, and one that fails to classify is
# silently dropped -- so a REQUEST written in a form the parser rejects would go
# unanswered. This counts those comments from their own text: a structural read
# of the header and the opening token, never a natural-language guess.

#: Classifications meaning a comment *did not classify*: the parser refused its
#: header (``filtered_malformed``) or read a type with no wake semantics
#: (``filtered_unknown_type``). A comment routed elsewhere -- wrong run, recipient
#: or session, a broadcast, an untrusted author -- did classify and is excluded.
UNCLASSIFIED = frozenset({FILTERED_MALFORMED, FILTERED_UNKNOWN_TYPE})

#: A header line declaring ``type: REQUEST`` exactly as the board writes it; the
#: key and value are read case-insensitively, but nothing else counts.
_REQUEST_TYPE_LINE = re.compile(r"^[ \t]*type[ \t]*:[ \t]*REQUEST[ \t]*$",
                                re.IGNORECASE)
#: The opening ``REQUEST`` token on the first non-blank line (``REQUEST: ...``,
#: ``REQUEST - ...``), never part of a longer word (``REQUESTED``, ``REQUESTING``).
_REQUEST_OPENER = re.compile(r"^[ \t]*REQUEST(?![\w-])")


def _opening_headers(text: str) -> list[str]:
    """The opening header block: the first non-blank line and the run after it.

    The block ends at the first blank line, so a ``type: REQUEST`` written further
    down the body -- in prose or a fenced example -- is never read as a header.
    Lines come from :meth:`str.splitlines`, so a CRLF comment reads the same as an
    LF one.
    """
    lines = text.splitlines()
    start = next((index for index, line in enumerate(lines) if line.strip()), None)
    if start is None:
        return []
    block: list[str] = []
    for line in lines[start:]:
        if not line.strip():
            break
        block.append(line)
    return block


def looks_like_request(text: object) -> bool:
    """Whether ``text`` declares itself a REQUEST structurally, not by free text.

    True when the first non-blank line opens with the ``REQUEST`` token, or a line
    inside the opening header block reads ``type: REQUEST``; both read the board's
    own vocabulary exactly, so no natural-language parsing is involved. Only the
    opening block counts: a ``type: REQUEST`` in prose or a fenced example below it
    is not a header, and the read is on lines, so CRLF is read like LF.
    """
    if not isinstance(text, str):
        return False
    block = _opening_headers(text)
    if not block:
        return False
    if _REQUEST_OPENER.match(block[0]):
        return True
    return any(_REQUEST_TYPE_LINE.match(line) for line in block)


def count_unparsed_request_comments(comments: Iterable[object]) -> int:
    """Count comments that look REQUEST-like but did not classify as one.

    ``comments`` is an iterable of classified board comments, each exposing a
    ``classification`` and the raw comment in ``body``. A comment counts when its
    classification is a failure to classify (:data:`UNCLASSIFIED`) and its text
    looks like a REQUEST; a comment that parsed and was merely routed elsewhere
    did classify, so it never counts.
    """
    total = 0
    for comment in comments:
        classification = getattr(comment, "classification", None)
        if classification not in UNCLASSIFIED:
            continue
        # A comment that *parsed* as a known type and was excluded only because
        # the requested ``--actionable-type`` set does not cover it did classify:
        # it is not unparsed, so it never counts.
        if classification == FILTERED_UNKNOWN_TYPE \
                and getattr(comment, "message", None) is not None:
            continue
        if looks_like_request(getattr(comment, "body", "")):
            total += 1
    return total


def planning_precheck(draft, author_association, labels, body, changed_paths, file_entries=None, *,
                      planning_roots, is_release, project_pattern, explicit_paths=()):
    """Legacy pure refusal controls; passing is not combined-policy eligibility."""
    if draft:
        return "draft pull request"
    if author_association not in {"OWNER", "MEMBER", "COLLABORATOR"}:
        return "author lacks verified repository write access"
    if "hold" in labels:
        return "hold label"
    if "Owner decision needed" in (body or ""):
        return "Owner decision needed in body"
    if not changed_paths:
        return "empty file list"
    # Keep refusing edits to malformed numeric plan links as well as declared IDs.
    # This guard is deliberately broader than the ID validity check.
    scope_line = re.compile(r"^- \[Plan ([^\]\s]+)\]\(")
    for path in changed_paths:
        # Reject ambiguous spelling before matching, rather than normalizing a
        # traversal into an allowed directory. Git paths and this allowlist are
        # case-sensitive; only canonical repository-relative paths qualify.
        if (not isinstance(path, str) or "\\" in path
                or any(part in {"", ".", ".."} for part in path.split("/"))):
            return "non-canonical changed path"
        if path in {"strategy.md", "README.md"} or path in explicit_paths:
            continue
        if not any(path.startswith(prefix + "/") for prefix in planning_roots):
            return "changed path outside planning content"

    release_paths = {path for path in changed_paths if is_release(path)}
    covered_release_paths = set()
    for file in file_entries or []:
        paths = [file.get("filename"), file.get("previous_filename")]
        matching = {path for path in paths if isinstance(path, str) and is_release(path)}
        if not matching:
            continue
        covered_release_paths.update(matching)
        patch = file.get("patch")
        if not isinstance(patch, str) or not patch:
            return "release brief patch unavailable"
        # Split on "\n" only, as git writes patches. Hunks have no file headers,
        # so every "+" or "-" line is content, including ones starting "+++" or "---".
        for line in patch.split("\n"):
            if UNUSUAL_LINE_BREAKS.intersection(line):
                return "release brief patch has an unusual line break"
            if not line.startswith(("+", "-")):
                continue
            # Scoping a release is the owner's decision: a plan line or its heading changing needs the owner.
            content = line[1:].lstrip(" \t")
            plan = scope_line.match(content)
            if (re.fullmatch(r"## Included plans\s*", content)
                    or (plan and (re.fullmatch(r"\d+", plan[1]) or re.fullmatch(project_pattern, plan[1])))):
                return "release brief changes ## Included plans"
            fields = key_value_lines(line[1:].lstrip(" \t"), style="bold")
            if fields:
                key, separator, _ = fields[0]
                if separator and key in {"Kind", "State"}:
                    return f"release brief changes **{key}:**"
        # A rename shows only the lines that differ, so a brief moved into or out of
        # a configured release brief can carry a Kind or State line the patch never mentions.
        if file.get("previous_filename") or file.get("status") == "renamed":
            return "release brief renamed"
    if release_paths - covered_release_paths:
        return "release brief patch unavailable"
    return None


def with_verified_author(pr, permission):
    author = pr.get("user") or {}
    user = permission.get("user") or {}
    # Both identities come from GitHub; reject missing or inconsistent identities.
    author_id = author.get("id")
    if not isinstance(author_id, int) or isinstance(author_id, bool) or author_id <= 0:
        raise ValueError("PR author identity unavailable")
    if not isinstance(author.get("login"), str) or not author["login"]:
        raise ValueError("PR author login unavailable")
    if type(user.get("id")) is not int or user["id"] != author_id or user.get("login") != author["login"]:
        raise ValueError("permission response author mismatch")
    role = permission.get("permission")
    if role not in {"admin", "write", "read", "none"}:
        raise ValueError("unknown repository permission")
    result = dict(pr)
    result["author_association"] = "COLLABORATOR" if role in {"admin", "write"} else "NONE"
    return result



class EvidenceError(ValueError):
    """An inspectable refusal, with a controlled diagnostic rather than API text."""


def _path(path):
    if (not isinstance(path, str) or not path or "\\" in path
            or any(part in {"", ".", ".."} for part in path.split("/"))
            or any(not c.isprintable() for c in path)
            or re.match(r"^[A-Za-z]:", path)):
        raise EvidenceError("non-canonical changed path")
    return path


def _sha(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{40}", value):
        raise EvidenceError("full Git SHA unavailable")
    return value


def _number(value):
    if type(value) is not int or value <= 0:
        raise EvidenceError("positive GitHub identity unavailable")
    return value


def _repo(obj):
    if not isinstance(obj, dict):
        raise EvidenceError("repository identity unavailable")
    name = obj.get("full_name")
    _repository(name)
    return _number(obj.get("id")), name


def _branch(value):
    if (not isinstance(value, str) or not value or value == "@" or value.startswith("-")
            or any(c.isspace() or not c.isprintable() or c in "~^:?*[\\" for c in value)
            or ".." in value or "@{" in value or value.endswith(".")
            or any(not p or p.startswith(".") or p.endswith(".lock") for p in value.split("/"))):
        raise EvidenceError("invalid exact branch")
    return value


def file_inventory(pages, changed_files):
    """Validate all pages, unique destinations and unambiguous rename sources."""
    if type(changed_files) is not int or not 0 <= changed_files <= 3000:
        raise EvidenceError("incomplete file list")
    files = []
    for page in pages:
        if not isinstance(page, list) or len(page) > 100 or any(not isinstance(f, dict) for f in page):
            raise EvidenceError("malformed file page")
        files.extend(page)
    names = [_path(f.get("filename")) for f in files]
    if len(files) != changed_files or len(set(names)) != len(names):
        raise EvidenceError("incomplete file list")
    sources = []
    for f in files:
        previous = f.get("previous_filename")
        if f.get("status") == "renamed" and not previous:
            raise EvidenceError("missing rename source")
        if "previous_filename" in f:
            if f.get("status") != "renamed":
                raise EvidenceError("unexpected rename source")
            sources.append(_path(previous))
    if len(sources) != len(set(sources)) or set(sources).intersection(names):
        raise EvidenceError("duplicate or ambiguous rename path")
    return files, names + sources


@dataclass(frozen=True)
class Target:
    """Explicit read-only target; the existing trusted workspace is supplied, not loaded."""
    repository_id: int
    repository: str
    base_ref: str
    source_commit: str
    declaration_blob: str
    workspace_root: str
    workspace: Workspace
    records: RecordBatch
    # Exact non-authority document paths and explicitly editable H2 sections.
    # A declared record is admitted only through an explicit section rule and a
    # non-authority (prose-only) change; its structured fields, tables, fences
    # and pack authority paths stay held (RD-4 authority-field holds preserved).
    editorial_sections: Mapping[str, tuple[str, ...]]

    def __post_init__(self):
        _number(self.repository_id)
        _repository(self.repository)
        _branch(self.base_ref)
        _sha(self.source_commit)
        _sha(self.declaration_blob)
        if self.workspace_root != ".":
            _path(self.workspace_root)
        rules = {}
        for path, sections in self.editorial_sections.items():
            _path(path)
            if (not path.endswith(".md") or not isinstance(sections, tuple) or not sections
                    or any(not isinstance(s, str) or not s.strip() or s != s.strip()
                           or not s.isprintable() for s in sections)
                    or len(set(sections)) != len(sections)):
                raise EvidenceError("invalid explicit editorial document rule")
            rules[path] = sections
        object.__setattr__(self, "editorial_sections", MappingProxyType(rules))
        # Verify the supplied record projection against the declared sources and
        # ID rules. Do not call Workspace.export or load_records here.
        self.records.resolver()
        for record in self.records.records:
            path = _path(record.source.path)
            kind = record.ref.kind
            if path not in self.workspace.sources.get(kind, ()):
                raise EvidenceError("record is not a trusted declared source")
            policy = self.workspace.ids[kind]
            if policy.source == "adapter":
                validate_identity(kind, policy, record.ref.id, record.source)
            elif identity_from_path(kind, policy, path) != record.ref.id:
                raise EvidenceError("record identity differs from declared path")

    def relative(self, path):
        _path(path)
        if self.workspace_root == ".":
            return path
        prefix = self.workspace_root + "/"
        if not path.startswith(prefix):
            raise EvidenceError("changed path outside configured workspace")
        return path[len(prefix):]

    def repo_path(self, path):
        return path if self.workspace_root == "." else self.workspace_root + "/" + path


@dataclass(frozen=True)
class PullIdentity:
    number: int
    node_id: str
    base_repository: tuple[int, str]
    base_ref: str
    base_sha: str
    head_repository: tuple[int, str]
    head_ref: str
    head_sha: str


@dataclass(frozen=True)
class Decision:
    identity: PullIdentity | None
    status: str
    reason: str
    records: tuple[RecordRef, ...] = ()
    author: tuple[int, str] | None = None
    request_owner: str | None = None
    reviews: tuple[tuple[str, str, str | None], ...] = ()
    checks: tuple[tuple[str, str], ...] = ()
    next_action: str = "Inspect manually; no mutation is available"


@dataclass(frozen=True)
class RepositoryInventory:
    repository_id: int
    repository: str
    base_ref: str
    source_commit: str
    pulls: tuple[Decision, ...] = ()
    error: str | None = None


def _identity(pr):
    if not isinstance(pr, dict):
        raise EvidenceError("malformed PR")
    node = pr.get("node_id")
    if not isinstance(node, str) or not node or not node.isprintable():
        raise EvidenceError("PR node identity unavailable")
    base, head = pr["base"], pr["head"]
    return PullIdentity(_number(pr.get("number")), node,
                        _repo(base["repo"]), _branch(base["ref"]), _sha(base["sha"]),
                        _repo(head["repo"]), _branch(head["ref"]), _sha(head["sha"]))


def _snapshot(pr):
    # Compare relevant metadata including author, owner, labels, state and exact
    # identities. Never treat association as a permission response.
    identity = _identity(pr)
    for field in ("draft", "state", "user", "labels", "body", "changed_files", "auto_merge", "updated_at"):
        if field not in pr:
            raise EvidenceError("incomplete PR metadata")
    if (type(pr["draft"]) is not bool or pr["state"] not in ("open", "closed")
            or not isinstance(pr["labels"], list)
            or any(not isinstance(label, dict) or not isinstance(label.get("name"), str)
                   for label in pr["labels"])
            or pr["body"] is not None and not isinstance(pr["body"], str)
            or not isinstance(pr["user"], dict)
            or pr["user"].get("type") not in ("User", "Bot")
            or not isinstance(pr["updated_at"], str)):
        raise EvidenceError("malformed PR metadata")
    _number(pr["user"].get("id"))
    if not isinstance(pr["user"].get("login"), str) or not re.fullmatch(
            r"[A-Za-z0-9-]+(?:\[bot\])?", pr["user"]["login"]):
        raise EvidenceError("PR author login unavailable")
    if pr["auto_merge"] is not None:
        owner = pr["auto_merge"].get("enabled_by") if isinstance(pr["auto_merge"], dict) else None
        if not isinstance(owner, dict) or not isinstance(owner.get("login"), str):
            raise EvidenceError("auto-merge request owner unavailable")
    return (identity, *(copy.deepcopy(pr[k]) for k in ("draft", "state", "user", "labels", "body",
                                       "changed_files", "auto_merge", "updated_at")))


def _tree(get, repo, commit):
    data = get(f"/repos/{repo}/git/commits/{_sha(commit)}")
    if data.get("sha") != commit:
        raise EvidenceError("Git commit identity mismatch")
    tree_sha = _sha(data["tree"]["sha"])
    result = get(f"/repos/{repo}/git/trees/{tree_sha}?recursive=1")
    if result.get("sha") != tree_sha or result.get("truncated") is not False:
        raise EvidenceError("Git tree incomplete or mismatched")
    items = result["tree"]
    if not isinstance(items, list):
        raise EvidenceError("malformed Git tree")
    entries = {}
    seen = set()
    directories = set()
    for entry in items:
        path = _path(entry["path"])
        if path in seen:
            raise EvidenceError("duplicate Git tree path")
        seen.add(path)
        sha = _sha(entry["sha"])
        mode, kind = entry["mode"], entry["type"]
        if (mode, kind) not in {("040000", "tree"), ("100644", "blob"), ("100755", "blob"),
                                ("120000", "blob"), ("160000", "commit")}:
            raise EvidenceError("unknown Git tree mode")
        if kind == "tree":
            directories.add(path)
        else:
            entries[path] = (mode, kind, sha)
    for path in seen:
        parts = path.split("/")
        if any("/".join(parts[:i]) not in directories for i in range(1, len(parts))):
            raise EvidenceError("Git tree path ancestry incomplete or not a directory")
    return entries


def _plain(entries, path):
    entry = entries.get(path)
    if entry is None or entry[:2] != ("100644", "blob"):
        raise EvidenceError("expected exact ordinary Git blob")
    return entry[2]


def _text_sha(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def _blob(get, repo, sha):
    result = get(f"/repos/{repo}/git/blobs/{_sha(sha)}")
    if (result.get("sha") != sha or result.get("encoding") != "base64"
            or not isinstance(result.get("content"), str)):
        raise EvidenceError("Git blob identity or encoding mismatch")
    if type(result.get("size")) is not int or not 0 <= result["size"] <= 1024 * 1024:
        raise EvidenceError("Git text blob exceeds bounded inspection size or size is unknown")
    encoded = result["content"].translate(str.maketrans("", "", " \t\r\n\v\f"))
    if len(encoded) > 4 * ((1024 * 1024 + 2) // 3):
        raise EvidenceError("encoded Git text blob exceeds bounded inspection size")
    raw = base64.b64decode(encoded, validate=True)
    if type(result.get("size")) is not int or result["size"] != len(raw):
        raise EvidenceError("Git blob size mismatch")
    if _text_sha(raw) != sha:
        raise EvidenceError("Git blob content mismatch")
    text = raw.decode("utf-8")
    if "\0" in text or UNUSUAL_LINE_BREAKS.intersection(text):
        raise EvidenceError("non-ordinary text blob")
    return text


def _editorial_only(before, after, sections):
    # Existing Markdown heading reader: require the same unambiguous structure,
    # and identical text outside the explicitly named peer sections.
    def mask(text):
        headings = markdown._heading_spans(text, 2)
        names = [name for name, _, _ in headings]
        if len(set(names)) != len(names) or not set(sections).issubset(names):
            raise EvidenceError("editorial sections missing or ambiguous")
        pieces, cursor = [], 0
        for index, (name, _, end) in enumerate(headings):
            if name in sections:
                pieces.append(text[cursor:end])
                cursor = headings[index + 1][1] if index + 1 < len(headings) else len(text)
        pieces.append(text[cursor:])
        return names, "".join(pieces)
    if mask(before) != mask(after) or any(
            markdown.headings(before, level) != markdown.headings(after, level)
            for level in (1, 3, 4, 5, 6)):
        return False
    # Until authority selectors are accepted, do not treat structured field,
    # table, fence or delimiter edits as editorial prose even in an allowed H2.
    before_lines, after_lines = before.split("\n"), after.split("\n")
    for tag, i, j, k, l in difflib.SequenceMatcher(None, before_lines, after_lines).get_opcodes():
        if tag == "equal":
            continue
        for line in before_lines[i:j] + after_lines[k:l]:
            content = line.strip()
            if (any(separator for _, separator, _ in markdown.key_value_lines(content, style="bold"))
                    or content.startswith(("|", "\x60\x60\x60", "~~~", "---"))
                    or re.match(r"[A-Za-z][A-Za-z0-9_-]*:[ \t]", content)):
                return False
    return True


def _authority_path(target, path):
    if path == "AGENTS.md" or path.startswith((".github/", ".generated/")):
        return True
    for name in ("agent", "skills_output", "templates", "pack_templates", "pipelines"):
        directory = target.workspace.paths.get(name)
        if directory is not None:
            relative = directory.relative_to(target.workspace.root).as_posix()
            if relative == "." or path == relative or path.startswith(relative + "/"):
                return True
    for kind in target.workspace.record_kinds:
        if not kind.pack:
            continue
        for source in target.workspace.sources.get(kind.name, ()):
            parent = source.rsplit("/", 1)[0] if "/" in source else ""
            prefix = parent + "/" if parent else ""
            name = path.removeprefix(prefix)
            if path.startswith(prefix) and (
                    name in ("tasks.md", "inputs.md", "rounds.md", "assessment.md",
                             "decisions.md", "progress.md")
                    or re.fullmatch(r"rounds-[^/]+\.md", name)):
                return True
    return False


def decide(target, pr, permission, files, base_tree, head_tree, read_base, read_head):
    """Pure decision on supplied exact-tree and blob evidence; no API calls here."""
    ident = _snapshot(pr)[0]
    if ident.base_repository != (target.repository_id, target.repository) or ident.base_ref != target.base_ref:
        return "unexpected destination repository or branch", ()
    if ident.base_sha != target.source_commit:
        return "trusted workspace source differs from PR base", ()
    if _plain(base_tree, target.repo_path("otto.toml")) != target.declaration_blob:
        return "trusted declaration blob mismatch", ()
    verified = _verified_author(pr, permission)
    if pr["state"] != "open":
        return "pull request is not open", ()
    entries, paths = file_inventory([files[i:i + 100] for i in range(0, len(files), 100)],
                                    pr["changed_files"])
    try:
        relative = {path: target.relative(path) for path in paths}
    except EvidenceError as exc:
        return str(exc), ()
    resolver = target.records.resolver()
    refs = tuple(sorted({ref for path in relative.values() for ref in resolver.refs_at(path)}))
    # Compare full trees, not a possibly truncated GitHub patch. A diverged base
    # whose actual tree delta differs from the PR's three-dot inventory is held.
    actual = {p for p in base_tree.keys() | head_tree.keys() if base_tree.get(p) != head_tree.get(p)}
    if actual != set(paths):
        return "file inventory differs from exact tree delta", refs
    roots = {target.workspace.paths[kind.root].relative_to(target.workspace.root).as_posix()
             for kind in target.workspace.record_kinds}
    roots.update(path.rsplit("/", 1)[0] for path in target.editorial_sections if "/" in path)
    if "otto.toml" in relative.values():
        return "candidate changes trusted declaration", refs
    # Legacy release guard is keyed by real declared release identity, not a
    # hard-coded numeric folder. Authority records are held independently below.
    def is_release(path):
        return any(ref.kind == "release" for ref in resolver.refs_at(path))
    policy = target.workspace.ids.get("project")
    project_pattern = (policy.pattern if policy.policy == "regex" else _IDENTITY_PATTERNS[policy.policy]) if policy else r"(?!)"
    # Preserve exact legacy hold/draft/author and path controls. The strict
    # class and verified-blob checks below are independently necessary.
    metadata_reason = planning_precheck(pr["draft"], verified["author_association"],
        [label["name"] for label in pr["labels"]], pr["body"], list(relative.values()),
        [], planning_roots=roots, is_release=lambda path: False, project_pattern=project_pattern,
        explicit_paths=target.editorial_sections)
    if metadata_reason:
        return metadata_reason, refs
    for f in entries:
        new = f["filename"]
        old = f.get("previous_filename", new)
        status = f.get("status")
        if status not in ("modified", "renamed"):
            return "added, removed or unsupported document operation", refs
        if (status == "renamed" and (old in head_tree or new in base_tree)
                or status == "modified" and old != new):
            return "rename does not match exact Git trees", refs
        old_rel, new_rel = relative[old], relative[new]
        declared_record = any(resolver.refs_at(p) or any(p in sources for sources in target.workspace.sources.values())
                              for p in (old_rel, new_rel))
        release_record = is_release(old_rel) or is_release(new_rel)
        sections = target.editorial_sections.get(new_rel)
        # A caller's explicit editorial rule cannot authorize source guidance,
        # generated output, workflow or pack authority paths.
        if any(_authority_path(target, p) for p in (old_rel, new_rel)):
            return "source or pack authority document held", refs
        if not release_record and (not sections or target.editorial_sections.get(old_rel) != sections):
            return "path lacks an explicitly eligible document class or rename rule", refs
        old_sha = _plain(base_tree, old)
        new_sha = _plain(head_tree, new)
        if _sha(f.get("sha")) != new_sha:
            return "file response blob identity mismatch", refs
        before, after = read_base(old_sha), read_head(new_sha)
        for text, sha in ((before, old_sha), (after, new_sha)):
            if not isinstance(text, str) or "\0" in text or UNUSUAL_LINE_BREAKS.intersection(text):
                raise EvidenceError("non-ordinary text blob")
            raw = text.encode("utf-8")
            if len(raw) > 1024 * 1024:
                raise EvidenceError("Git text blob exceeds bounded inspection size")
            if _text_sha(raw) != sha:
                raise EvidenceError("Git blob content mismatch")
        if release_record:
            # Derive the complete patch from exact blobs even if the API omitted it.
            patch = "\n".join(difflib.unified_diff(before.split("\n"), after.split("\n"), lineterm=""))
            patch = "\n".join(patch.split("\n")[2:])
            local_entry = {"filename": new_rel, "patch": patch, "status": status}
            if old != new:
                local_entry["previous_filename"] = old_rel
            release_reason = planning_precheck(False, "COLLABORATOR", [], None,
                [old_rel, new_rel], [local_entry], planning_roots=roots,
                is_release=is_release, project_pattern=project_pattern, explicit_paths=target.editorial_sections)
            return release_reason or "declared authority record held pending accepted field selectors", refs
        if not _editorial_only(before, after, sections):
            # A declared record admits an explicitly approved non-authority
            # editorial change; a structured field, table, fence or delimiter
            # edit inside it stays held (RD-4 authority-field holds preserved).
            if declared_record:
                return "declared authority record held pending accepted field selectors", refs
            return "change crosses explicit editorial sections", refs
    return None, refs


def _pages(get, endpoint, *, cap, key=None):
    """Read to a short page; refuse malformed, repeated and capped inventories."""
    pages = []
    total = None
    for page in range(1, cap + 1):
        sep = "&" if "?" in endpoint else "?"
        result = get(endpoint + sep + f"per_page=100&page={page}")
        if key:
            if not isinstance(result, dict) or type(result.get("total_count")) is not int or result["total_count"] < 0:
                raise EvidenceError("GitHub paginated count unavailable")
            if total is not None and total != result["total_count"]:
                raise EvidenceError("GitHub paginated count changed")
            total = result["total_count"]
        items = result.get(key) if key and isinstance(result, dict) else result
        if not isinstance(items, list) or len(items) > 100 or any(not isinstance(x, dict) for x in items):
            raise EvidenceError("malformed GitHub page")
        pages.append(items)
        if len(items) < 100:
            if total is not None and sum(map(len, pages)) != total:
                raise EvidenceError("incomplete GitHub evidence pages")
            return pages
    raise EvidenceError("GitHub pagination limit reached")


def _flatten(pages):
    return [item for page in pages for item in page]


def _review_checks(get, prefix, ident):
    reviews = _flatten(_pages(get, f"{prefix}/pulls/{ident.number}/reviews", cap=101))
    checks = _flatten(_pages(get, f"{prefix}/commits/{ident.head_sha}/check-runs?filter=all",
                             cap=101, key="check_runs"))
    def status_get(endpoint):
        response = get(endpoint)
        if not isinstance(response, dict) or response.get("sha") != ident.head_sha:
            raise EvidenceError("commit status identity mismatch")
        return response
    statuses = _flatten(_pages(status_get, f"{prefix}/commits/{ident.head_sha}/status",
                               cap=101, key="statuses"))
    # Observations only. These are not required-check or review qualification.
    review_ids, check_ids = set(), set()
    review_rows, check_rows = [], []
    for review in reviews:
        rid = _number(review.get("id"))
        if rid in review_ids:
            raise EvidenceError("duplicate review evidence")
        review_ids.add(rid)
        state, commit = review.get("state"), review.get("commit_id")
        if not isinstance(state, str):
            raise EvidenceError("malformed review evidence")
        if commit is not None:
            _sha(commit)
        review_rows.append((str(rid), state, commit))
    for check in checks:
        cid = _number(check.get("id"))
        if cid in check_ids or check.get("head_sha") != ident.head_sha:
            raise EvidenceError("duplicate or mismatched check evidence")
        check_ids.add(cid)
        name, result = check.get("name"), check.get("conclusion") or check.get("status")
        if not isinstance(name, str) or not isinstance(result, str):
            raise EvidenceError("malformed check evidence")
        check_rows.append((name, result))
    status_ids = set()
    for status in statuses:
        sid = _number(status.get("id"))
        context, state = status.get("context"), status.get("state")
        if sid in status_ids or not isinstance(context, str) or not isinstance(state, str):
            raise EvidenceError("duplicate or malformed commit status evidence")
        status_ids.add(sid)
        check_rows.append(("status:" + context, state))
    return tuple(review_rows), tuple(check_rows)


def _verified_author(pr, permission):
    try:
        return with_verified_author(pr, permission)
    except (ValueError, AttributeError, TypeError) as exc:
        # Do not echo arbitrary API input. The donor diagnostics are fixed.
        raise EvidenceError("author permission identity or role invalid") from exc


def _inspect(target, get, number, expected, *, check_destination=None):
    identity, refs, author, owner = None, (), None, None
    prefix = f"/repos/{target.repository}"
    endpoint = f"{prefix}/pulls/{number}"
    try:
        pr = get(endpoint)
        identity = _identity(pr)
        if identity.number != number or identity != expected:
            raise EvidenceError("PR list and detail identities differ")
        snapshot = _snapshot(pr)
        if identity.base_repository != (target.repository_id, target.repository) or identity.base_ref != target.base_ref:
            return Decision(identity, "held", "unexpected destination repository or branch")
        author = (pr["user"]["id"], pr["user"]["login"])
        owner = pr["auto_merge"]["enabled_by"]["login"] if pr["auto_merge"] else None
        if check_destination is not None:
            check_destination(target, get)
        permission_path = f"{prefix}/collaborators/{quote(author[1], safe='')}/permission"
        permission = get(permission_path)
        _verified_author(pr, permission)
        if _repo(get(f"/repos/{identity.head_repository[1]}")) != identity.head_repository:
            raise EvidenceError("PR head repository identity mismatch")
        pages = _pages(get, endpoint + "/files", cap=31)
        files, _ = file_inventory(pages, pr["changed_files"])
        base_tree = _tree(get, target.repository, identity.base_sha)
        head_tree = _tree(get, identity.head_repository[1], identity.head_sha)
        reason, refs = decide(target, pr, permission, files, base_tree, head_tree,
                              lambda sha: _blob(get, target.repository, sha),
                              lambda sha: _blob(get, identity.head_repository[1], sha))
        reviews, checks = _review_checks(get, prefix, identity)
        latest = get(endpoint)
        if snapshot != _snapshot(latest):
            raise EvidenceError("PR changed during inspection")
        latest_permission = get(permission_path)
        _verified_author(latest, latest_permission)
        if (permission["permission"], permission["user"]["id"], permission["user"]["login"]) != (
                latest_permission["permission"], latest_permission["user"]["id"], latest_permission["user"]["login"]):
            raise EvidenceError("author permission changed during inspection")
        if check_destination is not None:
            check_destination(target, get)
        if reason is None and any(state == "CHANGES_REQUESTED" and commit == identity.head_sha for _, state, commit in reviews):
            reason = "current-head review requested changes"
        if reason is None and any(state != "success" for _, state in checks):
            reason = "observed check not successful"
        return Decision(identity, "held" if reason else "eligible",
                        reason or "read-only policy eligible; required checks and review remain authoritative",
                        refs, author, owner, reviews, checks)
    except EvidenceError as exc:
        return Decision(identity, "error", str(exc), refs, author, owner)
    except (ValueError, KeyError, TypeError, AttributeError, OSError):
        # Do not expose arbitrary API response bodies, tokens or exception
        # text. A known refusal is actionable but unexpected malformed data is
        # an error, never eligibility.
        return Decision(identity, "error", "incomplete, changed or invalid PR evidence",
                        refs, author, owner)


def inventory(targets, *, request: Callable = github_api, transport_by_repository=None, dry_run=True):
    """Read only explicitly configured repositories. No mutation mode exists.

    The caller owns repository-scoped read credentials/transport. All requests
    use the existing GET seam. Failures stay attached to their own repository.
    """
    if dry_run is not True:
        raise EvidenceError("only read-only dry-run inspection is supported")
    # CA-4 already brackets its own single-PR inspection with this check.
    # Import lazily because that module also delegates to _inspect.
    from .contribution_auto_merge import _check_destination

    targets = tuple(targets)
    ids = [t.repository_id for t in targets]
    names = [t.repository for t in targets]
    if len(set(ids)) != len(ids) or len({name.lower() for name in names}) != len(names):
        raise EvidenceError("duplicate configured repository")
    if transport_by_repository is not None:
        if set(transport_by_repository) != set(ids) or not all(callable(v) for v in transport_by_repository.values()):
            raise EvidenceError("explicit repository transport mapping is incomplete")
    results = []
    for target in targets:
        transport = request if transport_by_repository is None else transport_by_repository[target.repository_id]
        def get(endpoint):
            try:
                return transport("GET", endpoint)
            except (ValueError, OSError) as exc:
                raise EvidenceError("GitHub read failed; inspect scoped access") from exc
        rows, error = [], None
        try:
            prefix = f"/repos/{target.repository}"
            if _repo(get(prefix)) != (target.repository_id, target.repository):
                raise EvidenceError("configured repository identity mismatch")
            pulls = _flatten(_pages(get, prefix + "/pulls?state=open", cap=101))
            identities = []
            for pr in pulls:
                try:
                    identities.append(_identity(pr))
                except (ValueError, KeyError, TypeError, AttributeError):
                    rows.append(Decision(None, "error", "PR list entry lacked exact identity"))
                    error = "repository inventory contains invalid PR identities"
            if len({p.number for p in identities}) != len(identities) or len({p.node_id for p in identities}) != len(identities):
                raise EvidenceError("duplicate PR identity")
            for identity in identities:
                rows.append(_inspect(target, get, identity.number, identity,
                                     check_destination=_check_destination))
        except EvidenceError as exc:
            error = str(exc)
        except (ValueError, KeyError, TypeError, AttributeError, OSError):
            error = "repository inventory incomplete or identity mismatch"
        results.append(RepositoryInventory(target.repository_id, target.repository,
                                          target.base_ref, target.source_commit, tuple(rows), error))
    return tuple(results)
