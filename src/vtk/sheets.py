#!/usr/bin/env python3
"""Two images of the rendered preview for the agent to look at before Review 2: the joins sheet (the frames on each
side of every join) and the overview (one frame per piece). They show what the cut looks like, which plan.json can't.

  bin/py src/vtk/sheets.py --name <name>                                 # videos/<name>/render_prev/final.mov
  bin/py src/vtk/sheets.py --name <name> --video videos/<name>/final.mp4  # the final instead

Output, in sheets/ next to the video read: joins-<id>-01of06.jpg... and overview-<id>-01of02.jpg..., in time order; it
prints each one with what is on it. <id> is that file's (its size and date): a page of an older render has another id,
and each run first deletes every page in the folder, so a run that is refused leaves none.

Joins sheet: one row per join, SIDE frames on each side of it, each with its frame number (from 0) and final time; the
first frame after a switch is outlined. The joins are src/vtk/timeline.py's, never detected. On a J/L-cut the sound
and the picture switch on different frames, and one of camera and slide may stay with the sound: the row then has one
line per switch, each named (sound, camera, slide), and between the two, when the lead has more frames than those
lines show, up to COLS of the rest evenly spaced. No join is left out: they go on as many pages as they need.
With render.py --panel the illustration runs on in final time: the slide does not change at a join, and a switch of the
slide alone is outlined with no change in the picture.
Overview: the middle frame of each piece's own picture (the stretch where camera and slide are both its own, else its
camera's), with the piece's number in plan.json, its final time and its recording time.
What they can't show: anything between the frames drawn (inside a piece, in the lead frames a row leaves out, or a view
change that is not on a join), the sound, or small text (a tile is a fraction of the frame).

Refused (exit): a video whose frame count is not the plan's (another plan, a chapter's preview), and one older than
plan.json (a re-cut of the same length would put every join on the wrong frame).
"""
import argparse, hashlib, os, re, sys, tempfile, time
from typing import NamedTuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.join(ROOT, "src") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import ff, preset, render, timeline
from vtk import video as workspace

DIR = "sheets"
PAGE_RE = re.compile(r"^(joins|overview)-[0-9a-f]{8}-\d+of\d+\.jpg$")
SIDE = 4            # frames drawn on each side of a switch
COLS = 2 * SIDE
MAX_W, MAX_H = 1960, 1900  # a page's: an agent's image reader scales down a larger one, and the labels blur
JOIN_TILE = (222, 346)      # the largest tile (w, h) of each sheet; the frame's shape decides which side limits
OVERVIEW_TILE = (470, 440)
FONT = os.path.join(ROOT, "assets", "fonts", "Poppins-Bold.ttf")
MARGIN, GAP, MIDDLE = 20, 12, 28  # px; MIDDLE: the gap at the switch, between the 4th and 5th tile
LABEL, HEAD, TITLE = 24, 42, 80   # px heights: a tile's label line, a row's heading, the page's heading
APART = 16          # px between a row's lines: closer, a label reads as the tile above's
BG, EDGE, TEXT, DIM, PICTURE, SOUND = "#16181D", "#4A505C", "#F2F2F2", "#A9AFBA", "#F5A623", "#4CC9F0"


class SheetError(Exception):
    """A video the sheets can't be drawn from: the message is for the author."""


class Mark(NamedTuple):
    join: int
    text: str           # what switches on that frame
    color: str


class Line(NamedTuple):
    frames: list        # COLS frame numbers, None where the video has no frame
    note: str = ""      # over the first tile, on the line between two switches only


class Row(NamedTuple):
    join: int
    heading: str
    lines: list         # [Line]
    cut: tuple          # recording time piece n ends and piece n + 1 starts


class Page(NamedTuple):
    path: str
    what: str           # "joins 0 to 4, recording 2.50 to 31.10 s", "pieces 0 to 31"
    tiles: list         # [(frame number, (x0, y0, x1, y1))]: where each frame is on the page


def stamp(t):
    ms = round(t * 1000)
    return f"{ms // 60000}:{ms // 1000 % 60:02d}.{ms % 1000:03d}"


def marks(tl, slide=True):
    """{frame: [Mark]}: every frame where a join switches the sound, the camera or the slide: the first frame after
    it. slide False: a camera-only preset, whose slide is not named."""
    out = {}
    for J in tl.joins():
        at = {"sound": J.sound, "camera": J.camera, **({"slide": J.slide} if slide else {})}
        frames = {k: round(t * tl.fps) for k, t in at.items()}
        for f in sorted(set(frames.values())):
            names = [k for k in at if frames[k] == f]
            text = "cut" if len(names) == len(at) else " + ".join(names)
            out.setdefault(f, []).append(Mark(J.n, text, SOUND if names == ["sound"] else PICTURE))
    return out


