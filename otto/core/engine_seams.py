"""Declared seams for the engine callables the workspace declaration reader composes.

Philosophy §2 makes the layered core path strictly downward: ``workspace`` may
import ``core`` but never ``engine``.  ``otto.config`` (the workspace
declaration reader) nonetheless composes six engine-owned callables while it
loads a workspace:

* :mod:`otto.checks` — the ``CheckPolicy`` class and the
  ``_DeclaredBatchProvider`` factory;
* :mod:`otto.declarations` — the transitions ``rule_factory``;
* :mod:`otto.templates` — the organisation ``organisation_bundle`` /
  ``compose_selections`` / ``same_record_schema`` trio.

Rather than reach ``engine`` directly -- an illegal upward edge -- each engine
module hands its own callables over here at import and ``otto/__init__.py``
composes this seam on first use, exactly as it composes the guidance, boards and
runtime pack seams.  The objects handed over are the very same objects; nothing
is copied, wrapped or re-declared.

``otto.config`` reaches them by importing the name (``from .core.engine_seams
import CheckPolicy``): the first access composes the seam through
:func:`__getattr__`, so reading a workspace never has to import an engine module
itself, and an isolated ``import otto.config`` still loads no ``engine``.
"""
from __future__ import annotations

#: The names ``otto.config`` composes, each an engine-owned callable.  Declared
#: up front so :func:`__getattr__` composes the seam for those names alone and
#: never for an unrelated attribute (``__path__`` and friends must stay absent).
SEAM_NAMES = frozenset({
    "CheckPolicy", "_DeclaredBatchProvider", "rule_factory",
    "organisation_bundle", "compose_selections", "same_record_schema",
})

#: The engine-owned callables, keyed by the name ``otto.config`` imports.  Empty
#: until an engine module registers itself at import; :func:`__getattr__`
#: composes the seam on first access and resolves from here.
_SEAMS: dict = {}


def register_check_services(check_policy, declared_batch_provider) -> None:
    """Declare ``checks``'s ``CheckPolicy`` and ``_DeclaredBatchProvider``.

    ``CheckPolicy`` builds one ``[check_policies]`` entry and
    ``_DeclaredBatchProvider`` the one declared-batch provider a loaded
    workspace owns.  Both live in the ``engine`` stratum and §2 keeps
    ``workspace`` from importing ``engine``, so :mod:`otto.checks` hands them
    over at import instead of being imported by ``otto.config``.
    """
    _SEAMS["CheckPolicy"] = check_policy
    _SEAMS["_DeclaredBatchProvider"] = declared_batch_provider


def register_rule_factory(factory) -> None:
    """Declare ``declarations``'s transitions ``rule_factory``.

    ``packaged:<name>`` and declared ``[transitions].rules`` resolve to the
    pack-composed factory this hands over; see :mod:`otto.declarations`.
    """
    _SEAMS["rule_factory"] = factory


def register_organisation_services(organisation_bundle, compose_selections,
                                   same_record_schema) -> None:
    """Declare ``templates``'s organisation ``organisation_bundle`` /
    ``compose_selections`` / ``same_record_schema``.

    ``organisation_bundle`` resolves a declared organisation, ``compose_selections``
    reads the workspace's effective ``[[packs]]`` selection and
    ``same_record_schema`` verifies a stale pin's digest against the installed
    catalogue.
    """
    _SEAMS["organisation_bundle"] = organisation_bundle
    _SEAMS["compose_selections"] = compose_selections
    _SEAMS["same_record_schema"] = same_record_schema


def __getattr__(name: str):
    """Resolve one declared engine callable, composing the seam on first access."""
    if name not in SEAM_NAMES:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    if name not in _SEAMS:
        # The composition root reconciles the seam; see ``otto/__init__.py``.
        import otto
        otto._compose_engine_seams()
    return _SEAMS[name]
