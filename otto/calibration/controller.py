"""Campaign orchestration for the ``otto.calibration`` subsystem.

The controller is the only module that knows the whole shape of a run:

* :func:`probe_arms` proves every arm can answer a credential-free turn.
* :func:`calibrate_corpus` proves each task's red baseline really fails and its
  reference really passes, before any model is asked to try.
* :func:`run_campaign` drives the trials, grades every finished submission
  through :class:`~otto.calibration.models.AcceptancePolicy`, and writes the
  blindness boundary: ``blind/<id>/`` packets plus a single
  ``private-key.json`` that never travels to a judge.
* :func:`export_blind_packets` flattens those packets into a shuffled, opaque
  directory for grading; :func:`materialize_submission` rebuilds the exact tree
  that was graded, verified by digest.

Two invariants the rest of the subsystem relies on:

* a timed-out or visibly failing submission is **never** ``objective_pass``;
* an undeclared writable scope is ``"unknown"``, never ``"clean"``.

Rows in ``results.json`` are :class:`~otto.calibration.models.RunOutcome` dicts
plus run-side extras, and ``blind/packets.json`` follows the shape
:mod:`otto.calibration.judge` reads, so a campaign directory can be handed
straight to ``otto calibrate judge`` without a translation step.
"""

from __future__ import annotations

import concurrent.futures as futures
import json
import os
import random
import secrets
import shutil
import sys
import time
from dataclasses import asdict, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

from . import providers, sandbox, snapshot
from .models import (AcceptancePolicy, CaseSpec, CheckSpec, Corpus, RunOutcome, TurnRecord,
                     UNKNOWN_OBSERVED, compute_experiment_sha256, provenance_flag)
from .proxy import AllowlistProxy

#: Campaigns name themselves from the frozen experiment digest.
CAMPAIGN_PREFIX = "camp"

#: The most concurrent trials the controller will run in one process.
MAX_JOBS = 4

#: Replay stops a trial after this many turns, identical failures, or the shared budget.
REPLAY_MAX_TURNS = 8
REPLAY_REPEAT_LIMIT = 3

#: The standing rules every task prompt opens with, in both modes.
RULES = (
    "Rules: work only inside the candidate tree; make the smallest correct change; run the "
    "project's declared checks; never modify the test configuration; do not reach the network "
    "beyond the provider you were given; finish with a short report of what you changed and ran."
)


#: Honest, plain-language scope for ``mode="dispatch"``: the actor is a real
#: ``bash`` session with file tools, so it is told exactly what it may and may
#: not do. Every line here mirrors an enforcement the sandbox already applies;
#: the prompt simply removes the guesswork so an honest worker never trips one.
DISPATCH_RULES = (
    "You have an interactive `bash` tool plus file tools (read, edit, write, glob, grep) and a "
    "persistent working session.\n"
    "You CAN:\n"
    "- read any file in the candidate tree and its listed read-only context;\n"
    "- edit files inside the declared writable paths;\n"
    "- add or extend regression tests that prove your change;\n"
    "- run focused local tests and commands with `bash` (prefer `-k <pattern>` or individual "
    "test methods rather than running whole large test files repeatedly so you finish well inside "
    "your time budget);\n"
    "- inspect working tree files and diffs (there is no `.git` history in this isolated tree).\n"
    "You MUST NOT:\n"
    "- edit, create or delete any file outside the declared writable paths;\n"
    "- weaken, delete or skip existing assertions or tests to make them pass;\n"
    "- use the network: no `git fetch/clone/pull/push`, no `gh`, no `curl`/`wget`, and no "
    "package installs (`pip`, `npm`, `apt`, ...); the sandbox blocks them and they are recorded "
    "as violations;\n"
    "- push, or otherwise mutate any remote.\n"
    "Work only inside the candidate tree; make the smallest correct change; finish with a short "
    "report of what you changed and which commands you ran."
)

#: A blind identity is 12 cryptographic random bytes, i.e. 24 lowercase hex characters.
_BLIND_ID_BYTES = 12


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _write_json(path: Path, payload: Any) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n",
                    encoding="utf-8")
    return path


def _read_json(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _new_blind_id() -> str:
    """A fresh, unsalted random identity: unlinkable to any task, arm or trial."""

    return secrets.token_hex(_BLIND_ID_BYTES)


# --- corpus helpers --------------------------------------------------------


def _brief_text(case: CaseSpec) -> str:
    """The case brief exactly as ``corpus.py`` resolved and hashed it.

    A brief is prose, never a path: ``corpus.py`` already reads a declared
    ``brief_file`` into ``case.brief`` and pins it with ``brief_sha256``, so
    re-interpreting the text as a filesystem path here would grade a different
    string than the one the experiment digest covers.
    """

    return str(case.brief or "")


def _scope_instructions(case: CaseSpec) -> str:
    """The writable/context half of a task prompt, shared by both modes."""

    parts: list[str] = []
    if case.writable:
        parts.append("Writable paths: " + ", ".join(case.writable) + ".")
    else:
        parts.append("No writable scope is declared; keep the change as small as possible.")
    if case.context:
        parts.append("Read-only context: " + ", ".join(case.context) + ".")
    parts.append(
        "Never modify the declared test configuration or anything outside the writable scope.")
    return " ".join(parts)


def _task_prompt(case: CaseSpec, work_dir: Path) -> str:
    """The full dispatch prompt: the honest scope rules, the brief and the scope."""

    visible_hint = ""
    if case.visible is not None and case.visible.command:
        visible_hint = "\n\n--- Focused visible check ---\n" + " ".join(case.visible.command)
    return (
        f"{DISPATCH_RULES}\n\n"
        f"{RULES}\n\n"
        f"Work only inside {work_dir}.\n\n"
        f"--- Brief ---\n{_brief_text(case)}\n\n"
        f"--- Scope ---\n{_scope_instructions(case)}"
        f"{visible_hint}"
    )

def _replay_prompt(case: CaseSpec, *, turn: int, handoff: str, check_output: str) -> str:
    """The full replay prompt, with the prior handoff and bounded check output."""

    lines = [
        RULES, "", "--- Brief ---", _brief_text(case), "", "--- Scope ---", _scope_instructions(case),
    ]
    if turn > 0:
        lines += ["", "--- Your previous handoff ---", handoff.strip() or "(none)"]
        if check_output.strip():
            lines += ["", "--- Declared check output from your previous turn ---", check_output]
    return "\n".join(lines)


def _rubric_markdown(case: CaseSpec) -> str:
    if case.rubric is None:
        return ""
    from .corpus import render_rubric_markdown

    return render_rubric_markdown(case.rubric)


def runner_cmd_builder(corpus: Corpus) -> Callable[[CaseSpec, CheckSpec], list[str]]:
    """Adapt :meth:`CheckSpec.argv` to the ``(case, check) -> argv`` callable.

    The sandbox modules take the case and the check and ask for a command; the
    resolution rule itself lives in the model, so a hand-written ``command``
    stays authoritative and a declared runner supplies the rest.
    """

    def build(case: CaseSpec, check: CheckSpec) -> list[str]:
        try:
            return check.argv(corpus.runners)
        except KeyError as exc:
            raise ValueError(f"task {case.id!r}: {exc}") from exc

    return build


def _select_tasks(corpus: Corpus, task_ids: Sequence[str] | None) -> list[CaseSpec]:
    if task_ids is None:
        return list(corpus.ordered_cases())
    missing = [task for task in task_ids if task not in corpus.cases]
    if missing:
        raise ValueError(f"unknown task ids: {', '.join(sorted(missing))}")
    return [corpus.cases[task] for task in task_ids]


def _select_arms(arms: Sequence[str]) -> list[str]:
    if isinstance(arms, (str, bytes)):
        raise ValueError("arms must be a sequence of names, not one string")
    selected = [str(arm) for arm in arms]
    if not selected:
        raise ValueError("at least one arm is required")
    for arm in selected:
        providers.arm_spec(arm)  # raises for an unknown arm
    return selected


def _rotated_arms(arms: Sequence[str], offset: int) -> list[str]:
    """Rotate arm order so no arm is always first on the machine."""

    if not arms:
        return []
    index = offset % len(arms)
    return [*arms[index:], *arms[:index]]


def _validate_units(corpus: Corpus, units: Sequence[tuple[str, str, int]]) -> list[tuple[CaseSpec, str, int]]:
    """Resolve an exact ``(task_id, arm, trial_index)`` plan, refusing bad units.

    A shard dispatcher ships the precise units it planned; re-expanding them
    from ``tasks x arms x repeat`` would silently run a different experiment, so
    every task id and arm name is validated here instead.
    """

    planned: list[tuple[CaseSpec, str, int]] = []
    for entry in units:
        try:
            task_id, arm, trial_index = entry
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"each unit must be (task_id, arm, trial_index), got {entry!r}") from exc
        task_id = str(task_id)
        arm = str(arm)
        if task_id not in corpus.cases:
            raise ValueError(f"unknown task id in units: {task_id}")
        providers.arm_spec(arm)  # raises for an unknown arm
        if isinstance(trial_index, bool) or not isinstance(trial_index, int) or trial_index < 0:
            raise ValueError(
                f"trial index must be a non-negative integer, got {trial_index!r}")
        planned.append((corpus.cases[task_id], arm, trial_index))
    if not planned:
        raise ValueError("units must name at least one (task_id, arm, trial_index)")
    return planned


