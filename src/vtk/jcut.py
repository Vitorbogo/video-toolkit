"""Split edits at a join between two pieces (issue #8): the J-cut (the next piece's voice starts before its picture)
and its mirror, the L-cut (the next piece's picture starts while the previous piece's voice still plays).

Sound never moves: the pieces in plan.json are the SOUND timeline, as always. A split edit only moves the PICTURE
edit point. J-cut: piece A's picture runs on into the raw footage after its end (the silence the cut removed) and
piece B's picture starts `lead` seconds into B. L-cut: A's picture stops `lead` seconds before its end and B's
picture starts with the raw footage before B's start. In plan.json it is written on B, the piece the join leads into:

    {"s": .., "e": .., "ev": .., "j": [lead, "both"]}     lead in seconds, on the frame grid: > 0 J-cut, < 0 L-cut
                                                           area: "both" (camera and slide), "slide", "camera"

Here: the edit-time decisions, the craft rules that decide whether a join can take a J-cut or an L-cut (cuts.py,
variants.py), and the mouth measurement those rules need (MediaPipe, local). The picture timeline render.py draws
from "j" (and every final time) is src/vtk/timeline.py's.

Craft rules (true for any author):
  - the gap removed at the join must be silence: over a removed filler or retake the borrowed footage shows the
    mouth forming other words;
  - the borrowed footage must show the author NOT speaking: no audio (a J-cut's ends before B's first word, an
    L-cut's stays inside the removed gap) and, when the camera moves, the mouth closed. Silence is not enough: on
    the first test 4 of 6 joins had the mouth opening in the silence before speaking. For the L-cut that opening
    sits right before B's start, where its footage must end, so a mouth that opens there refuses the join. A frame
    where no face is found (turned away, in profile) is not measured, so it counts as an open mouth: the borrowed
    camera footage ends before it (teste2: two J-cut candidates over profile footage passed unchecked). Nor is a
    face turned TURNED or more to the side: the score reads it closed while it opens (#15, teste2 1:16: the mouth
    opened to breathe at 20 degrees of yaw and scored under 0.07, while frontal faces score 0.2-0.5 open);
  - length is measured as V = voice over the other piece's picture, from the voice (J-cut: from B's first word
    onset; L-cut: to A's last word end), not from the cut: the engine already keeps a beat of silence there. When
    the footage is too short, V shrinks; under MIN_V the join is skipped (no frozen frame);
  - the piece whose picture the split edit shortens (B for a J-cut, A for an L-cut) keeps at least MIN_PICTURE of
    its own picture.
  - length, picked per join when edit.json gives none: SHORT_V at a normal sentence-end join (continuity without
    calling attention); LONG_V only at a topic change (a speech gap of TOPIC_GAP or more, the engine's long_gap)
    and only if the footage covers it, else SHORT_V.

  - at most one J/L-cut every MIN_SPACING s of final video: more and the device shows. Candidates keep that
    spacing, the join with the most silent closed-mouth footage first (the safest; #15: listing the earliest first
    dropped grilling's best join for a 0.27 s one 8 s before it); of split edits asked for closer together the later one in the video is skipped, J-cut or L-cut
    (skip_too_close()), the reason in edit-plan.md;
  - one transition per join (the check lives in transitions.py): a J/L-cut on a join that already has one (a zoom
    change) is skipped, and the join is no candidate. The zoom wins: it (edit.json "zoom" or --zoom) frames the
    whole piece and is placed first; the author who wants the J/L-cut drops the zoom in edit.json. A join asked for
    both a J-cut and an L-cut takes neither (same_join): no craft rule picks one, so the author keeps one in
    edit.json. A whoosh on a J/L-cut join is refused by sfx.py check;
  - J-cut only: at a slide change where the next piece opens pointing at the screen ("olha", "look":
    pointing_words in presets/fillers-<lang>.json), the screen must change with the voice, so only the camera waits
    ("camera"). An L-cut changes the screen before the voice, never after it, so the rule does not apply.

Area, when edit.json gives none: "both". No craft rule picks an area, so this is the neutral default: the split
edit's plain form, the whole picture moving. An author who prefers otherwise has it in profile/<author>/brand.md, and the
edit-video skill writes that area in each edit.json item. The pointing-at-the-screen craft rule above overrides it.
A camera-only preset (no slide panel, preset.has_slide) has one area, the camera: "both" and the default become
"camera", an item asking for "slide" is skipped (it would move nothing) and the pointing rule has no slide to apply to.
Whether to use J-cuts or L-cuts at all is the author's (profile/<author>/brand.md): the code applies one only when edit.json
asks for it.
"""
import math

