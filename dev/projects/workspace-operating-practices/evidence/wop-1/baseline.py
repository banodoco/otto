"""Build and verify the WOP-1 manifest and prior-resource record.

  baseline.py capture GUIDANCE_JSON   rewrite manifest.csv, resources.csv and projects.csv
  baseline.py verify                  prove both against Git, without Otto

GUIDANCE_JSON is `otto --root dev guidance list --json` from the source engine on
a disposable copy whose [organisation] digest names that engine's catalogue.
"""
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tomllib

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[4]
PRIOR = {"main": "8f679e0d7f1b", "otto-dev-pin": "fb38a210786d", "astrid-dev-pin": "05ebd45eb2e8",
         "hub-witness": "156893cab11f"}
LOCAL = "workspace:otto-dev:"
FIELDS = ["workspace", "state", "qualified_id", "kind", "otto_type", "type_provider", "content_sha256",
          "current_path", "home", "destination", "new_id", "logical_parent", "parent_after", "role_owner", "audience", "skill_name",
          "alias", "covered_by", "callers_live", "callers_record", "action", "reason", "revert"]
ANCHORS = {"digest": "workstream", "ingest": "workstream", "action": "workstream", "review": "workstream",
           "improve": "workstream", "shared": "reference", "roles": "reference"}
# A local procedure and an inherited one would land on one logical path.
HELD = {LOCAL + "roles/manager/review": "review/review is the inherited independent Review",
        LOCAL + "roles/manager/live-loop": "action/live-loop is the inherited Live loop"}


def git(*args, text=True):
    return subprocess.run(["git", *args], cwd=REPO, check=True, capture_output=True, text=text).stdout


def tracked(*paths, rev="HEAD"):
    return git("ls-tree", "-r", "--name-only", rev, "--", *paths).splitlines()


def blob_sha(rev, path):
    done = subprocess.run(["git", "show", f"{rev}:{path}"], cwd=REPO, capture_output=True)
    return hashlib.sha256(done.stdout).hexdigest() if done.returncode == 0 else ""


def write(name, fields, rows):
    with (HERE / name).open("w", encoding="utf-8", newline="") as stream:
        out = csv.DictWriter(stream, fields, lineterminator="\n")
        out.writeheader()
        out.writerows(rows)


def read(path):
    with Path(path).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def callers(rows):
    """Count files that name each document by link target, path or qualified ID."""
    texts = {}
    for path in git("ls-files").splitlines():
        if path.startswith("dev/projects/workspace-operating-practices/"):
            continue
        try:
            texts[path] = (REPO / path).read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
    links = {}
    for path, text in texts.items():
        found = set(re.findall(r"(?:otto|workspace:otto-dev|pack:[a-z-]+):[A-Za-z0-9/_.-]+", text))
        found = {item.rstrip(".").removesuffix(".md") for item in found}
        base = PurePosixPath(path).parent
        for target in re.findall(r"\]\(([^)#\s]+\.md)", text):
            if ":" in target:
                continue
            parts = []
            for part in (base / target).parts:
                parts.pop() if part == ".." and parts else parts.append(part)
            found.add("/".join(parts))
        found |= set(re.findall(r"(?:guidance|dev/agent|agent)/[A-Za-z0-9/_-]+\.md", text))
        links[path] = found
    result = {}
    for row in rows:
        repo_path = row["current_path"]
        names = {row["qualified_id"], repo_path, repo_path.removeprefix("dev/")}
        hits = [path for path, found in links.items() if path != repo_path and names & found]
        record = [path for path in hits if path.startswith(("dev/projects/", "dev/releases/", "dev/proposals/"))]
        result[row["qualified_id"]] = (len(hits) - len(record), len(record))
    return result


