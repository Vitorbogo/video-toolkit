# whiteboard

A board inside the panel, drawn on as the author talks: boxes, arrows, underlines and circles appear stroke by
stroke, with a slight hand-drawn wobble. The board color and its ink come from `assets/brand.css` (`--board`,
`--board-ink`, written by `illustration.py init` for the chosen variant); the accent marks what matters.

## Fits

- Explaining a process: steps in order, a cycle, cause and effect.
- A simple diagram: boxes and arrows, a before/after, a comparison in two columns.
- "Let me draw it": an idea that gets clearer when it is built up one line at a time.

## Doesn't fit

- Screen content already on the slide (code, an app, a website): show that, don't redraw it.
- Long text: the burned-in captions already show every word. A word or two per element on the board.
- Characters and emotions: use `cards`.

## Structure

- Board: `#board`, inset 40 px from the panel on `var(--ground)`, `var(--board)` background, 26 px corners, a
  10 px frame mixed from `--board` and `--board-ink` (`color-mix`). Everything else is one `<svg>` inside it,
  in board coordinates (`viewBox="0 0 802 770"`).
- Strokes: `<path>` with `.ink` (`--board-ink`, 6 px) for the drawing itself, `.acc` (`--accent`, 8 px) for
  underlines, arrows and circles. Round caps and joins. Shapes are paths with slightly uneven corners and an
  overshoot at the end, not `<rect>`/`<circle>`.
- Wobble: the strokes sit in `<g class="wobble">`, filtered by `#wobble` (`feTurbulence` with `seed="7"` and a
  fixed `baseFrequency`, then `feDisplacementMap`, `filterUnits="userSpaceOnUse"` over the whole board so thin
  lines aren't clipped). Text is not filtered.
- Text: `<text class="t">` (`--board-ink`, `.title` in `brand-title`, `.label` in `brand-text`), each with its
  own `<clipPath>` rect (`.wr`) that grows to write it in.

## Motion

- Board first (0.45 s, `back.out`), then one stroke at a time, each on the word that names it.
- Strokes draw with `stroke-dashoffset` from 1 to 0 (`pathLength="1"` set on every path in JS), 0.3-0.9 s,
  `power1.inOut`; arrow heads right after their shaft. A stroke is `visibility: hidden` until it starts.
- Text writes left to right (clip rect width, `ease: "none"`), ~0.35 s per short word.
- Nothing is erased or moves once drawn; the seed and the turbulence never animate (a moving wobble looks like a
  glitch).

## Variants

- `white`: white board (`#FFFFFF`), near-black ink. The default.
- `black`: black board (`#161616`), near-white ink, a chalkboard.
- `brand`: the board color set in `profile/brand.json` (`"styles": {"whiteboard": {"board": "#…"}}`); ink is
  picked from its luminance. Only available when that color is set.

## Assets

- None: everything is drawn in SVG. No rough.js or other drawing library (rough.js uses JavaScript's random
  number generator, which breaks determinism and fails lint).

## Gotchas

- A whiteboard is white or black; another board color works only with enough contrast. `init` stops when the ink
  is under 4.5:1 on the board, and warns when `accent`, `success` or `danger` is under 3:1 (the default orange on
  `white` is ~2:1).
- The accent is for underlines, arrows and circles, never for text: on a white board it isn't legible. Text is
  always `--board-ink`. When `init` warns about a slot, tell the author and use that slot for shapes only.
- Keep the 40 px margin around the board: edge to edge, a white board reads as a blank light video, not a board.
- Use only the brand variables and the `brand-title` / `brand-text` families; derive shades with
  `color-mix(in srgb, ...)`. Colors go through CSS classes, never `fill=`/`stroke=` attributes with a value.
