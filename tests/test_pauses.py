"""Pauses inside the talking (src/vtk/pauses.py): the craft rule that keeps a short hesitation inside a sentence
whole instead of jump-cutting it, and edit.json's "pause" (silence the author holds on purpose).

    python3 -m unittest discover tests
"""
import os, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vtk import cuts, pauses
from test_cuts import words, phrase, invariants

CLOSED = lambda t0, t1, last=False: None
STILL = lambda ta, tb: (0.05, "face")  # the face barely moves across the join


def decide(tc, ws, edit=None, **kw):
    kw.setdefault("lang", "pt")
    plan, removed, maybe = cuts.decide(ws, edit or {}, **kw)
    invariants(tc, plan, kw.get("fps", 30.0))
    return plan, removed, maybe


def heard(plan, a, b):
    """Silence heard in the final video between recording times a (a word's end) and b (the next word's start)."""
    pa = next(c for c in plan if c["s"] - 1e-6 <= a <= c["e"] + 1e-6)
    pb = next(c for c in plan if c["s"] - 1e-6 <= b <= c["e"] + 1e-6)
    return b - a if pa is pb else (pa["e"] - a) + (b - pb["s"])


# "Bom dia." then a topic gap, then "E" and a 1 s hesitation before the rest of the sentence: the style would leave
# "E" alone in a ~0.5 s piece between two cuts (teste: "E" | "eu fui pra Auschwitz.")
def hesitant(pause=1.0, end="E"):
    return words(phrase("Bom dia.", 0.0) + [(end, 4.0, 4.2)]
                 + phrase("eu fui pra Auschwitz no verão passado com a família.", 4.2 + pause))


# two long halves of one sentence around a hesitation: no short piece, only the face can tell
def halves(pause=1.0):
    first = phrase("Eu desci do trem e parei na estação no ponto", 0.0)
    return words(first + phrase("porque não tinha mais ninguém ali.", first[-1][2] + pause))


class Hesitation(unittest.TestCase):
    def test_short_piece_inside_a_sentence_keeps_the_pause(self):
        ws, held = hesitant(), []
        plan, _, _ = decide(self, ws, total=12.0, held=held)
        self.assertEqual(len(plan), 2)  # "E eu fui..." is one piece
        self.assertAlmostEqual(heard(plan, 4.2, 5.2), 1.0, delta=1e-6)
        (t, secs, why), = held
        self.assertAlmostEqual(t, 4.2); self.assertAlmostEqual(secs, 1.0)
        self.assertIn("inside a sentence, would leave a 0.", why)
        md = cuts.report(plan, [], [], 12.0, held=held)
        self.assertIn("pause kept: inside a sentence, would leave a 0.", md)

    def test_over_the_limit_or_at_a_sentence_end_the_pause_still_shrinks(self):
        for ws in (hesitant(pause=2.0), hesitant(end="Então.")):
            held = []
            plan, _, _ = decide(self, ws, total=13.0, held=held)
            self.assertEqual(len(plan), 3, plan); self.assertEqual(held, [])

    def test_visible_face_jump_keeps_the_pause(self):
        ws = halves()
        plan, _, _ = decide(self, ws, total=12.0, jump=STILL)
        self.assertEqual(len(plan), 2)  # long pieces, still face: the cut stays
        held = []
        plan, _, _ = decide(self, ws, total=12.0, jump=lambda ta, tb: (0.68, "face"), held=held)
        self.assertEqual(len(plan), 1)
        self.assertEqual(held[0][2], "inside a sentence, face jump 0.68")
        held = []
        plan, _, _ = decide(self, ws, total=12.0, jump=lambda ta, tb: (0.08, "pixels"), held=held)
        self.assertEqual(len(plan), 1)
        self.assertIn("picture jump 0.08 (face not found)", held[0][2])
        plan, _, _ = decide(self, ws, total=12.0)  # no meter (no MediaPipe): only the short-piece test runs
        self.assertEqual(len(plan), 2)

    def test_meter_is_asked_about_the_frames_either_side_of_the_join(self):
        asked = []
        plan, _, _ = decide(self, halves(), total=12.0, jump=lambda ta, tb: asked.append((ta, tb)) or (0.0, "face"))
        A, B = plan
        self.assertEqual(asked, [(A["e"] - 1 / 30, B["s"])])

    def test_trim_or_removed_words_win(self):
        ws = hesitant()
        plan, _, _ = decide(self, ws, {"trim": [[4.45, 4.95, "the author's cut"]]}, total=12.0)
        self.assertEqual(len(plan), 3)
        ws = words(phrase("Bom dia.", 0.0) + [("E", 4.0, 4.2), ("ééé", 4.5, 4.9)]
                   + phrase("eu fui pra Auschwitz no verão passado com a família.", 5.2))
        held = []
        plan, _, _ = decide(self, ws, total=12.0, held=held)
        self.assertEqual(held, [])
        self.assertNotIn("ééé", " ".join(cuts.caption_texts(plan)))

    def test_merging_runs_until_stable(self):
        # "E" | "eu" | "fui pra...": both hesitations leave short pieces
        ws = words(phrase("Bom dia.", 0.0) + [("E", 4.0, 4.2), ("eu", 5.2, 5.4)]
                   + phrase("fui pra Auschwitz no verão passado com a família.", 6.4))
        held = []
        plan, _, _ = decide(self, ws, total=13.0, held=held)
        self.assertEqual(len(plan), 2); self.assertEqual(len(held), 2)

    def test_split_edits_still_work_on_the_merged_plan(self):
        jc = {}
        plan, _, _ = decide(self, hesitant(), {"jcut": [[2.5]]}, total=12.0, mouth=CLOSED, jcuts=jc)
        self.assertEqual(len(plan), 2)
        self.assertIn("j", plan[1]); self.assertEqual(len(jc["applied"]), 1)


class Jump(unittest.TestCase):
    def test_face_score_and_pixels_when_a_face_is_missing(self):
        a = {"cx": 100.0, "cy": 100.0, "h": 200.0, "yaw": 0.0, "pitch": 0.0, "thumb": [10.0] * 4}
        b = dict(a, cx=160.0)  # moved 0.3 face heights
        self.assertEqual(pauses.jump_between(a, b), (0.3, "face"))
        b = dict(a, h=200.0 * 1.2, yaw=9.0)
        score, kind = pauses.jump_between(a, b)
        self.assertEqual(kind, "face"); self.assertGreater(score, 0.3)
        self.assertEqual(pauses.jump_between(a, {"thumb": [10.0 + 0.1 * 255] * 4}), (0.1, "pixels"))
        self.assertTrue(pauses.visible((0.30, "face"))); self.assertFalse(pauses.visible((0.29, "face")))
        self.assertTrue(pauses.visible((0.06, "pixels"))); self.assertFalse(pauses.visible((0.05, "pixels")))


if __name__ == "__main__":
    unittest.main()
