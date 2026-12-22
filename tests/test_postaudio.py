"""postaudio: loudnorm parsing, the preset chain, the linear loudnorm math and a real run with ffmpeg.

    bin/test tests.test_postaudio
"""
import contextlib, io, json, os, re, shutil, subprocess, sys, tempfile, unittest, unittest.mock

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


class Passthrough(unittest.TestCase):
    """audio.chain "off": the voice as recorded; only loudnorm.TP and bitrate are required."""
    OFF = {"chain": "off", "loudnorm": {"TP": -1.5}, "bitrate": "160k"}

    def test_off_needs_only_the_peak_and_the_bitrate(self):
        pa.check_preset(self.OFF)
        for k in ("loudnorm", "bitrate"):
            B = dict(self.OFF); B.pop(k)
            with self.assertRaises(SystemExit): pa.check_preset(B)
        with self.assertRaises(SystemExit): pa.check_preset(dict(self.OFF, loudnorm={"I": -16}))

    def test_chain_takes_only_on_or_off(self):
        pa.check_preset(dict(A, chain="on"))
        with self.assertRaises(SystemExit) as c: pa.check_preset(dict(A, chain="raw"))
        self.assertIn("audio.chain", str(c.exception.code))

    def test_off_names_the_chain_settings_it_ignores(self):
        # a video preset {"chain": "off"} over tiktok-vertical inherits its chain settings; off uses none of them
        B = preset.merge(preset.load("presets/tiktok-vertical.json")["audio"], {"chain": "off"})
        self.assertEqual(pa.ignored_chain_keys(B), ["loudnorm.I", "loudnorm.LRA", "highpass_hz", "compressor", "pre_limiter"])
        B = dict(B, eq=[["peak", 500, -3, 1.4]], exciter={"amount": 1}, denoise={"enabled": True})
        self.assertEqual(pa.ignored_chain_keys(B), ["loudnorm.I", "loudnorm.LRA", "highpass_hz", "eq", "exciter",
                                                    "denoise", "compressor", "pre_limiter"])
        self.assertEqual(pa.ignored_chain_keys(self.OFF), [])
        self.assertEqual(pa.ignored_chain_keys(A), [])  # chain on uses them all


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
        m = {"input_i": -27.3, "input_tp": -15.0}  # gain 13.3 -> peak -1.7, 0.8 dB above -2.5
        self.assertAlmostEqual(pa.next_pre_db(m, -14, -2.5, -16.0), -16.0 - 0.8 - pa.STEP_DB)



class PreLimiterReport(unittest.TestCase):
    """Chain on: the ok line says what the pre-limiter took off too, so on and off compare fairly (in on the total
    peak reduction is pre-limiter + final limiter)."""

    def test_auto_pre_limiter_reports_its_cut_against_the_peak_going_in(self):
        # autocompact-1: peak into the pre-limiter -0.51 dBTP, auto pre-limit -3.51 dBFS -> about 3 dB off the peaks
        cut, words = pa.pre_limiter_report(-3.51, -0.51)
        self.assertAlmostEqual(cut, 3.0)
        self.assertEqual(words, "pre-limiter -3.0 dB (peak in -0.5 dBTP, limit -3.5)")

    def test_no_pre_limiter_says_off(self):
        self.assertEqual(pa.pre_limiter_report(None, -0.5), (0.0, "pre-limiter off"))
        self.assertEqual(pa.pre_limiter_report(None, None), (0.0, "pre-limiter off"))

    def test_fixed_pre_limit_without_an_unlimited_measurement_names_only_the_limit(self):
        # a fixed pre_limiter is in pass 1 from the start: the peak going in was never measured, no cut is claimed
        self.assertEqual(pa.pre_limiter_report(-6.0, None), (None, "pre-limiter limit -6.0 (peak in not measured)"))


