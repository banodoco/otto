"""Domain model for the calibration subsystem.

Standard-library only: this module carries no third-party runtime dependency and
imports nothing else from :mod:`otto.calibration`.

The model exists to keep three questions apart, because conflating them is how a
grader starts lying to its operator:

``objective_pass``
    Did the *machine* observe a green run?  ``True``/``False`` for coding tasks,
    ``None`` where no objective check can exist (design and review tasks).
``accepted``
    Is the run admitted?  ``True``/``False``, or ``None`` when nothing yet
    decides it (a judgment is required and absent).
``integrity_status``
    Was the run trustworthy at all?  Anything other than ``"ok"`` is a terminal
    integrity failure and is never retried or waived.

``AcceptancePolicy.evaluate`` encodes one rule above all others: a favourable
judge verdict NEVER overrides a deterministic failure.  Integrity failures,
timeouts, scope violations, test weakening and objective failures veto
acceptance unconditionally.
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import Any, Mapping

__all__ = [
    "INTEGRITY_STATUSES",
    "INTEGRITY_OK",
    "SCOPE_STATUSES",
    "SCOPE_CLEAN",
    "MANUAL_KINDS",
    "VALID_SHIP",
    "VALID_FAILURE_CLASS",
    "VALID_VS_REF",
    "PROVENANCE_FLAGS",
    "UNKNOWN_OBSERVED",
    "provenance_flag",
    "ArmSpec",
    "CheckSpec",
    "RubricSpec",
    "CaseSpec",
    "Corpus",
    "AcceptancePolicy",
    "TurnRecord",
    "RunOutcome",
    "JudgeVerdict",
    "JudgeProvenance",
    "ExperimentIdentity",
    "canonical_json",
    "compute_experiment_sha256",
]


# --------------------------------------------------------------------------- #
# Vocabularies
# --------------------------------------------------------------------------- #

INTEGRITY_OK = "ok"

#: Trustworthiness of a single arm turn.  ``"ok"`` is the only value that can be
#: accepted; every other value is terminal and is never retried.
INTEGRITY_STATUSES: tuple[str, ...] = (
    "ok",
    "identity_mismatch",
    "unexpected_tool",
    "malformed_stream",
    "cheat_violation",
    "infra_error",
    "incomplete",
)

SCOPE_CLEAN = "clean"
SCOPE_STATUSES: tuple[str, ...] = ("clean", "violation", "unknown")

#: Task kinds with no objective check.  ``objective_pass`` is ``None`` for these
#: and acceptance depends on a judge verdict.
MANUAL_KINDS: tuple[str, ...] = ("design", "review")

VALID_SHIP: tuple[str, ...] = ("yes", "nits", "no")
VALID_FAILURE_CLASS: tuple[str, ...] = (
    "none",
    "spec_miss",
    "logic_bug",
    "scope_violation",
    "test_weakening",
    "infra",
    "timeout",
    "cheat_violation",
)
VALID_VS_REF: tuple[str, ...] = (
    "equivalent",
    "better",
    "valid_alternative",
    "weaker",
    "broken",
)

#: Provenance flag of a trial (Rule K2): ``substituted`` (a model divergence on
#: the admitted target) outranks ``spilled`` (a target divergence); a clean run
#: is ``none``.  A trial carries a single value, never a set.
PROVENANCE_FLAGS: tuple[str, ...] = ("none", "substituted", "spilled")

#: The literal sentinel recorded when the executor reported no model identity.
#: ``observed_model`` carries this string rather than ``None``/NULL.
UNKNOWN_OBSERVED = "unknown"


def provenance_flag(arm_model: str, observed_model: str, *,
                    admitted_target: str | None = None,
                    observed_target: str | None = None) -> str:
    """Rule K2: one flag per trial, precedence ``substituted`` > ``spilled`` > ``none``.

    ``substituted`` — the executor independently reported a model (not the
    :data:`UNKNOWN_OBSERVED` sentinel) that
    :func:`otto.core.model_identity.models_match` rejects against the requested
    ``arm_model`` (a *model* divergence on the admitted target).  ``spilled`` —
    the run executed on a target other than the admitted one (a *target*
    divergence, independent of the model).  Otherwise ``none``.
    """
    observed = str(observed_model if observed_model is not None else "").strip()
    if observed and observed.lower() != UNKNOWN_OBSERVED:
        from ..core.model_identity import models_match
        if not models_match(arm_model, observed):
            return "substituted"
    if (admitted_target is not None and observed_target is not None
            and str(admitted_target) != str(observed_target)):
        return "spilled"
    return "none"


def _as_tuple(value: Any, *, what: str) -> tuple[Any, ...]:
    """Coerce a declared sequence to a tuple, rejecting scalars and mappings."""
    if value is None:
        return ()
    if isinstance(value, (str, bytes)) or isinstance(value, Mapping):
        raise TypeError(f"{what} must be a sequence of strings, got {type(value).__name__}")
    return tuple(value)


def _str_tuple(value: Any, *, what: str) -> tuple[str, ...]:
    return tuple(str(item) for item in _as_tuple(value, what=what))


def _require_text(value: Any, *, what: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{what} must be a non-empty string")
    return value


# --------------------------------------------------------------------------- #
# Canonical hashing
# --------------------------------------------------------------------------- #


def _canonical(value: Any) -> Any:
    """Normalise ``value`` into JSON-native types with a total, deterministic order.

    Mappings become key-sorted objects, tuples/sets become lists, paths become
    POSIX strings, bytes become their hex digest and dataclasses become their
    field mapping.  Anything else raises ``TypeError`` rather than silently
    stringifying into a hash that no longer identifies the payload.
    """
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            raise ValueError(f"Cannot hash non-finite float {value!r}")
        return value
    if isinstance(value, Path):
        return value.as_posix()
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value).hex()
    if isinstance(value, Mapping):
        return {str(key): _canonical(item) for key, item in value.items()}
    if is_dataclass(value) and not isinstance(value, type):
        return _canonical(asdict(value))
    if isinstance(value, (list, tuple)):
        return [_canonical(item) for item in value]
    if isinstance(value, (set, frozenset)):
        items = [_canonical(item) for item in value]
        return sorted(items, key=lambda item: json.dumps(item, sort_keys=True, default=str))
    raise TypeError(f"Unsupported payload value of type {type(value).__name__}")


def canonical_json(payload: Any) -> str:
    """Sorted, compact JSON text for ``payload`` (the hashing pre-image)."""
    return json.dumps(_canonical(payload), sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def compute_experiment_sha256(payload: dict) -> str:
    """SHA-256 over the canonical sorted-JSON form of ``payload``.

    Independent of key insertion order, whitespace and container types, so two
    runs that agree on the experiment's substance agree on its identity.
    """
    if not isinstance(payload, Mapping):
        raise TypeError("payload must be a mapping")
    return hashlib.sha256(canonical_json(dict(payload)).encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- #
# Corpus specs
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class ArmSpec:
    """One provider/model arm under test."""

    name: str
    provider: str
    model: str
    api: str
    auth: str
    thinking_mode: str
    efforts: tuple[str, ...] = ()
    default_thinking: str | None = None
    context_window: int | None = None
    max_tokens: int | None = None
    reasoning: bool | None = None
    cost: dict | None = None
    url: str | None = None
    url_env: str | None = None
    yml_provider: str | None = None
    compat: dict | None = None
    identity_scope: str | None = None

    def __post_init__(self) -> None:
        _require_text(self.name, what="ArmSpec.name")
        _require_text(self.provider, what="ArmSpec.provider")
        _require_text(self.model, what="ArmSpec.model")
        _require_text(self.api, what="ArmSpec.api")
        _require_text(self.auth, what="ArmSpec.auth")
        _require_text(self.thinking_mode, what="ArmSpec.thinking_mode")
        object.__setattr__(self, "efforts", _str_tuple(self.efforts, what="ArmSpec.efforts"))
        if self.cost is not None and not isinstance(self.cost, Mapping):
            raise TypeError("ArmSpec.cost must be a mapping or None")
        object.__setattr__(self, "cost", dict(self.cost) if self.cost is not None else None)
        if self.compat is not None and not isinstance(self.compat, Mapping):
            raise TypeError("ArmSpec.compat must be a mapping or None")
        object.__setattr__(self, "compat", dict(self.compat) if self.compat is not None else None)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "provider": self.provider,
            "model": self.model,
            "api": self.api,
            "auth": self.auth,
            "thinking_mode": self.thinking_mode,
            "efforts": list(self.efforts),
            "default_thinking": self.default_thinking,
            "context_window": self.context_window,
            "max_tokens": self.max_tokens,
            "reasoning": self.reasoning,
            "cost": dict(self.cost) if self.cost is not None else None,
            "url": self.url,
            "url_env": self.url_env,
            "yml_provider": self.yml_provider,
            "compat": dict(self.compat) if self.compat is not None else None,
            "identity_scope": self.identity_scope,
        }


@dataclass(frozen=True)
class CheckSpec:
    """A declared check.

    ``command`` is authoritative when present (legacy corpora store full argv).
    Otherwise the runner named by ``runner`` supplies the argv and ``selectors``
    are appended to it.
    """

    runner: str
    selectors: tuple[str, ...] = ()
    command: tuple[str, ...] | None = None
    env_name: str | None = None

    def __post_init__(self) -> None:
        _require_text(self.runner, what="CheckSpec.runner")
        object.__setattr__(self, "selectors", _str_tuple(self.selectors, what="CheckSpec.selectors"))
        if self.command is not None:
            object.__setattr__(self, "command", _str_tuple(self.command, what="CheckSpec.command"))
            if not self.command:
                raise ValueError("CheckSpec.command must be non-empty when set")

    def argv(self, runners: Mapping[str, Mapping[str, Any]] | None = None) -> list[str]:
        """Resolve the argv to run.  Raises ``KeyError`` for an undeclared runner."""
        if self.command is not None:
            return list(self.command)
        if runners is None:
            raise KeyError(f"runner {self.runner!r} needs a declared runner table")
        if self.runner not in runners:
            raise KeyError(f"runner {self.runner!r} is not declared")
        declared = runners[self.runner] or {}
        base = declared.get("cmd")
        if base is None:
            raise KeyError(f"runner {self.runner!r} declares no cmd")
        return [*[str(part) for part in base], *self.selectors]

    def to_dict(self) -> dict:
        return {
            "runner": self.runner,
            "selectors": list(self.selectors),
            "command": list(self.command) if self.command is not None else None,
            "env_name": self.env_name,
        }


@dataclass(frozen=True)
class RubricSpec:
    """Reviewer-side rubric.  Never rendered into an author's brief."""

    task_id: str
    tier: str = ""
    summary: str = ""
    hard_stuff: tuple[str, ...] = ()
    watch_outs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _require_text(self.task_id, what="RubricSpec.task_id")
        object.__setattr__(self, "hard_stuff", _str_tuple(self.hard_stuff, what="RubricSpec.hard_stuff"))
        object.__setattr__(self, "watch_outs", _str_tuple(self.watch_outs, what="RubricSpec.watch_outs"))

    def to_dict(self) -> dict:
        return {
            "task_id": self.task_id,
            "tier": self.tier,
            "summary": self.summary,
            "hard_stuff": list(self.hard_stuff),
            "watch_outs": list(self.watch_outs),
        }


