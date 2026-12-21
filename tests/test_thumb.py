"""thumb: option precedence, highlight, text wrapping/shrinking, spec validation and a real run.

    python3 -m unittest discover tests
"""
import contextlib, copy, hashlib, io, os, shutil, subprocess, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from vtk import facestrip, preset, thumb, video

P = preset.load("presets/thumbnail.json")
F_T = os.path.join(thumb.ROOT, P["fonts"]["title"])
SPEC = {"time_s": 14, "kicker": "CHATGPT", "title": "O chat acha que você é homem?", "highlight": "homem?",
        "footer": "", "face_x": 0.5,
        "variants": [{"name": "A", "vertical": {"time_s": 14}, "youtube": {"time_s": 3}},
                     {"name": "B", "vertical": {"time_s": 3}}]}


def quiet():
    return contextlib.redirect_stdout(io.StringIO())


class Precedence(unittest.TestCase):
    S = {"time_s": 1, "face_x": 0.1, "title": "top", "kicker": "K",
         "youtube": {"time_s": 2, "title": "format"},
         "variants": [{"name": "A", "face_x": 0.3, "title": "variant", "youtube": {"time_s": 4}}]}

    def test_top_level_format_applies_without_variants(self):
        S = {k: v for k, v in self.S.items() if k != "variants"}
        o = thumb.resolve(S, {}, "youtube")
        self.assertEqual((o["time_s"], o["title"], o["face_x"]), (2, "format", 0.1))
        self.assertEqual(thumb.resolve(S, {}, "vertical")["title"], "top")

    def test_full_order(self):
        v = self.S["variants"][0]
        o = thumb.resolve(self.S, v, "youtube")
        self.assertEqual((o["time_s"], o["title"], o["face_x"], o["kicker"]), (4, "variant", 0.3, "K"))
        o = thumb.resolve(self.S, v, "vertical")
        self.assertEqual((o["time_s"], o["title"]), (1, "variant"))

    def test_cli_beats_everything(self):
        o = thumb.resolve(self.S, self.S["variants"][0], "youtube", time=9, face_x=0.9)
        self.assertEqual((o["time_s"], o["face_x"]), (9, 0.9))

    def test_missing_texts_become_empty(self):
        o = thumb.resolve({"time_s": 1, "title": "t"}, {}, "vertical")
        self.assertEqual((o["kicker"], o["footer"], o["highlight"], o["face_x"]), ("", "", "", None))


class Highlight(unittest.TestCase):
    def hl(self, title, d):
        with quiet() as out: r = thumb.highlight(title.split(), d)
        return r, out.getvalue()

    def test_punctuation_in_highlight_and_title(self):
        self.assertEqual(self.hl("O chat acha que você é homem?", "homem?")[0], {6})
        self.assertEqual(self.hl("O chat acha que você é homem?", "Homem")[0], {6})

    def test_several_words_in_sequence(self):
        self.assertEqual(self.hl("Isso não deixa a IA mais esperta", "mais  ESPERTA!")[0], {5, 6})
        self.assertEqual(self.hl("a IA, a ia e a IA", "a IA")[0], {0, 1, 2, 3, 5, 6})

    def test_not_found_warns(self):
        r, out = self.hl("A IA inventa a conta", "esperta")
        self.assertEqual(r, set()); self.assertIn("WARNING", out)
        r, out = self.hl("mais algo esperta", "mais esperta")  # scattered words do not count
        self.assertEqual(r, set())

    def test_empty_does_not_warn(self):
        self.assertEqual(self.hl("A IA", ""), (set(), ""))


class Text(unittest.TestCase):
    T = P["youtube_16x9"]["title"]

    def test_long_word_shrinks_until_it_fits(self):
        f, words, lines, lh = thumb.fit("Pare de dizer que a IA é especialista", F_T, self.T, 440)
        self.assertLess(f.size, self.T["size"])
        self.assertLessEqual(max(f.getlength(" ".join(words[i] for i in l)) for l in lines), 440)

    def test_line_limit(self):
        cfg = dict(self.T, max_lines=2)  # at the preset size (84) it would take 4 lines
        f, words, lines, lh = thumb.fit("A IA inventa a conta toda vez", F_T, cfg, 440)
        self.assertLessEqual(len(lines), 2); self.assertLess(f.size, 84)
        self.assertEqual(sum(len(l) for l in lines), len(words))

    def test_max_height(self):
        f, _, lines, lh = thumb.fit("A IA inventa a conta toda vez", F_T, self.T, 440, max_h=240)
        self.assertLessEqual(len(lines) * lh, 240); self.assertLess(f.size, 84)

    def test_does_not_fit_is_an_error(self):
        with self.assertRaises(SystemExit) as c:
            thumb.fit("Inconstitucionalissimamente", F_T, self.T, 440)
        self.assertIn("shorten", str(c.exception.code))

    def test_short_text_keeps_preset_size(self):
        self.assertEqual(thumb.fit("A IA inventa a conta", F_T, P["vertical_9x16"]["title"], 900)[0].size, 112)


