#!/usr/bin/env python3
"""Renders each plan piece on the preset's canvas (vertical 9:16 or horizontal 16:9: face + slide + captions), and
joins them all. The camera is scaled into its box (layout.camera, preset.camera_box: the canvas width on the vertical
presets, a picture-in-picture on youtube-horizontal) and drawn over the slide panel. A camera-only preset
("layout": {"slide": null}, src/vtk/preset.py) draws no slide panel: the camera alone fills its box (the whole
canvas), with blur, zoom, camera_filter and captions as always; it takes no --panel and no slide-only J/L-cut
("slide" in a piece's "j"). The camera crop must have its box's shape (checked: it would stretch) on a camera-only
preset and on one whose layout.camera declares w (the picture-in-picture of youtube-horizontal); the vertical
screen + camera presets' full-width camera is not checked.
The frame rate is the preset's canvas.fps. A long video ("kind": "long", the horizontal presets) keeps the
recording's rate (30 or 60, src/vtk/layout.py writes it): one whose canvas.fps differs from the recording's (rounded)
is refused. The recording's rate is ff.probe's: rounded (29.97 -> 30, 59.94 -> 60), and 30 when outside 23.5-60.5.

Views (a preset with a "views" block, youtube-horizontal; src/vtk/shots.py): each clip shows one view, "pip" (the
screen with the camera in its box, framed by views.border/radius in the brand's views.color), "camera" (the camera
crop fills the canvas) or "screen" (no camera). edit.json's "shots" (render_plan's shots) picks them per stretch of
the recording, views.default the rest; a clip is cut where the view changes (shots.switches: on a join within
shots.SNAP_S). The camera crop is checked against the shape of each box it is drawn in (the pip box, the canvas for
"camera"), and slide_crop only when a view draws the screen. A preset without views draws as before, one layout for
every clip. With views, the render that writes final.mov also writes <out>/views.json, the view of each stretch in
final time ([{"from", "to", "view"}], seconds; frame for frame with final.mov and clean.mp4): face.py reads the camera
where each view draws it (src/vtk/facestrip.py).

Usage:
  bin/py src/vtk/render.py --name <name> --video RECORDING.mov             # final: videos/<name>/render/
  bin/py src/vtk/render.py --name <name> --video RECORDING.mov --preview   # = --out videos/<name>/render_prev --scale 0.5 --crf 30
  bin/py src/vtk/render.py --name <name> --video RECORDING.mov --preview --chapter 2   # one chapter: chapter02.mov
  --name fills --preset (videos/<name>/preset.json, or the default base preset, video.BASE_PRESET, when it has none),
  --plan (videos/<name>/plan.json) and --out; each flag given wins, and without --name they are required.
Outputs in --out: clips/<key>.mov (picture only, one clip per stretch of the PICTURE timeline, named by its hash),
sound.wav (the whole sound track, PCM 48 kHz), list.txt and, when all clips are ready, final.mov (clips joined without
re-encoding, plus sound.wav). Then: vtk/postaudio.py --in <out>/final.mov.
The final render of --name (no --preview, no other --out) also writes videos/<name>/clean.mp4: the same picture without the
captions (picture only, frame for frame with final.mov), from the clean clips and list-clean.txt.
face.py and thumb.py read it, so the face strip is the whole camera box (src/vtk/facestrip.py). Each clean clip has
its own hash, without the captions: a caption fix redoes only the captioned clip. Always on, not a flag: it costs
one more encode per clip only when the picture changes, and a clean.mp4 left from an older plan would give the
covers the wrong frames: any other --name render (a preview, another --out) and a run that does not finish delete
it.

Sound and picture are built apart. The plan's pieces are the sound timeline: sound.wav is each piece's audio,
exactly round((e - s) * fps) frames long, with a short fade at each end, joined. The picture timeline has the same
total length; it is one clip per piece unless a piece has a J-cut or an L-cut ("j": [lead, area],
src/vtk/jcut.py): then the camera and/or slide switch to that piece `lead` seconds after its sound starts (before
it, for an L-cut's negative lead), and the clips are cut at those picture edit points. Captions follow the sound
(sliced from the sound timeline into each clip). Frame grid: every clip and every sound piece is a whole number of
frames, so nothing drifts at the joins. Every time here comes from src/vtk/timeline.py, the rule sfx.py and the
illustrations read too.

Resumes where it stopped: each clip is cached under the hash of everything that affects it (piece, preset blocks,
camera filter, --scale, --crf, recording file): clips/<key>.mov, key = the hash's first 16 hex digits, and <key>.json
with the whole hash. The cache is keyed by content, not position: a cut that adds or removes clips leaves every other
clip's file in place, and a clip whose hash changed is redone. A whole render deletes the clips no longer in the plan.
An older render's positional clips (c00.mov + c00.json...) are moved into clips/ under their hash: they still count.
--budget limits the time per run (s): no clip starts after it. --jobs N encodes N clips at once (each an ffmpeg).

Chapters (a long video, edit.json "chapters" that keep their craft rules, src/vtk/chapters.py; main() passes them):
the clips are also cut where each chapter starts (chapters.spans' final time, on the frame grid), so a chapter is a run
of whole clips, and a change in one chapter re-renders only its clips (an illustration --panel is the exception: it is
in final time, so a change of length moves it under every later clip). --chapter N (with --preview, refused without
it: the final render is the whole video) renders only chapter N's clips into <out>/chapterNN.mov, with its slice of
sound.wav (sample exact): the preview to watch before reviewing the next chapter. An older chapterNN.mov is deleted
when its render starts, and chapterNN.json keeps the key of what it holds (its clips and its slice of sound.wav): a
whole render deletes every chapterNN.mov whose key no longer matches the plan (a re-cut since; a chapter the video no
longer has), so a chapter file never shows an older cut. Those clips are the same files the whole render joins, so it reuses them. The recording is
never split: one sound.wav for the whole plan, and postaudio.py's voice chain and loudness run once, on the whole
final.mov (postaudio.py refuses an --in that does not last as long as the plan).

Camera look: camera_filter in the preset, its "mode" by default (--camera-filter picks another key). Each look is an
ffmpeg filter string or an object with a LUT, its mix, a white balance and vibrance (src/vtk/look.py); look.py
--name <name> draws the same frames under every look, to pick one by looking.

Zoom (optional): a plan.json piece with "z": 1.1 zooms only the camera window (slide and captions don't change).
Without "z", or "z": 1, no zoom. Maximum MAX_ZOOM (punch.MAX_SCALE).

Punch-in (src/vtk/punch.py, its craft rules there): where the camera fills the canvas (a camera-only preset, the
"camera" view), its scale alternates between 1.0 and the preset's "punch" "scale" at each join, through the same zoom
(zoom_crop), except on a join with a J/L-cut, a whoosh (sfx.json, when the level runs the sound effects), a view
change, the author's zoom (a plan "z" that draws at this level) or a piece under punch.MIN_PIECE. edit.json "punch"
(render_plan's punch) turns it off or leaves one join unchanged; RenderResult.punch says where it was skipped or
refused, and out/punch.json keeps those lines and the joins it punched (written with final.mov: sfx.py check and
postaudio.py refuse a whoosh on one). A clip at 1.0 keeps its hash: turning it on redoes only the punched clips.

Illustration (optional, skill illustrations): --panel videos/<name>/illustration.mp4 puts that video in place of the
cropped slide. It is in FINAL video time (after the cuts) and scaled to layout.slide; slide_crop is not used (but is
still checked). Panel shorter than the video: freezes on the last frame.

Palette (edit.json "palette", with --name; src/vtk/palette.py): the background, the hook, the pip's frame and the
captions take its colors. They are in the clips' hashes, so changing it redoes the clips and not the sound; without one
no hash changes. A --panel that is the video's own illustration in other colors is refused.

Blur (optional): "blur_rec": [[t0, t1, x, y, w, h], ...] in any piece blurs the x/y/w/h box (pixels of the original
recording) between t0 and t1 (recording time) wherever the picture shows that footage, borrowed by a J-cut or an L-cut
included, before cropping camera and slide. An old plan's "blur" (t0/t1 from the piece start) still works
(src/vtk/timeline.py).

Before rendering, checks the recording (ff.probe, which reads a rotated recording upright): resolution equal to the preset's source.w/h (when present) and
crops/boxes inside the frame, and the camera crop of its box's shape (camera_shape: camera only, an explicit box, the
views drawn). An HDR recording is refused with the command that makes its SDR copy, and the recording and the --panel
are brought to bt709, which every clip is tagged with (src/vtk/color.py).

In code: render_plan(plan, P, video, out, scale=, crf=, budget=, camera_filter=, panel=, lang=, shots=, burn=, punch=,
cues=, chapters=, chapter=, jobs=) -> RenderResult (what was rendered, final.mov or None); every problem raises
RenderError, which main() turns into the exit message.

Captions: drawn with Pillow (src/vtk/captions.py), whole sentence with the spoken word highlighted
("highlight"). Homebrew's ffmpeg has no libass: no .ass/subtitles here. Font: subtitles.font_file. A caption's
line break follows the spoken language (lang.break_cost): main() resolves it as cuts.py does (caption_lang).
Burned in or not: captions.burned (edit.json "burn_captions"; by default a short's are and a long video's are not);
the preset's subtitles "style" draws them ("line" on the horizontal presets). The final render of a long video
(kind "long") also writes videos/<name>/captions.<lang>.srt (src/vtk/srt.py), before any clip, when its edit level
has captions. A cue that breaks a caption-file rule skips it (an older one is renamed .stale) and prints why; the
render goes on: cuts.py listed the cue in edit-plan.md, and publish.py refuses a long video without its .srt.

Edit level (edit.json "level" with --name, src/vtk/levels.py; without --name, levels.DEFAULT): below each step's
level in levels.STEPS, render leaves it out: "captions", "punch" (the punch-in), "zoom" (the plan's "z"), "hook",
"cover" (clean.mp4) and "illustration" (--panel). Each prints levels.skipped()'s line. The plan is the same at every
level: raising the level re-renders, it never re-cuts.

4K (edit.json "resolution": "4k" with --name, src/vtk/preset.py output_scale): the final render (no --preview, no
other --out, no --scale) runs at --scale 2, 3840x2160 from the 1080p preset, every pixel size (canvas, layout,
captions, hook, the pip's frame) doubled; clean.mp4 too (face.py and thumb.py scale it to the canvas first, the
covers stay 1280x720). Refused (exit) for a recording under 3840x2160, a canvas that is not 16:9, or a --panel
smaller than the doubled slide box (illustration.py draws it at 1920x1080: upscaled, it adds pixels, not detail; render
4K without it, or keep it at 1080p). The preview stays at its 0.5 of the preset's canvas. The previews and another
--out never read "resolution", so a bad value passes them: cuts.py and the final render refuse it.
"""
import argparse, hashlib, json, math, os, re, sys, threading, time, wave
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.join(ROOT, "src") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import preset, video as workspace
from vtk import brand as brand_mod, captions, ff, hook as hook_mod, look, palette, srt, timeline, transitions
from vtk import color as color_mod
from vtk import lang as lng
from vtk import levels
from vtk import shots as shots_mod
from vtk import chapters as chapters_mod
from vtk import punch as punch_mod

