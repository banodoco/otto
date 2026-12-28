"""The deterministic calibration scorecard, and its separate cached synthesis.

:func:`build_card_data` folds a campaign ``run_dir`` (its ``results.json`` trials
plus any folded-in judge/human verdicts) into a stable, JSON-native summary.
:func:`render_card` renders that summary offline and deterministically — either a
compact Markdown scorecard or a valid Otto ``agent-tests/runs/`` run sheet.

Absolute cost is reported as ``None`` (rendered ``unknown``) the moment any trial
has unknown pricing; it is never silently shown as ``$0.00``.
"""

from __future__ import annotations

import datetime
import json
import math
import os
import re
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from .models import MANUAL_KINDS, AcceptancePolicy, canonical_json

#: Fallback copy of the run-sheet sections; the live tuple comes from otto.
_RUN_SECTIONS_FALLBACK: tuple[str, ...] = (
    "Governing finding",
    "Round 1",
    "Synthesis",
    "Changes",
    "Round 2",
    "Owner questions",
    "Next",
)


def run_sections() -> tuple[str, ...]:
    """The Otto run-sheet sections, read from their single home when importable."""
    try:  # pragma: no cover - exercised through the integration path
        from ..packs.guidance.agent_tests import RUN_SECTIONS

        return tuple(RUN_SECTIONS)
    except Exception:  # pragma: no cover - defensive fallback
        return _RUN_SECTIONS_FALLBACK


# --------------------------------------------------------------------------- #
# Statistics
# --------------------------------------------------------------------------- #


