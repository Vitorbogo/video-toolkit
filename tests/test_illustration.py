import contextlib, io, json, os, re, sys, tempfile, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from vtk import brand, illustration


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

    def fake_hf(self, args, cwd):
        self.calls.append(args)
        if args[0] == "init":
            os.makedirs(os.path.join(cwd, args[1]))

    def project(self):
        return os.path.join(self.tmp.name, "illustration")

    def scaffold(self, **kw):
        a = dict(project=self.project(), style="cards", variant="default", duration=12.5,
                 brand=self.brand, ground="#141B2D")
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

    def test_only_full_length_clips_rewritten(self):
        root = os.path.join(self.tmp.name, "repo")
        sd = os.path.join(root, illustration.STYLES_DIR, "mini")
        os.makedirs(os.path.join(sd, "assets"))
        with open(os.path.join(sd, "style.md"), "w") as f:
            f.write("## Variants\n- `default`: x\n")
        with open(os.path.join(sd, "example.html"), "w") as f:
            f.write('<div id="root" data-variant="default" data-start="0" data-duration="19.2">'
                    '<div class="clip" data-start="0" data-duration="19.2"></div>'
                    '<div class="clip" data-start="2" data-duration="3"></div></div>')
        old = illustration.ROOT
        illustration.ROOT = root
        self.addCleanup(lambda: setattr(illustration, "ROOT", old))
        self.scaffold(style="mini", duration=10)
        html = read(os.path.join(self.project(), "index.html"))
        self.assertEqual(html.count('data-duration="10"'), 2)
        self.assertEqual(html.count('data-duration="3"'), 1)
        self.assertNotIn("19.2", html)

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

    def init(self, name="vid", **kw):
        return illustration.init(name, "cards", "default", 12.5, videos_dir=self.tmp.name, **kw)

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
        paths = illustration.previews(out, self.brand, "#141B2D")
        names = sorted(os.listdir(out))
        self.assertEqual(names, ["cards-default", "flat-icons-outline", "flat-icons-tile", "kinetic-stack",
                                 "kinetic-word", "whiteboard-black", "whiteboard-white"])
        for kind in ("lint", "snapshot"):
            self.assertEqual(len([c for c in self.calls if c[0] == kind]), len(names))
        snap = next(c for c in self.calls if c[0] == "snapshot")
        self.assertEqual(snap[1], "--at")
        self.assertEqual(len(snap[2].split(",")), 4)
        self.assertEqual(len(paths), len(names))
        self.assertTrue(all(p.endswith("contact-sheet.jpg") for p in paths))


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
            illustration.scaffold(os.path.join(d, "illustration"), "whiteboard", "brand", 10, b, "#141B2D")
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
            illustration.scaffold(p, "whiteboard", "black", 10, brand.load(None), "#141B2D")
            css = read(os.path.join(p, "assets", "brand.css"))
            html = read(os.path.join(p, "index.html"))
        self.assertIn("--board: #161616", css)
        self.assertIn("--board-ink: #F5F5F5", css)
        self.assertIn('data-variant="black"', html)


if __name__ == "__main__":
    unittest.main()
