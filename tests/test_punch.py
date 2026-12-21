"""punch.py: the camera's scale alternates at each join of a camera-full stretch, except where the join already hides
the jump; and a real render whose frames show it (render.py), with level 1 and "punch": false leaving it out.

    python3 -m unittest discover tests
"""
import contextlib, io, json, os, shutil, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media
from vtk import cuts, ff, preset, punch, render, sfx, timeline

CAM = preset.load(os.path.join(ROOT, "presets/camera-vertical.json"))
VERTICAL = preset.load(os.path.join(ROOT, "presets/tiktok-vertical.json"))
YT = preset.load(os.path.join(ROOT, "presets/youtube-horizontal.json"))
# five pieces of 1 s, 0.5 s cut between them (recording 0-1, 1.5-2.5, 3-4, 4.5-5.5, 6-7): four joins, final 1, 2, 3, 4 s
PLAN = [{"s": 1.5 * i, "e": 1.5 * i + 1, "ev": []} for i in range(5)]
S = punch.SCALE


def scales(plan=PLAN, P=CAM, **kw):
    """punch.scales' (scales, lines), without the punched joins."""
    return punch.scales(timeline.Timeline(plan, 30), P, **kw)[:2]


def with_(n, **keys):
    """PLAN with keys set on piece n."""
    return [dict(c, **keys) if i == n else c for i, c in enumerate(PLAN)]


class Alternates(unittest.TestCase):
    def test_each_join_of_a_camera_only_video_flips_the_scale(self):
        z, lines, punched = punch.scales(timeline.Timeline(PLAN, 30), CAM)
        self.assertEqual(z, [1.0, S, 1.0, S, 1.0])
        self.assertEqual(lines, [f"punch-in: 4 of 4 camera joins alternate 1x / {S:g}x"])
        self.assertEqual(punched, [0, 1, 2, 3])

    def test_the_preset_sets_the_scale(self):
        self.assertEqual(scales(P=preset.merge(CAM, {"punch": {"scale": 1.1}}))[0], [1.0, 1.1, 1.0, 1.1, 1.0])
        self.assertEqual(punch.scale_of({}), S)  # a preset without the block: the default
        for name in ("camera-vertical", "youtube-horizontal", "camera-horizontal"):  # the shipped value is the default
            self.assertEqual(punch.scale_of(preset.load(os.path.join(ROOT, f"presets/{name}.json"))), S, name)
        for bad in (1.0, 1.25, "1.1", True):
            with self.subTest(bad), self.assertRaises(punch.PunchError):
                punch.scale_of({"punch": {"scale": bad}})

    def test_the_vertical_screen_and_camera_layout_has_no_camera_full_stretch(self):
        self.assertEqual(scales(P=VERTICAL), ([None] * 5, []))
        self.assertFalse(punch.camera_full(VERTICAL))
        self.assertTrue(punch.camera_full(CAM))
        self.assertEqual((punch.camera_full(YT, {"pip"}), punch.camera_full(YT, {"pip", "camera"})), (False, True))

    def test_the_max_scale_is_the_renders_max_zoom(self):
        self.assertEqual((render.MAX_ZOOM, cuts.MAX_ZOOM), (punch.MAX_SCALE, punch.MAX_SCALE))