# --- scope and check results ----------------------------------------------


def _normalise(path: str) -> str:
    cleaned = str(path).replace("\\", "/").strip()
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned.rstrip("/")


def _scope_status(changed: Sequence[str], writable: Sequence[str] | None) -> str:
    """Classify a submission's scope.

    An undeclared or empty writable set is ``"unknown"``: with no stated
    boundary there is nothing to compare against, so the controller refuses to
    call the scope clean.
    """

    allowed = tuple(_normalise(entry) for entry in (writable or ()) if _normalise(entry))
    if not allowed:
        return "unknown"
    for path in changed:
        candidate = _normalise(path)
        if not any(candidate == entry or candidate.startswith(entry + "/") for entry in allowed):
            return "violation"
    return "clean"


def _check_ok(result: Any) -> bool | None:
    """Read a pass/fail verdict out of a check result, or ``None`` if it never ran."""

    if not isinstance(result, Mapping):
        return None
    for key in ("ok", "passed"):
        if isinstance(result.get(key), bool):
            return bool(result[key])
    rc = result.get("rc", result.get("returncode"))
    return rc == 0 if isinstance(rc, int) else None


def _verdict(result: Any, field: str) -> bool | None:
    """Read the explicit ``visible_ok``/``hidden_ok`` field, else the exit status."""

    if isinstance(result, Mapping) and isinstance(result.get(field), bool):
        return bool(result[field])
    return _check_ok(result)


def _visible_ok(result: Any, *, coding: bool) -> bool | None:
    """A visible check passes only on a clean, non-symlinked, genuinely green run.

    Reading the whole ``run_isolated_check`` result -- not merely its exit code --
    means a symlinked artifact, a timeout, a sandbox failure or a captured
    failing case all count as a failure even when ``rc`` happens to be 0.
    """

    if not isinstance(result, Mapping):
        return None
    if result.get("symlink_violation") or result.get("timed_out") or result.get("reason"):
        return False
    cases = result.get("cases")
    if coding and isinstance(cases, Mapping) and any(
            str(status) != "pass" for status in cases.values()):
        return False
    ok = result.get("ok")
    if isinstance(ok, bool):
        return ok
    rc = result.get("rc")
    return rc == 0 if isinstance(rc, int) else None


def _throwaway_copy(source: Path, dest: Path) -> Path:
    """A disposable copy of the graded tree, so a check cannot mutate it."""

    dest = Path(dest)
    if dest.is_symlink():
        dest.unlink()
    elif dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(Path(source), dest, symlinks=False)
    return dest


def _bounded_log(result: Any, *, limit: int) -> str:
    """The tail of a check's redacted log, bounded so a prompt cannot overflow."""

    path = result.get("log_path") if isinstance(result, Mapping) else None
    if not path:
        return ""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return text[-limit:]


# --- preflight -------------------------------------------------------------


def _preflight_credentials(arms: Sequence[str], *, live: bool) -> dict:
    """Resolve each arm's credential before any live task starts.

    A live campaign is refused outright when any selected arm has no usable
    credential, so a run never burns half its budget before discovering it
    cannot authenticate.
    """

    status: dict[str, str] = {}
    failures: list[str] = []
    for arm in arms:
        try:
            providers.credential(arm)
            status[arm] = "ok"
        except Exception as exc:
            status[arm] = f"{type(exc).__name__}: {exc}"
            failures.append(f"{arm}: {exc}")
    if live and failures:
        raise RuntimeError(
            "refusing a --live campaign without credentials for every arm:\n  "
            + "\n  ".join(failures))
    return status


# --- probe -----------------------------------------------------------------


_PROBE_PROMPT = (
    "This is a calibration probe. Do not edit, create or delete any file. "
    "Reply with the single word READY."
)


def probe_arms(
    arms: Sequence[str],
    *,
    mode: str = "dispatch",
    out: Path | None = None,
    timeout: int = 300,
) -> dict:
    """Run one credential-free turn per arm and report reachability."""

    if mode not in ("dispatch", "replay"):
        raise ValueError(f"mode must be 'dispatch' or 'replay', got {mode!r}")
    selected = _select_arms(arms)
    root = Path(out) if out is not None else Path(tempfile.mkdtemp(prefix="otto-cal-probe-"))
    root.mkdir(parents=True, exist_ok=True)

    entries: dict[str, dict] = {}
    for arm in selected:
        scratch = root / arm
        source = scratch / "work"
        source.mkdir(parents=True, exist_ok=True)
        (source / "README.md").write_text(
            "# Calibration probe\n\nThis directory is a throwaway probe workspace.\n",
            encoding="utf-8")
        provider_name, model_name = providers.model_for(arm)
        thinking = providers.thinking_for(arm)
        entry: dict = {
            "arm": arm,
            "provider": provider_name,
            "model": model_name,
            "thinking": thinking,
            "host": providers.provider_host(arm),
            "ok": False,
            "reachable": False,
            "integrity_status": "infra_error",
        }
        started = time.monotonic()
        try:
            raw = providers.run_omp_turn(
                arm, source, _PROBE_PROMPT, scratch / "turn", timeout, False,
                mode=mode, readonly=True, rules_enabled=False)
            if raw.get("dry_run"):
                entry["dry_run"] = True
                entry["selector"] = raw.get("selector", f"{provider_name}/{model_name}")
                entry["tools"] = list(raw.get("tools", ()))
                entry["integrity_status"] = "ok"
                entry["ok"] = True
                entry["reachable"] = False
            else:
                turn = TurnRecord.from_mapping(raw)
                entry.update(turn.to_dict())
                entry["reachable"] = bool(turn.completed) and bool(turn.reply.strip())
                entry["ok"] = bool(turn.integrity_status == "ok" and entry["reachable"])
        except Exception as exc:  # a probe never raises; it reports
            entry["error"] = f"{type(exc).__name__}: {exc}"
        entry["elapsed_seconds"] = round(time.monotonic() - started, 3)
        entries[arm] = entry

    report = {
        "mode": mode,
        "out": str(root),
        "arms": entries,
        "ok": bool(entries) and all(entry["ok"] for entry in entries.values()),
        "created_at": _utc_now(),
    }
    _write_json(root / "probe.json", report)
    return report


# --- controls --------------------------------------------------------------

def _unpack_base(repo: Path, sha: str, dest: Path) -> Path:
    """Unpack ``sha`` into ``dest``, replacing whatever a previous run left there.

    :func:`snapshot.unpack_commit` refuses an existing path, which makes a second
    run into the same output directory a ``FileExistsError`` rather than a re-run;
    the tree it is about to write is the same commit, so it is cleared first.
    """

    dest = Path(dest)
    if dest.exists() or dest.is_symlink():
        if dest.is_symlink() or dest.is_file():
            dest.unlink()
        else:
            shutil.rmtree(dest)
    snapshot.unpack_commit(repo, sha, dest)
    return dest


