"""Opt-in: the real `hyperframes lint` and `illustration.py check` on every style x variant, at the vertical panel
(882x850) and the 16:9 canvas (1920x1080) (needs Node and network for npx), and the GSAP version our styles load
matches the one HyperFrames vendors. For a style drawn by a bundled script: the same frames whatever the order they
are asked for in, and content it can't show stopping the run; for the chat, the accent of a sent bubble from its first
frame on; for kinetic, the key word's block on a light ground; for the editor and the terminal, the diff's colors under a highlight and the weight of the signs. (Timing, layout and every other refusal: tests/test_screens_chat.py and
tests/test_screens_code.py, without a browser.)

    VTK_HF_TESTS=1 bin/test tests.test_styles_lint -v
"""
import glob, json, os, re, shutil, subprocess, sys, tempfile, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import screens_node
from vtk import brand, illustration, palette, preset

PRESETS = [os.path.join(illustration.ROOT, "presets", n + ".json") for n in ("tiktok-vertical", "youtube-horizontal")]
# seconds of each bundled variant's example with something moving, no two alike
MOVING = {
    "screens-chat": [1.2, 2.15, 4.8, 5.35, 9.4],  # typing, a bubble on its way, dots, one widening, text wiping in
    "screens-code": [1.77, 3.9, 5.84, 5.94, 9],  # a highlight growing, one going, room for a line, a change, typing
    "screens-terminal": [1.2, 2.74, 4.55, 7.6, 9.14],  # typing, an error, a line, typing again, a success
}


@unittest.skipUnless(os.environ.get("VTK_HF_TESTS") == "1" and shutil.which("npx"),
                     "set VTK_HF_TESTS=1 (and have npx) to run the real HyperFrames lint")
