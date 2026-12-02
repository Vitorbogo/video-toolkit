"""The timeline of a plan: final time, the picture timeline and plan rebasing, computed once by one rule (issue #24).

Terms (GLOSSARY.md, "Timeline"): recording time (plan.json's s/e, edit.json, the transcript), final time (seconds of
the finished video: sfx.json, the illustration, `sfx.py marks`), piece (one plan.json item), join (where one piece's
sound ends and the next begins), lead (how much later than the join the picture switches, in whole frames; negative
is an L-cut), borrowed footage (recording the picture shows that no piece's sound covers), clip (one stretch of the
picture timeline, rendered as one file).

    t = Timeline(plan, fps)        # validates once: raises TimelineError (a ValueError; .piece = the piece or None)
    t.frames, t.duration           # frames of each piece, final duration (s)
    t.start(i)                     # final time piece i's sound starts
    t.joins()                      # [Join(n, sound, camera, slide, area, lead_frames)]: final time of each switch
    t.captions()                   # [Caption(piece, x0, x1, text, wt)] in final time, inside the own piece
    t.captions_in(t0, t1)          # final window -> (ev, wt) relative to t0 (a render clip's captions)
    t.clips()                      # [Clip(f0, n, cam, sl, cam_src, sl_src)]: the picture timeline
    t.picture_extent(i)            # (a, b) recording time piece i's picture covers, borrowed footage included
    t.blur_in(r0, d)               # recording window -> blur boxes relative to r0, from every piece
    blur_boxes(plan)               # every blur box in recording time ("blur_rec"; an old plan's "blur" converted)
    excerpt(plan, t0, t1, fps)     # the plan clipped to a recording range snapped to the frame grid
    snap(t, fps, how=round)        # the one frame rule

Rules: a piece is frames[i] = round((e - s) * fps) frames, at least one; start(i) = sum(frames[:i]) / fps (final time
is always on the frame grid, also for an old plan off it); a lead is round(j[0] * fps) frames; the clips cover
[0, total frames) with no gap or overlap; the picture switches of each area strictly increase. Captions and word
starts follow the sound; an event past its piece's frames (old plans) is clamped to them. Pure: no ffmpeg, no files.
A "j" without an area moves "both": the split edit's plain form, the neutral default (why: src/vtk/jcut.py).

Blur (issue #32): a piece's "blur_rec" = [[t0, t1, x, y, w, h]] in recording time, unclipped, as edit.json writes
it; any piece may carry a box (cuts.py puts it on the piece whose picture is nearest), blur_in reads them all. Nothing
rebases it: a J-cut or an excerpt made later still finds every box. An old plan's "blur" (relative to its piece's s)
is read by moving it by s; cuts.py --force rewrites it as "blur_rec".
"""
import copy
from typing import NamedTuple, Optional

AREAS = ("both", "slide", "camera")  # what a split edit moves (jcut.py)


class TimelineError(ValueError):
    """A plan whose timeline can't be built: the message is for the author, `piece` is the piece at fault (or None).
    The CLIs (render.py, sfx.py, variants.py, cuts.py) turn it into their exit message."""

    def __init__(self, msg, piece=None):
        super().__init__(msg)
        self.piece = piece


class Join(NamedTuple):
    n: int              # the join plan[n] | plan[n + 1]
    sound: float        # final time the sound cuts
    camera: float       # final time the camera switches
    slide: float        # final time the slide switches
    area: Optional[str]  # the split edit's area, None without one
    lead_frames: int    # picture switch minus sound cut, in frames: > 0 J-cut, < 0 L-cut

    @property
    def picture(self):
        """Final time the picture visibly switches: the camera's, unless only the slide moves."""
        return self.slide if self.area == "slide" else self.camera


class Caption(NamedTuple):
    piece: int
    x0: float           # final time
    x1: float
    text: str
    wt: Optional[list]  # final time of each word start, or None


class Clip(NamedTuple):
    f0: int             # first frame in the final video
    n: int              # frames
    cam: int            # piece the camera comes from
    sl: int             # piece the slide comes from
    cam_src: float      # recording time the camera shows at f0
    sl_src: float       # recording time the slide shows at f0


