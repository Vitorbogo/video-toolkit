"""A video's palette (src/vtk/palette.py): the shipped files and their contrast, what a palette changes and what it
doesn't, the refusals, and that a video without one renders under the same cache keys as before palettes existed.

    bin/test tests.test_palette
"""
import contextlib, io, json, os, shutil, sys, tempfile, unittest
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media
from media import dump
from vtk import authors, brand, ff, illustration, palette, preset, render, thumb, variants, video

SHIPPED = ("black", "graphite", "light", "navy")
SLOTS = ("ground", "surface", "line", "ink", "muted", "accent", "success", "danger")
VERTICAL, HORIZONTAL = (os.path.join(ROOT, "presets", f"{n}.json") for n in ("tiktok-vertical", "youtube-horizontal"))
HOOK = {"text": "Nobody tells you", "style": "boxed", "until": 0.5}


def contrast(a, b):
    """WCAG 2 contrast, written out here: brand.contrast is what the code under test refuses with."""
    def light(c):
        ch = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        ch = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in ch]
        return sum(k * x for k, x in zip((0.2126, 0.7152, 0.0722), ch)) + 0.05
    x, y = light(a), light(b)
    return max(x, y) / min(x, y)


def rgb(c):
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


class Case(unittest.TestCase):
    """A temp profile/ and videos/, so no test reads the real ones."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        for mod, name in ((authors, "PROFILES"), (video, "VIDEOS")):
            d = os.path.join(self.tmp, name.lower()); os.mkdir(d)
            p = mock.patch.object(mod, name, d); p.start(); self.addCleanup(p.stop)

    def own(self, name, text=None, author="ana", **over):
        """An author's own palette file: navy with `over` (a slot None: left out), or `text` as it is."""
        d = os.path.join(authors.PROFILES, author, "palettes"); os.makedirs(d, exist_ok=True)
        with open(os.path.join(palette.DIR, "navy.json"), encoding="utf-8") as f: pal = {**json.load(f), **over}
        with open(os.path.join(d, f"{name}.json"), "w", encoding="utf-8") as f:
            f.write(text if text is not None else json.dumps({k: v for k, v in pal.items() if v is not None}))

    def video(self, edit=None, own=None, name="clip"):
        d = os.path.join(video.VIDEOS, name); os.makedirs(d, exist_ok=True)
        dump(edit or {}, os.path.join(d, "edit.json"))
        if own is not None: dump(own, os.path.join(d, "preset.json"))
        dump([{"s": 0, "e": 1, "ev": [], "wt": []}], os.path.join(d, "plan.json"))
        return video.Video(name)

    def refused(self, f, *a):
        with self.assertRaises(SystemExit) as c: f(*a)
        return str(c.exception.code)


class Shipped(Case):
    def test_the_four_and_their_slots(self):
        self.assertEqual(palette.names(), sorted(SHIPPED))
        for n in SHIPPED: self.assertEqual(sorted(palette.load(n)), sorted(SLOTS), n)

    def test_text_reads_in_every_palette(self):
        """ink, muted and the readable twins of the accent and the success, on the ground and the surface; what is
        drawn on the accent; the captions' text and spoken word on their outline."""
        for n in SHIPPED:
            for p in (VERTICAL, HORIZONTAL):
                c = palette.of(p, None, n)
                b, sub = c.brand["colors"], c.preset["subtitles"]
                text = {"ink": b["ink"], "muted": b["muted"], **brand.text_vars(c.brand, c.ground)}
                pairs = [(k, v, on, {"ground": c.ground, "surface": b["surface"]}[on])
                         for k, v in text.items() for on in ("ground", "surface")]
                pairs.append(("accent-ink", illustration.accent_vars(c.brand, c.ground, "flat-icons")["accent-ink"],
                              "accent", b["accent"]))
                pairs += [(f"caption {k}", sub[k], "its outline", sub["outline_color"]) for k in ("color", "highlight")]
                for what, color, on, under in pairs:
                    with self.subTest(palette=n, text=what, on=on):
                        self.assertGreaterEqual(contrast(color, under), 4.5)

    def test_navy_is_the_default_look(self):
        c, base = palette.of(VERTICAL, None, "navy"), palette.of(VERTICAL)
        self.assertEqual((c.brand, c.ground), (base.brand, base.ground))
        self.assertEqual(c.preset["subtitles"]["highlight"], base.preset["subtitles"]["highlight"])


