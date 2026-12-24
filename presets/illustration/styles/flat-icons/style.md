# flat-icons

Line icons and flat shapes: a few Lucide icons, each with a one-word label, connected by flat arrows, appearing one
at a time as the author names them. The ground is the video's (`var(--ground)`); icons are `--ink`, the one that
matters is in the accent or on it, arrows are `--muted`.

## Fits

- A process or a sequence of steps: idea, build, ship; input, process, output.
- A cycle or a loop: the last step feeds the first.
- A few concepts side by side, each with an obvious symbol (time, money, people, a file, a message, a lock).
- Clean, neutral explanations where `cards` would be too playful and `whiteboard` too sketchy.

## Doesn't fit

- More than ~5 icons at once: the panel gets crowded and each icon too small. Split it in two illustrations.
- Ideas with no clear symbol: an icon that needs explaining is worse than none (use `kinetic` for the words).
- Characters, faces and emotions: Lucide is line art, not people. Use `cards`.
- Long text: the burned-in captions already show every word. One or two words per label.

## Structure

- `#scene`: one clip, the diagram's own box (the example: 680×708, the 2×2 group), centred in the content box
  (`--content-*`: the whole panel on the vertical, the strip clear of the camera on 16:9). Size it to the group and
  keep ~70 px of ground around it inside the content box (vertical: up to ~740×710; 16:9: up to ~1250×940). Inside
  it, `#links` (one `<svg>`, its `viewBox` the scene's size, scene coordinates) behind the nodes.
- Node: `<div class="node" id="…">` placed with `left`/`top`, holding `.tile` (a 200 px box with the inlined
  Lucide `<svg>`) and `.label` (`brand-text`, 700, 50 px, `--ink`). Add `.key` to the node that matters (one per
  illustration).
- Icons are inlined, copied verbatim from the `.svg` file (license comment included): `fill="none"`,
  `stroke="currentColor"`, so the icon takes the `color` of its `.tile`. Size comes from CSS, not from the
  `width`/`height` attributes.
- Connections: flat arrows in `#links`, a `.shaft` (`--muted`, 12 px, round caps, `pathLength="1"`) and a solid
  `.head` triangle (`--muted`, round joins). Straight lines, no curves or wobble. Other flat shapes (a circle, a
  bar) use the same classes or brand variables through CSS.
- Layout in the example: a 2×2 cycle (nodes at x 0/420, y 0/424 in the scene), arrows in the 220 px and 140 px
  gaps between them.

## Motion

- Each node enters on the word that names it: the `.tile` pops in (0.4 s, from scale 0.6, `back.out(1.7)`), its
  label follows 0.12 s later (0.3 s, from slightly lower).
- The arrow into a node draws just before it (shaft 0.25 s, `power1.inOut`; head pops in 0.2 s, `back.out`), so
  arrow and node read as one beat.
- One short emphasis at most per illustration (the example: the first node bumps to 1.1× and back when the loop
  closes). Otherwise nothing moves once placed: no floating, no pulsing, no spinning icons.

## Variants

- `outline`: icons alone on the ground, 200 px, Lucide's 2 px stroke scaled up (~17 px); `--ink`, the key icon
  `--key-ink` on a `--key-fill` block: on a dark ground the accent and no block; on a light one, where the accent as a
  stroke would be brown or too faint, dark on a block of the accent. Light and airy.
- `tile`: the same outline icon (116 px) on a solid rounded tile (200 px, 48 px corners): `--surface` tile with
  an `--ink` icon, the key tile `--accent` with an `--accent-ink` icon. Heavier, reads like app icons.

## Assets

- Lucide (ISC; the Feather-derived icons also MIT; notices in `THIRD_PARTY_LICENSES.md`), the whole static set
  at a pinned version. Not in git: the first `icons` command downloads it once with `npm` (needs internet that
  once) into `.cache/`; offline after that.
- Find an icon: `bin/py src/vtk/illustration.py icons find <word>...`, which matches icon names and Lucide's own
  tags (synonyms): `find time` gives `timer`, `clock`, `hourglass`… Exact name first, then names containing the
  word, then tags. Preview one by reading its `.svg` (a few lines of paths).
- Add them to the video: `bin/py src/vtk/illustration.py icons add --name <name> <icon>...` copies each `.svg`
  into `videos/<name>/illustration/assets/` (after `init`; an unknown name copies nothing and lists close ones).
  Then inline each one's markup in `index.html` so `color` reaches it. A plain `<img>` of the file can't take
  brand colors.

## Gotchas

- Never `fill` a Lucide path: the icons are open strokes, and a fill turns them into blobs. Color an icon only
  through `color` on its container (`stroke="currentColor"`); the tile's solid color goes on `.tile`, behind the
  icon, never on the paths.
- Keep the icon's `stroke-width="2"` and scale the whole `<svg>`: the stroke grows with it and stays consistent
  between icons. A thinner stroke disappears on a phone; a different width per icon looks broken.
- On an accent fill, an icon or text takes `--accent-ink` (`init` picks whichever of `ground`, `surface` and
  `ink` reads best on it), never one of those directly: which one reads changes with the palette.
- Arrows stay `--muted`; the accent is for the one key icon or tile only, so it keeps meaning "this one".
