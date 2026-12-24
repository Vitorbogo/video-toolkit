"""captions.py's styles and whether captions are burned in: the karaoke style of the vertical presets, the
discreet "line" style of the horizontal ones (one line, wrapped by pixel width inside its area, no highlight by
default), and render.py drawing them only when captions.burned says so.

    bin/test tests.test_caption_style
"""
import contextlib, io, json, os, shutil, sys, tempfile, unittest, unittest.mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media
from media import dump
from vtk import captions, ff, lang, palette, preset, render

VERT = preset.load(os.path.join(ROOT, "presets/tiktok-vertical.json"))
YT = preset.load(os.path.join(ROOT, "presets/youtube-horizontal.json"))
CAM = preset.load(os.path.join(ROOT, "presets/camera-horizontal.json"))
PT = lang.load("pt")
LONG = "Quando você grava um vídeo longo, o editor corta as pausas sozinho."  # 68 characters


def png(path):
    from PIL import Image
    with Image.open(path) as im: return im.convert("RGBA")


class Burned(unittest.TestCase):
    def test_by_kind_unless_edit_json_says(self):
        self.assertTrue(captions.burned(VERT, {}))
        self.assertFalse(captions.burned(YT, {}))
        self.assertTrue(captions.burned(YT, {"burn_captions": True}))
        self.assertFalse(captions.burned(VERT, {"burn_captions": False}))
        self.assertTrue(captions.burned({}, {}))  # a preset with no kind is a short

    def test_anything_but_a_bool_is_refused(self):
        for v in ("yes", 1, "true"):
            with self.assertRaises(ValueError) as e:
                captions.burned(YT, {"burn_captions": v})
            self.assertIn("true or false", str(e.exception))


class Styles(unittest.TestCase):
    def test_the_presets_styles(self):
        self.assertEqual([captions.style(P["subtitles"]) for P in (VERT, YT, CAM)], ["karaoke", "line", "line"])
        self.assertEqual([captions.lines(P["subtitles"]) for P in (VERT, YT)], [2, 1])
        self.assertLess(captions.strip_height(YT["subtitles"]), captions.strip_height(VERT["subtitles"]))

    def test_the_line_area_keeps_clear_of_the_picture_in_picture(self):
        sub = YT["subtitles"]; x, _, _, _ = preset.camera_box(YT)
        self.assertLessEqual(sub["x"] + sub["w"], x)
        sub = CAM["subtitles"]
        self.assertEqual(sub["x"] * 2 + sub["w"], CAM["canvas"]["w"])  # camera only: centered

    def test_the_line_area_follows_the_view(self):
        W, sub = YT["canvas"]["w"], YT["subtitles"]; bx, _, bw, _ = preset.camera_box(YT)
        area = lambda P, v: (captions.for_view(P, v)["x"], captions.for_view(P, v)["w"])
        self.assertIs(captions.for_view(YT, None), sub)  # no views: the preset's area
        self.assertIs(captions.for_view(YT, "pip"), sub)  # already clear of the camera box
        for v in ("camera", "screen"):  # no camera box: centered on the canvas, the preset's margin at both edges
            self.assertEqual(area(YT, v), (sub["x"], W - 2 * sub["x"]))
        self.assertIs(captions.for_view(VERT, "camera"), VERT["subtitles"])  # karaoke: untouched
        wide = dict(YT, subtitles=dict(sub, w=W - 2 * sub["x"]))  # an area under the box: it ends x before it
        self.assertEqual(area(wide, "pip"), (sub["x"], bx - 2 * sub["x"]))
        left = dict(wide, layout=dict(YT["layout"], camera=dict(YT["layout"]["camera"], x=0)))  # box bottom-left
        self.assertEqual(area(left, "pip"), (bw + sub["x"], W - 2 * sub["x"] - bw))
        top = dict(wide, layout=dict(YT["layout"], camera=dict(YT["layout"]["camera"], y=0)))  # box top-right
        self.assertIs(captions.for_view(top, "pip"), top["subtitles"])

    def test_preset_refuses_an_unknown_style_or_an_area_off_the_canvas(self):
        d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d)
        for sub, msg in (({"style": "fancy"}, "subtitles.style 'fancy'"),
                         ({"x": 1000, "w": 1000}, "subtitles x 1000 w 1000"), ({"x": -1}, "subtitles x -1")):
            p = os.path.join(d, "p.json")
            dump({"base": "presets/youtube-horizontal.json", "subtitles": sub}, p)
            with self.assertRaises(SystemExit) as e:
                preset.load(p)
            self.assertIn(msg, str(e.exception.code))

    def test_wrap_by_any_width(self):
        self.assertEqual(captions.wrap("aa bb cc", 5, width=len), ["aa", "bb cc"])
        self.assertEqual(captions.wrap("aa bb cc", 5, width=lambda t: 2 * len(t)), ["aa", "bb", "cc"])


