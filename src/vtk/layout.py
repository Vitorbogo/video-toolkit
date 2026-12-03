#!/usr/bin/env python3
"""The starting layout of a video, picked from the recording's format: writes videos/<name>/preset.json.

Usage:
  python3 src/vtk/layout.py --name <name> --video RECORDING.mov [--camera-only] [--force]

Probes the recording (ff.probe: its upright size, a phone file stored landscape with a 90/270 rotation included)
and decides by its shape, deterministically:
  - portrait (taller than wide: 9:16, 3:4, a 19.5:9 phone...): camera only, presets/camera-vertical.json, with the
    largest centered crop of the canvas's shape (9:16) as camera_crop;
  - landscape (or square): it may hold a screen, which only a look at frames can tell, so nothing is written and the
    message says the two ways on. Screen + camera: measure the crops on frames and write preset.json on
    presets/tiktok-vertical.json (edit-video step 2). Camera only (no screen to show): run again with --camera-only,
    which writes the largest centered full-height 9:16 crop.
The crop is centered on the frame, not on the face: the agent still looks at frames from the whole video and moves
camera_crop where the face is (the face moves as the author leans in and back). An existing preset.json is never
overwritten without --force.

In code: center_crop(w, h, box) -> [w, h, x, y]; start(w, h, camera_only=False) -> the preset dict, or NeedsChoice.
"""
import argparse, json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.join(ROOT, "src") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import ff, preset, video as workspace

CAMERA_ONLY = "presets/camera-vertical.json"
SCREEN_CAMERA = "presets/tiktok-vertical.json"
PRESET = "preset.json"


class NeedsChoice(Exception):
    """A landscape recording: screen + camera or camera only is the agent's choice (the message says how)."""


def even(x):
    return int(x) // 2 * 2


def center_crop(w, h, box):
    """Largest crop of a w x h frame with the shape of box = (width, height), centered, on even pixels (yuv420).
    A frame wider than the box keeps its whole height; a narrower one its whole width. The other side is the nearest
    even number to the exact one (at most 1 px off: render.py's stretch check takes 2)."""
    bw, bh = box
    if w * bh > h * bw:  # wider than the box
        ch = even(h); cw = min(even(w), int(ch * bw / bh / 2 + 0.5) * 2)
    else:
        cw = even(w); ch = min(even(h), int(cw * bh / bw / 2 + 0.5) * 2)
    return [cw, ch, even((w - cw) // 2), even((h - ch) // 2)]


def camera_box(P):
    """(w, h) of the camera on the canvas: the full canvas width by layout.camera.h."""
    return P["canvas"]["w"], P["layout"]["camera"]["h"]


def start(w, h, camera_only=False):
    """The recording's upright size -> the starting videos/<name>/preset.json (a dict). Portrait, or camera_only:
    camera only with the largest centered crop of the canvas's shape. Landscape or square without camera_only:
    NeedsChoice, whose message says the two ways on."""
    if w >= h and not camera_only:
        raise NeedsChoice(
            f"the recording is {w}x{h}, landscape: choose the layout by looking at frames. Screen + camera (a screen "
            f"to show, with the camera window): measure the crops and write preset.json on {SCREEN_CAMERA} "
            f"(edit-video step 2). Camera only (nothing but the camera): run again with --camera-only (the largest "
            f"centered full-height 9:16 crop).")
    box = camera_box(preset.load(CAMERA_ONLY))
    return {"base": CAMERA_ONLY, "source": {"w": w, "h": h, "camera_crop": center_crop(w, h, box)}}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Write the starting videos/<name>/preset.json from the recording's format.")
    ap.add_argument("--name", required=True, help="video folder videos/<name>/")
    ap.add_argument("--video", required=True, help="the recording")
    ap.add_argument("--camera-only", action="store_true",
                    help="a landscape recording with no screen to show: camera only, full-height 9:16 crop")
    ap.add_argument("--force", action="store_true", help="replace an existing preset.json")
    a = ap.parse_args(argv)
    v = workspace.named(ap, a.name)
    out = v.path(PRESET)
    if os.path.exists(out) and not a.force:
        raise SystemExit(f"layout: {out} already exists (measured crops?). Use --force to replace it.")
    try:
        p = ff.probe(a.video)
    except ff.FFmpegError as e:
        raise SystemExit(f"layout: {e}")
    try:
        P = start(p.w, p.h, a.camera_only)
    except NeedsChoice as e:
        raise SystemExit(f"layout: {e}")
    v.ensure()
    with open(out, "w", encoding="utf-8") as f:
        json.dump(P, f, indent=1); f.write("\n")
    shape = "portrait" if p.h > p.w else "landscape"
    print(f"{p.w}x{p.h} ({shape}) -> camera only ({CAMERA_ONLY}), camera_crop {P['source']['camera_crop']} "
          f"(centered): {out}")
    print("Look at frames from the whole video and move camera_crop where the face is (same size) before the preview.")
    return P


if __name__ == "__main__":
    main()
