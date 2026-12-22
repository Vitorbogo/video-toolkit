"""Presets (src/vtk/preset.py): an override merged onto its base, the camera box checked against the canvas,
short or long kind, the repo's presets loading, and edit.json "resolution" as the final render's scale.

    bin/test tests.test_preset
"""
import json, os, sys, tempfile, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from vtk import preset


class Load(unittest.TestCase):
    def write(self, d, name, data):
        p = os.path.join(d, name)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(data, f)
        return p

    def test_override_merges_onto_base(self):
        with tempfile.TemporaryDirectory() as d:
            self.write(d, "base.json", {"source": {"camera_crop": [1, 2, 3, 4], "slide_crop": [5, 6, 7, 8]},
                                        "audio": {"loudnorm": {"I": -14, "TP": -1.5}}})
            v = self.write(d, "v.json", {"base": os.path.join(d, "base.json"),
                                         "source": {"camera_crop": [9, 9, 9, 9]}})
            P = preset.load(v)
            self.assertEqual(P["source"]["camera_crop"], [9, 9, 9, 9])
            self.assertEqual(P["source"]["slide_crop"], [5, 6, 7, 8])
            self.assertEqual(P["audio"]["loudnorm"]["I"], -14)
            self.assertNotIn("base", P)

    def test_full_copy_still_loads(self):
        P = preset.load("presets/tiktok-vertical.json")
        self.assertIn("subtitles", P)

    def test_a_camera_box_outside_the_canvas_is_refused(self):
        # render.py scales the camera into layout.camera and overlays it there: a box past the canvas edge would be
        # cut, and the face strip (facestrip.py) would read pixels that are not on the canvas
        for cam in ({"x": 540, "w": 600}, {"x": -2}, {"w": 0}, {"y": 1800, "h": 200}, {"h": -1}, {"x": "0"}):
            with self.subTest(cam=cam), tempfile.TemporaryDirectory() as d:
                v = self.write(d, "v.json", {"base": "presets/tiktok-vertical.json", "layout": {"camera": cam}})
                with self.assertRaises(SystemExit) as e:
                    preset.load(v)
                self.assertIn("layout.camera", str(e.exception.code)); self.assertIn(v, str(e.exception.code))

    def test_a_camera_box_without_y_or_h_is_refused(self):
        for cam in ({"y": 120}, {"h": 607}):  # a preset copied whole, no base to fill in the missing key
            with self.subTest(cam=cam), tempfile.TemporaryDirectory() as d:
                v = self.write(d, "v.json", {"canvas": {"w": 1080, "h": 1920}, "layout": {"camera": cam}})
                with self.assertRaises(SystemExit) as e:
                    preset.load(v)
                self.assertIn("layout.camera", str(e.exception.code)); self.assertIn(v, str(e.exception.code))

    def test_the_camera_box_defaults_to_the_canvas_width(self):
        P = preset.load("presets/tiktok-vertical.json")
        self.assertEqual(preset.camera_box(P), (0, 120, 1080, 607))
        with tempfile.TemporaryDirectory() as d:  # a picture-in-picture inside the canvas loads
            v = self.write(d, "v.json", {"base": "presets/tiktok-vertical.json",
                                         "layout": {"camera": {"x": 540, "w": 540}}})
            self.assertEqual(preset.camera_box(preset.load(v)), (540, 120, 540, 607))

    def test_kind_is_short_or_long(self):
        self.assertEqual(preset.kind(preset.load("presets/tiktok-vertical.json")), "short")
        self.assertEqual(preset.kind({}), "short")  # an old preset copied whole: the toolkit only made shorts
        with tempfile.TemporaryDirectory() as d:
            v = self.write(d, "v.json", {"base": "presets/tiktok-vertical.json", "kind": "medium"})
            with self.assertRaises(SystemExit) as e:
                preset.load(v)
            self.assertIn("kind", str(e.exception.code))

    def test_the_repo_layouts_load(self):
        for name, kind, size in (("tiktok-vertical", "short", (1080, 1920)), ("camera-vertical", "short", (1080, 1920)),
                                 ("youtube-horizontal", "long", (1920, 1080)),
                                 ("camera-horizontal", "long", (1920, 1080))):
            P = preset.load("presets/%s.json" % name)
            self.assertEqual((preset.kind(P), (P["canvas"]["w"], P["canvas"]["h"])), (kind, size), name)

    def test_the_horizontal_presets(self):
        yt, cam = preset.load("presets/youtube-horizontal.json"), preset.load("presets/camera-horizontal.json")
        x, y, w, h = preset.camera_box(yt)  # a picture-in-picture in the bottom-right corner, 16:9
        self.assertTrue(preset.has_slide(yt))
        self.assertEqual(yt["layout"]["slide"], {"x": 0, "y": 0, "w": 1920, "h": 1080})  # the screen fills the canvas
        self.assertTrue(x > 960 and y > 540 and x + w < 1920 and y + h < 1080, (x, y, w, h))
        self.assertEqual(w * 9, h * 16)
        self.assertFalse(preset.has_slide(cam))
        self.assertEqual(preset.camera_box(cam), (0, 0, 1920, 1080))

    def test_circular_base_fails(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = os.path.join(d, "a.json"), os.path.join(d, "b.json")
            self.write(d, "a.json", {"base": b})
            self.write(d, "b.json", {"base": a})
            with self.assertRaises(SystemExit):
                preset.load(a)


class OutputScale(unittest.TestCase):
    """edit.json "resolution" -> the final render's scale over the preset's canvas."""
    YT = preset.load("presets/youtube-horizontal.json")

    def test_none_is_the_presets_canvas(self):
        self.assertEqual(preset.output_scale(self.YT, None, (1920, 1080)), 1.0)
        self.assertEqual(preset.output_scale(self.YT, None, None), 1.0)  # no recording needed

    def test_4k_doubles_a_1080p_canvas_from_a_4k_recording(self):
        for size in ((3840, 2160), (4096, 2160)):
            self.assertEqual(preset.output_scale(self.YT, "4k", size), 2.0, size)
        self.assertEqual(preset.output_scale(preset.load("presets/camera-horizontal.json"), "4k", (3840, 2160)), 2.0)

    def test_4k_from_a_smaller_recording_is_refused_with_its_size(self):
        for size in ((1920, 1080), (2560, 1440), (3840, 2000)):
            with self.assertRaises(ValueError, msg=size) as e:
                preset.output_scale(self.YT, "4k", size)
            self.assertIn("%dx%d" % size, str(e.exception))
            self.assertIn("3840x2160", str(e.exception))

    def test_4k_on_a_canvas_that_does_not_scale_to_it_is_refused(self):
        with self.assertRaises(ValueError) as e:
            preset.output_scale(preset.load("presets/tiktok-vertical.json"), "4k", (3840, 2160))
        self.assertIn("1080x1920", str(e.exception))

    def test_an_unknown_value_is_refused(self):
        for bad in ("8k", "4K", "1080p", 2, True):
            with self.assertRaises(ValueError, msg=bad) as e:
                preset.output_scale(self.YT, bad, (3840, 2160))
            self.assertIn('"resolution"', str(e.exception))


if __name__ == "__main__":
    unittest.main()
