"""Pauses inside the talking: which ones cuts.py keeps whole, or longer, instead of shrinking them to the style's
beat. Each becomes a hold for engine.plan_spans (the plan is built again with it, so captions, "wt", zoom, blur and
split edits follow the merged pieces).

edit.json "pause": [[t, secs, "note"]] (the author's silence as content: a beat to let the audience think): the
pause between the two kept words nearest t (recording time, within JOIN_WITHIN) is heard for secs, word end to word
start, snapped to the frame. secs and note are optional; secs left out = the natural pause, up to MAX_HOLD. Never
longer than the real silence (asked for more, it is kept whole, with a warning); refused, with a warning, when the
pause has words in it (a removed filler or retake would be heard), when it has a sound at speech level in it (a word
the transcript missed, engine.spoken()) and, kept whole, when black frames, a title card or a shot change are in it
(the engine's cut handles those edges). Whether to hold pauses at all, and where, is the
author's (profile/brand.md, "Cuts"): the code holds one only when edit.json asks. A held pause is not a transition
(a J/L-cut on its join is fine). A "trim" over it wins.

Craft rule (true for any author; seen on teste and teste2, where the author heard "my voice sounds linear but the
picture shows it's not"):
  - don't jump-cut a short hesitation inside a sentence. A removal that takes no words, after a word that doesn't
    end a sentence (no . ? !), over a spoken gap (next word start - last word end) of at most HESITATION_GAP, is
    kept whole (no cut: the two pieces become one) when the cut would leave a piece under SHORT_PIECE on either
    side, or when the face jumps visibly across the join (jump_meter(): FACE_JUMP, or PIXEL_JUMP when no face is
    found). The voice runs on across a hesitation, so the cut is only seen, as a jump in the face, and a ~1 s piece
    between two cuts reads as a stutter of the edit ("E" | "eu fui pra Auschwitz."). A longer pause still shrinks:
    kept whole it is dead air (keeping every such pause, uncapped, kept 4.6 s of it on teste).
  - Not over a sound at speech level (engine.spoken(): 0.1 s within 10 dB of the video's speech level, measured
    from where the last word's voice fades): the transcript missed a word there (teste 45.25 "diferente, d-...
    delas", a stutter), which a held pause would let be heard. A breath or the room is the pause's own sound.
  - Not over black frames, a title card or a shot change in the pause (the engine's cut handles those edges): the
    pause is then cut, with the reason in edit-plan.md's warnings.
  - Checked until nothing changes (merging two pieces changes their neighbours' length). The author's decisions
    win: an edit.json "trim" over the pause, and cuts that remove words (a filler, a retake), are never undone.
  - Without MediaPipe only the short-piece test runs (edit-plan.md warns).
Each pause kept is listed in edit-plan.md with its reason.

A sound at speech level in a pause the plan keeps (inside a piece, left by the style's cut, or held) is listed for
review, not cut (stray(): "Sound in kept pauses" in edit-plan.md): a stutter the transcript missed is heard there
(teste 45.2 "diferente, d-... delas"), but the engine can't tell it from the rest of a word Parakeet timed too short
(teste2 "artísticos", 113.56-113.62, with the end of the word in the "gap"). The agent listens and trims a stutter.
"""
import math

from vtk import engine as ev

HESITATION_GAP = 1.6  # s of spoken gap: up to it a pause inside a sentence is a hesitation (both test videos' were
#                       0.6-1.4 s); keeping longer ones whole leaves dead air
SHORT_PIECE = 1.5     # s: a piece shorter than this between two cuts reads as a stutter of the edit (same as
#                       jcut.MIN_PICTURE, the shortest picture a piece keeps of its own)
FACE_JUMP = 0.30      # jump_between() face score: centre move / face height + |log size ratio| + head turn / 45 deg;
#                       0.30 and up was clearly visible, judged by eye on the test videos' join frames
PIXEL_JUMP = 0.06     # without a face on both frames: mean abs difference of the 64x36 grey camera crop (0..1)
ROUNDS = 10           # passes of the rule (each merge can make a neighbour short); stops earlier when stable
MAX_HOLD = 1.5        # s: a "pause" with no length keeps the natural pause up to this. A held beat reads as intent
#                       up to about the hesitation limit (HESITATION_GAP); longer it reads as a lost thread
JOIN_WITHIN = 2.0     # an edit.json "pause" time must be this close to a pause (as jcut.JOIN_WITHIN)
STRAY_GAP = 0.3       # s of spoken gap: a shorter pause is two words run together, with no room for a stray sound