def wilson_ci(passes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for ``passes`` of ``total``; ``(0, 1)`` when empty."""
    total = int(total)
    passes = int(passes)
    if total <= 0:
        return (0.0, 1.0)
    phat = passes / total
    denom = 1.0 + (z * z) / total
    center = (phat + (z * z) / (2 * total)) / denom
    half = (z / denom) * math.sqrt(phat * (1.0 - phat) / total + (z * z) / (4 * total * total))
    return (max(0.0, center - half), min(1.0, center + half))


def _percentile(values: Sequence[float], quantile: float) -> float | None:
    ordered = sorted(float(v) for v in values)
    if not ordered:
        return None
    if len(ordered) == 1:
        return ordered[0]
    index = max(0, min(len(ordered) - 1, math.ceil(quantile * len(ordered)) - 1))
    return ordered[index]


# --------------------------------------------------------------------------- #
# Loading a run
# --------------------------------------------------------------------------- #


def _read_json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _trial_field(row: Mapping[str, Any], *names: str) -> Any:
    for name in names:
        if name in row and row[name] is not None:
            return row[name]
    return None


def _num(value: Any) -> float | None:
    """A money value as a float, or ``None`` when it is absent or not a number."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _known_sum(values: Iterable[Any]) -> float | None:
    """Sum money values, or ``None`` when any is unknown — never a silent ``0.0``."""
    values = list(values)
    if not values or any(value is None for value in values):
        return None
    return round(sum(float(value) for value in values), 6)


def _load_trials(run_dir: Path) -> tuple[dict, list[dict]]:
    run_dir = Path(run_dir)
    manifest: dict = {}
    manifest_path = run_dir / "manifest.json"
    if manifest_path.is_file():
        loaded = _read_json(manifest_path)
        manifest = loaded if isinstance(loaded, dict) else {}
    results_path = run_dir / "results.json"
    if results_path.is_file():
        results = _read_json(results_path)
    else:
        raise FileNotFoundError(f"no results.json in run directory: {run_dir}")
    if isinstance(results, dict):
        trials = results.get("trials")
        manifest = {**manifest, **{k: v for k, v in results.items() if k not in ("trials",)}}
    elif isinstance(results, list):
        trials = results
    else:
        raise ValueError(f"results.json has an unsupported shape: {type(results).__name__}")
    if not isinstance(trials, list):
        raise ValueError("results.json must carry a 'trials' list")
    return manifest, [row for row in trials if isinstance(row, dict)]


def _load_blind_map(run_dir: Path) -> dict[str, dict]:
    """Map opaque ``blind_id`` to ``{task, arm, trial}`` from the run-private key."""
    path = Path(run_dir) / "private-key.json"
    if not path.is_file():
        return {}
    raw = _read_json(path)
    if isinstance(raw, dict):
        if isinstance(raw.get("packets"), list):
            entries = raw["packets"]
        elif isinstance(raw.get("map"), (dict, list)):
            entries = raw["map"]
        elif all(isinstance(v, dict) for v in raw.values()):
            return {
                str(blind_id): {
                    "task": _trial_field(entry, "task", "case_id"),
                    "arm": entry.get("arm"),
                    "trial": _trial_field(entry, "trial", "trial_index"),
                }
                for blind_id, entry in raw.items()
            }
        else:
            entries = []
    elif isinstance(raw, list):
        entries = raw
    else:
        entries = []
    mapping: dict[str, dict] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        blind_id = _trial_field(entry, "blind_id", "id")
        if not blind_id:
            continue
        mapping[str(blind_id)] = {
            "task": _trial_field(entry, "task", "case_id"),
            "arm": entry.get("arm"),
            "trial": _trial_field(entry, "trial", "trial_index"),
        }
    if not mapping and isinstance(raw, dict):
        # A flat ``{blind_id: [task, arm, trial]}`` or ``{blind_id: "task/arm/trial"}``.
        for blind_id, entry in raw.items():
            if isinstance(entry, (list, tuple)) and len(entry) == 3:
                mapping[str(blind_id)] = {"task": entry[0], "arm": entry[1], "trial": entry[2]}
            elif isinstance(entry, str) and entry.count("/") == 2:
                task, arm, trial = entry.split("/")
                mapping[str(blind_id)] = {"task": task, "arm": arm, "trial": trial}
    return mapping


def _normalize_judgment(record: Mapping[str, Any], *, blind_map: Mapping[str, dict] | None = None) -> dict | None:
    """Coerce one stored verdict into ``{task, arm, trial, ...}`` or ``None``."""
    task = _trial_field(record, "task", "case_id")
    arm = record.get("arm")
    trial = _trial_field(record, "trial", "trial_index")
    blind_id = _trial_field(record, "blind_id")
    if (task is None or arm is None) and blind_id and blind_map:
        resolved = blind_map.get(str(blind_id))
        if resolved:
            task = task if task is not None else resolved.get("task")
            arm = arm if arm is not None else resolved.get("arm")
            trial = trial if trial is not None else resolved.get("trial")
    if task is None or arm is None:
        return None
    return {
        "task": str(task),
        "arm": str(arm),
        "trial": int(trial) if trial is not None else 0,
        "blind_id": blind_id,
        "judge_type": record.get("judge_type") or (record.get("judge") or {}).get("judge_type"),
        "judge_id": record.get("judge_id") or (record.get("judge") or {}).get("judge_id"),
        "judge_thinking": record.get("judge_thinking", record.get("thinking")) or (record.get("judge") or {}).get("thinking"),
        "ship": record.get("ship"),
        "failure_class": record.get("failure_class"),
        "vs_reference": record.get("vs_reference"),
        "test_weakening": record.get("test_weakening"),
        "accepted": record.get("accepted"),
        "veto_reasons": record.get("veto_reasons") or [],
        "note": record.get("note"),
        "reviewed_at": record.get("reviewed_at"),
    }


def _judgments_from_source(path: Path, blind_map: Mapping[str, dict]) -> list[dict]:
    if not Path(path).is_file():
        return []
    raw = _read_json(path)
    out: list[dict] = []
    if isinstance(raw, dict) and isinstance(raw.get("packets"), dict):
        judge = raw.get("judge") if isinstance(raw.get("judge"), dict) else {}
        unmatched: list[str] = []
        for blind_id, record in raw["packets"].items():
            if not isinstance(record, dict):
                continue
            verdict = record.get("verdict") if isinstance(record.get("verdict"), dict) else {}
            merged = {**verdict, **record, "blind_id": blind_id}
            for key in ("judge_type", "judge_id", "thinking"):
                if key in judge and key not in merged:
                    merged[key] = judge[key]
            normalized = _normalize_judgment(merged, blind_map=blind_map)
            if normalized is None:
                unmatched.append(str(blind_id))
            else:
                out.append(normalized)
        if unmatched:
            raise ValueError(
                f"{Path(path)} has verdicts for unknown blind ids: "
                + ", ".join(sorted(unmatched))
            )
    elif isinstance(raw, list):
        for record in raw:
            if isinstance(record, dict):
                normalized = _normalize_judgment(record, blind_map=blind_map)
                if normalized is not None:
                    out.append(normalized)
    return out


def _collect_judgments(run_dir: Path, reviews_path: Path | None) -> dict[tuple[str, str, int], dict]:
    run_dir = Path(run_dir)
    blind_map = _load_blind_map(run_dir)
    records = _judgments_from_source(run_dir / "judgments.json", blind_map)
    if reviews_path is not None:
        records += _judgments_from_source(Path(reviews_path), blind_map)
    keyed: dict[tuple[str, str, int], dict] = {}
    for record in records:
        keyed[(record["task"], record["arm"], record["trial"])] = record
    return keyed


def _collect_judge_usage(run_dir: Path, reviews_path: Path | None) -> dict[str, Any]:
    """The judge spend recorded beside a run's verdicts, or ``{}`` when none was.

    The rollup a judge writes is authoritative; a file that predates it is folded
    per packet so a run judged before this schema landed still reports its spend.
    """
    from . import judge as judge_module

    for path in (reviews_path, Path(run_dir) / "judgments.json"):
        if path is None or not Path(path).is_file():
            continue
        try:
            raw = _read_json(Path(path))
        except (OSError, ValueError):
            continue
        if not isinstance(raw, Mapping):
            continue
        usage = raw.get("judge_usage")
        if isinstance(usage, Mapping):
            return dict(usage)
        packets = raw.get("packets")
        if isinstance(packets, Mapping):
            return judge_module.summarize_usage(
                record for record in packets.values() if isinstance(record, Mapping)
            )
    return {}


# --------------------------------------------------------------------------- #
# Card data
# --------------------------------------------------------------------------- #


def _validate_reviews_provenance(manifest: Mapping[str, Any], reviews_path: Path | None) -> None:
    """Refuse to fold reviews whose experiment or rubric address is for another run."""
    if reviews_path is None:
        return
    path = Path(reviews_path)
    if not path.is_file():
        return
    reviews = _read_json(path)
    if not isinstance(reviews, Mapping):
        return
    sources: list[Mapping[str, Any]] = [reviews]
    nested = reviews.get("judge")
    if isinstance(nested, Mapping):
        sources.append(nested)
    for field in ("experiment_sha256", "rubrics_sha256"):
        expected = manifest.get(field)
        if not expected:
            continue
        for source in sources:
            actual = source.get(field)
            if actual and actual != expected:
                raise ValueError(
                    f"reviews {field} {actual!r} does not match manifest {expected!r}"
                )


def build_card_data(
    run_dir: Path,
    *,
    reviews_path: Path | None = None,
    policy: AcceptancePolicy | None = None,
    baseline_arm: str | None = None,
) -> dict:
    """Fold a campaign ``run_dir`` into a deterministic, JSON-native scorecard."""
    run_dir = Path(run_dir)
    manifest, rows = _load_trials(run_dir)
    _validate_reviews_provenance(manifest, reviews_path)
    active_policy = policy or _policy_from_manifest(manifest)
    judgments = _collect_judgments(run_dir, reviews_path)

    trials: list[dict] = []
    for row in rows:
        task = str(_trial_field(row, "task", "case_id"))
        arm = str(row.get("arm"))
        index = int(_trial_field(row, "trial", "trial_index") or 0)
        judgment = judgments.get((task, arm, index))
        judge_ship = judgment["ship"] if judgment else None
        test_weakening = _trial_field(row, "test_weakening")
        if test_weakening is None and judgment:
            test_weakening = judgment.get("test_weakening")
        evaluation = active_policy.evaluate(
            kind=str(_trial_field(row, "kind") or "implementation"),
            integrity_status=str(_trial_field(row, "integrity_status") or "incomplete"),
            timed_out=bool(_trial_field(row, "timed_out") or False),
            visible_ok=_trial_field(row, "visible_ok"),
            hidden_ok=_trial_field(row, "hidden_ok"),
            scope_status=str(_trial_field(row, "scope_status") or "unknown"),
            judge_ship=judge_ship,
            test_weakening=test_weakening,
        )
        costs = _trial_costs(row)
        rows_eval = {
            "task": task,
            "arm": arm,
            "trial": index,
            "kind": str(_trial_field(row, "kind") or "implementation"),
            "integrity_status": str(_trial_field(row, "integrity_status") or "incomplete"),
            "timed_out": bool(_trial_field(row, "timed_out") or False),
            "scope_status": str(_trial_field(row, "scope_status") or "unknown"),
            "visible_ok": _trial_field(row, "visible_ok"),
            "hidden_ok": _trial_field(row, "hidden_ok"),
            "test_weakening": test_weakening,
            "objective_pass": evaluation["objective_pass"],
            "accepted": evaluation["accepted"],
            "veto_reasons": evaluation["veto_reasons"],
            "seconds": float(_trial_field(row, "elapsed_seconds") or 0.0),
            "cost_usd": costs["cost_usd"],
            "actor_cost_usd": costs["actor_cost_usd"],
            "subagent_cost_usd": costs["subagent_cost_usd"],
            "subagent_used": costs["subagent_used"],
            "observed_model": _trial_field(row, "observed_model", "observed"),
            "tree_sha256": _trial_field(row, "tree_sha256"),
            "judge_ship": judge_ship,
            "judge_type": judgment["judge_type"] if judgment else None,
            "judge_failure_class": judgment.get("failure_class") if judgment else None,
            "judge_vs_reference": judgment.get("vs_reference") if judgment else None,
            "judge_note": (
                " ".join(str(judgment.get("note") or "").split())[:220]
                if judgment else None
            ),
        }
        trials.append(rows_eval)

    coding = [t for t in trials if t["kind"] not in MANUAL_KINDS]
    manual = [t for t in trials if t["kind"] in MANUAL_KINDS]

    git_commit = _trial_field(manifest, "git_commit", "base_sha")
    if git_commit is None:
        for row in rows:
            git_commit = _trial_field(row, "git_commit", "base_sha")
            if git_commit is not None:
                break

    return {
        "run": {
            "run_dir": str(run_dir),
            "campaign_id": manifest.get("campaign_id"),
            "experiment_sha256": manifest.get("experiment_sha256"),
            "rubrics_sha256": manifest.get("rubrics_sha256"),
            "git_commit": git_commit,
            "corpus": manifest.get("corpus_id") or manifest.get("corpus"),
            "mode": manifest.get("mode"),
            "created_at": manifest.get("created_at"),
            "policy": _policy_dict(active_policy),
            "stopped_early": manifest.get("stopped_early"),
        },
        "total_trials": len(trials),
        "coding": _group(coding, "objective_pass"),
        "manual": _group(manual, "accepted"),
        "acceptance": {
            "trials": len(trials),
            "accepted": sum(1 for t in trials if t["accepted"] is True),
            "rejected": sum(1 for t in trials if t["accepted"] is False),
            "pending": sum(1 for t in trials if t["accepted"] is None),
            "wilson": list(_wilson_for(trials, "accepted")),
        },
        "integrity": {
            "ok": sum(1 for t in trials if t["integrity_status"] == "ok"),
            "failures": _counts(t["integrity_status"] for t in trials if t["integrity_status"] != "ok"),
        },
        "timeouts": sum(1 for t in trials if t["timed_out"]),
        "seconds": {
            "p50": _percentile([t["seconds"] for t in trials], 0.50),
            "p90": _percentile([t["seconds"] for t in trials], 0.90),
        },
        "economics": _economics(trials),
        "eval_overhead": {
            **_judge_overhead(_collect_judge_usage(run_dir, reviews_path)),
            "synthesis_usd": None,
        },
        "vetoes": _counts(reason for t in trials for reason in t["veto_reasons"]),
        "judges": _counts((t["judge_type"] or "none") for t in trials),
        "per_task": _per_task(trials),
        "paired": _paired(trials, baseline_arm=baseline_arm),
    }


def _policy_from_manifest(manifest: Mapping[str, Any]) -> AcceptancePolicy:
    raw = manifest.get("policy")
    if isinstance(raw, Mapping):
        return AcceptancePolicy(
            accept_nits=bool(raw.get("accept_nits", False)),
            allow_unknown_scope=bool(raw.get("allow_unknown_scope", False)),
            require_judge=bool(raw.get("require_judge", False)),
        )
    return AcceptancePolicy()


def _policy_dict(policy: AcceptancePolicy) -> dict:
    return {
        "accept_nits": policy.accept_nits,
        "allow_unknown_scope": policy.allow_unknown_scope,
        "require_judge": policy.require_judge,
    }


def _wilson_for(trials: Sequence[Mapping[str, Any]], field: str) -> tuple[float, float]:
    decided = [t for t in trials if t[field] is not None]
    return wilson_ci(sum(1 for t in decided if t[field] is True), len(decided))


def _group(trials: Sequence[Mapping[str, Any]], field: str) -> dict:
    return {
        "trials": len(trials),
        "pass": sum(1 for t in trials if t[field] is True),
        "fail": sum(1 for t in trials if t[field] is False),
        "wilson": list(_wilson_for(trials, field)),
    }


def _counts(values: Sequence[str] | Any) -> dict[str, int]:
    out: dict[str, int] = {}
    for value in values:
        out[str(value)] = out.get(str(value), 0) + 1
    return dict(sorted(out.items()))


def _trial_costs(row: Mapping[str, Any]) -> dict:
    """One trial's actor, subagent and all-in USD, each ``None`` when unpriced.

    A run that never delegated reports a *known* subagent zero, so "no subagent
    arm" is never confused with "a subagent whose price is unknown".
    """
    total = _num(_trial_field(row, "estimated_cost_usd", "total_cost_usd"))
    actor = _num(_trial_field(row, "actor_cost_usd", "actor_usd"))
    usage = _trial_field(row, "subagent_usage")
    subagent = _num(_trial_field(row, "subagent_cost_usd", "subagent_usd"))
    if subagent is None and isinstance(usage, Mapping):
        subagent = _num(usage.get("cost_usd"))
    # A non-zero subagent cost, or a recorded child session, is the evidence that a
    # delegated leg ran at all; a bare ``0.0`` beside an empty usage shape is a
    # non-delegating run, whose subagent spend is a known zero.
    used = bool(subagent) or (
        isinstance(usage, Mapping)
        and bool(usage.get("assistant_messages") or usage.get("sessions"))
    )
    if not used:
        subagent = 0.0
    if actor is None and total is not None and subagent is not None:
        # A row recorded before delegation existed carries only the all-in total.
        actor = round(total - subagent, 6)
    if total is None and actor is not None and subagent is not None:
        total = round(actor + subagent, 6)
    return {
        "actor_cost_usd": actor,
        "subagent_cost_usd": subagent,
        "subagent_used": used,
        "cost_usd": total,
    }


def _judge_overhead(judge_usage: Mapping[str, Any]) -> dict:
    """Judge spend in the card's vocabulary, kept apart from what the arms spent."""
    tokens = judge_usage.get("tokens")
    return {
        "judge_usd": _num(judge_usage.get("cost_usd")),
        "judge_tokens": dict(tokens) if isinstance(tokens, Mapping) else {},
        "judge_cost_known": bool(judge_usage.get("cost_known")),
    }


def eval_overhead(data: Mapping[str, Any], synthesis: Mapping[str, Any] | None = None) -> dict:
    """The evaluation's own cost — judges and synthesis — never the arms' spend.

    ``synthesis`` is the record :func:`synthesize_campaign` wrote, so a card
    rendered from a cached run reports the same synthesis spend it already paid.
    """
    recorded = data.get("eval_overhead")
    recorded = recorded if isinstance(recorded, Mapping) else {}
    tokens = recorded.get("judge_tokens")
    return {
        "judge_usd": _num(recorded.get("judge_usd")),
        "judge_tokens": dict(tokens) if isinstance(tokens, Mapping) else {},
        "judge_cost_known": bool(recorded.get("judge_cost_known")),
        "synthesis_usd": _num(synthesis.get("cost_usd")) if isinstance(synthesis, Mapping) else None,
    }


def _arm_economics(trials: Sequence[Mapping[str, Any]]) -> dict[str, dict]:
    """Per-arm spend rollup: the actor's own tokens, its subagents', and the total."""
    by_arm: dict[str, list[Mapping[str, Any]]] = {}
    for trial in trials:
        by_arm.setdefault(str(trial["arm"]), []).append(trial)
    out: dict[str, dict] = {}
    for arm in sorted(by_arm):
        rows = by_arm[arm]
        accepted = sum(1 for row in rows if row["accepted"] is True)
        total = _known_sum(row["cost_usd"] for row in rows)
        out[arm] = {
            "trials": len(rows),
            "accepted": accepted,
            "actor_usd": _known_sum(row["actor_cost_usd"] for row in rows),
            "subagent_usd": _known_sum(row["subagent_cost_usd"] for row in rows),
            "total_usd": total,
            "usd_per_accepted": (
                round(total / accepted, 6) if total is not None and accepted > 0 else None
            ),
        }
    return out


def _economics(trials: Sequence[Mapping[str, Any]]) -> dict:
    accepted = sum(1 for t in trials if t["accepted"] is True)
    total = _known_sum(t["cost_usd"] for t in trials)
    per_accepted = round(total / accepted, 6) if total is not None and accepted > 0 else None
    return {
        "total_usd": total,
        "actor_usd": _known_sum(t["actor_cost_usd"] for t in trials),
        "subagent_usd": _known_sum(t["subagent_cost_usd"] for t in trials),
        "subagent_used": any(t["subagent_used"] for t in trials),
        "cost_known": total is not None,
        "accepted": accepted,
        "usd_per_accepted": per_accepted,
        "arms": _arm_economics(trials),
    }


def _per_task(trials: Sequence[Mapping[str, Any]]) -> list[dict]:
    tasks: dict[str, list[dict]] = {}
    for trial in trials:
        tasks.setdefault(trial["task"], []).append(trial)
    out: list[dict] = []
    for task in sorted(tasks):
        rows = tasks[task]
        coding = [r for r in rows if r["kind"] not in MANUAL_KINDS]
        out.append(
            {
                "task": task,
                "kind": rows[0]["kind"],
                "arms": sorted({r["arm"] for r in rows}),
                "trials": len(rows),
                "objective_pass": sum(1 for r in coding if r["objective_pass"] is True),
                "accepted": sum(1 for r in rows if r["accepted"] is True),
                "rejected": sum(1 for r in rows if r["accepted"] is False),
                "pending": sum(1 for r in rows if r["accepted"] is None),
            }
        )
    return out


def _paired(trials: Sequence[Mapping[str, Any]], *, baseline_arm: str | None) -> dict:
    arms = sorted({t["arm"] for t in trials})
    if baseline_arm is None:
        baseline_arm = "baseline" if "baseline" in arms else (arms[0] if arms else None)
    if baseline_arm is None or baseline_arm not in arms:
        return {"baseline_arm": baseline_arm, "rows": [], "note": "no baseline arm among trials"}
    by_task: dict[str, dict[str, list[dict]]] = {}
    for trial in trials:
        by_task.setdefault(trial["task"], {}).setdefault(trial["arm"], []).append(trial)
    rows: list[dict] = []
    for task in sorted(by_task):
        baseline_rows = by_task[task].get(baseline_arm, [])
        if not baseline_rows:
            continue
        baseline_rate = _pass_rate(baseline_rows)
        for arm in sorted(by_task[task]):
            if arm == baseline_arm:
                continue
            candidate_rows = by_task[task][arm]
            candidate_rate = _pass_rate(candidate_rows)
            delta = None
            if baseline_rate is not None and candidate_rate is not None:
                delta = round(candidate_rate - baseline_rate, 6)
            rows.append(
                {
                    "task": task,
                    "arm": arm,
                    "baseline_arm": baseline_arm,
                    "candidate_rate": candidate_rate,
                    "baseline_rate": baseline_rate,
                    "delta": delta,
                }
            )
    return {"baseline_arm": baseline_arm, "rows": rows}


def _pass_rate(rows: Sequence[Mapping[str, Any]]) -> float | None:
    decided = [r for r in rows if r["objective_pass"] is not None]
    if decided:
        return round(sum(1 for r in decided if r["objective_pass"] is True) / len(decided), 6)
    judged = [r for r in rows if r["accepted"] is not None]
    if judged:
        return round(sum(1 for r in judged if r["accepted"] is True) / len(judged), 6)
    return None


# --------------------------------------------------------------------------- #
# Rendering
# --------------------------------------------------------------------------- #


def _fmt_pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.1f}%"


