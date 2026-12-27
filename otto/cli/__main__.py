"""``python -m otto.cli`` — the module entry point (P3-2).

The console script (``otto = otto.cli:main``) reaches ``main`` through
setuptools; ``python -m otto.cli`` runs this file instead. Both doors share the
one exit helper, ``otto.exits.run`` (reached through :func:`otto.cli.console`),
so there is still exactly one place a process status is set.
"""
from . import console

if __name__ == "__main__":
    console()
