"""palette_sheet.py: the same instant of a video in every palette, through the real render, the video's files left as they were.

    bin/test tests.test_palette_sheet
"""
import contextlib, hashlib, io, os, re, shutil, sys, tempfile, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media
from media import dump
from vtk import authors, ff, illustration, look, palette, palette_sheet, render, video

SAND = {"ground": "#F0E6D0", "surface": "#FFFDF8", "line": "#D8CBB0", "ink": "#201810", "muted": "#5A4A38",
        "accent": "#C0392B", "success": "#1F7A45", "danger": "#B3261E"}
with tempfile.TemporaryDirectory() as _tmp:  # the full-size vertical preset over the small recording
    VERTICAL = {"base": "presets/tiktok-vertical.json", "source": video.load(media.tiny_preset(os.path.join(_tmp, "p.json")))["source"]}
HORIZONTAL = {"base": "presets/youtube-horizontal.json", "source": media.shipped_source("youtube-horizontal", 320, 180)}
HOOK = {"text": "Nobody tells you", "style": "boxed", "until": 1.0}
PLAN = [{"s": 0.2, "e": 2.0, "ev": [[0.1, 1.7, "one two three"]], "wt": [[0.1, 0.6, 1.2]]},
        {"s": 2.4, "e": 3.9, "ev": [[0.2, 1.4, "four five"]], "wt": [[0.2, 0.8]]}]


def rgb(c):
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


def shipped(name):
    return video.load(os.path.join(ROOT, "presets", "palettes", f"{name}.json"))


def read(path):
    with open(path, "rb") as f: return f.read()


def hashes(folder, but=()):
    out = {}
    for d, dirs, files in os.walk(folder):
        dirs[:] = [x for x in dirs if os.path.relpath(os.path.join(d, x), folder) not in but]
        for x in dirs + files:
            p = os.path.join(d, x)
            data = b"dir" if os.path.isdir(p) else read(p)
            out[os.path.relpath(p, folder)] = hashlib.sha256(data).hexdigest()
    return out


def share(im, color, near=14):
    """The share of an image's pixels within `near` of a #RRGGBB color on every channel."""
    import numpy as np
    return float((abs(np.asarray(im).astype(int) - rgb(color)).max(2) <= near).mean())


