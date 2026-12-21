"""clock: every time on the recording's picture timeline (pts), even when its audio stream starts later.

    python3 -m unittest discover tests
The real-clip tests build a clip whose audio starts 0.1 s after its picture (ffmpeg); skipped without ffmpeg.
"""
import contextlib, io, json, os, shutil, subprocess, sys, tempfile, unittest
import numpy as np
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import clock, engine, ff, preset, render, video
from vtk import transcribe_words as T

P = preset.load(os.path.join(ROOT, "presets/tiktok-vertical.json"))
OLD = {"source": "x", "audio": "/r.mov", "duration": 10.0, "lang": "pt",
       "words": [{"w": "Oi,", "start": 1.0, "end": 1.24}, {"w": "tudo", "start": 1.32, "end": 1.6}],
       "sentences": [{"start": 1.0, "end": 1.6, "text": "Oi, tudo"}]}
EDIT = {"lang": "pt", "style": "podcast", "replace": {"a": "b"}, "pauses": {"max": 0.5},
        "cut": [[0.9, 5.6, "note"]], "keep": [[94.9, 96.1]], "trim": [[10.42, 10.95, "smack"]],
        "blur": [[2.0, 3.0, 10, 20, 30, 40, "plate"]], "zoom": [[12.0, 1.1]], "jcut": [[72.63, "both", "n"]],
        "lcut": [[40.0, 0.25]], "pause": [[30.0, 1.2, "n"]], "chapters": [{"at": 0, "title": "Intro"}, {"at": 95.0, "title": "Two"}],
        "intro": 7.0, "outro": 65.5}


class Shift(unittest.TestCase):
    def test_times_read_off_the_transcript_or_the_audio_move_and_nothing_else(self):
        e = clock.shift_edit(EDIT, 0.1)
        self.assertEqual(e["cut"], [[1.0, 5.7, "note"]])
        self.assertEqual(e["keep"], [[95.0, 96.2]])
        self.assertEqual(e["trim"], [[10.52, 11.05, "smack"]])
        self.assertEqual(e["jcut"], [[72.73, "both", "n"]])
        self.assertEqual(e["lcut"], [[40.1, 0.25]])  # the length is not a time
        self.assertEqual(e["pause"], [[30.1, 1.2, "n"]])
        self.assertEqual((e["intro"], e["outro"]), (7.1, 65.6))  # measured on the audio (RMS), per the skill
        # read off the picture (a frame, a player): already pts, they stay; chapters are whole-second timestamps
        for k in ("blur", "zoom", "chapters"): self.assertEqual(e[k], EDIT[k])
        for k in ("lang", "style", "replace", "pauses"): self.assertEqual(e[k], EDIT[k])
        self.assertEqual(EDIT["cut"], [[0.9, 5.6, "note"]])  # the original is not touched

    def test_every_documented_time_key_is_sorted(self):
        # a new edit.json key holding times must be put in clock's lists: moved (transcript/audio) or picture
        with open(os.path.join(ROOT, "src", "vtk", "cuts.py"), encoding="utf-8") as f: doc = f.read().split('"""')[1]
        moved = clock.SPANS + clock.POINTS + clock.SCALARS
        for k in ("cut", "keep", "trim", "zoom", "blur", "intro", "outro", "jcut", "pause", "lcut"):
            self.assertIn(f'"{k}"', doc)
            self.assertIn(k, moved + clock.PICTURE)
        self.assertFalse(set(moved) & set(clock.PICTURE))

    def test_transcript_words_and_sentences_move_and_get_the_mark(self):
        t = clock.shift_transcript(OLD, 0.0837)
        self.assertEqual([(w["start"], w["end"]) for w in t["words"]], [(1.0837, 1.3237), (1.4037, 1.6837)])
        self.assertEqual((t["sentences"][0]["start"], t["sentences"][0]["end"]), (1.0837, 1.6837))
        self.assertEqual(t["clock"], clock.CLOCK)
        self.assertNotIn("clock", OLD)
        self.assertEqual(OLD["words"][0]["start"], 1.0)