class LineOverlay(unittest.TestCase):
    """overlay() in the line style at the horizontal canvas: each line of a caption alone, inside x..x+w, in one
    color."""

    def draw(self, sub, ev, wt=None):
        d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d)
        lst, h = captions.overlay({"ev": [ev], "wt": [wt] if wt else []}, d, "c", sub, 1920, 1.0, PT)
        with open(lst, encoding="utf-8") as f:
            names = [ln.split("'")[1] for ln in f if ln.startswith("file") and "empty" not in ln]
        return [png(os.path.join(d, n)) for n in names], h

    def ink(self, img):
        """(x0, x1, y0, y1) of the drawn pixels, and their colors."""
        px = img.load(); W, H = img.size
        pts = [(x, y) for y in range(H) for x in range(W) if px[x, y][3] > 200]
        return (min(x for x, _ in pts), max(x for x, _ in pts), min(y for _, y in pts), max(y for _, y in pts)), \
            {px[x, y][:3] for x, y in pts}

    def test_a_long_caption_shows_one_line_at_a_time_inside_its_area(self):
        ws = LONG.split()
        imgs, h = self.draw(YT["subtitles"], [0.0, 6.0, LONG], [0.4 * k for k in range(len(ws))])
        self.assertEqual(len(imgs), 2)  # 68 characters at 44 px: two lines, one image each (no highlight)
        sub = YT["subtitles"]
        for img in imgs:
            (x0, x1, y0, y1), colors = self.ink(img)
            self.assertTrue(sub["x"] <= x0 and x1 < sub["x"] + sub["w"], (x0, x1))
            self.assertLess(y1 - y0, sub["size"] * 1.6)  # one line
            self.assertNotIn((0xF5, 0xA6, 0x23), colors)  # no highlight
        self.assertEqual(h, captions.strip_height(sub))

    def test_a_light_palette_leaves_the_highlight_off(self):
        for own, drawn in (({}, {(0x1D, 0x1D, 0x1A)}), ({"highlight_word": True}, {(0x1D, 0x1D, 0x1A), (0x8F, 0x56, 0x00)})):
            sub = {**palette.of("presets/youtube-horizontal.json", None, "light").preset["subtitles"], **own}
            imgs, _ = self.draw(sub, [0.0, 1.5, "Oi tudo bem"], [0.0, 0.5, 1.0])
            colors = self.ink(imgs[0])[1]
            self.assertEqual(colors & {(0x1D, 0x1D, 0x1A), (0x8F, 0x56, 0x00), (0xFF, 0xC0, 0x21)}, drawn, own)

    def test_highlight_word_draws_the_spoken_word(self):
        sub = dict(YT["subtitles"], highlight_word=True)
        imgs, _ = self.draw(sub, [0.0, 1.5, "Oi tudo bem"], [0.0, 0.5, 1.0])
        self.assertEqual(len(imgs), 3)  # one per word
        self.assertIn((0xF5, 0xA6, 0x23), self.ink(imgs[0])[1])

    def test_a_palettes_caption_keeps_the_whole_outline_under_its_descenders(self):
        """At each preset's size and at the preview's; the strip and the text stay where they are."""
        for P in (VERT, dict(YT, subtitles=dict(YT["subtitles"], highlight_word=True))):
            for k in (1.0, 0.5):
                with self.subTest(size=P["subtitles"]["size"], k=k):
                    sub = P["subtitles"]; drawn = []
                    for s in (sub, dict(sub, descender_room=True)):
                        d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d)
                        _, h = captions.overlay({"ev": [[0.0, 1.0, "faça ç g j p"]], "wt": []}, d, "c", s, 1920, k, PT)
                        self.assertEqual(h, captions.strip_height(sub, k))
                        drawn.append(png(os.path.join(d, "c-000.png")))
                    cut, whole = drawn
                    alpha = lambda im, y: max(im.getpixel((x, y))[3] for x in range(im.width))
                    self.assertGreater(alpha(cut, cut.height - 1), 0)  # the outline runs off the strip (#189)
                    self.assertEqual(alpha(whole, whole.height - 1), 0)
                    self.assertEqual(whole.crop((0, 0, *cut.size)).tobytes(), cut.tobytes())

    def test_karaoke_keeps_the_whole_sentence_and_the_highlight(self):
        imgs, _ = self.draw(VERT["subtitles"], [0.0, 1.5, "Oi tudo bem"], [0.0, 0.5, 1.0])
        self.assertEqual(len(imgs), 3)
        self.assertIn((0xF5, 0xA6, 0x23), self.ink(imgs[0])[1])


