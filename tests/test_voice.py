"""voice.py: the pauses between words, their noise, the chain picked from the noise at the loudness target, and the
CLI that merges it into videos/<name>/preset.json.

    python3 -m unittest discover tests
"""
import contextlib, io, json, os, sys, tempfile, unittest, wave
from unittest import mock

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media
from vtk import voice

SR = 48000


def w(start, end):
    return {"w": "x", "start": start, "end": end}


class Pauses(unittest.TestCase):
    def test_between_before_and_after_words_trimmed(self):
        got = voice.pauses([w(1.0, 2.0), w(3.0, 4.0)], 5.0)
        self.assertEqual([(round(a, 2), round(b, 2)) for a, b in got], [(0.08, 0.92), (2.08, 2.92), (4.08, 4.92)])

    def test_short_pauses_left_out(self):
        self.assertEqual(voice.pauses([w(0.0, 1.0), w(1.2, 2.0)], 2.0), [])  # 0.2 s - 2 * PAD < MIN_PAUSE

    def test_no_words_is_one_pause(self):
        self.assertEqual(len(voice.pauses([], 3.0)), 1)


class NoiseDb(unittest.TestCase):
    def test_median_of_window_rms(self):
        x = np.zeros(SR * 2, np.float32)
        x[:SR] = 0.01 * np.sign(np.sin(np.arange(SR)))  # square-ish, RMS 0.01 = -40 dBFS
        db, s = voice.noise_db(x, SR, [(0.0, 1.0)])
        self.assertAlmostEqual(db, -40.0, delta=0.1)
        self.assertAlmostEqual(s, 1.0)

    def test_digital_silence_reads_the_floor(self):
        db, _ = voice.noise_db(np.zeros(SR, np.float32), SR, [(0.0, 1.0)])
        self.assertEqual(db, voice.SILENCE_DB)

    def test_a_breath_does_not_move_the_median(self):
        x = np.full(SR, 0.001, np.float32)  # -60 dBFS
        x[:SR // 10] = 0.3                  # a loud 0.1 s breath
        db, _ = voice.noise_db(x, SR, [(0.0, 1.0)])
        self.assertAlmostEqual(db, -60.0, delta=0.1)

    def test_no_whole_window(self):
        self.assertEqual(voice.noise_db(np.zeros(SR, np.float32), SR, [(0.0, 0.01)]), (None, 0))


class IsPhone(unittest.TestCase):
    def test_iphone(self):
        self.assertEqual(voice.is_phone({"com.apple.quicktime.make": "Apple",
                                         "com.apple.quicktime.model": "iPhone 14 Pro Max"}), "iPhone 14 Pro Max")

    def test_mac_is_not(self):
        self.assertIsNone(voice.is_phone({"com.apple.quicktime.make": "Apple", "com.apple.quicktime.model": "Mac16,12"}))

    def test_android(self):
        self.assertEqual(voice.is_phone({"com.android.manufacturer": "Google", "com.android.model": "Pixel 8"}),
                         "Google Pixel 8")

    def test_no_tags(self):
        self.assertIsNone(voice.is_phone({}))


class Pick(unittest.TestCase):
    def test_phone_recording_measured_gets_near_neutral_at_its_level(self):
        # the iPhone recording the rule was calibrated on
        p = voice.pick(voice.Measure(-49.6, 50, -16.2, 6.0, "iPhone"), -14)
        self.assertEqual(p.audio, {"highpass_hz": 20, "compressor": {"ratio": 1}, "loudnorm": {"I": -16.2}})
        self.assertIn("-47.4 dBFS (> -60)", p.reason)

    def test_gated_mac_recording_keeps_the_default(self):
        p = voice.pick(voice.Measure(-90.0, 25, -27.0, 12.8, None), -14)
        self.assertIsNone(p.audio)
        self.assertIn("default chain kept", p.reason)

    def test_quiet_noisy_recording_gets_gain_up_to_the_noise_limit(self):
        # -70 dBFS noise at -30 LUFS: +10 dB brings the noise to -60, +16 would pass it
        p = voice.pick(voice.Measure(-70.0, 20, -30.0, 7.0, None), -14)
        self.assertEqual(p.audio["loudnorm"], {"I": -20.0})

    def test_never_below_the_recordings_own_level(self):
        p = voice.pick(voice.Measure(-40.0, 20, -20.0, 7.0, None), -14)
        self.assertEqual(p.audio["loudnorm"], {"I": -20.0})

    def test_louder_than_target_comes_down_to_the_target(self):
        p = voice.pick(voice.Measure(-40.0, 20, -10.0, 7.0, None), -14)
        self.assertEqual(p.audio["loudnorm"], {"I": -14})

    def test_unmeasured_phone_falls_back_to_the_device(self):
        p = voice.pick(voice.Measure(None, 0.4, -16.2, 6.0, "iPhone 15"), -14)
        self.assertEqual(p.audio["compressor"], {"ratio": 1})
        self.assertIn("iPhone 15", p.reason)

    def test_unmeasured_other_keeps_the_default(self):
        self.assertIsNone(voice.pick(voice.Measure(None, 0.4, -30.0, 6.0, None), -14).audio)


class Apply(unittest.TestCase):
    AUDIO = {"highpass_hz": 20, "compressor": {"ratio": 1}, "loudnorm": {"I": -16.2}}

    def test_merges_and_keeps_the_rest(self):
        own = {"base": "presets/camera-vertical.json", "audio": {"eq": [["peak", 500, -3, 1.4]],
                                                                  "compressor": {"attack_ms": 5}}}
        got = voice.apply(own, self.AUDIO)
        self.assertEqual(got["base"], own["base"])
        self.assertEqual(got["audio"]["compressor"], {"attack_ms": 5, "ratio": 1})
        self.assertEqual(got["audio"]["eq"], own["audio"]["eq"])

    def test_refuses_a_key_already_set(self):
        with self.assertRaises(ValueError) as e:
            voice.apply({"audio": {"loudnorm": {"I": -16}}}, self.AUDIO)
        self.assertIn("audio.loudnorm.I", str(e.exception))

    def test_a_rerun_with_the_same_pick_is_fine(self):
        once = voice.apply({}, self.AUDIO)
        self.assertEqual(voice.apply(once, self.AUDIO), once)

    def test_force_replaces(self):
        self.assertEqual(voice.apply({"audio": {"loudnorm": {"I": -16}}}, self.AUDIO, force=True)["audio"]["loudnorm"],
                         {"I": -16.2})


def write_wav(path, x):
    with wave.open(path, "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(SR)
        f.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


def speech(noise_rms, d=8.0, seed=1):
    """A 1 s 'word' (a 220 Hz tone, -12 dBFS) every 2 s over steady noise of noise_rms; the words' times."""
    rng = np.random.default_rng(seed)
    x = rng.normal(0, noise_rms, int(d * SR)).astype(np.float32) if noise_rms else np.zeros(int(d * SR), np.float32)
    words = []
    for s in np.arange(0.5, d - 1, 2.0):
        i = int(s * SR); x[i:i + SR] += 0.25 * np.sin(2 * np.pi * 220 * np.arange(SR) / SR)
        words.append(w(float(s), float(s) + 1.0))
    return x, words


@media.skip_without_ffmpeg
class Cli(unittest.TestCase):
    def run_cli(self, noise_rms, preset=None, force=False):
        d = tempfile.mkdtemp()
        rec = os.path.join(d, "rec.wav"); x, words = speech(noise_rms); write_wav(rec, x)
        media.dump({"audio": rec, "duration": len(x) / SR, "words": words}, os.path.join(d, "transcript.json"))
        if preset is not None:
            media.dump(preset, os.path.join(d, "preset.json"))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            voice.main(["--name", d] + (["--force"] if force else []))
        p = os.path.join(d, "preset.json")
        if not os.path.exists(p):
            return out.getvalue(), None
        with open(p, encoding="utf-8") as f:
            return out.getvalue(), json.load(f)

    def test_noisy_recording_writes_near_neutral(self):
        said, P = self.run_cli(10 ** (-45 / 20))  # -45 dBFS noise
        self.assertIn("near-neutral", said)
        self.assertEqual(P["audio"]["compressor"], {"ratio": 1})
        self.assertEqual(P["audio"]["highpass_hz"], 20)
        self.assertIn("_voice", P["audio"])
        self.assertTrue(P["base"].endswith("tiktok-vertical.json"))

    def test_clean_recording_writes_nothing(self):
        said, P = self.run_cli(0)
        self.assertIn("default chain kept", said)
        self.assertIsNone(P)

    def test_keeps_the_layout_preset(self):
        layout = {"base": "presets/camera-vertical.json", "source": {"w": 720, "h": 1280, "camera_crop": [720, 1280, 0, 0]}}
        _, P = self.run_cli(10 ** (-45 / 20), preset=layout)
        self.assertEqual(P["source"], layout["source"])
        self.assertEqual(P["base"], layout["base"])

    def test_refuses_over_the_authors_choice(self):
        with self.assertRaises(SystemExit) as e:
            self.run_cli(10 ** (-45 / 20), preset={"base": "presets/camera-vertical.json",
                                                         "audio": {"compressor": {"ratio": 3}}})
        self.assertIn("audio.compressor.ratio", str(e.exception))
        self.assertIn("--force", str(e.exception))


if __name__ == "__main__":
    unittest.main()
