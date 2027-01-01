"""C7a — the reusable runtime primitives extracted into ``otto/runtime``.

The extraction is proved on the behaviour a consumer inherits, not on the relay
it came from:

* ``brief`` — the four layers compose in order, the rendered brief and its
  SHA-256 are deterministic, the cross-project dependency gate really runs
  ``git merge-base --is-ancestor`` against a throwaway repository, and the
  worker gate fails closed on an off-base dependency, a held card and a dirty
  worktree (each escapable only by its explicit ``allow_*`` switch).
* ``lead_digest`` — the ``summary`` contract is stable, and ``--lane`` /
  ``--project`` narrow the same digest to one lane or one project.
* ``lanes`` — the ``usd_per_hour`` and ``repeat_fail_limit`` circuit breakers,
  the mid-tick usage carry that can never zero a running lane's spend, the
  single writer lock, and the host-wide concurrency/disk caps.

One hygiene test guards the property that made the extraction worth doing: the
core names no operator path, no personal workspace and no consumer.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from otto.runtime import brief as brief_mod
from otto.runtime import lanes as lanes_mod
from otto.runtime import lead_digest as digest_mod
from otto.runtime import routing as routing_mod
from otto.runtime.brief import (
    LAYERS,
    LAYER_TITLES,
    PROJECT_BRANCH_TEMPLATE,
    brief_sha256,
    cross_dep_status,
    dep_ids,
    is_ancestor,
    parse_board_header,
    parse_tasks_table,
    render_brief,
    resolve_pr_base,
)
from otto.runtime.lanes import (
    ENFORCE_MODE,
    OBSERVE_MODE,
    HostLimits,
    Budget,
    CircuitBreaker,
    LaneConfig,
    acquire_flock,
    atomic_write_json,
    carry_usage,
    failure_fingerprint,
    flock,
    load_lane_config,
    parse_budget,
    parse_breaker_mode,
    parse_host_limits,
    parse_session_usage,
    release_flock,
)
from otto.policies import parse_policy
from otto.runtime.lead_digest import (
    DEFAULT_WIP_LIMIT,
    SUMMARY_KEYS,
    DigestInputs,
    build_lead_digest,
    card_delta,
    classify_open_pr_queue,
    fetch_pull_requests,
    format_lead_digest_markdown,
    hold_label,
    read_dispatcher_health,
    scope_pull_requests,
)

#: The repository's own routing file: the only home for route → model bindings.
REPO = Path(__file__).resolve().parents[1]
DEV_ROUTING = REPO / "dev" / "model-routing.yaml"
NOW = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
TASKS_HEADER = ("| Task | Route | Depends on | Scope | Proof | Progress |\n"
                "|---|---|---|---|---|---|\n")


def dev_routing() -> dict:
    """The repository's own routing document, loaded from ``dev/``."""
    return routing_mod.load_routing(path=DEV_ROUTING, env={})


# --------------------------------------------------------------------------- #
# fixtures
# --------------------------------------------------------------------------- #
def _run_git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    env = {
        "GIT_AUTHOR_NAME": "otto-tests", "GIT_AUTHOR_EMAIL": "tests@example.invalid",
        "GIT_COMMITTER_NAME": "otto-tests", "GIT_COMMITTER_EMAIL": "tests@example.invalid",
        "HOME": str(repo), "PATH": os.environ.get("PATH", ""),
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
    }
    return subprocess.run(["git", "-C", str(repo), *args],
                          capture_output=True, text=True, env=env)


def _init_repo(repo: Path) -> None:
    if _run_git(repo, "init", "-b", "main").returncode != 0:
        _run_git(repo, "init")
        _run_git(repo, "symbolic-ref", "HEAD", "refs/heads/main")


def _commit(repo: Path, name: str, text: str, message: str) -> str:
    (repo / name).write_text(text, encoding="utf-8")
    _run_git(repo, "add", "-A")
    _run_git(repo, "commit", "-m", message)
    return _run_git(repo, "rev-parse", "HEAD").stdout.strip()


def _comment(cid: int, body: str, *, login: str = "otto-worker",
             minutes: int = 30) -> dict:
    return {
        "id": cid,
        "body": body,
        "user": {"login": login},
        "created_at": (NOW - timedelta(minutes=minutes)).isoformat(),
    }


def _workspace() -> dict:
    return {
        "name": "ws-alpha",
        "repo": "banodoco/otto",
        "boards": ["banodoco/otto#174", "banodoco/otto#175"],
        "lead_board": "banodoco/otto#174",
        "hierarchy": {"by_id": {
            "p-alpha": {"lane": "alpha", "release": "r1"},
            "p-beta": {"lane": "beta", "release": "r1"},
        }},
        "git": {
            "tasks_created": [
                {"id": "C1", "project": "p-alpha", "path": "projects/p-alpha/tasks.md",
                 "kind": "task", "text": "alpha work"},
                {"id": "C2", "project": "p-beta", "path": "projects/p-beta/tasks.md",
                 "kind": "task", "text": "beta work"},
            ],
            "tasks_started_or_updated": [
                {"id": "C1", "project": "p-alpha", "path": "projects/p-alpha/tasks.md"},
            ],
            "tasks_completed": [
                {"id": "C3", "project": "p-beta", "path": "projects/p-beta/tasks.md"},
            ],
            "commits_count": 4,
            "commits": [{"sha": "aaa1111"}],
            "status_changes": [],
        },
        "waiting_on_owner": [
            {"path": "projects/p-alpha/plan.md", "what": "spend approval"},
            {"path": "projects/p-beta/plan.md", "what": "publish approval"},
        ],
        "signals": [{"severity": "urgent", "kind": "stall"}],
    }


def _dispatcher() -> dict:
    return {
        "available": True,
        "path": "/tmp/lane-status.json",
        "supervisor": {"pid": 42, "updated_at": "2026-01-01T11:55:00Z"},
        "lanes": [
            {"lane": "alpha", "board": "banodoco/otto#175", "exit_code": 0, "turns": 3,
             "cost_usd": 1.5, "last_run_at": "2026-01-01T11:50:00Z"},
            {"lane": "beta", "board": "banodoco/otto#176", "exit_code": 1, "turns": 1,
             "cost_usd": 0.5, "last_run_at": "2026-01-01T11:40:00Z"},
        ],
        "totals": {"lanes": 2, "turns": 4, "cost_usd": 2.0, "failing": ["beta"]},
    }


def _pulls() -> dict:
    return {
        "repo": "banodoco/otto",
        "path": None,
        "scanned": 3,
        "opened": [
            {"number": 10, "title": "C7a: extract the runtime",
             "head_ref": "alpha/c7a-core-extract", "age_h": 1.0},
            {"number": 11, "title": "R1.7: transitions",
             "head_ref": "transitions-and-dispatch/r1-7", "age_h": 2.0},
        ],
        "merged": [
            {"number": 12, "title": "GH-2: land the runtime (R1.7)",
             "head_ref": "alpha/c7a-core-extract", "age_h": 0.5,
             "merge_commit_sha": "abc1234", "url": "https://example.invalid/12"},
        ],
        "closed": [],
        "errors": [],
    }


def _inputs() -> DigestInputs:
    board_174 = [
        _comment(1, "from: worker\nto: otto-lead\ntype: REQUEST\n\nneeds a decision"),
    ]
    board_175 = [
        _comment(2, "from: worker\nto: alpha-orchestrator\ntype: REQUEST\n\napprove the cut"),
        _comment(3, "from: alpha-observer\nto: otto-lead\ntype: STATUS\n\nprogress noted"),
    ]
    return DigestInputs(
        workspaces=[_workspace()],
        board_comments={"banodoco/otto#174": board_174, "banodoco/otto#175": board_175},
        pull_requests=[_pulls()],
        dispatcher=_dispatcher(),
    )


class _FakeClient:
    """A GitHub-ish reader: ``get_json(path)`` returns a canned pull list."""

    def __init__(self, payload):
        self.payload = payload
        self.paths: list[str] = []

    def get_json(self, path):
        self.paths.append(path)
        return self.payload


# --------------------------------------------------------------------------- #
# brief
class HermeticHome(unittest.TestCase):
    """A test whose ``Path.home()`` holds no routing file of the operator's own.

    ``otto.runtime.routing`` falls through to ``~/.omp/agent/model-routing.yaml``
    when nothing else names a file, so a test that renders a brief without one
    would otherwise read the machine it happens to run on.
    """

    def setUp(self):
        super().setUp()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        home = patch.object(Path, "home", staticmethod(lambda: Path(directory.name)))
        home.start()
        self.addCleanup(home.stop)


