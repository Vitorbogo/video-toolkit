"""layout.py: the format proposed from the recording's orientation and duration, the starting preset of that format
(portrait -> camera only, landscape -> a choice), the largest centered crop of the camera box's shape, and the CLI
that proposes, then writes videos/<name>/preset.json once the format is given. And reframe(): the vertical preset of a
Short derived from a 16:9 video.

    bin/test tests.test_layout
"""
import contextlib, io, json, os, subprocess, sys, tempfile, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media
from vtk import ff, layout, preset, render, video

CAMERA_ONLY = layout.BASES["vertical", "camera"]
CAMERA = preset.load(os.path.join(ROOT, CAMERA_ONLY))
BOX = preset.camera_box(CAMERA)[2:]  # the camera's box on the canvas: 1080x1920
WIDE = (1920, 1080)  # camera-horizontal's box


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
            self.assertEqual(render.check_source(S, (w, h), [], [BOX], slide=False), [], (w, h))
            self.assertTrue(cw % 2 == ch % 2 == x % 2 == y % 2 == 0, crop)
            self.assertLessEqual(abs((x + cw / 2) - w / 2), 1.5)  # centered
            self.assertLessEqual(abs((y + ch / 2) - h / 2), 1.5)


class Propose(unittest.TestCase):
    """The format proposed from the orientation and duration (a Short is at most 3 min: presets/publish.json)."""

    def test_portrait_is_vertical_whatever_its_length(self):
        for d in (30, 900):
            self.assertEqual(layout.propose(720, 1280, d)[0], "vertical")

    def test_landscape_past_a_short_is_horizontal(self):
        fmt, why = layout.propose(1920, 1080, 12 * 60)
        self.assertEqual(fmt, "horizontal")
        self.assertIn("12:00", why); self.assertIn("3:00", why)

    def test_a_short_landscape_recording_is_the_authors_choice(self):
        for w, h, d in ((1920, 1080, 90), (1080, 1080, 180)):  # square too; exactly 3:00 still fits a Short
            fmt, why = layout.propose(w, h, d)
            self.assertIsNone(fmt)
            self.assertIn("choice", why)

    def test_the_limit_comes_from_publish_json(self):
        self.assertEqual(layout.short_max(), 180)
        with mock.patch.object(layout, "short_max", lambda: 60.0):
            self.assertEqual(layout.propose(1920, 1080, 90)[0], "horizontal")


class Start(unittest.TestCase):
    def test_portrait_is_camera_only(self):
        for w, h in [(720, 1280), (1440, 1920)]:
            P = layout.start(w, h, "vertical")
            self.assertEqual(P, {"base": CAMERA_ONLY,
                                 "source": {"w": w, "h": h, "camera_crop": layout.center_crop(w, h, BOX)}})

    def test_landscape_needs_a_choice(self):
        for fmt, base in (("vertical", "tiktok-vertical"), ("horizontal", "youtube-horizontal")):
            for w, h in [(1920, 1080), (1080, 1080)]:  # square too: it can hold a screen
                with self.assertRaises(layout.NeedsChoice) as e:
                    layout.start(w, h, fmt, fps=30)
                self.assertIn("--camera-only", str(e.exception))
                self.assertIn(base, str(e.exception))

    def test_landscape_camera_only_is_the_full_height_crop(self):
        self.assertEqual(layout.start(1920, 1080, "vertical", camera_only=True)["source"]["camera_crop"],
                         [608, 1080, 656, 0])

    def test_horizontal_camera_only_is_16_9_at_the_recordings_rate(self):
        self.assertEqual(layout.start(1920, 1080, "horizontal", camera_only=True, fps=59.94),
                         {"base": "presets/camera-horizontal.json", "canvas": {"fps": 60},
                          "source": {"w": 1920, "h": 1080, "camera_crop": [1920, 1080, 0, 0]}})
        self.assertEqual(layout.start(2560, 1440, "horizontal", camera_only=True, fps=30)["source"]["camera_crop"],
                         [2560, 1440, 0, 0])
        self.assertEqual(layout.start(720, 1280, "horizontal", fps=30)["source"]["camera_crop"],
                         layout.center_crop(720, 1280, WIDE))  # a portrait recording: the full-width 16:9 crop

    def test_the_vertical_presets_keep_their_own_rate(self):
        self.assertNotIn("canvas", layout.start(720, 1280, "vertical", fps=60))

    def test_the_horizontal_screen_choice_names_the_fps_to_write(self):
        with self.assertRaises(layout.NeedsChoice) as e:
            layout.start(1920, 1080, "horizontal", fps=60)
        self.assertIn('"canvas": {"fps": 60}', str(e.exception))

    def test_the_written_preset_loads_camera_only(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "preset.json")
            media.dump(layout.start(720, 1280, "vertical"), p)
            P = preset.load(p)
        self.assertFalse(preset.has_slide(P))
        self.assertEqual((P["source"]["w"], P["source"]["h"], P["source"]["camera_crop"]), (720, 1280, [720, 1280, 0, 0]))
        self.assertEqual(preset.camera_box(P), (0, 0, 1080, 1920))
        self.assertEqual(P["canvas"], preset.load(os.path.join(ROOT, "presets/tiktok-vertical.json"))["canvas"])


