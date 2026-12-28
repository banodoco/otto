"""Select and run project checks using only committed inputs.

The plan command deliberately uses only the standard library. CI extracts this
file from trusted Git history and runs it with python -I before loading any
candidate code. Tests and other workspace checks run in separate jobs.
"""
import argparse
from contextlib import chdir
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tempfile
import tomllib
import unittest


POLICY = ".github/project-ci.toml"
PACK = ("plan.md", "inputs.md", "tasks.md")
PROJECT = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
INVALID = (OSError, subprocess.CalledProcessError, ValueError, KeyError, TypeError, AttributeError)


def _git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], stderr=subprocess.PIPE)


def _resolve(ref, kind="commit"):
    return _git("rev-parse", "--verify", "--end-of-options", ref + "^{" + kind + "}").decode().strip()


def _relative(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_./-]+", value):
        raise ValueError("unsupported path")
    if any(part in ("", ".", "..") for part in value.split("/")):
        raise ValueError("ambiguous path")
    return value


def _config(base, path):
    return tomllib.loads(_git("show", f"{base}:{path}").decode())


def _project_root(base, workspace):
    prefix = "" if workspace == "." else _relative(workspace) + "/"
    config = _config(base, prefix + "otto.toml")
    # Mirror the two declaration forms without loading candidate adapters.
    # Compact kinds default a folder to a pack with a parent-derived ID.
    if "kinds" in config:
        kind = config["kinds"]["project"]
        if ("record_kinds" in config or "ids" in config or "files" in kind
                or kind.get("pack", True) is not True):
            raise ValueError("unsupported compact project layout")
        folder, identity = kind["folder"], kind.get("id", {})
    else:
        kind, = [k for k in config["record_kinds"] if k["name"] == "project"]
        if kind.get("pack") is not True or kind["files"] != ["*/plan.md"]:
            raise ValueError("unsupported project layout")
        folder, identity = config["paths"][kind["root"]], config.get("ids", {}).get("project", {})
    reader = kind.get("reader", "headers")
    source = "adapter" if reader == "adapter" else "parent"
    if (reader not in ("headers", "frontmatter", "adapter")
            or identity.get("source", source) != source or "pattern" in identity):
        raise ValueError("unsupported project identity")
    # Never use a workspace-supplied regex to authorize omissions.
    patterns = {"slug": PROJECT, "NN-slug": re.compile(r"[0-9]{2,}-[a-z0-9]+(?:-[a-z0-9]+)*")}
    return prefix + _relative(folder), patterns[identity.get("policy", "slug")]


def _require_packs(base, root, pattern, projects):
    entries = _git("ls-tree", "-r", "-z", base, "--", root).decode().split("\0")
    regular = {row.split("\t", 1)[1] for row in entries if row.startswith("100644 blob ")}
    for name in projects:
        if not pattern.fullmatch(name) or not all(f"{root}/{name}/{leaf}" in regular for leaf in PACK):
            raise ValueError(f"{POLICY}: unknown or incomplete project {name}")


def classify(base, candidate, workspace=".", *, required_projects=()):
    """Return (scope, sorted folder names). Any uncertainty takes full CI."""
    full = ("full", ())
    try:
        base, candidate = _resolve(base), _resolve(candidate)
        root, pattern = _project_root(base, workspace)
        raw = _git("diff", "--raw", "-z", "--no-renames", "--no-ext-diff",
                   "--no-textconv", "--ignore-submodules=none", base, candidate, "--")
        fields = raw.decode().split("\0")
        if fields.pop() or not fields or len(fields) % 2:
            return full
        projects = set()
        scope = "tasks"
        for meta, path in zip(fields[::2], fields[1::2]):
            # Only ordinary content edits. Moves appear as delete + add.
            if not meta.startswith(":100644 100644 ") or meta.split()[-1] != "M":
                return full
            file = PurePosixPath(path)
            project = file.parent.name
            if (str(file.parent.parent) != root
                    or not pattern.fullmatch(project)
                    or file.name not in PACK):
                return full
            projects.add(project)
            if file.name != "tasks.md":
                scope = "project"
        # A matching file name alone does not establish a project. With only
        # 100644 modifications above, this also proves the candidate shape.
        _require_packs(base, root, pattern, projects.union(required_projects))
        return scope, tuple(sorted(projects))
    except INVALID:
        return full


