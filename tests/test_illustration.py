"""Animated illustrations (src/vtk/illustration.py): init's scaffold sized from the video's panel, the board,
the panel and the seam with the camera, and check's measures of the rendered illustration.mp4.

    bin/test tests.test_illustration
"""
import contextlib, errno, io, json, os, re, subprocess, sys, tempfile, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from unittest import mock
from vtk import brand, illustration, jsbundle, preset, video

VERTICAL = os.path.join(illustration.ROOT, "presets", "tiktok-vertical.json")
HORIZONTAL = os.path.join(illustration.ROOT, "presets", "youtube-horizontal.json")
PANEL = illustration.panel_of(preset.load(VERTICAL))


def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


class Init(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.calls = []
        self._orig = illustration.run_hf
        illustration.run_hf = self.fake_hf
        self.addCleanup(lambda: setattr(illustration, "run_hf", self._orig))
        self.brand = brand.load("/nonexistent.json")
        p = mock.patch.object(video, "VIDEOS", self.tmp.name); p.start(); self.addCleanup(p.stop)
        self.bundled = []
        p = mock.patch.object(jsbundle, "bundle", self.fake_bundle); p.start(); self.addCleanup(p.stop)

    def fake_bundle(self, entry, out):
        self.bundled.append(entry)
        with open(out, "w") as f:
            f.write("page")

    def fake_hf(self, args, cwd):
        self.calls.append(args)
        if args[0] == "init":
            os.makedirs(os.path.join(cwd, args[1]))

    def project(self):
        return os.path.join(self.tmp.name, "illustration")

    def scaffold(self, **kw):
        a = dict(project=self.project(), style="cards", variant="default", duration=12.5,
                 brand=self.brand, ground="#141B2D", panel=PANEL)
        a.update(kw)
        illustration.scaffold(**a)

    def test_scaffold_cards(self):
        self.scaffold()
        p = self.project()
        html = read(os.path.join(p, "index.html"))
        self.assertIn('data-variant="default"', html)
        self.assertIn('id="root"', html)
        self.assertRegex(html, r'id="root"[^>]*data-duration="12.5"')
        self.assertTrue(os.path.exists(os.path.join(p, "assets", "brand.css")))
        self.assertTrue(os.path.exists(os.path.join(p, "assets", "man_office_worker_3d_default.png")))
        self.assertEqual(self.calls, [["init", "illustration", "--example", "blank", "--non-interactive",
                                       "--skip-skills", "--resolution", "square"]])

    def test_scaffold_a_bundled_style(self):
        """screens: the example's content as content.js, the one file to edit, and its page bundled into assets/."""
        self.scaffold(style="screens", variant="chat")
        p = self.project()
        self.assertEqual(self.bundled, [illustration.page_source("screens")])
        self.assertEqual(read(os.path.join(p, "assets", "page.js")), "page")
        self.assertIn("window.CONTENT", read(os.path.join(p, "content.js")))
        html = read(os.path.join(p, "index.html"))
        self.assertLess(html.index('src="content.js"'), html.index('src="assets/page.js"'))  # the page reads it as it loads
        self.assertFalse(os.path.exists(os.path.join(p, "src")))

    def test_a_style_without_a_page_bundles_nothing(self):
        self.scaffold()
        self.assertEqual(self.bundled, [])
        self.assertFalse(os.path.exists(os.path.join(self.project(), "content.js")))

    def test_force_bundle_failure_keeps_old(self):
        p = self.old_project()
        with mock.patch.object(jsbundle, "bundle", side_effect=SystemExit("jsbundle: npm not found")):
            with self.assertRaises(SystemExit):
                self.scaffold(style="screens", variant="chat", force=True)
        self.assert_untouched(p)

    def test_only_full_length_clips_rewritten(self):
        root = os.path.join(self.tmp.name, "repo")
        sd = os.path.join(root, illustration.STYLES_DIR, "mini")
        os.makedirs(os.path.join(sd, "assets"))
        with open(os.path.join(sd, "style.md"), "w") as f:
            f.write("## Variants\n- `default`: x\n")
        with open(os.path.join(sd, "example.html"), "w") as f:
            f.write('<div id="root" data-variant="default" data-start="0" data-duration="19.2" '
                    'data-width="{{panel-w}}" data-height="{{panel-h}}">'
                    '<div class="clip" data-start="0" data-duration="19.2"></div>'
                    '<div class="clip" data-start="2" data-duration="3"></div>'
                    '<div class="clip" data-duration="19.2" data-start="4"></div></div>')
        old = illustration.ROOT
        illustration.ROOT = root
        self.addCleanup(lambda: setattr(illustration, "ROOT", old))
        self.scaffold(style="mini", duration=10)
        html = read(os.path.join(self.project(), "index.html"))
        self.assertEqual(html.count('data-duration="10"'), 2)
        self.assertEqual(html.count('data-duration="3"'), 1)
        # a clip that starts later is not full-length, even with the root's duration: it keeps its own
        self.assertIn('data-duration="19.2" data-start="4"', html)

    def test_scaffold_sized_from_the_panel(self):
        """16:9: the root, the viewport and HyperFrames init take the panel's size; brand.css carries the panel, the
        camera's reserved area and the content box clear of it."""
        panel = illustration.panel_of(preset.load(HORIZONTAL))
        self.scaffold(panel=panel)
        html = read(os.path.join(self.project(), "index.html"))
        self.assertRegex(html, r'id="root"[^>]*data-width="1920"')
        self.assertRegex(html, r'id="root"[^>]*data-height="1080"')
        self.assertIn('content="width=1920, height=1080"', html)
        self.assertNotIn("{{panel", html)
        css = read(os.path.join(self.project(), "assets", "brand.css"))
        for var in ("--panel-w: 1920px", "--panel-h: 1080px", "--reserve-x: 1392px", "--reserve-y: 762px",
                    "--reserve-w: 480px", "--reserve-h: 270px", "--content-x: 0px", "--content-y: 0px",
                    "--content-w: 1392px", "--content-h: 1080px"):
            self.assertIn(var, css)
        self.assertEqual(self.calls[-1][-2:], ["--resolution", "landscape"])

    def test_vertical_panel_is_unchanged(self):
        """The vertical slide panel: 882x850, no reserved area, the content box the whole panel, HyperFrames square."""
        self.assertEqual((PANEL.w, PANEL.h, PANEL.reserve, PANEL.content), (882, 850, None, (0, 0, 882, 850)))
        self.scaffold()
        html = read(os.path.join(self.project(), "index.html"))
        self.assertRegex(html, r'id="root"[^>]*data-width="882" data-height="850"')
        self.assertIn('content="width=882, height=850"', html)
        css = read(os.path.join(self.project(), "assets", "brand.css"))
        for var in ("--panel-w: 882px", "--panel-h: 850px", "--content-w: 882px", "--content-h: 850px",
                    "--reserve-w: 0px", "--reserve-h: 0px"):
            self.assertIn(var, css)

    def test_example_without_the_panel_size_refused(self):
        with self.assertRaises(SystemExit) as c:
            illustration._rewrite('<div id="root" data-duration="5" data-width="882" data-height="850"></div>',
                                  "default", 5, PANEL)
        self.assertIn("{{panel-w}}", str(c.exception))

    def test_init_sizes_from_the_video_preset(self):
        os.makedirs(os.path.join(self.tmp.name, "wide"))
        with open(os.path.join(self.tmp.name, "wide", "preset.json"), "w") as f:
            json.dump({"base": "presets/youtube-horizontal.json"}, f)
        p = self.init("wide")
        self.assertRegex(read(os.path.join(p, "index.html")), r'id="root"[^>]*data-width="1920"')

    def test_init_camera_only_refused(self):
        os.makedirs(os.path.join(self.tmp.name, "cam"))
        with open(os.path.join(self.tmp.name, "cam", "preset.json"), "w") as f:
            json.dump({"base": "presets/camera-horizontal.json"}, f)
        with self.assertRaises(SystemExit) as c:
            self.init("cam")
        self.assertIn("camera only", str(c.exception))
        self.assertEqual(self.calls, [])

    def test_unknown_variant(self):
        with self.assertRaises(SystemExit) as c:
            self.scaffold(variant="nope")
        self.assertIn("default", str(c.exception))

    def test_no_overwrite(self):
        os.makedirs(self.project())
        with self.assertRaises(SystemExit):
            self.scaffold()
        self.assertEqual(self.calls, [])
        # force: the old folder is removed so HyperFrames init can recreate it
        self.scaffold(force=True)
        self.assertEqual(len(self.calls), 1)

    def old_project(self):
        """An existing, approved project the author would lose on a bad --force."""
        p = self.project()
        os.makedirs(p)
        with open(os.path.join(p, "index.html"), "w", encoding="utf-8") as f:
            f.write("approved")
        return p

    def assert_untouched(self, p):
        self.assertEqual(read(os.path.join(p, "index.html")), "approved")
        self.assertEqual(sorted(os.listdir(self.tmp.name)), ["illustration"])

    def test_force_missing_font_keeps_old(self):
        p = self.old_project()
        self.brand["fonts"]["text"]["file"] = "/nope/x.ttf"
        with self.assertRaises(SystemExit) as c:
            self.scaffold(force=True)
        self.assertIn("text", str(c.exception))
        self.assertIn("/nope/x.ttf", str(c.exception))
        self.assertEqual(self.calls, [])
        self.assert_untouched(p)

    def test_force_low_contrast_keeps_old(self):
        p = self.old_project()
        b = brand.merge(self.brand, {"styles": {"whiteboard": {"board": "#808080"}}})
        with self.assertRaises(SystemExit) as c:
            self.scaffold(style="whiteboard", variant="brand", brand=b, force=True)
        self.assertIn("contrast", str(c.exception))
        self.assertEqual(self.calls, [])
        self.assert_untouched(p)

    def failing_hf(self, args, cwd):
        self.calls.append(args)
        if args[0] == "init":
            os.makedirs(os.path.join(cwd, args[1]))  # half-built, as a real crash could leave it
        raise subprocess.CalledProcessError(1, args)

    def test_force_hf_failure_keeps_old(self):
        p = self.old_project()
        illustration.run_hf = self.failing_hf
        with self.assertRaises(subprocess.CalledProcessError):
            self.scaffold(force=True)
        self.assertEqual(len(self.calls), 1)
        self.assert_untouched(p)

    def test_failure_leaves_no_half_built_project(self):
        illustration.run_hf = self.failing_hf
        with self.assertRaises(subprocess.CalledProcessError):
            self.scaffold()
        self.assertEqual(os.listdir(self.tmp.name), [])
        # a temp folder left over by a crash is cleared, not reused
        os.makedirs(os.path.join(self.project() + ".new", "illustration", "stale"))
        illustration.run_hf = self.fake_hf
        self.scaffold()
        self.assertFalse(os.path.exists(os.path.join(self.project(), "stale")))
        self.assertEqual(os.listdir(self.tmp.name), ["illustration"])

    def test_crash_mid_swap_restores_old(self):
        # the old project was moved aside and the process died before the new one took its place
        self.old_project()
        os.rename(self.project(), self.project() + ".old")
        with self.assertRaises(SystemExit) as c:
            self.scaffold()
        self.assertIn("already exists", str(c.exception))
        self.assert_untouched(self.project())

    def test_force_replaces_project(self):
        p = self.old_project()
        self.scaffold(force=True)
        self.assertIn('id="root"', read(os.path.join(p, "index.html")))
        self.assertEqual(os.listdir(self.tmp.name), ["illustration"])

    def test_init_bad_name(self):
        for name in ["", ".", "..", "../x", "a/b", "a\\b", "/"]:
            with self.subTest(name=name):
                with self.assertRaises(SystemExit) as c:
                    self.init(name, make=False)
                self.assertIn("--name", str(c.exception))
        self.assertEqual(self.calls, [])

    def test_init_accepts_an_absolute_folder(self):
        d = os.path.join(self.tmp.name, "elsewhere", "clip")
        self.assertEqual(self.init(d), os.path.join(d, "illustration"))

    def test_init_with_a_mistyped_name_lists_the_folders_and_creates_none(self):
        os.makedirs(os.path.join(self.tmp.name, "real"))
        with self.assertRaises(SystemExit) as c:
            self.init("rael", make=False)
        self.assertIn("rael/ doesn't exist (existing: real)", str(c.exception))
        self.assertEqual(os.listdir(self.tmp.name), ["real"])
        self.assertEqual(self.calls, [])

    def test_icons_add_needs_init_first(self):
        with self.assertRaises(SystemExit) as c:
            illustration.main(["icons", "add", "--name", "vid", "camera"])
        self.assertIn(os.path.join(self.tmp.name, "vid", "illustration"), str(c.exception))
        with self.assertRaises(SystemExit) as c:
            illustration.main(["icons", "add", "--name", "../x", "camera"])
        self.assertIn("--name", str(c.exception))

    def test_init_bad_duration(self):
        for d in (0, -3):
            with self.subTest(duration=d):
                with self.assertRaises(SystemExit) as c:
                    self.init(duration=d)
                self.assertIn("--duration", str(c.exception))
        self.assertEqual(self.calls, [])

    def init(self, name="vid", duration=12.5, make=True, **kw):
        """init on an existing folder (make=False: as given)."""
        if make: os.makedirs(name if os.path.isabs(name) else os.path.join(self.tmp.name, name), exist_ok=True)
        return illustration.init(name, "cards", "default", duration, **kw)

    def test_duration_keeps_the_content(self):
        """The cuts changed after the illustration was written, for a style of each kind."""
        for style, variant, edited in (("cards", "default", "index.html"), ("screens", "chat", "content.js")):
            with self.subTest(style=style):
                p = os.path.join(self.tmp.name, style, "illustration")
                os.makedirs(os.path.dirname(p))
                self.scaffold(project=p, style=style, variant=variant, duration=12.5)
                with open(os.path.join(p, edited), "a", encoding="utf-8") as f:
                    f.write("\n<!-- the video's own content -->\n")
                before = {f: read(os.path.join(p, f)) for f in {"index.html", edited}}
                with contextlib.redirect_stdout(io.StringIO()):
                    illustration.main(["duration", "--name", style, "--duration", "14.25"])
                self.assertIn('data-duration="12.5"', before["index.html"])
                for f, text in before.items():
                    self.assertEqual(read(os.path.join(p, f)), text.replace('data-duration="12.5"', 'data-duration="14.25"'), f)

    def test_duration_on_a_full_disk_keeps_the_page(self):
        """For most styles index.html holds the only copy of the hand-written timeline."""
        p = os.path.join(self.init(), "index.html")
        before = read(p)

        def full(path, mode="r", **kw):
            f = open(path, mode, **kw)
            if "w" in mode:
                self.addCleanup(f.close)
                f = mock.Mock(wraps=f, __enter__=lambda s: s, __exit__=lambda s, *a: None)
                f.write.side_effect = OSError(errno.ENOSPC, "No space left on device")
            return f
        with mock.patch.object(illustration, "open", full, create=True), self.assertRaises(OSError):
            illustration.set_duration("vid", 14)
        self.assertEqual(read(p), before)

    def test_duration_names_the_clips_that_ran_to_the_old_end(self):
        p = os.path.join(self.init(duration=12.5), "index.html")
        clips = ('<p id="to-the-end" data-start="8.2" data-duration="4.3"></p>\n'
                 '<p id="in-the-middle" data-start="2" data-duration="3"></p>\n')
        with open(p, "a", encoding="utf-8") as f:
            f.write(clips)
        line = read(p).split("\n").index(clips.split("\n")[0]) + 1
        for duration, told in ((12.5, False), (14, True)):  # the first keeps the length it has
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                illustration.main(["duration", "--name", "vid", "--duration", str(duration)])
            self.assertEqual(out.getvalue(), p + "\n")
            self.assertEqual(f'index.html:{line}: <p id="to-the-end" data-start="8.2" data-duration="4.3">' in err.getvalue(), told)
            self.assertEqual(err.getvalue().count("index.html:"), int(told))
        self.assertTrue(read(p).endswith(clips))  # named, not changed

    def test_duration_needs_a_project_and_a_length(self):
        self.init()
        os.makedirs(os.path.join(self.tmp.name, "empty"))
        for name, d, message in (("empty", "3", "run `init` first"), ("vid", "0", "greater than 0"), ("typo", "3", "typo")):
            with self.subTest(name), self.assertRaises(SystemExit) as c:
                illustration.main(["duration", "--name", name, "--duration", d])
            self.assertIn(message, str(c.exception))

    def test_init_writes_style_json(self):
        p = self.init()
        self.assertEqual(p, os.path.join(self.tmp.name, "vid", "illustration"))
        d = json.loads(read(os.path.join(p, "style.json")))
        self.assertEqual((d["style"], d["variant"]), ("cards", "default"))
        self.assertRegex(d["created"], r"^\d{4}-\d{2}-\d{2}$")

    def test_ground_default_preset(self):
        p = self.init("a")
        self.assertIn("--ground: #141B2D", read(os.path.join(p, "assets", "brand.css")))
        os.makedirs(os.path.join(self.tmp.name, "b"))
        with open(os.path.join(self.tmp.name, "b", "preset.json"), "w") as f:
            json.dump({"base": "presets/tiktok-vertical.json", "canvas": {"bg": "0x000000"}}, f)
        p = self.init("b")
        self.assertIn("--ground: #000000", read(os.path.join(p, "assets", "brand.css")))

    def test_previews_calls(self):
        out = os.path.join(self.tmp.name, "pv")
        with contextlib.redirect_stderr(io.StringIO()):
            paths = illustration.previews(out, self.brand, "#141B2D", PANEL)
        names = sorted(os.listdir(out))
        self.assertEqual(names, ["cards-default", "flat-icons-outline", "flat-icons-tile", "kinetic-stack",
                                 "kinetic-word", "screens-chat", "screens-code", "screens-terminal", "whiteboard-black",
                                 "whiteboard-white"])
        for kind in ("lint", "snapshot"):
            self.assertEqual(len([c for c in self.calls if c[0] == kind]), len(names))
        snap = next(c for c in self.calls if c[0] == "snapshot")
        self.assertEqual(snap[1], "--at")
        self.assertEqual(len(snap[2].split(",")), 4)
        self.assertEqual(len(paths), len(names))
        self.assertTrue(all(p.endswith("contact-sheet.jpg") for p in paths))

    def test_previews_progress_on_stderr(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            illustration.previews(os.path.join(self.tmp.name, "pv"), self.brand, "#141B2D", PANEL)
        heads = re.findall(r"(?m)^== (\S+)$", err.getvalue())
        self.assertEqual(heads[:2], ["cards-default", "flat-icons-outline"])
        self.assertEqual(len(heads), 10)

    def test_previews_failure_names_project(self):
        for kind in ("lint", "snapshot"):
            def hf(args, cwd, kind=kind):
                self.fake_hf(args, cwd)
                if args[0] == kind:
                    raise subprocess.CalledProcessError(1, illustration.HF + args)
            illustration.run_hf = hf
            with self.subTest(kind=kind), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as c:
                    illustration.previews(os.path.join(self.tmp.name, kind), self.brand, "#141B2D", PANEL)
                self.assertIn("cards-default", str(c.exception))
                self.assertIn(kind, str(c.exception))
                # fail-fast: nothing after the failing project
                self.assertEqual(os.listdir(os.path.join(self.tmp.name, kind)), ["cards-default"])

    def test_previews_default_out_under_root(self):
        got = []
        orig_pv, orig_load = illustration.previews, brand.load
        illustration.previews = lambda out, b, ground, panel: got.append(out) or []
        brand.load = lambda *a: self.brand
        self.addCleanup(lambda: (setattr(illustration, "previews", orig_pv), setattr(brand, "load", orig_load)))
        cwd = os.getcwd()
        os.chdir(self.tmp.name)
        self.addCleanup(os.chdir, cwd)
        illustration.main(["previews"])
        self.assertEqual(got, [os.path.join(illustration.ROOT, "work", "previews")])

    def test_run_hf_output_to_stderr(self):
        from unittest import mock
        illustration.run_hf = self._orig
        with mock.patch.object(illustration.subprocess, "run") as run:
            illustration.run_hf(["lint"], cwd=self.tmp.name)
        args, kw = run.call_args
        self.assertEqual(args[0], illustration.HF + ["lint"])
        self.assertEqual(kw["stdout"], 2)
        self.assertTrue(kw["check"])


class Board(unittest.TestCase):
    def vars(self, b, variant):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            v = illustration.board_vars(b, "whiteboard", variant)
        return v, err.getvalue()

    def test_board_white(self):
        v, err = self.vars(brand.load(None), "white")
        self.assertEqual(v, {"board": "#FFFFFF", "board-ink": "#1A1A1A"})
        self.assertRegex(err, r"accent \d+\.\d:1")

    def test_board_black(self):
        v, _ = self.vars(brand.load(None), "black")
        self.assertEqual(v, {"board": "#161616", "board-ink": "#F5F5F5"})

    def test_other_styles_no_vars(self):
        self.assertEqual(illustration.board_vars(brand.load(None), "cards", "default"), {})

    def test_brand_variant_needs_board(self):
        b = brand.load(None)
        self.assertEqual(illustration.available_variants("whiteboard", b), ["white", "black"])
        self.assertEqual(illustration.available_variants("cards", b), ["default"])
        with tempfile.TemporaryDirectory() as d, self.assertRaises(SystemExit) as c:
            illustration.scaffold(os.path.join(d, "illustration"), "whiteboard", "brand", 10, b, "#141B2D", PANEL)
        self.assertIn("white, black", str(c.exception))
        b = brand.merge(b, {"styles": {"whiteboard": {"board": "#FDF6E3"}}})
        self.assertEqual(illustration.available_variants("whiteboard", b), ["white", "black", "brand"])
        v, _ = self.vars(b, "brand")
        self.assertEqual(v["board"], "#FDF6E3")
        self.assertEqual(v["board-ink"], "#1A1A1A")

    def test_board_low_contrast_fails(self):
        b = brand.merge(brand.load(None), {"styles": {"whiteboard": {"board": "#808080"}}})
        with self.assertRaises(SystemExit) as c:
            self.vars(b, "brand")
        self.assertIn("contrast", str(c.exception))
        self.assertIn("#808080", str(c.exception))

    def test_scaffold_whiteboard_css(self):
        calls = []
        orig = illustration.run_hf
        illustration.run_hf = lambda args, cwd: (calls.append(args), os.makedirs(os.path.join(cwd, args[1])))
        self.addCleanup(lambda: setattr(illustration, "run_hf", orig))
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stderr(io.StringIO()):
            p = os.path.join(d, "illustration")
            illustration.scaffold(p, "whiteboard", "black", 10, brand.load(None), "#141B2D", PANEL)
            css = read(os.path.join(p, "assets", "brand.css"))
            html = read(os.path.join(p, "index.html"))
        self.assertIn("--board: #161616", css)
        self.assertIn("--board-ink: #F5F5F5", css)
        self.assertIn('data-variant="black"', html)


class AccentInk(unittest.TestCase):
    """The text on the accent, for a style drawn by a bundled script (screens): a sent bubble's."""
    def vars(self, ground, style="screens", **colors):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            v = illustration.accent_vars(brand.merge(brand.load(None), {"colors": colors}), ground, style)
        return v, err.getvalue()

    def ink(self, *a, **kw):
        v, err = self.vars(*a, **kw)
        return v["accent-ink"], err

    def test_the_default_brand(self):
        self.assertEqual(self.ink("#141B2D"), ("#141B2D", ""))

    def test_a_light_brand_takes_its_surface(self):
        """On #2B66F5: the white surface 4.9:1, the grey ground 4.3:1, the ink 3.2:1."""
        v, err = self.ink("#EEF1F7", surface="#FFFFFF", ink="#1B2440", accent="#2B66F5")
        self.assertEqual((v, err), ("#FFFFFF", ""))

    def test_an_accent_nothing_reads_on_is_a_warning(self):
        light = {"surface": "#FFFFFF", "ink": "#1B2440", "accent": "#5B84E0"}
        for style in ("screens", "kinetic"):
            _, err = self.ink("#EEF1F7", style, **light)
            self.assertRegex(err, rf"warning: {style}: text on the accent #5B84E0 reaches [34]\.\d\d:1 at best")
        self.assertEqual(self.ink("#EEF1F7", "cards", **light)[1], "")  # it writes nothing on the accent

    def test_the_key_word_is_the_accent_on_a_dark_ground_and_on_the_accent_on_a_light_one(self):
        """By ground against ink. On a dark ground there is no block, so nothing to warn about either."""
        key = lambda *a, **kw: tuple(self.vars(*a, **kw)[0][k] for k in ("key-ink", "key-fill"))
        for style in illustration.styles():
            self.assertEqual(key("#141B2D", style), ("#F5A623", "transparent"), style)
            self.assertEqual(key("#E6E6E0", style, surface="#FFFFFF", ink="#1D1D1A", accent="#FFC021"),
                             ("#1D1D1A", "#FFC021"), style)
        self.assertEqual(key("#EEF1F7", surface="#FFFFFF", ink="#1B2440", accent="#2B66F5"), ("#FFFFFF", "#2B66F5"))
        self.assertEqual(self.ink("#101010", "kinetic", surface="#181818", ink="#FFFFFF", accent="#777777")[1], "")

    def test_a_style_that_asks_for_it_in_its_page(self):
        """flat-icons' key tile: the ground on the default accent, the ink on a light palette's."""
        self.assertEqual(self.ink("#141B2D", style="flat-icons"), ("#141B2D", ""))
        v, _ = self.ink("#E6E6E0", style="flat-icons", surface="#FFFFFF", ink="#1D1D1A", accent="#FFC021")
        self.assertEqual(v, "#1D1D1A")


class Panel(unittest.TestCase):
    def test_horizontal_reserves_the_camera(self):
        P = preset.load(HORIZONTAL)
        p = illustration.panel_of(P)
        self.assertEqual((p.w, p.h), (1920, 1080))
        self.assertEqual(p.reserve, (1392, 762, 480, 270))
        self.assertEqual(p.content, (0, 0, 1392, 1080))

    def test_content_box_clear_of_the_camera(self):
        """The content box, on the canvas, never overlaps the camera box: wherever the picture-in-picture sits."""
        for x, y in ((1392, 762), (48, 48), (48, 762), (1392, 48), (720, 405)):
            with self.subTest(x=x, y=y):
                P = preset.merge(preset.load(HORIZONTAL), {"layout": {"camera": {"x": x, "y": y}}})
                p = illustration.panel_of(P)
                sl = P["layout"]["slide"]
                cx, cy, cw, ch = p.content
                bx, by, bw, bh = preset.camera_box(P)
                cx, cy = cx + sl["x"], cy + sl["y"]
                self.assertTrue(cx + cw <= bx or bx + bw <= cx or cy + ch <= by or by + bh <= cy, p.content)
                self.assertGreater(cw * ch, 0)

    def test_largest_strip_wins(self):
        # camera top-left: the strip right of it is the largest
        P = preset.merge(preset.load(HORIZONTAL), {"layout": {"camera": {"x": 48, "y": 48}}})
        self.assertEqual(illustration.panel_of(P).content, (528, 0, 1392, 1080))

    def test_camera_only_has_no_panel(self):
        with self.assertRaises(SystemExit) as c:
            illustration.panel_of(preset.load(os.path.join(illustration.ROOT, "presets", "camera-vertical.json")))
        self.assertIn("camera only", str(c.exception))

    def test_hyperframes_resolution_is_the_closest_shape(self):
        for (w, h), want in [((882, 850), "square"), ((1920, 1080), "landscape"), ((1080, 1920), "portrait"),
                             ((1000, 1300), "square"), ((1400, 1000), "landscape")]:
            self.assertEqual(illustration.Panel(w, h).hf_resolution(), want, (w, h))


class Seam(unittest.TestCase):
    BOX = {"x": 100, "y": 200, "w": 300, "h": 300}

    def frame(self, bg, panel):
        import numpy as np
        f = np.zeros((600, 500, 3), np.uint8); f[:] = bg
        b = self.BOX; f[b["y"]:b["y"] + b["h"], b["x"]:b["x"] + b["w"]] = panel
        return f

    def test_same_color_no_seam(self):
        self.assertEqual(illustration.seam(self.frame((17, 25, 44), (17, 25, 44)), self.BOX), 0.0)

    def test_box_measured_per_channel(self):
        self.assertAlmostEqual(illustration.seam(self.frame((17, 25, 44), (20, 25, 44)), self.BOX), 3.0)

    def test_content_away_from_edge_ignored(self):
        f = self.frame((17, 25, 44), (17, 25, 44))
        f[300:400, 200:300] = 255  # drawing in the middle of the panel
        self.assertEqual(illustration.seam(f, self.BOX), 0.0)

    def test_below_panel_ignored(self):
        f = self.frame((17, 25, 44), (17, 25, 44))
        f[500:, :] = 255  # captions under the panel
        self.assertEqual(illustration.seam(f, self.BOX), 0.0)

    def test_panel_at_the_canvas_edge(self):
        """A panel that touches the canvas edge has no frame around it there: only the sides with an outside count."""
        f = self.frame((17, 25, 44), (17, 25, 44))
        f[:, 400:] = (20, 25, 44)  # the panel's right side, against a differing outside
        self.assertEqual(illustration.seam(f, {"x": 0, "y": 0, "w": 500, "h": 600}), 0.0)
        self.assertAlmostEqual(illustration.seam(f, {"x": 0, "y": 0, "w": 300, "h": 600}), 0.0)
        f[:, 300:] = (20, 25, 44)
        self.assertAlmostEqual(illustration.seam(f, {"x": 0, "y": 0, "w": 300, "h": 600}), 3.0)

    def test_reserved_area_free(self):
        f = self.frame((17, 25, 44), (17, 25, 44))
        self.assertEqual(illustration.panel_spread(f, {"x": 300, "y": 400, "w": 200, "h": 200}), 0.0)
        f[450:470, 350:450] = 255  # text in the camera's corner
        self.assertGreater(illustration.panel_spread(f, {"x": 300, "y": 400, "w": 200, "h": 200}), 1)

    def test_flat_panel_has_no_spread(self):
        self.assertEqual(illustration.panel_spread(self.frame(0, (17, 25, 44)), self.BOX), 0.0)


GROUND = (0x14, 0x1B, 0x2D)  # the base presets' canvas.bg


class Rendered(unittest.TestCase):
    """rendered_problems: what the rendered illustration (illustration.mp4, panel size) shows on its own."""
    H = illustration.panel_of(preset.load(HORIZONTAL))

    def frame(self, panel, fill=GROUND):
        import numpy as np
        f = np.zeros((panel.h, panel.w, 3), np.uint8); f[:] = fill
        return f

    def content(self, panel, f):
        x, y, w, h = panel.content
        f[y + 100:y + 200, x + 100:x + 600] = 255  # a title in the content box
        return f

    def problems(self, panel, *frames):
        return illustration.rendered_problems([(0.5 * (i + 1), f) for i, f in enumerate(frames)], panel, "#141B2D")

    def test_ground_only_16x9_is_blank(self):
        """The 16:9 panel fills the canvas, so a style that fails to render at 1920x1080 leaves only the ground."""
        p = self.problems(self.H, self.frame(self.H), self.frame(self.H))
        self.assertEqual(len(p), 1, p)
        self.assertIn("missing", p[0])

    def test_ground_only_vertical_is_blank(self):
        p = self.problems(PANEL, self.frame(PANEL))
        self.assertIn("missing", " ".join(p))

    def test_blank_only_when_blank_at_every_instant(self):
        self.assertEqual(self.problems(self.H, self.frame(self.H), self.content(self.H, self.frame(self.H))), [])

    def test_content_in_the_content_box_passes(self):
        self.assertEqual(self.problems(self.H, self.content(self.H, self.frame(self.H))), [])

    def test_encode_drift_on_the_ground_passes(self):
        f = self.content(self.H, self.frame(self.H, (0x15, 0x1A, 0x2E)))
        self.assertEqual(self.problems(self.H, f), [])

    def test_drawn_in_the_reserved_area_fails(self):
        f = self.content(self.H, self.frame(self.H))
        x, y, w, h = self.H.reserve
        f[y + 100:y + 140, x + 50:x + 300] = 255
        p = self.problems(self.H, self.content(self.H, self.frame(self.H)), f)
        self.assertEqual(len(p), 1, p)
        self.assertIn("reserved area", p[0])
        self.assertIn("1s", p[0])
        self.assertNotIn("0.5s", p[0])

    def test_flat_fill_other_than_the_ground_in_the_reserved_area_fails(self):
        """Flat is not enough: a background other than the ground under the camera (a style painting its own) is
        refused too."""
        f = self.content(self.H, self.frame(self.H, (0xFF, 0xFF, 0xFF)))
        f[:200, :200] = 0
        p = self.problems(self.H, f)
        self.assertIn("reserved area", " ".join(p))

    def test_ring_at_the_reserved_edge_ignored(self):
        f = self.content(self.H, self.frame(self.H))
        x, y, w, h = self.H.reserve
        f[y:y + 2, x:x + w] = 255  # the scaler's blur at the edge
        self.assertEqual(self.problems(self.H, f), [])


def encode(path, w, h, dur, boxes=()):
    """A ground-color clip at w x h with drawbox filters: boxes = (x, y, w, h, color, enable)."""
    vf = ",".join(f"drawbox=x={x}:y={y}:w={bw}:h={bh}:color={c}:t=fill:enable='{e}'" for x, y, bw, bh, c, e in boxes)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=0x141B2D:s={w}x{h}:r=30:d={dur}",
                    *(["-vf", vf] if vf else []), "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", path],
                   check=True)


