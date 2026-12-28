# Astrid extension showcase

**Status:** paused

**Series:** —

**Channels:** —

Not in a series yet: the owner has not decided which series, if any, it belongs to. Status was set to paused when this workspace was set up; the owner should confirm it.

The [importable showcase](importable/README.md) runs the real Astrid App. Its local launcher defaults to the 728-frame Lantern Valley showcase and accepts `--demo passing-shapes` to select a different workspace and storyboard.

[Astrid Video authoring skill](https://github.com/banodoco/poms_packs/blob/main/astrid_video/docs/skills/demonstrating-astrid-app/SKILL.md) · [Importable App host reference](https://github.com/banodoco/poms_packs/blob/main/astrid_video/docs/references/importable-app-demo-host.md)

## Retained source

- `project.json`: the archived nine-example storyboard used by the original prototype tests. The active demo definitions live in `importable/demos/`.
- `src/director.js`: historical standalone prototype director with pure frame sampling, view destinations, easing, source clock and anchor snapshots. Its hard-coded mock layout rectangles are **not** native App coordinates or acceptance criteria; replace them with actual host measurements.
- `src/shared/scene/primitives.js`: archived transpiled copy of the shared pack primitives, solely to reproduce the historical unit tests without dependencies. Its owner is the pack's `shared/scene/primitives.ts`; use that owner in the new integration.
- `tests/director.test.js` and `package.json`: the five original focused tests; run `npm test` with Node.
- `evidence/prototype-summary.json`: scope, original artifact hashes, and limits.

This is the portable authoring checkpoint, not a complete runnable UI prototype. The full previous source ZIP, offline HTML and MP4 remain attachments in the original ChatGPT conversation, not Git objects in this commit. The prototype-only shell/module styling, generated fixture binaries, and capture driver were not transferred. The source-media URL in project.json describes the original fixture, not a file available in this checkout; choose actual prepared project media for native capture.

## Creative brief

One continuous workspace. Establish the ordinary editor, then nine short beats: transcript panel, 3D controls, colour looks; transcript lane, beat map, motion lane; A/B compare, variant grid, object tracking. Each beat: 12 transition frames and 60 settled frames at 24 fps. Pull back to several customizations together. Use a restrained header outside the app, moving spotlight borrowed from the onboarding tour, smooth focus and layout transitions, and sparse Astrid pixel accents. Never obscure the actual UI. The editor media and timeline identities persist through every beat.

## Posts

No posts planned. Add a row per post once channels are chosen; each post needs the owner's approval of that exact post.

| Channel | Planned | Status | Approved by | Link |
| --- | --- | --- | --- | --- |
