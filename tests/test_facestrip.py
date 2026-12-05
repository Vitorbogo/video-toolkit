"""facestrip: the face strip from the video's layout, shared by face.py and thumb.py.

    python3 -m unittest discover tests
"""
import os, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from vtk import facestrip, preset

P = preset.load("presets/thumbnail.json")
BASE = preset.load("presets/tiktok-vertical.json")
SPLIT = preset.merge(BASE, {"layout": {"camera": {"y": 0, "h": 864}, "slide": {"x": 0, "y": 864, "w": 1080, "h": 1056}},
                            "subtitles": {"margin_v": 1070}})  # full-width split, captions burned on the camera
CAMERA = preset.load("presets/camera-vertical.json")
THUMB = {k: v for k, v in P.items() if k != "face_region"}


class Strip(unittest.TestCase):
    """The face strip comes from the video's layout (layout.camera), above the captions when they sit on it."""

    def test_without_a_video_preset_it_is_the_base_layouts(self):
        self.assertEqual(facestrip.strip(THUMB), facestrip.strip(THUMB, BASE))

    def test_screen_and_camera_is_the_camera_box(self):
        self.assertEqual(facestrip.strip(THUMB, BASE), {"x": 0, "y": 120, "w": 1080, "h": 607, "canvas": [1080, 1920]})

    def test_split_layout_stops_above_the_captions_on_the_camera(self):
        # captions: size 62 -> line 75, outline 5 -> strip (75*2 + 20 + 8) = 178 px tall, baseline at 1920-1070=850
        self.assertEqual(facestrip.strip(THUMB, SPLIT), {"x": 0, "y": 0, "w": 1080, "h": 672, "canvas": [1080, 1920]})

    def test_camera_only_is_the_canvas_above_the_captions(self):
        self.assertEqual(facestrip.strip(THUMB, CAMERA), {"x": 0, "y": 0, "w": 1080, "h": 1602, "canvas": [1080, 1920]})

    def test_odd_margin_v_is_rounded_like_render(self):
        # render.py's even(): round(534.5) * 2 = 1068 (Python rounds half to even), so the captions end at y 852
        odd = preset.merge(SPLIT, {"subtitles": {"margin_v": 1069}})
        self.assertEqual(facestrip.strip(THUMB, odd)["h"], 852 - 178)

    def test_crop_filter_scales_to_the_canvas_first(self):
        self.assertEqual(facestrip.crop_vf({"x": 0, "y": 0, "w": 1080, "h": 672, "canvas": [1080, 1920]}, lanczos=False),
                         "scale=1080:1920,crop=1080:672:0:0")

    def test_an_explicit_face_region_in_the_thumbnail_preset_wins(self):
        R = {"x": 0, "y": 380, "w": 1080, "h": 1000}
        self.assertEqual(facestrip.strip(dict(THUMB, face_region=R), CAMERA), dict(R, canvas=[1080, 1920]))