class CheckVideo(unittest.TestCase):
    """check --name: the video's own illustration.mp4, measured against its preset."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = os.path.join(self.tmp.name, "v")
        os.makedirs(self.dir)
        with open(os.path.join(self.dir, "preset.json"), "w") as f:
            json.dump({"base": "presets/youtube-horizontal.json"}, f)
        self.mp4 = os.path.join(self.dir, "illustration.mp4")

    def run_main(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            illustration.main(["check", *args])
        return out.getvalue()

    def refused(self, *args):
        with self.assertRaises(SystemExit) as c:
            self.run_main(*args)
        return str(c.exception)

    def test_under_the_camera_between_the_catalog_instants_is_refused(self):
        """1.4-1.6 s: between instants a 4-sample check would take (0.6, 1.2, 1.8, 2.4 s of 3 s)."""
        encode(self.mp4, 1920, 1080, 3, [(100, 100, 600, 100, "white", "1"),
                                         (1500, 850, 200, 60, "white", "between(t,1.4,1.6)")])
        msg = self.refused("--name", self.dir)
        self.assertIn("reserved area", msg)
        self.assertIn("1.5s", msg)
        self.assertIn("illustration.mp4", msg)

    def test_clear_illustration_passes(self):
        encode(self.mp4, 1920, 1080, 2, [(100, 100, 600, 100, "white", "1")])
        self.assertIn("ok", self.run_main("--name", self.dir))

    def test_ground_only_is_refused(self):
        encode(self.mp4, 1920, 1080, 2)
        self.assertIn("missing", self.refused("--name", self.dir))

    def test_wrong_size_is_refused(self):
        encode(self.mp4, 882, 850, 1, [(100, 100, 600, 100, "white", "1")])
        self.assertIn("882x850", self.refused("--name", self.dir))

    def test_not_rendered_yet(self):
        self.assertIn("render", self.refused("--name", self.dir))

    def test_name_is_alone(self):
        self.assertIn("--name", self.refused("--name", self.dir, "--style", "cards"))
        self.assertIn("--name", self.refused("--name", self.dir, "--preset", HORIZONTAL))
        self.assertIn("--name", self.refused("--name", self.dir, "--palette", "light"))


class CheckArgs(unittest.TestCase):
    def run_main(self, *args):
        with self.assertRaises(SystemExit) as c:
            illustration.main(["check", *args])
        return str(c.exception)

    def test_variant_needs_style(self):
        self.assertIn("--variant needs --style", self.run_main("--variant", "word"))

    def test_unknown_style(self):
        self.assertIn("unknown style", self.run_main("--style", "comic"))

    def test_missing_preset(self):
        self.assertIn("does not exist", self.run_main("--preset", "/nonexistent.json"))

    def test_camera_only_preset_has_no_panel(self):
        camera = os.path.join(illustration.ROOT, "presets", "camera-vertical.json")
        self.assertIn("camera only", self.run_main("--preset", camera, "--style", "cards"))


if __name__ == "__main__":
    unittest.main()
