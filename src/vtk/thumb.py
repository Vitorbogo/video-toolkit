#!/usr/bin/env python3
"""Generates covers (9:16 and 16:9) deterministically from the final video.

Same video + same time + same texts + same preset = same image (nothing random).

Spec (videos/<name>/thumb.json). Option keys: time_s, face_x, title, highlight, kicker, footer.
  - Valid at the top level, in a format block ("vertical": {...}, "youtube": {...}), in a variant and in the
    variant's format block. Precedence: top < format < variant < variant format < --time/--face-x.
    So a different title on the 16:9 goes in "youtube": {"title": .., "highlight": ..} (no second spec needed).
  - "variants": [{"name": "A", ...}, ...] generates one pair of covers per variant
    (cover_<name>_9x16_1080x1920.png / cover_<name>_16x9_1280x720.png); without variants: cover_9x16_... and cover_16x9_...
  - "formats": ["youtube", "vertical"] (top level only): which covers to make. Default from the video's kind (its
    preset.json "kind", preset.kind): a short makes both; a long video only the 16:9, its primary cover (YouTube shows
    it in the feed, search and suggestions), and a 9:16 only when asked ("formats": ["youtube", "vertical"]).
    "formats" must keep every cover publish.py needs for the kind (publish.NEEDED; long: "youtube"; short: both, the
    9:16 for TikTok and the Short, the 16:9 for YouTube's custom thumbnail), so a missing one is refused here, at cover
    time, not later by publish.py. --only must name one of them.
  - highlight: word(s) of the title painted in the highlight colour. Compared without punctuation and case
    ("homem" finds "homem?"); several words = a sequence in the title. Not found: warning.
  - face_x (fraction 0-1 of the width) only affects the 16:9: centres the square face crop. The 9:16 uses the
    whole face strip, cut to a band around the face when it is taller than its face box (camera only).
    Without face_x it tries OpenCV (Haar), else the centre; with no detector (an OpenCV without its cascade file) a
    cover that needs face_x and has none is refused. The band's face_y comes from face.json, else Haar, else the
    centre (with no detector: said once).
  - Automatic neutral face (run src/vtk/face.py first; it writes face.json next to the spec):
    "time_s": "auto" uses the candidate at the variant's position (A = 1st, B = 2nd...); "auto:3" uses the 3rd.
    "face_x": "auto" centres the 16:9 on the face in that frame (or in the nearest analysed frame).
    The times used go to covers/covers.json, with each cover's file name (publish.py reads the covers and the
    TikTok frame from there).
  - "face_region": {"x", "y", "w", "h"} (top level only): this video's face strip, in pixels of its canvas (1080x1920
    vertical, 1920x1080 horizontal: a long video's face comes from its own 16:9 frame),
    when the layout's camera box doesn't match the video. Wins over the thumbnail preset's and over the layout
    (--layout); face.py reads it from the same file. Outside the canvas: error. Precedence: src/vtk/facestrip.py.
  - "layout": <name> (top level or variant; not in a format block: a layout gives both formats) draws one of the
    preset's "layouts" instead of the default arrangement: "reaction" (big face + 2 huge uppercase lines),
    "screen_banner" (the slide panel of the video's layout + a highlight-coloured banner with the title), "boxed" (the
    title on boxes, one per line, over the face: hook.py's boxed look, in the same brand slots, colors.ink boxes and
    colors.surface text, from brand.for_author(): presets/illustration/brand.json, the video's author's brand.json over
    it, as render.py
    reads them for the hook). No "layout" = the default arrangement, pixel
    for pixel as before layouts existed. Unknown name: error listing the valid ones. A kicker or footer the layout has
    no box for, or a highlight on a boxed title, is refused (set it to "" in that variant). screen_banner on a video
    whose layout has no slide (camera only) is refused. Which arrangement an author keeps is a preference: the skill
    copies it from profile/<author>/brand.md "Covers"; the code's default is the default arrangement.
  - "expression": "neutral" | "reaction" (top level or variant): which face "auto" picks. Default: the layout's
    ("reaction" for the reaction layout), else neutral. A non-neutral expression reads face_<expression>.json
    (face.py --expression <it>); one made for another expression is refused.
  - Keys starting with "_" are comments. Unknown key, wrong type or text that does not fit: error.
Craft rule (safe band): every layout box sits inside its format's "safe" band (9:16: y 240-1680, the 3:4 the profile
grid keeps), checked on the preset (check_layouts) and on what is drawn; a cover shows on the channel tab, in search
and on shelves, not in the Shorts feed (it autoplays the opening).
Craft rule (no blurred face): a layout box is filled by cutting the picture to its shape around the face; enlarging
past the preset's layouts.max_zoom is refused (use a taller face_region, or another layout). The default 16:9's face
square obeys it too (youtube-horizontal's 480x270 picture-in-picture would be enlarged 2.67x: use screen_banner).
Craft rule: the face strip never holds the burned captions (a caption across the chin is no cover): --name reads
clean.mp4 (render.py's picture without them, the same frames as final.mp4) when present, and the strip is the whole
camera box; on final.mp4, when they sit on the camera, facestrip.strip() keeps the larger side of it, and face.py
marks the faces that side cuts (EDGE).
Craft rule (9:16 face box): the title is the hook, so it keeps its natural size (the preset's, shrunk only to fit
max_lines) as long as the face box keeps face.min_h; the face box takes the room left between the title and the
footer (footer anchored at the bottom of the safe zone), up to face.max_h and never taller than the strip at the box
width (a face is never zoomed past the frame: a taller strip is cut around the face; a strip under min_h at that
width is refused: use a taller face_region), centred in that room. When the room is under min_h the title shrinks
toward size_min; if it still is, error (shorten the texts). A preset without face.min_h/max_h, or with the old
y_min, is refused (a full copy: add them, or inherit with "base").
Craft rule (YouTube thumbnail): every 16:9 cover is the size YouTube takes for a custom thumbnail and under its
file-size limit (presets/publish.json limits.youtube.thumbnail, also checked by publish.py), else refused before
anything is written: an upload YouTube rejects is no cover.
Craft rule (distinct variants, long video): two variants that draw the same 16:9 cover are refused: YouTube's Test &
Compare (up to 3 thumbnails, long videos only) learns nothing from twins. Vary the layout, expression, frame or text.
Long texts: the font shrinks until it fits (limits in the preset); if it still does not fit, error asking for shorter text.
Before writing, deletes from the output folder the cover_*.png this spec no longer generates (renamed/removed variant).

  python3 src/vtk/thumb.py --name <name>          # videos/<name>/clean.mp4 (else final.mp4) + thumb.json -> covers/
  python3 src/vtk/thumb.py --name <name> --only youtube
  python3 src/vtk/thumb.py --name <name> --sheet 3,20,48,75  # candidate sheet
  --video and --spec override the files of --name (and work without it).
  The face strip comes from thumb.json's "face_region", else the video's layout (src/vtk/facestrip.py):
  videos/<name>/preset.json, or --layout. A horizontal screen + camera video (render/views.json) takes the strip of
  the view at each cover's time, as face.py read it (--sheet too): the pip's box, the whole canvas on "camera". A
  "screen" stretch has no camera: a cover that draws a face there (the default arrangement, or a layout with a face
  box) is refused; screen_banner is not. A "camera" stretch has no screen: a layout with a screen box there is
  refused (it would show the camera).
  --face <face.json> (default: the one next to the spec) for the "auto" values.
  With --name below the "cover" step's edit level (edit.json "level", src/vtk/levels.py) it draws nothing and says
  it skipped.
"""
import argparse, functools, glob, io, json, os, re, sys, unicodedata
from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageOps

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.join(ROOT, "src") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import authors, brand as brand_mod, facestrip, ff, hook, levels, preset, publish
from vtk.face import EXPRESSIONS, files as face_files
from vtk import video as workspace

