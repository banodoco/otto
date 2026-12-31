"""The composition root's ports for the ``cli`` stratum.

§2 gives ``cli/`` exactly two imports: ``application/`` and ``bootstrap``.  The
per-noun doors in :mod:`otto.cli` therefore reach the module a use case lives in
through this table instead of importing it directly — the composition root is
the one stratum that may import ``core``/``workspace``/``engine``/``adapters``
and the selected packs, and it hands them over here.

Everything is a lazy accessor: importing this module imports no pack (so
``import otto.cli`` still loads no provider before a workspace is supplied) and
no engine module beyond the two re-exported below.  Selection-gated activation
stays where P3-R1.3 put it (:mod:`otto.bootstrap.providers`).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

# Re-exported for the ``cli`` stratum: the one status home and the P2 commit
# boundary.  ``cli/`` may not import ``core`` or ``engine`` directly.
from .. import exits, transitions  # noqa: F401
from ..config import load_skill_config, load_workspace  # noqa: F401
from ..core.resources import PACKAGE_ROOT  # noqa: F401


def read_json_file(path, *, what):
    """Read one JSON file, refusing with an actionable reason when it will not parse."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"the {what} at {path} could not be read: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"the {what} at {path} is not JSON: {exc}") from exc


# -- engine ----------------------------------------------------------------- #
def declarations():
    """The engine's declared-transition and grammar readers."""
    from .. import declarations as module
    return module


def impact():
    """The engine's change-impact report."""
    from .. import impact as module
    return module


def runs():
    """The engine's run log."""
    from .. import runs as module
    return module


def config_read_validator():
    """The workspace layer's tolerant ``otto.toml`` reader."""
    from ..config import _read_validator
    return _read_validator


def config_module():
    """The workspace layer's ``otto.toml`` module, for ``otto packs``/``otto tool``."""
    from .. import config as module
    return module


# -- adapters --------------------------------------------------------------- #
def gh():
    """The GitHub adapter (files, github, hosts)."""
    from .. import gh as module
    return module


def hosts_base():
    """The host adapter's durable binding store."""
    from ..hosts import base as module
    return module


def hosts_session_index():
    """The host adapter's session index."""
    from ..hosts import session_index as module
    return module


def hosts_linux_scheduler():
    """The host adapter's Linux scheduler."""
    from ..hosts import linux_scheduler as module
    return module


# -- packs ------------------------------------------------------------------ #
def adherence():
    """The runtime pack's per-tick adherence record reader."""
    from .. import adherence as module
    return module


def wake():
    """The runtime pack's wake command."""
    from .. import wake as module
    return module


def usage():
    """The runtime pack's usage command."""
    from .. import usage as module
    return module


def host_profile():
    """The runtime pack's host-profile command."""
    from .. import host_profile as module
    return module


def runtime_lanes():
    """The runtime pack's lanes and accounting commands."""
    from ..runtime import lanes as module
    return module


def runtime_quick_chat():
    """The runtime pack's thread reader and coordinator leases."""
    from ..runtime import quick_chat as module
    return module


def runtime_github_authority():
    """The runtime pack's coordination authority transports."""
    from ..runtime import github_authority as module
    return module


def runtime_directory():
    """The runtime pack's thread directory projection."""
    from ..runtime import directory as module
    return module


def runtime_routing():
    """The runtime pack's routing documents."""
    from ..runtime import routing as module
    return module


def runtime_allocation():
    """The runtime pack's durable model allocation."""
    from ..runtime import allocation as module
    return module


def runtime_launch():
    """The runtime pack's role launcher and appointments."""
    from ..runtime import launch as module
    return module


def runtime_appointments():
    """AP-2: the runtime pack's read-only appointment projection."""
    from ..runtime import appointments as module
    return module


#: The environment a workspace configures its read-only fleet inventory with.
#: Both are required: a partial configuration is no configuration, so a read
#: never half-wires a provider path.
APPOINTMENTS_CLUSTER_ENV = "OTTO_APPOINTMENTS_CLUSTER"
APPOINTMENTS_LEDGER_ENV = "OTTO_APPOINTMENTS_LEDGER"
APPOINTMENTS_DEPLOY_ROOT_ENV = "OTTO_APPOINTMENTS_DEPLOY_ROOT"