class Skipped(unittest.TestCase):
    """A skipped join keeps the scale across it; the alternation goes on after it."""

    def test_a_j_cut_or_an_l_cut_hides_the_jump(self):
        for lead, kind in ((0.2, "J-cut"), (-0.2, "L-cut")):
            z, lines = scales(with_(3, j=[lead, "both"]))
            self.assertEqual(z, [1.0, S, 1.0, 1.0, S], kind)
            self.assertIn(f"3.00 s (join 2): no punch-in, the {kind} already hides the jump", lines)
            self.assertEqual(lines[0], f"punch-in: 3 of 4 camera joins alternate 1x / {S:g}x")  # the J-cut's not counted

    def test_a_whoosh_on_the_join_hides_it(self):
        z, lines = scales(cues=[{"t": 2.1, "sound": "whoosh-short"}, {"t": 3.0, "sound": "pop-blip"}])
        self.assertEqual(z, [1.0, S, S, 1.0, S])
        self.assertIn("2.00 s (join 1): no punch-in, the whoosh already hides the jump", lines)

    def test_the_authors_zoom_wins_and_its_joins_change(self):
        # a zoom unlike the punch-in's scale: the alternation goes on across it
        z, lines = scales(with_(2, z=1.1), zoomed={2: 1.1})
        self.assertEqual(z, [1.0, S, None, 1.0, S])
        self.assertIn("2.00 s (join 1): no punch-in, the author's zoom already hides the jump", lines)
        # a zoom at the punch-in's scale: its neighbours never take it, or its joins would show no change (#127 review)
        z, lines = scales(with_(2, z=S), zoomed={2: S})
        self.assertEqual(z, [1.0, 1.0, None, 1.0, S])
        self.assertEqual(lines[0], f"punch-in: 1 of 4 camera joins alternate 1x / {S:g}x")
        self.assertIn("1.00 s (join 0): no punch-in, no scale fits it and the joins around it (a stretch opens at 1x, "
                      "the author's zoom changes on its joins, a hidden join keeps its scale)", lines)
        self.assertEqual(punch.zoomed([{"z": 1.1}, {}, {"z": 1}, {"z": 1.5}, {"z": 1.1, punch.AUTO: True}]),
                         {0: 1.1, 3: punch.MAX_SCALE})  # cuts.py --zoom's are not the author's

    def test_no_join_next_to_a_zoomed_piece_shows_one_scale_on_both_sides(self):
        tl = timeline.Timeline(PLAN, 30)
        for zs in ({2: S}, {1: S}, {1: S, 3: S}, {0: 1.1, 4: S}, {2: 1.1, 3: S}):
            with self.subTest(zs):
                z = punch.scales(tl, CAM, zoomed=zs)[0]
                drawn = [zs.get(i, x) for i, x in enumerate(z)]
                for k in range(4):
                    if {k, k + 1} & set(zs):
                        self.assertNotAlmostEqual(drawn[k], drawn[k + 1], msg=(k, drawn))

    def test_no_change_of_framing_into_or_out_of_a_short_piece(self):
        plan = [dict(c, e=c["s"] + 0.5) if i == 2 else c for i, c in enumerate(PLAN)]  # piece 2 lasts 0.5 s
        z, lines = scales(plan)
        self.assertEqual(z, [1.0, S, S, S, 1.0])
        self.assertIn("2.00 s (join 1): no punch-in, piece 2 lasts 0.50 s, under 1 s (framing changes that close read "
                      "as a glitch)", lines)
        self.assertEqual(lines[0], f"punch-in: 2 of 4 camera joins alternate 1x / {S:g}x")

    def test_a_view_change_opens_a_stretch_at_1x(self):
        # the camera view 1.5-2.5 s, changes mid-piece: one join inside it (2.0 s), piece 1's camera opens it at 1x
        z, lines = scales(P=YT, switches=[(0, "pip"), (45, "camera"), (75, "pip")])
        self.assertEqual(z, [1.0, 1.0, S, 1.0, 1.0])
        self.assertEqual(lines, [f"punch-in: 1 of 1 camera joins alternate 1x / {S:g}x"])
        # the camera view from the join at 2.0 s on: it opens at 1x on that join, then alternates
        z, lines = scales(P=YT, switches=[(0, "pip"), (60, "camera")])
        self.assertEqual(z, [1.0, 1.0, 1.0, S, 1.0])
        self.assertIn("2.00 s (join 1): no punch-in, the view change already hides the jump", lines)
        self.assertEqual(scales(P=YT, switches=[(0, "pip")]), ([None] * 5, []))  # no camera view: nothing


class EditJson(unittest.TestCase):
    def test_false_turns_it_off(self):
        self.assertEqual(scales(spec=False), ([None] * 5, ["punch-in: off (edit.json \"punch\": false)"]))

    def test_an_item_keeps_the_scale_across_its_join_and_the_alternation_goes_on(self):
        z, lines = scales(spec=[{"at": 2.6, "punch": False}])  # join 1: between 2.5 and 3.0 s of the recording
        self.assertEqual(z, [1.0, S, S, 1.0, S])
        self.assertIn("2.00 s (join 1): no punch-in, edit.json \"punch\" at 2.6 s", lines)
        self.assertEqual(lines[0], f"punch-in: 3 of 4 camera joins alternate 1x / {S:g}x")  # the kept join not counted

    def test_an_item_on_the_authors_zoom_or_twice_on_a_join_is_refused(self):
        z, lines = scales(with_(2, z=1.1), zoomed={2: 1.1}, spec=[{"at": 2.6, "punch": False}])
        self.assertEqual(z, [1.0, S, None, 1.0, S])
        self.assertIn("punch at 2.6 s: refused, join 1 is on the author's zoom (edit.json \"zoom\"), whose change of "
                      "framing stays", lines)
        lines = scales(spec=[{"at": 2.6, "punch": False}, {"at": 2.7, "punch": False}])[1]
        self.assertIn("punch at 2.7 s: refused, join 1 already has the item at 2.6 s", lines)

    def test_an_item_with_no_camera_join_near_is_refused(self):
        lines = scales(spec=[{"at": 30.0, "punch": False}])[1]
        self.assertIn("punch at 30 s: refused, no join within 2 s", lines)
        lines = scales(P=YT, switches=[(0, "pip"), (75, "camera")], spec=[{"at": 2.6, "punch": False}])[1]
        self.assertIn("punch at 2.6 s: refused, join 1 is not inside a camera-full stretch", lines)

    def test_an_item_on_a_video_with_no_camera_full_stretch_is_refused(self):
        for P, sw in ((VERTICAL, None), (YT, [(0, "pip")])):
            self.assertEqual(scales(P=P, switches=sw, spec=[{"at": 2.6, "punch": False}]),
                             ([None] * 5, ["punch at 2.6 s: refused, no clip of this video shows the camera full canvas"]))

    def test_a_bad_form_is_refused(self):
        self.assertIsNone(punch.check(None))
        self.assertIs(punch.check(False), False)
        self.assertEqual(punch.check([{"at": 3, "punch": False}]), [3.0])
        for bad in (True, {"at": 1}, [{"at": 1}], [{"at": 1, "punch": True}], [{"at": 1, "scale": 1.0}],
                    [{"at": "1", "punch": False}], [{"at": 1, "punch": False, "area": "camera"}], [[1, False]]):
            with self.subTest(bad), self.assertRaises(punch.PunchError):
                punch.check(bad)