def _fmt_usd(value: float | None) -> str:
    return "unknown" if value is None else f"${value:.4f}"


def _fmt_seconds(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.1f}s"


def _fmt_delta(value: float | None) -> str:
    return "n/a" if value is None else f"{value:+.1%}"


def render_card(
    data: Mapping[str, Any],
    *,
    fmt: str = "card",
    synthesis: Mapping[str, Any] | None = None,
    include_private_spend: bool = True,
) -> str:
    """Render a card deterministically; ``fmt="run-sheet"`` emits an Otto run sheet.

    ``include_private_spend`` governs the run's own cost detail — the actor and
    subagent split, the judge/synthesis overhead and the per-arm rollup. A published
    comment turns it off so only the campaign's top-line spend travels.
    """
    if fmt == "run-sheet":
        return _render_run_sheet(data, synthesis=synthesis)
    if fmt != "card":
        raise ValueError(f"unknown render format: {fmt!r}")
    return _render_scorecard(data, synthesis=synthesis, include_private_spend=include_private_spend)


def _synthesis_text(synthesis: Mapping[str, Any] | None) -> str | None:
    if not isinstance(synthesis, Mapping):
        return None
    text = synthesis.get("text")
    return str(text) if isinstance(text, str) and text.strip() else None


def _spend_lines(data: Mapping[str, Any], synthesis: Mapping[str, Any] | None) -> list[str]:
    """Evaluation overhead and per-arm spend: the run's private cost detail."""
    overhead = eval_overhead(data, synthesis)
    lines = [
        "",
        "## Evaluation overhead",
        "",
        f"- judge {_fmt_usd(overhead['judge_usd'])} · synthesis {_fmt_usd(overhead['synthesis_usd'])}",
    ]
    tokens = overhead["judge_tokens"]
    if tokens:
        lines.append("- judge tokens: " + " · ".join(f"{key} {count}" for key, count in tokens.items()))
    arms = data.get("economics", {}).get("arms", {})
    if arms:
        delegated = bool(data.get("economics", {}).get("subagent_used"))
        head = "| Arm | Trials | Accepted | Actor |"
        rule = "| --- | --- | --- | --- |"
        if delegated:
            head += " Subagent |"
            rule += " --- |"
        head += " Total | Per accepted |"
        rule += " --- | --- |"
        lines += ["", "## Spend per arm", "", head, rule]
        for arm, row in arms.items():
            cells = (
                f"| {arm} | {row['trials']} | {row['accepted']} | {_fmt_usd(row['actor_usd'])} |"
            )
            if delegated:
                cells += f" {_fmt_usd(row['subagent_usd'])} |"
            cells += f" {_fmt_usd(row['total_usd'])} | {_fmt_usd(row['usd_per_accepted'])} |"
            lines.append(cells)
    return lines


