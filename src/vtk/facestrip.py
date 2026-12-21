#!/usr/bin/env python3
"""The face strip: where the author's face is in the final video, for the covers (thumb.py) and the neutral-face
search (face.py). Both read it from here, so they always look at the same pixels.

  source(v)                           the video to read: videos/<name>/clean.mp4 when present, else final.mp4
  strip(P, VP, captions, region)      {x, y, w, h, canvas: [W, H]} in canvas pixels, from the video's layout
  for_cli(P, layout, v, video, thumb) the same for a CLI, for that video; prints it and where it came from
  stretches(R, layout, v, video)      with views (render/views.json): the strip of each stretch, None on "screen"
  crop_vf(R)                          the ffmpeg filter that cuts it out of a frame of any size

P is the thumbnail preset (presets/thumbnail.json), VP the video's preset (videos/<name>/preset.json).
Precedence, the most specific first: "face_region" in the video's thumb.json (videos/<name>/thumb.json, the file of
its other cover decisions), else "face_region" in the thumbnail preset (a per-video copy, --preset), else the camera
box of the layout (--layout, else videos/<name>/preset.json, else the base preset). A region replaces the layout: it
is used as-is on clean.mp4; on final.mp4 (captions burned in) one that overlaps the caption strip is refused (the
craft rule above). A region is {x, y, w, h}, whole pixels on the canvas; one that leaves it, or has another key, is
refused (the crop would fail or read black; a typo would be lost).
Craft rule: the strip never holds the burned captions (a caption across the chin is no cover). The source is
clean.mp4, render.py's picture without them (frame for frame with final.mp4: face.json and covers.json times hold for
both), and the strip is then the whole camera box. On final.mp4 (a video rendered before clean.mp4 existed), when the
captions sit on the camera (a full-width split with the captions on it, a camera-only video), the strip keeps the
larger side of the camera box; face.py marks the faces that side cuts (EDGE).
A horizontal screen + camera video draws the camera per stretch (src/vtk/shots.py): render.py writes each stretch's
view into render/views.json, frame for frame with final.mp4 and clean.mp4. There the strip above is the "pip"
view's; on "camera" it is the whole canvas (above the burned captions on final.mp4), and "screen" has no camera
(by_view, stretches).
"""
import os

from vtk import captions as caption_strip, preset
from vtk import video as workspace


def source(v):
    """The video face.py and thumb.py read for a --name folder: clean.mp4 (no captions) when render.py wrote it, else
    final.mp4."""
    clean = v.path(workspace.CLEAN)
    return clean if os.path.exists(clean) else v.path(workspace.FINAL)


def check_region(R, canvas, where):
    """R as {x, y, w, h} inside the canvas [W, H], or SystemExit naming where it came from."""
    W, H = canvas
    ok = isinstance(R, dict) and set(R) == set("xywh") and all(isinstance(R.get(k), int) and not isinstance(R.get(k), bool) for k in "xywh")
    if not (ok and R["x"] >= 0 and R["y"] >= 0 and R["w"] > 0 and R["h"] > 0
            and R["x"] + R["w"] <= W and R["y"] + R["h"] <= H):
        raise SystemExit("face_region of %s must be {\"x\", \"y\", \"w\", \"h\"} in whole pixels inside the %dx%d "
                         "canvas (x + w <= %d, y + h <= %d; got %r): fix it, or remove it to use the layout's camera box"
                         % (where, W, H, W, H, R))
    return {k: R[k] for k in "xywh"}


def caption_band(sub, H):
    """(top, bottom) y of the burned caption strip on a canvas H tall: margin_v rounded as render.py places it."""
    c1 = H - int(round(sub["margin_v"] / 2)) * 2
    return c1 - caption_strip.strip_height(sub), c1


def off_captions(y0, y1, band):
    """(y0, y1), or its larger side when the caption band (c0, c1) sits on it (None: no captions)."""
    if band and band[0] < y1 and band[1] > y0:
        c0, c1 = band
        return (y0, c0) if c0 - y0 >= y1 - c1 else (c1, y1)
    return y0, y1


def strip(P, VP=None, captions=True, region=None, where="thumb.json"):
    """The face strip. region (the video's thumb.json "face_region", from `where`) wins, then P's "face_region";
    either is checked against the canvas, refused on the burned captions (captions True), and used as-is. Otherwise
    the camera box of VP's layout (preset.camera_box: x, y, w, h, as render.py draws it; x and w default to the canvas
    width), minus the caption strip when it overlaps (subtitles: margin_v, rounded as render.py
    places it, and captions.strip_height). captions False: the video has none (clean.mp4), the whole camera box.
    VP None: the base preset."""
    VP = VP or preset.load(workspace.BASE_PRESET)
    cv = VP["canvas"]; canvas = [cv["w"], cv["h"]]
    sub = VP.get("subtitles") if captions else None
    c0, c1 = caption_band(sub, cv["h"]) if sub else (0, 0)
    if region is None and P.get("face_region"):
        region, where = P["face_region"], "the thumbnail preset"
    if region is not None:
        R = check_region(region, canvas, where)
        if c0 < R["y"] + R["h"] and c1 > R["y"]:
            raise SystemExit("face_region of %s (y %d to %d) overlaps the captions burned into this video (y %d to %d), "
                             "and a caption across the chin is no cover: run the final render.py --name again (it "
                             "writes clean.mp4, without them) or move the region off them"
                             % (where, R["y"], R["y"] + R["h"], c0, c1))
        return {**R, "canvas": canvas}
    x, y, w, h = preset.camera_box(VP)
    y0, y1 = off_captions(y, y + h, (c0, c1) if sub else None)
    return {"x": x, "y": y0, "w": w, "h": y1 - y0, "canvas": canvas}