def parse(item):
    """edit.json "pause" item -> (t, secs or None, note). [t], [t, secs], [t, "note"], [t, secs, "note"]."""
    t, secs, note = float(item[0]), None, ""
    for x in item[1:]:
        if isinstance(x, (int, float)) and not isinstance(x, bool): secs = float(x)
        else: note = str(x)
    return t, secs, note


def requested(words, reason, items, fps, trims=(), warnings=None):
    """edit.json "pause" items -> {p: (secs to hold, t, note)}, p = index of the kept word before the pause (secs
    math.inf: all of it). Refusals and caps go in warnings."""
    warnings = [] if warnings is None else warnings
    kept = [i for i, r in enumerate(reason) if r is None]
    out = {}
    for it in items:
        t, secs, note = parse(it)
        best = None
        for p, q in zip(kept, kept[1:]):
            a, b = words[p]["end"], words[q]["start"]
            d = 0.0 if a <= t <= b else min(abs(t - a), abs(t - b))
            if best is None or d < best[0]: best = (d, p, q)
        if best is None or best[0] > JOIN_WITHIN:
            warnings.append(f"pause at {t:.2f} s: no pause between kept words within {JOIN_WITHIN:g} s: ignored"); continue
        _, p, q = best
        if q != p + 1:
            warnings.append(f"pause at {t:.2f} s refused: the pause has words in it, removed (\""
                            + " ".join(words[k]["w"] for k in range(p + 1, q)) + "\"); they would be heard"); continue
        a, b = words[p]["end"], words[q]["start"]
        gap = b - a
        if secs is None:  # the natural pause: whole, or MAX_HOLD on the frame (never rounded past the silence)
            want = math.inf if gap <= MAX_HOLD + 1e-6 else math.floor(MAX_HOLD * fps + 1e-6) / fps
        else:
            want = round(secs * fps) / fps
            if want > gap + 1e-6:  # past the silence; only a request past it (not the frame's rounding) warns
                if secs > gap + 1e-6: warnings.append(f"pause at {t:.2f} s: only {gap:.2f} s of silence there, kept whole")
                want = math.inf
        for x in trims:
            if min(b, float(x[1])) - max(a, float(x[0])) > 0:
                warnings.append(f"pause at {t:.2f} s: the trim {float(x[0]):.2f}-{float(x[1]):.2f} over it wins")
        out[p] = (want, t, note)
    return out


def stray(words, reason, spans, db, floor, total, ends=None, speech=None):
    """Sounds at speech level heard in the kept pauses: [(start, end, peak dB, speech dB, word before, word after)],
    recording time. A pause is the gap between two consecutive kept words of at least STRAY_GAP, from where the first
    word's voice fades (engine.voice_ends: its own drawn tail is no stray sound) to the next word's pre-roll; only
    its parts inside the pieces count (what the style's cut or a trim removed is not heard). ends/speech: as
    engine.plan_spans (cuts.decide passes the ones it measured once); left out, measured on reason."""
    if not db: return []
    if speech is None: speech = ev.speech_level(db, words, reason)
    if ends is None: ends = ev.voice_ends(words, reason, db, floor, total, speech)
    out = []
    for p in range(len(words) - 1):
        q = p + 1
        if reason[p] is not None or reason[q] is not None: continue
        if words[q]["start"] - words[p]["end"] < STRAY_GAP - 1e-6: continue
        a, b = ends[p], words[q]["start"] - ev.PRE_ROLL
        for s, e in spans:
            if min(b, e) - max(a, s) <= 0: continue
            snd = ev.spoken(db, speech, max(a, s), min(b, e))
            if not snd: continue
            k0 = int(round(snd[0] / ev.WIN))
            peak = max(db[k0:max(k0 + 1, int(round(snd[1] / ev.WIN)))])
            out.append((round(snd[0], 2), round(snd[1], 2), round(peak, 1), round(speech, 1), words[p]["w"],
                        words[q]["w"]))
    return out


def heard(spans, a, b):
    """Silence heard in the cut video between recording times a (a word's end) and b (the next word's start)."""
    pa = next((n for n, (s, e) in enumerate(spans) if s - 1e-6 <= a <= e + 1e-6), None)
    pb = next((n for n, (s, e) in enumerate(spans) if s - 1e-6 <= b <= e + 1e-6), None)
    if pa is None or pb is None: return sum(max(0.0, min(b, e) - max(a, s)) for s, e in spans)
    return b - a if pa == pb else (spans[pa][1] - a) + (b - spans[pb][0])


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