def capture(source):
    documents = json.loads(Path(source).read_text(encoding="utf-8"))
    by_id = {doc["id"]: doc for doc in documents}
    before = {}
    for row in read(HERE.parent / "inventory.csv"):
        before.setdefault(row["workspace"], {})[row["qualified_id"]] = row
    areas = {key: row["proposed_area"] for key, row in before["otto-dev"].items()}
    cases = {}
    for path in tracked("dev/agent-tests/cases"):
        text = (REPO / path).read_text(encoding="utf-8")
        covers = re.search(r"covers:\n((?:[ \t]+-[^\n]*\n?)+)", text)
        for item in re.findall(r"-\s*(\S+)", covers.group(1)) if covers else ():
            key = item.split("#")[0]
            key = LOCAL + key.removeprefix("agent/").removesuffix(".md") if key.startswith("agent/") else key
            cases.setdefault(key, []).append(PurePosixPath(path).stem)

    def live(key):
        doc = by_id[key]
        return doc["replaced_by"] or key

    def home(key):
        doc = by_id[key]
        if doc["kind"] == "role":
            return "roles"
        if doc["kind"] == "reference":
            # Supporting pages stay beside the procedure whose folder holds them.
            folder = re.sub(r"(/tools)?/[^/]+$", "", key)
            return home(folder) if folder in by_id and by_id[folder]["kind"] == "workstream" else "support"
        if doc["parent_id"]:
            return home(live(doc["parent_id"]))
        return areas.get(live(key), "")

    def logical(key):
        doc = by_id[key]
        stem = key.rsplit("/", 1)[-1]
        if doc["kind"] == "role":
            return "roles/" + stem
        parent = doc["parent_id"] and live(doc["parent_id"])
        return (logical(parent) if parent else home(key)) + "/" + stem

    def moved(key):
        return by_id[key]["kind"] == "workstream" and key.startswith(LOCAL) and key not in HELD

    def new_id(key):
        return LOCAL + logical(key) if moved(key) else key

    def parent_after(key):
        """The effective parent, or the activity anchor a parentless procedure gains."""
        doc = by_id[key]
        if doc["parent_id"]:
            return new_id(live(doc["parent_id"]))
        return LOCAL + home(key) if ANCHORS.get(home(key)) == "workstream" else ""

    rows = []
    for key, doc in sorted(by_id.items()):
        local = key.startswith(LOCAL)
        prefix = "dev/" if local else "dev/.otto/packs/" if key.startswith("pack:") else ""
        path = prefix + doc["path"]
        effective = doc["active"] and doc["effective"]
        new = key not in before["otto-dev"] and effective
        action, destination, alias = "retain", path, ""
        reason = "supporting page or entry keeps its path"
        if not effective:
            action, reason = "retain", "original stays readable; " + doc["replaced_by"] + " is effective"
        elif doc["kind"] == "role":
            reason = "charter already sits in roles/"
        elif doc["kind"] == "workstream" and not local:
            action, destination = "place", logical(key) + " (logical)"
            reason = "publisher file stays put; the host lists it by placement"
        elif doc["kind"] == "workstream" and key in HELD:
            reason = "keep under its role: " + HELD[key]
        elif doc["kind"] == "workstream":
            action, destination, alias = "move", "dev/agent/" + logical(key) + ".md", key
            reason = "local procedure moves under its activity after typed adoption"
        rows.append({
            "workspace": "otto-dev", "qualified_id": key, "kind": doc["kind"], "otto_type": doc["kind"],
            "state": "replaced" if not effective else "effective-since-pin" if new else "effective",
            "type_provider": "core", "content_sha256": doc["content_sha256"], "current_path": path,
            "home": home(key), "destination": destination, "logical_parent": doc["parent_id"] or "",
            "new_id": new_id(key) if effective else key,
            "parent_after": parent_after(key) if effective and doc["kind"] == "workstream" and key not in HELD else "",
            "role_owner": doc["owner"] or "", "audience": " ".join(doc["applies_to"]),
            "skill_name": (doc["skill_name"] or "") if effective else "", "alias": alias,
            "covered_by": " ".join(sorted(cases.get(key, ()))), "action": action, "reason": reason,
            "revert": "git revert restores path, ID and callers" if action == "move"
                      else "drop the placement entry" if action == "place" else "none needed"})
    for name, kind in ANCHORS.items():
        rows.append({"workspace": "otto-dev", "state": "new", "qualified_id": LOCAL + name, "kind": kind,
                     "otto_type": kind, "type_provider": "core", "home": name,
                     "destination": f"dev/agent/{name}.md", "action": "add",
                     "reason": "authored introduction; no published skill, so no existing name is claimed",
                     "revert": "delete the page; children keep their IDs"})
    counts = callers([row for row in rows if row.get("current_path")])
    for row in rows:
        if row["qualified_id"] in counts:
            row["callers_live"], row["callers_record"] = counts[row["qualified_id"]]
    # Files that travel with guidance but are not guidance documents.
    known = {row.get("current_path") for row in rows}
    roots = ("guidance", "templates", "otto/starter", "packs", "dev/overlays", "dev/bindings", "dev/.otto",
             "dev/agent-tests", "dev/agent", "dev/projects/templates", "dev/gaps/templates")
    for path in tracked(*roots):
        if path not in known:
            unselected = path.startswith("packs/")
            rows.append({"workspace": "otto-dev", "state": "unselected-source" if unselected else "file",
                         "qualified_id": "file:" + path, "kind": "file", "content_sha256": blob_sha("HEAD", path),
                         "current_path": path, "destination": path, "action": "retain",
                         "reason": "publisher source outside this selection" if unselected
                         else "asset, overlay, case, starter or tool keeps its path and mode",
                         "revert": "none needed"})
    for key, old in sorted(before["astrid-dev"].items()):
        rows.append({"workspace": "astrid-dev", "state": "pending-receiver", "qualified_id": key,
                     "kind": old["kind"], "otto_type": old["kind"], "type_provider": "core",
                     "current_path": old["source_path"], "home": old["proposed_area"],
                     "logical_parent": old["current_parent"], "role_owner": old["current_owner"],
                     "audience": old["current_audience"], "skill_name": old["skill_name"], "action": "receiver",
                     "reason": "recorded at 7ab24193; WOP-5 refreshes and decides", "revert": "receiver"})
        if old["replaces"]:
            rows.append({"workspace": "astrid-dev", "state": "pending-receiver", "qualified_id": old["replaces"],
                         "kind": old["kind"], "action": "receiver",
                         "reason": "original masked by " + key, "revert": "receiver"})
    write("manifest.csv", FIELDS, rows)

    # The bytes behind every shipped template that a later edit could disturb.
    from otto import templates
    bundles = {name: templates.organisation_bundle(name) for name in ("software", "hub", "projects", "marketing")}
    resources = []
    for path in sorted(set().union(*(bundle.resources for bundle in bundles.values()))):
        repo_path = "otto/" + path if path.startswith("starter/") else path
        row = {"path": repo_path, "templates": " ".join(n for n, b in bundles.items() if path in b.resources)}
        row.update({name: blob_sha(rev, repo_path) for name, rev in PRIOR.items()})
        if row["main"] != bundles[row["templates"].split()[0]].resources[path]:
            raise SystemExit(f"installed bytes differ from HEAD: {repo_path}")
        resources.append(row)
    write("resources.csv", ["path", "templates", *PRIOR], resources)


    write("projects.csv", PROJECT_FIELDS, projects())


