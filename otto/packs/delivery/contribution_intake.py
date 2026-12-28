"""Opt-in, low-permission intake on CA-2's trusted repository and record identity.

The caller supplies the exact source projection, policy and scoped transport.
No PR code, adapter, credential discovery, approval, assignment, claim or merge
is available here. A queue label is not review or run authority.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from pathlib import PurePosixPath
from urllib.error import HTTPError
from urllib.parse import quote

from ... import markdown
from .contribution import (
    EvidenceError, Target, _blob, _branch, _identity, _number, _pages, _path,
    _plain, _repo, _snapshot, _tree, file_inventory,
)
from ...ids import RecordRef, identity_from_path
from ...records import live_lines

MAX_ABOUT_LABELS = 5
ROUTES = ("scope", "implementation", "completion")
PROJECT = re.compile(r"^Project:[ \t]*([^\r\n]+?)[ \t]*$", re.I | re.M)
ROUTE = re.compile(r"^Review request:[ \t]*([^\r\n]+?)[ \t]*$", re.I | re.M)
ABOUT = re.compile(r"^###[ \t]+About[ \t]*\n(.*?)(?=^#{1,6}[ \t]|^---[ \t]*$|\Z)", re.I | re.M | re.S)
BOLD_ABOUT = re.compile(r"^\*\*About:\*\*[ \t]*(.*)$", re.I | re.M)
ASSESSMENT = re.compile(r"^#{2,3}[ \t]+Completion assessment(?:[ \t]*[—:-][ \t]*(.+?))?[ \t]*$", re.I | re.M)
LOGIN = re.compile(r"[A-Za-z0-9-]+")


@dataclass(frozen=True)
class AboutRule:
    """Explicit local vocabulary for one existing canonical record kind."""
    kind: str
    label: str
    mention: str = ""
    named_gap_only: bool = False


@dataclass(frozen=True)
class IntakePolicy:
    target: Target
    # Disabled unless explicitly enabled by the trusted caller; no setup here.
    issues_enabled: bool = False
    review_enabled: bool = False
    about: tuple[AboutRule, ...] = ()
    project_kind: str = "project"
    project_file: str = "plan.md"
    pack_files: tuple[str, ...] = ("plan.md", "inputs.md", "tasks.md")
    owner_field: str = "Owner"
    required_fields: tuple[str, ...] = ("Project", "Goal", "Status", "Owner", "Estimate", "Waiting on")
    assessment_word: str | None = "Plan"
    # None is an explicit unresolved reviewer; never queue on this basis.
    reviewer: str | None = None
    review_label: str = "needs-review"

    def __post_init__(self):
        if type(self.issues_enabled) is not bool or type(self.review_enabled) is not bool:
            raise EvidenceError("intake opt-ins must be explicit booleans")
        kinds = {kind.name: kind for kind in self.target.workspace.record_kinds}
        labels = set()
        for rule in self.about:
            if (not isinstance(rule, AboutRule) or rule.kind not in kinds or
                    not re.fullmatch(r"[a-z][a-z0-9-]*", rule.label) or rule.label in labels
                    or not isinstance(rule.mention, str)
                    or (rule.mention and not re.fullmatch(r"[A-Za-z][A-Za-z0-9 -]*", rule.mention))
                    or type(rule.named_gap_only) is not bool):
                raise EvidenceError("invalid or duplicate About vocabulary")
            labels.add(rule.label)
        if self.review_enabled:
            kind = kinds.get(self.project_kind)
            if (kind is None or not kind.pack or self.project_file not in self.pack_files or
                    len(set(self.pack_files)) != len(self.pack_files) or
                    len(self.pack_files) < 3 or
                    any(_path(name) != name or "/" in name for name in self.pack_files) or
                    self.owner_field not in self.required_fields or
                    len(set(self.required_fields)) != len(self.required_fields) or
                    not re.fullmatch(r"[a-z][a-z0-9-]*", self.review_label) or
                    self.review_label in self.target.workspace.config.issue_types):
                raise EvidenceError("invalid review pack or label policy")
            if self.reviewer is not None and not LOGIN.fullmatch(self.reviewer):
                raise EvidenceError("invalid configured reviewer")
            if self.assessment_word is not None and not re.fullmatch(r"[A-Za-z][A-Za-z0-9 -]*", self.assessment_word):
                raise EvidenceError("invalid completion assessment vocabulary")


@dataclass(frozen=True)
class ReviewDecision:
    lane: str | None
    record: RecordRef | None = None
    reviewer: str | None = None
    reason: str = "Not an eligible project review submission"


def _pack(policy, path):
    """Match the declared direct pack source, not a path invented from an ID."""
    target = policy.target
    _path(path)
    kind = next(k for k in target.workspace.record_kinds if k.name == policy.project_kind)
    root = target.workspace.paths[kind.root].relative_to(target.workspace.root).as_posix()
    relative = path if root == "." else path.removeprefix(root + "/")
    if (root != "." and relative == path or len(relative.split("/")) != 2 or
            PurePosixPath(relative).name != policy.project_file or
            not any(PurePosixPath(relative).match(pattern) for pattern in kind.files)):
        raise EvidenceError("review intent is not a declared project pack path")
    existing = target.records.resolver().refs_at(path)
    if existing:
        if len(existing) != 1 or existing[0].kind != kind.name:
            raise EvidenceError("ambiguous project pack location")
        return existing[0]
    locator = target.workspace.ids[kind.name]
    if locator.source == "adapter":
        # The legacy adapter's direct pack component is an explicit locator;
        # existing records still have to agree with its canonical projection.
        locator = replace(locator, source="parent")
    return RecordRef(kind.name, identity_from_path(kind.name, locator, path))


def parse_intent(policy, body):
    projects, routes = PROJECT.findall(body), ROUTE.findall(body)
    if not projects and not routes:
        return None
    if len(projects) != 1 or len(routes) != 1 or routes[0].lower() not in ROUTES:
        raise EvidenceError("review PR must declare exactly one Project and Review request")
    path = projects[0]
    return path, _pack(policy, path), routes[0].lower()


def _owner(policy, text, record):
    """Use Otto Markdown field parsing, with stricter authority-field uniqueness."""
    live = live_lines(text)
    first = next((line for line in live if line.strip()), "")
    if not any(level == 1 and title.strip() for level, title, _ in markdown.markdown_heading_anchors(first)):
        raise EvidenceError("malformed authoritative project title")
    header = []
    for line in live:
        if any(level == 2 for level, _, _ in markdown.markdown_heading_anchors(line)):
            break
        header.append(line)
    fields = {}
    for key, separator, value in markdown.key_value_lines("\n".join(header), style="bold"):
        if key not in policy.required_fields:
            continue
        if not separator or key in fields or not value.strip() or "|" in value:
            raise EvidenceError("malformed or duplicate authoritative project field")
        fields[key] = value.strip()
    if set(fields) != set(policy.required_fields):
        raise EvidenceError("missing authoritative project fields")
    owner = fields[policy.owner_field]
    if policy.owner_field in record.fields and record.fields[policy.owner_field] != owner:
        raise EvidenceError("authoritative record projection differs from source")
    return owner


def _source(target, tree):
    if _plain(tree, target.repo_path("otto.toml")) != target.declaration_blob:
        raise EvidenceError("trusted declaration blob mismatch")
    # A missing or ambiguous canonical record cannot grant ownership.
    resolver = target.records.resolver()
    for record in target.records.records:
        if resolver.source_for(record.ref) != record.source:
            raise EvidenceError("ambiguous canonical record")
        _plain(tree, target.repo_path(record.source.path))
    return resolver


def _matches_assessment(policy, body, ref):
    matches = ASSESSMENT.findall(body)
    expected = (policy.assessment_word + " " + ref.id) if policy.assessment_word else ""
    return matches == [expected]


def _changed(pr, pages, base, head):
    files, paths = file_inventory(pages, pr["changed_files"])
    delta = {p for p in base.keys() | head.keys() if base.get(p) != head.get(p)}
    if delta != set(paths):
        raise EvidenceError("file inventory differs from exact tree delta")
    for f in files:
        path, status = f["filename"], f.get("status")
        if status == "added":
            valid = path not in base and path in head
        elif status == "removed":
            valid = path in base and path not in head
        elif status == "modified":
            valid = path in base and path in head
        elif status == "renamed":
            old = f["previous_filename"]
            valid = old in base and old not in head and path not in base and path in head
        else:
            valid = False
        if not valid:
            raise EvidenceError("file operation differs from exact trees")
        if status != "removed" and f.get("sha") != head[path][2]:
            raise EvidenceError("file response blob identity mismatch")
    return {f["filename"]: f["status"] for f in files}


def classify_review(policy, pr, pages, base, head, read_base):
    """Pure review routing, on exact CA-2 evidence; no approval or execution."""
    if not policy.review_enabled:
        return ReviewDecision(None, reason="Review intake disabled")
    target = policy.target
    ident = _snapshot(pr)[0]
    if (ident.base_repository != (target.repository_id, target.repository) or
            ident.base_ref != target.base_ref or ident.base_sha != target.source_commit):
        raise EvidenceError("unexpected review repository, branch or source")
    resolver = _source(target, base)
    changes = _changed(pr, pages, base, head)
    intent = parse_intent(policy, pr["body"] or "")
    if intent is None or pr["state"] != "open" or pr["draft"] or pr["user"]["type"] != "User":
        return ReviewDecision(None)
    path, ref, lane = intent
    repo_path = target.repo_path(path)
    try:
        location = resolver.source_for(ref)
    except KeyError:
        location = None
    if location is not None:
        if location.path != path or resolver.refs_at(path) != (ref,):
            raise EvidenceError("review project identity or location is ambiguous")
        record = next(r for r in target.records.records if r.ref == ref)
        sha = _plain(base, repo_path)
        text = read_base(sha)
        from .contribution import _text_sha
        if not isinstance(text, str) or _text_sha(text.encode("utf-8")) != sha:
            raise EvidenceError("authoritative project content mismatch")
        owner = _owner(policy, text, record)
    else:
        if repo_path in base or resolver.refs_at(path) or path in target.workspace.sources.get(ref.kind, ()):
            raise EvidenceError("project exists without a canonical projection")
        owner = None

    if lane == "scope":
        if owner is None:
            parent = PurePosixPath(repo_path).parent
            required = [str(parent / name) for name in policy.pack_files]
            if any(changes.get(p) != "added" for p in required):
                return ReviewDecision(None, ref)
            for p in required:
                _plain(head, p)
        elif repo_path not in changes:
            return ReviewDecision(None, ref)
    else:
        if owner is None or owner.casefold() != ("@" + pr["user"]["login"]).casefold():
            return ReviewDecision(None, ref)
        if lane == "completion":
            if changes.get(repo_path) != "modified" or not _matches_assessment(policy, pr["body"], ref):
                return ReviewDecision(None, ref)
            _plain(head, repo_path)
    if policy.reviewer is None:
        return ReviewDecision(None, ref, reason="Accountable review owner unresolved; manual routing required")
    if policy.reviewer.casefold() == pr["user"]["login"].casefold():
        return ReviewDecision(None, ref, reason="Accountable review owner unresolved; independent reviewer required (configured reviewer is PR author); manual routing required")
    return ReviewDecision(lane, ref, policy.reviewer, "Queue only; not approval")


def type_label(policy, title):
    types = policy.target.workspace.config.issue_types
    if not isinstance(title, str):
        raise EvidenceError("invalid issue title")
    word = re.match(r"^\s*([A-Za-z0-9-]+)\s*:", title)
    if word and word[1].lower() in types:
        return word[1].lower()
    if "bug" in types and re.match(r"^\s*\[bug\]", title, re.I):
        return "bug"
    return None


def about_labels(policy, body, tree):
    target = policy.target
    _source(target, tree)
    if not isinstance(body, str):
        raise EvidenceError("invalid issue body")
    # Cut the entire appended footer, including any counterfeit About heading.
    text = re.split(r"^---[ \t]*$", body.replace("\r\n", "\n"), maxsplit=1, flags=re.M)[0]
    sections = ABOUT.findall(text) + BOLD_ABOUT.findall(text)
    known = {}
    for rule in policy.about:
        identities = {}
        for record in target.records.records:
            if record.ref.kind != rule.kind:
                continue
            if (rule.named_gap_only and target.workspace.ids[rule.kind].policy == "XX-NNN"
                    and PurePosixPath(record.source.path).stem == record.ref.id):
                continue
            identities[record.ref.id] = rule.label + ":" + record.ref.id
        known[rule] = identities
    labels = []
    for section in sections:
        for rule, identities in known.items():
            alternatives = "|".join(re.escape(i) for i in sorted(identities, key=lambda x: (-len(x), x)))
            if not alternatives:
                continue
            prefix = re.escape(rule.mention) + r"\s+" if rule.mention else ""
            # Never compile a declaration's capture expression from issue text.
            flags = re.A | (re.I if rule.mention else 0)
            pattern = re.compile(r"(?<![\w-])" + prefix + "(" + alternatives + r")(?![\w-])", flags)
            for match in pattern.finditer(section):
                label = identities.get(match[1])
                if label is not None and label not in labels:
                    labels.append(label)
    return labels


def issue_labels(policy, issue, tree):
    have = _labels(issue)
    prefixes = tuple(rule.label + ":" for rule in policy.about)
    room = MAX_ABOUT_LABELS - sum(name.startswith(prefixes) for name in have)
    kind = type_label(policy, issue["title"])
    about = [name for name in about_labels(policy, issue["body"] or "", tree) if name not in have]
    return ([kind] if kind and kind not in have else []) + about[:max(room, 0)]


def _labels(item):
    labels = item.get("labels")
    if not isinstance(labels, list) or any(
            not isinstance(label, dict) or not isinstance(label.get("name"), str)
            for label in labels):
        raise EvidenceError("malformed intake labels")
    names = {label["name"] for label in labels}
    if len(names) != len(labels):
        raise EvidenceError("duplicate intake label evidence")
    return names


def _prefix(target, event, get):
    if _repo(event.get("repository")) != (target.repository_id, target.repository):
        raise EvidenceError("event repository differs from configured target")
    prefix = "/repos/" + target.repository
    if _repo(get(prefix)) != (target.repository_id, target.repository):
        raise EvidenceError("configured repository identity mismatch")
    return prefix


def _current(target, get, prefix):
    branch = quote(_branch(target.base_ref), safe="/")
    response = get(prefix + "/git/ref/heads/" + branch)
    if response.get("ref") != "refs/heads/" + target.base_ref or response.get("object", {}).get("sha") != target.source_commit:
        raise EvidenceError("trusted intake source moved; refresh projection")


def _ensure_label(request, prefix, name, color, description):
    """Only explicit GET 404 and POST 422 get absence/race handling."""
    endpoint = prefix + "/labels/" + quote(name, safe="")
    def read():
        result = request("GET", endpoint)
        if not isinstance(result, dict) or result.get("name") != name:
            raise EvidenceError("label identity mismatch")
    try:
        read()
        return
    except HTTPError as exc:
        if exc.code != 404:
            raise
    try:
        request("POST", prefix + "/labels", {"name": name, "color": color, "description": description})
    except HTTPError as exc:
        if exc.code != 422:
            raise
        read()


def _skipped(issue):
    return "pull_request" in issue or (issue.get("user") or {}).get("type") == "Bot"


def _issue_snapshot(issue, number):
    if (_number(issue.get("number")) != number or
            not isinstance(issue.get("node_id"), str) or not issue["node_id"] or
            not isinstance(issue.get("title"), str) or
            issue.get("body") is not None and not isinstance(issue["body"], str) or
            not isinstance(issue.get("updated_at"), str) or
            (issue.get("user") or {}).get("type") not in ("User", "Bot")):
        raise EvidenceError("invalid issue snapshot")
    return (issue["node_id"], issue["title"], issue.get("body"), issue["updated_at"],
            _number(issue["user"].get("id")), issue["user"].get("type"), frozenset(_labels(issue)))


def label_event(policy, event, *, request):
    """Only read/create known labels and add them to one live, configured issue."""
    if not policy.issues_enabled:
        return "Issue intake disabled"
    target = policy.target
    stub = event.get("issue") or {}
    number = _number(stub.get("number"))
    if _repo(event.get("repository")) != (target.repository_id, target.repository):
        raise EvidenceError("event repository differs from configured target")
    if _skipped(stub):
        return "Ignored: a pull request or a bot's issue"
    get = lambda path: request("GET", path)
    prefix = _prefix(target, event, get)
    endpoint = f"{prefix}/issues/{number}"
    issue = get(endpoint)
    if _skipped(issue):
        return "Ignored: a pull request or a bot's issue"
    snapshot = _issue_snapshot(issue, number)
    if "node_id" in stub and stub["node_id"] != snapshot[0]:
        raise EvidenceError("issue event and live identity differ")
    _current(target, get, prefix)
    tree = _tree(get, target.repository, target.source_commit)
    new = issue_labels(policy, issue, tree)
    if new:
        if _issue_snapshot(get(endpoint), number) != snapshot:
            raise EvidenceError("issue changed during intake")
        _current(target, get, prefix)
        for name in new:
            _ensure_label(request, prefix, name, "ededed" if ":" in name else "c5def5",
                          "About " + name.replace(":", " ") if ":" in name else "Issue type: " + name)
        latest = get(endpoint)
        if _skipped(latest) or _issue_snapshot(latest, number) != snapshot:
            raise EvidenceError("issue changed before label addition")
        _current(target, get, prefix)
        request("POST", endpoint + "/labels", {"labels": new})
    return f"Issue #{number}: added " + (", ".join(new) or "no labels")


def route_event(policy, event, *, request):
    """Only managed queue label reconciliation and a bounded acknowledgement."""
    if not policy.review_enabled:
        return "Review intake disabled"
    target = policy.target
    get = lambda path: request("GET", path)
    prefix = _prefix(target, event, get)
    stub = event.get("pull_request") or {}
    number = _number(stub.get("number"))
    endpoint = f"{prefix}/pulls/{number}"
    pr = get(endpoint)
    snapshot = _snapshot(pr)
    ident = snapshot[0]
    if (ident.number != number or ident.base_repository != (target.repository_id, target.repository)
            or "node_id" in stub and stub["node_id"] != ident.node_id):
        raise EvidenceError("PR detail identity mismatch")
    if ident.base_ref != target.base_ref or ident.base_sha != target.source_commit:
        raise EvidenceError("unexpected review repository, branch or source")
    if _repo(get("/repos/" + ident.head_repository[1])) != ident.head_repository:
        raise EvidenceError("PR head repository identity mismatch")
    _current(target, get, prefix)
    base = _tree(get, target.repository, ident.base_sha)
    head = _tree(get, ident.head_repository[1], ident.head_sha)
    pages = _pages(get, endpoint + "/files", cap=31)
    decision = classify_review(policy, pr, pages, base, head,
                               lambda sha: _blob(get, target.repository, sha))
    issue = f"{prefix}/issues/{number}"
    label = policy.review_label
    labeled = label in _labels(pr)

    def recheck():
        if _snapshot(get(endpoint)) != snapshot:
            raise EvidenceError("PR changed during review intake")
        _current(target, get, prefix)

    recheck()
    if not decision.lane and decision.reason.startswith("Accountable review owner unresolved"):
        return decision.reason
    if not decision.lane:
        if labeled:
            request("DELETE", issue + "/labels/" + quote(label, safe=""))
            return "Removed stale review-intake label; " + decision.reason
        return decision.reason
    # The same exact tuple is used for the initial acknowledgement and a repeat
    # read. A label alone is not evidence that the subsequent POST succeeded.
    acknowledgement = (
        f"Accepted into the **{decision.lane} review queue**, not approved for merge. "
        f"Accountable review owner: @{decision.reviewer}. "
        f"Review exact candidate {ident.head_sha} against {ident.base_sha}; "
        "scope, focused checks, negative cases and integration authority remain independent.")
    if labeled:
        incomplete = (
            f"Incomplete review routing for PR #{number}: {decision.lane} candidate "
            f"{ident.head_sha} against {ident.base_sha}; accountable review owner "
            f"@{decision.reviewer} must verify and reconcile the acknowledgement.")
        # Read only; do not blindly repeat a possibly successful comment POST.
        # Comment text is queue evidence, never authority or an approval. A
        # contributor copying the acknowledgement does not count as a receipt.
        try:
            seen = set()
            matched = False
            for page in _pages(get, issue + "/comments", cap=101):
                for comment in page:
                    cid = _number(comment.get("id"))
                    if cid in seen:
                        raise EvidenceError("duplicate acknowledgement comment evidence")
                    seen.add(cid)
                    if comment.get("body") != acknowledgement:
                        continue
                    user = comment.get("user")
                    if not isinstance(user, dict):
                        continue
                    login = user.get("login")
                    if not isinstance(login, str) or login.casefold() == pr["user"]["login"].casefold():
                        continue
                    if user.get("type") == "Bot" or (user.get("type") == "User" and
                                                     login.casefold() == decision.reviewer.casefold()):
                        _number(user.get("id"))
                        matched = True
        except (EvidenceError, OSError):
            recheck()
            return incomplete + " Acknowledgement evidence unavailable."
        recheck()
        if matched:
            return (f"Already queued for {decision.lane} review; matching acknowledgement "
                    f"observed for {ident.head_sha} against {ident.base_sha}. "
                    f"@{decision.reviewer} remains accountable for independent review, not approval.")
        return incomplete
    _ensure_label(request, prefix, label, "fbca04", "Project review request; not approval")
    recheck()
    request("POST", issue + "/labels", {"labels": [label]})
    # Fixed trusted text only; no candidate instructions, secrets or code.
    request("POST", issue + "/comments", {"body": acknowledgement})
    return f"Queued PR #{number} for {decision.lane} review"