@media.skip_without_ffmpeg
class Sheet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rec = tempfile.mkdtemp(); cls.addClassCleanup(shutil.rmtree, cls.rec)
        cls.video = media.recording(os.path.join(cls.rec, "v.mkv"), d=4)
        cls.wide = media.recording(os.path.join(cls.rec, "h.mkv"), d=4, video=f"testsrc2=s=320x180:r={media.FPS}:d=4")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.snaps, self.copied, self.moment = [], set(), self.widest
        for mod, name, new in ((authors, "PROFILES", os.path.join(tmp.name, "profile")),
                               (video, "VIDEOS", os.path.join(tmp.name, "videos")), (illustration, "run_hf", self.hf)):
            p = mock.patch.object(mod, name, new); p.start(); self.addCleanup(p.stop)
        os.makedirs(os.path.join(authors.PROFILES, "ana", "palettes")); os.makedirs(os.path.join(authors.PROFILES, "bia"))
        dump(SAND, os.path.join(authors.PROFILES, "ana", "palettes", "sand.json"))

    def hf(self, args, cwd, quiet=False):
        """HyperFrames' stand-in. snapshot: the project's --ground at #root's size, with the blocks self.moment gives for
        that time; the file names are the real one's."""
        from PIL import Image, ImageDraw
        if args[0] == "init": return os.makedirs(os.path.join(cwd, args[1]))
        self.assertEqual(args[0], "snapshot"); self.snaps.append(cwd); self.copied.update(os.listdir(cwd))
        css = os.path.join(cwd, "assets", "brand.css")
        with open(css if os.path.exists(css) else os.devnull, encoding="utf-8") as f: colors = dict(re.findall(r"--(\w+): (#\w{6});", f.read()))
        with open(os.path.join(cwd, "index.html"), encoding="utf-8") as f: page = f.read()
        own, size = re.search(r"background: (#\w{6})", page), [int(re.search(rf'data-{k}="(\d+)"', page).group(1)) for k in ("width", "height")]
        if own: colors["accent"] = own.group(1)
        out = args[args.index("--output") + 1]; os.makedirs(out)
        for n, t in enumerate(map(float, args[args.index("--at") + 1].split(","))):
            im = Image.new("RGB", size, colors.get("ground", "#112233"))
            for slot, box in self.moment(t): ImageDraw.Draw(im).rectangle(box, fill=colors.get(slot, "#112233"))
            im.save(os.path.join(out, f"frame-{n:02d}-at-{t:g}s.png"))

    @staticmethod
    def widest(t):
        return [("accent", (200, 200, 680 if 2.0 <= t < 2.9 else 240, 600))]

    def made(self, edit, own=VERTICAL, rec=None, illustrated=False):
        d = os.path.join(video.VIDEOS, "clip"); os.makedirs(d)
        for name, obj in (("edit.json", edit), ("preset.json", own), ("plan.json", PLAN),
                          ("transcript.json", {"lang": "en", "audio": rec or self.video, "words": []})):
            dump(obj, os.path.join(d, name))
        if illustrated:
            with contextlib.redirect_stdout(io.StringIO()): illustration.init("clip", "cards", "default", 3.3)
        return video.Video("clip")

    def run_main(self, *argv):
        """([(palette, frame)], stdout, stderr), each frame cropped out of the image written (self.boxes, self.page)."""
        from PIL import Image
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): self.boxes = palette_sheet.main(["--name", "clip", *argv])
        with Image.open(os.path.join(video.VIDEOS, "clip", "palettes", "palettes.jpg")) as im:
            self.page = im.copy()
            return [(n, im.crop(b)) for n, b in self.boxes], out.getvalue(), err.getvalue()

    def test_every_palette_the_authors_own_included_and_no_other_file_touched(self):
        v = self.made({"author": "ana", "hook": HOOK, "palette": "navy"}, illustrated=True)
        with open(v.path("illustration.mp4"), "w") as f: f.write("rendered")
        left = {".hyperframes", "snapshots", "renders", "node_modules"}  # what HyperFrames leaves, some of it large
        for d in left: os.makedirs(v.path("illustration", d))
        before, profile = hashes(v.dir), hashes(authors.PROFILES)
        cells, out, err = self.run_main()
        self.assertEqual(hashes(v.dir, but=("palettes",)), before); self.assertEqual(hashes(authors.PROFILES), profile)
        self.assertEqual(os.listdir(v.path("palettes")), ["palettes.jpg"]); self.assertEqual(self.copied & left, set())
        self.assertEqual([n for n, _ in cells], [n for n in ("graphite", "black", "light", "navy", "sand") for _ in "ab"])
        self.assertEqual(err, ""); self.assertNotIn("look the same", out)
        self.assertEqual(len({im.tobytes() for _, im in cells}), 10)
        for (name, opening), (_, full) in zip(cells[::2], cells[1::2]):
            c = SAND if name == "sand" else shipped(name)
            light = name in ("light", "sand")
            with self.subTest(palette=name):
                w, h = full.size
                for im in (opening, full):  # above the camera, and around the illustration
                    self.assertGreater(share(im.crop((0, 0, w, h // 20)), c["ground"], 8), 0.95)
                    self.assertGreater(share(im.crop((0, h * 45 // 100, w // 5, h * 80 // 100)), c["ground"], 8), 0.95)
                    self.assertGreater(share(im.crop((0, h * 83 // 100, w, h * 95 // 100)), c.get("accent_text", c["accent"]), 40), 0.003)
                panel = full.crop((w // 10, h * 4 // 10, w * 9 // 10, h * 8 // 10))
                self.assertGreater(share(panel, c["accent"]), 0.2)  # the fullest instant, in the palette's accent
                self.assertGreater(share(opening.crop((0, h * 38 // 100, w, h // 2)), c["ink"]), 0.05)  # the hook's box
                self.assertLess(share(panel, c["ink"]), 0.01)       # gone by then
                text = full.crop((0, h * 83 // 100, w, h * 95 // 100))
                self.assertGreater(share(text, c["ink"] if light else "#FFFFFF", 40), 0.005)

    def assert_as_rendered(self, v, edit, ats, rec, part=(0, 1)):
        """The sheet's frame at each of `ats`, against the whole preview of the same video in that palette;
        part: only between these shares of its height."""
        import numpy as np
        for at in ats:
            (_, got), = self.run_main("--palettes", "light", "--at", at)[0]
            dump({**edit, "palette": "light"}, v.path("edit.json"))
            with contextlib.redirect_stdout(io.StringIO()):
                r = render.main(["--name", "clip", "--video", rec, "--preview", "--crf", "12"])
            want = np.frombuffer(ff.grab(r.final, (int(float(at) * media.FPS + 1e-6) - 0.25) / media.FPS, look.TO_RGB, got.size), np.uint8).reshape(*got.size[::-1], 3)
            rows = slice(*(int(x * got.height) for x in part))
            self.assertLess(abs(np.asarray(got).astype(int) - want)[rows].mean(), 2.5, at)

    def test_a_frame_is_the_one_the_render_draws(self):
        """The last two: the last frame of a piece, and of the video."""
        edit = {"author": "bia", "hook": {**HOOK, "until": 1.8}}
        self.assert_as_rendered(self.made(edit), edit, ("0.8", "2.5", "1.767", "3.267"), self.video)

    def test_the_caption_breaks_its_lines_in_the_videos_language(self):
        """Two lines, broken after "about" in English and after "the" with no language."""
        edit, text = {"author": "bia"}, "this is all about the one thing you need"
        v = self.made(edit)
        dump([{"s": 0.2, "e": 2.0, "ev": [[0.1, 1.7, text]], "wt": [[0.1 + k * 0.15 for k in range(9)]]}], v.path("plan.json"))
        self.assert_as_rendered(v, edit, ("0.8",), self.video, (0.8, 0.97))

    def test_a_frame_is_in_its_shots_view(self):
        edit = {"author": "bia", "shots": [{"from": 0, "to": 2.0, "view": "camera"}]}
        self.assert_as_rendered(self.made(edit, HORIZONTAL, self.wide), edit, ("0.8", "2.5"), self.wide)

    def test_a_blur_another_piece_carries_and_a_piece_off_the_frame_grid(self):
        """An old plan's pieces, one right after the other and off the grid. At 1.1 s the frames rendered from the
        instant on end a hundredth of a second into the second, a sliver that can't render."""
        v = self.made({"author": "bia"})
        plan = [{"s": 0.2, "e": 1.49, "ev": [[0.1, 1.2, "one two"]]}, {"s": 1.49, "e": 3.0, "ev": [[0.2, 1.4, "three"]]}]
        slide = lambda: self.run_main("--palettes", "light", "--at", "1.1")[0][0][1].crop((60, 420, 430, 780)).convert("L")
        dump(plan, v.path("plan.json")); sharp = slide()
        plan[1]["blur_rec"] = [[0.0, 3.0, 0, 0, 160, 240]]; dump(plan, v.path("plan.json"))
        edges = lambda im: sum(abs(a - b) for a, b in zip(im.tobytes(), im.tobytes()[1:]))
        self.assertLess(edges(slide()), edges(sharp) / 2)

    def test_the_last_frame_of_a_piece_off_the_frame_grid(self):
        """In frames, 6.525 to 44.125: the last of the 38 starts at 43.525, which snaps to 44, an eighth of a frame before
        the end. And 6.6 to 46.5: half a frame before it."""
        v = self.made({"author": "bia"})
        for s, e, at in ((0.2175, 1.4708, "1.24"), (0.22, 1.55, "1.31")):
            dump([{"s": s, "e": e, "ev": [[0.1, 1.2, "one two"]]}, {"s": 1.6, "e": 3.0, "ev": [[0.2, 1.4, "three"]]}], v.path("plan.json"))
            self.assertEqual(len(self.run_main("--palettes", "light", "--at", at)[0]), 1)

    def test_a_page_with_its_own_colors_is_drawn_and_named(self):
        v = self.made({"author": "bia"}, illustrated=True)
        with open(v.path("illustration", "index.html"), "a", encoding="utf-8") as f: f.write("\n<style>.x { background: #C000C0; }</style>\n")
        line = read(v.path("illustration", "index.html")).count(b"\n")
        cells, _, err = self.run_main()
        self.assertEqual(re.findall(r"index\.html:(\d+) has a color of its own", err), [str(line)])  # once, not per palette
        self.assertEqual(len(cells), 4)
        for name, im in cells:
            self.assertGreater(share(im, "#C000C0"), 0.05); self.assertGreater(share(im, shipped(name)["ground"], 8), 0.2)

    def test_a_project_that_cannot_be_recolored_is_drawn_as_it_is(self):
        v = self.made({"author": "bia"}, illustrated=True); os.remove(v.path("illustration", "assets", "brand.css"))
        cells, _, err = self.run_main("--palettes", "graphite,light")
        self.assertRegex(err, r"^warning: the illustration keeps its colors: .*clip/illustration/assets/brand\.css doesn't exist")
        for _, im in cells: self.assertGreater(share(im, "#112233"), 0.2)

    def test_an_illustration_from_before_palettes(self):
        v = self.made({"author": "bia"}, illustrated=True)
        os.remove(v.path("illustration", "style.json"))
        cells, _, err = self.run_main("--palettes", "light")
        self.assertEqual(err, ""); self.assertGreater(share(cells[0][1], "#FFC021"), 0.05)

    def test_the_opening_alone_shows_a_hook_with_no_illustration(self):
        self.made({"author": "bia", "hook": HOOK})
        cells, out, _ = self.run_main("--palettes", "light,black")
        self.assertEqual([n for n, _ in cells], ["light", "black"])  # the order asked for
        self.assertLess(float(re.search(r"at ([\d.]+) s", out).group(1)), HOOK["until"])
        for (name, im) in cells:
            self.assertGreater(share(im.crop((0, im.height * 38 // 100, im.width, im.height // 2)), shipped(name)["ink"]), 0.05)

    def test_the_instant_has_the_screen_in_view(self):
        """The middle word is under a camera-full shot: another is taken, and the frame's color still shows."""
        self.made({"author": "bia", "shots": [{"from": 0, "to": 2.0, "view": "camera"}]},
                  {**HORIZONTAL, "views": {"border": 12}}, self.wide)
        cells, out, _ = self.run_main("--palettes", "light,navy")
        self.assertGreater(float(re.search(r"at ([\d.]+) s", out).group(1)), 1.8)
        for name, im in cells: self.assertGreater(share(im, shipped(name)["line"]), 0.003)

    def test_it_names_the_palettes_that_look_the_same(self):
        self.made({"author": "bia"}, HORIZONTAL, self.wide)
        said = lambda: re.findall(r"(?m)^.* look the same .*$", self.run_main()[1])
        self.assertEqual(said(), ["graphite, black, light and navy look the same on this video: nothing to choose"])
        # burned captions: the dark ones differ in a thin outline
        dump({"author": "bia", "burn_captions": True}, os.path.join(video.VIDEOS, "clip", "edit.json"))
        self.assertEqual(said(), ["graphite, black and navy look the same on this video"])

    def test_a_background_in_view_tells_graphite_from_black(self):
        self.made({"author": "bia"})
        self.assertNotIn("look the same", self.run_main("--palettes", "graphite,black")[1])

    def test_alike_looks_at_every_frame_and_a_group_at_every_pair(self):
        from PIL import Image
        flat = lambda level: Image.new("RGB", (100, 100), (level,) * 3)
        self.assertEqual(palette_sheet.groups([("a", [flat(10), flat(10)]), ("b", [flat(10), flat(200)])]), [["a"], ["b"]])
        for levels in ((10, 16, 22), (16, 10, 22)):  # 10 and 22 are apart, 16 is near both
            self.assertEqual(palette_sheet.groups([(n, [flat(x)]) for n, x in zip("abc", levels)]), [["a", "b"], ["c"]])

    def test_a_word_of_one_or_two_letters_is_left_for_a_longer_one(self):
        v = self.made({"author": "bia"})
        for text, near in (("we ask for a big table", 1.4), ("it is a go", 0.8)):  # "big", not the middle "a"; the middle "a"
            starts = [0.1 + 0.3 * k for k in range(len(text.split()))]
            dump([{"s": 0.2, "e": 2.6, "ev": [[0.1, 0.1 + 0.3 * len(starts), text]], "wt": [starts]}], v.path("plan.json"))
            self.assertAlmostEqual(float(re.search(r"at ([\d.]+) s", self.run_main("--palettes", "light")[1]).group(1)), near, delta=0.06, msg=text)

    def test_two_frames_side_by_side_when_tall_and_stacked_when_wide(self):
        self.made({"author": "bia", "hook": HOOK}, illustrated=True); self.run_main()
        (_, a), (_, b), (_, c) = self.boxes[:3]
        self.assertEqual(a[1], b[1]); self.assertGreater(b[0], a[2]); self.assertGreaterEqual(c[0] - b[2], 8 * (b[0] - a[2]))
        self.assertEqual(self.page.getpixel((4, 4)), self.page.getpixel((b[2] + 20, b[1] + 20)))
        self.assertLess(max(abs(x - 0xC4) for x in self.page.getpixel((4, 4))), 3)  # not white: light looks dull on it
        shutil.rmtree(os.path.join(video.VIDEOS, "clip"))
        self.made({"author": "bia", "hook": HOOK}, HORIZONTAL, self.wide, illustrated=True); self.run_main()
        (_, a), (_, b), (_, c) = self.boxes[:3]
        self.assertEqual((a[0], a[2]), (b[0], b[2])); self.assertGreater(b[1], a[3]); self.assertEqual(c[1], a[1])
        self.assertGreater(a[2] - a[0], self.page.width * 0.4)

    def test_the_try_shown_is_at_rest_then_has_the_accent_then_is_the_fullest(self):
        """The five words of PLAN are said at 0.3, 0.9, 1.4, 2.3 and 2.9 s."""
        block = lambda slot, w: (slot, (200, 200, 200 + w, 600))
        counting = lambda t: [("ink", (700, 100 + int(t * 10) * 20, 712, 119 + int(t * 10) * 20))]  # a digit's worth
        def moment(t):
            if t < 0.6: return []
            if t < 1.3: return [block("accent", 600), *counting(t)]
            if t < 2.0: return [block("ink", 500)]
            return [block("accent", 400 if t < 2.7 else 150)]
        self.made({"author": "bia"}, illustrated=True)
        shown = lambda: float(re.search(r"at ([\d.]+) s", self.run_main("--palettes", "light,black")[1]).group(1))
        self.moment = moment; self.assertAlmostEqual(shown(), 2.3, delta=0.15)
        self.moment = lambda t: moment(t) if t < 2.0 else []            # none of the full ones has the accent and rests
        self.assertAlmostEqual(shown(), 1.4, delta=0.15)
        self.moment = lambda t: moment(t) if t < 1.3 else [block("accent", 150)]  # the ones at rest are too empty
        self.assertAlmostEqual(shown(), 0.9, delta=0.15)

    def test_an_author_with_colors_of_their_own_sees_them_first(self):
        path = os.path.join(authors.PROFILES, "bia", "brand.json")
        self.made({"author": "bia", "palette": "light"}, illustrated=True)
        dump({"fonts": {}}, path); self.assertEqual(self.run_main("--palettes", "black")[0][0][0], "black")
        dump({"colors": {"accent": "#E040FB"}}, path)
        cells, _, err = self.run_main("--palettes", "black,light")
        self.assertEqual([n for n, _ in cells], ["your brand (no palette)", "black", "light"]); self.assertEqual(err, "")
        w, h = cells[0][1].size
        for (_, im), ground, accent in zip(cells, ("#141B2D", "#0A0A0A", "#E6E6E0"), ("#E040FB", "#F5A623", "#FFC021")):
            self.assertGreater(share(im.crop((0, 0, w, h // 20)), ground, 8), 0.95); self.assertGreater(share(im, accent), 0.05)

    def test_a_preset_with_colors_of_its_own_is_refused_naming_them(self):
        self.made({"author": "bia"}, {**VERTICAL, "canvas": {"bg": "0x102030"}, "subtitles": {"highlight": "#FF0000"}})
        with self.assertRaisesRegex(SystemExit, r"canvas\.bg, subtitles\.highlight in .*preset\.json both set .* take out of that preset"):
            self.run_main()

    def test_what_the_level_skips_is_not_drawn(self):
        self.made({"author": "bia", "level": 1, "hook": HOOK}, illustrated=True)
        cells, _, _ = self.run_main("--palettes", "light")
        self.assertEqual((len(cells), self.snaps), (1, []))
        self.assertLess(share(cells[0][1].crop((0, cells[0][1].height * 83 // 100, *cells[0][1].size)), "#1D1D1A", 40), 0.001)

    def test_refusals(self):
        self.made({"author": "bia"})
        v = video.Video("clip")
        for argv, says in ((["--at", "9"], r"--at 9 is outside the final video \(0 to 3\.30 s\)"), (["--palettes", "nope"], "unknown palette 'nope'")):
            with self.assertRaisesRegex(SystemExit, says): self.run_main(*argv)
        broken = os.path.join(v.dir, "broken.mov")
        with open(broken, "w") as f: f.write("no video")
        with self.assertRaisesRegex(SystemExit, "(?s)^palette_sheet: .*broken.mov"): self.run_main("--video", broken)

    def test_no_npx_is_said(self):
        self.made({"author": "bia"}, illustrated=True)
        with mock.patch.object(illustration, "run_hf", side_effect=FileNotFoundError(2, "No such file or directory", "npx")):
            with self.assertRaisesRegex(SystemExit, "^palette_sheet: the illustration's stills: .*'npx'"): self.run_main()

    @unittest.skipUnless(os.environ.get("VTK_HF_TESTS") == "1" and shutil.which("npx"), "set VTK_HF_TESTS=1 (and have npx)")
    def test_with_the_real_hyperframes(self):
        v = self.made({"author": "bia"}, illustrated=True)
        shutil.rmtree(v.path("illustration"))
        real = lambda args, cwd, quiet=False: illustration.subprocess.run(illustration.HF + args, cwd=cwd, check=True, capture_output=True, text=True)
        with mock.patch.object(illustration, "run_hf", real):
            with contextlib.redirect_stdout(io.StringIO()): illustration.init("clip", "flat-icons", "tile", 3.3)
            before = hashes(v.dir)
            cells, _, _ = self.run_main()
        self.assertEqual(hashes(v.dir, but=("palettes",)), before)
        for name, im in cells: self.assertGreater(share(im, shipped(name)["ground"], 8), 0.2, name)


class NewVideo(unittest.TestCase):
    def test_the_skill_writes_the_neutral_palette_on_a_new_video(self):
        with open(os.path.join(ROOT, ".claude", "skills", "edit-video", "SKILL.md"), encoding="utf-8") as f: skill = f.read()
        self.assertEqual(re.findall(r'\{"author": "<slug>", "level": N, "palette": "([\w-]+)"\}', skill), [palette.ORDER[0]])
        self.assertIn("the first of %s with no `rejected` entry" % ", ".join(f"`{n}`" for n in palette.ORDER), skill)
        self.assertEqual(sorted(palette.ORDER), sorted(f[:-5] for f in os.listdir(palette.DIR)))


if __name__ == "__main__":
    unittest.main()
