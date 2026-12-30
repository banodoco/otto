"""The one board-post effect: prepare, send and confirm one logical comment.

P3-R1.5 moved this decision and its write out of ``otto.cli``. Building the
envelope and reading the board are the command's own work; *sending* it — the
collision preflight, the provider write and the confirmation that a result
exists — is this library call, so a caller that never imports the parser
reproduces the same effect and the same refusal.

A post whose provider never returned a verified result is a
:class:`otto.outcomes.Refused` (:func:`confirm`), never a silent success: the
caller learns the write is unresolved from the refusal's reason alone.
"""
from __future__ import annotations

from ..outcomes import Refused


def prepare(message, *, repository, issue, run, actor, actor_session, extra_types=None,
            reconcile=False, logical_board=None, task_row_ids=None):
    """The checked send effect for ``message``, before ``apply``.

    Calls the engine's read-only preflight (``needed``) so a collision is
    rejected locally before the provider is touched; the returned effect is
    applied by :func:`confirm`. Two-phase because a caller may stage the effect
    under a lock (the frozen check-in slot) before committing it.
    """
    from ..packs.boards.boards import post_message

    effect = post_message(repository, issue, message, run=run, actor=actor,
                          actor_session=actor_session, extra_types=extra_types,
                          reconcile=reconcile, logical_board=logical_board,
                          task_row_ids=task_row_ids)
    effect.needed()
    return effect


def confirm(effect, *, noun: str = "board operation"):
    """Apply a prepared ``effect`` and return ``(created, result)``, or refuse.

    ``created`` is the provider object the write created (``None`` on a
    confirmed replay); ``result`` is the verified provider result. A write with
    no verified result refuses under ``noun`` — the caller is told to reconcile
    rather than to retry — and is never reported as a success.
    """
    created = effect.apply()
    result = effect.confirmed_result()
    if not result:
        raise Refused("board-unconfirmed",
                      f"{noun} has no verified provider result; reconcile before retry")
    return created, result


def post(message, *, repository, issue, run, actor, actor_session, extra_types=None,
         reconcile=False, logical_board=None, task_row_ids=None,
         noun: str = "board operation"):
    """``prepare`` then ``confirm``: send one message and return ``(created, result)``."""
    effect = prepare(message, repository=repository, issue=issue, run=run, actor=actor,
                     actor_session=actor_session, extra_types=extra_types,
                     reconcile=reconcile, logical_board=logical_board,
                     task_row_ids=task_row_ids)
    return confirm(effect, noun=noun)
