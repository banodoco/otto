"""The runnable ``time_snapshot`` door (otto.time.v1).

``otto/packs/delivery/time_snapshot.py`` is a pure pack library: ``load_workspace``
reads engine seams that only the composition root fills, so a caller that runs the
module directly must enter ``otto.bootstrap`` first. This same-stratum door does
that, then delegates to the pack's ``main()`` (a legal ``bootstrap -> packs`` edge).
"""
from __future__ import annotations

import otto.bootstrap  # noqa: F401  (compose the engine seams ``load_workspace`` reads)

from otto.packs.delivery.time_snapshot import main

if __name__ == "__main__":
    main()
