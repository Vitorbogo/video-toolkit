#!/usr/bin/env python3
"""The palettes side by side on the author's own video, to pick one by looking: the same instant of it in each,
under the palette's name, in one image.

  bin/py src/vtk/palette_sheet.py --name <name>                                # videos/<name>/palettes/palettes.jpg
  bin/py src/vtk/palette_sheet.py --name <name> --at 12.5 --palettes graphite,light

Drawn in every palette the video's author can take (palette.names, in its order: the shipped ones, then their own), or
in --palettes'. An author whose brand.json sets colors gets one more cell, first: BRAND, the video with no palette.
--video: the recording, when it is not where transcript.json says ("audio"). A step the video's edit level skips is
skipped here too.

Each frame is render.render_plan's, at the preview's scale, from the reviewed plan.json: the colors are the render's. The
footage can differ: the punch-in's framing is left out, and in a J/L-cut's lead it is the piece whose sound plays, not
the one whose picture does.

The instant (--at: seconds of the final video, what the preview's player shows): one where a caption's word is being
spoken and the screen or the illustration is in view. With a hook, the opening, which shows it all in one frame. With an
illustration, the best() of TRIES instants, and the opening beside it when there is a hook.

Prints which palettes look the same on this video (alike): the dark ones do when no background is in view.

The illustration is not rendered: its stills are taken (HyperFrames snapshot) from a copy of the project recolored to each
palette (illustration.recolor). What the copy can't recolor (a page's own colors, a project with no brand.css) is drawn
as it is, and named on stderr. All the work is in a temporary folder: of the video's own only palettes/ is written.
"""
import argparse, contextlib, io, json, os, shutil, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.join(ROOT, "src") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import authors, brand as brand_mod, captions, color, ff, hook as hook_mod, illustration, levels, look, palette, preset, render, shots, timeline
from vtk import video as workspace

DIR, SHEET = "palettes", "palettes.jpg"
TRIES = 10  # instants of the illustration to choose from, one HyperFrames run: with 5, all could fall mid-animation
FRAMES = 6  # rendered from the instant on (fewer at a piece's end); the first is the one shown
HF_OWN = (".hyperframes", "snapshots", "renders", "node_modules")  # what HyperFrames leaves in a project, not its source
REST = 0.3  # s after a try, the second still that tells whether it moves
STILL, ACCENT = 1e-4, 5e-4  # shares of a still's pixels: moved by less, at rest; in the accent by more, on screen
BRAND = "your brand (no palette)"
WIDTH, GAP, LABEL = 1900, 40, 92  # px. An agent's image reader scales down a wider page
# PAGE: on white, a light palette looks dull
FONT, PAGE, EDGE, TEXT = os.path.join(ROOT, "assets", "fonts", "Poppins-Bold.ttf"), "#C4C4C4", "#9A9A9A", "#1A1A1A"


