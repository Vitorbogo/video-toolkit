"""ff.py: the one place that runs ffmpeg/ffprobe, on a real lavfi recording.

    bin/test tests.test_ff
"""
import os, shutil, subprocess, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media
from vtk import ff


@media.skip_without_ffmpeg
class Real(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        cls.video = media.recording(os.path.join(cls.d, "g.mov"), d=2)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d)

    def test_probe(self):
        p = ff.probe(self.video)
        self.assertEqual((p.w, p.h, p.fps), (320, 240, 30.0))
        self.assertAlmostEqual(p.duration, 2.0, delta=0.05)
        self.assertEqual(p.color, ff.Color("", "", "", ""))  # libx264 from testsrc2: no tags

    def test_probe_reads_the_colour_tags(self):
        tagged = media.recording(os.path.join(self.d, "hlg.mov"), d=0.2, video="testsrc2=s=64x48:r=30:d=0.2,setparams="
                                 "colorspace=bt2020nc:range=limited:color_trc=arib-std-b67:color_primaries=bt2020")
        self.assertEqual(ff.probe(tagged).color, ff.Color("bt2020nc", "tv", "arib-std-b67", "bt2020"))

    def test_probe_swaps_a_rotated_recording(self):
        rot = os.path.join(self.d, "rot.mov")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-display_rotation", "90", "-i", self.video, "-c", "copy", rot],
                       check=True)
        self.assertEqual(ff.probe(rot)[:2], (240, 320))

    def test_tags(self):
        tagged = os.path.join(self.d, "tagged.mov")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", self.video, "-c", "copy", "-movflags", "use_metadata_tags",
                        "-metadata", "com.apple.quicktime.model=iPhone 14 Pro Max", tagged], check=True)
        self.assertEqual(ff.tags(tagged).get("com.apple.quicktime.model"), "iPhone 14 Pro Max")
        self.assertNotIn("com.apple.quicktime.model", ff.tags(self.video))

    def test_probe_of_something_unreadable_is_an_ffmpeg_error(self):
        bad = os.path.join(self.d, "bad.mov")
        with open(bad, "w") as f: f.write("not a video")
        with self.assertRaises(ff.FFmpegError) as e:
            ff.probe(bad)
        self.assertIn("bad.mov", str(e.exception))

    def test_frames_and_measure(self):
        fr = ff.frames(self.video)
        self.assertEqual(len(fr), 60)
        self.assertEqual({b.pts - a.pts for a, b in zip(fr, fr[1:])}.__len__(), 1)  # constant frame rate
        self.assertEqual(len({f.crc for f in fr}), 60)  # testsrc2 moves: every frame differs
        self.assertEqual(ff.measure(self.video), (60, 2 * 48000))

    def test_grab_is_one_rgb_frame_of_the_asked_size(self):
        px = ff.grab(self.video, 0.5, "scale=32:24", (32, 24))
        self.assertEqual(len(px), 32 * 24 * 3)
        with self.assertRaises(ff.FFmpegError):
            ff.grab(self.video, 0.5, "scale=32:24", (64, 48))  # not what came out

    def test_grab_past_the_end_is_an_error(self):
        with self.assertRaises(ff.FFmpegError) as e:
            ff.grab(self.video, 30, None, (320, 240))
        self.assertTrue(e.exception.no_frame)

    def test_pcm(self):
        self.assertEqual(len(ff.pcm(self.video, 8000)), 2 * 8000 * 2)  # 2 s, mono, 16-bit
        self.assertEqual(len(ff.pcm(self.video, 8000, ch=2)), 2 * 8000 * 2 * 2)

    def test_run_raises_with_the_stderr_tail(self):
        with self.assertRaises(ff.FFmpegError) as e:
            ff.run(["-i", os.path.join(self.d, "missing.mov"), "-f", "null", "-"])
        self.assertFalse(e.exception.no_frame)
        self.assertIn("missing.mov", str(e.exception))
        self.assertIn("missing.mov", e.exception.stderr)

    def test_run_returns_text_or_bytes(self):
        out = ff.run(["-i", self.video, "-map", "0:v", "-frames:v", "1", "-f", "framecrc", "-"])
        self.assertIsInstance(out.stdout, str)
        out = ff.run(["-i", self.video, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"], binary=True)
        self.assertEqual(len(out.stdout), 320 * 240)


class Missing(unittest.TestCase):
    def test_no_binary_is_an_ffmpeg_error(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"PATH": d}):
            with self.assertRaises(ff.FFmpegError) as e:
                ff.run(["-version"])
            self.assertIn("ffmpeg not found", str(e.exception))
            self.assertTrue(e.exception.missing)
            with self.assertRaises(ff.FFmpegError) as e:
                ff.probe("x.mov")
            self.assertIn("ffprobe not found", str(e.exception))


if __name__ == "__main__":
    unittest.main()