def snap(t, fps, how=round):
    """t seconds on the frame grid (round, math.floor or math.ceil), without floating point noise."""
    return how(round(t * fps, 6)) / fps


def moves(area, which):
    """Does `area` move the camera ("camera") or the slide ("slide")?"""
    return area == "both" or area == which


def blur_boxes(plan):
    """Every blur box of the plan in recording time, [t0, t1, x, y, w, h], in plan order, deduplicated: each piece's
    "blur_rec" as it is, an old plan's piece-relative "blur" moved by the piece's s."""
    out = []
    for c in plan:
        for b in c.get("blur_rec") or []:
            box = [float(b[0]), float(b[1])] + list(b[2:6])
            if box not in out: out.append(box)
        for b in c.get("blur") or []:
            box = [round(c["s"] + b[0], 6), round(c["s"] + b[1], 6)] + list(b[2:6])
            if box not in out: out.append(box)
    return out


def _frames(c, fps, n):
    s, e = float(c["s"]), float(c["e"])
    if e <= s:
        raise TimelineError(f"piece {n} with end ({e:g}) <= start ({s:g}). Fix plan.json.", n)
    k = round((e - s) * fps)
    if k < 1:
        raise TimelineError(f"piece {n} too short ({e - s:.3f} s, less than 1 frame at {fps:g} fps).", n)
    return k


class Timeline:
    def __init__(self, plan, fps):
        """plan.json's list at fps frames per second. Raises TimelineError: a piece with e <= s or under one frame,
        a lead that leaves a piece (or the one before) no picture."""
        self.fps = fps
        self._plan = copy.deepcopy(list(plan))
        self.frames = tuple(_frames(c, fps, n) for n, c in enumerate(self._plan))
        F = [0]
        for q in self.frames: F.append(F[-1] + q)
        self._F = F
        self.duration = F[-1] / fps
        sw, joins = {"cam": [0], "sl": [0]}, []
        for i in range(1, len(self._plan)):
            j = self._plan[i].get("j")
            k = round(float(j[0]) * fps) if j else 0
            area = (j[1] if len(j) > 1 else "both") if j else None
            for key, which in (("cam", "camera"), ("sl", "slide")):
                p = F[i] + (k if j and moves(area, which) else 0)
                if not sw[key][-1] < p < F[i + 1]:
                    kind = "J-cut" if k > 0 else "L-cut"
                    raise TimelineError(f"piece {i}: {kind} lead {j} leaves no picture for it or the piece before.", i)
                sw[key].append(p)
            joins.append(Join(i - 1, F[i] / fps, sw["cam"][-1] / fps, sw["sl"][-1] / fps, area, k if j else 0))
        self._joins = joins
        cuts = sorted(set(sw["cam"]) | set(sw["sl"]) | {F[-1]})
        owner = lambda key, p: max(i for i, x in enumerate(sw[key]) if x <= p)
        self._blur = blur_boxes(self._plan)
        self._clips = []
        for p, q in zip(cuts, cuts[1:]):
            cam, sl = owner("cam", p), owner("sl", p)
            self._clips.append(Clip(p, q - p, cam, sl, self._source(cam, p), self._source(sl, p)))

    @property
    def plan(self):
        """The pieces this timeline was built from (its own copy: read, don't change)."""
        return self._plan

    def _source(self, i, f0):
        """Recording time shown at final frame f0 by piece i's picture (it runs on past the piece's own ends)."""
        return round(self._plan[i]["s"] + (f0 - self._F[i]) / self.fps, 6)

    def start(self, i):
        """Final time piece i's sound starts (i = len(plan): the end of the video)."""
        return self._F[i] / self.fps

    def joins(self):
        return list(self._joins)

    def clips(self):
        return list(self._clips)

    def captions(self):
        """Every caption event in final time, kept inside its own piece's frames (an old plan's event may end past
        them by a fraction of a frame)."""
        out = []
        for i, (c, q) in enumerate(zip(self._plan, self.frames)):
            t, d, wts = self.start(i), q / self.fps, c.get("wt") or []
            for k, e in enumerate(c.get("ev", [])):
                x0, x1 = max(0.0, e[0]), min(d, e[1])
                if x1 - x0 < 1e-6: continue
                out.append(Caption(i, t + x0, t + x1, e[2], [t + x for x in wts[k]] if k < len(wts) and wts[k] else None))
        return out

    def captions_in(self, t0, t1):
        """The events that fall in the final window [t0, t1], relative to t0: (ev, wt) for a render clip."""
        ev, wt = [], []
        for c in self.captions():
            if c.x1 <= t0 + 1e-6 or c.x0 >= t1 - 1e-6: continue
            ev.append([round(max(c.x0, t0) - t0, 4), round(min(c.x1, t1) - t0, 4), c.text])
            wt.append([round(x - t0, 4) for x in c.wt] if c.wt else None)
        return ev, wt

    def picture_extent(self, i):
        """(a, b): the recording time piece i's picture covers, camera or slide, borrowed footage included."""
        spans = [(src, round(src + c.n / self.fps, 6)) for c in self._clips
                 for who, src in ((c.cam, c.cam_src), (c.sl, c.sl_src)) if who == i]
        return min(a for a, _ in spans), max(b for _, b in spans)

    def blur_in(self, r0, d):
        """Blur boxes of the recording window [r0, r0 + d], relative to r0 and clipped to it, from every piece (a box
        may sit in footage another piece borrows), deduplicated."""
        out = []
        for a, z, *rect in self._blur:
            box = [round(max(0.0, a - r0), 3), round(min(d, z - r0), 3)] + rect
            if min(z, r0 + d) - max(a, r0) > 0.001 and box not in out: out.append(box)
        return out


