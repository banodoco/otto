"""A transactional SQLite ledger for calibration campaigns, trials and judgments.

Stdlib-only (:mod:`sqlite3`). The store runs in WAL mode, wraps every write in an
explicit transaction, and makes every upsert idempotent — re-unblinding a run
lands zero duplicate rows. CSV export is atomic (``.tmp`` then :func:`os.replace`).
"""

from __future__ import annotations

import csv
import json
import os
import sqlite3
from pathlib import Path
from typing import Any, Iterable, Mapping

from .models import PROVENANCE_FLAGS

DEFAULT_LEDGER_PATH = Path.home() / ".local/state/otto-calibration/ledger.sqlite3"


def default_ledger_path() -> Path:
    """The state-directory path a fresh ledger lives at when none is given."""
    return DEFAULT_LEDGER_PATH

# Columns surfaced by ``query_rows``/``export_csv`` for a trial joined to its
# judgment, in a stable order. ``judge_config_sha256`` is part of the judgment
# primary key, so a single row is emitted per (trial, judge configuration).
_TRIAL_COLUMNS = (
    "campaign_id",
    "experiment_sha256",
    "task_id",
    "arm",
    "trial_index",
    "kind",
    "integrity_status",
    "timed_out",
    "visible_ok",
    "hidden_ok",
    "scope_status",
    "objective_pass",
    "turns",
    "seconds",
    "tokens_json",
    "cost_usd",
    "cost_known",
    "actor_cost_usd",
    "subagent_cost_usd",
    "subagent_tokens_json",
    "observed_model",
    "arm_model",
    "flag",
    "frozen_selection_json",
    "allocation_sha256",
    "thinking",
    "tree_sha256",
)
_JUDGMENT_COLUMNS = (
    "blind_id",
    "judge_config_sha256",
    "judge_type",
    "judge_id",
    "judge_observed",
    "judge_thinking",
    "judge_tokens_json",
    "judge_cost_usd",
    "ship",
    "failure_class",
    "vs_reference",
    "test_weakening",
    "accepted",
    "veto_reasons_json",
    "note",
    "reviewed_at",
)
_JOIN_COLUMNS = _TRIAL_COLUMNS + _JUDGMENT_COLUMNS

_SCHEMA = """
CREATE TABLE IF NOT EXISTS campaigns (
    campaign_id TEXT PRIMARY KEY,
    mode TEXT,
    corpus_id TEXT,
    route TEXT,
    experiment_sha256 TEXT,
    rubrics_sha256 TEXT,
    created_at TEXT,
    manifest_json TEXT
);
CREATE TABLE IF NOT EXISTS trials (
    campaign_id TEXT NOT NULL,
    experiment_sha256 TEXT NOT NULL,
    task_id TEXT NOT NULL,
    arm TEXT NOT NULL,
    trial_index INTEGER NOT NULL,
    kind TEXT,
    integrity_status TEXT,
    timed_out INTEGER,
    visible_ok INTEGER,
    hidden_ok INTEGER,
    scope_status TEXT,
    objective_pass INTEGER,
    turns INTEGER,
    seconds REAL,
    tokens_json TEXT,
    cost_usd REAL,
    cost_known INTEGER,
    actor_cost_usd REAL,
    subagent_cost_usd REAL,
    subagent_tokens_json TEXT,
    observed_model TEXT,
    arm_model TEXT,
    flag TEXT,
    frozen_selection_json TEXT,
    allocation_sha256 TEXT,
    thinking TEXT,
    tree_sha256 TEXT,
    PRIMARY KEY (campaign_id, experiment_sha256, task_id, arm, trial_index)
);
CREATE TABLE IF NOT EXISTS judgments (
    campaign_id TEXT NOT NULL,
    experiment_sha256 TEXT NOT NULL,
    task_id TEXT NOT NULL,
    arm TEXT NOT NULL,
    trial_index INTEGER NOT NULL,
    blind_id TEXT,
    judge_config_sha256 TEXT NOT NULL,
    judge_type TEXT,
    judge_id TEXT,
    judge_observed TEXT,
    judge_thinking TEXT,
    judge_tokens_json TEXT,
    judge_cost_usd REAL,
    ship TEXT,
    failure_class TEXT,
    vs_reference TEXT,
    test_weakening INTEGER,
    accepted INTEGER,
    veto_reasons_json TEXT,
    note TEXT,
    reviewed_at TEXT,
    PRIMARY KEY (campaign_id, experiment_sha256, task_id, arm, trial_index, judge_config_sha256)
);
"""


