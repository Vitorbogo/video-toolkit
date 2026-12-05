"""look.py: camera_filter entries -> ffmpeg filters, the .cube reader and blend, and a real LUT through ffmpeg and
render.py (if ffmpeg is available).

    python3 -m unittest discover tests
"""
import contextlib, io, os, shutil, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(ROOT), "src"))
sys.path.insert(0, ROOT)
import media
from vtk import ff, look, preset, render


def cube(path, size=2, swap=False, header=""):
    """A size^3 .cube: the identity, or red and blue swapped (swap)."""
    rows = []
    for b in range(size):
        for g in range(size):
            for r in range(size):
                v = [r / (size - 1), g / (size - 1), b / (size - 1)]
                rows.append(" ".join("%g" % x for x in ((v[2], v[1], v[0]) if swap else v)))
    with open(path, "w", encoding="utf-8") as f:
        f.write(header + f"TITLE \"t\"\n# comment\nLUT_3D_SIZE {size}\n" + "\n".join(rows) + "\n")
    return path


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.d)
        self.swap = cube(os.path.join(self.d, "swap.cube"), swap=True)


class Cube(Base):
    def test_reads_size_and_rows_red_fastest(self):
        size, lo, hi, rows = look.read_cube(self.swap)
        self.assertEqual((size, lo, hi, len(rows)), (2, [0.0] * 3, [1.0] * 3, 8))
        self.assertEqual(rows[1], (0.0, 0.0, 1.0))  # input red (r fastest) -> output blue

    def test_mix_zero_is_the_identity_and_one_the_lut(self):
        c = look.read_cube(self.swap)
        rows = lambda text: [l for l in text.splitlines() if l[0].isdigit()]
        self.assertEqual(rows(look.mix_cube(c, 0))[1], "1.000000 0.000000 0.000000")
        self.assertEqual(rows(look.mix_cube(c, 1))[1], "0.000000 0.000000 1.000000")
        self.assertEqual(rows(look.mix_cube(c, 0.25))[1], "0.750000 0.000000 0.250000")

    def test_identity_follows_the_domain(self):
        p = cube(os.path.join(self.d, "dom.cube"), header="DOMAIN_MIN 0 0 0\nDOMAIN_MAX 2 2 2\n")
        text = look.mix_cube(look.read_cube(p), 0)
        self.assertIn("2.000000 0.000000 0.000000", text)

    def test_bad_files_are_clear_errors(self):
        short = os.path.join(self.d, "short.cube")
        with open(short, "w") as f: f.write("LUT_3D_SIZE 2\n0 0 0\n")
        one_d = os.path.join(self.d, "1d.cube")
        with open(one_d, "w") as f: f.write("LUT_1D_SIZE 2\n0 0 0\n1 1 1\n")
        for p, msg in ((short, "has 1 rows, LUT_3D_SIZE 2 needs 8"), (one_d, "1D LUT"),
                       (os.path.join(self.d, "none.cube"), "No such file")):
            with self.assertRaises(look.LookError) as e: look.read_cube(p)
            self.assertIn(msg, str(e.exception))


