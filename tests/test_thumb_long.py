"""thumb: the long video's cover (16:9 primary, 3 distinct variants, face from its 16:9 frame, YouTube's thumbnail
limits) and the short's cover flow unchanged.

    bin/test tests.test_thumb_long
"""
import contextlib, io, json, os, shutil, subprocess, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from PIL import Image
from vtk import facestrip, preset, publish, thumb, video

P = preset.load("presets/thumbnail.json")
LONG = preset.load("presets/camera-horizontal.json")
PIP = preset.load("presets/youtube-horizontal.json")
SHORT = preset.load("presets/tiktok-vertical.json")
THREE = {"time_s": 1, "face_x": 0.5, "title": "Three ways to cut a long video",
         "variants": [{"name": "v1"},
                      {"name": "v2", "layout": "boxed", "title": "Cut a long video in 10 minutes"},
                      {"name": "v3", "layout": "reaction", "title": "Stop cutting by hand"}]}
FF = shutil.which("ffmpeg")


def quiet():
    return contextlib.redirect_stdout(io.StringIO())


def clip(path, size):
    subprocess.run([FF, "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=%s:r=10:d=2" % size, "-c:v", "libx264",
                    "-preset", "ultrafast", "-pix_fmt", "yuv420p", path], check=True)
    return path


class Formats(unittest.TestCase):
    def test_the_kind_picks_the_formats_and_formats_overrides_it(self):
        self.assertEqual(thumb.formats_of({}, "short"), ("vertical", "youtube"))
        self.assertEqual(thumb.formats_of({}, "long"), ("youtube",))
        self.assertEqual(thumb.formats_of({"formats": ["youtube", "vertical"]}, "long"), ("vertical", "youtube"))

    def test_bad_formats_are_refused(self):
        for fs in ([], ["square"], ["youtube", "youtube"], "youtube"):
            with self.subTest(fs=fs), self.assertRaises(SystemExit) as c:
                thumb.validate({"time_s": 1, "title": "t", "formats": fs}, P, "long")
            self.assertIn("formats must be", str(c.exception.code))

    def test_formats_must_keep_every_cover_publish_needs(self):
        for kind, fs, msg in (("long", ["vertical"], "youtube"), ("short", ["youtube"], "vertical and youtube"),
                              ("short", ["vertical"], "vertical and youtube")):  # publish.py needs a short's 16:9 too
            with self.subTest(kind=kind, fs=fs), self.assertRaises(SystemExit) as c:
                thumb.validate({"time_s": 1, "title": "t", "formats": fs}, P, kind)
            self.assertIn("formats must include %s: publish.py needs" % msg, str(c.exception.code))
        thumb.validate({"time_s": 1, "title": "t", "formats": ["youtube", "vertical"]}, P, "short")

    def test_a_long_spec_checks_only_the_formats_it_makes(self):
        # reaction has no kicker in either format; a kicker only in the 9:16 block matters only when the 9:16 is made
        S = {"time_s": 1, "title": "t", "layout": "reaction", "vertical": {"kicker": "K"}}
        thumb.validate(S, P, "long")
        with self.assertRaises(SystemExit): thumb.validate(S, P, "short")
        with self.assertRaises(SystemExit): thumb.validate(dict(S, formats=["youtube", "vertical"]), P, "long")


class FaceFrom16x9(unittest.TestCase):
    def test_a_long_videos_strip_is_its_own_16x9_camera_box(self):
        self.assertEqual(facestrip.strip(P, LONG, captions=False), {"x": 0, "y": 0, "w": 1920, "h": 1080,
                                                                     "canvas": [1920, 1080]})
        self.assertEqual(facestrip.strip(P, PIP, captions=False), {"x": 1392, "y": 762, "w": 480, "h": 270,
                                                                    "canvas": [1920, 1080]})


