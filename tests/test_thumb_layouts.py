"""thumb: named cover layouts (presets/thumbnail.json "layouts", thumb.json "layout") and the default one unchanged.

    bin/test tests.test_thumb_layouts
"""
import contextlib, copy, functools, hashlib, io, json, os, shutil, subprocess, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from PIL import Image, ImageFont
from vtk import brand, preset, thumb, video

P = preset.load("presets/thumbnail.json")
SPEC = {"time_s": 1, "kicker": "CHATGPT", "title": "O chat acha que você é homem?", "highlight": "homem?",
        "footer": "parte 1 de 3", "face_x": 0.4}


def quiet():
    return contextlib.redirect_stdout(io.StringIO())


def strip(size=(1080, 864)):
    """A deterministic picture (two gradients) standing in for a frame of the face strip."""
    g = Image.linear_gradient("L").resize(size)
    return Image.merge("RGB", (g, g.transpose(Image.Transpose.ROTATE_90).resize(size), Image.new("L", size, 90)))


def draw(S, v=None, fmt="vertical", face=None, screen=None, P=P, brand=None):
    o = thumb.resolve(S, v or {}, fmt); o["face_y"] = 0.45
    with quiet(): return thumb.Cover(P, brand).draw(fmt, face or strip(), o, screen)


class DefaultLayout(unittest.TestCase):
    def test_no_layout_is_todays_cover_pixel_for_pixel(self):
        # hashes of the covers before layouts existed: no "layout" must keep every pixel (they change only with
        # Pillow/FreeType or the fonts). Taken with Pillow's basic text layout: where Pillow has raqm (with
        # libfribidi, as on Ubuntu) raqm is its default and places the glyphs differently, so the test asks for the
        # basic one, with thumb's font cache emptied before and after so no other test's font crosses over
        basic = functools.partial(ImageFont.truetype, layout_engine=ImageFont.Layout.BASIC)
        thumb.font.cache_clear(); self.addCleanup(thumb.font.cache_clear)
        self.enterContext(mock.patch.object(ImageFont, "truetype", basic))
        want = {"vertical": "42017461829402302e81072b162b6cf0", "youtube": "dcea28ab493ce6452411cc2177e76f5a"}
        for fmt, md5 in want.items():
            with self.subTest(fmt=fmt):
                self.assertEqual(hashlib.md5(draw(SPEC, fmt=fmt).tobytes()).hexdigest(), md5)


class PresetLayouts(unittest.TestCase):
    def test_every_layout_has_both_formats_and_stays_in_the_safe_band(self):
        for name in ("reaction", "screen_banner", "boxed"):
            for fmt in ("vertical_9x16", "youtube_16x9"):
                self.assertIn("title", P["layouts"][name][fmt])
        thumb.check_layouts(P, "presets/thumbnail.json")

    def test_a_box_out_of_the_safe_band_is_refused(self):
        for box, key, value in (("face", "y", 200), ("title", "h", 2000), ("banner", "x", -10)):
            Q = copy.deepcopy(P)
            L = Q["layouts"]["screen_banner" if box == "banner" else "reaction"]["vertical_9x16"]
            L[box][key] = value
            with self.subTest(box=box), self.assertRaises(SystemExit) as c: thumb.check_layouts(Q, "copy.json")
            m = str(c.exception.code)
            self.assertIn(box, m); self.assertIn("vertical_9x16", m); self.assertIn("safe", m); self.assertIn("copy.json", m)

    def test_layouts_without_max_zoom_are_refused(self):
        Q = copy.deepcopy(P); del Q["layouts"]["max_zoom"]
        with self.assertRaises(SystemExit) as c: thumb.check_layouts(Q, "copy.json")
        self.assertIn("max_zoom", str(c.exception.code)); self.assertIn("copy.json", str(c.exception.code))

    def test_a_layout_missing_a_format_is_refused(self):
        Q = copy.deepcopy(P); del Q["layouts"]["boxed"]["youtube_16x9"]
        with self.assertRaises(SystemExit) as c: thumb.check_layouts(Q)
        self.assertIn("boxed", str(c.exception.code)); self.assertIn("youtube_16x9", str(c.exception.code))


