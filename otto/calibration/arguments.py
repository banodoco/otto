"""The ``otto calibrate`` parser registration, apart from the command surface.

The ``calibrate`` argument tree is declared here rather than in
:mod:`otto.calibration.cli` so the composition root
(``otto.bootstrap.command_tree``) can attach the subcommands without importing a
``cli/`` module: §2 forbids ``bootstrap`` from importing ``cli/``, and
``otto.calibration.cli`` is classified as the command surface, and P3-R1.2b
moved its handlers into :mod:`otto.bootstrap.calibration`. This module imports
nothing from ``otto``.
"""

from __future__ import annotations

import argparse
from pathlib import Path

_MODES = ("dispatch", "replay")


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
