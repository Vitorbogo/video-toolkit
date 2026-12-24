#!/usr/bin/env python3
"""Derives a Short from one stretch of an edited long video (issue #115): a new video folder with the long video's
transcript and approved cuts, no new recording and no transcription.

  bin/py src/vtk/derive.py --name <long>                      # lists the kept sentences; writes nothing
  bin/py src/vtk/derive.py --name <long> --from A --to B      # checks one candidate; writes nothing
  bin/py src/vtk/derive.py --name <long> --from A --to B --create [--camera-only] [--n N] [--force]
  --video RECORDING.mov: the recording, when it is not where the parent's transcript.json says ("audio")

<long> is the parent: preset kind "long", its plan.json reviewed. Its folder is only read. Times are the original
recording's (s), as everywhere before the render.

List: each sentence the plan keeps, by chapter: recording a-b, final length, and its text with the parent's "replace"
applied. Candidates come from it: type a sentence's a as --from and a (later) sentence's b as --to.

Check: the final length, the first and last sentence, the pieces, the vertical framing (layout.reframe's notes) and
every refusal at once (exit code 1, nothing written). Craft rules, each one a refusal:
  - the parent is a long video, with a plan.json;
  - every chapter the range has words of is approved (edit.json "chapters") as it is now: its stamp is the one
    edit-plan.md gives. Its cuts are carried as they are;
  - the range starts on the first kept word of a sentence and ends on the last word of one (a Short that opens or
    stops mid-sentence sounds broken). A sentence ends at a kept word with . ? or !, as the J-cut rule reads it
    (jcut.sentence_end). The message gives the nearest bounds; where the transcript has no punctuation, how to add it;
  - the piece it opens or ends with keeps cuts.MIN_PIECE (a shorter one flickers, and cuts.py drops it, words and all);
  - it is no longer than a Short can be (presets/publish.json short_max_duration_s).
Over cuts.DEFAULT_MAX_DURATION is only a warning, as in cuts.py: the author may tighten the Short with its own cuts.

A camera-only Short (a camera-only parent, or --camera-only) is a narrow crop of the parent's camera_crop: the check
measures where the face is in it (measure_face(): MediaPipe, on frames of the pieces only) and layout.reframe places
the crop there. Without MediaPipe, its model, the recording or a face in it, the crop is centered and its line says why.

The words are the ones the plan captions, not the ones its pieces overlap: the end of a removed word glued to the next
one stays in a piece. An old plan with no word starts ("wt") falls back to the words with their middle in a piece.

The range used: a sentence's own bound, as the list prints it, is that sentence's. Any other: a kept word is in the
range when its middle is between A and B, so a bound typed anywhere in the pause, or
rounded, gives the same words. The range is then widened to what the parent keeps around them, and printed:
  - at a cut, to the piece's own edge, which holds the beat the author approved. At the start no more than OPENING s
    before the first word: a parent's long "intro" would open the Short on silence (cuts.FIRST_WORD_MAX);
  - inside a piece, where the next sentence follows without a cut: from engine.PRE_ROLL before the first word, and to
    engine.FADE_CAP after the last (the longest a voice runs on past the transcript's word end), never into the
    neighbour's word or its pre-roll.

Create: videos/<long>-short-<n>/, beside the parent's folder; n = the first free number, or --n. Four files:
  - edit.json: "derived" (src/vtk/derived.py: the parent, the range, the parent's pieces and words in it), and from the parent
    "author", "lang", "level", "replace", "palette", "punch": false, its "blur" items in the range or derived.BLUR_PAD s around it
    (sensitive data on screen: an "outro" or a J/L-cut the Short adds later can show a little more than the range), and
    its "jcut"/"lcut" items whose join is in the range. The rest stays behind, and is printed: cuts, trims and pauses
    are already in the pieces, the framing was judged on 16:9, the chapters and lengths are the long video's own;
  - preset.json: layout.reframe's (--camera-only: no screen, the camera fills the Short), plus the "audio" and
    "camera_filter" the parent's own preset.json sets: same recording, same voice, so voice.py is not run again;
  - transcript.json: the parent's, whole; transcript.txt: the range's sentences.
An existing folder is refused. --force with --n updates a Short already derived from this parent (a new range, or the
parent changed): what still is as it was carried ("derived" "carried") follows the parent, and the Short's own decisions
stay: its cut, trim, hook..., what it changed of the parent's and what it dropped. Only the blur boxes always come back.
They are printed, and so are the files made from the old cut. Its preset.json is kept as it is: move it away first to
have the Short framed again.

In code: sentences(words, plan, fps, replace) -> [Sentence]; check(parent, A, B) -> Candidate;
measure_face(video, crop, pieces) -> layout.Faces.
"""
import argparse, contextlib, copy, json, os, shlex, shutil, sys
from concurrent.futures import ThreadPoolExecutor
from typing import NamedTuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.join(ROOT, "src") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import caption_text, chapters, clock, cuts, derived, engine, jcut, layout, preset, timeline
from vtk import video as workspace

