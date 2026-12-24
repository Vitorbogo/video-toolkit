#!/usr/bin/env python3
"""The format and starting layout of a video, from the recording: proposes the format, then writes
videos/<name>/preset.json.

Usage:
  bin/py src/vtk/layout.py --name <name> --video RECORDING.mov                       # proposes, writes nothing
  bin/py src/vtk/layout.py --name <name> --video RECORDING.mov --format vertical|horizontal [--camera-only] [--force]

Probes the recording (ff.probe: its upright size, a phone file stored landscape with a 90/270 rotation included, its
duration and frame rate). Without --format it prints the proposed format and the reason, and writes nothing: the
agent confirms the format with the author, then runs again with --format. The proposal, deterministic:
  - portrait (taller than wide: 9:16, 3:4, a 19.5:9 phone...): vertical;
  - landscape (or square) and longer than a Short can be (limits.youtube.short_max_duration_s in
    presets/publish.json, 3 min): horizontal;
  - landscape and shorter: none, the author's choice (a Short or a horizontal video).
An HDR recording is refused first, with the command that makes its SDR copy (src/vtk/color.py).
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

Reframing (reframe(), used by src/vtk/derive.py): the vertical preset of a derived Short, from the preset of the
16:9 video it comes from. Same recording, so every crop lies inside the parent's own:
  - a camera-only parent: camera only, the largest 9:16 crop of its camera_crop;
  - a screen + camera parent: the stack (camera on top, screen under). The camera keeps the parent's crop. The screen
    is the largest crop of the panel's shape in the parent's slide_crop that leaves the recording's camera window
    out: the stack already shows the camera, and a second one under it reads as a mistake. With camera_only=True:
    camera only, from the camera window.
  - MIN_CLEAR: a clear crop with less than half the side of the largest crop of that shape is not used. It holds under
    a quarter of its area, so lines of text and code are cut mid-word, and on a 1080p recording it is upscaled past
    ~1.6x, where strokes one or two pixels wide blur: not readable. The largest crop is then taken where it shows the
    least of the camera window, and the notes say that the window shows (a big window in the middle of the screen
    leaves no clear crop: camera only usually suits it better).
Each crop is centered in the room it has, the neutral place: only frames tell where the face or the content is. A
camera-only crop goes on the face instead when the caller measured it (faces, a Faces; face_x()):
  - it moves sideways inside the parent's camera_crop to where it cuts the face in the fewest frames. A face is cut when
    its landmarks reach the crop's edge (face.EDGE); they stop at the cheeks, so ears and hair can still be out;
  - of the places within SPARE of that, it takes the nearest to the middle of the faces it holds: one frame of the
    author leaning far out does not push the face to the edge of the crop in all the others;
  - the note counts the frames measured and those where the face is cut, a WARNING past face.EDGE_SHARE of them.
On a camera-only parent whose camera_crop leaves out room for a taller 9:16 crop, a note gives it, placed the same way. It is not
taken: the parent's crop may hide something on purpose.

In code: center_crop(w, h, box) -> [w, h, x, y]; propose(w, h, duration) -> (format or None, reason);
start(w, h, fmt, camera_only=False, fps=None) -> the preset dict, or NeedsChoice; reframe(parent, camera_only=False,
faces=None) -> (the preset dict, notes).
"""
import argparse, json, math, os, statistics, sys
from typing import NamedTuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.join(ROOT, "src") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import color, face, ff, preset, shots, video as workspace

FORMATS = ("vertical", "horizontal")
BASES = {  # (format, layout) -> base preset
    ("vertical", "screen"): "presets/tiktok-vertical.json",
    ("vertical", "camera"): "presets/camera-vertical.json",
    ("horizontal", "screen"): "presets/youtube-horizontal.json",
    ("horizontal", "camera"): "presets/camera-horizontal.json",
}
PUBLISH = "presets/publish.json"  # limits.youtube.short_max_duration_s: the longest a Short can be
PRESET = "preset.json"
MIN_CLEAR = 0.5  # reframe(): the least side of a readable clear crop, over the largest crop's (reason: docstring)
SPARE = 0.05     # face_x(): share of the faces (one at least) that may be cut to keep the crop centered on the others
CUT_SHOWN = 5    # times of cut frames a note lists


class NeedsChoice(Exception):
    """A landscape recording: screen + camera or camera only is the agent's choice (the message says how)."""


class Faces(NamedTuple):
    """Where the face is in frames of the recording (measured by derive.py)."""
    frames: int = 0    # frames read
    spans: tuple = ()  # (recording s, left, right) of the face in each frame that shows one, recording px
    why: str = ""      # no spans: the reason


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


def _crop_in(x0, y0, x1, y1, box):
    """The largest crop of box's shape in the recording's x0-x1 by y0-y1, centered, all of it on even pixels; None
    when nothing fits."""
    x0, y0, x1, y1 = math.ceil(x0 / 2) * 2, math.ceil(y0 / 2) * 2, even(x1), even(y1)
    if x1 - x0 < 2 or y1 - y0 < 2: return None
    w, h, x, y = center_crop(x1 - x0, y1 - y0, box)
    return [w, h, x0 + x, y0 + y] if w and h else None


