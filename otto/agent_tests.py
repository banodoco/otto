"""Backward-compatible alias for :mod:`otto.packs.guidance.agent_tests` (P3-4b).

P3-4 co-located the first-party packs under ``otto/packs/**``; this module
keeps the pre-move flat path ``otto.agent_tests`` importable for the ``dev/`` workspace,
which must also run under the pinned released Otto (where the flat module is
native). It re-exports and defines nothing of its own.
"""
from otto.packs.guidance.agent_tests import (  # noqa: F401
    ACTORS,
    ACTOR_PREAMBLE,
    ACTOR_REPORT,
    CASES_DIR,
    Case,
    EmptyActorReport,
    FIELDS,
    HOSTS,
    HOST_LINES,
    JUDGE,
    Path,
    REQUIRED,
    RUNS_DIR,
    RUN_SECTIONS,
    SECTIONS,
    WITHHELD,
    actor_prompt,
    add_arguments,
    annotations,
    coverage,
    dataclass,
    field,
    handovers,
    judge_prompt,
    load_cases,
    make_checkout,
    parse_case,
    pick_handover,
    re,
    run,
    status,
    subprocess,
    sys,
    validate,
)
