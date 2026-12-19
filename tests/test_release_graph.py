"""Tests for the cross-repo release graph (MR-2).

Exercised against disposable temporary git repositories with deterministic
commit identities; every remote read is a real ``git ls-remote`` or ``git
fetch`` against a local path, so no network is required.
"""
import io
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from otto.cli import main
from otto.release_graph import (
    ENV_EXIT_CODE,
    GRAPH_VERSION,
    ForgedBranchError,
    GraphEnvironmentError,
    InvalidGraphError,
    ancestry_ok,
    capture_graph,
    dumps,
    loads,
    read_graph,
    read_remote_branches,
    read_remote_ref,
    render_resolution,
    resolve_graph,
    validate_branch,
    write_graph,
)

IDENTITY = {
    "GIT_AUTHOR_NAME": "Release Graph Test",
    "GIT_AUTHOR_EMAIL": "graph@example.test",
    "GIT_COMMITTER_NAME": "Release Graph Test",
    "GIT_COMMITTER_EMAIL": "graph@example.test",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_SYSTEM": "/dev/null",
}


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, **IDENTITY}
    return subprocess.run(
        ["git", *args], cwd=repo, text=True, capture_output=True, check=True, env=env
    )


class ReleaseGraphTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def make_repo(self, name: str, content: str = "one\n") -> Path:
        repo = self.root / name
        repo.mkdir()
        _git(repo, "init", "-q", "-b", "main")
        (repo / "file.txt").write_text(content, encoding="utf-8")
        _git(repo, "add", "file.txt")
        _git(repo, "commit", "-q", "-m", "init")
        return repo

    def commit(self, repo: Path, content: str) -> str:
        (repo / "file.txt").write_text(content, encoding="utf-8")
        _git(repo, "add", "file.txt")
        _git(repo, "commit", "-q", "-m", "update")
        return _git(repo, "rev-parse", "HEAD").stdout.strip()

    def head(self, repo: Path, ref: str = "HEAD") -> str:
        return _git(repo, "rev-parse", ref).stdout.strip()

    def doc(self, release: str, repositories: list[dict], carried=()) -> dict:
        return {"version": GRAPH_VERSION, "release": release,
                "repositories": repositories, "carried": list(carried)}

    # -- capture / round-trip -------------------------------------------------

    def test_capture_records_exact_repository_branch_set(self) -> None:
        alpha, beta = self.make_repo("alpha"), self.make_repo("beta")
        graph = capture_graph("organisations", [
            {"name": "beta", "url": str(beta)},
            {"name": "alpha", "url": str(alpha)},
        ])
        self.assertEqual(graph["version"], GRAPH_VERSION)
        self.assertEqual(graph["release"], "organisations")
        self.assertEqual([entry["name"] for entry in graph["repositories"]], ["alpha", "beta"])
        self.assertEqual(graph["repositories"][0],
                         {"name": "alpha", "url": str(alpha), "branch": "main",
                          "base": None, "head": self.head(alpha)})
        self.assertEqual(graph["repositories"][1]["head"], self.head(beta))

    def test_capture_records_named_branch_and_base(self) -> None:
        repo = self.make_repo("app")
        _git(repo, "branch", "release")
        base = self.head(repo)
        self.commit(repo, "two\n")
        graph = capture_graph("r", [{"name": "app", "url": str(repo),
                                     "branch": "release", "base": base}])
        entry = graph["repositories"][0]
        self.assertEqual(entry["branch"], "release")
        self.assertEqual(entry["base"], base)
        self.assertEqual(entry["head"], self.head(repo, "release"))

    def test_dump_is_canonical_and_round_trips(self) -> None:
        repo = self.make_repo("app")
        graph = capture_graph("r", [{"name": "app", "url": str(repo)}])
        text = dumps(graph)
        self.assertEqual(dumps(loads(text)), text)
        self.assertEqual(loads(text), graph)
        self.assertLess(text.index('"repositories"'), text.index('"version"'))

    def test_dump_is_order_independent(self) -> None:
        alpha, beta = self.make_repo("alpha"), self.make_repo("beta")
        first = capture_graph("r", [{"name": "alpha", "url": str(alpha)},
                                    {"name": "beta", "url": str(beta)}])
        second = capture_graph("r", [{"name": "beta", "url": str(beta)},
                                     {"name": "alpha", "url": str(alpha)}])
        self.assertEqual(dumps(first), dumps(second))

    def test_write_read_graph_round_trips(self) -> None:
        repo = self.make_repo("app")
        graph = capture_graph("r", [{"name": "app", "url": str(repo)}])
        target = self.root / "release-graph.json"
        write_graph(target, graph)
        self.assertEqual(read_graph(target), graph)
        self.assertEqual(target.read_text(encoding="utf-8"), dumps(graph))

    def test_read_graph_rejects_non_json(self) -> None:
        target = self.root / "bad.json"
        target.write_text("not json\n", encoding="utf-8")
        with self.assertRaises(InvalidGraphError):
            read_graph(target)

    def test_capture_rejects_duplicate_names(self) -> None:
        repo = self.make_repo("app")
        with self.assertRaises(InvalidGraphError):
            capture_graph("r", [{"name": "app", "url": str(repo)},
                                {"name": "app", "url": str(repo)}])

    def test_capture_rejects_bad_branch_name(self) -> None:
        repo = self.make_repo("app")
        with self.assertRaises(InvalidGraphError):
            capture_graph("r", [{"name": "app", "url": str(repo), "branch": "bad branch"}])

    def test_capture_missing_branch_is_environment_failure(self) -> None:
        repo = self.make_repo("app")
        with self.assertRaises(GraphEnvironmentError) as ctx:
            capture_graph("r", [{"name": "app", "url": str(repo), "branch": "ghost"}])
        self.assertEqual(ctx.exception.exit_code, ENV_EXIT_CODE)

    # -- resolve: exact set ---------------------------------------------------

    def test_resolve_returns_exact_repository_branch_set(self) -> None:
        alpha, beta = self.make_repo("alpha"), self.make_repo("beta")
        graph = capture_graph("r", [{"name": "alpha", "url": str(alpha)},
                                    {"name": "beta", "url": str(beta)}])
        resolution = resolve_graph(graph)
        self.assertTrue(resolution["ok"])
        self.assertEqual([row["name"] for row in resolution["repositories"]], ["alpha", "beta"])
        for row, repo in zip(resolution["repositories"], (alpha, beta)):
            self.assertEqual(row["branch"], "main")
            self.assertEqual(row["remote_head"], self.head(repo))
            self.assertEqual(row["recorded_head"], row["remote_head"])
            self.assertEqual(row["status"], "ok")
        self.assertEqual(resolution["problems"], [])

    def test_resolve_verifies_ancestry_from_the_remote(self) -> None:
        repo = self.make_repo("app")
        base = self.head(repo)
        self.commit(repo, "two\n")
        graph = self.doc("r", [{"name": "app", "url": str(repo), "branch": "main",
                                "base": base, "head": self.head(repo)}])
        resolution = resolve_graph(graph)
        self.assertTrue(resolution["ok"])
        self.assertIs(resolution["repositories"][0]["ancestors_ok"], True)

    # -- resolve: forged local branch ----------------------------------------

    def test_forged_local_branch_is_refused(self) -> None:
        remote = self.make_repo("remote")
        self.commit(remote, "two\n")
        local = self.root / "local"
        _git(self.root, "clone", "-q", str(remote), str(local))
        # Forge the local branch: it no longer points at the remote's commit.
        _git(local, "commit", "-q", "--allow-empty", "-m", "forge")
        forged = self.head(local)
        graph = self.doc("r", [{"name": "app", "url": str(remote), "branch": "main",
                                "head": self.head(remote)}])
        with self.assertRaises(ForgedBranchError) as ctx:
            resolve_graph(graph, local={"app": str(local)})
        message = str(ctx.exception)
        self.assertIn("app", message)
        self.assertIn("main", message)
        self.assertIn(forged, message)
        self.assertIn(self.head(remote), message)

    def test_matching_local_branch_is_accepted(self) -> None:
        remote = self.make_repo("remote")
        local = self.root / "local"
        _git(self.root, "clone", "-q", str(remote), str(local))
        graph = self.doc("r", [{"name": "app", "url": str(remote), "branch": "main",
                                "head": self.head(remote)}])
        resolution = resolve_graph(graph, local={"app": str(local)})
        self.assertTrue(resolution["ok"])

    def test_local_branch_is_not_trusted_for_ancestry(self) -> None:
        # The local copy carries a commit absent from the remote; the remote
        # read must win, so a base known only locally is not an ancestor.
        remote = self.make_repo("remote")
        local = self.root / "local"
        _git(self.root, "clone", "-q", str(remote), str(local))
        local_only = self.commit(local, "local-only\n")
        graph = self.doc("r", [{"name": "app", "url": str(remote), "branch": "main",
                                "base": local_only, "head": self.head(remote)}])
        resolution = resolve_graph(graph)
        self.assertFalse(resolution["ok"])
        self.assertIs(resolution["repositories"][0]["ancestors_ok"], False)

    # -- resolve: drift, missing branch, non-ancestor -------------------------

    def test_recorded_head_disagreement_is_a_problem(self) -> None:
        repo = self.make_repo("app")
        graph = self.doc("r", [{"name": "app", "url": str(repo), "branch": "main",
                                "head": "0" * 40}])
        resolution = resolve_graph(graph)
        self.assertFalse(resolution["ok"])
        self.assertEqual(resolution["repositories"][0]["status"], "drift")
        self.assertEqual(len(resolution["problems"]), 1)
        self.assertIn("disagrees with remote", resolution["problems"][0])

    def test_absent_remote_branch_is_a_problem(self) -> None:
        repo = self.make_repo("app")
        graph = self.doc("r", [{"name": "app", "url": str(repo), "branch": "ghost"}])
        resolution = resolve_graph(graph)
        self.assertFalse(resolution["ok"])
        self.assertEqual(resolution["repositories"][0]["status"], "missing-branch")
        self.assertIsNone(resolution["repositories"][0]["remote_head"])

    def test_non_ancestor_base_is_a_problem(self) -> None:
        repo = self.make_repo("app")
        _git(repo, "branch", "side")
        _git(repo, "checkout", "-q", "side")
        side = self.commit(repo, "side\n")
        _git(repo, "checkout", "-q", "main")
        graph = self.doc("r", [{"name": "app", "url": str(repo), "branch": "main",
                                "base": side, "head": self.head(repo)}])
        resolution = resolve_graph(graph)
        self.assertFalse(resolution["ok"])
        self.assertEqual(resolution["repositories"][0]["status"], "not-ancestor")
        self.assertIn("is not an ancestor", resolution["problems"][0])

    # -- resolve: carried work ------------------------------------------------

    def test_carried_work_is_listed_in_full(self) -> None:
        repo = self.make_repo("app")
        carried = [{"id": "MR-2", "project": "multi-repo-delivery",
                    "reason": "needs MR-1", "state": "unfinished"},
                   {"id": "MR-3", "project": "multi-repo-delivery"}]
        graph = capture_graph("r", [{"name": "app", "url": str(repo)}], carried)
        resolution = resolve_graph(graph)
        self.assertEqual([item["id"] for item in resolution["carried"]], ["MR-2", "MR-3"])
        self.assertEqual(resolution["carried"][1]["state"], "unfinished")
        rendered = render_resolution(resolution)
        for item in carried:
            self.assertIn(item["id"], rendered)
            self.assertIn(item["project"], rendered)
        self.assertIn("needs MR-1", rendered)

    def test_malformed_carried_item_is_an_error(self) -> None:
        repo = self.make_repo("app")
        base = {"name": "app", "url": str(repo), "branch": "main", "head": self.head(repo)}
        for bad in ([{"project": "p"}], [{"id": "MR-2"}], ["not-an-object"]):
            with self.subTest(bad=bad):
                with self.assertRaises(InvalidGraphError):
                    resolve_graph(self.doc("r", [base], bad))

    def test_carried_order_is_preserved(self) -> None:
        repo = self.make_repo("app")
        carried = [{"id": name, "project": "p"} for name in ("c", "a", "b")]
        graph = capture_graph("r", [{"name": "app", "url": str(repo)}], carried)
        self.assertEqual([item["id"] for item in graph["carried"]], ["c", "a", "b"])

    # -- environment exit code ------------------------------------------------

    def test_env_exit_code_is_three(self) -> None:
        self.assertEqual(ENV_EXIT_CODE, 3)

    def test_unreachable_remote_is_environment_failure(self) -> None:
        graph = self.doc("r", [{"name": "app", "url": str(self.root / "missing"),
                                "branch": "main"}])
        with self.assertRaises(GraphEnvironmentError) as ctx:
            resolve_graph(graph)
        self.assertEqual(ctx.exception.exit_code, ENV_EXIT_CODE)

    def test_validate_branch_rejects_bad_names(self) -> None:
        for bad in ("", "a b", "a..b", "a~b", "a^b", "a:b", "a?b", "a*b", "a[b",
                    "/a", "a/", "a.", ".a", "a//b", "@", "@{now}", None, 1):
            with self.subTest(bad=bad):
                with self.assertRaises(InvalidGraphError):
                    validate_branch(bad)
        self.assertEqual(validate_branch("multi-repo-delivery/mr-2"), "multi-repo-delivery/mr-2")

    # -- public reads ---------------------------------------------------------

    def test_read_remote_ref_and_branches(self) -> None:
        repo = self.make_repo("app")
        _git(repo, "branch", "release")
        self.assertEqual(read_remote_ref(str(repo), "main"), self.head(repo))
        self.assertIsNone(read_remote_ref(str(repo), "ghost"))
        self.assertEqual(read_remote_branches(str(repo)),
                         {"main": self.head(repo), "release": self.head(repo, "release")})

    def test_ancestry_ok_reads_objects_from_the_remote(self) -> None:
        repo = self.make_repo("app")
        base = self.head(repo)
        tip = self.commit(repo, "two\n")
        self.assertTrue(ancestry_ok(str(repo), base, tip))
        self.assertFalse(ancestry_ok(str(repo), tip, base))

    # -- CLI ------------------------------------------------------------------

    def invoke(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            try:
                status = main(list(args))
            except SystemExit as exc:
                status = exc.code
        return status, stdout.getvalue(), stderr.getvalue()

    def test_cli_capture_then_resolve_ok(self) -> None:
        repo = self.make_repo("app")
        target = self.root / "release-graph.json"
        status, _, _ = self.invoke("graph", "capture", "--release", "organisations",
                                   "--repo", f"app={repo}", "--out", str(target))
        self.assertEqual(status, 0)
        status, stdout, _ = self.invoke("graph", "resolve", "--graph", str(target))
        self.assertEqual(status, 0)
        self.assertIn("Release: organisations", stdout)
        self.assertIn(self.head(repo), stdout)
        self.assertIn("Carried unfinished work (0):", stdout)

    def test_cli_resolve_json(self) -> None:
        repo = self.make_repo("app")
        target = self.root / "release-graph.json"
        write_graph(target, capture_graph("r", [{"name": "app", "url": str(repo)}]))
        status, stdout, _ = self.invoke("graph", "resolve", "--graph", str(target), "--json")
        self.assertEqual(status, 0)
        payload = json.loads(stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["repositories"][0]["remote_head"], self.head(repo))

    def test_cli_resolve_reports_drift_with_exit_one(self) -> None:
        repo = self.make_repo("app")
        target = self.root / "release-graph.json"
        write_graph(target, self.doc("r", [{"name": "app", "url": str(repo),
                                            "branch": "main", "head": "0" * 40}]))
        status, stdout, _ = self.invoke("graph", "resolve", "--graph", str(target))
        self.assertEqual(status, 1)
        self.assertIn("Problems (1):", stdout)

    def test_cli_resolve_unreachable_remote_exits_three(self) -> None:
        target = self.root / "release-graph.json"
        write_graph(target, self.doc("r", [{"name": "app", "url": str(self.root / "missing"),
                                            "branch": "main"}]))
        status, _, stderr = self.invoke("graph", "resolve", "--graph", str(target))
        self.assertEqual(status, ENV_EXIT_CODE)
        self.assertIn("cannot read refs", stderr)

    def test_cli_forged_local_branch_exits_one(self) -> None:
        remote = self.make_repo("remote")
        local = self.root / "local"
        _git(self.root, "clone", "-q", str(remote), str(local))
        _git(local, "commit", "-q", "--allow-empty", "-m", "forge")
        target = self.root / "release-graph.json"
        write_graph(target, self.doc("r", [{"name": "app", "url": str(remote),
                                            "branch": "main", "head": self.head(remote)}]))
        status, _, stderr = self.invoke("graph", "resolve", "--graph", str(target),
                                        "--local", f"app={local}")
        self.assertEqual(status, 1)
        self.assertIn("ancestry is re-read from the remote", stderr)


if __name__ == "__main__":
    unittest.main()