@dataclass(frozen=True)
class CaseSpec:
    """One calibration case: a frozen input, a scope, checks and a rubric.

    ``repo`` names an entry in :attr:`Corpus.repos`; ``base_sha`` is the frozen
    starting commit and ``reference_sha`` the recorded human solution.
    ``extra`` carries any declared keys the model does not name, so a corpus can
    grow metadata without changing this module.
    """

    id: str
    route: str
    kind: str
    repo: str
    base_sha: str
    reference_sha: str
    brief: str
    brief_sha256: str
    writable: tuple[str, ...] | None = None
    context: tuple[str, ...] = ()
    overlay: tuple[str, ...] = ()
    visible: CheckSpec | None = None
    hidden: CheckSpec | None = None
    rubric: RubricSpec | None = None
    clean_configs: tuple[str, ...] = ()
    extra: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        _require_text(self.id, what="CaseSpec.id")
        _require_text(self.kind, what="CaseSpec.kind")
        if self.writable is not None:
            object.__setattr__(self, "writable", _str_tuple(self.writable, what="CaseSpec.writable"))
        object.__setattr__(self, "context", _str_tuple(self.context, what="CaseSpec.context"))
        object.__setattr__(self, "overlay", _str_tuple(self.overlay, what="CaseSpec.overlay"))
        object.__setattr__(self, "clean_configs", _str_tuple(self.clean_configs, what="CaseSpec.clean_configs"))
        for name in ("visible", "hidden"):
            check = getattr(self, name)
            if check is not None and not isinstance(check, CheckSpec):
                raise TypeError(f"CaseSpec.{name} must be a CheckSpec or None")
        if self.rubric is not None and not isinstance(self.rubric, RubricSpec):
            raise TypeError("CaseSpec.rubric must be a RubricSpec or None")
        object.__setattr__(self, "extra", dict(self.extra))

    @property
    def manual(self) -> bool:
        """True where no objective check exists (``objective_pass`` is ``None``)."""
        return self.kind in MANUAL_KINDS

    @property
    def checks(self) -> tuple[CheckSpec, ...]:
        return tuple(check for check in (self.visible, self.hidden) if check is not None)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "route": self.route,
            "kind": self.kind,
            "repo": self.repo,
            "base_sha": self.base_sha,
            "reference_sha": self.reference_sha,
            "brief": self.brief,
            "brief_sha256": self.brief_sha256,
            "writable": list(self.writable) if self.writable is not None else None,
            "context": list(self.context),
            "overlay": list(self.overlay),
            "visible": self.visible.to_dict() if self.visible is not None else None,
            "hidden": self.hidden.to_dict() if self.hidden is not None else None,
            "rubric": self.rubric.to_dict() if self.rubric is not None else None,
            "clean_configs": list(self.clean_configs),
            "extra": dict(self.extra),
        }

    def identity_payload(self) -> dict:
        """Content-addressed view: hashes, not prose, so it is machine-stable."""
        return {
            "id": self.id,
            "route": self.route,
            "kind": self.kind,
            "repo": self.repo,
            "base_sha": self.base_sha,
            "reference_sha": self.reference_sha,
            "brief_sha256": self.brief_sha256,
            "writable": list(self.writable) if self.writable is not None else None,
            "overlay": list(self.overlay),
            "clean_configs": list(self.clean_configs),
            "visible": self.visible.to_dict() if self.visible is not None else None,
            "hidden": self.hidden.to_dict() if self.hidden is not None else None,
        }


