"""Pauses inside the talking: which ones cuts.py keeps whole instead of shrinking. Each becomes a hold for
engine.plan_spans (the plan is built again with it, so captions, "wt", zoom, blur and split edits follow the
merged pieces).

Craft rule (true for any author; seen on teste and teste2, where the author heard "my voice sounds linear but the
picture shows it's not"):
  - don't jump-cut a short hesitation inside a sentence. A removal that takes no words, after a word that doesn't
    end a sentence (no . ? !), over a spoken gap (next word start - last word end) of at most HESITATION_GAP, is
    kept whole (no cut: the two pieces become one) when the cut would leave a piece under SHORT_PIECE on either
    side, or when the face jumps visibly across the join (jump_meter(): FACE_JUMP, or PIXEL_JUMP when no face is
    found). The voice runs on across a hesitation, so the cut is only seen, as a jump in the face, and a ~1 s piece
    between two cuts reads as a stutter of the edit ("E" | "eu fui pra Auschwitz."). A longer pause still shrinks:
    kept whole it is dead air (keeping every such pause, uncapped, kept 4.6 s of it on teste).
  - Checked until nothing changes (merging two pieces changes their neighbours' length). The author's decisions
    win: an edit.json "trim" over the pause, and cuts that remove words (a filler, a retake), are never undone.
  - Without MediaPipe only the short-piece test runs (edit-plan.md warns).
Each pause kept is listed in edit-plan.md with its reason.
"""
import math

HESITATION_GAP = 1.6  # s of spoken gap: up to it a pause inside a sentence is a hesitation (both test videos' were
#                       0.6-1.4 s); keeping longer ones whole leaves dead air
SHORT_PIECE = 1.5     # s: a piece shorter than this between two cuts reads as a stutter of the edit (same as
#                       jcut.MIN_PICTURE, the shortest picture a piece keeps of its own)
FACE_JUMP = 0.30      # jump_between() face score: centre move / face height + |log size ratio| + head turn / 45 deg;
#                       0.30 and up was clearly visible, judged by eye on the test videos' join frames
PIXEL_JUMP = 0.06     # without a face on both frames: mean abs difference of the 64x36 grey camera crop (0..1)
ROUNDS = 10           # passes of the rule (each merge can make a neighbour short); stops earlier when stable


def visible(m):
    """jump_meter's (score, "face" | "pixels") -> does the picture jump visibly?"""
    score, kind = m
    return score >= (FACE_JUMP if kind == "face" else PIXEL_JUMP) - 1e-9


def describe(m):
    score, kind = m
    return f"face jump {score:.2f}" if kind == "face" else f"picture jump {score:.2f} (face not found)"


def jump_between(a, b):
    """Two frames' measures -> (score, "face") when both show a face, else (pixel difference, "pixels").
    A measure: {"thumb": 64x36 grey values 0-255} plus, with a face, "cx", "cy" (centre), "h" (height), "yaw",
    "pitch" (degrees)."""
    if "h" in a and "h" in b:
        pos = math.hypot(b["cx"] - a["cx"], b["cy"] - a["cy"]) / ((a["h"] + b["h"]) / 2)
        turn = math.hypot(b["yaw"] - a["yaw"], b["pitch"] - a["pitch"]) / 45.0  # a 45 deg turn ~ one face size
        return round(pos + abs(math.log(b["h"] / a["h"])) + turn, 3), "face"
    diff = sum(abs(x - y) for x, y in zip(a["thumb"], b["thumb"])) / max(1, len(a["thumb"])) / 255
    return round(diff, 3), "pixels"


def joins(words, reason, spans):
    """[(n, p, q)]: the kept words p (last in piece n) and q (first in piece n + 1) on each side of each join."""
    piece = lambda w: next((n for n, (s, e) in enumerate(spans) if s <= (w["start"] + w["end"]) / 2 < e), None)
    last, first = {}, {}
    for i, (w, r) in enumerate(zip(words, reason)):
        n = piece(w) if r is None else None
        if n is None: continue
        last[n] = i
        first.setdefault(n, i)
    return [(n, last[n], first[n + 1]) for n in range(len(spans) - 1) if n in last and n + 1 in first]


def hesitations(words, reason, spans, fps, jump=None, trims=(), skip=()):
    """The craft rule on built pieces -> {p: why} for each hesitation to keep whole, p = index of the word before it.
    jump(ta, tb) -> (score, kind) or None compares the last frame of a piece with the first of the next; None: no
    meter (only the short-piece test). skip = words whose pause is already decided."""
    out = {}
    for n, p, q in joins(words, reason, spans):
        if p in skip or q != p + 1 or words[p]["w"][-1:] in ".?!": continue  # words removed, or a sentence end
        if words[q]["start"] - words[p]["end"] > HESITATION_GAP + 1e-6: continue
        (a0, a1), (b0, b1) = spans[n], spans[n + 1]
        if any(min(b0, float(t[1])) - max(a1, float(t[0])) > 0 for t in trims): continue  # the author's trim
        short = min(a1 - a0, b1 - b0)
        if short < SHORT_PIECE - 1e-6:
            out[p] = f"inside a sentence, would leave a {short:.1f} s piece"
            continue
        m = jump(a1 - 1 / fps, b0) if jump else None
        if m and visible(m): out[p] = "inside a sentence, " + describe(m)
    return out


def jump_meter(video, crop, warnings=None):
    """-> jump(ta, tb): jump_between() for the camera crop's frames at recording times ta and tb (None if a frame
    can't be read). Returns None (not measurable) without MediaPipe or the face model."""
    import subprocess
    from vtk import jcut
    tools = jcut.face_tools(warnings, "Pauses", "face jumps across a hesitation are not checked (only the "
                                                "short-piece test runs)")
    if tools is None: return None
    np, mp, mpt, vision, face = tools
    from PIL import Image
    cw, ch, cx, cy = crop
    W = 640; H = int(ch * W / cw) // 2 * 2
    opts = vision.FaceLandmarkerOptions(base_options=mpt.BaseOptions(model_asset_path=face.MODEL),
                                        running_mode=vision.RunningMode.IMAGE, num_faces=1,
                                        output_facial_transformation_matrixes=True)
    lm, seen = [], {}

    def look(t):
        key = round(t, 4)
        if key not in seen:
            raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.4f}", "-i", video, "-frames:v", "1",
                                  "-vf", f"crop={cw}:{ch}:{cx}:{cy},scale={W}:{H}", "-f", "rawvideo",
                                  "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
            if len(raw) < W * H * 3:
                seen[key] = None; return None
            img = np.frombuffer(raw[:W * H * 3], np.uint8).reshape(H, W, 3)
            grey = Image.fromarray(img.astype(np.float32).mean(axis=2).astype(np.uint8))
            m = {"thumb": [float(x) for x in np.asarray(grey.resize((64, 36), Image.BILINEAR), np.float32).flat]}
            if not lm: lm.append(vision.FaceLandmarker.create_from_options(opts))
            r = lm[0].detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(img)))
            if r.face_landmarks:
                xs = [pt.x * W for pt in r.face_landmarks[0]]; ys = [pt.y * H for pt in r.face_landmarks[0]]
                yaw, pitch = face.pose(r.facial_transformation_matrixes[0])
                m.update(cx=sum(xs) / len(xs), cy=sum(ys) / len(ys), h=max(ys) - min(ys), yaw=yaw, pitch=pitch)
            seen[key] = m
        return seen[key]

    def jump(ta, tb):
        a, b = look(ta), look(tb)
        return None if a is None or b is None else jump_between(a, b)
    return jump
