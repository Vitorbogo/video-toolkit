#!/usr/bin/env python3
"""Finds the frames with the most neutral face in the final video, for the cover (local and free: MediaPipe, no network).

Reads videos/<name>/clean.mp4 (the final render without captions, render.py) when present, else final.mp4. Looks at
the face strip ("face_region" of the thumb.json in the output folder when it has one, else the camera box of the
video's layout; on final.mp4 above the captions when they sit on it: src/vtk/facestrip.py; --layout, default
videos/<name>/preset.json) a few frames per second and scores each one:
0 is ideal. Penalises closed eyes (blink), open mouth (mid-word), wide smile, frowning or raised brow, turned head
and blurry image, each expression measured against your own resting face in that video (its lowest level,
10th percentile). A frame's score is the worst of it and its neighbours, to prefer an expression that held (not
an instant between two grimaces). Weights in the preset ("neutral").
A face whose landmarks reach the edge of the strip is cut by it (a layout the strip does not match, the author
leaning out). Craft rule, a cut face is no cover: those frames rank after every uncut one as candidates (pick), and
face.json counts them ("edge_frames", "edge_sides"), each candidate says which sides ("edge") and the sheet marks it
EDGE. The run prints a WARNING only when a candidate is cut or more than EDGE_SHARE of the face frames are (edge_line);
fewer, a one-line note.

--expression reaction looks for a reaction face instead (a thumb.json "reaction" layout asks for it): the same
score, but an open mouth and raised brows count as good (1 - their level), weights in the preset's "reaction" block
(the rest from "neutral"); it writes face_reaction.json and face_reaction_candidates.jpg, beside the neutral files.

A horizontal screen + camera video (render/views.json, src/vtk/facestrip.py) is read per stretch: the pip's strip
on "pip", the whole canvas on "camera", nothing on "screen" (no camera there). Each candidate then names its "view",
and its "strip" when it is not the pip's.

Output in videos/<name>/ (or --out):
  face.json             the strip, candidates in order (t, score, face_x, face_y, edge and the detail) and, for every
                        frame, [t, score, face_x, face_y]
  face_candidates.jpg   contact sheet with the numbered candidates, to check by eye
In thumb.json: "time_s": "auto" uses the candidate at the variant's position (A = 1st, B = 2nd...), "auto:3" the 3rd;
"face_x": "auto" centres the 16:9 on the face in that frame (face_y: where a tall strip is cut). Same video + same
weights = same result.

  python3 src/vtk/face.py --name <name>     # reads videos/<name>/clean.mp4, else final.mp4 (or --video)
With --name below the "cover" step's edit level (edit.json "level", src/vtk/levels.py) it reads nothing and says
it skipped.
Requires: pip install mediapipe numpy Pillow, and the model at models/face_landmarker.task (see README).
"""
import argparse, json, math, os, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.join(ROOT, "src") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import facestrip, ff, levels, models, preset
from vtk import video as workspace

MODEL = os.path.join(models.folder(), "face_landmarker.task")
DOWNLOAD = ("download it (3.7 MB) from https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/"
            "float16/latest/face_landmarker.task and save it as models/face_landmarker.task")
DEFAULTS = {"fps": 4, "width": 540, "candidates": 6, "spacing_s": 1.5, "margin_s": 0.5,
            "weights": {"eyes": 3.0, "mouth": 4.0, "smile": 1.0, "brow": 0.5, "pose": 1.0, "sharpness": 1.0}}


# ---------- score (pure functions, tested without the model) ----------

def penalties(bs, yaw=0.0, pitch=0.0, sharpness=1.0):
    """blendshapes {name: 0..1} + pose (degrees) + relative sharpness (1 = video median) -> penalties 0..1."""
    g = lambda k: float(bs.get(k, 0.0))
    pair = lambda k: max(g(k + "Left"), g(k + "Right"))
    return {
        "eyes": max(pair("eyeBlink"), 0.5 * pair("eyeSquint")),
        "mouth": max(g("jawOpen"), g("mouthFunnel"), g("mouthPucker"), pair("mouthLowerDown"), pair("mouthUpperUp")),
        "smile": pair("mouthSmile"),
        "brow": max(g("browInnerUp"), pair("browDown")),
        "pose": min(1.0, (abs(yaw) + abs(pitch)) / 30.0),
        "sharpness": min(1.0, max(0.0, 1.0 - sharpness)),
    }


