"""The kept tail of a hard cut (src/vtk/tails.py, issue #11): it ends before the mouth opens. The rule that reads the
mouth in the tail, the face that can't be trusted, and cuts.py ending the piece there (plan.json, edit-plan.md).

    bin/test tests.test_tails
"""
import os, sys, tempfile, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vtk import cuts, jcut, pauses, tails
from test_cuts import words, phrase, invariants

F = 1 / tails.FPS  # one meter frame


def frames(t0, scores):
    """Meter answer: [(time, score or None)] from t0, one per meter frame."""
    return [(t0 + i * F, s) for i, s in enumerate(scores)]


def meter(scores):
    """A fake tail meter: these scores from the tail's start, whatever the range asked."""
    return lambda t0, t1: frames(t0, scores)


class Opening(unittest.TestCase):
    """tails.opening(): the time the mouth is seen opening for the cut, or None. Series from the four test videos."""

    def test_closes_then_reopens_before_the_cut(self):
        # teste 0:47 (5 s pause; the author gets ready to speak) and instagram 0:09
        f = frames(46.544, [0.14, 0.266, 0.122, 0.009, 0.151, 0.161, 0.195, 0.165, 0.391])
        self.assertAlmostEqual(tails.opening(f, removed_sound=False), 46.544 + 4 * F)
        f = frames(8.98, [0.076, 0.007, 0.016, 0.046, 0.263, 0.294, 0.323, 0.37, 0.345])
        self.assertAlmostEqual(tails.opening(f, removed_sound=False), 8.98 + 4 * F)

    def test_the_word_closing_is_not_an_opening(self):
        # the mouth still open from the last word, then shut until the cut (grilling, teste)
        for s in ([0.154, 0.025, 0.005, 0.01], [0.232, 0.147, 0.076, 0.039, 0.011], [0.125, 0.041, 0.024]):
            self.assertIsNone(tails.opening(frames(1.0, s), removed_sound=True), s)

    def test_open_since_the_word_only_counts_when_a_sound_was_removed(self):
        # instagram 0:48: the mouth forms the "éé" a trim removed; over a plain silence it may be the word's own end
        f = frames(48.17, [0.233, 0.263])
        self.assertAlmostEqual(tails.opening(f, removed_sound=True), 48.17)
        self.assertIsNone(tails.opening(f, removed_sound=False))

    def test_one_open_frame_or_a_flicker_is_no_opening(self):
        # teste 0:41 (a pout, one frame) and 0:27 / 1:07 (a hand over the mouth: scores around the closed limit)
        for s in ([0.045, 0.054, 0.345], [0.074, 0.126, 0.104, 0.138, 0.089],
                  [0.011, 0.059, 0.092, 0.057, 0.107, 0.032, 0.039, 0.043, 0.111]):
            self.assertIsNone(tails.opening(frames(1.0, s), removed_sound=True), s)

    def test_open_earlier_but_closed_at_the_cut_is_no_opening(self):
        self.assertIsNone(tails.opening(frames(1.0, [0.01, 0.3, 0.3, 0.3, 0.02, 0.01]), removed_sound=True))

    def test_a_face_not_measured_at_the_cut_is_no_opening(self):
        # None = no face, or turned away (teste2 1:04: in profile, looking down, scored "open" throughout)
        self.assertIsNone(tails.opening(frames(1.0, [0.01, 0.3, None]), removed_sound=True))
        self.assertIsNone(tails.opening(frames(1.0, [0.01, None, 0.3]), removed_sound=True))
        self.assertIsNone(tails.opening([], removed_sound=True))

    def test_turned_face_is_not_measured(self):
        self.assertEqual(tails.measured(0.3, yaw=-18, pitch=4), 0.3)   # instagram 0:48: a bit to the side
        self.assertIsNone(tails.measured(0.8, yaw=-31, pitch=5))      # teste2 1:04: in profile
        self.assertIsNone(tails.measured(0.2, yaw=2, pitch=-28))      # looking down