def hd(cam, screen, w=1920, h=1080):
    """The youtube-horizontal preset over a w x h recording with these crops (screen None: the camera-only one)."""
    P = preset.load(os.path.join(ROOT, layout.BASES["horizontal", "screen" if screen else "camera"]))
    return preset.merge(P, {"source": {"w": w, "h": h, "camera_crop": cam, "slide_crop": screen}})


class Reframe(unittest.TestCase):
    """The Short's preset from the 16:9 parent's. The crops are written out on purpose (tests/test_fixture_crops.py):
    where the camera window sits in the recording is what is tested. The panel is 882x850 (tiktok-vertical), so a crop
    as tall as a 1080p screen is 1080 * 882 / 850 = 1120.7 -> 1120 wide."""
    FULL = [1920, 1080, 0, 0]
    CORNER = [480, 270, 1392, 762]   # presets/youtube-horizontal.json's window
    MIDDLE = [1344, 756, 440, 290]   # a big window in the middle of the screen
    PARENTS = {
        "shipped": hd(CORNER, FULL),
        "window in the middle": hd(MIDDLE, FULL),
        "window flush with the corner": hd([480, 270, 1440, 810], FULL),
        "window flush with the left edge": hd([640, 360, 0, 400], FULL),
        "screen already clear of the window": hd(CORNER, [1392, 783, 0, 0]),
        "odd pixels": hd([481, 271, 1391, 761], [1365, 767, 551, 311]),
        "camera only, 4K": hd([3840, 2160, 0, 0], None, 3840, 2160),
        "camera only, a crop off center": hd([1280, 720, 601, 301], None),
    }

    def crops(self, P, **kw):
        out, notes = layout.reframe(P, **kw)
        return out["base"], out["source"]["camera_crop"], out["source"].get("slide_crop"), "\n".join(notes)

    def test_the_shipped_geometry_stacks_the_camera_over_the_screen_left_of_the_window(self):
        base, cam, screen, notes = self.crops(self.PARENTS["shipped"])
        self.assertEqual((base, cam), ("presets/tiktok-vertical.json", self.CORNER))
        self.assertEqual(screen, [1120, 1080, 136, 0])  # centered in the 1392 px left of the window: (1392 - 1120) / 2
        self.assertIn("2.25x", notes)  # 1080 / 480
        self.assertIn("0.79x", notes)  # 882 / 1120
        self.assertNotIn("WARNING", notes)

    def test_a_window_in_the_middle_leaves_no_readable_clear_crop_and_the_notes_say_so(self):
        # the widest clear side is the 440 px on its left: 440 / 1120 is under half. The full-height crop then goes to
        # the left edge, where it shows 1120 - 440 = 680 px of the window (at the right edge: 1784 - 800 = 984)
        _, cam, screen, notes = self.crops(self.PARENTS["window in the middle"])
        self.assertEqual((cam, screen), (self.MIDDLE, [1120, 1080, 0, 0]))
        self.assertIn("WARNING: the recording's camera window shows", notes)
        self.assertIn("camera only", notes)

    def test_a_clear_crop_of_half_the_side_is_the_least_used(self):
        # window from x to the right edge, full height: the clear side is x wide, and half of 1120 is 560
        for x, screen in ((560, [560, 540, 0, 270]), (558, [1120, 1080, 0, 0])):
            self.assertEqual(self.crops(hd([1920 - x, 1080, x, 0], self.FULL))[2], screen)

    def test_the_clear_crop_is_taken_on_whichever_side_of_the_window_is_larger(self):
        # left edge, 640 wide: 1280 px free on the right, crop at 640 + (1280 - 1120) / 2
        self.assertEqual(self.crops(self.PARENTS["window flush with the left edge"])[2], [1120, 1080, 720, 0])
        # a full-width strip at the bottom, 300 px high: above it 780 px, 780 * 882 / 850 = 809.4 -> 810 wide
        self.assertEqual(self.crops(hd([1920, 300, 0, 780], self.FULL))[2], [810, 780, 554, 0])
        # the same strip at the top: under it
        self.assertEqual(self.crops(hd([1920, 300, 0, 0], self.FULL))[2], [810, 780, 554, 300])

    def test_a_screen_crop_that_leaves_the_window_out_is_kept_whole(self):
        # 1392x783 at 0,0: even height 782, 782 * 882 / 850 = 811.4 -> 812 wide, (1392 - 812) / 2 = 290
        _, _, screen, notes = self.crops(self.PARENTS["screen already clear of the window"])
        self.assertEqual(screen, [812, 782, 290, 0])
        self.assertNotIn("WARNING", notes)

    def test_a_camera_only_parent_gives_the_largest_9_16_crop_of_its_camera(self):
        base, cam, screen, notes = self.crops(self.PARENTS["camera only, 4K"])
        self.assertEqual((base, screen), (CAMERA_ONLY, None))
        self.assertEqual(cam, [1216, 2160, 1312, 0])  # 2160 * 9 / 16 = 1215 -> 1216, centered
        self.assertIn("0.89x", notes)                 # 1080 / 1216
        # 1280x720 at 601,301: even pixels inside it are 602-1880 x 302-1020, 718 * 9 / 16 = 403.9 -> 404 wide
        self.assertEqual(self.crops(self.PARENTS["camera only, a crop off center"])[1], [404, 718, 602 + 436, 302])

    def test_camera_only_from_a_screen_and_camera_parent_crops_the_window(self):
        base, cam, screen, notes = self.crops(self.PARENTS["shipped"], camera_only=True)
        self.assertEqual((base, cam, screen), (CAMERA_ONLY, [152, 270, 1392 + 164, 762], None))  # 270 * 9 / 16 = 151.9
        self.assertIn("7.11x", notes)  # 1080 / 152
        self.assertIn("upscaled", notes)

    def test_every_preset_loads_as_a_short_and_passes_renders_source_check(self):
        for name, parent in self.PARENTS.items():
            for only in (False, True):
                with self.subTest(name, camera_only=only), tempfile.TemporaryDirectory() as d:
                    before = json.dumps(parent)
                    written, _ = layout.reframe(parent, camera_only=only)
                    self.assertEqual(json.dumps(parent), before)
                    media.dump(written, os.path.join(d, "preset.json"))
                    P = preset.load(os.path.join(d, "preset.json"))
                    S, size = P["source"], (parent["source"]["w"], parent["source"]["h"])
                    self.assertEqual((preset.kind(P), preset.has_slide(P)),
                                     ("short", preset.has_slide(parent) and not only))
                    self.assertEqual(render.check_source(S, size, [], **render.camera_shape(P)), [])
                    if preset.has_slide(P):
                        w, h, x, y = S["slide_crop"]
                        self.assertEqual([v % 2 for v in (w, h, x, y)], [0] * 4)
                        self.assertLessEqual(abs(w - h * 882 / 850), 2)  # the panel's shape: no stretch
                        pw, ph, px, py = parent["source"]["slide_crop"]
                        self.assertTrue(px <= x and py <= y and x + w <= px + pw and y + h <= py + ph)