class Refusal(unittest.TestCase):
    def test_an_older_transcript_is_refused_with_the_way_out(self):
        why = clock.refusal(OLD, "/r.mov", "videos/x/transcript.json", offset=lambda v: 0.0837)
        self.assertIn("videos/x/transcript.json", why)
        self.assertIn("0.084", why)
        self.assertIn("bin/py src/vtk/clock.py --name <name> --video /r.mov", why)  # run as printed

    def test_a_transcript_on_the_clock_passes_without_a_probe(self):
        self.assertIsNone(clock.refusal(dict(OLD, clock=clock.CLOCK), "/r.mov", "t",
                                        offset=lambda v: self.fail("no probe needed")))

    def test_an_older_transcript_whose_audio_starts_with_the_picture_passes(self):
        self.assertIsNone(clock.refusal(OLD, "/r.mov", "t", offset=lambda v: 0.0))

    def test_no_in_memory_shift_left(self):
        self.assertFalse(hasattr(clock, "on_video_clock"))  # migrate is the one conversion


class Migrate(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.d)
        for f, obj in (("transcript.json", OLD), ("edit.json", EDIT)):
            with open(os.path.join(self.d, f), "w", encoding="utf-8") as fh: json.dump(obj, fh)

    def read(self, f):
        with open(os.path.join(self.d, f), encoding="utf-8") as fh: return json.load(fh)

    def test_rewrites_once_and_keeps_the_old_files(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(clock.migrate(self.d, "/r.mov", offset=lambda v: 0.1), 0.1)
            self.assertEqual(clock.migrate(self.d, "/r.mov", offset=lambda v: self.fail("twice")), 0.0)
        self.assertEqual(self.read("transcript.json")["clock"], clock.CLOCK)
        self.assertEqual(self.read("transcript.json")["words"][0]["start"], 1.1)
        self.assertEqual(self.read("edit.json")["intro"], 7.1)
        self.assertEqual(self.read("transcript.json.bak"), OLD)
        self.assertEqual(self.read("edit.json.bak"), EDIT)
        with open(os.path.join(self.d, "transcript.txt"), encoding="utf-8") as f:
            self.assertIn("[00:01.1-00:01.7] Oi, tudo", f.read())
        self.assertIsNone(clock.refusal(self.read("transcript.json"), "/r.mov", "t", offset=lambda v: 0.1))

    def test_audio_with_the_picture_only_gets_the_mark(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(clock.migrate(self.d, "/r.mov", offset=lambda v: 0.0), 0.0)
        self.assertEqual(self.read("transcript.json"), dict(OLD, clock=clock.CLOCK))
        self.assertEqual(self.read("edit.json"), EDIT)


class Main(unittest.TestCase):
    """--name goes through the video workspace: the same folder rules and messages as every other CLI."""
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.d)
        p = mock.patch.object(video, "VIDEOS", self.d); p.start(); self.addCleanup(p.stop)
        os.mkdir(os.path.join(self.d, "empty"))

    def run_main(self, *argv):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
            clock.main(list(argv))
        return cm.exception.code

    def test_a_bad_name_is_a_usage_error(self):
        self.assertEqual(self.run_main("--name", "../x", "--video", "/r.mov"), 2)

    def test_a_missing_folder_lists_the_existing_ones(self):
        self.assertIn("existing: empty", self.run_main("--name", "typo", "--video", "/r.mov"))

    def test_a_folder_without_a_transcript_names_it(self):
        self.assertIn("has no transcript.json", self.run_main("--name", "empty", "--video", "/r.mov"))

    def test_migrates_videos_name(self):
        d = os.path.join(self.d, "v"); os.mkdir(d)
        with open(os.path.join(d, "transcript.json"), "w", encoding="utf-8") as fh: json.dump(OLD, fh)
        with mock.patch.object(clock, "audio_offset", lambda v: 0.0), contextlib.redirect_stdout(io.StringIO()):
            clock.main(["--name", "v", "--video", "/r.mov"])
        with open(os.path.join(d, "transcript.json"), encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["clock"], clock.CLOCK)


class Transcriber(unittest.TestCase):
    def test_new_transcript_says_its_clock(self):
        with tempfile.TemporaryDirectory() as d:
            T.write(d, "x.wav", 2.0, [{"w": "Oi.", "start": 0.5, "end": 0.8}])
            with open(os.path.join(d, "transcript.json"), encoding="utf-8") as f:
                self.assertEqual(json.load(f)["clock"], clock.CLOCK)

    def test_refuses_to_replace_an_old_transcript_an_edit_json_was_written_against(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(T.old_clock(d))
            with open(os.path.join(d, "transcript.json"), "w", encoding="utf-8") as f: json.dump(OLD, f)
            self.assertIsNone(T.old_clock(d))  # no edit.json: nothing would be misread
            with open(os.path.join(d, "edit.json"), "w", encoding="utf-8") as f: json.dump(EDIT, f)
            self.assertIn("(bin/py src/vtk/clock.py --name <name> --video RECORDING.mov)", T.old_clock(d))
            with open(os.path.join(d, "transcript.json"), "w", encoding="utf-8") as f: json.dump(dict(OLD, clock="pts"), f)
            self.assertIsNone(T.old_clock(d))


def onsets(x, sr, th=0.1, gap=0.1):
    """Times where |x| first crosses th after at least gap s below it."""
    idx = np.flatnonzero(np.abs(x) > th); out = []
    for i in idx:
        if not out or i / sr - last > gap: out.append(i / sr)
        last = i / sr
    return out


@unittest.skipIf(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None, "no ffmpeg")
class LateAudio(unittest.TestCase):
    """Beeps at audio-sample time 0.2 and 0.9 in an audio stream that starts 0.1 s after the picture: on the picture's
    timeline (what render.py seeks) they are at 0.3 and 1.0 s, and every analysis must say so."""
    BEEPS = (0.3, 1.0)

    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        cls.video = os.path.join(cls.d, "late.mov")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=320x240:r=30:d=3",
                        "-itsoffset", "0.1", "-f", "lavfi", "-i",
                        "aevalsrc=0.5*sin(2*PI*1000*t)*(between(t\\,0.2\\,0.25)+between(t\\,0.9\\,1.0)):s=48000:d=2.9",
                        "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                        "-c:a", "pcm_s16le", cls.video], check=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d)

    def test_offset_probed(self):
        self.assertAlmostEqual(clock.audio_offset(self.video), 0.1, delta=0.001)

    def test_transcriber_hears_the_beeps_at_their_pts(self):
        got = onsets(T.decode(self.video), T.SR)
        self.assertEqual(len(got), 2, got)
        for g, w in zip(got, self.BEEPS): self.assertAlmostEqual(g, w, delta=0.001)

    def test_engine_energy_at_their_pts(self):
        db, _ = engine.audio_energy(self.video)
        loud = [i * engine.WIN for i, v in enumerate(db) if v > -20]
        starts = [t for i, t in enumerate(loud) if i == 0 or t - loud[i - 1] > 0.05]
        self.assertEqual(len(starts), 2, starts)
        for g, w in zip(starts, self.BEEPS): self.assertAlmostEqual(g, w, delta=engine.WIN + 0.001)

    def test_render_plays_them_at_their_pts(self):
        # piece 1 from 0.0 (before the audio starts: it must not pull the audio early), piece 2 from 0.8
        plan = [{"s": 0.0, "e": 0.5, "ev": []}, {"s": 0.8, "e": 1.2, "ev": []}]
        wav = os.path.join(self.d, "sound.wav")
        ff.run(render.sound_cmd(plan, [15, 12], P, self.video, wav))
        x = np.frombuffer(ff.pcm(wav, render.AR), np.int16) / 32768
        got = onsets(x, render.AR)
        self.assertEqual(len(got), 2, got)
        for g, w in zip(got, (0.3, 0.5 + 0.2)): self.assertAlmostEqual(g, w, delta=0.001)


if __name__ == "__main__":
    unittest.main()