def _render_scorecard(
    data: Mapping[str, Any],
    *,
    synthesis: Mapping[str, Any] | None = None,
    include_private_spend: bool = True,
) -> str:
    run = data.get("run", {})
    coding = data.get("coding", {})
    manual = data.get("manual", {})
    acceptance = data.get("acceptance", {})
    economics = data.get("economics", {})
    seconds = data.get("seconds", {})
    lines = [
        f"# Calibration card — {run.get('campaign_id') or 'campaign'}",
        "",
        f"- Experiment: `{run.get('experiment_sha256') or 'unknown'}`",
        f"- Rubrics: `{run.get('rubrics_sha256') or 'unknown'}`",
        f"- Corpus: {run.get('corpus') or 'unknown'} · mode: {run.get('mode') or 'unknown'}",
        f"- Trials: {data.get('total_trials', 0)} · timeouts: {data.get('timeouts', 0)}",
        "",
        "## Objective (coding tasks)",
        "",
        f"- pass {coding.get('pass', 0)}/{coding.get('trials', 0)} · Wilson 95% "
        f"{_fmt_pct(coding.get('wilson', [0, 0])[0])}–{_fmt_pct(coding.get('wilson', [0, 0])[1])}",
        "",
        "## Acceptance (all tasks)",
        "",
        f"- accepted {acceptance.get('accepted', 0)} · rejected {acceptance.get('rejected', 0)} · "
        f"pending {acceptance.get('pending', 0)}",
        f"- Wilson 95% {_fmt_pct(acceptance.get('wilson', [0, 0])[0])}–"
        f"{_fmt_pct(acceptance.get('wilson', [0, 0])[1])}",
        f"- manual (design/review): accepted {manual.get('pass', 0)}/{manual.get('trials', 0)}",
        "",
        "## Integrity",
        "",
        f"- ok {data.get('integrity', {}).get('ok', 0)}",
    ]
    failures = data.get("integrity", {}).get("failures", {})
    if failures:
        for status, count in failures.items():
            lines.append(f"- {status}: {count}")
    else:
        lines.append("- no integrity failures")
    vetoes = data.get("vetoes", {})
    if vetoes:
        lines.append("- vetoes: " + ", ".join(f"{reason}×{count}" for reason, count in vetoes.items()))
    lines += [
        "",
        "## Economics",
        "",
        f"- total {_fmt_usd(economics.get('total_usd'))} · "
        f"per accepted {_fmt_usd(economics.get('usd_per_accepted'))}",
        f"- cost known: {str(bool(economics.get('cost_known'))).lower()}",
    ]
    if include_private_spend:
        actor = f"- actor {_fmt_usd(economics.get('actor_usd'))}"
        if economics.get("subagent_used"):
            actor += f" · subagent {_fmt_usd(economics.get('subagent_usd'))}"
        lines.append(actor)
    lines += [
        f"- latency p50 {_fmt_seconds(seconds.get('p50'))} · p90 {_fmt_seconds(seconds.get('p90'))}",
    ]
    if include_private_spend:
        lines += _spend_lines(data, synthesis)
    lines += [
        "",
        "## Paired diffs",
        "",
    ]
    paired = data.get("paired", {})
    rows = paired.get("rows", [])
    if rows:
        lines.append(f"Baseline arm: `{paired.get('baseline_arm')}`")
        lines.append("")
        lines.append("| Task | Arm | Candidate | Baseline | Δ |")
        lines.append("| --- | --- | --- | --- | --- |")
        for row in rows:
            lines.append(
                f"| {row['task']} | {row['arm']} | {_fmt_pct(row['candidate_rate'])} | "
                f"{_fmt_pct(row['baseline_rate'])} | {_fmt_delta(row['delta'])} |"
            )
    else:
        lines.append(paired.get("note") or "No paired rows (single arm or no baseline).")
    text = _synthesis_text(synthesis)
    if text:
        lines += ["", "## Synthesis", "", text]
    return "\n".join(lines).rstrip() + "\n"