EXPRESSION = ("eyes", "mouth", "smile", "brow")
EXPRESSIONS = ("neutral", "reaction")  # which face to look for: a preset block of each name holds its weights


def baseline(dets, q=0.1):
    """Resting level of each expression in this video (percentile q): glasses, naturally high brows etc.
    Subtracted from each frame, the score measures how far the face left its own normal, not a generic face."""
    base = {}
    for k in EXPRESSION:
        vs = sorted(d[k] for d in dets if d)
        base[k] = vs[int(q * (len(vs) - 1))] if vs else 0.0
    return base


def subtract_baseline(p, base):
    return {k: max(0.0, v - base.get(k, 0.0)) if k in base else v for k, v in p.items()}


GOOD = {"neutral": (), "reaction": ("mouth", "brow")}  # the levels each expression wants high


def toward(p, expression):
    """Penalties (after the baseline) for the face that expression looks for: "neutral" as they are; "reaction" turns
    the mouth and brow levels around (1 - level), so an open mouth and raised brows score as good."""
    return {k: 1.0 - v if k in GOOD[expression] else v for k, v in p.items()}


def settings(P, expression="neutral"):
    """The analysis settings of an expression: the preset's "neutral" block (fps, candidates... and weights) over
    DEFAULTS, then the expression's own block (presets/thumbnail.json "reaction": its weights) over that."""
    N = {**DEFAULTS, **P.get("neutral", {})}; W = {**DEFAULTS["weights"], **N.get("weights", {})}
    if expression != "neutral":
        E = P.get(expression, {}); N.update(E); W.update(E.get("weights", {}))
    N["weights"] = W
    return N


def files(expression):
    """(face.json, contact sheet) names for an expression: neutral keeps face.json; others get a suffix, so a
    neutral and a reaction analysis of the same video live side by side."""
    tag = "" if expression == "neutral" else "_" + expression
    return "face%s.json" % tag, "face%s_candidates.jpg" % tag


def score(p, weights):
    return sum(weights.get(k, 0.0) * v for k, v in p.items())


def smooth(scores):
    """Each frame's score = the worst of it and its neighbours (None = no face, counts as worst)."""
    out = []
    for i, n in enumerate(scores):
        nb = scores[max(0, i - 1):i + 2]
        out.append(None if n is None or any(v is None for v in nb) else max(nb))
    return out


def pick(ts, scores, k, spacing, start=0.0, end=float("inf"), cut=None):
    """Up to k indices with the lowest scores, at least `spacing` s apart, within [start, end]. cut[i] True = the
    strip cuts that face (at_edge): ranked after every uncut face, whatever its score (craft rule: a cut face is no
    cover), and offered only when there aren't k uncut ones."""
    cut = cut or [False] * len(scores)
    order = sorted((bool(cut[i]), n, i) for i, n in enumerate(scores) if n is not None and start <= ts[i] <= end)
    picked = []
    for _, n, i in order:
        if all(abs(ts[i] - ts[j]) >= spacing for j in picked):
            picked.append(i)
            if len(picked) == k: break
    return picked


def pose(m):
    """4x4 face transformation matrix -> (yaw, pitch) in degrees."""
    r = [[m[i][j] for j in range(3)] for i in range(3)]
    for j in range(3):  # remove the column scale
        s = math.sqrt(sum(r[i][j] ** 2 for i in range(3))) or 1.0
        for i in range(3): r[i][j] /= s
    yaw = math.degrees(math.asin(max(-1.0, min(1.0, -r[2][0]))))
    pitch = math.degrees(math.atan2(r[2][1], r[2][2]))
    return yaw, pitch


EDGE = 0.01  # landmarks within 1% of a side of the strip: the face is cut by it
SIDES = ("top", "left", "right", "bottom")


def at_edge(pts):
    """The sides of the strip the face landmarks (normalised to it, 0-1) reach, in (top, left, right, bottom) order;
    () when the face is inside. A bottom cut on a strip that stops above the captions: the captions sit on the face."""
    xs = [p.x for p in pts]; ys = [p.y for p in pts]
    hit = dict(zip(SIDES, (min(ys) <= EDGE, min(xs) <= EDGE, max(xs) >= 1 - EDGE, max(ys) >= 1 - EDGE)))
    return tuple(k for k in SIDES if hit[k])


