"""Captions drawn with Pillow (the Mac's ffmpeg has no libass). How a caption looks, at render time; what it says and
where a sentence breaks is caption_text.py, at cut time. The preset's subtitles "style":
  - "karaoke" (the default, the vertical presets): the whole sentence on up to LINES lines of max_chars_per_line,
    the spoken word in "highlight";
  - "line" (the horizontal presets): one discreet line at the bottom, wrapped by pixel width (the font at "size")
    inside the caption area "x"/"w" (canvas px; absent: the whole width), each line of a caption shown in turn while
    its words are spoken, no word highlight unless "highlight_word": true. With views (src/vtk/shots.py) the area
    follows each clip's view: for_view().
A video's palette (src/vtk/palette.py) gives "highlight" and "outline_color"; "color" stays the preset's. It also sets
"descender_room": the strip's bottom cuts the outline under a "g" by a few px, unseen where the ground has the outline's
color (the default), so only a palette's captions get the room, below the strip, and no other video renders again.
Whether captions are burned in at all: burned(), edit.json "burn_captions" over the default by the preset's kind.
Craft rule: a short's are burned (the feed plays it muted) and a long video's are not (YouTube viewers turn uploaded
subtitles on or off; its captions go to an .srt, src/vtk/srt.py). Craft rule: the line is centered on the picture the
viewer sees and never under the camera box, so its area follows the clip's view (for_view).

Each plan.json piece has "ev": [[x0, x1, text], ...] (times relative to the piece start) and, when it came from
cuts.py, "wt": [[start of each word], ...], parallel to "ev". If the text was edited in review and the number of
words changed (or the plan is old, without "wt"), each word's time is estimated from its length within the event.

render.py calls overlay(): one transparent PNG per state (sentence + active word) and an ffmpeg concat list
with each one's duration. The strip sits with the text baseline margin_v above the bottom of the frame.

The strip holds LINES lines of max_chars_per_line (the preset's subtitles): a longer text would draw its top line
above the strip, under the slide panel. cuts.py splits each event to fit (fits()); here a block that still doesn't
fit (text edited in review) is split again.
"""
import os

from vtk import lang, preset

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_FONT = "assets/fonts/Poppins-ExtraBold.ttf"
LINES = 2  # lines the karaoke caption strip holds (overlay's height)
STYLES = ("karaoke", "line")


def style(sub):
    """The subtitles' style: "karaoke" when the preset names none."""
    return sub.get("style", "karaoke")


def lines(sub):
    """Lines the caption strip holds: LINES for karaoke, 1 for line."""
    return 1 if style(sub) == "line" else LINES


def burned(P, edit):
    """Are the captions burned into the picture? edit.json "burn_captions" (true or false) when set; else a short's
    are (watched muted in the feed) and a long video's are not: it gets an .srt (src/vtk/srt.py). Raises ValueError
    on a value other than true or false."""
    v = edit.get("burn_captions")
    if v is None:
        return preset.kind(P) == "short"
    if not isinstance(v, bool):
        raise ValueError(f"\"burn_captions\" in edit.json must be true or false, not {v!r}")
    return v


def for_view(P, view):
    """P's subtitles for a clip shown in `view` (src/vtk/shots.py; None: a preset without views), with the line
    style's caption area moved to fit that view (craft rule, module docstring); the same dict when nothing moves
    (karaoke, or no view). In "camera" and "screen" (no camera box) it spans the canvas, the area's x kept at both
    edges; in "pip" it ends x before the box (preset.camera_box) when the box sits beside the caption strip, on the
    box's wider side."""
    sub = P["subtitles"]
    if view is None or style(sub) != "line": return sub
    W = P["canvas"]["w"]; m = sub.get("x", 0); x0, x1 = m, m + sub.get("w", W - m)
    if view != "pip":
        x0, x1 = m, W - m
    else:
        bx, by, bw, bh = preset.camera_box(P)
        bottom = P["canvas"]["h"] - sub["margin_v"]
        if by < bottom and bottom - strip_height(sub) < by + bh and bx < x1 and x0 < bx + bw:
            x0, x1 = max(((x0, min(x1, bx - m)), (max(x0, bx + bw + m), x1)), key=lambda a: a[1] - a[0])
    return sub if (x0, x1 - x0) == (sub.get("x", 0), sub.get("w", W - m)) else dict(sub, x=x0, w=x1 - x0)