OPENING = 0.4    # s: most silence before the first word: cuts.FIRST_WORD_MAX less what the snaps to two frame rates add
MIN_WORD = 0.04  # s: room for a last word the transcript gives no length (a caption needs 0.01, on any frame grid)
WT_SLACK = 0.0006  # s: plan.json rounds word starts to 1 ms
FACE_FRAMES = 30  # most frames measured for the face: one every 2 s of a 60 s Short, about 2 s of work on an Apple M4
FACE_EVERY = 0.5  # s between two of them, at least
FACE_JOBS = 4     # frames read at once: each opens the recording and the model again (~0.16 s one by one)
CARRIED = ("author", "lang", "level", "replace", "palette")  # whole; "blur", "jcut", "lcut" and "punch": false, in part
SPLIT = ("jcut", "lcut")
# the parent's edit.json keys left behind -> why. A key in none of them is the long video's own too
SETTLED = ("cut", "keep", "trim", "pause", "intro", "outro", *cuts.PRESET_LISTS, "style", "pauses", "stutters",
           "retakes", "voiced_gaps")
FRAMING = ("zoom", "shots", "punch")
OWN = ("chapters", "max_duration", "hook", "burn_captions", "resolution")
MADE = ("sfx.json", "meta.json", workspace.THUMB, workspace.FINAL, "publish.md")  # what a Short's old cut leaves behind


class Kept(NamedTuple):
    word: dict
    piece: int   # index in the plan
    n: int       # index in the transcript
    at: float    # middle of its part in the piece


class Sentence(NamedTuple):
    first: int   # index of its first and last word in kept()'s list
    last: int
    a: float     # recording time to cut at, beats included
    b: float
    text: str    # as the captions show it


class Candidate(NamedTuple):
    a: float           # the range used; 0, 0 when it has no kept word
    b: float
    pieces: list       # timeline.excerpt's
    duration: float    # final s
    sentences: list    # those it has words of
    words: list        # derived.py's "words"
    refusals: list
    warnings: list


def kept(words, plan):
    """The words the plan keeps, in order: [Kept] (which ones: module docstring). "wt" has a word's start counted from
    its piece, 0 for one that starts before it, and repeats a caption that crosses a cut in both pieces."""
    exact, out = any(any(c.get("wt") or []) for c in plan), []
    for p, c in enumerate(plan):
        s, e = c["s"], c["e"]
        near = [(n, w, max(w["start"], s), min(max(w["end"], w["start"] + 0.02), e)) for n, w in enumerate(words)
                if w["start"] < e and w["end"] + 0.02 > s]
        if not exact:
            out += [Kept(w, p, n, (a + b) / 2) for n, w, a, b in near if s <= (w["start"] + w["end"]) / 2 < e]
            continue
        mine = []
        for (_, _, text), ws in zip(c["ev"], c.get("wt") or []):
            texts = text.split() if len(text.split()) == len(ws or []) else [""] * len(ws or [])
            for x, t in zip(ws or [], texts):
                if not -WT_SLACK <= x < e - s - WT_SLACK: continue
                here = [k for k in near if k not in mine and abs(k[2] - s - x) <= WT_SLACK]
                # a removed word can start there too: the one captioned has the caption's text, else more of it is heard
                if here: mine.append(max(here, key=lambda k: (k[1]["w"].lower() == t.lower(), k[3] - k[2])))
        out += [Kept(w, p, n, (a + b) / 2) for n, w, a, b in sorted(mine, key=lambda k: k[0])]
    return out


