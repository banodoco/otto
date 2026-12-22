"""Refusal vocabulary for AWS stack provisioning and teardown (AW-4).

Every refusal names one operator-visible outcome so a partial apply can be told
apart from a complete one, and a foreign resource from an owned one. The
checklist in ``dev/releases/managed-workers/aws.md`` requires that a partial
apply reconcile each resource by stable identity and never remove shared
network or storage, that an interrupted teardown be retried, and that an
unresolved outcome stay visible rather than be reported as a clean removal.
"""

from __future__ import annotations


class StackError(Exception):
    """Base class for every refusal the stack provisioner raises."""

    code = "stack-error"

    def __init__(self, message: str, **context: object) -> None:
        super().__init__(message)
        self.message = message
        self.context = dict(context)


class PlanRefused(StackError):
    """The manifest is not a valid, bounded deployment plan (AW-1 refusal)."""

    code = "plan-refused"


class UnknownDeployment(StackError):
    """No retained stack state exists for this deployment."""

    code = "unknown-deployment"


class ForeignResource(StackError):
    """A retained or present resource does not belong to this deployment.

    Raised when the retained fingerprint disagrees with the manifest, so a
    teardown can never be pointed at another deployment's resources.
    """

    code = "foreign-resource"


class TeardownBusy(StackError):
    """Another teardown holds the exclusive stack lock."""

    code = "teardown-busy"
