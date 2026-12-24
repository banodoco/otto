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
| [Team](http://localhost:3030/#team) | The same six pieces can form different teams. The mint piece completes a five-by-five square. |
| [Why](http://localhost:3030/#intent) | A new agent can start with the owner's goal, obstacle and constraint. A courier carries the goal across a bridge. |
| [Handoff](http://localhost:3030/#work) | A queue accumulates at the violet reviewer. A pull request proposes a change in procedure. |
| [Trial](http://localhost:3030/#vision) | The owner agrees to a trial. A yellow backup reviewer meets a waiting rose request. |
| [World](http://localhost:3030/#world) | The city recedes into a globe of districts, each able to work its own way. |

The locked-out users, queue, and 42-minute result form a single illustrative case. The real improvement example in the last dialog links to Otto's own development record. The planet illustrates an ambition for many teams. It is not a measurement of capacity.

## Build and verification

```sh
npm run build
npm test
npm run measure
npm run standalone
```

Serve the contents of `dist/` at the root of any static host. The last command also produces `artifacts/Otto.html`, a larger single file containing its own fonts, images, script and styles. Only the links to the repository require a connection.

The checks use Playwright with the system Chromium at `/usr/bin/chromium`, a path in `CHROMIUM` or the Playwright browser. Install the latter with `npx playwright install chromium` if necessary. The tests start their own local preview and check all five levels, the actual canvas, error responses, resize, small screens, keyboard navigation, dialogs and pause. The measurement samples animation frame callbacks on a scripted scroll without an encoder. This can vary with CPU and graphics hardware.

With the server running on port 3030, use the additional tools below. Set `URL` to test a different address and `OUT` to change the artifact directory.

- `node qa/shots.mjs` takes resting frames.
- `node qa/record.mjs` records real-time desktop and phone walks, including the return. This needs Playwright's FFmpeg component. Use `VIEW=desktop` or `VIEW=phone` for one.
- `node qa/film.mjs` captures the browser on a fixed clock for a smooth silent walkthrough. It requires system FFmpeg with libx264. Use `PHONE=1` for the portrait version.

## How the illustration works

The same entries in `src/pieces.json` define the pixel characters and their 3D counterparts. The browser handles the eyes, gestures, exact tile fit, pitch into perspective, lighting cues, couriers, traffic and team interactions. The city stays on screen as the surrounding world comes into view. The distant planet consists of 6,816 modeled blocks plus surface roads, illuminated landmarks and a live orbital network.

The costly geometry and lighting are baked into transparent WebP images. Three scenic backgrounds were created with image generation. The first mountain landscape and final starfield are drawn procedurally. Foreground pieces, island, station, city and planet were built with Blender. The included renders are sufficient to build the site. To change the models, the commands in `art/*.py` use Blender 4.3 with NumPy, Pillow and SciPy. After rendering, run `bash art/responsive.sh` with ImageMagick installed to update the smaller assets.

All fonts are local. Jersey 10, IBM Plex Mono, Space Grotesk and Inter are supplied via Fontsource under their [font licenses](public/licenses/).

See the [intent and storyboard](design/PLAN.md) and [reviews](design/REVIEW.md) for the reasoning and the source material behind the copy.
