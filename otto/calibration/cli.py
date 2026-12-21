"""The ``otto calibrate`` command surface.

Every subcommand is a thin argument adapter: it parses flags, calls one
function in :mod:`otto.calibration.controller`, :mod:`otto.calibration.ec2`,
:mod:`otto.calibration.judge`, :mod:`otto.calibration.card` or
:mod:`otto.calibration.ledger`, and prints a JSON summary. Sibling modules are
imported inside the handlers, so ``otto calibrate --help`` stays importable even
when only part of a checkout is present.
"""

from __future__ import annotations

import argparse
import json
import shlex
from pathlib import Path
from typing import Any

_MODES = ("dispatch", "replay")


def _emit(payload: Any) -> int:
    print(json.dumps(payload, indent=2, sort_keys=True, default=str))
    return 0


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Attach the ``calibrate`` subcommands to ``parser``."""

    sub = parser.add_subparsers(dest="calibrate_command", required=True)

    probe = sub.add_parser("probe", help="Check every selected arm with a credential-free turn")
    probe.add_argument("--arms", nargs="+", required=True, help="Arm names to probe")
    probe.add_argument("--arms-file", type=Path, help="Custom arms TOML, merged over the builtins")
    probe.add_argument("--mode", choices=_MODES, default="dispatch")
    probe.add_argument("--out", type=Path, help="Directory for probe artifacts")
    probe.add_argument("--timeout", type=int, default=300, help="Seconds per arm")

    controls = sub.add_parser(
        "calibrate",
        help="Prove each task's red baseline fails and its reference passes",
        description="Runs the red-then-green control on each selected task before a campaign.")
    controls.add_argument("--corpus", type=Path, required=True)
    controls.add_argument("--repo", type=Path, required=True, help="Repository the corpus refers to")
    controls.add_argument("--out", type=Path, required=True)
    controls.add_argument("--tasks", nargs="+", help="Only these task ids")
    controls.add_argument("--pin", type=Path, help="Otto pin file used for the check environment")
    controls.add_argument("--pin-repo", type=Path,
                          help="Repository holding each case's pinned dependency commit")

    run = sub.add_parser("run", help="Run a calibration campaign over a corpus")
    run.add_argument("--corpus", type=Path, required=True)
    run.add_argument("--repo", type=Path, required=True)
    run.add_argument("--out", type=Path, required=True, help="Campaign run directory")
    run.add_argument("--arms", nargs="+",
                     help="Arm names; required unless --units names them")
    run.add_argument("--arms-file", type=Path)
    run.add_argument("--mode", choices=_MODES, default="dispatch")
    run.add_argument("--seed", type=int, default=1213)
    run.add_argument("--jobs", type=int, default=1, help="Concurrent trials (1-4)")
    run.add_argument("--repeat", type=int, default=1, help="Trials per (task, arm)")
    run.add_argument("--fail-fast", action="store_true")
    run.add_argument("--subagent-arm",
                     help="Let the actor delegate to task children on this arm (dispatch only)")
    run.add_argument("--live", action="store_true", help="Reach real providers (needs credentials)")
    run.add_argument("--tasks", nargs="+")
    run.add_argument("--units", nargs="+",
                     help="Exact task:arm:trial units; space- or comma-separated")
    run.add_argument("--pin", type=Path)
    run.add_argument("--pin-repo", type=Path,
                     help="Repository holding each case's pinned dependency commit")
    run.add_argument("--budget", type=int, default=2700, help="Per-trial seconds before timeout")
    run.add_argument("--accept-nits", action="store_true", help="A judge 'nits' verdict still passes")
    run.add_argument("--allow-unknown-scope", action="store_true",
                     help="Do not veto a task whose writable scope is undeclared")
    run.add_argument("--require-judge", action="store_true",
                     help="Leave submissions pending until a judge verdict exists")
    run.add_argument("--ledger", type=Path,
                     help="Calibration ledger database (default: the state directory)")
    run.add_argument("--no-ledger", action="store_true",
                     help="Do not record this run in a calibration ledger")

    export = sub.add_parser("export-blind", help="Flatten a run into shuffled, opaque judge packets")
    export.add_argument("run_dir", type=Path)
    export.add_argument("dest", type=Path)
    export.add_argument("--materialize-repo", type=Path,
                        help="Also materialize a read-only tree inside each packet")

    judge = sub.add_parser("judge", help="Grade one blind packet with a judge model")
    judge.add_argument("blind_dir", type=Path)
    judge.add_argument("--model", required=True)
    judge.add_argument("--thinking")
    judge.add_argument("--out", type=Path, required=True)
    judge.add_argument("--timeout", type=int, default=180)
    judge.add_argument("--allow-run-dir", action="store_true",
                       help="Permit grading a directory that still holds run-private files")

    review = sub.add_parser("review", help="Take a human review of one blind packet")
    review.add_argument("blind_dir", type=Path)
    review.add_argument("--judge-id", required=True)
    review.add_argument("--out", type=Path, required=True)
    review.add_argument("--pre-review", type=Path)
    review.add_argument("--allow-run-dir", action="store_true")

    card = sub.add_parser("card", help="Render the deterministic calibration card")
    card.add_argument("run_dir", type=Path)
    card.add_argument("--reviews", type=Path, help="Reviews file to fold in")
    card.add_argument("--format", choices=("card", "run-sheet"), default="card")
    card.add_argument("--synthesis", type=Path, help="A cached synthesis to render alongside the card")
    card.add_argument("--accept-nits", action="store_true")
    card.add_argument("--allow-unknown-scope", action="store_true",
                      help="Accept a task whose writable scope is undeclared")
    card.add_argument("--require-judge", action="store_true",
                      help="Refuse to render a card with no judge signal")
    card.add_argument("--out", type=Path)

    post_issue = sub.add_parser(
        "post-issue",
        help="Post the sanitized calibration card as one idempotent GitHub comment",
        description=("Render the card and post or update a single issue comment, keyed by an "
                     "HTML marker so re-posting one campaign updates it in place."))
    post_issue.add_argument("--run", dest="run_dir", type=Path, required=True,
                            help="Campaign run directory")
    post_issue.add_argument("--repo", required=True, help="Repository as owner/repo")
    post_issue.add_argument("--issue", type=int, required=True, help="Issue number")
    post_issue.add_argument("--reviews", type=Path, help="Reviews file to fold in")
    post_issue.add_argument("--synthesis", type=Path,
                            help="A cached synthesis to render alongside the card")
    post_issue.add_argument("--dry-run", action="store_true",
                            help="Render the comment and report it without calling gh")
    post_issue.add_argument("--accept-nits", action="store_true",
                            help="Accept the campaign despite outstanding nits")
    post_issue.add_argument("--allow-unknown-scope", action="store_true",
                            help="Accept a task whose writable scope is undeclared")
    post_issue.add_argument("--require-judge", action="store_true",
                            help="Refuse to post a card with no judge signal")

    synthesize = sub.add_parser("synthesize", help="Blind, cached LLM synthesis over anonymized results")
    synthesize.add_argument("run_dir", type=Path)
    synthesize.add_argument("--model", required=True)
    synthesize.add_argument("--thinking")
    synthesize.add_argument("--out", type=Path, required=True)
    synthesize.add_argument("--timeout", type=int, default=120)

    unblind = sub.add_parser("unblind", help="Map opaque packet ids back to task, arm and trial")
    unblind.add_argument("run_dir", type=Path)
    unblind.add_argument("--blind-id", help="One packet id; omit to list the whole map")
    unblind.add_argument("--reviews", type=Path,
                         help="Judgments file to ingest (default: <run_dir>/judgments.json)")
    unblind.add_argument("--ledger", type=Path,
                         help="Calibration ledger database (default: the state directory)")
    unblind.add_argument("--no-ledger", action="store_true",
                         help="Do not record these unblinded judgments in a ledger")

    ledger = sub.add_parser("ledger", help="Inspect or export the calibration ledger")
    ledger.add_argument("--db", type=Path, help="Ledger database (default: the state directory)")
    ledger_commands = ledger.add_subparsers(dest="ledger_command", required=True)
    ledger_export = ledger_commands.add_parser("export", help="Write the ledger as CSV")
    ledger_export.add_argument("--csv", type=Path, required=True)
    ledger_status = ledger_commands.add_parser("status", help="Print campaigns and trial counts")
    ledger_status.add_argument("--campaign")

    materialize = sub.add_parser(
        "materialize", help="Rebuild the exact graded tree for one trial, verified by digest")
    materialize.add_argument("run_dir", type=Path)
    materialize.add_argument("task_id")
    materialize.add_argument("arm_or_blind_id")
    materialize.add_argument("--repo", type=Path, required=True)
    materialize.add_argument("--dest", type=Path, required=True)
    materialize.add_argument("--trial", type=int, default=0)
    materialize.add_argument("--phase", choices=("first", "final"), default="final")

    ec2 = sub.add_parser("ec2", help="Plan (and optionally dispatch) calibration shards on the fleet")
    ec2.add_argument("--tasks", nargs="+", required=True)
    ec2.add_argument("--arms", nargs="+", required=True)
    ec2.add_argument("--budget-minutes", type=int, default=45)
    ec2.add_argument("--max-job-minutes", type=int, default=110)
    ec2.add_argument("--reserve-minutes", type=int, default=20)
    ec2.add_argument("--repeat", type=int, default=1)
    ec2.add_argument("--campaign-id", default="cal")
    ec2.add_argument("--workspace", default="home",
                     help="Fleet workspace; validated against the fleet transport's own set")
    ec2.add_argument("--tools", choices=("on", "off"), default="on")
    ec2.add_argument("--size", default="t3.xlarge")
    ec2.add_argument("--state-dir", type=Path)
    ec2.add_argument("--corpus-ref", help="Corpus reference embedded in the bootstrap prompt")
    ec2.add_argument("--repo-ref", default=".", help="Repository reference embedded in the prompt")
    ec2.add_argument("--mode", choices=_MODES, default="dispatch")
    ec2.add_argument("--judge-model")
    ec2.add_argument("--host-name")
    ec2.add_argument("--collect", action="store_true", help="Read back uploaded shard outputs")
    mode = ec2.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", dest="dry_run", action="store_true", default=True,
                      help="Plan only; never imports AWS (the default)")
    mode.add_argument("--live", dest="dry_run", action="store_false",
                      help="Really launch the shards on the fleet")

    capture = sub.add_parser(
        "capture",
        help="Capture one recreatable case from a repository commit",
        description=("Resolve a commit pair into <out-dir>/<id>.json, proving the visible "
                     "check is red on the base and green on the reference unless --no-verify."))
    capture.add_argument("--repo", type=Path, required=True, help="Repository to capture from")
    capture.add_argument("--id", dest="case_id", required=True, help="Case id (filename-safe)")
    capture.add_argument("--route", required=True, help="Route the case belongs to")
    capture.add_argument("--reference", required=True, help="Commit holding the human solution")
    capture.add_argument("--base", help="Base commit; defaults to <reference>^1")
    brief = capture.add_mutually_exclusive_group(required=True)
    brief.add_argument("--brief-file", type=Path, help="Brief markdown, hashed as raw bytes")
    brief.add_argument("--brief", help="Brief text, hashed as UTF-8")
    capture.add_argument("--writable", nargs="+", help="Paths a submission may touch")
    capture.add_argument("--overlay", nargs="+", help="Paths restored from the reference")
    capture.add_argument("--context", nargs="+", help="Read-only context paths")
    capture.add_argument("--clean-config", nargs="+", dest="clean_configs",
                         help="Configuration files a submission may not weaken")
    capture.add_argument("--visible", help="Visible check as a shell command string")
    capture.add_argument("--hidden", help="Hidden check as a shell command string")
    capture.add_argument("--kind", default="implementation", help="Case kind (default implementation)")
    capture.add_argument("--rubric-summary", help="Reviewer summary for the rubric")
    capture.add_argument("--hard-stuff", nargs="+", help="Rubric points that are hard to verify")
    capture.add_argument("--watch-outs", nargs="+", help="Rubric traps to watch for")
    capture.add_argument("--out-dir", type=Path, required=True, help="Directory for <id>.json")
    capture.add_argument("--pin", type=Path, help="Otto pin file used for the check environment")
    capture.add_argument("--no-verify", dest="verify_controls", action="store_false",
                         help="Skip the red→green control run")


# --- handlers --------------------------------------------------------------

def _split_list(values) -> list[str]:
    out: list[str] = []
    for item in values or ():
        for part in str(item).split(","):
            cleaned = part.strip()
            if cleaned:
                out.append(cleaned)
    return out


def _parse_units(values) -> list[tuple[str, str, int]]:
    """Parse ``task:arm:trial`` units, accepting spaces or commas between them.

    The shard dispatch prompt writes exact units on one ``--units`` flag, so the
    trial index must survive round-tripping through ``shlex``; anything that is
    not three colon-separated fields is refused rather than silently dropped.
    """

    units: list[tuple[str, str, int]] = []
    for item in _split_list(values):
        parts = item.split(":")
        if len(parts) != 3 or not all(parts):
            raise ValueError(f"unit must be task:arm:trial, got {item!r}")
        task, arm, trial = parts
        try:
            index = int(trial)
        except ValueError as exc:
            raise ValueError(f"unit trial must be an integer, got {trial!r}") from exc
        units.append((task, arm, index))
    return units


def _ledger_for(args):
    """Open the calibration ledger, or ``None`` when ``--no-ledger`` was passed."""

    if getattr(args, "no_ledger", False):
        return None
    from .ledger import CalibrationLedger, default_ledger_path

    path = getattr(args, "ledger", None)
    return CalibrationLedger(Path(path) if path else default_ledger_path())


def _record_campaign(ledger, result: dict, manifest: dict) -> dict:
    """Upsert one finished campaign and every trial it ran. Idempotent."""

    campaign_id = str(result["campaign_id"])
    experiment_sha256 = str(result.get("experiment_sha256") or "")
    ledger.upsert_campaign(
        campaign_id=campaign_id,
        mode=result.get("mode"),
        corpus_id=result.get("corpus"),
        route=",".join(manifest.get("route") or ()) or None,
        experiment_sha256=experiment_sha256,
        rubrics_sha256=result.get("rubrics_sha256"),
        created_at=result.get("created_at"),
        manifest=manifest,
    )
    trials = result.get("trials") or ()
    for row in trials:
        replay_turns = row.get("replay_turns")
        ledger.upsert_trial(
            campaign_id=campaign_id,
            experiment_sha256=experiment_sha256,
            task_id=str(row.get("case_id")),
            arm=str(row.get("arm")),
            trial_index=int(row.get("trial_index") or 0),
            kind=row.get("kind"),
            integrity_status=row.get("integrity_status"),
            timed_out=row.get("timed_out"),
            visible_ok=row.get("visible_ok"),
            hidden_ok=row.get("hidden_ok"),
            scope_status=row.get("scope_status"),
            objective_pass=row.get("objective_pass"),
            turns=len(replay_turns) if isinstance(replay_turns, list) else 1,
            seconds=row.get("elapsed_seconds"),
            tokens=row.get("tokens"),
            cost_usd=row.get("estimated_cost_usd"),
            cost_known=row.get("estimated_cost_usd") is not None,
            arm_model=row.get("arm_model"),
            observed_model=row.get("observed_model"),
            flag=row.get("flag"),
            frozen_selection=row.get("frozen_selection"),
            allocation_sha256=row.get("allocation_sha256"),
            tree_sha256=row.get("tree_sha256"),
        )
    return {"db": str(ledger.db_path), "campaign_id": campaign_id, "trials": len(trials)}


def _card_evaluations(run_dir: Path, reviews_path: Path | None = None) -> dict[tuple[str, str, int], dict]:
    """The card's per-trial verdicts, keyed by ``(task, arm, trial)``.

    The manifest policy, the trial rows and the judgments are loaded through
    ``card``'s own helpers and folded through the same ``AcceptancePolicy``, so a
    judgment is recorded with exactly the ``accepted``/``veto_reasons`` the card
    renders -- never a NULL only the card could explain.
    """

    from . import card as card_module

    try:
        manifest, rows = card_module._load_trials(run_dir)
        policy = card_module._policy_from_manifest(manifest)
        judgments = card_module._collect_judgments(run_dir, reviews_path)
    except Exception:
        return {}
    evaluations: dict[tuple[str, str, int], dict] = {}
    for row in rows:
        task = str(card_module._trial_field(row, "task", "case_id"))
        arm = str(row.get("arm"))
        index = int(card_module._trial_field(row, "trial", "trial_index") or 0)
        judgment = judgments.get((task, arm, index))
        test_weakening = card_module._trial_field(row, "test_weakening")
        if test_weakening is None and judgment:
            test_weakening = judgment.get("test_weakening")
        evaluation = policy.evaluate(
            kind=str(card_module._trial_field(row, "kind") or "implementation"),
            integrity_status=str(
                card_module._trial_field(row, "integrity_status") or "incomplete"),
            timed_out=bool(card_module._trial_field(row, "timed_out") or False),
            visible_ok=card_module._trial_field(row, "visible_ok"),
            hidden_ok=card_module._trial_field(row, "hidden_ok"),
            scope_status=str(card_module._trial_field(row, "scope_status") or "unknown"),
            judge_ship=judgment["ship"] if judgment else None,
            test_weakening=test_weakening,
        )
        evaluations[(task, arm, index)] = {
            "accepted": evaluation["accepted"],
            "veto_reasons": list(evaluation["veto_reasons"]),
        }
    return evaluations


def _record_unblinded(ledger, run_dir: Path, *, reviews_path: Path | None = None) -> dict:
    """Ingest the run's unblinded judgments, if a judgments file is present.

    ``reviews_path`` is the judgments file to read, defaulting to the run's own
    ``judgments.json``: a judge run writes wherever ``--out`` points, so a caller
    that kept its verdicts elsewhere names them here instead of having to move
    them into the run directory first.

    Every judged ``blind_id`` must exist in ``private-key.json``: a verdict that
    cannot be joined to a trial is refused rather than silently discarded. Each
    record carries the campaign's frozen policy result -- ``accepted`` and
    ``veto_reasons`` -- folded exactly as the card folds them, so the ledger and
    the card never disagree.
    """

    from .judge import judge_config_sha256

    private = json.loads((run_dir / "private-key.json").read_text(encoding="utf-8"))
    packets = {str(entry.get("blind_id")): entry for entry in private.get("packets") or ()}
    judgments = Path(reviews_path) if reviews_path is not None else run_dir / "judgments.json"
    records: list[dict] = []
    if judgments.is_file():
        payload = json.loads(judgments.read_text(encoding="utf-8"))
        judge = payload.get("judge") if isinstance(payload.get("judge"), dict) else {}
        judged = payload.get("packets") if isinstance(payload.get("packets"), dict) else {}
        config_sha256 = judge_config_sha256(
            str(judge.get("judge_type") or "model"), str(judge.get("judge_id") or ""),
            judge.get("thinking"))
        for blind_id, entry in judged.items():
            packet = packets.get(str(blind_id))
            if packet is None:
                raise ValueError(
                    f"{judgments} judges packet {blind_id}, which private-key.json never issued")
            verdict = entry.get("verdict") if isinstance(entry.get("verdict"), dict) else {}
            records.append({
                "campaign_id": private.get("campaign_id"),
                "experiment_sha256": str(private.get("experiment_sha256") or ""),
                "task_id": packet.get("task"),
                "arm": packet.get("arm"),
                "trial_index": int(packet.get("trial") or 0),
                "judge_config_sha256": config_sha256,
                "blind_id": str(blind_id),
                "judge_type": judge.get("judge_type"),
                "judge_id": judge.get("judge_id"),
                "judge_observed": entry.get("observed"),
                "judge_thinking": judge.get("thinking"),
                "ship": verdict.get("ship"),
                "failure_class": verdict.get("failure_class"),
                "vs_reference": verdict.get("vs_reference"),
                "test_weakening": verdict.get("test_weakening"),
                "note": verdict.get("note"),
            })
        evaluations = _card_evaluations(run_dir, reviews_path)
        for record in records:
            evaluation = evaluations.get(
                (record["task_id"], record["arm"], record["trial_index"]))
            record["accepted"] = evaluation.get("accepted") if evaluation else None
            record["veto_reasons"] = evaluation.get("veto_reasons") if evaluation else None
    return {"db": str(ledger.db_path), "campaign_id": private.get("campaign_id"),
            "judgments": ledger.record_unblinded(records) if records else 0}


def _probe(args) -> int:
    from . import controller, providers

    arms = _split_list(args.arms)
    if args.arms_file is not None:
        custom = providers.load_custom_arms(Path(args.arms_file))
        for name, spec in custom.items():
            providers.ARMS[name] = spec
    result = controller.probe_arms(arms, mode=args.mode, out=args.out, timeout=args.timeout)
    _emit(result)
    return 0 if result.get("ok") else 1


def _calibrate(args) -> int:
    from . import controller
    from .corpus import load_corpus

    corpus = load_corpus(Path(args.corpus))
    result = controller.calibrate_corpus(
        corpus, repo=Path(args.repo), out=Path(args.out),
        task_ids=_split_list(args.tasks) or None, pin=args.pin,
        pin_repo=Path(args.pin_repo) if args.pin_repo else None)
    _emit(result)
    return 0 if result.get("ok") else 1


def _run(args) -> int:
    from . import controller, providers
    from .corpus import load_corpus
    from .models import AcceptancePolicy

    if args.arms_file is not None:
        custom = providers.load_custom_arms(Path(args.arms_file))
        for name, spec in custom.items():
            providers.ARMS[name] = spec
    corpus = load_corpus(Path(args.corpus))
    policy = AcceptancePolicy(
        accept_nits=args.accept_nits,
        allow_unknown_scope=args.allow_unknown_scope,
        require_judge=args.require_judge,
    )
    result = controller.run_campaign(
        corpus,
        repo=Path(args.repo),
        arms=_split_list(args.arms),
        out=Path(args.out),
        mode=args.mode,
        seed=args.seed,
        jobs=args.jobs,
        repeat=args.repeat,
        fail_fast=args.fail_fast,
        live=args.live,
        task_ids=_split_list(args.tasks) or None,
        pin=args.pin,
        pin_repo=Path(args.pin_repo) if args.pin_repo else None,
        budget=args.budget,
        policy=policy,
        units=_parse_units(args.units) or None,
        subagent_arm=args.subagent_arm,
    )
    summary = {key: value for key, value in result.items() if key != "trials"}
    ledger = _ledger_for(args)
    if ledger is not None:
        manifest = json.loads(Path(result["manifest"]).read_text(encoding="utf-8"))
        summary["ledger"] = _record_campaign(ledger, result, manifest)
    _emit(summary)
    return 0 if result.get("ok") else 1


def _export_blind(args) -> int:
    from . import controller

    result = controller.export_blind_packets(
        Path(args.run_dir), Path(args.dest),
        materialize_repo=Path(args.materialize_repo) if args.materialize_repo else None)
    _emit(result)
    return 0


def _judge(args) -> int:
    from .judge import run_judge

    result = run_judge(Path(args.blind_dir), model=args.model, thinking=args.thinking,
                       out=Path(args.out), timeout=args.timeout, allow_run_dir=args.allow_run_dir)
    _emit(result)
    return 0 if result.get("ok") else 1


def _review(args) -> int:
    from .judge import run_review

    result = run_review(Path(args.blind_dir), judge_id=args.judge_id, out=Path(args.out),
                        pre_review=Path(args.pre_review) if args.pre_review else None,
                        allow_run_dir=args.allow_run_dir)
    _emit(result)
    return 0


def _card(args) -> int:
    from . import card as card_module
    from .models import AcceptancePolicy

    # With no policy flag the campaign's own frozen policy (manifest.json) stands;
    # an explicitly passed flag is the only thing that may override it.
    policy = None
    if args.accept_nits or args.allow_unknown_scope or args.require_judge:
        policy = AcceptancePolicy(accept_nits=args.accept_nits,
                                  allow_unknown_scope=args.allow_unknown_scope,
                                  require_judge=args.require_judge)
    data = card_module.build_card_data(
        Path(args.run_dir),
        reviews_path=Path(args.reviews) if args.reviews else None,
        policy=policy)
    synthesis = None
    if args.synthesis is not None:
        synthesis = json.loads(Path(args.synthesis).read_text(encoding="utf-8"))
    rendered = card_module.render_card(data, fmt=args.format, synthesis=synthesis)
    if args.out is not None:
        Path(args.out).write_text(rendered, encoding="utf-8")
    print(rendered)
    return 0


def _post_issue(args) -> int:
    """Render the sanitized card and post it as the campaign's own issue comment.

    Only the card body is ever sent: no patch, no credential and no
    ``private-key.json`` content. The body carries the campaign marker, so
    re-posting the same experiment updates one comment instead of adding another,
    and ``--dry-run`` never shells out at all.
    """
    from . import card as card_module
    from .models import AcceptancePolicy

    # With no policy flag the campaign's own frozen policy (manifest.json) stands;
    # an explicitly passed flag is the only thing that may override it.
    policy = None
    if args.accept_nits or args.allow_unknown_scope or args.require_judge:
        policy = AcceptancePolicy(accept_nits=args.accept_nits,
                                  allow_unknown_scope=args.allow_unknown_scope,
                                  require_judge=args.require_judge)
    data = card_module.build_card_data(
        Path(args.run_dir),
        reviews_path=Path(args.reviews) if args.reviews else None,
        policy=policy)
    synthesis = None
    if args.synthesis is not None:
        synthesis = json.loads(Path(args.synthesis).read_text(encoding="utf-8"))
    body = card_module.format_issue_comment(data, synthesis=synthesis)
    result = card_module.post_issue_comment(
        body, repo=args.repo, issue=args.issue,
        marker=card_module.issue_marker(data), dry_run=args.dry_run)
    _emit(result)
    return 0 if (result.get("dry_run") or result.get("ok")) else 1


def _synthesize(args) -> int:
    from . import card as card_module

    data = card_module.build_card_data(Path(args.run_dir))
    result = card_module.synthesize_campaign(
        data, model=args.model, out=Path(args.out), thinking=args.thinking, timeout=args.timeout)
    _emit(result)
    return 0


def _unblind(args) -> int:
    from . import controller

    run_dir = Path(args.run_dir)
    result = controller.unblind(run_dir, blind_id=args.blind_id)
    ledger = _ledger_for(args)
    if ledger is not None:
        result["ledger"] = _record_unblinded(
            ledger, run_dir, reviews_path=Path(args.reviews) if args.reviews else None)
    _emit(result)
    return 0


def _ledger(args) -> int:
    from .ledger import CalibrationLedger, default_ledger_path

    ledger = CalibrationLedger(Path(args.db) if args.db else default_ledger_path())
    if args.ledger_command == "export":
        path = ledger.export_csv(Path(args.csv))
        _emit({"exported": str(path)})
        return 0
    rows = ledger.query_rows(args.campaign)
    _emit({"db": str(ledger.db_path), "campaigns": sorted({row.get("campaign_id") for row in rows}),
           "rows": len(rows)})
    return 0

def _materialize(args) -> int:
    from . import controller

    digest = controller.materialize_submission(
        Path(args.run_dir), args.task_id, args.arm_or_blind_id,
        repo=Path(args.repo), dest=Path(args.dest),
        trial_index=args.trial, phase=args.phase)
    _emit({"dest": str(args.dest), "tree_sha256": digest})
    return 0


def _ec2(args) -> int:
    from . import ec2 as ec2_module

    plan = ec2_module.plan_shards(
        _split_list(args.tasks), _split_list(args.arms),
        budget_minutes=args.budget_minutes,
        max_job_minutes=args.max_job_minutes,
        reserve_minutes=args.reserve_minutes,
        repeat=args.repeat,
        campaign_id=args.campaign_id,
    )
    if args.dry_run:
        result = ec2_module.dispatch_ec2(
            plan, dry_run=True, workspace=args.workspace, tools=args.tools, size=args.size,
            state_dir=args.state_dir, corpus_ref=args.corpus_ref, repo_ref=args.repo_ref,
            mode=args.mode, judge_model=args.judge_model)
    else:
        result = ec2_module.dispatch_ec2(
            plan, dry_run=False, workspace=args.workspace, tools=args.tools, size=args.size,
            state_dir=args.state_dir, corpus_ref=args.corpus_ref, repo_ref=args.repo_ref,
            mode=args.mode, judge_model=args.judge_model, host_name=args.host_name)
        if args.collect:
            config_cls, transport_cls = ec2_module._fleet_transport()
            result["collected"] = ec2_module.collect_campaign(
                transport_cls(config_cls.from_env()), args.state_dir, args.campaign_id)
            result["ok"] = bool(result["collected"].get("ok"))
    _emit(result)
    return 0 if (result.get("dry_run") or result.get("ok")) else 1


def _parse_command(value):
    """Turn a shell command string into argv, or ``None`` when no check was given."""
    if value is None:
        return None
    argv = shlex.split(value)
    if not argv:
        raise ValueError("a check command must name at least one argument")
    return argv


def _capture(args) -> int:
    from . import capture as capture_module

    if args.brief_file is not None:
        brief = Path(args.brief_file).read_text(encoding="utf-8")
    else:
        brief = args.brief
    rubric = None
    if args.rubric_summary is not None or args.hard_stuff or args.watch_outs:
        rubric = {
            "summary": args.rubric_summary or "",
            "hard_stuff": args.hard_stuff or [],
            "watch_outs": args.watch_outs or [],
        }
    common = dict(
        case_id=args.case_id,
        route=args.route,
        brief=brief,
        out_dir=Path(args.out_dir),
        kind=args.kind,
        context=args.context or (),
        clean_configs=args.clean_configs or (),
        rubric=rubric,
        verify_controls=args.verify_controls,
        pin=args.pin,
    )
    visible, hidden = _parse_command(args.visible), _parse_command(args.hidden)
    if args.base is not None:
        result = capture_module.capture_case(
            Path(args.repo), base_sha=args.base, reference_sha=args.reference,
            writable=args.writable, overlay=args.overlay, visible=visible, hidden=hidden,
            **common)
    else:
        result = capture_module.capture_from_commit(
            Path(args.repo), args.reference, writable=args.writable, overlay=args.overlay,
            visible=visible, hidden=hidden, **common)
    _emit(result)
    return 0


_HANDLERS = {
    "probe": _probe,
    "calibrate": _calibrate,
    "run": _run,
    "export-blind": _export_blind,
    "judge": _judge,
    "review": _review,
    "card": _card,
    "synthesize": _synthesize,
    "unblind": _unblind,
    "ledger": _ledger,
    "materialize": _materialize,
    "ec2": _ec2,
    "capture": _capture,
    "post-issue": _post_issue,
}


def run(args) -> int:
    """Dispatch one ``otto calibrate ...`` invocation and return its exit status."""

    handler = _HANDLERS.get(getattr(args, "calibrate_command", None))
    if handler is None:
        raise ValueError("a calibrate subcommand is required")
    return handler(args)


__all__ = ["add_arguments", "run"]