def runs(ks):
    """derived.py's "words" for the kept words ks."""
    out = []
    for i, k in enumerate(ks):
        if i and k.n == ks[i - 1].n + 1: out[-1][1] = k.n
        else: out.append([k.n, k.n])
    return out


def ends_sentence(ks, i):
    return i + 1 == len(ks) or ks[i].word["w"][-1:] in ".?!"


def bounds(ks, plan, fps, i, j):
    """(a, b): the recording range that holds the kept words i to j with their beats (module docstring)."""
    (w, p), (z, q) = ks[i][:2], ks[j][:2]
    end = max(z["end"], z["start"] + MIN_WORD)
    if i and ks[i - 1].piece == p:
        a = max(ks[i - 1].word["end"], w["start"] - engine.PRE_ROLL)
    else:
        a = max(plan[p]["s"], w["start"] - OPENING)
    if j + 1 < len(ks) and ks[j + 1].piece == q:
        b = max(end, min(ks[j + 1].word["start"] - engine.PRE_ROLL, z["end"] + engine.FADE_CAP))
    else:
        b = plan[q]["e"]
    return round(timeline.snap(a, fps), 6), round(timeline.snap(b, fps), 6)


def text_of(ks, replace):
    t = " ".join(k.word["w"] for k in ks)
    return caption_text.fix(t[:1].upper() + t[1:], replace)  # cuts.py's order: a "replace" can open it in lowercase


def sentences(words, plan, fps, replace=None):
    """The sentences the plan keeps: [Sentence], in order."""
    ks, out, start = kept(words, plan), [], 0
    for i in range(len(ks)):
        if ends_sentence(ks, i):
            out.append(Sentence(start, i, *bounds(ks, plan, fps, start, i), text_of(ks[start:i + 1], replace or {})))
            start = i + 1
    return out


def excerpt(plan, a, b, fps):
    """(the pieces in a-b, their final length in s); ([], 0) when they hold no whole frame. Without the parent's "j": it
    moves no length, and the Short's cuts.py places it again (longer than a piece the range clips, it would not fit)."""
    try:
        pieces = timeline.excerpt([{k: x for k, x in c.items() if k != "j"} for c in plan], a, b, fps)
        return pieces, timeline.Timeline(pieces, fps).duration
    except timeline.TimelineError:
        return [], 0.0


class Parent:
    """The long video, read once. Raises SystemExit on a folder or a file that can't be read."""

    def __init__(self, v):
        self.v = v.require()
        self.preset, self.edit = v.preset(), v.edit()
        self.fps = preset.fps(self.preset)
        self.refusals = []
        if preset.kind(self.preset) != "long":
            self.refusals.append(f"{v.name} is not a long video (its preset's \"kind\" is "
                                 f"\"{preset.kind(self.preset)}\"): a Short is derived from an edited horizontal video")
        self.plan = v.plan() if os.path.exists(v.path(workspace.PLAN)) else []
        if not self.plan:
            self.refusals.append(f"{v.name} has no reviewed cuts (plan.json): cut and review it first, cuts.py --name "
                                 f"{v.arg}")
        try: self.chapters = chapters.parse(self.edit.get("chapters"))
        except chapters.ChapterError as e: raise SystemExit(f"derive: {e}")
        self.words = v.transcript()["words"] if self.plan else []
        self.reviewed = None  # cuts.reviewed(); None without edit-plan.md
        if os.path.exists(v.path("edit-plan.md")):
            with open(v.path("edit-plan.md"), encoding="utf-8") as f: self.reviewed = cuts.reviewed(f.read())
        try: timeline.Timeline(self.plan, self.fps)
        except timeline.TimelineError as e: raise SystemExit(f"derive: {v.name}: {e}")
        self.kept = kept(self.words, self.plan)
        self.sentences = sentences(self.words, self.plan, self.fps, self.edit.get("replace"))