from vtk import timeline, transitions
from vtk.timeline import AREAS, moves, snap
SHORT_V = 0.25      # V (s): voice over the other piece's picture, at a sentence-end join
LONG_V = 0.6        # at a topic change
TOPIC_GAP = 3.0     # speech gap (s, last word of A to first of B) that makes a topic change: engine.py's long_gap
POINT_WORDS = 3     # pointing words count among the next piece's first words only
SCENE_PAD = 0.5     # a slide change this close to the join (or B's first word) is "at the join"
MIN_V = 0.2         # a J/L-cut shorter than this is not noticed: skip the join instead
MIN_PICTURE = 1.5   # own picture left to the piece the split edit shortens
SPEECH_MARGIN = 0.05  # borrowed footage ends this long before B's first word
MOUTH_OPEN = 0.1    # face.py's raw "mouth" score above this = mouth moving (closed ~0-0.04, speech 0.1-0.7)
MOUTH_FPS = 15
TURNED = 15.0       # degrees of yaw: the mouth score is not trusted. Stricter than tails.TURNED (25): an unmeasured
                    # frame refuses a J/L-cut (the hard cut stays), while in tails it only leaves the cut as it was
MIN_SPACING = 10.0  # final-video seconds between two J/L-cuts (the issue's "at most one every ~10-15 s")
JOIN_WITHIN = 2.0   # an edit.json "jcut"/"lcut" time must be this close to a join
# removal reasons whose footage can be borrowed: a trim's footage is measured by the mouth check when the camera
# moves; a slide-only J/L-cut borrows no face, and the borrowed footage is never heard (the sound does not move)
SILENT = {"silence", "trim"}
NO_MOUTH = "mouth not measured (MediaPipe or the face model missing)"
NO_FACE = "face not found"
FACE_TURNED = "face turned"
UNMEASURED = (NO_FACE, FACE_TURNED)


def parse(item):
    """edit.json "jcut"/"lcut" item -> (t, V or None, area or None, note). [t], [t, V], [t, V, area], [t, "slide", "note"]..."""
    t, v, area, note = float(item[0]), None, None, ""
    for x in item[1:]:
        if isinstance(x, (int, float)) and not isinstance(x, bool): v = float(x)
        elif x in AREAS: area = x
        else: note = str(x)
    return t, v, area, note


def snap_lead(v, pre, vmax, fps):
    """Picture lead (s, from the piece's sound start) for voice-before-picture v, with `pre` s of silence before
    the first word: next frame up (V never less than asked; 0.05 frame of slack for "wt" kept to 3 decimals),
    never past what the footage allows (vmax)."""
    return min(math.ceil(round((v + pre) * fps, 6) - 0.05) / fps, snap(vmax + pre, fps, math.floor))


def too_close(a, b):
    """Are two split edits at final-video times a and b closer than the spacing rule allows (MIN_SPACING)?"""
    return abs(a - b) < MIN_SPACING - 1e-6


def nearest_join(plan, t, within=JOIN_WITHIN):
    """Index n of the join plan[n] | plan[n+1] closest to recording time t (inside the removed gap = 0), or None."""
    best = None
    for n in range(len(plan) - 1):
        a, b = plan[n]["e"], plan[n + 1]["s"]
        d = 0.0 if a - 0.001 <= t <= b + 0.001 else min(abs(t - a), abs(t - b))
        if d <= within and (best is None or d < best[0]): best = (d, n)
    return None if best is None else best[1]