EYE_LINE = 0.38  # eyes at this height of the camera frame: zoom grows from it
MAX_ZOOM = punch_mod.MAX_SCALE  # above this the zoom is too noticeable
STRETCH_PX = 2  # a camera crop this many px off its box's shape still passes (even-pixel rounding)
AR = 48000  # clip audio: 16-bit PCM, 48 kHz
VERSION = 6  # changes when the way of rendering changes: forces the clips to be redone
CLIPS = "clips"  # in --out: every clip by its key (clip_key), with its caption and hook images
KEY_RE = re.compile(r"^([0-9a-f]{16})[.-]")  # a file of clips/ and the clip it belongs to
OLD_RE = re.compile(r"^c\d+(-clean)?(\.mov|\.json|\.mov\.part|\.ass|\.mp4|\.z|-cap[-.].*|-hook\.png)$")  # before #112
FINAL_RENDER = {"out": workspace.RENDER, "scale": 1.0, "crf": "20"}  # --name's output folder and quality
PREVIEW_RENDER = {"out": "render_prev", "scale": 0.5, "crf": "30"}   # --preview: light, to watch before the final
JOBS = max(1, min(4, (os.cpu_count() or 2) // 2))  # main()'s --jobs: x264 already threads each encode


class RenderError(Exception):
    """A plan, preset or recording render can't use, or an ffmpeg failure: the message is for the author."""


@dataclass
class RenderResult:
    out: str                    # the output folder (absolute)
    final: str | None           # final.mov, or None when the budget stopped the run before every clip was ready
    clips: int                  # picture clips of the plan
    clean: str | None = None    # the uncaptioned picture (render_plan's clean_video) once every clean clip is ready
    ready: int = 0              # clips ready at the end of the run (rendered now or before)
    rendered: list = field(default_factory=list)  # indices re-encoded by this run (the rest were already ready)
    camera_filter: str = ""
    jcuts: int = 0
    lcuts: int = 0
    skipped: list = field(default_factory=list)  # levels.skipped()'s lines: what the edit level left out
    shots: list = field(default_factory=list)  # shots.switches' lines: where each edit.json shot landed
    files: list = field(default_factory=list)  # each picture clip's captioned file (clips/<key>.mov), in order
    chapters: list = field(default_factory=list)  # one line per chapter rendered: its clips rendered and cached
    chapter: str | None = None  # --chapter's chapterNN.mov, once its clips are ready
    punch: list = field(default_factory=list)  # punch.scales' lines: the punch-ins, where skipped or refused


def zoom_crop(crop, z, eye=EYE_LINE):
    """[w, h, x, y] of the camera in the recording -> smaller crop (zoom z), centered horizontally and with the
    eye line kept at the same height. z <= 1 returns the original crop."""
    w, h, x, y = crop
    if z <= 1.001:
        return [w, h, x, y]
    w2, h2 = int(w / z) // 2 * 2, int(h / z) // 2 * 2
    return [w2, h2, x + (w - w2) // 2, y + int(eye * (h - h2))]


def zoom_of(c, n):
    z = float(c.get("z", 1.0))
    if z > MAX_ZOOM: print(f"warning: piece {n} with zoom {z:g}, capped at {MAX_ZOOM:g}"); z = MAX_ZOOM
    return 1.0 if z <= 1.001 else z


BLUR_KEYS = ("blur_rec", "blur")  # recording time; an old plan's, relative to the piece (timeline.blur_boxes)


def check_plan(plan, fps):
    """Validates the whole plan before rendering -> (Timeline, zoom of each piece). Raises RenderError."""
    for n, c in enumerate(plan):
        for key in BLUR_KEYS:
            for b in c.get(key, []):
                if len(b) != 6 or b[1] <= b[0] or b[4] <= 0 or b[5] <= 0:
                    raise RenderError(f"render: piece {n}, {key} {b}: expected [t0, t1, x, y, w, h] with t1 > t0, "
                                      "w and h > 0.")
    try:
        tl = timeline.Timeline(plan, fps)
    except timeline.TimelineError as e:
        raise RenderError(f"render: {e}")
    return tl, [zoom_of(c, n) for n, c in enumerate(plan)]


def camera_shape(P, used=None):
    """check_source's keywords for preset P whose clips show the views `used` (a set; None: a preset without views):
    {"shapes": [(w, h)], "slide": bool}. shapes: the boxes the camera crop is scaled into, whose shape it must have:
    a camera-only preset's box, an explicit camera box (layout.camera declares w: the picture-in-picture) when a clip
    draws it, the canvas for the "camera" view; the vertical screen + camera presets' full-width camera is not
    checked. slide: a clip draws the screen, so slide_crop is read."""
    box = preset.camera_box(P)[2:]
    if not preset.has_slide(P):
        return {"shapes": [box], "slide": False}
    if used is None:
        return {"shapes": [box] if "w" in P["layout"]["camera"] else [], "slide": True}
    canvas = (P["canvas"]["w"], P["canvas"]["h"])
    return {"shapes": ([box] if "pip" in used else []) + ([canvas] if "camera" in used else []),
            "slide": bool(used & {"pip", "screen"})}


def check_source(S, size, plan, shapes=(), slide=True, hdr=None):
    """List of problems: resolution different from source.w/h, crop or blur box outside the frame. shapes: the (w, h)
    boxes the camera crop is scaled into (camera_shape): a camera_crop of another shape is a problem (it would
    stretch). slide False (no clip draws the screen: a camera-only preset): slide_crop is not read. hdr: color.hdr's
    refusal of the recording, first in the list (None: not HDR)."""
    W, H = size; errs = [hdr] if hdr else []
    if "w" in S and "h" in S and (S["w"], S["h"]) != (W, H):
        errs.append(f"the recording is {W}x{H}, but the preset expects {S['w']}x{S['h']} (source.w/h). "
                    "Use/measure a preset for this recording (videos/<name>/preset.json).")
    boxes = [("camera_crop", S["camera_crop"])]
    cw, ch = S["camera_crop"][:2]; seen = set()
    for fw, fh in shapes:
        ratio = (fw // math.gcd(fw, fh), fh // math.gcd(fw, fh))  # one message per shape (the pip box and canvas: 16:9)
        if ratio in seen or abs(cw - ch * fw / fh) <= STRETCH_PX: continue
        seen.add(ratio)
        errs.append(f"camera_crop = {cw}x{ch} is not the shape of the camera's {fw}x{fh} box: it would stretch. "
                    f"Crop {round(ch * fw / fh)}x{ch} (or {cw}x{round(cw * fh / fw)})"
                    + ("; src/vtk/layout.py writes the largest centered one." if not slide else "."))
    if slide and S.get("slide_crop") is None:
        errs.append("slide_crop is missing, and the preset draws a slide panel (layout.slide). A camera-only preset "
                    "sets \"layout\": {\"slide\": null} (presets/camera-vertical.json).")
    elif slide:
        boxes.append(("slide_crop", S["slide_crop"]))
    for n, c in enumerate(plan):
        boxes += [(f"piece {n} {key} {b}", [b[4], b[5], b[2], b[3]]) for key in BLUR_KEYS for b in c.get(key, [])]
    for name, (w, h, x, y) in boxes:
        if w <= 0 or h <= 0 or x < 0 or y < 0 or x + w > W or y + h > H:
            errs.append(f"{name} = {w}x{h} at ({x}, {y}) goes outside the {W}x{H} frame.")
    return errs


def even_box(x, y, w, h, W, H):
    """A box of the W x H recording -> (x, y, w, h) on even pixels (yuv420), only growing outwards (it covers at
    least what was asked) and clipped to the frame."""
    x0, y0 = int(x) // 2 * 2, int(y) // 2 * 2
    x1, y1 = min(W, math.ceil((x + w) / 2) * 2), min(H, math.ceil((y + h) / 2) * 2)
    return x0, y0, x1 - x0, y1 - y0


def blur_graph(boxes, size, src="v0", tag=""):
    """Blur of the [t0, t1, x, y, w, h] boxes over the recording, before the crops.
    Returns (filter_complex fragment ending in ';', output label). tag keeps two chains' labels apart."""
    W, H = size; g = []; cur = src
    for i, (t0, t1, x, y, w, h) in enumerate(boxes):
        x0, y0, bw, bh = even_box(x, y, w, h, W, H)
        sigma = min(100, max(10, min(bw, bh) // 3))
        en = f"enable='between(t,{t0:g},{t1:g})'"
        nxt = f"bl{tag}{i + 1}"
        g.append(f"[{cur}]split=2[bm{tag}{i}][bc{tag}{i}];[bc{tag}{i}]crop={bw}:{bh}:{x0}:{y0},gblur=sigma={sigma}:steps=3[bk{tag}{i}];"
                 f"[bm{tag}{i}][bk{tag}{i}]overlay={x0}:{y0}:{en}[{nxt}];")
        cur = nxt
    return "".join(g), cur


def clip_hash(c, z, P, cam_extra, scale, crf, video, panel=None, lang=None, captions=True, hook=None, brand=None):
    """Hash of everything that changes the clip: if it changes, the clip is redone. captions False: a clip with nothing
    drawn over the picture, which leaves the captions out (ev, wt, subtitles, lang) and the hook: the clean clip's,
    and also a bare captioned clip's (no captions burned and no hook), which is the same picture, so the same hash.
    A captioned clip that draws something never equals the clean clip's.
    hook = {"spec": hook.check()'s, "end": its end in clip time} on a clip it is drawn on, else None; with the
    preset's "hook" block and brand (colors, title font) it is part of the hash."""
    clean = lambda d: {k: v for k, v in d.items() if not k.startswith("_")}
    st = os.stat(video)
    data = {"v": VERSION, "s": c["s"], "e": c["e"], "ev": c["ev"], "wt": c.get("wt"), "z": z, "blur": c.get("blur", []),
            "ss": c.get("ss"), "bs": c.get("bs", []),
            "canvas": clean(P["canvas"]), "source": clean(P["source"]), "layout": clean(P["layout"]),
            "subtitles": clean(P["subtitles"]),
            "cam": cam_extra, "scale": scale, "crf": str(crf), "lang": lang,
            "video": [video, st.st_size, int(st.st_mtime)]}
    if c.get("view"):  # a preset with views (shots.py): the clip's view and, on a pip, its frame
        data["view"] = [c["view"], c.get("frame")]
    if panel:  # (file, start in the final video): the illustration changed or the piece moved in the timeline
        pt = os.stat(panel[0]); data["panel"] = [panel[0], pt.st_size, int(pt.st_mtime), round(panel[1], 4)]
    if hook and captions:
        data["hook"] = {**hook, "end": round(hook["end"], 4), "cfg": clean(P.get("hook") or {}),
                        "brand": brand and {"colors": brand["colors"], "font": brand["fonts"]["title"]}}
    if not captions:
        for k in ("ev", "wt", "subtitles", "lang"): del data[k]
        data["clean"] = True
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def rounded(r, inset=0):
    """geq expression, per pixel of a box: 1 inside its rectangle inset by `inset` px with corners of radius r, 0
    outside, the curve's edge pixel blended."""
    k = r + inset
    return (f"clip({r}+1-hypot(max(max({k}-X,X-(W-1-{k})),0),max(max({k}-Y,Y-(H-1-{k})),0)),0,1)")


def framed(w, h, fps, frame):
    """The pip view's frame for a w x h camera box, frame = {"border", "radius", "color"} already in output pixels:
    (filter applied to the camera chain, filter_complex source of the border ring labeled [ring] or "" without a
    border). Each mask is computed on one frame and looped: geq never runs per frame."""
    r, b = frame["radius"], frame["border"]
    once = f"r={fps},trim=end_frame=1"
    cam = (f",format=yuva420p[cr];color=c=black:s={w}x{h}:{once},format=gray,geq=lum='255*{rounded(r)}',"
           f"loop=loop=-1:size=1[cm];[cr][cm]alphamerge") if r else ""
    ring = (f"color=c=0x{frame['color'].lstrip('#')}:s={w}x{h}:{once},format=rgba,geq=r='r(X,Y)':g='g(X,Y)':"
            f"b='b(X,Y)':a='255*{rounded(r)}*(1-{rounded(max(r - b, 0), b)})',loop=loop=-1:size=1[ring];") if b else ""
    return cam, ring


def clip_cmd(c, nq, z, P, size, cam_extra, scale, crf, video, caption, out, panel=None, hook=None,
             colors=(ff.Color(), ff.Color())):
    """ff.run arguments of the picture-only clip of nq frames. c = {"s": camera source start, "ev", "wt", "blur"} plus, when the slide comes
    from another moment of the recording (J-cut on one area only), "ss" (slide source start) and "bs" (its blur), and
    on a preset with views (src/vtk/shots.py) "view" ("pip", "camera", "screen") and, on a pip, "frame".
    caption = (concat list with the caption PNGs, strip height), from captions.overlay; None: the clean clip, the
    same picture ([t2]) without them.
    panel = (illustration video, start of this clip in the final video) or None: in place of the cropped slide.
    hook = (hook PNG, its y on the canvas, the clip time it ends at) or None: drawn over the captioned picture until
    then (src/vtk/hook.py); the clean clip never gets one.
    colors = (the recording's, the panel's) ff.Color: each is brought to bt709 as it is decoded (src/vtk/color.py)."""
    even = lambda x: int(round(x * scale / 2)) * 2
    cv, L, S = P["canvas"], P["layout"], P["source"]
    fps = cv["fps"]; W, H = even(cv["w"]), even(cv["h"])
    view = c.get("view")  # None: a preset without views, the camera over the slide panel on every clip
    cam_on, slide_on = view != "screen", preset.has_slide(P) and view != "camera"
    cam_x, cam_y, cam_w, cam_h = (0, 0, W, H) if view == "camera" else (even(v) for v in preset.camera_box(P))
    cw, ch, cx, cy = zoom_crop(S["camera_crop"], z)
    fr = c.get("frame") if view == "pip" else None
    fr = fr and {"border": max(1, round(fr["border"] * scale)) if fr["border"] else 0,
                 "radius": round(fr["radius"] * scale), "color": fr["color"]}
    shape, ring = framed(cam_w, cam_h, fps, fr) if fr else ("", "")
    cam = f"crop={cw}:{ch}:{cx}:{cy},scale={cam_w}:{cam_h}{cam_extra}{shape}[cam];"
    bg, src = blur_graph(c.get("blur", []), size)
    D = nq / fps
    apart = slide_on and not panel and c.get("ss") is not None and abs(c["ss"] - c["s"]) > 1e-4
    grab = lambda k: f"{color_mod.to_bt709(colors[k])},setpts=PTS-STARTPTS,fps={fps},tpad=stop_mode=clone:stop_duration=1"
    ix = 1 if caption is None else 2  # the panel's or the slide's own input: after the caption list, when there is one
    own = cam_on or not (panel or apart)  # the recording at the clip's own time is drawn (input 0, [v0])
    if not slide_on:  # camera only, or the "camera" view: the camera alone on the canvas (no panel then)
        pic = f"[{src}]{cam}[bg][cam]overlay={cam_x}:{cam_y}:shortest=1[t2];"
    else:
        sl_w, sl_h, sl_x, sl_y = (even(L["slide"][k]) for k in ("w", "h", "x", "y"))
        sw, sh, sx, sy = S["slide_crop"]
        camera = f"[{src}]{cam}" if cam_on else ""
        if panel:
            slide = f"{camera}[{ix}:v]{grab(1)},scale={sl_w}:{sl_h}[sl];"
        elif apart:  # slide from another moment of the recording: its own input and its own blur
            bs, ssrc = blur_graph(c.get("bs", []), size, "w0", "s")
            slide = f"{camera}[{ix}:v]{grab(0)}[w0];{bs}[{ssrc}]crop={sw}:{sh}:{sx}:{sy},scale={sl_w}:{sl_h}[sl];"
        elif cam_on:
            slide = f"[{src}]split=2[a][b];[a]{cam}[b]crop={sw}:{sh}:{sx}:{sy},scale={sl_w}:{sl_h}[sl];"
        else:  # the "screen" view: the slide alone
            slide = f"[{src}]crop={sw}:{sh}:{sx}:{sy},scale={sl_w}:{sl_h}[sl];"
        if not cam_on:
            pic = slide + f"[bg][sl]overlay={sl_x}:{sl_y}:shortest=1[t2];"
        elif ring:  # the pip's border over the camera's edge
            pic = (slide + f"[bg][sl]overlay={sl_x}:{sl_y}[t1];[t1][cam]overlay={cam_x}:{cam_y}:shortest=1[tc];"
                   f"{ring}[tc][ring]overlay={cam_x}:{cam_y}:shortest=1[t2];")
        else:  # the camera last: a picture-in-picture sits over the slide panel (apart boxes: the same picture)
            pic = slide + f"[bg][sl]overlay={sl_x}:{sl_y}[t1];[t1][cam]overlay={cam_x}:{cam_y}:shortest=1[t2];"
    extra = (["-ss", f"{panel[1]:.4f}", "-t", f"{D + 0.5:.3f}", "-i", panel[0]] if panel and slide_on else
             ["-ss", f"{c['ss']:.4f}", "-t", f"{D + 0.5:.3f}", "-i", video] if apart else [])
    fg = (f"color=c={cv['bg']}:s={W}x{H}:r={fps}[bg];"
          + (f"[0:v]{grab(0)}[v0];{bg}" if own else "") + pic + ("" if caption is None else
          f"[1:v]fps={fps},format=rgba[cap];[t2][cap]overlay=0:{H - even(P['subtitles']['margin_v']) - caption[1]}:eof_action=pass[v]"))
    last = "t2" if caption is None else "v"
    if hook and caption is not None:  # its own input, after the caption list and the panel's or the slide's
        hi = 2 + (1 if extra else 0)
        fg += f";[{hi}:v]format=rgba[hk];[v][hk]overlay=0:{hook[1]}:enable='lt(t,{hook[2]:.4f})'[vh]"
        extra = extra + ["-loop", "1", "-framerate", str(fps), "-t", f"{D + 0.5:.3f}", "-i", hook[0]]; last = "vh"
    fg = f"{fg.rstrip(';')};[{last}]{color_mod.TAG}[out]"  # again: the background under it all has no primaries or transfer
    return ["-y", "-ss", f"{c['s']:.4f}", "-t", f"{D + 0.5:.3f}", "-i", video,
            *([] if caption is None else ["-f", "concat", "-safe", "0", "-i", caption[0]]), *extra,
            "-filter_complex", fg, "-map", "[out]", "-an", "-frames:v", str(nq),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf), "-pix_fmt", "yuv420p", "-r", str(fps), "-f", "mov", out]


def sound_cmd(plan, nframes, P, video, out):
    """ff.run arguments of the whole sound track: each piece's audio, exactly nq/fps long, faded in/out, joined (PCM 48 kHz).
    first_pts=0 keeps each piece on the picture's clock: one that starts before the audio stream does (the audio
    starts later than the picture, src/vtk/clock.py) gets silence there, not its audio pulled early."""
    fps, cut = P["canvas"]["fps"], P["cut"]
    fi, fo = cut["audio_fade_in_s"], cut["audio_fade_out_s"]
    ins, fg = [], []
    for n, (c, nq) in enumerate(zip(plan, nframes)):
        D = nq / fps; ns = round(D * AR)
        ins += ["-ss", str(c["s"]), "-t", f"{D + 0.5:.3f}", "-i", video]
        fg.append(f"[{n}:a:0]aresample={AR}:first_pts=0,atrim=end_sample={ns},apad=whole_len={ns},"
                  f"afade=t=in:d={fi},afade=t=out:st={max(0, D - fo):.4f}:d={fo}[a{n}]")
    fg.append("".join(f"[a{n}]" for n in range(len(plan))) + f"concat=n={len(plan)}:v=0:a=1[a]")
    return ["-y", *ins, "-filter_complex", ";".join(fg), "-map", "[a]",
            "-c:a", "pcm_s16le", "-ar", str(AR), "-f", "wav", out]


def clips(tl, zooms, switches=None, frame=None, punch=None, bounds=()):
    """check_plan's (Timeline, zooms) -> the picture clips: [(piece-like dict, frames, zoom, start in the final video)].
    The dict is what clip_cmd and clip_hash read: camera source "s"/"e", captions "ev"/"wt" relative to the clip,
    blur of that recording window and, when the slide comes from another piece, "ss"/"bs". switches: shots.switches'
    [(frame, view)] (None: a preset without views): a clip is also cut where the view changes, and gets "view" (a pip
    also gets `frame`, shots.frame's). punch: punch.scales' per piece: the zoom of its camera-full clips (a camera-only
    preset's, the "camera" view's) where not None. bounds: more final frames to cut at (where each chapter starts)."""
    out, cuts = [], sorted({f for f, _ in switches or []} | set(bounds))
    for p in tl.clips():
        edges = [p.f0] + [f for f in cuts if p.f0 < f < p.f0 + p.n] + [p.f0 + p.n]
        for a, b in zip(edges, edges[1:]):
            t0, D = a / tl.fps, (b - a) / tl.fps
            at = lambda src: src if a == p.f0 else round(src + (a - p.f0) / tl.fps, 6)
            ev, wt = tl.captions_in(t0, t0 + D)
            c = {"s": at(p.cam_src), "e": round(at(p.cam_src) + D, 6), "ev": ev, "wt": wt,
                 "blur": tl.blur_in(at(p.cam_src), D)}
            if p.sl != p.cam: c["ss"], c["bs"] = at(p.sl_src), tl.blur_in(at(p.sl_src), D)
            if switches:
                c["view"] = [v for f, v in switches if f <= a][-1]
                if c["view"] == "pip" and frame: c["frame"] = frame
            full = c.get("view") in (None, "camera")  # punch.scales gives None on a preset with no camera-full clip
            out.append((c, b - a, punch[p.cam] if full and punch and punch[p.cam] is not None else zooms[p.cam], t0))
    return out


def hook_ends(pics, until):
    """clips()'s list and the hook's "until" (final time; None: no hook) -> per clip, the clip time the hook ends at,
    or None when the clip starts at or after it. Final time, not pieces: a J/L-cut on the first join moves the clip
    edges, never the hook."""
    return [None if until is None or start >= until - 1e-6 else round(until - start, 6) for _, _, _, start in pics]


def clip_key(h):
    """A clip's file name in clips/ (without extension): its hash's first 16 hex digits."""
    return h[:16]


def adopt(outdir):
    """An older render's positional clips (c00.mov + c00.json, c00-clean.*: before #112) -> clips/<key>.* under the
    hash in their .json: the hash did not change, so they still count. The rest of that layout (caption and hook
    images, an interrupted clip, old .mp4/.z/.ass) is deleted."""
    clipdir = os.path.join(outdir, CLIPS)
    olds = sorted(f for f in os.listdir(outdir) if OLD_RE.match(f))
    for f in olds:
        if not f.endswith(".json") or not os.path.exists(os.path.join(outdir, f[:-5] + ".mov")): continue
        try:
            with open(os.path.join(outdir, f), encoding="utf-8") as fh: h = json.load(fh).get("hash")
        except (OSError, ValueError):
            continue
        if not isinstance(h, str) or len(h) < 16: continue
        for ext in (".mov", ".json"):
            os.replace(os.path.join(outdir, f[:-5] + ext), os.path.join(clipdir, clip_key(h) + ext))
    for f in olds:
        if os.path.exists(os.path.join(outdir, f)): os.remove(os.path.join(outdir, f))


def clean(clipdir, keep):
    """Deletes the files of clips/ whose clip is not in keep (keys of the current plan's clips) and every leftover of
    an interrupted encode (.part)."""
    for f in os.listdir(clipdir):
        m = KEY_RE.match(f)
        if not m or m.group(1) not in keep or f.endswith(".part"):
            os.remove(os.path.join(clipdir, f))


def ready(clipdir, h):
    """The clip of hash h is rendered: clips/<key>.mov and its .json with that whole hash."""
    base = os.path.join(clipdir, clip_key(h))
    if not os.path.exists(base + ".mov") or not os.path.exists(base + ".json"):
        return False
    try:
        with open(base + ".json", encoding="utf-8") as f:
            return json.load(f).get("hash") == h
    except (OSError, ValueError):
        return False


def chapter_files(n):
    """The files of chapter n's (from 1) preview, in --out."""
    return f"chapter{n:02d}.mov", f"chapter{n:02d}.json", f"list-chapter{n:02d}.txt"


def chapter_key(outdir, keys, samples):
    """What a chapter's preview holds: its clips (their keys, in order) and samples [a, b) of outdir's sound.wav."""
    h = hashlib.sha256("\n".join(keys).encode())
    with wave.open(os.path.join(outdir, "sound.wav"), "rb") as w:
        w.setpos(samples[0]); h.update(w.readframes(samples[1] - samples[0]))
    return h.hexdigest()


def stale_chapters(outdir, count, key_of):
    """Deletes each chapterNN.mov (and its .json, list) of outdir whose key is not key_of(n)'s (the plan's chapters
    1..count): a re-cut since it was joined, a chapter the plan no longer has, or one written before the key. key_of
    runs only for a chapter file found (it reads that chapter's slice of sound.wav)."""
    for f in sorted(os.listdir(outdir)):
        m = re.fullmatch(r"chapter(\d{2,})\.mov", f)
        if not m: continue
        n = int(m.group(1))
        try:
            with open(os.path.join(outdir, chapter_files(n)[1]), encoding="utf-8") as fh: key = json.load(fh).get("key")
        except (OSError, ValueError):
            key = None
        if key is None or not 1 <= n <= count or key != key_of(n):
            for g in chapter_files(n):
                if os.path.exists(os.path.join(outdir, g)): os.remove(os.path.join(outdir, g))
            print(f"{f}: removed, its cut is no longer the plan's (render --chapter {n} again to watch it alone)"
                  if 1 <= n <= count else f"{f}: removed, the video has no chapter {n} now")


def concat(outdir, keys, dest, name, audio=None):
    """<name>.txt listing clips/<key>.mov in order, joined without re-encoding -> dest. audio: None, the picture
    alone (an .mp4); "all", plus sound.wav; (a, b), plus samples a to b of sound.wav (a chapter's)."""
    with open(os.path.join(outdir, f"{name}.txt"), "w", encoding="utf-8") as f:
        f.writelines(f"file '{CLIPS}/{k}.mov'\n" for k in keys)
    tmp = dest + ".part"
    sound = [] if audio is None else ["-i", "sound.wav", "-map", "1:a", "-c:a", "pcm_s16le"]
    if isinstance(audio, tuple):
        sound += ["-af", f"atrim=start_sample={audio[0]}:end_sample={audio[1]},asetpts=PTS-STARTPTS"]
    try:
        ff.run(["-y", "-f", "concat", "-safe", "0", "-i", f"{name}.txt", *sound,
                "-map", "0:v", "-c:v", "copy", "-f", "mp4" if audio is None else "mov", tmp], cwd=outdir)
    except ff.FFmpegError as e:
        if os.path.exists(tmp): os.remove(tmp)
        raise RenderError(f"render: all {len(keys)} clips are ready, but joining them failed (run again to retry "
                          f"the join only): {e}")
    os.replace(tmp, dest)


def chapter_parts(chs, tl):
    """[(Span, f0, f1)]: each chapter's frames [f0, f1) of the final video (chapters.spans' final time, on the frame
    grid). The clips are cut at each f0, so a chapter is a run of whole clips."""
    return [(s, round(s.final[0] * tl.fps), round(s.final[1] * tl.fps)) for s in chapters_mod.spans(chs, tl)]


def sound(outdir, plan, nframes, P, video):
    """sound.wav, redone only when the pieces, fades or recording change (sound.json keeps the hash)."""
    st = os.stat(video)
    h = hashlib.sha256(json.dumps({"v": VERSION, "clock": "pts", "seg": [[c["s"], q] for c, q in zip(plan, nframes)], "cut": P["cut"],
                                   "fps": P["canvas"]["fps"], "video": [video, st.st_size, int(st.st_mtime)]},
                                  sort_keys=True).encode()).hexdigest()
    wav, meta = os.path.join(outdir, "sound.wav"), os.path.join(outdir, "sound.json")
    try:
        with open(meta, encoding="utf-8") as f:
            if os.path.exists(wav) and json.load(f).get("hash") == h: return
    except (OSError, ValueError):
        pass
    try:
        ff.run(sound_cmd(plan, nframes, P, video, wav + ".part"))
    except ff.FFmpegError as e:
        raise RenderError(f"render: the sound track: {e}")
    os.replace(wav + ".part", wav)
    with open(meta, "w", encoding="utf-8") as f: json.dump({"hash": h}, f)


def render_plan(plan, P, video, out, *, scale=1.0, crf="20", budget=math.inf, camera_filter=None, panel=None,
                lang=None, clean_video=None, hook=None, brand=None, level=levels.DEFAULT, shots=None, burn=None,
                punch=None, cues=(), chapters=None, chapter=None, jobs=1):
    """Renders plan (plan.json's list) with preset P into out: clips, sound.wav and, once every clip is ready,
    final.mov. Resumes: a clip whose hash didn't change is not redone. budget: seconds after which no new clip
    starts. camera_filter: a key of P["camera_filter"] (default: its "mode"). panel: illustration video in place of
    the slide. lang: spoken language code, for the caption line breaks (None: punctuation and balance only).
    clean_video: path of the uncaptioned picture (videos/<name>/clean.mp4), written once every clean clip is ready and
    deleted until then; None: not made. hook: edit.json's "hook" (src/vtk/hook.py; None: no overlay), drawn with
    brand (brand.load()'s slots; None: the default brand) on the captioned clips before its "until". level: the
    edit level (src/vtk/levels.py): below it the captions, the punch-in, the plan's zooms, the hook, the panel and
    clean_video are left out, each with its line in RenderResult.skipped (also printed). shots: edit.json's "shots"
    (src/vtk/shots.py; None: views.default throughout), on a preset with views; the pip's frame color is a brand slot
    too, and out/views.json is written with final.mov. chapters: a long video's (chapters.parse; None or []: none),
    used only when they keep their craft rules (chapters.refusal None), as cuts.py does: the clips are cut where each
    starts, and RenderResult.chapters says what each one rendered. chapter: N (from 1) renders only chapter N's clips,
    into out/chapterNN.mov with its slice of sound.wav (no final.mov, views.json, punch.json or clean_video). jobs:
    clips encoded at once. burn: draw the captions (captions.burned; None: by P's kind); False draws none. A captioned
    clip with no captions drawn and no hook is the clean picture: its clean clip has the same hash, so the same file
    (one encode). punch: edit.json's "punch" (src/vtk/punch.py; None: on), with cues (sfx.json's: a whoosh
    takes its join) from level 2; its lines in RenderResult.punch. Raises RenderError."""
    skipped = []
    def skip(step, used):  # used: the plan or the call asks for the step; True when the level leaves it out
        line = used and levels.skipped(step, level)
        if line: skipped.append(line); print(line)
        return bool(line)
    show_captions = not skip("captions", any(c.get("ev") for c in plan))
    if skip("zoom", any(float(c.get("z", 1)) > 1.001 for c in plan)): plan = [dict(c, z=1) for c in plan]
    zoomed = punch_mod.zoomed(plan)  # the author's zooms that draw: they win over a punch-in
    if skip("hook", hook is not None): hook = None
    if skip("illustration", bool(panel)): panel = None
    if skip("cover", bool(clean_video)):  # no covers at this level: an older clean.mp4 would not match this render
        if os.path.exists(clean_video): os.remove(clean_video)
        clean_video = None
    # ffmpeg runs with cwd=out (the caption list points to the PNGs there): relative paths used to break
    out, video = os.path.abspath(out), os.path.abspath(video)
    clean_path = clean_video and os.path.abspath(clean_video)
    if panel:
        panel = os.path.abspath(panel)
        if not os.path.exists(panel): raise RenderError(f"render: --panel {panel} does not exist")
    slide = preset.has_slide(P)
    if panel and not slide:
        raise RenderError("render: --panel goes in place of the slide panel, and this preset has none (camera only, "
                          "\"layout\": {\"slide\": null}). An illustration needs the screen + camera layout: "
                          "base presets/tiktok-vertical.json (or youtube-horizontal.json) with camera_crop around "
                          "the face.")
    fps = P["canvas"]["fps"]
    lp = lng.load(lang) if lang else None  # the caption line breaks' language
    tl, zooms = check_plan(plan, fps)
    refused = chapters and chapters_mod.refusal(chapters, tl)
    parts = chapter_parts(chapters, tl) if chapters and not refused else []
    if chapter is not None:
        if not parts:
            raise RenderError(f"render: --chapter {chapter}, but the video has no chapters to render one by one"
                              + (f" (they break YouTube's rules: {refused}; fix them in edit.json)" if refused else
                                 " (edit.json \"chapters\", a long video only)"))
        if not 1 <= chapter <= len(parts):
            raise RenderError(f"render: --chapter {chapter}: the video has chapters 1 to {len(parts)}")
    try:
        hook = hook_mod.check(hook, tl.frames[0] / fps)
    except hook_mod.HookError as e:
        raise RenderError(f"render: {e}")
    try:
        views = shots_mod.views(P)
    except shots_mod.ShotsError as e:
        raise RenderError(f"render: {e}")
    if (hook or views) and brand is None: brand = brand_mod.load(None)
    for n, c in enumerate(plan):
        if not slide and c.get("j") and len(c["j"]) > 1 and c["j"][1] == "slide":
            raise RenderError(f"render: piece {n} has a slide-only J/L-cut (\"j\": [.., \"slide\"]), and this preset "
                              "has no slide panel (camera only): only the camera can wait. Run cuts.py --force "
                              "(it writes \"camera\").")
    try:
        p = ff.probe(video); size = (p.w, p.h)
        colors = (p.color, ff.probe(panel).color if panel else ff.Color())
    except ff.FFmpegError as e:
        raise RenderError(f"render: {e}")
    if preset.kind(P) == "long" and round(p.fps) != fps:
        raise RenderError(f"render: the recording runs at {p.fps:g} fps and the preset's canvas at {fps:g}: a long "
                          f"video keeps the recording's rate. Set \"canvas\": {{\"fps\": {round(p.fps)}}} in the "
                          "video's preset.json (layout.py --format horizontal writes it).")
    try:  # the views of each stretch (a preset without views: None, one layout throughout)
        items = shots_mod.check(shots, p.duration, views, P)
        switches, lines = shots_mod.switches(tl, items, views["default"]) if views else (None, [])
        used = {v for _, v in switches} if views else None
        frame = shots_mod.frame(views, brand) if views and "pip" in used else None
    except shots_mod.ShotsError as e:
        raise RenderError(f"render: {e}")
    wants = len(plan) > 1 and punch is not False and (punch_mod.camera_full(P, used or (None,)) or bool(punch))
    try:  # each piece's punch-in (src/vtk/punch.py), unless the level leaves it out
        pz, punch_lines, punched = ((None, [], []) if skip("punch", wants)
                                    else punch_mod.scales(tl, P, switches, punch, zoomed, cues))
    except punch_mod.PunchError as e:
        raise RenderError(f"render: {e}")
    errs = check_source(P["source"], size, plan, hdr=color_mod.hdr(video, p.color), **camera_shape(P, used))
    if errs:
        raise RenderError("render: this recording can't be rendered as it is:\n  " + "\n  ".join(errs))
    try:
        captions.check_font(P["subtitles"])
    except SystemExit as e:
        raise RenderError(str(e.code))
    cf_mode = camera_filter or P["camera_filter"]["mode"]
    if cf_mode not in P["camera_filter"]:
        raise RenderError(f"render: --camera-filter {cf_mode} does not exist in the preset (camera_filter).")
    os.makedirs(out, exist_ok=True)
    try:
        cf = look.chain(P["camera_filter"][cf_mode], out, f"camera_filter {cf_mode}")
    except look.LookError as e:
        raise RenderError(f"render: {e}")
    cam_extra = ("," + cf) if cf else ""
    draw = show_captions and (captions.burned(P, {}) if burn is None else burn)  # the captions on the picture
    pics = clips(tl, zooms, switches, frame, pz, [f0 for _, f0, _ in parts[1:]])
    ends = hook_ends(pics, hook and hook["until"])
    tags = ("", "-clean") if clean_path and chapter is None else ("",)
    hks = [None if e is None else {"spec": hook, "end": e} for e in ends]
    shown = [c if draw else dict(c, ev=[], wt=[]) for c, *_ in pics]  # the captions each captioned clip draws
    bare = [not draw and hk is None for hk in hks]  # the captioned clip draws nothing: the clean picture, same hash
    subs = [captions.for_view(P, c.get("view")) if draw else P["subtitles"] for c, *_ in pics]  # its view's area
    hashes = {tag: [clip_hash(c if tag else shown[n], z, dict(P, subtitles=subs[n]), cam_extra, scale, crf, video,
                              (panel, start) if panel else None, lang, captions=not tag and not bare[n],
                              hook=hks[n], brand=brand)
                    for n, (c, nq, z, start) in enumerate(pics)] for tag in tags}
    firsts = [round(start * fps) for *_, start in pics]  # each clip's first frame in the final video
    part_of = lambda n: max(k for k, (_, f0, _) in enumerate(parts) if f0 <= firsts[n])
    todo = [n for n in range(len(pics)) if chapter is None or part_of(n) == chapter - 1]
    clipdir = os.path.join(out, CLIPS)
    os.makedirs(clipdir, exist_ok=True)
    adopt(out)
    if chapter is None:  # a chapter render knows only its own clips' hashes: the whole render cleans
        clean(clipdir, {clip_key(h) for hs in hashes.values() for h in hs})
    sound(out, plan, tl.frames, P, video)
    samples = lambda k: (round(parts[k][1] * AR / fps), round(parts[k][2] * AR / fps))  # chapter k's (from 0)
    keys_of = lambda k: [clip_key(hashes[""][n]) for n in range(len(pics)) if part_of(n) == k]
    if chapter is None:  # the chapter files of an older cut: gone, so none shows what the plan no longer has
        stale_chapters(out, len(parts), lambda n: chapter_key(out, keys_of(n - 1), samples(n - 1)))
    res = RenderResult(out, None, len(pics), camera_filter=cf_mode,
                       jcuts=sum(1 for c in plan if transitions.lead(c) > 0),
                       lcuts=sum(1 for c in plan if transitions.lead(c) < 0), skipped=skipped, shots=lines,
                       files=[os.path.join(clipdir, clip_key(h) + ".mov") for h in hashes[""]], punch=punch_lines)

    views_path, punch_path = os.path.join(out, workspace.VIEWS), os.path.join(out, workspace.PUNCH)
    if chapter is None:  # a chapter render leaves the whole render's files as they are
        if clean_path and os.path.exists(clean_path): os.remove(clean_path)  # rewritten below once it matches this plan
        for path in (views_path, punch_path, os.path.join(out, "final.mov")):
            if os.path.exists(path): os.remove(path)  # the same: written with final.mov (an older final.mov would
            # outlive its punch.json if this run stops early, and postaudio would then miss its punched joins)
    else:  # an older chapterNN.mov would sit next to a newer sound.wav: written again once its clips are ready
        for f in chapter_files(chapter):
            if os.path.exists(os.path.join(out, f)): os.remove(os.path.join(out, f))
    punch_record = {"lines": punch_lines + [x for x in skipped if x.startswith("punch-in")],
                    "joins": [{"n": k, "t": round(tl.joins()[k].sound, 6)} for k in punched]}

    even = lambda x: int(round(x * scale / 2)) * 2
    jobs_of = {}  # hash -> [(clip, tag)]: two clips with the same hash are one encode
    for n in todo:
        for tag in tags:
            if not ready(clipdir, hashes[tag][n]): jobs_of.setdefault(hashes[tag][n], []).append((n, tag))
    t0, stop, late = time.time(), threading.Event(), []

    def encode(h, n, tag):
        """Renders clip n (tag "-clean": its clean clip) as clips/<key>.mov. False: not started (budget or a failure
        elsewhere). A failure stops the clips not yet started."""
        if stop.is_set(): return False
        if time.time() - t0 > budget: late.append(n); return False
        try:
            c, nq, z, start = pics[n]
            base = os.path.join(clipdir, clip_key(h))
            caption = None if tag or bare[n] else captions.overlay(
                shown[n], clipdir, clip_key(h) + "-cap", subs[n], even(P["canvas"]["w"]), scale, lp)
            drawn = None
            if ends[n] is not None and not tag:
                try:
                    png, y = hook_mod.write(hook, P, brand, even(P["canvas"]["w"]), scale, base + "-hook.png")
                except hook_mod.HookError as e:
                    raise RenderError(f"render: {e}")
                drawn = (png, y, ends[n])
            try:
                ff.run(clip_cmd(c, nq, z, P, size, cam_extra, scale, crf, video, caption, base + ".mov.part",
                                (panel, start) if panel else None, drawn, colors), cwd=out)
            except ff.FFmpegError as e:
                if os.path.exists(base + ".mov.part"): os.remove(base + ".mov.part")
                raise RenderError(f"render: clip {n}{' (clean)' if tag else ''}: {e}")
        except BaseException:
            stop.set(); raise
        os.replace(base + ".mov.part", base + ".mov")
        with open(base + ".json", "w", encoding="utf-8") as f:
            json.dump({"hash": h, "frames": nq, "z": z}, f)
        print("ok", n, "%.1fs" % (time.time() - t0) + (f" zoom {z:g}x" if z > 1 else "") + (" clean" if tag else ""),
              flush=True)
        return True

    pool, failed = ThreadPoolExecutor(max_workers=max(1, jobs)), None
    futures = {pool.submit(encode, h, *who[0]): who for h, who in jobs_of.items()}
    try:
        for fut in as_completed(futures):
            if fut.cancelled(): continue
            try:
                if fut.result(): res.rendered += [n for n, tag in futures[fut] if not tag]
            except Exception as e:  # the first failure: the clips not yet started never start
                stop.set(); failed = failed or e
                for f in futures: f.cancel()
    except BaseException:  # Ctrl-C: the same, then wait for the encodes running
        stop.set()
        for f in futures: f.cancel()
        raise
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
    if failed: raise failed
    if late: print("time budget reached")
    res.rendered.sort()
    done = {tag: sum(ready(clipdir, hashes[tag][n]) for n in todo) for tag in tags}
    res.ready = done[""]
    for k, (sp, f0, f1) in enumerate(parts):
        mine = [n for n in range(len(pics)) if part_of(n) == k]
        if chapter is None or k == chapter - 1:
            res.chapters.append(f"chapter {k + 1} \"{sp.title}\" ({sp.final[0]:.1f}-{sp.final[1]:.1f} s): "
                                f"{sum(n in res.rendered for n in mine)} of {len(mine)} clips rendered")
            print(res.chapters[-1])
    if chapter is not None:
        if done[""] == len(todo):
            mov, meta, _ = chapter_files(chapter)
            res.chapter = os.path.join(out, mov)
            concat(out, keys_of(chapter - 1), res.chapter, f"list-chapter{chapter:02d}", samples(chapter - 1))
            with open(os.path.join(out, meta), "w", encoding="utf-8") as f:
                json.dump({"key": chapter_key(out, keys_of(chapter - 1), samples(chapter - 1))}, f)
        return res
    if done[""] == len(pics):
        concat(out, [clip_key(h) for h in hashes[""]], os.path.join(out, "final.mov"), "list", "all")
        res.final = os.path.join(out, "final.mov")
        if switches:
            ends = [f for f, _ in switches[1:]] + [sum(tl.frames)]
            with open(views_path, "w", encoding="utf-8") as f:
                json.dump([{"from": round(a / fps, 6), "to": round(b / fps, 6), "view": v}
                           for (a, v), b in zip(switches, ends)], f, indent=1)
        if punch_record["lines"]:
            with open(punch_path, "w", encoding="utf-8") as f: json.dump(punch_record, f, ensure_ascii=False, indent=1)
    if clean_path and done["-clean"] == len(pics):
        concat(out, [clip_key(h) for h in hashes["-clean"]], clean_path, "list-clean")
        res.clean = clean_path
    return res


def caption_lang(v):
    """Spoken language of --name's video, as cuts.py resolves it (lang.resolve), for the caption line breaks. None
    without --name, or when it can't be told or isn't supported (cuts.py exits there; a render only loses the
    language's line-break words): the lines then break by punctuation and balance only."""
    if v is None: return None
    t = v.transcript() if os.path.exists(v.path(workspace.TRANSCRIPT)) else {}
    try: return lng.resolve(v.edit(), t)[0]
    except ValueError: return None


def check_panel(P, panel, factor, resolution):
    """SystemExit when the illustration video is smaller than layout.slide scaled by factor (edit.json "resolution"):
    render_plan would upscale it, which adds pixels, not detail (craft rule, as preset.output_scale for the
    recording). illustration.py draws the panel at layout.slide's 1080p size."""
    sl = P["layout"]["slide"]
    need = (round(sl["w"] * factor), round(sl["h"] * factor))
    try: p = ff.probe(panel)
    except ff.FFmpegError as e: raise SystemExit(f"render: {e}")
    if p.w < need[0] or p.h < need[1]:
        raise SystemExit(f"render: \"resolution\": \"{resolution}\" draws the slide panel at {need[0]}x{need[1]}, and the "
                         f"--panel illustration {panel} is {p.w}x{p.h}: it would be upscaled, which adds pixels, not "
                         f"detail. Render 4K without --panel, or leave \"resolution\" out to keep the illustration "
                         f"(1080p)")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", help="video folder videos/<name>/: fills --preset, --plan and --out")
    ap.add_argument("--preset", help=workspace.PRESET_HELP)
    ap.add_argument("--video", required=True)
    ap.add_argument("--plan", help="default: videos/<name>/plan.json")
    ap.add_argument("--out", help="default: videos/<name>/render (render_prev with --preview)")
    ap.add_argument("--preview", action="store_true", help="light preview: --out .../render_prev --scale 0.5 --crf 30")
    ap.add_argument("--scale", type=float); ap.add_argument("--crf")
    ap.add_argument("--budget", type=float, default=math.inf)
    ap.add_argument("--camera-filter", default=None, help="a key of the preset's camera_filter: off|natural|warm|cool|... (default: its mode)")
    ap.add_argument("--panel", help="illustration video (skill illustrations), in final video time, in place of the slide")
    ap.add_argument("--chapter", type=int, help="with --name and --preview, a long video: only chapter N (from 1), into <out>/chapterNN.mov")
    ap.add_argument("--jobs", type=int, default=JOBS, help=f"clips encoded at once (default {JOBS})")
    a = ap.parse_args(argv)
    look = PREVIEW_RENDER if a.preview else FINAL_RENDER
    v = workspace.fill(ap, a, {"preset": workspace.Video.preset_path, "plan": workspace.PLAN, "out": look["out"]})
    scale_given = a.scale is not None
    for k in ("scale", "crf"):
        if getattr(a, k) is None: setattr(a, k, look[k])
    colors = palette.of_video(v, a.preset)  # edit.json's "palette" over the preset and the author's brand
    P = colors.preset
    plan = workspace.load_plan(a.plan, v)
    if a.chapter is not None and v is None: ap.error("--chapter needs --name (the chapters are edit.json's)")
    if a.chapter is not None and not a.preview:
        ap.error("--chapter goes with --preview: a chapter is watched at 540p before the next is reviewed, and the "
                 "final render is the whole video")
    final = (v and not a.preview and a.chapter is None
             and os.path.realpath(a.out) == os.path.realpath(v.path(workspace.RENDER)))
    resolution = v.edit().get("resolution") if final and not scale_given else None
    factor = 1.0
    if resolution is not None:  # edit.json's (preset.output_scale): the final render only, the previews stay light
        try: p = ff.probe(a.video); factor = preset.output_scale(P, resolution, (p.w, p.h))
        except (ValueError, ff.FFmpegError) as e: raise SystemExit(f"render: {e}")
        a.scale *= factor
    clean = v.path(workspace.CLEAN) if v else None
    if v and not final and os.path.exists(clean):  # this render won't write it: it may no longer match the plan
        os.remove(clean); print("removed", clean, "(the final render writes it again)")
    hook = v.edit().get("hook") if v else None  # edit.json's (src/vtk/hook.py); without --name, none
    level = levels.of_video(v)
    if factor > 1 and a.panel and levels.runs("illustration", level):
        check_panel(P, a.panel, factor, resolution)
    if (v and a.panel and levels.runs("illustration", level)
            and os.path.realpath(a.panel) == os.path.realpath(v.path("illustration.mp4"))):
        stale = palette.stale_illustration(v, colors)
        if stale: raise SystemExit(f"render: --panel {a.panel}: {stale}")
    shots = v.edit().get("shots") if v else None  # edit.json's (src/vtk/shots.py); without --name, none
    punch = v.edit().get("punch") if v else None  # edit.json's (src/vtk/punch.py); without --name, on
    sfx = v.path(workspace.SFX) if v and levels.runs("sfx", level) else None  # its whooshes take their joins
    cues = workspace.load(sfx) if sfx and os.path.exists(sfx) else ()
    branded = hook is not None or P.get("views") is not None  # the hook and the pip's frame draw with the brand
    try:  # a long video's (src/vtk/chapters.py); a short never reads them
        chs = chapters_mod.parse(v.edit().get("chapters")) if v and preset.kind(P) == "long" else []
    except chapters_mod.ChapterError as e:
        raise SystemExit(f"render: {e}")
    try:
        burn = captions.burned(P, v.edit() if v else {})
    except ValueError as e:
        raise SystemExit(f"render: {e}")
    if final and preset.kind(P) == "long" and levels.runs("captions", level):
        try: print("subtitles:", srt.write(v, plan, P))
        except srt.SrtError as e: print(f"{e}\nrender: going on without it (publish.py refuses the video until it is fixed)")
    try:
        r = render_plan(plan, P, a.video, a.out, scale=a.scale, crf=a.crf, budget=a.budget,
                        camera_filter=a.camera_filter, panel=a.panel, lang=caption_lang(v),
                        clean_video=clean if final else None, hook=hook, shots=shots, punch=punch, cues=cues,
                        brand=colors.brand if branded else None, level=level, burn=burn,
                        chapters=chs, chapter=a.chapter, jobs=a.jobs)
    except RenderError as e:
        raise SystemExit(str(e))
    for line in r.shots + r.punch: print(line)
    if a.chapter is not None:  # render_plan printed its clips
        print(f"chapter {a.chapter}:", r.chapter or "run again to finish; it only comes out with all its clips")
        return r
    print(r.ready, "/", r.clips, "clips ready;", f"camera_filter={r.camera_filter}"
          + (f"; {r.jcuts} J-cuts" if r.jcuts else "") + (f"; {r.lcuts} L-cuts" if r.lcuts else ""))
    if r.final:
        print("final:", r.final)
        if r.clean: print("clean (no captions, for the covers):", r.clean)
    else:
        print("run again to finish; final.mov only comes out with all clips")
    return r


if __name__ == "__main__":
    main()
