"""facestrip: the face strip from the video's layout, shared by face.py and thumb.py.

    bin/test tests.test_facestrip
"""
import contextlib, io, json, os, sys, tempfile, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from vtk import facestrip, preset, video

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

    def test_a_palettes_caption_room_does_not_move_it(self):
        P = preset.load("presets/camera-vertical.json")
        room = dict(P, subtitles=dict(P["subtitles"], descender_room=True))
        self.assertEqual(facestrip.strip({}, room), facestrip.strip({}, P))

    def test_odd_margin_v_is_rounded_like_render(self):
        # render.py's even(): round(534.5) * 2 = 1068 (Python rounds half to even), so the captions end at y 852
        odd = preset.merge(SPLIT, {"subtitles": {"margin_v": 1069}})
        self.assertEqual(facestrip.strip(THUMB, odd)["h"], 852 - 178)

    def test_without_captions_it_is_the_whole_camera_box(self):
        self.assertEqual(facestrip.strip(THUMB, SPLIT, captions=False),
                         {"x": 0, "y": 0, "w": 1080, "h": 864, "canvas": [1080, 1920]})
        self.assertEqual(facestrip.strip(THUMB, CAMERA, captions=False)["h"], 1920)

    def test_the_slide_panel_for_a_screen_cover(self):
        self.assertEqual(facestrip.slide(BASE), {"x": 99, "y": 745, "w": 882, "h": 850, "canvas": [1080, 1920]})
        self.assertIsNone(facestrip.slide(CAMERA))  # camera only: no slide
        low = preset.merge(SPLIT, {"subtitles": {"margin_v": 140}})  # captions burned on the slide: its larger side
        self.assertEqual(facestrip.slide(low), {"x": 0, "y": 864, "w": 1080, "h": 738, "canvas": [1080, 1920]})
        self.assertEqual(facestrip.slide(low, captions=False)["h"], 1056)

    def test_crop_filter_scales_to_the_canvas_first(self):
        self.assertEqual(facestrip.crop_vf({"x": 0, "y": 0, "w": 1080, "h": 672, "canvas": [1080, 1920]}, lanczos=False),
                         "scale=1080:1920,crop=1080:672:0:0")

    def test_an_explicit_face_region_in_the_thumbnail_preset_wins(self):
        R = {"x": 0, "y": 380, "w": 1080, "h": 1000}
        self.assertEqual(facestrip.strip(dict(THUMB, face_region=R), CAMERA), dict(R, canvas=[1080, 1920]))