def onset(seg):
    """Recording time of the piece's first word (from "wt", else the first caption), or None."""
    wt = [x for w in seg.get("wt") or [] for x in (w or [])]
    if wt: return seg["s"] + max(0.0, min(wt))
    ev = seg.get("ev") or []
    return seg["s"] + ev[0][0] if ev else None


def silent_footage(A, B):
    """Seconds of footage after A's end that are still before B's first word, minus SPEECH_MARGIN: the most a J-cut
    into B can borrow before the mouth check (cuts.py and variants.py)."""
    return onset(B) - SPEECH_MARGIN - A["e"]


def gap_reasons(removed, a, b):
    """Reasons of the removals between a and b (recording time), from cuts.removals()."""
    out = set()
    for x, y, why, *_ in removed:
        if y > a + 0.005 and x < b - 0.005: out |= {w.strip() for w in why.split(",")}
    return out


def sentence_end(seg):
    """Does the last word spoken in the piece end a sentence? A caption line can cross a cut, and each piece's event
    carries the whole line: the piece's last word is the last of the line's words ("wt", one start per transcript
    word) that starts inside the piece. When the line goes on past the piece, that word is read from the text only
    if replace left the word count alone; otherwise (or with no "wt", an old plan) it is not a sentence end."""
    ev, wt = seg.get("ev") or [], seg.get("wt") or []
    if not ev or len(wt) != len(ev) or not wt[-1]: return False
    text, starts = ev[-1][2].split(), wt[-1]
    k = sum(1 for x in starts if x < seg["e"] - seg["s"])  # the line's words spoken in the piece
    if k == len(starts): return ev[-1][2].rstrip()[-1:] in ".?!"
    return 0 < k and len(text) == len(starts) and text[k - 1][-1:] in ".?!"


def check(plan, n, removed, fps, area="both", mouth=None):
    """Can the join plan[n] | plan[n+1] take a J-cut? -> (max_V, why). max_V None = no (why says so).
    max_V = the longest voice-before-picture the borrowed footage allows (silence, and the mouth when the camera
    moves). mouth(t0, t1) -> recording time the mouth first opens in [t0, t1], or None if it stays closed;
    mouth=None means it could not be measured, and a camera J-cut is then refused."""
    A, B = plan[n], plan[n + 1]
    bad = gap_refused(removed, A, B)
    if bad: return None, bad
    w = onset(B)
    if w is None: return None, "the next piece has no word"
    pre = w - B["s"]
    end = A["e"] + silent_footage(A, B)  # borrowed footage stays before B's first word
    why = "silence"
    if moves(area, "camera"):
        if mouth is None: return None, NO_MOUTH
        m, what = measure(mouth, A["e"], end)
        if m is not None and m < end: end, why = m, what
    after = plan[n + 2] if n + 2 < len(plan) else {}
    own = B["e"] - B["s"] - max(0.0, -transitions.lead(after))  # B's own picture, before its own L-cut if any
    lead = min(snap(end - A["e"], fps, math.floor), snap(own - MIN_PICTURE, fps, math.floor))
    v = round(lead - pre, 3)
    if v < MIN_V - 1e-6:
        return None, f"only {max(0.0, v):.2f} s of voice before picture fits ({why} {end - A['e']:.2f} s after the cut)"
    return v, why


