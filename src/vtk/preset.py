"""Loads a JSON preset, with optional inheritance.

A per-video preset (videos/<name>/preset.json) keeps only what changes, for example the crops of that recording:

    {"base": "presets/tiktok-vertical.json",
     "source": {"w": 2940, "h": 1612, "camera_crop": [1440, 810, 15, 290], "slide_crop": [1466, 1612, 1474, 0]}}

The rest comes from the base preset. Dicts are merged key by key; lists and plain values are replaced whole.
"base" is relative to the repository root (or absolute). Old presets, with everything copied, still work.

Four base presets, two canvases (vertical 9:16, horizontal 16:9) by two layouts:
  - screen + camera: presets/tiktok-vertical.json (the camera window on top, the slide (screen) panel in the
    middle) and presets/youtube-horizontal.json (the screen fills the canvas, the camera a picture-in-picture in
    the bottom-right corner);
  - camera only: presets/camera-vertical.json and presets/camera-horizontal.json, "layout": {"slide": null}, no
    slide panel, the camera fills its box (the whole canvas); source.slide_crop is then not read.
has_slide(P) tells the layouts apart. The starting preset of a video, picked from the recording's orientation and
duration: src/vtk/layout.py.

"kind": "short" (a Short/TikTok: the vertical presets) or "long" (a horizontal YouTube video); kind(P) reads it,
"short" when absent (an old preset copied whole). Tools that apply a Shorts-only rule ask kind(P).

layout.camera is the camera's box on the canvas: x, y, w, h. x and w are optional, 0 and the canvas width when
absent (the vertical presets: the camera spans the canvas width); camera_box(P) reads it. render.py scales the camera
crop into that box, and facestrip.py reads the face there. load() refuses a box that is not inside the canvas (whole
numbers, w and h > 0): render.py would cut it at the edge and the face strip would read pixels that are not there.

subtitles.style is "karaoke" (default) or "line" (src/vtk/captions.py), and the line style's caption area
subtitles.x/w (optional) lies inside the canvas width: load() refuses another style or an area off the canvas.

Every preset is written at its 1080p canvas. edit.json "resolution": "4k" asks the final render for 3840x2160:
output_scale(P, resolution, size) gives the factor (2 on a 1920x1080 canvas) and refuses it on a recording under
3840x2160 or a canvas that is not 16:9.
"""
import json, os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def merge(base, over):
    out = dict(base)
    for k, v in over.items():
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def resolve(path):
    """Absolute path: as given, if it exists from the current folder; otherwise, relative to the repository root."""
    if os.path.isabs(path) or os.path.exists(path):
        return os.path.abspath(path)
    return os.path.join(ROOT, path)


def fps(P):
    """The preset's canvas fps (30 when it has none): the frame grid cuts.py and sfx.py put times on."""
    return float(P.get("canvas", {}).get("fps", 30))


def has_slide(P):
    """Does the preset draw a slide panel? False for a camera-only preset ("layout": {"slide": null})."""
    return P.get("layout", {}).get("slide") is not None


KINDS = ("short", "long")


def kind(P):
    """The preset's video kind: "short" (vertical, a Short) or "long" (horizontal); "short" when it has none."""
    return P.get("kind", "short")


def camera_box(P):
    """(x, y, w, h) of the camera on the canvas: layout.camera, x 0 and the canvas width when it leaves them out."""
    cam = P["layout"]["camera"]
    return cam.get("x", 0), cam["y"], cam.get("w", P["canvas"]["w"]), cam["h"]


RESOLUTIONS = {"4k": (3840, 2160)}  # edit.json "resolution" -> the output size it asks for