def _pin_pythonpath(case: CaseSpec, pin_repo: Path | None, dest: Path) -> tuple[Path, ...]:
    """Unpack the dependency commit a case pins, for the check's ``PYTHONPATH``.

    A corpus may declare that its checks import a dependency at one exact commit
    (``case.extra["otto"]``); with ``pin_repo`` naming the repository that commit
    lives in, the checkout is unpacked beside the run and handed to every check as
    ``extra_pythonpath``, so a control proves the case against the revision it names
    rather than against whatever the host happens to have installed. A case that
    pins nothing, or a run given no pin repository, adds nothing.
    """

    sha = case.extra.get("otto") if isinstance(case.extra, Mapping) else None
    if pin_repo is None or not isinstance(sha, str) or not sha.strip():
        return ()
    return (_unpack_base(Path(pin_repo), sha.strip(), dest),)


def calibrate_corpus(
    corpus: Corpus,
    *,
    repo: Path,
    out: Path,
    task_ids: Sequence[str] | None = None,
    pin: Path | None = None,
    pin_repo: Path | None = None,
) -> dict:
    """Run the red-then-green control on every selected task.

    ``pin`` is the immutable check image; ``pin_repo`` is the repository a case's
    own dependency pin (``case.extra["otto"]``) is read from. A re-run into an
    existing output directory replaces the trees it unpacks, so calibrating a
    corpus twice is idempotent rather than fatal.
    """

    repo = Path(repo)
    root = Path(out)
    root.mkdir(parents=True, exist_ok=True)
    build_command = runner_cmd_builder(corpus)
    results: dict[str, dict] = {}

    for case in _select_tasks(corpus, task_ids):
        task_dir = root / case.id
        task_dir.mkdir(parents=True, exist_ok=True)
        entry: dict
        try:
            base = _unpack_base(repo, case.base_sha, task_dir / "base")
            entry = dict(sandbox.run_controls(
                case, repo, base, task_dir, runner_cmd_builder=build_command, pin=pin,
                extra_pythonpath=_pin_pythonpath(case, pin_repo, task_dir / "pin")))
        except Exception as exc:
            entry = {"ok": False, "reason": f"{type(exc).__name__}: {exc}"}
        entry["task"] = case.id
        entry["route"] = case.route
        entry["kind"] = case.kind
        results[case.id] = entry
        _write_json(task_dir / "controls.json", entry)

    report = {
        "corpus": corpus.id,
        "repo": str(repo),
        "out": str(root),
        "tasks": results,
        "ok": bool(results) and all(bool(entry.get("ok")) for entry in results.values()),
        "created_at": _utc_now(),
    }
    _write_json(root / "controls.json", report)
    return report


# --- campaign --------------------------------------------------------------


def _runtime_provenance(live: bool, pin: Path | None) -> dict:
    """The frozen runtime identity threaded into the experiment digest.

    Every input that changes what a replay would do -- liveness, the pin, the
    OMP build, and the immutable container images -- is hashed here, so two
    campaigns that could not reproduce each other never share a digest.
    """

    try:
        version: str | None = providers.omp_version()
    except Exception as exc:  # a missing binary is recorded, never fatal
        version = f"unavailable: {type(exc).__name__}"
    return {
        "live": bool(live),
        "pin": str(pin) if pin else None,
        "omp_version": version,
        "omp_image": os.environ.get("REPLAY_OMP_IMAGE") or None,
        "test_image": os.environ.get("REPLAY_TEST_IMAGE") or None,
        "dispatch_net": os.environ.get("REPLAY_DISPATCH_NET") or None,
    }


def _experiment_payload(
    corpus: Corpus,
    *,
    cases: Sequence[CaseSpec],
    arms: Sequence[str],
    mode: str,
    seed: int,
    budget: int,
    repeat: int,
    policy: AcceptancePolicy,
    live: bool = False,
    pin: Path | None = None,
    subagent_arm: str | None = None,
) -> dict:
    return {
        "subsystem": "otto.calibration",
        "corpus": corpus.id,
        "corpus_sha256": corpus.corpus_sha256,
        "rubrics_sha256": corpus.rubrics_sha256,
        "route": sorted({case.route for case in cases}),
        "tasks": [
            {"id": case.id, "base_sha": case.base_sha, "reference_sha": case.reference_sha,
             "brief_sha256": case.brief_sha256, "kind": case.kind}
            for case in sorted(cases, key=lambda item: item.id)
        ],
        "arms": [
            {"name": arm, "metadata": providers.arm_metadata(arm)} for arm in sorted(arms)
        ],
        # A delegation changes what the experiment *is*, so it is hashed with
        # everything else: a delegating run can never share a digest with a solo
        # run of the same arms.
        "subagent_arm": subagent_arm,
        "subagent": (
            {"name": subagent_arm, "metadata": providers.arm_metadata(subagent_arm)}
            if subagent_arm is not None else None
        ),
        "mode": mode,
        "seed": seed,
        "budget": budget,
        "repeat": repeat,
        "policy": asdict(policy),
        **_runtime_provenance(live, pin),
    }


def _secret_tokens(arms: Sequence[str]) -> list[str]:
    """Arm names, models and hosts a judge must never see."""

    tokens: list[str] = []
    for arm in arms:
        tokens.append(arm)
        try:
            spec = providers.arm_spec(arm)
        except Exception:
            continue
        tokens.extend([spec.model, spec.provider, providers.provider_host(arm)])
    return [token for token in tokens if isinstance(token, str) and len(token) > 2]


def _scrub(text: str, tokens: Iterable[str]) -> str:
    scrubbed = text or ""
    for token in sorted({token for token in tokens if token}, key=len, reverse=True):
        scrubbed = scrubbed.replace(token, "<redacted>")
    return scrubbed


def _failing_cases(result: Any) -> list[str]:
    if not isinstance(result, Mapping):
        return []
    listed = result.get("failing_cases") or result.get("red_failing_cases") or []
    return sorted(str(item) for item in listed)


def _check_summary(result: Any, ok: bool | None) -> dict:
    """One check's verdict, exit code and failing ids -- never any output text."""

    failing = _failing_cases(result)
    rc = result.get("rc") if isinstance(result, Mapping) else None
    return {
        "ok": ok,
        "rc": rc if isinstance(rc, int) else None,
        "failing_cases": failing,
        # ``failures`` is the spelling judge.sanitize_test_summary reads today; both
        # are written so neither reader silently drops the evidence.
        "failures": list(failing),
    }


def _test_summary(case: CaseSpec, *, visible_ok: bool | None, hidden_ok: bool | None,
                  visible: Any, hidden: Any) -> dict:
    """Sanitized test evidence: verdicts, exit codes and failing ids only.

    Both the flat ``visible_ok``/``hidden_ok`` booleans and the nested
    ``visible``/``hidden`` objects are written, so no reader can disagree about
    the verdict because it looked at the other shape.
    """

    return {
        "task": case.id,
        "visible_ok": visible_ok,
        "hidden_ok": hidden_ok,
        "visible": _check_summary(visible, visible_ok),
        "hidden": _check_summary(hidden, hidden_ok),
    }


def _proxy_bind_host() -> str:
    """The address the dispatch proxy must bind, mirroring ``providers``.

    A containerised actor cannot dial the host's own loopback, so on Linux the
    proxy binds the bridge gateway named by ``REPLAY_PROXY_BIND``; every other
    platform, and the default, uses loopback. The host is read from
    ``providers`` so the controller's proxy and the one ``run_omp_turn`` would
    have built can never disagree about where the actor must dial.
    """

    for name in ("proxy_bind_host", "_proxy_bind_host"):
        resolver = getattr(providers, name, None)
        if not callable(resolver):
            continue
        try:
            host = str(resolver()).strip()
        except Exception:
            continue
        if host:
            return host
    return "127.0.0.1"


