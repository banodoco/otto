"""The dependency-isolated controller leaf (P4-5a).

This package is a **leaf**: it imports nothing from ``otto.runtime`` and nothing
from ``otto.cli``, so it can be pinned, deployed and reasoned about on its own
while Otto itself moves. The leaf property is not asserted in prose — it is
proved in a fresh interpreter by ``tests/test_proof_dispatch_contract.py``, so
a later import of ``otto.runtime`` breaks a test rather than a deployment.

:mod:`otto.controller.proof_dispatch` — the delegated proof-dispatch *contract*
(dispatch schema and admission policy). It carries the schema and the admission
decision only: it holds no execution authority until execution lands, and any
caller-supplied ``shell``, ``command``, ``env``, ``prompt`` or ``host_id`` is a
refusal, because the controller — never the caller — selects the isolated proof
pool.

``P4-5a`` (the schedule/CAS fence, ``cas``/``fence``/``shadow``/``runner``)
extends this same leaf; it is a separate change and avoids this module, so the
two never collide.
"""

from __future__ import annotations

__all__: list[str] = []
