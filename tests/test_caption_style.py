"""captions.py's styles and whether captions are burned in: the karaoke style of the vertical presets, the
discreet "line" style of the horizontal ones (one line, wrapped by pixel width inside its area, no highlight by
default), and render.py drawing them only when captions.burned says so.

    python3 -m unittest discover tests
"""
import contextlib, io, os, shutil, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media
from media import dump
from vtk import captions, ff, lang, preset, render

VERT = preset.load(os.path.join(ROOT, "presets/tiktok-vertical.json"))
YT = preset.load(os.path.join(ROOT, "presets/youtube-horizontal.json"))
CAM = preset.load(os.path.join(ROOT, "presets/camera-horizontal.json"))
PT = lang.load("pt")
LONG = "Quando você grava um vídeo longo, o editor corta as pausas sozinho."  # 68 characters


def png(path):
    from PIL import Image
    return Image.open(path).convert("RGBA")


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

    def test_highlight_word_draws_the_spoken_word(self):
        sub = dict(YT["subtitles"], highlight_word=True)
        imgs, _ = self.draw(sub, [0.0, 1.5, "Oi tudo bem"], [0.0, 0.5, 1.0])
        self.assertEqual(len(imgs), 3)  # one per word
        self.assertIn((0xF5, 0xA6, 0x23), self.ink(imgs[0])[1])

    def test_karaoke_keeps_the_whole_sentence_and_the_highlight(self):
        imgs, _ = self.draw(VERT["subtitles"], [0.0, 1.5, "Oi tudo bem"], [0.0, 0.5, 1.0])
        self.assertEqual(len(imgs), 3)
        self.assertIn((0xF5, 0xA6, 0x23), self.ink(imgs[0])[1])


WHITE = lambda p: p[0] > 200 and p[1] > 200 and p[2] > 200


@media.skip_without_ffmpeg
class Rendered(unittest.TestCase):
    """A youtube-horizontal render: no captions on the picture by default (a long video), the line style left of the
    camera box with burn=True; without captions the clean clip is a copy of the captioned one."""
    PLAN = [{"s": 0.1, "e": 0.9, "ev": [[0.0, 0.8, "Um dois três"]], "wt": [[0.0, 0.2, 0.4]]}]

    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        rec = media.recording(os.path.join(cls.d, "wide.mov"), d=1,
                              video="color=c=blue:s=640x360:r=30:d=1,drawbox=x=480:y=270:w=160:h=90:color=red:t=fill")
        p = os.path.join(cls.d, "yt.json")
        dump({"base": "presets/youtube-horizontal.json", "canvas": {"fps": 30},
              "source": {"w": 640, "h": 360, "camera_crop": [160, 90, 480, 270], "slide_crop": [320, 180, 0, 0]}}, p)
        cls.P = preset.load(p)
        cls.res = {}
        for burn in (None, True):
            out = os.path.join(cls.d, str(burn))
            with contextlib.redirect_stdout(io.StringIO()):
                cls.res[burn] = render.render_plan(cls.PLAN, cls.P, rec, out, burn=burn,
                                                   clean_video=os.path.join(out, "clean.mp4"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d)

    def band(self, path):
        """x of the white pixels in the caption band at 0.5 s."""
        sub = self.P["subtitles"]; c1 = 1080 - sub["margin_v"]; c0 = c1 - captions.strip_height(sub)
        px = ff.grab(path, 0.5, f"crop=1920:{c1 - c0}:0:{c0}", (1920, c1 - c0))
        return [i % 1920 for i in range(len(px) // 3) if WHITE(px[3 * i:3 * i + 3])]

    def test_a_long_video_has_no_captions_on_the_picture_by_default(self):
        self.assertEqual(self.band(self.res[None].final), [])
        out = self.res[None].out
        for f in ("c00.mov", "c00-clean.mov"):
            self.assertTrue(os.path.exists(os.path.join(out, f)))
        with open(os.path.join(out, "c00.mov"), "rb") as a, open(os.path.join(out, "c00-clean.mov"), "rb") as b:
            self.assertEqual(a.read(), b.read())  # copied, not encoded twice
        self.assertTrue(os.path.exists(self.res[None].clean))

    def test_burned_in_the_line_sits_left_of_the_camera_box(self):
        xs = self.band(self.res[True].final)
        sub = self.P["subtitles"]
        self.assertGreater(len(xs), 100)
        self.assertTrue(sub["x"] <= min(xs) and max(xs) < sub["x"] + sub["w"], (min(xs), max(xs)))
        self.assertEqual(self.band(self.res[True].clean), [])


if __name__ == "__main__":
    unittest.main()