@unittest.skipUnless(FF, "ffmpeg not installed")
class LongCover(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.media = tempfile.mkdtemp()
        cls.video = clip(os.path.join(cls.media, "clean.mp4"), "1920x1080")
        cls.region = facestrip.strip(P, LONG, captions=False)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.media)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.d = self.tmp.name
        self.addCleanup(self.tmp.cleanup)

    def run_thumb(self, S, out="c", **kw):
        with quiet():
            return thumb.run(self.video, S, P, os.path.join(self.d, out), region=self.region, layout=LONG, **kw)

    def test_three_distinct_16x9_variants_and_no_9x16(self):
        made = self.run_thumb(THREE)
        self.assertEqual(sorted(made), ["cover_v%d_16x9_1280x720.png" % i for i in (1, 2, 3)])
        pics = []
        for p in made.values():
            with Image.open(p) as im: self.assertEqual(im.size, (1280, 720)); pics.append(im.tobytes())
        self.assertEqual(len(set(pics)), 3)
        with open(os.path.join(self.d, "c", "covers.json")) as f: used = json.load(f)
        self.assertEqual({n: {f: e["file"] for f, e in fs.items()} for n, fs in used.items()},
                         {"v%d" % i: {"youtube": "cover_v%d_16x9_1280x720.png" % i} for i in (1, 2, 3)})

    def test_the_9x16_only_on_request(self):
        made = self.run_thumb(dict(THREE, formats=["youtube", "vertical"]))
        self.assertIn("cover_v1_9x16_1080x1920.png", made)
        with self.assertRaises(SystemExit) as c, quiet():
            thumb.run(self.video, THREE, P, os.path.join(self.d, "c2"), only="vertical", region=self.region,
                      layout=LONG)
        self.assertIn('"formats"', str(c.exception.code))

    def test_twin_variants_are_refused_before_writing(self):
        S = dict(THREE, variants=[{"name": "v1"}, {"name": "v2"}])
        with self.assertRaises(SystemExit) as c: self.run_thumb(S)
        self.assertIn("same picture", str(c.exception.code))
        self.assertFalse(os.path.exists(os.path.join(self.d, "c")))

    def test_a_16x9_over_youtubes_limit_is_refused_before_writing(self):
        limits = thumb.thumbnail_limits()
        limits["limits"]["youtube"]["thumbnail"]["max_bytes"] = 1000
        with self.assertRaises(SystemExit) as c: self.run_thumb(THREE, limits=limits)
        self.assertIn("over YouTube's thumbnail limit of 1000", str(c.exception.code))
        self.assertFalse(os.path.exists(os.path.join(self.d, "c")))

    def test_name_reads_the_kind_from_the_videos_preset(self):
        with mock.patch.object(video, "VIDEOS", self.d):
            os.mkdir(os.path.join(self.d, "long"))
            shutil.copy(self.video, os.path.join(self.d, "long", "clean.mp4"))
            with open(os.path.join(self.d, "long", "preset.json"), "w") as f:
                json.dump({"base": "presets/camera-horizontal.json"}, f)
            with open(os.path.join(self.d, "long", "thumb.json"), "w") as f: json.dump(THREE, f)
            with quiet() as out: made = thumb.main(["--name", "long"])
        self.assertEqual(sorted(made), ["cover_v%d_16x9_1280x720.png" % i for i in (1, 2, 3)])
        self.assertIn("w 1920 h 1080", out.getvalue())  # the face strip: the whole 16:9 frame


