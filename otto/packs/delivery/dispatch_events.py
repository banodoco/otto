"""The ``delivery`` pack's dispatch event codec (home: :mod:`otto.core.dispatch_events`).

P3-F1i lifted the closed dispatch payload forms and their normalization into
``core``: the ``[dispatch]`` manifest reader (``otto.config``, workspace) builds
its board forms from the same vocabulary the pack reads at runtime, and §2
forbids the workspace module importing a pack, so the codec has one home beneath
both callers.  This module keeps the pack's own path importable — the tests, the
flat ``otto.dispatch_events`` alias and the ``dev/`` workspace, which also runs
under the pinned released Otto where the flat module is native.
"""
from ...core.dispatch_events import (  # noqa: F401
    CONDITION_FIELDS,
    EVENT_KINDS,
    SCOPE_KINDS,
    EventForm,
    FormError,
    Forms,
    actor,
    boolean,
    cause,
    digest,
    enum,
    fail,
    instant,
    logical_ref,
    native_ref,
    notes,
    nullable,
    obj,
    parse_payload,
    plain,
    positive,
    proof_repository,
    refs,
    release_repository,
    repository,
    role,
    scope_ref,
    sequence,
    sha,
    table,
    task_ref,
    text,
    token,
    validate_condition_stamp,
    validate_payload,
    version,
)
from ...core.dispatch_vocabulary import (  # noqa: F401
    canonical_scope,
    canonical_task,
    frozen,
    utc,
)
import json  # noqa: F401
import re  # noqa: F401
from collections.abc import Mapping  # noqa: F401
from dataclasses import dataclass  # noqa: F401