def check_l(plan, n, removed, fps, area="both", mouth=None, kept=()):
    """Can the join plan[n] | plan[n+1] take an L-cut? -> (max_V, why), like check(). V = how long A's voice runs
    over B's picture, from A's last word end (kept, else A's end). The borrowed footage [B.s - lead, B.s] stays inside
    the removed gap (earlier is A's own footage, out of sync with A's voice) and, when the camera moves, after the
    last time the mouth is open in it: mouth(t0, t1, last=True) -> recording time the mouth was last seen open up to,
    or None if it stays closed."""
    A, B = plan[n], plan[n + 1]
    bad = gap_refused(removed, A, B)
    if bad: return None, bad
    post = A["e"] - last_word_end(plan, n, kept)  # silence A keeps after its last word
    start, why = A["e"], f"removed gap {B['s'] - A['e']:.2f} s"
    if moves(area, "camera"):
        if mouth is None: return None, NO_MOUTH
        m, what = measure(mouth, A["e"], B["s"], last=True)
        if m is not None and m > start:
            start, why = m, (f"mouth closed only {max(0.0, B['s'] - m):.2f} s before the cut" if what not in UNMEASURED
                             else f"{what} until {max(0.0, B['s'] - m):.2f} s before the cut")
    own = A["e"] - A["s"] - max(0.0, transitions.lead(A))  # A's own picture, after its own J-cut if any
    lead, keep = snap(B["s"] - start, fps, math.floor), snap(own - MIN_PICTURE, fps, math.floor)
    if keep < lead: lead, why = keep, f"the piece before keeps {MIN_PICTURE:g} s of its own picture"
    v = round(lead - post, 3)
    if v < MIN_V - 1e-6:
        return None, f"only {max(0.0, v):.2f} s of voice over the next picture fits ({why})"
    return v, why


def measure(mouth, t0, t1, last=False):
    """mouth_meter's answer -> (time, why) or (None, None). A meter returns a time (the mouth opens, a fake) or
    (time, why) (why = "mouth opens" or NO_FACE)."""
    r = mouth(t0, t1, last=True) if last else mouth(t0, t1)
    if r is None: return None, None
    return tuple(r) if isinstance(r, (tuple, list)) else (r, "mouth opens")


def scan(states, t0, t1, last=False, fps=MOUTH_FPS):
    """Per-frame mouth states from t0 (True open, False closed, None no face found, FACE_TURNED) -> mouth_meter's
    answer: the first frame not seen closed (its time) or, last=True, the last one (the end of that frame), with why;
    None if every frame shows a closed mouth. No face, or a turned one, is not a closed mouth: it is not measured."""
    bad = [i for i, x in enumerate(states) if x is not False]
    if not bad: return None
    i = bad[-1] if last else bad[0]
    why = NO_FACE if states[i] is None else FACE_TURNED if states[i] == FACE_TURNED else "mouth opens"
    return (min(t1, t0 + (i + 1) / fps) if last else t0 + i / fps), why


def gap_refused(removed, A, B):
    """Why the gap removed between A and B can't lend its footage, or None: the mouth moves under a filler or retake."""
    bad = gap_reasons(removed, A["e"], B["s"]) - SILENT
    return "the cut there removed " + ", ".join(sorted(bad)) + " (the mouth moves in that footage)" if bad else None


def last_word_end(plan, n, kept):
    """End (recording time) of the last kept word inside piece n; kept = [(start, end)] of the kept words (end: where
    its voice fades, engine.voice_ends; a voice the piece's end cuts ends there)."""
    A = plan[n]
    ends = [min(e, A["e"]) for st, e in kept if A["s"] - 0.02 <= st < A["e"]]
    return max(ends) if ends else A["e"]


def choose(plan, n, kept=(), scenes=(), pointing=()):
    """Area and length class for the join plan[n] | plan[n+1] when edit.json gives none -> (area, V wanted, why)."""
    A, B = plan[n], plan[n + 1]
    w = onset(B)
    if w is None: return "both", SHORT_V, "sentence end"  # no word in B (a trim's leftover): nothing points or waits
    first = [x.strip(".,;:!?\"'").lower() for e in (B.get("ev") or [])[:1] for x in e[2].split()[:POINT_WORDS]]
    area, why = "both", []
    if any(A["e"] - SCENE_PAD <= t <= w + SCENE_PAD for t in scenes) and set(first) & set(pointing):
        area = "camera"; why.append("slide changes and the next piece points at it: only the camera waits")
    gap = w - last_word_end(plan, n, kept)
    if gap >= TOPIC_GAP:
        why.insert(0, f"topic change ({gap:.1f} s without speech)"); return area, LONG_V, "; ".join(why)
    why.insert(0, "sentence end"); return area, SHORT_V, "; ".join(why)


def fallback(auto_v, vmax, limit, why):
    """choose()'s length against what the footage allows: LONG_V that doesn't fit falls back to SHORT_V."""
    if vmax >= auto_v - 1e-6 or auto_v <= SHORT_V: return auto_v, why
    return SHORT_V, why + f"; only {vmax:.2f} s fits for {LONG_V:g} s ({limit})"


