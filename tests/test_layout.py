"""layout.py: the starting preset picked from the recording's format (portrait -> camera only, landscape -> a choice),
the largest centered crop of the camera box's shape, and the CLI that writes videos/<name>/preset.json.

    python3 -m unittest discover tests
"""
import contextlib, io, json, os, subprocess, sys, tempfile, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media
from vtk import ff, layout, preset, render, video

CAMERA = preset.load(os.path.join(ROOT, layout.CAMERA_ONLY))
BOX = (CAMERA["canvas"]["w"], CAMERA["layout"]["camera"]["h"])  # the camera's box on the canvas: 1080x1920


class CenterCrop(unittest.TestCase):
    """Largest centered crop of a w x h frame with the box's shape, on even pixels."""

    def test_9_16_phone_is_the_whole_frame(self):
        self.assertEqual(layout.center_crop(720, 1280, BOX), [720, 1280, 0, 0])
        self.assertEqual(layout.center_crop(1080, 1920, BOX), [1080, 1920, 0, 0])

    def test_3_4_keeps_the_height_and_centers_the_width(self):
        self.assertEqual(layout.center_crop(1440, 1920, BOX), [1080, 1920, 180, 0])
        self.assertEqual(layout.center_crop(1080, 1440, BOX), [810, 1440, 134, 0])  # 135 -> even 134

    def test_taller_than_9_16_keeps_the_width_and_centers_the_height(self):
        self.assertEqual(layout.center_crop(1170, 2532, BOX), [1170, 2080, 0, 226])

    def test_landscape_takes_the_full_height(self):
        self.assertEqual(layout.center_crop(1920, 1080, BOX), [608, 1080, 656, 0])  # 607.5 -> nearest even

    def test_every_crop_passes_renders_stretch_check(self):
        for w, h in [(720, 1280), (1440, 1920), (1080, 1440), (1170, 2532), (1920, 1080), (2518, 1726), (321, 241)]:
            cw, ch, x, y = crop = layout.center_crop(w, h, BOX)
            S = {"w": w, "h": h, "camera_crop": crop}
            self.assertEqual(render.check_source(S, (w, h), [], fill=BOX), [], (w, h))
            self.assertTrue(cw % 2 == ch % 2 == x % 2 == y % 2 == 0, crop)
            self.assertLessEqual(abs((x + cw / 2) - w / 2), 1.5)  # centered
            self.assertLessEqual(abs((y + ch / 2) - h / 2), 1.5)


class Start(unittest.TestCase):
    def test_portrait_is_camera_only(self):
        for w, h in [(720, 1280), (1440, 1920)]:
            P = layout.start(w, h)
            self.assertEqual(P, {"base": layout.CAMERA_ONLY,
                                 "source": {"w": w, "h": h, "camera_crop": layout.center_crop(w, h, BOX)}})

    def test_landscape_needs_a_choice(self):
        for w, h in [(1920, 1080), (1080, 1080)]:  # square too: it can hold a screen
            with self.assertRaises(layout.NeedsChoice) as e:
                layout.start(w, h)
            self.assertIn("--camera-only", str(e.exception))
            self.assertIn("tiktok-vertical", str(e.exception))

    def test_landscape_camera_only_is_the_full_height_crop(self):
        self.assertEqual(layout.start(1920, 1080, camera_only=True)["source"]["camera_crop"], [608, 1080, 656, 0])

    def test_the_written_preset_loads_camera_only(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "preset.json")
            media.dump(layout.start(720, 1280), p)
            P = preset.load(p)
        self.assertFalse(preset.has_slide(P))
        self.assertEqual((P["source"]["w"], P["source"]["h"], P["source"]["camera_crop"]), (720, 1280, [720, 1280, 0, 0]))
        self.assertEqual(P["layout"]["camera"], {"y": 0, "h": 1920})
        self.assertEqual(P["canvas"], preset.load(os.path.join(ROOT, "presets/tiktok-vertical.json"))["canvas"])


class HasSlide(unittest.TestCase):
    def test_slide_null_is_camera_only(self):
        self.assertTrue(preset.has_slide(preset.load(os.path.join(ROOT, "presets/tiktok-vertical.json"))))
        self.assertFalse(preset.has_slide(CAMERA))
        self.assertIsNone(CAMERA["layout"]["slide"])


class Cli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        p = mock.patch.object(video, "VIDEOS", self.tmp.name); p.start(); self.addCleanup(p.stop)
        self.out = os.path.join(self.tmp.name, "clip", "preset.json")

    def main(self, argv, size=(720, 1280)):
        buf = io.StringIO()
        with mock.patch.object(ff, "probe", lambda path: ff.Probe(*size, 10.0, 30.0)), contextlib.redirect_stdout(buf):
            layout.main(argv)
        return buf.getvalue()

    def written(self):
        with open(self.out, encoding="utf-8") as f:
            return json.load(f)

    def test_portrait_writes_the_folders_preset(self):
        log = self.main(["--name", "clip", "--video", "rec.mov"])
        self.assertEqual(self.written(), layout.start(720, 1280))
        self.assertIn("camera only", log)
        self.assertIn("[720, 1280, 0, 0]", log)

    def test_an_existing_preset_needs_force(self):
        self.main(["--name", "clip", "--video", "rec.mov"])
        with self.assertRaises(SystemExit) as e:
            self.main(["--name", "clip", "--video", "rec.mov"], size=(1440, 1920))
        self.assertIn("--force", str(e.exception.code))
        self.assertEqual(self.written()["source"]["w"], 720)
        self.main(["--name", "clip", "--video", "rec.mov", "--force"], size=(1440, 1920))
        self.assertEqual(self.written()["source"]["camera_crop"], [1080, 1920, 180, 0])

    def test_landscape_writes_nothing_without_a_choice(self):
        with self.assertRaises(SystemExit) as e:
            self.main(["--name", "clip", "--video", "rec.mov"], size=(1920, 1080))
        self.assertIn("--camera-only", str(e.exception.code))
        self.assertFalse(os.path.exists(self.out))
        self.main(["--name", "clip", "--video", "rec.mov", "--camera-only"], size=(1920, 1080))
        self.assertEqual(self.written()["source"]["camera_crop"], [608, 1080, 656, 0])

    def test_an_unreadable_recording_is_an_exit(self):
        def bad(path): raise ff.FFmpegError("ffprobe could not read the video of x")
        with mock.patch.object(ff, "probe", bad), self.assertRaises(SystemExit) as e:
            layout.main(["--name", "clip", "--video", "rec.mov"])
        self.assertIn("could not read", str(e.exception.code))


@media.skip_without_ffmpeg
class RotatedPhone(unittest.TestCase):
    """A phone stores a portrait video as landscape pixels plus a rotation: the layout reads it upright."""

    def test_a_rotated_landscape_file_is_portrait(self):
        with tempfile.TemporaryDirectory() as d:
            raw = media.recording(os.path.join(d, "raw.mp4"), d=1)  # 320x240 pixels
            rot = os.path.join(d, "phone.mp4")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-display_rotation", "90", "-i", raw, "-c", "copy", rot],
                           check=True)
            with mock.patch.object(video, "VIDEOS", d), contextlib.redirect_stdout(io.StringIO()):
                layout.main(["--name", "phone", "--video", rot])
            with open(os.path.join(d, "phone", "preset.json"), encoding="utf-8") as f:
                P = json.load(f)
        self.assertEqual((P["source"]["w"], P["source"]["h"]), (240, 320))
        self.assertEqual(P["source"]["camera_crop"], [180, 320, 30, 0])


if __name__ == "__main__":
    unittest.main()