class Record(unittest.TestCase):
    """render.py's punch.json -> the joins sfx.py check and postaudio.py refuse a whoosh on."""

    def test_the_punched_joins_of_this_plan(self):
        tl = timeline.Timeline(PLAN, 30)
        rec = {"lines": [], "joins": [{"n": 0, "t": 1.0}, {"n": 2, "t": 3.4}, {"n": 9, "t": 1.0}]}
        self.assertEqual(punch.punched(rec, tl), {0})  # join 2 moved (another plan), join 9 is gone

    def test_a_whoosh_on_a_punched_join_is_refused(self):
        tl = timeline.Timeline(PLAN, 30)
        cues = [{"t": 2.0, "sound": "whoosh-short"}]
        self.assertEqual(sfx.check(cues, tl=tl), [])
        errs = sfx.check(cues, tl=tl, punched={1})
        self.assertEqual(len(errs), 1)
        self.assertIn("#0: whoosh at 2.0s on the join 2.00s-2.00s, which has punch-in and whoosh", errs[0])
        self.assertIn("render.py again", errs[0])


@media.skip_without_ffmpeg
class Rendered(unittest.TestCase):
    """The camera-only tiny preset over a black recording with a white bar in the middle of the camera crop: the bar's
    width in the final frames is the camera's scale. Five pieces, four joins: the width alternates at each one."""

    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        cls.rec = media.recording(os.path.join(cls.d, "bar.mov"), d=7.5,
                                  video=f"color=c=black:s={media.W}x{media.H}:r={media.FPS}:d=7.5,"
                                        "drawbox=x=140:y=40:w=40:h=160:color=white:t=fill")
        cls.P = preset.load(media.tiny_camera_preset(os.path.join(cls.d, "camera.json")))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d)

    def render(self, out, plan=PLAN, **kw):
        with contextlib.redirect_stdout(io.StringIO()):
            return render.render_plan(plan, self.P, self.rec, os.path.join(self.d, out), **kw)

    def widths(self, final):
        """Width (px) of the white bar on row 120 of the frame in the middle of each piece."""
        out = []
        for i in range(5):
            row = ff.grab(final, i + 0.5, "crop=180:1:0:120,format=gray", (180, 1))
            out.append(sum(1 for p in row if p > 128))
        return out

    def test_the_frames_alternate_scale_at_each_join(self):
        r = self.render("on")
        w = self.widths(r.final)
        self.assertEqual(w[0], w[2]); self.assertEqual(w[2], w[4]); self.assertEqual(w[1], w[3])
        self.assertAlmostEqual(w[1] / w[0], S, delta=0.06)
        self.assertEqual(r.punch[0], f"punch-in: 4 of 4 camera joins alternate 1x / {S:g}x")
        with open(os.path.join(r.out, "punch.json"), encoding="utf-8") as f:  # the report and the punched joins
            self.assertEqual(json.load(f), {"lines": r.punch, "joins": [{"n": k, "t": k + 1.0} for k in range(4)]})

    def test_at_level_2_a_plan_zoom_is_not_drawn_and_its_piece_gets_the_punch_in(self):
        zoomed = with_(2, z=1.1)
        self.assertEqual(self.widths(self.render("l2", zoomed, level=2).final), self.widths(self.render("on").final))
        w = self.widths(self.render("l3", zoomed, level=3).final)  # the zoom draws: it differs from both neighbours
        self.assertEqual((w[1] == w[2], w[2] == w[3]), (False, False))

    def test_none_at_level_1_or_with_punch_false(self):
        for out, kw in (("level1", {"level": 1}), ("off", {"punch": False})):
            r = self.render(out, **kw)
            w = self.widths(r.final)
            self.assertEqual(len(set(w)), 1, (out, w))
        self.assertIn("punch-in: skipped: level 1 (cuts); from level 2 (basic)", self.render("level1", level=1).skipped)

    def test_only_the_punched_clips_change(self):
        self.render("resume", punch=False)
        self.assertEqual(self.render("resume").rendered, [1, 3])  # the 1x clips keep their hash


if __name__ == "__main__":
    unittest.main()