class BriefRenderTests(HermeticHome):
    def _render(self, **overrides) -> dict:
        kwargs = dict(
            role="worker", project="p-alpha", task="C1",
            tasks_text=TASKS_HEADER + "| C1 | N | — | do it | `python3 -m unittest` | [ ] |\n",
            worktree=None,
            # Hermetic: the repository's own routing file, never the operator's.
            routing_path=DEV_ROUTING,
        )
        kwargs.update(overrides)
        return render_brief(**kwargs)

    def test_four_layers_compose_in_order(self):
        result = self._render()
        self.assertTrue(result["ok"], result.get("reasons"))
        self.assertEqual(list(result["layers"]), list(LAYERS))
        brief = result["brief"]
        positions = []
        for name in LAYERS:
            heading = f"# {LAYER_TITLES[name]}"
            self.assertIn(heading, brief)
            positions.append(brief.index(heading))
        self.assertEqual(positions, sorted(positions))

    def test_brief_and_sha_are_deterministic(self):
        first, second = self._render(), self._render()
        self.assertEqual(first["brief"], second["brief"])
        self.assertEqual(first["brief_sha256"], second["brief_sha256"])
        self.assertEqual(first["brief_sha256"],
                         hashlib.sha256(first["brief"].encode("utf-8")).hexdigest())
        self.assertEqual(first["brief_sha256"], brief_sha256(first["brief"]))
        changed = self._render(task="C2")
        self.assertNotEqual(first["brief_sha256"], changed["brief_sha256"])

    def test_route_and_model_defaults_come_from_the_routing_file(self):
        table = dev_routing()
        self.assertEqual(brief_mod.DEFAULT_ROUTE_BY_ROLE,
                         {"worker": "N", "orchestrator": "N", "reviewer": "review"})
        self.assertEqual(brief_mod.load_model_routes(routing=table),
                         {name: entry["model"] for name, entry in table["routes"].items()})
        self.assertFalse(hasattr(brief_mod, "MODEL_ROUTES"),
                         "core must not carry a literal route → model table")
        worker = self._render()
        self.assertEqual(worker["route"], "N")
        self.assertEqual(worker["model"], table["routes"]["N"]["model"])
        reviewer = render_brief(role="reviewer", project="p-alpha", task="C1",
                                tasks_text=TASKS_HEADER
                                + "| C1 | N | — | x | y | [x] |\n",
                                routing=table)
        self.assertEqual(reviewer["route"], "review")
        self.assertEqual(reviewer["model"], table["routes"]["review"]["model"])
        pinned = self._render(route="X", model="custom/model-1")
        self.assertEqual(pinned["model"], "custom/model-1")

    def test_a_workspace_routing_file_drives_the_brief(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model-routing.yaml"
            path.write_text(
                "default_route: fast\n"
                "defaults_by_role:\n"
                "  worker: fast\n"
                "  reviewer: check\n"
                "routes:\n"
                "  fast:\n"
                "    model: local/route-one\n"
                "  check:\n"
                "    model: local/route-two\n"
                "    read_only: true\n",
                encoding="utf-8")
            worker = self._render(routing=None, routing_path=path)
            self.assertEqual((worker["route"], worker["model"]), ("fast", "local/route-one"))
            reviewer = render_brief(role="reviewer", project="p-alpha", task="C1",
                                    tasks_text=TASKS_HEADER
                                    + "| C1 | N | — | x | y | [x] |\n",
                                    routing=None, routing_path=path)
            self.assertEqual((reviewer["route"], reviewer["model"]),
                             ("check", "local/route-two"))
            # Adding a route needs no code change; an unknown route fails closed.
            path.write_text(path.read_text(encoding="utf-8")
                            + "  extra:\n    model: local/route-three\n", encoding="utf-8")
            extra = self._render(route="extra", routing_path=path)
            self.assertEqual(extra["model"], "local/route-three")
            with self.assertRaises(ValueError):
                self._render(route="absent", routing_path=path)

    def test_no_routing_file_reports_an_unbound_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            absent = Path(tmp) / "model-routing.yaml"
            result = self._render(routing_path=absent, routing=None)
            self.assertTrue(result["ok"], result.get("reasons"))
            self.assertEqual(result["model"], "")
            self.assertIn("unbound", result["layers"]["envelope"])

    def test_default_test_cmd_is_focused_not_full_discovery(self):
        self.assertIn("-p", brief_mod.DEFAULT_TEST_CMD)
        self.assertNotEqual(brief_mod.DEFAULT_TEST_CMD,
                            "python3 -m unittest discover -s tests")

    def test_reference_scope_needs_no_card(self):
        result = render_brief(role="worker", reference_docs={"plan": "dev/plan.md"})
        self.assertTrue(result["ok"])
        self.assertIn("dev/plan.md", result["layers"]["scope"])

    def test_missing_scope_refuses(self):
        result = render_brief(role="worker")
        self.assertFalse(result["ok"])
        self.assertTrue(result["refused"])
        self.assertTrue(result["reasons"])

    def test_customization_cascade_is_applied(self):
        with tempfile.TemporaryDirectory() as tmp:
            override = Path(tmp) / "override.md"
            override.write_text("# extra rule\n", encoding="utf-8")
            result = self._render(customization_files=[override, Path(tmp) / "absent.md"])
            self.assertEqual(result["customizations_applied"], [str(override)])
            self.assertIn("# extra rule", result["layers"]["role_posture"])

    def test_branch_policy_resolution(self):
        self.assertEqual(resolve_pr_base(project="p"), ("project-branch", "project/p"))
        self.assertEqual(resolve_pr_base(branch_policy="direct-to-main", project="p"),
                         ("direct-to-main", "main"))
        self.assertEqual(resolve_pr_base(project="p", pr_base="main"),
                         ("direct-to-main", "main"))
        self.assertEqual(resolve_pr_base(project="p", pr_base=PROJECT_BRANCH_TEMPLATE),
                         ("project-branch", "project/p"))
        self.assertEqual(
            resolve_pr_base(plan_text="**Branch policy:** `direct-to-main`", project="p"),
            ("direct-to-main", "main"))
        self.assertEqual(resolve_pr_base(), (None, None))

    def test_tasks_table_parses_rows(self):
        rows = parse_tasks_table(
            TASKS_HEADER + "| C1 **do it** | N | C0 | scope | proof | [x] |\n"
            "| C0 | N | — | s | p | [ ] |\n")
        self.assertEqual(sorted(rows), ["C0", "C1"])
        self.assertTrue(rows["C1"]["done"])
        self.assertFalse(rows["C0"]["done"])
        self.assertEqual(rows["C1"]["deps"], "C0")

    def test_tasks_table_reads_bold_and_code_span_ids(self):
        # A bolded or code-spanned first cell must parse like the canonical
        # ``_task_cell``; an unclosed marker stays malformed and is skipped.
        rows = parse_tasks_table(
            TASKS_HEADER
            + "| **P4-5a** bold id | X | P4-1 | s | p | [x] MERGED #1018 |\n"
            + "| `P4-2a` code id | X | — | s | p | [x] |\n"
            + "| **P4-5c wrapped description** | X | — | s | p | [x] |\n"
            + "| P4-5b plain | X | — | s | p | [ ] |\n"
            + "| **P4-9 unclosed | X | — | s | p | [x] |\n")
        self.assertEqual(sorted(rows), ["P4-2a", "P4-5a", "P4-5b", "P4-5c"])
        self.assertEqual(rows["P4-5a"]["description"], "bold id")
        self.assertTrue(rows["P4-5a"]["done"])
        self.assertEqual(rows["P4-2a"]["description"], "code id")
        self.assertTrue(rows["P4-2a"]["done"])
        self.assertEqual(rows["P4-5c"]["description"], "wrapped description")
        self.assertTrue(rows["P4-5c"]["done"])
        self.assertFalse(rows["P4-5b"]["done"])
        self.assertNotIn("P4-9", rows)

    def test_repository_tasks_table_resolves_every_dependency(self):
        # The repo's own plan bolds several first cells (``| **P4-5a ... |``);
        # before the fix those rows vanished and ``RS4`` refused with
        # ``unmet dependencies for RS4: P4-5a``. No dependency may point at an
        # id the table failed to parse.
        text = (REPO / "dev/projects/p4-headless-runtime-and-relay-boundary"
                / "tasks.md").read_text(encoding="utf-8")
        rows = parse_tasks_table(text)
        self.assertIn("P4-5a", rows)
        self.assertTrue(rows["P4-5a"]["done"])
        missing = sorted({dep for row in rows.values() for dep in dep_ids(row["deps"])
                          if ":" not in dep and dep not in rows})
        self.assertEqual(missing, [])


class CanonicalToolsTests(unittest.TestCase):
    """Every role's brief carries the canonical tool surface and its fail-fast rule.

    The block is the anti-guessing contract: no role improvises a board read,
    posts an unstructured comment, hand-rolls a scheduler, or quietly falls back
    to an unauthenticated read when a tool is missing. It renders for every role
    that can hold a brief, and it is identical across them.
    """

    ROLES = ("chairman", "lead", "orchestrator", "manager", "worker")

    def _render(self, role: str) -> dict:
        return render_brief(
            role=role, project="p-alpha", task="C1",
            tasks_text=TASKS_HEADER + "| C1 | N | — | do it | proof | [ ] |\n",
            routing_path=DEV_ROUTING,
        )

    def test_every_role_receives_the_canonical_tools_block(self):
        blocks = {}
        for role in self.ROLES:
            result = self._render(role)
            self.assertTrue(result["ok"], (role, result.get("reasons")))
            contract = result["layers"]["contract"]
            self.assertIn("**Canonical tools & fail-fast:**", contract, role)
            for tool in brief_mod.render_tool_rules():
                self.assertIn(tool, contract, role)
            # The tools come before the absolute boundaries that close the layer.
            self.assertLess(contract.index("**Canonical tools & fail-fast:**"),
                            contract.index("**Safety boundaries — absolute:**"), role)
            blocks[role] = contract[contract.index("**Canonical tools & fail-fast:**"):]
        self.assertEqual(len(set(blocks.values())), 1, "the block must not vary by role")

    def test_board_reads_use_the_canonical_form_never_a_raw_api_call(self):
        contract = self._render("worker")["layers"]["contract"]
        self.assertIn("`otto board read --repo <owner/repo> --issue <N> --run <run> --to <role> --tail <K>`",
                      contract)
        self.assertIn("`relay-cli board read <owner/repo#N> --tail <K>`", contract)
        self.assertIn("never a raw `gh api …?per_page=10` read", contract)

    def test_activity_on_every_status_is_declared_from_evidence(self):
        contract = self._render("worker")["layers"]["contract"]
        self.assertIn("`CLAIM`/`STATUS`", contract)
        self.assertIn("every `STATUS` carries `activity: active|waiting|idle`", contract)
        self.assertIn("declare `idle` when no actionable work remains", contract)
        self.assertIn("so the host can drain and stop cleanly", contract)
        self.assertIn("declare `waiting` only with a verifiable dependency and its "
                      "expiry", contract)
        self.assertIn("never claim progress you cannot evidence", contract)
        self.assertIn("never fake it over missing telemetry", contract)

    def test_scheduling_names_the_host_local_timer_and_the_central_relay(self):
        contract = self._render("worker")["layers"]["contract"]
        self.assertIn("`otto schedule {add,list,doctor}`", contract)
        self.assertIn("`systemd --user`", contract)
        self.assertIn("`Persistent=false`", contract)
        self.assertIn("a stopped host never replays a missed timer", contract)
        self.assertIn("for a stopped EC2 host, the central `relay-cli schedule add`",
                      contract)

    def test_lifecycle_and_escalation_are_named(self):
        contract = self._render("worker")["layers"]["contract"]
        for command in ("`otto launch`", "`otto claim --appointment <id>`",
                        "`otto ready`"):
            self.assertIn(command, contract)
        self.assertIn("`TOOL-FAULT`", contract)
        self.assertIn("`to: chairman`", contract)
        self.assertIn("exit code", contract)
        self.assertIn("smallest source fix", contract)
        self.assertIn("never silently downgrade to an unauthenticated anonymous REST call",
                      contract)
        self.assertIn("`UNKNOWN` stays `UNKNOWN`", contract)

    def test_the_operating_contract_states_the_same_rule_for_the_same_roles(self):
        contract = (REPO / "guidance" / "operating-contract.md").read_text(encoding="utf-8")
        self.assertIn("### Canonical tools and fail-fast behaviour", contract)
        self.assertIn("<!-- applies_to: chairman, leader, orchestrator, manager, worker -->",
                      contract)
        for needle in ("otto board read --repo <owner/repo> --issue <N> --run <run> --to <role> --tail <K>",
                       "relay-cli board read <owner/repo#N> --tail <K>",
                       "gh api …?per_page=10",
                       "activity: active|waiting|idle", "every** `STATUS`",
                       "`idle` when no actionable work remains",
                       "drain and stop cleanly",
                       "verifiable dependency and its expiry",
                       "otto claim --appointment <id>", "otto task ready",
                       "otto schedule {add,list,doctor}", "systemd --user",
                       "Persistent=false", "stopped EC2 host",
                       "relay-cli schedule add",
                       "TOOL-FAULT", "to: chairman", "`UNKNOWN` stays `UNKNOWN`"):
            self.assertIn(needle, contract, needle)


class BriefDependencyTests(HermeticHome):
    def setUp(self):
        super().setUp()
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name) / "repo"
        self.repo.mkdir()
        _init_repo(self.repo)
        self.base_sha = _commit(self.repo, "f.txt", "one", "one")

    def tearDown(self):
        self._tmp.cleanup()

    def _producer_tasks(self, *, done: bool, sha: str | None) -> str:
        status = "[x]" if done else "[ ]"
        proof = f"commit:{sha}" if sha else "—"
        return TASKS_HEADER + f"| C1 | N | — | producer work | {proof} | {status} |\n"

    def _consumer_tasks(self, dep: str) -> str:
        return TASKS_HEADER + f"| C9 | N | {dep} | consumer work | proof | [ ] |\n"

    def test_cross_dep_proven_on_base_passes(self):
        result = render_brief(
            role="worker", project="p-consumer", task="C9",
            tasks_text=self._consumer_tasks("p-producer:C1"),
            producer_tasks={"p-producer": self._producer_tasks(done=True, sha=self.base_sha)},
            repo_dir=self.repo, pr_base="main",
        )
        self.assertTrue(result["ok"], result.get("reasons"))

    def test_cross_dep_off_base_refuses(self):
        _run_git(self.repo, "checkout", "-b", "side")
        side_sha = _commit(self.repo, "f.txt", "two", "two")
        _run_git(self.repo, "checkout", "main")
        self.assertFalse(is_ancestor(self.repo, side_sha, "main"))
        result = render_brief(
            role="worker", project="p-consumer", task="C9",
            tasks_text=self._consumer_tasks("p-producer:C1"),
            producer_tasks={"p-producer": self._producer_tasks(done=True, sha=side_sha)},
            repo_dir=self.repo, pr_base="main",
        )
        self.assertFalse(result["ok"])
        self.assertIn("dependency_not_on_integration_base", result["reasons"])

    def test_cross_dep_off_base_is_escaped_only_by_the_switch(self):
        result = render_brief(
            role="worker", project="p-consumer", task="C9",
            tasks_text=self._consumer_tasks("p-producer:C1"),
            producer_tasks={"p-producer": self._producer_tasks(done=True, sha="deadbeef")},
            repo_dir=self.repo, pr_base="main", allow_unmet_deps=True,
        )
        self.assertTrue(result["ok"], result.get("reasons"))

    def test_open_dependency_refuses(self):
        result = render_brief(
            role="worker", project="p-consumer", task="C9",
            tasks_text=self._consumer_tasks("p-producer:C1"),
            producer_tasks={"p-producer": self._producer_tasks(done=False, sha=self.base_sha)},
            repo_dir=self.repo, pr_base="main",
        )
        self.assertFalse(result["ok"])
        self.assertTrue(any("unmet dependencies" in reason for reason in result["reasons"]))

    def test_missing_producer_refuses(self):
        result = render_brief(
            role="worker", project="p-consumer", task="C9",
            tasks_text=self._consumer_tasks("p-producer:C1"),
            projects_root=Path(self._tmp.name) / "empty", repo_dir=self.repo, pr_base="main",
        )
        self.assertFalse(result["ok"])
        self.assertTrue(any("unmet dependencies" in reason for reason in result["reasons"]))

    def test_same_project_dependency_uses_the_local_table(self):
        result = render_brief(
            role="worker", project="p-alpha", task="C9",
            tasks_text=TASKS_HEADER + "| C8 | N | — | first | proof | [x] |\n"
                                      "| C9 | N | C8 | second | proof | [ ] |\n",
        )
        self.assertTrue(result["ok"], result.get("reasons"))
        unmet = render_brief(
            role="worker", project="p-alpha", task="C9",
            tasks_text=TASKS_HEADER + "| C8 | N | — | first | proof | [ ] |\n"
                                      "| C9 | N | C8 | second | proof | [ ] |\n",
        )
        self.assertFalse(unmet["ok"])

    def test_a_bold_dependency_id_resolves_like_a_plain_one(self):
        # The dependency card's id is bolded (``| **C1** first |``); the
        # dependent card must still see it as met once it is ``[x]``.
        result = render_brief(
            role="worker", project="p-alpha", task="C2",
            tasks_text=TASKS_HEADER
            + "| **C1** first | N | — | first | proof | [x] |\n"
            + "| C2 | N | C1 | second | proof | [ ] |\n",
        )
        self.assertTrue(result["ok"], result.get("reasons"))
        unmet = render_brief(
            role="worker", project="p-alpha", task="C2",
            tasks_text=TASKS_HEADER
            + "| **C1** first | N | — | first | proof | [ ] |\n"
            + "| C2 | N | C1 | second | proof | [ ] |\n",
        )
        self.assertFalse(unmet["ok"])
        self.assertTrue(any("unmet dependencies" in reason for reason in unmet["reasons"]))

    def test_dirty_worktree_fails_closed(self):
        (self.repo / "untracked.txt").write_text("scratch", encoding="utf-8")
        dirty = render_brief(
            role="worker", project="p-alpha", task="C1",
            tasks_text=TASKS_HEADER + "| C1 | N | — | x | y | [ ] |\n",
            worktree=self.repo,
        )
        self.assertFalse(dirty["ok"])
        self.assertTrue(any("uncommitted changes" in reason for reason in dirty["reasons"]))
        allowed = render_brief(
            role="worker", project="p-alpha", task="C1",
            tasks_text=TASKS_HEADER + "| C1 | N | — | x | y | [ ] |\n",
            worktree=self.repo, allow_dirty=True,
        )
        self.assertTrue(allowed["ok"], allowed.get("reasons"))

    def test_held_card_fails_closed(self):
        tasks = TASKS_HEADER + "| C1 | N | — | x | y | [ ] |\n"
        held = render_brief(role="worker", project="p-alpha", task="C1", tasks_text=tasks,
                            held_cards=["C1"])
        self.assertFalse(held["ok"])
        self.assertTrue(any("held" in reason for reason in held["reasons"]))
        override = render_brief(role="worker", project="p-alpha", task="C1", tasks_text=tasks,
                                held_cards=["C1"], override_hold=True)
        self.assertTrue(override["ok"], override.get("reasons"))

    def test_is_ancestor_is_none_when_unanswerable(self):
        self.assertIsNone(is_ancestor(None, self.base_sha, "main"))
        self.assertIsNone(is_ancestor(self.repo, None, "main"))
        self.assertIsNone(is_ancestor(self.repo, self.base_sha, None))
        self.assertIsNone(is_ancestor(self.repo, "not-a-sha", "main"))
        self.assertTrue(is_ancestor(self.repo, self.base_sha, "main"))

    def test_cross_dep_status_missing_card(self):
        self.assertEqual(cross_dep_status(None, "C1", repo_dir=self.repo), "missing")
        self.assertEqual(
            cross_dep_status(TASKS_HEADER, "C1", repo_dir=self.repo, integration_base="main"),
            "missing")