class FacePlaced(unittest.TestCase):
    """A camera-only crop on the measured face. The parent's camera is 1344x756 at 440,290 of 1920x1080: the crop is
    426 wide (756 * 9 / 16 = 425.25), its x goes from 440 to 440 + 1344 - 426 = 1358, 898 when centered. A face is whole
    when it stays 1% of 426, 4.26 px, inside. Spans of two frames in a row are 2 s apart, from 0."""
    PARENT = hd([1344, 756, 440, 290], None)
    HOME, FAR = (600, 802), (1200, 1402)  # centered crops: 701 - 213 = 488 and 1301 - 213 = 1088

    def placed(self, *spans, parent=PARENT, **kw):
        """(the crop, its note) for the faces of these (left, right)."""
        faces = layout.Faces(len(spans), tuple((2.0 * n, *s) for n, s in enumerate(spans)))
        P, notes = layout.reframe(parent, faces=faces, **kw)
        return P["source"]["camera_crop"], notes[0]

    def test_the_crop_is_centered_on_the_face(self):
        crop, note = self.placed(*[self.HOME] * 20)
        self.assertEqual(crop, [426, 756, 488, 290])
        self.assertIn("426x756 at 488,290", note)
        self.assertIn("found in 20 of 20 frames and whole in all of them", note)

    def test_one_outlier_does_not_drag_it(self):
        # a crop at 580-594 would hold all twenty, with the face at its left edge in nineteen
        crop, note = self.placed(*[self.HOME] * 19, (800, 1000))
        self.assertEqual(crop[2], 488)
        self.assertIn("cuts it in 1 of them (recording s 38.0)", note)
        self.assertNotIn("WARNING", note)

    def test_an_author_who_leans_stays_inside(self):
        # both places fit from 982 + 4.26 - 426 = 560.3 to 600 - 4.26 = 595.7: 562 is the nearest to 488
        crop, note = self.placed(*[self.HOME] * 12, *[(780, 982)] * 8)
        self.assertEqual(crop[2], 562)
        self.assertIn("whole in all", note)

    def test_two_places_too_far_apart_center_it_on_one_and_warn(self):
        crop, note = self.placed(*[self.HOME] * 10, *[self.FAR] * 10)
        self.assertEqual(crop[2], 488)
        self.assertIn("WARNING", note)
        self.assertIn("cuts it in 10 of them (recording s 20.0, 22.0, 24.0, 26.0, 28.0, ...)", note)
        self.assertEqual(self.placed(*[self.HOME] * 9, *[self.FAR] * 11)[0][2], 1088)

    def test_the_warning_starts_past_a_fifth_of_the_faces(self):
        for far, warns in ((4, False), (5, True)):
            _, note = self.placed(*[self.HOME] * (20 - far), *[self.FAR] * far)
            self.assertIn(f"in {far} of them", note)
            self.assertEqual("WARNING" in note, warns)

    def test_a_face_at_the_edge_of_the_crop_is_cut(self):
        self.assertIn("whole in all", self.placed((600, 1014))[1])       # 414 wide: at 594, 6 px free on each side
        self.assertIn("cuts it in 1 of", self.placed((600, 1018))[1])    # 418: 4 px free, under 4.26
        crop, note = self.placed((700, 1202))                            # wider than the crop: centered all the same
        self.assertEqual(crop[2], 951 - 213)
        self.assertIn("cuts it in 1 of", note)

    def test_it_stays_in_the_parents_camera_on_even_pixels(self):
        self.assertEqual(self.placed((450, 650))[0][2], 440)
        self.assertEqual(self.placed((1600, 1770))[0][2], 1358)
        # 1280x720 at 601,301 (Reframe): a 404 wide crop, x from 602 to 1880 - 404
        odd = hd([1280, 720, 601, 301], None)
        self.assertEqual(self.placed((610, 700), parent=odd)[0], [404, 718, 602, 302])
        self.assertEqual(self.placed((1780, 1870), parent=odd)[0], [404, 718, 1476, 302])

    def test_not_measured_is_the_centered_crop_and_the_reason(self):
        for faces, says in ((None, "; centered: look at frames"),
                            (layout.Faces(why="no model"), "; centered, the face was not measured (no model): look at")):
            P, notes = layout.reframe(self.PARENT, faces=faces)
            self.assertEqual(P["source"]["camera_crop"], [426, 756, 898, 290])
            self.assertIn(says, notes[0])

    def test_a_taller_crop_outside_the_parents_is_only_mentioned(self):
        P, notes = layout.reframe(self.PARENT)
        self.assertEqual(P["source"]["camera_crop"][:2], [426, 756])
        self.assertIn("608x1080 at 656,0, 1.78x", notes[1])  # 1080 * 9 / 16 = 607.5; 1080 / 608; centered
        faces = layout.Faces(1, ((5.0, 1500, 1600),))        # on the face when there is one: 1550 - 304
        self.assertIn("608x1080 at 1246,0", layout.reframe(self.PARENT, faces=faces)[1][1])
        window = hd([480, 270, 1392, 762], [1920, 1080, 0, 0])  # around the window is the screen, not more camera
        for parent, kw in ((hd([1920, 1080, 0, 0], None), {}), (window, {"camera_only": True})):
            self.assertEqual(len(layout.reframe(parent, **kw)[1]), 1)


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

    def main(self, argv, size=(720, 1280), duration=10.0, fps=30.0):
        buf = io.StringIO()
        with mock.patch.object(ff, "probe", lambda path: ff.Probe(*size, duration, fps)), \
                contextlib.redirect_stdout(buf):
            layout.main(argv)
        return buf.getvalue()

    def written(self):
        with open(self.out, encoding="utf-8") as f:
            return json.load(f)

    def test_without_a_format_it_proposes_and_writes_nothing(self):
        for size, duration, proposed in (((720, 1280), 10.0, "--format vertical"),
                                         ((1920, 1080), 600.0, "--format horizontal"),
                                         ((1920, 1080), 60.0, "--format vertical|horizontal")):
            log = self.main(["--name", "clip", "--video", "rec.mov"], size=size, duration=duration)
            self.assertIn(proposed, log)
            self.assertFalse(os.path.exists(self.out))

    def test_portrait_writes_the_folders_preset(self):
        log = self.main(["--name", "clip", "--video", "rec.mov", "--format", "vertical"])
        self.assertEqual(self.written(), layout.start(720, 1280, "vertical"))
        self.assertIn("camera only", log)
        self.assertIn("[720, 1280, 0, 0]", log)

    def test_the_flag_forces_the_format_against_the_proposal(self):
        log = self.main(["--name", "clip", "--video", "rec.mov", "--format", "horizontal"], fps=60.0)
        self.assertIn("chosen over the proposed vertical", log)
        self.assertEqual(self.written()["base"], "presets/camera-horizontal.json")
        self.assertEqual(self.written()["canvas"], {"fps": 60})

    def test_camera_only_needs_a_format(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            self.main(["--name", "clip", "--video", "rec.mov", "--camera-only"])

    def test_an_existing_preset_needs_force(self):
        self.main(["--name", "clip", "--video", "rec.mov", "--format", "vertical"])
        with self.assertRaises(SystemExit) as e:
            self.main(["--name", "clip", "--video", "rec.mov", "--format", "vertical"], size=(1440, 1920))
        self.assertIn("--force", str(e.exception.code))
        self.assertEqual(self.written()["source"]["w"], 720)
        self.main(["--name", "clip", "--video", "rec.mov", "--format", "vertical", "--force"], size=(1440, 1920))
        self.assertEqual(self.written()["source"]["camera_crop"], [1080, 1920, 180, 0])

    def test_landscape_writes_nothing_without_a_choice(self):
        for fmt in layout.FORMATS:
            with self.assertRaises(SystemExit) as e:
                self.main(["--name", "clip", "--video", "rec.mov", "--format", fmt], size=(1920, 1080))
            self.assertIn("--camera-only", str(e.exception.code))
            self.assertFalse(os.path.exists(self.out))
        self.main(["--name", "clip", "--video", "rec.mov", "--format", "vertical", "--camera-only"], size=(1920, 1080))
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
                layout.main(["--name", "phone", "--video", rot, "--format", "vertical"])
            with open(os.path.join(d, "phone", "preset.json"), encoding="utf-8") as f:
                P = json.load(f)
        self.assertEqual((P["source"]["w"], P["source"]["h"]), (240, 320))
        self.assertEqual(P["source"]["camera_crop"], [180, 320, 30, 0])


if __name__ == "__main__":
    unittest.main()
