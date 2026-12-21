#!/usr/bin/env python3
"""A video's captions as a SubRip file, videos/<name>/captions.<lang>.srt, to upload as the video's subtitles. Built
from plan.json's caption text and word starts in final time (src/vtk/timeline.py): the words and times the burned-in
captions use, on the video render.py makes. A long video's final render writes it (render.py); for any other video,
a short included, run this on request.

    python3 src/vtk/srt.py --name <name> [--plan P] [--preset P]

In code: cues(plan, fps, lang_preset) -> [Cue]; problems(cues, joins) -> [str]; check(plan, fps, lang_preset) -> (the
cues, their problems), what cuts.py reports in edit-plan.md; text(cues) -> the file's text;
write(v, plan, P) -> its path, raising SrtError (nothing written) when a cue breaks a rule below.

Craft rules (a caption file's; checked by problems(), and a cue that breaks one is refused, never written):
- at most MAX_LINES (2) lines of MAX_LINE (42) characters: what a subtitle line holds and is read at a glance;
- each cue stays MIN_CUE (1 s) to MAX_CUE (7 s) on screen: shorter can't be read, longer hangs past its speech;
- no cue straddles a join (where one piece's sound ends and the next one's begins; captions follow the sound, so with
  a J/L-cut this is not where the picture switches), unless a piece's words can't stay MIN_CUE on screen inside it:
  then the floor wins and the cue carries them across that join, with under MIN_CUE on one side of it (a cue with
  MIN_CUE on both sides could have been two).
How the cues are chosen (cues()): every caption word goes in the piece its start falls in, and one search splits the
words into cues and places each one after the previous, ranked in this order: fewest rules above broken (as placed);
fewest joins crossed; fewest breaks lang.break_cost forbids (between cues and between the two lines); fewest plan
captions run together in one cue; fewest cues; then balanced, weighed against the natural breaks (as caption_text.py).
A cue starts at its first word and ends when its last word does. One shorter than MIN_CUE first starts earlier, in
the silence after the previous cue (not before its piece's start), and only then holds past its last word, up to the
next word and the join, since a held end takes the next cue's silence; it is cut at MAX_CUE. The search keeps, for
each word, every split that ends earlier than a better-ranked one, so when these placements allow cues that keep
every rule, it finds them. Lines: captions.wrap at MAX_LINE characters. Times in whole milliseconds.
"""
import argparse, os, sys
from typing import NamedTuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.join(ROOT, "src") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import captions, preset, timeline, video as workspace
from vtk import lang as lng

MAX_LINE, MAX_LINES = 42, 2      # characters per line, lines per cue
MIN_CUE, MAX_CUE = 1000, 7000    # ms on screen
FILE = "captions.{lang}.srt"     # in videos/<name>/


class SrtError(Exception):
    """A cue that breaks a caption-file rule, or a video whose language can't be told: the message is for the author."""


class Word(NamedTuple):
    start: int   # ms, final time
    end: int
    text: str
    piece: int
    caption: int  # index of its plan caption (a caption split across a join counts once)


class Cue(NamedTuple):
    start: int   # ms, final time
    end: int
    lines: list


def _captions(tl):
    """The timeline's captions with the parts of one caption that crosses a join (cuts.py writes it into both
    pieces, with the same text and word starts) put back together: [(x0, x1, text, wt)] in final time."""
    out = []
    for c in tl.captions():
        if out and c.text == out[-1][2] and c.piece == out[-1][4] + 1:
            j = tl.start(c.piece); x0, x1, text, wt, _ = out[-1]
            same = wt is None or c.wt is None or (len(wt) == len(c.wt) and all(abs(a - b) < 0.01 for a, b in zip(wt, c.wt)))
            if abs(x1 - j) < 1e-3 and abs(c.x0 - j) < 1e-3 and same:
                out[-1] = (x0, c.x1, text, wt or c.wt, c.piece); continue
        out.append((c.x0, c.x1, c.text, c.wt, c.piece))
    return [x[:4] for x in out]