EDGE_SHARE = 0.2  # share of the face frames the strip may cut before face.py warns (edge_line)


def edge_line(result):
    """The line for a face.json result whose faces reach the edge of the strip, or None when none does.
    Craft rule: a WARNING only when it matters, so it is not ignored: a picked candidate is cut (pick ranked it after
    the uncut ones because there weren't enough of those), or more than EDGE_SHARE of the frames with a face are cut.
    A cut that frequent is the strip, not the author: a layout the strip doesn't match, or the captions on the face;
    a few frames under it are the author leaning out for a moment, and the uncut frames still give the candidates.
    Below it, a one-line note with the count."""
    R = result
    if not R["edge_frames"]: return None
    faces, sides = R["frames"] - R["no_face"], "/".join(R["edge_sides"])
    cands = R.get("candidates", [])
    n_cut = sum(bool(c.get("edge")) for c in cands)
    if not n_cut and R["edge_frames"] <= EDGE_SHARE * faces:
        return ("note: in %d of %d frames with a face it reaches the %s of the strip (the author leaning out?); no "
                "candidate is cut" % (R["edge_frames"], faces, sides))
    return ("WARNING: in %d of %d frames with a face it reaches the %s of the strip (cut by it; EDGE on "
            "face_candidates.jpg; %d of the %d candidates, ranked after the uncut ones): check the strip against the "
            "video (%s)%s"
            % (R["edge_frames"], faces, sides, n_cut, len(cands),
               (R.get("strip") or {}).get("source") or "its layout: layout.camera, --layout",
               "; a bottom cut on a strip that stops above the captions means the captions sit on the face"
               if "bottom" in R["edge_sides"] else ""))


def candidate(ts, i, raw, det, sc):
    f = raw[i]
    return {"t": round(ts[i], 3), "score": round(sc[i], 3), "face_x": round(f["x"], 3), "face_y": round(f["y"], 3),
            "edge": list(f["edge"]), **{k: round(v, 3) for k, v in det[i].items()}}


def placed(where, region):
    """A candidate's view and, when it is not region (the pip's), its strip: (view, strip) -> dict."""
    view, strip = where
    return {"view": view, **({} if strip is region else {"strip": {k: strip[k] for k in ("x", "y", "w", "h", "canvas")}})}


def resolve_ref(R, ref, var_idx=0):
    """Resolves "auto"/"auto:N" against the loaded face.json. var_idx = variant position (0 = A)."""
    c = R.get("candidates") or []
    n = var_idx + 1 if ref == "auto" else int(ref.split(":", 1)[1])
    if not 1 <= n <= len(c):
        raise ValueError("asked for candidate %d, but face.json has %d (run face.py with a larger --candidates)" % (n, len(c)))
    return c[n - 1]


# ---------- video ----------

def frames(video, strip, fps, width, start=None, end=None):
    """Yields (t, RGB numpy image) of the camera strip, at `fps` frames per second; between start and end (s) when
    given (a stretch: no frame in it is no error)."""
    import numpy as np
    h = int(round(strip["h"] * width / strip["w"] / 2)) * 2
    span = [] if start is None else ["-ss", "%.3f" % start, "-t", "%.3f" % (end - start)]
    cmd = ["ffmpeg", "-v", "error", *span, "-i", video, "-vf",
           "fps=%g,%s,scale=%d:%d" % (fps, facestrip.crop_vf(strip, lanczos=False), width, h),
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    try:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except FileNotFoundError:
        sys.exit("ffmpeg not found in PATH")
    n, size = 0, width * h * 3
    with p:  # closes the pipes even if the consumer stops midway
        while True:
            b = p.stdout.read(size)
            if len(b) < size: break
            yield (start or 0) + n / fps, np.frombuffer(b, np.uint8).reshape(h, width, 3)
            n += 1
        err = p.stderr.read().decode("utf-8", "replace").strip()
    if p.returncode or (not n and start is None):
        sys.exit("face: could not read %s: %s" % (video, err[:300] or "no frames"))


def sampled(video, region, fps, width, views=None):
    """Yields (t, image, view, strip): frames() of region, or with views (facestrip.stretches) of each stretch's
    strip, skipping those without a camera (view None without views)."""
    for start, end, view, strip in views or [(None, None, None, region)]:
        if strip is None: continue
        for t, img in frames(video, strip, fps, width, start, end):
            yield t, img, view, strip


def raw_sharpness(img, lms):
    """Laplacian variance in the face box (grayscale). Higher = sharper."""
    import numpy as np
    h, w = img.shape[:2]
    xs = [p.x for p in lms]; ys = [p.y for p in lms]
    x0, x1 = max(0, int(min(xs) * w)), min(w, int(max(xs) * w) + 1)
    y0, y1 = max(0, int(min(ys) * h)), min(h, int(max(ys) * h) + 1)
    g = img[y0:y1, x0:x1].astype(np.float32).mean(axis=2)
    if g.shape[0] < 3 or g.shape[1] < 3: return 0.0
    lap = g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:] - 4 * g[1:-1, 1:-1]
    return float(lap.var())