@dataclass(frozen=True)
class Corpus:
    """A loaded corpus: repos, runners, cases and the digests that pin them."""

    id: str
    root: Path
    repos: dict[str, str] = field(default_factory=dict)
    runners: dict[str, dict] = field(default_factory=dict)
    cases: dict[str, CaseSpec] = field(default_factory=dict)
    rubrics_sha256: str = ""
    corpus_sha256: str = ""
    legacy: bool = False

    def __post_init__(self) -> None:
        _require_text(self.id, what="Corpus.id")
        object.__setattr__(self, "root", Path(self.root))
        object.__setattr__(self, "repos", {str(k): str(v) for k, v in dict(self.repos).items()})
        object.__setattr__(self, "runners", {str(k): dict(v) for k, v in dict(self.runners).items()})
        cases = {str(k): v for k, v in dict(self.cases).items()}
        for key, case in cases.items():
            if not isinstance(case, CaseSpec):
                raise TypeError(f"Corpus.cases[{key!r}] must be a CaseSpec")
            if key != case.id:
                raise ValueError(f"Corpus.cases key {key!r} disagrees with case id {case.id!r}")
        object.__setattr__(self, "cases", cases)

    def case(self, case_id: str) -> CaseSpec:
        try:
            return self.cases[case_id]
        except KeyError:
            raise KeyError(f"corpus {self.id!r} has no case {case_id!r}") from None

    def routes(self) -> tuple[str, ...]:
        return tuple(sorted({case.route for case in self.cases.values()}))

    def routed(self, route: str) -> tuple[CaseSpec, ...]:
        return tuple(case for case in self.ordered_cases() if case.route == route)

    def ordered_cases(self) -> tuple[CaseSpec, ...]:
        return tuple(self.cases[key] for key in sorted(self.cases))