@unittest.skipUnless(FF, "ffmpeg not installed")
class PictureInPicture(unittest.TestCase):
    """youtube-horizontal: the face strip is the 480x270 picture-in-picture box."""
    @classmethod
    def setUpClass(cls):
        cls.media = tempfile.mkdtemp()
        cls.video = clip(os.path.join(cls.media, "clean.mp4"), "1920x1080")
        cls.region = facestrip.strip(P, PIP, captions=False)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.media)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.d = self.tmp.name
        self.addCleanup(self.tmp.cleanup)

    def run_thumb(self, S):
        with quiet():
            return thumb.run(self.video, S, P, os.path.join(self.d, "c"), region=self.region, layout=PIP)

    def test_the_default_arrangement_refuses_to_enlarge_the_pip_past_max_zoom(self):
        with self.assertRaises(SystemExit) as c: self.run_thumb({"time_s": 1, "face_x": 0.5, "title": "A long one"})
        msg = str(c.exception.code)
        self.assertIn("would be enlarged 2.67x", msg); self.assertIn("layouts.max_zoom 2", msg)
        self.assertFalse(os.path.exists(os.path.join(self.d, "c")))

    def test_screen_banner_still_works(self):
        made = self.run_thumb({"time_s": 1, "title": "A long one", "layout": "screen_banner"})
        self.assertEqual(sorted(made), ["cover_16x9_1280x720.png"])

    def views(self):
        """render/views.json's stretches as facestrip.stretches gives them: pip, then camera, then screen."""
        boxes = facestrip.by_view(self.region, PIP, captions=False)
        return [(0.0, 0.8, "pip", boxes["pip"]), (0.8, 1.6, "camera", boxes["camera"]), (1.6, 2.0, "screen", None)]

    def test_a_time_on_the_camera_view_reads_the_whole_canvas(self):
        S = {"time_s": 1.2, "face_x": 0.5, "title": "A long one"}
        with quiet(), mock.patch.object(thumb, "frame", wraps=thumb.frame) as spy:
            made = thumb.run(self.video, S, P, os.path.join(self.d, "c"), region=self.region, layout=PIP,
                             views=self.views())  # the pip's box would be refused (2.67x): the camera view is not
        self.assertEqual(sorted(made), ["cover_16x9_1280x720.png"])
        self.assertEqual([(c.args[1], c.args[2]["w"], c.args[2]["h"]) for c in spy.call_args_list], [(1.2, 1920, 1080)])
        with self.assertRaises(SystemExit) as c, quiet():  # on the pip stretch: its box, refused as before
            thumb.run(self.video, dict(S, time_s=0.4), P, os.path.join(self.d, "c2"), region=self.region, layout=PIP,
                      views=self.views())
        self.assertIn("would be enlarged 2.67x", str(c.exception.code))

    def test_a_cover_that_draws_a_face_is_refused_on_the_screen_view(self):
        for extra in ({}, {"layout": "reaction"}, {"layout": "boxed"}):  # the default arrangement draws one too
            with self.subTest(**extra), self.assertRaises(SystemExit) as c, quiet():
                thumb.run(self.video, dict(time_s=1.8, face_x=0.5, title="A long one", **extra), P,
                          os.path.join(self.d, "c"), region=self.region, layout=PIP, views=self.views())
            self.assertIn('1.8s is in a "screen" stretch', str(c.exception.code))
            self.assertFalse(os.path.exists(os.path.join(self.d, "c")))

    def test_a_layout_without_a_face_takes_a_time_on_the_screen_view(self):
        S = {"time_s": 1.8, "title": "A long one", "layout": "screen_banner"}
        with quiet(), mock.patch.object(thumb, "frame", wraps=thumb.frame) as spy:
            made = thumb.run(self.video, S, P, os.path.join(self.d, "c"), region=self.region, layout=PIP,
                             views=self.views())
        self.assertEqual(sorted(made), ["cover_16x9_1280x720.png"])
        self.assertEqual([c.args[2]["w"] for c in spy.call_args_list], [1920])  # the slide panel only: no face strip

    def test_the_slide_panel_on_the_camera_view_is_refused(self):
        # the whole canvas is the camera there: screen_banner's screen box would show the camera, not the screen
        with self.assertRaises(SystemExit) as c, quiet():
            thumb.run(self.video, {"time_s": 1.2, "title": "A long one", "layout": "screen_banner"}, P,
                      os.path.join(self.d, "c"), region=self.region, layout=PIP, views=self.views())
        msg = str(c.exception.code)
        self.assertIn('1.2s is in a "camera" stretch', msg)
        self.assertIn("screen box would show the camera", msg)
        self.assertFalse(os.path.exists(os.path.join(self.d, "c")))

    def test_the_sheet_shows_each_times_view(self):
        with quiet(), mock.patch.object(thumb, "frame", wraps=thumb.frame) as spy:
            p = thumb.sheet(self.video, [0.4, 1.2, 1.8], P, self.d, self.region, self.views())
        self.assertEqual([(c.args[1], c.args[2]["w"], c.args[2]["h"]) for c in spy.call_args_list],
                         [(0.4, 480, 270), (1.2, 1920, 1080), (1.8, 1920, 1080)])  # pip box, camera, the screen
        with Image.open(p) as im: self.assertEqual(im.size, (4 * 366, 202 + 6))

    def test_name_sheet_reads_the_videos_views(self):
        with mock.patch.object(video, "VIDEOS", self.d):
            vdir = os.path.join(self.d, "pip"); os.makedirs(os.path.join(vdir, video.RENDER))
            shutil.copy(self.video, os.path.join(vdir, "clean.mp4"))
            with open(os.path.join(vdir, "preset.json"), "w") as f:
                json.dump({"base": "presets/youtube-horizontal.json"}, f)
            with open(os.path.join(vdir, "thumb.json"), "w") as f: json.dump({"time_s": 1, "title": "t"}, f)
            with open(os.path.join(vdir, video.RENDER, video.VIEWS), "w") as f:
                json.dump([{"from": 0, "to": 0.8, "view": "pip"}, {"from": 0.8, "to": 2.0, "view": "camera"}], f)
            with quiet(), mock.patch.object(thumb, "frame", wraps=thumb.frame) as spy:
                thumb.main(["--name", "pip", "--sheet", "0.4,1.2"])
        self.assertEqual([c.args[2]["w"] for c in spy.call_args_list], [480, 1920])


