"""Chapters of a long video (issue #110): the unit of the cut review, and the video's YouTube timestamps.

edit.json "chapters": [{"at": <recording s>, "title": "...", "approved": "<stamp>"}], in order of "at". The agent
proposes them from the transcript (topic shifts) and the author confirms them; "approved" is optional (below). Only a
long video (preset kind "long") reads them: a short keeps its single review.

Craft rules (YouTube's: with one broken it shows no chapters at all), checked in final time on the plan; refusal()
refuses the whole list, as YouTube does. The numbers are platform limits: presets/publish.json
limits.youtube.chapters, read by rules():
  - the first chapter starts at 0:00: its "at" at or before the first piece's start;
  - there are at least min_count (3);
  - each lasts at least min_seconds (10 s) of final video.

Obvious and doubtful cuts: a removal whose every reason is in OBVIOUS is accepted without review and listed collapsed
(a silence the style cut, a filler from presets/fillers-<lang>.json, a stutter, a retake a spoken cue confirmed); any
other reason (a hand "cut" or "trim", a piece too short to keep: words lost), or a retake the engine only guessed (two
sentences opening alike, the sentence before a cue sharing words with the restart: engine.GUESSED_RETAKE, the row's
"guessed"), makes it doubtful, shown in full.

Approval: a chapter's stamp is signature() of what its review shows: its removals and its possible retakes. Once the
author approves the chapter, its "approved" gets that stamp; it lives in edit.json, so it survives cuts.py --force. A
later change to the chapter's cuts, or a new possible retake in it, changes the stamp, and the chapter is up for review
again.

    chs = parse(edit.get("chapters"))  # [Chapter(at, title, approved)], [] when left out; ChapterError on a bad form
    tl = timeline.Timeline(plan, fps)
    final_time(tl, t)                  # recording time -> final time (removed footage: where the next piece starts)
    spans(chs, tl)                     # [Span(n, title, rec, final)]: what each chapter covers, both times
    refusal(chs, tl)                   # why the list breaks a craft rule above, or None
    stamps(chs, tl)                    # ["0:00 Title", ...]: the YouTube description's chapter lines
    group(rows, chs)                   # cuts.removals() rows -> one list per chapter
    obvious(why, guessed), signature(rows, retakes)
Pure but for rules(), which reads presets/publish.json: no ffmpeg.
"""
import functools, hashlib, json, math, os
from typing import NamedTuple, Optional

from vtk.timeline import snap

PUBLISH = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                       "presets", "publish.json")
OBVIOUS = ("silence", "filler", "stutter", "retake")  # cuts.removals() reasons accepted without review
KEYS = ("at", "title", "approved")


class ChapterError(ValueError):
    """edit.json "chapters" in a form cuts.py can't read, or a publish.json without the chapter rules: the message is
    for the author."""


class Chapter(NamedTuple):
    at: float                 # recording time it starts
    title: str
    approved: Optional[str]   # the stamp the author approved, or None


class Span(NamedTuple):
    n: int        # index in the list (chapter n + 1)
    title: str
    rec: tuple    # (a, b) recording time it covers: the first from 0, the last to the last piece's end
    final: tuple  # (a, b) final time: final[0] is its YouTube timestamp


def parse(items):
    """edit.json's "chapters" -> [Chapter], [] when left out (None). ChapterError: not a list, an item that is not
    {"at", "title", "approved"?}, an "at" that is not a time (s, >= 0) or not after the previous one, an empty title or
    one of more than one line (its YouTube line is "0:00 Title"). A title's runs of spaces become one space."""
    if items is None: return []
    if not isinstance(items, list):
        raise ChapterError(f"\"chapters\" in edit.json must be a list of {{\"at\", \"title\"}}, not {items!r}")
    out = []
    for k, it in enumerate(items, 1):
        if not isinstance(it, dict):
            raise ChapterError(f"chapter {k} in edit.json must be {{\"at\": s, \"title\": \"...\"}}, not {it!r}")
        extra = sorted(set(it) - set(KEYS))
        if extra: raise ChapterError(f"chapter {k} in edit.json: unknown key {', '.join(map(repr, extra))}")
        at, title, approved = it.get("at"), it.get("title"), it.get("approved")
        if isinstance(at, bool) or not isinstance(at, (int, float)) or at < 0:
            raise ChapterError(f"chapter {k} in edit.json: \"at\" must be a time in seconds (>= 0), not {at!r}")
        if not isinstance(title, str) or not title.strip():
            raise ChapterError(f"chapter {k} in edit.json: \"title\" must be a non-empty text, not {title!r}")
        if len(title.strip().splitlines()) > 1:
            raise ChapterError(f"chapter {k} in edit.json: \"title\" must be one line, not {title!r}")
        if approved is not None and not isinstance(approved, str):
            raise ChapterError(f"chapter {k} in edit.json: \"approved\" is the stamp edit-plan.md gives, not {approved!r}")
        if out and at <= out[-1].at:
            raise ChapterError(f"chapter {k} in edit.json starts at {at} s, not after chapter {k - 1} ({out[-1].at:g} s)")
        out.append(Chapter(float(at), " ".join(title.split()), approved))
    return out


