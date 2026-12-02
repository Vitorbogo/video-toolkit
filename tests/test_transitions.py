"""One transition per join (src/vtk/transitions.py): the one check cuts.py (via jcut.py) and sfx.py check share.

    python3 -m unittest discover tests
"""
import os, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vtk import timeline, transitions as tr
from timeline_fixtures import many, two


def plan(j=None, z=None):
    """A = 0-4 s, B = 5-9 s: one join at 4.0 s of final video."""
    B = {"s": 5.0, "e": 9.0, "ev": []}
    if j: B["j"] = j
    if z: B["z"] = z
    return [{"s": 0.0, "e": 4.0, "ev": []}, B]


def T(p):
    return timeline.Timeline(p, 30)


WHOOSH = [{"t": 4.2, "sound": "whoosh-short"}]


class At(unittest.TestCase):
    def test_hard_cut_has_no_transition(self):
        self.assertEqual(tr.at(T(plan())), {})
        self.assertEqual(tr.conflicts(T(plan())), [])

    def test_each_kind_is_recognized(self):
        self.assertEqual(tr.at(T(plan(j=[0.5, "both"]))), {0: [("J-cut", None)]})
        self.assertEqual(tr.at(T(plan(j=[-0.5, "both"]))), {0: [("L-cut", None)]})
        self.assertEqual(tr.at(T(plan(z=1.15))), {0: [("zoom", None)]})
        self.assertEqual(tr.at(T(plan()), WHOOSH), {0: [("whoosh", 0)]})

    def test_join_span_runs_from_the_sound_cut_to_the_picture_cut(self):
        self.assertEqual(tr.spans(T(plan(j=[0.5, "both"]))), [(0, 4.0, 4.5)])
        self.assertEqual(tr.spans(T(plan(j=[-0.5, "both"]))), [(0, 3.5, 4.0)])

    def test_spans_are_the_renders_final_time(self):
        # off-grid pieces (66.08 frames each): the 19th join is at 19 * 66 frames, where render cuts, not at the
        # 41.85 s the sum of e - s says; an off-grid lead lands on a whole frame
        p = many()
        self.assertEqual(tr.spans(T(p))[-1], (18, 41.8, 41.8))
        self.assertEqual(tr.spans(T(two([0.51, "both"]))), [(0, 2.0, 2.5)])
        self.assertEqual(tr.spans(T(two([0.5, "slide"]))), [(0, 2.0, 2.5)])
        # a whoosh on the picture cut of an L-cut (before the sound cut) is on that join
        self.assertEqual(tr.at(T(plan(j=[-0.5, "both"])), [{"t": 3.4, "sound": "whoosh-short"}])[0][1], ("whoosh", 0))

    def test_other_sounds_and_far_whooshes_are_not_transitions(self):
        self.assertEqual(tr.at(T(plan()), [{"t": 4.0, "sound": "pop-blip"}, {"t": 7.0, "sound": "whoosh-short"}]), {})


class Conflicts(unittest.TestCase):
    def test_a_single_transition_passes(self):
        for p, cues in ((plan(j=[0.5, "both"]), ()), (plan(z=1.15), ()), (plan(), WHOOSH), (plan(j=[-0.5, "both"]), ())):
            self.assertEqual(tr.conflicts(T(p), cues), [], p)

    def test_whoosh_on_a_jcut_join_is_rejected(self):
        self.assertEqual(tr.conflicts(T(plan(j=[0.5, "both"])), WHOOSH), [(0, 4.0, 4.5, [("J-cut", None), ("whoosh", 0)])])

    def test_zoom_on_a_jcut_join_is_rejected(self):
        self.assertEqual(tr.conflicts(T(plan(j=[0.5, "both"], z=1.15))), [(0, 4.0, 4.5, [("zoom", None), ("J-cut", None)])])

    def test_lcut_counts_like_any_transition(self):
        self.assertEqual(len(tr.conflicts(T(plan(j=[-0.5, "both"], z=1.15)))), 1)

    def test_two_whooshes_on_one_join_are_left_to_the_spacing_check(self):
        two = [{"t": 3.8, "sound": "whoosh-short"}, {"t": 4.2, "sound": "whoosh-short"}]
        self.assertEqual(tr.conflicts(T(plan()), two), [])
        self.assertEqual(len(tr.conflicts(T(plan(z=1.15)), two)), 1)

    def test_names(self):
        self.assertEqual(tr.names([("zoom", None), ("J-cut", None)]), "zoom and J-cut")

    def test_article(self):
        self.assertEqual([tr.article(x) for x in ("L-cut", "J-cut", "zoom", "whoosh")],
                         ["an L-cut", "a J-cut", "a zoom", "a whoosh"])


if __name__ == "__main__":
    unittest.main()
