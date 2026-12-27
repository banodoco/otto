# Otto

A short, interactive introduction to [Otto](https://github.com/banodoco/otto). One team starts as six pixel characters and ends up as one district of a busy planet. The landing page is a static site. It does not create workspaces, connect to GitHub accounts or run agents.

## Run locally

Use Node.js 22.12 or newer and npm in this directory.

```sh
npm ci
npm run dev -- --port 3030
```

Open [the introduction](http://localhost:3030). Scroll or use the five level links. Try shuffling the team and tapping Mint. The team passes a request down the chart. Each branch replies in turn. On the planet, pick a district and look for the pair of agents on its roof. With the globe in focus, the left and right arrow keys move between districts. Enter sends the review guide. The Examples menu opens from the header or the ending. Escape dismisses it.

Pause holds the current frame. The next chapter shows a still of its central action. The same stills appear when the system requests reduced motion. In the last one, the travelers stand together on the new span in front of the planet. You can still distribute the guide. Each district you choose shows its new review in a stationary pose. In this mode, Page Up, Page Down, Space and Shift+Space move one chapter at a time. Each chapter accepts a direct link.

| Chapter | What to watch for |
| --- | --- |
| [Team](http://localhost:3030/#team) | The same six pieces can form different teams. Mint nearly fits, turns the wrong way and earns a few looks. Scroll or tap the piece to complete the square. |
| [Intent](http://localhost:3030/#intent) | Six agents gather around a shared vision. “Let both teams cross.” A Git branch gives way to a drawing in `vision.md`. Rose arrives late but reads the same plan. |
| [Handoff](http://localhost:3030/#work) | Rose asks for a review. Violet opens the change, compares the diff with the plan and replies, “Both can cross.” |
| [Workflow](http://localhost:3030/#vision) | A project file comes back with a broken link. Rose repairs it. The check runs again. The first team leaves `review.md` at the checkpoint. A new pair follows the guide to review a change. |
| [World](http://localhost:3030/#world) | Sunny and Rose compare the plan and cross to opposite banks. The camera pulls back to reveal six districts. Send a team the guide by pointer, touch or keyboard. A new review checkpoint opens on its roof. The other teams carry on as before. |

The drawings and conversation illustrate the process. The Examples links point to real repositories and templates. Under Otto Dev, [Read a review](https://github.com/banodoco/otto/blob/main/dev/projects/release-lane-delivery/evidence/r-review.md) follows two blockers through fixes and acceptance. Astrid Marketing requires access and has a public plan and template alongside it. The site does not read any workspace data. The planet illustrates an ambition for many teams. Its block count is independent of supported capacity.

## Build and verification

```sh
npm run build
npm test
npm run measure
node qa/startup.mjs
npm run standalone
```

Serve the contents of `dist/` at the root of a static host or in a subdirectory, retaining the relative paths. The last command also produces two self-contained documents. Only the GitHub destinations require a connection.

- `artifacts/Otto.html` includes the full interactive story, with the animation, fonts and art embedded.
- `artifacts/Otto-reading.html` is a short illustrated page with the same five scenes, image descriptions and links. It contains no scripts. This layout also appears automatically when the main site loads with JavaScript disabled or the browser cannot download the renderer.

The checks use Playwright with the system Chromium at `/usr/bin/chromium`, a path in `CHROMIUM` or the Playwright browser. Install the latter with `npx playwright install chromium` if necessary. The tests start their own local preview and check all five levels, the actual canvas, delayed textures, outages, resize, small screens, keyboard navigation, the example links, pause, initial artwork before JavaScript, and matching stills for three different ways of disabling motion.

`npm run measure` samples animation frame callbacks on a scripted scroll without a video encoder. `node qa/startup.mjs` measures first paint, layout shifts and the time until Shuffle works. It starts three cold visits per size, throttles the connection to 1.6 Mbit/s with 150 ms latency and slows the CPU fourfold for the phone. For a different server or sample count, use `URL=http://localhost:3030/ RUNS=5 node qa/startup.mjs`. Hardware, compression and cache settings affect these results. See the [measurements](design/FEATURE-REVIEWS.md#performance) for the test conditions.

With the server running on port 3030, use the additional tools below. Set `URL` to test a different address and `OUT` to change the artifact directory.

- `node qa/shots.mjs` takes resting frames. Use `STILLS=1 DPR=2 node qa/shots.mjs` for the ten high-resolution reduced-motion illustrations.
- `node qa/engines.mjs` exercises the desktop journey and reduced-motion phone controls in WebKit and Firefox. Install the two Playwright engines first with `npx playwright install webkit firefox`. Set `ENGINES=webkit`, `ENGINES=firefox` or `ENGINES=chromium` to run a single engine. Use `URL=file:///absolute/path/to/Otto.html` for the offline version.
- `node qa/record.mjs` records real-time desktop and phone walks, including the return. This needs Playwright's FFmpeg component. Use `VIEW=desktop` or `VIEW=phone` for one.
- `node qa/film.mjs` captures 51 seconds of the browser on a fixed clock for a smooth silent walkthrough. It requires system FFmpeg with libx264. Use `PHONE=1` for the portrait version. The desktop film opens the alternative formation and the phone film closes the original gap directly. The films end with two different teams trying the guide.
- `node qa/silent.mjs` captures the action without the surrounding text for a blind reading. Use `LEVELS="2 3 4"` to choose chapters and `PHONE=1` for phone. A full journey without the labels is available with `BLIND=1 node qa/film.mjs`.
- `node qa/sequence.mjs` makes a contact sheet from the two films. Run both captures first and use the same output directory.

## How the illustration works

The same six entries in `src/pieces.json` define the pixel characters and their 3D counterparts. The first mountain landscape and final starfield are procedural. Four scenic backgrounds were made with image generation. The island, station, city, planet and actor sprites were modeled in Blender and lit offline. On the island the browser projects the six articulated characters from their three-dimensional vertices as they turn and bow.

Every rendered asset needed to run the site is included. The opening pose, landscape and pixel font travel together in the HTML so the title keeps its shape while the other fonts load. A 55 KB WebP packs small copies of the worlds and characters. The browser can start drawing the active chapter while it fetches the detailed textures. At full resolution the actors, roads and eyes remain live on the canvas.

| Source | What it controls |
| --- | --- |
| `src/main.js` and `src/directory.js` | Native scroll positions, direct links, keyboard focus, motion preference, on-demand textures and the resource menu |
| `src/board.js`, `src/opening.js` and `src/unfold.js` | The misstep, alternate organizations, five-by-five tiling, camera pitch and six individual turns into depth |
| `src/cast.js`, `src/actors.js` and `src/ascent.js` | Camera framing, eyes, the flight from the island, and the trip to street level |
| `src/gathering.js` and `src/folio.js` | Articulated actors on the island, the drawing in the file, the diff and project documents |
| `src/review.js`, `src/workflow.js`, `src/timing.js` and `src/guide.js` | The request, review, scanner, project edit, change of shift and reusable instructions |
| `src/city.js` | Rising elevators, changing materials, expressways and ring road |
| `src/crossing.js` | A perspective street camera, the moving bridge span and the change to the coordinate system of the amber highway |
| `src/planet.js` | Twelve planes of depth, live routes and replies across six districts. The model contains 6,834 raised blocks, 3,977 on the facing hemisphere. |
| `src/districts.js` | The trip from the central checkpoint to a chosen rooftop, the local code review and the new team's reply |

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

After restaging any scene, regenerate the three opening textures and five reading illustrations with `npm run build && node art/cover.mjs && npm run build`. This uses Chromium and ImageMagick 7. The reading illustrations come directly from the live canvas and appear only when that canvas is unavailable.

All fonts are local. Jersey 10, IBM Plex Mono, Space Grotesk and Inter are supplied via Fontsource under their [font licenses](public/licenses/).

See the [current feature storyboard](design/FEATURES.md) and [review decisions](design/FEATURE-REVIEWS.md) for the reasoning and sources. The [original plan](design/PLAN.md) and [earlier reviews](design/REVIEW.md) cover the previous designs.