def split(n, cost):
    """The best split of n words into consecutive pieces, [(i, j)] (words i..j-1 each): the one with the smallest
    sum of cost(i, j), tuples added element by element and compared in order (so each element outranks the next);
    cost None = that piece is not allowed. The one search behind wrap (lines) and caption_text (captions)."""
    best = [((), 0)] + [(None, None)] * n  # (total cost, start of the last piece)
    for j in range(1, n + 1):
        for i in range(j):
            if best[i][0] is None: continue
            c = cost(i, j)
            if c is None: continue
            tot = tuple(x + y for x, y in zip(best[i][0], c)) if best[i][0] else c
            if best[j][0] is None or tot < best[j][0]: best[j] = (tot, i)
    out, j = [], n
    while j: out.insert(0, (best[j][1], j)); j = best[j][1]
    return out


def wrap(text, line_chars, lang_preset=None, width=len):
    """The caption's lines, as overlay() draws them, chosen in this order: as few as fit line_chars (a longer word
    takes a line of its own); fewest breaks lang.break_cost forbids (after "a", "alguma", "quando"..., before
    "de"); the most natural breaks (after punctuation, before "e"); then balanced. lang_preset=None (language
    unknown): only punctuation and balance count. width: a line's width, in line_chars' unit (len: characters; the
    line style passes the font's pixel width)."""
    ws = text.split()

    def cost(i, j):
        n = width(" ".join(ws[i:j]))
        if n > line_chars and j - i > 1: return None
        b = lang.break_cost(ws[j - 1], ws[j], lang_preset) if j < len(ws) else 0.0
        return 1, int(b >= lang.NEVER), b, n * n
    return [" ".join(ws[i:j]) for i, j in split(len(ws), cost)]


def forbidden_breaks(lines, lang_preset):
    """How many of the breaks between lines lang.break_cost forbids."""
    return sum(lang.break_cost(a.split()[-1], b.split()[0], lang_preset) >= lang.NEVER for a, b in zip(lines, lines[1:]))


def fits(text, line_chars, lines=LINES):
    """Does the text take at most `lines` lines of line_chars?"""
    return len(wrap(text, line_chars)) <= lines


def words(ev, wt=None):
    """One event [x0, x1, text] -> [(start, end, word)] relative to the piece."""
    x0, x1, text = ev[0], ev[1], ev[2]
    ws = text.split()
    if not ws:
        return []
    if wt and len(wt) == len(ws) and all(a <= b for a, b in zip(wt, wt[1:])):
        starts = [min(max(t, x0), x1) for t in wt]
    else:  # no per-word timing: split by length (plus 1 for the space)
        tot = sum(len(w) + 1 for w in ws); starts, t = [], x0
        for w in ws:
            starts.append(t); t += (x1 - x0) * (len(w) + 1) / tot
    ends = starts[1:] + [x1]
    return [(round(a, 3), round(b, 3), w) for a, b, w in zip(starts, ends, ws)]


def blocks(ws, max_chars, line_chars=None):
    """Splits an event's words into blocks of up to max_chars that take at most LINES lines of line_chars (what fits
    on screen at once)."""
    out, cur = [], []
    for w in ws:
        text = " ".join(x[2] for x in cur + [w])
        if cur and (len(text) > max_chars or (line_chars and not fits(text, line_chars))):
            out.append(cur); cur = []
        cur.append(w)
    if cur: out.append(cur)
    return out


def by_line(ws, wrapped):
    """An event's words [(start, end, word)] -> one block per line of wrapped (its text's lines, in order)."""
    out, i = [], 0
    for ln in wrapped:
        n = len(ln.split()); out.append(ws[i:i + n]); i += n
    return [b for b in out if b]


def states(seg, max_chars, line_chars=None, split=None):
    """Plan piece -> [(start, end, block_words, active_index)], in order, without overlap. split: words -> blocks in
    place of blocks() (the line style's one line at a time)."""
    wts = seg.get("wt") or []
    out = []
    for k, ev in enumerate(seg["ev"]):
        ws = words(ev, wts[k] if k < len(wts) else None)
        for b in (split(ws) if split else blocks(ws, max_chars, line_chars)):
            for i, (a, z, _) in enumerate(b):
                out.append((a, z, [w[2] for w in b], i))
    clean, t = [], 0.0
    for a, z, b, i in sorted(out, key=lambda e: e[0]):
        a = max(a, t)
        if z - a > 0.001:
            clean.append((a, z, b, i)); t = z
    return clean


def font_path(sub):
    p = sub.get("font_file", DEFAULT_FONT)
    return p if os.path.isabs(p) else os.path.join(ROOT, p)


def check_font(sub):
    """Aborts with a clear message if the caption font doesn't exist (without it Pillow would fall back to an ugly font)."""
    if not os.path.exists(font_path(sub)):
        raise SystemExit(f"captions: font {font_path(sub)} not found (subtitles.font_file in the preset, relative to the root).")