CAMERA = preset.load("presets/camera-vertical.json")
THUMB = {k: v for k, v in P.items() if k != "face_region"}


class Framing(unittest.TestCase):
    """A strip taller than the cover's face box is cut to a band around the face (face_y), clamped to the strip."""

    def test_band_centres_on_the_face_and_stays_inside(self):
        self.assertEqual(thumb.band(1602, 700, 0.5), 451)   # centred
        self.assertEqual(thumb.band(1602, 700, 0.05), 0)    # face near the top: band starts at the top
        self.assertEqual(thumb.band(1602, 700, 0.99), 902)  # near the bottom: band ends at the bottom
        self.assertEqual(thumb.band(600, 700, 0.3), 0)      # band taller than the strip: the whole strip


def face_box(strip, title="Contexto cheio", footer="parte 1 de 3", P=P):
    """The 9:16 cover of a plain red strip of that size: (top, bottom, width) of the red box on it."""
    from PIL import Image
    o = {"title": title, "highlight": "", "kicker": "Claude Code", "footer": footer, "face_x": 0.5, "face_y": 0.5}
    with quiet(): im = thumb.Cover(P).vertical(Image.new("RGB", strip, (255, 0, 0)), o)
    red = im.point(lambda v: 255 if v > 200 else 0).split()[0]
    red = Image.composite(red, Image.new("L", im.size), im.split()[1].point(lambda v: 255 if v < 60 else 0))
    x0, y0, x1, y1 = red.getbbox()
    return y0, y1, x1 - x0


class FaceBox(unittest.TestCase):
    """The 9:16 face box takes the height the texts leave, between face.min_h and face.max_h, never taller than the
    strip at the box width (no zoom); a taller strip is cut around the face. The title keeps its natural size first."""
    Fc, bot = P["vertical_9x16"]["face"], P["vertical_9x16"]["safe"][1]

    def test_split_strip_is_whole_under_a_short_title(self):
        y0, y1, w = face_box((1080, 864))
        self.assertEqual((w, y1 - y0), (960, 768))  # the whole strip at 960 wide, not cut to a fixed band
        self.assertLess(y1, P["vertical_9x16"]["footer"]["y"])

    def test_strip_shorter_than_min_h_is_refused(self):
        with self.assertRaises(SystemExit) as c: face_box((1080, 300))  # 266 px at 960 wide: zooming it would blur
        self.assertIn("face_region", str(c.exception.code))

    def test_tall_strip_is_cut_to_max_h_when_there_is_room(self):
        y0, y1, w = face_box((1080, 1602), footer="")
        self.assertEqual((w, y1 - y0), (960, self.Fc["max_h"]))

    def test_tall_strip_takes_the_room_a_long_title_leaves(self):
        y0, y1, w = face_box((1080, 1602), "Por que o Claude Code avisa quando faltam 400 mil tokens no contexto")
        self.assertEqual(w, 960)
        self.assertTrue(self.Fc["min_h"] <= y1 - y0 < self.Fc["max_h"], y1 - y0)
        short = face_box((1080, 1602))
        self.assertGreater(short[1] - short[0], y1 - y0)

    def test_title_keeps_its_size_while_the_face_has_min_h(self):
        T = P["vertical_9x16"]["title"]
        long = "Por que o Claude Code avisa quando faltam 400 mil tokens no contexto"
        free = P["vertical_9x16"]["footer"]["y"] - self.Fc["footer_gap"] - self.Fc["dy"] - T["y"] - self.Fc["min_h"]
        f, _, lines, lh = thumb.fit(long, F_T, T, 900)  # its natural size: the largest in max_lines
        self.assertEqual(thumb.fit(long, F_T, T, 900, free)[0].size, f.size)  # still fits with min_h left
        y0, y1, _ = face_box((1080, 1602), long)
        self.assertGreaterEqual(y0, T["y"] + len(lines) * lh + self.Fc["dy"])  # so it is drawn at that size

    def test_title_shrinks_to_keep_min_h(self):
        Q = copy.deepcopy(P); Q["vertical_9x16"]["face"]["min_h"] = 800; T = P["vertical_9x16"]["title"]
        long = "Por que o Claude Code avisa quando faltam 400 mil tokens no contexto"
        f, _, lines, lh = thumb.fit(long, F_T, T, 900)  # natural size: leaves under 800 px for the face
        y0, y1, _ = face_box((1080, 1602), long, P=Q)
        self.assertGreaterEqual(y1 - y0, 800)
        self.assertLess(y0, T["y"] + len(lines) * lh + self.Fc["dy"])  # the title was drawn smaller

    def test_preset_without_min_h_or_with_y_min_is_refused(self):
        for drop, add, msg in (("min_h", {}, "min_h"), ("max_h", {}, "max_h"), (None, {"y_min": 940}, "y_min")):
            Q = copy.deepcopy(P); Fc = Q["vertical_9x16"]["face"]; Fc.pop(drop, None); Fc.update(add)
            with self.subTest(msg=msg), self.assertRaises(SystemExit) as c: thumb.check_face(Q, "copy.json")
            self.assertIn(msg, str(c.exception.code)); self.assertIn("copy.json", str(c.exception.code))
        thumb.check_face(P, "presets/thumbnail.json")

    def test_no_room_for_min_h_is_refused(self):
        Q = copy.deepcopy(P); Q["vertical_9x16"]["face"]["min_h"] = 1100
        with self.assertRaises(SystemExit): face_box((1080, 1602), P=Q)