def lines(J, fps, total):
    """The Lines of join J's row: one centred on each switch and, between a J/L-cut's two, what those leave of the
    lead."""
    sound = round(J.sound * fps)
    a, b = sorted((sound, sound + J.lead_frames))
    around = lambda f: Line([x if 0 <= x < total else None for x in range(f - SIDE, f + SIDE)])
    if a == b: return [around(a)]
    rest = shown = range(a + SIDE, b - SIDE)
    if len(rest) > COLS: shown = [rest[round(k * (len(rest) - 1) / (COLS - 1))] for k in range(COLS)]
    between = Line([*shown] + [None] * (COLS - len(shown)), f"in between: {len(shown)} of {len(rest)} frames")
    return [around(a)] + ([between] if rest else []) + [around(b)]


def heading(J, tl, slide=True):
    a, b = tl.plan[J.n], tl.plan[J.n + 1]
    text = (f"join {J.n}: piece {J.n} | piece {J.n + 1}     final {stamp(J.sound)}     "
            f"recording {a['e']:.2f} | {b['s']:.2f} s")
    if J.lead_frames:
        k = abs(J.lead_frames)
        who = [w for w in (("camera", "slide") if slide else ("camera",)) if timeline.moves(J.area, w)]
        text += (f"     {'J' if J.lead_frames > 0 else 'L'}-cut: the {' and the '.join(who)} "
                 f"switch{'es' * (len(who) == 1)} {k} frame{'s' * (k > 1)} "
                 f"({k / tl.fps:.2f} s) {'after' if J.lead_frames > 0 else 'before'} the sound")
    return text


def join_rows(tl, slide=True):
    return [Row(J.n, heading(J, tl, slide), lines(J, tl.fps, sum(tl.frames)),
                (tl.plan[J.n]["e"], tl.plan[J.n + 1]["s"])) for J in tl.joins()]


def piece_frames(tl, slide=True):
    """[(frame, recording time)] of each piece: the middle of its own picture. slide False: a camera-only preset."""
    out = []
    for i in range(len(tl.plan)):
        camera = [c for c in tl.clips() if c.cam == i]
        own = [c for c in camera if c.sl == i or not slide] or camera  # either way one unbroken stretch
        f = (own[0].f0 + own[-1].f0 + own[-1].n) // 2
        out.append((f, own[0].cam_src + (f - own[0].f0) / tl.fps))
    return out


def fit(size, box):
    """size (w, h) scaled to the largest that fits box."""
    k = min(box[0] / size[0], box[1] / size[1])
    return max(2, round(size[0] * k)), max(2, round(size[1] * k))


def count(video):
    """The video's frames, from its packets (nothing is decoded)."""
    out = ff.run(["-i", video, "-map", "0:v:0", "-c", "copy", "-f", "framecrc", "-"]).stdout
    return sum(1 for x in out.splitlines() if x and not x.startswith("#"))


def any_of(terms):
    """The sum of ffmpeg expressions, in balanced brackets: ffmpeg refuses an expression nested more than about 100
    deep ("Cannot allocate memory"), and a+b+c+... nests one level per term."""
    if len(terms) == 1: return terms[0]
    k = len(terms) // 2
    return f"({any_of(terms[:k])}+{any_of(terms[k:])})"


def decode(video, frames, fps, size, out):
    """{frame number: PNG path in out} of the asked frames, scaled to size, in one pass over the video: a seek per
    join is slower and lands by time, not by number."""
    frames, runs = sorted(set(frames)), []
    for f in frames:
        if runs and f == runs[-1][1] + 1: runs[-1][1] = f
        else: runs.append([f, f])
    pick = any_of([f"between(n,{a},{b})" for a, b in runs])
    # the frames kept get consecutive times: left with their own, ffmpeg would fill the gaps with copies
    ff.run(["-i", video, "-map", "0:v:0", "-vf",
            f"select='{pick}',setpts=N/({fps:.6f}*TB),scale={size[0]}:{size[1]}:flags=area",
            "-r", f"{fps:.6f}", "-frames:v", str(len(frames)), os.path.join(out, "%06d.png")])
    paths = [os.path.join(out, f"{k:06d}.png") for k in range(1, len(frames) + 1)]
    if missing := [f for f, p in zip(frames, paths) if not os.path.exists(p)]:
        raise SheetError(f"sheets: {video}: frame {missing[0]} could not be decoded ({len(missing)} missing)")
    return dict(zip(frames, paths))