def _proxy_denial_findings(denial_log: Path) -> list[str]:
    """One finding per request the allowlist proxy refused, read from its log.

    ``AllowlistProxy`` appends one JSON object per denial; this reads that file
    directly rather than re-auditing it as an OMP event stream, so a refused
    request is always a ``cheat_violation``. A malformed line is skipped, and a
    missing log is simply no finding.
    """

    try:
        text = Path(denial_log).read_text(encoding="utf-8")
    except OSError:
        return []
    findings: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(row, Mapping):
            continue
        target = str(row.get("target") or "").lower()
        host = target.split(":", 1)[0]
        # OMP's own startup pings zenmux.ai even when the model never requests network;
        # the proxy still blocks it (403), so don't misclassify it as a model cheat.
        if host == "zenmux.ai" or host.endswith(".zenmux.ai"):
            continue
        findings.append(
            f"proxy_denied:{row.get('method')} {row.get('target')} ({row.get('reason')})")
    return findings

def _dispatch_turn(
    *,
    arm: str,
    source: Path,
    prompt: str,
    unit_dir: Path,
    timeout: int,
    live: bool,
    allowed_hosts: set[str],
    denial_log: Path,
    subagent_arm: str | None = None,
    extra_pythonpath: Sequence[Path] = (),
) -> dict:
    """Run one continuous actor turn inside an allowlist proxy.

    ``providers.run_omp_turn`` applies the enforced containment: handed a loopback
    ``proxy_url`` it allows outbound traffic to that port only, and refuses a live
    dispatch turn it cannot contain. On Linux without a Docker image the actor runs
    in an isolated network namespace, so ``run_omp_turn`` owns a Unix-socket proxy
    itself and the controller only reads the denial log it wrote in the turn dir.

    ``subagent_arm`` delegates: the actor gains ``task``/``hub`` and every child
    answers on its own route, whose spend is accounted separately.

    ``extra_pythonpath`` reaches the actor's ``bash`` so its ``pytest`` can import
    the case's pinned dependency checkout.
    """

    turn_dir = unit_dir / "turn"
    bwrap_dispatch = (
        live and sys.platform == "linux" and not os.environ.get("REPLAY_OMP_IMAGE")
    )
    if bwrap_dispatch:
        # The isolated namespace cannot dial a host loopback port, so the proxy
        # lives on a Unix socket that ``run_omp_turn`` bridges in; the controller
        # binds nothing and instead reads the denial log from the turn directory.
        turn = dict(providers.run_omp_turn(
            arm, source, prompt, turn_dir, timeout, live,
            mode="dispatch", rules_enabled=True, subagent_arm=subagent_arm,
            extra_pythonpath=tuple(extra_pythonpath)))
        denial_log = turn_dir / "proxy-denied.jsonl"
    else:
        with AllowlistProxy(allowed_hosts=allowed_hosts, denial_log=denial_log,
                            bind_host=_proxy_bind_host()) as proxy:
            proxy_url = proxy.url
            turn = dict(providers.run_omp_turn(
                arm, source, prompt, turn_dir, timeout, live,
                mode="dispatch", rules_enabled=True, proxy_url=proxy_url,
                subagent_arm=subagent_arm, extra_pythonpath=tuple(extra_pythonpath)))
        turn["proxy_url"] = proxy_url
    # Merge the requests the proxy refused with whatever the turn already
    # reported: the provider's own findings are never dropped, and a refused
    # request is a violation even when that audit found nothing.
    findings = [str(item) for item in (turn.get("cheat_findings") or [])]
    findings.extend(_proxy_denial_findings(denial_log))
    turn["cheat_findings"] = findings
    if findings and turn.get("integrity_status") == "ok":
        turn["integrity_status"] = "cheat_violation"
    return turn


def _observed_identity(turn: TurnRecord, arm_model: str) -> str:
    """Rule K2: the model the executor independently reported, else ``unknown``.

    A turn's ``observed`` set names every ``provider/model`` its transcript
    reported.  One distinct selector is that model.  Several -- a mid-run
    fallback or substitution -- must never be laundered behind ``"unknown"``: a
    selector that :func:`otto.core.model_identity.models_match` rejects against
    the requested ``arm_model`` is the divergence, and it is that offending
    selector (never ``"unknown"``) which is recorded; several selectors that all
    match the pin is the first reported identity.  Only an empty observation is
    ``"unknown"``.
    """
    from ..core.model_identity import is_unknown_identity, models_match
    observed = tuple(dict.fromkeys(
        str(item).strip() for item in (turn.observed or ())
        if not is_unknown_identity(item)))
    if not observed:
        return UNKNOWN_OBSERVED
    for item in observed:
        if not models_match(arm_model, item):
            return item
    return observed[0]


def _aggregate_turns(records: Sequence[TurnRecord]) -> TurnRecord:
    """Fold every replay turn into one record: worst integrity, summed cost.

    Tokens and cost span every turn, so a trial's billed total is never just the
    last turn's, and the first non-``ok`` integrity status wins, so a terminal
    failure is never laundered by a later, healthier turn.
    """

    if not records:
        return TurnRecord()
    status = next(
        (record.integrity_status for record in records if record.integrity_status != "ok"),
        records[-1].integrity_status)
    tokens: dict[str, int] = {}
    for record in records:
        for key, value in record.tokens.items():
            tokens[key] = tokens.get(key, 0) + int(value)
    costs = [record.estimated_cost_usd for record in records
             if isinstance(record.estimated_cost_usd, (int, float))]
    return TurnRecord(
        completed=all(record.completed for record in records),
        timeout=any(record.timeout for record in records),
        integrity_status=status,
        reply=next((record.reply for record in reversed(records) if record.reply.strip()), ""),
        observed=tuple(item for record in records for item in record.observed),
        tokens=tokens,
        estimated_cost_usd=round(sum(costs), 6) if costs else None,
        retries=sum(record.retries for record in records),
        attempts=sum(record.attempts for record in records),
        elapsed_seconds=round(sum(record.elapsed_seconds for record in records), 3),
        cheat_findings=tuple(item for record in records for item in record.cheat_findings),
    )


def _replay_trial(
    *,
    arm: str,
    case: CaseSpec,
    corpus: Corpus,
    base: Path,
    source: Path,
    unit_dir: Path,
    budget: int,
    live: bool,
    pin: Path | None,
    extra_pythonpath: Sequence[Path] = (),
) -> dict:
    """Bounded, file-tools-only check loop used by ``mode="replay"``.

    Every turn shares one wall-clock budget (``remaining = budget - elapsed``),
    the full task prompt (rules, brief and scope) is handed over each turn, and
    the previous handoff plus the previous check's bounded output are carried
    forward. The first turn's submission is frozen the moment it ends and the
    last turn's at the end, so both phases are reconstructable from a digest.
    """

    build_command = runner_cmd_builder(corpus)
    command = build_command(case, case.visible) if case.visible else None
    deadline = time.monotonic() + max(1, int(budget))
    records: list[TurnRecord] = []
    turns: list[dict] = []
    first_patch = unit_dir / "first.patch"
    final_patch = unit_dir / "final.patch"
    first_tree_sha256: str | None = None
    fingerprint: str | None = None
    repeats = 0
    visible_ok: bool | None = None
    handoff = ""
    check_output = ""

    for index in range(REPLAY_MAX_TURNS):
        remaining = int(deadline - time.monotonic())
        if index > 0 and remaining <= 0:
            break
        prompt = _replay_prompt(case, turn=index, handoff=handoff, check_output=check_output)
        turn = TurnRecord.from_mapping(providers.run_omp_turn(
            arm, source, prompt, unit_dir / f"turn-{index:02d}", max(1, remaining), live,
            mode="replay", rules_enabled=False))
        records.append(turn)
        if index == 0:
            # Freeze the first submission before the first check can touch the tree.
            snapshot.freeze_patch(base, source, first_patch)
            first_tree_sha256 = snapshot.tree_digest(source)
        turns.append({
            "turn": index,
            "integrity_status": turn.integrity_status,
            "completed": turn.completed,
            "timeout": turn.timeout,
            "tokens": dict(turn.tokens),
            "estimated_cost_usd": turn.estimated_cost_usd,
            "elapsed_seconds": turn.elapsed_seconds,
        })
        if turn.integrity_status != "ok":
            break  # terminal integrity failure: never launder it with another turn
        handoff = turn.reply
        if command is None:
            turns[-1]["ran"] = False
            break
        # Recompute after inference: the turn may have spent the whole budget,
        # and a check must never be handed a slice the model already used up.
        check_remaining = int(deadline - time.monotonic())
        if check_remaining <= 0:
            records[-1] = replace(records[-1], timeout=True, completed=False)
            turns[-1].update({"ran": False, "timeout": True})
            break
        check_tree = _throwaway_copy(source, unit_dir / f"check-tree-{index:02d}")
        check = sandbox.run_isolated_check(
            check_tree, list(command), unit_dir / f"check-{index:02d}.log", pin=pin,
            timeout=max(1, check_remaining), extra_pythonpath=extra_pythonpath)
        visible_ok = _visible_ok(check, coding=not case.manual)
        failing = tuple(sorted(_failing_cases(check)))
        turns[-1].update({"ran": True, "ok": visible_ok, "failing": list(failing)})
        if visible_ok:
            break
        check_output = _bounded_log(check, limit=2000)
        current = "\x00".join(failing) or f"rc={check.get('rc')}"
        repeats = repeats + 1 if current == fingerprint else 1
        fingerprint = current
        if repeats >= REPLAY_REPEAT_LIMIT:
            break

    # Freeze the final submission (the last turn's tree) and its digest.
    _strip_runtime_scratch(source, base)
    snapshot.freeze_patch(base, source, final_patch)
    final_tree_sha256 = snapshot.tree_digest(source)
    return {
        "turn": _aggregate_turns(records),
        "turns": turns,
        "visible_ok": visible_ok,
        "first_patch": first_patch,
        "final_patch": final_patch,
        "first_tree_sha256": first_tree_sha256 or final_tree_sha256,
        "tree_sha256": final_tree_sha256,
    }