def _screen_crop(S, box):
    """The parent's source block -> (slide_crop of box's shape, does it show the camera window?). See MIN_CLEAR."""
    (sw, sh, x0, y0), (cw, ch, cx, cy) = S["slide_crop"], S["camera_crop"]
    x1, y1 = x0 + sw, y0 + sh
    full = _crop_in(x0, y0, x1, y1, box)
    if not shots.camera_in_screen({"source": S}): return full, False
    # the largest rectangle that avoids one window lies wholly beside, above or below it
    sides = [(x0, y0, cx, y1), (cx + cw, y0, x1, y1), (x0, y0, x1, cy), (x0, cy + ch, x1, y1)]
    clear = max(filter(None, (_crop_in(*r, box) for r in sides)), key=lambda c: c[0], default=None)
    if clear and clear[0] >= MIN_CLEAR * full[0]: return clear, False
    w, h, x, y = full
    shown = lambda c: (max(0, min(c[0] + w, cx + cw) - max(c[0], cx)) * max(0, min(c[1] + h, cy + ch) - max(c[1], cy)))
    lo = lambda t: math.ceil(t / 2) * 2
    x, y = min([(x, y), (lo(x0), y), (even(x1 - w), y), (x, lo(y0)), (x, even(y1 - h))], key=shown)
    return [w, h, x, y], True


def _holds(x, w, a, b):
    """Is a face from a to b whole in the crop of width w at x?"""
    return a > x + face.EDGE * w and b < x + w - face.EDGE * w


def face_x(spans, w, x0, x1):
    """The x of a w-wide crop inside x0-x1 for faces [(left, right)] (rules: module docstring), on even pixels."""
    xs = range(math.ceil(x0 / 2) * 2, even(x1) - w + 1, 2)
    held = {x: [s for s in spans if _holds(x, w, *s)] for x in xs}
    middle = lambda faces: statistics.median((a + b) / 2 for a, b in faces) - w / 2
    near = middle(spans)
    best = max(xs, key=lambda x: (len(held[x]), -abs(x - near)))
    near = middle(held[best] or spans)
    least = len(held[best]) - max(1, int(SPARE * len(spans)))
    return min((x for x in xs if len(held[x]) >= least), key=lambda x: abs(x - near))


def _face_note(faces, crop):
    """How a camera-only crop was placed, for its note."""
    look = "look at frames and move its x where the face is"
    if not faces: return f"centered: {look}"
    if not faces.spans: return f"centered, the face was not measured ({faces.why}): {look}"
    n, cut = len(faces.spans), [t for t, a, b in faces.spans if not _holds(crop[2], crop[0], a, b)]
    placed = f"placed on the face, found in {n} of {faces.frames} frames"
    if not cut: return f"{placed} and whole in all of them"
    at = ", ".join(f"{t:.1f}" for t in cut[:CUT_SHOWN]) + (", ..." if len(cut) > CUT_SHOWN else "")
    line = f"{placed}; the crop's edge cuts it in {len(cut)} of them (recording s {at}): look at those"
    if len(cut) <= face.EDGE_SHARE * n: return line
    return f"WARNING: {line}, no place for a crop this wide holds it in many more"


def reframe(parent, camera_only=False, faces=None):
    """The merged preset of a 16:9 video -> (the starting preset.json of a Short derived from it, notes for the author:
    each crop and its scale, canvas px per recording px). faces: a Faces, for a camera-only Short (None: nobody looked).
    Rules: module docstring. Pure."""
    S = parent["source"]
    layout = "screen" if preset.has_slide(parent) and not camera_only else "camera"
    base = BASES["vertical", layout]
    child = preset.load(os.path.join(ROOT, base))
    box = preset.camera_box(child)[2:]
    source, notes = {k: S[k] for k in ("w", "h") if k in S}, []

    def note(what, crop, width):
        k = width / crop[0]
        notes.append(f"{what}: {crop[0]}x{crop[1]} at {crop[2]},{crop[3]} of the recording, {k:.2f}x on the canvas"
                     + (" (upscaled: check its sharpness on a full-size frame)" if k > 1 else ""))

    if layout == "camera":
        cw, ch, x, y = S["camera_crop"]
        crop = source["camera_crop"] = _crop_in(x, y, x + cw, y + ch, box)
        if faces and faces.spans: crop[2] = face_x([s[1:] for s in faces.spans], crop[0], x, x + cw)
        note("camera only", crop, box[0])
        notes[-1] += "; " + _face_note(faces, crop)
        full = None if preset.has_slide(parent) else _crop_in(0, 0, S["w"], S["h"], box)
        if full and full[0] > crop[0]:
            if faces and faces.spans: full[2] = face_x([s[1:] for s in faces.spans], full[0], 0, S["w"])
            notes.append(f"a taller crop is possible outside the long video's camera_crop: {full[0]}x{full[1]} at "
                         f"{full[2]},{full[3]}, "
                         f"{box[0] / full[0]:.2f}x on the canvas (looser and sharper). Not taken: the long video may "
                         "leave that part out on purpose, ask the author")
        return {"base": base, "source": source}, notes
    source["camera_crop"] = list(S["camera_crop"])
    note("camera (top)", source["camera_crop"], box[0])
    panel = child["layout"]["slide"]
    source["slide_crop"], window = _screen_crop(S, (panel["w"], panel["h"]))
    note("screen (under it)", source["slide_crop"], panel["w"])
    notes[-1] += ("; WARNING: the recording's camera window shows in it (no clear crop of the screen is big enough to "
                  "read): consider camera only" if window else
                  "; the camera window is out of it: look at frames and move it where the content is")
    return {"base": base, "source": source}, notes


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
    refused = color.hdr(a.video, p.color)
    if refused: raise SystemExit(f"layout: {refused}")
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
