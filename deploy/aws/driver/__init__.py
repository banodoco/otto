"""AWS worker task operations (AW-3).

Provider-side task operations for the managed worker AWS environment, behind an
injected transport. See ``client.TaskDriver`` for the operations, ``transport``
for the four-call ECS surface and its offline simulator, ``ledger`` for the
durable operation record and ``model`` for the intent, readback and record
values.

The package is standard-library-only and makes no AWS calls of its own: the
operator (or a test) injects the transport, so ``MODE == "offline"`` holds
until a live deployment supplies a real client at the paid M3 gate.
"""

from .client import MODE, TaskDriver
from .errors import (
    AmbiguousResource,
    ConflictingRetry,
    DriverError,
    InvalidIntent,
    LaunchFailed,
    NotOwner,
    OutcomeUnknown,
    ProviderError,
    TimeoutWaiting,
    TransportError,
    UnknownOperation,
)
from .ledger import OperationLedger
from .model import (
    LaunchIntent,
    OperationRecord,
    State,
    Status,
    TaskView,
)
from .transport import (
    ALLOWED_CALLS,
    DESCRIBE_TASKS,
    LIST_TASKS,
    RUN_TASK,
    STOP_TASK,
    EcsTransport,
    SimulatedEcsTransport,
)

__all__ = [
    "ALLOWED_CALLS",
    "AmbiguousResource",
    "ConflictingRetry",
    "DESCRIBE_TASKS",
    "DriverError",
    "EcsTransport",
    "InvalidIntent",
    "LIST_TASKS",
    "LaunchFailed",
    "LaunchIntent",
    "MODE",
    "NotOwner",
    "OperationLedger",
    "OperationRecord",
    "OutcomeUnknown",
    "ProviderError",
    "RUN_TASK",
    "STOP_TASK",
    "SimulatedEcsTransport",
    "State",
    "Status",
    "TaskDriver",
    "TaskView",
    "TimeoutWaiting",
    "TransportError",
    "UnknownOperation",
]