def words(plan, fps):
    """plan.json -> ([Word] in order, [ms each piece starts, ..., the video's end])."""
    tl = timeline.Timeline(plan, fps)
    bounds = [round(tl.start(i) * 1000) for i in range(len(plan) + 1)]
    out = []
    for k, (x0, x1, text, wt) in enumerate(_captions(tl)):
        for a, b, w in captions.words([x0, x1, text], wt):
            a = round(a * 1000)
            p = max(i for i in range(len(plan)) if bounds[i] <= a)
            out.append(Word(a, max(a, min(round(b * 1000), bounds[p + 1])), w, p, k))
    return out, bounds


def cues(plan, fps, lang_preset=None):
    """plan.json at fps -> [Cue], chosen and placed as the docstring says. lang_preset: the spoken language's
    (lang.load), for the breaks; None: punctuation and balance only."""
    ws, bounds = words(plan, fps)
    n, joins = len(ws), bounds[1:-1]
    if not n:
        return []

    def place(i, j, prev):  # cue i..j-1 after a cue that ends at prev: (start, end), the earliest end the rules allow
        last, lim = ws[j - 1].end, min(ws[j].start if j < n else bounds[-1], bounds[ws[j - 1].piece + 1])
        start = min(ws[i].start, max(prev, bounds[ws[i].piece], last - MIN_CUE))
        return start, min(lim, max(last, start + MIN_CUE), start + MAX_CUE)

    def broken(lines, start, end):  # the rules problems() checks that this cue breaks
        return (int(len(lines) > MAX_LINES or any(len(x) > MAX_LINE for x in lines))
                + int(not MIN_CUE <= end - start <= MAX_CUE)
                + sum(start < x < end and min(x - start, end - x) >= MIN_CUE for x in joins))

    def cost(i, j, lines):  # the ranks after the broken rules, which depend on where the previous cue ends
        if j - i > 1 and (len(lines) > MAX_LINES or ws[j - 1].start - ws[i].start >= MAX_CUE):
            return None
        b = lng.break_cost(ws[j - 1].text, ws[j].text, lang_preset) if j < n else 0.0
        return (ws[j - 1].piece - ws[i].piece,
                int(b >= lng.NEVER) + captions.forbidden_breaks(lines, lang_preset), ws[j - 1].caption - ws[i].caption,
                1, len(" ".join(lines)) ** 2 + b * MAX_LINE ** 2 / 4)

    # front[j]: the splits of words 0..j-1 worth keeping, (total cost, end of the last cue, its start, i, index in
    # front[i]), each ending earlier than every better-ranked one: an earlier end never leaves the next cue less room
    front = [[((0,) * 6, 0, 0, None, None)]] + [[] for _ in range(n)]
    for j in range(1, n + 1):
        found = []
        for i in range(j - 1, -1, -1):
            text = " ".join(w.text for w in ws[i:j])
            if j - i > 1 and len(text) > MAX_LINE * MAX_LINES + 1:
                break  # longer runs fit no better
            lines = captions.wrap(text, MAX_LINE, lang_preset)
            c = cost(i, j, lines)
            if c is None: continue
            for k, (tot, prev, *_) in enumerate(front[i]):
                start, end = place(i, j, prev)
                found.append((tuple(x + y for x, y in zip(tot, (broken(lines, start, end),) + c)), end, start, i, k))
        for f in sorted(found, key=lambda f: f[:2]):
            if not front[j] or f[1] < front[j][-1][1]: front[j].append(f)
    out, j, k = [], n, 0
    while j:
        _, end, start, i, k = front[j][k]
        out.insert(0, Cue(start, end, captions.wrap(" ".join(w.text for w in ws[i:j]), MAX_LINE, lang_preset)))
        j = i
    return out


def stamp(ms):
    """ms -> SubRip's HH:MM:SS,mmm."""
    return "%02d:%02d:%02d,%03d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)


