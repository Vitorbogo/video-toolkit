#!/usr/bin/env python3
"""A video's captions as a SubRip file, videos/<name>/captions.<lang>.srt, to upload as the video's subtitles. Built
from plan.json's caption text and word starts in final time (src/vtk/timeline.py): the words and times the burned-in
captions use, on the video render.py makes. A long video's final render writes it (render.py); for any other video,
a short included, run this on request.

    python3 src/vtk/srt.py --name <name> [--plan P] [--preset P]

In code: cues(plan, fps, lang_preset) -> [Cue]; problems(cues, joins) -> [str]; text(cues) -> the file's text;
write(v, plan, P) -> its path, raising SrtError (nothing written) when a cue breaks a rule below.

Craft rules (a caption file's; checked by problems(), and a cue that breaks one is refused, never written):
- at most MAX_LINES (2) lines of MAX_LINE (42) characters: what a subtitle line holds and is read at a glance;
- each cue stays MIN_CUE (1 s) to MAX_CUE (7 s) on screen: shorter can't be read, longer hangs past its speech;
- no cue straddles a join (where one piece's sound ends and the next begins: the picture jumps there), unless a
  piece's words can't stay MIN_CUE on screen inside it: then the floor wins and the cue carries them across that
  join, with under MIN_CUE on one side of it (a cue with MIN_CUE on both sides could have been two).
How the cues are chosen (cues()): every caption word goes in the piece its start falls in, and one search splits the
words into cues, ranked in this order: fewest cues that can't stay MIN_CUE before the next cue or the join; fewest
joins crossed; fewest breaks lang.break_cost forbids (between cues and between the two lines); fewest plan captions
run together in one cue; fewest cues; then balanced, weighed against the natural breaks (as caption_text.py). A cue
starts at its first word and ends when its last word does, held to MIN_CUE where there is room before the next cue
and the join (else it starts earlier, in the silence before it), cut at MAX_CUE. Lines: captions.wrap at MAX_LINE
characters. Times in whole milliseconds.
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
    """plan.json at fps -> [Cue], chosen as the docstring says. lang_preset: the spoken language's (lang.load), for
    the breaks; None: punctuation and balance only."""
    ws, bounds = words(plan, fps)
    n = len(ws)
    if not n:
        return []

    def earliest(i):  # where cue i..: may start: its piece's start, or the previous word's end in the same piece
        p = ws[i].piece
        return max(bounds[p], ws[i - 1].end if i and ws[i - 1].piece == p else bounds[p])

    def limit(i, j):  # where cue i..j-1 must end: the next word's start or its last piece's end
        return min(ws[j].start if j < n else bounds[-1], bounds[ws[j - 1].piece + 1])

    def cost(i, j):
        text = " ".join(w.text for w in ws[i:j])
        lines = captions.wrap(text, MAX_LINE, lang_preset)
        if j - i > 1 and (len(lines) > MAX_LINES or ws[j - 1].start - ws[i].start >= MAX_CUE):
            return None
        b = lng.break_cost(ws[j - 1].text, ws[j].text, lang_preset) if j < n else 0.0
        return (int(limit(i, j) - earliest(i) < MIN_CUE), ws[j - 1].piece - ws[i].piece,
                int(b >= lng.NEVER) + captions.forbidden_breaks(lines, lang_preset), ws[j - 1].caption - ws[i].caption,
                1, len(text) ** 2 + b * MAX_LINE ** 2 / 4)

    best = [((), 0)] + [(None, None)] * n  # (total cost, start of the last cue)
    for j in range(1, n + 1):
        for i in range(j - 1, -1, -1):
            if j - i > 1 and len(" ".join(w.text for w in ws[i:j])) > MAX_LINE * MAX_LINES + 1:
                break  # longer runs fit no better
            c = best[i][0] is not None and cost(i, j)
            if not c: continue
            tot = tuple(x + y for x, y in zip(best[i][0], c)) if best[i][0] else c
            if best[j][0] is None or tot < best[j][0]: best[j] = (tot, i)
    spans, j = [], n
    while j: spans.insert(0, (best[j][1], j)); j = best[j][1]

    out, prev = [], 0
    for i, j in spans:
        start, lim = ws[i].start, limit(i, j)
        end = min(lim, max(ws[j - 1].end, start + MIN_CUE), start + MAX_CUE)
        if end - start < MIN_CUE:  # into the silence before it
            start = max(prev, bounds[ws[i].piece], end - MIN_CUE)
        out.append(Cue(start, end, captions.wrap(" ".join(w.text for w in ws[i:j]), MAX_LINE, lang_preset)))
        prev = end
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
    fps = preset.fps(P)
    try:
        cs = cues(plan, fps, lng.load(code))
        tl = timeline.Timeline(plan, fps)
    except timeline.TimelineError as e:
        raise SrtError(f"srt: {e}")
    dest = path(v, code)
    bad = problems(cs, [round(tl.start(i) * 1000) for i in range(1, len(plan))])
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
