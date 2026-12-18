"""Refusal vocabulary for the AWS worker task driver (AW-3).

Every refusal names one provider-side outcome so an operator can tell a lost
reply from a definite failure, and a stale identity from a live one. The
checklist in ``dev/releases/managed-workers/aws.md`` and the retirement policy
in ``dev/releases/managed-workers/retirement.md`` both require those
distinctions: a lost launch reply must be reconciled by readback, never
re-sent as a second launch, and an unmatchable resource must stay unresolved
rather than be stopped speculatively.
"""

from __future__ import annotations


class DriverError(Exception):
    """Base class for every refusal the driver raises."""

    code = "driver-error"

    def __init__(self, message: str, **context: object) -> None:
        super().__init__(message)
        self.message = message
        self.context = dict(context)


class InvalidIntent(DriverError):
    """The launch intent is not a bounded, identified standalone attempt."""

    code = "invalid-intent"


class ConflictingRetry(DriverError):
    """An operation ID was retried with different immutable launch parameters."""

    code = "conflicting-retry"


class LaunchFailed(DriverError):
    """The provider returned a definite failure and created no task."""

    code = "launch-failed"


class OutcomeUnknown(DriverError):
    """The launch reply was lost and no provider readback matched it yet."""

    code = "outcome-unknown"


class AmbiguousResource(DriverError):
    """More than one provider task matches one operation identity."""

    code = "ambiguous-resource"


class UnknownOperation(DriverError):
    """No durable operation record (or no provider resource) for this ID."""

    code = "unknown-operation"


class NotOwner(DriverError):
    """The stop target is not the private resource owned by this operation."""

    code = "not-owner"


class TimeoutWaiting(DriverError):
    """A bounded status wait ended without observing the wanted state."""

    code = "timeout-waiting"


class TransportError(DriverError):
    """The transport lost a reply, or the reply never arrived."""

    code = "transport-error"


class ProviderError(DriverError):
    """The provider answered with an error code."""

    code = "provider-error"

    def __init__(self, message: str, *, provider_code: str = "", **context: object) -> None:
        super().__init__(message, provider_code=provider_code, **context)
        self.provider_code = provider_code