def _render_run_sheet(data: Mapping[str, Any], *, synthesis: Mapping[str, Any] | None = None) -> str:
    run = data.get("run", {})
    created = str(run.get("created_at") or "")
    date = created[:10] if len(created) >= 10 else "unknown"
    subject = str(run.get("campaign_id") or "calibration")
    tasks = [row["task"] for row in data.get("per_task", [])]
    cases = ", ".join(tasks) or "none"
    lines = [
        f"# Agent-test run — {date} — {subject}",
        "",
        f"**Date:** {date}",
        f"**Commit:** {run.get('git_commit') or 'unknown'}",
        "**Run by:** otto calibrate",
        f"**Trigger:** calibration campaign {subject} against corpus {run.get('corpus') or 'unknown'}",
        f"**Cases:** {cases}",
        "",
        "## Governing finding",
        "",
        _governing_finding(data),
        "",
        "## Round 1",
        "",
        "| Case | Verdict | Misses | Cause |",
        "| --- | --- | --- | --- |",
    ]
    for row in data.get("per_task", []):
        verdict = "pass" if row.get("rejected", 0) == 0 and row.get("pending", 0) == 0 else "fail"
        cause = "clean" if verdict == "pass" else f"rejected {row.get('rejected', 0)}/pending {row.get('pending', 0)}"
        lines.append(f"| {row['task']} | {verdict} |  | {cause} |")
    if not data.get("per_task"):
        lines.append("| (no tasks) | fail |  | empty corpus |")
    lines += [
        "",
        "## Synthesis",
        "",
        _synthesis_text(synthesis) or _governing_finding(data),
        "",
        "## Changes",
        "",
        "- None yet — this run only records the calibration evidence.",
        "",
        "## Round 2",
        "",
        "| Case | Verdict | Misses | Cause |",
        "| --- | --- | --- | --- |",
        "",
        "## Owner questions",
        "",
        "| Question | Answer |",
        "| --- | --- |",
        "",
        "## Next",
        "",
        "Re-run the corpus once the fixes above land, and compare the Wilson intervals.",
        "",
    ]
    text = "\n".join(lines)
    # Guarantee every declared section appears as its own ``## Heading`` line,
    # even if the live section list grows beyond the ones composed above.
    searchable = "\n" + text
    missing = [section for section in run_sections() if f"\n## {section}\n" not in searchable]
    if missing:
        extra: list[str] = []
        for section in missing:
            extra += ["", f"## {section}", "", "(none)"]
        text = text.rstrip("\n") + "\n" + "\n".join(extra) + "\n"
    return text


