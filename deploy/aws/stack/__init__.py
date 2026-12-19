"""AWS worker stack provisioning and teardown (AW-4).

``deploy/aws/stack`` reconciles the AW-1 deployment manifest against an
injected provider: :class:`provisioner.StackProvisioner` applies a plan
idempotently, reconciles a partial apply and tears the stack down while
preserving shared infrastructure and retained evidence;
:class:`provisioner.ExpiryHandler` removes an expired deployment from the
retained state alone. ``simulator.SimulatedStack`` is the offline provider the
proof drives, and ``model`` / ``errors`` carry the values and refusals.

The package is standard-library only and makes no AWS call of its own:
``MODE == "offline"`` holds until a live deployment injects a real transport.
"""

from .errors import (
    ForeignResource,
    PlanRefused,
    StackError,
    TeardownBusy,
    UnknownDeployment,
)
from .model import (
    OWNED,
    SHARED,
    STATE_VERSION,
    ApplyResult,
    Resource,
    StackState,
    TeardownReport,
)
from .provisioner import (
    MODE,
    ExpiryHandler,
    StackProvisioner,
    load_manifest,
    read_state,
    render_report,
    run_expiry,
    write_state,
)
from .simulator import ProvisionerTransport, SimulatedStack, TransportError

__all__ = [
    "ApplyResult",
    "ExpiryHandler",
    "ForeignResource",
    "MODE",
    "OWNED",
    "PlanRefused",
    "ProvisionerTransport",
    "Resource",
    "SHARED",
    "STATE_VERSION",
    "SimulatedStack",
    "StackError",
    "StackProvisioner",
    "StackState",
    "TeardownBusy",
    "TeardownReport",
    "TransportError",
    "UnknownDeployment",
    "load_manifest",
    "read_state",
    "render_report",
    "run_expiry",
    "write_state",
]
