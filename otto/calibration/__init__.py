"""The calibration package: first-class, repo-agnostic agent calibration.

Standard-library only -- no third-party runtime dependency, and no module in
this package imports ``deploy`` at package import time (the EC2 adapter binds it
lazily, only when it is invoked live).

Import order
------------
``models`` and ``corpus`` are the foundation; everything else depends on them and
nothing here imports back into them.  This module deliberately imports nothing,
so ``import otto.calibration`` never pulls in a module that may be missing from an
installed wheel.
"""

__all__ = [
    "models",
    "corpus",
    "capture",
    "snapshot",
    "providers",
    "proxy",
    "sandbox",
    "judge",
    "ledger",
    "card",
    "controller",
    "ec2",
    "cli",
]
