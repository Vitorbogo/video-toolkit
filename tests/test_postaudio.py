"""postaudio: loudnorm parsing, the preset chain, the linear loudnorm math and a real run with ffmpeg.

    python3 -m unittest discover tests
"""
import contextlib, io, os, re, shutil, subprocess, sys, tempfile, unittest, unittest.mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from vtk import postaudio as pa, preset, video

STDERR = """[Parsed_loudnorm_3 @ 0x1] \n{
\t"input_i" : "-26.49",
\t"input_tp" : "-5.41",
\t"input_lra" : "1.60",
\t"input_thresh" : "-36.50",
\t"output_i" : "-14.97",
\t"output_tp" : "-1.50",
\t"output_lra" : "1.40",
\t"output_thresh" : "-24.97",
\t"normalization_type" : "dynamic",
\t"target_offset" : "0.97"
}
[out#0/null @ 0x2] video:0KiB audio:22080KiB
"""
SILENCE = STDERR.replace('"-26.49"', '"-inf"').replace('"-5.41"', '"-inf"').replace('"0.97"', '"inf"')
A = preset.load("presets/tiktok-vertical.json")["audio"]


class Parse(unittest.TestCase):
    def test_reads_json_and_converts_numbers(self):
        j = pa.parse_loudnorm(STDERR)
        self.assertEqual(j["input_i"], -26.49); self.assertEqual(j["input_tp"], -5.41)
        self.assertEqual(j["normalization_type"], "dynamic")

    def test_inf(self):
        j = pa.parse_loudnorm(SILENCE)
        self.assertEqual(j["input_i"], float("-inf")); self.assertEqual(j["target_offset"], float("inf"))

    def test_no_json(self):
        self.assertIsNone(pa.parse_loudnorm("Stream map '0:a:0' matches no streams."))


class Measure(unittest.TestCase):
    def fake(self, stderr):
        class R: pass
        r = R(); r.stderr = stderr; r.returncode = 1
        return lambda args: (r, pa.parse_loudnorm(stderr))

    def test_silence_gives_clear_error(self):
        with unittest.mock.patch.object(pa, "ffmpeg_ln", self.fake(SILENCE)):
            with self.assertRaises(SystemExit) as c: pa.measure("x.mov", "anull", "I=-14")
        self.assertIn("silent", str(c.exception.code))

    def test_no_audio_gives_clear_error(self):
        with unittest.mock.patch.object(pa, "ffmpeg_ln", self.fake("Stream map '0:a:0' matches no streams.")):
            with self.assertRaises(SystemExit) as c: pa.measure("x.mov", "anull", "I=-14")
        self.assertIn("has no audio track", str(c.exception.code))