class DefaultZoom(unittest.TestCase):
    def test_the_short_presets_default_16x9_stays_under_max_zoom(self):
        # their covers stay byte-identical: the refusal never fires on them (the pixel-hash test in
        # test_thumb_layouts and ShortUnchanged below check the bytes)
        for name in ("tiktok-vertical", "camera-vertical", "camera-horizontal"):
            R = facestrip.strip(P, preset.load("presets/%s.json" % name), captions=False)
            with self.subTest(preset=name):
                self.assertLessEqual(P["youtube_16x9"]["h"] / min(R["w"], R["h"]), P["layouts"]["max_zoom"])


@unittest.skipUnless(FF, "ffmpeg not installed")
class ShortUnchanged(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.media = tempfile.mkdtemp()
        cls.video = clip(os.path.join(cls.media, "v.mp4"), "1080x1920")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.media)

    def test_a_short_makes_both_formats_written_as_drawn(self):
        with tempfile.TemporaryDirectory() as d:
            v = self.video
            S = {"time_s": 1, "face_x": 0.5, "title": "O chat acha que você é homem?", "variants": [{"name": "A"}]}
            region = facestrip.strip(P, SHORT)
            with quiet(): made = thumb.run(v, S, P, os.path.join(d, "c"), region=region, layout=SHORT)
            self.assertEqual(sorted(made), ["cover_A_16x9_1280x720.png", "cover_A_9x16_1080x1920.png"])
            face = thumb.tune(thumb.frame(v, 1.0, region), P["image"])
            for fmt in thumb.FORMATS:
                with self.subTest(fmt=fmt), quiet():
                    want = os.path.join(d, fmt + ".png")
                    thumb.Cover(P).draw(fmt, face, thumb.resolve(S, S["variants"][0], fmt)).save(want)  # the old write
                with open(want, "rb") as a, open(made[thumb.FILES[fmt] % "_A"], "rb") as b:
                    self.assertEqual(a.read(), b.read())


    def test_only_youtube_over_an_old_covers_json_leaves_publish_refusing_the_missing_9x16(self):
        # covers.json written before thumb.py named the files: --only youtube cannot keep its 9:16 entry
        with tempfile.TemporaryDirectory() as d:
            v = self.video
            S = {"time_s": 1, "face_x": 0.5, "title": "Título", "variants": [{"name": "A"}]}
            out = os.path.join(d, "c"); os.mkdir(out)
            with open(os.path.join(out, "covers.json"), "w") as f:
                json.dump({"A": {"vertical": {"time_s": 1.0, "face_x": 0.5}}}, f)
            with quiet(): thumb.run(v, S, P, out, only="youtube", region=facestrip.strip(P, SHORT), layout=SHORT)
            with open(os.path.join(out, "covers.json")) as f: used = json.load(f)
            covers = {f: publish.png_info(os.path.join(out, f)) for f in os.listdir(out) if f.endswith(".png")}
            errors = publish.cover_errors("A", used, covers, thumb.thumbnail_limits(), "short")
            self.assertTrue(any("lists no 9:16 cover of variant 'A'" in e for e in errors), errors)


if __name__ == "__main__":
    unittest.main()