class FindPreLimit(unittest.TestCase):
    def run_with(self, A2, ms):
        seen = []
        def measure(inp, af, base): seen.append(af); return ms[len(seen) - 1]
        with unittest.mock.patch.object(pa, "measure", measure), contextlib.redirect_stdout(io.StringIO()):
            return pa.find_pre_limit("x.mov", A2, "I=-14", 1.0), seen

    M_HOT = {"input_i": -20.0, "input_tp": -0.5, "input_lra": 5.0}
    M_OK = {"input_i": -21.0, "input_tp": -11.0, "input_lra": 5.0}

    def test_auto_returns_the_peak_of_the_unlimited_first_measurement(self):
        (pre, m, peak_in), seen = self.run_with(A, [self.M_HOT, self.M_OK])
        self.assertIsNotNone(pre); self.assertIs(m, self.M_OK)
        self.assertEqual(peak_in, -0.5)
        self.assertNotIn("alimiter", seen[0])

    def test_auto_not_needed_returns_no_pre_limit(self):
        (pre, m, peak_in), _ = self.run_with(A, [self.M_OK])
        self.assertIsNone(pre); self.assertEqual(peak_in, -11.0)

    def test_fixed_pre_limit_has_no_unlimited_measurement(self):
        (pre, _, peak_in), seen = self.run_with(dict(A, pre_limiter=0.5), [self.M_OK])
        self.assertAlmostEqual(pre, pa.db(0.5)); self.assertIsNone(peak_in)
        self.assertIn("alimiter", seen[0])