def slide(VP=None, captions=True):
    """The slide panel of VP's layout (layout.slide), for a cover layout with a screen box: {x, y, w, h, canvas}, or
    None when the layout has none (camera only). Like the face strip, it keeps the larger side of the panel when the
    burned captions sit on it (captions False: clean.mp4, the whole panel)."""
    VP = VP or preset.load(workspace.BASE_PRESET)
    S, cv = VP["layout"].get("slide"), VP["canvas"]
    if not S: return None
    sub = VP.get("subtitles") if captions else None
    y0, y1 = off_captions(S["y"], S["y"] + S["h"], caption_band(sub, cv["h"]) if sub else None)
    return {"x": S["x"], "y": y0, "w": S["w"], "h": y1 - y0, "canvas": [cv["w"], cv["h"]]}


def for_cli(P, layout=None, v=None, video=None, thumb=None):
    """strip() for a CLI reading video: the "face_region" of thumb (the video's thumb.json, when the file exists and
    has it), else P's, else the layout from --layout, else the --name folder's preset.json (Video.preset_path: the
    base preset when it has none), else the base preset. A video named clean.mp4 has no captions (render.py): the
    whole camera box. Prints the strip and where it came from, also kept as its "source" (face.py's warning names it)."""
    path = layout or (v.preset_path() if v else workspace.BASE_PRESET)
    clean = bool(video) and os.path.basename(video) == workspace.CLEAN
    spec = workspace.load(thumb) if thumb and os.path.exists(thumb) else {}
    region = spec.get("face_region") if isinstance(spec, dict) else None
    R = strip(P, preset.load(path), captions=not clean, region=region, where=thumb and os.path.relpath(thumb))
    if region is not None: src = "face_region of %s" % os.path.relpath(thumb)
    elif P.get("face_region"): src = "face_region of the thumbnail preset"
    else: src = "layout.camera of %s%s" % (os.path.relpath(path), ", whole: %s has no captions" % workspace.CLEAN if clean else "")
    print("face strip: x %d y %d w %d h %d (%s)" % (R["x"], R["y"], R["w"], R["h"], src))
    return dict(R, source=src)


def views(v, video):
    """render.py's view timeline for video, [(from, to, view)] in final seconds, or None: only for v's clean.mp4 or
    final.mp4 (frame for frame with render/final.mov), when render/views.json exists (a preset with views)."""
    if v is None or not video: return None
    if os.path.realpath(video) not in {os.path.realpath(v.path(workspace.CLEAN)), os.path.realpath(v.path(workspace.FINAL))}:
        return None
    p = v.path(workspace.RENDER, workspace.VIEWS)
    if not os.path.exists(p): return None
    return [(s["from"], s["to"], s["view"]) for s in workspace.load(p)]


def by_view(R, VP, captions=True):
    """The strip of each view: "pip" R (strip()'s, the camera box), "camera" the whole canvas (above the burned
    captions when they are on it: captions True), "screen" None (no camera)."""
    W, H = R["canvas"]
    sub = VP.get("subtitles") if captions else None
    y0, y1 = off_captions(0, H, caption_band(sub, H) if sub else None)
    return {"pip": R, "camera": {"x": 0, "y": y0, "w": W, "h": y1 - y0, "canvas": [W, H]}, "screen": None}


def stretches(R, layout=None, v=None, video=None):
    """for_cli's strip R per stretch of video's views (views()): [(from, to, view, strip or None)], or None for a
    video without them (one strip throughout). layout and the captions as for_cli reads them."""
    tl = views(v, video)
    if tl is None: return None
    boxes = by_view(R, preset.load(layout or v.preset_path()), captions=os.path.basename(video) != workspace.CLEAN)
    print("views: %d stretches (%s): the camera's strip per view, the whole canvas on \"camera\", none on \"screen\""
          % (len(tl), os.path.relpath(v.path(workspace.RENDER, workspace.VIEWS))))
    return [(a, b, view, boxes[view]) for a, b, view in tl]


def crop_vf(strip, lanczos=True):
    """ffmpeg filter: the strip out of a frame scaled to the canvas (a smaller preview, --scale 0.5, is upscaled
    first: the strip is in canvas pixels). The frame must be the final video's shape (strip["canvas"], which strip()
    always sets): a frame of another shape would be stretched. lanczos: the sharper scaler, for the covers; face.py's
    analysis takes ffmpeg's default."""
    W, H = strip["canvas"]
    return "scale=%d:%d%s,crop=%d:%d:%d:%d" % (W, H, ":flags=lanczos" if lanczos else "",
                                               strip["w"], strip["h"], strip["x"], strip["y"])
