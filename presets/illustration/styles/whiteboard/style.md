# whiteboard

A board inside the panel, drawn on as the author talks: boxes, arrows, underlines and circles appear stroke by
stroke, with a slight hand-drawn wobble. The board color and its ink come from `assets/brand.css` (`--board`,
`--board-ink`, written by `illustration.py init` for the chosen variant); the accent stresses what matters.

## Fits

- Explaining a process: steps in order, a cycle, cause and effect.
- A simple diagram: boxes and arrows, a before/after, a comparison in two columns.
- "Let me draw it": an idea that gets clearer when it is built up one line at a time.

## Doesn't fit

- Screen content already on the slide (code, an app, a website): show that, don't redraw it.
- Long text: the burned-in captions already show every word. A word or two per element on the board.
- Characters and emotions: use `cards`.

## Structure

- Board: `#board`, inset 40 px in the content box (`--content-*`: the whole panel on the vertical, the strip
  clear of the camera on 16:9) on `var(--ground)`, `var(--board)` background, 26 px corners, a 10 px frame mixed
  from `--board` and `--board-ink` (`color-mix`). Everything else is one `<svg>` covering it, frame included; its
  `viewBox` is the drawing's coordinates, fitted into the board and centred. The example draws in `0 0 802 770`
  (the vertical board's size: drawn 1:1); on 16:9 the board is 1312×1000 and that drawing is scaled up 1.3×. A
  drawing made for 16:9 uses `viewBox="0 0 1312 1000"` (and the `#wobble` filter region to match), to use the
  board's width.
- Strokes: `<path>` with `.ink` (`--board-ink`, 6 px) for whatever carries meaning (boxes, the arrows that give the
  order), `.acc` (`--accent`, 8 px) only to stress what is already written (an underline, a circle). Round caps and joins. Shapes are paths with slightly uneven corners and an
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
- `brand`: the board color set in `profile/<author>/brand.json` (`"styles": {"whiteboard": {"board": "#…"}}`); ink is
  picked from its luminance. Only available when that color is set.

## Assets

- None: everything is drawn in SVG. No rough.js or other drawing library (rough.js uses JavaScript's random
  number generator, which breaks determinism and fails lint).

## Gotchas

- White or black boards always read; any other board color works only with enough contrast. `init` stops when the ink
  is under 4.5:1 on the board, and warns when `accent`, `success` or `danger` is under 3:1 (the default orange on
  `white` is ~2:1).
- The accent is for underlines and circles, never for text or an arrow: on a white board it is faint, and a viewer who
  misses it must miss only the stress. Text is always `--board-ink`. When `init` warns about a slot, tell the author and use that slot for shapes only.
- Keep the 40 px margin around the board: edge to edge, a white board reads as a blank light video, not a board.
