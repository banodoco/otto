"""Backward-compatible alias for :mod:`otto.packs.guidance.workstreams` (P3-4b).

P3-4 co-located the first-party packs under ``otto/packs/**``; this module
keeps the pre-move flat path ``otto.workstreams`` importable for the ``dev/`` workspace,
which must also run under the pinned released Otto (where the flat module is
native). It re-exports and defines nothing of its own.
"""
from otto.packs.guidance.workstreams import (  # noqa: F401
    AgentDocument,
    ET,
    GuidanceUse,
    Path,
    SearchResult,
    SkillConfig,
    Workstream,
    annotations,
    asdict,
    dataclass,
    discover_documents,
    guidance_uses,
    json,
    package_resource_root,
    quote,
    re,
    render_guidance,
    render_role_document,
    render_workstreams,
    replace,
    role_bindings,
    role_sections,
    search_workstreams,
    section,
    select_workstreams,
    selected_setting_inventory,
    selected_settings,
)
