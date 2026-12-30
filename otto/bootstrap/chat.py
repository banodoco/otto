"""``otto chat``: one thread contract over one coordination authority.

P3-R1.2b moved the chat verbs out of ``otto.cli``.  A local comments projection
and the live paginated GitHub read are one reader shape; a coordination file and
a Git remote are two transports over one authority, and naming both is refused
rather than resolved into a silent choice.  The CLI parses argv, calls
:func:`run` and renders nothing of its own.
"""
from __future__ import annotations

import json
from pathlib import Path

from .. import exits
from ..config import load_workspace
from .ports import read_json_file

def _chat_binding(args):
    """Resolve ``--routes``/``--repo-id``/``--issue`` into one thread binding."""
    from ..runtime.quick_chat import resolve_binding

    if args.routes is None:
        raise ValueError("otto chat needs --routes (or OTTO_CHAT_ROUTES)")
    projection = read_json_file(args.routes, what="route projection")
    return resolve_binding(projection, repo_id=args.repo_id, issue=args.issue)


def _chat_authority(args):
    """The coordination authority the terminal writes through.

    One document, two transports, exactly one authority: a local file
    (``--coordination`` / ``OTTO_CHAT_COORDINATION``) is the terminal's own
    transport, and a Git remote (``OTTO_CHAT_COORDINATION_GIT``) is the *durable*
    one -- the one Git compare-and-swap over ``refs/otto/coordination/document``
    that two hosts with no shared filesystem fence each other through. Naming both
    is refused rather than resolved into a silent choice, and the Git transport
    proves its ref namespace clear (no colliding ``refs/otto/coordination``) before
    the first write, so a parent/child ref collision is a refusal, not a lost write.
    """
    import os

    from ..runtime.github_authority import (FileCoordinationRef, GitCoordinationRef,
                                            GitHubBackedAuthority)

    remote = os.environ.get("OTTO_CHAT_COORDINATION_GIT")
    if remote and args.coordination is not None:
        raise ValueError("otto chat takes a coordination file or a Git remote, never both "
                         "(--coordination and OTTO_CHAT_COORDINATION_GIT)")
    if remote:
        return GitHubBackedAuthority(GitCoordinationRef(remote))
    if args.coordination is None:
        raise ValueError("otto chat needs --coordination (or OTTO_CHAT_COORDINATION), "
                         "or a Git remote in OTTO_CHAT_COORDINATION_GIT")
    return GitHubBackedAuthority(FileCoordinationRef(args.coordination))


def _github_read():
    """The live GitHub GET the production thread reader is bound to."""
    from .. import gh

    return gh.read


def _file_reader(path):
    """A comments file read *for one thread only*.

    The file is a projection of one thread's comments, but it is the reader that
    must honour ``repository``/``issue``: a row naming a different repository or
    issue is dropped here rather than folded into this thread's transcript, so two
    threads can never bleed into one another.  Rows that name no thread at all are
    dropped as well -- a comment whose thread cannot be read is never assumed to
    belong to this one.
    """
    from ..runtime import quick_chat

    comments = read_json_file(path, what="comments")

    class _FileReader:
        def comments_after(self, *, repository, issue, after_id):
            scoped = quick_chat.scope_comments(comments, repository=repository, issue=issue)
            return [row for row in scoped
                    if int(row.get("comment_id") or 0) > after_id]

    return _FileReader()