def quote(s, n=6):
    ws = s.text.split()
    return "\"" + " ".join(ws[:n]) + ("..." if len(ws) > n else "") + "\""


def unpunctuated(parent, s):
    """What to do about a sentence no one speaks (longer than a Short should be), or ""."""
    if excerpt(parent.plan, s.a, s.b, parent.fps)[1] <= cuts.DEFAULT_MAX_DURATION: return ""
    return (f". The transcript has no . ? or ! from {s.a:.2f} to {s.b:.2f}: add it to the last word of each sentence there "
            f"(its \"w\" in {parent.v.path(workspace.TRANSCRIPT)}, the times as they are) and list the sentences again")


def edge_refusals(parent, i, j):
    """Why the kept words i to j don't start and end with a sentence, each with the nearest bounds."""
    out, ss = [], parent.sentences
    n, m = (next(k for k, s in enumerate(ss) if s.first <= x <= s.last) for x in (i, j))
    word = lambda x: f"\"{parent.kept[x].word['w']}\" ({parent.kept[x].word['start']:.2f} s)"
    if ss[n].first != i:
        near = [f"{s.a:.2f} ({quote(s)})" for s in ss[n:n + 2]]
        out.append(f"the range starts inside a sentence, on {word(i)}: --from {' or '.join(near)}"
                   + unpunctuated(parent, ss[n]))
    if ss[m].last != j:
        near = [f"{s.b:.2f} (after {quote(s)})" for s in ss[max(0, m - 1):m + 1]]
        hint = unpunctuated(parent, ss[m]) if m != n or ss[n].first == i else ""  # said once per sentence
        out.append(f"the range ends inside a sentence, on {word(j)}: --to {' or '.join(near)}{hint}")
    return out


