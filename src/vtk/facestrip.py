#!/usr/bin/env python3
"""The face strip: where the author's face is in the final video, for the covers (thumb.py) and the neutral-face
search (face.py). Both read it from here, so they always look at the same pixels.

  source(v)                    the video to read: videos/<name>/clean.mp4 when present, else final.mp4
  strip(P, VP, captions)       {x, y, w, h, canvas: [W, H]} in canvas pixels, from the video's layout
  for_cli(P, layout, v, video) the same for a CLI, for that video: --layout, else videos/<name>/preset.json, else
                               the base preset; prints it
  crop_vf(R)                   the ffmpeg filter that cuts it out of a frame of any size

P is the thumbnail preset (presets/thumbnail.json), VP the video's preset (videos/<name>/preset.json).
Craft rule: the strip never holds the burned captions (a caption across the chin is no cover). The source is
clean.mp4, render.py's picture without them (frame for frame with final.mp4: face.json and covers.json times hold for
both), and the strip is then the whole camera box. On final.mp4 (a video rendered before clean.mp4 existed), when the
captions sit on the camera (a full-width split with the captions on it, a camera-only video), the strip keeps the
larger side of the camera box; face.py marks the faces that side cuts (EDGE).
"""
import os

from vtk import captions as caption_strip, preset
from vtk import video as workspace


def source(v):
    """The video face.py and thumb.py read for a --name folder: clean.mp4 (no captions) when render.py wrote it, else
    final.mp4."""
    clean = v.path(workspace.CLEAN)
    return clean if os.path.exists(clean) else v.path(workspace.FINAL)


def strip(P, VP=None, captions=True):
    """The face strip. An explicit "face_region" in P wins (a per-video override); otherwise the camera box of VP's
    layout (layout.camera: the canvas width, y to y + h), minus the caption strip when it overlaps (subtitles:
    margin_v, rounded as render.py places it, and captions.strip_height). captions False: the video has none
    (clean.mp4), the whole camera box. VP None: the base preset."""
    VP = VP or preset.load(workspace.BASE_PRESET)
    cv = VP["canvas"]; canvas = [cv["w"], cv["h"]]
    if P.get("face_region"):
        return {**{k: P["face_region"][k] for k in "xywh"}, "canvas": canvas}
    cam = VP["layout"]["camera"]; y0, y1 = cam["y"], cam["y"] + cam["h"]
    sub = VP.get("subtitles") if captions else None
    if sub:
        c1 = cv["h"] - int(round(sub["margin_v"] / 2)) * 2; c0 = c1 - caption_strip.strip_height(sub)
        if c0 < y1 and c1 > y0:  # the captions sit on the camera: keep the larger side
            y0, y1 = (y0, c0) if c0 - y0 >= y1 - c1 else (c1, y1)
    return {"x": 0, "y": y0, "w": cv["w"], "h": y1 - y0, "canvas": canvas}


def for_cli(P, layout=None, v=None, video=None):
    """strip() for a CLI reading video: the layout from --layout, else the --name folder's preset.json
    (Video.preset_path: the base preset when it has none), else the base preset. A video named clean.mp4 has no
    captions (render.py): the whole camera box. Prints the strip and where it came from."""
    path = layout or (v.preset_path() if v else workspace.BASE_PRESET)
    clean = bool(video) and os.path.basename(video) == workspace.CLEAN
    R = strip(P, preset.load(path), captions=not clean)
    src = "face_region of the thumbnail preset" if P.get("face_region") else "layout.camera of %s%s" % (
        os.path.relpath(path), ", whole: %s has no captions" % workspace.CLEAN if clean else "")
    print("face strip: x %d y %d w %d h %d (%s)" % (R["x"], R["y"], R["w"], R["h"], src))
    return R


def crop_vf(strip, lanczos=True):
    """ffmpeg filter: the strip out of a frame scaled to the canvas (a smaller preview, --scale 0.5, is upscaled
    first: the strip is in canvas pixels). The frame must be the final video's shape (9:16): a landscape recording
    would be stretched. lanczos: the sharper scaler, for the covers; face.py's analysis takes ffmpeg's default."""
    W, H = strip.get("canvas", (1080, 1920))
    return "scale=%d:%d%s,crop=%d:%d:%d:%d" % (W, H, ":flags=lanczos" if lanczos else "",
                                               strip["w"], strip["h"], strip["x"], strip["y"])
