# kinetic

Typography only: the keywords and numbers the author says land on screen on the spoken word, large, in the brand's
title font. No pictures, no icons, no shapes but the key word's block. The ground is the video's (`var(--ground)`); words
are `--ink`, the one word that matters is `--key-ink` on `--key-fill` (on a dark ground the accent and no block, on a
light one dark on a block of the accent), and words already said fade to `--muted` in `stack`.

## Fits

- A talking-head stretch with no visual content, where the point is in a few words.
- Lists and steps said out loud: "three things", "first… then… finally".
- A number worth hearing twice: a count, a duration, a price, a result (counted up on screen).
- Hooks and punchlines: the one word the viewer should remember.

## Doesn't fit

- Whole sentences: the burned-in captions already show every word. Keywords and numbers only, one to three words
  per keyword.
- More than ~6 words on screen at once (in `stack`, about 6 lines of short keywords). More than that, split it in
  two illustrations or use `word`.
- Anything that needs to be seen, not read (an interface, a process with arrows, a reaction): use `screens` (a
  chat, code, a terminal), `cards` or `whiteboard`.

## Structure

- `#words`: one clip over the content box (`--content-*`: the whole panel on the vertical, the strip clear of the
  camera on 16:9), holding every keyword in spoken order, already in the HTML.
- Keyword: `<div class="kw" data-at="2.2">steps</div>`. `data-at` is when the word is spoken (seconds in the
  illustration); the script builds the timeline from these, so editing a time is editing that attribute.
- Number: a `.kw` with a `.n` span holding the final value (`<span class="n">3</span>`) and an optional `.unit`
  span (`steps`). The script counts `.n` up from 0 to that value, keeping its decimal places (`3.5`). `.n` holds a
  plain number only (`3`, `3.5`): `$`, `%` and thousands separators go outside it, in `.unit`
  (`<span class="n">9</span> <span class="unit">dollars</span>`); a `.n` that isn't a plain number is shown as
  written, without counting.
- The word that matters: add `.acc`. One per illustration; it never dims. Its block is a `::before`: behind the word in
  `word` (the script wraps it in `.hug`), behind the number alone when it has a `.n` (the unit stays `--muted` below),
  behind the whole line in `stack`. Where there is a block, and only there, the script puts `.block` on `#root`: every
  rule that makes room for it (around the line, above the unit, in the key word's size, for the widest number a count can
  show) hangs on that class, so a dark ground keeps its layout.
- Fonts: keywords and numbers in `"brand-title"` (weight 800), the `word` variant's `.unit` in `"brand-text"`.
- Size is set by the script from the character count, so long keywords shrink to fit the text width (the content
  box less 61 px each side: 760 px on the vertical, 1270 px on 16:9): `word` up to 170 px per keyword (numbers up to
  280 px), `stack` one size for every line (up to 100 px, set by the longest line and by the line count so the
  column fits the text height, the content box less 120 px). On a block, a long key word is a little smaller, more so all
  in capitals, so the block stays off the panel's edge.

## Motion

- Each keyword enters on its `data-at`: 0.3-0.35 s, from slightly lower and smaller, `back.out`. Fully legible
  within ~0.2 s of the word being spoken.
- Numbers count up in 0.7 s (`power1.out`) from the same moment, with `onUpdate`, never with timers.
  A block behind one has a single width from the first number to the last, the one its widest digits need, so a final
  number with a "1" has some room to spare: around it in `word`, at the end of the line in `stack`.
- `word`: the previous keyword leaves in 0.15 s (up and out) just before the next one arrives; the last one stays
  to the end.
- `stack`: when a keyword enters, the one before it dims to `--muted` (0.3 s), so every earlier line is muted.
  Lines never move once placed: the column is laid out with every line from the start (centred vertically for the
  final count), and a line only fades and rises into its own slot.
- Nothing moves between words: no floating, no pulsing, no background motion.

## Variants

- `word`: one keyword at a time, centred, replacing the previous one. For a punchy beat or a single idea.
- `stack`: keywords pile up top to bottom, left-aligned; earlier ones dim to `--muted`. For a list the viewer should
  see as a whole at the end.

## Assets

- None: only the brand fonts from `assets/brand.css`.

## Gotchas

- Write the keywords in the HTML, not from the script: what the agent edits and what the author reviews is the
  markup. If a script ever inserts text, give it a brand family; the warm-up in `brand.css` already loads both fonts
  before the first frame, so no fallback font shows.
- The size-from-character-count rule is tuned for Poppins ExtraBold; a wider brand font can overflow. Check the
  snapshot and lower the `MAX` sizes in the script if a word touches the edge.
- The number's block ends just under Poppins' comma. A title font whose comma or old-style digits hang lower (Arial Black,
  Georgia) needs its bottom `inset` checked, and the `margin-bottom` that keeps the unit clear of it.
- `.n` is a plain number (`^\d+(\.\d+)?$`). `1,000` or `$9` inside `.n` is never counted (it shows as written, static);
  to count it, write `1000` and put the symbol or unit in `.unit`.
- Use the words the author actually says, at the times they say them (from the transcript), so screen and voice
  agree; a synonym on screen reads as a mistake.
- Never write the key word in `--accent-text`: at this size a light palette's is brown (`illustration.accent_vars`).
  The look comes from `.acc` in every palette, so `recolor` needs no edit of the page.
- The dim color is read from the brand variables in the script (`getComputedStyle`), never written as a literal.