class Chain(Base):
    def test_a_string_is_used_as_is(self):
        self.assertEqual(look.chain("eq=gamma=0.9", self.d), "eq=gamma=0.9")
        self.assertEqual(look.chain("", self.d), "")

    def test_object_order_lut_temperature_vibrance_filters(self):
        ch = look.chain({"filters": "eq=gamma=0.98", "vibrance": 0.15, "temperature": 5800, "lut": self.swap}, self.d)
        parts = ch.split(",")
        self.assertRegex(parts[0], r"^lut3d=file=look-[0-9a-f]{12}\.cube$")
        self.assertEqual(parts[1:], ["colortemperature=temperature=5800", "vibrance=intensity=0.15", "eq=gamma=0.98"])
        self.assertTrue(os.path.isfile(os.path.join(self.d, parts[0].split("=")[-1])))

    def test_lut_name_changes_with_the_mix(self):
        a = look.chain({"lut": self.swap}, self.d)
        b = look.chain({"lut": self.swap, "lut_mix": 0.5}, self.d)
        self.assertNotEqual(a, b)
        self.assertEqual(a, look.chain({"lut": self.swap, "lut_mix": 1}, self.d))

    def test_relative_lut_is_from_the_repo_root(self):
        rel = os.path.relpath(self.swap, look.ROOT)
        self.assertEqual(look.check({"lut": rel}), [])

    def test_check_names_every_bad_value(self):
        errs = look.check({"lut": "x.png", "lut_mix": 2, "temperature": 100, "vibrance": "a", "colour": 1}, "warm")
        self.assertEqual(len(errs), 5)
        self.assertTrue(all(e.startswith("warm: ") for e in errs))
        self.assertIn("LUT not found", look.check({"lut": os.path.join(self.d, "no.cube")})[0])
        self.assertIn("without \"lut\"", look.check({"lut_mix": 0.5})[0])
        with self.assertRaises(look.LookError): look.chain(["negate"], self.d)

    def test_base_preset_looks_are_valid(self):
        P = preset.load(os.path.join(look.ROOT, "presets", "tiktok-vertical.json"))
        names = [k for k, _ in look.looks(P)]
        self.assertEqual(names[:5], ["off", "natural", "skin", "warm", "cool"])
        for k, v in look.looks(P): self.assertEqual(look.check(v, k), [])
        self.assertEqual(look.looks(P, [self.swap])[-1], ("swap", {"lut": self.swap}))


@media.skip_without_ffmpeg
class ThroughFFmpeg(Base):
    def grab_red(self, extra):
        png = os.path.join(self.d, "o.png")
        ff.run(["-y", "-f", "lavfi", "-i", "color=c=red:s=16x16", "-frames:v", "1", "-vf", "format=rgb24," + extra,
                png], cwd=self.d)
        return ff.grab(png, 0, None, (16, 16))[:3]

    def test_lut_swaps_red_to_blue_and_mix_half_way(self):
        px = self.grab_red(look.chain({"lut": self.swap}, self.d))
        self.assertLess(px[0], 30); self.assertGreater(px[2], 220)
        px = self.grab_red(look.chain({"lut": self.swap, "lut_mix": 0.5}, self.d))
        self.assertTrue(100 < px[0] < 160 and 100 < px[2] < 160, px)

    def test_warm_raises_red_over_blue(self):
        png = os.path.join(self.d, "g.png")
        ff.run(["-y", "-f", "lavfi", "-i", "color=c=0x808080:s=16x16", "-frames:v", "1", "-vf",
                look.chain({"temperature": 5000}, self.d), png], cwd=self.d)
        px = ff.grab(png, 0, None, (16, 16))[:3]
        self.assertGreater(px[0], px[2] + 10)


@media.skip_without_ffmpeg
class RenderWithLut(Base):
    """render.py with a LUT look: the red recording comes out blue, and a missing LUT stops it before any clip."""

    def setUp(self):
        super().setUp()
        self.rec = media.recording(os.path.join(self.d, "red.mov"), d=1,
                                   video=f"color=c=red:s={media.W}x{media.H}:r={media.FPS}:d=1")
        self.plan = [{"s": 0.1, "e": 0.6, "ev": [[0, 0.4, "Oi"]]}]

    def render(self, entry):
        p = media.tiny_camera_preset(os.path.join(self.d, "cam.json"), camera_filter={"mode": "lut", "lut": entry})
        with contextlib.redirect_stdout(io.StringIO()):
            return render.render_plan(self.plan, preset.load(p), self.rec, os.path.join(self.d, "out"))

    def test_lut_reaches_the_camera(self):
        r = self.render({"lut": self.swap})
        px = ff.grab(r.final, 0.1, None, (180, 320))[:3]
        self.assertLess(px[0], 60); self.assertGreater(px[2], 190)

    def test_missing_lut_stops_the_render(self):
        with self.assertRaises(render.RenderError) as e:
            self.render({"lut": os.path.join(self.d, "gone.cube")})
        self.assertIn("camera_filter lut: LUT not found", str(e.exception))
        self.assertFalse(os.path.exists(os.path.join(self.d, "out", "c00.mov")))


if __name__ == "__main__":
    unittest.main()
