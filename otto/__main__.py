"""``python -m otto`` — the package entry point.

The console script (``otto = otto.cli:main``) and ``python -m otto.cli`` both
reach the one facade, ``otto.cli``; ``python -m otto`` runs this file, which
shares the same exit helper (``otto.exits.run``, reached through
:func:`otto.cli.console`), so there is still exactly one place a process status
is set. It exists so the documented ``python3 -m otto …`` spelling works without
installing the console script.
"""
from . import cli

if __name__ == "__main__":
    cli.console()