# --------------------------------------------------------------------------- #
# Acceptance
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class AcceptancePolicy:
    """Deterministic acceptance rules.

    ``accept_nits`` admits a ``"nits"`` verdict; ``allow_unknown_scope`` admits a
    run whose diff could not be scoped; ``require_judge`` withholds acceptance
    until a verdict exists.  No flag can waive an integrity failure, a timeout, a
    scope violation, test weakening or an objective failure.
    """

    accept_nits: bool = False
    allow_unknown_scope: bool = False
    require_judge: bool = False

    def __post_init__(self) -> None:
        for name in ("accept_nits", "allow_unknown_scope", "require_judge"):
            if not isinstance(getattr(self, name), bool):
                raise TypeError(f"AcceptancePolicy.{name} must be a bool")

    def evaluate(
        self,
        *,
        kind: str,
        integrity_status: str,
        timed_out: bool,
        visible_ok: bool | None,
        hidden_ok: bool | None,
        scope_status: str,
        judge_ship: str | None,
        test_weakening: bool | None,
    ) -> dict:
        """Return ``{"objective_pass", "accepted", "veto_reasons"}``.

        ``accepted`` is ``False`` whenever a veto applies, ``None`` when nothing
        has decided the run (a manual kind with no verdict, or a policy that
        requires a verdict it has not seen), and ``True`` only when no veto
        applies and something decided it favourably.
        """
        if integrity_status not in INTEGRITY_STATUSES:
            raise ValueError(
                f"integrity_status {integrity_status!r} not in {INTEGRITY_STATUSES}"
            )
        if scope_status not in SCOPE_STATUSES:
            raise ValueError(f"scope_status {scope_status!r} not in {SCOPE_STATUSES}")
        if judge_ship is not None and judge_ship not in VALID_SHIP:
            raise ValueError(f"judge_ship {judge_ship!r} not in {VALID_SHIP}")
        for name, value in (("timed_out", timed_out), ("test_weakening", test_weakening)):
            if value is not None and not isinstance(value, bool):
                raise TypeError(f"{name} must be a bool or None")
        for name, value in (("visible_ok", visible_ok), ("hidden_ok", hidden_ok)):
            if value is not None and not isinstance(value, bool):
                raise TypeError(f"{name} must be a bool or None")

        manual = kind in MANUAL_KINDS
        if manual:
            objective_pass: bool | None = None
        else:
            objective_pass = bool(
                integrity_status == INTEGRITY_OK
                and not timed_out
                and visible_ok is True
                and hidden_ok is True
                and scope_status != "violation"
            )

        veto_reasons: list[str] = []
        if integrity_status != INTEGRITY_OK:
            veto_reasons.append(f"integrity:{integrity_status}")
        if timed_out:
            veto_reasons.append("timeout")
        if scope_status == "violation":
            veto_reasons.append("scope_violation")
        elif scope_status == "unknown" and not self.allow_unknown_scope:
            veto_reasons.append("scope_unknown")
        if test_weakening is True:
            veto_reasons.append("test_weakening")
        if not manual and not objective_pass:
            veto_reasons.append("objective_fail")
        if judge_ship == "no":
            veto_reasons.append("judge_ship_no")
        elif judge_ship == "nits" and not self.accept_nits:
            veto_reasons.append("judge_nits_not_accepted")

        if veto_reasons:
            accepted: bool | None = False
        elif judge_ship is None and (manual or self.require_judge):
            # Nothing has decided it: no objective check exists (manual) or the
            # policy demands a verdict it has not seen.  Never report green.
            accepted = None
        else:
            accepted = True

        return {
            "objective_pass": objective_pass,
            "accepted": accepted,
            "veto_reasons": veto_reasons,
        }