def runtime_appointments_transport(env=None):
    """RS1.4: the configured read-only inventory adapter for ``--live`` inspection.

    Live inspection must reach a configured adapter or say why it cannot, so this
    root is the one place the adapter is built.  ``None`` means *no inventory is
    configured*: the projection then reports an explicit ``unknown`` for every
    host fact, with the reason and the next action, so ``--live`` can never read
    as offline success.

    The adapter is ``otto.hosts.role_inventory.Rt2Inventory`` over the approved
    RT-2 readback seam: ``otto.wake.load_ec2_task_driver`` builds the existing AW-3
    driver from the operator's checkout, its ``list_tasks`` is the paginated,
    described listing RT-2 already reconciles, and its ledger supplies the rows.
    Nothing here lists, describes, starts or stops anything itself, and a driver
    that cannot be built yields an explicit ``Unavailable`` source -- never a
    silent fall back to offline success and never a second provider protocol.

    Configuration (all in the environment, never in ``argv`` or a payload):
    ``OTTO_APPOINTMENTS_CLUSTER`` and ``OTTO_APPOINTMENTS_LEDGER`` select the
    cluster and the durable operation ledger; ``OTTO_APPOINTMENTS_DEPLOY_ROOT``
    overrides the checkout holding ``deploy/aws/driver``.
    """
    environ = os.environ if env is None else env
    cluster = str(environ.get(APPOINTMENTS_CLUSTER_ENV) or "").strip()
    ledger = str(environ.get(APPOINTMENTS_LEDGER_ENV) or "").strip()
    if not cluster or not ledger:
        return None
    from ..hosts import role_inventory
    from ..wake import load_ec2_task_driver
    deploy_root = environ.get(APPOINTMENTS_DEPLOY_ROOT_ENV) or PACKAGE_ROOT
    try:
        driver = load_ec2_task_driver(deploy_root=deploy_root, ledger=ledger,
                                      cluster=cluster, env=environ)
        listing, records = driver.list_tasks, driver.ledger.rows()
    except Exception as exc:
        # Only the failure *type* is published: a fleet endpoint or binding is
        # restricted evidence, and a read must not leak one into a payload.
        return role_inventory.Unavailable(type(exc).__name__)
    return role_inventory.Rt2Inventory(listing, records=records)


def runtime_lead_digest():
    """The runtime pack's lead digest entries."""
    from ..runtime import lead_digest as module
    return module


def runtime_schedules():
    """The runtime pack's brief-derived schedule projection."""
    from ..runtime import schedules as module
    return module


def boards_boards():
    """The boards pack's board grammar and readers."""
    from ..packs.boards import boards as module
    return module


def boards_comms():
    """The boards pack's comms planner and linters."""
    from ..packs.boards import comms as module
    return module


def boards_comms_inbox():
    """The boards pack's inbox projection."""
    from ..packs.boards import comms_inbox as module
    return module


def boards_correspondence():
    """The boards pack's correspondence reader."""
    from ..packs.boards import correspondence as module
    return module


def boards_health():
    """The boards pack's health signals."""
    from ..packs.boards import health as module
    return module


def boards_provisioning():
    """The boards pack's board provisioning."""
    from ..packs.boards import provisioning as module
    return module


def delivery_broker():
    """The delivery pack's broker custody verifier."""
    from ..packs.delivery import broker as module
    return module


def delivery_consumer_contract():
    """The delivery pack's consumer-contract verifier."""
    from ..packs.delivery import consumer_contract as module
    return module


def delivery_dispatch_types():
    """The delivery pack's dispatch records."""
    from ..packs.delivery import dispatch_types as module
    return module


def delivery_dispatch_views():
    """The delivery pack's dispatch windows."""
    from ..packs.delivery import dispatch_views as module
    return module


def delivery_release_graph():
    """The delivery pack's release graph reader."""
    from ..packs.delivery import release_graph as module
    return module


def permissions():
    """The workspace layer's permission ledger."""
    from .. import permissions as module
    return module
