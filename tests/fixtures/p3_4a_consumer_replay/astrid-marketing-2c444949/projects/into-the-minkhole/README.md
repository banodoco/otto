# Into the Minkhole

**Status:** active

**Series:** astrid-explainers

**Channels:** astrid-youtube, astrid-x

**Owner:** POM

**Script:** [into-the-minkhole.md](../into-the-minkhole.md) (kept beside this folder; its path is stable)

The first piece in [Astrid explainers](../../series/astrid-explainers/README.md): a casual developer demo that reworks a scene from The Matrix by giving direction and feedback to Astrid, followed by the finished short and a brief explanation of Astrid. Channels are proposed, not agreed. No post is approved.

## Posts

| Channel | Planned | Status | Approved by | Link |
| --- | --- | --- | --- | --- |
| astrid-youtube | TBD | draft | — | — |
| astrid-x | TBD | draft | — | — |

## Current revision

[v17 source, scene specifications, pack pin and reproduction instructions](v17/README.md). [Pack lock](v17/PACK.md). [Production script](../into-the-minkhole.md). [General video production template](../../templates/video-production/README.md).

The v17 preview uses the common pack renderer, rather than project-specific transition code. The v05 sample and older revision directories below remain historical baselines, not the current render path.

## Historical pack references and authoring entrypoints (v05–v10)

- [Astrid Video Pack — draft PR #2](https://github.com/banodoco/poms_packs/pull/2); [immutable v0.14 source](https://github.com/banodoco/poms_packs/tree/0d25d41821e02d26314277813e947f2d926b8f31/astrid_video). This is the authoring/animation pack for the explainer, not the scene-retake pack. The exact pack used by the v05 builder is the v0.15 ZIP in the source bundle; its digest is in [resources.sha256](resources.sha256). The remote PR is not an interchangeable replacement.
- [Retake / scene-remix pack registry location](https://github.com/banodoco/poms_packs/tree/main): intended production pack for the remixed film. Retake is a working name; a dedicated published pack path, source revision, and bundled availability have not been verified. Do not substitute the Video Pack for it or invent a pack ID.
- Existing related production capabilities: [editorial](https://github.com/banodoco/poms_packs/tree/main/editorial) and [video_editing](https://github.com/banodoco/poms_packs/tree/main/video_editing). These are references, not proof of the specific Retake workflow.

## Historical v05 authoring notes

Treat [the current script](../into-the-minkhole.md) as the canonical creative brief; retain the v05 builder and specifications as an immutable baseline. Use the video pack's directing skill, composition/choreography, mink performance, agent activity and timeline authoring guidance from the exact v0.15 archive. Create a new version of the sample with separate narration cues, scene/composition specs, source media, editable sound and render output. The authoring sequence is:

1. Record scratch narration from the current script, timing each visual beat to the speech and the three-options dialogue.
2. Start with the fixed central scene and five progressive inputs; transition to workflow complexity, collapse into the two-message exchange, and use the mink handoff to enter the demonstration.
3. Assemble and briefly play the rough cut; dispatch individual shots and sound to generation approaches, return improved material to tracks above the existing rough edit, and show variants and selective revision.
4. Use actual production evidence for workflow/shot outputs and feedback when available; otherwise explicitly mark illustrations as mock-ups. Do not imply a native render or completed Retake execution.
5. Play the finished short once available, then use the current community-platform closing. Keep the current script separate from any older recorded narration.

Prefer existing effects and authoring skills; add only missing primitives required by the new sequence. The existing sample builder is the historical v05 baseline, not an automatic Markdown-to-film compiler. Use v17 for the latest rendered offline preview.

## Reproduce the existing sample

1. Obtain the original conversation attachment `Into_the_Minkhole_Opening_Source_v05.zip` (SHA-256 `844e186df00cabb7afa31ad249a94f2d5d6f77056a40e3c60d0ef99978d55e28`). Extract it into this directory. Verify [source checksums](resources.sha256) before editing. The archive includes the exact v0.15 pack, source images, earlier work/payoff videos, authored specs and separate narration/Foley stems.
2. Install Python with Pillow, NumPy, SciPy and OpenCV, Node, FFmpeg, eSpeak and DejaVu system fonts. Run `python build_sample.py`. The script extracts the included pack, generates scratch speech, authors the composition, invokes its offline preview renderer and assembles the narrated MP4.
3. Inspect the rendered picture and sound. Preserve earlier samples and edit the source rather than overwrite the production script with the older narration.

## Historical v05 resource custody

The source bundle is preserved in the project conversation. Binary assets, the pack ZIP, and audio/video are **not uploaded into this Git repository**: local Git transport failed DNS and the repository connector cannot directly ingest the local archive. The manifest records their exact identities rather than creating placeholder files or claiming the repository is self-contained. The reusable pack lives in [Pom's Packs](https://github.com/banodoco/poms_packs/pull/2); that PR was previously v0.14, so do not substitute its source for the exact v0.15 archive without verifying identity. The source code and script in this directory are already committed.

This is an offline animatic with illustrated Matrix placeholders, illustrative workflow diagrams and system narration. It is not an Astrid native export or proof of real generation. Confirm production evidence and source-media rights before public delivery.