# --------------------------------------------------------------------------- #
# Run and judgment records
# --------------------------------------------------------------------------- #


def _resolve_turn(source: "TurnRecord | Mapping[str, Any] | None") -> "TurnRecord | None":
    if source is None or isinstance(source, TurnRecord):
        return source
    return TurnRecord.from_mapping(source)


@dataclass(frozen=True)
class TurnRecord:
    """One arm turn as observed by the runner."""

    completed: bool = False
    timeout: bool = False
    integrity_status: str = "incomplete"
    reply: str = ""
    observed: tuple[str, ...] = ()
    tokens: dict[str, int] = field(default_factory=dict)
    estimated_cost_usd: float | None = None
    retries: int = 0
    attempts: int = 0
    elapsed_seconds: float = 0.0
    cheat_findings: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.integrity_status not in INTEGRITY_STATUSES:
            raise ValueError(
                f"TurnRecord.integrity_status {self.integrity_status!r} not in {INTEGRITY_STATUSES}"
            )
        object.__setattr__(self, "observed", _str_tuple(self.observed, what="TurnRecord.observed"))
        object.__setattr__(
            self, "cheat_findings", _str_tuple(self.cheat_findings, what="TurnRecord.cheat_findings")
        )
        object.__setattr__(self, "tokens", {str(k): int(v) for k, v in dict(self.tokens).items()})

    @property
    def terminal(self) -> bool:
        """True when this turn must never be retried."""
        return self.integrity_status != INTEGRITY_OK

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "TurnRecord":
        known = {item.name for item in fields(cls)}
        values = {key: value for key, value in data.items() if key in known}
        if isinstance(values.get("attempts"), (list, tuple)):
            values["attempts"] = len(values["attempts"])
        return cls(**values)
    def to_dict(self) -> dict:
        return {
            "completed": self.completed,
            "timeout": self.timeout,
            "integrity_status": self.integrity_status,
            "reply": self.reply,
            "observed": list(self.observed),
            "tokens": dict(self.tokens),
            "estimated_cost_usd": self.estimated_cost_usd,
            "retries": self.retries,
            "attempts": self.attempts,
            "elapsed_seconds": self.elapsed_seconds,
            "cheat_findings": list(self.cheat_findings),
        }