PROJECT_FIELDS = ["project", "status", "template", "missing", "headings_short_of_starter", "extra_files",
                  "nested", "disposition"]


def projects():
    """Every Otto Dev project at the base, by identity, with its shape and disposition."""
    base = PRIOR["main"]
    files = {}
    for path in tracked("dev/projects", rev=base):
        parts = path.split("/")
        if len(parts) > 3:
            files.setdefault(parts[2], []).append("/".join(parts[3:]))
    heads = lambda text: re.findall(r"(?m)^## (.+?)\s*$", re.sub(r"(?ms)^```.*?^```", "", text))
    starter = {name: heads(git("show", f"{base}:templates/project/{name}")) for name in ("plan.md", "inputs.md")}
    rows = []
    for name, paths in sorted(files.items()):
        if "plan.md" not in paths:
            continue
        plan = git("show", f"{base}:dev/projects/{name}/plan.md")
        header = plan.split("\n## ", 1)[0]
        field = lambda key: (re.search(rf"(?m)^\*\*{key}:\*\*\s*(\S+)", header) or [None, ""])[1]
        lacking = [f"{doc[:-3]}: {title}" for doc in starter if doc in paths for title in starter[doc]
                   if title not in heads(git("show", f"{base}:dev/projects/{name}/{doc}"))]
        extra = [path for path in paths if path not in ("plan.md", "inputs.md", "tasks.md")]
        status, template = field("Status"), field("Template")
        rows.append({
            "project": name, "status": status, "template": template or "implicit",
            "missing": " ".join(doc for doc in ("inputs.md", "tasks.md") if doc not in paths),
            "headings_short_of_starter": "; ".join(lacking), "extra_files": len(extra),
            "nested": sum("/" in path for path in extra),
            "disposition": "preserve bytes; legacy reader" if status in ("done", "cancelled") else
            "exception: needs an owner decision before common.toml applies" if lacking else
            "compatible as written"})
    return rows


