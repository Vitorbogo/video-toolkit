# Illustration styles — design

Issue: #17. Status: approved by the author, 2026-11-30.

## Intent

Every illustration today comes out the same way: the `illustrations` skill hard-codes one look (dark cards, Poppins,
Fluent Emoji 3D, `back.out` entrances) in its "Default style" section, and the only starting point is
`presets/illustration/example-spreadsheet.html`. Over several videos the channel would show the same animation again
and again. The author wants variety ("dinamismo, não ter sempre a mesma coisa").

HyperFrames is not the limit: it renders any HTML page driven by a paused GSAP timeline. What's missing is
documentation and tooling for more than one look.

The toolkit is public and serves any author (`GLOSSARY.md`: one author per clone). So the look of an illustration is
split in two:

- **Style** (in the repo, the same for every author): the technique, the motion rules, the HTML structure and a fixed
  set of named **variants**. It has no colors or fonts of its own, only **slots**.
- **Brand** (the author's, in `profile/`, over a toolkit default): the values of those slots, and which styles the
  author approved or rejected.

## Goals

- A **catalog** of documented styles the agent can use without guessing.
- Each style has **named variants** (no randomness).
- Each video **records** which style and variant its illustration used.
- **Generation support** for the techniques the first batch needs (SVG line drawing, hand-drawn look, icon set,
  kinetic type), local, pinned, offline, license-checked, passing `hyperframes lint`.
- A **`branding` skill** that builds the author's brand (slot values + approved/rejected styles) with them, pointed to
  from the README.
- The `illustrations` skill reads the catalog and the brand instead of holding one style inline.

## Non-goals

- No rotation rule. Repeating the last style is fine; the record is for identification (resumed edits, "which style
  was that?"), not to block repeats.
- Captions (`presets/tiktok-vertical.json` → `captions`) and covers (`presets/thumbnail.json` → `colors`) keep their
  own colors for now. The brand file is designed so they can read it later, but wiring them is out of scope.
- Lottie and terminal/code styles: second batch (Lottie needs a per-animation license check).
- Generating styles automatically from a reference video (HyperFrames `style-sampling` / `reverse` are paid and
  blocked by `guard.py`; they stay blocked).
- A handwriting font slot (wanted later, author: "se o user quiser ele deveria conseguir fazer isso, mas talvez vamos
  deixar isso para depois"). The brand's fixed font names leave room to add `hand` without breaking styles.
- Committed preview images. Previews are rendered on demand with the author's brand (`illustration.py previews`);
  a committed image would go stale without any test noticing.

## Anti-goals (a failure even if it works)

- **Randomness.** The same request must produce the same illustration. No `Math.random()`, `Date.now()` anywhere the
  page loads (HyperFrames lint scans local scripts under 1 MB too). The agent does not pick a style or variant at
  random: it proposes one with a reason, and the author approves it.
- **Literal colors or fonts inside a style.** Everything in `presets/illustration/styles/` reads the brand variables.
- **Anything paid or sent out** (`CLAUDE.md` fixed rules). `guard.py` HyperFrames rules stay, plus `snapshot
  --describe` (sends frames to Gemini).
- **Assets with unclear licenses** on a public repo used by commercial channels.

## Constraints

- `npx hyperframes@0.9.16` pinned (Apache 2.0). Local commands only: `init`, `lint`, `snapshot` (without
  `--describe`), `render`, `preview`, `docs`.
- Panel size 882×850 (`layout.slide` of the preset). `render.py --panel` is unchanged. `render.py` fills the frame with
  the preset's `canvas.bg` and lays the opaque panel on top, so the panel background must equal `canvas.bg` or it
  shows as a box.
- HyperFrames rules (from the skill): `#root` with `data-composition-id`, `data-start`, `data-duration`,
  `data-width/height`; timed elements are `.clip` with `data-start`/`data-duration`; one paused timeline in
  `window.__timelines["main"]`; absolute times from `sfx.py marks`.
- GSAP: HyperFrames 0.9.16 bundles `gsap@3.15.0` and serves it locally when the page asks for
  `https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js`, so that exact URL already renders offline. GSAP's
  license (Webflow Standard License) is not open source and is revocable: never vendor it.
- Text on screen is content: approved like the captions, in the video's spoken language, no made-up data shown as
  real.
- Media and `videos/` stay out of git. Images are allowed under `presets/`, `assets/` and `vendor/` (`.gitignore`).
- Every third-party file is listed in `THIRD_PARTY_LICENSES.md`.

## Approaches considered

1. **Prose catalog only.** One markdown file per style; the agent writes each HTML from scratch every time. Cheapest,
   but every illustration re-derives structure and brand wiring, which is exactly where drift and bugs come from.
2. **Catalog + scaffold script (chosen).** Each style is a folder with a doc and a working example that reads the brand
   through CSS variables. A small Python command creates the video's HyperFrames project from a style and variant,
   injects the brand, copies fonts and assets, and writes the record. The agent then edits only the timeline and
   content.
3. **Template engine / component library.** Styles as parameterized components composed from a JSON spec. Most
   consistent, but it fights HyperFrames' "just write HTML + GSAP" model, and every new idea needs a component first.
   Too heavy for four styles.

Chosen: 2. The author agreed to the catalog, per-author brand, named variants, the `branding` skill and the first
batch below.

## Design

### Brand

Default: `presets/illustration/brand.json` (in the repo, today's values). The author's: `profile/brand.json`
(optional, **partial**), merged over the default slot by slot, the same way `preset.py` merges presets. A slot missing
in the author's file → default; an unknown slot → error (catches typos).

```json
{
  "colors": {
    "surface": "#1E2740",
    "line": "#2C3757",
    "ink": "#FFFFFF",
    "muted": "#8C97B5",
    "accent": "#F5A623",
    "success": "#3DDC84",
    "danger": "#FF5A4F"
  },
  "fonts": {
    "title": {"family": "Poppins", "file": "assets/fonts/Poppins-ExtraBold.ttf", "weight": 800},
    "text":  {"family": "Poppins", "file": "assets/fonts/Poppins-Bold.ttf", "weight": 700}
  }
}
```

- **No `ground` slot.** The background comes from the video preset's `canvas.bg` (`--ground` in `brand.css`), so the
  panel always matches the frame. Changing the background is a preset change, not a brand one.
- Slot names are fixed (the contract every style uses). A style that needs another shade derives it in CSS
  (`color-mix`, supported by HyperFrames' Chrome 154) from the slots, never a new literal color.
- Fonts are declared under fixed family names (`brand-title`, `brand-text`) in `brand.css`, so a system font with the
  same name can't take over. `brand.css` also has a hidden warm-up element using both fonts, so text inserted later by
  a script (kinetic words) never renders in the fallback font (HyperFrames waits on `document.fonts.ready`, which only
  covers fonts already in use).
- Font `file` is relative to the repo root or absolute; an author's own fonts live in `profile/fonts/` (outside git
  through `/profile/`; their licenses are the author's).
- `profile.example/` gets no `brand.json` (copying it would freeze the default into every profile). Its `README.md`
  and `brand.md` explain the optional file.

**Statuses for styles** (`profile/brand.md` → "Illustrations"): one entry with the **pool** of approved styles
(`decided`), and one entry per rejection (`rejected`, per style or per style + variant). A style the author never rated
may be proposed, flagged as new. The existing entry "The skill's default style. decided" is rewritten as a pool with
`cards` when this ships. GLOSSARY's *Status* gets one line: for a set of options, `decided` means "in the pool", not
"every time".

### Style catalog

```
presets/illustration/styles/<id>/
  style.md        when it fits, structure, motion rules, variants, assets + licenses, gotchas
  example.html    a working ~10–20 s composition using only brand variables; one block per variant
  assets/         only for files the example needs that are in the repo with a license entry
```

`style.md` has a fixed outline so the agent can rely on it: **Fits / Doesn't fit**, **Structure** (main elements and
their CSS classes), **Motion** (entrances, durations, easing, what never moves), **Variants** (id → what changes),
**Assets** (source, license, how to fetch), **Gotchas**.

Variants are selected by one attribute on `#root` (`data-variant="marker"`); the example's CSS/JS branches on it.
(`snapshot` has no `--variables` flag, so an attribute in the page is the switch.) No variant changes timing rules;
they change the look.

First batch (agreed):

| id | Technique | Variants |
|---|---|---|
| `cards` | today's look, moved to slots (`example-spreadsheet.html` becomes its example; its 3 Fluent Emoji PNGs, MIT, are committed in `styles/cards/assets/` so the example and previews work offline) | `default` |
| `whiteboard` | a **board** inside the panel (margin around it, so it reads as a board, not as a light video) with SVG stroke drawing (`stroke-dashoffset`) + hand-drawn wobble with SVG `feTurbulence` + `feDisplacementMap` (fixed `seed` attribute, deterministic, no library). See "Whiteboard board" below | `white`, `black`, `brand` |
| `kinetic` | typography only, on the spoken word. **Keywords and numbers only**, never whole sentences: the burned-in captions already show every word (in its "Doesn't fit") | `word`, `stack` |
| `flat-icons` | Lucide icons (ISC + MIT for the Feather-derived ones) + flat shapes | `outline`, `tile` (outline icon on a solid brand-colored tile; Lucide paths are open strokes, so filling them breaks) |

#### Whiteboard board

The author's rule: a whiteboard is white, or black; another color works only with enough contrast.

- `white` (default): white board, dark ink.
- `black`: black board, light ink (chalkboard).
- `brand`: the board color in the author's `profile/brand.json` → `"styles": {"whiteboard": {"board": "#…"}}`.
  Only selectable when set.
- Ink is picked from the board's luminance (near-black on a light board, near-white on a dark one); it is not a slot.
- `init` checks contrast against the board (WCAG ratio): ink below 4.5:1 → error; `accent`, `success`, `danger` below
  3:1 → warning naming the slot (the orange `#F5A623` on white is ~2:1, so on `white` the agent uses the accent for
  shapes and underlines, never for text, and says so). The same check runs in `branding` when the author sets a board
  color.
- `styles` is the only place in `brand.json` for style-specific settings; an unknown style id or key there → error.

rough.js is out: it calls `Math.random()` (lint fails on any local script that contains it, even unused), and a seed
of `0` silently falls back to it.

Fluent Emoji for new illustrations stays a per-video download into the project's `assets/`, as today.

### Generation support

- Lucide: the pinned `lucide-static` package, downloaded with `npm pack` on first use into `.cache/` (gitignored),
  keeping `icons/*.svg`, `tags.json` and `LICENSE`; both license notices in `THIRD_PARTY_LICENSES.md`.
  `illustration.py icons find <word>` searches names and Lucide's tags; `icons add --name <name> <icon>...` copies
  them into the video's `illustration/assets/`. (First built as ~2,360 committed SVGs; moved out of git in review:
  noisy diffs, and every Lucide upgrade would touch thousands of files.)
- GSAP: the exact jsDelivr URL above; a test asserts it matches HyperFrames' bundled version. The skill's gotcha
  "without internet, download gsap" goes away.
- `guard.py`: block `hyperframes snapshot --describe`, with a test.

### Scaffold command

`src/vtk/illustration.py` (new):

- `init --name <video> --style <id> --variant <v> --duration <s>`
  1. Validates style and variant against the catalog (error lists the valid ones).
  2. Runs `npx hyperframes@0.9.16 init illustration --example blank --non-interactive --skip-skills --resolution square`
     in `videos/<name>/` (as the skill does today).
  3. Copies the style's `example.html` to `index.html`, sets `data-variant` and `data-duration`, and copies the
     style's `assets/`.
  4. Writes `assets/brand.css` from the merged brand + `canvas.bg` of `videos/<name>/preset.json` (default preset when
     the video has none); copies the font files.
  5. Writes `videos/<name>/illustration/style.json`: `{"style", "variant", "created"}`.
  Refuses to overwrite an existing project unless `--force`.
- `previews [--out <dir>]`: scaffolds every style × variant with the author's brand into a scratch folder, runs
  `hyperframes lint` and `snapshot` on each, and prints the contact-sheet paths. Used by the `branding` skill to show
  the catalog in the author's colors.

### Skills and docs

- `illustrations` skill: the "Default style" section becomes "Styles": read the catalog (`style.md` of each),
  `profile/brand.md` (pool, rejections) and propose **style + variant with a one-line reason** in the step-1 proposal,
  approved together with the content. Step 2 becomes `illustration.py init`. Resuming: read `style.json`. Craft rules
  that hold for every style (entrance on the word, sound-effect pairing, times follow the final video) stay in its
  gotchas; style-specific ones move into that style's `style.md`.
- `branding` skill (new): with the author, set slot values (colors, two fonts) and write `profile/brand.json`
  (only what differs from the default); run `illustration.py previews`; record the pool and rejections in
  `profile/brand.md`. Runs on request or when the author wants to change their look. Not required before the first
  video (default brand applies).
- `README.md`: a line in the setup pointing to the `branding` skill; the flow block shows `illustration.py init`.
- `profile.example/`: `README.md` and `brand.md` explain the optional `brand.json` and the style pool.
- `GLOSSARY.md`: **Style**, **Variant**, **Brand slots** (avoid: theme, template); the *Status* line for pools.
- `CLAUDE.md`: mention the `branding` skill next to the others.

### Tests

- `tests/test_illustration.py`: brand merge (author partial file, default, unknown slot → error), `brand.css` output
  (variables, `--ground` from the preset, fixed family names, warm-up element), whiteboard contrast (ink error, accent warning, `brand` variant only when set), style/variant validation, `style.json`
  written, no overwrite without `--force` (HyperFrames `init` mocked).
- Catalog test: every style folder has `style.md` with the fixed headings and `example.html`; no hex/rgb color
  literals and no font-family names in `example.html`; no `Math.random`/`Date.now` in anything a style ships; the GSAP
  URL matches the pinned version.
- Guard test: `snapshot --describe` blocked.
- Opt-in check (needs Node and Chrome, not in the default test run): scaffold every style × variant and run
  `hyperframes lint` on each. This is the test that would have caught rough.js.
- Manual: look at each contact sheet.

## Left to the builder

- Exact example content of each new style (generic, in English, no made-up data presented as real).
- How the opt-in lint check is invoked (pytest marker or an `illustration.py check` subcommand).
- Whether the existing `videos/grilling/illustration/` gets a `style.json` retroactively (local only, not in git).