def problems(cs, joins):
    """The cues' broken rules (docstring), one message each; joins: the ms each piece after the first starts."""
    out, prev = [], 0
    for k, c in enumerate(cs, 1):
        at = f"cue {k} ({stamp(c.start)}, \"{' '.join(c.lines)[:40]}\")"
        if not c.lines or len(c.lines) > MAX_LINES or any(len(x) > MAX_LINE for x in c.lines):
            out.append(f"{at}: {len(c.lines)} line(s), the longest {max(map(len, c.lines), default=0)} characters "
                       f"(at most {MAX_LINES} of {MAX_LINE}): a word that long needs a \"replace\" in edit.json")
        d = c.end - c.start
        if not MIN_CUE <= d <= MAX_CUE:
            out.append(f"{at}: {d / 1000:.3f} s on screen, outside {MIN_CUE / 1000:g}-{MAX_CUE / 1000:g} s: its piece "
                       "is too short to hold it and the caption next to it too long to take it; lengthen the piece "
                       "(\"keep\") or remove the words (\"cut\") in edit.json")
        if c.start < prev:
            out.append(f"{at}: starts before the previous cue ends ({stamp(prev)})")
        for j in joins:
            if c.start < j < c.end and min(j - c.start, c.end - j) >= MIN_CUE:
                out.append(f"{at}: crosses the join at {stamp(j)} with {MIN_CUE / 1000:g} s or more on each side")
        prev = c.end
    return out


def check(plan, fps, lang_preset=None):
    """(cues(plan, ...), problems() of them at plan's joins). Raises timeline.TimelineError on a plan it can't time."""
    tl = timeline.Timeline(plan, fps)
    cs = cues(plan, fps, lang_preset)
    return cs, problems(cs, [round(tl.start(i) * 1000) for i in range(1, len(plan))])


def text(cs):
    """The cues as a SubRip file."""
    return "".join(f"{k}\n{stamp(c.start)} --> {stamp(c.end)}\n" + "\n".join(c.lines) + "\n\n"
                   for k, c in enumerate(cs, 1))


def path(v, lang):
    return v.path(FILE.format(lang=lang))


def write(v, plan=None, P=None):
    """Writes v's captions.<lang>.srt from plan (default plan.json) at P's canvas fps (default the video's preset);
    returns its path. Raises SrtError, nothing written and an older file renamed .stale, when a cue breaks a rule or
    the spoken language can't be told."""
    plan = v.plan() if plan is None else plan
    P = v.preset() if P is None else P
    try:
        code, _ = v.lang()
    except ValueError as e:
        raise SrtError(f"srt: the spoken language ({e}): set \"lang\" in edit.json")
    try:
        cs, bad = check(plan, preset.fps(P), lng.load(code))
    except timeline.TimelineError as e:
        raise SrtError(f"srt: {e}")
    dest = path(v, code)
    if bad:
        if os.path.exists(dest): os.replace(dest, dest + ".stale")
        raise SrtError(f"srt: {os.path.basename(dest)} not written, {len(bad)} cue(s) break a caption-file rule:\n  "
                       + "\n  ".join(bad))
    with open(dest + ".part", "w", encoding="utf-8", newline="\n") as f:
        f.write(text(cs))
    os.replace(dest + ".part", dest)
    return dest


def main(argv=None):
    ap = argparse.ArgumentParser(description="Writes videos/<name>/captions.<lang>.srt from plan.json")
    ap.add_argument("--name", required=True, help="video folder videos/<name>/")
    ap.add_argument("--plan", help="default: videos/<name>/plan.json")
    ap.add_argument("--preset", help=workspace.PRESET_HELP)
    a = ap.parse_args(argv)
    v = workspace.fill(ap, a, {"plan": workspace.PLAN, "preset": workspace.Video.preset_path})
    try:
        dest = write(v, workspace.load_plan(a.plan, v), preset.load(a.preset))
    except SrtError as e:
        raise SystemExit(str(e))
    print("ok:", dest)
    return dest


if __name__ == "__main__":
    main()
