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


def load(path, _seen=None):
    path = resolve(path)
    seen = _seen or set()
    if path in seen:
        raise SystemExit("preset: circular inheritance in %s" % path)
    seen.add(path)
    with open(path, encoding="utf-8") as f:
        return inherit(json.load(f), seen)


def inherit(P, _seen=None):
    """A preset dict (as read from a file) with its "base" inheritance resolved; P is not changed."""
    P = dict(P)
    base = P.pop("base", None)
    return merge(load(base, _seen), P) if base else P