TEXTS = ("title", "highlight", "kicker", "footer")
OPTIONS = ("time_s", "face_x") + TEXTS
COVER = ("layout", "expression")  # top level and variant only: a layout gives both formats
FORMATS = ("vertical", "youtube")
KIND_FORMATS = {"short": FORMATS, "long": ("youtube",)}  # what a spec without "formats" makes (docstring)
PRESET_FMT = {"vertical": "vertical_9x16", "youtube": "youtube_16x9"}
DEFAULT_PRESET = "presets/thumbnail.json"
FILES = {"vertical": "cover%s_9x16_1080x1920.png", "youtube": "cover%s_16x9_1280x720.png"}  # in covers.json for publish.py

AUTO_T = re.compile(r"auto(:[1-9][0-9]*)?$")
hexrgb = lambda h: tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))
num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)


# ---------- spec ----------

def _check(d, where, valid, errors):
    if not isinstance(d, dict):
        errors.append("%s must be an object {...}" % where); return False
    for k, v in d.items():
        if k.startswith("_"): continue
        if k not in valid:
            errors.append("%s: unknown key '%s' (valid: %s)" % (where, k, ", ".join(valid)))
        elif k == "time_s" and not (isinstance(v, str) and AUTO_T.match(v)) and (not num(v) or v < 0):
            errors.append("%s.time_s must be a number >= 0, \"auto\" or \"auto:N\" (got %r)" % (where, v))
        elif k == "face_x" and v is not None and v != "auto" and (not num(v) or not 0 <= v <= 1):
            errors.append("%s.face_x must be a number between 0 and 1 or \"auto\" (got %r)" % (where, v))
        elif k in TEXTS and not isinstance(v, str):
            errors.append("%s.%s must be text (got %r)" % (where, k, v))
    return True


def variants(S):
    return S.get("variants") or [{}]


def formats_of(S, kind="short"):
    """The formats the spec makes, in FORMATS order: its "formats", else the video kind's (KIND_FORMATS)."""
    chosen = S.get("formats") or KIND_FORMATS[kind]
    return tuple(f for f in FORMATS if f in chosen)


def resolve(S, v, fmt, time=None, face_x=None):
    """Options of one cover: top < format < variant < variant format < CLI."""
    o = {"face_x": None, **{k: "" for k in TEXTS}}
    for layer in (S, S.get(fmt) or {}, v, v.get(fmt) or {}):
        o.update({k: layer[k] for k in OPTIONS if k in layer})
    if time is not None: o["time_s"] = time
    if face_x is not None: o["face_x"] = face_x
    o["layout"] = layout_of(S, v)
    return o


def layout_names(P):
    return [k for k in P.get("layouts") or {} if not k.startswith("_") and isinstance(P["layouts"][k], dict)]


def _check_cover(d, where, P, errors):
    """The keys valid at the top level and in a variant (both formats): layout and expression."""
    if "layout" in d and d["layout"] not in layout_names(P):
        errors.append("%s.layout: unknown layout %r (valid: %s; leave it out for the default one)"
                      % (where, d["layout"], ", ".join(layout_names(P))))
    if "expression" in d and d["expression"] not in EXPRESSIONS:
        errors.append("%s.expression must be one of %s (got %r)" % (where, ", ".join(EXPRESSIONS), d["expression"]))


def layout_of(S, v):
    """The layout name of a variant (variant < top level), or None for the default arrangement."""
    return v.get("layout", S.get("layout"))


def expression_of(S, v, P):
    """Which face face.py looked for, for this variant's "auto": its "expression", else its layout's, else neutral."""
    e = v.get("expression", S.get("expression"))
    if e: return e
    L = layout_of(S, v)
    return (P["layouts"][L].get("expression") if L else None) or "neutral"