def output_scale(P, resolution, size):
    """edit.json "resolution" (None: left out) and the recording's upright (w, h) -> the factor the final render
    scales the preset's pixel geometry by (render.py's --scale: canvas, layout, captions, hook, the pip's frame); 1.0
    for None, which needs no size. The presets stay written at 1080p. ValueError, the message for the author: a value
    not in RESOLUTIONS, a canvas that does not scale to that size (4K is 16:9: the horizontal presets), and a recording
    smaller than it (craft rule: upscaling adds pixels, not detail, and renders several times slower)."""
    if resolution is None:
        return 1.0
    if not isinstance(resolution, str) or resolution not in RESOLUTIONS:
        raise ValueError("\"resolution\" in edit.json: %r, expected %s or left out (the preset's canvas)"
                         % (resolution, " or ".join('"%s"' % k for k in RESOLUTIONS)))
    (tw, th), (cw, ch) = RESOLUTIONS[resolution], (P["canvas"]["w"], P["canvas"]["h"])
    if cw * th != ch * tw:
        raise ValueError("\"resolution\": \"%s\" is a %dx%d output, and this preset's canvas is %dx%d: it is for a "
                         "16:9 (horizontal) video" % (resolution, tw, th, cw, ch))
    w, h = size
    if w < tw or h < th:
        raise ValueError("\"resolution\": \"%s\" needs a recording of at least %dx%d, and this one is %dx%d: leave it "
                         "out (the preset's %dx%d)" % (resolution, tw, th, w, h, cw, ch))
    return tw / cw


def check(P, path):
    """SystemExit when the merged preset P (from path) sets what render.py can't draw: a "kind" other than short or
    long, or a layout.camera box that is not whole pixels inside the canvas."""
    if kind(P) not in KINDS:
        raise SystemExit("preset %s: \"kind\": %r, expected %s" % (path, kind(P), " or ".join(map(repr, KINDS))))
    check_subtitles(P, path)
    if "camera" not in (P.get("layout") or {}) or "canvas" not in P:
        return P
    missing = [k for k in ("y", "h") if k not in P["layout"]["camera"]]
    if missing:
        raise SystemExit("preset %s: layout.camera has no %s (x and w are optional, y and h are not)"
                         % (path, " or ".join(missing)))
    box = camera_box(P); W, H = P["canvas"]["w"], P["canvas"]["h"]
    x, y, w, h = box
    whole = all(isinstance(v, int) and not isinstance(v, bool) for v in box)
    if not (whole and x >= 0 and y >= 0 and w > 0 and h > 0 and x + w <= W and y + h <= H):
        raise SystemExit("preset %s: layout.camera x %r y %r w %r h %r must be whole pixels inside the %sx%s canvas "
                         "(x + w <= %s, y + h <= %s; x and w default to 0 and the canvas width)"
                         % (path, x, y, w, h, W, H, W, H))
    return P


def check_subtitles(P, path):
    """SystemExit when subtitles.style is unknown or its caption area (x, w) is not whole pixels inside the canvas."""
    from vtk import captions
    sub = P.get("subtitles") or {}
    if captions.style(sub) not in captions.STYLES:
        raise SystemExit("preset %s: subtitles.style %r, expected %s"
                         % (path, captions.style(sub), " or ".join(map(repr, captions.STYLES))))
    if "canvas" not in P or not ({"x", "w"} & set(sub)):
        return
    W = P["canvas"]["w"]; x, w = sub.get("x", 0), sub.get("w", W - sub.get("x", 0))
    whole = all(isinstance(v, int) and not isinstance(v, bool) for v in (x, w))
    if not (whole and x >= 0 and w > 0 and x + w <= W):
        raise SystemExit("preset %s: subtitles x %r w %r must be whole pixels inside the canvas width %s (x + w <= %s)"
                         % (path, x, w, W, W))


def load(path, _seen=None):
    """The preset at path, merged onto its "base" chain, checked (check) once merged."""
    path = resolve(path)
    seen = _seen or set()
    if path in seen:
        raise SystemExit("preset: circular inheritance in %s" % path)
    seen.add(path)
    with open(path, encoding="utf-8") as f:
        P = inherit(json.load(f), seen)
    return P if _seen else check(P, path)


def inherit(P, _seen=None):
    """A preset dict (as read from a file) with its "base" inheritance resolved, not checked; P is not changed."""
    P = dict(P)
    base = P.pop("base", None)
    return merge(load(base, _seen), P) if base else P
