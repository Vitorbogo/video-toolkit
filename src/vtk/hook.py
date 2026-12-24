"""The hook overlay: a short text drawn over the opening of the final video, while the author already speaks.

The Shorts feed autoplays the opening, not the cover: its first second and a half is what the viewer judges before
swiping. edit.json's "hook" puts a short sentence on screen there, the way a cover carries a title:

    "hook": {"text": "Nobody tells you this", "style": "boxed", "until": 1.5}

- text: the author's own words (their first sentence, or a few words of it), in the spoken language. Never invented.
- style: "boxed" (the text on boxes, one per line: brand colors.ink box, colors.surface text, the BOXED slots that
  thumb.py's "boxed" cover layout draws with too) or "quote" (the text in
  quote marks, colors.ink with a colors.surface outline, over a thin colors.accent rule). Font: the brand's
  fonts.title. Required: which look an author keeps is their preference (profile/<author>/brand.md, "Hook").
- until: final time (s) the hook leaves the screen; DEFAULT_UNTIL when left out. It must end inside the first piece
  (the opening sentence), so the hook never outlives the words it comes from.
Left out: no overlay (the default; the video as it would be without the feature).

The hook is a short's (the preset's "kind" "short", preset.kind): the edit-video skill proposes one only there. A long
video gets none unless edit.json asks for it, and then it is drawn and checked the same way (DEFAULT_UNTIL and the
"until" rule still hold: the hook belongs to the opening sentence, whatever the kind).

Craft rules: the hook is drawn over the playing video (never a frozen frame or a title card before the speech), for
DEFAULT_UNTIL s (long enough to read a few words, short enough to be gone before the second sentence); it sits at the
preset's "hook" block "top" and must end above the caption strip (checked: a hook over the first caption line hides
both); text that doesn't fit shrinks from "size" to "size_min", then is refused, like thumb.py's covers.

The look comes from the brand slots (src/vtk/brand.py: presets/illustration/brand.json and the video's author's
profile/<author>/brand.json over it, then the video's palette, as the illustrations read them: src/vtk/palette.py. On a
light palette "boxed" is light text on a dark box); sizes, padding and position from the preset's "hook"
block (every base preset in presets/ has one, vertical or horizontal). render.py draws it on the captioned clips that
start before `until` (final time, so a J/L-cut on the first join doesn't move it) and never on clean.mp4.
"""
import os

from vtk import captions
from vtk.preset import resolve

STYLES = ("boxed", "quote")
KEYS = ("text", "style", "until")
DEFAULT_UNTIL = 1.5  # craft rule: the first ~1.5 s are the feed's real thumbnail
QUOTES = ("“", "”")


class HookError(ValueError):
    """A hook render can't draw: the message is for the author (cuts.py and render.py exit with it)."""


def check(h, first):
    """edit.json's "hook" -> {"text", "style", "until"} (until filled), or None when absent. first: the first piece's
    length in final time (s). Raises HookError on an empty text, an unknown style or key, or an until past first."""
    if h is None: return None
    where = "\"hook\" in edit.json"
    if not isinstance(h, dict):
        raise HookError(f"{where} must be an object {{\"text\", \"style\", \"until\"}}, not {h!r}")
    extra = [k for k in h if k not in KEYS]
    if extra:
        raise HookError(f"{where}: unknown key {', '.join(map(repr, extra))} (allowed: {', '.join(KEYS)})")
    text = h.get("text")
    if not isinstance(text, str) or not text.strip():
        raise HookError(f"{where}: \"text\" must be the author's words, not {text!r}")
    style = h.get("style")
    if style not in STYLES:
        raise HookError(f"{where}: \"style\" must be one of {', '.join(STYLES)}, not {style!r}")
    until = h.get("until", DEFAULT_UNTIL)
    if isinstance(until, bool) or not isinstance(until, (int, float)) or until <= 0:
        raise HookError(f"{where}: \"until\" must be a number of seconds above 0, not {until!r}")
    if until > first + 1e-6:
        raise HookError(f"{where}: \"until\" {until:g} s is past the first piece ({first:.1f} s, final time): the hook "
                        "belongs to the opening sentence; set a shorter \"until\"")
    return {"text": " ".join(text.split()), "style": style, "until": until}


def _rgb(h):
    return tuple(int(h.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)) + (255,)


def _wrap(words, f, maxw):
    lines, cur = [], []
    for w in words:
        if cur and f.getlength(" ".join(cur + [w])) > maxw: lines.append(cur); cur = []
        cur.append(w)
    if cur: lines.append(cur)
    return [" ".join(x) for x in lines]