def check(parent, A, B):
    """The candidate A-B (recording s) of a Parent with a plan: a Candidate, every refusal in it."""
    refusals, warnings, plan, fps = list(parent.refusals), [], parent.plan, parent.fps
    if not A < B:
        return Candidate(0, 0, [], 0.0, [], [], refusals + [f"--from {A:g} is not before --to {B:g}"], [])
    at = lambda t, bound: next((s for s in parent.sentences if abs(bound(s) - t) < 0.0051), None)  # printed to 0.01 s
    first, last = at(A, lambda s: s.a), at(B, lambda s: s.b)
    inside = [n for n, k in enumerate(parent.kept) if (n >= first.first if first else A <= k.at)
              and (n <= last.last if last else k.at <= B)]
    if not inside:
        return Candidate(0, 0, [], 0.0, [], [], refusals + [f"the long video keeps no word between {A:g} and {B:g}: take the "
                                                        "bounds from the list (no --from and --to)"], [])
    i, j = inside[0], inside[-1]
    a, b = bounds(parent.kept, plan, fps, i, j)
    pieces, duration = excerpt(plan, a, b, fps)
    refusals += edge_refusals(parent, i, j)
    if not pieces: refusals.append(f"the range {a:.2f}-{b:.2f} holds no whole frame: take one more sentence")
    groups = parent.chapters and chapters.group([(parent.kept[k].word["start"],) for k in inside], parent.chapters)
    # by number, so the review file must have these chapters: one added, taken out or moved since covers other cuts
    fresh = parent.reviewed is not None and ([cuts.mmss(c.at) for c in parent.chapters[1:]]
                                             == [at for at, _ in parent.reviewed[1:]]) and bool(parent.reviewed)
    if parent.chapters and parent.reviewed is not None and not fresh:
        refusals.append("the chapters in edit.json are not the ones edit-plan.md reviewed: run cuts.py --force on "
                        f"{parent.v.name}, then review with the author the chapters it says are not approved")
    for n, (c, g) in enumerate(zip(parent.chapters, groups), 1):
        if not g: continue
        if not c.approved:
            refusals.append(f"chapter {n} (\"{c.title}\") is not approved: review its cuts with the author first (its "
                            "\"approved\" in edit.json)")
        elif fresh and parent.reviewed[n - 1][1] not in (None, c.approved):
            refusals.append(f"chapter {n} (\"{c.title}\") changed after its approval (edit-plan.md): review it again with "
                            "the author, then write its new \"approved\" in edit.json")
    if parent.chapters and parent.reviewed is None:
        warnings.append(f"no edit-plan.md in {parent.v.name}: whether a chapter changed after its approval is unknown")
    for c, where in ((pieces[0], "opens"), (pieces[-1], "ends")) if pieces else ():
        if c["e"] - c["s"] < cuts.MIN_PIECE - 1e-6:
            refusals.append(f"the range {where} on a piece of {c['e'] - c['s']:.2f} s ({c['s']:.2f}-{c['e']:.2f}): under "
                            f"{cuts.MIN_PIECE:g} s it flickers and cuts.py drops it. Take one more sentence there, or "
                            "leave this one out")
            if len(pieces) == 1: break
    limit = layout.short_max()
    if duration > limit:
        refusals.append(f"{duration:.1f} s long: a Short is at most {limit:g} s ({layout.PUBLISH})")
    elif duration > cuts.DEFAULT_MAX_DURATION:
        warnings.append(f"{duration:.0f} s long: above the {cuts.DEFAULT_MAX_DURATION} s a Short should stay under. Pick a "
                        "shorter range, or tighten it at review with the Short's own \"cut\"")
    if not parent.chapters:
        warnings.append("the long video has no chapters, so nothing here says its cuts were approved: make sure the "
                        "author reviewed its plan")
    return Candidate(a, b, pieces, duration, [s for s in parent.sentences if s.last >= i and s.first <= j],
                     runs(parent.kept[i:j + 1]), refusals, warnings)


def face_times(pieces):
    """The recording times to look for the face at: the first frame (the feed's opening image), then the middles of
    equal slices of the pieces laid end to end."""
    total = sum(c["e"] - c["s"] for c in pieces)
    n = max(1, min(FACE_FRAMES - 1, int(total / FACE_EVERY)))
    out, before = [], 0.0  # before: length of the pieces already passed
    for c in pieces:
        d = c["e"] - c["s"]
        while len(out) < n and (at := (len(out) + 0.5) * total / n - before) < d: out.append(c["s"] + at)
        before += d
    return [pieces[0]["s"], *out]


@contextlib.contextmanager
def quiet():
    """MediaPipe's C++ logs (some 90 lines a check) go straight to file descriptor 2 and take no setting: it points at
    nothing meanwhile. Python's errors still come out, after it."""
    sys.stderr.flush()
    saved, null = os.dup(2), os.open(os.devnull, os.O_WRONLY)
    try: os.dup2(null, 2); yield
    finally: os.dup2(saved, 2); os.close(saved); os.close(null)


def measure_face(video, crop, pieces):
    """Where the face is in the crop [w, h, x, y] of the recording, over the pieces: a layout.Faces."""
    if not video: return layout.Faces(why="transcript.json names no recording: pass --video")
    if not os.path.isfile(video): return layout.Faces(why=f"no recording at {video}: --video takes its path")
    missing = []
    tools = jcut.face_tools(missing, "face", "its place is unknown")
    if tools is None: return layout.Faces(why=missing[0])
    read = jcut.face_reader(video, crop, tools)
    with quiet(), ThreadPoolExecutor(FACE_JOBS) as pool:
        frames = [f[0] for f in pool.map(lambda t: list(read(t, t + 1 / jcut.MOUTH_FPS)), face_times(pieces)) if f]
    if not frames: return layout.Faces(why=f"no frame of {video} could be read")
    spans = []
    for t, r in frames:
        if r.face_landmarks:
            xs = [crop[2] + crop[0] * p.x for p in r.face_landmarks[0]]
            spans.append((t, min(xs), max(xs)))
    return layout.Faces(len(frames), tuple(spans), "" if spans else f"no face found in {len(frames)} frames")


