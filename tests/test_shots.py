"""shots.py: edit.json "shots" checked and placed on the final frames, snapped to the joins.

    python3 -m unittest discover tests
"""
import os, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import brand, preset, shots, timeline

YT = preset.load(os.path.join(ROOT, "presets/youtube-horizontal.json"))
V = shots.views(YT)
# two pieces at 30 fps: recording 0-4 s is final 0-4 s, recording 10-16 s is final 4-10 s (the join at 4 s)
PLAN = [{"s": 0.0, "e": 4.0, "ev": []}, {"s": 10.0, "e": 16.0, "ev": []}]
TL = timeline.Timeline(PLAN, 30)


def place(*items):
    return shots.switches(TL, shots.check([dict(zip(("from", "to", "view"), it)) for it in items], 20.0, V), "pip")[0]


class Views(unittest.TestCase):
    def test_only_the_horizontal_screen_and_camera_preset_has_views(self):
        self.assertEqual((V["default"], V["color"]), ("pip", "line"))
        for name in ("tiktok-vertical", "camera-vertical", "camera-horizontal"):
            self.assertIsNone(shots.views(preset.load(os.path.join(ROOT, f"presets/{name}.json"))), name)

    def test_a_bad_views_block_is_refused(self):
        for bad in ({"default": "side"}, dict(V, border=-1), dict(V, radius=2.5), dict(V, color=None),
                    dict(V, glow=3), "pip"):
            with self.assertRaises(shots.ShotsError, msg=bad):
                shots.views({"views": bad})

    def test_the_frame_color_comes_from_the_brand(self):
        b = brand.load(None)
        self.assertEqual(shots.frame(V, b)["color"], b["colors"]["line"])
        with self.assertRaises(shots.ShotsError) as e:
            shots.frame(dict(V, color="glow"), b)
        self.assertIn("accent", str(e.exception))  # lists the slots


class Check(unittest.TestCase):
    def test_absent_is_none_and_shots_come_back_sorted(self):
        self.assertEqual(shots.check(None, 20, V), [])
        self.assertEqual(shots.check([{"from": 5, "to": 6, "view": "screen"}, {"from": 1, "to": 5, "view": "camera"}],
                                     20, V), [(1.0, 5.0, "camera"), (5.0, 6.0, "screen")])  # touching is fine

    def test_an_overlap_or_a_shot_past_the_recording_is_refused(self):
        with self.assertRaises(shots.ShotsError) as e:
            shots.check([{"from": 1, "to": 5, "view": "camera"}, {"from": 4, "to": 6, "view": "screen"}], 20, V)
        self.assertIn("overlap", str(e.exception))
        with self.assertRaises(shots.ShotsError) as e:
            shots.check([{"from": 18, "to": 21, "view": "camera"}], 20, V)
        self.assertIn("past the recording", str(e.exception))

    def test_malformed_shots_are_refused(self):
        for bad in ({"from": 1, "to": 2, "view": "side"}, {"from": 2, "to": 1, "view": "pip"},
                    {"from": -1, "to": 1, "view": "pip"}, {"from": "1", "to": 2, "view": "pip"},
                    {"from": 1, "to": 2, "view": "pip", "fade": 1}, [1, 2, "pip"]):
            with self.assertRaises(shots.ShotsError, msg=bad):
                shots.check([bad], 20, V)
        with self.assertRaises(shots.ShotsError):
            shots.check({"from": 1, "to": 2, "view": "pip"}, 20, V)

    def test_a_preset_without_views_refuses_shots(self):
        with self.assertRaises(shots.ShotsError) as e:
            shots.check([{"from": 1, "to": 2, "view": "camera"}], 20, None)
        self.assertIn("youtube-horizontal", str(e.exception))
        self.assertEqual(shots.check([], 20, None), [])


class Switches(unittest.TestCase):
    def test_no_shot_is_the_default_view_throughout(self):
        self.assertEqual(place(), [(0, "pip")])

    def test_a_shot_inside_a_piece_is_a_hard_cut_at_its_times(self):
        self.assertEqual(place((1.0, 2.0, "camera")), [(0, "pip"), (30, "camera"), (60, "pip")])
        self.assertEqual(place((12.0, 14.0, "screen")), [(0, "pip"), (180, "screen"), (240, "pip")])  # 12 s -> 6 s

    def test_a_change_near_a_join_moves_onto_it(self):
        # from 3.6 s (0.4 s before the join): starts on it; to 12.3 s (final 6.3 s, far from any join): a hard cut
        self.assertEqual(place((3.6, 12.3, "camera")), [(0, "pip"), (120, "camera"), (189, "pip")])
        # 0.6 s before the join: too far, a hard cut there
        self.assertEqual(place((3.4, 12.3, "camera")), [(0, "pip"), (102, "camera"), (189, "pip")])

    def test_a_time_in_the_cut_away_stretch_is_the_join(self):
        self.assertEqual(place((6.0, 12.0, "screen")), [(0, "pip"), (120, "screen"), (180, "pip")])

    def test_near_the_start_or_the_end_moves_there(self):
        self.assertEqual(place((0.3, 2.0, "camera"), (15.0, 15.7, "screen")),
                         [(0, "camera"), (60, "pip"), (270, "screen")])  # 15.7 s is final 9.7 s: to the end

    def test_the_join_follows_the_picture_of_a_j_cut(self):
        tl = timeline.Timeline([PLAN[0], dict(PLAN[1], j=[0.2, "both"])], 30)  # the picture switches at 4.2 s
        sw, _ = shots.switches(tl, shots.check([{"from": 3.9, "to": 13, "view": "camera"}], 20, V), "pip")
        self.assertEqual(sw, [(0, "pip"), (126, "camera"), (210, "pip")])

    def test_a_shot_all_cut_away_is_reported_not_shown(self):
        sw, lines = shots.switches(TL, shots.check([{"from": 5, "to": 9, "view": "camera"}], 20, V), "pip")
        self.assertEqual(sw, [(0, "pip")])
        self.assertIn("not in the video", lines[0])

    def test_adjacent_shots_of_one_view_merge(self):
        self.assertEqual(place((1.0, 2.0, "camera"), (2.0, 3.0, "camera")), [(0, "pip"), (30, "camera"), (90, "pip")])

    def test_the_default_can_be_another_view(self):
        sw, _ = shots.switches(TL, shots.check([{"from": 1, "to": 2, "view": "pip"}], 20, V), "screen")
        self.assertEqual(sw, [(0, "screen"), (30, "pip"), (60, "screen")])


if __name__ == "__main__":
    unittest.main()