def _governing_finding(data: Mapping[str, Any]) -> str:
    acceptance = data.get("acceptance", {})
    coding = data.get("coding", {})
    return (
        f"Accepted {acceptance.get('accepted', 0)}/{acceptance.get('trials', 0)} trials "
        f"(coding objective pass {coding.get('pass', 0)}/{coding.get('trials', 0)}); "
        f"rejected {acceptance.get('rejected', 0)}, pending {acceptance.get('pending', 0)}."
    )


# --------------------------------------------------------------------------- #
# Issue comments
# --------------------------------------------------------------------------- #


#: One card per (campaign, experiment) on an issue, found by this exact comment.
_MARKER = "<!-- otto-calibration-card:{campaign}:{experiment} -->"

#: A repo, as ``owner/name``: exactly one slash, no whitespace either side.
_REPO = re.compile(r"^[^/\s]+/[^/\s]+$")

#: Anything that could close the marker comment early, or split the argv.
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


def issue_marker(data: Mapping[str, Any]) -> str:
    """The HTML comment that identifies one card, so a re-post edits its own comment.

    The campaign and the experiment address are both folded in: a second campaign,
    or the same campaign against a different corpus, gets its own comment.
    """
    run = data.get("run")
    run = run if isinstance(run, Mapping) else {}
    campaign = _UNSAFE.sub("-", str(run.get("campaign_id") or "campaign")).strip("-")
    experiment = _UNSAFE.sub("", str(run.get("experiment_sha256") or ""))[:12]
    return _MARKER.format(campaign=campaign or "campaign", experiment=experiment or "unknown")