class Chain(unittest.TestCase):
    def test_default_preset(self):
        c = pa.chain(A)
        self.assertTrue(c.startswith("aresample=192000,highpass=f=80,"))
        self.assertNotIn("afftdn", c); self.assertNotIn("alimiter", c)

    def test_pre_limiter_without_auto_level_or_delay(self):
        c = pa.chain(A, -12.0)
        lim = re.search(r"alimiter=([^,]+)$", c).group(1)
        self.assertIn("level=0", lim); self.assertIn("latency=1", lim)
        self.assertAlmostEqual(float(re.search(r"limit=([\d.]+)", lim).group(1)), 10 ** (-12 / 20), places=5)

    def test_optional_denoise(self):
        B = dict(A); B.pop("denoise")
        self.assertNotIn("afftdn", pa.chain(B))
        B["denoise"] = {"enabled": True, "nr_db": 3, "noise_floor_db": -60}
        self.assertIn("afftdn=nr=3:nf=-60", pa.chain(B))

    def test_optional_voice_eq_after_the_high_pass(self):
        self.assertNotIn("equalizer", pa.chain(A))
        B = dict(A, eq=[["lowshelf", 140, 3, 0.7], ["peak", 500, -3, 1.4], ["highshelf", 8000, 1, 0.7]])
        c = pa.chain(B)
        self.assertIn("highpass=f=80,lowshelf=f=140:g=3:t=q:w=0.7,equalizer=f=500:g=-3:t=q:w=1.4,"
                      "highshelf=f=8000:g=1:t=q:w=0.7,acompressor", c)
        pa.check_preset(B)
        for bad in ([["notch", 500, -3, 1]], [["peak", 500, -30, 1]], [["peak", 30000, 1, 1]], [["peak", 500, 1]],
                    [["peak", 500, 1, 0]], "lowshelf=f=140"):
            with self.assertRaises(SystemExit, msg=bad): pa.check_preset(dict(A, eq=bad))

    def test_optional_exciter_after_the_eq(self):
        self.assertNotIn("aexciter", pa.chain(A))
        B = dict(A, eq=[["peak", 500, -3, 1.4]], exciter={"amount": 1.5, "drive": 6, "freq": 6000, "ceil": 16000})
        self.assertIn("equalizer=f=500:g=-3:t=q:w=1.4,aexciter=amount=1.5:drive=6:blend=0:freq=6000:ceil=16000:listen=0,"
                      "acompressor", pa.chain(B))
        pa.check_preset(B)
        for bad in ({"amount": 1.5}, {"amount": 99, "drive": 6, "freq": 6000, "ceil": 16000},
                    {"amount": 1, "drive": 6, "freq": 9000, "ceil": 8000}, "on"):
            with self.assertRaises(SystemExit, msg=bad): pa.check_preset(dict(A, exciter=bad))

    def test_invalid_preset(self):
        for k in ("loudnorm", "compressor"):
            B = dict(A); B.pop(k)
            with self.assertRaises(SystemExit): pa.check_preset(B)
        with self.assertRaises(SystemExit): pa.check_preset(dict(A, pre_limiter=2))
        with self.assertRaises(SystemExit): pa.check_preset(dict(A, tp_margin_db=-1))
        with contextlib.redirect_stdout(io.StringIO()):
            pa.check_preset(dict(A, pre_limiter=1.0, limiter=0.84))  # old preset still works


class Linear(unittest.TestCase):
    def test_excess(self):
        # -26.49 LUFS, peak -5.41: gain 12.49 -> peak 7.08, 9.58 dB above -2.5
        self.assertAlmostEqual(pa.excess({"input_i": -26.49, "input_tp": -5.41}, -14, -2.5), 9.58, places=2)
        self.assertLessEqual(pa.excess({"input_i": -27.42, "input_tp": -16.8}, -14, -2.5), 0)

    def test_next_pre_limit_makes_linear_possible(self):
        m = {"input_i": -26.49, "input_tp": -5.41}
        pre = pa.next_pre_db(m, -14, -2.5, None)
        self.assertAlmostEqual(pre, -5.41 - 9.58 - pa.STEP_DB, places=2)
        # if the loudness didn't change, the new peak + gain would sit below the plan by the headroom
        self.assertAlmostEqual(pa.excess({"input_i": -26.49, "input_tp": pre}, -14, -2.5), -pa.STEP_DB, places=6)

    def test_next_pre_limit_starts_from_the_current_limit(self):
        m = {"input_i": -27.3, "input_tp": -15.0}
        self.assertAlmostEqual(pa.next_pre_db(m, -14, -2.5, -16.0), -16.0 - pa.excess(m, -14, -2.5) - pa.STEP_DB)


FF = shutil.which("ffmpeg")