#: Columns added after the first shipped schema. SQLite ``ALTER TABLE`` appends in
#: place, so an existing ledger gains them without losing a row.
_MIGRATIONS: tuple[tuple[str, str, str], ...] = (
    ("trials", "actor_cost_usd", "REAL"),
    ("trials", "subagent_cost_usd", "REAL"),
    ("trials", "subagent_tokens_json", "TEXT"),
    ("trials", "arm_model", "TEXT"),
    ("trials", "flag", "TEXT"),
    ("trials", "frozen_selection_json", "TEXT"),
    ("trials", "allocation_sha256", "TEXT"),
    ("judgments", "judge_tokens_json", "TEXT"),
    ("judgments", "judge_cost_usd", "REAL"),
)


def _ensure_migrations(conn: sqlite3.Connection) -> None:
    """Add every post-v1 column this schema expects, idempotently.

    ``CREATE TABLE IF NOT EXISTS`` never rewrites a table that already exists, so
    a database opened by an older release would silently lack the cost columns.
    Each missing column is added in turn; a column that is already there is left
    exactly as it is.
    """
    for table, column, kind in _MIGRATIONS:
        present = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
        if column in present:
            continue
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")


def _known_sum(values: Iterable[Any]) -> float | None:
    """Sum money values, or ``None`` when any is unknown — never a silent ``0.0``."""
    values = list(values)
    if not values or any(value is None for value in values):
        return None
    return round(sum(float(value) for value in values), 6)


def _as_int(value: Any) -> int | None:
    """SQLite stores booleans as 0/1 and leaves ``None`` as NULL."""
    if value is None:
        return None
    if isinstance(value, bool):
        return 1 if value else 0
    return int(value)