def carry(edit, plan, cand):
    """What the Short takes from the parent's edit.json for the range of cand (a Candidate): a dict."""
    out = {k: edit[k] for k in CARRIED if k in edit}
    blur = [b for b in edit.get("blur", []) if b[0] < cand.b + derived.BLUR_PAD and b[1] > cand.a - derived.BLUR_PAD]
    if blur: out["blur"] = blur
    inside = {c["_i"] for c in cand.pieces}
    for k in SPLIT:  # by the join each one is at on the parent: near the edge, its time alone could mean another
        at = [(it, jcut.nearest_join(plan, jcut.parse(it)[0])) for it in edit.get(k, [])]
        items = [it for it, n in at if n is not None and {n, n + 1} <= inside]
        if items: out[k] = items
    if edit.get("punch") is False: out["punch"] = False
    return copy.deepcopy(out)


def left_behind(edit, carried):
    """One line on what the parent's edit.json has and the Short does not take, or None."""
    parts = []
    for keys, why in ((SETTLED, "settled in the approved pieces"), (FRAMING, "framing judged on 16:9"),
                      ([k for k in edit if k not in (*SETTLED, *FRAMING, *CARRIED, *SPLIT, "blur")],
                       "the long video's own")):
        if names := [k for k in keys if k in edit and k not in carried]: parts.append(f"{', '.join(names)} ({why})")
    for k in ("blur", *SPLIT):
        n = len(edit.get(k, [])) - len(carried.get(k, []))
        if n: parts.append(f"{k}: {n} of {len(edit[k])} (outside the range)")
    return "; ".join(parts) or None


def three_way(child, was, now):
    """Two dicts of the parent's (was: as carried, now) and the Short's: what the Short left as it was follows now."""
    out, none = {}, object()
    for k in dict.fromkeys((*now, *child)):
        c, w, n = (d.get(k, none) for d in (child, was, now))
        v = n if c == w else c
        if v is not none: out[k] = v
    return out


def merged(child, was, now):
    """--force: the Short's edit.json with the parent's keys brought up to date. was: what was carried last time; now:
    carry()'s."""
    lists = ("blur", *SPLIT)
    scalars = lambda d: {k: v for k, v in d.items() if k not in (*lists, "replace")}
    out = three_way(scalars(child), scalars(was), scalars(now))
    if r := three_way(*(d.get("replace", {}) for d in (child, was, now))): out["replace"] = r
    for k in lists:
        had, old, new = (d.get(k, []) for d in (child, was, now))
        items = ([x for x in had if x not in old or x in new]
                 + [x for x in new if x not in had and (k == "blur" or x not in old)])
        if items: out[k] = items
    return copy.deepcopy(out)


def decisions(edit, now):
    """The keys of a Short's edit.json that are not as the parent has them, for the author to check."""
    return [k if k in edit else f"{k} (dropped)" for k in dict.fromkeys((*edit, *now))
            if k != "derived" and edit.get(k) != now.get(k)]


def write(path, text):
    """Whole or not at all: a full disk must not leave half of the Short's decisions."""
    with open(path + ".tmp", "w", encoding="utf-8") as f: f.write(text)
    os.replace(path + ".tmp", path)


def write_json(path, obj):
    write(path, json.dumps(obj, ensure_ascii=False, indent=1) + "\n")


def folder(parent, n):
    """The Short's folder, a workspace.Video: number n, or the first free one."""
    at = lambda k: os.path.join(os.path.dirname(parent.v.dir), f"{parent.v.name}-short-{k}")
    if n is None:
        n = next(k for k in range(1, 10 ** 6) if not os.path.lexists(at(k)))
    return workspace.Video(at(n))