def excerpt(plan, t0, t1, fps):
    """The plan's pieces clipped to the recording range [t0, t1], both snapped to the frame grid (they move at most
    half a frame; the excerpt then renders exactly like the same stretch of the full plan). Captions and word starts
    are rebased on each piece's new start. Blur stays in recording time ("blur_rec", an old plan's "blur" converted):
    each piece keeps its boxes that touch the range, and those of pieces outside the range go on the first piece, so
    over any window inside the range blur_in reads what it reads on the full plan. Each piece keeps "_i" = its index
    in the full plan. The first piece loses its "j" (the join before it is not in the excerpt). Raises TimelineError
    when no piece falls in the range."""
    t0, t1 = snap(t0, fps), snap(t1, fps)
    inside = lambda c: [b for b in blur_boxes([c]) if min(b[1], t1) - max(b[0], t0) > 1e-6]
    out, stray = [], []  # stray: boxes of pieces outside the range
    for i, c in enumerate(plan):
        s, e = max(c["s"], t0), min(c["e"], t1)
        if e - s < 1e-6:
            stray += inside(c)
            continue
        sh, d = s - c["s"], e - s
        x = {k: copy.deepcopy(v) for k, v in c.items() if k not in ("ev", "wt", "blur", "blur_rec")}
        x.update(s=round(s, 6), e=round(e, 6), _i=i)
        ev, wt, wts = [], [], c.get("wt") or []
        for k, (x0, x1, text) in enumerate(c.get("ev") or []):
            a, b = max(0.0, x0 - sh), min(d, x1 - sh)
            if b - a < 1e-6: continue
            ev.append([round(a, 4), round(b, 4), text])
            w = wts[k] if k < len(wts) else None
            wt.append([round(y - sh, 4) for y in w] if w else None)
        x["ev"] = ev
        if c.get("wt") is not None: x["wt"] = wt
        if boxes := inside(c): x["blur_rec"] = boxes
        out.append(x)
    if not out:
        raise TimelineError(f"no piece of the plan in {t0:g}-{t1:g} s of the recording")
    out[0].pop("j", None)
    if stray:  # blur_in reads every piece's boxes: the first piece can carry them
        out[0].setdefault("blur_rec", []).extend(stray)
    return out