@dataclass(frozen=True)
class Plan:
    scope: str = "full"
    projects: tuple[str, ...] = ()
    test_dir: str = ""
    tests: tuple[str, ...] = ()

    def includes(self, test_id):
        return self.scope == "full" or any(
            test_id == name or test_id.startswith(name + ".") for name in self.tests)


def _policy(base):
    policy = _config(base, POLICY)
    if (set(policy) - {"by_project"} != {"version", "workspace", "test_dir", "tasks", "project"}
            or type(policy["version"]) is not int or policy["version"] != 1):
        raise ValueError(f"{POLICY}: expected a version 1 policy")
    directory = _relative(policy["test_dir"])
    if not _git("ls-tree", "-d", base, "--", directory).startswith(b"040000 tree "):
        raise ValueError(f"{POLICY}: invalid test directory {directory}")
    rules = policy.get("by_project", [])
    if not isinstance(rules, list):
        raise ValueError(f"{POLICY}: expected a list of project rules")
    for rule in rules:
        if not isinstance(rule, dict) or set(rule) != {"projects", "tests"}:
            raise ValueError(f"{POLICY}: expected projects and tests")
        folders = rule["projects"]
        if (not isinstance(folders, list) or not folders or len(set(folders)) != len(folders)
                or not all(PROJECT.fullmatch(folder) for folder in folders)):
            raise ValueError(f"{POLICY}: expected distinct project folders")
    for group in (policy["tasks"], policy["project"], *(rule["tests"] for rule in rules)):
        if (not isinstance(group, list) or not group or len(set(group)) != len(group)
                or any(not re.fullmatch(r"(?:[a-zA-Z_]\w*\.)*test_\w+(?:\.\w+)*", name, re.ASCII)
                       for name in group)):
            raise ValueError(f"{POLICY}: expected distinct unittest names in each group")
    if set(policy["tasks"]) & set(policy["project"]):
        raise ValueError(f"{POLICY}: project tests must add to the task tests")
    # A fixture may read several packs. A pack may feed several fixtures.
    by_project = {}
    for rule in rules:
        for folder in rule["projects"]:
            by_project.setdefault(folder, []).extend(rule["tests"])
    policy["by_project"] = by_project
    return policy


def check_inventory(test_ids, revision="HEAD"):
    """Catch obsolete selectors while the entire suite is already discovered."""
    test_ids = set(test_ids)
    base = _resolve(revision)
    policy = _policy(base)
    root, pattern = _project_root(base, policy["workspace"])
    _require_packs(base, root, pattern, policy["by_project"])
    groups = (policy["tasks"], policy["project"], *policy["by_project"].values())
    names = {name for group in groups for name in group}
    for name in sorted(names):
        if not any(item == name or item.startswith(name + ".") for item in test_ids):
            raise ValueError(f"{POLICY}: no discovered tests for {name}")
        if any(name.startswith(other + ".") for other in names):
            raise ValueError(f"{POLICY}: overlapping selectors for {name}")


def plan(base, candidate):
    """Use a reviewed, versioned repository policy. Broader edits add tests."""
    try:
        base = _resolve(base)
        policy = _policy(base)
        scope, projects = classify(base, candidate, policy["workspace"],
                                   required_projects=policy["by_project"])
        if scope == "full":
            return Plan()
        tests = list(policy["tasks"])
        if scope == "project":
            tests.extend(policy["project"])
        for project in projects:
            tests.extend(policy["by_project"].get(project, ()))
        return Plan(scope, projects, policy["test_dir"], tuple(dict.fromkeys(tests)))
    except INVALID:
        return Plan()


def _cases(suite):
    for case in suite:
        if isinstance(case, unittest.TestSuite):
            yield from _cases(case)
        else:
            yield case