class Retry(unittest.TestCase):
    def test_the_reported_limit_is_tp_minus_the_bumped_margin(self):
        # the first result's peak sits 0.5 dB over TP after AAC: margin 1.0 -> 1.0 + 0.5 + STEP_DB, limit TP - that
        tp = A["loudnorm"]["TP"]
        results = iter([{"input_i": -14.0, "input_tp": tp + 0.5}, {"input_i": -14.0, "input_tp": tp - 0.3}])
        margins = []
        def encode(inp, out, A2, base, pre, m, margin): margins.append(margin); return "linear", tp - margin - 0.2
        buf = io.StringIO()
        with unittest.mock.patch.object(pa, "find_pre_limit", lambda inp, A2, base, margin: (-3.51, {}, -0.51)), \
             unittest.mock.patch.object(pa, "encode", encode), \
             unittest.mock.patch.object(pa, "measure", lambda *a: next(results)), \
             unittest.mock.patch.object(pa.os, "replace", lambda *a: None), contextlib.redirect_stdout(buf):
            r = pa.run("in.mov", "out.mp4", A)
        bumped = A.get("tp_margin_db", 1.0) + 0.5 + pa.STEP_DB
        self.assertEqual(len(margins), 2); self.assertAlmostEqual(margins[1], bumped)
        self.assertAlmostEqual(r["margin_db"], bumped)
        self.assertAlmostEqual(r["limiter_limit"], tp - bumped)
        ok = [l for l in buf.getvalue().splitlines() if l.startswith("ok")][0]
        self.assertTrue(ok.endswith(", pre-limiter -3.0 dB (peak in -0.5 dBTP, limit -3.5), "
                                    "limiter idle (true peak in %.1f dBTP, limit %.1f)" % (tp - bumped - 0.2, tp - bumped)), ok)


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
            self.assertEqual(r["mode"], "on")
            info = subprocess.run([FF, "-hide_banner", "-i", out], capture_output=True, text=True).stderr
            self.assertRegex(info, r"Audio: aac.*48000 Hz")
            md5 = lambda p: subprocess.run([FF, "-v", "error", "-i", p, "-map", "0:v", "-c", "copy", "-f", "md5", "-"],
                                           capture_output=True, text=True, check=True).stdout
            self.assertEqual(md5(inp), md5(out))
            self.assertEqual(sorted(os.listdir(d)), ["final.mov", "final.mp4"])  # no leftover .tmp

    def test_chain_off_keeps_the_loudness_and_only_limits_the_peak(self):
        with tempfile.TemporaryDirectory() as d:
            inp, out = os.path.join(d, "final.mov"), os.path.join(d, "final.mp4")
            # steady tone at about -24 LUFS with a plosive near 0 dBFS: far from -14, peak above -1.5
            voice = "0.1*sin(2*PI*440*t)+0.95*sin(2*PI*110*t)*between(t,2,2.02)"
            subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=30:d=4",
                            "-f", "lavfi", "-i", "aevalsrc=%s:s=48000:d=4" % voice.replace(",", "\\,"),
                            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", inp], check=True)
            before = pa.measure(inp, "anull", "I=-14:TP=-1.5:LRA=11")
            B = {"chain": "off", "loudnorm": {"TP": -1.5}, "bitrate": "160k"}
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                r = pa.run(inp, out, B)
            self.assertEqual(r["mode"], "off")
            self.assertLessEqual(r["TP"], -1.5)
            # no gain toward a loudness target: only the limiter takes a little off (the burst is 1.5 LU of the 4 s)
            self.assertLessEqual(abs(r["I"] - before["input_i"]), 1.0)
            self.assertGreater(abs(r["I"] + 14), 5)
            ok = [l for l in buf.getvalue().splitlines() if l.startswith("ok")][0]
            self.assertIn("chain off", ok); self.assertIn("%.1f LUFS" % r["I"], ok)
            self.assertNotIn("highpass", buf.getvalue())
            info = subprocess.run([FF, "-hide_banner", "-i", out], capture_output=True, text=True).stderr
            self.assertRegex(info, r"Audio: aac.*48000 Hz")
            self.assertEqual(sorted(os.listdir(d)), ["final.mov", "final.mp4"])

    def test_a_hot_voice_plus_an_effect_goes_over_full_scale_in_the_mix_and_the_final_limiter_catches_it(self):
        with tempfile.TemporaryDirectory() as d:
            inp = os.path.join(d, "final.mov")
            # a phone voice near 0 dBFS (chain off keeps it there) and an effect at full volume on top of it
            subprocess.run([FF, "-v", "error", "-nostdin", "-y", "-f", "lavfi", "-i", "aevalsrc=0.9*sin(2*PI*220*t):s=48000:d=3",
                            "-c:a", "pcm_s16le", inp], check=True, stdin=subprocess.DEVNULL)
            loud = os.path.join(d, "loud.wav")
            subprocess.run([FF, "-v", "error", "-nostdin", "-y", "-f", "lavfi", "-i", "aevalsrc=0.9:s=48000:d=0.3",
                            "-c:a", "pcm_s16le", loud], check=True, stdin=subprocess.DEVNULL)
            cues = [{"t": 1.0, "sound": "click", "vol": 1.0}]
            with unittest.mock.patch.object(pa.sfx, "path", lambda sound: loud), contextlib.redirect_stdout(io.StringIO()):
                mixed = pa.mix_sfx(inp, cues, os.path.join(d, "mix.sfx.mov"))
                raw = subprocess.run([FF, "-v", "error", "-nostdin", "-i", mixed, "-map", "0:a:0", "-f", "f32le", "-"],
                                     capture_output=True, check=True, stdin=subprocess.DEVNULL).stdout
                peak = max(abs(x) for x in memoryview(raw).cast("f"))
                self.assertGreater(peak, 1.5)  # 0.9 + 0.9: kept, not clipped at 1.0 before the limiter
                for B in ({"chain": "off", "loudnorm": {"TP": -1.5}, "bitrate": "160k"}, A):
                    out = os.path.join(d, "final-%s.mp4" % pa.mode(B))
                    r = pa.run(inp, out, B, cues)
                    self.assertLessEqual(r["TP"], -1.5, pa.mode(B))
                    self.assertFalse(os.path.exists(os.path.splitext(out)[0] + ".sfx.mov"))
                    if pa.mode(B) != "off":
                        continue  # chain on compresses and normalizes first, which hides the flat tops
                    # no flat tops in the effect window: a clipped intermediate leaves many samples
                    # pinned at the peak (about 0.47), a float one about as few as a sine (about 0.04)
                    raw = subprocess.run([FF, "-v", "error", "-nostdin", "-i", out, "-map", "0:a:0", "-f", "f32le", "-"],
                                         capture_output=True, check=True, stdin=subprocess.DEVNULL).stdout
                    x = memoryview(raw).cast("f")[int(48000 * 1.05):int(48000 * 1.25)]
                    top = max(abs(v) for v in x)
                    flat = sum(1 for v in x if abs(v) >= 0.995 * top) / len(x)
                    self.assertLess(flat, 0.15)

    def off(self, d, amp, preset_audio):
        inp, out = os.path.join(d, "final.mov"), os.path.join(d, "final-%s.mp4" % amp)
        subprocess.run([FF, "-v", "error", "-nostdin", "-y", "-f", "lavfi", "-i", "aevalsrc=%s*sin(2*PI*220*t):s=48000:d=3" % amp,
                        "-c:a", "pcm_s16le", inp], check=True, stdin=subprocess.DEVNULL)
        before = pa.measure(inp, "anull", "I=-14:TP=-1.5:LRA=11")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf): r = pa.run(inp, out, preset_audio)
        return before, r, [l for l in buf.getvalue().splitlines() if l.startswith("ok")][0], buf.getvalue()

    def test_chain_off_reports_how_much_the_final_limiter_cut_off_a_hot_recording(self):
        # a phone recording peaking near 0 dBFS (about -0.5 dBTP): the limit at -1.5 - 1.0 = -2.5 cuts about 2 dB
        with tempfile.TemporaryDirectory() as d:
            B = {"chain": "off", "loudnorm": {"TP": -1.5}, "bitrate": "160k"}
            before, r, ok, out = self.off(d, 0.94, B)
            limit = -1.5 - r["margin_db"]
            self.assertAlmostEqual(r["limiter_in_tp"], before["input_tp"], delta=0.1)
            self.assertAlmostEqual(r["limiter_limit"], limit)
            self.assertAlmostEqual(r["limiter_cut_db"], before["input_tp"] - limit, delta=0.1)
            self.assertIn("limiter -%.1f dB" % r["limiter_cut_db"], ok)
            self.assertNotIn("ignoring", out)  # a preset with only off's keys: nothing to name

    def test_chain_off_reports_an_idle_limiter_on_a_quiet_recording(self):
        with tempfile.TemporaryDirectory() as d:
            B = {"chain": "off", "loudnorm": {"TP": -1.5}, "bitrate": "160k"}
            before, r, ok, _ = self.off(d, 0.1, B)
            self.assertAlmostEqual(r["limiter_in_tp"], before["input_tp"], delta=0.1)
            self.assertEqual(r["limiter_cut_db"], 0.0)
            self.assertIn("limiter idle", ok)

    def test_chain_off_over_the_base_preset_names_the_settings_it_ignores(self):
        with tempfile.TemporaryDirectory() as d:
            _, _, _, out = self.off(d, 0.1, dict(A, chain="off"))
            self.assertIn("chain off: ignoring loudnorm.I, loudnorm.LRA, highpass_hz, compressor, pre_limiter", out)

    def base(self):  # run's loudnorm arguments in chain on
        ln = A["loudnorm"]
        return "I=%s:TP=%s:LRA=%s" % (ln["I"], ln["TP"], ln["LRA"])

    def test_chain_on_reports_the_final_limiter_too(self):
        # a steady sine: the gain down to -14 needs no pre-limiter and lands the peak far under the limit, so the
        # final limiter is idle and the peak going into it is the result's (AAC barely moves a sine's peak)
        with tempfile.TemporaryDirectory() as d:
            _, r, ok, out = self.off(d, 0.94, A)
            self.assertEqual(r["mode"], "on"); self.assertIsNone(r["pre_limit_db"])
            self.assertAlmostEqual(r["limiter_limit"], A["loudnorm"]["TP"] - r["margin_db"])
            self.assertAlmostEqual(r["limiter_in_tp"], r["TP"], delta=0.5)
            self.assertEqual(r["limiter_cut_db"], 0.0)
            self.assertTrue(ok.endswith(", pre-limiter off, "
                                        "limiter idle (true peak in %.1f dBTP, limit %.1f)"
                                        % (r["limiter_in_tp"], r["limiter_limit"])), ok)
            self.assertNotIn("ignoring", out)

    def test_chain_on_reports_what_the_auto_pre_limiter_took_off_the_peaks(self):
        # plosives near 0 dBFS over a quiet voice: linear gain needs the auto pre-limiter. The ok line names its cut
        # against the peak going in (pass 1's first, unlimited measurement), before the final limiter's figure
        with tempfile.TemporaryDirectory() as d:
            inp, out = os.path.join(d, "final.mov"), os.path.join(d, "final.mp4")
            voice = ("0.08*sin(2*PI*180*t)*(0.6+0.4*sin(2*PI*4*t))"
                     "+0.9*exp(-mod(t,1.3)*120)*sin(2*PI*110*t)*lt(mod(t,1.3),0.05)")
            subprocess.run([FF, "-v", "error", "-nostdin", "-y", "-f", "lavfi", "-i",
                            "aevalsrc=%s:s=44100:d=6" % voice.replace(",", "\\,"), "-c:a", "pcm_s16le", inp],
                           check=True, stdin=subprocess.DEVNULL)
            peak_in = pa.measure(inp, pa.chain(A), self.base())["input_tp"]
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf): r = pa.run(inp, out, A)
            ok = [l for l in buf.getvalue().splitlines() if l.startswith("ok")][0]
            pre = r["pre_limit_db"]
            self.assertIsNotNone(pre); self.assertLess(pre, peak_in)
            self.assertEqual(r["pre_limiter_in_tp"], peak_in)
            self.assertAlmostEqual(r["pre_limiter_cut_db"], peak_in - pre)
            self.assertIn(", pre-limiter -%.1f dB (peak in %.1f dBTP, limit %.1f), limiter "
                          % (peak_in - pre, peak_in, pre), ok)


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
        with open(os.path.join(self.dir, "plan.json"), "w") as f: f.write('[{"s": 0.0, "e": 9.0, "ev": []}]')
        with open(os.path.join(self.dir, "sfx.json"), "w") as f: f.write(cues)

    def test_name_fills_in_out_and_the_preset_and_no_sfx_json_means_no_cues(self):
        inp, out, audio, cues, tl, punched = self.main(["--name", "clip"])
        self.assertEqual((inp, out), (os.path.join(self.dir, "render", "final.mov"), os.path.join(self.dir, "final.mp4")))
        self.assertEqual(audio, A)
        self.assertEqual(list(cues), [])
        self.assertIsNone(tl)  # no cues: no plan needed

    def test_name_mixes_sfx_json_when_it_exists(self):
        self.sfx('[{"t": 1.0, "sound": "click"}]')
        _, _, _, cues, tl, _ = self.main(["--name", "clip"])
        self.assertEqual((cues, tl.plan, tl.fps), ([{"t": 1.0, "sound": "click"}], [{"s": 0.0, "e": 9.0, "ev": []}], 30.0))

    def test_a_video_preset_with_only_chain_off_keeps_the_base_peak_and_bitrate(self):
        with open(os.path.join(self.dir, "preset.json"), "w") as f:
            json.dump({"base": "presets/tiktok-vertical.json", "audio": {"chain": "off"}}, f)
        audio = self.main(["--name", "clip"])[2]
        self.assertEqual(pa.mode(audio), "off")
        self.assertEqual((audio["loudnorm"]["TP"], audio["bitrate"]), (-1.5, "160k"))
        pa.check_preset(audio)

    def test_no_sfx_skips_an_existing_sfx_json(self):
        self.sfx('[{"t": 1.0, "sound": "click"}]')
        self.assertEqual(list(self.main(["--name", "clip", "--no-sfx"])[3]), [])

    def test_explicit_flags_win(self):
        other = os.path.join(self.tmp.name, "x.mov"); open(other, "w").close()
        inp, out = self.main(["--name", "clip", "--in", other, "--out", "o.mp4"])[:2]
        self.assertEqual((inp, out), (other, "o.mp4"))

    def test_a_missing_sfx_file_is_a_clean_error(self):
        with self.assertRaises(SystemExit) as e:
            self.main(["--name", "clip", "--sfx", os.path.join(self.tmp.name, "nope.json")])
        self.assertIn("nope.json not found", str(e.exception.code))

    def test_without_name_the_flags_are_still_required(self):
        with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit):
            pa.main(["--preset", "presets/tiktok-vertical.json", "--out", "o.mp4"])
        self.assertIn("--in or --name is required", err.getvalue())