def bbox(im, rgb):
    """The box of the pixels of im close to the colour rgb (None when there are none)."""
    bands = [b.point(lambda v, c=c: 255 if abs(v - c) < 40 else 0) for b, c in zip(im.convert("RGB").split(), rgb)]
    m = Image.new("L", im.size, 0); m.paste(bands[0], mask=bands[1]); m2 = Image.new("L", im.size, 0)
    m2.paste(m, mask=bands[2])
    return m2.getbbox()


RED, BLUE = (255, 0, 0), (0, 0, 255)
SHORT = {"time_s": 1, "title": "A IA mente", "face_x": 0.5}


def box_of(L):
    return (L["x"], L["y"], L["x"] + L["w"], L["y"] + L["h"])


class Drawing(unittest.TestCase):
    def test_each_layout_puts_the_face_in_its_face_box_in_both_formats(self):
        for name in ("reaction", "boxed"):
            for fmt, pf, size in (("vertical", "vertical_9x16", (1080, 1920)), ("youtube", "youtube_16x9", (1280, 720))):
                with self.subTest(layout=name, fmt=fmt):
                    im = draw(dict(SHORT, layout=name), fmt=fmt, face=Image.new("RGB", (1080, 864), RED))
                    self.assertEqual(im.size, size)
                    x0, y0, x1, y1 = bbox(im, RED)
                    want = box_of(P["layouts"][name][pf]["face"])
                    for got, w in zip((x0, y0, x1, y1), want): self.assertLessEqual(abs(got - w), 2)

    def test_reaction_title_is_uppercase(self):
        low, up = draw(dict(SHORT, layout="reaction", title="a ia mente")), draw(dict(SHORT, layout="reaction", title="A IA MENTE"))
        self.assertEqual(low.tobytes(), up.tobytes())

    def test_reaction_title_over_two_lines_is_refused(self):
        with self.assertRaises(SystemExit) as c:
            draw(dict(SHORT, layout="reaction", title="Por que o Claude Code avisa quando faltam 400 mil tokens"))
        self.assertIn("shorten", str(c.exception.code))

    def test_a_strip_too_small_for_the_face_box_is_refused(self):
        with self.assertRaises(SystemExit) as c:  # 300 px tall into a 980 px box: a blurred face
            draw(dict(SHORT, layout="reaction"), face=Image.new("RGB", (1080, 300), RED))
        self.assertIn("face_region", str(c.exception.code)); self.assertIn("max_zoom", str(c.exception.code))

    def test_boxed_draws_the_title_on_boxes_over_the_face(self):
        im = draw(dict(SHORT, layout="boxed"), face=Image.new("RGB", (1080, 864), RED))
        T, Fc = P["layouts"]["boxed"]["vertical_9x16"]["title"], P["layouts"]["boxed"]["vertical_9x16"]["face"]
        x0, y0, x1, y1 = bbox(im, (255, 255, 255)); x1, y1 = x1 - 1, y1 - 1  # the boxes (getbbox: exclusive end)
        self.assertTrue(T["x"] <= x0 and x1 <= T["x"] + T["w"] and T["y"] <= y0 and y1 <= T["y"] + T["h"], (x0, y0, x1, y1))
        self.assertTrue(Fc["y"] < y0 and y1 < Fc["y"] + Fc["h"])  # over the face
        surface = thumb.hexrgb(brand.load(None)["colors"]["surface"])
        self.assertIsNotNone(bbox(im.crop((x0, y0, x1, y1)), surface))  # dark text (the default brand's surface) on them

    def test_boxed_takes_the_hooks_colours_from_the_brand(self):
        # one source for the boxed look: the brand's ink (boxes) and surface (text), as the hook draws it
        B = brand.load(None); B = dict(B, colors=dict(B["colors"], ink="#00FF00", surface="#0000FF"))
        im = draw(dict(SHORT, layout="boxed"), face=Image.new("RGB", (1080, 864), RED), brand=B)
        x0, y0, x1, y1 = bbox(im, (0, 255, 0))
        self.assertIsNotNone(bbox(im.crop((x0, y0, x1, y1)), BLUE))

    def test_boxed_shares_the_hooks_drawing(self):
        from unittest import mock
        from vtk import hook
        with mock.patch.object(hook, "boxed_lines", wraps=hook.boxed_lines) as m:
            draw(dict(SHORT, layout="boxed"))
        self.assertTrue(m.called)

    def test_screen_banner_puts_the_slide_in_the_screen_box_and_a_highlight_banner(self):
        hl = thumb.hexrgb(P["colors"]["highlight"])
        for fmt, pf in (("vertical", "vertical_9x16"), ("youtube", "youtube_16x9")):
            with self.subTest(fmt=fmt):
                im = draw(dict(SHORT, layout="screen_banner"), fmt=fmt, screen=Image.new("RGB", (882, 850), BLUE))
                L = P["layouts"]["screen_banner"][pf]
                for got, w in zip(bbox(im, BLUE), box_of(L["screen"])): self.assertLessEqual(abs(got - w), 2)
                for got, w in zip(bbox(im, hl), box_of(L["banner"])): self.assertLessEqual(abs(got - w), 2)

    def test_screen_banner_without_a_slide_panel_is_refused(self):
        with self.assertRaises(SystemExit) as c: draw(dict(SHORT, layout="screen_banner"))
        self.assertIn("slide", str(c.exception.code))


