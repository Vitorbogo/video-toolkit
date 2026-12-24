# cards

A spreadsheet-like card with a character reacting beside it. Colors and fonts come from the brand
(`assets/brand.css`): surface for the cards, line for borders, accent for highlights, success for "it worked",
danger for error or anger; small text in the accent or in success is `--accent-text` / `--success-text`,
and a large word that matters `--key-ink` on a `--key-fill` block.

## Fits

- Everyday, relatable situations with a person in them (work, a boss, a task going wrong or right).
- Concrete interface-like objects: a table, a form, a counter that adds up.
- Reactions: surprise, anger, relief, shown by a character.

## Doesn't fit

- Abstract ideas with no object to show.
- A conversation in a chat window, code or a terminal: use `screens`.
- Long text: the burned-in captions already show every word.

## Structure

- `#content`: one clip over the content box (`--content-*`: the whole panel on the vertical, the strip clear of the
  camera on 16:9). Everything is inside it: the sheet centred (20 px above the middle), the character in its
  top-right corner, the result line at its bottom.
- Cards: `surface` background, `line` 2 px border, 22 px corners (`#sheet`, `.bar`, `.fx`, `table`).
- Highlight: `.hl`, an `accent` border with a 22% `accent` fill (`color-mix`), over the value being talked about.
- Characters and reactions: Fluent Emoji 3D images (`#boss`: `#worker`, `#angry`, `#anger`).
- Formula and total: `#formula` and `tr.total`, in `--accent-text`.
- Result line: `#fast`, in `--success-text`, with `brand-title`.

## Motion

- Short entrances (0.3-0.5 s, `back.out`), one element at a time.
- Nothing moves while the author explains something else.
- Shaking only for anger or error (`#boss`, `#sheet` rotation).
- Numbers count up and formulas type in with `onUpdate`, never with timers.

## Variants

- `default`: the only one

## Assets

- Characters and reactions: Microsoft's Fluent Emoji 3D (MIT), already in `assets/` for the example. For a new
  illustration, download into the project's `assets/` from
  `https://raw.githubusercontent.com/microsoft/fluentui-emoji/main/assets/<Name>/3D/<name>_3d.png` (with skin tone:
  `<Name>/Default/3D/<name>_3d_default.png`; URL-encode spaces as `%20`).
- License: see `THIRD_PARTY_LICENSES.md`.

## Gotchas

- Don't draw faces in SVG by hand: next to the 3D emoji they look crude and off-style. Use Fluent Emoji.