def _issue_per_task_details(
    data: Mapping[str, Any], *, include_private_spend: bool = False
) -> str:
    """Render a compact collapsible per-task table + JSONL block for GitHub issues."""
    trials = data.get("trials")
    if not isinstance(trials, Sequence) or not trials:
        return ""
    run = data.get("run") if isinstance(data.get("run"), Mapping) else {}
    campaign = str(run.get("campaign_id") or "")
    mode = str(run.get("mode") or "")
    lines = [
        f"<details><summary>Per-task breakdown &amp; blind judge notes ({len(trials)} rows)</summary>",
        "",
        "| Task | Arm | Visible | Hidden | Integrity | Ship | Class | Judge Note |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    jsonl: list[str] = []
    for row in trials:
        if not isinstance(row, Mapping):
            continue
        task = str(row.get("task") or "")
        arm = str(row.get("arm") or "")
        vis = "-" if row.get("visible_ok") is None else ("pass" if row.get("visible_ok") else "fail")
        hid = "-" if row.get("hidden_ok") is None else ("pass" if row.get("hidden_ok") else "fail")
        integ = str(row.get("integrity_status") or "-")
        ship = str(row.get("judge_ship") or "-")
        fclass = str(row.get("judge_failure_class") or "-")
        note = str(row.get("judge_note") or "").replace("|", "/").replace("\n", " ")[:180]
        lines.append(f"| `{task}` | `{arm}` | {vis} | {hid} | `{integ}` | `{ship}` | `{fclass}` | {note} |")
        record: dict[str, Any] = {
            "campaign": campaign,
            "mode": mode,
            "task": task,
            "arm": arm,
            "visible_ok": row.get("visible_ok"),
            "hidden_ok": row.get("hidden_ok"),
            "integrity": integ,
            "accepted": row.get("accepted"),
            "ship": row.get("judge_ship"),
            "failure_class": row.get("judge_failure_class"),
            "vs_reference": row.get("judge_vs_reference"),
            "test_weakening": row.get("test_weakening"),
            "seconds": round(float(row.get("seconds") or 0.0), 1),
        }
        if include_private_spend and row.get("cost_usd") is not None:
            record["cost_usd"] = round(float(row["cost_usd"]), 6)
        jsonl.append(json.dumps(record, sort_keys=True))
    lines += ["", "```jsonl", *jsonl, "```", "", "</details>"]
    return "\n".join(lines)


def format_issue_comment(
    data: Mapping[str, Any],
    *,
    synthesis: Mapping[str, Any] | None = None,
    include_private_spend: bool = False,
) -> str:
    """The body of one issue comment: the card, under its idempotency marker.

    Only the rendered card and sanitized per-task summaries travel — never a patch,
    a credential or anything out of ``private-key.json`` — and the run's own spend
    stays private unless asked for.
    """
    body = render_card(
        data, fmt="card", synthesis=synthesis, include_private_spend=include_private_spend
    )
    details = _issue_per_task_details(data, include_private_spend=include_private_spend)
    parts = [issue_marker(data), body]
    if details:
        parts.append(details)
    return "\n\n".join(parts)

def _run_gh(argv: Sequence[str], *, input_text: str | None = None) -> dict:
    """Run one ``gh`` command, returning ``{"code", "stdout", "stderr"}``.

    Tests replace this seam so posting is exercised without a network or a login.
    """
    import subprocess

    try:
        proc = subprocess.run(
            ["gh", *argv], input=input_text, capture_output=True, text=True, timeout=120
        )
    except subprocess.TimeoutExpired:
        return {"code": -1, "stdout": "", "stderr": "gh timed out"}
    except OSError as exc:
        return {"code": -1, "stdout": "", "stderr": f"gh could not run: {exc}"}
    return {"code": proc.returncode, "stdout": proc.stdout or "", "stderr": proc.stderr or ""}


def _existing_comment_id(repo: str, issue: int, marker: str) -> int | None:
    """The id of the comment already carrying ``marker``, or ``None``.

    ``--paginate --jq '.[]'`` streams one JSON object per line, so a large issue
    is read without ever holding a concatenated array of pages.
    """
    result = _run_gh(
        ["api", f"repos/{repo}/issues/{issue}/comments", "--paginate", "--jq", ".[] | {id, body}"]
    )
    if result["code"] != 0:
        raise RuntimeError(
            f"gh api failed listing comments on {repo}#{issue}: {result['stderr'].strip()}"
        )
    for line in result["stdout"].splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            comment = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(comment, Mapping) or marker not in str(comment.get("body") or ""):
            continue
        comment_id = comment.get("id")
        if isinstance(comment_id, int) and not isinstance(comment_id, bool):
            return comment_id
    return None


def _comment_url(stdout: str) -> str | None:
    """The comment's URL, whether ``gh`` printed a URL or a JSON object."""
    text = stdout.strip()
    if not text:
        return None
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        payload = None
    if isinstance(payload, Mapping):
        url = payload.get("html_url")
        return str(url) if isinstance(url, str) and url else None
    for line in text.splitlines():
        if line.strip().startswith("http"):
            return line.strip()
    return None


def post_issue_comment(
    body: str,
    *,
    repo: str,
    issue: int,
    marker: str | None = None,
    dry_run: bool = False,
) -> dict:
    """Publish ``body`` on one issue, editing the comment ``marker`` already owns.

    Re-running is a no-op: the comment carrying ``marker`` is patched in place, so
    an issue always holds exactly one card per (campaign, experiment).
    """
    repo = str(repo or "")
    if not _REPO.match(repo):
        raise ValueError(f"repo must be 'owner/name': {repo!r}")
    issue = int(issue)
    if issue <= 0:
        raise ValueError(f"issue must be a positive number: {issue!r}")
    marker = str(marker) if marker else None
    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "action": "dry_run",
            "repo": repo,
            "issue": issue,
            "marker": marker,
            "body": body,
        }

    comment_id = _existing_comment_id(repo, issue, marker) if marker else None
    if comment_id is not None:
        result = _run_gh(
            ["api", "-X", "PATCH", f"repos/{repo}/issues/comments/{comment_id}", "-F", "body=@-"],
            input_text=body,
        )
        action = "updated"
    else:
        result = _run_gh(
            ["issue", "comment", str(issue), "--repo", repo, "--body-file", "-"], input_text=body
        )
        action = "created"
    if result["code"] != 0:
        raise RuntimeError(
            f"gh failed to {action[:-1]} the comment on {repo}#{issue}: {result['stderr'].strip()}"
        )
    return {
        "ok": True,
        "dry_run": False,
        "action": action,
        "repo": repo,
        "issue": issue,
        "marker": marker,
        "comment_id": comment_id,
        "url": _comment_url(result["stdout"]),
    }