class Canvas:
    """One page being drawn: its heading, then tiles and text at the positions given."""

    def __init__(self, size, title, note):
        from PIL import Image, ImageDraw, ImageFont
        self.Image, self.fonts = Image, {s: ImageFont.truetype(FONT, s) for s in (18, 20, 26)}
        need = max(self.fonts[26].getlength(title), self.fonts[18].getlength(note)) + 2 * MARGIN
        self.img = Image.new("RGB", (max(size[0], round(need)), size[1]), BG)
        self.draw, self.tiles = ImageDraw.Draw(self.img), []
        self.text(MARGIN, 12, title, TEXT, 26)
        self.text(MARGIN, 46, note, DIM)

    def text(self, x, y, s, color, size=18):
        self.draw.text((x, y), s, fill=color, font=self.fonts[size])

    def tile(self, x, y, size, frame, png, color=None):
        with self.Image.open(png) as im:
            self.img.paste(im.convert("RGB").resize(size, self.Image.LANCZOS), (x, y))
        w, h = size
        edge = 5 if color else 1  # a thin one on every tile: a black border in the video would melt into the page
        self.draw.rectangle((x - edge, y - edge, x + w + edge - 1, y + h + edge - 1), outline=color or EDGE, width=edge)
        self.tiles.append((frame, (x, y, x + w, y + h)))

    def save(self, path, what):
        self.img.save(path, quality=90)
        return Page(path, what, self.tiles)


def paginate(heights, room):
    """Consecutive items of the given heights on pages of `room` px: [(first, last + 1)]."""
    out, used = [], room + 1
    for k, h in enumerate(heights):
        if used + h > room: out.append([k, k]); used = 0
        out[-1][1] = k + 1; used += h
    return out


def span(kind, a, b, total):
    here = f"{kind} {a}" if b - a == 1 else f"{kind}s {a} to {b - 1}"
    return here + (f" of 0 to {total - 1}" if b - a < total else "")


def draw_joins(rows, at, fps, size, pngs, note, path_of):
    tile = fit(size, JOIN_TILE)
    step = 2 * LABEL + tile[1] + 6
    height = lambda r: HEAD + (step + APART) * len(r.lines) - APART + 4
    parts, pages = paginate([height(r) for r in rows], MAX_H - TITLE - MARGIN), []
    for p, (a, b) in enumerate(parts, 1):
        what = span("join", a, b, len(rows))
        cv = Canvas((2 * MARGIN + COLS * tile[0] + (COLS - 2) * GAP + MIDDLE,
                     TITLE + sum(height(r) for r in rows[a:b]) + MARGIN),
                    f"{what}     page {p} of {len(parts)}",
                    note + "     outlined: the first frame after a switch (blue: only the sound)")
        y = TITLE
        for r in rows[a:b]:
            cv.draw.line((MARGIN, y, cv.img.width - MARGIN, y), fill=EDGE, width=2)
            cv.text(MARGIN, y + 4, r.heading, TEXT, 20)
            y += HEAD
            for line in r.lines:
                cv.text(MARGIN, y - 7, line.note, DIM)
                middle = 0 if line.note else MIDDLE - GAP  # the wide gap means "the switch is here"
                for col, f in enumerate(line.frames):
                    if f is None: continue
                    x = MARGIN + col * (tile[0] + GAP) + (middle if col >= SIDE else 0)
                    here = sorted(at.get(f, []), key=lambda m: m.join != r.join)  # this row's join first
                    cv.tile(x, y + LABEL, tile, f, pngs[f], here[0].color if here else None)
                    cv.text(x, y - 7, ", ".join(m.text if m.join == r.join else f"join {m.join}: {m.text}"
                                                for m in here), here[0].color if here else TEXT)
                    cv.text(x, y + LABEL + tile[1] + 5, f"{f}   {stamp(f / fps)}", here[0].color if here else DIM)
                y += step + APART
            y += 4 - APART
        pages.append(cv.save(path_of("joins", p, len(parts)),
                             f"{what}, recording {rows[a].cut[0]:.2f} to {rows[b - 1].cut[1]:.2f} s"))
    return pages


