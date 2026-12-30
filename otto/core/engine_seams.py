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
module hands its own callables over here at import and the composition root
(``otto.bootstrap.composition.compose``) imports them, exactly as it composes the
guidance, boards and runtime pack seams.  The objects handed over are the very
same objects; nothing is copied, wrapped or re-declared.

``otto.config`` reaches them by importing the name (``from .core.engine_seams
import CheckPolicy``): :func:`__getattr__` resolves it once composition has
happened and raises ``RuntimeError`` before, so reading a workspace never imports
an engine module itself and an isolated ``import otto.config`` still loads no
``engine``.

The same seam carries the *pack* activators an engine accessor runs on first
use (``otto.views``' guidance readers and inbox renderers, ``otto.templates``'
document readers, ``otto.checks``' skill-package and sidecar readers and
``otto.declarations``' packaged rule factories).  §2 forbids ``engine`` from
importing ``bootstrap``, so :func:`activate` is the only route: the composition
root publishes its four gated activators here (:func:`register_activators`) and
each accessor calls :func:`activate` by family name.  Entering the root imports
no pack; the pack is imported only when an accessor is first reached, and only
if the effective PK-S selection holds it.  An accessor reached before the root
is entered raises ``RuntimeError`` naming ``compose``, exactly as the engine
callables do.

The same seam also carries the ``engine`` stratum's own upward calls (P3-F1o).
Eight engine modules used to import one another in both directions -- a
``checks → templates/transitions/builtins/declarations/conformance`` set of
function-body imports, ``declarations → builtins``, ``templates →
declarations/transitions``, ``transitions → declarations`` and ``views →
templates`` -- which closed one non-trivial strongly-connected component.  §2
keeps that component forbidden, so each of those modules now hands the callables
it owns to this seam at import and its consumer reads the name from here inside
the function that needs it, exactly as ``otto.config`` does.
"""
from __future__ import annotations

#: The names ``otto.config`` composes, each an engine-owned callable.  Declared
#: up front so :func:`__getattr__` composes the seam for those names alone and
#: never for an unrelated attribute (``__path__`` and friends must stay absent).
SEAM_NAMES = frozenset({
    "CheckPolicy", "_DeclaredBatchProvider", "rule_factory",
    "organisation_bundle", "compose_selections", "same_record_schema",
    "builtins_module", "workspace_registry",
    "_project_done", "delivery_selected", "inactive_checks", "register_checks",
    "discover", "validate_declarations", "discover_declarations", "declaration_stems",
    "resolve_declared", "invoke_declared", "packaged_rule_fallback",
    "Invocation", "load_rule_registry", "RecordHandle", "DecisionEvidence",
    "StateRead", "_git", "_base_commit", "COMMON", "check_pack_shape",
    "vision_summary_view", "PIPELINE_CONFORMANCE", "check_pipeline_conformance",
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


def register_builtins_module(module) -> None:
    """Declare the ``builtins`` module itself, for late-bound attribute access.

    ``declarations`` guards and materialises declared builtin effects
    (``guard`` / ``effect_for`` / ``record_result`` / ``Refusal`` /
    ``LIST_JOIN_*`` / ``OVERRIDABLE_GUARD_CODES``) and ``checks`` reads
    ``guard``.  Those call sites resolve the name off the module at call time,
    so the seam hands the module over rather than the individual callables.
    """
    _SEAMS["builtins_module"] = module


def register_transition_callables(workspace_registry, project_done,
                                  delivery_selected, inactive_checks,
                                  register_checks) -> None:
    """Declare ``transitions``'s registry and delivery-check callables.

    ``templates`` and ``checks`` compose ``workspace_registry``/``register_checks``
    and the delivery-check predicates while they build a workspace's checks.
    """
    _SEAMS["workspace_registry"] = workspace_registry
    _SEAMS["_project_done"] = project_done
    _SEAMS["delivery_selected"] = delivery_selected
    _SEAMS["inactive_checks"] = inactive_checks
    _SEAMS["register_checks"] = register_checks


def register_declaration_callables(discover, validate_declarations,
                                   discover_declarations, declaration_stems,
                                   resolve_declared, invoke_declared,
                                   packaged_rule_fallback, invocation,
                                   load_rule_registry, record_handle,
                                   decision_evidence, state_read) -> None:
    """Declare ``declarations``'s reader, rule and handle callables.

    ``templates`` composes the workspace reader, ``transitions`` the declared
    rule resolver and ``checks`` the handle/evidence types the declarations
    reader hands a check.
    """
    _SEAMS["discover"] = discover
    _SEAMS["validate_declarations"] = validate_declarations
    _SEAMS["discover_declarations"] = discover_declarations
    _SEAMS["declaration_stems"] = declaration_stems
    _SEAMS["resolve_declared"] = resolve_declared
    _SEAMS["invoke_declared"] = invoke_declared
    _SEAMS["packaged_rule_fallback"] = packaged_rule_fallback
    _SEAMS["Invocation"] = invocation
    _SEAMS["load_rule_registry"] = load_rule_registry
    _SEAMS["RecordHandle"] = record_handle
    _SEAMS["DecisionEvidence"] = decision_evidence
    _SEAMS["StateRead"] = state_read


def register_template_callables(git, base_commit, common, check_pack_shape,
                                vision_summary_view) -> None:
    """Declare ``templates``'s git/document helpers, ``COMMON`` and the vision view.

    ``checks`` reads the git/document helpers while it compares a workspace
    against a pinned base and ``views`` composes ``vision_summary_view`` -- the
    engine's own summary view, not a pack's.
    """
    _SEAMS["_git"] = git
    _SEAMS["_base_commit"] = base_commit
    _SEAMS["COMMON"] = common
    _SEAMS["check_pack_shape"] = check_pack_shape
    _SEAMS["vision_summary_view"] = vision_summary_view


def register_conformance_callables(pipeline_conformance,
                                   check_pipeline_conformance) -> None:
    """Declare ``conformance``'s pipeline-conformance check and its id.

    ``checks`` runs the conformance check as one of its own; §2 keeps the two in
    the same ``engine`` stratum but this seam keeps the import one-directional.
    """
    _SEAMS["PIPELINE_CONFORMANCE"] = pipeline_conformance
    _SEAMS["check_pipeline_conformance"] = check_pipeline_conformance


#: The composition root's per-family pack activators, keyed by the family name an
#: engine accessor asks for (``guidance``, ``packaged_rules``, ``boards``,
#: ``runtime``).  Empty until the root is entered; :func:`activate` refuses a
#: family the root never published, so an unfilled seam still fails loudly rather
#: than silently half-wiring.
_ACTIVATORS: dict = {}


def register_activators(**activators) -> None:
    """Publish the composition root's per-family pack activators.

    Called by :func:`otto.bootstrap.composition.compose`; each keyword is one
    family name and its selection-gated activator.  Idempotent.
    """
    _ACTIVATORS.update(activators)


def activate(family: str) -> None:
    """Run the composition root's activator for one pack-seam ``family``.

    An engine accessor calls this on first use, so the pack behind the seam is
    imported (and selection-gated) only then.  Before the root is entered no
    family is published and this raises ``RuntimeError`` naming ``compose``.
    """
    try:
        activator = _ACTIVATORS[family]
    except KeyError:
        raise RuntimeError(f"the {family!r} pack seam is not registered; call "
                           "otto.bootstrap.composition.compose() first") from None
    activator()


def __getattr__(name: str):
    """Resolve one declared engine callable, composing the seam on first access."""
    if name not in SEAM_NAMES:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    if name not in _SEAMS:
        raise RuntimeError(f"engine seam {name!r} is not registered; call "
                           "otto.bootstrap.composition.compose() first")
    return _SEAMS[name]
