#!/usr/bin/env python3
"""Build frozen_registry.json: the single canonical corpus for the Otto semantic inventory.

Phase 1 output. Purely descriptive: capability registry, domain concept vocabulary and
the 6-slice disjoint work partition over all 174 framework code units.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import inventory_config  # noqa: E402

# Resolved in main() from --config / --work-dir.
WORK = Path(inventory_config.DEFAULT_WORK_DIRNAME)
RI: dict = {}
P0: dict = {}
FRAMEWORK_UNITS: set[str] = set()
ALL_UNIT_PATHS: set[str] = set()
LOC: dict = {}
KIND: dict = {}

# --------------------------------------------------------------------------------------
# 12 controlled domains
# --------------------------------------------------------------------------------------
DOMAINS = [
    ("core-records", "S1",
     "Authored record kinds, stable identities, typed relations, lifecycle dates and the workspace declaration that binds them to sources."),
    ("checks-views-templates", "S1",
     "Declared checks, generated views and the record/project template packs that project the record graph."),
    ("transitions-effects", "S2",
     "Named guard-first transitions, their declaration binding and the effects they run."),
    ("task-dispatch", "S2",
     "Task admission, capacity custody, holder state, role queues, dispatch views and review budgets."),
    ("boards-health-github", "S3",
     "Board message exchange, GitHub reads and their shared rate budget, health roster, per-tick adherence and readiness records."),
    ("delivery-release-contrib", "S3",
     "Contribution decisions, delivery guards, landing scope and the cross-repo release graph and train."),
    ("runtime-routing-briefs", "S4",
     "Execution contexts, role briefs, lane supervision, model routing, allocation and the lead digest."),
    ("aws-fleet", "S4",
     "The EC2 fleet transport, worker task driver, pinned CPU image and offline deployment preview."),
    ("hosts-sessions-wake", "S5",
     "Host adapter contract and implementations, session history, worker checkpoints, wake leases and idle detection."),
    ("calibration", "S6",
     "Blind calibration campaigns: corpus, case capture, actor arms, containment, judging, ledger and EC2 shards."),
    ("skills-guidance", "S6",
     "Markdown-first skill packaging plus the shipped guidance, role and workstream packs."),
    ("integrations-cli-ops", "S6",
     "CLI entrypoint glue, packaging and repo metadata, CI workflows and the issue-channel integration."),
]

# --------------------------------------------------------------------------------------
# 6 controlled layers
# --------------------------------------------------------------------------------------
LAYERS = [
    ("core-primitive",
     "Dependency-light immutable building blocks that many capabilities share and that carry no workspace policy of their own.",
     ["otto/ids.py", "otto/records.py", "otto/markdown.py", "otto/dispatch_types.py"]),
    ("workspace-model",
     "The parsed representation of a workspace's authored declaration: kinds, relations, paths, pins and resolved source locations.",
     ["otto/config.py", "otto/relationships.py", "otto/pipelines.py", "docs/contract.md"]),
    ("workflow-engine",
     "Ordered execution machinery that turns declared guards, commands, effects and views into runs over one snapshot.",
     ["otto/transitions.py", "otto/effects.py", "otto/dispatch_state.py", "otto/dispatch_commands.py"]),
    ("policy-guard",
     "Read-only admission, refusal and readiness evaluation that decides whether a requested action proceeds.",
     ["otto/delivery_guards.py", "otto/policies.py", "otto/dispatch_admission.py", "otto/ready.py"]),
    ("runtime-infra",
     "Process, host, fleet and scheduling substrate that starts, observes and stops long-lived sessions.",
     ["otto/hosts/base.py", "otto/runtime/launch.py", "otto/wake.py", "deploy/aws/driver/ec2_fleet_transport.py"]),
    ("packaging-eval-bridge",
     "Boundaries that ship, install or measure Otto content: distribution metadata, skill packages, guidance packs and evaluation harnesses.",
     ["pyproject.toml", "otto/skills/builder.py", "otto/agent_tests.py", "otto/calibration/controller.py"]),
]

# --------------------------------------------------------------------------------------
# unit -> owning domain (exact partition of the 174 framework code units)
# --------------------------------------------------------------------------------------
#: declared (domain, paths) ownership, validated against the inputs in main()
_UNIT_OWNERSHIP: list[tuple[str, tuple[str, ...]]] = []
UNIT_DOMAIN: dict[str, str] = {}


def own(domain: str, *paths: str) -> None:
    _UNIT_OWNERSHIP.append((domain, paths))


own("aws-fleet",
    "deploy/aws/driver/client.py", "deploy/aws/driver/ec2_cli.py",
    "deploy/aws/driver/ec2_fleet_transport.py", "deploy/aws/driver/ec2_parity.py",
    "deploy/aws/driver/ec2_task_driver.py", "deploy/aws/driver/errors.py",
    "deploy/aws/driver/ledger.py", "deploy/aws/driver/model.py",
    "deploy/aws/driver/transport.py", "deploy/aws/driver/__init__.py",
    "deploy/aws/driver/README.md", "deploy/aws/image/image.py",
    "deploy/aws/image/README.md", "deploy/aws/image/image.toml",
    "deploy/aws/plan/preview.py", "deploy/aws/plan/README.md")

own("calibration",
    "otto/calibration/__init__.py", "otto/calibration/_ns_proxy_bridge.py",
    "otto/calibration/capture.py", "otto/calibration/card.py", "otto/calibration/cli.py",
    "otto/calibration/controller.py", "otto/calibration/corpus.py", "otto/calibration/ec2.py",
    "otto/calibration/judge.py", "otto/calibration/ledger.py", "otto/calibration/models.py",
    "otto/calibration/providers.py", "otto/calibration/proxy.py", "otto/calibration/sandbox.py",
    "otto/calibration/snapshot.py")

own("integrations-cli-ops",
    "otto/cli.py", "otto/__init__.py", "otto/starter/", "pyproject.toml",
    ".github/workflows/dev-workspace.yml", ".github/workflows/otto-contribution-auto-merge.yml",
    ".github/workflows/otto-release-tag-version.yml", ".github/workflows/review-limits.yml",
    ".github/workflows/test.yml", ".gitignore", "AGENTS.md", "LICENSE", "README.md",
    "scripts/resolve_otto_pin.py",
    "integrations/issue-channel/", "integrations/issue-channel/adapters/omp/",
    "integrations/issue-channel/core/", "integrations/issue-channel/examples/",
    "integrations/issue-channel/integrations/astrid/", "integrations/issue-channel/integrations/otto/",
    "integrations/issue-channel/server/", "integrations/issue-channel/tests/")

own("skills-guidance",
    "otto/skills/__init__.py", "otto/skills/builder.py", "otto/skills/documents.py",
    "otto/skills/installer.py", "otto/workstreams.py", "otto/agent_tests.py",
    "guidance/core-docs", "guidance/references/", "guidance/roles/", "guidance/workstreams/",
    "docs/workstreams.md")

own("hosts-sessions-wake",
    "otto/hosts/__init__.py", "otto/hosts/base.py", "otto/hosts/issue_handoff.py",
    "otto/hosts/linux_scheduler.py", "otto/hosts/omp_controller.py", "otto/hosts/omp_relay.py",
    "otto/hosts/schedule.py", "otto/hosts/session_index.py", "otto/hosts/worker_checkpoint.py",
    "otto/hosts/worker_health.py", "otto/hosts/worker_inventory.py",
    "otto/wake.py", "otto/dedication.py", "otto/idle_detection.py", "otto/host_profile.py",
    "otto/session_logs/__init__.py", "otto/session_logs/inventory.py",
    "scripts/dispatcher_guard.py")

own("runtime-routing-briefs",
    "otto/runtime/__init__.py", "otto/runtime/allocation.py", "otto/runtime/brief.py",
    "otto/runtime/context.py", "otto/runtime/lanes.py", "otto/runtime/launch.py",
    "otto/runtime/lead_digest.py", "otto/runtime/routing.py", "otto/runtime/schedules.py",
    "otto/runtime/supervisor.py",
    "otto/lanes.py", "otto/managed_models.py", "otto/runs.py",
    "examples/model-allocation.yaml", "examples/model-routing.yaml",
    "templates/loop/", "templates/vision/")

own("task-dispatch",
    "otto/dispatch_admission.py", "otto/dispatch_capacity.py", "otto/dispatch_commands.py",
    "otto/dispatch_config.py", "otto/dispatch_decisions.py", "otto/dispatch_events.py",
    "otto/dispatch_holders.py", "otto/dispatch_known_red.py", "otto/dispatch_ports.py",
    "otto/dispatch_queues.py", "otto/dispatch_review.py", "otto/dispatch_state.py",
    "otto/dispatch_types.py", "otto/dispatch_views.py",
    "scripts/check_review_limits.py", "scripts/review_budget.py", "scripts/fleet_operations.py",
    "scripts/fleet_review_budget.py", "scripts/fleet_tasks.py", "scripts/review-stops.toml",
    "templates/dispatch/")

own("boards-health-github",
    "otto/boards.py", "otto/gh.py", "otto/github_budget.py", "otto/health.py",
    "otto/adherence.py", "otto/usage.py", "otto/ready.py", "otto/shared_reads.py",
    ".github/ISSUE_TEMPLATE/intake.md", "scripts/lane_checkpoint.py", "templates/hub/")

own("delivery-release-contrib",
    "otto/contribution.py", "otto/contribution_auto_merge.py", "otto/contribution_intake.py",
    "otto/contribution_setup.py", "otto/chunks.py", "otto/delivery.py", "otto/delivery_guards.py",
    "otto/landing_scope.py", "otto/policies.py", "otto/release_graph.py", "otto/release_train.py",
    "otto/consumer_contract.py", "scripts/check_release_version.py", "RELEASING.md",
    "templates/contribution/", "templates/delivery/", "templates/release-train/")

own("core-records",
    "otto/config.py", "otto/git.py", "otto/ids.py", "otto/lifecycle.py", "otto/markdown.py",
    "otto/milestones.py", "otto/pipelines.py", "otto/records.py", "otto/relationships.py",
    "otto/repos.py", "otto/snapshot.py", "otto/tables.py", "docs/contract.md")

own("checks-views-templates",
    "otto/checks.py", "otto/conformance.py", "otto/impact.py", "otto/templates.py",
    "otto/views.py", "templates/marketing/", "templates/project/", "templates/standard/")

own("transitions-effects",
    "otto/builtins.py", "otto/declarations.py", "otto/effects.py", "otto/transitions.py",
    "otto/send.py")

def _load_inputs(work_dir: Path) -> None:
    """Read the Phase 0 inputs and validate the unit-ownership partition."""
    global WORK, RI, P0, FRAMEWORK_UNITS, ALL_UNIT_PATHS, LOC, KIND, UNIT_DOMAIN
    WORK = Path(work_dir)
    RI = json.loads((WORK / "registry_input.json").read_text())
    P0 = json.loads((WORK / "phase0.json").read_text())
    FRAMEWORK_UNITS = {u["path"] for u in P0["code_units"] if u["repo_role"] == "framework"}
    ALL_UNIT_PATHS = {u["path"] for u in P0["code_units"]}
    LOC = {u["path"]: u["loc"] for u in P0["code_units"]}
    KIND = {u["path"]: u.get("artifact_kind") for u in P0["code_units"]}
    UNIT_DOMAIN = {}
    for domain, paths in _UNIT_OWNERSHIP:
        for p in paths:
            assert p in FRAMEWORK_UNITS, f"{p} is not a framework code unit"
            assert p not in UNIT_DOMAIN, f"{p} already owned by {UNIT_DOMAIN[p]}"
            UNIT_DOMAIN[p] = domain
    assert set(UNIT_DOMAIN) == FRAMEWORK_UNITS, sorted(FRAMEWORK_UNITS ^ set(UNIT_DOMAIN))
    assert len(UNIT_DOMAIN) == 174, len(UNIT_DOMAIN)

# --------------------------------------------------------------------------------------
# capabilities
# --------------------------------------------------------------------------------------
# (id, name, domain, layer, purpose, primary_units, supporting_assets)
CAPABILITIES = [
    # ---- core-records (S1)
    ("cap.records.markdown-and-records", "Markdown record readers and the trusted loader boundary", "core-records", "core-primitive",
     "Read authored Markdown into located records and expose the loader boundary that certifies which workspace inputs were read.",
     ["otto/markdown.py", "otto/records.py", "otto/git.py"], ["docs/contract.md"]),
    ("cap.records.identity-and-relations", "Stable identities, typed relations and located tables", "core-records", "core-primitive",
     "Assign stable textual identities, resolve declared sources bidirectionally, and index immutable typed links and row addresses.",
     ["otto/ids.py", "otto/relationships.py", "otto/tables.py"], ["docs/contract.md"]),
    ("cap.records.declared-vocabulary", "Lifecycle, milestone and pipeline vocabulary", "core-records", "workspace-model",
     "Carry the declared lifecycle statuses, dates, milestones and pipeline stages that records are measured against.",
     ["otto/lifecycle.py", "otto/milestones.py", "otto/pipelines.py"], ["docs/contract.md"]),
    ("cap.records.workspace-declaration", "Workspace declaration parsing and validation", "core-records", "workspace-model",
     "Parse otto.toml, retain authored source locations, validate every declaration and resolve the workspace root.",
     ["otto/config.py"], ["docs/contract.md"]),
    ("cap.records.repository-registry", "Repository registry and cross-repo snapshot lockfile", "core-records", "workspace-model",
     "Hold the one registry of declared repositories and resolve each pinned head sha with drift detection.",
     ["otto/repos.py", "otto/snapshot.py"], ["docs/contract.md"]),

    # ---- checks-views-templates (S1)
    ("cap.checks.registry-and-runner", "Check registry, runner and pipeline conformance", "checks-views-templates", "workflow-engine",
     "Register workspace checks, run them against the resolved record graph and report read-only pipeline conformance.",
     ["otto/checks.py", "otto/impact.py", "otto/conformance.py"], ["docs/contract.md"]),
    ("cap.checks.declared-checks-and-grandfather", "Declared checks, row emission and grandfather boundaries", "checks-views-templates", "workspace-model",
     "Validate declared checks, emit findings for declared rows and hold the grandfather boundary for pre-existing rows.",
     ["otto/checks.py"], ["docs/contract.md"]),
    ("cap.views.declared-views", "Declared generated views and stale-view diagnostics", "checks-views-templates", "workflow-engine",
     "Generate declared views from their sources and report stale or touched view files.",
     ["otto/views.py"], []),
    ("cap.templates.record-templates", "Record templates and project pack creation", "checks-views-templates", "packaging-eval-bridge",
     "Render record templates, create fresh project packs and check instance shape against the pack.",
     ["otto/templates.py", "templates/project/", "templates/standard/", "templates/marketing/"], ["docs/contract.md"]),
    ("cap.templates.organisation-bundles", "Organisation bundles and guidance settings", "checks-views-templates", "packaging-eval-bridge",
     "Compose a selected organisation's template bundle and its guidance settings beneath the workspace defaults.",
     ["otto/templates.py"], ["docs/contract.md"]),

    # ---- transitions-effects (S2)
    ("cap.transitions.declared-registry", "Declared transition discovery and binding", "transitions-effects", "workspace-model",
     "Discover TOML-declared transitions, bind their rules and invoke one by name.",
     ["otto/declarations.py"], ["docs/contract.md"]),
    ("cap.transitions.runner-and-builtins", "Transition runner and admitted built-ins", "transitions-effects", "workflow-engine",
     "Run a named guard-first transition and supply the admitted built-in guards and effects.",
     ["otto/transitions.py", "otto/builtins.py"], []),
    ("cap.effects.bound-effects", "Generic bound effects", "transitions-effects", "workflow-engine",
     "Provide the generic bound effects a transition runner calls: record writes, issue comments and issue creation.",
     ["otto/effects.py"], []),
    ("cap.effects.outbound-send", "Fail-closed outbound send recovery", "transitions-effects", "runtime-infra",
     "Deliver one outbound effect with a durable store and reconcile or redirect on failure.",
     ["otto/send.py"], []),

    # ---- task-dispatch (S2)
    ("cap.dispatch.contracts", "Immutable dispatch contracts and ports", "task-dispatch", "core-primitive",
     "Hold the immutable value types and the single port bridge between dispatch, transitions and host observations.",
     ["otto/dispatch_types.py", "otto/dispatch_ports.py"], []),
    ("cap.dispatch.manifest-and-state", "Dispatch manifest parsing and the read-only snapshot", "task-dispatch", "workflow-engine",
     "Parse the versioned dispatch declaration with located source lines and reduce it into one read-only snapshot.",
     ["otto/dispatch_config.py", "otto/dispatch_state.py"], ["templates/dispatch/"]),
    ("cap.dispatch.admission-and-capacity", "Admission proposals and durable capacity custody", "task-dispatch", "policy-guard",
     "Evaluate admission purely, commit it serially into one pool and hold capacity receipts under the shared task guard.",
     ["otto/dispatch_admission.py", "otto/dispatch_capacity.py"], []),
    ("cap.dispatch.commands-and-events", "Declared task commands, exact decisions and payload forms", "task-dispatch", "workflow-engine",
     "Compose declared task commands, match closed exact-subject decisions and normalize host observation payloads.",
     ["otto/dispatch_commands.py", "otto/dispatch_decisions.py", "otto/dispatch_events.py"], ["docs/contract.md"]),
    ("cap.dispatch.queues-holders-known-red", "Role queues, holder projections and the known-red register", "task-dispatch", "workflow-engine",
     "Route typed signals to one owning role, project holder state and route over the snapshot, and evaluate the known-red register.",
     ["otto/dispatch_queues.py", "otto/dispatch_holders.py", "otto/dispatch_known_red.py"], ["docs/contract.md"]),
    ("cap.dispatch.views", "Flow, pulse and readiness projections", "task-dispatch", "workflow-engine",
     "Project window counts, held states, durations and card-check readiness over one dispatch snapshot.",
     ["otto/dispatch_views.py"], ["docs/contract.md"]),
    ("cap.dispatch.review-and-budget", "Supervised reviews and review budgets", "task-dispatch", "policy-guard",
     "Run supervised independent reviews against the workspace round ledger and reserve declared pack review stops.",
     ["otto/dispatch_review.py", "scripts/review_budget.py", "scripts/fleet_review_budget.py",
      "scripts/check_review_limits.py", "scripts/review-stops.toml"], []),
    ("cap.dispatch.fleet-plans", "Fleet queue and lane plan readers", "task-dispatch", "policy-guard",
     "Plan the fleet operations queue and read the fleet lane's plan as the workspace controller's input.",
     ["scripts/fleet_operations.py", "scripts/fleet_tasks.py"], []),
    ("cap.dispatch.templates", "Dispatch declaration template pack", "task-dispatch", "packaging-eval-bridge",
     "Ship the dispatch declaration templates that authored workspaces start from.",
     ["templates/dispatch/"], []),

    # ---- boards-health-github (S3)
    ("cap.boards.message-contract", "Board message vocabulary, hub pack and issue intake template", "boards-health-github", "core-primitive",
     "Define the transport-independent board message vocabulary and ship the hub and issue-intake template packs that frame it.",
     ["otto/boards.py", "templates/hub/", ".github/ISSUE_TEMPLATE/intake.md"], ["docs/contract.md"]),
    ("cap.boards.watch-and-journal", "Journalled board watch and delivery state", "boards-health-github", "workflow-engine",
     "Perform one journalled board watch poll, classify comments per recipient and retain board delivery state.",
     ["otto/boards.py"], []),
    ("cap.gh.reads-and-budget", "Canonical GitHub reads, shared budget and shared reads", "boards-health-github", "runtime-infra",
     "Serve cached GitHub reads and batched check rollups under one shared rate budget with deduplicated wakes.",
     ["otto/gh.py", "otto/github_budget.py", "otto/shared_reads.py"], []),
    ("cap.health.roster", "Board roster and health signals", "boards-health-github", "policy-guard",
     "Build the board roster and report health signals, canonical dependencies and observed messages.",
     ["otto/health.py"], []),
    ("cap.health.adherence", "Fail-loud per-tick adherence records", "boards-health-github", "policy-guard",
     "Evaluate and record per-tick adherence for scheduled lanes.",
     ["otto/adherence.py"], []),
    ("cap.health.usage-telemetry", "Private usage recording and public summary", "boards-health-github", "runtime-infra",
     "Append private model-usage events idempotently and summarize them publicly by route, role and task.",
     ["otto/usage.py"], []),
    ("cap.boards.readiness-gate", "Readiness gate and lane checkpoints", "boards-health-github", "policy-guard",
     "Evaluate zero-token actionability from board, pull-request and lane observations and check dispatcher cursors.",
     ["otto/ready.py", "scripts/lane_checkpoint.py"], []),

    # ---- delivery-release-contrib (S3)
    ("cap.contribution.decisions-and-policy", "Contribution decisions and declared branch policy", "delivery-release-contrib", "policy-guard",
     "Read contribution decisions and a scoped pull-request inventory against declared branch policies and the trusted main base.",
     ["otto/contribution.py", "otto/policies.py"], []),
    ("cap.contribution.auto-merge", "Pinned planning inspection and disposable auto-merge", "delivery-release-contrib", "runtime-infra",
     "Inspect a pinned planning pull request and run the disposable auto-merge effect.",
     ["otto/contribution_auto_merge.py"], []),
    ("cap.contribution.intake", "Opt-in low-permission contribution intake", "delivery-release-contrib", "policy-guard",
     "Route contribution events and classify reviews on the trusted repository and record identity.",
     ["otto/contribution_intake.py"], []),
    ("cap.contribution.setup", "Disabled contribution repository wiring", "delivery-release-contrib", "packaging-eval-bridge",
     "Preview and render the caller that wires a contribution repository in its disabled state.",
     ["otto/contribution_setup.py"], []),
    ("cap.contribution.chunks-and-landing-scope", "Chunk admission and repo-qualified landing scope", "delivery-release-contrib", "policy-guard",
     "Classify mechanical chunks, verify chunk admission and prove repo-qualified landing scope for a change.",
     ["otto/chunks.py", "otto/landing_scope.py"], []),
    ("cap.delivery.setup-and-guards", "Delivery setup and common read-only guards", "delivery-release-contrib", "policy-guard",
     "Compose delivery setup and supply the read-only delivery guards selected workspaces use.",
     ["otto/delivery.py", "otto/delivery_guards.py"], ["docs/contract.md"]),
    ("cap.release.graph-train-and-contract", "Cross-repo release graph, train and consumer contract", "delivery-release-contrib", "workflow-engine",
     "Capture and resolve a release's cross-repo graph, order and publish the release train, and prove exported shapes against consumers.",
     ["otto/release_graph.py", "otto/release_train.py", "otto/consumer_contract.py",
      "scripts/check_release_version.py", "templates/release-train/", "templates/contribution/",
      "templates/delivery/"], ["RELEASING.md"]),

    # ---- runtime-routing-briefs (S4)
    ("cap.runtime.context", "Scoped execution context and check-in policy", "runtime-routing-briefs", "core-primitive",
     "Carry workspace, release, lane and project context with predicates and the check-in policy that applies.",
     ["otto/runtime/context.py"], []),
    ("cap.runtime.brief", "Canonical role brief and vision packs", "runtime-routing-briefs", "workflow-engine",
     "Render the workspace-agnostic role-launch brief and lead rubric, and ship the vision and loop packs that frame them.",
     ["otto/runtime/brief.py", "templates/vision/", "templates/loop/"], []),
    ("cap.runtime.launch-and-run-prep", "Launch, claim and read-only run preparation", "runtime-routing-briefs", "runtime-infra",
     "Mint an appointment, deliver its brief to a host profile and prepare and check a run start.",
     ["otto/runtime/launch.py", "otto/runs.py"], []),
    ("cap.runtime.lanes-and-supervisor", "Lane primitives and the lane supervisor", "runtime-routing-briefs", "runtime-infra",
     "Hold lane budgets, host limits and circuit breakers, and run one pass over every configured lane.",
     ["otto/runtime/lanes.py", "otto/runtime/supervisor.py", "otto/runtime/__init__.py", "otto/lanes.py"], []),
    ("cap.runtime.routing-and-allocation", "Model routing, allocation and managed profile", "runtime-routing-briefs", "runtime-infra",
     "Normalize declared routes and billing rails into data, select a route and read the workspace managed model profile.",
     ["otto/runtime/routing.py", "otto/runtime/allocation.py", "otto/managed_models.py",
      "examples/model-routing.yaml", "examples/model-allocation.yaml"], []),
    ("cap.runtime.wake-slots", "Derived fleet wake slot table", "runtime-routing-briefs", "workflow-engine",
     "Derive the fleet wake slot table and launch text from the authored lane briefs.",
     ["otto/runtime/schedules.py"], []),
    ("cap.runtime.lead-digest", "Lead check-in digest", "runtime-routing-briefs", "workflow-engine",
     "Build the lead digest at its three zoom levels from lanes, tasks, pull requests and dispatcher spend.",
     ["otto/runtime/lead_digest.py"], []),

    # ---- aws-fleet (S4)
    ("cap.aws.fleet-transport", "EC2 fleet transport and launcher entry point", "aws-fleet", "runtime-infra",
     "Provide the canonical in-repo EC2 fleet transport and the command-line entry point that drives it.",
     ["deploy/aws/driver/ec2_fleet_transport.py", "deploy/aws/driver/ec2_cli.py"], ["deploy/aws/driver/README.md"]),
    ("cap.aws.task-driver", "Task driver, provider values and durable operation ledger", "aws-fleet", "runtime-infra",
     "Drive tasks through a provider transport seam with provider-facing values and a durable operation ledger.",
     ["deploy/aws/driver/ec2_task_driver.py", "deploy/aws/driver/client.py",
      "deploy/aws/driver/transport.py", "deploy/aws/driver/model.py",
      "deploy/aws/driver/errors.py", "deploy/aws/driver/ledger.py",
      "deploy/aws/driver/__init__.py"], ["deploy/aws/driver/README.md"]),
    ("cap.aws.manifest-parity", "S3 brief and checkpoint-manifest parity", "aws-fleet", "runtime-infra",
     "Fetch a brief from S3 and compare the checkpoint manifest that the local and remote paths produce.",
     ["deploy/aws/driver/ec2_parity.py"], []),
    ("cap.aws.image", "Pinned CPU image, role bindings and startup checks", "aws-fleet", "runtime-infra",
     "Pin the CPU image, declare role bindings and run the startup checks that validate a worker specification.",
     ["deploy/aws/image/image.py", "deploy/aws/image/image.toml"], ["deploy/aws/image/README.md"]),
    ("cap.aws.plan-preview", "Offline deployment preview", "aws-fleet", "policy-guard",
     "Validate a worker deployment specification and render its offline preview.",
     ["deploy/aws/plan/preview.py"], ["deploy/aws/plan/README.md"]),

    # ---- hosts-sessions-wake (S5)
    ("cap.hosts.adapter-contract", "Host adapter contract and registry", "hosts-sessions-wake", "runtime-infra",
     "Define the common host adapter contract and resolve the adapter for a binding.",
     ["otto/hosts/base.py", "otto/hosts/__init__.py"], ["docs/contract.md"]),
    ("cap.hosts.omp-adapters", "OMP relay, RPC controller and process guard", "hosts-sessions-wake", "runtime-infra",
     "Drive OMP sessions through the browser relay and the private foreground RPC controller, guarded to one process per lane.",
     ["otto/hosts/omp_relay.py", "otto/hosts/omp_controller.py", "scripts/dispatcher_guard.py"], []),
    ("cap.hosts.durable-scheduler", "Durable check-in scheduling and slot planning", "hosts-sessions-wake", "runtime-infra",
     "Install, list and diagnose durable OS-backed check-ins and plan host-independent declared slots.",
     ["otto/hosts/linux_scheduler.py", "otto/hosts/schedule.py"], []),
    ("cap.hosts.session-index-and-handoff", "Session history index and issue handoff", "hosts-sessions-wake", "runtime-infra",
     "Index task and session history into read-only agent trees and render an issue handoff from durable evidence.",
     ["otto/hosts/session_index.py", "otto/session_logs/inventory.py",
      "otto/session_logs/__init__.py", "otto/hosts/issue_handoff.py"], []),
    ("cap.hosts.worker-lifecycle", "Worker checkpoints, health and inventory", "hosts-sessions-wake", "runtime-infra",
     "Persist complete worker checkpoints, explain managed-worker health and reconcile every managed resource against the launch ledger.",
     ["otto/hosts/worker_checkpoint.py", "otto/hosts/worker_health.py",
      "otto/hosts/worker_inventory.py"], []),
    ("cap.wake.lease-and-dedication", "Cold-boot leases, lane dedication and host profile", "hosts-sessions-wake", "runtime-infra",
     "Hold the cold-boot lease and safe stop for one role, record one lane's dedication and resolve the operator host profile.",
     ["otto/wake.py", "otto/dedication.py", "otto/host_profile.py"], ["docs/contract.md"]),
    ("cap.wake.idle-detection", "Three-axis activity assessment and wake/stop reconciler", "hosts-sessions-wake", "runtime-infra",
     "Assess session activity on three axes and reconcile durable wake and stop decisions from that assessment.",
     ["otto/idle_detection.py"], []),

    # ---- calibration (S6)
    ("cap.calibration.models", "Calibration domain model", "calibration", "core-primitive",
     "Hold the arm, case, corpus, rubric, turn, outcome and judge value types the calibration subsystem exchanges.",
     ["otto/calibration/models.py", "otto/calibration/__init__.py"], []),
    ("cap.calibration.corpus-and-capture", "Corpus loading, case capture and frozen snapshots", "calibration", "workflow-engine",
     "Load a corpus, capture one recreatable case from a repository commit and freeze deterministic inputs and patches.",
     ["otto/calibration/corpus.py", "otto/calibration/capture.py", "otto/calibration/snapshot.py"], []),
    ("cap.calibration.controller-and-cli", "Campaign orchestration and the calibrate command surface", "calibration", "workflow-engine",
     "Run a calibration campaign end to end and expose the calibrate command surface.",
     ["otto/calibration/controller.py", "otto/calibration/cli.py"], []),
    ("cap.calibration.actor-arms", "Model routes, the isolated actor turn runner and the allowlist proxy", "calibration", "runtime-infra",
     "Resolve declarative model routes, run one isolated actor turn and confine its network to a loopback allowlist proxy.",
     ["otto/calibration/providers.py", "otto/calibration/proxy.py", "otto/calibration/_ns_proxy_bridge.py"], []),
    ("cap.calibration.sandbox", "Enforced containment for actors and judges", "calibration", "policy-guard",
     "Run controls and held-out evaluations inside enforced containment for actors and judges.",
     ["otto/calibration/sandbox.py"], []),
    ("cap.calibration.judge-and-card", "Blind judging and the deterministic scorecard", "calibration", "workflow-engine",
     "Grade blind packets and render the deterministic calibration card and its cached synthesis.",
     ["otto/calibration/judge.py", "otto/calibration/card.py"], []),
    ("cap.calibration.ledger", "Transactional calibration ledger", "calibration", "runtime-infra",
     "Record campaigns, trials and judgments in one transactional SQLite ledger and export it.",
     ["otto/calibration/ledger.py"], []),
    ("cap.calibration.ec2-shards", "Calibration shard planning on the EC2 fleet", "calibration", "runtime-infra",
     "Plan and dispatch calibration shards on the EC2 fleet with a generated bootstrap prompt.",
     ["otto/calibration/ec2.py"], []),

    # ---- skills-guidance (S6)
    ("cap.skills.packaging", "Skill document discovery, build and install", "skills-guidance", "packaging-eval-bridge",
     "Discover canonical Markdown agent documents, generate standards-compatible skill packages and install the owned ones.",
     ["otto/skills/__init__.py", "otto/skills/documents.py", "otto/skills/builder.py",
      "otto/skills/installer.py"], ["docs/contract.md"]),
    ("cap.guidance.workstreams", "Authored workstream discovery and guidance reading", "skills-guidance", "packaging-eval-bridge",
     "Discover authored agent workstreams by role and read packaged or local guidance with provenance.",
     ["otto/workstreams.py", "guidance/workstreams/", "guidance/core-docs", "docs/workstreams.md"], []),
    ("cap.guidance.roles", "Shipped role and reference packs", "skills-guidance", "packaging-eval-bridge",
     "Ship the role packs and reference documents that sessions open by name.",
     ["guidance/roles/", "guidance/references/"], []),
    ("cap.guidance.agent-tests", "Declared agent tests over role documents", "skills-guidance", "packaging-eval-bridge",
     "Run declared cases that check whether a role's documents make a fresh session do the right thing.",
     ["otto/agent_tests.py"], []),

    # ---- integrations-cli-ops (S6)
    ("cap.cli.entrypoint-glue", "CLI argparse and dispatch glue", "integrations-cli-ops", "packaging-eval-bridge",
     "Build the Otto argument parser, dispatch every verb to its handler and hold the shared command output conventions.",
     ["otto/cli.py"], ["docs/contract.md"]),
    ("cap.cli.new-starter-scaffold", "Starter workspace scaffold", "integrations-cli-ops", "packaging-eval-bridge",
     "Create a starter workspace, or a project pack inside one, from the shipped starter scaffold.",
     ["otto/starter/"], []),
    ("cap.ops.package-surface", "Package surface and distribution metadata", "integrations-cli-ops", "packaging-eval-bridge",
     "Declare the importable package, its version and the distribution metadata used to build and install Otto.",
     ["otto/__init__.py", "pyproject.toml"], []),
    ("cap.ops.ci-and-pin", "CI workflows and the immutability-checked Otto pin", "integrations-cli-ops", "packaging-eval-bridge",
     "Run the repository workflows and resolve the immutability-checked Otto pin that the pinned CI job compares against.",
     [".github/workflows/dev-workspace.yml", ".github/workflows/otto-contribution-auto-merge.yml",
      ".github/workflows/otto-release-tag-version.yml", ".github/workflows/review-limits.yml",
      ".github/workflows/test.yml", "scripts/resolve_otto_pin.py"], []),
    ("cap.ops.repo-meta", "Repository metadata and top-level documents", "integrations-cli-ops", "packaging-eval-bridge",
     "Carry the repository ignore rules, licence, agent entry document and top-level readme.",
     [".gitignore", "AGENTS.md", "LICENSE", "README.md"], []),
    ("cap.integrations.issue-channel", "Issue-channel integration", "integrations-cli-ops", "runtime-infra",
     "Bridge issue traffic between a channel, its adapters, an OMP session and the Astrid and Otto integrations.",
     ["integrations/issue-channel/", "integrations/issue-channel/core/",
      "integrations/issue-channel/server/", "integrations/issue-channel/adapters/omp/",
      "integrations/issue-channel/integrations/astrid/",
      "integrations/issue-channel/integrations/otto/",
      "integrations/issue-channel/examples/", "integrations/issue-channel/tests/"],
     ["docs/contract.md"]),
]

# --------------------------------------------------------------------------------------
# concepts
# --------------------------------------------------------------------------------------
def cid(name: str, token: str) -> str:
    def kebab(s: str) -> str:
        out = []
        for ch in s:
            if ch.isupper() and out and out[-1] not in "-":
                out.append("-")
            out.append(ch.lower())
        return "".join(out).strip("_").replace("_", "-")
    return f"concept.{kebab(name)}.{token}"


# (name, path, token, one_line_meaning)
CONCEPTS = [
    # ---- core-records
    ("Record", "otto/records.py", "records", "One authored Markdown record with its located source and declared header fields."),
    ("RecordRef", "otto/ids.py", "ids", "A stable textual reference to one record, resolvable in both directions."),
    ("IdPolicy", "otto/ids.py", "ids", "The declared identity pattern and source for one record kind."),
    ("RelationKind", "otto/relationships.py", "relationships", "One declared relation kind with its endpoints and cardinality."),
    ("RelationshipIndex", "otto/relationships.py", "relationships", "An immutable index over every resolved typed link."),
    ("RowAddress", "otto/tables.py", "tables", "The address of one row inside a declared located table."),
    ("LocatedTable", "otto/tables.py", "tables", "A declared table together with the document span it was located in."),
    ("Status", "otto/lifecycle.py", "lifecycle", "The lifecycle status vocabulary a record kind declares."),
    ("DeclaredDate", "otto/lifecycle.py", "lifecycle", "A dated lifecycle field parsed from its declared date range."),
    ("Pipeline", "otto/pipelines.py", "pipelines", "One declared pipeline with its stages and links."),
    ("Workspace", "otto/config.py", "config", "The resolved root, immutable declaration and sorted discovered sources of one workspace."),
    ("WorkspaceConfig", "otto/config.py", "config", "The validated in-memory form of the whole otto.toml declaration."),
    ("RecordKind", "otto/config.py", "config", "One declared record kind with its files, fields and identity."),
    ("Pin", "otto/config.py", "config", "The Otto commit a workspace declares it is pinned to."),
    ("TransitionRegistration", "otto/config.py", "config", "The transition registrar a workspace names in its declaration."),
    ("DispatchRegistration", "otto/config.py", "config", "The dispatch manifest a workspace names in its declaration."),

    # ---- checks-views-templates
    ("Check", "otto/checks.py", "checks", "One registered workspace check with its trigger and changed-only behaviour."),
    ("DeclaredTable", "otto/checks.py", "checks", "A declared table whose rows a check validates and emits findings for."),
    ("Context", "otto/checks.py", "checks", "The read-only context a check receives while running."),
    ("GrandfatherBoundary", "otto/checks.py", "checks", "The declared boundary before which rows are grandfathered."),
    ("View", "otto/views.py", "views", "One declared generated view with its sources and marker."),
    ("TemplateManifest", "otto/templates.py", "templates", "The manifest describing one template pack and its files."),

    # ---- transitions-effects
    ("Transition", "otto/transitions.py", "transitions", "One named guard-first transition with its effects and receipts."),
    ("Guard", "otto/transitions.py", "transitions", "One named guard evaluated before a transition proceeds."),
    ("Effect", "otto/transitions.py", "transitions", "One bound effect a transition invokes."),
    ("Decision", "otto/transitions.py", "transitions", "The recorded decision a transition reached and why."),
    ("Receipt", "otto/transitions.py", "transitions", "The typed result a transition returns to its caller."),
    ("Declaration", "otto/declarations.py", "declarations", "One TOML-declared transition discovered and bound from the workspace."),
    ("Invocation", "otto/declarations.py", "declarations", "One bounded invocation of a declared transition."),
    ("Context", "otto/declarations.py", "declarations", "The read-only context a declared rule is invoked with."),
    ("Refusal", "otto/builtins.py", "builtins", "The typed refusal a built-in guard or effect returns."),

    # ---- task-dispatch
    ("ScopeGraph", "otto/dispatch_types.py", "dispatch-types", "The immutable graph of scopes a dispatch snapshot exposes."),
    ("Finding", "otto/dispatch_types.py", "dispatch-types", "One dispatch finding attached to a card or event."),
    ("Card", "otto/dispatch_types.py", "dispatch-types", "One dispatch card with its checks, holders and capacity."),
    ("CapacityProjection", "otto/dispatch_types.py", "dispatch-types", "The projected capacity state over all pools."),
    ("TaskState", "otto/dispatch_types.py", "dispatch-types", "The held state of one task at snapshot time."),
    ("Obligation", "otto/dispatch_types.py", "dispatch-types", "One open obligation owned by exactly one role."),
    ("DispatchSnapshot", "otto/dispatch_types.py", "dispatch-types", "The single read-only snapshot every dispatch view reduces."),
    ("DispatchManifest", "otto/dispatch_config.py", "dispatch-config", "The versioned dispatch declaration parsed with located source lines."),
    ("Status", "otto/dispatch_config.py", "dispatch-config", "One declared dispatch status with its move and route."),
    ("Route", "otto/dispatch_config.py", "dispatch-config", "One declared route with the pool it draws capacity from."),
    ("Pool", "otto/dispatch_config.py", "dispatch-config", "One declared capacity pool with its admission rules."),
    ("AdmissionPlan", "otto/dispatch_admission.py", "dispatch-admission", "The ordered plan of admissions to commit serially."),
    ("HolderProjection", "otto/dispatch_holders.py", "dispatch-holders", "The projected holder state, route and cadence of one task."),
    ("QueueView", "otto/dispatch_queues.py", "dispatch-queues", "The role queue view with exactly one owning role per obligation."),
    ("PulseView", "otto/dispatch_views.py", "dispatch-views", "The pulse projection with window counts, held states and flags."),

    # ---- boards-health-github
    ("BoardMessage", "otto/boards.py", "boards", "One board message with its stable message identity."),
    ("ClassifiedComment", "otto/boards.py", "boards", "One board comment classified for a recipient."),
    ("WatchResult", "otto/boards.py", "boards", "The result of one journalled board watch poll."),
    ("DeliveryOutcome", "otto/boards.py", "boards", "The outcome of one board delivery attempt."),
    ("Finding", "otto/health.py", "health", "One board health finding."),
    ("Tick", "otto/adherence.py", "adherence", "One fail-loud per-tick adherence record."),
    ("BoardEvent", "otto/shared_reads.py", "shared-reads", "One signed board event delivered to a subscriber."),
    ("AppendOutcome", "otto/usage.py", "usage", "The idempotent outcome of appending one usage record."),
    ("Card", "otto/ready.py", "ready", "One readiness card evaluated by the actionability gate."),
    ("LaneObservation", "otto/ready.py", "ready", "One lane observation feeding the readiness gate."),
    ("GateDecision", "otto/ready.py", "ready", "The decision the readiness gate returns."),

    # ---- delivery-release-contrib
    ("Target", "otto/contribution.py", "contribution", "The repository and ref a contribution decision applies to."),
    ("PullIdentity", "otto/contribution.py", "contribution", "The stable identity of one pull request."),
    ("Decision", "otto/contribution.py", "contribution", "One read-only contribution decision."),
    ("IntakePolicy", "otto/contribution_intake.py", "contribution-intake", "The opt-in policy governing contribution intake."),
    ("CardEvidence", "otto/delivery_guards.py", "delivery-guards", "The card evidence a delivery guard resolves."),
    ("BranchPolicySet", "otto/policies.py", "policies", "The set of declared branch policies for a workspace."),

    # ---- runtime-routing-briefs
    ("ExecutionContext", "otto/runtime/context.py", "runtime-context", "The generalized scoped context an Otto run executes in."),
    ("WorkspaceContext", "otto/runtime/context.py", "runtime-context", "The workspace scope of one execution context."),
    ("WhenPredicate", "otto/runtime/context.py", "runtime-context", "A parsed condition that decides when a context applies."),
    ("ReleaseLane", "otto/runtime/brief.py", "runtime-brief", "One lane as rendered in the release brief."),
    ("LeadRubric", "otto/runtime/brief.py", "runtime-brief", "The rubric a lead is briefed with."),
    ("Appointment", "otto/runtime/launch.py", "runtime-launch", "A pending appointment minted for one role."),
    ("HostProfile", "otto/runtime/launch.py", "runtime-launch", "The host profile a launch resolves to."),
    ("DeliveryOutcome", "otto/runtime/launch.py", "runtime-launch", "The outcome of delivering a brief to a host."),
    ("LaneConfig", "otto/runtime/lanes.py", "runtime-lanes", "One configured lane and its supervisor settings."),
    ("BreakerDecision", "otto/runtime/lanes.py", "runtime-lanes", "The circuit-breaker decision for one lane."),
    ("DigestInputs", "otto/runtime/lead_digest.py", "runtime-lead-digest", "The inputs the lead digest is built from."),

    # ---- aws-fleet
    ("Ec2FleetConfig", "deploy/aws/driver/ec2_fleet_transport.py", "aws-fleet", "The region, image and capacity one EC2 fleet invocation uses."),
    ("Invocation", "deploy/aws/driver/ec2_fleet_transport.py", "aws-fleet", "One shell invocation the fleet transport builds and runs."),
    ("ManifestEntry", "deploy/aws/driver/ec2_parity.py", "aws-parity", "One entry of a checkpoint manifest."),
    ("ManifestParity", "deploy/aws/driver/ec2_parity.py", "aws-parity", "The comparison result between two checkpoint manifests."),
    ("LaunchIntent", "deploy/aws/driver/model.py", "aws-model", "The intent to launch one worker task."),
    ("TaskView", "deploy/aws/driver/model.py", "aws-model", "The provider-facing view of one task."),
    ("EcsTransport", "deploy/aws/driver/transport.py", "aws-transport", "The provider transport seam the task driver calls."),
    ("Finding", "deploy/aws/image/image.py", "aws-image", "One startup-check finding for a worker image."),
    ("Finding", "deploy/aws/plan/preview.py", "aws-plan", "One validation finding in an offline deployment preview."),

    # ---- hosts-sessions-wake
    ("Binding", "otto/hosts/base.py", "host-base", "The binding of one session to one host."),
    ("Capability", "otto/hosts/base.py", "host-base", "One advertised host capability with its evidence."),
    ("DeliveryResult", "otto/hosts/base.py", "host-base", "The result one host delivery attempt returned."),
    ("Observation", "otto/hosts/base.py", "host-base", "One host observation of a binding."),
    ("WorkerHealth", "otto/hosts/worker_health.py", "worker-health", "The explained health of one managed worker."),
    ("Observation", "otto/hosts/worker_health.py", "worker-health", "One independent observation worker health explains."),
    ("AgentTree", "otto/hosts/session_index.py", "session-index", "The agent tree resolved for one session."),
    ("Checkpoint", "otto/hosts/worker_checkpoint.py", "worker-checkpoint", "One complete persisted worker checkpoint."),
    ("Report", "otto/hosts/worker_inventory.py", "worker-inventory", "The reconciliation report for every managed worker resource."),
    ("Cadence", "otto/hosts/linux_scheduler.py", "linux-scheduler", "One durable check-in cadence installed on a host."),
    ("SchedulePlan", "otto/hosts/schedule.py", "host-schedule", "The host-independent plan of declared slots and launch text."),
    ("Handoff", "otto/hosts/issue_handoff.py", "issue-handoff", "The rendered issue handoff."),
    ("Lease", "otto/wake.py", "wake", "The cold-boot lease held for one role."),
    ("Wake", "otto/wake.py", "wake", "One cold-boot wake of a role with its turn-one brief."),
    ("DeclaredHooks", "otto/wake.py", "wake", "The hooks a wake declaration names."),
    ("HookContext", "otto/wake.py", "wake", "The context a wake hook is called with."),
    ("LaneIdentity", "otto/dedication.py", "dedication", "The identity of the lane a dedication belongs to."),
    ("Dedication", "otto/dedication.py", "dedication", "One lane's dedication over disposable cattle."),
    ("DeclaredHooks", "otto/dedication.py", "dedication", "The hooks a dedication declaration names."),
    ("HookContext", "otto/dedication.py", "dedication", "The context a dedication hook is called with."),
    ("Readiness", "otto/host_profile.py", "host-profile", "The four-criteria readiness judgment for one host."),
    ("HostResolution", "otto/host_profile.py", "host-profile", "The resolved default host: local, aws or deny."),
    ("ActivityAssessment", "otto/idle_detection.py", "idle-detection", "The three-axis activity assessment of one session."),
    ("ControllerState", "otto/idle_detection.py", "idle-detection", "The durable state of the wake/stop controller."),
    ("Collector", "otto/session_logs/inventory.py", "session-logs", "One session-log collector and its coverage."),

    # ---- calibration
    ("ArmSpec", "otto/calibration/models.py", "calibration", "The declaration of one calibration arm."),
    ("CaseSpec", "otto/calibration/models.py", "calibration", "The declaration of one calibration case."),
    ("Corpus", "otto/calibration/models.py", "calibration", "A loaded calibration corpus of cases and rubrics."),
    ("AcceptancePolicy", "otto/calibration/models.py", "calibration", "The policy that decides whether a calibration run is accepted."),
    ("JudgeVerdict", "otto/calibration/models.py", "calibration", "The verdict one judge returned for one packet."),

    # ---- skills-guidance
    ("SkillConfig", "otto/skills/__init__.py", "skills", "The configuration for Markdown document skill packaging."),
    ("AgentDocument", "otto/skills/documents.py", "skills-documents", "One canonical Markdown-first agent document."),
    ("Workstream", "otto/workstreams.py", "workstreams", "One authored agent workstream discovered in the workspace."),
    ("Case", "otto/agent_tests.py", "agent-tests", "One declared agent test case over a role's documents."),

    # ---- integrations-cli-ops
    ("Pin", "scripts/resolve_otto_pin.py", "pin", "The immutability-checked Otto pin the pinned CI job compares against."),
]


def build(as_of: str) -> dict:
    slices = {
        "S1": ["core-records", "checks-views-templates"],
        "S2": ["transitions-effects", "task-dispatch"],
        "S3": ["boards-health-github", "delivery-release-contrib"],
        "S4": ["runtime-routing-briefs", "aws-fleet"],
        "S5": ["hosts-sessions-wake"],
        "S6": ["calibration", "skills-guidance", "integrations-cli-ops"],
    }
    domain_slice = {d: sid for sid, ds in slices.items() for d in ds}

    caps = []
    for cid_, name, domain, layer, purpose, primary, supporting in CAPABILITIES:
        for p in primary + supporting:
            assert p in ALL_UNIT_PATHS, f"{cid_}: unknown unit {p}"
        caps.append({
            "id": cid_,
            "name": name,
            "domain": domain,
            "layer": layer,
            "one_line_purpose": purpose,
            "slice_id": domain_slice[domain],
            "primary_units": primary,
            "supporting_assets": supporting,
        })

    concepts = []
    seen = set()
    for name, path, token, meaning in CONCEPTS:
        assert path in ALL_UNIT_PATHS, f"concept {name}: unknown path {path}"
        c = cid(name, token)
        assert c not in seen, f"duplicate concept id {c}"
        seen.add(c)
        concepts.append({
            "id": c,
            "name": name,
            "defining_symbol": name,
            "path": path,
            "one_line_meaning": meaning,
        })

    # ---- consumer parallel classification
    # A consumer script is owned by the domain that owns the framework modules it imports;
    # path keywords decide only when nothing it imports maps to a domain.
    module_domain: dict[str, str] = {}
    for path, domain in UNIT_DOMAIN.items():
        if not path.endswith(".py"):
            continue
        mod = path[:-3].replace("/", ".")
        if mod.endswith(".__init__"):
            mod = mod[: -len(".__init__")]
        module_domain[mod] = domain
    module_domain.pop("otto", None)

    path_rules = [
        ("calibration", ["calibration", "calibrat", "judge", "sandbox", "corpus", "runpod", "replay", "runner"]),
        ("aws-fleet", ["aws", "ec2", "fleet"]),
        ("task-dispatch", ["dispatch", "task", "review", "queue", "pulse", "_flow"]),
        ("transitions-effects", ["transition", "effect", "builtin"]),
        ("delivery-release-contrib", ["contrib", "release", "delivery", "landing", "merge", "graph"]),
        ("hosts-sessions-wake", ["host", "session", "wake", "idle", "checkpoint", "worker", "relay", "daemon", "spawn", "notifier"]),
        ("boards-health-github", ["board", "health", "gh_", "adherence", "usage", "watermark", "github"]),
        ("runtime-routing-briefs", ["runtime", "routing", "lane", "brief", "launch", "allocation", "schedul", "digest", "progress", "chairman", "status"]),
        ("skills-guidance", ["skill", "workstream", "guidance", "agent_test", "agent_document"]),
        ("checks-views-templates", ["check", "views", "template", "conformance", "milestone", "vision", "pack_shape"]),
        ("core-records", ["record", "relationship", "markdown", "lifecycle", "pipeline", "repo", "workspace", "declar"]),
    ]

    rule_order = [d for d, _ in path_rules] + ["integrations-cli-ops"]

    def classify(entry: dict) -> str:
        scores: dict[str, int] = {}
        for mod in entry.get("otto_modules_imported") or []:
            domain = None
            while mod and domain is None:
                domain = module_domain.get(mod)
                mod = mod.rpartition(".")[0]
            if domain:
                scores[domain] = scores.get(domain, 0) + 1
        if scores:
            return sorted(scores, key=lambda d: (-scores[d], rule_order.index(d)))[0]
        low = entry["path"].lower()
        for domain, keys in path_rules:
            for k in keys:
                if k in low:
                    return domain
        return "integrations-cli-ops"

    def is_test(path: str) -> bool:
        stem = path.rsplit("/", 1)[-1]
        return stem.startswith("test_") or "/tests/" in path or "/test/" in path

    parallel: dict[str, dict[str, list[str]]] = {
        sid: {"script": [], "test": [], "seen": []} for sid in slices
    }
    for entry in RI["consumer_parallels_candidates"]:
        assert entry["loc"] >= 150, entry
        domain = classify(entry)
        sid = domain_slice[domain]
        key = f"{entry['consumer']}:{entry['path']}"
        assert key not in parallel[sid]["seen"], f"duplicate parallel {key}"
        parallel[sid]["seen"].append(key)
        bucket = "test" if is_test(entry["path"]) else "script"
        parallel[sid][bucket].append(key)

    slice_plan = []
    for sid, domains in slices.items():
        unit_paths = sorted(p for p, d in UNIT_DOMAIN.items() if d in domains)
        slice_caps = sorted(c["id"] for c in caps if c["slice_id"] == sid)
        slice_plan.append({
            "slice_id": sid,
            "domains": domains,
            "cap_ids": slice_caps,
            "code_unit_paths": unit_paths,
            "consumer_parallel_paths": sorted(parallel[sid]["script"]),
            "consumer_parallel_test_paths": sorted(parallel[sid]["test"]),
            "code_unit_count": len(unit_paths),
            "code_unit_loc": sum(LOC[p] for p in unit_paths),
            "consumer_parallel_count": len(parallel[sid]["script"]) + len(parallel[sid]["test"]),
        })

    return {
        "generated_by": "build_frozen_registry.py",
        "as_of": as_of,
        "phase": 1,
        "artifact": "frozen_registry",
        "source_input": "registry_input.json",
        "pin_header": RI["pin_header"],
        "counts": {
            "framework_code_units": len(FRAMEWORK_UNITS),
            "framework_loc": RI["loc_totals"]["framework_loc"],
            "domains": len(DOMAINS),
            "layers": len(LAYERS),
            "capabilities": len(caps),
            "concepts": len(concepts),
            "slices": len(slice_plan),
            "consumer_parallel_files": sum(s["consumer_parallel_count"] for s in slice_plan),
        },
        "domains": [{"id": d, "slice_id": s, "one_line_scope": sc} for d, s, sc in DOMAINS],
        "layers": [{"id": l, "definition": dfn, "examples": ex} for l, dfn, ex in LAYERS],
        "capabilities": caps,
        "concepts": concepts,
        "slice_plan": slice_plan,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build frozen_registry.json, the Phase 1 capability corpus."
    )
    inventory_config.add_arguments(parser)
    args = parser.parse_args(argv)
    settings = inventory_config.load(args)
    _load_inputs(settings.work_dir)

    doc = build(settings.as_of_date.isoformat())
    WORK.mkdir(parents=True, exist_ok=True)
    (WORK / "frozen_registry.json").write_text(json.dumps(doc, indent=1) + "\n")
    print("capabilities:", doc["counts"]["capabilities"])
    print("concepts:", doc["counts"]["concepts"])
    for s in doc["slice_plan"]:
        print(f"  {s['slice_id']}: caps={len(s['cap_ids']):2d} units={s['code_unit_count']:3d} "
              f"loc={s['code_unit_loc']:6d} parallel={s['consumer_parallel_count']:3d}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