def folder_refusal(parent, child, force):
    """Why the Short can't be written in child's folder, or None."""
    if not os.path.lexists(child.dir): return None
    if not force:
        return (f"{child.name} already exists: leave --n out for the next free number, or --force to derive it again "
                "(it keeps its own decisions)")
    old = child.edit().get("derived") if os.path.exists(child.path(workspace.EDIT)) else None
    source = old.get("from") if isinstance(old, dict) else None
    try: same = isinstance(source, str) and workspace.Video(source).dir == parent.v.dir
    except ValueError: same = False
    return None if same else (f"{child.name} is not a Short derived from {parent.v.name} (its edit.json \"derived\"): "
                              "--force would overwrite another video")


def create(parent, cand, child, P):
    """Writes the four files -> the lines to print. P: layout.reframe's preset. A new folder that can't be finished is
    removed."""
    new = not os.path.lexists(child.dir)
    try: return fill(parent, cand, child, P)
    except BaseException:
        if new: shutil.rmtree(child.dir, ignore_errors=True)
        raise


def fill(parent, cand, child, P):
    """create()'s work. edit.json goes last: until then an old Short's is untouched."""
    v, lines = parent.v, []
    now = carry(parent.edit, parent.plan, cand)
    edit = dict(now)
    if os.path.exists(child.path(workspace.EDIT)):
        old = child.edit()
        try: was = derived.parse(old).carried
        except derived.DerivedError: was = {}  # its message says to run --force
        edit = merged(old, was, now)
        if own := decisions(edit, now): lines.append(f"kept as the Short has it: {', '.join(own)}")
        made = ["the hook"] * ("hook" in edit) + [f for f in MADE if os.path.exists(child.path(f))]
        if made: lines.append(f"made for the old cut, check or make again: {', '.join(made)}")
    edit = {"derived": {"from": v.arg, "range": [cand.a, cand.b], "pieces": [[c["s"], c["e"]] for c in cand.pieces],
                        "words": cand.words, "carried": now}, **{k: x for k, x in edit.items() if k != "derived"}}
    derived.parse(edit)
    own = workspace.load(v.path(layout.PRESET))
    child.ensure()
    if os.path.exists(child.path(layout.PRESET)):
        lines.append("preset.json kept, with the Short's own crops and look (the framing above is not applied): to frame "
                     "it again, move preset.json away and run this again")
    else:
        write_json(child.path(layout.PRESET),
                   {**P, **{k: own[k] for k in ("audio", "camera_filter") if k in own}})
    shutil.copyfile(v.path(workspace.TRANSCRIPT), child.path(workspace.TRANSCRIPT))
    rows = []
    for s in cand.sentences:
        ws = [k.word for k in parent.kept[s.first:s.last + 1]]
        rows.append(f"[{clock.stamp(ws[0]['start'])}-{clock.stamp(ws[-1]['end'])}] {' '.join(w['w'] for w in ws)}\n")
    write(child.path("transcript.txt"), "".join(rows))
    write_json(child.path(workspace.EDIT), edit)
    lines.append("carried: the approved pieces" + "".join(f", {k}" for k in now if k in edit))
    if left := left_behind(parent.edit, now): lines.append(f"not carried from edit.json: {left}")
    if rest := [k for k in own if k not in ("base", "canvas", "source", "audio", "camera_filter") and k[:1] != "_"]:
        lines.append(f"not carried from preset.json: {', '.join(rest)} (set for the 16:9 canvas)")
    return lines


