"""Opt-in: the real `hyperframes lint` and `illustration.py check` on every style x variant, at the vertical panel
(882x850) and the 16:9 canvas (1920x1080) (needs Node and network for npx), and the GSAP version our styles load
matches the one HyperFrames vendors. For a style drawn by a bundled script: the same frames whatever the order they
are asked for in, and content it can't show stopping the run; for the chat, the accent of a sent bubble from its first
frame on; for kinetic, the key word's block on a light ground (also, without a browser: tests/test_key_block.py); for the editor and the terminal, the diff's colors under a highlight and the weight of the signs. (Timing, layout and every other refusal: tests/test_screens_chat.py and
tests/test_screens_code.py, without a browser.)

    VTK_HF_TESTS=1 bin/test tests.test_styles_lint -v
"""
import glob, json, os, re, shutil, subprocess, sys, tempfile, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import screens_node
from vtk import brand, illustration, palette, preset

INK, MUTED, ACCENT = "#1D1D1A", "#64645C", "#FFC021"  # presets/palettes/light.json
NUMBER = '<span class="n">%s</span> <span class="unit">horas</span>*'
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

    def key_word(self, tmp, name, pal, variant, words, times):
        """The frames (RGB arrays) at `times` of kinetic with these words, the one ending in * the key word, each
        on its second."""
        import numpy as np
        from PIL import Image
        c, project = palette.of(PRESETS[0], None, pal), os.path.join(tmp, name)
        illustration.scaffold(project, "kinetic", variant, 12, c.brand, c.ground, illustration.panel_of(c.preset))
        page = os.path.join(project, "index.html")
        with open(page, encoding="utf-8") as f: html = f.read()
        body = "".join('<div class="kw%s" data-at="%d">%s</div>' % (" acc" * w.endswith("*"), i + 1, w.rstrip("*"))
                       for i, w in enumerate(words))
        html = re.sub(r'(?s)<div class="kw".*consistency</div>', lambda m: body, html)
        with open(page, "w", encoding="utf-8") as f: f.write(html)
        r = self.snapshot(project, times, os.path.join(project, "shots"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return [np.asarray(Image.open(glob.glob(os.path.join(project, "shots", f"frame-*-at-{t:g}s.png"))[0]).convert("RGB"))
                for t in times]

    def box(self, img, color, near=40):
        """(left, top, right, bottom) of the pixels in about this color."""
        import numpy as np
        ys, xs = np.where(abs(img.astype(int) - [int(color[i:i + 2], 16) for i in (1, 3, 5)]).max(2) < near)
        self.assertTrue(len(xs), color)
        return np.array([xs.min(), ys.min(), xs.max(), ys.max()])

    def around(self, img):
        """The block of the accent, once it is around all the ink and centred on it."""
        import numpy as np
        word, block = self.box(img, INK), self.box(img, ACCENT)
        room = np.array([*(word - block)[:2], *(block - word)[2:]])
        self.assertGreater(room.min(), 0)
        self.assertLessEqual(abs(room[0] - room[2]), 6)
        return word, block

    def test_the_key_word_on_a_light_ground(self):
        """kinetic: dark, on a block of the accent around all of it; its middle where the dark ground has it, its size the
        same, or in `word` the 125 px that 9 letters and the block's sides leave, for 131 px without a block."""
        for variant, scale in (("word", 125 / 131), ("stack", 1)):
            with self.subTest(variant=variant), tempfile.TemporaryDirectory() as tmp:
                dark, light = (self.key_word(tmp, p, p, variant, ["Liga\u00e7\u00e3o \u00ca*"], [6])[0] for p in ("navy", "light"))
                word, was = self.around(light)[0], self.box(dark, "#F5A623")
                self.assertAlmostEqual((word[2] - word[0]) / (was[2] - was[0]), scale, delta=0.01)
                middle = (word[:2] + word[2:] - was[:2] - was[2:]) / 2
                self.assertLessEqual(abs(middle).max(), 2)

    def test_a_key_number_on_a_light_ground(self):
        """Its block is around a comma's tail and clear of the unit."""
        with tempfile.TemporaryDirectory() as tmp:
            img, = self.key_word(tmp, "comma", "light", "word", [NUMBER % "3,5"], [6])
            block = self.around(img)[1]
            self.assertIn(self.box(img[block[3] + 4:], MUTED, 8)[1] + 4, range(18, 27))

    def count(self, tmp, variant, lines, number, times, unit="horas"):
        """The last frame of a count, and its block: one from the end of its entrance (0.35 s) on, around the number at
        each of `times` (in Poppins a "1" is little more than half a "0")."""
        at = len(lines) + 1
        key = (NUMBER % number).replace("horas", unit)
        frames = self.key_word(tmp, number, "light", variant, [*lines, key], [*(at + t for t in times), 6])
        blocks, words = ([self.box(f, color) for f in frames] for color in (ACCENT, INK))
        for w, b in zip(words, blocks):
            self.assertLessEqual(abs(b - blocks[-1]).max(), 1, (number, blocks))
            self.assertTrue((w[:2] > b[:2]).all() and (w[2:] < b[2:]).all(), number)
        return frames[-1], blocks[-1]

    COUNTS = ("21", (0.4, 0.55)), ("11", (0.4, 0.5))  # at 17, 20 and 21; at 9, 10 and 11

    def test_a_count_in_word(self):
        """The number in the middle of a block as high as that of one that is not counted ("2,1")."""
        with tempfile.TemporaryDirectory() as tmp:
            still, = self.key_word(tmp, "still", "light", "word", [NUMBER % "2,1"], [6])
            for number, times in self.COUNTS:
                img, block = self.count(tmp, "word", [], number, times)
                self.assertLessEqual(abs(block - self.box(still, ACCENT))[[1, 3]].max(), 1, number)
                # two "4", Poppins' widest digit (0.691 em), and the block's sides, at 280 px
                self.assertAlmostEqual(block[2] - block[0] + 1, 280 * (2 * 0.691 + 2 * 0.12), delta=3)
                word = self.box(img, INK)
                self.assertLessEqual(abs(word[0] - block[0] - block[2] + word[2]), 12)

    def test_a_count_in_stack(self):
        """The block is the one of the line written with Poppins' widest digit, "4", for the number and its unit as it is."""
        with tempfile.TemporaryDirectory() as tmp:
            widest, = self.key_word(tmp, "widest", "light", "stack", ["HH", "44 em 11 h*"], [6])
            for number, times in self.COUNTS:
                block = self.count(tmp, "stack", ["HH"], number, times, "em 11 h")[1]
                self.assertLessEqual(abs(block - self.box(widest, ACCENT)).max(), 1, number)

    def test_a_counted_line_is_the_line_as_written(self):
        """In `stack`, first, between two lines and last: once the count ends, the frame is that of the same words with no
        count, the space before the unit and the lines around included, but for the room at the block's right end."""
        with tempfile.TemporaryDirectory() as tmp:
            for at in range(3):
                written, counted = (self.key_word(tmp, f"{name}{at}", "light", "stack", ["HH"] * at + [key] + ["HH"] * (2 - at), [6])[0]
                                    for name, key in (("written", "11 horas*"), ("counted", NUMBER % "11")))
                _, top, right, bottom = self.box(written, ACCENT)
                differs = (written != counted).any(2)
                self.assertTrue(differs[top:bottom + 1, right + 1:].any(), at)
                differs[top:bottom + 1, right:] = False
                self.assertEqual(differs.sum(), 0, at)

    def test_a_full_column_keeps_its_margins(self):
        """Eight lines, the block's own room among them: 60 px above and below, and an "H" starts 0.145 em (10 px) into
        its line."""
        with tempfile.TemporaryDirectory() as tmp:
            img, = self.key_word(tmp, "full", "light", "stack", ["HH"] * 4 + ["HH*"] + ["HH"] * 3, [11])
            self.assertGreaterEqual(self.box(img, MUTED, 8)[1], 70)
            self.assertLessEqual(self.box(img, INK)[3], img.shape[0] - 1 - 70)

    def test_the_block_between_two_lines(self):
        """Nothing of the lines around it is on it; what a longer tail or accent would put there is drawn over it."""
        moved = '<span style="position: relative; top: %sem">%s</span>'
        with tempfile.TemporaryDirectory() as tmp:
            for name, up, down in (("apart", 0, 0), ("over", 0.5, -0.5)):
                img, = self.key_word(tmp, name, "light", "stack", [moved % (up, "liga\u00e7\u00e3o"), "OO*", moved % (down, "\u00c0s"),
                                                                   "fim"], [6])
                x0, y0, x1, y1 = self.box(img, ACCENT)
                rows = img[[y0 + 4, y1 - 4], x0 + 4:x1 - 4].astype(int)
                on = [(abs(r - [0x64, 0x64, 0x5C]).max(1) < 8).any() for r in rows]
                self.assertEqual(on, [name == "over"] * 2, name)

    def test_a_long_key_word_in_capitals(self):
        for variant in ("word", "stack"):
            with self.subTest(variant=variant), tempfile.TemporaryDirectory() as tmp:
                img, = self.key_word(tmp, "caps", "light", variant, ["COMUNICA\u00c7\u00c3O*"], [6])
                block = self.around(img)[1]
                self.assertGreaterEqual(min(block[0], img.shape[1] - 1 - block[2]), 30)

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
