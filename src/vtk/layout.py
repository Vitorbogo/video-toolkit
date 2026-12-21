#!/usr/bin/env python3
"""The format and starting layout of a video, from the recording: proposes the format, then writes
videos/<name>/preset.json.

Usage:
  python3 src/vtk/layout.py --name <name> --video RECORDING.mov                       # proposes, writes nothing
  python3 src/vtk/layout.py --name <name> --video RECORDING.mov --format vertical|horizontal [--camera-only] [--force]

Probes the recording (ff.probe: its upright size, a phone file stored landscape with a 90/270 rotation included, its
duration and frame rate). Without --format it prints the proposed format and the reason, and writes nothing: the
agent confirms the format with the author, then runs again with --format. The proposal, deterministic:
  - portrait (taller than wide: 9:16, 3:4, a 19.5:9 phone...): vertical;
  - landscape (or square) and longer than a Short can be (limits.youtube.short_max_duration_s in
    presets/publish.json, 3 min): horizontal;
  - landscape and shorter: none, the author's choice (a Short or a horizontal video).
The format picks the canvas (vertical 9:16, horizontal 16:9) and so the base presets (BASES); the layout (screen +
camera or camera only) comes from the picture:
  - portrait: camera only (presets/camera-vertical.json or camera-horizontal.json), with the largest centered crop
    of the canvas's shape as camera_crop;
  - landscape: it may hold a screen, which only a look at frames can tell, so nothing is written and the message
    says the two ways on. Screen + camera: measure the crops on frames and write preset.json on the format's
    screen + camera base (presets/tiktok-vertical.json or youtube-horizontal.json; edit-video step 2). Camera only
    (no screen to show): run again with --camera-only, which writes the largest centered full-height crop.
A horizontal preset.json also gets "canvas": {"fps": N}, the recording's rate rounded (30 or 60): a long video keeps
it (render.py refuses another). The vertical presets keep their own rate (30). The crop is centered on the frame,
not on the face: the agent still looks at frames from the whole video and moves camera_crop where the face is (the
face moves as the author leans in and back). An existing preset.json is never overwritten without --force.

In code: center_crop(w, h, box) -> [w, h, x, y]; propose(w, h, duration) -> (format or None, reason);
start(w, h, fmt, camera_only=False, fps=None) -> the preset dict, or NeedsChoice.
"""
import argparse, json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.join(ROOT, "src") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import ff, preset, video as workspace

FORMATS = ("vertical", "horizontal")
BASES = {  # (format, layout) -> base preset
    ("vertical", "screen"): "presets/tiktok-vertical.json",
    ("vertical", "camera"): "presets/camera-vertical.json",
    ("horizontal", "screen"): "presets/youtube-horizontal.json",
    ("horizontal", "camera"): "presets/camera-horizontal.json",
}
PUBLISH = "presets/publish.json"  # limits.youtube.short_max_duration_s: the longest a Short can be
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


def short_max():
    """The longest a Short can be, in seconds (presets/publish.json): past it, a landscape recording is horizontal."""
    with open(os.path.join(ROOT, PUBLISH), encoding="utf-8") as f:
        return float(json.load(f)["limits"]["youtube"]["short_max_duration_s"])


def mmss(t):
    return "%d:%02d" % divmod(int(round(t)), 60)


def propose(w, h, duration):
    """The recording's upright size and duration (s) -> (format, reason): "vertical" for a portrait one,
    "horizontal" for a landscape one longer than a Short can be, None (the author's choice) for a shorter landscape
    one. reason: one line for the author."""
    if h > w:
        return "vertical", f"portrait ({w}x{h}): a vertical video"
    limit = short_max()
    if duration > limit:
        return "horizontal", (f"landscape ({w}x{h}) and {mmss(duration)} long, past the {mmss(limit)} a Short can be "
                              f"({PUBLISH}): a horizontal video")
    return None, (f"landscape ({w}x{h}) and {mmss(duration)} long, within the {mmss(limit)} a Short can be: a Short "
                  f"(vertical) or a horizontal video, the author's choice")