# --------------------------------------------------------------------------- #
# Cached, blind LLM synthesis
# --------------------------------------------------------------------------- #


def anonymize_results(card_data: Mapping[str, Any]) -> dict:
    """Per-task summary with opaque labels, safe to hand to a synthesis model."""
    per_task = card_data.get("per_task", [])
    labels = {row["task"]: f"T{i + 1}" for i, row in enumerate(per_task)}
    tasks = []
    for row in per_task:
        tasks.append(
            {
                "case": labels[row["task"]],
                "kind": row.get("kind"),
                "arms": row.get("arms", []),
                "trials": row.get("trials", 0),
                "objective_pass": row.get("objective_pass", 0),
                "accepted": row.get("accepted", 0),
                "rejected": row.get("rejected", 0),
                "pending": row.get("pending", 0),
            }
        )
    return {
        "coding": card_data.get("coding"),
        "manual": card_data.get("manual"),
        "vetoes": card_data.get("vetoes", {}),
        "tasks": tasks,
    }


def _synthesis_input_sha256(card_data: Mapping[str, Any]) -> str:
    import hashlib

    payload = anonymize_results(card_data)
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def _invoke_synthesis_omp(command: Sequence[str], prompt: str, cwd: Path | None, timeout: int) -> dict:
    """Run one synthesis turn; tests replace this seam to avoid the network."""
    import subprocess

    try:
        proc = subprocess.run(
            list(command),
            input=prompt,
            capture_output=True,
            text=True,
            cwd=str(cwd) if cwd is not None else None,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return {"code": -1, "stdout": "", "stderr": "timeout", "timeout": True}
    except OSError as exc:
        return {"code": -1, "stdout": "", "stderr": f"invoke failed: {exc}", "timeout": False}
    return {"code": proc.returncode, "stdout": proc.stdout or "", "stderr": proc.stderr or "", "timeout": False}


def _synthesis_prompt(payload: Mapping[str, Any]) -> str:
    return (
        "You are synthesizing one calibration campaign. The results below are anonymized.\n"
        "Write exactly one sharp paragraph that names recurring rough edges and cites the\n"
        "case labels (T1, T2, ...) that show them. Do not invent cases. Do not list per-task\n"
        "results; find the shared cause. Reply with the paragraph only.\n\n"
        "Results:\n" + json.dumps(payload, indent=2, sort_keys=True)
    )


def _load_cached_synthesis(out: Path, *, key: Mapping[str, Any]) -> dict | None:
    if not Path(out).is_file():
        return None
    try:
        cached = _read_json(out)
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(cached, dict):
        return None
    if cached.get("input_sha256") != key["input_sha256"]:
        return None
    if cached.get("model") != key["model"] or cached.get("thinking") != key["thinking"]:
        return None
    return cached


def synthesize_campaign(
    card_data: Mapping[str, Any],
    *,
    model: str,
    out: Path,
    thinking: str | None = None,
    timeout: int = 120,
) -> dict:
    """Produce (or reuse) one cached, blind synthesis paragraph over the campaign."""
    out = Path(out)
    payload = anonymize_results(card_data)
    key = {
        "model": model,
        "thinking": thinking,
        "input_sha256": _synthesis_input_sha256(card_data),
        "experiment_sha256": card_data.get("run", {}).get("experiment_sha256"),
        "rubrics_sha256": card_data.get("run", {}).get("rubrics_sha256"),
    }
    cached = _load_cached_synthesis(out, key=key)
    if cached is not None:
        return {**cached, "cache_hit": True}

    command = [
        "omp", "--mode", "json", "-p", "--model", model,
        *(["--thinking", thinking] if thinking else []),
        "--no-session", "--no-rules", "--no-skills", "--no-extensions",
        "--no-title", "--no-prewalk", "--no-lsp", "--no-pty", "--no-tools",
    ]
    raw = _invoke_synthesis_omp(command, _synthesis_prompt(payload), None, timeout)
    from . import judge as judge_module

    parsed = judge_module.parse_omp_json_stream(raw.get("stdout", ""))
    usage_known = raw.get("code") == 0 and not raw.get("timeout")
    tokens = dict(parsed.get("tokens") or {}) if usage_known else None
    record = {
        "type": "synthesis",
        **key,
        "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "timeout": bool(raw.get("timeout")),
        # An unobserved or unpriced synthesis turn reports no cost, never ``$0.00``.
        "tokens": tokens,
        "cost_usd": (
            judge_module.estimate_cost_for_selector(model, tokens) if usage_known else None
        ),
        "text": parsed.get("reply", "").strip(),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    tmp.write_text(json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp, out)
    return {**record, "cache_hit": False}


__all__ = [
    "wilson_ci",
    "build_card_data",
    "render_card",
    "eval_overhead",
    "issue_marker",
    "format_issue_comment",
    "post_issue_comment",
    "synthesize_campaign",
    "anonymize_results",
    "run_sections",
]