class Validation(unittest.TestCase):
    def error(self, S):
        with self.assertRaises(SystemExit) as c: thumb.validate(S)
        return str(c.exception.code)

    def test_good_spec(self):
        thumb.validate(dict(SPEC, _note="comment"))
        thumb.validate({"time_s": 0, "title": "t"})
        thumb.validate({"time_s": 0, "title": "t", "face_region": {"x": 0, "y": 0, "w": 1080, "h": 900}})

    def test_errors(self):
        cases = [({"title": "t"}, "missing time_s"),
                 ({"time_s": 1}, "missing title"),
                 ({"time_s": 1, "title": "  "}, "missing title"),
                 ({"time_s": 1, "title": "t", "titl": "x"}, "unknown key 'titl'"),
                 ({"time_s": -1, "title": "t"}, "time_s must be"),
                 ({"time_s": "3", "title": "t"}, "time_s must be"),
                 ({"time_s": True, "title": "t"}, "time_s must be"),
                 ({"time_s": 1, "title": "t", "face_x": 1.5}, "face_x must be"),
                 ({"time_s": 1, "title": 3}, "title must be text"),
                 ({"time_s": 1, "title": "t", "youtube": {"time": 2}}, "youtube: unknown key"),
                 ({"time_s": 1, "title": "t", "youtube": {"face_region": {}}}, "youtube: unknown key 'face_region'"),
                 ({"time_s": 1, "title": "t", "vertical": []}, "vertical must be an object"),
                 ({"time_s": 1, "title": "t", "variants": []}, "at least one variant"),
                 ({"time_s": 1, "title": "t", "variants": [{"time_s": 2}]}, "name is required"),
                 ({"time_s": 1, "title": "t", "variants": [{"name": "a b"}]}, "name is required"),
                 ({"time_s": 1, "title": "t", "variants": [{"name": "A", "youtube": {"face_x": -0.1}}]},
                  "variants[0].youtube.face_x"),
                 ({"title": "t", "variants": [{"name": "A", "vertical": {"time_s": 1}}]}, "missing time_s (variant A, youtube)")]
        for S, msg in cases:
            with self.subTest(S=S): self.assertIn(msg, self.error(S))

    def test_repeated_names(self):
        S = copy.deepcopy(SPEC); S["variants"][1]["name"] = "A"
        self.assertIn("name repeated", self.error(S))

    def test_collects_all_errors(self):
        m = self.error({"time_s": -1, "title": "t", "face_x": 2, "x": 1})
        for k in ("time_s", "face_x", "'x'"): self.assertIn(k, m)

    def test_sheet(self):
        self.assertEqual(thumb.parse_sheet("3, 20,48.5,"), [3.0, 20.0, 48.5])
        for s in ("3,x", "", "-1,2"):
            with self.subTest(s=s), self.assertRaises(SystemExit): thumb.parse_sheet(s)