class Kind:
    """What differs between the two split edits: the J-cut (picture after the voice) and the L-cut (before it)."""
    def __init__(self, key, name, sign, check, pad, pointing):
        self.key, self.name, self.sign, self.check, self.pad, self.pointing = key, name, sign, check, pad, pointing


# pad = silence between the cut and the voice the length is measured from (B's first word / A's last word).
# The pointing-at-the-slide rule is the J-cut's: an L-cut changes the screen before the voice, never after it.
JCUT = Kind("jcut", "J-cut", 1, lambda plan, n, removed, fps, area, mouth, kept: check(plan, n, removed, fps, area, mouth),
            lambda plan, n, kept: onset(plan[n + 1]) - plan[n + 1]["s"], True)
LCUT = Kind("lcut", "L-cut", -1, check_l, lambda plan, n, kept: plan[n]["e"] - last_word_end(plan, n, kept), False)


def split_name(c):
    """Name of the split edit into piece c ("J-cut", "L-cut"), or None."""
    lead = transitions.lead(c)
    return None if not lead else JCUT.name if lead > 0 else LCUT.name


def apply(plan, items, removed, fps, mouth=None, warnings=None, kept=(), scenes=(), pointing=(), kind=JCUT,
          slide=True):
    """edit.json "jcut" (or, kind=LCUT, "lcut") items -> "j": [lead, area] on the piece each join leads into (a
    negative lead for the L-cut). Returns [(n, V, area, why)]. Length and area the item leaves out are chosen by
    choose(). A join that already has a transition (a zoom change, a split edit placed before) is skipped. The
    spacing between split edits is skip_too_close()'s, once both kinds are placed. slide=False (a camera-only
    preset, preset.has_slide): the camera is the whole picture, so every area is "camera" and an item asking for
    "slide" (which would move nothing) is skipped."""
    warnings = [] if warnings is None else warnings
    pointing = pointing if kind.pointing and slide else ()
    done = []
    for it in items:
        t, v, area, note = parse(it)
        if not slide and area == "slide":
            warnings.append(f"{kind.key} at {t:.2f} s skipped: area \"slide\", and the preset has no slide panel "
                            f"(camera only): write \"camera\" or leave the area out"); continue
        n = nearest_join(plan, t)
        if n is None:
            warnings.append(f"{kind.key} at {t:.2f} s: no join within {JOIN_WITHIN:g} s"); continue
        if not sentence_end(plan[n]):
            warnings.append(f"{kind.key} at {t:.2f} s skipped: the piece before it does not end a sentence "
                            f"({transitions.article(kind.name)} reads as a new thought)"); continue
        other = transitions.at(timeline.Timeline(plan, fps)).get(n)
        if other:
            warnings.append(f"{kind.key} at {t:.2f} s skipped: the join already has "
                            f"{transitions.article(transitions.names(other))} (one "
                            f"transition per join; to keep the {kind.name}, drop it in edit.json)"); continue
        auto_area, auto_v, why = choose(plan, n, kept, scenes, pointing)
        area = (area or auto_area) if slide else "camera"
        vmax, limit = kind.check(plan, n, removed, fps, area, mouth, kept)
        if vmax is None:
            warnings.append(f"{kind.key} at {t:.2f} s (join {plan[n]['e']:.2f}|{plan[n + 1]['s']:.2f}) skipped: {limit}"); continue
        if v is None: v, why = fallback(auto_v, vmax, limit, why)
        else: why = "set in edit.json"
        if v > vmax + 1e-6:
            warnings.append(f"{kind.key} at {t:.2f} s: V {v:.2f} s shortened to {vmax:.2f} s ({limit})")
            v = vmax
        pad = kind.pad(plan, n, kept)
        lead = snap_lead(v, pad, vmax, fps)
        plan[n + 1]["j"] = [round(kind.sign * lead, 6), area]
        done.append((n, round(lead - pad, 3), area, why + (f"; {note}" if note else "")))
    return done