class Validation(unittest.TestCase):
    def error(self, S):
        with self.assertRaises(SystemExit) as c: thumb.validate(S, P)
        return str(c.exception.code)

    def test_a_layout_per_variant_or_for_all(self):
        thumb.validate({"time_s": 1, "title": "t", "variants": [{"name": "A"}, {"name": "B", "layout": "reaction"}]}, P)
        thumb.validate({"time_s": 1, "title": "t", "layout": "boxed"}, P)
        thumb.validate({"time_s": 1, "title": "t", "layout": "screen_banner", "variants": [{"name": "A"}]}, P)

    def test_unknown_layout_lists_the_valid_ones(self):
        m = self.error({"time_s": 1, "title": "t", "variants": [{"name": "A", "layout": "reactoin"}]})
        self.assertIn("variants[0].layout", m)
        for name in ("reaction", "screen_banner", "boxed"): self.assertIn(name, m)

    def test_layout_is_for_both_formats(self):
        self.assertIn("vertical: unknown key 'layout'",
                      self.error({"time_s": 1, "title": "t", "vertical": {"layout": "boxed"}}))

    def test_a_text_the_layout_has_no_place_for_is_refused(self):
        m = self.error({"time_s": 1, "title": "t", "kicker": "K", "variants": [{"name": "A", "layout": "reaction"}]})
        self.assertIn("kicker", m); self.assertIn("reaction", m); self.assertIn("variant A", m)
        thumb.validate({"time_s": 1, "title": "t", "kicker": "K",
                        "variants": [{"name": "A"}, {"name": "B", "layout": "reaction", "kicker": ""}]}, P)

    def test_a_highlight_on_a_boxed_title_is_refused(self):
        m = self.error({"time_s": 1, "title": "a b", "highlight": "b", "layout": "boxed"})
        self.assertIn("highlight", m); self.assertIn("boxed", m)

    def test_expression(self):
        thumb.validate({"time_s": 1, "title": "t", "expression": "reaction"}, P)
        self.assertIn("expression", self.error({"time_s": 1, "title": "t", "variants": [{"name": "A", "expression": "happy"}]}))