class Order(Case):
    def test_default_then_the_authors_brand_then_the_palette(self):
        os.makedirs(os.path.join(authors.PROFILES, "ana"))
        dump({"colors": {"accent": "#00AAFF"}, "fonts": {"title": {"family": "Mine", "file": "x.ttf"}},
              "styles": {"whiteboard": {"board": "#0F3D2E"}}}, os.path.join(authors.PROFILES, "ana", "brand.json"))
        without = palette.of_video(self.video({"author": "ana"}))
        self.assertEqual(without.brand["colors"]["accent"], "#00AAFF")
        c = palette.of_video(self.video({"author": "ana", "palette": "graphite"}))
        self.assertEqual({"ground": c.ground, **c.brand["colors"]}, palette.load("graphite"))
        self.assertEqual((c.brand["fonts"]["title"]["family"], c.brand["styles"]), ("Mine", without.brand["styles"]))

    def test_the_captions_follow_it_and_stay_light_on_dark(self):
        for name, outline in (("graphite", "#161615"), ("light", "#1D1D1A")):  # the ground; on light, the ink
            sub = palette.of(VERTICAL, None, name).preset["subtitles"]
            self.assertEqual((sub["color"], sub["highlight"], sub["outline_color"]),
                             ("#FFFFFF", palette.load(name)["accent"], outline))

    def test_an_authors_own_palette_is_theirs_alone(self):
        self.own("sand", ground="#201810"); self.own("x", author="bia")
        self.assertEqual(palette.of_video(self.video({"author": "ana", "palette": "sand"})).ground, "#201810")
        msg = self.refused(palette.of_video, self.video({"author": "bia", "palette": "sand"}))
        self.assertIn("'sand'", msg); self.assertIn("black, graphite, light, navy, x", msg)


class Refusals(Case):
    def load(self, **kw):
        self.own("mine", **kw)
        return self.refused(palette.load, "mine", "ana")

    def test_an_unknown_name_lists_the_palettes(self):
        for name in ("graphit", "../palettes/navy", 3, ["navy"]):
            msg = self.refused(palette.of_video, self.video({"palette": name}))
            self.assertIn(repr(name), msg); self.assertIn("graphite", msg)
        self.assertIn("null", self.refused(palette.of_video, self.video({"palette": None})))

    def test_a_bad_file_names_the_slot(self):
        self.assertRegex(self.load(line=None), r"mine\.json has no line ")
        self.assertRegex(self.load(paper="#FFFFFF"), r"mine\.json has an unknown slot paper ")
        for bad in ("#FFF", "0x141B2D", "red", 7):
            self.assertRegex(self.load(danger=bad), r"mine\.json: danger must be a #RRGGBB color")
        self.assertIn("mine.json", self.load(text="{"))
        self.assertIn("JSON object", self.load(text="[]"))

    def test_text_that_does_not_read_is_refused(self):
        msg = self.load(muted="#5A6480")  # 2.9:1 on navy's ground, by hand
        self.assertRegex(msg, r"mine\.json: muted #5A6480 reaches 2\.\d\d:1 on ground #141B2D")

    def test_a_preset_of_the_videos_own_that_sets_a_color_is_refused_naming_both(self):
        base = "presets/tiktok-vertical.json"
        for own, key in (({"base": base, "canvas": {"bg": "0x000000"}}, "canvas.bg"),
                         ({"base": base, "subtitles": {"highlight": "#FFFFFF"}}, "subtitles.highlight"),
                         ({"base": base, "subtitles": {"outline_color": "#000000"}}, "subtitles.outline_color")):
            msg = self.refused(palette.of_video, self.video({"palette": "black"}, own))
            for part in ('"palette" "black"', key, os.path.join("clip", "preset.json")): self.assertIn(part, msg)
            palette.of_video(self.video({}, own))  # no palette: the preset's own color stands
        mid = os.path.join(self.tmp, "mid.json")  # one between the video's and the shipped base counts too
        dump({"base": base, "canvas": {"bg": "0x000000"}}, mid)
        self.assertIn("mid.json", self.refused(palette.of_video, self.video({"palette": "black"}, {"base": mid})))
        palette.of_video(self.video({"palette": "black"}, {"base": base, "canvas": {"fps": 60}, "subtitles": {"size": 50}}))


# clip_hash of one captioned clip with a hook, by preset, taken with the code from before palettes (5f19ed7). A
# change here renders every existing video again: only on purpose (render.VERSION, a shipped preset's value).
KEYS = {"tiktok-vertical": "9f0ab13362d1b1f0c4bdca962272b2462fc0a6adda7a642e91db0a54819fe568",
        "youtube-horizontal": "95c94aec2be9412a3025451e34cd8b723ef39ce9fbafbf65d41a4f9788f6d470"}


