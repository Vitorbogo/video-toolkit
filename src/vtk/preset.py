"""Loads a JSON preset, with optional inheritance.

A per-video preset (videos/<name>/preset.json) keeps only what changes, for example the crops of that recording:

    {"base": "presets/tiktok-vertical.json",
     "source": {"w": 2940, "h": 1612, "camera_crop": [1440, 810, 15, 290], "slide_crop": [1466, 1612, 1474, 0]}}

The rest comes from the base preset. Dicts are merged key by key; lists and plain values are replaced whole.
"base" is relative to the repository root (or absolute). Old presets, with everything copied, still work.

Two layouts. Screen + camera (presets/tiktok-vertical.json): the camera window on top, the slide (screen) panel in
the middle. Camera only (presets/camera-vertical.json): "layout": {"slide": null}, no slide panel, and the camera
fills its box (the whole canvas); source.slide_crop is then not read. has_slide(P) tells them apart. The starting
preset of a video, picked from the recording's format: src/vtk/layout.py.
Craft rule (a limit of render.py): the camera spans the whole canvas width, so layout.camera has only y and h. load()
refuses a preset with layout.camera.x or w: render.py would ignore them, and the face strip (facestrip.py) would then
hold whatever sits beside a narrower camera.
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


CAMERA_WIDTH_KEYS = ("x", "w")  # render.py draws the camera from x 0 across the canvas width: never read


def check(P, path):
    """SystemExit when the merged preset P (from path) sets what render.py can't draw: layout.camera.x or w."""
    cam = (P.get("layout") or {}).get("camera") or {}
    keys = [k for k in CAMERA_WIDTH_KEYS if k in cam]
    if keys:
        raise SystemExit("preset %s: %s: render.py draws the camera across the whole canvas width (layout.camera has "
                         "only y and h), so a camera narrower than the canvas is not supported: remove %s"
                         % (path, ", ".join("layout.camera.%s" % k for k in keys), " and ".join(keys)))
    return P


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
