"""media.shipped_source: a shipped preset's crops scaled to a test recording (CODING_STANDARDS.md rule 4, #138).

    bin/test tests.test_fixture_crops
"""
import os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media


class ShippedSource(unittest.TestCase):
    """media.shipped_source against values worked out by hand from the shipped presets."""

    def test_youtube_horizontal_at_a_third(self):
        # presets/youtube-horizontal.json: 1920x1080, camera [480, 270, 1392, 762], screen [1920, 1080, 0, 0]
        self.assertEqual(media.shipped_source("youtube-horizontal", 640, 360),
                         {"w": 640, "h": 360, "camera_crop": [160, 90, 464, 254], "slide_crop": [640, 360, 0, 0]})

    def test_a_camera_only_preset_keeps_no_slide_crop(self):
        # presets/camera-vertical.json: 1080x1920, camera [1080, 1920, 0, 0], no screen
        self.assertEqual(media.shipped_source("camera-vertical", 720, 1280),
                         {"w": 720, "h": 1280, "camera_crop": [720, 1280, 0, 0], "slide_crop": None})

    def test_rounding_keeps_the_window_inside_and_in_place(self):
        # youtube-horizontal at a fifth: 384x216; camera 1392/5 = 278.4 -> 278, (1392 + 480)/5 = 374.4 -> 374
        S = media.shipped_source("youtube-horizontal", 384, 216)
        self.assertEqual(S["camera_crop"], [96, 54, 278, 152])  # 762/5 = 152.4, (762 + 270)/5 = 206.4

    def test_apart_ends_the_screen_left_of_the_camera_window(self):
        # the window starts at x 1392/3 = 464; 464 = 29 x 16, so the 16:9 screen is 29 x (16, 9) = 464x261
        self.assertEqual(media.shipped_source("youtube-horizontal", 640, 360, apart=True),
                         {"w": 640, "h": 360, "camera_crop": [160, 90, 464, 254], "slide_crop": [464, 261, 0, 0]})
        with self.assertRaises(ValueError):  # tiktok-vertical's screen already leaves its camera window out
            media.shipped_source("tiktok-vertical", 2518, 1726, apart=True)

    def test_another_shape_is_refused(self):
        with self.assertRaises(ValueError) as e:
            media.shipped_source("youtube-horizontal", 640, 480)
        self.assertIn("16:9", str(e.exception))


if __name__ == "__main__":
    unittest.main()
