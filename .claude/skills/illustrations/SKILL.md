---
name: illustrations
description: 'Creates animated illustrations (HTML + GSAP, rendered with HyperFrames) that go in place of the slide in a video-toolkit video. Use when the video lacks visual content (camera only, slide static for too long, a concept hard to picture), when the user asks for an illustration, animation, drawing or "something on screen", or when resuming a video that has videos/<name>/illustration/ (PT: ilustração, animação, desenho, "algo na tela").'
---

# Animated illustrations

The illustration is a video the size of the slide panel (the preset's `layout.slide`) that `render.py --panel`
puts in place of the cropped slide. It follows the speech: each thing appears on the word that names it.

Two shapes, both sized from the video's preset (`init` reads it and writes the sizes into `assets/brand.css`):
- **Vertical** (`tiktok-vertical`): the panel between the camera and the captions.
- **16:9** (`youtube-horizontal`): the whole canvas, in the screen's place. The camera picture-in-picture
  covers its corner: that is the **reserved area**, and no content goes there. Each style lays its content out in the
  **content box**, the largest strip of the panel clear of it (on the left, for the bottom-right camera); its
  `style.md` says how. On the vertical panel the content box is the whole panel.

## When to use

- The video lacks visual content: camera only, or a slide static for a long time.
- It was asked for.
- Don't use it just to decorate a video that already has a screen recording with content. When in doubt, propose it and let the author decide.

## Tool

HyperFrames (Apache 2.0, by HeyGen), via `npx hyperframes@0.9.16`, pinned to that version. It runs locally (Node 22+,
ffmpeg, a headless Chrome it downloads itself) and doesn't send the video out. The first time on a machine, run
`npx hyperframes@0.9.16 telemetry disable`. Offline docs: `npx hyperframes@0.9.16 docs <topic>`
(data-attributes, gsap, compositions, rendering).

**Use only the local commands:** `init`, `lint`, `snapshot` (never `snapshot --describe`), `render`, `preview`, `docs`.
The rest is paid or sends things out, and `guard.py` blocks it; the HyperFrames Studio app is not part of the flow
either. Keep the pinned version, `illustration.HF` (the commands here copy it, and `tests/test_skill_commands.py`
keeps them equal): its Apache 2.0 license can't be withdrawn.

## Styles

Every illustration is built from a **style** of the catalog, in one of its named **variants**. Before proposing,
read:

- `presets/illustration/styles/*/style.md`: one per style. **Fits / Doesn't fit** decides the style;
  **Structure**, **Motion**, **Assets** and **Gotchas** are the rules for writing it.
- `profile/<author>/brand.md` → "Illustrations": the author's **pool** (approved styles, `decided`) and the rejections
  (`rejected`, a whole style or one style + variant). Colors and fonts come from the brand (`profile/<author>/brand.json`
  over `presets/illustration/brand.json`; the video's `"author"`) and the video's `"palette"` over it, already wired by
  `init`: the agent never picks them. To change them, or to rate the styles, use the `branding` skill; another look for
  this video alone is a palette (`edit-video`, step 4).

The style is chosen for this video's content: the style whose "Fits" matches what is said. Propose from the pool, or
a style the author never rated, flagged as **new** so they know they are rating it. Repeating the last video's style
is fine. A `rejected` style or variant is never proposed.

## Steps

1. **Proposal** (together with the cuts review, step 4 of `edit-video`). Run
   `bin/py src/vtk/sfx.py marks --name <name>` to get the times in the final video. Write:
   - **Style + variant + a one-line reason** tied to what the video says (e.g. "`whiteboard` `white`: he explains a
     three-step process, drawn one box at a time").
   - The list: spoken sentence (with its time), what appears, how it comes in. Text, numbers and values on screen are
     content: they are approved like the captions, and written in the video's spoken language. No made-up data
     presented as real.

   👀 Wait for confirmation: approve, cut or change. **Done when** the style, the variant and the list are approved.
2. **Project.** `bin/py src/vtk/illustration.py init --name <name> --style <style> --variant <variant> --duration <D>`,
   where `D` is the final video's duration (the end of the last piece in `marks`). It creates
   `videos/<name>/illustration/` (outside git) with the style's example as `index.html`, the brand in
   `assets/brand.css`, the fonts and the style's assets, and records the choice in `illustration/style.json`. A style
   drawn from data (`screens`) also gets `content.js` and a script bundled into `assets/page.js`; the first one on a
   machine downloads its packages (needs internet that once). An
   unknown style or variant stops it with the list of valid ones, and so does a camera-only preset (no panel). A contrast warning (whiteboard, `screens`): say it to the author and follow
   the style's gotcha. Redoing the project from scratch: `--force` (it replaces the old one, only once the new one
   is fully built: a failed check or HyperFrames error leaves the old one untouched; its `illustration.mp4` is moved to
   `illustration.old-N.mp4`).
3. **Write the animation.** With a `content.js` in the project (`screens`), that is the only file to edit: the
   approved texts and their times from `marks`; the rest of this step is already done. Otherwise, replace the
   example's content in `index.html` with the approved list, keeping the
   style's structure and motion (its `style.md`). HyperFrames rules: `#root` with `data-composition-id`,
   `data-start`, `data-duration` (= duration of the final video) and the `data-width`/`data-height` `init` wrote (the
   panel's size: keep them). Sizes and positions come from the variables `init` wrote in `assets/brand.css`:
   `--panel-w`/`--panel-h` for `html`, `body` and `#root`, `--content-x/y/w/h` for where the content goes
   (`--reserve-*` is the camera's area, 0 without one); never a literal panel size. Every
   timed element has `class="clip"`, `data-start` and `data-duration`. One paused GSAP timeline in
   `window.__timelines["main"]`. No `Math.random()`, `Date.now()` or fetch. Absolute times, taken from `marks` (the
   word, not the sentence). Colors and fonts only through the brand variables and the `brand-title` / `brand-text`
   families: small text in the accent or in success uses `--accent-text` / `--success-text` (the same color, moved only as
   far as it needs to read; shapes keep `--accent` / `--success`); a large word or icon that matters (a title, from
   `illustration.LARGE` px) uses `--key-ink` with a flat `--key-fill` block behind it, never `--accent-text`, which is
   brown at that size on a light palette (on a dark one the block is transparent and the word is the accent; copy
   `kinetic`'s `.acc`, and give `isolation: isolate` to an element the timeline never moves, or its block is behind the
   ground; on a `whiteboard`, text is always `--board-ink`); derive shades with `color-mix(in srgb, ...)`, and color SVG through CSS classes, never `fill=` /
   `stroke=` attributes with a color value.
4. **Check.** `npx hyperframes@0.9.16 lint`, then `npx hyperframes@0.9.16 snapshot --at <times>` and **look at
   `contact-sheet.jpg`** yourself before going on. A passing lint doesn't tell how it looks.
5. **Render.** `npx hyperframes@0.9.16 render -o ../illustration.mp4` (~10 s for 20 s of video). Then
   `bin/py src/vtk/illustration.py check --name <name>`: it reads `videos/<name>/illustration.mp4` every
   `illustration.VIDEO_STEP` s against the video's preset and refuses it when it is blank, the wrong size, drawn in
   another palette than the video's, or has anything but the ground in the camera's reserved area (16:9). A refusal names the instants: fix `index.html` (or
   `content.js`), render again and re-run it until it prints `ok`, before step 6.
6. **Assemble.** `render.py --name <name> --video RECORDING.mov --panel videos/<name>/illustration.mp4` (preview with `--preview`, and final). Camera-only video: the
   video preset stays on `presets/tiktok-vertical.json` (16:9: `presets/youtube-horizontal.json`) and measures
   `camera_crop` around the face (a `camera-vertical` or `camera-horizontal` preset has no slide panel, so `init` and
   `render.py` refuse it). `slide_crop` is not used
   with `--panel`, but must fit in the frame. 👀 The preview goes to review as always.

**Resuming.** Read `videos/<name>/illustration/style.json` (`style`, `variant`) and that style's `style.md` before
touching `content.js` (a project that has one) or `index.html`. No `style.json` (made before the catalog): it is `cards` `default`. A project scaffolded
before the sized panel (its `assets/brand.css` has no `--panel-*`/`--content-*`) keeps its literal 882×850 sizes:
it still works on the vertical panel as it is; for a 16:9 video, re-scaffold it with `init --force` and move the
animation over.

## Gotchas

- **Appearing too early.** The element comes in on the word that names it, not at the start of the sentence. In
  the test, the spreadsheet came in on "work" and the review caught it: it should have been on "spreadsheet".
- **Sound effect with it.** If the illustration has a strong moment (something appears, someone shouts), pair it
  with the `sound-effects` skill at the same time, keeping the gap between effects `sfx.py check` asks for.
- **The illustration follows the final video.** If the cuts change later (`cuts.py --force`), the times change: run
  `marks` again, give the project the new length with
  `bin/py src/vtk/illustration.py duration --name <name> --duration <D>` (never `init --force`, which rewrites the
  content), and move the times in the timeline, or in `content.js`, before rendering.
- **The palette changed after `init`.** `bin/py src/vtk/illustration.py recolor --name <name>` puts the video's colors in
  `assets/brand.css`, prints each one it changed and leaves the rest alone, your edits of that file included (never
  `init --force`); the old `illustration.mp4` is moved to `illustration.old-N.mp4`. Then snapshot and render again
  (steps 4 and 5). `check --name` and `render.py --panel` refuse an illustration drawn in the old colors. A warning names a line of `index.html` still drawn in a
  color that doesn't read in the new ones, or large in the accent, and the variables to use there; or one
  with a color written out, which no palette changes: put a slot there (`var(--accent)`), unless it is the content's own (a logo).
- **GSAP only from** `https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js`, as the examples load it.
  HyperFrames 0.9.16 serves its bundled copy for that exact URL, so it renders offline. Never copy `gsap.min.js`
  into the project (its license is not open source).
- **The panel must not show as a box.** `render.py` paints the frame in the preset's `canvas.bg` and lays the
  panel on top, so the panel's background has to be that same color. `bin/py src/vtk/illustration.py check`
  renders every style x variant through `render.py --panel` and fails when the edge shows (or the content box
  is blank). Run it after changing a style's `example.html`, the HyperFrames version or `render.py`, with
  `--preset presets/youtube-horizontal.json` too, and with `--preset videos/<name>/preset.json` when a video's preset
  changes `canvas.bg`, `layout.slide` or `layout.camera`. A style's colors changed: `illustration.py check --palette
  <name>` too, for each of `presets/palettes/`.
- **Nothing under the camera (16:9).** The camera picture-in-picture covers the reserved area in the final video, so
  anything drawn there is lost. `check` (the catalog) and `check --name` (the video's own illustration, step 5)
  measure the rendered illustration there and refuse anything but the ground: a shape, text, or a flat fill of
  another color (a style painting its own background under the camera). A new layout stays inside `--content-*`.
  Look at the 16:9 snapshot with the camera's corner in mind.
- **A lesson about one style** goes in that style's `style.md` → "Gotchas"; one that holds for every style goes
  here.
