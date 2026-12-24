#!/usr/bin/env python3
"""The palettes side by side on the author's own video, to pick one by looking: the same instant of it in each,
under the palette's name, in one image.

  bin/py src/vtk/palette_sheet.py --name <name>                                # videos/<name>/palettes/palettes.jpg
  bin/py src/vtk/palette_sheet.py --name <name> --at 12.5 --palettes graphite,light

Drawn in every palette the video's author can take (palette.names, in its order: the shipped ones, then their own), or
in --palettes'. --video: the recording, when it is not where transcript.json says ("audio"). Each frame is
render.render_plan's, at the preview's scale, from the reviewed plan.json: what the picked palette will look like. The one
difference is the punch-in's framing, left out. A step the video's edit level skips is skipped here too.

The instant (--at: seconds of the final video, what the preview's player shows): one where a caption's word is being
spoken and the screen or the illustration is in view. With a hook, the opening, which shows it all in one frame. With an
illustration, the fullest of TRIES instants, and the opening beside it when there is a hook.

The illustration is not rendered: its stills are taken (HyperFrames snapshot) from a copy of the project recolored to each
palette (illustration.recolor). What the copy can't recolor (a page's own colors, a project with no brand.css) is drawn
as it is, and named on stderr. All the work is in a temporary folder: of the video's own only palettes/ is written.
Says so when the palettes draw the same picture (a long video whose screen fills the frame, with nothing burned in).
"""
import argparse, contextlib, io, json, os, shutil, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.join(ROOT, "src") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import authors, captions, color, ff, hook as hook_mod, illustration, levels, look, palette, preset, render, shots, timeline
from vtk import video as workspace

