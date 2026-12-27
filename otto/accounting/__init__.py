"""Local accounting schemas and engines for the Otto cost-accounting project.

The package is deliberately split so the schema can land, and be reviewed at
``RS1``, before any consumer is wired to it: :mod:`otto.accounting.schema`
holds only the frozen HB-5 v1 row, the additive v2 leaf-usage row with its
canonical origin-lineage identity, the three-basis ``pricing.yaml`` schema and
the credit-pool schema. It imports nothing from the leased consumers
(``otto.usage``, ``otto.config``, ``otto.hosts``) and performs no I/O of its
own, so the integration is a separate, later card (``CA-1a``).

Standard-library only, like the rest of Otto core.
"""

#: The canonical origin-lineage identity and its shared fixtures are re-exported
#: here so a sibling lane (``CE``'s executor receipt, the release gate) imports
#: one identity from ``otto.accounting`` rather than keeping a second digest.
from otto.accounting.schema import (
    DISTINCT_ATTEMPT_FIXTURE,
    DISTINCT_ATTEMPT_FIXTURE_ID,
    IDENTITY_FIXTURE,
    IDENTITY_FIXTURE_ID,
    canonical_invocation_id,
)

__all__ = [
    "DISTINCT_ATTEMPT_FIXTURE",
    "DISTINCT_ATTEMPT_FIXTURE_ID",
    "IDENTITY_FIXTURE",
    "IDENTITY_FIXTURE_ID",
    "canonical_invocation_id",
]