def run(args) -> int:
    """Dispatch one ``otto chat`` verb over the one thread contract."""
    from ..runtime import directory as directory_mod

    try:
        if args.chat_command == "directory":
            workspace = load_workspace(args.root, validate_registrations=False)
            bindings = list(workspace.config.comms.bindings.values())
            assignments = (read_json_file(args.assignments, what="assignments")
                           if args.assignments else [])
            liveness = (directory_mod.parse_liveness_snapshot(
                read_json_file(args.liveness, what="liveness snapshot"))
                if args.liveness else None)
            document = directory_mod.build_directory(
                bindings=bindings, assignments=assignments, liveness=liveness)
            directory_mod.parse_directory(document)
            payload = directory_mod.directory_json(document)
            if args.out is not None:
                args.out.write_text(payload, encoding="utf-8")
            if args.json:
                emitter.out(payload, end="")
            else:
                emitter.out(directory_mod.render_directory(document), end="")
            return exits.OK

        if args.chat_command == "next":
            from ..runtime.quick_chat import GitHubThreadReader, read_next, resolve_cursor

            if args.owner_id is None:
                raise ValueError("otto chat next needs --owner-id (or OTTO_OWNER_ID)")
            binding = _chat_binding(args)
            cursor_file = Path(args.cursor_file) if args.cursor_file is not None else None
            cursor = resolve_cursor(args.cursor, cursor_file)
            # A local projection when one is given (offline proof), else the live
            # paginated GitHub read: one contract, one reader shape, two bindings.
            reader = (_file_reader(args.comments) if args.comments is not None
                      else GitHubThreadReader(_github_read()))
            event = read_next(reader, binding=binding, owner_id=args.owner_id,
                              cursor=cursor, wait=args.wait, timeout=args.timeout)
            if event is None:
                if args.json:
                    emitter.out(json.dumps({"event": None}))
                return exits.FAILURE
            if cursor_file is not None:
                # Persist the cursor so a restart resumes after this event: the
                # last handled comment id is the one thing a fresh terminal needs.
                cursor_file.write_text(f"{event.comment_id}\n", encoding="utf-8")
            emitter.out(json.dumps({"event": event.to_dict()}, sort_keys=True)
                  if args.json else f"{event.kind} {event.comment_id} {event.author}: {event.body}")
            return exits.OK

        from ..runtime.github_authority import COORDINATOR
        from ..runtime.quick_chat import (claim_coordinator, render_coordinator_prompt,
                                         render_worker_prompt, take_over)

        binding = _chat_binding(args)
        authority = _chat_authority(args)
        operation_id = args.operation_id or args.holder
        if args.chat_command == "start":
            generation = authority.generation(binding.thread.name)
            lease = authority.claim(binding.thread.name, args.holder, operation_id,
                                    expected_generation=generation)
            payload = {"thread": binding.identity, "repo_id": binding.thread.repo_id,
                       "issue": binding.thread.issue, "seat": "worker",
                       "holder": lease.holder, "generation": lease.generation,
                       "prompt": render_worker_prompt(thread=binding.thread, run=binding.route.run,
                                                      board=binding.route.board)}
        elif args.chat_command == "attach":
            generation = (args.expected_generation if args.expected_generation is not None
                          else authority.generation(binding.thread.name, scope=COORDINATOR))
            lease = claim_coordinator(binding, authority, holder=args.holder,
                                      operation_id=operation_id,
                                      expected_generation=generation)
            payload = {"thread": binding.identity, "repo_id": binding.thread.repo_id,
                       "issue": binding.thread.issue, "seat": "coordinator",
                       "holder": lease.holder, "generation": lease.generation,
                       "prompt": render_coordinator_prompt(thread=binding.thread)}
        else:  # take-over
            lease = take_over(binding, authority, holder=args.holder, operation_id=operation_id,
                              expected_generation=args.expected_generation)
            payload = {"thread": binding.identity, "repo_id": binding.thread.repo_id,
                       "issue": binding.thread.issue, "seat": "coordinator",
                       "holder": lease.holder, "generation": lease.generation,
                       "predecessor": lease.predecessor,
                       "prompt": render_coordinator_prompt(thread=binding.thread)}
        if args.json:
            emitter.out(json.dumps(payload, sort_keys=True))
        else:
            emitter.out(f"{payload['seat']} seat {payload['thread']}: {payload['holder']} "
                  f"generation {payload['generation']}")
            emitter.out(payload["prompt"])
        return exits.OK
    except (OSError, ValueError, RuntimeError) as exc:
        emitter.err(f"otto chat: {exc}")
        return exits.FAILURE


# --------------------------------------------------------------------------- #
# the cli stratum's one output surface (injected; this module never imports it)
# --------------------------------------------------------------------------- #
#: ``otto.cli.emitter`` — the one home for the CLI's stdout/stderr writes (P3-2).
#: §2 lets ``bootstrap`` import ``core``/``workspace``/``engine``/``adapters`` and
#: the packs, but nothing may import ``cli/``, so the port arrives by
#: registration: ``otto.cli`` calls :func:`wire` as it imports this module.
emitter = None


def wire(output) -> None:
    """Declare the ``cli`` stratum's one output surface for these use cases."""
    global emitter
    emitter = output
