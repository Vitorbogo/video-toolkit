#!/usr/bin/env python3
"""Video workspace: videos/<name>/ layout and the --name defaults the CLIs share."""
import argparse, contextlib, io, os, sys, tempfile, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import video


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