def key(P, b):
    """That clip's hash with preset P and brand b."""
    clip = {"s": 0.0, "e": 1.0, "ev": [[0.0, 0.9, "one two"]], "wt": [[0.0, 0.4]]}
    if P.get("views"): clip.update(view="pip", frame={"border": 8, "radius": 0, "color": b["colors"]["line"]})
    with mock.patch.object(render.os, "stat", lambda p: SimpleNamespace(st_size=1000, st_mtime=1.0)):
        return render.clip_hash(clip, 1.0, P, "", 0.5, "30", "/rec.mkv", lang="en",
                                hook={"spec": HOOK, "end": 0.5}, brand=b)


class Main(Case):
    """What render.py's and variants.py's main() hand to render_plan."""

    def main(self, argv, module=render):
        calls = []
        def fake(plan, P, vid, out, **kw):
            calls.append(dict(P=P, **kw))
            raise render.RenderError("stop here")
        with mock.patch.object(render, "render_plan", fake), contextlib.redirect_stdout(io.StringIO()), \
                self.assertRaises(SystemExit) as c:
            module.main(argv)
        self.assertIn("stop here", str(c.exception.code))
        return calls[0]

    def test_without_a_palette_nothing_changes(self):
        for name, want in KEYS.items():
            path = os.path.join(ROOT, "presets", f"{name}.json")
            self.video({"hook": HOOK}, {"base": f"presets/{name}.json"})
            c = self.main(["--name", "clip", "--video", "rec.mkv", "--preview"])
            self.assertEqual((c["P"], c["brand"]), (preset.load(path), brand.load(None)))
            self.assertEqual(key(c["P"], c["brand"]), want, f"{name}: every existing video would render again")

    def test_a_video_that_draws_no_brand_still_needs_no_author(self):
        for a in ("ana", "bia"): os.makedirs(os.path.join(authors.PROFILES, a))
        self.video({})
        self.assertIsNone(self.main(["--name", "clip", "--video", "rec.mkv", "--preview"])["brand"])

    def test_the_palette_reaches_the_background_the_captions_the_hook_and_the_frame(self):
        seen = set(KEYS.values())
        for name in KEYS:
            for pal in SHIPPED:
                self.video({"hook": HOOK, "palette": pal}, {"base": f"presets/{name}.json"})
                c = self.main(["--name", "clip", "--video", "rec.mkv", "--preview"])
                slots = palette.load(pal)
                self.assertEqual(c["P"]["canvas"]["bg"], "0x" + slots["ground"][1:])
                self.assertEqual(c["P"]["subtitles"]["highlight"], slots["accent"])
                self.assertEqual(c["brand"]["colors"], {k: v for k, v in slots.items() if k != "ground"})
                seen.add(key(c["P"], c["brand"]))
        self.assertEqual(len(seen), 10)  # each palette its own clips, on each preset

    def test_variants_draw_in_it_too(self):
        v = self.video({"palette": "light"}, {"base": "presets/youtube-horizontal.json"})
        dump([{"s": 0, "e": 3, "ev": [], "wt": []}, {"s": 4, "e": 7, "ev": [], "wt": []}], v.path("plan.json"))
        c = self.main(["--name", "clip", "--video", "rec.mkv", "--join", "0"], variants)
        self.assertEqual((c["P"]["canvas"]["bg"], c["brand"]["colors"]["line"]), ("0xE6E6E0", "#CFCFC6"))

    def test_the_covers_keep_the_authors_brand(self):
        v = self.video({"palette": "light"})
        self.assertEqual(thumb.cover_brand(v, None), brand.load(None))


def project(v, name=None, own=None):
    """A stand-in illustration of video v, drawn in palette `name`: brand.css as init writes it, a page, the record."""
    c = palette.of(own or VERTICAL, None, name)
    assets = v.path("illustration", "assets")
    extra = illustration.style_vars(c.brand, c.ground, "whiteboard", "black")
    with contextlib.redirect_stderr(io.StringIO()):
        brand.write_css(c.brand, c.ground, assets, {**extra, **illustration.panel_of(c.preset).css_vars()}, c.name)
    with open(v.path("illustration", "index.html"), "w") as f:
        f.write("<style>\n.a { color: var(--accent); }\n.b { border-color: var(--accent); }\n</style> the author's words")
    dump({"style": "whiteboard", "variant": "black"}, v.path("illustration", "style.json"))
    with open(v.path("illustration.mp4"), "w") as f: f.write("rendered")
    return os.path.join(assets, "brand.css")


def text(p):
    with open(p, encoding="utf-8") as f: return f.read()