class StylesLint(unittest.TestCase):
    def test_every_variant_lints(self):
        b = brand.load("/nonexistent.json")
        for path in PRESETS:
            panel = illustration.panel_of(preset.load(path))
            for style in illustration.styles():
                for variant in illustration.available_variants(style, b):
                    with self.subTest(preset=os.path.basename(path), style=style, variant=variant), \
                            tempfile.TemporaryDirectory() as tmp:
                        project = os.path.join(tmp, "illustration")
                        illustration.scaffold(project, style, variant, illustration.example_duration(style), b,
                                              "#141B2D", panel)
                        r = subprocess.run(illustration.HF + ["lint"], cwd=project, capture_output=True, text=True)
                        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_every_variant_fits_the_frame(self):
        """illustration.py check: rendered and put through render.py --panel, no variant shows as a box, and on 16:9
        the camera's reserved area stays clear."""
        b = brand.load("/nonexistent.json")
        for path in PRESETS:
            with self.subTest(preset=os.path.basename(path)), tempfile.TemporaryDirectory() as tmp:
                results = illustration.check(tmp, b, path)
                self.assertEqual({n: p for n, p in results.items() if p}, {})

    def test_the_key_word_on_a_light_ground(self):
        """kinetic: the word is dark, where the dark ground has it, on a block of the accent that is around all of it."""
        import numpy as np
        from PIL import Image
        panel = illustration.panel_of(preset.load(PRESETS[0]))
        rgb = lambda c: [int(c[i:i + 2], 16) for i in (1, 3, 5)]
        def box(img, color):
            ys, xs = np.where(abs(img.astype(int) - rgb(color)).max(2) < 40)
            return np.array([xs.min(), ys.min(), xs.max(), ys.max()])
        for variant in ("word", "stack"):
            with self.subTest(variant=variant), tempfile.TemporaryDirectory() as tmp:
                shots = {}
                for name in ("navy", "light"):
                    c, project = palette.of(PRESETS[0], None, name), os.path.join(tmp, name)
                    illustration.scaffold(project, "kinetic", variant, 12, c.brand, c.ground, panel)
                    page = os.path.join(project, "index.html")
                    with open(page, encoding="utf-8") as f: html = f.read()
                    # the key word alone
                    html = re.sub(r'<div class="kw" .*</div>', "", html).replace(">consistency<", ">Ligação Ê<")
                    with open(page, "w", encoding="utf-8") as f: f.write(html)
                    r = self.snapshot(project, [11.5], os.path.join(project, "shots"))
                    self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                    path, = glob.glob(os.path.join(project, "shots", "frame-*-at-11.5s.png"))
                    shots[name] = np.asarray(Image.open(path).convert("RGB"))
                word, block = box(shots["light"], "#1D1D1A"), box(shots["light"], "#FFC021")
                self.assertLessEqual(abs(word - box(shots["navy"], "#F5A623")).max(), 2)
                room = np.array([*(word - block)[:2], *(block - word)[2:]])
                self.assertGreater(room.min(), 0)
                self.assertLessEqual(abs(room[0] - room[2]), 4)  # centred on the word
                self.assertTrue((block[:2] > 0).all() and block[2] < panel.w - 1 and block[3] < panel.h - 1)

    def bundled(self, tmp):
        """(name, project) of every variant drawn by a bundled script, scaffolded at the vertical panel."""
        b, panel = brand.load("/nonexistent.json"), illustration.panel_of(preset.load(PRESETS[0]))
        for style in filter(illustration.page_source, illustration.styles()):
            for variant in illustration.available_variants(style, b):
                project = os.path.join(tmp, f"{style}-{variant}", "illustration")
                illustration.scaffold(project, style, variant, illustration.example_duration(style), b, "#141B2D", panel)
                yield f"{style}-{variant}", project

    def snapshot(self, project, times, out):
        return subprocess.run(illustration.HF + ["snapshot", "--at", ",".join(map(str, times)), "--output", out],
                              cwd=project, capture_output=True, text=True)

    def test_frames_do_not_depend_on_the_order_asked_for(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, project in self.bundled(tmp):
                times = MOVING[name]
                shots = []
                for order in (times, [times[i] for i in (4, 1, 3, 0, 2)]):
                    out = os.path.join(tmp, name, f"shots{len(shots)}")
                    r = self.snapshot(project, order, out)
                    self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                    frames = {}
                    for t in times:
                        path, = glob.glob(os.path.join(out, f"frame-*-at-{t:g}s.png"))
                        with open(path, "rb") as f:
                            frames[t] = f.read()
                    shots.append(frames)
                with self.subTest(name=name):
                    self.assertEqual(len(set(shots[0].values())), len(times))  # five different frames
                    self.assertEqual([t for t in times if shots[0][t] != shots[1][t]], [])

    def test_content_that_cannot_be_shown_stops_the_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, project in self.bundled(tmp):
                with open(os.path.join(project, "content.js"), "a", encoding="utf-8") as f:
                    f.write("\nwindow.CONTENT.nope = 1;\n")
                with self.subTest(name=name):
                    r = self.snapshot(project, [1], os.path.join(tmp, name, "shots"))
                    self.assertNotEqual(r.returncode, 0)
                    self.assertIn('unknown key "nope"', r.stdout + r.stderr)

    def test_text_under_40_px_stops_the_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, project in self.bundled(tmp):
                with open(os.path.join(project, "content.js"), "a", encoding="utf-8") as f:
                    f.write("\ndocument.head.insertAdjacentHTML('beforeend', '<style>#screen div { font-size: 39px !important }</style>');\n")
                with self.subTest(name=name):
                    r = self.snapshot(project, [1], os.path.join(tmp, name, "shots"))
                    self.assertNotEqual(r.returncode, 0)
                    self.assertIn("is 39 px at", r.stdout + r.stderr)

    def test_a_sent_bubble_is_the_accent_from_its_first_frame(self):
        """content/chat.js's fourth message, one line sent at 7.6 s: no blend towards the accent on the way."""
        from PIL import Image
        import numpy as np
        b = brand.load("/nonexistent.json")
        accent = np.array([int(b["colors"]["accent"][i:i + 2], 16) for i in (1, 3, 5)])
        times = [round(7.6 + k / 30 + 0.001, 3) for k in range(-1, 15)]
        with tempfile.TemporaryDirectory() as tmp:
            project = os.path.join(tmp, "illustration")
            illustration.scaffold(project, "screens", "chat", 12, b, "#141B2D", illustration.panel_of(preset.load(PRESETS[0])))
            out = os.path.join(tmp, "shots")
            r = self.snapshot(project, times, out)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            area = []
            for t in times:
                path, = glob.glob(os.path.join(out, f"frame-*-at-{t:g}s.png"))
                a = np.asarray(Image.open(path).convert("RGB")).astype(int)
                # below the thread's first two thirds: the message above it, also in the accent, has left that part
                area.append(int((abs(a - accent).max(-1) <= 3)[a.shape[0] // 2:].sum()))
        self.assertGreater(area[-1], 15000)
        for t, n in zip(times[1:], area[1:]):
            self.assertGreater(n, 0.9 * area[-1], f"{t}s: {n} px of accent, {area[-1]} once landed")

    def shot(self, tmp, variant, content, t):
        """(pixels at `t`, plan) of `content` (a dict) in `variant`, on the vertical panel."""
        from PIL import Image
        import numpy as np
        js, project = "window.CONTENT = " + json.dumps(content), os.path.join(tmp, variant, "illustration")
        illustration.scaffold(project, "screens", variant, 12, brand.load("/nonexistent.json"), "#141B2D",
                              illustration.panel_of(preset.load(PRESETS[0])))
        with open(os.path.join(project, "content.js"), "w", encoding="utf-8") as f:
            f.write(js)
        r = self.snapshot(project, [t], os.path.join(tmp, variant, "shots"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        path, = glob.glob(os.path.join(tmp, variant, "shots", f"frame-*-at-{t:g}s.png"))
        plan, = screens_node.run("screens_code.mjs", [{"variant": variant, "content": js, "box": {**screens_node.VERTICAL, "duration": 12}}])
        return np.asarray(Image.open(path).convert("RGB")).astype(float), plan["plan"]

    def ink(self, a):
        """How much of each pixel is drawn, 0 to 1: its distance from the top left one, the farthest being 1."""
        d = abs(a - a[0, 0]).max(-1)
        return d / d.max()

    def row(self, a, p, i, x, w):
        """Row `i` of a plan's window, `w` px from `x` (both from the text area's left)."""
        top = round(p["y"] + 2 + p["win"]["headH"] + p["m"]["padY"] + i * p["m"]["lineH"])
        left = round(p["win"]["x"] + 2 + x)
        return a[top + 4:top + p["m"]["lineH"] - 4, left:left + round(w)]

    def test_the_editor_keeps_its_diff_colors_and_draws_heavy_signs(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, p = self.shot(tmp, "code", {"file": "a.ts", "code": "one\ntwo\nthree", "steps": [
                {"at": 2, "remove": "two", "add": "2"}, {"at": 4, "mark": "one", "through": "three"}]}, 5)
        m = p["m"]
        plain, removed, added, last = [self.row(a, p, i, p["win"]["inner"] - 60, 20)[5, 5] for i in range(4)]
        self.assertGreater(removed[0], removed[1] + 20)  # still red, and still green, between two highlighted lines
        self.assertGreater(added[1], added[0] + 20)
        self.assertEqual(plain.tolist(), last.tolist())
        bars = [self.row(a, p, i, 0, 4)[5, 1].tolist() for i in range(4)]
        self.assertEqual(bars, [bars[0]] * 4)
        self.assertNotEqual(bars[0], plain.tolist())
        minus = self.ink(self.row(a, p, 1, m["signX"], m["cell"]))
        self.assertGreater(minus.sum(0).max(), 0.1 * m["s"])  # as thick as the font's strokes
        self.assertGreater(minus.sum(1).max(), 0.5 * m["s"])
        # the tab: its icon level with the menu's dots
        head = a[round(p["y"]) + 8:round(p["y"] + p["win"]["headH"]) - 4]
        icon, dots = [self.ink(head[:, round(x):round(x) + w]).sum(1) for x, w in (
            (p["win"]["x"] + 2 + p["win"]["headPad"], 42), (p["win"]["x"] + p["win"]["w"] - p["win"]["headPad"] * 0.8 - 44, 42))]
        middle = [(v.nonzero()[0].min() + v.nonzero()[0].max()) / 2 for v in ((icon > 1) * icon, (dots > 1) * dots)]
        self.assertAlmostEqual(*middle, delta=1)

    def test_a_highlight_takes_the_color_of_its_tone(self):
        steps = [{"at": 1 + 2 * i, "mark": m, **t} for i, (m, t) in enumerate((("one", {"tone": "bad"}), ("two", {"tone": "good"}), ("three", {})))]
        for i, (step, high, low) in enumerate(zip(steps, (0, 1, 2), (1, 0, 0))):  # red, green, the neutral ground's blue
            with tempfile.TemporaryDirectory() as tmp:
                a, p = self.shot(tmp, "code", {"file": "a.ts", "code": "one\ntwo\nthree", "steps": steps}, step["at"] + 1)
            fill, bar = self.row(a, p, i, p["win"]["inner"] - 60, 20)[5, 5], self.row(a, p, i, 0, 4)[5, 1]
            self.assertGreater(fill[high], fill[low] + 20, step)
            if "tone" in step:
                self.assertGreater(bar[high], bar[low] + 80, step)

    def test_the_terminal_draws_heavy_marks(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, p = self.shot(tmp, "terminal", {"title": "a", "lines": [{"at": 1, "error": "a"}, {"at": 2, "ok": "b"}]}, 4)
        m = p["m"]
        size = 0.9 * m["s"]
        for i, drawn in enumerate((2 * 12 * 2 ** .5, 16 * 2 ** .5)):  # their paths' lengths, of 24: x, and check
            area = self.ink(self.row(a, p, i, m["pad"] - 4, m["cell"] + 8)).sum()
            self.assertGreater(area / (drawn / 24 * size), 0.1 * m["s"], i)

    def test_the_terminal_prints_nothing_while_its_command_is_typed(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, p = self.shot(tmp, "terminal", {"title": "a", "lines": [{"at": 2, "run": "aaaa"}, {"at": 2, "print": "aaaa"}]}, 1.9)
        command, output = [self.row(a, p, i, p["m"]["pad"], 6 * p["m"]["cell"]) for i in (0, 1)]
        self.assertGreater(command.std((0, 1)).max(), 5)
        self.assertEqual(output.std((0, 1)).max(), 0)

    def test_gsap_matches_hyperframes(self):
        hf_version = illustration.HF[1].split("@", 1)[1]
        pkgs = []
        for pj in glob.glob(os.path.expanduser("~/.npm/_npx/*/node_modules/hyperframes/package.json")):
            with open(pj, encoding="utf-8") as f:
                if json.load(f).get("version") == hf_version:
                    pkgs.append(os.path.dirname(pj))
        if not pkgs:
            self.skipTest(f"hyperframes@{hf_version} not found in the npx cache (~/.npm/_npx)")
        ours = re.search(r"/gsap@([^/]+)/", illustration.GSAP_URL).group(1)
        for pkg in pkgs:
            vendored = [os.path.basename(d).split("@", 1)[1]
                        for d in glob.glob(os.path.join(pkg, "dist", "vendor", "npm", "gsap@*"))]
            self.assertEqual(vendored, [ours], f"{pkg}: HyperFrames vendors gsap {vendored}, GSAP_URL has {ours}")


if __name__ == "__main__":
    unittest.main()
