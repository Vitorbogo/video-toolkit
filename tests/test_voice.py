"""voice.py: the pauses between words, their noise, the chain picked from the noise at the loudness target, and the
CLI that merges it into videos/<name>/preset.json.

    bin/test tests.test_voice
"""
import contextlib, io, json, os, subprocess, sys, tempfile, unittest, wave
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

    def test_channels_by_mean_power(self):
        x = np.zeros((SR, 2), np.float32)
        x[:, 0] = 0.01 * np.sign(np.sin(np.arange(SR)))  # -40 dBFS on one channel, silence on the other
        db, _ = voice.noise_db(x, SR, [(0.0, 1.0)])
        self.assertAlmostEqual(db, -43.0, delta=0.1)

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
        p = voice.pick(voice.Measure(-49.2, 50, -16.2, 6.0, "iPhone"), -14)
        self.assertEqual(p.audio, {"highpass_hz": 20, "compressor": {"ratio": 1}, "loudnorm": {"I": -16.2}})
        self.assertIn("-47.0 dBFS (> -60)", p.reason)

    def test_gated_mac_recording_keeps_the_default(self):
        p = voice.pick(voice.Measure(-90.0, 25, -27.0, 12.8, None), -14)
        self.assertIsNone(p.audio)
        self.assertIn("default chain kept", p.reason)

    def test_quiet_noisy_recording_gets_gain_up_to_the_noise_limit(self):
        # -70 dBFS noise at -30 LUFS: +10 dB brings the noise to -60, +16 would pass it
        p = voice.pick(voice.Measure(-70.0, 20, -30.0, 7.0, None), -14)
        self.assertEqual(p.audio["loudnorm"], {"I": -20.0})

    def test_the_limit_is_minus_60_at_the_target(self):
        self.assertIsNone(voice.pick(voice.Measure(-66.0, 20, -20.0, 7.0, None), -14).audio)       # -60.0: kept
        self.assertIsNotNone(voice.pick(voice.Measure(-65.9, 20, -20.0, 7.0, None), -14).audio)    # -59.9: picked

    def test_never_above_the_target_after_rounding(self):
        p = voice.pick(voice.Measure(-40.0, 20, -10.0, 7.0, None), -14.05)
        self.assertLessEqual(p.audio["loudnorm"]["I"], -14.05)

    def test_never_below_the_recordings_own_level(self):
        p = voice.pick(voice.Measure(-40.0, 20, -20.0, 7.0, None), -14)
        self.assertEqual(p.audio["loudnorm"], {"I": -20.0})

    def test_louder_than_target_comes_down_to_the_target(self):
        p = voice.pick(voice.Measure(-40.0, 20, -10.0, 7.0, None), -14)
        self.assertEqual(p.audio["loudnorm"], {"I": -14})

    def test_the_compressors_cut_counts_in_the_gain(self):
        # already at the target: no gain for the raw level, but the 2:1 compressor takes the speech 3 dB down and
        # loudnorm gives it back, lifting the pauses with it (-62 -> -59)
        self.assertIsNone(voice.pick(voice.Measure(-62.0, 20, -14.0, 7.0, None), -14).audio)
        p = voice.pick(voice.Measure(-62.0, 20, -14.0, 7.0, None, -17.0), -14)
        self.assertIn("-59.0 dBFS (> -60)", p.reason)
        self.assertIn("-17.0 after the compressor", p.reason)
        self.assertEqual(p.audio["loudnorm"], {"I": -14})  # measured against the raw level: no compressor in it

    def test_unmeasured_phone_falls_back_to_the_device(self):
        p = voice.pick(voice.Measure(None, 0.4, -16.24, 6.0, "iPhone 15"), -14)
        self.assertEqual(p.audio, {"highpass_hz": 20, "compressor": {"ratio": 1}, "loudnorm": {"I": -16.3}})
        self.assertIn("iPhone 15", p.reason)

    def test_unmeasured_other_keeps_the_default(self):
        self.assertIsNone(voice.pick(voice.Measure(None, 0.4, -30.0, 6.0, None), -14).audio)