def validate(S, P=None, kind="short"):
    """SystemExit listing every error of the spec. P: the thumbnail preset (its layout names; default: the base one).
    kind: the video's (preset.kind), which picks the formats a spec without "formats" makes."""
    if not isinstance(S, dict): sys.exit("spec: thumb.json must be an object {...}")
    P = P or preset.load(DEFAULT_PRESET)
    errors = []
    _check(S, "spec", OPTIONS + COVER + FORMATS + ("variants", "face_region", "formats"), errors)
    fs = S.get("formats")
    if "formats" in S and not (isinstance(fs, list) and fs and all(f in FORMATS for f in fs) and len(set(fs)) == len(fs)):
        errors.append("formats must be a list of %s, each at most once (got %r)" % (" and ".join(FORMATS), fs))
    elif "formats" in S and any(f not in fs for f in publish.NEEDED[kind]):
        errors.append("formats must include %s: publish.py needs %s for a %s video (got %r)"
                      % (" and ".join(publish.NEEDED[kind]), "both" if len(publish.NEEDED[kind]) > 1 else "it", kind, fs))
    _check_cover(S, "spec", P, errors)
    for f in FORMATS:
        if f in S: _check(S[f], f, OPTIONS, errors)
    if "variants" in S:
        vs = S["variants"]
        if not isinstance(vs, list) or not vs:
            errors.append("variants must be a list with at least one variant (or remove the key)")
        else:
            names = set()
            for i, v in enumerate(vs):
                where = "variants[%d]" % i
                if not _check(v, where, OPTIONS + COVER + FORMATS + ("name",), errors): continue
                _check_cover(v, where, P, errors)
                n = v.get("name")
                if not isinstance(n, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", n):
                    errors.append("%s.name is required: letters, digits, - or _ (goes in the file name; got %r)" % (where, n))
                elif n in names:
                    errors.append("%s.name repeated: %r" % (where, n))
                else:
                    names.add(n)
                for f in FORMATS:
                    if f in v: _check(v[f], "%s.%s" % (where, f), OPTIONS, errors)
    if not errors:
        for v in variants(S):
            for f in formats_of(S, kind):
                o, where = resolve(S, v, f), "%s%s" % ("variant %s, " % v["name"] if v else "", f)
                if not o["title"].strip(): errors.append("missing title (%s)" % where)
                if o.get("time_s") is None: errors.append("missing time_s (%s)" % where)
                L = layout_of(S, v)
                LF = P["layouts"][L][PRESET_FMT[f]] if L else {}
                for k in ("kicker", "footer") if L else ():
                    if o[k].strip() and k not in LF:
                        errors.append("layout %s has no %s (%s): set \"%s\": \"\" in that variant, or another layout"
                                      % (L, k, where, k))
                if o["highlight"].strip() and LF.get("title", {}).get("boxed"):
                    errors.append("layout %s draws its title on boxes, without a highlight (%s): set \"highlight\": "
                                  "\"\" in that variant" % (L, where))
    if errors: sys.exit("invalid spec:\n  - " + "\n  - ".join(errors))


def _has_auto(o):
    return isinstance(o.get("time_s"), str) or o.get("face_x") == "auto"


def auto_expressions(S, P=None, kind="short"):
    """The set of expressions whose face.json the (already validated) spec needs: those of the variants with an
    "auto" in time_s or face_x (expression_of), in the formats it makes. Empty when none has one."""
    P = P or preset.load(DEFAULT_PRESET)
    return {expression_of(S, v, P) for v in variants(S) for f in formats_of(S, kind) if _has_auto(resolve(S, v, f))}


def read_face(path, video, region=None, expression="neutral"):
    """face.json from face.py (face_<expression>.json for another expression: face.files). Warns if it was made from
    another video (stale analysis). Refuses one made on another face strip than region (final.mp4's above the
    captions, now clean.mp4's whole camera box): its face_x/face_y are fractions of that strip and would point
    elsewhere; and one made for another expression (a file without "expression" is neutral)."""
    run_it = "python3 src/vtk/face.py --video %s --out %s%s" % (
        video, os.path.dirname(path) or ".", "" if expression == "neutral" else " --expression " + expression)
    try:
        with open(path, encoding="utf-8") as f: R = json.load(f)
    except OSError:
        sys.exit("thumb.json uses \"auto\" (%s face), but %s was not found: run first\n  %s" % (expression, path, run_it))
    except ValueError as e:
        sys.exit("invalid face.json (%s): %s" % (path, e))
    if R.get("video") and R["video"] != os.path.basename(video):
        print("WARNING: %s was made from %s, not %s: run face.py again if the video changed"
              % (path, R["video"], os.path.basename(video)))
    if R.get("expression", "neutral") != expression:
        sys.exit("%s was made for the %s face, not the %s one this cover asks for: run\n  %s"
                 % (path, R.get("expression", "neutral"), expression, run_it))
    keys = ("x", "y", "w", "h")
    if region and R.get("strip") and [R["strip"].get(k) for k in keys] != [region[k] for k in keys]:
        sys.exit("%s was made on another face strip (%s) than this one (%s): the strip changed (face_region or layout), "
                 "so its face positions point elsewhere: run face.py again with the same face_region and --layout as "
                 "this run (python3 src/vtk/face.py --video %s --out %s)"
                 % (path, {k: R["strip"].get(k) for k in keys}, {k: region[k] for k in keys}, video,
                    os.path.dirname(path) or "."))
    return R


def auto(o, R, var_idx):
    """Replaces "auto" in time_s / face_x with the values from face.json. Sets face_y (not a spec key) from the same
    face.json frame when it has one: where a tall strip is cut for the cover."""
    t, c = o["time_s"], None
    if isinstance(t, str):
        n = var_idx + 1 if t == "auto" else int(t.split(":", 1)[1])
        cs = (R or {}).get("candidates") or []
        if not 1 <= n <= len(cs):
            sys.exit("time_s %r asks for candidate %d, but face.json has %d (face.py --candidates N)" % (t, n, len(cs)))
        c = cs[n - 1]; o["time_s"] = c["t"]
    if o.get("face_x") == "auto":
        if c is None:  # fixed time: face of the nearest analysed frame
            vs = [x for x in (R or {}).get("all") or [] if x[2] is not None]
            if not vs: sys.exit("face_x \"auto\" but face.json has no frames with a face")
            x = min(vs, key=lambda x: abs(x[0] - float(o["time_s"])))
            c = {"face_x": x[2], "face_y": x[3] if len(x) > 3 else None}
        o["face_x"] = c["face_x"]
    if c is not None and c.get("face_y") is not None: o["face_y"] = c["face_y"]
    return o


def parse_sheet(s):
    try: ts = [float(x) for x in s.split(",") if x.strip()]
    except ValueError: sys.exit("--sheet: use comma-separated times in seconds, e.g. 3,20,48.5 (got %r)" % s)
    if not ts or any(t < 0 for t in ts): sys.exit("--sheet: needs at least one time, all >= 0 (got %r)" % s)
    return ts


# ---------- highlight ----------

def norm(w):
    w = unicodedata.normalize("NFC", w).casefold()
    return "".join(c for c in w if not unicodedata.category(c).startswith("P"))


def highlight(words, hl_text):
    """Indices of the title words that form the highlight (a sequence, no punctuation, no case)."""
    d = [t for t in (norm(x) for x in hl_text.split()) if t]
    if not d: return set()
    toks, n, hl = [norm(w) for w in words], len(d), set()
    for i in range(len(toks) - n + 1):
        if toks[i:i + n] == d: hl.update(range(i, i + n))
    if not hl: print("WARNING: highlight %r does not appear in the title %r" % (hl_text, " ".join(words)))
    return hl


# ---------- text ----------

@functools.lru_cache(None)
def font(path, size):
    return ImageFont.truetype(path, size)


def wrap(words, f, maxw):
    """Breaks into lines (lists of indices) that fit in maxw. A word wider than maxw stays alone (fit avoids it)."""
    lines, cur = [], []
    for i in range(len(words)):
        if not cur or f.getlength(" ".join(words[j] for j in cur + [i])) <= maxw: cur.append(i)
        else: lines.append(cur); cur = [i]
    if cur: lines.append(cur)
    return lines


def fit(text, fpath, cfg, maxw, max_h=None, name="text", extra=0):
    """Largest font (from cfg.size down to cfg.size_min, 2 at a time) where the longest word fits in maxw, the text
    fits in cfg.max_lines lines and the block (lines x (line_height + extra)) in max_h. -> (font, words, lines,
    line height). extra: height each line adds (a boxed title's padding and gap)."""
    words = text.split()
    for size in range(cfg["size"], cfg["size_min"] - 1, -2):
        f, lh = font(fpath, size), int(size * cfg["line_height"])
        if max(f.getlength(w) for w in words) > maxw: continue
        lines = wrap(words, f, maxw)
        if len(lines) > cfg["max_lines"] or (max_h is not None and len(lines) * (lh + extra) > max_h): continue
        return f, words, lines, lh
    sys.exit("%s does not fit on the cover even at font size %d (width %d px, up to %d lines%s): shorten the text: %r"
             % (name, cfg["size_min"], maxw, cfg["max_lines"], "" if max_h is None else ", height %d px" % max_h, text))


def block_h(t):
    f, words, lines, lh = t
    return (len(lines) - 1) * lh + f.getbbox(" ".join(words[i] for i in lines[-1]))[3]


def draw_lines(d, x, y, t, color, boxes, name, hl=(), color_hl=None):
    f, words, lines, lh = t
    for line in lines:
        cx = x
        for i in line:
            d.text((cx, y), words[i], font=f, fill=color_hl if i in hl else color); cx += f.getlength(words[i] + " ")
        boxes.append((name, d.textbbox((x, y), " ".join(words[i] for i in line), font=f)))
        y += lh
    return y


def inside(boxes, W, top, bot, fmt):
    for name, (x0, y0, x1, y1) in boxes:
        if x0 < 0 or x1 > W or y0 < top or y1 > bot:
            sys.exit("cover %s: %s leaves the safe area (y %d-%d): box %s. Shorten the texts or adjust the preset"
                     % (fmt, name, top, bot, (x0, y0, x1, y1)))


# ---------- image ----------

def frame(video, t, R):
    try:
        px = ff.grab(video, t, facestrip.crop_vf(R), (R["w"], R["h"]))
    except ff.FFmpegError as e:
        sys.exit("could not extract the frame at t=%gs from %s: %s%s" % (
            t, video, e, " (time past the end of the video?)" if e.no_frame else ""))
    return Image.frombytes("RGB", (R["w"], R["h"]), px)


def view_at(views, t):
    """(from, to, view, strip) of the stretch of views (facestrip.stretches) holding final time t, or None."""
    for k, (a, b, view, R) in enumerate(views or ()):
        if a <= t < b or (t == b and k == len(views) - 1): return a, b, view, R
    return None


def strip_at(views, t, region, face=True, layout=None):
    """The face strip at final time t: that of the stretch of views holding t (view_at), else region. Refused: a
    cover that draws a face (face) in a "screen" stretch (no camera: its face positions would point at the screen),
    and a layout with a screen box (layout: its name) in a "camera" stretch (the whole picture is the camera)."""
    at = view_at(views, t)
    if at is None: return region
    a, b, view, R = at
    if face and R is None:
        sys.exit("cover: %gs is in a \"%s\" stretch (%gs to %gs, render/views.json): no camera there. Pick a "
                 "time_s on another view (face.py's candidates), or a layout without a face (screen_banner)"
                 % (t, view, a, b))
    if layout and view == "camera":
        sys.exit("cover: layout %s shows the slide panel, but %gs is in a \"camera\" stretch (%gs to %gs, "
                 "render/views.json): the whole picture is the camera there, so its screen box would show the camera. "
                 "Pick a time_s on a \"pip\" or \"screen\" stretch, or a layout with a face" % (layout, t, a, b))
    return R


def tune(im, I):
    im = ImageEnhance.Contrast(im).enhance(I["contrast"]); im = ImageEnhance.Color(im).enhance(I["saturation"])
    return ImageEnhance.Brightness(im).enhance(I["brightness"])


def face_center(im, face_x=None, face_y=None):
    """(cx, cy) of the face in the strip, in pixels: face_x / face_y (fractions, from the spec or face.json) when
    given; the missing one from OpenCV (Haar), else the centre. No face_x and no detector (cascade()) is refused: a
    cover centred by default may cut the face off."""
    if face_x is not None and face_y is not None: return float(face_x) * im.width, float(face_y) * im.height
    why = cascade()[1]
    if face_x is None and why:
        sys.exit("cover: no face position (face_x) and no face detector (%s): set face_x, or run face.py and use "
                 "\"auto\" (README, \"Face\")" % why)
    if why: no_detector(why)
    cx, cy = haar(im) or (im.width / 2, im.height / 2)
    return (cx if face_x is None else float(face_x) * im.width), (cy if face_y is None else float(face_y) * im.height)


@functools.lru_cache(None)
def cascade():
    """(OpenCV's frontal-face Haar cascade, None), or (None, why there is none and the fix). requirements.txt pins
    opencv-contrib-python 5.1.0.95, the OpenCV wheel mediapipe needs; unpinned, mediapipe 1.2.2 pulled in 5.0.0.93,
    which ships no cascade file (cv2/data holds none). A cascade that loads empty is no detector either."""
    try:
        import cv2
        v = getattr(cv2, "__version__", "?")
        if not hasattr(cv2, "CascadeClassifier"): raise RuntimeError("OpenCV %s has no CascadeClassifier" % v)
        path = os.path.join(getattr(getattr(cv2, "data", None), "haarcascades", ""), "haarcascade_frontalface_default.xml")
        if not os.path.isfile(path): raise RuntimeError("OpenCV %s has no Haar cascade file (%s)" % (v, path))
        cas = cv2.CascadeClassifier(path)
        if cas.empty(): raise RuntimeError("OpenCV %s could not load %s" % (v, path))
        return cas, None
    except Exception as e:
        return None, "%s; install the pinned OpenCV: pip install -r requirements.txt, in the project's .venv" % e


@functools.lru_cache(None)
def no_detector(why):
    """Says once that a missing face_y falls back to the centre."""
    print("WARNING: face detection unavailable (%s): a cover without face_y is centred vertically; run face.py and "
          "use \"face_x\": \"auto\" (README, \"Face\")" % why)


def haar(im):
    """Centre (x, y) in pixels of the largest face OpenCV finds, or None."""
    cas = cascade()[0]
    if cas is None: return None
    try:
        import cv2, numpy as np
        f = cas.detectMultiScale(cv2.cvtColor(np.array(im), cv2.COLOR_RGB2GRAY), 1.1, 5, minSize=(80, 80))
        if len(f):
            x, y, w, h = max(f, key=lambda r: r[2] * r[3]); return x + w / 2, y + h / 2
    except Exception as e:
        print("WARNING: face detection failed:", e)
    return None


def band(size, length, at):
    """Start of a window `length` long centred on `at` (fraction 0-1) of `size`, kept inside it (0 when it doesn't fit)."""
    return int(min(max(at * size - length / 2, 0), max(size - length, 0)))


def square(im, face_x, face_y=None):
    """The largest square of the strip, centred on the face (both axes: a tall camera-only strip is cut around it)."""
    s = min(im.width, im.height); cx, cy = face_center(im, face_x, face_y)
    x0, y0 = band(im.width, s, cx / im.width), band(im.height, s, cy / im.height)
    return im.crop((x0, y0, x0 + s, y0 + s))


def fit_face(im, fw, max_h, face_x, face_y=None):
    """The strip for the 9:16 face box fw x max_h: whole when its height at that width is up to max_h; a taller strip
    (camera only, a tall split) is cut to a band of max_h around the face, so the box keeps its width (never zoomed)."""
    if fw * im.height <= max_h * im.width: return im
    bh = int(round(max_h * im.width / fw)); _, cy = face_center(im, face_x, face_y)
    y0 = band(im.height, bh, cy / im.height)
    return im.crop((0, y0, im.width, y0 + bh))


def box_of(B):
    """{x, y, w, h} -> (x0, y0, x1, y1)."""
    return B["x"], B["y"], B["x"] + B["w"], B["y"] + B["h"]


def check_zoom(im, zoom, w, h, max_zoom, what):
    """SystemExit when im would be enlarged zoom times (past max_zoom) to fill a w x h box (craft rule: no blurred face)."""
    if zoom > max_zoom + 1e-9:
        sys.exit("cover: %s (%dx%d) would be enlarged %.2fx to fill a %dx%d box, over layouts.max_zoom %g: use a "
                 "taller face_region, or another layout" % (what, im.width, im.height, zoom, w, h, max_zoom))


def fill_box(im, B, at_x, at_y, max_zoom, what):
    """im cut to the shape of box B around (at_x, at_y) (fractions; None: the face OpenCV finds, else the centre) and
    scaled to it. Craft rule: a picture is never enlarged past max_zoom (the preset's layouts.max_zoom) to fill a box:
    beyond it a face blurs on a phone; refused, naming what was too small."""
    w, h = B["w"], B["h"]; zoom = max(w / im.width, h / im.height)
    check_zoom(im, zoom, w, h, max_zoom, what)
    cx, cy = face_center(im, at_x, at_y)
    cw, ch = min(im.width, int(round(w / zoom))), min(im.height, int(round(h / zoom)))
    x0, y0 = band(im.width, cw, cx / im.width), band(im.height, ch, cy / im.height)
    return im.crop((x0, y0, x0 + cw, y0 + ch)).resize((w, h))


def rounded(im, r):
    m = Image.new("L", im.size, 0); ImageDraw.Draw(m).rounded_rectangle((0, 0) + im.size, r, fill=255)
    o = Image.new("RGBA", im.size); o.paste(im, (0, 0), m); return o


FACE_KEYS = ("margin_x", "dy", "radius", "footer_gap", "min_h", "max_h")


def check_face(P, path="the thumbnail preset"):
    """SystemExit when the preset's vertical_9x16.face misses a key (a full copy made before min_h/max_h) or still
    has y_min (replaced by min_h/max_h: the face box no longer starts at a fixed y)."""
    Fc = P["vertical_9x16"]["face"]
    miss = [k for k in FACE_KEYS if k not in Fc]
    if miss:
        sys.exit("preset %s: vertical_9x16.face has no %s: add %s (see presets/thumbnail.json), or keep only what "
                 "changes and inherit the rest with \"base\": \"presets/thumbnail.json\""
                 % (path, ", ".join(miss), " and ".join(miss)))
    if "y_min" in Fc:
        sys.exit("preset %s: vertical_9x16.face.y_min was replaced by min_h/max_h (the face box takes the room the "
                 "title leaves): remove y_min" % path)
    return P


BOXES = ("face", "screen", "banner", "title")


def check_layouts(P, path="the thumbnail preset"):
    """SystemExit when a layout misses a format or a title, or a box {x, y, w, h} leaves the canvas width or the
    format's safe band (y): the profile grid crops the rest, so text and face must stay inside it in every layout;
    and layouts without max_zoom (a full copy made before it: the preset holds it, the code has no fallback)."""
    if layout_names(P) and "max_zoom" not in P["layouts"]:
        sys.exit("preset %s: layouts has no max_zoom (the most a picture is enlarged to fill its box): add it (see "
                 "presets/thumbnail.json), or inherit it with \"base\": \"presets/thumbnail.json\"" % path)
    for name in layout_names(P):
        for fmt in PRESET_FMT.values():
            L, F = P["layouts"][name].get(fmt), P[fmt]
            if not isinstance(L, dict) or "title" not in L:
                sys.exit("preset %s: layouts.%s needs %s with at least a title box" % (path, name, fmt))
            (top, bot), W = F["safe"], F["w"]
            for box in BOXES:
                if box not in L: continue
                x, y, w, h = (L[box][k] for k in "xywh")
                if x < 0 or x + w > W or y < top or y + h > bot:
                    sys.exit("preset %s: layouts.%s.%s.%s (x %d-%d, y %d-%d) leaves the canvas width 0-%d or the safe "
                             "band y %d-%d" % (path, name, fmt, box, x, x + w, y, y + h, W, top, bot))
    return P


class Cover:
    def __init__(self, P, brand=None):
        """brand: brand.load()'s slots, for the "boxed" title (None: the default brand)."""
        check_face(P); check_layouts(P)
        self.P, self.C = P, {k: hexrgb(v) for k, v in P["colors"].items() if not k.startswith("_")}
        self.brand = brand or brand_mod.load(None)
        self.F_T = os.path.join(ROOT, P["fonts"]["title"]); self.F_X = os.path.join(ROOT, P["fonts"]["text"])

    def draw(self, fmt, face, o, screen=None):
        """The cover of one format: o's layout (a "layouts" entry of the preset), else the default arrangement.
        screen: the slide panel's picture, for a layout with a screen box."""
        if not o.get("layout"): return getattr(self, fmt)(face, o)
        name, F = o["layout"], self.P[PRESET_FMT[fmt]]
        L, zoom = self.P["layouts"][name][PRESET_FMT[fmt]], self.P["layouts"]["max_zoom"]
        W, H, (top, bot), C = F["w"], F["h"], F["safe"], self.C
        im = Image.new("RGB", (W, H), C["background"]); d = ImageDraw.Draw(im); boxes = []
        if "screen" in L:
            if screen is None:
                sys.exit("layout %s shows the slide panel, but this video's layout has no slide (layout.slide in its "
                         "preset.json): pick another layout" % name)
            self.paste(im, fill_box(screen, L["screen"], 0.5, 0.5, zoom, "the slide panel"), L["screen"], boxes, "screen")
        if "face" in L:
            pic = fill_box(face, L["face"], o["face_x"], o.get("face_y"), zoom, "the face strip")
            self.paste(im, pic, L["face"], boxes, "face")
        if "banner" in L:
            B = L["banner"]; d.rectangle(box_of(B), fill=C["highlight"]); boxes.append(("banner", box_of(B)))
        self.title_box(d, o, L["title"], "banner" in L, boxes, "%s %s" % (name, fmt))
        inside(boxes, W, top, bot, fmt)
        return im

    def max_zoom(self):
        """layouts.max_zoom, which the default 16:9 face square obeys too (a preset with no layouts must still hold it)."""
        mz = (self.P.get("layouts") or {}).get("max_zoom")
        if mz is None:
            sys.exit("preset: layouts has no max_zoom (the most a picture is enlarged to fill its box): add it (see "
                     "presets/thumbnail.json), or inherit it with \"base\": \"presets/thumbnail.json\"")
        return mz

    @staticmethod
    def paste(im, pic, B, boxes, name):
        if B.get("radius"): pic = rounded(pic, B["radius"]); im.paste(pic, (B["x"], B["y"]), pic)
        else: im.paste(pic, (B["x"], B["y"]))
        boxes.append((name, box_of(B)))

    def title_box(self, d, o, T, on_banner, boxes, where):
        """The title inside its box, centred: uppercase when T.upper; on one box per line when T.boxed (the hook's
        look); else in the text colour with the highlight (on a banner: background colour, highlight in text colour)."""
        C, text = self.C, o["title"].upper() if T.get("upper") else o["title"]
        Bx = T.get("boxed")
        if Bx:
            extra = 2 * Bx["pad_y"] + Bx["gap"]
            f, words, lines, lh = fit(text, self.F_T, T, T["w"] - 2 * Bx["pad_x"], T["h"] + Bx["gap"],
                                      "title (%s)" % where, extra)
            n = len(lines) * (lh + extra) - Bx["gap"]
            hook.boxed_lines(d, [" ".join(words[i] for i in ln) for ln in lines], f, T["x"] + T["w"] / 2,
                             T["y"] + T["h"] - n, lh, Bx["pad_x"], Bx["pad_y"], Bx["gap"], self.brand)
            boxes.append(("title", (T["x"], T["y"] + T["h"] - n, T["x"] + T["w"], T["y"] + T["h"])))
            return
        t = fit(text, self.F_T, T, T["w"], T["h"], "title (%s)" % where)
        f, words, lines, lh = t
        color, color_hl = (C["background"], C["text"]) if on_banner else (C["text"], C["highlight"])
        hl, y = highlight(words, o["highlight"]), T["y"] + (T["h"] - block_h(t)) // 2
        for line in lines:
            x = T["x"] + (T["w"] - f.getlength(" ".join(words[i] for i in line))) / 2
            draw_lines(d, x, y, (f, words, [line], lh), color, boxes, "title", hl, color_hl); y += lh

    def kicker(self, d, o, x, K, tw, boxes, fmt):
        """Draws the kicker (if any) and returns how much it grew beyond 1 line."""
        if not o["kicker"].strip(): return 0
        t = fit(o["kicker"], self.F_X, K, tw, name="kicker (%s)" % fmt)
        draw_lines(d, x, K["y"], t, self.C["highlight"], boxes, "kicker")
        return (len(t[2]) - 1) * t[3]

    def vertical(self, face, o):
        L, C = self.P["vertical_9x16"], self.C
        W, H, (top, bot), mx = L["w"], L["h"], L["safe"], L["margin_x"]
        K, B, T, Fc, Ft, tw = L["kicker"], L["bar"], L["title"], L["face"], L["footer"], W - 2 * L["margin_x"]
        im = Image.new("RGB", (W, H), C["background"]); d = ImageDraw.Draw(im); boxes = []
        extra = self.kicker(d, o, mx, K, tw, boxes, "9:16")
        by = K["y"] + B["dy"] + extra
        d.rectangle((mx, by, mx + B["w"], by + B["h"]), fill=C["highlight"])
        ty = T["y"] + extra
        fw = W - 2 * Fc["margin_x"]; nat = int(fw * face.height / face.width); low = Fc["min_h"]
        if nat < low:
            sys.exit("cover 9:16: the face strip (%dx%d) is %d px tall at the box width %d, under face.min_h %d: the "
                     "cover never zooms the face past the frame; use a taller face_region" % (face.width, face.height,
                                                                                              nat, fw, low))
        lim, r = bot, None
        if o["footer"].strip():
            r = fit(o["footer"], self.F_X, Ft, tw, name="footer (9:16)")
            ry = min(Ft["y"], bot - block_h(r)); lim = ry - Fc["footer_gap"]
        t = fit(o["title"], self.F_T, T, tw, lim - low - Fc["dy"] - ty, name="title (9:16)")
        y = draw_lines(d, mx, ty, t, C["text"], boxes, "title", highlight(t[1], o["highlight"]), C["highlight"])
        fh = min(nat, Fc["max_h"], lim - y - Fc["dy"])
        if fh < low: sys.exit("cover 9:16: the face does not fit between the title and the footer; shorten the texts")
        fy = y + Fc["dy"] + (lim - y - Fc["dy"] - fh) // 2  # centred in the room left
        face = fit_face(face, fw, fh, o["face_x"], o.get("face_y"))
        f = rounded(face.resize((fw, fh)), Fc["radius"]); im.paste(f, (Fc["margin_x"], fy), f)
        boxes.append(("face", (Fc["margin_x"], fy, Fc["margin_x"] + fw, fy + fh)))
        if r: draw_lines(d, mx, ry, r, C["muted"], boxes, "footer")
        inside(boxes, W, top, bot, "9:16")
        return im

    def youtube(self, face, o):
        L, C = self.P["youtube_16x9"], self.C
        W, H, (top, bot), mx = L["w"], L["h"], L["safe"], L["margin_x"]
        K, T, Ft, tw = L["kicker"], L["title"], L["footer"], W - H - L["margin_x"] - L["margin_right"]
        im = Image.new("RGB", (W, H), C["background"]); d = ImageDraw.Draw(im); boxes = []
        check_zoom(face, H / min(face.size), H, H, self.max_zoom(), "the face strip")
        im.paste(square(face, o["face_x"], o.get("face_y")).resize((H, H)), (W - H, 0))
        d.rectangle((W - H - 10, 0, W - H, H), fill=C["highlight"])
        ty = T["y"] + self.kicker(d, o, mx, K, tw, boxes, "16:9")
        lim, r = bot, None
        if o["footer"].strip():
            r = fit(o["footer"], self.F_X, Ft, tw, name="footer (16:9)")
            ry = min(Ft["y"], bot - block_h(r)); lim = ry - Ft["gap"]
        t = fit(o["title"], self.F_T, T, tw, lim - ty, name="title (16:9)")
        draw_lines(d, mx, ty, t, C["text"], boxes, "title", highlight(t[1], o["highlight"]), C["highlight"])
        if r: draw_lines(d, mx, ry, r, C["muted"], boxes, "footer")
        inside(boxes, W - H, top, bot, "16:9")
        return im


def sheet(video, ts, P, out, region, views=None):
    """candidates.jpg: region at each time, or with views (facestrip.stretches) its view's strip (view_at), labelled
    with the view; a "screen" stretch (no camera) shows the whole picture, fitted to the tile."""
    f = font(os.path.join(ROOT, P["fonts"]["text"]), 28); tiles = []
    th = int(round(360 * region["h"] / region["w"]))
    W, H = region["canvas"]
    for t in ts:
        at = view_at(views, t)
        R = region if at is None else at[3] or {"x": 0, "y": 0, "w": W, "h": H, "canvas": [W, H]}
        im = frame(video, t, R)
        im = im.resize((360, th)) if R is region else ImageOps.pad(im, (360, th), color=hexrgb(P["colors"]["background"]))
        ImageDraw.Draw(im).text((8, 8), "%gs" % t + ("" if at is None else " " + at[2]), font=f, fill=(255, 255, 0))
        tiles.append(im)
    cols = 4; rows = (len(tiles) + cols - 1) // cols
    sh = Image.new("RGB", (cols * 366, rows * (th + 6)), hexrgb(P["colors"]["background"]))
    for i, t in enumerate(tiles): sh.paste(t, ((i % cols) * 366, (i // cols) * (th + 6)))
    p = os.path.join(out, "candidates.jpg"); sh.save(p, quality=90); print("sheet:", p)
    return p


def thumbnail_limits():
    """presets/publish.json, whose limits.youtube.thumbnail every 16:9 cover must meet (publish.thumbnail_errors)."""
    with open(preset.resolve(publish.PRESET), encoding="utf-8") as f: return json.load(f)


def png_bytes(imgs, limits):
    """[(file, fmt, image)] -> {file: PNG bytes}, refusing (SystemExit) a 16:9 cover YouTube would reject."""
    data, errors = {}, []
    for nm, fmt, im in imgs:
        b = io.BytesIO(); im.save(b, format="PNG"); data[nm] = b.getvalue()
        if fmt == "youtube": errors += publish.thumbnail_errors(nm, im.size, len(data[nm]), limits)
    if errors:
        sys.exit("cover: " + "; ".join(errors) + ": nothing written. Pick another frame or layout (a busy frame "
                 "compresses worse), or check presets/thumbnail.json youtube_16x9 w/h")
    return data


def distinct(imgs):
    """SystemExit when two variants draw the same 16:9 cover (long video: craft rule in the docstring)."""
    seen = {}
    for nm, fmt, im in imgs:
        if fmt != "youtube": continue
        key = im.tobytes()
        if key in seen:
            sys.exit("cover: %s and %s are the same picture: YouTube's Test & Compare learns nothing from twins. Give "
                     "the variants another layout, expression, frame (time_s) or text" % (seen[key], nm))
        seen[key] = nm


def run(video, S, P, out, only=None, time=None, face_x=None, faces=None, region=None, layout=None, brand=None,
        limits=None, views=None):
    """Generates the covers. Returns {file: path}. Validates everything and builds the images before writing/deleting.
    faces: {expression: dict from its face.json} (the ones auto_expressions names). region: the face strip
    (facestrip.strip(); default: the base layout's). layout: the video's preset, whose slide panel a screen layout
    shows (facestrip.slide; default: the base preset) and whose kind picks the formats (formats_of). brand:
    brand.load()'s slots (Cover). limits: presets/publish.json (default: thumbnail_limits()). views: the video's
    facestrip.stretches() (None: region throughout): each cover's strip is its time's (strip_at)."""
    kind = preset.kind(layout) if layout else "short"
    validate(S, P, kind)
    made = formats_of(S, kind)
    if only and only not in made:
        sys.exit("--only %s: this spec makes %s (a %s video): add \"formats\": %s to thumb.json to make it"
                 % (only, " and ".join(made), kind, json.dumps(list(made) + [only])))
    region = region or facestrip.strip(P, region=S.get("face_region"))
    fmts = (only,) if only else made
    cover, frames, screens, imgs, used = Cover(P, brand), {}, {}, [], {}
    panel = None
    for vi, v in enumerate(variants(S)):
        suf = "_" + v["name"] if v else ""
        for fmt in fmts:
            o = auto(resolve(S, v, fmt, time, face_x), (faces or {}).get(expression_of(S, v, P)), vi)
            t = float(o["time_s"])
            used.setdefault(v.get("name", ""), {})[fmt] = {"time_s": t, "face_x": o["face_x"], "file": FILES[fmt] % suf}
            L = P["layouts"][o["layout"]][PRESET_FMT[fmt]] if o["layout"] else {"face": True}  # default: a face
            R = strip_at(views, t, region, "face" in L, o["layout"] if "screen" in L else None)
            if "face" in L and t not in frames: frames[t] = tune(frame(video, t, R), P["image"])
            screen = None
            if "screen" in L:
                panel = panel or facestrip.slide(layout, captions=os.path.basename(video) != workspace.CLEAN) or {}
                if panel and t not in screens: screens[t] = tune(frame(video, t, panel), P["image"])
                screen = screens.get(t)
            imgs.append((FILES[fmt] % suf, fmt, cover.draw(fmt, frames.get(t), o, screen)))
            print("%s%s: frame %gs%s" % (fmt, " " + v["name"] if v else "", t,
                                         " face_x %s" % o["face_x"] if fmt == "youtube" else ""))
    if kind == "long": distinct(imgs)
    data = png_bytes(imgs, limits or thumbnail_limits())
    valid = {FILES[f] % ("_" + v["name"] if v else "") for v in variants(S) for f in made}
    os.makedirs(out, exist_ok=True)
    for p in sorted(glob.glob(os.path.join(out, "cover_*.png"))):
        if os.path.basename(p) not in valid: os.remove(p); print("removed (the spec no longer generates it):", p)
    written = {}
    for nm, _, _ in imgs:
        p = os.path.join(out, nm)
        with open(p, "wb") as f: f.write(data[nm])
        written[nm] = p; print("  ->", p)
    mp = os.path.join(out, "covers.json")  # frames used (publish.py reads the TikTok time from here)
    try:
        with open(mp, encoding="utf-8") as f: prev = json.load(f)
    except (OSError, ValueError): prev = {}
    if only:  # --only: keep the other format from the previous record, while the spec still makes its file
        for name, fs in prev.items():
            for f, val in fs.items():
                if isinstance(val, dict) and val.get("file") in valid: used.setdefault(name, {}).setdefault(f, val)
    with open(mp, "w", encoding="utf-8") as f: json.dump(used, f, ensure_ascii=False, indent=1, sort_keys=True)
    return written


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--name", help="video folder videos/<name>/: --video clean.mp4 or final.mp4, --spec thumb.json")
    ap.add_argument("--video", help="final video (default: videos/<name>/clean.mp4, else final.mp4)")
    ap.add_argument("--spec", help="default: videos/<name>/thumb.json")
    ap.add_argument("--out", default=None, help="covers folder (default: <spec folder>/covers)")
    ap.add_argument("--preset", default="presets/thumbnail.json")
    ap.add_argument("--only", choices=FORMATS, default=None, help="generate only one of the formats the spec makes")
    ap.add_argument("--time", type=float, default=None, help="overrides time_s of every cover")
    ap.add_argument("--face-x", type=float, default=None, help="overrides face_x (fraction 0-1; only changes the 16:9)")
    ap.add_argument("--face", default=None, help="face.json from face.py (default: the one in the spec folder)")
    ap.add_argument("--sheet", default=None, help="list of times (e.g. 3,20,48,75) for a candidate sheet")
    ap.add_argument("--layout", default=None, help="the video's preset, whose layout.camera gives the face strip "
                    "(%s)" % workspace.PRESET_HELP)
    ap.add_argument("--author", default=None, help="whose brand, without --name (a profile/<author>/ slug; with "
                    "--name: the video's edit.json \"author\"); default: the only profile")
    a = ap.parse_args(argv)
    v = workspace.fill(ap, a, {"video": facestrip.source, "spec": workspace.THUMB})
    skipped = levels.skipped("cover", levels.of_video(v))
    if skipped:
        print(f"thumb: {skipped}"); return None
    if a.time is not None and a.time < 0: sys.exit("--time must be >= 0")
    if a.face_x is not None and not 0 <= a.face_x <= 1: sys.exit("--face-x must be between 0 and 1")
    if not os.path.exists(a.video): sys.exit("video not found: %s" % a.video)
    try:
        with open(a.spec, encoding="utf-8") as f: S = json.load(f)
    except (OSError, ValueError) as e: sys.exit("spec: could not read %s: %s" % (a.spec, e))
    out = a.out or os.path.join(os.path.dirname(os.path.abspath(a.spec)), "covers")
    P = check_layouts(check_face(preset.load(a.preset), a.preset), a.preset)
    region = facestrip.for_cli(P, a.layout, v, a.video, a.spec)
    views = facestrip.stretches(region, a.layout, v, a.video)
    if a.sheet:
        ts = parse_sheet(a.sheet); os.makedirs(out, exist_ok=True); return sheet(a.video, ts, P, out, region, views)
    VP = preset.load(a.layout or (v.preset_path() if v else workspace.BASE_PRESET))
    validate(S, P, preset.kind(VP))
    need = auto_expressions(S, P, preset.kind(VP)) | ({"neutral"} if a.face else set())
    here = os.path.dirname(os.path.abspath(a.spec))
    faces = {e: read_face(a.face if a.face and e == "neutral" else os.path.join(here, face_files(e)[0]), a.video,
                          region, e) for e in sorted(need)}
    return run(a.video, S, P, out, a.only, a.time, a.face_x, faces, region, VP, cover_brand(v, a.author), views=views)


def cover_brand(v, author):
    """The covers' brand: the video's edit.json "author" with --name, else --author (None: the only profile)."""
    if v and author:
        raise SystemExit(f'--author is for covers without --name: the video\'s author is its edit.json "author" '
                         f"({v.path('edit.json')})")
    return brand_mod.for_author(authors.author_of(v) if v else author)


if __name__ == "__main__":
    main()