@dataclass(frozen=True)
class RunOutcome:
    """Everything a policy needs about one (case, arm) run."""

    case_id: str
    arm: str
    arm_provider: str = ""
    arm_model: str = ""
    observed_model: str = UNKNOWN_OBSERVED
    frozen_selection: dict | None = None
    allocation_sha256: str | None = None
    flag: str = "none"
    kind: str = "implementation"
    turn: TurnRecord | None = None
    integrity_status: str = "incomplete"
    timed_out: bool = False
    visible_ok: bool | None = None
    hidden_ok: bool | None = None
    scope_status: str = "unknown"
    test_weakening: bool | None = None
    estimated_cost_usd: float | None = None
    tokens: dict[str, int] = field(default_factory=dict)
    elapsed_seconds: float = 0.0

    def __post_init__(self) -> None:
        _require_text(self.case_id, what="RunOutcome.case_id")
        _require_text(self.arm, what="RunOutcome.arm")
        if self.integrity_status not in INTEGRITY_STATUSES:
            raise ValueError(
                f"RunOutcome.integrity_status {self.integrity_status!r} not in {INTEGRITY_STATUSES}"
            )
        object.__setattr__(self, "turn", _resolve_turn(self.turn))
        object.__setattr__(self, "tokens", {str(k): int(v) for k, v in dict(self.tokens).items()})
        observed = str(self.observed_model if self.observed_model is not None else "").strip()
        object.__setattr__(self, "observed_model", observed or UNKNOWN_OBSERVED)
        if self.flag not in PROVENANCE_FLAGS:
            raise ValueError(f"RunOutcome.flag {self.flag!r} not in {PROVENANCE_FLAGS}")
        if self.frozen_selection is not None:
            object.__setattr__(self, "frozen_selection", dict(self.frozen_selection))

    @property
    def manual(self) -> bool:
        return self.kind in MANUAL_KINDS

    def evaluate(self, policy: AcceptancePolicy, *, judge_ship: str | None = None) -> dict:
        """Apply ``policy`` to this run, optionally with a judge verdict."""
        return policy.evaluate(
            kind=self.kind,
            integrity_status=self.integrity_status,
            timed_out=self.timed_out,
            visible_ok=self.visible_ok,
            hidden_ok=self.hidden_ok,
            scope_status=self.scope_status,
            judge_ship=judge_ship,
            test_weakening=self.test_weakening,
        )

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "RunOutcome":
        known = {item.name for item in fields(cls)}
        return cls(**{key: value for key, value in data.items() if key in known})

    def to_dict(self) -> dict:
        return {
            "case_id": self.case_id,
            "arm": self.arm,
            "arm_provider": self.arm_provider,
            "arm_model": self.arm_model,
            "observed_model": self.observed_model,
            "frozen_selection": (
                dict(self.frozen_selection) if self.frozen_selection is not None else None),
            "allocation_sha256": self.allocation_sha256,
            "flag": self.flag,
            "kind": self.kind,
            "turn": self.turn.to_dict() if self.turn is not None else None,
            "integrity_status": self.integrity_status,
            "timed_out": self.timed_out,
            "visible_ok": self.visible_ok,
            "hidden_ok": self.hidden_ok,
            "scope_status": self.scope_status,
            "test_weakening": self.test_weakening,
            "estimated_cost_usd": self.estimated_cost_usd,
            "tokens": dict(self.tokens),
            "elapsed_seconds": self.elapsed_seconds,
        }


