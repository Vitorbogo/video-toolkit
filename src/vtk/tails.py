"""The kept tail of a hard cut (issue #11): at a join, the engine keeps a beat of silence after piece A's last word
(engine.plan_spans: 60% of the pause). That beat shows the author's face, and the mouth can already be moving in it.
Here the piece ends before the mouth opens.

Craft rules (true for any author; why in .claude/skills/edit-video/SKILL.md, gotchas):
  - silence in the audio is not a closed mouth (the J-cut's finding, #8): in a kept tail the mouth can reopen
    before the cut, as the author gets ready for the next sentence (teste 0:47, instagram 0:09, both long pauses),
    or already be forming a sound the cut removed (instagram 0:48: an "éé" removed by a trim). Seen at the jump,
    that reads as a word the edit swallowed, whoever the author: the face starts a word nobody hears (#11, judged
    on hard vs capped renders of those joins);
  - only an open mouth AT THE CUT counts: the last RUN meter frames of the tail above OPEN. The mouth still closing
    from A's last word, one open frame (a pout), or scores near the closed limit (a hand over the mouth) are not an
    opening: of 31 tails measured on four videos, 4 such false alarms were left alone and the 3 real ones caught;
  - the open run counts when the mouth had closed before it in the tail (it reopened), or, when it is open from the
    voice's end, only if the cut removed a sound there (trim, filler, retake: the mouth forming it). Over a plain
    silence an open mouth from the voice's end may be the word's own end, and stays;
  - a face the meter can't trust is not measured: no face, or turned away (yaw or pitch TURNED or more: in profile
    or looking down the mouth scores "open" whatever it does, teste2 1:04). The cap needs evidence, so a tail with
    an unmeasured frame in its final run keeps its beat. (The J-cut is the other way round: there an unmeasured
    frame refuses, because the J-cut adds footage; here the cap only takes it away);
  - the piece ends on the frame before the mouth opens, never before A's voice ends (engine.voice_ends) nor before
    the transcriber's word end, and never so short it flickers (min_piece, cuts.MIN_PIECE): then it keeps its tail.
A hard cut only, and only the engine's beat: a join the author decided in edit.json keeps its tail (a "pause" held
there; a "jcut"/"lcut" asked there, which has its own mouth check on the footage it borrows, src/vtk/jcut.py).
Without MediaPipe or the face model, nothing is capped (warning).
"""
import math

from vtk import jcut
from vtk.timeline import snap

FPS = jcut.MOUTH_FPS
CLOSED = jcut.MOUTH_OPEN  # face.py's "mouth" at or under this: closed
OPEN = 0.14               # above this: open (between the two: neither, a hand over the mouth, the lips at rest)
RUN = 2                   # meter frames in a row, open, at the end of the tail
TURNED = 25.0             # degrees of yaw or pitch: the mouth score is not trusted


def measured(score, yaw, pitch):
    """A frame's mouth score, or None when the face is turned too far for it to mean anything."""
    return None if abs(yaw) >= TURNED or abs(pitch) >= TURNED else score


def opening(frames, removed_sound):
    """frames = [(time, mouth score or None)] across the tail, from A's voice end to A's end (None: no face, or turned)
    -> the time the mouth is seen opening for the cut (start of the final open run), or None. removed_sound: the
    cut removed a sound after this tail (trim, filler, retake...), not only silence."""
    run = 0
    for _, s in reversed(frames):
        if s is None or s <= OPEN: break
        run += 1
    first = len(frames) - run
    if run < RUN or (first and frames[first - 1][1] is None): return None  # not seen where the run starts
    reopened = any(s is not None and s <= CLOSED for _, s in frames[:first])
    if reopened or (first == 0 and removed_sound): return frames[first][0]
    return None


def cap(spans, words, reason, ends, removed, tail, fps, capped, min_piece, leave=()):
    """Pieces (spans, recording time) -> the same with each hard cut's piece ending before the mouth opens.
    ends = engine.voice_ends (where each word's voice fades); removed = cuts.removals() of these spans;
    tail(t0, t1) -> [(time, score or None)] (tail_meter); leave = joins n (spans[n] | spans[n + 1]) the author
    decided, left alone. capped (list) gets (old end = the cut, new end, why) for edit-plan.md."""
    out = list(spans)
    for n in range(len(out) - 1):
        if n in leave: continue
        (s, e), b = out[n], out[n + 1][0]
        inside = [i for i, w in enumerate(words) if reason[i] is None and s - 0.02 <= w["start"] < e]
        if not inside: continue
        i = inside[-1]
        voice = min(e, ends[i])
        if e - voice < 1 / FPS: continue  # no meter frame fits; opening() still needs RUN of them
        sounds = sorted(jcut.gap_reasons(removed, e, b) - {"silence"})
        t = opening(tail(voice, e), bool(sounds))
        if t is None: continue
        floor = max(snap(voice, fps, math.ceil), snap(min(e, words[i]["end"]), fps, math.ceil))
        new = round(max(floor, snap(t - 0.5 / FPS, fps, math.floor)), 6)
        if new >= e - 1e-6 or new - s < min_piece - 1e-6: continue
        out[n] = (s, new)
        capped.append((e, new, f"mouth forming the sound the cut removed: {', '.join(sounds)}"
                       if t <= voice + 1e-6 else "mouth reopens in the silence"))
    return out


def tail_meter(video, crop, warnings=None):
    """-> tail(t0, t1): [(recording time, face.py's raw "mouth" score or None)] of the camera crop at FPS between t0
    and t1; None when no face is found or it is turned (measured()). Returns None without MediaPipe or the model."""
    tools = jcut.face_tools(warnings, "kept tails", "the mouth can't be checked (hard-cut tails not capped)")
    if tools is None: return None
    face = tools[4]
    read = jcut.face_reader(video, crop, tools, pose=True)

    def score(r):
        if not r.face_landmarks: return None
        bs = {c.category_name: c.score for c in r.face_blendshapes[0]}
        return measured(face.penalties(bs)["mouth"], *face.pose(r.facial_transformation_matrixes[0]))

    def tail(t0, t1):
        if t1 - t0 < 1.0 / FPS: return []
        return [(t, score(r)) for t, r in read(t0, t1)]
    return tail