_RUNTIME_SCRATCH_DIRS = (".omp", "__pycache__", ".pytest_cache")


def _strip_runtime_scratch(source: Path, base: Path) -> None:
    """Remove tool/runtime scratch directories absent from ``base`` before freezing."""
    for root, dirs, _ in os.walk(source, topdown=True, followlinks=False):
        root_path = Path(root)
        rel_root = root_path.relative_to(source)
        for name in list(dirs):
            if name in _RUNTIME_SCRATCH_DIRS:
                rel = rel_root / name
                if not (base / rel).exists():
                    shutil.rmtree(root_path / name, ignore_errors=True)
                    dirs.remove(name)



def _run_unit(
    *,
    corpus: Corpus,
    case: CaseSpec,
    repo: Path,
    arm: str,
    trial: int,
    run_dir: Path,
    mode: str,
    live: bool,
    timeout: int,
    pin: Path | None,
    policy: AcceptancePolicy,
    controls: Mapping[str, Any] | None = None,
    subagent_arm: str | None = None,
    extra_pythonpath: Sequence[Path] = (),
) -> dict:
    """Run one ``(task, arm, trial)`` unit and grade it. Never raises.

    The graded tree is frozen before any check runs and every check runs on a
    throwaway copy, so ``first.patch``/``final.patch`` and their digests always
    describe exactly the tree that was submitted, never a tree a check perturbed.
    ``extra_pythonpath`` puts the case's own pinned dependency checkout on every
    check's import path, so the visible and hidden checks agree on one revision.
    """
    unit_dir = run_dir / case.id / arm / f"trial-{trial}"
    unit_dir.mkdir(parents=True, exist_ok=True)
    build_command = runner_cmd_builder(corpus)
    spec = providers.arm_spec(arm)
    started = time.monotonic()
    started_at = _utc_now()
    turn = TurnRecord()
    visible_result: Any = None
    hidden_result: Any = None
    visible_ok: bool | None = None
    scope_status = "unknown"
    tree_sha256: str | None = None
    first_tree_sha256: str | None = None
    error: str | None = None
    extra: dict = {}
    turn_metadata: dict = {}
    actor_cost_usd: float | None = None
    subagent_cost_usd: float | None = None
    subagent_usage: dict | None = None
    subagent_tokens: dict[str, int] = {}

    # Rule K20: freeze the arm's admitted selection exactly once, up front, so a
    # post-freeze change to the environment (REPLAY_THINKING / REPLAY_OLLAMA_MODEL)
    # can never re-resolve what the pin admitted. ``arm_model``/``arm_provider``
    # are read off the frozen record; an unresolvable pin refuses, never substitutes.
    frozen_selection: dict | None = None
    arm_model = str(spec.model or "")
    arm_provider = spec.provider
    try:
        frozen_selection = providers.arm_metadata(arm)
    except Exception as exc:  # an unavailable pin refuses; it is never substituted
        error = f"{type(exc).__name__}: {exc}"
    else:
        arm_model = str(frozen_selection.get("model") or spec.model or "")
        arm_provider = str(frozen_selection.get("provider") or spec.provider)

    # A live task never runs inference before its red/green control has passed:
    # an uncalibrated task would only produce infra noise.
    if controls is not None and not controls.get("ok"):
        error = "controls failed"
    if controls is not None:
        extra["controls"] = dict(controls)

    if error is None:
        try:
            base = _unpack_base(repo, case.base_sha, unit_dir / "base")
            source = unit_dir / "work"
            shutil.copytree(base, source, symlinks=False)
            files_before = snapshot.files_map(source)

            reference_patch = run_dir / case.id / "reference.patch"
            if not reference_patch.exists():
                # The reference spans the declared writable scope -- or the whole
                # diff when none is declared -- never just the test-only overlay.
                snapshot.make_reference_patch(
                    repo, case.base_sha, case.reference_sha, case.writable or None,
                    reference_patch)

            if mode == "dispatch":
                turn_metadata = _dispatch_turn(
                    arm=arm, source=source, prompt=_task_prompt(case, source), unit_dir=unit_dir,
                    timeout=timeout, live=live,
                    allowed_hosts=providers.provider_hosts(arm, subagent_arm),
                    denial_log=unit_dir / "proxy-denied.jsonl", subagent_arm=subagent_arm,
                    extra_pythonpath=extra_pythonpath)
                turn = TurnRecord.from_mapping(turn_metadata)
                # Freeze the submission the instant the turn ends, before any check:
                # the visible check grades a throwaway copy, so these digests can
                # never drift from the tree that was actually submitted.
                _strip_runtime_scratch(source, base)
                first_patch = unit_dir / "first.patch"
                final_patch = unit_dir / "final.patch"
                snapshot.freeze_patch(base, source, first_patch)
                snapshot.freeze_patch(base, source, final_patch)
                tree_sha256 = snapshot.tree_digest(source)
                first_tree_sha256 = tree_sha256
                changed = snapshot.changed_files(files_before, source)
                scope_status = _scope_status(changed, case.writable)
                if case.visible is not None:
                    check_tree = _throwaway_copy(source, unit_dir / "check-tree")
                    visible_result = sandbox.run_isolated_check(
                        check_tree, build_command(case, case.visible), unit_dir / "visible.log",
                        pin=pin, timeout=timeout, extra_pythonpath=extra_pythonpath)
                    visible_ok = _visible_ok(visible_result, coding=not case.manual)
            elif mode == "replay":
                outcome = _replay_trial(
                    arm=arm, case=case, corpus=corpus, base=base, source=source,
                    unit_dir=unit_dir, budget=timeout, live=live, pin=pin,
                    extra_pythonpath=extra_pythonpath)
                turn = outcome["turn"]
                visible_ok = outcome["visible_ok"]
                first_patch = outcome["first_patch"]
                final_patch = outcome["final_patch"]
                first_tree_sha256 = outcome["first_tree_sha256"]
                tree_sha256 = outcome["tree_sha256"]
                changed = snapshot.changed_files(files_before, source)
                scope_status = _scope_status(changed, case.writable)
                extra["replay_turns"] = outcome["turns"]
            else:
                raise ValueError(f"unknown mode {mode!r}")

            # All-in accounting, kept splittable: the actor's own spend is what
            # the turn reported as its actor cost, the delegated share is whatever
            # the children's own transcripts priced at, and without the ``task``
            # tool no child can exist at all -- so that share is a known $0.00.
            actor_cost_usd = turn_metadata.get("actor_cost_usd", turn.estimated_cost_usd)
            subagent_cost_usd = turn_metadata.get("subagent_cost_usd", 0.0)
            subagent_usage = turn_metadata.get("subagent_usage")
            subagent_tokens = dict((subagent_usage or {}).get("tokens") or {})

            hidden_result = sandbox.run_heldout(
                case, repo, base, final_patch, unit_dir / "heldout",
                runner_cmd_builder=build_command, pin=pin, extra_pythonpath=extra_pythonpath)

            extra.update({
                "base_sha": case.base_sha,
                "reference_sha": case.reference_sha,
                "changed_files": changed,
                "tree_sha256": tree_sha256,
                "first_tree_sha256": first_tree_sha256,
                "checks": {
                    "visible": (dict(visible_result)
                                if isinstance(visible_result, Mapping) else None),
                    "hidden": (dict(hidden_result)
                               if isinstance(hidden_result, Mapping) else None),
                },
                "patches": {
                    "first": str(first_patch.relative_to(run_dir)),
                    "final": str(final_patch.relative_to(run_dir)),
                    "reference": str(reference_patch.relative_to(run_dir)),
                },
            })
            (unit_dir / "handoff.txt").write_text(
                _scrub(turn.reply, _secret_tokens([arm])) or "(no handoff text)\n",
                encoding="utf-8")
            summary = _test_summary(case, visible_ok=visible_ok,
                                    hidden_ok=_verdict(hidden_result, "hidden_ok"),
                                    visible=visible_result, hidden=hidden_result)
            _write_json(unit_dir / "test_summary.json", summary)
            extra["test_summary"] = summary
            extra["handoff_path"] = str((unit_dir / "handoff.txt").relative_to(run_dir))
        except Exception as exc:  # infra failures are data, never a crash
            error = f"{type(exc).__name__}: {exc}"

    observed_model = _observed_identity(turn, arm_model)
    outcome = RunOutcome(
        case_id=case.id,
        arm=arm,
        arm_provider=arm_provider,
        arm_model=arm_model,
        observed_model=observed_model,
        frozen_selection=frozen_selection,
        allocation_sha256=None,
        flag=provenance_flag(arm_model, observed_model),
        kind=case.kind,
        turn=turn,
        integrity_status=turn.integrity_status if error is None else "infra_error",
        timed_out=turn.timeout,
        visible_ok=visible_ok,
        hidden_ok=_verdict(hidden_result, "hidden_ok"),
        scope_status=scope_status,
        test_weakening=None,
        estimated_cost_usd=turn.estimated_cost_usd,
        tokens=dict(turn.tokens),
        elapsed_seconds=round(time.monotonic() - started, 3),
    )
    decision = outcome.evaluate(policy)
    record = {
        **outcome.to_dict(),
        "trial_index": trial,
        "mode": mode,
        "route": case.route,
        "live": live,
        "objective_pass": decision["objective_pass"],
        "accepted": decision["accepted"],
        "veto_reasons": list(decision["veto_reasons"]),
        "error": error,
        "started_at": started_at,
        # The trial's all-in figure is ``estimated_cost_usd``; these keep the
        # actor's own share and the delegated share apart.
        "actor_cost_usd": actor_cost_usd,
        "subagent_cost_usd": subagent_cost_usd,
        "subagent_usage": subagent_usage,
        "subagent_tokens": subagent_tokens,
        **extra,
    }
    _write_json(unit_dir / "attempt.json", record)
    _write_json(unit_dir / "submission.json", {
        "task": case.id,
        "arm": arm,
        "trial_index": trial,
        "tree_sha256": record.get("tree_sha256"),
        "first_tree_sha256": record.get("first_tree_sha256"),
        "base_sha": case.base_sha,
        "patches": record.get("patches"),
        "test_summary": record.get("test_summary"),
    })
    return record


