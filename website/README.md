# Otto

A short, interactive introduction to [Otto](https://github.com/banodoco/otto). One team starts as six pixel characters and ends up as one district of a busy planet. The landing page is a static site. It does not create workspaces, connect to GitHub accounts or run agents.

## Run locally

Use Node.js 22.12 or newer and npm in this directory.

```sh
npm ci
npm run dev -- --port 3030
```

Open [the introduction](http://localhost:3030). Scroll or use the five level links. Try shuffling the team, following the agents with your pointer and opening each example. Escape dismisses an example. The play control and the system setting for reduced motion both work. Each chapter accepts a direct link.

| Link | What to look for |
| --- | --- |
| [Team](http://localhost:3030/#team) | The same six pieces can form different teams. Mint nearly fits, turns the wrong way and earns a few looks. Scroll or tap the piece to complete the square. |
| [Why](http://localhost:3030/#intent) | A new agent can start with the owner's goal, obstacle and constraint. A courier carries the goal across a bridge. |
| [Handoff](http://localhost:3030/#work) | Three settlements send requests to one reviewer. The delay becomes visible. |
| [Trial](http://localhost:3030/#vision) | A pull request proposes a backup. Try it once to build the new route and inspect the resulting record. |
| [World](http://localhost:3030/#world) | Follow the courier along the highway into orbit. Tap a district to send a reply. |

The sign-in problem, queue and 42-minute result form a single illustrative case. Skipping the trial preserves the unapproved version of the crossing. The real improvement example in the last dialog links to Otto's own development record. The planet illustrates an ambition for many teams. The number of modeled blocks is independent of supported capacity.

## Build and verification

```sh
npm run build
npm test
npm run measure
npm run standalone
```

Serve the contents of `dist/` at the root of any static host. The last command also produces `artifacts/Otto.html`, a larger single file containing its own fonts, images, script and styles. Only the links to the repository require a connection.

The checks use Playwright with the system Chromium at `/usr/bin/chromium`, a path in `CHROMIUM` or the Playwright browser. Install the latter with `npx playwright install chromium` if necessary. The tests start their own local preview and check all five levels, the actual canvas, delayed textures, outages, resize, small screens, keyboard navigation, dialogs and pause. The measurement samples animation frame callbacks on a scripted scroll without an encoder. This can vary with CPU and graphics hardware.

With the server running on port 3030, use the additional tools below. Set `URL` to test a different address and `OUT` to change the artifact directory.

- `node qa/shots.mjs` takes resting frames.
- `node qa/engines.mjs` exercises the desktop journey and reduced-motion phone controls in WebKit and Firefox. Install the two Playwright engines first with `npx playwright install webkit firefox`. Set `ENGINES=webkit` or `ENGINES=firefox` to run a single engine.
- `node qa/record.mjs` records real-time desktop and phone walks, including the return. This needs Playwright's FFmpeg component. Use `VIEW=desktop` or `VIEW=phone` for one. Add `SKIP_TRIAL=1` for a trip without the backup reviewer.
- `node qa/film.mjs` captures the browser on a fixed clock for a smooth silent walkthrough. It requires system FFmpeg with libx264. Use `PHONE=1` for the portrait version. The desktop film opens the alternative formation and the phone film closes the original gap directly.
- `node qa/sequence.mjs` makes a contact sheet from the two films. Run both captures first and use the same output directory.

## How the illustration works

The same six entries in `src/pieces.json` define the pixel characters and their 3D counterparts. The first mountain landscape and final starfield are procedural. Four scenic backgrounds were made with image generation. The foreground actors, island, station, city and planet were modeled in Blender and lit offline. Every rendered asset needed to run the site is included. A 55 KB WebP packs small copies of the worlds and characters. The browser can start drawing the active chapter while it fetches the detailed textures. At full resolution the actors, roads and eyes remain live on the canvas.

| Source | What it controls |
| --- | --- |
| `src/main.js` and `src/example.js` | Native scroll positions, direct links, keyboard focus, motion preference, on-demand textures, the local trial and history-aware dialogs |
| `src/board.js`, `src/opening.js` and `src/unfold.js` | The misstep, alternate organizations, five-by-five tiling, camera pitch and six individual turns into depth |
| `src/cast.js`, `src/actors.js` and `src/ascent.js` | Camera framing, eyes, delivery, outlying settlements, jumps and the review queue |
| `src/city.js` | Rising elevators, changing materials, expressways and the proposed and approved routes |
| `src/crossing.js` | A perspective street camera, the moving bridge span and the change to the coordinate system of the amber highway |
| `src/planet.js` | Twelve planes of depth, live routes and replies across six districts. The model contains 6,834 raised blocks, 3,977 on the facing hemisphere. |

### Optional art rebuild

Use Blender 4.3 with NumPy, Pillow and SciPy available to its Python interpreter, plus ImageMagick. Run from this directory. The dedicated atlas commands produce both display sizes. Run the last script after all renders are ready. It makes smaller versions and packs the progressive preview.

```sh
blender -b -t 2 -P art/pieces.py -- 2 3 4
blender -b -t 2 -P art/island.py
blender -b -t 2 -P art/island.py -- --dry
blender -b -t 2 -P art/island.py -- --neighbors
blender -b -t 2 -P art/reactor.py
blender -b -t 2 -P art/arcology.py
blender -b -t 2 -P art/arcology.py -- --layers
blender -b -t 2 -P art/planet.py
blender -b -t 2 -P art/planet.py -- close
bash art/responsive.sh
```

All fonts are local. Jersey 10, IBM Plex Mono, Space Grotesk and Inter are supplied via Fontsource under their [font licenses](public/licenses/).

See the [intent and storyboard](design/PLAN.md) and [reviews](design/REVIEW.md) for the reasoning and the source material behind the copy.