def verify():
    errors = []
    manifest = read(HERE / "manifest.csv")
    otto = [row for row in manifest if row["workspace"] == "otto-dev"]
    keys = Counter((row["workspace"], row["qualified_id"]) for row in manifest)
    errors += [f"listed {count} times: {key}" for key, count in keys.items() if count != 1]
    recorded = {row["current_path"] for row in otto if row["current_path"]}
    base = PRIOR["main"]
    for path in tracked("guidance", "templates", "packs", "otto/starter", "dev/agent", "dev/overlays",
                        "dev/bindings", "dev/.otto", "dev/agent-tests", rev=base):
        if path not in recorded:
            errors.append(f"unaccounted file: {path}")
    for row in otto:
        if row["current_path"] and blob_sha(base, row["current_path"]) != row["content_sha256"]:
            errors.append(f"content differs from the base: {row['current_path']}")
    targets = Counter(row["destination"].removesuffix(" (logical)").removeprefix("dev/agent/").removesuffix(".md")
                      for row in otto if row["action"] in ("place", "move", "add"))
    errors += [f"two documents share {path}" for path, count in targets.items() if count > 1]
    after = {row["new_id"] for row in otto if row["new_id"]} | {LOCAL + name for name in ANCHORS}
    errors += [f"{row['qualified_id']}: parent {row['parent_after']} does not exist"
               for row in otto if row["parent_after"] and row["parent_after"] not in after]
    skills = Counter(row["skill_name"] for row in otto if row["skill_name"])
    errors += [f"duplicate skill {name}" for name, count in skills.items() if count > 1]
    old = {row["qualified_id"]: row for row in read(HERE.parent / "inventory.csv") if row["workspace"] == "otto-dev"}
    now = {row["qualified_id"]: row for row in otto}
    for key, row in old.items():
        if key not in now:
            errors.append(f"baseline entry dropped: {key}")
            continue
        for left, right in (("kind", "kind"), ("current_parent", "logical_parent"), ("current_owner", "role_owner"),
                            ("current_audience", "audience"), ("skill_name", "skill_name")):
            if row[left] != now[key][right]:
                errors.append(f"{key}: {left} was {row[left]!r}, now {now[key][right]!r}")
    listed = {row["qualified_id"] for row in manifest if row["workspace"] == "astrid-dev"}
    errors += [f"Astrid Dev entry dropped: {row['qualified_id']}" for row in read(HERE.parent / "inventory.csv")
               if row["workspace"] == "astrid-dev" and row["qualified_id"] not in listed]
    for row in read(HERE / "resources.csv"):
        for name, rev in PRIOR.items():
            if blob_sha(rev, row["path"]) != row[name]:
                errors.append(f"prior bytes not recoverable: {rev}:{row['path']}")
    if [{key: str(value) for key, value in row.items()} for row in projects()] != read(HERE / "projects.csv"):
        errors.append("projects.csv differs from the base")
    cases = tomllib.loads((HERE / "cases.toml").read_text(encoding="utf-8"))["case"]
    ids = Counter(case["id"] for case in cases)
    errors += [f"duplicate case {name}" for name, count in ids.items() if count > 1]
    tasks = (HERE.parents[1] / "tasks.md").read_text(encoding="utf-8")
    for case in cases:
        if not {"id", "family", "given", "expect", "result", "owner"} <= case.keys():
            errors.append(f"incomplete case: {case.get('id')}")
        elif case["result"] not in ("accept", "refuse", "advise"):
            errors.append(f"{case['id']}: unknown result {case['result']!r}")
        elif case["result"] == "refuse" and "code" not in case:
            errors.append(f"{case['id']}: a refusal needs its code")
        errors += [f"{case['id']}: unknown owner {task}" for task in case.get("owner", "").split()
                   if f"| {task} " not in tasks]
    checks = read(HERE / "checks.csv")
    errors += [f"check without a disposition: {row['id']}" for row in checks
               if not (row["owner"] and row["defect"] and row["home"] and row["disposition"])]
    print("manifest", dict(Counter((row["workspace"] + "/" + row["state"]) for row in manifest)))
    print("actions", dict(Counter(row["action"] for row in otto)))
    print("resources", len(read(HERE / "resources.csv")), "cases", dict(Counter(c["result"] for c in cases)),
          "checks", len(checks))
    print("\n".join(errors) or "ok")
    return bool(errors)


if __name__ == "__main__":
    if sys.argv[1:] == ["verify"]:
        sys.exit(verify())
    if len(sys.argv) == 3 and sys.argv[1] == "capture":
        sys.exit(capture(sys.argv[2]))
    sys.exit(__doc__)