def run_tests(selection):
    """Refuse empty, overlapping, missing, failed or skipped selections."""
    if selection.scope == "full" or not selection.projects:
        raise ValueError("project checks cannot substitute for full CI on this change")
    from unittest.mock import patch
    with patch.object(sys, "path", [str(Path(selection.test_dir).resolve()), *sys.path]), \
            patch.dict(os.environ, OTTO_CI_PROJECTS=" ".join(selection.projects)):
        return _run_selected(selection)


def _run_selected(selection):
    loader = unittest.TestLoader()
    tests = []
    for name in selection.tests:
        group = list(_cases(loader.loadTestsFromName(name)))
        if loader.errors or not group or any(
                case.id() != name and not case.id().startswith(name + ".") for case in group):
            raise ValueError(f"invalid or empty project test selection {name}: {loader.errors}")
        tests.extend(group)
    expected = [case.id() for case in tests]
    if len(set(expected)) != len(expected):
        raise ValueError("overlapping project test selections")

    passed = []

    class Result(unittest.TextTestResult):
        def addSuccess(self, test):
            passed.append(test.id())
            super().addSuccess(test)

    result = unittest.TextTestRunner(verbosity=2, resultclass=Result).run(unittest.TestSuite(tests))
    if not result.wasSuccessful() or not expected or passed != expected:
        raise ValueError("focused checks did not pass every selected test")
    return passed


def record_failures(result, path):
    """Keep the real failing parent IDs, including failures in subtests."""
    failed = [test for test, _ in result.errors + result.failures] + result.unexpectedSuccesses
    ids = sorted({getattr(test, "test_case", test).id() for test in failed})
    Path(path).write_text(json.dumps(ids), encoding="utf-8")


def missed_tests(selection, base, tree, receipt, failures):
    """A synthetic PR merge and a squash can have different commit IDs."""
    expected = dict(version=1, base=base, tree=tree, **asdict(selection))
    expected = json.loads(json.dumps(expected))  # tuples are arrays on disk
    if not isinstance(receipt, dict) or any(receipt.get(k) != v for k, v in expected.items()):
        raise ValueError("focused receipt does not match the main tree, base and policy")
    passed = receipt.get("passed")
    if (not isinstance(passed, list) or not passed or len(set(passed)) != len(passed)
            or not all(isinstance(item, str) and selection.includes(item) for item in passed)
            or not all(any(item == name or item.startswith(name + ".") for item in passed)
                       for name in selection.tests)):
        raise ValueError("focused receipt has missing or invalid test IDs")
    return sorted(set(failures) - set(passed))


def _download_receipt(name, directory):
    # Without a run ID, gh run download --name enumerates the repository's
    # entire artifact history. Ask GitHub to filter by the exact tree and lane.
    result = json.loads(subprocess.check_output([
        "gh", "api", "--method", "GET", "repos/{owner}/{repo}/actions/artifacts",
        "-f", f"name={name}", "-f", "per_page=10",
    ]))
    for entry in result["artifacts"]:
        if entry.get("name") != name or entry.get("expired") is not False:
            continue
        run_id = (entry.get("workflow_run") or {}).get("id")
        if type(run_id) is int and run_id > 0:
            subprocess.run(["gh", "run", "download", str(run_id), "--name", name,
                            "--dir", directory], check=True)
            return
    raise ValueError(f"No active focused receipt found for {name}")


def _audit(args):
    base, tree = _resolve("HEAD^1"), _resolve("HEAD", "tree")
    selection = plan(base, "HEAD")
    if selection.scope == "full":
        print("No project-only comparison applies to this change.")
        return 0
    failures = json.loads(args.failures.read_text(encoding="utf-8"))
    if not isinstance(failures, list) or not failures or not all(isinstance(i, str) for i in failures):
        raise ValueError("full control did not record its failing IDs")
    with tempfile.TemporaryDirectory() as scratch:
        path = args.receipt
        if args.github:
            # Only on a red push to main. The PR receipt is data, never code.
            name = f"project-ci-{tree}-{args.github}"
            _download_receipt(name, scratch)
            path = Path(scratch, "project-ci.json")
        missed = missed_tests(selection, base, tree, json.loads(path.read_text(encoding="utf-8")), failures)
    for test in missed:
        print(f"::error title=Project CI omission::{test} failed on main and was absent from the PR. "
              "Set OTTO_PROJECT_CI=full while investigating.")
    if not missed:
        print("All failing IDs also ran on the focused PR.")
    return int(bool(missed))