class Illustration(Case):
    def recolor(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            illustration.main(["recolor", "--name", "clip"])
        return err.getvalue()

    def check(self):
        return self.refused(illustration.main, ["check", "--name", "clip"])

    def test_recolor_changes_the_colors_and_nothing_else(self):
        v = self.video({"palette": "light"}); css = project(v); page = text(v.path("illustration", "index.html"))
        fresh = os.path.join(self.tmp, "fresh"); before = sorted(os.listdir(os.path.dirname(css)))
        self.assertIn("recolor --name clip", self.check())
        err = self.recolor()
        self.assertIn("index.html:2 writes in --accent", err); self.assertNotIn("index.html:3", err)
        os.makedirs(fresh); w = self.video({"palette": "light"}, name="fresh")
        self.assertEqual(text(css), text(project(w, "light")))  # as init would write it today
        self.assertEqual(text(v.path("illustration", "index.html")), page)
        self.assertEqual(sorted(os.listdir(os.path.dirname(css))), before)
        self.assertFalse(os.path.exists(v.path("illustration.mp4")))  # drawn in the old colors
        self.assertRegex(self.check(), "render it first")  # past the colors: only the render is missing

    def test_a_second_recolor_keeps_the_render(self):
        v = self.video({"palette": "light"}); project(v, "light")
        self.recolor()
        self.assertTrue(os.path.exists(v.path("illustration.mp4")))

    def test_the_palette_taken_out_is_another_palette_too(self):
        v = self.video({}); project(v, "graphite")
        self.assertRegex(self.check(), r'drawn with palette "graphite", and the video has no palette')
        self.recolor()
        self.assertNotIn("palette:", text(v.path("illustration", "assets", "brand.css")))

    def test_a_palette_whose_file_changed_is_noticed(self):
        self.own("sand"); v = self.video({"author": "ana", "palette": "sand"}); project(v, "navy")
        self.recolor(); self.own("sand", ground="#201810")
        self.assertIn("whose colors changed since", self.check())

    def test_without_a_palette_an_older_illustration_is_left_alone(self):
        """The author's brand.json changed since it was made: as before palettes, not a refusal."""
        v = self.video({}); css = project(v)
        with open(css, "w", encoding="utf-8") as f: f.write(":root {\n  --ground: #141B2D;\n  --accent: #00AAFF;\n}\n")
        self.assertIsNone(palette.stale_illustration(v, palette.of_video(v)))
        with open(css, "w", encoding="utf-8") as f: f.write("body {}\n")
        self.assertIsNone(palette.stale_illustration(v, palette.of_video(v)))

    def test_recolor_needs_a_project(self):
        self.video({})
        self.assertIn("run `init` first", self.refused(illustration.main, ["recolor", "--name", "clip"]))

    def test_render_refuses_the_videos_illustration_in_other_colors(self):
        v = self.video({"palette": "light"}); project(v)
        msg = self.refused(render.main, ["--name", "clip", "--video", "r.mkv", "--preview", "--panel", v.path("illustration.mp4")])
        self.assertIn("recolor --name clip", msg)


@media.skip_without_ffmpeg
class Rendered(Case):
    """A real render of a video, then the same one in a palette, then in another."""

    def test_a_palette_redoes_the_clips_and_not_the_sound(self):
        rec = media.recording(os.path.join(self.tmp, "rec.mkv"), 2)
        tiny = media.tiny_preset(os.path.join(self.tmp, "tiny.json"))
        v = self.video({"palette": "light"}, {"base": tiny, "subtitles": {"size": 30, "outline": 2, "margin_v": 10,
                                                                          "max_chars_per_line": 8}})
        dump([{"s": 0.0, "e": 0.5, "ev": [[0.0, 0.5, "WWWW"]], "wt": [[0.0]]}, {"s": 1.0, "e": 1.5, "ev": [], "wt": []}],
             v.path("plan.json"))

        def run(pal):
            dump({"palette": pal} if pal else {}, v.path("edit.json"))
            with contextlib.redirect_stdout(io.StringIO()):
                return render.main(["--name", "clip", "--video", rec, "--scale", "1", "--crf", "10", "--out", v.path("o")])

        def pixels(r, t):
            raw = ff.grab(r.final, t, None, (180, 320))
            return [tuple(raw[i:i + 3]) for i in range(0, len(raw), 3)]
        near = lambda a, b: max(abs(x - y) for x, y in zip(a, b)) <= 6
        first = run(None); sound = os.stat(v.path("o", "sound.wav")).st_mtime_ns
        self.assertEqual(run(None).rendered, [])
        for pal in ("light", "graphite"):
            slots, r = palette.load(pal), run(pal)
            self.assertEqual(r.rendered, [0, 1]); self.assertFalse(set(r.files) & set(first.files))
            px = pixels(r, 0.2)
            self.assertTrue(near(px[104 * 180 + 3], rgb(slots["ground"])), px[104 * 180 + 3])  # between the panels
            self.assertGreater(sum(near(p, rgb(slots["accent"])) for p in px[262 * 180:]), 50)  # the spoken word
        self.assertEqual(os.stat(v.path("o", "sound.wav")).st_mtime_ns, sound)


if __name__ == "__main__":
    unittest.main()