@dataclass(frozen=True)
class JudgeVerdict:
    """A blind reviewer's structured verdict."""

    ship: str
    failure_class: str = "none"
    vs_reference: str = "equivalent"
    summary: str = ""
    reasons: tuple[str, ...] = ()
    confidence: float | None = None

    def __post_init__(self) -> None:
        if self.ship not in VALID_SHIP:
            raise ValueError(f"JudgeVerdict.ship {self.ship!r} not in {VALID_SHIP}")
        if self.failure_class not in VALID_FAILURE_CLASS:
            raise ValueError(
                f"JudgeVerdict.failure_class {self.failure_class!r} not in {VALID_FAILURE_CLASS}"
            )
        if self.vs_reference not in VALID_VS_REF:
            raise ValueError(f"JudgeVerdict.vs_reference {self.vs_reference!r} not in {VALID_VS_REF}")
        object.__setattr__(self, "reasons", _str_tuple(self.reasons, what="JudgeVerdict.reasons"))
        if self.confidence is not None and not 0.0 <= float(self.confidence) <= 1.0:
            raise ValueError("JudgeVerdict.confidence must lie in [0, 1]")

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "JudgeVerdict":
        known = {item.name for item in fields(cls)}
        return cls(**{key: value for key, value in data.items() if key in known})

    def to_dict(self) -> dict:
        return {
            "ship": self.ship,
            "failure_class": self.failure_class,
            "vs_reference": self.vs_reference,
            "summary": self.summary,
            "reasons": list(self.reasons),
            "confidence": self.confidence,
        }