BOXED = ("ink", "surface")  # the "boxed" look's brand slots (box, text): the default brand's are dark text on light


def boxed_lines(d, lines, f, cx, y, lh, pad_x, pad_y, gap, brand):
    """The "boxed" look, shared with thumb.py's "boxed" cover layout (one source for its colours: brand's BOXED
    slots): each line on its own box, centred on cx, the first box's top at y, gap between boxes.
    -> (y below the last box plus gap, [box rectangles])."""
    box, text = (_rgb(brand["colors"][c]) for c in BOXED)
    rects = []
    for ln in lines:
        lw = f.getlength(ln)
        x0 = cx - lw / 2 - pad_x
        rects.append((x0, y, x0 + lw + 2 * pad_x, y + lh + 2 * pad_y))
        d.rectangle(list(rects[-1]), fill=box)
        d.text((cx, y + pad_y + lh / 2), ln, font=f, fill=text, anchor="mm")
        y += lh + 2 * pad_y + gap
    return y, rects


def picture(h, P, brand, width, k=1.0):
    """The hook of check() as a transparent RGBA image `width` wide (the canvas at scale k) -> (image, y), y the
    top of the image on the canvas. Raises HookError when the preset has no "hook" block, the text doesn't fit even
    at size_min, or the block reaches the caption strip."""
    from PIL import Image, ImageDraw, ImageFont
    cfg = P.get("hook")
    if not cfg:
        raise HookError("hook: the preset has no \"hook\" block (sizes and position): base it on "
                        "a base preset in presets/ (tiktok-vertical, camera-vertical, youtube-horizontal...)")
    even = lambda x: int(round(x * k / 2)) * 2
    px = lambda x: max(1, int(round(x * k)))
    boxed = h["style"] == "boxed"
    pad_x, pad_y, gap = px(cfg["pad_x"]), px(cfg["pad_y"]), px(cfg["gap"])
    maxw = width - 2 * px(cfg["margin_x"]) - (2 * pad_x if boxed else 0)
    words = (h["text"] if boxed else QUOTES[0] + h["text"] + QUOTES[1]).split()
    fpath = resolve(brand["fonts"]["title"]["file"])
    for size in range(px(cfg["size"]), px(cfg["size_min"]) - 1, -2):
        f = ImageFont.truetype(fpath, size)
        if max(f.getlength(w) for w in words) > maxw: continue
        lines = _wrap(words, f, maxw)
        if len(lines) <= cfg["max_lines"]: break
    else:
        raise HookError(f"hook: {h['text']!r} does not fit even at font size {cfg['size_min']} ({cfg['max_lines']} "
                        "lines): shorten the text")
    lh = int(size * cfg["line_height"])
    stroke = 0 if boxed else max(1, size // 14)
    rule = 0 if boxed else px(cfg["rule"])
    step = lh + (2 * pad_y + gap if boxed else 0)
    height = step * len(lines) - (gap if boxed else 0) + (gap + rule if rule else 0) + 2 * stroke
    top = even(cfg["top"])
    sub = P["subtitles"]
    cap_top = even(P["canvas"]["h"]) - even(sub["margin_v"]) - captions.strip_height(sub, k)
    if top + height > cap_top:
        raise HookError(f"hook: {h['text']!r} reaches the caption strip (it ends at {(top + height) / k:.0f} px, the "
                        f"captions start at {cap_top / k:.0f} px): shorten the text or raise the preset's hook \"top\"")
    ink, surface, accent = (_rgb(brand["colors"][c]) for c in ("ink", "surface", "accent"))
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    y = stroke
    if boxed:
        boxed_lines(d, lines, f, width / 2, y, lh, pad_x, pad_y, gap, brand)
    else:
        for ln in lines:
            d.text((width / 2, y + lh / 2), ln, font=f, fill=ink, anchor="mm", stroke_width=stroke, stroke_fill=surface)
            y += step
    if rule:
        rw = max(f.getlength(ln) for ln in lines) * 0.4
        d.rectangle([(width - rw) / 2, y + gap, (width + rw) / 2, y + gap + rule - 1], fill=accent)
    return img, top


def write(h, P, brand, width, k, path):
    """picture() saved as a PNG at path -> (path, y)."""
    img, y = picture(h, P, brand, width, k)
    img.save(path)
    return os.path.abspath(path), y
