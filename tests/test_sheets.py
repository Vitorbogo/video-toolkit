"""sheets.py: the joins sheet and the overview of a rendered preview. The pictures are read back from the pages: each
frame of the test video carries its own number as black and white bars, so what a tile shows does not depend on what
its label says.

    bin/test tests.test_sheets
"""
import contextlib, io, os, re, shutil, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media
from media import dump
from vtk import ff, preset, render, sheets
from PIL import Image

BITS = 12
AMBER, BLUE = (245, 166, 35), (76, 201, 240)  # the picture switches; only the sound does


def numbered(path, n, fps, size, sound=False):
    """n frames at fps (a number or "30000/1001"), each with its number (from 0) as BITS vertical bars, bit 0 on the
    left, white = 1."""
    w, h = size
    src = f"nullsrc=s={w}x{h}:r={fps},geq=lum='if(mod(floor(N/pow(2,floor(X*{BITS}/W))),2),235,16)':cb=128:cr=128"
    ff.run(["-y", "-f", "lavfi", "-i", src, *(["-f", "lavfi", "-i", "sine=f=300:sample_rate=48000"] if sound else []),
            "-frames:v", str(n), "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12", "-pix_fmt", "yuv420p",
            *(["-c:a", "aac", "-shortest"] if sound else []), path])
    return path


