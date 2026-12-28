# Otto

A short illustrated introduction to [Otto](../README.md). One little org has to get people across a river *and* leave room for boats. Watch who notices the missing requirement, what the owner approves, and how the next builders start their work.

The website runs from static files. It asks for no account, reads no workspace data and sends nothing to an agent. The GitHub panel gives the visitor text they can choose to copy. Its links lead to the real guides, examples and templates. The earlier game-era site remains a [separate build](pixel/README.md).

## Start here

Use Node.js 22.12 or later and npm in this directory.

```sh
npm ci
npm run dev -- --port 4250
```

Open [the introduction](http://localhost:4250/). Scroll, swipe or pick one of the six chapter marks. The arrow keys, Page Up, Page Down, Space and Shift+Space move through the story. Home and End take you to the bookends. Select the Otto logo to go back to the start. On a touchscreen, hold a drawing halfway through a turn or drag it back to keep your place. The first light movement of a trackpad previews the turn. A reversal retraces the same motion. An explicit choice goes straight to the requested page.

| Chapter | Try this |
| --- | --- |
| [Build orgs of AI agents](http://localhost:4250/#org) | Let the newcomer land. Tap the dotted lines once the org forms, or follow the red envelope. |
| [Capture your vision](http://localhost:4250/#intent) | Wait for the question from the floor. Toot the tug’s whistle. |
| [Organize your agents](http://localhost:4250/#action) | Pluck the tape while the reviewer writes. |
| [Review the work](http://localhost:4250/#review) | Watch the walker and the tug. Tap the bridge to try the crossing again. |
| [Improve the system](http://localhost:4250/#improve) | Follow the owner to the guide. Try a different boat at the drawing board. |
| [Build the world of orgs](http://localhost:4250/#world) | Visit the port, the workshop and the railway. Each tries the measurement in a different way. |

Hover or tap the characters. Tab reaches each chapter’s main actions. Escape pauses or resumes the drawings on the homepage. While paused, subsequent chapters use their key drawings. The site honors reduced motion and includes an [illustrated article](http://localhost:4250/?read) that also works with JavaScript disabled.

“Runs entirely on GitHub” opens the same desk at either end. “Free + open source” links to Otto’s MIT license. Files hold the plan and the working agreements. Issues carry handoffs. Checks run on pull requests. The reader chooses where agents run and arranges check-ins on that host. Agents can propose changes for review. The Astrid Marketing source workspace is private. The public plan and template give readers a usable route without access.

## How it works

The [guide](http://localhost:4250/how-it-works/) uses native scrolling. Give Gold a coffee break or replay the pencil handoff by tapping Blue. Follow the links into [Port Minnow](port-minnow/README.md). The names `ingest.md` and `digest.md` belong to this fictional org. The setup in [Otto Dev](https://github.com/banodoco/otto/blob/main/dev/agent/shared/workstreams/triage.md) calls the corresponding workstream triage.

The same files provide the formatted text, raw Markdown, configuration and ZIP. With Otto installed, run `cd port-minnow && otto check` to validate the example. We tested the configuration with Otto 0.5.0 and 0.6.0. Version 0.3.1 predates the field declarations it uses. No GitHub connection is needed. Link directly to any open file or to [Astrid Marketing](http://localhost:4250/how-it-works/#astrid-marketing), [Astrid Dev](http://localhost:4250/how-it-works/#astrid-dev) and [Otto Dev](http://localhost:4250/how-it-works/#otto-dev).

## Build and verify

```sh
npm run build
npm run preview
npm test
npm run standalone
```

Ship the contents of `dist/`. Paths are relative, including under a nested directory. Serve the JS bundle as a module. The pre-renderer can use a same-origin worker. The standalone command bundles both pages and also writes `artifacts/Otto.html` with the book, type and drawings embedded, and `artifacts/Otto-reading.html` for script-free reading. External source links require a connection.

The browser checks use a local Chromium executable at `/usr/bin/chromium`. Set `CHROMIUM` to another path when needed. Install Playwright’s Firefox and WebKit browsers and their platform dependencies to run the cross-engine suite. Run the following from this directory after building.

```sh
npm run engines
node qa/layout.mjs
node qa/guide-layout.mjs
node qa/focus.mjs
node qa/startup.mjs
npm run measure
```

- `npm test` exercises actor timing, disappearing notes, navigation, held and canceled drags, gesture tails, keyboard focus, interactions, touch, modal prompts, reduced motion and fallbacks.
- `npm run measure` records real browser frame intervals, draw times, long tasks and layout shifts. `qa/startup.mjs` measures a cold load and the first turn. `SYNC=1` tests the path without background preparation. Fast gestures can use a smaller canvas while the crew runs, the bridge goes up or the harbor opens. Other turns can adapt when frames run long. The final pose always uses the full drawing resolution.
- For rendering receipts use `VIEW=1440x900 FPS=30 npm run film`. Add `MODE=cuts` for all five turns in both directions. Use `npm run film:guide` for the separate scrolling guide. The film steps the actual page clock for each captured frame. Use the timing tests for performance.
- `npm run posters` refreshes the sixteen WebP prints from the drawing code. Run it before a release if a key drawing changes, then rebuild.

## Working on the book

[Direction](design/DIRECTION.md), [the guide](design/HOW.md) and [review decisions](design/REVIEWS.md) explain the narrative and the tradeoffs. The illustrations are drawn in JavaScript. The canvas uses 1000 by 800 paper coordinates, with four main parts.

- `src/ink/scenes/` contains the six casts, poses and local actions. The renderer reuses scenery and textures while animating the eyes, feet, hands, props and water.
- `src/ink/turns/` moves the same cast and props between scenes. The keyboard timing and the moment each drawing comes alive are in `src/ink/timing.js`. Touch and wheel gestures use `src/ink/drive.js` to move through the same poses.
- `src/ink/main.js` owns the clock, input, accessible action targets and per-visit state. The HTML holds all editorial text and links. `src/directory.js` handles prompts, copying and focus in the GitHub panel.
- `src/how/` draws and operates the desk, the file reader and three example orgs. `press.mjs` prints the example and bundles the ZIP at build time.

With the dev server on port 4250, use [the stage](http://localhost:4250/qa/studio.html?scene=plan&t=2.28) to inspect a pose or [the join](http://localhost:4250/qa/connection.html?name=map&u=.75) to inspect a turn. In the console `render(2.4)` seeks to seconds on the stage. On the join, `render(.6)` seeks to a fraction of the turn. Add `&back&high=19` for a return from a long visit. The QA tools write to `artifacts/` by default. They stay out of the public build.
