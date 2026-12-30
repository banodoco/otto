"""The board-comment classification vocabulary: the classes read and watch yield.

P3-F1d lifted the board-comment classification vocabulary out of the ``boards``
pack into ``core``.  It is a pure set of string constants that the ``boards``
pack (its read/watch classification) *and* the ``delivery`` pack
(``contribution``'s unclassified set) both read, so philosophy §2 gives it one
home in ``core`` -- the leaf primitive more than one pack needs.  Nothing here
imports the wider ``otto`` package, so every stratum can reach it.

P3-F1l added ``LINE_PURPOSES``: the purposes a declared communication line may
name.  ``otto.config`` (workspace) declares a ``[[role.<role>.lines]]`` row
against it and the ``boards`` pack's ``correspondence`` resolves against it, so
it moves here rather than being re-declared, or imported sideways, by either one.
"""
from __future__ import annotations

ACTIONABLE = "actionable"
INFORMATIONAL = "informational"
FILTERED_WRONG_RECIPIENT = "filtered_wrong_recipient"
FILTERED_WRONG_RUN = "filtered_wrong_run"
FILTERED_MALFORMED = "filtered_malformed"
FILTERED_UNBOUND_SESSION = "filtered_unbound_session"
FILTERED_UNTRUSTED_AUTHOR = "filtered_untrusted_author"
FILTERED_BROADCAST = "filtered_broadcast"
FILTERED_UNKNOWN_TYPE = "filtered_unknown_type"
EDIT_CONFLICT = "edit_conflict"
UNVERIFIED_ORIGINAL = "unverified_original"
LOGICAL_CONFLICT = "logical_conflict"
DUPLICATE_LOGICAL = "duplicate_logical"
FILTERED_EDIT = "filtered_edit"
# Explicit non-authoritative classifications, not delivery conflicts. A
# native edit which stays in one of these classes is only a diagnostic if
# its original observation was also filtered.
_NON_AUTHORITATIVE = frozenset({FILTERED_WRONG_RECIPIENT, FILTERED_WRONG_RUN,
                                FILTERED_MALFORMED, FILTERED_UNBOUND_SESSION,
                                FILTERED_UNTRUSTED_AUTHOR, FILTERED_BROADCAST,
                                FILTERED_UNKNOWN_TYPE})

# Types that already wake their recipient by design, so `--interrupt` is a
# no-op. This is the **sole** authoritative home of the interrupt vocabulary
# (reliability architecture §6.1/§7 Phase 3): ``correspondence`` and
# ``comms_inbox`` import it rather than re-declaring a drifting subset, and it
# is exported verbatim to the relay. A tuple, in this declared order, so the
# exported vocabulary is deterministic (a frozenset's iteration order is not).
INTERRUPT_TYPES = ("DECISION", "REQUEST", "RULING", "ANSWER", "BLOCKED",
                   "TOOL-FAULT", "NACK")

#: The purposes a declared communication line may carry, in a deterministic
#: declared order (the refusal message joins them).  The **sole** authoritative
#: home of the line-purpose vocabulary: ``config`` refuses an unknown declared
#: purpose and ``correspondence`` an unresolvable one, both against this tuple.
LINE_PURPOSES = ("report", "ask", "coordinate", "exception", "approve")
