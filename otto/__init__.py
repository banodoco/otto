"""An importable framework for Markdown-first organisations."""

__version__ = "0.8.0"

# The composition root wires the pack-composed ``[transitions].rules`` factories
# into the engine at import: §2 forbids ``engine`` from importing ``packs``, so
# the factories are handed over rather than imported by them.
from .bootstrap import packaged_rules as _packaged_rules  # noqa: E402,F401
