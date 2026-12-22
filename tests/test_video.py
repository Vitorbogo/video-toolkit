"""Video workspace: videos/<name>/ layout and the --name defaults the CLIs share.

    bin/test tests.test_video
"""
import argparse, contextlib, io, json, os, sys, tempfile, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import lang, video


class Paths(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patch = mock.patch.object(video, "VIDEOS", self.tmp.name); self.patch.start()

    def tearDown(self):
        self.patch.stop(); self.tmp.cleanup()

    def test_plain_name_lives_under_videos_and_path_touches_no_disk(self):
        v = video.Video("my-video")
        self.assertEqual(v.name, "my-video")
        self.assertEqual(v.dir, os.path.join(self.tmp.name, "my-video"))
        self.assertEqual(v.path("covers", "x.png"), os.path.join(self.tmp.name, "my-video", "covers", "x.png"))
        self.assertFalse(os.path.exists(v.dir))

    def test_absolute_folder_is_accepted(self):
        d = os.path.join(self.tmp.name, "elsewhere", "clip"); os.makedirs(d)
        v = video.Video(d + os.sep)
        self.assertEqual((v.name, v.dir), ("clip", d))

    def test_preset_path_is_the_folders_preset_else_the_base(self):
        v = video.Video("clip"); os.makedirs(v.dir)
        self.assertEqual(v.preset_path(), video.BASE_PRESET)
        open(v.path("preset.json"), "w").close()
        self.assertEqual(v.preset_path(), v.path("preset.json"))

    def test_load_names_a_missing_or_invalid_file(self):
        v = video.Video("clip"); os.makedirs(v.dir)
        with self.assertRaises(SystemExit) as e: video.load_plan(v.path("plan.json"), v)
        self.assertEqual(str(e.exception.code), v.path("plan.json") + " not found: run cuts.py --name clip")
        with self.assertRaises(SystemExit) as e: video.load_plan(v.path("other.json"), v)  # not the folder's own plan
        self.assertEqual(str(e.exception.code), v.path("other.json") + " not found")
        with open(v.path("plan.json"), "w") as f: f.write("[{")
        with self.assertRaises(SystemExit) as e: video.load(v.path("plan.json"))
        self.assertIn("is not valid JSON", str(e.exception.code))

    def test_bad_names_are_rejected(self):
        for bad in ("", ".", "..", "../x", "a/b", "a\\b", "/"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                video.Video(bad)


class Readers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patch = mock.patch.object(video, "VIDEOS", self.tmp.name); self.patch.start()

    def tearDown(self):
        self.patch.stop(); self.tmp.cleanup()

    def write(self, v, file, text):
        with open(v.path(file), "w", encoding="utf-8") as f: f.write(text)

    def test_a_missing_folder_is_reported_by_readers_listing_the_existing_ones(self):
        for n in ("b", "a"): os.makedirs(os.path.join(self.tmp.name, n))
        v = video.Video("typo")
        with self.assertRaises(SystemExit) as e: v.edit()
        self.assertEqual(str(e.exception.code), f"{v.dir}/ doesn't exist (existing: a, b)")

    def test_edit_is_empty_when_absent_and_an_exit_naming_the_file_when_invalid(self):
        v = video.Video("clip").ensure()
        self.assertEqual(v.edit(), {})
        self.write(video.Video("bad").ensure(), "edit.json", "{")
        with self.assertRaises(SystemExit) as e: video.Video("bad").edit()
        self.assertIn(os.path.join(self.tmp.name, "bad", "edit.json") + " is not valid JSON", str(e.exception.code))

    def test_a_missing_transcript_or_plan_names_the_tool_that_makes_it(self):
        v = video.Video("clip").ensure()
        with self.assertRaises(SystemExit) as e: v.transcript()
        self.assertTrue(str(e.exception.code).endswith("not found: run transcribe_words.py --name clip"))
        with self.assertRaises(SystemExit) as e: v.plan()
        self.assertTrue(str(e.exception.code).endswith("not found: run cuts.py --name clip"))

    def test_readers_parse_once(self):
        v = video.Video("clip").ensure()
        self.write(v, "plan.json", '[{"s": 0}]')
        self.assertEqual(v.plan(), [{"s": 0}])
        os.remove(v.path("plan.json"))
        self.assertIs(v.plan(), v.plan())

    def test_preset_is_the_base_without_a_folder_preset(self):
        v = video.Video("clip").ensure()
        with open(video.BASE_PRESET, encoding="utf-8") as f: base = json.load(f)
        self.assertEqual(v.preset(), base)

    def test_a_folder_preset_inherits_from_its_base(self):
        v = video.Video("clip").ensure()
        base = os.path.join(self.tmp.name, "base.json")
        with open(base, "w") as f: json.dump({"canvas": {"w": 1080, "fps": 30}, "subtitles": {"font": "A"}}, f)
        self.write(v, "preset.json", json.dumps({"base": base, "canvas": {"fps": 60}}))
        self.assertEqual(v.preset(), {"canvas": {"w": 1080, "fps": 60}, "subtitles": {"font": "A"}})

    def test_recording_is_the_audio_transcribe_words_wrote(self):
        v = video.Video("clip").ensure()
        self.write(v, "transcript.json", json.dumps({"audio": "/rec/take1.mov", "words": []}))
        self.assertEqual(v.recording(), "/rec/take1.mov")

    def test_lang_reads_edit_then_transcript_and_needs_neither_file(self):
        v = video.Video("clip").ensure()
        with self.assertRaises(lang.Undetected): v.lang()
        self.write(v, "transcript.json", json.dumps({"lang": "pt", "words": []}))
        self.assertEqual(video.Video("clip").lang(), ("pt", "transcript.json"))
        self.write(v, "edit.json", json.dumps({"lang": "en"}))
        self.assertEqual(video.Video("clip").lang(), ("en", "edit.json"))

    def test_a_missing_folder_under_the_repo_is_shown_from_the_repo(self):
        with mock.patch.object(video, "VIDEOS", os.path.join(video.ROOT, "videos")):
            with self.assertRaises(SystemExit) as e: video.Video("no-such-video-xyz").edit()
        self.assertTrue(str(e.exception.code).startswith("videos/no-such-video-xyz/ doesn't exist (existing: "))

    def test_an_absolute_folder_names_itself_in_hints_and_lists_nothing(self):
        d = os.path.join(self.tmp.name, "elsewhere", "clip")
        with self.assertRaises(SystemExit) as e: video.Video(d).edit()
        self.assertEqual(str(e.exception.code), f"{d}/ doesn't exist")
        v = video.Video(d).ensure()
        with self.assertRaises(SystemExit) as e: v.transcript()
        self.assertTrue(str(e.exception.code).endswith(f"run transcribe_words.py --name {d}"))
        with self.assertRaises(SystemExit) as e: video.load_plan(v.path("plan.json"), v)
        self.assertTrue(str(e.exception.code).endswith(f"run cuts.py --name {d}"))

    def test_require_alone_checks_the_folder(self):
        v = video.Video("clip")
        with self.assertRaises(SystemExit): v.require()
        self.assertIs(v.ensure().require(), v)

    def test_preset_is_cached(self):
        v = video.Video("clip").ensure()
        self.assertIs(v.preset(), v.preset())

    def test_ensure_creates_the_folder(self):
        v = video.Video("new").ensure()
        self.assertTrue(os.path.isdir(v.dir))


class Fill(unittest.TestCase):
    def parser(self):
        ap = argparse.ArgumentParser()
        ap.add_argument("--name"); ap.add_argument("--video"); ap.add_argument("--spec")
        return ap

    def fill(self, argv):
        ap = self.parser(); a = ap.parse_args(argv)
        with mock.patch.object(video, "VIDEOS", "/v"):
            return video.fill(ap, a, {"video": "final.mp4", "spec": "thumb.json"}), a

    def test_name_fills_the_missing_flags(self):
        v, a = self.fill(["--name", "n"])
        self.assertEqual(v.dir, "/v/n")
        self.assertEqual((a.video, a.spec), ("/v/n/final.mp4", "/v/n/thumb.json"))

    def test_explicit_flag_wins(self):
        _, a = self.fill(["--name", "n", "--video", "other.mp4"])
        self.assertEqual((a.video, a.spec), ("other.mp4", "/v/n/thumb.json"))

    def test_all_flags_given_needs_no_name(self):
        v, a = self.fill(["--video", "x.mp4", "--spec", "s.json"])
        self.assertIsNone(v)
        self.assertEqual((a.video, a.spec), ("x.mp4", "s.json"))

    def test_missing_flag_without_name_is_a_usage_error_naming_both(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            self.fill(["--video", "x.mp4"])
        self.assertIn("--spec or --name is required", err.getvalue())

    def test_bad_name_is_a_usage_error(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            self.fill(["--name", "../x"])
        self.assertIn("--name", err.getvalue())


if __name__ == "__main__":
    unittest.main()
