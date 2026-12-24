"""A video's palette (src/vtk/palette.py): the shipped files and their contrast, what a palette changes and what it
doesn't, the refusals, and that a video without one renders under the same cache keys as before palettes existed.

    bin/test tests.test_palette
"""
import contextlib, io, json, os, re, shutil, sys, tempfile, unittest
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media
from media import dump
from vtk import authors, brand, ff, illustration, palette, preset, render, thumb, variants, video

SHIPPED = ("graphite", "black", "light", "navy")  # in the order an author is shown them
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
        self.assertEqual(palette.names(), list(SHIPPED))
        for n in SHIPPED: self.assertEqual(set(palette.load(n)) - {"accent_text"}, set(SLOTS), n)

    def test_only_light_moves_the_accent_for_text(self):
        """On the dark ones, and with no palette, --accent-text is the accent: what writes in it kept its pixels."""
        for n in (None, *SHIPPED):
            c = palette.of(VERTICAL, None, n)
            want = "#8F5600" if n == "light" else c.brand["colors"]["accent"]
            self.assertEqual(brand.text_vars(c.brand, c.ground)["accent-text"], want, n)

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

    def test_the_captions_are_light_on_a_dark_palette_and_dark_on_a_light_one(self):
        """By ground against ink, not by name: "sand" is a light one with no accent_text, so its accent moved to read."""
        self.own("sand", ground="#F0E6D0", surface="#FFFDF8", ink="#201810", muted="#5A4A38", accent="#FFC021")
        moved = brand.readable("#FFC021", "#201810", ("#F0E6D0", "#FFFDF8"))
        for name, look in (("navy", ("#FFFFFF", "#F5A623", "#141B2D")), ("graphite", ("#FFFFFF", "#F5A623", "#161615")),
                           ("black", ("#FFFFFF", "#F5A623", palette.load("black")["ground"])),
                           ("light", ("#1D1D1A", "#8F5600", "#FFFFFF")), ("sand", ("#201810", moved, "#FFFDF8"))):
            sub = palette.of(VERTICAL, "ana", name).preset["subtitles"]
            self.assertEqual((sub["color"], sub["highlight"], sub["outline_color"]), look, name)
            self.assertTrue(sub["descender_room"])  # another outline than the ground: it must not be cut
        self.assertNotIn("descender_room", palette.of(VERTICAL).preset["subtitles"])

    def test_an_authors_own_palette_is_theirs_alone(self):
        self.own("sand", ground="#201810"); self.own("x", author="bia")
        self.assertEqual(palette.of_video(self.video({"author": "ana", "palette": "sand"})).ground, "#201810")
        msg = self.refused(palette.of_video, self.video({"author": "bia", "palette": "sand"}))
        self.assertIn("'sand'", msg); self.assertIn("graphite, black, light, navy, x", msg)


    def test_the_authors_file_wins_over_a_shipped_one_of_the_same_name(self):
        self.own("graphite", ground="#201810")
        self.assertEqual(palette.of_video(self.video({"author": "ana", "palette": "graphite"})).ground, "#201810")

    def test_an_accent_text_goes_with_its_accent(self):
        """The author's own belongs to their accent, not to a palette's."""
        os.makedirs(os.path.join(authors.PROFILES, "ana"))
        dump({"colors": {"accent": "#7C5CFF", "accent_text": "#A08CFF"}}, os.path.join(authors.PROFILES, "ana", "brand.json"))
        for edit, want in (({}, "#A08CFF"), ({"palette": "graphite"}, palette.load("graphite")["accent"]),
                           ({"palette": "light"}, "#8F5600")):
            c = palette.of_video(self.video({"author": "ana", **edit}))
            self.assertEqual(brand.text_vars(c.brand, c.ground)["accent-text"], want, edit)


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

    def test_a_name_that_is_no_slug_is_refused(self):
        for name in ("warm sand", "Sand"):
            self.own(name)
            self.assertIn("slug", self.refused(palette.of_video, self.video({"author": "ana", "palette": name})))

    def test_text_that_does_not_read_is_refused(self):
        """Each text color on each ground, alone: the others read on both."""
        white, black = {"ground": "#FFFFFF", "surface": "#FFFFFF"}, {"ink": "#000000", "muted": "#000000"}
        for slot in ("ink", "muted", "accent_text"):
            for on in ("ground", "surface"):
                over = {**white, **black, slot: "#767676", on: "#EEEEEE"}  # 4.54:1 on white, 3.92:1 on #EEEEEE
                if slot != "accent_text": over["accent_text"] = "#000000"
                self.assertRegex(self.load(**over), rf"mine\.json: {slot} #767676 reaches 3\.9\d:1 on {on} #EEEEEE")

    def test_a_preset_of_the_videos_own_that_sets_a_color_is_refused_naming_both(self):
        base = "presets/tiktok-vertical.json"
        for own, key in (({"base": base, "canvas": {"bg": "0x000000"}}, "canvas.bg"),
                         ({"base": base, "subtitles": {"highlight": "#FFFFFF"}}, "subtitles.highlight"),
                         ({"base": base, "subtitles": {"outline_color": "#000000"}}, "subtitles.outline_color")):
            msg = self.refused(palette.of_video, self.video({"palette": "black"}, own))
            for part in ('"palette" "black"', key, os.path.join("clip", "preset.json")): self.assertIn(part, msg)
            palette.of_video(self.video({}, own))  # no palette: the preset's own color stands
        own = {"base": base, "subtitles": {"color": "#FFEE00"}}  # a light palette sets it, a dark one doesn't
        self.assertIn("subtitles.color", self.refused(palette.of_video, self.video({"palette": "light"}, own)))
        self.assertEqual(palette.of_video(self.video({"palette": "black"}, own)).preset["subtitles"]["color"], "#FFEE00")
        whole = preset.load(VERTICAL)  # copied whole, with no "base": all of it is the video's own
        self.assertIn("canvas.bg", self.refused(palette.of_video, self.video({"palette": "black"}, whole)))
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
                self.assertEqual(c["P"]["subtitles"]["highlight"], slots.get("accent_text", slots["accent"]))
                self.assertEqual(c["brand"]["colors"], {k: v for k, v in slots.items() if k != "ground"})
                seen.add(key(c["P"], c["brand"]))
        self.assertEqual(len(seen), 10)  # each palette its own clips, on each preset

    def test_variants_draw_in_it_too(self):
        v = self.video({"palette": "light"}, {"base": "presets/youtube-horizontal.json"})
        dump([{"s": 0, "e": 3, "ev": [], "wt": []}, {"s": 4, "e": 7, "ev": [], "wt": []}], v.path("plan.json"))
        c = self.main(["--name", "clip", "--video", "rec.mkv", "--join", "0"], variants)
        self.assertEqual((c["P"]["canvas"]["bg"], c["brand"]["colors"]["line"]), ("0xE6E6E0", "#CFCFC6"))
        dump({}, v.path("edit.json"))  # without one, as before palettes: no brand of its own (#188)
        self.assertIsNone(self.main(["--name", "clip", "--video", "rec.mkv", "--join", "0"], variants)["brand"])

    def test_the_videos_illustration_in_other_colors_is_refused_and_no_other_panel(self):
        v = self.video({"palette": "light"})
        os.makedirs(v.path("illustration", "assets")); write(v.path("illustration", "assets", "brand.css"), EDITED)
        argv = lambda name: ["--name", "clip", "--video", "r.mkv", "--preview", "--panel", v.path(name)]
        self.assertIn("recolor --name clip", self.refused(render.main, argv("illustration.mp4")))
        relative = os.path.relpath(v.path("illustration.mp4"))
        self.assertIn("recolor --name clip", self.refused(render.main, argv("illustration.mp4")[:-1] + [relative]))
        self.assertTrue(self.main(argv("other.mp4"))["panel"].endswith("other.mp4"))

    def test_the_covers_keep_the_authors_brand(self):
        v = self.video({"palette": "light"})
        self.assertEqual(thumb.cover_brand(v, None), brand.load(None))