@unittest.skipUnless(FF, "ffmpeg not installed")
class Integration(unittest.TestCase):
    def test_final_mov_becomes_mp4_on_target(self):
        with tempfile.TemporaryDirectory() as d:
            inp, out = os.path.join(d, "final.mov"), os.path.join(d, "final.mp4")
            # modulated "voice" at -26 dB + short plosives near 0 dBFS (force the pre-limiter), 44.1 kHz mono
            voice = ("0.08*sin(2*PI*180*t)*(0.6+0.4*sin(2*PI*4*t))"
                   "+0.9*exp(-mod(t,1.3)*120)*sin(2*PI*110*t)*lt(mod(t,1.3),0.05)")
            subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=30:d=6",
                            "-f", "lavfi", "-i", "aevalsrc=%s:s=44100:d=6" % voice.replace(",", "\\,"), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                            "-c:a", "pcm_s16le", inp], check=True)
            with contextlib.redirect_stdout(io.StringIO()):
                r = pa.run(inp, out, A)
            self.assertLessEqual(abs(r["I"] + 14), 0.5); self.assertLessEqual(r["TP"], A["loudnorm"]["TP"])
            self.assertEqual(r["normalization_type"], "linear"); self.assertIsNotNone(r["pre_limit_db"])
            info = subprocess.run([FF, "-hide_banner", "-i", out], capture_output=True, text=True).stderr
            self.assertRegex(info, r"Audio: aac.*48000 Hz")
            md5 = lambda p: subprocess.run([FF, "-v", "error", "-i", p, "-map", "0:v", "-c", "copy", "-f", "md5", "-"],
                                           capture_output=True, text=True, check=True).stdout
            self.assertEqual(md5(inp), md5(out))
            self.assertEqual(sorted(os.listdir(d)), ["final.mov", "final.mp4"])  # no leftover .tmp


class Name(unittest.TestCase):
    """--name: in = render/final.mov, out = final.mp4, the video's preset, sfx.json when it exists."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.dir = os.path.join(self.tmp.name, "clip"); os.makedirs(os.path.join(self.dir, "render"))
        open(os.path.join(self.dir, "render", "final.mov"), "w").close()
        p = unittest.mock.patch.object(video, "VIDEOS", self.tmp.name); p.start(); self.addCleanup(p.stop)

    def main(self, argv):
        calls = []
        with unittest.mock.patch.object(pa, "run", lambda *a: calls.append(a)):
            pa.main(argv)
        return calls[0]

    def sfx(self, cues):
        with open(os.path.join(self.dir, "sfx.json"), "w") as f: f.write(cues)

    def test_name_fills_in_out_and_the_preset_and_no_sfx_json_means_no_cues(self):
        inp, out, audio, cues = self.main(["--name", "clip"])
        self.assertEqual((inp, out), (os.path.join(self.dir, "render", "final.mov"), os.path.join(self.dir, "final.mp4")))
        self.assertEqual(audio, A)
        self.assertEqual(list(cues), [])

    def test_name_mixes_sfx_json_when_it_exists(self):
        self.sfx('[{"t": 1.0, "sound": "click"}]')
        self.assertEqual(self.main(["--name", "clip"])[3], [{"t": 1.0, "sound": "click"}])

    def test_no_sfx_skips_an_existing_sfx_json(self):
        self.sfx('[{"t": 1.0, "sound": "click"}]')
        self.assertEqual(list(self.main(["--name", "clip", "--no-sfx"])[3]), [])

    def test_explicit_flags_win(self):
        other = os.path.join(self.tmp.name, "x.mov"); open(other, "w").close()
        inp, out, _, _ = self.main(["--name", "clip", "--in", other, "--out", "o.mp4"])
        self.assertEqual((inp, out), (other, "o.mp4"))

    def test_a_missing_sfx_file_is_a_clean_error(self):
        with self.assertRaises(SystemExit) as e:
            self.main(["--name", "clip", "--sfx", os.path.join(self.tmp.name, "nope.json")])
        self.assertIn("nope.json not found", str(e.exception.code))

    def test_without_name_the_flags_are_still_required(self):
        with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit):
            pa.main(["--preset", "presets/tiktok-vertical.json", "--out", "o.mp4"])
        self.assertIn("--in or --name is required", err.getvalue())


if __name__ == "__main__":
    unittest.main()