def print_list(parent):
    row = lambda s: print(f"  {s.a:8.2f} - {s.b:8.2f}  {excerpt(parent.plan, s.a, s.b, parent.fps)[1]:5.1f} s  {s.text}")
    print(f"{parent.v.name}: {len(parent.sentences)} kept sentences (recording time, final length)")
    groups = parent.chapters and chapters.group([(parent.kept[s.first].word["start"], s) for s in parent.sentences],
                                                parent.chapters)
    for n, (c, g) in enumerate(zip(parent.chapters, groups), 1):
        print(f"\nChapter {n}: {c.title}" + ("" if c.approved else " (not approved: nothing can be derived from it yet)"))
        for _, s in g: row(s)
    if not parent.chapters:
        for s in parent.sentences: row(s)
    for s in parent.sentences:
        if hint := unpunctuated(parent, s): print(f"\nno sentence bounds in {s.a:.2f}-{s.b:.2f}{hint}")
    print("\nCheck a candidate: --from (a sentence's start) --to (a sentence's end). Nothing written.")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Derive a Short from one stretch of an edited long video.")
    ap.add_argument("--name", required=True, help="the long video's folder videos/<name>/ (only read)")
    ap.add_argument("--from", dest="a", type=float, metavar="A", help="start of the stretch, recording s")
    ap.add_argument("--to", dest="b", type=float, metavar="B", help="its end")
    ap.add_argument("--create", action="store_true", help="write the Short's folder, videos/<name>-short-<n>/")
    ap.add_argument("--camera-only", action="store_true", help="no screen in the Short: the camera fills it")
    ap.add_argument("--video", help="the recording (default: transcript.json's \"audio\")")
    ap.add_argument("--n", type=int, help="the Short's number (default: the first free one)")
    ap.add_argument("--force", action="store_true", help="with --n: derive an existing Short again")
    a = ap.parse_args(argv)
    if (a.a is None) != (a.b is None): ap.error("--from and --to go together")
    if a.a is None and (a.create or a.camera_only): ap.error("--create and --camera-only need --from and --to")
    if (a.n is not None or a.force) and not a.create: ap.error("--n and --force need --create")
    if a.force and a.n is None: ap.error("--force needs --n: which Short to derive again")
    if a.n is not None and a.n < 1: ap.error("--n counts from 1")
    parent = Parent(workspace.named(ap, a.name))
    refuse = lambda rs: SystemExit("derive: refused, nothing written:\n" + "\n".join(f"- {r}" for r in rs))
    if not parent.plan or (a.a is None and parent.refusals): raise refuse(parent.refusals)
    if a.a is None: return print_list(parent)

    cand, refusals = check(parent, a.a, a.b), []
    rec = a.video or parent.v.transcript().get("audio")
    if cand.sentences:
        first, last = cand.sentences[0], cand.sentences[-1]
        print(f"range {cand.a:.2f}-{cand.b:.2f} s of the recording (asked {a.a:g}-{a.b:g}): {cand.duration:.1f} s final, "
              f"{len(cand.pieces)} piece(s), {len(cand.sentences)} sentence(s)")
        print(f"  first: {first.text}\n  last:  {last.text}")
        alone, S = a.camera_only or not preset.has_slide(parent.preset), parent.preset.get("source") or {}
        gone = [k for k in ("camera_crop", *(() if alone else ("slide_crop",))) if not S.get(k)]
        if gone:
            refusals.append(f"{parent.v.name} has no {' and no '.join(gone)} (\"source\" in its preset.json): the "
                            "Short's framing comes from it")
        elif preset.kind(parent.preset) == "long":
            P, notes = layout.reframe(parent.preset, a.camera_only,
                                      measure_face(rec, S["camera_crop"], cand.pieces) if alone and cand.pieces else None)
            for line in notes: print(f"  {line}")
        for w in cand.warnings: print(f"  warning: {w}")
    child = folder(parent, a.n)
    if a.create and (why := folder_refusal(parent, child, a.force)): refusals.append(why)
    if refusals := cand.refusals + refusals: raise refuse(refusals)
    if not a.create:
        print("ok: add --create to write the Short. Nothing written.")
        return None
    lines = create(parent, cand, child, P)
    print(f"{child.dir}: edit.json, preset.json, transcript.json, transcript.txt")
    for line in lines: print(f"  {line}")
    redo = " --force" if os.path.exists(child.path(workspace.PLAN)) else ""
    print(f"next: bin/py src/vtk/cuts.py --video {shlex.quote(rec or 'RECORDING.mov')} --name {shlex.quote(child.arg)}{redo}")
    return child


if __name__ == "__main__":
    main()