class Expression(unittest.TestCase):
    def test_the_layout_picks_the_expression_and_the_spec_can_override_it(self):
        S = {"variants": [{"name": "A"}, {"name": "B", "layout": "reaction"}, {"name": "C", "layout": "reaction",
                                                                              "expression": "neutral"}]}
        self.assertEqual([thumb.expression_of(S, v, P) for v in S["variants"]], ["neutral", "reaction", "neutral"])
        self.assertEqual(thumb.expression_of({"expression": "reaction"}, {}, P), "reaction")

    def test_face_json_of_another_expression_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "face_reaction.json")
            with open(p, "w") as f: json.dump({"video": "final.mp4", "expression": "neutral", "candidates": []}, f)
            with self.assertRaises(SystemExit) as c: thumb.read_face(p, "final.mp4", expression="reaction")
            self.assertIn("\n  bin/py src/vtk/face.py --video final.mp4 --out %s --expression reaction" % d,
                          str(c.exception.code))

    def test_a_missing_face_json_names_the_command_that_makes_it(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(SystemExit) as c: thumb.read_face(os.path.join(d, "face.json"), "final.mp4")
            self.assertTrue(str(c.exception.code).endswith("run first\n  bin/py src/vtk/face.py --video final.mp4 --out "
                                                           + d), c.exception.code)


FF = shutil.which("ffmpeg")


def make_video(d, seconds=4):
    p = os.path.join(d, "final.mp4")
    subprocess.run([FF, "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1080x1920:r=10:d=%d" % seconds, "-c:v",
                    "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", p], check=True)
    return p


@unittest.skipUnless(FF, "ffmpeg not installed")
class Run(unittest.TestCase):
    def test_auto_reads_the_face_json_of_each_variants_expression(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(video, "VIDEOS", d):
            os.mkdir(os.path.join(d, "clip")); make_video(os.path.join(d, "clip"))
            S = {"title": "A IA mente", "time_s": "auto", "face_x": 0.5,
                 "variants": [{"name": "A"}, {"name": "B", "layout": "reaction"}]}
            with open(os.path.join(d, "clip", "thumb.json"), "w") as f: json.dump(S, f)
            cands = lambda *ts: [{"t": t, "score": 0, "face_x": 0.5, "face_y": 0.5} for t in ts]
            with open(os.path.join(d, "clip", "face.json"), "w") as f:
                json.dump({"video": "final.mp4", "candidates": cands(1.0, 1.5)}, f)
            with quiet(), self.assertRaises(SystemExit) as c: thumb.main(["--name", "clip"])
            self.assertIn("face.py", str(c.exception.code)); self.assertIn("--expression reaction", str(c.exception.code))
            with open(os.path.join(d, "clip", "face_reaction.json"), "w") as f:
                json.dump({"video": "final.mp4", "expression": "reaction", "candidates": cands(2.0, 2.5)}, f)
            with quiet(): made = thumb.main(["--name", "clip"])
            self.assertIn("cover_B_9x16_1080x1920.png", made)
            with open(os.path.join(d, "clip", "covers", "covers.json")) as f: used = json.load(f)
            self.assertEqual((used["A"]["vertical"]["time_s"], used["B"]["vertical"]["time_s"]), (1.0, 2.5))

    def test_screen_banner_takes_the_slide_panel_of_the_videos_layout(self):
        with tempfile.TemporaryDirectory() as d:
            v = make_video(d, 2)
            with quiet(): made = thumb.run(v, dict(SHORT, layout="screen_banner"), P, os.path.join(d, "c"))
            with Image.open(made["cover_9x16_1080x1920.png"]) as im: self.assertEqual(im.size, (1080, 1920))
            with quiet(), self.assertRaises(SystemExit) as c:  # camera only: no slide panel
                thumb.run(v, dict(SHORT, layout="screen_banner"), P, os.path.join(d, "c2"),
                          layout=preset.load("presets/camera-vertical.json"))
            self.assertIn("slide", str(c.exception.code))


if __name__ == "__main__":
    unittest.main()