def _rgb(h):
    h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def strip_height(sub, k=1.0):
    """Height of the caption strip (lines(sub) lines of the preset's subtitles at scale k): its bottom sits margin_v
    above the bottom of the frame. The one place both the render (overlay) and the covers (thumb.strip) measure it."""
    size = max(8, int(round(sub["size"] * k)))
    lh = int(size * 1.22); stroke = max(2, int(round(sub["outline"] * k)))
    return (lh * lines(sub) + stroke * 4 + 8) // 2 * 2


def room_below(sub, font, k=1.0):
    """px the caption PNG runs on below its strip ("descender_room"), so the outline under the lowest glyph is whole. The
    strip itself (strip_height) and the text's place in the frame don't move: the covers and the hook measure those."""
    if not sub.get("descender_room", False): return 0
    size = max(8, int(round(sub["size"] * k))); stroke = max(2, int(round(sub["outline"] * k)))
    return max(0, sum(font.getmetrics()) - int(size * 1.22) - stroke + 2) // 2 * 2


def overlay(seg, folder, prefix, sub, width, k=1.0, lang_preset=None):
    """Writes the PNGs and the concat list in `folder`; returns (list_path, strip_height). lang_preset: the spoken
    language's preset (lang.load), for the line breaks (wrap)."""
    from PIL import Image, ImageDraw, ImageFont
    size = max(8, int(round(sub["size"] * k)))
    f = ImageFont.truetype(font_path(sub), size)
    lh = int(size * 1.22); stroke = max(2, int(round(sub["outline"] * k)))
    height = strip_height(sub, k); below = room_below(sub, f, k)
    color, hl, edge = _rgb(sub.get("color", "#FFFFFF")), _rgb(sub.get("highlight", "#F5A623")), _rgb(sub.get("outline_color", "#141B28"))
    sp = ImageDraw.Draw(Image.new("RGBA", (1, 1))).textlength(" ", font=f)
    line = style(sub) == "line"
    if line:  # one line at a time, by pixel width inside the caption area; the spoken word only if asked
        ax = sub.get("x", 0) * k; aw = sub.get("w", width / k - sub.get("x", 0)) * k
        px = lambda t: ImageDraw.Draw(Image.new("RGBA", (1, 1))).textlength(t, font=f)
        fit = lambda ws: wrap(" ".join(w[2] for w in ws), aw - 2 * stroke, lang_preset, px)
        split = lambda ws: by_line(ws, fit(ws))
        if not sub.get("highlight_word", False): hl = color
    else:
        ax, aw, split = 0, width, None

    def draw(block, active, name):
        img = Image.new("RGBA", (width, height + below), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
        rows, i = [], 0
        for ln in ([" ".join(block)] if line else wrap(" ".join(block), sub["max_chars_per_line"], lang_preset)) or [""]:
            n = len(ln.split()); rows.append(list(range(i, i + n))); i += n
        top = height - stroke * 2 - lh * len(rows)
        for li, idx in enumerate(rows):
            lw = sum(d.textlength(block[j], font=f) for j in idx) + sp * (len(idx) - 1)
            x, y = ax + (aw - lw) / 2, top + li * lh
            for j in idx:
                d.text((x, y), block[j], font=f, fill=hl if j == active else color, stroke_width=stroke, stroke_fill=edge)
                x += d.textlength(block[j], font=f) + sp
        img.save(os.path.join(folder, name))

    empty = f"{prefix}-empty.png"
    Image.new("RGBA", (width, height + below), (0, 0, 0, 0)).save(os.path.join(folder, empty))
    st = states(seg, sub["max_chars_per_event"], sub["max_chars_per_line"], split)
    if hl == color:  # nothing highlighted: one image per block on screen, not one per word
        runs = []
        for a, z, b, i in st:
            if runs and runs[-1][2] == b and a <= runs[-1][1] + 0.001: runs[-1] = (runs[-1][0], z, b, runs[-1][3])
            else: runs.append((a, z, b, i))
        st = runs
    entries, t = [], 0.0
    for n, (a, z, block, active) in enumerate(st):
        if a > t + 0.001: entries.append((empty, a - t))
        name = f"{prefix}-{n:03d}.png"; draw(block, active, name)
        entries.append((name, z - a)); t = z
    entries.append((empty, 1.0))  # covers the end of the clip; render cuts it with -t
    list_path = os.path.join(folder, f"{prefix}.txt")
    with open(list_path, "w", encoding="utf-8") as fh:
        fh.write("ffconcat version 1.0\n")
        for name, d in entries: fh.write(f"file '{name}'\nduration {d:.3f}\n")
        fh.write(f"file '{empty}'\n")
    return list_path, height