def _as_json(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _from_int(value: Any) -> bool | None:
    if value is None:
        return None
    return bool(value)


class CalibrationLedger:
    """Idempotent, transactional store for one or more calibration campaigns."""

    def __init__(self, db_path: Path = DEFAULT_LEDGER_PATH) -> None:
        self.db_path = Path(db_path)
        self.path = self.db_path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.path), isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.executescript(_SCHEMA)
        _ensure_migrations(self._conn)

    # -- lifecycle ---------------------------------------------------------
    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "CalibrationLedger":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- campaigns ---------------------------------------------------------
    def upsert_campaign(
        self,
        *,
        campaign_id: str,
        mode: str | None = None,
        corpus_id: str | None = None,
        route: str | None = None,
        experiment_sha256: str | None = None,
        rubrics_sha256: str | None = None,
        created_at: str | None = None,
        manifest: Mapping[str, Any] | None = None,
        manifest_json: str | None = None,
    ) -> None:
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            self._conn.execute(
                """
                INSERT INTO campaigns
                    (campaign_id, mode, corpus_id, route, experiment_sha256,
                     rubrics_sha256, created_at, manifest_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(campaign_id) DO UPDATE SET
                    mode=COALESCE(excluded.mode, campaigns.mode),
                    corpus_id=COALESCE(excluded.corpus_id, campaigns.corpus_id),
                    route=COALESCE(excluded.route, campaigns.route),
                    experiment_sha256=COALESCE(excluded.experiment_sha256, campaigns.experiment_sha256),
                    rubrics_sha256=COALESCE(excluded.rubrics_sha256, campaigns.rubrics_sha256),
                    created_at=COALESCE(excluded.created_at, campaigns.created_at),
                    manifest_json=COALESCE(excluded.manifest_json, campaigns.manifest_json)
                """,
                (
                    campaign_id,
                    mode,
                    corpus_id,
                    route,
                    experiment_sha256,
                    rubrics_sha256,
                    created_at,
                    manifest_json if manifest_json is not None else _as_json(manifest),
                ),
            )
            self._conn.execute("COMMIT")
        except BaseException:
            self._conn.execute("ROLLBACK")
            raise

    # -- trials ------------------------------------------------------------
    def upsert_trial(
        self,
        *,
        campaign_id: str,
        experiment_sha256: str,
        task_id: str,
        arm: str,
        trial_index: int,
        kind: str | None = None,
        integrity_status: str | None = None,
        timed_out: bool | None = None,
        visible_ok: bool | None = None,
        hidden_ok: bool | None = None,
        scope_status: str | None = None,
        objective_pass: bool | None = None,
        turns: int | None = None,
        seconds: float | None = None,
        tokens: Any = None,
        tokens_json: str | None = None,
        cost_usd: float | None = None,
        cost_known: bool | None = None,
        actor_cost_usd: float | None = None,
        subagent_cost_usd: float | None = None,
        subagent_tokens: Any = None,
        subagent_tokens_json: str | None = None,
        observed_model: str | None = None,
        arm_model: str | None = None,
        flag: str | None = None,
        frozen_selection: Any = None,
        frozen_selection_json: str | None = None,
        allocation_sha256: str | None = None,
        thinking: str | None = None,
        tree_sha256: str | None = None,
    ) -> None:
        if flag is not None and flag not in PROVENANCE_FLAGS:
            raise ValueError(f"trial flag {flag!r} not in {PROVENANCE_FLAGS}")
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            self._conn.execute(
                """
                INSERT INTO trials
                    (campaign_id, experiment_sha256, task_id, arm, trial_index, kind,
                     integrity_status, timed_out, visible_ok, hidden_ok, scope_status,
                     objective_pass, turns, seconds, tokens_json, cost_usd, cost_known,
                     actor_cost_usd, subagent_cost_usd, subagent_tokens_json,
                     observed_model, arm_model, flag, frozen_selection_json, allocation_sha256,
                     thinking, tree_sha256)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(campaign_id, experiment_sha256, task_id, arm, trial_index)
                DO UPDATE SET
                    kind=COALESCE(excluded.kind, trials.kind),
                    integrity_status=COALESCE(excluded.integrity_status, trials.integrity_status),
                    timed_out=COALESCE(excluded.timed_out, trials.timed_out),
                    visible_ok=COALESCE(excluded.visible_ok, trials.visible_ok),
                    hidden_ok=COALESCE(excluded.hidden_ok, trials.hidden_ok),
                    scope_status=COALESCE(excluded.scope_status, trials.scope_status),
                    objective_pass=COALESCE(excluded.objective_pass, trials.objective_pass),
                    turns=COALESCE(excluded.turns, trials.turns),
                    seconds=COALESCE(excluded.seconds, trials.seconds),
                    tokens_json=COALESCE(excluded.tokens_json, trials.tokens_json),
                    cost_usd=COALESCE(excluded.cost_usd, trials.cost_usd),
                    cost_known=COALESCE(excluded.cost_known, trials.cost_known),
                    actor_cost_usd=COALESCE(excluded.actor_cost_usd, trials.actor_cost_usd),
                    subagent_cost_usd=COALESCE(excluded.subagent_cost_usd, trials.subagent_cost_usd),
                    subagent_tokens_json=COALESCE(excluded.subagent_tokens_json, trials.subagent_tokens_json),
                    arm_model=COALESCE(excluded.arm_model, trials.arm_model),
                    flag=COALESCE(excluded.flag, trials.flag),
                    frozen_selection_json=COALESCE(excluded.frozen_selection_json, trials.frozen_selection_json),
                    allocation_sha256=COALESCE(excluded.allocation_sha256, trials.allocation_sha256),
                    observed_model=COALESCE(excluded.observed_model, trials.observed_model),
                    thinking=COALESCE(excluded.thinking, trials.thinking),
                    tree_sha256=COALESCE(excluded.tree_sha256, trials.tree_sha256)
                """,
                (
                    campaign_id,
                    experiment_sha256,
                    task_id,
                    arm,
                    int(trial_index),
                    kind,
                    integrity_status,
                    _as_int(timed_out),
                    _as_int(visible_ok),
                    _as_int(hidden_ok),
                    scope_status,
                    _as_int(objective_pass),
                    turns,
                    seconds,
                    tokens_json if tokens_json is not None else _as_json(tokens),
                    cost_usd,
                    _as_int(cost_known),
                    actor_cost_usd,
                    subagent_cost_usd,
                    subagent_tokens_json if subagent_tokens_json is not None else _as_json(subagent_tokens),
                    observed_model,
                    arm_model,
                    flag,
                    frozen_selection_json if frozen_selection_json is not None else _as_json(frozen_selection),
                    allocation_sha256,
                    thinking,
                    tree_sha256,
                ),
            )
            self._conn.execute("COMMIT")
        except BaseException:
            self._conn.execute("ROLLBACK")
            raise

    # -- judgments ---------------------------------------------------------
    def upsert_judgment(
        self,
        *,
        campaign_id: str,
        experiment_sha256: str,
        task_id: str,
        arm: str,
        trial_index: int,
        judge_config_sha256: str,
        blind_id: str | None = None,
        judge_type: str | None = None,
        judge_id: str | None = None,
        judge_observed: str | None = None,
        judge_thinking: str | None = None,
        ship: str | None = None,
        failure_class: str | None = None,
        vs_reference: str | None = None,
        test_weakening: bool | None = None,
        accepted: bool | None = None,
        veto_reasons: Any = None,
        veto_reasons_json: str | None = None,
        note: str | None = None,
        reviewed_at: str | None = None,
        judge_tokens: Any = None,
        judge_tokens_json: str | None = None,
        judge_cost_usd: float | None = None,
    ) -> None:
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            self._conn.execute(
                """
                INSERT INTO judgments
                    (campaign_id, experiment_sha256, task_id, arm, trial_index, blind_id,
                     judge_config_sha256, judge_type, judge_id, judge_observed, judge_thinking,
                     judge_tokens_json, judge_cost_usd,
                     ship, failure_class, vs_reference, test_weakening, accepted,
                     veto_reasons_json, note, reviewed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(campaign_id, experiment_sha256, task_id, arm, trial_index,
                            judge_config_sha256)
                DO UPDATE SET
                    blind_id=COALESCE(excluded.blind_id, judgments.blind_id),
                    judge_type=COALESCE(excluded.judge_type, judgments.judge_type),
                    judge_id=COALESCE(excluded.judge_id, judgments.judge_id),
                    judge_observed=COALESCE(excluded.judge_observed, judgments.judge_observed),
                    judge_thinking=COALESCE(excluded.judge_thinking, judgments.judge_thinking),
                    judge_tokens_json=COALESCE(excluded.judge_tokens_json, judgments.judge_tokens_json),
                    judge_cost_usd=COALESCE(excluded.judge_cost_usd, judgments.judge_cost_usd),
                    ship=COALESCE(excluded.ship, judgments.ship),
                    failure_class=COALESCE(excluded.failure_class, judgments.failure_class),
                    vs_reference=COALESCE(excluded.vs_reference, judgments.vs_reference),
                    test_weakening=COALESCE(excluded.test_weakening, judgments.test_weakening),
                    accepted=COALESCE(excluded.accepted, judgments.accepted),
                    veto_reasons_json=COALESCE(excluded.veto_reasons_json, judgments.veto_reasons_json),
                    note=COALESCE(excluded.note, judgments.note),
                    reviewed_at=COALESCE(excluded.reviewed_at, judgments.reviewed_at)
                """,
                (
                    campaign_id,
                    experiment_sha256,
                    task_id,
                    arm,
                    int(trial_index),
                    blind_id,
                    judge_config_sha256,
                    judge_type,
                    judge_id,
                    judge_observed,
                    judge_thinking,
                    judge_tokens_json if judge_tokens_json is not None else _as_json(judge_tokens),
                    judge_cost_usd,
                    ship,
                    failure_class,
                    vs_reference,
                    _as_int(test_weakening),
                    _as_int(accepted),
                    veto_reasons_json if veto_reasons_json is not None else _as_json(veto_reasons),
                    note,
                    reviewed_at,
                ),
            )
            self._conn.execute("COMMIT")
        except BaseException:
            self._conn.execute("ROLLBACK")
            raise

    def record_unblinded(self, records: Iterable[Mapping[str, Any]]) -> int:
        """Bulk, idempotent ingest of unlocked judgment records.

        Each record carries the trial identity (``campaign_id``,
        ``experiment_sha256``, ``task_id``, ``arm``, ``trial_index``) plus the
        judge-config key and verdict fields accepted by :meth:`upsert_judgment`.
        Returns the total judgment row count for the touched (campaign, experiment)
        pairs, so re-running an unblinding is observably duplicate-free.
        """
        records = list(records)
        seen: set[tuple[str, str]] = set()
        for record in records:
            self.upsert_judgment(**dict(record))
            seen.add((str(record["campaign_id"]), str(record["experiment_sha256"])))
        return sum(self._count_judgments(cid, sha) for cid, sha in seen)

    def _count_judgments(self, campaign_id: str, experiment_sha256: str) -> int:
        row = self._conn.execute(
            "SELECT COUNT(*) AS n FROM judgments WHERE campaign_id=? AND experiment_sha256=?",
            (campaign_id, experiment_sha256),
        ).fetchone()
        return int(row["n"])

    # -- queries -----------------------------------------------------------
    def query_rows(self, campaign_id: str | None = None) -> list[dict[str, Any]]:
        """One row per (trial, judge configuration), LEFT JOINed, deterministic order."""
        where = ""
        params: tuple[Any, ...] = ()
        if campaign_id is not None:
            where = "WHERE t.campaign_id = ?"
            params = (campaign_id,)
        sql = f"""
            SELECT {", ".join("t." + c for c in _TRIAL_COLUMNS)},
                   {", ".join("j." + c for c in _JUDGMENT_COLUMNS)}
            FROM trials t
            LEFT JOIN judgments j
              ON j.campaign_id = t.campaign_id
             AND j.experiment_sha256 = t.experiment_sha256
             AND j.task_id = t.task_id
             AND j.arm = t.arm
             AND j.trial_index = t.trial_index
            {where}
            ORDER BY t.task_id, t.arm, t.trial_index, j.judge_config_sha256
        """
        rows = self._conn.execute(sql, params).fetchall()
        return [self._decode_row(row) for row in rows]

    def query_summary(self, campaign_id: str | None = None) -> dict[str, Any]:
        """Trial totals and judgment totals, each aggregated in its own query.

        Trials are counted only from the ``trials`` table and judgments only from a
        grouped ``judgments`` query, so a trial reviewed by several judges is never
        counted — or charged — more than once.
        """
        campaigns = self._campaigns(campaign_id)
        where = "WHERE campaign_id = ?" if campaign_id is not None else ""
        params: tuple[Any, ...] = (campaign_id,) if campaign_id is not None else ()

        trials = self._conn.execute(
            f"SELECT kind, integrity_status, objective_pass, timed_out, cost_usd, "
            f"actor_cost_usd, subagent_cost_usd "
            f"FROM trials {where}",
            params,
        ).fetchall()
        trials_count = len(trials)
        objective_passes = sum(1 for row in trials if row["objective_pass"] == 1)
        total_cost_usd = _known_sum(row["cost_usd"] for row in trials)
        actor_cost_usd = _known_sum(row["actor_cost_usd"] for row in trials)
        subagent_cost_usd = _known_sum(row["subagent_cost_usd"] for row in trials)

        judgments = self._conn.execute(
            f"""
            SELECT COUNT(*) AS judgments_count,
                   COALESCE(SUM(CASE WHEN accepted = 1 THEN 1 ELSE 0 END), 0) AS accepted_count,
                   COALESCE(SUM(CASE WHEN ship = 'yes' THEN 1 ELSE 0 END), 0) AS ship_yes
            FROM judgments {where}
            """,
            params,
        ).fetchone()

        # Judge spend is the evaluation's own overhead: one row per (trial, judge
        # configuration) is one model run, so this sums what was actually spent.
        judge_cost_usd = _known_sum(
            row["judge_cost_usd"]
            for row in self._conn.execute(
                f"SELECT judge_cost_usd FROM judgments {where}", params
            ).fetchall()
        )

        rollup = self._conn.execute(
            f"""
            SELECT COUNT(j.judge_config_sha256) AS judges,
                   MAX(j.accepted) AS any_accepted,
                   MIN(j.accepted) AS all_accepted
            FROM trials t
            LEFT JOIN judgments j
              ON j.campaign_id = t.campaign_id
             AND j.experiment_sha256 = t.experiment_sha256
             AND j.task_id = t.task_id
             AND j.arm = t.arm
             AND j.trial_index = t.trial_index
            {"WHERE t.campaign_id = ?" if campaign_id is not None else ""}
            GROUP BY t.campaign_id, t.experiment_sha256, t.task_id, t.arm, t.trial_index
            """,
            params,
        ).fetchall()
        accepted = pending = rejected = 0
        for row in rollup:
            if not row["judges"] or row["all_accepted"] is None:
                pending += 1
            elif row["any_accepted"] == 0:
                rejected += 1
            else:
                accepted += 1

        return {
            "campaigns": campaigns,
            "trials": trials_count,
            "trials_count": trials_count,
            "coding_trials": sum(1 for row in trials if row["kind"] not in ("design", "review")),
            "manual_trials": sum(1 for row in trials if row["kind"] in ("design", "review")),
            "objective_pass": objective_passes,
            "objective_passes": objective_passes,
            "total_cost_usd": total_cost_usd,
            "actor_cost_usd": actor_cost_usd,
            "subagent_cost_usd": subagent_cost_usd,
            "judge_cost_usd": judge_cost_usd,
            "all_in_cost_usd": (
                round(total_cost_usd + judge_cost_usd, 6)
                if total_cost_usd is not None and judge_cost_usd is not None
                else None
            ),
            # One unknown component makes the run's spend unknown, never free.
            "cost_known": all(
                value is not None
                for value in (total_cost_usd, actor_cost_usd, subagent_cost_usd, judge_cost_usd)
            ),
            "judge_cost_known": judge_cost_usd is not None,
            "integrity_failures": sorted(
                {row["integrity_status"] for row in trials
                 if row["integrity_status"] not in (None, "ok")}
            ),
            "timeouts": sum(1 for row in trials if row["timed_out"] == 1),
            "judgments_count": int(judgments["judgments_count"]),
            "accepted_count": int(judgments["accepted_count"]),
            "ship_yes": int(judgments["ship_yes"]),
            "accepted": accepted,
            "pending": pending,
            "rejected": rejected,
        }

    def _campaigns(self, campaign_id: str | None) -> list[dict[str, Any]]:
        if campaign_id is None:
            rows = self._conn.execute(
                "SELECT * FROM campaigns ORDER BY campaign_id"
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM campaigns WHERE campaign_id=?", (campaign_id,)
            ).fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def _decode_row(row: sqlite3.Row) -> dict[str, Any]:
        out = dict(row)
        for key in ("timed_out", "visible_ok", "hidden_ok", "objective_pass",
                    "cost_known", "test_weakening", "accepted"):
            out[key] = _from_int(out.get(key))
        for key in ("tokens_json", "veto_reasons_json", "subagent_tokens_json",
                    "judge_tokens_json", "frozen_selection_json"):
            raw = out.get(key)
            if raw is not None:
                try:
                    out[key[:-5]] = json.loads(raw)
                except (TypeError, ValueError):
                    out[key[:-5]] = raw
        return out

    # -- export ------------------------------------------------------------
    def export_csv(self, csv_path: Path) -> Path:
        """Atomically write the joined ledger view to ``csv_path``."""
        csv_path = Path(csv_path)
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        rows = self.query_rows()
        tmp = csv_path.with_name(csv_path.name + ".tmp")
        with open(tmp, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(_JOIN_COLUMNS), extrasaction="ignore")
            writer.writeheader()
            for row in rows:
                writer.writerow({name: _csv_cell(row.get(name)) for name in _JOIN_COLUMNS})
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, csv_path)
        return csv_path


def _csv_cell(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        return json.dumps(value, sort_keys=True, separators=(",", ":"))
    return value


__all__ = ["CalibrationLedger", "DEFAULT_LEDGER_PATH", "default_ledger_path"]