DIR, SHEET = "palettes", "palettes.jpg"
TRIES = 5   # instants of the illustration to choose from: one HyperFrames run takes them all, about 2 s, as it does one
FRAMES = 6  # rendered from the instant on; the first is the one shown
HF_OWN = (".hyperframes", "snapshots", "renders", "node_modules")  # what HyperFrames leaves in a project, not its source
WIDTH, GAP, LABEL = 1900, 40, 92  # px. An agent's image reader scales down a wider page
FONT, PAGE, EDGE, TEXT = os.path.join(ROOT, "assets", "fonts", "Poppins-Bold.ttf"), "#FFFFFF", "#9A9A9A", "#1A1A1A"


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
        """The frame in the middle of each caption word; with no caption, of each piece."""
        mid = [(a + b) / 2 for c in self.tl.captions() for a, b, _ in captions.words((c.x0, c.x1, c.text), c.wt)]
        mid = mid or [(self.tl.start(i) + self.tl.start(i + 1)) / 2 for i in range(len(self.plan))]
        return [int(t * self.tl.fps) for t in mid]

    def instants(self):
        """(the opening's frame or None, the frames to choose the other from)."""
        words = self.spoken()
        shown = [f for f in words if self.view(f) != "camera"] or words
        opening = None
        if self.hook:
            early = [f for f in words if self.hooked(f)]
            opening = early[len(early) // 2] if early else int(self.hook["until"] / 2 * self.tl.fps)
        n = min(TRIES, len(shown)) if self.illustrated else 1
        return opening, [shown[(2 * k + 1) * len(shown) // (2 * n)] for k in range(n)]

    def draw(self, colors, f, still, out):
        """Frame f of the final video in `colors`, still (a PNG or None) in the illustration's place: an RGB image."""
        from PIL import Image
        P, fps = colors.preset, self.tl.fps
        starts = [round(self.tl.start(i) * fps) for i in range(len(self.plan))]
        i = max(i for i, first in enumerate(starts) if first <= f)
        k = max(0, min(f - starts[i], self.tl.frames[i] - FRAMES))  # the piece's last frames: a little earlier
        at = self.plan[i]["s"] + k / fps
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
    """A copy of the video's illustration in palette `name`, in folder (a stand-in for the video's own) -> (the project,
    [what kept its color, for the author])."""
    os.makedirs(folder)
    project = shutil.copytree(v.path("illustration"), os.path.join(folder, "illustration"), ignore=shutil.ignore_patterns(*HF_OWN))
    if os.path.exists(v.path("preset.json")): shutil.copy(v.path("preset.json"), folder)
    with open(os.path.join(folder, workspace.EDIT), "w", encoding="utf-8") as f:
        json.dump({"palette": name, **{k: x for k, x in v.edit().items() if k == "author"}}, f)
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


def drawn(png):
    """How much of a still has something drawn: the share of its pixels away from its commonest color."""
    import numpy as np
    from PIL import Image
    with Image.open(png) as im: a = np.asarray(im.convert("RGB")).astype(int)
    return float((abs(a - np.median(a, axis=(0, 1))).max(2) > 24).mean())


def frames(scene, colors, at=None):
    """[(palette, [image])] for each Colors, the frames shown, and the warnings: {line: [palette]}. at: a frame of the
    final video (None: chosen)."""
    names, pngs, kept = [c.name for c in colors], {}, {}
    opening, tries = (None, [at]) if at is not None else scene.instants()
    main = opening if opening is not None and scene.view(opening) != "camera" else tries[0]
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(render.JOBS) as pool:
        if scene.illustrated:
            projects = []
            for n in names:
                project, lines = recolored(scene.v, n, os.path.join(tmp, n))
                projects.append(project)
                for line in lines: kept.setdefault(line, []).append(n)
            wanted = sorted({*tries, *([] if opening is None else [opening])})
            shots_of = list(pool.map(lambda n, p: stills(p, [f / scene.tl.fps for f in wanted], os.path.join(tmp, n, "stills")),
                                     names, projects))
            pngs = {(n, f): png for n, got in zip(names, shots_of) for f, png in zip(wanted, got)}
            main = max(tries, key=lambda f: drawn(pngs[names[0], f]))
        shown = [main] if opening is None or scene.hooked(main) else [opening, main]
        jobs = [(c, f) for c in colors for f in shown]
        with contextlib.redirect_stdout(io.StringIO()):  # render_plan's progress
            drew = list(pool.map(lambda j: scene.draw(*j, pngs.get((j[0].name, j[1])), os.path.join(tmp, j[0].name, f"at{j[1]}")), jobs))
    k = len(shown)
    return [(n, drew[i * k:i * k + k]) for i, n in enumerate(names)], shown, kept


def sheet(cells, path):
    """The image: the cells ((name, [frame])) in rows, each name over its frames -> [(name, (x0, y0, x1, y1))], where
    each frame is. Two cells a row, so that a phone's width still shows them; three tall ones when there are more than four."""
    from PIL import Image, ImageDraw, ImageFont
    (w, h), k = cells[0][1][0].size, len(cells[0][1])
    cols = min(len(cells), 3 if h > w * k and len(cells) > 4 else 2)
    tw = min(w, (WIDTH - GAP * (cols + 1) - GAP // 4 * (k - 1) * cols) // (cols * k))
    th, cell = round(h * tw / w), tw * k + GAP // 4 * (k - 1)
    img = Image.new("RGB", (GAP + cols * (cell + GAP), -(-len(cells) // cols) * (LABEL + th + GAP)), PAGE)
    d, font, boxes = ImageDraw.Draw(img), ImageFont.truetype(FONT, 56), []
    for i, (name, pics) in enumerate(cells):
        x, y = GAP + i % cols * (cell + GAP), i // cols * (LABEL + th + GAP)
        size = min(56, int(56 * cell / font.getlength(name)))  # a long name of the author's own shrinks to its cell
        d.text((x, y + LABEL - 26), name, fill=TEXT, font=font.font_variant(size=size), anchor="ls")
        for pic in pics:
            img.paste(pic.resize((tw, th), Image.LANCZOS), (x, y + LABEL))
            d.rectangle((x - 2, y + LABEL - 2, x + tw + 1, y + LABEL + th + 1), outline=EDGE, width=2)
            boxes.append((name, (x, y + LABEL, x + tw, y + LABEL + th)))
            x += tw + GAP // 4
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.save(path, quality=92)
    return boxes


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--name", required=True, help="video folder videos/<name>/, its plan.json reviewed")
    ap.add_argument("--video", help="the recording (default: transcript.json's \"audio\")")
    ap.add_argument("--at", type=float, help="another instant: seconds of the final video, as the preview's player shows")
    ap.add_argument("--palettes", help="only these, comma-separated (default: all the author can take)")
    a = ap.parse_args(argv)
    v = workspace.fill(ap, a, {"video": lambda v: v.recording()}).require()
    author = authors.author_of(v)
    names = list(dict.fromkeys(a.palettes.split(","))) if a.palettes is not None else palette.names(author)
    colors = [palette.of(v.preset_path(), author, n) for n in names]
    try:
        scene = Scene(v, a.video)
        if a.at is not None and not 0 <= a.at < scene.tl.duration:
            raise SystemExit(f"palette_sheet: --at {a.at:g} is outside the final video (0 to {scene.tl.duration:.2f} s)")
        cells, shown, kept = frames(scene, colors, None if a.at is None else int(a.at * scene.tl.fps + 1e-6))
    except (render.RenderError, ff.FFmpegError, ValueError) as e:
        raise SystemExit(f"palette_sheet: {e}")
    except (subprocess.CalledProcessError, FileNotFoundError) as e:
        raise SystemExit(f"palette_sheet: the illustration's stills: {e}\n{(getattr(e, 'stderr', '') or '')[-800:]}")
    for line, who in kept.items(): print(line + ("" if who == names else f" ({', '.join(who)})"), file=sys.stderr)
    boxes = sheet(cells, v.path(DIR, SHEET))
    print(f"{', '.join(names)}, at {' and '.join(f'{f / scene.tl.fps:.1f}' for f in shown)} s of the final video "
          f"(another instant: --at): {v.path(DIR, SHEET)}")
    if len(cells) > 1 and all([p.tobytes() for p in pics] == [p.tobytes() for p in cells[0][1]] for _, pics in cells):
        print("the same picture in every palette: here nothing of it shows (no background in view, no captions burned in, "
              "no hook, no illustration), so there is nothing to choose on this video")
    return boxes


if __name__ == "__main__":
    main()