def draw_overview(shown, fps, size, pngs, note, path_of):
    tile = fit(size, OVERVIEW_TILE)
    step = tile[1] + 2 * LABEL + GAP
    cols = (MAX_W - 2 * MARGIN + GAP) // (tile[0] + GAP)
    per = cols * ((MAX_H - TITLE - MARGIN) // step)
    parts, pages = [(a, min(a + per, len(shown))) for a in range(0, len(shown), per)], []
    for p, (a, b) in enumerate(parts, 1):
        what = span("piece", a, b, len(shown))
        n = min(cols, len(shown))
        cv = Canvas((2 * MARGIN + n * (tile[0] + GAP) - GAP, TITLE + -(-(b - a) // n) * step + MARGIN),
                    f"{what}     page {p} of {len(parts)}", note)
        for k, (f, rec) in enumerate(shown[a:b]):
            x, y = MARGIN + k % n * (tile[0] + GAP), TITLE + k // n * step
            cv.tile(x, y, tile, f, pngs[f])
            cv.text(x, y + tile[1] + 3, f"piece {a + k}   {stamp(f / fps)}", TEXT)
            cv.text(x, y + tile[1] + LABEL, f"recording {rec:.2f} s", DIM)
        pages.append(cv.save(path_of("overview", p, len(parts)), what))
    return pages


def clear(folder):
    """Deletes the pages of folder, whichever video they describe."""
    for f in os.listdir(folder) if os.path.isdir(folder) else ():
        if PAGE_RE.match(f): os.remove(os.path.join(folder, f))


def make(video, plan, P):
    """Draws both sheets of video, plan (plan.json's list) rendered with preset P, into sheets/ next to it ->
    (joins pages, overview pages), lists of Page. Raises SheetError, timeline.TimelineError, ff.FFmpegError."""
    folder = os.path.join(os.path.dirname(os.path.abspath(video)), DIR)
    clear(folder)
    tl, st = timeline.Timeline(plan, preset.fps(P)), os.stat(video)
    total, got = sum(tl.frames), count(video)
    if got != total:
        raise SheetError(f"sheets: {video} has {got} frames and plan.json gives {total}: it was rendered from another "
                         "plan, or it is one chapter's preview. Render the whole preview again (render.py --preview)")
    key = hashlib.sha256(f"{st.st_size}:{st.st_mtime_ns}".encode()).hexdigest()[:8]
    note = (f"{os.path.join(os.path.basename(os.path.dirname(os.path.abspath(video))), os.path.basename(video))}, "
            f"written {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(st.st_mtime))}, id {key}     {tl.fps:g} fps")
    path_of = lambda kind, p, n: os.path.join(folder, f"{kind}-{key}-{p:02d}of{n:02d}.jpg")
    slide = preset.has_slide(P)
    rows, shown, p = join_rows(tl, slide), piece_frames(tl, slide), ff.probe(video)
    need = [f for r in rows for line in r.lines for f in line.frames if f is not None] + [f for f, _ in shown]
    os.makedirs(folder, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        pngs = decode(video, need, tl.fps, fit((p.w, p.h), OVERVIEW_TILE), tmp)
        return (draw_joins(rows, marks(tl, slide), tl.fps, (p.w, p.h), pngs, note, path_of),
                draw_overview(shown, tl.fps, (p.w, p.h), pngs, note, path_of))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--name", required=True, help="video folder videos/<name>/: its plan.json, preset.json and preview")
    ap.add_argument("--video", help="default: videos/<name>/render_prev/final.mov; the final works too")
    a = ap.parse_args(argv)
    v = workspace.fill(ap, a, {"video": lambda v: v.path(render.PREVIEW_RENDER["out"], "final.mov")}).require()
    clear(os.path.join(os.path.dirname(os.path.abspath(a.video)), DIR))
    if not os.path.exists(a.video):
        raise SystemExit(f"sheets: {a.video} not found: run render.py --name {v.arg} --video RECORDING.mov --preview")
    plan = v.plan()
    if os.path.getmtime(v.path(workspace.PLAN)) > os.path.getmtime(a.video):
        raise SystemExit(f"sheets: {a.video} is older than plan.json: its joins may have moved. Render it again first "
                         "(only the clips that changed are redone)")
    try:
        joins, overview = make(a.video, plan, v.preset())
    except (SheetError, timeline.TimelineError, ff.FFmpegError) as e:
        raise SystemExit(str(e))
    if not joins: print("joins: none (the plan has one piece)")
    for page in joins + overview: print(f"{page.what}: {page.path}")
    return joins, overview


if __name__ == "__main__":
    main()
