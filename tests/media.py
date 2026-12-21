"""Shared media fixtures for the tests that run real ffmpeg: a lavfi recording, the tiny preset that crops it, a
shipped preset's crops scaled to a test recording, and the skip for a machine without ffmpeg. Production and tests
run the same ffmpeg; only the input differs."""
import json, math, os, shutil, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(ROOT, "src") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import ff, preset  # noqa: E402

skip_without_ffmpeg = unittest.skipIf(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
                                      "no ffmpeg/ffprobe")

W, H, FPS = 320, 240, 30  # the recording: testsrc2 picture, 440 Hz sine, 48 kHz


def dump(obj, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f)


def recording(path, d=3, video=None):
    """A W x H, FPS fps recording with a sine sound, d s long. video: another lavfi picture source (default
    testsrc2, which moves: frames differ and every area has detail)."""
    src = video or f"testsrc2=s={W}x{H}:r={FPS}:d={d}"
    ff.run(["-y", "-f", "lavfi", "-i", src, "-f", "lavfi", "-i", f"sine=f=440:sample_rate=48000:d={d}",
            "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-shortest", path])
    return path


def tiny_preset(path):
    """The base preset shrunk to a 180x320 canvas over the W x H recording: camera = right half of the top,
    slide = left half. Returns its path. Written out, not shipped_source: tiktok-vertical records 2518x1726
    (1259:863), a shape no small test recording has."""
    dump({"base": os.path.join(ROOT, "presets/tiktok-vertical.json"), "canvas": {"w": 180, "h": 320},
          "source": {"w": W, "h": H, "camera_crop": [160, 120, 160, 0], "slide_crop": [160, 240, 0, 0]},
          "layout": {"camera": {"y": 10, "h": 90}, "slide": {"x": 10, "y": 110, "w": 160, "h": 150}}}, path)
    return path


def tiny_camera_preset(path, **over):
    """The camera-only preset (presets/camera-vertical.json) shrunk to a 180x320 canvas over the W x H recording:
    the full-height 9:16 crop of its middle (136x240 at x 92) fills the canvas. Captions sized for the small canvas.
    over: top-level keys merged in. Returns its path."""
    dump({"base": os.path.join(ROOT, "presets/camera-vertical.json"), "canvas": {"w": 180, "h": 320},
          "source": {"w": W, "h": H, "camera_crop": [136, 240, 92, 0]}, "layout": {"camera": {"y": 0, "h": 320}},
          "subtitles": {"size": 18, "outline": 2, "margin_v": 30, "max_chars_per_line": 14}, **over}, path)
    return path


def shipped_source(name, w, h, apart=False):
    """The "source" block of presets/<name>.json (its base merged) scaled to a w x h recording: w/h, camera_crop and
    slide_crop by the same factor, so the camera window keeps its place in the screen (tests/test_fixture_crops.py
    makes a fixture's crops come from here). Each crop edge is rounded, so a crop's size can be a pixel off its
    exact scale (render.STRETCH_PX allows it). A crop the preset leaves out (null) stays None. Raises ValueError when
    w x h is not the preset's recording shape.
    apart: slide_crop becomes the largest crop of the screen's shape, from its top-left corner, that ends left of the
    camera window: a recording whose camera sits outside the shared screen area (tests/test_shots.py APART). For a
    test that needs the screen view, or that must tell the camera layer from the screen under it: with the shipped
    geometry the pip box sits right over the window the screen shows. ValueError if the screen already leaves it out,
    or if the preset records no screen."""
    S = preset.load(os.path.join(ROOT, "presets", f"{name}.json"))["source"]
    if w * S["h"] != h * S["w"]:
        g = math.gcd(S["w"], S["h"])
        raise ValueError(f"{name} records {S['w']}x{S['h']} ({S['w'] // g}:{S['h'] // g}): {w}x{h} is another shape")
    k = w / S["w"]

    def scaled(c):
        cw, ch, x, y = c
        x0, y0 = round(x * k), round(y * k)
        return [round((x + cw) * k) - x0, round((y + ch) * k) - y0, x0, y0]

    out = {"w": w, "h": h, **{key: scaled(S[key]) if S.get(key) is not None else None
                              for key in ("camera_crop", "slide_crop")}}
    if apart:
        if out["slide_crop"] is None:
            raise ValueError(f"{name} records no screen (slide_crop null): apart needs one")
        (cw, ch, cx, cy), (sw, sh, sx, sy) = out["camera_crop"], out["slide_crop"]
        if not (sx < cx < sx + sw and sy < cy + ch and cy < sy + sh):
            raise ValueError(f"{name}'s screen crop does not hold the camera window: it is apart already")
        g = math.gcd(sw, sh); n = (cx - sx) // (sw // g)
        out["slide_crop"] = [n * sw // g, n * sh // g, sx, sy]
    return out