def final_time(tl, t):
    """Recording time t -> final time on tl (a timeline.Timeline), on the frame grid. Inside a piece: where its sound
    plays it; in removed footage (or before the first piece): where the next piece starts; past the last piece: the
    end of the video."""
    for i, c in enumerate(tl.plan):
        if t < c["s"]: return tl.start(i)
        if t < c["e"]: return min(tl.start(i) + snap(t - c["s"], tl.fps), tl.start(i + 1))
    return tl.duration


def spans(chs, tl):
    """What each chapter covers: recording time from its "at" to the next one's (the first from 0, the last to the
    last piece's end), and the same in final time (the first from 0:00, the last to the end of the video). A
    chapter's own preview is timeline.excerpt(plan, *span.rec, fps); its YouTube timestamp is span.final[0]."""
    if not chs: return []
    bounds = [0.0] + [c.at for c in chs[1:]] + [max(tl.plan[-1]["e"], chs[-1].at)]
    return [Span(n, c.title, (a, b), (final_time(tl, a) if n else 0.0, final_time(tl, b)))
            for n, (c, a, b) in enumerate(zip(chs, bounds, bounds[1:]))]


@functools.lru_cache(maxsize=None)
def _rules(path):
    with open(path, encoding="utf-8") as f: P = json.load(f)
    try: return P["limits"]["youtube"]["chapters"]
    except (KeyError, TypeError):
        raise ChapterError(f"{path} has no limits.youtube.chapters {{\"min_count\", \"min_seconds\"}}: the chapter "
                           "rules can't be checked") from None


def rules(path=None):
    """YouTube's chapter limits {"min_count", "min_seconds"}: presets/publish.json limits.youtube.chapters (path:
    PUBLISH when None). ChapterError when the file has none."""
    return _rules(path or PUBLISH)


def refusal(chs, tl, limits=None):
    """Why the chapters break the craft rules (module docstring), every broken one, for edit-plan.md and publish.md, or
    None when they keep them all. limits: rules() when None."""
    limits, out = limits or rules(), []
    least, shortest = limits["min_count"], limits["min_seconds"]
    if len(chs) < least:
        out.append(f"{len(chs)} chapter(s): YouTube needs at least {least}")
    first = final_time(tl, chs[0].at) if chs else 0.0
    if first > 0:
        out.append(f"the first chapter (\"{chs[0].title}\") starts at {first:.1f} s of final video: YouTube needs it "
                   f"at 0:00 (its \"at\" at or before {tl.plan[0]['s']:.2f} s, where the first piece starts)")
    short = [f"chapter {s.n + 1} (\"{s.title}\") lasts {s.final[1] - s.final[0]:.1f} s" for s in spans(chs, tl)
             if s.final[1] - s.final[0] < shortest - 1e-6]
    if short:
        out.append("; ".join(short) + f": YouTube needs at least {shortest:g} s each (merge it into a neighbour or "
                   "move its start)")
    return "; ".join(out) or None


def clock(t):
    """Final time t as a YouTube timestamp: m:ss, h:mm:ss from an hour, whole seconds rounded down (a chapter at
    95.6 s is 1:35: never past its start, and two starts rounded down stay min_seconds apart when refusal() passed)."""
    t = math.floor(t + 1e-6)
    h, m, s = t // 3600, t // 60 % 60, t % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def stamps(chs, tl):
    """The chapters as YouTube description lines, "0:00 Title", at each one's final start (spans()). Only for chapters
    refusal() passed: YouTube would show none of a refused list."""
    return [f"{clock(s.final[0])} {s.title}" for s in spans(chs, tl)]


def group(rows, chs):
    """cuts.removals() rows [(start, end, why, words)] -> one list per chapter, by where each removal starts (the
    first chapter takes everything before the second one)."""
    out = [[] for _ in chs]
    for r in rows:
        n = max([k for k, c in enumerate(chs) if k == 0 or c.at <= r[0]], default=0)
        out[n].append(r)
    return out


def obvious(why, guessed=False):
    """Is a removal with these reasons (cuts.Removal's why, "filler, silence") accepted without review? Not when it
    removes a retake the engine guessed (cuts.Removal's guessed), though it shows as "retake"."""
    return not guessed and all(r in OBVIOUS for r in why.split(", "))


def signature(rows, retakes=()):
    """The approval stamp of a chapter's review: 8 hex digits that change when any of its cuts (cuts.Removal) or
    possible retakes (mark()'s [(t, take, restart)]) changes."""
    key = json.dumps([[[round(a, 2), round(b, 2), why] for a, b, why, *_ in rows],
                      [[round(t, 2), a, b] for t, a, b in retakes]])
    return hashlib.sha1(key.encode()).hexdigest()[:8]
