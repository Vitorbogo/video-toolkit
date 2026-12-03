"""Shared media fixtures for the tests that run real ffmpeg: a lavfi recording, the tiny preset that crops it, and
the skip for a machine without ffmpeg. Production and tests run the same ffmpeg; only the input differs."""
import json, os, shutil, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(ROOT, "src") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import ff  # noqa: E402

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
    slide = left half. Returns its path."""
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