def skip_too_close(plan, fps, warnings, applied, l_applied):
    """The spacing rule, once every split edit is placed: walking the plan's J/L-cuts in final-video order, one
    too_close() to the last one kept is skipped (its "j" removed, the reason in warnings), whatever its kind: no
    craft rule ranks two split edits, so the later one goes and the author who wants it drops the earlier in
    edit.json. applied, l_applied = apply()'s results for the J-cuts and the L-cuts -> the same lists without the
    skipped joins. A split edit skipped here gives back footage the other checks counted as taken: the ones kept may
    be shorter than the footage now allows, never longer."""
    at = [j.sound for j in timeline.Timeline(plan, fps).joins()]  # final time of each join (no "j" moves it)
    last = None  # final-video time and join of the last split edit kept
    for t, n in [(at[n], n) for n in range(len(plan) - 1) if transitions.lead(plan[n + 1])]:
        if last is None or not too_close(t, last[0]): last = (t, n); continue
        warnings.append(f"{split_name(plan[n + 1])} at {t:.1f} s of the final video (join {plan[n]['e']:.2f}|"
                        f"{plan[n + 1]['s']:.2f}) skipped: {t - last[0]:.1f} s after the {split_name(plan[last[1] + 1])}"
                        f" at {last[0]:.1f} s (at most one J/L-cut every {MIN_SPACING:g} s, or the device shows; to "
                        f"keep it, drop the earlier one in edit.json)")
        del plan[n + 1]["j"]
    kept = lambda done: [it for it in done if transitions.lead(plan[it[0] + 1])]
    return kept(applied), kept(l_applied)


def same_join(plan, jitems, litems, warnings):
    """edit.json "jcut" and "lcut" items -> (jitems, litems) without the ones that ask for the same join. One
    transition per join, and no craft rule picks the J-cut or the L-cut: neither is applied, the reason goes in
    warnings (edit-plan.md) and the author keeps one of them in edit.json."""
    joins = lambda items: {nearest_join(plan, parse(it)[0]): parse(it)[0] for it in items}
    j, l = joins(jitems), joins(litems)
    both = (set(j) & set(l)) - {None}
    for n in sorted(both):
        warnings.append(f"jcut at {j[n]:.2f} s and lcut at {l[n]:.2f} s skipped: both on the join "
                        f"{plan[n]['e']:.2f}|{plan[n + 1]['s']:.2f} (one transition per join; keep one of them in "
                        f"edit.json)")
    keep = lambda items: [it for it in items if nearest_join(plan, parse(it)[0]) not in both]
    return keep(jitems), keep(litems)


def candidates(plan, removed, fps, mouth=None, kept=(), scenes=(), pointing=(), kind=JCUT, slide=True):
    """Joins that could take a J-cut (or, kind=LCUT, an L-cut), for edit-plan.md: [(n, recording time, V, area, why)]
    with the length and area choose() would pick, capped by the footage, at least MIN_SPACING s (final video) from
    any J/L-cut or other candidate: of candidates too close together, the one whose footage allows the longest V
    stays (the safest), the earlier one on a tie. slide=False (camera only): the area is "camera", as apply()'s."""
    pointing = pointing if kind.pointing and slide else ()
    out = []
    tl = timeline.Timeline(plan, fps)
    at = [j.sound for j in tl.joins()]  # final time of each join
    taken = [at[n] for n in range(len(plan) - 1) if "j" in plan[n + 1]]
    busy = transitions.at(tl)  # one transition per join: a join that has one takes no J/L-cut
    for n in range(len(plan) - 1):
        if "j" in plan[n + 1] or n in busy or not sentence_end(plan[n]): continue
        if any(too_close(at[n], x) for x in taken): continue
        area, v, why = choose(plan, n, kept, scenes, pointing)
        area = area if slide else "camera"
        vmax, limit = kind.check(plan, n, removed, fps, area, mouth, kept)
        if vmax is None: continue
        v, why = fallback(v, vmax, limit, why)
        out.append((vmax, n, (n, plan[n]["e"], round(min(v, vmax), 3), area, why)))
    picked = []
    for _, n, c in sorted(out, key=lambda x: (-x[0], x[1])):  # the most footage first; a tie: the earlier
        if any(too_close(at[n], x) for x in taken): continue
        picked.append(c); taken.append(at[n])
    return sorted(picked)