class Decide(unittest.TestCase):
    """cuts.decide with a tail meter: the piece before a hard cut ends before the mouth opens."""
    WS = words(phrase("Isso é a primeira ideia.", 0.0) + phrase("Agora vem a segunda ideia completa.", 3.5))
    # A: 0-2.2 s, last word ends 1.9 s; B from 3.233 s

    def test_the_piece_ends_before_the_mouth_opens(self):
        capped = []
        plan, removed, _ = cuts.decide(self.WS, {}, 6.5, lang="pt", tail=meter([0.01, 0.02, 0.25, 0.3, 0.3]),
                                       capped=capped)
        invariants(self, plan)
        opens = 1.9 + 2 * F
        self.assertLess(plan[0]["e"], opens)
        self.assertGreater(plan[0]["e"], opens - 2 / 30)  # one frame before, on the grid
        self.assertEqual(removed[0][0], plan[0]["e"])     # edit-plan.md's row starts at the new end
        self.assertEqual(len(capped), 1)
        was, now, why = capped[0]
        self.assertEqual((was, now), (2.2, plan[0]["e"])); self.assertIn("reopens", why)
        md = cuts.report(plan, removed, [], 6.5, capped=capped, fps=30)
        self.assertIn("## Tails cut before the mouth opens", md)

    def test_a_tail_as_short_as_two_meter_frames_is_measured(self):
        # instagram 0:48: 0.13 s of tail, two meter frames (at 0 and 1/15 s), both open, before a trimmed "éé"
        ws = words(phrase("Isso é a primeira ideia.", 0.0) + phrase("Agora vem a segunda ideia completa.", 3.5))
        spans = tails.cap([(0.0, 2.03), (3.2, 6.2)], ws, [None] * len(ws), [w["end"] for w in ws],
                                  [(2.03, 3.2, "silence, trim", "")], meter([0.233, 0.263]), 30.0, [], cuts.MIN_PIECE)
        self.assertEqual(spans[0], (0.0, 1.9))

    def test_a_piece_left_too_short_keeps_its_tail(self):
        ws = words([("Sim.", 0.0, 0.15)] + phrase("Agora vem a segunda ideia completa.", 2.0))
        spans = tails.cap([(0.0, 0.5), (1.9, 4.6)], ws, [None] * len(ws), [w["end"] for w in ws],
                          [(0.5, 1.9, "silence, trim", "")], meter([0.3] * 6), 30.0, [], cuts.MIN_PIECE)
        self.assertEqual(spans[0], (0.0, 0.5))  # capped it would be 0.15 s: under cuts.MIN_PIECE, a flicker

    def test_joins_the_author_decided_keep_their_tail(self):
        # a pause held in edit.json, or a J/L-cut asked there: the author's decision on that join wins
        opens = meter([0.01, 0.02, 0.25, 0.3, 0.3])
        ref, _, _ = cuts.decide(self.WS, {}, 6.5, lang="pt")
        for edit in ({"pause": [[2.0, 0.8]]}, {"jcut": [[2.5]]}, {"lcut": [[2.5]]}):
            capped = []
            plan, _, _ = cuts.decide(self.WS, edit, 6.5, lang="pt", tail=opens, capped=capped)
            self.assertEqual(capped, [], edit)

    def test_never_before_the_voice_ends(self):
        plan, _, _ = cuts.decide(self.WS, {"trim": [[2.3, 2.6]]}, 6.5, lang="pt", tail=meter([0.3, 0.3, 0.3, 0.3]))
        invariants(self, plan)
        self.assertGreaterEqual(plan[0]["e"], 1.9)

    def test_no_meter_or_a_closed_mouth_leaves_the_plan_alone(self):
        ref, _, _ = cuts.decide(self.WS, {}, 6.5, lang="pt")
        for tail in (None, meter([0.01] * 6), meter([0.3, 0.3, 0.3, 0.3, 0.3])):  # last: open since the word, silence
            capped = []
            plan, _, _ = cuts.decide(self.WS, {}, 6.5, lang="pt", tail=tail, capped=capped)
            self.assertEqual([(c["s"], c["e"]) for c in plan], [(c["s"], c["e"]) for c in ref])
            self.assertEqual(capped, [])


class Meters(unittest.TestCase):
    """The three face meters themselves, on a recording that isn't there. The cuts.main tests stub them out; this is
    the one test that runs them. Without MediaPipe or the face model each is None with its warning; with both, a
    meter that measures nothing."""

    def test_a_missing_recording_is_not_measured(self):
        with tempfile.TemporaryDirectory() as d:
            video = os.path.join(d, "v.mov")
            for make, args, nothing in ((jcut.mouth_meter, (0, 1), None), (tails.tail_meter, (0, 1), []),
                                        (pauses.jump_meter, (0.5, 1), None)):
                with self.subTest(make.__name__):
                    warnings = []
                    meter = make(video, (100, 100, 0, 0), warnings)
                    if meter is None:
                        self.assertEqual(len(warnings), 1, warnings)
                        self.assertIn("missing", warnings[0])
                    else:
                        self.assertEqual(warnings, [])
                        self.assertEqual(meter(*args), nothing)


if __name__ == "__main__":
    unittest.main()