def analyze(video, P, model=MODEL, region=None, expression="neutral", views=None):
    """region: the face strip (facestrip.strip(); default: the base layout's). expression: which face to look for
    (EXPRESSIONS; settings and toward). views: facestrip.stretches() (None: region throughout)."""
    region = region or facestrip.strip(P)
    try:
        import mediapipe as mp
        from mediapipe.tasks import python as mpt
        from mediapipe.tasks.python import vision
    except ImportError:
        sys.exit("face: MediaPipe is missing (pip install mediapipe numpy Pillow)")
    if not os.path.isfile(model):
        sys.exit("face: model not found at %s: %s" % (model, DOWNLOAD))
    N = settings(P, expression)
    opts = vision.FaceLandmarkerOptions(
        base_options=mpt.BaseOptions(model_asset_path=model), running_mode=vision.RunningMode.IMAGE, num_faces=1,
        output_face_blendshapes=True, output_facial_transformation_matrixes=True)
    ts, raw, where = [], [], []
    with vision.FaceLandmarker.create_from_options(opts) as lm:
        for t, img, view, strip in sampled(video, region, N["fps"], N["width"], views):
            ts.append(t); where.append((view, strip))
            r = lm.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=img))
            if not r.face_landmarks:
                raw.append(None); continue
            bs = {c.category_name: c.score for c in r.face_blendshapes[0]}
            yaw, pitch = pose(r.facial_transformation_matrixes[0])
            pts = r.face_landmarks[0]
            raw.append({"bs": bs, "yaw": yaw, "pitch": pitch, "sharp": raw_sharpness(img, pts),
                        "x": sum(p.x for p in pts) / len(pts), "y": sum(p.y for p in pts) / len(pts),
                        "edge": at_edge(pts)})
    vals = sorted(f["sharp"] for f in raw if f)
    if views and not ts:
        sys.exit("face: the video has no stretch with the camera (render/views.json: all \"screen\")")
    if not vals:
        sys.exit("face: no face found in the strip %s (check layout.camera in the video's preset.json, --layout)"
                 % {k: region[k] for k in "xywh"})
    med = vals[len(vals) // 2] or 1.0
    det = [None if f is None else penalties(f["bs"], f["yaw"], f["pitch"], f["sharp"] / med) for f in raw]
    base = baseline(det)
    scores = []
    for f, p in zip(raw, det):
        if f is None:
            scores.append(None); continue
        p.update(subtract_baseline(p, base))
        scores.append(score({k: v for k, v in toward(p, expression).items() if k in N["weights"]}, N["weights"]))
        p["yaw"], p["pitch"] = f["yaw"], f["pitch"]
    faces = [f for f in raw if f]
    sm = smooth(scores)
    dur = ts[-1] + 1.0 / N["fps"]
    idx = pick(ts, sm, N["candidates"], N["spacing_s"], N["margin_s"], dur - N["margin_s"],
               [bool(f and f["edge"]) for f in raw])
    return {
        "video": os.path.basename(video), "expression": expression, "strip": region, "fps": N["fps"], "weights": N["weights"],
        "baseline": {k: round(v, 3) for k, v in base.items()},
        "frames": len(ts), "no_face": sum(b is None for b in raw), "edge_frames": sum(bool(f["edge"]) for f in faces),
        "edge_sides": [k for k in SIDES if any(k in f["edge"] for f in faces)],
        "candidates": [dict(candidate(ts, i, raw, det, sm), **placed(where[i], region)) if views else
                       candidate(ts, i, raw, det, sm) for i in idx],
        "all": [[round(t, 3), None if n is None else round(n, 3)] + ([None, None] if f is None else
                [round(f["x"], 3), round(f["y"], 3)]) for t, n, f in zip(ts, sm, raw)],
    }


def contact_sheet(video, result, P, out):
    """Sheet with the candidates of a face.json result (the whole strip), numbered in order; EDGE on a face the
    strip cuts."""
    from PIL import Image, ImageDraw, ImageFont
    f = ImageFont.truetype(os.path.join(ROOT, P["fonts"]["text"]), 26)
    tiles = []
    for k, c in enumerate(result["candidates"], 1):
        img = next(frame_at(video, c.get("strip") or result["strip"], c["t"]))
        im = Image.fromarray(img).resize((360, int(360 * img.shape[0] / img.shape[1])))
        d = ImageDraw.Draw(im)
        d.rectangle((0, 0, 360, 36), fill=(0, 0, 0))
        d.text((8, 4), "#%d  %.2fs  score %.2f%s" % (k, c["t"], c["score"], "  EDGE" if c.get("edge") else ""),
               font=f, fill=(255, 220, 0))
        tiles.append(im)
    if not tiles: return None
    cols = 3; rows = (len(tiles) + cols - 1) // cols; th = max(t.height for t in tiles)
    sh = Image.new("RGB", (cols * 366, rows * (th + 6)), (20, 27, 45))
    for i, t in enumerate(tiles): sh.paste(t, ((i % cols) * 366, (i // cols) * (th + 6)))
    p = os.path.join(out, files(result.get("expression", "neutral"))[1]); sh.save(p, quality=90)
    return p


def frame_at(video, strip, t):
    import numpy as np
    try:
        b = ff.grab(video, t, facestrip.crop_vf(strip, lanczos=False), (strip["w"], strip["h"]))
    except ff.FFmpegError as e:
        sys.exit("face: could not extract the frame at %gs: %s" % (t, e))
    yield np.frombuffer(b, np.uint8).reshape(strip["h"], strip["w"], 3)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--video", help="final video, the same one that goes to thumb.py (default: videos/<name>/clean.mp4, "
                    "else final.mp4)")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--name", help="reads and writes in videos/<name>/")
    g.add_argument("--out", help="output folder")
    ap.add_argument("--preset", default="presets/thumbnail.json")
    ap.add_argument("--model", default=MODEL)
    ap.add_argument("--candidates", type=int, default=None, help="how many candidates (default: the preset's)")
    ap.add_argument("--layout", default=None, help="the video's preset, whose layout.camera gives the face strip "
                    "(%s)" % workspace.PRESET_HELP + "; the same one thumb.py uses")
    ap.add_argument("--expression", choices=EXPRESSIONS, default="neutral",
                    help="which face to look for: neutral (face.json) or reaction (face_reaction.json): the one a "
                    "thumb.json layout asks for")
    a = ap.parse_args(argv)
    v = workspace.fill(ap, a, {"video": facestrip.source})
    skipped = levels.skipped("cover", levels.of_video(v))
    if skipped:
        print(f"face: {skipped}"); return None
    if not os.path.isfile(a.video): sys.exit("face: video not found: %s" % a.video)
    P = preset.load(a.preset)
    if a.candidates: P.setdefault(a.expression, {})["candidates"] = a.candidates
    out = a.out or v.dir
    os.makedirs(out, exist_ok=True)
    region = facestrip.for_cli(P, a.layout, v, a.video, os.path.join(out, workspace.THUMB))
    views = facestrip.stretches(region, a.layout, v, a.video)
    R = analyze(a.video, P, a.model, region, expression=a.expression, **({"views": views} if views else {}))
    p = os.path.join(out, files(a.expression)[0])
    with open(p, "w", encoding="utf-8") as f: json.dump(R, f, ensure_ascii=False, indent=1)
    print("%d frames (%d without a face) -> %s" % (R["frames"], R["no_face"], p))
    w = edge_line(R)
    if w: print(w)
    for k, c in enumerate(R["candidates"], 1):
        print("  #%d  %6.2fs  score %.2f  eyes %.2f mouth %.2f smile %.2f brow %.2f pose %.2f sharpness %.2f"
              % (k, c["t"], c["score"], c["eyes"], c["mouth"], c["smile"], c["brow"], c["pose"], c["sharpness"]))
    s = contact_sheet(a.video, R, P, out)
    if s: print("sheet:", s)
    return R


if __name__ == "__main__":
    main()