def start(w, h, fmt, camera_only=False, fps=None):
    """The recording's upright size -> the starting videos/<name>/preset.json (a dict) of format fmt ("vertical" or
    "horizontal"). Portrait, or camera_only: camera only with the largest centered crop of the canvas's shape.
    Landscape or square without camera_only: NeedsChoice, whose message says the two ways on. fps: the recording's
    frame rate, written rounded as canvas.fps for "horizontal" (required there)."""
    if fmt not in FORMATS:
        raise ValueError(f"format {fmt!r}: expected {' or '.join(FORMATS)}")
    if fmt == "horizontal" and fps is None:
        raise ValueError("a horizontal preset needs the recording's fps")
    rate = {"canvas": {"fps": round(fps)}} if fmt == "horizontal" else {}
    if w >= h and not camera_only:
        screen = BASES[fmt, "screen"]
        write = (f"{{\"base\": \"{screen}\", \"canvas\": {{\"fps\": {round(fps)}}}, \"source\": {{..}}}}"
                 if rate else f"{{\"base\": \"{screen}\", \"source\": {{..}}}}")
        raise NeedsChoice(
            f"the recording is {w}x{h}, landscape: choose the layout by looking at frames. Screen + camera (a screen "
            f"to show, with the camera window): measure the crops and write preset.json = {write} "
            f"(edit-video step 2). Camera only (nothing but the camera): run again with --camera-only (the largest "
            f"centered full-height crop).")
    base = BASES[fmt, "camera"]
    box = preset.camera_box(preset.load(base))[2:]
    return {"base": base, **rate, "source": {"w": w, "h": h, "camera_crop": center_crop(w, h, box)}}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Propose the video's format, then write the starting "
                                             "videos/<name>/preset.json.")
    ap.add_argument("--name", required=True, help="video folder videos/<name>/")
    ap.add_argument("--video", required=True, help="the recording")
    ap.add_argument("--format", choices=FORMATS,
                    help="the format confirmed with the author (without it: print the proposal, write nothing)")
    ap.add_argument("--camera-only", action="store_true",
                    help="a landscape recording with no screen to show: camera only, full-height crop")
    ap.add_argument("--force", action="store_true", help="replace an existing preset.json")
    a = ap.parse_args(argv)
    if a.camera_only and not a.format:
        ap.error("--camera-only needs --format")
    v = workspace.named(ap, a.name)
    out = v.path(PRESET)
    try:
        p = ff.probe(a.video)
    except ff.FFmpegError as e:
        raise SystemExit(f"layout: {e}")
    proposed, why = propose(p.w, p.h, p.duration)
    if not a.format:
        print(f"proposed format: {proposed or 'ask the author'} ({why}).")
        print("Confirm the format with the author, then run again with --format "
              + (proposed if proposed else "vertical|horizontal") + ". Nothing written.")
        return None
    if os.path.exists(out) and not a.force:
        raise SystemExit(f"layout: {out} already exists (measured crops?). Use --force to replace it.")
    if proposed and a.format != proposed:
        print(f"format {a.format}, chosen over the proposed {proposed} ({why}).")
    try:
        P = start(p.w, p.h, a.format, a.camera_only, p.fps)
    except NeedsChoice as e:
        raise SystemExit(f"layout: {e}")
    v.ensure()
    with open(out, "w", encoding="utf-8") as f:
        json.dump(P, f, indent=1); f.write("\n")
    shape = "portrait" if p.h > p.w else "landscape"
    fps = f", canvas fps {P['canvas']['fps']}" if "canvas" in P else ""
    print(f"{p.w}x{p.h} ({shape}) -> {a.format}, camera only ({P['base']}), camera_crop "
          f"{P['source']['camera_crop']} (centered){fps}: {out}")
    print("Look at frames from the whole video and move camera_crop where the face is (same size) before the preview.")
    return P


if __name__ == "__main__":
    main()