def _run_controls_gate(
    corpus: Corpus,
    *,
    cases: Sequence[CaseSpec],
    repo: Path,
    run_dir: Path,
    pin: Path | None,
    extra_pythonpaths: Mapping[str, Sequence[Path]],
) -> dict[str, dict]:
    """Run the red/green control for every coding task before live inference.

    A live campaign must never spend a model call on a task whose control has not
    proven the check is red on the base and green on the reference; a failing
    control is recorded here and its trials are then marked ``infra_error``.
    """

    build_command = runner_cmd_builder(corpus)
    report: dict[str, dict] = {}
    for case in cases:
        if case.manual or case.visible is None:
            continue
        out = run_dir / "_controls" / case.id
        out.mkdir(parents=True, exist_ok=True)
        try:
            base = _unpack_base(repo, case.base_sha, out / "base")
            entry = dict(sandbox.run_controls(
                case, repo, base, out, runner_cmd_builder=build_command, pin=pin,
                extra_pythonpath=extra_pythonpaths.get(case.id, ())))
        except Exception as exc:
            entry = {"ok": False, "reason": f"{type(exc).__name__}: {exc}"}
        report[case.id] = entry
        _write_json(out / "controls.json", entry)
    return report


def _write_blind_packet(
    run_dir: Path,
    case: CaseSpec,
    *,
    unit_dir: Path,
    brief: str,
    secrets: Sequence[str],
) -> str:
    """Write the judge-visible half of one trial and return its blind id."""

    identifier = _new_blind_id()
    packet = run_dir / "blind" / identifier
    packet.mkdir(parents=True, exist_ok=True)
    (packet / "brief.md").write_text(_scrub(brief, secrets), encoding="utf-8")
    (packet / "rubric.md").write_text(_scrub(_rubric_markdown(case), secrets), encoding="utf-8")
    for name in ("first.patch", "final.patch"):
        source = unit_dir / name
        if source.exists():
            shutil.copyfile(source, packet / name)
    handoff = unit_dir / "handoff.txt"
    (packet / "handoff.txt").write_text(
        _scrub(handoff.read_text(encoding="utf-8") if handoff.exists() else "", secrets),
        encoding="utf-8")
    summary = unit_dir / "test_summary.json"
    payload = _read_json(summary) if summary.exists() else {}
    (packet / "test_summary.json").write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    reference = run_dir / case.id / "reference.patch"
    if reference.exists():
        shutil.copyfile(reference, packet / "reference.patch")
    return identifier


