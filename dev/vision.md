# Vision

Anyone can start an agentic workspace in one step and run it with people and agents, with its structure declared rather than coded, and every improvement to Otto reaching every workspace by a pin bump.

## What Otto is, and what it is not

Otto is **how any workspace works**: the structure every workspace shares, and the machinery that runs it. A workspace is **what one organisation does** with that structure.

| Otto owns | Each workspace owns |
|---|---|
| The record kinds and how they relate (vision, gap, project, release, lane, task) | Its vision, strategy, product and the records it fills in |
| The operating contract, the default settings, and the generic roles and workstreams | Its setting values, its local laws, and the roles and workstreams only it needs |
| The mechanisms: checks, views, skills, transitions, templates, agent tests | Its named local rules and the configuration that calls those mechanisms |
| The design principles and the method for improving guidance | Its own failures and examples, kept as overlays that link up to Otto's rule |
| Nothing about any one organisation's product, people, names or accounts | Its hosts, accounts, channels and anything else specific to it |

The boundary has one test: would a new `otto new` workspace that has never seen this organisation need it? If so, it belongs in Otto. If not, it stays in the workspace. If both, the mechanism goes in Otto and the policy stays local. The [layer rule](../guidance/workstreams/improve.md#which-layer-otto-or-the-workspace) applies this test to every change. A workspace never keeps a copy of anything Otto owns.

## How we recognise progress

- A new workspace, made with `otto new`, is useful within its first hour: a stand-up interview, a first project and a fresh agent who can pick it up from the files alone.
- Real workspaces (astrid-dev, Astrid Marketing, this one) need no local Python for the things Otto claims to cover.
- A change to Otto's guidance, checks or engine reaches those workspaces by bumping one pin.
- astrid-dev, Otto's largest consumer, keeps only what is its own: every generic rule, procedure, template and script it once carried is deleted, and it runs on a released Otto package.

## Constraints

- Python standard library only; no services.
- Otto grants no authority: approval to publish, spend, contact or merge stays with people.

## Gaps

None recorded yet. Friction from the first workspaces is in issues #37 to #42 on banodoco/otto; triage turns a concrete one into a gap.