def fake_ffprobe(bindir, duration):
    """An ffprobe that reports a 1080x1920 30 fps video of `duration` s (as in test_publish)."""
    p = os.path.join(bindir, "ffprobe")
    out = json.dumps({"streams": [{"width": 1080, "height": 1920, "r_frame_rate": "30/1"}],
                      "format": {"duration": str(duration)}})
    with open(p, "w") as f: f.write(f"#!/bin/sh\necho '{out}'\n")
    os.chmod(p, 0o755)


class Mixed(Exception):
    """Raised by the patched ffmpeg: the checks let the mix through."""


class PlanCheck(unittest.TestCase):
    """sfx.json against plan.json before any ffmpeg call: the plan next to --sfx (or --plan), --no-plan, the render's
    duration and a plan newer than sfx.json."""
    PLAN = [{"s": 0.0, "e": 4.0, "ev": []}, {"s": 5.0, "e": 9.0, "ev": [], "j": [0.5, "both"]}]  # 8 s, J-cut at 4 s

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.dir = os.path.join(self.tmp.name, "clip"); os.makedirs(os.path.join(self.dir, "render"))
        self.inp = os.path.join(self.dir, "render", "final.mov"); open(self.inp, "w").close()
        self.bin = os.path.join(self.tmp.name, "bin"); os.mkdir(self.bin)
        fake_ffprobe(self.bin, 8.0)
        for p in (unittest.mock.patch.object(video, "VIDEOS", self.tmp.name),
                  unittest.mock.patch.dict(os.environ, {"PATH": self.bin + os.pathsep + os.environ["PATH"]}),
                  unittest.mock.patch.object(pa.ff, "run", self.no_ffmpeg),
                  unittest.mock.patch.object(pa, "ffmpeg_ln", self.no_ffmpeg)):
            p.start(); self.addCleanup(p.stop)
        self.write("plan.json", self.PLAN)

    @staticmethod
    def no_ffmpeg(*a, **k): raise Mixed()

    def write(self, name, data, folder=None):
        path = os.path.join(folder or self.dir, name)
        with open(path, "w") as f: json.dump(data, f)
        return path

    def main(self, *argv):
        """postaudio without --name (the documented command with --sfx); returns (exit message or Mixed, stdout)."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            try: pa.main(["--preset", "presets/tiktok-vertical.json", "--in", self.inp,
                          "--out", os.path.join(self.dir, "final.mp4"), *argv])
            except SystemExit as e: return str(e.code), out.getvalue()
            except Mixed as e: return e, out.getvalue()
        self.fail("postaudio returned without mixing or exiting")

    def test_refuses_a_whoosh_on_a_jcut_join_with_the_plan_next_to_sfx_json(self):
        sfx_json = self.write("sfx.json", [{"t": 4.2, "sound": "whoosh-short"}])
        msg, _ = self.main("--sfx", sfx_json)
        self.assertIn("sfx.json has problems", msg)
        self.assertIn("#0: whoosh at 4.2s on the join", msg)

    def test_refuses_a_whoosh_on_a_join_the_render_punched(self):
        self.write("plan.json", [self.PLAN[0], {"s": 5.0, "e": 9.0, "ev": []}])  # a plain join at 4 s
        sfx_json = self.write("sfx.json", [{"t": 4.0, "sound": "whoosh-short"}])
        self.assertIsInstance(self.main("--sfx", sfx_json)[0], Mixed)
        self.write("punch.json", {"lines": [], "joins": [{"n": 0, "t": 4.0}]}, os.path.dirname(self.inp))
        msg, _ = self.main("--sfx", sfx_json)
        self.assertIn("#0: whoosh at 4.0s on the join 4.00s-4.00s, which has punch-in and whoosh", msg)
        self.assertIn("run render.py again", msg)

    def test_refuses_a_cue_outside_the_video(self):
        msg, _ = self.main("--sfx", self.write("sfx.json", [{"t": 8.5, "sound": "click"}]))
        self.assertIn("#0: t=8.5 outside the video", msg)

    def test_an_explicit_plan_that_does_not_exist_exits(self):
        nope = os.path.join(self.tmp.name, "nope.json")
        msg, _ = self.main("--sfx", self.write("sfx.json", [{"t": 2.0, "sound": "click"}]), "--plan", nope)
        self.assertEqual(msg, f"{nope} not found")

    def test_cues_with_no_plan_found_exit_and_say_how_to_go_on(self):
        os.remove(os.path.join(self.dir, "plan.json"))
        msg, _ = self.main("--sfx", self.write("sfx.json", [{"t": 2.0, "sound": "click"}]))
        self.assertIn(os.path.join(self.dir, "plan.json") + " not found", msg)
        self.assertIn("--no-plan", msg)

    def test_name_takes_the_folders_plan_even_with_sfx_elsewhere(self):
        other = os.path.join(self.tmp.name, "other"); os.mkdir(other)
        sfx_json = self.write("sfx.json", [{"t": 4.2, "sound": "whoosh-short"}], other)
        msg, _ = self.main("--name", "clip", "--sfx", sfx_json)
        self.assertIn("#0: whoosh at 4.2s on the join", msg)

    def test_a_render_whose_duration_differs_from_the_plans_by_more_than_a_frame_exits(self):
        sfx_json = self.write("sfx.json", [{"t": 2.0, "sound": "click"}])
        fake_ffprobe(self.bin, 8.1)  # 3 frames longer at 30 fps: rendered from another plan
        msg, _ = self.main("--sfx", sfx_json)
        self.assertIn("8.10 s", msg); self.assertIn("8.00 s", msg); self.assertIn("render.py", msg)
        fake_ffprobe(self.bin, 8.02)  # within one frame
        self.assertIsInstance(self.main("--sfx", sfx_json)[0], Mixed)

    def test_without_effects_an_in_that_is_not_the_whole_plan_exits(self):
        fake_ffprobe(self.bin, 3.0)  # one chapter's chapterNN.mov: its loudness alone would differ from its neighbours'
        for argv in (("--name", "clip", "--no-sfx"), ("--plan", os.path.join(self.dir, "plan.json"))):
            with self.subTest(argv=argv):
                msg, _ = self.main(*argv)
                self.assertIn("3.00 s but plan.json gives 8.00 s", msg); self.assertIn("chapterNN.mov", msg)
        fake_ffprobe(self.bin, 8.0)
        self.assertIsInstance(self.main("--name", "clip", "--no-sfx")[0], Mixed)

    def test_a_plan_newer_than_sfx_json_warns_and_still_mixes(self):
        sfx_json = self.write("sfx.json", [{"t": 2.0, "sound": "click"}])
        plan = os.path.join(self.dir, "plan.json")
        os.utime(sfx_json, (1000, 1000)); os.utime(plan, (2000, 2000))
        res, out = self.main("--sfx", sfx_json)
        self.assertIsInstance(res, Mixed)
        self.assertIn("warning: ", out); self.assertIn("newer than", out)
        os.utime(plan, (500, 500))
        self.assertNotIn("warning", self.main("--sfx", sfx_json)[1])

    def test_a_plan_render_would_refuse_is_a_clean_error(self):
        self.write("plan.json", [self.PLAN[0], dict(self.PLAN[1], j=[5.0, "both"])])
        msg, _ = self.main("--sfx", self.write("sfx.json", [{"t": 2.0, "sound": "click"}]))
        self.assertIn("plan.json: piece 1: J-cut lead", msg)

    def test_no_plan_while_the_plan_exists_refuses(self):
        msg, _ = self.main("--sfx", self.write("sfx.json", [{"t": 4.2, "sound": "whoosh-short"}]), "--no-plan")
        self.assertIn("--no-plan, but " + os.path.join(self.dir, "plan.json") + " exists", msg)
        self.assertIn("Fix sfx.json", msg)

    def test_no_plan_and_no_effects_while_the_plan_exists_refuses_without_naming_sfx_json(self):
        msg, _ = self.main("--name", "clip", "--no-sfx", "--no-plan")
        self.assertIn("--no-plan, but " + os.path.join(self.dir, "plan.json") + " exists", msg)
        self.assertIn("--in's duration is checked against it (no effects to mix). Drop --no-plan", msg)
        self.assertNotIn("sfx.json", msg)

    def test_no_plan_without_a_plan_runs_only_the_basic_check(self):
        os.remove(os.path.join(self.dir, "plan.json"))
        sfx_json = self.write("sfx.json", [{"t": 4.2, "sound": "whoosh-short"}])
        res, out = self.main("--sfx", sfx_json, "--no-plan")
        self.assertIsInstance(res, Mixed); self.assertIn("basic check only", out)
        msg, _ = self.main("--sfx", self.write("sfx.json", [{"t": 4.2, "sound": "nope"}]), "--no-plan")
        self.assertIn("sound 'nope' does not exist", msg)


if __name__ == "__main__":
    unittest.main()
