# Tasks — Organisation templates

[Plan](plan.md) · [Inputs](inputs.md)

Draft cards. Before dispatch, pin exact inputs, reserve paths and agree proof and authority. TM-1 sets the final card boundaries.

**Task ids:** TM-1 to TM-8, RS1 and R.

**Critical path:** TM-1 → RS1 → TM-2 → TM-3 → TM-4 → TM-7 → R → TM-8. TM-2 onwards also wait on declared workspace shapes R.

**Test inventory:**
- Otto's template, starter, skills-document and view tests;
- Astrid Marketing's tests.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| TM-1 Template model, empty base, inheritance and upgrade contract, agreed with the Foundation template owner | S | — | Read-only; current template loader, starter and Foundation guidance; astrid-dev and Marketing templates as witnesses | Recorded contract: manifest fields, what "empty" keeps, pinning, overrides, upgrade preview | [ ] |
| RS1 Review TM-1, one round | S | TM-1 | Read-only | Independent verdict and dispositions | [ ] |
| TM-2 Organisation template catalogue and `otto new --template`; empty default; fix the unread template copy | X | RS1 | `otto/cli.py`, `otto/templates.py`, starter | Empty default; each catalogue entry installs and passes `otto check` | [ ] |
| TM-3 Record templates for any kind, manifests naming kind, documents, workstream, commands and checks | X | TM-2 | Template loader; declared kinds | A piece, gap and release template load and are checked; a missing workstream or command is refused at its line | [ ] |
| TM-4 Inheritance by pinned version, overrides by declaration, `otto upgrade` preview and apply | X | TM-3 | Config, templates, CLI | Upgrade across two template versions keeps overrides; preview lists every change; nothing is copied | [ ] |
| TM-5 Generated guidance links, `extends`, structural workstream discovery, one sense-check workstream | X | TM-3 | `otto/skills/documents.py`, `otto/views.py`, guidance | Reverse links and role lists generated; an `extends` chain resolves; no `guidance` special case | [ ] |
| TM-6 Templates from an outside repository at a pinned commit | X | TM-4 | Template sources | An outside template installs and upgrades like a catalogue one; an unpinned source is refused | [ ] |
| TM-7 The marketing template; Astrid Marketing moves onto it | X | TM-4, TM-5 | Declarations and guidance only; waits for declared workspace shapes DS-9 | Marketing's checks and views unchanged on the template; tested revert | [ ] |
| R Final review, one round, then the owner's release | S | TM-6, TM-7 | Read-only, then release | Verdict, package identity, receipt | [ ] |
| TM-8 Rehearsal: a fresh marketing workspace runs one production and survives an upgrade | X | R | No file from Astrid Marketing | Production recorded; upgrade keeps overrides; every needed outside file recorded as a failure | [ ] |