FF = shutil.which("ffmpeg")


@unittest.skipUnless(FF, "ffmpeg not installed")
class Integration(unittest.TestCase):
    def test_deterministic_covers_and_cleanup(self):
        with tempfile.TemporaryDirectory() as d:
            video = os.path.join(d, "v.mp4")
            subprocess.run([FF, "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1080x1920:r=10:d=16",
                            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", video], check=True)
            out1, out2 = os.path.join(d, "c1"), os.path.join(d, "c2")
            os.makedirs(out1)
            for old in ("cover_C_9x16_1080x1920.png", "cover_9x16_1080x1920.png", "other.png"):
                open(os.path.join(out1, old), "w").close()
            with quiet():
                r1 = thumb.run(video, SPEC, P, out1); r2 = thumb.run(video, SPEC, P, out2)
            names = ["cover_%s_%s.png" % (v, f) for v in "AB" for f in ("9x16_1080x1920", "16x9_1280x720")]
            self.assertEqual(sorted(r1), sorted(names))
            self.assertEqual(sorted(os.listdir(out1)), sorted(names + ["other.png", "covers.json"]))  # only old cover_*.png go away
            from PIL import Image
            def h(p):
                with open(p, "rb") as f: return hashlib.md5(f.read()).hexdigest()
            for n in names:
                with Image.open(r1[n]) as im: self.assertEqual(im.size, (1080, 1920) if "9x16" in n else (1280, 720))
                self.assertEqual(h(r1[n]), h(r2[n]), n)
            # --only: generates one format and does not delete the other
            with quiet(): r3 = thumb.run(video, SPEC, P, out1, only="youtube")
            self.assertEqual(sorted(r3), sorted(n for n in names if "16x9" in n))
            self.assertEqual(sorted(os.listdir(out1)), sorted(names + ["other.png", "covers.json"]))

    def test_camera_only_tall_strip_still_fits_and_frames_the_face(self):
        with tempfile.TemporaryDirectory() as d:
            video = os.path.join(d, "v.mp4")
            subprocess.run([FF, "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1080x1920:r=10:d=2",
                            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", video], check=True)
            S = {"time_s": 1, "title": "O chat acha que você é homem?", "footer": "parte 1", "face_x": 0.5}
            with quiet(): r = thumb.run(video, S, THUMB, os.path.join(d, "c"), region=facestrip.strip(THUMB, CAMERA))
            from PIL import Image
            with Image.open(r["cover_9x16_1080x1920.png"]) as im: self.assertEqual(im.size, (1080, 1920))
            with Image.open(r["cover_16x9_1280x720.png"]) as im: self.assertEqual(im.size, (1280, 720))

    def test_name_takes_the_strip_from_the_videos_own_layout(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(video, "VIDEOS", d):
            os.mkdir(os.path.join(d, "clip"))
            subprocess.run([FF, "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1080x1920:r=10:d=2", "-c:v", "libx264",
                            "-preset", "ultrafast", "-pix_fmt", "yuv420p", os.path.join(d, "clip", "final.mp4")], check=True)
            with open(os.path.join(d, "clip", "thumb.json"), "w") as f: f.write('{"time_s": 1, "title": "t"}')
            with open(os.path.join(d, "clip", "preset.json"), "w") as f:
                f.write('{"base": "presets/tiktok-vertical.json", "subtitles": {"margin_v": 1070},'
                        ' "layout": {"camera": {"y": 0, "h": 864}, "slide": {"x": 0, "y": 864, "w": 1080, "h": 1056}}}')
            from PIL import Image
            with quiet() as out: p = thumb.main(["--name", "clip", "--sheet", "1"])
            with Image.open(p) as im: self.assertEqual(im.height, 224 + 6)  # 1080x672 strip at 360 wide
            self.assertIn("preset.json", out.getvalue())  # says where the strip came from
            with quiet(): p = thumb.main(["--name", "clip", "--sheet", "1", "--layout", "presets/tiktok-vertical.json"])
            with Image.open(p) as im: self.assertEqual(im.height, 202 + 6)  # 1080x607
            shutil.copy(os.path.join(d, "clip", "final.mp4"), os.path.join(d, "clip", "clean.mp4"))
            with quiet() as out: p = thumb.main(["--name", "clip", "--sheet", "1"])
            with Image.open(p) as im: self.assertEqual(im.height, 288 + 6)  # clean.mp4: the whole 1080x864 camera box
            self.assertIn("clean.mp4", out.getvalue())

    def test_time_past_the_end(self):
        with tempfile.TemporaryDirectory() as d:
            video = os.path.join(d, "v.mp4")
            subprocess.run([FF, "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1080x1920:r=10:d=2",
                            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", video], check=True)
            with self.assertRaises(SystemExit) as c, quiet():
                thumb.run(video, {"time_s": 50, "title": "t"}, P, os.path.join(d, "c"))
            self.assertIn("t=50s", str(c.exception.code))
            self.assertFalse(os.path.exists(os.path.join(d, "c")))  # nothing written


class Cli(unittest.TestCase):
    def test_name_alone_reads_final_video_and_spec_of_that_folder(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(video, "VIDEOS", d):
            os.mkdir(os.path.join(d, "clip")); open(os.path.join(d, "clip", "final.mp4"), "w").close()
            with self.assertRaises(SystemExit) as e:
                thumb.main(["--name", "clip"])
            self.assertIn(os.path.join(d, "clip", "thumb.json"), str(e.exception))

    def test_name_alone_without_final_video_names_it(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(video, "VIDEOS", d):
            with self.assertRaises(SystemExit) as e:
                thumb.main(["--name", "clip"])
            self.assertIn(os.path.join(d, "clip", "final.mp4"), str(e.exception))

    def test_spec_without_name_or_video_is_a_usage_error(self):
        with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit):
            thumb.main(["--spec", "s.json"])
        self.assertIn("--video or --name is required", err.getvalue())


def drawn_face(size, cx, cy, r):
    """A flat cartoon face (skin oval, brows, eyes, nose, mouth) centred on (cx, cy): enough for OpenCV's frontal-face
    Haar cascade to find, at any r from 80 px up."""
    from PIL import Image, ImageDraw, ImageFilter
    im = Image.new("RGB", size, (90, 110, 130)); d = ImageDraw.Draw(im)
    d.ellipse((cx - r, cy - 1.3 * r, cx + r, cy + 1.3 * r), fill=(225, 190, 160))
    for s in (-1, 1):
        ex, ey = cx + s * 0.4 * r, cy - 0.3 * r
        d.rectangle((ex - 0.28 * r, ey - 0.42 * r, ex + 0.28 * r, ey - 0.32 * r), fill=(60, 40, 30))
        d.ellipse((ex - 0.2 * r, ey - 0.1 * r, ex + 0.2 * r, ey + 0.1 * r), fill=(40, 30, 30))
    d.polygon([(cx, cy - 0.2 * r), (cx - 0.12 * r, cy + 0.25 * r), (cx + 0.12 * r, cy + 0.25 * r)], fill=(200, 160, 135))
    d.ellipse((cx - 0.35 * r, cy + 0.5 * r, cx + 0.35 * r, cy + 0.65 * r), fill=(150, 70, 70))
    return im.filter(ImageFilter.GaussianBlur(r * 0.03))


class Haar(unittest.TestCase):
    """The fallback face finder (no face_x or face_y from the spec or face.json): an OpenCV without its cascade file
    is no detector. No face_x then is refused; a missing face_y is the centre, said once."""
    def setUp(self):
        thumb.cascade.cache_clear(); self.addCleanup(thumb.cascade.cache_clear)
        thumb.no_detector.cache_clear(); self.addCleanup(thumb.no_detector.cache_clear)

    @contextlib.contextmanager
    def no_cascade_file(self, version="5.0.0", empty=None):
        """A cv2 whose cv2/data has no cascade file, as the opencv-contrib-python 5.0.0.93 wheel (its __version__ is
        "5.0.0"); with `empty`, the file is there but CascadeClassifier loads it empty() or not."""
        import types
        self.made = []
        def classifier(p):
            self.made.append(p); return types.SimpleNamespace(empty=lambda: empty)
        with tempfile.TemporaryDirectory() as d:
            self.cascade_path = os.path.join(d, "haarcascade_frontalface_default.xml")
            if empty is not None: open(self.cascade_path, "w").close()
            cv2 = types.SimpleNamespace(__version__=version, data=types.SimpleNamespace(haarcascades=d + os.sep),
                                        CascadeClassifier=classifier)
            with mock.patch.dict(sys.modules, {"cv2": cv2}):
                yield

    def check_installed_detector(self):
        """Fails (never skips) when cv2 imports but cascade() has no detector: the face fallback would be dead
        while every other test passes. Skips only when cv2 is not installed at all."""
        try:
            import cv2
        except ImportError:
            self.skipTest("OpenCV (cv2) is not installed")
        cas, why = thumb.cascade()
        if cas is None: self.fail("no face detector: %s" % why)  # why names the OpenCV version and the fix
        self.assertFalse(cas.empty())

    def test_the_installed_opencv_loads_the_face_detector(self):
        self.check_installed_detector()

    def test_the_detector_check_fails_on_opencv_5_0_0_93(self):
        with self.no_cascade_file(), self.assertRaises(self.failureException) as c:
            self.check_installed_detector()
        self.assertEqual(str(c.exception), "no face detector: OpenCV 5.0.0 has no Haar cascade file (%s); install the "
                         "pinned OpenCV: pip install -r requirements.txt, in the project's .venv" % self.cascade_path)

    def test_the_detector_check_skips_without_cv2(self):
        with mock.patch.dict(sys.modules, {"cv2": None}), self.assertRaises(unittest.SkipTest):
            self.check_installed_detector()

    def test_a_cascade_that_loads_empty_is_no_detector(self):
        with self.no_cascade_file("9.9.9", empty=True):
            cas, why = thumb.cascade()
        self.assertIsNone(cas)
        self.assertIn("OpenCV 9.9.9 could not load", why)
        self.assertIn("pip install -r requirements.txt", why)
        thumb.cascade.cache_clear()
        with self.no_cascade_file(empty=False):
            self.assertEqual(thumb.cascade()[1], None)

    def test_no_face_x_centres_on_the_face_haar_finds(self):
        if thumb.cascade()[0] is None:
            self.skipTest("no face detector: test_the_installed_opencv_loads_the_face_detector says why")
        for size, (cx, cy), r in (((1280, 720), (320, 360), 120), ((1280, 720), (900, 300), 100),
                                  ((720, 1280), (360, 400), 150)):
            im = drawn_face(size, cx, cy, r)
            with quiet() as out:
                fx, fy = thumb.face_center(im)
            self.assertAlmostEqual(fx, cx, delta=0.1 * r); self.assertAlmostEqual(fy, cy, delta=0.2 * r)
            self.assertEqual(out.getvalue(), "")
        im = drawn_face((1280, 720), 320, 360, 120)
        # the face at x=320 is left of the 360 px half-square, so the 720 square sits flush left (a middle crop: x=280)
        from PIL import ImageChops
        self.assertIsNone(ImageChops.difference(thumb.square(im, None), im.crop((0, 0, 720, 720))).getbbox(),
                          "square() did not crop around the face")
        self.assertEqual(thumb.face_center(im, None, 0.25)[1], 180)  # a given face_y still wins over Haar's

    def test_no_face_x_and_no_detector_is_refused(self):
        from PIL import Image
        with self.no_cascade_file(), quiet(), self.assertRaises(SystemExit) as c:
            thumb.face_center(Image.new("RGB", (200, 100)))
        msg = str(c.exception.code)
        self.assertIn('set face_x, or run face.py and use "auto"', msg)
        self.assertIn("no Haar cascade file", msg)
        self.assertEqual(self.made, [])  # never handed a missing file (OpenCV would print its own error)

    def test_a_missing_face_y_without_a_detector_is_the_centre_said_once(self):
        from PIL import Image
        im = Image.new("RGB", (200, 100))
        with self.no_cascade_file(), quiet() as out:
            self.assertEqual(thumb.face_center(im, 0.25), (50, 50))
            self.assertEqual(thumb.face_center(im, 0.25), (50, 50))
        self.assertEqual(out.getvalue().count("WARNING: face detection unavailable"), 1)
        self.assertIn('"face_x": "auto"', out.getvalue())


if __name__ == "__main__":
    unittest.main()