WHITE = lambda p: p[0] > 200 and p[1] > 200 and p[2] > 200
PLAN = [{"s": 0.1, "e": 0.9, "ev": [[0.0, 0.8, "Um dois três"]], "wt": [[0.0, 0.2, 0.4]]},
        {"s": 1.0, "e": 1.9, "ev": [[0.0, 0.9, "Um dois três"]], "wt": [[0.0, 0.2, 0.4]]}]
REC = {}  # the module's recordings and presets: setUpModule


def setUpModule():
    if shutil.which("ffmpeg") is None: return
    REC["d"] = d = tempfile.mkdtemp()
    # 16:9: a blue screen with a red camera window in its bottom-right corner, where youtube-horizontal expects it
    REC["wide"] = media.recording(os.path.join(d, "wide.mov"), d=2, video="color=c=blue:s=640x360:r=30:d=2,"
                                  "drawbox=x=464:y=254:w=160:h=90:color=red:t=fill")
    dump({"base": "presets/youtube-horizontal.json", "canvas": {"fps": 30},
          "source": media.shipped_source("youtube-horizontal", 640, 360)}, os.path.join(d, "yt.json"))
    REC["long"] = preset.load(os.path.join(d, "yt.json"))
    REC["short_rec"] = media.recording(os.path.join(d, "rec.mov"), d=2)
    REC["short"] = preset.load(media.tiny_preset(os.path.join(d, "tiny.json")))


def tearDownModule():
    if REC: shutil.rmtree(REC["d"])