class Source(unittest.TestCase):
    """face.py and thumb.py read the folder's clean.mp4 (render.py's picture without captions) when it has one: the
    strip is then the whole camera box. Else final.mp4, with the strip above the captions."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.v = video.Video(self.tmp.name)
        self.layout = os.path.join(self.tmp.name, "preset.json")
        with open(self.layout, "w", encoding="utf-8") as f: json.dump(SPLIT, f)

    def test_final_video_without_a_clean_render(self):
        self.assertEqual(facestrip.source(self.v), self.v.path("final.mp4"))

    def test_clean_render_when_the_folder_has_it(self):
        open(self.v.path("clean.mp4"), "w").close()
        self.assertEqual(facestrip.source(self.v), self.v.path("clean.mp4"))

    def test_the_strip_follows_the_source(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            on_final = facestrip.for_cli(THUMB, self.layout, self.v, self.v.path("final.mp4"))
            on_clean = facestrip.for_cli(THUMB, self.layout, self.v, self.v.path("clean.mp4"))
        self.assertEqual(on_final["h"], 672)  # above the captions
        self.assertEqual(on_clean["h"], 864)  # the whole camera box
        self.assertIn("clean.mp4", out.getvalue())


class VideoRegion(unittest.TestCase):
    """A per-video face strip: "face_region" in videos/<name>/thumb.json. It wins over the thumbnail preset's and over
    the layout (--layout, preset.json); a region outside the canvas is refused."""
    R = {"x": 0, "y": 380, "w": 1080, "h": 1000}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.v = video.Video(self.tmp.name)
        self.thumb = self.v.path("thumb.json")

    def write(self, spec):
        with open(self.thumb, "w", encoding="utf-8") as f: json.dump(spec, f)

    def test_the_videos_region_wins_over_the_presets_and_the_layout(self):
        mine = dict(self.R, y=100)
        self.assertEqual(facestrip.strip(dict(THUMB, face_region=self.R), CAMERA, region=mine), dict(mine, canvas=[1080, 1920]))
        self.assertEqual(facestrip.strip(THUMB, SPLIT, captions=False, region=self.R), dict(self.R, canvas=[1080, 1920]))

    def test_used_as_is_on_clean_and_on_final_off_the_captions(self):
        self.assertEqual(facestrip.strip(THUMB, SPLIT, captions=False, region=self.R)["h"], 1000)
        above = dict(self.R, y=0, h=672)  # SPLIT's captions start at y 672
        self.assertEqual(facestrip.strip(THUMB, SPLIT, region=above)["h"], 672)

    def test_a_region_on_the_burned_captions_is_refused(self):
        # final.mp4 without clean.mp4: the captions are in the picture, a region across them puts one on the chin
        for P, R, where in ((THUMB, self.R, "thumb.json"), (dict(THUMB, face_region=self.R), None, "thumbnail preset")):
            with self.subTest(where=where), self.assertRaises(SystemExit) as e:
                facestrip.strip(P, SPLIT, region=R)
            m = str(e.exception.code)
            self.assertIn(where, m); self.assertIn("captions", m); self.assertIn("clean.mp4", m)

    def test_a_region_outside_the_canvas_is_refused(self):
        for bad in (dict(self.R, y=1000), dict(self.R, x=-1), dict(self.R, w=1081), dict(self.R, h=0),
                    dict(self.R, y=380.5), {"x": 0, "y": 0, "w": 1080}, [0, 0, 1080, 1920], dict(self.R, z=1)):
            with self.subTest(bad=bad), self.assertRaises(SystemExit) as e:
                facestrip.strip(THUMB, SPLIT, region=bad)
            self.assertIn("face_region", str(e.exception.code)); self.assertIn("1080x1920", str(e.exception.code))
        with self.assertRaises(SystemExit) as e:  # the thumbnail preset's too
            facestrip.strip(dict(THUMB, face_region=dict(self.R, h=1600)), SPLIT)
        self.assertIn("thumbnail preset", str(e.exception.code))

    def test_for_cli_reads_thumb_json_and_prints_its_source(self):
        self.write({"title": "t", "time_s": 1, "face_region": self.R})
        with contextlib.redirect_stdout(io.StringIO()) as out:
            R = facestrip.for_cli(dict(THUMB, face_region=dict(self.R, y=0)), "presets/camera-vertical.json", self.v,
                                  self.v.path("clean.mp4"), self.thumb)
        self.assertEqual({k: R[k] for k in ("x", "y", "w", "h", "canvas")}, dict(self.R, canvas=[1080, 1920]))
        self.assertEqual(R["source"], "face_region of %s" % os.path.relpath(self.thumb))  # face.py's warning names it
        self.assertIn(R["source"], out.getvalue())
        self.assertNotIn("whole", out.getvalue())

    def test_for_cli_refusal_names_the_file(self):
        self.write({"face_region": dict(self.R, x=100)})
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as e:
            facestrip.for_cli(THUMB, None, self.v, self.v.path("final.mp4"), self.thumb)
        self.assertIn("thumb.json", str(e.exception.code))

    def test_for_cli_without_thumb_json_or_its_key_takes_the_layout(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(facestrip.for_cli(THUMB, None, self.v, self.v.path("final.mp4"), self.thumb)["h"], 607)
            self.write({"title": "t"})
            self.assertEqual(facestrip.for_cli(THUMB, None, self.v, self.v.path("final.mp4"), self.thumb)["h"], 607)
        self.assertIn("layout.camera", out.getvalue())


class PictureInPicture(unittest.TestCase):
    """A camera box narrower than the canvas (youtube-horizontal's picture-in-picture): the strip is that box."""
    YT = preset.load("presets/youtube-horizontal.json")

    def test_the_strip_is_the_camera_box(self):
        self.assertEqual(facestrip.strip(THUMB, self.YT, captions=False),
                         {"x": 1392, "y": 762, "w": 480, "h": 270, "canvas": [1920, 1080]})

    def test_burned_captions_level_with_it_keep_the_box_above_them(self):
        R = facestrip.strip(THUMB, self.YT)
        c0, _ = facestrip.caption_band(self.YT["subtitles"], 1080)
        self.assertEqual((R["x"], R["y"], R["w"], R["y"] + R["h"]), (1392, 762, 480, c0))

    def test_a_box_outside_the_canvas_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "preset.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump({"base": "presets/youtube-horizontal.json", "layout": {"camera": {"x": 1600}}}, f)
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as e:
                facestrip.for_cli(THUMB, p)
            self.assertIn("layout.camera", str(e.exception.code))


class Views(unittest.TestCase):
    """A horizontal screen + camera video with shots (render/views.json): the camera's strip per view, the whole
    canvas on "camera", none on "screen"."""
    YT = preset.load("presets/youtube-horizontal.json")
    TL = [{"from": 0, "to": 1.5, "view": "pip"}, {"from": 1.5, "to": 3.0, "view": "camera"},
          {"from": 3.0, "to": 4.0, "view": "screen"}]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.v = video.Video(self.tmp.name)
        with open(self.v.path("preset.json"), "w", encoding="utf-8") as f:
            json.dump({"base": os.path.abspath("presets/youtube-horizontal.json")}, f)

    def write_views(self):
        os.makedirs(self.v.path("render"))
        with open(self.v.path("render", "views.json"), "w", encoding="utf-8") as f: json.dump(self.TL, f)

    def test_each_view_has_its_strip(self):
        R = facestrip.strip(THUMB, self.YT, captions=False)
        boxes = facestrip.by_view(R, self.YT, captions=False)
        self.assertIs(boxes["pip"], R)
        self.assertEqual(boxes["camera"], {"x": 0, "y": 0, "w": 1920, "h": 1080, "canvas": [1920, 1080]})
        self.assertIsNone(boxes["screen"])
        c0, _ = facestrip.caption_band(self.YT["subtitles"], 1080)  # final.mp4: above the burned captions
        self.assertEqual(facestrip.by_view(R, self.YT)["camera"]["h"], c0)

    def test_only_the_folders_final_video_with_a_view_timeline_has_views(self):
        clean = self.v.path("clean.mp4")
        self.assertIsNone(facestrip.views(self.v, clean))  # no render/views.json: a preset without views
        self.write_views()
        self.assertEqual(facestrip.views(self.v, clean), [(0, 1.5, "pip"), (1.5, 3.0, "camera"), (3.0, 4.0, "screen")])
        self.assertEqual(facestrip.views(self.v, self.v.path("final.mp4"))[1], (1.5, 3.0, "camera"))
        self.assertIsNone(facestrip.views(self.v, os.path.join(self.tmp.name, "other.mp4")))
        self.assertIsNone(facestrip.views(None, clean))

    def test_stretches_give_each_stretch_its_strip(self):
        self.write_views()
        clean = self.v.path("clean.mp4")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            R = facestrip.for_cli(THUMB, None, self.v, clean)
            st = facestrip.stretches(R, None, self.v, clean)
        self.assertEqual([(a, b, view) for a, b, view, _ in st], [(0, 1.5, "pip"), (1.5, 3.0, "camera"), (3.0, 4.0, "screen")])
        self.assertIs(st[0][3], R)
        self.assertEqual({k: st[1][3][k] for k in "xywh"}, {"x": 0, "y": 0, "w": 1920, "h": 1080})
        self.assertIsNone(st[2][3])
        self.assertIn("views: 3 stretches", out.getvalue())
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertIsNone(facestrip.stretches(R, None, self.v, os.path.join(self.tmp.name, "other.mp4")))