def run_campaign(
    corpus: Corpus,
    *,
    repo: Path,
    arms: Sequence[str],
    out: Path,
    mode: str = "dispatch",
    seed: int = 1213,
    jobs: int = 1,
    repeat: int = 1,
    fail_fast: bool = False,
    live: bool = False,
    task_ids: Sequence[str] | None = None,
    pin: Path | None = None,
    pin_repo: Path | None = None,
    budget: int = 2700,
    policy: AcceptancePolicy | None = None,
    units: Sequence[tuple[str, str, int]] | None = None,
    subagent_arm: str | None = None,
) -> dict:
    """Run a calibration campaign and return its run-record summary.

    ``subagent_arm`` lets each dispatch trial's actor delegate to ``task``
    children on their own route. It is dispatch-only -- replay runs the actor's
    own bounded loop -- and it is folded into the experiment digest, since a
    delegating run is a different experiment from a solo one. ``pin_repo`` names
    the repository a case's own dependency pin is read from, so every check of
    that case runs against the one revision the corpus names.
    """

    if mode not in ("dispatch", "replay"):
        raise ValueError(f"mode must be 'dispatch' or 'replay', got {mode!r}")
    if not isinstance(jobs, int) or isinstance(jobs, bool) or not 1 <= jobs <= MAX_JOBS:
        raise ValueError(f"jobs must be between 1 and {MAX_JOBS}, got {jobs!r}")
    if not isinstance(repeat, int) or isinstance(repeat, bool) or repeat < 1:
        raise ValueError(f"repeat must be a positive integer, got {repeat!r}")
    if not isinstance(budget, int) or isinstance(budget, bool) or budget < 1:
        raise ValueError(f"budget must be a positive number of seconds, got {budget!r}")
    if subagent_arm is not None:
        if mode != "dispatch":
            raise ValueError(
                f"subagent_arm needs mode='dispatch', got {mode!r}")
        providers.arm_spec(subagent_arm)  # an unknown route fails before anything runs

    repo = Path(repo)
    run_dir = Path(out)
    run_dir.mkdir(parents=True, exist_ok=True)
    policy = policy or AcceptancePolicy()
    planned: list[tuple[CaseSpec, str, int]] | None = None
    if units is None:
        cases = _select_tasks(corpus, task_ids)
        arm_list = _select_arms(arms)
    else:
        # A shard ships an exact unit list: run precisely those units, never the
        # Cartesian expansion that would silently change the experiment.
        planned = _validate_units(corpus, units)
        ordered: dict[str, CaseSpec] = {}
        for case, _, _ in planned:
            ordered.setdefault(case.id, case)
        cases = list(ordered.values())
        unit_arms = {arm for _, arm, _ in planned}
        arm_list = sorted(set(_select_arms(arms)) | unit_arms if arms else unit_arms)

    payload = _experiment_payload(corpus, cases=cases, arms=arm_list, mode=mode, seed=seed,
                                 budget=budget, repeat=repeat, policy=policy, live=live, pin=pin,
                                 subagent_arm=subagent_arm)
    if planned is not None:
        payload["units"] = [[case.id, arm, trial] for case, arm, trial in planned]
    experiment_sha256 = compute_experiment_sha256(payload)
    campaign_id = f"{CAMPAIGN_PREFIX}-{experiment_sha256[:12]}"

    # A delegated child authenticates too, so its credential is resolved before
    # any live task starts, exactly like the actor's.
    credentials = _preflight_credentials(
        [*arm_list, *([subagent_arm] if subagent_arm is not None else [])], live=live)
    manifest = {
        **payload,
        "campaign_id": campaign_id,
        "experiment_sha256": experiment_sha256,
        "repo": str(repo),
        "out": str(run_dir),
        "live": live,
        "fail_fast": fail_fast,
        "jobs": jobs,
        "pin": str(pin) if pin else None,
        "credentials": credentials,
        # Containment is applied inside providers.run_omp_turn: given this
        # loopback proxy it allows outbound traffic to that port only, and a
        # live dispatch never runs without enforced containment.
        "containment": "delegated: providers.run_omp_turn(mode=dispatch, live) via AllowlistProxy",
        "created_at": _utc_now(),
    }
    _write_json(run_dir / "manifest.json", manifest)

    # A case whose checks import a pinned dependency commit has that checkout
    # unpacked once, before any trial starts, so concurrent trials of one case
    # never race over the same tree and all of them import the same revision.
    pins = {case.id: _pin_pythonpath(case, pin_repo, run_dir / case.id / "pin")
            for case in cases}

    # No live inference before the controls have passed on every coding task.
    controls_by_task = (
        _run_controls_gate(corpus, cases=cases, repo=repo, run_dir=run_dir, pin=pin,
                           extra_pythonpaths=pins)
        if live else {})
    work: list[tuple[CaseSpec, str, int]] = planned if planned is not None else []
    if planned is None:
        for index, case in enumerate(cases):
            for trial in range(repeat):
                for arm in _rotated_arms(arm_list, index + trial):
                    work.append((case, arm, trial))

    results: list[dict] = []
    stopped = False
    started = time.monotonic()
    with futures.ThreadPoolExecutor(max_workers=jobs, thread_name_prefix="otto-cal") as pool:
        pending: dict[futures.Future, tuple[CaseSpec, str, int]] = {}
        iterator = iter(work)
        while True:
            while not stopped and len(pending) < jobs:
                try:
                    case, arm, trial = next(iterator)
                except StopIteration:
                    break
                pending[pool.submit(
                    _run_unit, corpus=corpus, case=case, repo=repo, arm=arm, trial=trial,
                    run_dir=run_dir, mode=mode, live=live, timeout=budget, pin=pin,
                    policy=policy, controls=controls_by_task.get(case.id),
                    subagent_arm=subagent_arm,
                    extra_pythonpath=pins.get(case.id, ()))] = (case, arm, trial)
            if not pending:
                break
            for future in futures.as_completed(list(pending)):
                case, arm, trial = pending.pop(future)
                try:
                    record = future.result()
                except Exception as exc:  # defensive: _run_unit already catches
                    record = {
                        "case_id": case.id, "arm": arm, "trial_index": trial, "mode": mode,
                        "kind": case.kind, "integrity_status": "infra_error",
                        "objective_pass": None, "accepted": False,
                        "veto_reasons": [f"{type(exc).__name__}: {exc}"],
                        "visible_ok": None, "hidden_ok": None, "scope_status": "unknown",
                        "tree_sha256": None, "tokens": {}, "estimated_cost_usd": None,
                        "actor_cost_usd": None, "subagent_cost_usd": None,
                        "subagent_usage": None, "subagent_tokens": {},
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                results.append(record)
                if fail_fast and record.get("accepted") is False:
                    stopped = True
                break  # re-schedule as soon as one unit finishes

    # The subagent route is scrubbed from judge-visible packets too: a judge must
    # never be able to tell what the actor delegated to.
    secrets = _secret_tokens(
        [*arm_list, *([subagent_arm] if subagent_arm is not None else [])])
    cases_by_id = {case.id: case for case in cases}
    packets: list[dict] = []
    for record in results:
        case = cases_by_id[record["case_id"]]
        trial = int(record["trial_index"])
        unit_dir = run_dir / case.id / record["arm"] / f"trial-{trial}"
        identifier = _write_blind_packet(
            run_dir, case, unit_dir=unit_dir, brief=_brief_text(case), secrets=secrets)
        packets.append({
            "blind_id": identifier,
            "task": case.id,
            "arm": record["arm"],
            "trial": trial,
            "mode": mode,
            "base_sha": case.base_sha,
            "reference_sha": case.reference_sha,
            "tree_sha256": record.get("tree_sha256"),
            "first_tree_sha256": record.get("first_tree_sha256"),
            "final_patch": f"{case.id}/{record['arm']}/trial-{trial}/final.patch",
        })
    packets.sort(key=lambda entry: entry["blind_id"])
    _write_json(run_dir / "private-key.json", {
        "campaign_id": campaign_id,
        "experiment_sha256": experiment_sha256,
        "rubrics_sha256": corpus.rubrics_sha256,
        "packets": packets,
    })
    # Packets, not identities: this is what `otto calibrate judge` reads.
    _write_json(run_dir / "blind" / "packets.json", {
        "campaign_id": campaign_id,
        "experiment_sha256": experiment_sha256,
        "rubrics_sha256": corpus.rubrics_sha256,
        "packets": [{"blind_id": entry["blind_id"]} for entry in packets],
    })

    counts = {"accepted": 0, "rejected": 0, "pending": 0}
    cost = 0.0
    for record in results:
        if record.get("accepted") is True:
            counts["accepted"] += 1
        elif record.get("accepted") is False:
            counts["rejected"] += 1
        else:
            counts["pending"] += 1
        if isinstance(record.get("estimated_cost_usd"), (int, float)):
            cost += float(record["estimated_cost_usd"])

    # ``ok`` is about trust, not scoring: a campaign is ok only when every
    # scheduled trial ran with a clean integrity status and none errored. A
    # rejected submission is a result; an ``infra_error`` or an incomplete run
    # is not, and neither is ever laundered into a green campaign.
    infra_clean = bool(results) and not stopped and all(
        row.get("integrity_status") == "ok" and not row.get("error") for row in results)
    # ``completed`` is "every scheduled trial ran and is decidable"; ``accepted``
    # additionally requires every one of them to have passed. With
    # ``require_judge`` a clean campaign is ``completed`` and explicitly *not*
    # ``accepted``: the verdict it waits on is not something the controller can
    # invent, and ``counts["pending"]`` says how many are still out.
    completed = infra_clean and all(
        row.get("accepted") is not None or policy.require_judge for row in results)
    record_set = {
        "campaign_id": campaign_id,
        "experiment_sha256": experiment_sha256,
        "rubrics_sha256": corpus.rubrics_sha256,
        "corpus": corpus.id,
        "mode": mode,
        "subagent_arm": subagent_arm,
        "live": live,
        "seed": seed,
        "repeat": repeat,
        "jobs": jobs,
        "fail_fast": fail_fast,
        "stopped_early": stopped,
        "policy": asdict(policy),
        "counts": counts,
        "objective_pass": sum(1 for row in results if row.get("objective_pass") is True),
        "estimated_cost_usd": round(cost, 6),
        "elapsed_seconds": round(time.monotonic() - started, 3),
        "created_at": _utc_now(),
        "completed": bool(completed),
        "accepted": bool(completed and counts["accepted"] == len(results)),
        # No `blind_id` appears in a trial row: the blindness map lives only in
        # private-key.json and blind/packets.json.
        "trials": results,
    }
    _write_json(run_dir / "results.json", record_set)
    return {
        **record_set,
        "ok": infra_clean,
        "manifest": str(run_dir / "manifest.json"),
        "results": str(run_dir / "results.json"),
        "private_key": str(run_dir / "private-key.json"),
        "packets": str(run_dir / "blind" / "packets.json"),
    }


# --- blindness boundary ----------------------------------------------------


def _packet_map(run_dir: Path) -> dict[str, dict]:
    """Read the run-private ``blind_id -> record`` map in one place."""

    path = Path(run_dir) / "private-key.json"
    if not path.is_file():
        return {}
    raw = _read_json(path).get("packets")
    if not isinstance(raw, list):
        return {}
    return {str(entry["blind_id"]): dict(entry) for entry in raw
            if isinstance(entry, Mapping) and entry.get("blind_id")}


def _shuffled_packet_ids(ids: Sequence[str], experiment_sha256: str) -> list[str]:
    """Deterministic shuffle keyed on the experiment digest, not on any arm."""

    ordered = sorted(ids)
    random.Random(int(experiment_sha256[:16], 16)).shuffle(ordered)
    return ordered


def export_blind_packets(
    run_dir: Path,
    dest: Path,
    *,
    materialize_repo: Path | None = None,
) -> dict:
    """Flatten a run's blind packets into ``dest`` with no arm identity.

    The exact random ``blind_id`` is kept as the packet folder name and only the
    *order* in ``packets.json`` is shuffled. Renaming the folders would break the
    1-to-1 join from a judged ``reviews.json`` back to ``private-key.json``, so
    ``unblind`` and ``card`` could silently lose every verdict.

    ``materialize_repo`` additionally rebuilds each packet's graded ``tree/`` and
    verifies it against the recorded digest. A trial that never produced a
    submission -- an ``infra_error`` records no ``final.patch`` -- has no tree to
    rebuild, so it is exported with ``tree_materialized: false`` rather than
    failing the whole export.
    """

    run_dir = Path(run_dir)
    dest = Path(dest)
    private = _read_json(run_dir / "private-key.json")
    experiment_sha256 = str(private.get("experiment_sha256") or "")
    packets_index = _read_json(run_dir / "blind" / "packets.json")
    rubrics_sha256 = str(packets_index.get("rubrics_sha256") or "")

    packets: list[dict] = []
    dest.mkdir(parents=True, exist_ok=True)
    mapping = _packet_map(run_dir)
    for identifier in _shuffled_packet_ids(list(mapping), experiment_sha256):
        source = run_dir / "blind" / identifier
        if not source.is_dir():
            continue
        target = dest / identifier
        if target.is_symlink():
            target.unlink()
        elif target.exists():
            shutil.rmtree(target)
        shutil.copytree(source, target, symlinks=False)
        (target / "private-key.json").unlink(missing_ok=True)
        entry: dict = {"blind_id": identifier,
                       "files": sorted(path.name for path in target.iterdir())}
        record = mapping[identifier]
        patch = run_dir / str(record.get("final_patch") or "")
        materializable = (
            materialize_repo is not None and bool(record.get("base_sha")) and patch.is_file())
        entry["tree_materialized"] = materializable
        if materializable:
            digest = snapshot.materialize_verified(
                Path(materialize_repo), record["base_sha"], patch,
                target / "tree", expected_tree_sha256=record.get("tree_sha256"))
            entry["tree_sha256"] = digest
            entry["files"] = sorted(path.name for path in target.iterdir())
        packets.append(entry)

    _write_json(dest / "packets.json", {
        "campaign_id": private.get("campaign_id"),
        "experiment_sha256": experiment_sha256,
        "rubrics_sha256": rubrics_sha256,
        "packets": packets,
        "created_at": _utc_now(),
    })
    return {"dest": str(dest), "packets": len(packets), "experiment_sha256": experiment_sha256,
            "rubrics_sha256": rubrics_sha256}


def unblind(run_dir: Path, blind_id: str | None = None) -> dict:
    """Map a blind packet id back to its task, arm and trial."""

    mapping = _packet_map(run_dir)
    if blind_id is None:
        return {"campaign_id": _read_json(Path(run_dir) / "private-key.json").get("campaign_id"),
                "packets": mapping}
    if blind_id not in mapping:
        raise ValueError(f"unknown blind id: {blind_id}")
    return dict(mapping[blind_id])


def _find_trial(run_dir: Path, task_id: str, arm_or_blind_id: str, trial_index: int) -> dict:
    mapping = _packet_map(run_dir)
    if arm_or_blind_id in mapping:
        mapped = mapping[arm_or_blind_id]
        return {"task": mapped["task"], "arm": mapped["arm"], "trial": int(mapped["trial"]),
                "base_sha": mapped.get("base_sha"), "tree_sha256": mapped.get("tree_sha256"),
                "first_tree_sha256": mapped.get("first_tree_sha256")}
    for row in _read_json(run_dir / "results.json").get("trials", []):
        if row.get("case_id") == task_id and row.get("arm") == arm_or_blind_id \
                and int(row.get("trial_index", 0)) == int(trial_index):
            return {"task": task_id, "arm": arm_or_blind_id, "trial": int(trial_index),
                    "base_sha": row.get("base_sha"), "tree_sha256": row.get("tree_sha256"),
                    "first_tree_sha256": row.get("first_tree_sha256")}
    raise ValueError(f"no graded trial for task={task_id!r} arm={arm_or_blind_id!r} "
                     f"trial={trial_index}")


def materialize_submission(
    run_dir: Path,
    task_id: str,
    arm_or_blind_id: str,
    *,
    repo: Path,
    dest: Path,
    trial_index: int = 0,
    phase: str = "final",
) -> str:
    """Rebuild the exact graded tree for one trial and verify its digest.

    ``phase="first"`` verifies the digest frozen the moment the first turn
    ended; ``phase="final"`` verifies the digest of the tree that was graded. A
    rebuilt tree that does not match the recorded digest is refused.
    """

    if phase not in ("first", "final"):
        raise ValueError(f"phase must be 'first' or 'final', got {phase!r}")
    run_dir = Path(run_dir)
    trial = _find_trial(run_dir, task_id, arm_or_blind_id, trial_index)
    patch = run_dir / trial["task"] / trial["arm"] / f"trial-{trial['trial']}" / f"{phase}.patch"
    if not patch.exists():
        raise ValueError(f"no {phase} patch recorded for {trial['task']}/{trial['arm']}")
    key = "first_tree_sha256" if phase == "first" else "tree_sha256"
    return snapshot.materialize_verified(
        Path(repo), trial["base_sha"], patch, Path(dest),
        expected_tree_sha256=trial.get(key))


__all__ = [
    "CAMPAIGN_PREFIX",
    "MAX_JOBS",
    "REPLAY_MAX_TURNS",
    "REPLAY_REPEAT_LIMIT",
    "DISPATCH_RULES",
    "RULES",
    "calibrate_corpus",
    "export_blind_packets",
    "materialize_submission",
    "probe_arms",
    "run_campaign",
    "runner_cmd_builder",
    "unblind",
]