class Apply(unittest.TestCase):
    AUDIO = {"highpass_hz": 20, "compressor": {"ratio": 1}, "loudnorm": {"I": -16.2}}
    P = voice.Pick(AUDIO, "why")

    def test_merges_and_keeps_the_rest(self):
        own = {"base": "presets/camera-vertical.json", "audio": {"eq": [["peak", 500, -3, 1.4]],
                                                                  "compressor": {"attack_ms": 5}}}
        got = voice.apply(own, self.P)
        self.assertEqual(got["base"], own["base"])
        self.assertEqual(got["audio"]["compressor"], {"attack_ms": 5, "ratio": 1})
        self.assertEqual(got["audio"]["eq"], own["audio"]["eq"])
        self.assertEqual(got["audio"]["_voice"], {"wrote": self.AUDIO, "why": "why"})

    def test_refuses_the_authors_key(self):
        with self.assertRaises(ValueError) as e:
            voice.apply({"audio": {"loudnorm": {"I": -16}}}, self.P)
        self.assertIn("audio.loudnorm.I", str(e.exception))

    def test_a_rerun_replaces_its_own_earlier_pick(self):
        once = voice.apply({}, self.P)
        again = voice.apply(once, voice.Pick({**self.AUDIO, "loudnorm": {"I": -16.3}}, "why 2"))
        self.assertEqual(again["audio"]["loudnorm"], {"I": -16.3})

    def test_an_author_edit_after_the_pick_is_kept(self):
        once = voice.apply({}, self.P)
        once["audio"]["loudnorm"]["I"] = -15  # the author changed it by hand
        with self.assertRaises(ValueError):
            voice.apply(once, voice.Pick({**self.AUDIO, "loudnorm": {"I": -16.3}}, "why 2"))

    def test_without_own_gives_back_the_preset_before_the_pick(self):
        own = {"base": "presets/camera-vertical.json", "audio": {"compressor": {"attack_ms": 5}}}
        self.assertEqual(voice.without_own(voice.apply(own, self.P)), own)
        self.assertEqual(voice.without_own(voice.apply({"base": "b"}, self.P)), {"base": "b"})

    def test_force_replaces(self):
        got = voice.apply({"audio": {"loudnorm": {"I": -16}}}, self.P, force=True)
        self.assertEqual(got["audio"]["loudnorm"], {"I": -16.2})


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
    def run_cli(self, noise_rms, preset=None, force=False, words=None, clock="pts", d=None, model=None):
        d = d or self.folder()
        rec = os.path.join(d, "rec.wav"); x, w_ = speech(noise_rms); write_wav(rec, x)
        if model:  # a phone's recording: the same audio in a .mov with the model tag
            mov = os.path.join(d, "rec.mov")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", rec, "-c:a", "pcm_s16le", "-movflags",
                            "use_metadata_tags", "-metadata", f"com.apple.quicktime.model={model}", mov], check=True)
            rec = mov
        t = {"audio": rec, "duration": len(x) / SR, "words": w_ if words is None else words}
        if clock:
            t["clock"] = clock
        media.dump(t, os.path.join(d, "transcript.json"))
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

    def folder(self):
        return self.enterContext(tempfile.TemporaryDirectory())

    def test_rerun_after_the_noise_is_gone_goes_back_to_the_default(self):
        d = self.folder()
        layout = {"base": "presets/camera-vertical.json"}
        self.run_cli(10 ** (-45 / 20), preset=layout, d=d)
        said, P = self.run_cli(0, d=d)  # same folder, the recording replaced by a clean one
        self.assertIn("default chain kept", said)
        self.assertEqual(P, layout)

    def test_too_few_pauses_and_no_phone_keeps_the_default(self):
        x, _ = speech(10 ** (-45 / 20))
        said, P = self.run_cli(10 ** (-45 / 20), words=[w(0.1, len(x) / SR - 0.1)])
        self.assertIn("pauses too short", said)
        self.assertIsNone(P)

    def test_too_few_pauses_on_a_phone_gets_near_neutral(self):
        x, _ = speech(0)
        said, P = self.run_cli(0, words=[w(0.1, len(x) / SR - 0.1)], model="iPhone 14 Pro Max")
        self.assertIn("phone recording (iPhone 14 Pro Max)", said)
        self.assertEqual(P["audio"]["compressor"], {"ratio": 1})

    def test_measures_through_the_presets_compressor(self):
        said, _ = self.run_cli(0)
        self.assertIn("after the compressor", said)

    def test_chain_off_is_left_alone(self):
        said, P = self.run_cli(10 ** (-45 / 20), preset={"base": "presets/camera-vertical.json",
                                                         "audio": {"chain": "off"}})
        self.assertIn("chain", said)
        self.assertEqual(P["audio"], {"chain": "off"})

    def test_a_transcript_from_before_the_clock_is_checked(self):
        with mock.patch.object(voice.clock, "audio_offset", return_value=0.1):
            with self.assertRaises(SystemExit) as e:
                self.run_cli(10 ** (-45 / 20), clock=None)
        self.assertIn("clock.py", str(e.exception))

    def test_decodes_on_the_picture_clock(self):
        real = voice.ff.pcm
        with mock.patch.object(voice.ff, "pcm", side_effect=real) as pcm:
            self.run_cli(0)
        self.assertEqual(pcm.call_args.kwargs.get("af"), voice.clock.ALIGN)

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
        layout = {"base": "presets/camera-vertical.json", "source": media.shipped_source("camera-vertical", 720, 1280)}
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