def face_tools(warnings, who, consequence):
    """MediaPipe's modules for a face meter -> (numpy, mediapipe, tasks.python, vision, vtk.face), or None (with
    "<who>: ... missing, <consequence>" in warnings) without MediaPipe or the face model."""
    import os
    try:
        import numpy as np, mediapipe as mp
        from mediapipe.tasks import python as mpt
        from mediapipe.tasks.python import vision
        from vtk import face
    except ImportError:
        if warnings is not None: warnings.append(f"{who}: MediaPipe missing, {consequence}")
        return None
    if not os.path.isfile(face.MODEL):
        if warnings is not None: warnings.append(f"{who}: face model missing ({face.MODEL}), {consequence}")
        return None
    return np, mp, mpt, vision, face


def face_reader(video, crop, tools, pose=False):
    """-> read(t0, t1): yields (recording time, FaceLandmarker result) for the camera crop at MOUTH_FPS between t0 and
    t1 (nothing when ffmpeg reads no frame). tools = face_tools(); pose=True also asks for the transformation matrix
    (face.pose). The one frame loop of the mouth meters (here, src/vtk/tails.py)."""
    from vtk import ff
    np, mp, mpt, vision, face = tools
    cw, ch, cx, cy = crop
    W = 480; H = int(ch * W / cw) // 2 * 2
    opts = vision.FaceLandmarkerOptions(base_options=mpt.BaseOptions(model_asset_path=face.MODEL),
                                        running_mode=vision.RunningMode.IMAGE, num_faces=1, output_face_blendshapes=True,
                                        output_facial_transformation_matrixes=pose)

    def read(t0, t1):
        try:
            raw = ff.run(["-ss", f"{t0:.3f}", "-t", f"{t1 - t0:.3f}", "-i", video,
                          "-vf", f"crop={cw}:{ch}:{cx}:{cy},scale={W}:{H},fps={MOUTH_FPS}",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], binary=True).stdout
        except ff.FFmpegError:
            return  # no frame read: nothing measured
        size = W * H * 3
        with vision.FaceLandmarker.create_from_options(opts) as lm:
            for i in range(len(raw) // size):
                img = np.frombuffer(raw[i * size:(i + 1) * size], np.uint8).reshape(H, W, 3)
                yield t0 + i / MOUTH_FPS, lm.detect(mp.Image(image_format=mp.ImageFormat.SRGB,
                                                             data=np.ascontiguousarray(img)))
    return read


def mouth_meter(video, crop, warnings=None):
    """-> mouth(t0, t1, last=False): (recording time, why) the mouth first opens (face.py's raw "mouth" > MOUTH_OPEN)
    in the camera crop between t0 and t1 or, with last=True, the time it was last seen open up to (the end of that
    frame); None if it stays closed. A frame with no face found, or turned TURNED or more, counts as open, why =
    NO_FACE or FACE_TURNED (scan()). Returns None (not measurable) without MediaPipe or the model."""
    tools = face_tools(warnings, "J/L-cut", "the mouth can't be checked (camera J/L-cuts refused)")
    if tools is None: return None
    face = tools[4]
    read = face_reader(video, crop, tools, pose=True)

    def mouth(t0, t1, last=False):
        if t1 - t0 < 1.0 / MOUTH_FPS: return None
        states = []
        for _, r in read(t0, t1):
            if not r.face_landmarks: states.append(None)  # turned away: not measured
            elif abs(face.pose(r.facial_transformation_matrixes[0])[0]) >= TURNED: states.append(FACE_TURNED)
            else:
                bs = {c.category_name: c.score for c in r.face_blendshapes[0]}
                states.append(face.penalties(bs)["mouth"] > MOUTH_OPEN)
            if states[-1] is not False and not last: break
        return scan(states, t0, t1, last)
    return mouth
