# Astrid Marketing: observed organisation-design friction

This is evidence from the owner's actual 4 December 2026 conversation and the resulting repository changes, not a proposed mandatory sequence for other users.

| What we were trying to do | What became clear | Repository evidence |
| --- | --- | --- |
| Plan a three-week film campaign and its first video | Campaign and series answer different questions; publication destinations are independent | [Campaign and first piece, PR #10](https://github.com/banodoco/astrid-marketing/pull/10) |
| Coordinate the film and app introduction | Different productions can reuse the same editable source, not duplicate it | [App introduction and resource book, PR #12](https://github.com/banodoco/astrid-marketing/pull/12) |
| Show a creative work and explain its making | One production can yield multiple independently published outputs; the audience's primary reason to watch defines the series | [Creative Journey, PR #13](https://github.com/banodoco/astrid-marketing/pull/13) |
| Distinguish editorial format from production files and tools | Narrative guidance, project structure and creative capabilities are different responsibilities; no new framework was needed | [Series definitions](https://github.com/banodoco/astrid-marketing/blob/125af29ae75d335d768ecdf91366eb780da785fa/series/README.md), [production guide](https://github.com/banodoco/astrid-marketing/blob/125af29ae75d335d768ecdf91366eb780da785fa/templates/video-production/README.md) |
| Decide how the owner wants to work with agents | Strategist plus director was too many levels; a single Producer lacked a distinct strategic interface. The owner chose Studio Lead → Producers → Artists with direct feedback permitted | [Studio map](https://github.com/banodoco/astrid-marketing/blob/125af29ae75d335d768ecdf91366eb780da785fa/agent/studio.md), [PR #14](https://github.com/banodoco/astrid-marketing/pull/14) |

The structure emerged through concrete examples, alternatives and decisions about the owner's interface and delegation. It did not emerge from a predefined hierarchy. The problem for Otto is to guide that discovery more efficiently while still allowing a much simpler or different structure. See [#104](https://github.com/banodoco/otto/issues/104) and prior [#37](https://github.com/banodoco/otto/issues/37).
