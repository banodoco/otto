# Into the Minkhole

**Status:** active

**Series:** astrid-explainers

**Channels:** astrid-youtube, astrid-x

**Owner:** POM

## Brief

- **For:** filmmakers and developers curious what an agent can do with creative tools; we want them to install Astrid and try reworking a scene of their own. See [strategy](../../strategy.md).
- **The one idea:** you can rework an existing film scene end to end just by giving an open-source agent direction and feedback, using a pack built for Astrid (Retake).
- **Length and format:** a casual developer demo, then the finished short, then a brief explanation of Astrid; under three minutes, per the series.
- **Voice:** the presenter (developer demo), then the short's own cast.

[Script](script.md) · [Direction](direction.md)

Channels are proposed, not agreed. No post is approved.

## Where it stands

Direction and high-level progress for the whole piece. The detailed work lives where it is done (Astrid, the packs, the release board); link to it rather than copying it here.

| Track | State (4 Dec 2026) | Where the work lives |
| --- | --- | --- |
| Explainer presentation | v38 offline animatic of the presenter, agent chat and demonstration; the demonstration is illustrative until real captures replace it. Rebuilt as a native Astrid timeline (137.67 s) with a placeholder shot-recipe strip at the reveal | [v17 source and V38 notes](v17/V38-CONTINUATION.md) · [Astrid timeline](../../resources/video/examples/into-the-minkhole/README.md) |
| Retake process (one part of building the process) | First manual pass done. Produced the Retake skill in Astrid's `h3_av` pack (stages: setup, story, previs, shots, materials, voice, takes, finish), a working direction for the short, and fixes and issues for Astrid. Not a finished film. Waiting to be merged in Release 16. | [Retake skill (branch)](https://github.com/banodoco/astrid-agent/tree/claude/vibrant-noether-us2vx6/astrid/packs/h3_av/docs/retake) · [Release 16 board](https://github.com/banodoco/astrid-dev/issues/2030) |
| The short film | Not started. To be made in Astrid by the open-source agent following the finished process, and captured for the demonstration | — |

Other tracks are added here as they start.

## Next action

Finish building the process, then run the film with the open-source agent in Astrid and capture the run. When a cut is ready, propose the first post (astrid-youtube) for the owner's approval. Owner: POM.

## Posts

| Channel | Planned | Status | Approved by | Link |
| --- | --- | --- | --- | --- |
| astrid-youtube | TBD | draft | — | — |
| astrid-x | TBD | draft | — | — |

## Making it

Follow the [video production guide](../../templates/video-production/README.md). Keep small stills in `assets/`; link renders, audio and other large media.

- **The explainer animatic** is built in this folder, one subfolder per revision. The current one is [v17](v17/README.md) (latest cut v38, [pack lock](v17/PACK.md)); it uses the common Astrid Video pack renderer.
- **The short film** is made in Astrid with the Retake process, not in this repository. Link its Astrid project, approved cut and sources here when the real run starts.

### Earlier revisions

Kept as immutable baselines, not the current render path.

| Folder | What it is |
| --- | --- |
| [v05](v05/README.md) | First sample builder, its pack references and how to reproduce it |
| [v10](v10/README.md), [v12](v12/README.md) | Later animatic builds |
| [v13](v13/README.md) | Animatic build rendered by the `minkhole-v13-render` workflow |
