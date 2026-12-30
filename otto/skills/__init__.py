"""Backward-compatible alias for :mod:`otto.core.skill_config` (P3-R1.2).

The ``[skills]`` declaration schema is a contract between the ``workspace``
reader (``otto/config.py``) and the ``guidance`` pack, so its one home is
``core``; this module re-exports it so existing importers are unchanged.
"""
from otto.core.skill_config import (  # noqa: F401
    SkillConfig,
    _checkout_relative_path,
    _legacy_path,
    _single_name,
    _validate_generated_header,
)