# --------------------------------------------------------------------------- #
# lead_digest
# --------------------------------------------------------------------------- #
class LeadDigestTests(unittest.TestCase):
    def _digest(self, **overrides) -> dict:
        kwargs = dict(hours=3.0, now=NOW, owner_handle="peteromalley",
                      header_parser=parse_board_header)
        kwargs.update(overrides)
        return build_lead_digest(_inputs(), **kwargs)

    def test_summary_contract_is_stable(self):
        report = self._digest()
        self.assertEqual(report["schema_version"], digest_mod.SCHEMA_VERSION)
        self.assertEqual(report["kind"], "lead-digest")
        self.assertEqual(set(report["summary"]), set(SUMMARY_KEYS))
        self.assertEqual(report["scope"], {"lane": None, "project": None})
        summary = report["summary"]
        self.assertEqual(summary["asks"], 2)
        self.assertEqual(summary["other"], 1)
        self.assertEqual(summary["commits"], 1)
        self.assertEqual(summary["cards_merged"], ["GH-2", "R1.7"])
        self.assertEqual(summary["tasks_created"], 2)
        self.assertEqual(summary["waiting_on_owner"], 2)
        self.assertEqual(summary["prs_opened"], 2)
        self.assertEqual(summary["dispatcher_lanes"], 2)
        self.assertTrue(summary["dispatcher_available"])
        self.assertEqual(summary["dispatcher_cost_usd"], 2.0)
        self.assertEqual(summary["dispatcher_failing"], ["beta"])

    def test_receipt_policy_keeps_only_owner_asks_actionable(self):
        dedicated = _comment(92, "from: worker\nto: otto-lead\ntype: REQUEST\n\ndedicated ask",
                             login="otto-chairman[bot]")
        owner = _comment(93, "please decide", login="peteromalley")
        with patch.object(digest_mod, "receipt_policy_for_read", return_value=object()):
            asks, other, counts = digest_mod.split_comments(
                {"banodoco/otto#174": [dedicated, owner]}, moment=NOW, hours=3,
                header_parser=parse_board_header, bot_check=lambda _comment: False,
                owner_handle="peteromalley")
        self.assertEqual({row["comment_id"] for row in asks}, {93})
        self.assertEqual({row["comment_id"] for row in other}, {92})
        self.assertEqual(counts["asks"], 1)

    def test_a_missing_supervisor_ledger_is_never_silently_green(self):
        # A named-but-absent ledger supervises no lane at all, so
        # ``dispatcher_failing`` is empty. The loop's M4 must not read that as
        # "0 lanes in a failing state" — the absence has to be visible.
        inputs = replace(_inputs(), dispatcher=read_dispatcher_health(
            "/nonexistent/control/lane-status.json"))
        report = build_lead_digest(inputs, hours=3.0, now=NOW,
                                   owner_handle="peteromalley",
                                   header_parser=parse_board_header)
        summary = report["summary"]
        self.assertFalse(summary["dispatcher_available"])
        self.assertEqual(summary["dispatcher_lanes"], 0)
        self.assertEqual(summary["dispatcher_failing"], [])
        self.assertTrue(any("no supervisor record at /nonexistent/control/lane-status.json"
                            in warning for warning in report["warnings"]))
        markdown = format_lead_digest_markdown(report)
        self.assertIn("**no ledger**", markdown)

    def test_an_unknown_lane_cost_is_never_a_silent_zero(self):
        # A lane whose record states no cost, or an unparseable one, must read
        # ``unknown`` — never ``$0.00``. Coercing it to 0.0 under-counts the
        # loop's spend guard, and a non-numeric total once raised out of the
        # whole digest.
        record = {
            "supervisorPid": 7, "updatedAt": "2026-01-01T11:55:00Z", "model": "m",
            "lanes": {
                "alpha": {"lane": "alpha", "exitCode": 0, "turns": 2,
                          "cost": {"total": 1.25}},
                "beta": {"lane": "beta", "exitCode": 0, "turns": 1, "cost": {}},
                "gamma": {"lane": "gamma", "exitCode": 0, "turns": 1,
                          "cost": {"total": "n/a"}},
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "lane-status.json"
            path.write_text(json.dumps(record), encoding="utf-8")
            health = read_dispatcher_health(path)
        by_lane = {row["lane"]: row for row in health["lanes"]}
        self.assertEqual(by_lane["alpha"]["cost_usd"], 1.25)
        self.assertTrue(by_lane["alpha"]["cost_known"])
        self.assertIsNone(by_lane["beta"]["cost_usd"])     # missing => unknown
        self.assertIsNone(by_lane["gamma"]["cost_usd"])    # unparseable => unknown
        self.assertFalse(by_lane["beta"]["cost_known"])
        self.assertFalse(by_lane["gamma"]["cost_known"])
        # An incomplete sum is unknown, never the smaller "known" number.
        self.assertIsNone(health["totals"]["cost_usd"])
        self.assertFalse(health["totals"]["cost_known"])
        markdown = format_lead_digest_markdown(build_lead_digest(
            replace(_inputs(), dispatcher=health), hours=3.0, now=NOW,
            owner_handle="peteromalley", header_parser=parse_board_header))
        self.assertIn("unknown", markdown)

    def test_known_lane_costs_still_sum_exactly(self):
        record = {"lanes": {
            "alpha": {"lane": "alpha", "exitCode": 0, "turns": 1,
                      "cost": {"total": 0.75}},
            "beta": {"lane": "beta", "exitCode": 0, "turns": 1,
                     "cost": {"total": 0.5}},
        }}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "lane-status.json"
            path.write_text(json.dumps(record), encoding="utf-8")
            health = read_dispatcher_health(path)
        self.assertEqual(health["totals"]["cost_usd"], 1.25)
        self.assertTrue(health["totals"]["cost_known"])
        summary = build_lead_digest(replace(_inputs(), dispatcher=health), hours=3.0,
                                    now=NOW, owner_handle="peteromalley",
                                    header_parser=parse_board_header)["summary"]
        self.assertEqual(summary["dispatcher_cost_usd"], 1.25)
        self.assertTrue(summary["dispatcher_cost_known"])

    def test_unknown_lane_cost_surfaces_in_the_summary_contract(self):
        record = {"lanes": {
            "alpha": {"lane": "alpha", "exitCode": 0, "turns": 1,
                      "cost": {"total": 0.5}},
            "beta": {"lane": "beta", "exitCode": 0, "turns": 1,
                     "cost": {"total": None}},
        }}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "lane-status.json"
            path.write_text(json.dumps(record), encoding="utf-8")
            health = read_dispatcher_health(path)
        report = build_lead_digest(replace(_inputs(), dispatcher=health), hours=3.0,
                                   now=NOW, owner_handle="peteromalley",
                                   header_parser=parse_board_header)
        summary = report["summary"]
        self.assertIsNone(summary["dispatcher_cost_usd"])
        self.assertFalse(summary["dispatcher_cost_known"])
        self.assertIn("unknown", format_lead_digest_markdown(report))

    def test_lane_zoom_narrows_boards_tasks_posts_and_prs(self):
        report = self._digest(lane="alpha")
        self.assertEqual(report["scope"]["lane"], "alpha")
        asks = report["workspaces"][0]["asks"]
        self.assertEqual(len(asks), 1)
        self.assertEqual(asks[0]["board"], "banodoco/otto#175")
        self.assertEqual(report["summary"]["asks"], 1)
        self.assertEqual(report["workspaces"][0]["tasks"]["counts"]["created"], 1)
        self.assertEqual(list(report["workspaces"][0]["tasks"]["by_lane"]), ["alpha"])
        self.assertEqual(report["summary"]["prs_opened"], 1)
        self.assertEqual(report["summary"]["dispatcher_lanes"], 1)
        self.assertEqual(report["summary"]["dispatcher_failing"], [])

    def test_lane_zoom_keeps_lead_board_asks_that_name_the_lane(self):
        inputs = _inputs()
        inputs.board_comments["banodoco/otto#174"] = [
            _comment(9, "from: worker\nto: alpha-orchestrator\ntype: REQUEST\n\nlane cut"),
        ]
        report = build_lead_digest(inputs, hours=3.0, now=NOW, lane="alpha",
                                   header_parser=parse_board_header)
        boards = {row["board"] for row in report["workspaces"][0]["asks"]}
        self.assertEqual(boards, {"banodoco/otto#174", "banodoco/otto#175"})
        self.assertEqual(report["summary"]["asks"], 2)

    def test_project_zoom_narrows_tasks_and_owner_waits(self):
        report = self._digest(project="p-beta")
        self.assertEqual(report["scope"]["project"], "p-beta")
        tasks = report["workspaces"][0]["tasks"]
        self.assertEqual(list(tasks["by_project"]), ["p-beta"])
        self.assertEqual(tasks["counts"]["created"], 1)
        self.assertEqual(tasks["counts"]["completed"], 1)
        waits = report["workspaces"][0]["owner_waits"]
        self.assertEqual([row["path"] for row in waits], ["projects/p-beta/plan.md"])
        self.assertEqual(report["summary"]["waiting_on_owner"], 1)

    def test_markdown_heading_carries_the_zoom(self):
        self.assertIn("# Lead digest — ws-alpha", format_lead_digest_markdown(self._digest()))
        self.assertIn("/ lane:alpha", format_lead_digest_markdown(self._digest(lane="alpha")))
        self.assertIn("/ project:p-beta",
                      format_lead_digest_markdown(self._digest(project="p-beta")))

    def test_fetch_pull_requests_filters_the_window(self):
        fresh = (NOW - timedelta(minutes=10)).isoformat()
        stale = (NOW - timedelta(hours=10)).isoformat()
        client = _FakeClient([
            {"number": 1, "title": "fresh", "user": {"login": "dev"},
             "head": {"ref": "alpha/x"}, "state": "open", "created_at": fresh,
             "html_url": "https://example.invalid/1"},
            {"number": 2, "title": "stale", "user": {"login": "dev"},
             "head": {"ref": "alpha/y"}, "state": "open", "created_at": stale,
             "html_url": "https://example.invalid/2"},
        ])
        result = fetch_pull_requests(client, "banodoco/otto", hours=3.0, now=NOW)
        self.assertEqual([row["number"] for row in result["opened"]], [1])
        self.assertEqual(result["scanned"], 2)
        self.assertEqual(result["errors"], [])
        self.assertIn("state=all", client.paths[0])
        self.assertTrue(fetch_pull_requests(None, "r", hours=3.0, now=NOW)["skipped"])

    def test_board_header_parser_is_strict(self):
        self.assertIsNotNone(parse_board_header("from: a\nto: b\ntype: STATUS\n\nbody"))
        self.assertIsNone(parse_board_header("just prose"))
        self.assertIsNone(parse_board_header("from: a\nto: b\n\nmissing type"))


class CardDeltaTests(unittest.TestCase):
    """``card_delta`` reads the window's cards from the workspace root.

    An Otto workspace root is normally ``dev/`` beside the package, not the git
    repository root. ``git ls-tree`` lists paths relative to the directory it
    runs in, while ``<revision>:<path>`` is always repository-root relative, so
    listing without ``--full-tree`` made every read fail and reported the whole
    delta ``n/a`` — the loop's task-completion read silently blind.
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name) / "repo"
        self.repo.mkdir()
        _init_repo(self.repo)

    def tearDown(self):
        self._tmp.cleanup()

    def _commit_tasks(self, *, done: bool, date: str, message: str) -> str:
        path = self.repo / "workspace" / "projects" / "p-alpha" / "tasks.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        status = "[x]" if done else "[ ]"
        path.write_text(TASKS_HEADER + f"| C1 | N | — | work | proof | {status} |\n",
                        encoding="utf-8")
        env = dict(os.environ, GIT_AUTHOR_NAME="otto-tests",
                   GIT_AUTHOR_EMAIL="tests@example.invalid",
                   GIT_COMMITTER_NAME="otto-tests",
                   GIT_COMMITTER_EMAIL="tests@example.invalid",
                   GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date,
                   GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
        for argv in (["git", "-C", str(self.repo), "add", "-A"],
                     ["git", "-C", str(self.repo), "commit", "-m", message]):
            subprocess.run(argv, capture_output=True, text=True, env=env)
        return subprocess.run(["git", "-C", str(self.repo), "rev-parse", "HEAD"],
                              capture_output=True, text=True, env=env).stdout.strip()

    def _two_commits(self) -> None:
        self._commit_tasks(done=False, date="2026-06-01T08:00:00+00:00",
                           message="open card")
        self._commit_tasks(done=True, date="2026-06-01T11:50:00+00:00",
                           message="done card")

    MOMENT = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)

    def test_reads_the_window_from_a_workspace_subdirectory(self):
        self._two_commits()
        delta = card_delta(self.repo / "workspace", ref="HEAD", hours=1.0,
                           now=self.MOMENT)
        self.assertTrue(delta["available"], delta)
        self.assertEqual(delta["done_before"], 0)
        self.assertEqual(delta["done_after"], 1)
        self.assertEqual(delta["delta_done"], 1)
        self.assertEqual(delta["total_after"], 1)

    def test_reads_the_window_from_the_repository_root(self):
        self._two_commits()
        delta = card_delta(self.repo, ref="HEAD", hours=1.0, now=self.MOMENT)
        self.assertTrue(delta["available"], delta)
        self.assertEqual(delta["done_after"], 1)


def _open_pr(number: int, *, base: str = "main", draft: bool = False,
             checks: object = "success", mergeable: object = True,
             labels: list | None = None, age_h: float = 1.0,
             sha: str | None = None, repo: str = "banodoco/otto",
             title: str = "work") -> dict:
    """One open pull request exactly as a caller would hand it over."""
    row: dict = {
        "repo": repo,
        "number": number,
        "title": title,
        "draft": draft,
        "base_ref": base,
        "mergeable": mergeable,
        "checks": checks,
        "head_sha": sha or f"sha{number}",
        "updated_at": (NOW - timedelta(hours=age_h)).isoformat(),
        "user": {"login": "otto-worker"},
        "html_url": f"https://example.invalid/{number}",
    }
    if labels is not None:
        row["labels"] = labels
    return row


class OpenPrQueueTests(unittest.TestCase):
    """The standing open-PR queue: buckets, holds, WIP cap and stateless delta."""

    def test_three_buckets_and_exact_reasons(self):
        queue = classify_open_pr_queue([
            _open_pr(1, title="green and clean"),
            _open_pr(2, base="fleet/otto", title="parallel base"),
            _open_pr(3, mergeable=False, title="conflicting"),
            _open_pr(4, checks=[{"status": "completed", "conclusion": "failure"}],
                     title="red"),
            _open_pr(5, draft=True, age_h=72.0, title="zombie"),
            _open_pr(6, checks=[{"status": "in_progress", "conclusion": ""}],
                     title="pending"),
            _open_pr(7, draft=True, title="draft in flight"),
        ], now=NOW)

        self.assertEqual([row["number"] for row in queue["ready"]], [1])
        self.assertEqual({row["number"]: row["reason"] for row in queue["needs_decision"]},
                         {5: "stale_over_48h", 4: "failing_ci", 3: "conflicting",
                          2: "non_trunk_base"})
        self.assertEqual((queue["ready_count"], queue["needs_decision_count"],
                          queue["active_count"], queue["held_count"]), (1, 4, 2, 0))
        self.assertEqual(queue["total_open"], 7)
        self.assertFalse(queue["wip_exceeded"])
        # Every decision names the reason and one accountable next action.
        for row in queue["needs_decision"]:
            self.assertIn(row["reason"], row["reasons"])
            self.assertTrue(row["next_action"])

    def test_non_trunk_base_and_missing_base_are_decisions(self):
        missing = _open_pr(8, base="")
        queue = classify_open_pr_queue([missing], now=NOW)
        self.assertEqual(queue["needs_decision"][0]["reason"], "non_trunk_base")
        self.assertFalse(queue["ready"])
        # Base may also arrive nested, as GitHub returns it.
        nested = {"repo": "banodoco/otto", "number": 9, "title": "n",
                  "draft": False, "mergeable": True, "checks": {"state": "success"},
                  "base": {"ref": "controller/hygiene"},
                  "head": {"ref": "lane/x", "sha": "deadbeef"},
                  "updated_at": (NOW - timedelta(hours=1)).isoformat()}
        queued = classify_open_pr_queue([nested], now=NOW)
        self.assertEqual(queued["needs_decision"][0]["reason"], "non_trunk_base")
        self.assertEqual(queued["needs_decision"][0]["head_sha"], "deadbeef")
        self.assertEqual(queued["needs_decision"][0]["head_ref"], "lane/x")

    def test_hold_label_is_counted_not_reflagged(self):
        held = _open_pr(10, draft=True, mergeable=False, age_h=120.0,
                        labels=[{"name": "hold: awaiting owner"}])
        bare = _open_pr(11, labels=["hold"], age_h=120.0)
        self.assertEqual(hold_label(held), "hold: awaiting owner")
        self.assertEqual(hold_label(bare), "hold")
        self.assertIsNone(hold_label(_open_pr(12, labels=[{"name": "ready"}])))
        queue = classify_open_pr_queue([held, bare], now=NOW)
        self.assertEqual(queue["held_count"], 2)
        self.assertEqual(queue["needs_decision_count"], 0)
        self.assertEqual([row["hold"] for row in queue["held"]],
                         ["hold: awaiting owner", "hold"])

    def test_wip_cap_warns_above_the_limit(self):
        at_limit = classify_open_pr_queue(
            [_open_pr(n) for n in range(1, DEFAULT_WIP_LIMIT + 1)], now=NOW)
        self.assertFalse(at_limit["wip_exceeded"])
        over = classify_open_pr_queue(
            [_open_pr(n) for n in range(1, DEFAULT_WIP_LIMIT + 2)], now=NOW)
        self.assertTrue(over["wip_exceeded"])
        self.assertEqual(over["wip_limit"], DEFAULT_WIP_LIMIT)
        self.assertEqual(over["total_open"], DEFAULT_WIP_LIMIT + 1)

    def test_delta_is_stateless_against_a_prior_snapshot(self):
        first = classify_open_pr_queue([_open_pr(20), _open_pr(21, draft=True)],
                                       now=NOW)
        # A second pass over an identical queue reports nothing changed.
        quiet = classify_open_pr_queue([_open_pr(20), _open_pr(21, draft=True)],
                                       now=NOW, prior_snapshot=first["snapshot"])
        self.assertEqual(quiet["delta"]["new_or_changed"], [])
        self.assertEqual(quiet["delta"]["resolved"], [])
        self.assertEqual(quiet["delta"]["unchanged"], 2)
        # A new head SHA, a bucket flip, a brand-new PR and a closed PR each surface.
        moved = classify_open_pr_queue(
            [_open_pr(20, sha="rewritten"), _open_pr(21, checks="failure"),
             _open_pr(22)],
            now=NOW, prior_snapshot=first)
        self.assertEqual(moved["delta"]["new_or_changed"],
                         ["banodoco/otto#20", "banodoco/otto#21", "banodoco/otto#22"])
        self.assertEqual(moved["delta"]["resolved"], [])
        resolved = classify_open_pr_queue([_open_pr(20), _open_pr(21, draft=True)],
                                          now=NOW, prior_snapshot={"banodoco/otto#99": {}})
        self.assertEqual(resolved["delta"]["resolved"], ["banodoco/otto#99"])
        # The snapshot itself keys every item by repo#number with its bucket.
        self.assertEqual(first["snapshot"]["banodoco/otto#20"]["bucket"], "ready")
        self.assertEqual(first["snapshot"]["banodoco/otto#21"]["bucket"], "active")

    def test_stale_but_green_pr_is_ready_not_a_decision(self):
        queue = classify_open_pr_queue([_open_pr(30, age_h=200.0)], now=NOW)
        self.assertEqual([row["number"] for row in queue["ready"]], [30])
        self.assertEqual(queue["needs_decision_count"], 0)

    def test_empty_and_none_queue(self):
        for empty in (None, []):
            queue = classify_open_pr_queue(empty, now=NOW)
            self.assertEqual(queue["total_open"], 0)
            self.assertFalse(queue["wip_exceeded"])
            self.assertIsNone(queue["delta"])
            self.assertEqual(queue["ready"], [])

    def test_every_github_spelling_of_one_conflict_classifies_alike(self):
        # The same two facts — in conflict, and not — as GraphQL, REST and a boolean
        # spell them; each pair must land in the same bucket with the same word.
        conflicting = [{"mergeable": False}, {"mergeable_state": "dirty"},
                       {"mergeable": "CONFLICTING"}, {"mergeStateStatus": "DIRTY"}]
        mergeable = [{"mergeable": True}, {"mergeable_state": "clean"},
                     {"mergeable_state": "blocked"}, {"mergeable": "MERGEABLE"}]
        for spelling in conflicting:
            with self.subTest(spelling=spelling):
                queue = classify_open_pr_queue([dict(_open_pr(1), **spelling)], now=NOW)
                self.assertEqual(queue["needs_decision"][0]["reason"], "conflicting")
                self.assertEqual(queue["needs_decision"][0]["merge_state"], "conflicting")
        for spelling in mergeable:
            with self.subTest(spelling=spelling):
                queue = classify_open_pr_queue([dict(_open_pr(1), **spelling)], now=NOW)
                self.assertEqual([row["number"] for row in queue["ready"]], [1])
                self.assertEqual(queue["ready"][0]["merge_state"], "mergeable")

    def test_a_null_or_missing_merge_state_is_unknown_and_never_ready(self):
        # ``gh api /repos/o/r/pulls`` answers null for every open pull request, so a
        # list-only sweep cannot prove any of them clean.
        listed = dict(_open_pr(1), mergeable=None, mergeable_state=None)
        silent = {key: value for key, value in _open_pr(2).items() if key != "mergeable"}
        queue = classify_open_pr_queue([listed, silent], now=NOW)
        self.assertEqual([row["merge_state"] for row in queue["active"]], ["unknown", "unknown"])
        self.assertEqual(queue["ready"], [])
        self.assertEqual(queue["needs_decision"], [])
        self.assertEqual(queue["merge_unread_count"], 2)
        self.assertNotIn("conflicting", [row.get("reason") for row in queue["needs_decision"]])

    def test_a_draft_or_superseded_branch_is_not_a_conflict_jam(self):
        draft = _open_pr(1, draft=True, mergeable=False, title="still being written")
        replacement = _open_pr(2, mergeable=False, age_h=30.0,
                               title="separate custody (replacement for #3)")
        dead = _open_pr(3, mergeable=False, title="superseded custody work")
        labelled = _open_pr(4, mergeable=False, labels=[{"name": "superseded-by:#2"}])
        queue = classify_open_pr_queue([draft, replacement, dead, labelled], now=NOW)
        # The draft keeps its own reasons; only the conflict is withheld from it.
        self.assertEqual([row["number"] for row in queue["needs_decision"]], [2])
        self.assertEqual(queue["needs_decision"][0]["reason"], "conflicting")
        self.assertEqual([row["number"] for row in queue["active"]], [1])
        self.assertEqual(queue["active"][0]["merge_state"], "conflicting")
        self.assertEqual([row["number"] for row in queue["superseded"]], [3, 4])
        self.assertEqual(queue["superseded_count"], 2)
        self.assertEqual([row["superseded_by"] for row in queue["superseded"]],
                         ["banodoco/otto#2", "superseded-by:#2"])
        self.assertEqual(queue["total_open"], 4)

    def test_a_draft_is_still_accountable_for_its_other_reasons(self):
        stale = _open_pr(5, draft=True, mergeable=False, age_h=72.0)
        queue = classify_open_pr_queue([stale], now=NOW)
        self.assertEqual(queue["needs_decision"][0]["reason"], "stale_over_48h")
        self.assertNotIn("conflicting", queue["needs_decision"][0]["reasons"])

    def test_checks_read_without_review_requests_are_preserved(self):
        # ``otto.gh`` reads the rollup for a pull request that asks nobody for review
        # and names it ``check_state``; the queue must not lose it.
        green = {key: value for key, value in _open_pr(1).items() if key != "checks"}
        green["check_state"] = "SUCCESS"
        red = dict(green, number=6, check_state="FAILURE")
        pending = dict(green, number=7, check_state="PENDING")
        queue = classify_open_pr_queue([green, red, pending], now=NOW)
        self.assertEqual([row["number"] for row in queue["ready"]], [1])
        self.assertEqual(queue["ready"][0]["checks"], "passing")
        self.assertEqual({row["number"]: row["reason"] for row in queue["needs_decision"]},
                         {6: "failing_ci"})
        self.assertEqual([row["number"] for row in queue["active"]], [7])
        self.assertNotIn("requested_reviewers", green)


class DigestOpenQueueTests(unittest.TestCase):
    """``build_lead_digest`` carries the queue without moving the summary contract."""

    def _digest(self, **overrides) -> dict:
        kwargs = dict(hours=3.0, now=NOW, owner_handle="peteromalley",
                      header_parser=parse_board_header)
        kwargs.update(overrides)
        return build_lead_digest(_inputs(), **kwargs)

    def test_summary_contract_is_unchanged_without_open_pulls(self):
        report = self._digest()
        self.assertEqual(set(report["summary"]), set(SUMMARY_KEYS))
        self.assertIsNone(report["open_pr_queue"])
        self.assertNotIn("Standing Open PR Queue",
                         format_lead_digest_markdown(report))

    def test_markdown_names_unread_merge_states_and_superseded_branches(self):
        pulls = [dict(_open_pr(80), mergeable=None, mergeable_state=None),
                 _open_pr(81, mergeable=False, title="(replacement for #80)"),
                 dict(_open_pr(82), mergeable_state="dirty")]
        report = self._digest(open_pulls=pulls)
        markdown = format_lead_digest_markdown(report, full_queue=True)
        self.assertIn("merge state **unread** on **1**", markdown)
        self.assertIn("superseded **1**", markdown)
        self.assertIn("**SUPERSEDED**", markdown)
        self.assertIn("superseded by banodoco/otto#81", markdown)
        self.assertIn("**NEEDS-DECISION**", markdown)
        self.assertIn("`banodoco/otto#82`", markdown)

    def test_open_queue_is_added_and_scoped(self):
        report = self._digest(open_pulls=[
            _open_pr(40, title="alpha/x work", sha="s40"),
            _open_pr(41, title="unrelated"),
        ])
        self.assertEqual(set(report["summary"]), set(SUMMARY_KEYS))
        self.assertEqual(report["open_pr_queue"]["total_open"], 2)
        scoped = self._digest(lane="alpha", open_pulls=[
            dict(_open_pr(40, title="work", sha="s40"), head_ref="alpha/x"),
            dict(_open_pr(41, title="alpha/x work"), head_ref="alphabet/x"),
        ])
        self.assertEqual(scoped["open_pr_queue"]["total_open"], 1)

    def test_markdown_shows_counts_by_default_and_lists_on_request(self):
        pulls = [_open_pr(50, title="green"), _open_pr(51, base="fleet/x",
                                                        title="parallel")]
        report = self._digest(open_pulls=pulls)
        compact = format_lead_digest_markdown(report)
        self.assertIn("## Standing Open PR Queue", compact)
        self.assertIn("ready **1**", compact)
        self.assertIn("needs-decision **1**", compact)
        self.assertNotIn("**READY**", compact)
        full = format_lead_digest_markdown(report, full_queue=True)
        self.assertIn("**READY**", full)
        self.assertIn("**NEEDS-DECISION**", full)
        self.assertIn("`banodoco/otto#51`", full)
        self.assertIn("non_trunk_base", full)

    def test_markdown_warns_when_over_the_wip_cap(self):
        report = self._digest(open_pulls=[_open_pr(n) for n in range(60, 70)],
                              wip_limit=8)
        self.assertTrue(report["open_pr_queue"]["wip_exceeded"])
        markdown = format_lead_digest_markdown(report)
        self.assertIn("WIP limit exceeded", markdown)

    def test_three_hour_pass_stays_quiet_between_changes(self):
        pulls = [_open_pr(70, title="steady")]
        first = self._digest(open_pulls=pulls)
        # The 3-hourly digest renders deltas only; an unchanged queue says so.
        again = format_lead_digest_markdown(self._digest(
            open_pulls=pulls, prior_open_queue=first["open_pr_queue"]))
        self.assertIn("no change since the last snapshot", again)
        # A daily/Chairman pass shows the full list regardless of the delta.
        daily = format_lead_digest_markdown(
            self._digest(open_pulls=pulls, prior_open_queue=first["open_pr_queue"]),
            full_queue=True)
        self.assertIn("**READY**", daily)
        self.assertIn("`banodoco/otto#70`", daily)
        # A changed head SHA surfaces immediately, even on the quiet pass.
        bumped = format_lead_digest_markdown(self._digest(
            open_pulls=[_open_pr(70, sha="brand-new")],
            prior_open_queue=first["open_pr_queue"]))
        self.assertIn("banodoco/otto#70", bumped)
        self.assertNotIn("no change since the last snapshot", bumped)


# --------------------------------------------------------------------------- #
# lanes
# --------------------------------------------------------------------------- #
class DigestBranchPolicyTests(unittest.TestCase):
    """The digest attributes and validates by the same declaration ``otto pulse`` reads."""

    POLICIES = parse_policy({"trunk": "trunk", "projects": {
        "alpha": {"kind": "release-train", "pattern": "release/19/main"},
        "beta": {"kind": "release-train", "pattern": "release/19/main"},
        "gamma": {"kind": "release-train", "pattern": "release/19/plan-*"}}})

    def _graphql(self, number, base, head):
        # A row as the open listing returns it: the merge GitHub computed is read
        # beside the base it is computed against, and nothing here is assumed clean.
        return {"number": number, "baseRefName": base, "headRefName": head, "checks": "success",
                "mergeable": "MERGEABLE", "updatedAt": NOW.isoformat()}

    def test_declared_bases_and_the_declared_trunk_are_valid(self):
        queue = classify_open_pr_queue([
            self._graphql(1, "release/19/main", "feat/a"),
            self._graphql(2, "release/19/plan-04", "feat/b"),
            self._graphql(3, "trunk", "release/19/main"),
            self._graphql(4, "main", "feat/c"),
            self._graphql(5, "feat/stack", "feat/d"),
        ], now=NOW, policies=self.POLICIES)
        self.assertEqual([row["number"] for row in queue["ready"]], [1, 2, 3])
        self.assertEqual([row["number"] for row in queue["needs_decision"]], [4, 5])

    def test_a_shared_base_is_marked_and_a_dedicated_one_is_not(self):
        pulls = [self._graphql(1, "release/19/main", "feat/a"),
                 self._graphql(2, "release/19/plan-04", "alpha/looks-like-alpha"),
                 self._graphql(3, "release/19/main", "alpha/own")]
        report = build_lead_digest(_inputs(), hours=3.0, now=NOW, project="alpha",
                                   header_parser=parse_board_header, open_pulls=pulls,
                                   policies=self.POLICIES)
        rows = {row["number"]: row.get("shared_projects")
                for row in report["open_pr_queue"]["ready"]}
        # gamma's declared base outranks an alpha-looking head; the head narrows a shared one.
        self.assertEqual(rows, {1: ["alpha", "beta"], 3: None})

    def test_fetched_rows_keep_their_base_for_attribution(self):
        class Client:
            def get_json(self, path):
                return [{"number": 1, "created_at": NOW.isoformat(),
                         "head": {"ref": "feat/a"}, "base": {"ref": "release/19/plan-04"}}]
        pulled = fetch_pull_requests(Client(), "org/app", hours=3.0, now=NOW)
        rows = scope_pull_requests([pulled], project="gamma", policies=self.POLICIES)
        self.assertEqual([row["number"] for row in rows[0]["opened"]], [1])


class CircuitBreakerTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.breaker = CircuitBreaker(
            Budget(usd_per_hour=3.0, repeat_fail_limit=3), session_root=self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def test_usd_per_hour_breaker(self):
        over = self.breaker.decide(rolling_1h_usd=3.5, failure_streak=0)
        self.assertTrue(over.breached)
        self.assertEqual(over.kind, "budget")
        self.assertTrue(over.reason_hash)
        self.assertFalse(self.breaker.decide(rolling_1h_usd=3.0, failure_streak=0).breached)
        self.assertFalse(self.breaker.decide(rolling_1h_usd=0.5, failure_streak=0).breached)

    def test_repeat_fail_limit_breaker(self):
        tripped = self.breaker.decide(rolling_1h_usd=0.0, failure_streak=3)
        self.assertTrue(tripped.breached)
        self.assertEqual(tripped.kind, "repeat-failure")
        self.assertFalse(self.breaker.decide(rolling_1h_usd=0.0, failure_streak=2).breached)

    def test_budget_breach_outranks_the_streak(self):
        decision = self.breaker.decide(rolling_1h_usd=9.0, failure_streak=9)
        self.assertEqual(decision.kind, "budget")

    def test_observe_counts_an_identical_streak_and_rolls_up_spend(self):
        lane_dir = self.root / "alpha"
        lane_dir.mkdir()
        record = {"type": "message", "id": "e1",
                  "timestamp": (NOW - timedelta(minutes=5)).isoformat(),
                  "message": {"role": "assistant",
                              "usage": {"cost": {"total": 4.0}}}}
        (lane_dir / "s.jsonl").write_text(json.dumps(record) + "\n", encoding="utf-8")
        first = self.breaker.observe("alpha", exit_code=1, stderr_tail="boom 901",
                                     now=NOW)
        self.assertEqual(first["failure_streak"], 1)
        self.assertEqual(first["rolling_1h_usd"], 4.0)
        # The breaker ships in ``observe`` mode (``CA-2``): the budget breach is
        # reported as ``would_have_paused`` and nothing is stopped.
        self.assertEqual(first["breaker_mode"], OBSERVE_MODE)
        self.assertTrue(first["would_have_paused"])
        self.assertFalse(first["breached"])
        self.assertEqual(first["breaker_kind"], "budget")
        second = self.breaker.observe("alpha", exit_code=1, stderr_tail="boom 902",
                                      previous=first, now=NOW)
        self.assertEqual(second["failure_streak"], 2)
        self.assertIsNone(failure_fingerprint(0, "ok", ""))

    def test_enforce_mode_acts_on_the_same_verdicts(self):
        enforcing = CircuitBreaker(
            Budget(usd_per_hour=3.0, repeat_fail_limit=3), session_root=self.root,
            mode=ENFORCE_MODE)
        lane_dir = self.root / "alpha"
        lane_dir.mkdir()
        record = {"type": "message", "id": "e1",
                  "timestamp": (NOW - timedelta(minutes=5)).isoformat(),
                  "message": {"role": "assistant",
                              "usage": {"cost": {"total": 4.0}}}}
        (lane_dir / "s.jsonl").write_text(json.dumps(record) + "\n", encoding="utf-8")
        observed = enforcing.observe("alpha", exit_code=0, now=NOW)
        self.assertEqual(observed["rolling_1h_usd"], 4.0)
        self.assertTrue(observed["would_have_paused"])
        self.assertTrue(observed["breached"])
        self.assertEqual(observed["breaker_mode"], ENFORCE_MODE)

    def test_streak_breaker_reports_the_repeat_failure_in_both_modes(self):
        for mode, breached in ((None, False), (ENFORCE_MODE, True)):
            breaker = CircuitBreaker(Budget(usd_per_hour=3.0, repeat_fail_limit=3),
                                     session_root=self.root, mode=mode)
            observation = None
            for _ in range(3):
                observation = breaker.observe("beta", exit_code=2, stderr_tail="same",
                                              previous=observation, now=NOW)
            self.assertEqual(observation["failure_streak"], 3)
            self.assertEqual(observation["breaker_kind"], "repeat-failure")
            self.assertTrue(observation["would_have_paused"])
            self.assertEqual(observation["breached"], breached)

    def test_an_unknown_shape_breaches_loudly_and_fails_closed(self):
        lane_dir = self.root / "gamma"
        lane_dir.mkdir()
        (lane_dir / "s.jsonl").write_text(
            json.dumps({"type": "mystery", "id": "x1", "timestamp": NOW.isoformat(),
                        "usage": {"input": 1, "cost": {"total": 0.5}}}) + "\n",
            encoding="utf-8")
        observed = self.breaker.observe("gamma", exit_code=0, now=NOW)
        # Unknown is its own verdict, and it holds in *both* modes: a read that
        # failed is never published as a partial spend.
        self.assertFalse(observed["known"])
        self.assertIsNone(observed["rolling_1h_usd"])
        self.assertEqual(observed["breaker_kind"], "loud-unknown")
        self.assertTrue(observed["breached"])
        self.assertIn("unknown OMP shape", observed["pause_reason"])

    def test_an_unpriced_row_is_unknown_and_names_the_child(self):
        lane_dir = self.root / "delta"
        lane_dir.mkdir()
        (lane_dir / "s.jsonl").write_text(
            json.dumps({"type": "message", "id": "e1", "timestamp": NOW.isoformat(),
                        "message": {"role": "assistant", "usage": {"input": 5}}}) + "\n",
            encoding="utf-8")
        observed = self.breaker.observe("delta", exit_code=0, now=NOW)
        self.assertFalse(observed["known"])
        self.assertIsNone(observed["rolling_1h_usd"])
        self.assertEqual(observed["turns"], 1)
        self.assertEqual(observed["unpriced_share"], 1.0)
        self.assertIn("unpriced", observed["pause_reason"])

    def test_the_breaker_mode_travels_with_the_budget_block(self):
        self.assertEqual(parse_budget({"budget": {"mode": "enforce"}}).mode, ENFORCE_MODE)
        self.assertEqual(parse_budget({}).mode, OBSERVE_MODE)
        self.assertIs(CircuitBreaker({"mode": "enforce"},
                                     session_root=self.root).mode, ENFORCE_MODE)
        with self.assertRaises(ValueError):
            parse_budget({"budget": {"mode": "sometimes"}})


class CarryUsageTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.recorded = {
            "sessionPath": "/somewhere/old.jsonl",
            "turns": 7,
            "tokens": {"input": 100, "output": 20, "total": 120},
            "cost": {"input": 1.0, "output": 0.25, "total": 1.25},
        }

    def tearDown(self):
        self._tmp.cleanup()

    def test_missing_session_keeps_the_recorded_usage(self):
        for missing in (None, self.root / "absent.jsonl"):
            carried = carry_usage(self.recorded, missing)
            self.assertEqual(carried, self.recorded)
            self.assertEqual(carried["cost"]["total"], 1.25)
            self.assertEqual(carried["turns"], 7)

    def test_live_session_wins_while_running(self):
        session = self.root / "live.jsonl"
        children = session.with_suffix("")
        children.mkdir()
        records = [
            {"type": "message", "id": "e1", "timestamp": NOW.isoformat(),
             "message": {"role": "assistant",
                         "usage": {"input": 10, "output": 5, "totalTokens": 15,
                                   "cost": {"input": 0.1, "output": 0.05, "total": 0.15}}}},
            {"type": "message", "id": "e2", "timestamp": NOW.isoformat(),
             "message": {"role": "assistant",
                         "usage": {"input": 20, "output": 6, "totalTokens": 26,
                                   "cost": {"input": 0.2, "output": 0.06, "total": 0.26}}}},
            {"type": "message", "id": "u1", "timestamp": NOW.isoformat(),
             "message": {"role": "user", "content": "go"}},
        ]
        session.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
        # A nested subagent transcript belongs to the same session tree, so the
        # live rollup covers it too (the three legacy copies read only the root).
        (children / "agent-child.jsonl").write_text(json.dumps(
            {"type": "message", "id": "e3", "timestamp": NOW.isoformat(),
             "message": {"role": "assistant",
                         "usage": {"input": 4, "output": 1, "totalTokens": 5,
                                   "cost": {"input": 0.04, "output": 0.01, "total": 0.05}}}})
            + "\n", encoding="utf-8")
        carried = carry_usage(self.recorded, session)
        self.assertEqual(carried["turns"], 3)
        self.assertEqual(carried["tokens"]["total"], 46)
        self.assertEqual(carried["cost"]["total"], 0.46)
        self.assertEqual(carried["sessionPath"], str(session))

    def test_an_unpriced_live_row_reads_unknown_and_never_a_stale_total(self):
        session = self.root / "unpriced.jsonl"
        session.write_text(json.dumps(
            {"type": "message", "id": "e1", "timestamp": NOW.isoformat(),
             "message": {"role": "assistant", "usage": {"input": 7}}}) + "\n",
            encoding="utf-8")
        parsed = parse_session_usage(session)
        self.assertTrue(parsed["exists"])
        self.assertEqual(parsed["turns"], 1)
        self.assertIsNone(parsed["cost"]["total"])
        self.assertEqual(parsed["unpriced_share"], 1.0)
        # The live tree is what the lane's spend reads now, so an unpriced row
        # is published as unknown — not as the stale total, and never ``$0.00``.
        carried = carry_usage(self.recorded, session)
        self.assertIsNone(carried["cost"]["total"])
        self.assertEqual(carried["turns"], 1)
        self.assertNotEqual(carried["cost"]["total"], 0.0)

    def test_parse_session_usage_reports_a_missing_file(self):
        parsed = parse_session_usage(self.root / "nope.jsonl")
        self.assertFalse(parsed["exists"])
        self.assertEqual(parsed["turns"], 0)
        self.assertIsNone(parsed["cost"]["total"])
        self.assertTrue(parsed["unknown"])

    def test_parse_session_usage_refuses_an_unknown_shape_loudly(self):
        session = self.root / "future.jsonl"
        session.write_text(json.dumps(
            {"type": "mystery", "id": "x1", "timestamp": NOW.isoformat(),
             "usage": {"input": 1}}) + "\n", encoding="utf-8")
        parsed = parse_session_usage(session)
        self.assertTrue(parsed["exists"])
        self.assertIsNone(parsed["cost"]["total"])
        self.assertIn("unknown OMP shape", " ".join(parsed["unknown"]))


class HostLimitsTests(unittest.TestCase):
    def setUp(self):
        self.limits = HostLimits(max_concurrent_local_workers=3,
                                 max_local_workers_per_lane=1,
                                 min_free_disk_gib=10.0)

    def test_host_wide_cap_refuses_the_fourth_worker(self):
        verdict = self.limits.admits(lane="delta", running_by_lane={"a": 1, "b": 1, "c": 1})
        self.assertFalse(verdict.ok)
        self.assertEqual(verdict.code, "host-cap")
        allowed = self.limits.admits(lane="delta", running_by_lane={"a": 1, "b": 1})
        self.assertTrue(allowed.ok)

    def test_per_lane_cap_refuses_a_second_worker(self):
        verdict = self.limits.admits(lane="a", running_by_lane={"a": 1})
        self.assertFalse(verdict.ok)
        self.assertEqual(verdict.code, "lane-cap")
        self.assertTrue(self.limits.admits(lane="a", running_by_lane={"a": 0, "b": 1}).ok)

    def test_disk_floor_refuses_a_low_disk_host(self):
        verdict = self.limits.admits(lane="a", running_by_lane={}, free_disk_gib=2.0)
        self.assertFalse(verdict.ok)
        self.assertEqual(verdict.code, "disk")
        self.assertTrue(
            self.limits.admits(lane="a", running_by_lane={}, free_disk_gib=40.0).ok)

    def test_parse_clamps_unusable_values_to_the_defaults(self):
        parsed = parse_host_limits({"hostLimits": {"maxConcurrentLocalWorkers": "nope",
                                                   "maxLocalWorkersPerLane": 0,
                                                   "minFreeDiskGib": -5,
                                                   "targetedTestsOnly": "yes"}})
        self.assertEqual(parsed.max_concurrent_local_workers, 3)
        self.assertEqual(parsed.max_local_workers_per_lane, 1)
        self.assertEqual(parsed.min_free_disk_gib, 0.0)
        self.assertTrue(parsed.targeted_tests_only)
        self.assertEqual(parse_host_limits(None), HostLimits())

    def test_validate_reports_a_contradictory_declaration(self):
        bad = HostLimits(max_concurrent_local_workers=1, max_local_workers_per_lane=2)
        self.assertTrue(bad.validate())
        self.assertEqual(HostLimits().validate(), [])

    def test_lane_config_inherits_the_document_caps(self):
        lane = LaneConfig.from_mapping({"name": "alpha", "projects": ["p-alpha"]}, cfg={
            "budget": {"usd_per_hour": 1.5, "repeat_fail_limit": 5},
            "hostLimits": {"maxConcurrentLocalWorkers": 2, "maxLocalWorkersPerLane": 1},
        })
        self.assertEqual(lane.name, "alpha")
        self.assertEqual(lane.budget, Budget(usd_per_hour=1.5, repeat_fail_limit=5))
        self.assertEqual(lane.host_limits.max_concurrent_local_workers, 2)
        self.assertEqual(lane.projects, ("p-alpha",))
        self.assertEqual(parse_budget({"budget": {"usd_per_hour": "x"}}), Budget())

    def test_load_lane_config_rejects_a_contradictory_document(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "lane-config.json"
            path.write_text(json.dumps({"lanes": [], "hostLimits": {
                "maxConcurrentLocalWorkers": 1, "maxLocalWorkersPerLane": 3}}),
                encoding="utf-8")
            with self.assertRaises(ValueError):
                load_lane_config(path)


class LockTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.lock = Path(self._tmp.name) / "nested" / "lane.lock"

    def tearDown(self):
        self._tmp.cleanup()

    def test_the_writer_lock_admits_exactly_one_holder(self):
        first = acquire_flock(self.lock)
        self.assertIsNotNone(first)
        try:
            self.assertIsNone(acquire_flock(self.lock))
            self.assertTrue(self.lock.is_file())
        finally:
            release_flock(first)
        second = acquire_flock(self.lock)
        self.assertIsNotNone(second)
        release_flock(second)

    def test_flock_context_manager_yields_a_held_fd(self):
        with flock(self.lock) as held:
            self.assertIsNotNone(held)
            with flock(self.lock) as contended:
                self.assertIsNone(contended)
        with flock(self.lock) as reacquired:
            self.assertIsNotNone(reacquired)

    def test_atomic_write_json_replaces_the_whole_document(self):
        target = Path(self._tmp.name) / "status.json"
        atomic_write_json(target, {"b": 2, "a": 1})
        atomic_write_json(target, {"a": 1})
        self.assertEqual(json.loads(target.read_text(encoding="utf-8")), {"a": 1})


class RuntimeHygieneTests(unittest.TestCase):
    """The extraction's whole point: core names no operator, workspace or consumer."""

    FORBIDDEN = ("/Users/", "~/Documents", "personal-relay", "astrid-dev",
                 "dispatch-1213", "OPENAI_API_KEY", "ANTHROPIC_API_KEY")

    #: Vendor model identifiers must never appear in core: routes are data.
    VENDOR_MODELS = ("deepseek", "claude", "gpt-", "gemini", "GLM-", "astra",
                     "luna", "terra", "haiku", "sonnet", "opus")

    def test_modules_name_no_operator_path_or_workspace(self):
        for module in (brief_mod, lanes_mod, digest_mod, routing_mod):
            source = Path(module.__file__).read_text(encoding="utf-8")
            for needle in self.FORBIDDEN:
                self.assertNotIn(needle, source, f"{module.__name__} names {needle!r}")

    def test_core_modules_name_no_vendor_model(self):
        from otto import managed_models

        for module in (brief_mod, routing_mod, managed_models):
            source = Path(module.__file__).read_text(encoding="utf-8").lower()
            for needle in self.VENDOR_MODELS:
                self.assertNotIn(needle, source,
                                 f"{module.__name__} hardcodes a model family {needle!r}")

    def test_package_exports_resolve(self):
        import otto.runtime as runtime

        for name in runtime.__all__:
            self.assertTrue(hasattr(runtime, name), name)


if __name__ == "__main__":
    unittest.main()
