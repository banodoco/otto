---
description: The design principles behind every Otto workspace, its records, checks and roles.
---

# Design principles

> **Make good contributions easy, poor decisions difficult, and results independently verifiable, with the least machinery necessary.**

These are the reasons behind the [operating contract](operating-contract.md), the roles and the workstreams. Use them when a rule does not cover the case in front of you, and when you design a workspace's own records, groupings or checks. Cite a principle by name; the numbers stay stable. A workspace can record the failures that taught it each principle in its own overlay. It links here rather than restating the principles.

## The principles

1. **One way in.** Every contribution starts at the workspace's front door (`agent/start.md`), which routes each stage to one workstream. A workstream deepens a stage; it never starts a second process.
2. **One home per fact.** Write each rule or fact once, in its home. Elsewhere, link to it, or generate it into a marked region that is never read back as a source. Links between records point one way, and views list the reverse. Code reads the workspace's structure from its configuration (`otto.toml`), never from literal paths. *Check:* `generated-views`, `markdown-links`, `link-anchors`.
3. **Rigor in proportion.** Scale the route, design challenge and review to uncertainty, impact, cost and irreversibility, and review what later work builds on.
4. **Read before building.** Trace existing behaviour and prior work before replacing or adding; keep what works.
5. **One owner, one accountable agent.** A project names its owner once, on its plan's `**Owner:**` line. A run names one accountable agent once, in its `Run start`. Others propose changes by pull request; the owner or the agent running the project merges. Ownership is accountability, not permission.
6. **Evidence for the exact claim.** A result names its candidate, command, environment and observed outcome. It tests the path users take. An interrupted run is no result.
7. **Checks see structure; people decide.** A check validates what it can see and fails when unsure. Whether evidence proves a claim is a reviewer's call. Claiming, scoping, authorizing, merging, completing and publishing are separate decisions. Each needs the owner's own message or a recorded standing go; one standing approval may cover several steps it names, and recording an outcome is not a decision.
8. **Subtract before adding.** Change the system only for a recorded failure: fix it at its home, and prefer removing or reusing. Add a state, document, record kind, grouping, role or check only when it removes ambiguity. Each one must earn its place: by making a check fail, by answering a question you would otherwise answer by hand, or by giving new work its starting shape.
9. **One word per thing.** Each term has one sense, defined once in the [glossary](glossary.md). Two needed senses become two terms. A workspace may rename a term, but it keeps one sense for each word.
10. **State outlives the session.** What the next agent needs to resume lives in a committed file or a durable scheduled task, never only in a session or on one machine.
11. **Test instructions like code.** A role, workstream, start message or brief is proved the way code is: by a fresh session given only what that role receives. Declared agent tests say what it must and must not do. A cheap actor plays it, a judge checks the report, and the owner reads what it would actually do. *Check:* `otto agent-test`.