def add_arguments(parser):
    commands = parser.add_subparsers(dest="ci_action", required=True)
    preview = commands.add_parser("plan", help="classify a committed repository diff")
    preview.add_argument("base", nargs="?", default="HEAD^1")
    preview.add_argument("candidate", nargs="?", default="HEAD")
    preview.add_argument("--github", action="store_true", help="verify the PR merge and emit job outputs")
    execute = commands.add_parser("run", help="verify and execute the focused unittest plan at HEAD")
    execute.add_argument("--base", default="HEAD^1")
    execute.add_argument("--scope", choices=("tasks", "project"))
    execute.add_argument("--projects", help="expected space-separated project folders")
    execute.add_argument("--tree", help="expected candidate tree")
    execute.add_argument("--receipt", type=Path)
    audit = commands.add_parser("audit", help="compare a failing full shard with the focused PR receipt")
    audit.add_argument("failures", type=Path)
    source = audit.add_mutually_exclusive_group(required=True)
    source.add_argument("--receipt", type=Path)
    source.add_argument("--github", metavar="LANE", help="download the matching PR artifact")


def run(root, args):
    with chdir(root):
        if args.ci_action == "audit":
            return _audit(args)
        if args.ci_action == "plan":
            if not args.github:
                print(json.dumps(asdict(plan(args.base, args.candidate)), sort_keys=True))
                return 0
            # A PR event's base.sha can be stale. Use the actual merge parents.
            head = _resolve("HEAD")
            parents = _git("show", "-s", "--format=%P", head).decode().split()
            if (os.getenv("GITHUB_EVENT_NAME") != "pull_request" or head != os.getenv("GITHUB_SHA")
                    or len(parents) != 2 or parents[1] != os.getenv("PR_HEAD_SHA")
                    or head != _resolve(args.candidate) or parents[0] != _resolve(args.base)):
                raise ValueError("checkout does not match the pull request merge")
            selection = plan(parents[0], head)
            print(f"tree={_resolve(head, 'tree')}")
            print(f"scope={selection.scope}")
            print("projects=" + " ".join(selection.projects))
            return 0

        head, base = _resolve("HEAD"), _resolve(args.base)
        tree = _resolve(head, "tree")
        selection = plan(base, head)
        if ((args.tree is not None and args.tree != tree)
                or (args.scope is not None and args.scope != selection.scope)
                or (args.projects is not None and args.projects != " ".join(selection.projects))):
            raise ValueError("focused checkout disagrees with the trusted project plan")
        if _git("diff", "--no-ext-diff", "--name-only", "-z", head, "--"):
            raise ValueError("focused checks require a clean tracked checkout")
        passed = run_tests(selection)
        if head != _resolve("HEAD") or _git("diff", "--no-ext-diff", "--name-only", "-z", head, "--"):
            raise ValueError("checkout changed during project validation")
        receipt = dict(version=1, base=base, commit=head, tree=tree, **asdict(selection), passed=passed)
        if args.receipt:
            args.receipt.write_text(json.dumps(receipt, sort_keys=True) + "\n", encoding="utf-8")
        print(f"{selection.scope}: {len(passed)} tests passed for {' '.join(selection.projects)} at {tree}")
        return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_arguments(parser)
    return run(Path.cwd(), parser.parse_args())


if __name__ == "__main__":
    if __package__:
        from . import exits
        try:
            exits.run(main)
        except INVALID as exc:
            exits.refuse(str(exc), code=exits.FAILURE)
    else:
        # CI extracts this single file and runs it with python -I. There is
        # no trusted package to import. Propagate any failed check or parse.
        if main():
            raise RuntimeError("Project CI verification failed")