class Rendered(unittest.TestCase):
    """A youtube-horizontal render of the class's PLAN with OPTS, and its clean.mp4, by setUpClass."""
    PLAN, OPTS = PLAN, {}

    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        cls.P = REC["long"]
        with contextlib.redirect_stdout(io.StringIO()):
            cls.res = render.render_plan(cls.PLAN, cls.P, REC["wide"], os.path.join(cls.d, "out"),
                                         clean_video=os.path.join(cls.d, "clean.mp4"), **cls.OPTS)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d)

    def band(self, path, t=0.5):
        """x of the white pixels in the caption band at t s."""
        sub = self.P["subtitles"]; c1 = 1080 - sub["margin_v"]; c0 = c1 - captions.strip_height(sub)
        px = ff.grab(path, t, f"crop=1920:{c1 - c0}:0:{c0}", (1920, c1 - c0))
        return [i % 1920 for i in range(len(px) // 3) if WHITE(px[3 * i:3 * i + 3])]


@media.skip_without_ffmpeg
class ByKind(Rendered):
    """No burn given: a long video keeps its captions off the picture, and its clean clips are the captioned ones."""
    PLAN = PLAN[:1]

    def test_a_long_video_has_no_captions_on_the_picture_by_default(self):
        self.assertEqual(self.band(self.res.final), [])
        out = self.res.out
        with open(os.path.join(out, "list-clean.txt"), encoding="utf-8") as f:
            cleans = [os.path.join(out, line.split("'")[1]) for line in f]
        self.assertEqual(self.res.files, cleans)  # the clean picture: the same clips, encoded once
        self.assertTrue(os.path.exists(self.res.clean))


@media.skip_without_ffmpeg
class RenderedViews(Rendered):
    """A burned-in line on a render that switches pip -> camera at the join: left of the camera box in pip, centered
    on the canvas in camera; none on clean.mp4."""
    OPTS = {"burn": True, "shots": [{"from": 1.0, "to": 1.95, "view": "camera"}]}

    def test_the_line_is_centered_on_the_view_it_sits_in(self):
        with open(os.path.join(self.res.out, "views.json"), encoding="utf-8") as f:
            self.assertEqual([v["view"] for v in json.load(f)], ["pip", "camera"])
        sub = self.P["subtitles"]
        for t, view, (x0, x1) in ((0.4, "pip", (sub["x"], sub["x"] + sub["w"])), (1.2, "camera", (sub["x"], 1920 - sub["x"]))):
            xs = self.band(self.res.final, t)
            self.assertGreater(len(xs), 100, view)
            self.assertTrue(x0 <= min(xs) and max(xs) < x1, (view, min(xs), max(xs)))
            self.assertLess(abs((min(xs) + max(xs)) / 2 - (x0 + x1) / 2), 8, (view, min(xs), max(xs)))
            self.assertEqual(self.band(self.res.clean, t), [], view)



@media.skip_without_ffmpeg
class ShownOrBare(unittest.TestCase):
    """render_plan's clip loop, every case: short/long x level 1 (no captions step) / 3 (captions and clean.mp4) x
    burn True/False/None (by kind). Captions are drawn only at the captions' level and when burn (or, absent, the
    kind) says so; a long video's camera-view clip gets the centered area; a clip that draws nothing is the clean
    picture, so its clean clip is the same file (the same hash: encoded once)."""

    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d)

    def test_every_case(self):
        real = captions.overlay
        for kind in ("short", "long"):
            P, rec = REC[kind], REC["wide" if kind == "long" else "short_rec"]
            shots = [{"from": 1.0, "to": 1.95, "view": "camera"}] if kind == "long" else None
            for level in (1, 3):
                for burn in (True, False, None):
                    with self.subTest(kind=kind, level=level, burn=burn):
                        out = os.path.join(self.d, f"{kind}-{level}-{burn}"); drawn = []
                        def spy(seg, folder, prefix, sub, *a, **k):
                            drawn.append((prefix, sub)); return real(seg, folder, prefix, sub, *a, **k)
                        with unittest.mock.patch.object(captions, "overlay", spy), \
                                contextlib.redirect_stdout(io.StringIO()):
                            res = render.render_plan(PLAN, P, rec, out, level=level, burn=burn, shots=shots,
                                                     scale=0.5 if kind == "long" else 1.0,
                                                     clean_video=os.path.join(out, "clean.mp4"))
                        draw = level >= 2 and (burn if burn is not None else kind == "short")
                        keys = [os.path.basename(f)[:-len(".mov")] for f in res.files]
                        self.assertEqual(len(keys), 2)
                        self.assertEqual([p for p, _ in drawn], [k + "-cap" for k in keys] if draw else [])
                        if draw and kind == "long":  # pip: the preset's area; camera: centered on the canvas
                            sub = P["subtitles"]
                            self.assertEqual([(s["x"], s["w"]) for _, s in drawn],
                                             [(sub["x"], sub["w"]), (sub["x"], 1920 - 2 * sub["x"])])
                        self.assertIsNotNone(res.final)
                        if level < 3:
                            self.assertIsNone(res.clean)
                            continue
                        with open(os.path.join(out, "list-clean.txt"), encoding="utf-8") as f:
                            cleans = [os.path.join(out, line.split("'")[1]) for line in f]
                        for n, (clip, clean) in enumerate(zip(res.files, cleans)):
                            with open(clip, "rb") as a, open(clean, "rb") as b:
                                self.assertEqual(a.read() == b.read(), not draw, n)
                            self.assertEqual(clip == clean, not draw, n)


if __name__ == "__main__":
    unittest.main()