def number(img, box):
    """The number the bars of a tile show."""
    x0, y0, x1, y1 = box
    at = lambda b: img.getpixel((int(x0 + (b + 0.5) * (x1 - x0) / BITS), (y0 + y1) // 2))
    return sum(1 << b for b in range(BITS) if sum(at(b)) > 3 * 128)


def outline(img, box):
    """AMBER, BLUE or None: the colour of the outline left of a tile."""
    got = img.getpixel((box[0] - 3, (box[1] + box[3]) // 2))
    return next((c for c in (AMBER, BLUE) if max(abs(a - b) for a, b in zip(got, c)) < 40), None)


def read(pages):
    """[(number shown, outline, frame the page says it is)] of every tile, in page order."""
    out = []
    for p in pages:
        with Image.open(p.path) as im:
            img = im.convert("RGB")
        out += [(number(img, box), outline(img, box), f) for f, box in p.tiles]
    return out


def plan_of(frames, fps, j=None):
    """Pieces of the given lengths (frames), 1 s of recording removed between them. j: {piece: [frames, area]}."""
    out, t = [], 0.5
    for i, n in enumerate(frames):
        c = {"s": round(t, 6), "e": round(t + n / fps, 6), "ev": []}
        if j and i in j: c["j"] = [j[i][0] / fps, j[i][1]]
        out.append(c); t += n / fps + 1
    return out


def P(name, fps):
    return preset.merge(preset.load(os.path.join(ROOT, "presets", name + ".json")), {"canvas": {"fps": fps}})


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.d)
        os.mkdir(os.path.join(self.d, "render_prev"))
        self.video = os.path.join(self.d, "render_prev", "final.mov")

    def pages(self):
        folder = os.path.join(self.d, "render_prev", "sheets")
        return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


@media.skip_without_ffmpeg
class Frames(Base):
    def test_the_first_frame_after_a_hard_cut_is_the_one_outlined(self):
        """At the presets' 30 and 60 fps, a 24 fps recording's, and the 29.97 a short's canvas can be given."""
        for rate, fps in ((30, 30), (60, 60), (24, 24), ("2997/100", 29.97)):
            with self.subTest(fps=fps):
                numbered(self.video, 200, rate, (192, 108))
                joins, overview = sheets.make(self.video, plan_of([47, 80, 73], fps), P("camera-horizontal", fps))
                self.assertEqual([(n, c) for n, c, _ in read(joins)],
                                 [(n, AMBER if n in (47, 127) else None)
                                  for n in [*range(43, 51), *range(123, 131)]])
                self.assertEqual([n for n, _, _ in read(overview)], [23, 87, 163])  # the middle of each piece
                self.assertTrue(all(n == f for n, _, f in read(joins + overview)))

    def test_a_split_join_shows_the_sound_and_the_picture_switch(self):
        """Joins at 60, 120 and 180: a J-cut of 20 frames (both), an L-cut of 6 (slide), a J-cut of 12 (camera)."""
        numbered(self.video, 240, 30, (108, 192))
        plan = plan_of([60] * 4, 30, {1: [20, "both"], 2: [-6, "slide"], 3: [12, "camera"]})
        joins, overview = sheets.make(self.video, plan, P("tiktok-vertical", 30))
        want = [*range(56, 64), 64, 66, 67, 69, 70, 72, 73, 75, *range(76, 84),  # 8 of the 12 frames between
                *range(110, 118), *range(116, 124),
                *range(176, 184), *range(184, 188), *range(188, 196)]
        got = read(joins)
        self.assertEqual([n for n, *_ in got][:8], want[:8])
        self.assertEqual([n for n, *_ in got][16:], want[16:])
        between = [n for n, *_ in got][8:16]
        self.assertEqual((between[0], between[-1], len(set(between))), (64, 75, 8))
        self.assertEqual({n: c for n, c, _ in got if c},
                         {60: BLUE, 80: AMBER, 114: AMBER, 120: AMBER, 180: AMBER, 192: AMBER})
        # piece 1's own picture runs 80 to 114, piece 2's (both areas) 120 to 180
        self.assertEqual([n for n, *_ in read(overview)][1:3], [97, 150])

    def test_switches_are_named(self):
        plan = plan_of([60] * 4, 30, {1: [20, "both"], 2: [-6, "slide"], 3: [12, "camera"]})
        name = lambda **k: {f: [m.text for m in ms]
                            for f, ms in sheets.marks(sheets.timeline.Timeline(plan, 30), **k).items()}
        self.assertEqual(name(), {60: ["sound"], 80: ["camera + slide"], 114: ["slide"], 120: ["sound + camera"],
                                  180: ["sound + slide"], 192: ["camera"]})
        plan = plan_of([60, 60, 60], 30, {1: [20, "camera"]})  # a camera-only preset names no slide
        self.assertEqual(name(slide=False), {60: ["sound"], 80: ["camera"], 120: ["cut"]})

    def test_a_join_near_the_ends_keeps_its_cut_in_the_middle(self):
        numbered(self.video, 62, 30, (192, 108))
        joins, _ = sheets.make(self.video, plan_of([2, 58, 2], 30), P("camera-horizontal", 30))
        got = read(joins)
        self.assertEqual([n for n, *_ in got], [0, 1, 2, 3, 4, 5, 56, 57, 58, 59, 60, 61])
        cut = {box[0] for p in joins for f, box in p.tiles if f in (2, 60)}
        self.assertEqual(len(cut), 1)  # the same column

    def test_through_the_real_render(self):
        """The preview render.py writes from a numbered recording: the outlined frame is where the picture changes."""
        rec = numbered(os.path.join(self.d, "rec.mp4"), 240, 30, (180, 320), sound=True)
        dump({"base": os.path.join(ROOT, "presets/camera-vertical.json"), "camera_filter": {"mode": "off"},
              "source": {"w": 180, "h": 320, "camera_crop": [180, 320, 0, 0]}}, os.path.join(self.d, "preset.json"))
        dump([{"s": 1, "e": 3, "ev": []}, {"s": 4, "e": 6, "ev": [], "j": [0.4, "camera"]},
              {"s": 6.5, "e": 7.5, "ev": []}], os.path.join(self.d, "plan.json"))
        dump({"punch": False}, os.path.join(self.d, "edit.json"))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            render.main(["--name", self.d, "--video", rec, "--preview"])
            joins, overview = sheets.main(["--name", self.d])
        got = {f: (n, c) for n, c, f in read(joins)}
        self.assertEqual((got[59], got[60]), ((89, None), (90, BLUE)))     # the sound cuts, piece 0's picture runs on
        self.assertEqual((got[71], got[72]), ((101, None), (132, AMBER)))  # 4 s + 12 frames
        self.assertEqual((got[119], got[120]), ((179, None), (195, AMBER)))
        self.assertEqual([n for n, *_ in read(overview)][0], 30 + 36)  # its picture lasts 72 frames
        for p in joins + overview: self.assertIn(p.path, out.getvalue())


@media.skip_without_ffmpeg
class Pages(Base):
    def test_every_join_and_piece_is_drawn_once_in_order(self):
        """70 joins on pages an agent can read whole. 141 runs of frames: ffmpeg refuses over 100 in one flat sum."""
        for name, size in (("tiktok-vertical", "54x96"), ("camera-horizontal", "96x54")):
            with self.subTest(name):
                ff.run(["-y", "-f", "lavfi", "-i", f"color=gray:s={size}:r=30", "-frames:v", str(71 * 12), self.video])
                joins, overview = sheets.make(self.video, plan_of([12] * 71, 30), P(name, 30))
                self.assertEqual([f for p in joins for f, _ in p.tiles],
                                 [f for j in range(1, 71) for f in range(12 * j - 4, 12 * j + 4)])
                self.assertEqual([f for p in overview for f, _ in p.tiles], [12 * i + 6 for i in range(71)])
                self.assertGreater(len(joins), 1)
                self.assertEqual(self.pages(), [os.path.basename(p.path) for p in joins + overview])
                for p in joins + overview:
                    with Image.open(p.path) as im: self.assertTrue(im.width <= 1960 and im.height <= 1900, im.size)

    def test_one_piece_has_no_joins_sheet(self):
        numbered(self.video, 30, 30, (96, 54))
        joins, overview = sheets.make(self.video, plan_of([30], 30), P("camera-horizontal", 30))
        self.assertEqual((joins, len(overview)), ([], 1))


@media.skip_without_ffmpeg
class Stale(Base):
    def setUp(self):
        super().setUp()
        dump({"base": os.path.join(ROOT, "presets/camera-horizontal.json")}, os.path.join(self.d, "preset.json"))
        self.plan = os.path.join(self.d, "plan.json")
        dump(plan_of([20, 20], 30), self.plan); os.utime(self.plan, (1000, 1000))
        numbered(self.video, 40, 30, (96, 54))

    def run_it(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as out: sheets.main(["--name", self.d, *args])
        return out.getvalue()

    def refused(self, why):
        with self.assertRaises(SystemExit) as e: self.run_it()
        self.assertRegex(str(e.exception), why)
        self.assertEqual([f for f in self.pages() if f.endswith(".jpg")], [])

    def test_a_new_render_gives_new_names_and_the_old_pages_go(self):
        self.run_it(); old = self.pages()
        mine = os.path.join(self.d, "render_prev", "sheets", "notes.txt"); dump({}, mine)
        os.utime(self.video, (5000, 5000))
        self.run_it(); new = self.pages()
        self.assertEqual(len(old), 2)
        self.assertFalse(set(old) & set(new))
        self.assertEqual(len(new), 3)
        self.assertTrue(os.path.exists(mine))  # only its own pages are deleted

    def test_refused_when_the_plan_is_newer_and_no_page_is_left(self):
        self.run_it()
        os.utime(self.plan)
        os.utime(self.video, (5000, 5000))
        self.refused("older than plan.json")

    def test_refused_when_the_frames_are_not_the_plans(self):
        self.run_it()
        dump(plan_of([20, 21], 30), self.plan); os.utime(self.plan, (1000, 1000))
        self.refused("has 40 frames and plan.json gives 41")

    def test_refused_without_a_preview(self):
        self.run_it(); os.remove(self.video)
        self.refused("--preview")

    def test_the_final_gets_its_own_folder(self):
        final = shutil.copy(self.video, os.path.join(self.d, "final.mov"))
        out = self.run_it("--video", final)
        self.assertEqual(self.pages(), [])
        self.assertEqual(len(re.findall(re.escape(os.path.join(self.d, "sheets", "")), out)), 2)


if __name__ == "__main__":
    unittest.main()
