#!/usr/bin/env python3
"""MR-6 external non-Astrid graduation proof for multi-repo delivery.

Exercises MR-1 through MR-5 end to end on an unrelated two-repository fixture
(``lib-schema`` and ``app-client``) plus disposable single-repo and
release-train workspaces, with zero Astrid imports or checkouts.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from otto import checks, templates
from otto.packs.delivery import consumer_contract, landing_scope, release_graph, release_train, snapshot
from otto.config import load_workspace

IDENTITY = {
    "GIT_AUTHOR_NAME": "MR-6 Fixture",
    "GIT_AUTHOR_EMAIL": "mr6@example.test",
    "GIT_COMMITTER_NAME": "MR-6 Fixture",
    "GIT_COMMITTER_EMAIL": "mr6@example.test",
    "GIT_AUTHOR_DATE": "2026-12-18T20:00:00Z",
    "GIT_COMMITTER_DATE": "2026-12-18T20:00:00Z",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_SYSTEM": "/dev/null",
}

WORKSPACE_CONFIG = """version = 1
[workspace]
name = "acme-multi"
skill_namespace = "acme-multi-"
[paths]
items = "items"
[ids.project]
policy = "slug"
source = "parent"
[[record_kinds]]
name = "project"
root = "items"
files = ["*/plan.md"]
reader = "headers"
pack = true
"""


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=repo,
        text=True,
        capture_output=True,
        check=True,
        env={**os.environ, **IDENTITY},
    )
    return proc.stdout.strip()


def _init_repo(path: Path, files: dict[str, str], message: str) -> str:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-q", "-b", "main")
    for rel, content in sorted(files.items()):
        target = path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    _git(path, "add", ".")
    _git(path, "commit", "-q", "-m", message)
    return _git(path, "rev-parse", "HEAD")


def _commit(path: Path, files: dict[str, str], message: str) -> str:
    for rel, content in sorted(files.items()):
        target = path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    _git(path, "add", ".")
    _git(path, "commit", "-q", "-m", message)
    return _git(path, "rev-parse", "HEAD")


def _pack_shape_errors(ws_root: Path) -> list[str]:
    ws = load_workspace(ws_root)
    reg = checks.workspace_registry(ws, include_prerequisite_errors=True)
    entry = next(item for item in reg if item.id == "pack-shape")
    return list(entry.run(checks.Context(ws_root)))


def run_graduation() -> dict:
    assert "astrid" not in sys.modules, "graduation fixture must not import astrid"

    with tempfile.TemporaryDirectory(prefix="otto-mr6-") as tmp:
        root = Path(tmp).resolve()
        remotes = root / "remotes"
        work = root / "work"

        # 1. Create two unrelated bare-style local remote repos and working clones.
        schema_remote = remotes / "lib-schema"
        client_remote = remotes / "app-client"
        schema_base = _init_repo(
            schema_remote,
            {"schema/exports.json": json.dumps({"fields": ["id", "title"]}, indent=2) + "\n"},
            "lib-schema: initial export",
        )
        client_base = _init_repo(
            client_remote,
            {"client/reader.py": "FIELDS = ('id', 'title')\n"},
            "app-client: initial consumer",
        )

        # Cross-repo coordinated change: add `revision` to producer and consumer.
        schema_head = _commit(
            schema_remote,
            {"schema/exports.json": json.dumps({"fields": ["id", "title", "revision"]}, indent=2) + "\n"},
            "lib-schema: export revision field",
        )
        client_head = _commit(
            client_remote,
            {"client/reader.py": "FIELDS = ('id', 'title', 'revision')\n"},
            "app-client: consume revision field",
        )

        schema_wc = work / "lib-schema"
        client_wc = work / "app-client"
        _git(root, "clone", "-q", str(schema_remote), str(schema_wc))
        _git(root, "clone", "-q", str(client_remote), str(client_wc))

        # --- MR-1: Workspace snapshot lockfile ---
        snap_path = work / "snapshot.json"
        snap = snapshot.capture_workspace({"lib-schema": schema_wc, "app-client": client_wc})
        snapshot.write_snapshot(snap_path, snap)
        reloaded = snapshot.read_snapshot(snap_path)
        assert reloaded == snap
        drift_clean = snapshot.detect_drift(reloaded, {"lib-schema": schema_wc, "app-client": client_wc})
        assert drift_clean["clean"], drift_clean

        # Drift detection on moved working copy + checkout reproduction
        moved_sha = _commit(schema_wc, {"schema/exports.json": '{"fields": ["drifted"]}\n'}, "local drift")
        drift_moved = snapshot.detect_drift(reloaded, {"lib-schema": schema_wc, "app-client": client_wc})
        assert drift_moved["moved"] == ["lib-schema"] and not drift_moved["clean"], drift_moved
        for step in snapshot.checkout_plan(reloaded):
            _git(Path(step["path"]), *step["command"][1:])
        assert snapshot.resolve_head_sha(schema_wc) == schema_head
        assert snapshot.detect_drift(reloaded, {"lib-schema": schema_wc, "app-client": client_wc})["clean"]

        # ENV exit 3 on missing repo
        env_exit_code = None
        try:
            snapshot.resolve_head_sha(work / "nonexistent-repo")
        except snapshot.SnapshotEnvironmentError as exc:
            env_exit_code = exc.exit_code
        assert env_exit_code == snapshot.ENV_EXIT_CODE == 3

        # --- MR-2: Cross-repo release graph ---
        graph = release_graph.capture_graph(
            "train-1",
            [
                {"name": "lib-schema", "url": str(schema_remote), "branch": "main", "base": schema_base},
                {"name": "app-client", "url": str(client_remote), "branch": "main", "base": client_base},
            ],
            carried=[{"id": "ACME-9", "project": "acme-client", "reason": "carried from train-0", "state": "unfinished"}],
        )
        graph_text = release_graph.dumps(graph)
        resolved = release_graph.resolve_graph(release_graph.loads(graph_text))
        assert resolved["ok"] and not resolved["problems"], resolved
        assert len(resolved["carried"]) == 1 and resolved["carried"][0]["id"] == "ACME-9"

        # Forged local branch is refused
        forged_wc = work / "forged-client"
        _git(root, "clone", "-q", str(client_remote), str(forged_wc))
        _commit(forged_wc, {"client/reader.py": "FORGED = True\n"}, "forged local commit")
        forged_refused = False
        try:
            release_graph.resolve_graph(
                release_graph.loads(graph_text), local={"app-client": str(forged_wc)}
            )
        except release_graph.ForgedBranchError:
            forged_refused = True
        assert forged_refused, "expected ForgedBranchError for forged local branch"
        # --- MR-3: Repo-qualified scope enforcement ---
        declared_scope = {
            "lib-schema": ["schema/**"],
            "app-client": ["client/**"],
        }
        actual_changes = {
            "lib-schema": _git(schema_remote, "diff", "--name-only", f"{schema_base}..{schema_head}").splitlines(),
            "app-client": _git(client_remote, "diff", "--name-only", f"{client_base}..{client_head}").splitlines(),
        }
        scope_ok = landing_scope.prove_scope(declared_scope, actual_changes)
        assert scope_ok["in_scope"], scope_ok

        scope_bad = landing_scope.prove_scope(
            declared_scope,
            {**actual_changes, "app-client": [*actual_changes["app-client"], "deploy/prod.yaml"]},
        )
        assert not scope_bad["in_scope"] and any(
            r["repo"] == "app-client" and r["path"] == "deploy/prod.yaml" for r in scope_bad["refusals"]
        ), scope_bad

        # --- MR-4: Producer-consumer contract check ---
        contract_ok_doc = {
            "producers": {"lib-schema": {"exports.json": ["id", "title", "revision"]}},
            "consumers": {
                "app-client": [
                    {"producer": "lib-schema", "artifact": "exports.json", "reads": ["id", "revision"]}
                ]
            },
        }
        contract_ok = consumer_contract.prove_contract(contract_ok_doc)
        assert contract_ok["compatible"], contract_ok

        contract_bad_doc = {
            "producers": {"lib-schema": {"exports.json": ["id", "title"]}},
            "consumers": contract_ok_doc["consumers"],
        }
        contract_bad = consumer_contract.prove_contract(contract_bad_doc)
        assert not contract_bad["compatible"] and any("revision" in r for r in contract_bad["reasons"])

        # --- MR-5: Optional release-train template + manifest + gates ---
        steps = [
            {"id": "schema", "repository": "lib-schema"},
            {"id": "client", "repository": "app-client", "needs": ["schema"]},
        ]
        manifest = release_train.freeze("acme-train-1", graph_text, steps=steps, owner="acme-owner")
        manifest_path = work / release_train.MANIFEST_NAME
        release_train.write_manifest(manifest_path, manifest)
        manifest_text = manifest_path.read_text(encoding="utf-8")
        assert release_train.read_manifest(manifest_path) == manifest

        # Immutable re-read refuses mutation
        tampered = json.loads(manifest_text)
        tampered["owner"] = "impostor"
        mutated_refused = False
        try:
            release_train.loads(json.dumps(tampered))
        except release_train.ManifestMutationError:
            mutated_refused = True
        assert mutated_refused

        # Cycle rejected at freeze
        cycle_refused = False
        try:
            release_train.freeze(
                "cyclic",
                graph_text,
                steps=[
                    {"id": "a", "repository": "lib-schema", "needs": ["b"]},
                    {"id": "b", "repository": "app-client", "needs": ["a"]},
                ],
                owner="acme-owner",
            )
        except release_train.CycleError:
            cycle_refused = True
        assert cycle_refused

        # Check default provider lookup (records whether release_train_gate is installed)
        approval = {"decision": "approved", "digest": manifest["digest"], "actor": "acme-owner"}
        default_provider_check = release_train.publish(
            manifest_text, graph_text=graph_text, approval=approval, done=["schema", "client"]
        )

        # Real composed gates built directly on MR-3 and MR-4 (no mocks)
        composed_gates = {
            release_train.SCOPE_GATE: lambda _m, _g: landing_scope.prove_scope(declared_scope, actual_changes)["reasons"],
            release_train.CONTRACT_GATE: lambda _m, _g: consumer_contract.prove_contract(contract_ok_doc)["reasons"],
        }

        # Refused without owner approval
        no_approval = release_train.publish(
            manifest_text, graph_text=graph_text, gates=composed_gates, approval=None, done=["schema", "client"]
        )
        assert not no_approval["published"] and any("owner approval" in p for p in no_approval["problems"])

        # Published with all gates + owner approval
        published = release_train.publish(
            manifest_text, graph_text=graph_text, gates=composed_gates, approval=approval, done=["schema", "client"]
        )
        assert published["published"] and published["ok"], published

        # Template selection check: release-train workspace passes otto check; single-repo unchanged
        ws_root = root / "workspace"
        (ws_root / "items").mkdir(parents=True)
        (ws_root / "otto.toml").write_text(WORKSPACE_CONFIG, encoding="utf-8")
        ws = load_workspace(ws_root)

        # Single-repo standard project selects nothing
        std_files = templates.project_template_files(ws, title="Solo")
        for name, content in std_files.items():
            target = ws_root / "items" / "solo" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        assert "manifest.md" not in std_files
        assert _pack_shape_errors(ws_root) == []

        # Multi-repo project deliberately selects release-train
        train_files = templates.project_template_files(ws, "release-train", title="Train One")
        for name, content in train_files.items():
            target = ws_root / "items" / "train-one" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        assert "manifest.md" in train_files
        assert _pack_shape_errors(ws_root) == []

        assert "astrid" not in sys.modules

        return {
            "fixture_repos": {
                "lib-schema": {"base": schema_base, "head": schema_head, "drifted_sha": moved_sha},
                "app-client": {"base": client_base, "head": client_head},
            },
            "mr1_snapshot": {
                "clean": drift_clean["clean"],
                "drift_detected": drift_moved["moved"],
                "env_exit_code": env_exit_code,
                "checkout_restored": True,
            },
            "mr2_release_graph": {
                "resolved_ok": resolved["ok"],
                "carried_ids": [c["id"] for c in resolved["carried"]],
                "forged_branch_refused": forged_refused,
            },
            "mr3_landing_scope": {
                "actual_changes": actual_changes,
                "in_scope": scope_ok["in_scope"],
                "out_of_scope_refused": not scope_bad["in_scope"],
            },
            "mr4_consumer_contract": {
                "compatible": contract_ok["compatible"],
                "broken_export_refused": not contract_bad["compatible"],
            },
            "mr5_release_train": {
                "manifest_digest": manifest["digest"],
                "mutation_refused": mutated_refused,
                "cycle_refused": cycle_refused,
                "unapproved_refused": not no_approval["published"],
                "published": published["published"],
                "single_repo_unchanged": True,
                "release_train_otto_check_clean": True,
                "default_provider_lookup_published": default_provider_check["published"],
                "default_provider_lookup_problems": default_provider_check["problems"],
            },
            "astrid_imported": "astrid" in sys.modules,
        }


if __name__ == "__main__":
    summary = run_graduation()
    print(json.dumps(summary, indent=2, sort_keys=True))