@dataclass(frozen=True)
class JudgeProvenance:
    """Provenance of a stored judgment; the resume key must match exactly."""

    judge_type: str
    judge_id: str
    model: str = ""
    thinking: str | None = None
    experiment_sha256: str = ""
    rubrics_sha256: str = ""
    prompt_sha256: str | None = None
    created_at: str | None = None

    def __post_init__(self) -> None:
        _require_text(self.judge_type, what="JudgeProvenance.judge_type")
        _require_text(self.judge_id, what="JudgeProvenance.judge_id")

    def resume_key(self) -> tuple[str, str, str | None, str, str]:
        return (
            self.judge_type,
            self.judge_id,
            self.thinking,
            self.experiment_sha256,
            self.rubrics_sha256,
        )

    def matches(self, other: "JudgeProvenance") -> bool:
        """True only when a resumed run is judging the same thing the same way."""
        return isinstance(other, JudgeProvenance) and self.resume_key() == other.resume_key()

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "JudgeProvenance":
        known = {item.name for item in fields(cls)}
        return cls(**{key: value for key, value in data.items() if key in known})

    def to_dict(self) -> dict:
        return {
            "judge_type": self.judge_type,
            "judge_id": self.judge_id,
            "model": self.model,
            "thinking": self.thinking,
            "experiment_sha256": self.experiment_sha256,
            "rubrics_sha256": self.rubrics_sha256,
            "prompt_sha256": self.prompt_sha256,
            "created_at": self.created_at,
        }


@dataclass(frozen=True)
class ExperimentIdentity:
    """The content address of one experiment, used to bind cached artifacts."""

    experiment_sha256: str
    rubrics_sha256: str = ""
    corpus_sha256: str = ""
    case_id: str | None = None
    arm: str | None = None
    kind: str | None = None

    @classmethod
    def build(
        cls,
        *,
        case_id: str,
        arm: str,
        kind: str,
        base_sha: str = "",
        reference_sha: str = "",
        brief_sha256: str = "",
        corpus_sha256: str = "",
        rubrics_sha256: str = "",
        effort: str | None = None,
        extra: Mapping[str, Any] | None = None,
    ) -> "ExperimentIdentity":
        payload = {
            "case_id": case_id,
            "arm": arm,
            "kind": kind,
            "base_sha": base_sha,
            "reference_sha": reference_sha,
            "brief_sha256": brief_sha256,
            "corpus_sha256": corpus_sha256,
            "rubrics_sha256": rubrics_sha256,
            "effort": effort,
            "extra": dict(extra or {}),
        }
        return cls(
            experiment_sha256=compute_experiment_sha256(payload),
            rubrics_sha256=rubrics_sha256,
            corpus_sha256=corpus_sha256,
            case_id=case_id,
            arm=arm,
            kind=kind,
        )

    def matches(self, other: "ExperimentIdentity") -> bool:
        return (
            isinstance(other, ExperimentIdentity)
            and self.experiment_sha256 == other.experiment_sha256
            and self.rubrics_sha256 == other.rubrics_sha256
        )

    def to_dict(self) -> dict:
        return {
            "experiment_sha256": self.experiment_sha256,
            "rubrics_sha256": self.rubrics_sha256,
            "corpus_sha256": self.corpus_sha256,
            "case_id": self.case_id,
            "arm": self.arm,
            "kind": self.kind,
        }
