# screens

A software window drawn in the brand's colors, flat and detailed, that behaves like the real thing: messages are
typed, sent and answered, code is written, highlighted and changed, on the word that names it. Generic windows, never
a copy of a real product. The window is a React component; the video's content is data in `content.js`.

## Fits

- A conversation the author tells or quotes: with an AI assistant, a client, a teammate.
- What was asked and what came back, when the wording itself is the point.
- Showing how a tool is used when there is no recording of it.
- A few lines of code the author walks through, and the change that fixes them.
- A command and what it printed, failure then success included.

## Doesn't fit

- A screen that can be shown: a recording or a screenshot of the real one beats a redraw. A real editor or terminal
  with small text included: zoom in on it first.
- A real product's look (its logo, its layout): it dates fast and carries a trademark.
- An invented exchange or output passed off as a real one: a person's or a company's words, and what a program
  printed, are approved with the author.
- A table, a form or a person reacting: use `cards`. One keyword or number: use `kinetic`.
- Long messages: three lines each at most (the captions already show every word).
- A whole file or a full log: keep the lines the video talks about (Structure: how much fits).

## Structure

- `content.js`: the only file to edit. `init` writes it with the example's content, and its comments document every
  field. Every word on screen is there, in the video's spoken language, the composer's placeholder included. Times are
  seconds, from `marks`.
- `index.html`: keep as it is. `#content` is one clip over the content box (`--content-*`: the whole panel on the
  vertical, the strip clear of the camera on 16:9); the window is drawn into `#screen`, centred.
- `assets/page.js`: the components, bundled by `init` from this style's `src/`. Not edited; it holds no content, so a
  change to `content.js` needs only a new `snapshot` or `render`.
- Text is 40 px or more. `chat`: 44 px for messages on the vertical, 54 px on 16:9, 40 px for the secondary lines.
  `code` and `terminal`: the largest size, up to 48 px (54 on 16:9), at which everything fits, all lines counted, the
  removed ones and those still to come included. The most that fits, at 40 px:

  | | vertical | 16:9 |
  |---|---|---|
  | `code` | 11 lines of 28 characters, indent included | 14 of 49 |
  | `terminal` | 11 rows of 28 characters (a command: 27) | 14 of 49 (48) |

  Each digit more in the line numbers takes one character (with a line 10: 27 and 48). Nothing scrolls. A longer line of
  code is refused, since where to break it is the author's; a longer terminal line takes a second row, and is refused
  past that.
- Syntax colors by the `file`'s extension: JavaScript and TypeScript (`js`, `jsx`, `mjs`, `cjs`, `ts`, `tsx`, `mts`,
  `cts`), Python (`py`), `json`, `sql`, shell (`sh`, `bash`, `zsh`). Any other is plain text.
- Colors: `surface` window, `line` borders, `accent` for the author's own messages (its text in `ground`, `surface` or
  `ink`, whichever reads best: `init` picks it and warns when none reaches 4.5:1; say it to the author, only another
  accent fixes it), `surface` mixed with `muted` for the other side's, `success` for the presence dot.
  In `code` and `terminal`: `--accent-text` keywords, numbers (mixed with `ink`) and the prompt, `accent` the
  highlight's bar (its fill is `surface` mixed with `muted`; with a `tone`, both are `danger` or `success`; on an added or a removed line, the bar alone), `success` strings, added lines and
  successes, `danger` removed lines and errors, each moved towards `ink` until it reads (4.5:1) on every ground. An
  added or a removed line also has its sign, a success or an error its mark.

## Motion

- A message lands on its `at`. A sent one is typed in the composer just before and travels from there to its place; a
  received one is announced by bouncing dots that widen into it, readable within ~0.3 s.
- The thread fills from the top and scrolls only once it is full; the window is no taller than the thread needs. It
  comes to rest with every message whole, so one that no longer fits goes completely and leaves room below.
- `code`: a line typed is all there on its `at`; a highlight is over its line on its `at` and stays until the next
  step starts, 1 s at least (what is typed after it is typed faster, or refused); on an added or a removed line it is
  only the bar at the edge, and the line keeps its own color; a change makes room first, and on its `at` the old line
  is marked removed and the new one is under it.
- `terminal`: a command is typed just before its `at`, when it is entered; an output line is there on its `at`, or
  within 0.15 s when that is its command's. The prompt comes back after the last output before the next command.
- `enter` brings the window in on the word that introduces it; `leave` takes it away. The window keeps one size.
  Nothing else moves.

## Variants

- `chat`: a conversation with one other side, in its window
- `code`: an editor with one file: lines typed, highlighted, changed as a diff
- `terminal`: commands typed at a prompt and what they print

## Assets

- The components are adapted from cinetic (MIT), the icons are Lucide's (ISC) and the code font is JetBrains
  Mono SemiBold (OFL, in `assets/`, the style's own: the brand has no slot for one): notices in
  `THIRD_PARTY_LICENSES.md`. A new icon: `icons find <word>`, then its paths go in `src/icons.tsx`.
- React and esbuild, pinned: the first `init` of this style on a machine installs them with `npm` into `.cache/`
  (needs internet that once); offline after that.

## Gotchas

- Content that can't be shown stops `snapshot` and `render` with a `content.js: ...` message saying what to change: an
  unknown field, a name too long for the header, a message over three lines, one too close to what comes before it, one
  with too little time to be read before the end, `leave` or the message that pushes it out of a full thread; a line of
  code too wide, more lines than fit, a step naming a line that isn't there or that two lines match.
- A closing message on the video's last word is refused for that reason: put its `at` earlier, on the sentence's first
  words.
- `at` is when the message can be read, not when its typing starts: that is worked out backwards from it, as far back
  as the message above allows. Two messages on close words: join them, or move the first earlier.
- A step of `code` names its line by a part of its text at that moment: after a change, the new line's text. Of several
  alike (`}`, a repeated `save();`), `nth: 2` is the second from the top; `through` takes the first from its start down.
- Lines on close words, or on the same one, are read one after another, the code there from the start included: 1 s for
  the first and 0.33 s for each one more, all before the end or `leave`.
- A new line of `code` on top of the first one (an import): `before` it, instead of `after`.
- The comments in `content.js` say how to write a backtick or a `${` inside the code.
- Messages that set the scene go in with `at` at or before `enter`: they are there when the window shows, and an empty
  thread is not left waiting for the first word.
- Changing `src/` (a new variant, a fix): `init --force` bundles it again and rewrites `content.js`, so keep a copy of the
  video's content first. State is a pure function of the time asked for (`useFrame`): no `useState`, no effects, no timers,
  since HyperFrames asks for the frames in any order.
