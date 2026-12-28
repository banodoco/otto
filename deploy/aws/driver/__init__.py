"""AWS worker task operations (AW-3) and the EC2 fleet launcher.

Provider-side task operations for the managed worker AWS environment, behind an
injected transport. See ``client.TaskDriver`` for the operations, ``transport``
for the four-call ECS surface and its offline simulator, ``ledger`` for the
durable operation record and ``model`` for the intent, readback and record
values.

``ec2_fleet_transport`` is the operator-side client for the EC2 fleet behind one
lambda endpoint, with the ``ec2_cli`` command line. Both are standard-library
only, read every endpoint value from the environment, and carry no account
identifiers or credentials.
``ec2_task_driver`` presents that same fleet through the AW-3 four-call task
transport, so ``client.TaskDriver`` drives an ECS task and a live fleet job
alike, with one operation ledger and one refusal vocabulary.

The AW-3 driver makes no AWS calls of its own: the operator (or a test) injects
the transport, so ``MODE == "offline"`` holds until a live deployment supplies a
real client at the paid M3 gate.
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
from .ec2_fleet_transport import (
    ConfigError,
    Ec2FleetConfig,
    Ec2FleetTransport,
    FleetError,
    FleetRefused,
    Invocation,
    InvocationError,
    ValidationError,
    build_invocation,
    check_pre_proof_budget,
    compute_remaining_job_timeout,
    detect_aws_bin,
    worker_deadline_env,
)
from .ec2_task_driver import Ec2TaskDriverTransport

__all__ = [
    "ALLOWED_CALLS",
    "AmbiguousResource",
    "ConfigError",
    "ConflictingRetry",
    "DESCRIBE_TASKS",
    "DriverError",
    "Ec2FleetConfig",
    "Ec2FleetTransport",
    "Ec2TaskDriverTransport",
    "EcsTransport",
    "FleetError",
    "FleetRefused",
    "InvalidIntent",
    "Invocation",
    "InvocationError",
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
    "ValidationError",
    "build_invocation",
    "check_pre_proof_budget",
    "compute_remaining_job_timeout",
    "detect_aws_bin",
    "worker_deadline_env",
]