def text(p):
    with open(p, encoding="utf-8", newline="") as f: return f.read()


def write(p, content):
    with open(p, "w", encoding="utf-8", newline="") as f: f.write(content)


# A brand.css as init wrote it before palettes (no record of its colors, no --accent-text), edited by hand since: a
# comment above, other spacing, an unspaced variable, a property that is no variable, a line end of Windows'.
EDITED = ("/* the author's: --accent: #000000; :root { } */\r\n:root{\n  --ground:#141B2D; --surface : #1E2A44;\n"
          "  --line: #2E3A57;\n  --ink: #ffffff; /* white */\n  --muted: #8A96B5;\n  --accent: #F5A623 !important;\n"
          "  --sky:#87CEEB;\n  color-scheme: dark;\n  --success: #3DDC84;\n  --danger: #FF5A5A }\n"
          "body::before { content: \":root{--accent: #FF0000;}\"; }\n.a::before { content: \"; :root{--accent: #FF0000;}\"; }\n"
          ".b::before { content: '} :root{--accent: #FF0000;}'; }\n.mine { --accent: #123456; }\n")


class Illustration(Case):
    """init, recolor, check --name and the catalog commands, with a stand-in for HyperFrames and the bundler."""

    def setUp(self):
        super().setUp()
        def hf(args, cwd):
            if args[0] == "init": os.makedirs(os.path.join(cwd, args[1]))
        for mod, name, stub in ((illustration, "run_hf", hf), (illustration.jsbundle, "bundle", lambda entry, out: write(out, ""))):
            p = mock.patch.object(mod, name, stub); p.start(); self.addCleanup(p.stop)

    def run_main(self, *argv):
        """(stdout, stderr) of illustration.py argv."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): illustration.main(list(argv))
        return out.getvalue(), err.getvalue()

    def made(self, edit=None, style="cards", variant="default", name="clip", now=None):
        """A video whose illustration was made with edit.json `edit` and rendered; `now`: its edit.json since."""
        v = self.video(edit, name=name)
        self.run_main("init", "--name", name, "--style", style, "--variant", variant, "--duration", "5")
        write(v.path("illustration.mp4"), "rendered")
        return self.video(now if now is not None else edit, name=name)

    def recolor(self):
        return self.run_main("recolor", "--name", "clip")

    def check(self):
        """What check --name says: a video with no real illustration.mp4 always stops at one refusal or another."""
        return self.refused(illustration.main, ["check", "--name", "clip"])

    def css(self, v):
        return v.path("illustration", "assets", "brand.css")

    def current(self, v):
        self.assertIsNone(palette.stale_illustration(v, palette.of_video(v)))

    def test_init_draws_in_the_palette_and_records_it(self):
        v = self.made({"palette": "light"})
        css = text(self.css(v))
        for name, value in (("ground", "#E6E6E0"), ("accent", "#FFC021"), ("accent-text", "#8F5600"),
                            ("key-ink", "#1D1D1A"), ("key-fill", "#FFC021")):
            self.assertIn(f"--{name}: {value};", css)
        self.assertNotIn("accent_text", css)
        drawn = video.load(v.path("illustration", "style.json"))["drawn"]
        self.assertEqual((drawn["palette"], drawn["colors"]["ground"]), ("light", "#E6E6E0"))
        self.current(v)

    def test_recolor_is_init_in_the_new_colors(self):
        """Each style with a variable of its own that follows the palette, and the page's text left alone."""
        for style, variant in (("cards", "default"), ("flat-icons", "tile"), ("kinetic", "word"), ("screens", "chat"), ("whiteboard", "black")):
            with self.subTest(style=style):
                v = self.made({}, style, variant, now={"palette": "light"})
                page = v.path("illustration", "index.html"); write(page, text(page) + "<!-- the author's words -->"); was = text(page)
                self.assertIn("recolor --name clip", self.check())
                self.recolor()
                self.assertEqual(text(self.css(v)), text(self.css(self.made({"palette": "light"}, style, variant, "fresh"))))
                self.assertEqual(text(page), was); self.current(v)
                self.assertRegex(self.check(), "render it first")  # past the colors: only the render is missing
                shutil.rmtree(v.path("illustration")); shutil.rmtree(os.path.join(video.VIDEOS, "fresh"))

    def test_recolor_leaves_every_other_byte_of_an_edited_file(self):
        v = self.made({}, now={"palette": "light"}); write(self.css(v), EDITED)
        out, _ = self.recolor()
        want = EDITED
        for old, new in (("ground:#141B2D", "ground:#E6E6E0"), ("--surface : #1E2A44", "--surface : #FFFFFF"),
                         ("#2E3A57", "#CFCFC6"), ("--ink: #ffffff", "--ink: #1D1D1A"), ("#8A96B5", "#64645C"),
                         ("#F5A623 !important", "#FFC021 !important"), ("#3DDC84", "#17834A"), ("#FF5A5A }", "#CC2F26 }"),
                         ("\n:root{", "\n:root{\n  --accent-text: #8F5600;\n  --success-text: " + brand.text_vars(
                             palette.of_video(v).brand, "#E6E6E0")["success-text"] + ";\n  --accent-ink: #1D1D1A;"
                             "\n  --key-ink: #1D1D1A;\n  --key-fill: #FFC021;")):
            self.assertEqual(want.count(old), 1, old); want = want.replace(old, new)
        self.assertEqual(text(self.css(v)), want)
        for line in ("--accent: #F5A623 -> #FFC021", "--ink: #ffffff -> #1D1D1A", "--accent-text: (none) -> #8F5600"):
            self.assertIn(line, out)
        self.assertNotIn("sky", out); self.current(v)
        self.assertNotIn("->", self.recolor()[0])  # nothing left to change

    def test_a_file_edited_by_hand_is_not_another_palette(self):
        for edit in ({}, {"palette": "light"}):
            v = self.made(edit); css = self.css(v)
            write(css, "/* mine */\n" + text(css).replace("--accent: ", "--accent:   ").replace("--danger: #", "--danger: #0"))
            self.current(v); shutil.rmtree(v.path("illustration"))

    def test_one_made_before_palettes(self):
        """No record: fine without a palette, whatever its colors; with one, stale until recolor."""
        v = self.made({}); write(self.css(v), EDITED)
        dump({"style": "cards", "variant": "default", "created": "2026-12-01"}, v.path("illustration", "style.json"))
        self.current(v)
        v = self.video({"palette": "navy"})
        self.assertRegex(self.check(), r'drawn with no palette, and the video has palette "navy": run .*recolor --name clip')
        self.recolor(); self.current(v)
        self.assertEqual(video.load(v.path("illustration", "style.json"))["created"], "2026-12-01")
        os.remove(v.path("illustration", "style.json")); write(self.css(v), EDITED)  # nor a style.json: cards
        self.recolor(); self.current(v)

    def test_the_old_render_is_moved_aside_never_deleted(self):
        v = self.made({"palette": "graphite"}, now={"palette": "light"})
        write(v.path("illustration.old-1.mp4"), "an earlier one")
        _, err = self.recolor()
        self.assertIn("illustration.old-2.mp4", err)
        self.assertEqual([text(v.path(f"illustration.old-{n}.mp4")) for n in (1, 2)], ["an earlier one", "rendered"])
        self.assertFalse(os.path.exists(v.path("illustration.mp4")))

    def test_the_render_stays_when_no_drawn_color_changed(self):
        v = self.made({}); css = self.css(v)  # navy is the default look; an older file only gains the text colors
        write(css, "".join(line for line in text(css).splitlines(True) if "-text:" not in line))
        dump({"style": "cards", "variant": "default"}, v.path("illustration", "style.json"))
        self.video({"palette": "navy"}); out, err = self.recolor()
        self.assertIn("--accent-text: (none) -> #F5A623", out); self.assertNotIn("old", err)
        self.assertTrue(os.path.exists(v.path("illustration.mp4")))

    def test_the_render_goes_when_only_the_record_differs(self):
        """brand.css given the new colors by hand: the render is still in the ones recorded."""
        v = self.made({"palette": "graphite"}, now={"palette": "light"})
        write(self.css(v), text(self.css(self.made({"palette": "light"}, name="fresh"))))
        out, err = self.recolor()
        self.assertNotIn("->", out); self.assertIn("illustration.old-1.mp4", err)

    def test_the_same_color_in_other_letters_is_no_change(self):
        self.own("sand", accent="#F5A623"); v = self.made({"author": "ana", "palette": "sand"})
        css = text(self.css(v)).replace("#F5A623", "#f5a623"); write(self.css(v), css)
        for accent in ("#F5A623", "#f5a623"):  # the file's letters differ from the palette's, then the record's do
            self.own("sand", accent=accent); self.current(v)
            out, _ = self.recolor()
            self.assertNotIn("->", out); self.assertEqual(text(self.css(v)), css)
        self.assertTrue(os.path.exists(v.path("illustration.mp4")))

    def test_init_force_moves_the_render_of_what_it_replaces(self):
        v = self.made({"palette": "graphite"}, now={"palette": "light"})
        argv = ["init", "--name", "clip", "--style", "kinetic", "--duration", "5", "--force", "--variant"]
        self.assertIn("unknown variant", self.refused(illustration.main, argv + ["nope"]))
        self.assertTrue(os.path.exists(v.path("illustration.mp4")))  # nothing replaced
        _, err = self.run_main(*argv, "word")
        self.assertIn("illustration.old-1.mp4", err); self.assertEqual(text(v.path("illustration.old-1.mp4")), "rendered")
        self.assertFalse(os.path.exists(v.path("illustration.mp4")))

    def test_a_recolor_cut_short_leaves_no_old_render_passing_as_current(self):
        v = self.made({"palette": "graphite"}, now={"palette": "light"})
        with mock.patch.object(illustration, "write_whole", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.recolor()
        self.assertFalse(os.path.exists(v.path("illustration.mp4")))
        self.assertIn("recolor --name clip", self.check())
        self.recolor(); self.current(v)

    def test_recolor_names_the_text_left_in_the_accent(self):
        v = self.made({}, now={"palette": "light"})
        write(v.path("illustration", "index.html"), "<style>\n.a { color: var(--accent); }\n.b { border-color: var(--accent); }")
        _, err = self.recolor()
        self.assertIn("index.html:2 draws in --accent", err); self.assertNotIn("index.html:3", err)

    def test_recolor_names_what_is_left_in_the_ground_on_the_accent(self):
        """flat-icons as it was before palettes: the tile variant's key icon, and a rule only the outline takes."""
        page = ('<style>\n#root[data-variant="outline"] .key .tile { color: var(--accent); }\n'
                '#root[data-variant="tile"] .key .tile { background: var(--accent);\n  color: var(--ground); }\n'
                '.badge { background: var(--surface); color: var(--ground); }\n</style>\n'
                '<b style="background: var(--accent); color: var(--ground)">')
        for variant, lines in (("tile", [(4, "ground", "accent-ink"), (7, "ground", "accent-ink")]),
                               ("outline", [(2, "accent", "key-ink"), (7, "ground", "accent-ink")])):
            v = self.made({}, "flat-icons", variant, now={"palette": "light"}); write(v.path("illustration", "index.html"), page)
            _, err = self.recolor()
            said = [(int(n), slot, use) for n, slot, use in re.findall(r"index\.html:(\d+) draws in --(\S+),.* use --([\w-]+)", err)]
            self.assertEqual(said, lines, variant)
            self.video({"palette": "navy"}); self.assertNotIn("draws in", self.recolor()[1])  # there both read
            shutil.rmtree(v.path("illustration"))

    def test_recolor_names_a_large_word_left_in_the_readable_accent(self):
        """Pages from before --key-ink. The size is the one the rule states; with none, a style with a large key word
        (kinetic, whose script sets it) is named, and one without (cards: its formula) is not."""
        rule = "<style>\n.a { color: var(--accent-text);%s }\n</style>"
        for style, variant, size, named in (("kinetic", "word", "", True), ("kinetic", "stack", " font-size: 30px;", False),
                                            ("cards", "default", "", False), ("cards", "default", " font-size: 32px;", False),
                                            ("cards", "default", " font-size: 90px;", True),
                                            ("cards", "default", " font: 800 90px/1 serif;", True),
                                            ("cards", "default", " font: 800 1em/90px serif;", False),  # 90: the line's height
                                            ("cards", "default", " font-size: 5rem;", True),
                                            ("kinetic", "word", " font-size: 2rem;", False),
                                            # as if not stated: unread() does not work out a function
                                            ("kinetic", "word", " font-size: clamp(20px, 5vw, 30px);", True),
                                            ("cards", "default", " font-size: clamp(60px, 5vw, 90px);", False)):
            with self.subTest(style=style, size=size):
                v = self.made({}, style, variant, now={"palette": "light"}); write(v.path("illustration", "index.html"), rule % size)
                said = re.findall(r"index\.html:(\d+) draws in --accent-text,.* use --key-ink on a --key-fill block", self.recolor()[1])
                self.assertEqual(said, ["2"] if named else [])
                self.video({"palette": "navy"}); self.assertNotIn("draws in", self.recolor()[1])
                shutil.rmtree(v.path("illustration"))

    def test_recolor_names_the_colors_a_page_has_of_its_own(self):
        """Every line of the page below, in the block it would be in; a line that is named ends in OWN."""
        page = """<!doctype html>
<!-- drawn in #FF0000,
     then white --><style>
#fade { color: var(--ink); }
.a { color: #fff; } OWN
.b { background:rgba(0, 0, 0, .4); } OWN
.c { background: linear-gradient(white, black); } OWN
.d { background: linear-gradient(90deg,
  #123456, OWN
  var(--ink) 60%); }
.e { border: 2px solid hsl(3 4% 5%); } OWN
.f { color: var(--ink, #1a1a1a); background: var(--a, rgba(0, 0, 0, .5)); }
.g { white-space: nowrap; /* was #FF0000 */ }
.h { color: color-mix(in srgb, var(--ink) 20%, transparent); fill: url(#fade); mask: url(#dad); }
[data-variant="white"] .card.black { color: var(--ink); }
.i { background: url(https://example.com/a.png) #FFF; } OWN
</style>
<p id="fade" class="white">Ticket: #482, &#163;20 (white)</p>
<a href="#add" title="&#163; 20">12 white pages: black</a>
<svg><path fill="#1a2b3c"/> OWN
<stop offset="1" stop-color="white"/> OWN
<b style="color: black">x</b> OWN
<b fill="url(#fade)" id="bad" data-shapes="#482">x</b></svg>
<script>
const el = "#bad"; // not "#FF0000"
gsap.set("#fade", { x: 3 });
const palette = ["#E11D48", "#2563EB"]; OWN
el.setAttribute("fill", "#fff"); OWN
const c = dark ? "#fff" : ink; OWN
tl.to(".a", { color: "#FF0000" }); OWN
if (a < 3 && b > 2) c = "white"; OWN
</script>"""
        lines = page.split("\n")
        self.assertEqual(illustration.own_colors(page.replace(" OWN", "")), [n for n, line in enumerate(lines, 1) if line.endswith(" OWN")])
        v = self.made({}, now={"palette": "light"}); page = v.path("illustration", "index.html")
        self.assertNotIn("of its own", self.recolor()[1])
        write(page, text(page) + "\n<style>.a { color: #fff; }</style>")
        self.assertRegex(self.recolor()[1], r"index\.html:\d+ has a color of its own, which stays: <style>\.a \{ color: #fff; \}")
        for s in illustration.styles(): self.assertEqual(illustration.own_colors(illustration.example(s)), [], s)

    def test_recolor_says_little_of_an_inlined_svg(self):
        v = self.made({}, now={"palette": "light"}); page = v.path("illustration", "index.html")
        write(page, text(page) + "\n<svg>" + ('<path fill="#1a2b3c" d="' + "M1 1" * 5000 + '"/>\n') * 25 + "</svg>")
        said = [line for line in self.recolor()[1].splitlines() if "of its own" in line or "of their own" in line]
        self.assertEqual(len(said), 11); self.assertLess(max(map(len, said)), 200)
        self.assertRegex(said[0], r"index\.html:\d+ .*#1a2b3c.*\.\.\.$"); self.assertIn("and 15 more lines", said[-1])

    def test_two_inline_styles_on_a_line_are_read_apart(self):
        tag = '<b style="%s">x</b>'
        for styles, found in ((("font-size: 90px; color: var(--accent-text)", "font-size: 20px; color: var(--accent-text)"),
                               [(1, "accent-text", "key-ink")]),
                              (("font-size: 20px; color: var(--accent-text)", "font-size: 90px; color: var(--ink)"), []),
                              (("background: var(--accent)", "color: var(--ground)"), [])):
            page = "".join(tag % s for s in styles)
            c = palette.of(VERTICAL, None, "light")
            want = brand.color_vars(c.brand, c.ground, illustration.style_vars(c.brand, c.ground, "cards", "default"))
            self.assertEqual(illustration.unread(page, want, "default"), found, page)

    def test_the_catalogs_own_pages_have_nothing_to_name(self):
        for style in illustration.styles():
            for variant in illustration.available_variants(style, brand.load(None)):
                v = self.made({}, style, variant, now={"palette": "light"})
                self.assertNotIn("draws in", self.recolor()[1], (style, variant)); shutil.rmtree(v.path("illustration"))

    def test_the_palette_taken_out_is_another_palette_too(self):
        v = self.made({"palette": "graphite"}, now={})
        self.assertRegex(self.check(), r'drawn with palette "graphite", and the video has no palette')
        self.recolor(); self.current(v)

    def test_a_palette_whose_file_changed_is_noticed(self):
        self.own("sand"); v = self.made({"author": "ana", "palette": "sand"}); self.current(v)
        self.own("sand", accent_text="#FFFFFF")
        self.assertIn("whose colors changed since", self.check())

    def test_a_record_of_no_style_we_have_names_the_file(self):
        v = self.made({})
        for record, key in (({"style": "claymation", "variant": "x"}, "style"), ({"style": "cards"}, "variant"),
                            ({"variant": "default"}, "style"), ({"style": "cards", "variant": ["x"]}, "variant")):
            dump(record, v.path("illustration", "style.json"))
            self.assertRegex(self.refused(illustration.main, ["recolor", "--name", "clip"]), rf'style\.json: "{key}" is ')
        dump([], v.path("illustration", "style.json"))
        self.assertIn("style.json", self.refused(illustration.main, ["recolor", "--name", "clip"]))

    def test_recolor_needs_a_project(self):
        self.video({})
        self.assertIn("run `init` first", self.refused(illustration.main, ["recolor", "--name", "clip"]))

    def test_previews_and_check_draw_in_the_palette_asked_for(self):
        out = os.path.join(self.tmp, "previews")
        self.run_main("previews", "--out", out, "--palette", "light")
        for d in os.listdir(out):
            self.assertIn("--ground: #E6E6E0;", text(os.path.join(out, d, "illustration", "assets", "brand.css")), d)
        seen = []
        with mock.patch.object(illustration, "check_one", lambda work, style, variant, colors: seen.append(colors) or []):
            self.run_main("check", "--out", out, "--style", "kinetic", "--palette", "light")
        self.assertEqual([(c.name, c.ground) for c in seen], [("light", "#E6E6E0")] * 2)

    def test_previews_and_check_take_the_authors_own_palette(self):
        self.own("sand", ground="#201810"); self.own("x", author="bia"); seen = []
        with mock.patch.object(illustration, "previews", lambda out, b, ground, panel: seen.append(ground) or []), \
                mock.patch.object(illustration, "check_one", lambda work, style, variant, colors: seen.append(colors.ground) or []):
            self.run_main("previews", "--author", "ana", "--palette", "sand")
            self.run_main("check", "--out", self.tmp, "--style", "cards", "--author", "ana", "--palette", "sand")
        self.assertEqual(seen, ["#201810"] * 2)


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
            spoken = "#8F5600" if pal == "light" else slots["accent"]
            self.assertGreater(sum(near(p, rgb(spoken)) for p in px[262 * 180:]), 50)
        self.assertEqual(os.stat(v.path("o", "sound.wav")).st_mtime_ns, sound)


if __name__ == "__main__":
    unittest.main()
