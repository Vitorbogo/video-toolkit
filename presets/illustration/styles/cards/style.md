# cards

A spreadsheet-like card with a character reacting beside it. Colors and fonts come from the brand
(`assets/brand.css`): surface for the cards, line for borders, accent for highlights, success for "it worked",
danger for error or anger.

## Fits

- Everyday, relatable situations with a person in them (work, a boss, a task going wrong or right).
- Concrete interface-like objects: a table, a form, a chat, a counter that adds up.
- Reactions: surprise, anger, relief, shown by a character.

## Doesn't fit

- Abstract ideas with no object to show.
- Long text: the burned-in captions already show every word.

## Structure

- Cards: `surface` background, `line` 2 px border, 22 px corners (`#sheet`, `.bar`, `.fx`, `table`).
- Highlight: `.hl`, an `accent` border with a 22% `accent` fill (`color-mix`), over the value being talked about.
- Characters and reactions: Fluent Emoji 3D images (`#boss`: `#worker`, `#angry`, `#anger`).
- Result line: `#fast`, in `success`, with `brand-title`.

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

- Don't draw faces in SVG by hand: it looked ugly and was rejected. Use Fluent Emoji.
- Use only the brand variables and the `brand-title` / `brand-text` families; derive shades with
  `color-mix(in srgb, ...)`.