class Scene:
    """What every palette draws the same: the video, its plan and the instants."""

    def __init__(self, v, video):
        self.v, self.video, self.edit, self.plan = v, os.path.abspath(video), v.edit(), v.plan()
        P, self.level = v.preset(), levels.of_video(v)
        runs = lambda step: levels.runs(step, self.level)
        self.tl, self.lang = timeline.Timeline(self.plan, P["canvas"]["fps"]), render.caption_lang(v)
        self.burn = captions.burned(P, self.edit)
        self.hook = hook_mod.check(self.edit.get("hook") if runs("hook") else None, self.tl.frames[0] / self.tl.fps)
        self.illustrated = (runs("illustration") and preset.has_slide(P)
                            and os.path.exists(v.path("illustration", "index.html")))
        views = shots.views(P)
        items = shots.check(self.edit.get("shots"), ff.probe(video).duration, views, P)
        self.switches = views and shots.switches(self.tl, items, views["default"])[0]

    def view(self, f):
        """The view frame f of the final video is shown in; None on a preset without views."""
        return [view for at, view in self.switches if at <= f][-1] if self.switches else None

    def hooked(self, f):
        return self.hook is not None and f / self.tl.fps < self.hook["until"] - 1e-6

    def spoken(self):
        """[(frame, letters)]: the middle of each caption word, and its length; with no caption, of each piece, and 0."""
        mid = [((a + b) / 2, sum(map(str.isalpha, w))) for c in self.tl.captions()
               for a, b, w in captions.words((c.x0, c.x1, c.text), c.wt)]
        mid = mid or [((self.tl.start(i) + self.tl.start(i + 1)) / 2, 0) for i in range(len(self.plan))]
        return [(int(t * self.tl.fps), n) for t, n in mid]

    def instants(self):
        """(the opening's frame or None, the frames to choose the other from)."""
        # on a word of one or two letters the captions' accent hardly shows
        legible = lambda said: [f for f, n in said if n >= 3] or [f for f, _ in said]
        words = self.spoken()
        shown = legible([w for w in words if self.view(w[0]) != "camera"] or words)
        opening = None
        if self.hook:
            early = legible([w for w in words if self.hooked(w[0])])
            opening = early[len(early) // 2] if early else int(self.hook["until"] / 2 * self.tl.fps)
        n = min(TRIES, len(shown)) if self.illustrated else 1
        return opening, [shown[(2 * k + 1) * len(shown) // (2 * n)] for k in range(n)]

    def draw(self, colors, f, still, out):
        """Frame f of the final video in `colors`, still (a PNG or None) in the illustration's place: an RGB image."""
        from PIL import Image
        P, fps = colors.preset, self.tl.fps
        starts = [round(self.tl.start(i) * fps) for i in range(len(self.plan))]
        i = max(i for i, first in enumerate(starts) if first <= f)
        at = self.plan[i]["s"] + (f - starts[i]) / fps
        at = min(at, timeline.snap(self.plan[i]["e"] - 1 / fps, fps))  # off the grid, a whole frame may not be left
        # that piece alone (a sliver of the one beside it, off the frame grid, can't render), with every piece's blur
        piece = {**self.plan[i], "blur_rec": timeline.blur_boxes(self.plan)}
        plan = timeline.excerpt([piece], at, at + FRAMES / fps, fps)
        if self.switches: P = preset.merge(P, {"views": {"default": self.view(f)}})
        hook = {**self.hook, "until": timeline.Timeline(plan, fps).frames[0] / fps} if self.hooked(f) else None
        os.makedirs(out)
        panel = still and os.path.join(out, "panel.mp4")
        if still:
            ff.run(["-y", "-loop", "1", "-framerate", str(fps), "-i", still, "-frames:v", str(FRAMES), "-vf",
                    f"scale=out_color_matrix=bt709:out_range=limited:flags=accurate_rnd+full_chroma_int,format=yuv420p,"
                    f"{color.TAG}", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "4", panel])
        r = render.render_plan(plan, P, self.video, out, scale=render.PREVIEW_RENDER["scale"], crf="12", panel=panel,
                               lang=self.lang, hook=hook, brand=colors.brand, level=self.level, burn=self.burn, punch=False)
        p = ff.probe(r.final)
        return Image.frombytes("RGB", (p.w, p.h), ff.grab(r.final, 0, look.TO_RGB, (p.w, p.h)))


def recolored(v, name, folder):
    """A copy of the video's illustration in palette `name` (None: the author's brand), in folder (a stand-in for the video's own) -> (the project,
    [what kept its color, for the author])."""
    os.makedirs(folder)
    project = shutil.copytree(v.path("illustration"), os.path.join(folder, "illustration"), ignore=shutil.ignore_patterns(*HF_OWN))
    if os.path.exists(v.path("preset.json")): shutil.copy(v.path("preset.json"), folder)
    with open(os.path.join(folder, workspace.EDIT), "w", encoding="utf-8") as f:
        json.dump({**{k: x for k, x in v.edit().items() if k == "author"}, **({"palette": name} if name else {})}, f)
    said = io.StringIO()
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(said): illustration.recolor(folder)
    except SystemExit as e:
        return project, [f"warning: the illustration keeps its colors: {str(e.code).replace(folder, v.dir)}"]
    return project, said.getvalue().splitlines()


def stills(project, times, out):
    """The project's PNG at each of `times` (s, ascending), in order."""
    at = ",".join(f"{t:.4f}" for t in times)
    illustration.run_hf(["snapshot", "--at", at, "--no-end", "--output", out], cwd=project, quiet=True)
    return [os.path.join(out, p) for p in sorted(os.listdir(out)) if p.startswith("frame-")]


def pixels(im):
    import numpy as np
    return np.asarray(im.convert("RGB")).astype(int)


def best(tries, now, later, c):
    """The try (a frame) to show, from its still in the Colors c and the one REST later: among those at least a third
    as full as the fullest, one at rest if there is any, then one with the accent on screen if there is any, then the fullest."""
    import numpy as np
    from PIL import Image
    accents = [[int(x[i:i + 2], 16) for i in (1, 3, 5)]
               for x in (c.brand["colors"]["accent"], brand_mod.text_vars(c.brand, c.ground)["accent-text"])]
    full, rank = {}, {}
    for f, png, after in zip(tries, now, later):
        with Image.open(png) as im, Image.open(after) as im2: a, b = pixels(im), pixels(im2)
        full[f] = float((abs(a - np.median(a, axis=(0, 1))).max(2) > 24).mean())  # away from its commonest color
        rest = (abs(a - b).max(2) > 24).mean() < STILL
        rank[f] = (rest, any((abs(a - x).max(2) <= 12).mean() > ACCENT for x in accents), full[f])
    return max((f for f in tries if full[f] >= max(full.values()) / 3), key=rank.get)


def alike(a, b):
    """Two palettes' frames ([image] each) look the same: nothing changes, or only something thin between two dark colors
    does (the captions' outline, the pip's frame: under 48 levels). A background in view is more than that, even graphite's
    against black's (12 levels apart)."""
    for x, y in zip(a, b):
        d = abs(pixels(x) - pixels(y)).max(2)
        if (d > 48).mean() >= 0.001 or (d > 8).mean() >= 0.05: return False
    return True


def groups(cells):
    """[[name]]: the cells' names, those that all look alike together."""
    out = []
    for name, pics in cells:
        g = next((g for g in out if all(alike(pics, other) for _, other in g)), None)
        if g is None: out.append(g := [])
        g.append((name, pics))
    return [[name for name, _ in g] for g in out]


def frames(scene, colors, at=None):
    """[(palette, [image])] for each Colors, the frames shown, and the warnings: {line: [palette]}. at: a frame of the
    final video (None: chosen)."""
    names, pngs, kept, fps = [c.name or BRAND for c in colors], {}, {}, scene.tl.fps
    opening, tries = (None, [at]) if at is not None else scene.instants()
    main = opening if opening is not None and scene.view(opening) != "camera" else tries[0]
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(render.JOBS) as pool:
        folder = lambda i, *part: os.path.join(tmp, str(i), *part)
        if scene.illustrated:
            projects = []
            for i, c in enumerate(colors):
                project, lines = recolored(scene.v, c.name, folder(i))
                projects.append(project)
                for line in lines: kept.setdefault(line, []).append(names[i])
            later = [min(f + round(REST * fps), sum(scene.tl.frames) - 1) for f in tries]
            # the first palette's stills choose the instant for all
            wanted = [sorted({*tries, *([] if opening is None else [opening]), *(later if i == 0 and len(tries) > 1 else [])})
                      for i in range(len(colors))]
            shots_of = pool.map(lambda i: stills(projects[i], [f / fps for f in wanted[i]], folder(i, "stills")), range(len(colors)))
            pngs = {(i, f): png for i, got in enumerate(shots_of) for f, png in zip(wanted[i], got)}
            main = best(tries, *([pngs[0, f] for f in at_] for at_ in (tries, later)), colors[0]) if len(tries) > 1 else tries[0]
        shown = [main] if opening is None or scene.hooked(main) else [opening, main]
        jobs = [(i, f) for i in range(len(colors)) for f in shown]
        with contextlib.redirect_stdout(io.StringIO()):  # render_plan's progress
            drew = list(pool.map(lambda j: scene.draw(colors[j[0]], j[1], pngs.get(j), folder(j[0], f"at{j[1]}")), jobs))
    k = len(shown)
    return [(n, drew[i * k:i * k + k]) for i, n in enumerate(names)], shown, kept


def sheet(cells, path):
    """The image: the cells ((name, [frame])) in rows, each name over its frames, side by side when tall and stacked when
    wide -> [(name, (x0, y0, x1, y1))], where each frame is. Two cells a row, so that a phone's width still shows them;
    three tall ones when there are more than four."""
    from PIL import Image, ImageDraw, ImageFont
    (w, h), k = cells[0][1][0].size, len(cells[0][1])
    across, down = (1, k) if w > h else (k, 1)
    gap, near = GAP * (2 if k > 1 else 1), GAP // 4  # between palettes, between a palette's own frames
    cols = min(len(cells), 3 if h > w * across and len(cells) > 4 else 2)
    tw = min(w, (WIDTH - gap * (cols + 1) - near * (across - 1) * cols) // (cols * across))
    th = round(h * tw / w)
    cw, ch = (tw + near) * across - near, LABEL + (th + near) * down - near
    img = Image.new("RGB", (gap + cols * (cw + gap), -(-len(cells) // cols) * (ch + gap)), PAGE)
    d, font, boxes = ImageDraw.Draw(img), ImageFont.truetype(FONT, 56), []
    for i, (name, pics) in enumerate(cells):
        x, y = gap + i % cols * (cw + gap), i // cols * (ch + gap)
        size = min(56, int(56 * cw / font.getlength(name)))  # a long name shrinks to its cell
        d.text((x, y + LABEL - 26), name, fill=TEXT, font=font.font_variant(size=size), anchor="ls")
        for n, pic in enumerate(pics):
            px, py = x + n % across * (tw + near), y + LABEL + n // across * (th + near)
            img.paste(pic.resize((tw, th), Image.LANCZOS), (px, py))
            d.rectangle((px - 2, py - 2, px + tw + 1, py + th + 1), outline=EDGE, width=2)
            boxes.append((name, (px, py, px + tw, py + th)))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.save(path, quality=92)
    return boxes


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--name", required=True, help="video folder videos/<name>/, its plan.json reviewed")
    ap.add_argument("--video", help="the recording (default: transcript.json's \"audio\")")
    ap.add_argument("--at", type=float, help="another instant: seconds of the final video, as the preview's player shows")
    ap.add_argument("--palettes", help="only these palettes, comma-separated (default: all the author can take)")
    a = ap.parse_args(argv)
    v = workspace.fill(ap, a, {"video": lambda v: v.recording()}).require()
    author = authors.author_of(v)
    names = list(dict.fromkeys(a.palettes.split(","))) if a.palettes is not None else palette.names(author)
    if brand_mod.sets_colors(author): names.insert(0, None)
    colors = [palette.Colors(v.preset_path(), lambda: author, n, "the palette") for n in names]
    try:
        scene = Scene(v, a.video)
        if a.at is not None and not 0 <= a.at < scene.tl.duration:
            raise SystemExit(f"palette_sheet: --at {a.at:g} is outside the final video (0 to {scene.tl.duration:.2f} s)")
        cells, shown, kept = frames(scene, colors, None if a.at is None else int(a.at * scene.tl.fps + 1e-6))
    except (render.RenderError, ff.FFmpegError, ValueError) as e:
        raise SystemExit(f"palette_sheet: {e}")
    except (subprocess.CalledProcessError, FileNotFoundError) as e:
        raise SystemExit(f"palette_sheet: the illustration's stills: {e}\n{(getattr(e, 'stderr', '') or '')[-800:]}")
    names = [n for n, _ in cells]
    for line, who in kept.items(): print(line + ("" if who == names else f" ({', '.join(who)})"), file=sys.stderr)
    boxes = sheet(cells, v.path(DIR, SHEET))
    print(f"{', '.join(names)}, at {' and '.join(f'{f / scene.tl.fps:.1f}' for f in shown)} s of the final video "
          f"(another instant: --at): {v.path(DIR, SHEET)}")
    same = groups(cells)
    for g in same:
        if len(g) > 1: print(f"{', '.join(g[:-1])} and {g[-1]} look the same on this video" + (": nothing to choose" if len(same) == 1 else ""))
    return boxes


if __name__ == "__main__":
    main()
