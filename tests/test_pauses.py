"""Pauses inside the talking (src/vtk/pauses.py): the craft rule that keeps a short hesitation inside a sentence
whole instead of jump-cutting it, and edit.json's "pause" (silence the author holds on purpose).

    python3 -m unittest discover tests
"""
import os, sys, unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vtk import cuts, pauses
from test_cuts import room, words, phrase, invariants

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
        md = cuts.report(plan, [], [], 12.0, held=held, fps=30)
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

    def test_a_hold_the_engine_refuses_is_not_reported_as_kept(self):
        real = cuts.ev.plan_spans

        def refusing(words, reason, spec, total, fps, db, floor, blacks, scenes, holds=None, hold_log=None, **kw):
            hold_log.extend((p, "refused for the test") for p in holds or {})
            return real(words, reason, spec, total, fps, db, floor, blacks, scenes, {}, [], **kw)
        held, w = [], []
        with mock.patch.object(cuts.ev, "plan_spans", refusing):
            plan, _, _ = decide(self, hesitant(), total=12.0, held=held, warnings=w)
        self.assertEqual(held, [])
        self.assertEqual(len(plan), 3)
        self.assertTrue(any("4.20" in x and "refused for the test" in x for x in w), w)

    def test_no_whole_pause_over_black_frames(self):
        # kept whole, the pause would skip the engine's title-card edges: the black stays in the video
        held, w = [], []
        plan, _, _ = decide(self, hesitant(), total=12.0, held=held, warnings=w, blacks=[(4.5, 4.9)])
        self.assertEqual(held, [])
        self.assertFalse([c for c in plan if c["s"] < 4.9 and c["e"] > 4.5], plan)  # the black is cut, whole
        self.assertTrue(any("4.20" in x and "black frames" in x for x in w), w)
        held, w = [], []
        ws = words(phrase("O que você faria?", 0.0) + phrase("Pensa um pouco nisso.", 2.5))
        plan, _, _ = decide(self, ws, {"pause": [[2.0]]}, total=6.0, held=held, warnings=w, blacks=[(1.8, 2.2)])
        self.assertEqual(held, [])
        self.assertFalse([c for c in plan if c["s"] < 2.2 and c["e"] > 1.8], plan)
        self.assertTrue(any("pause at 2.00 s refused" in x and "black frames" in x for x in w), w)

    def test_a_sound_at_speech_level_in_the_pause_is_no_hesitation_to_keep(self):
        # "E" | d- | "eu fui...": a stutter the transcript missed (teste 45.25: "diferente, d-... delas"), at speech
        # level: the pause is not kept whole (the stutter would be heard); the style's cut stays, the reason is shown
        ws = hesitant()
        speech = [(w["start"], w["end"], None) for w in ws]
        held, w = [], []
        db = room(speech + [(4.6, 4.8, -32.0)], n=1200)
        plan, _, _ = decide(self, ws, total=12.0, held=held, warnings=w, db=db, floor=-120.0)
        self.assertEqual(held, [])
        self.assertFalse([c for c in plan if c["s"] < 4.8 and c["e"] > 4.6], plan)
        self.assertTrue(any("4.20" in x and "speech level" in x for x in w), w)
        # a breath or the room (20 dB and more under the speech) is the pause's own sound: kept whole
        held = []
        db = room(speech + [(4.4, 4.9, -52.0)], n=1200)
        plan, _, _ = decide(self, ws, total=12.0, held=held, db=db, floor=-120.0)
        self.assertEqual(len(held), 1)
        self.assertAlmostEqual(heard(plan, 4.2, 5.2), 1.0, delta=1e-6)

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


class HeldByTheAuthor(unittest.TestCase):
    def test_default_is_the_natural_pause_capped(self):
        ws = words(phrase("O que você faria?", 0.0) + phrase("Pensa um pouco nisso.", 4.0))  # 2.5 s of silence
        plan, _, _ = decide(self, ws, total=7.0)
        self.assertLess(heard(plan, 1.5, 4.0), 0.6)
        held = []
        plan, _, _ = decide(self, ws, {"pause": [[2.5, "let them think"]]}, total=7.0, held=held)
        self.assertAlmostEqual(heard(plan, 1.5, 4.0), pauses.MAX_HOLD, delta=1 / 30 + 1e-6)
        (t, secs, why), = held
        self.assertAlmostEqual(t, 1.5); self.assertIn("held by the author", why); self.assertIn("let them think", why)
        plan, _, _ = decide(self, ws, {"pause": [[3.9, 0.8]]}, total=7.0)
        self.assertAlmostEqual(heard(plan, 1.5, 4.0), 0.8, delta=1 / 30 + 1e-6)

    def test_never_past_the_real_silence(self):
        ws = words(phrase("O que você faria?", 0.0) + phrase("Pensa um pouco nisso.", 2.5))  # 1 s
        w = []
        plan, _, _ = decide(self, ws, {"pause": [[2.0, 3.0]]}, total=6.0, warnings=w)
        self.assertAlmostEqual(heard(plan, 1.5, 2.5), 1.0, delta=1e-6)
        self.assertTrue(any("only 1.00 s of silence" in x for x in w), w)

    def test_no_false_warning_when_the_frame_rounds_past_the_silence(self):
        # 0.99 s of silence rounds to 1.0 s on the 30 fps grid: the natural pause is kept whole, without a warning
        ws = words(phrase("O que você faria?", 0.0) + phrase("Pensa um pouco nisso.", 2.49))
        for item in ([2.0], [2.0, 0.99]):
            w = []
            plan, _, _ = decide(self, ws, {"pause": [item]}, total=6.0, warnings=w)
            self.assertAlmostEqual(heard(plan, 1.5, 2.49), 0.99, delta=1e-6)
            self.assertFalse(any("silence" in x for x in w), (item, w))

    def test_refused_over_words_or_far_from_any_pause(self):
        ws = words(phrase("O que você faria?", 0.0) + [("ééé", 2.2, 2.8)] + phrase("Pensa um pouco nisso.", 4.0))
        w = []
        plan, _, _ = decide(self, ws, {"pause": [[2.5]]}, total=7.0, warnings=w)
        self.assertTrue(any("pause at 2.50 s refused" in x and "ééé" in x for x in w), w)
        self.assertNotIn("ééé", " ".join(cuts.caption_texts(plan)))
        w = []
        decide(self, words(phrase("Uma frase só, sem pausa nenhuma aqui.", 0.0)), {"pause": [[9.0]]}, total=12.0,
               warnings=w)
        self.assertTrue(any("pause at 9.00 s" in x and "no pause" in x for x in w), w)

    def test_refused_over_a_sound_at_speech_level(self):
        ws = words(phrase("O que você faria?", 0.0) + phrase("Pensa um pouco nisso.", 3.0))  # 1.5 s
        db = room([(x["start"], x["end"], None) for x in ws] + [(2.2, 2.5, -33.0)])
        held, w = [], []
        plan, _, _ = decide(self, ws, {"pause": [[2.0]]}, total=6.0, held=held, warnings=w, db=db, floor=-120.0)
        self.assertEqual(held, [])
        self.assertTrue(any("pause at 2.00 s refused" in x and "speech level" in x for x in w), w)
        self.assertLess(heard(plan, 1.5, 3.0), 0.6)  # the style's beat, not the pause

    def test_trim_over_it_wins_and_a_split_edit_on_it_is_fine(self):
        ws = words(phrase("O que você faria?", 0.0) + phrase("Pensa um pouco nisso.", 4.0))
        w = []
        plan, _, _ = decide(self, ws, {"pause": [[2.5]], "trim": [[1.7, 3.8]]}, total=7.0, warnings=w)
        self.assertAlmostEqual(heard(plan, 1.5, 4.0), 0.4, delta=1 / 30)  # what the trim leaves
        self.assertTrue(any("pause at 2.50 s" in x and "trim" in x for x in w), w)
        ws = words(phrase("Primeira frase longa aqui.", 0.0) + phrase("O que você faria?", 3.0)
                   + phrase("Pensa um pouco nisso agora.", 7.0))
        plan, _, _ = decide(self, ws, {"pause": [[5.5]], "jcut": [[5.5]]}, total=10.0, mouth=CLOSED)
        self.assertIn("j", plan[-1])
        self.assertAlmostEqual(heard(plan, 4.5, 7.0), pauses.MAX_HOLD, delta=1 / 30 + 1e-6)


class SoundInKeptPauses(unittest.TestCase):
    """A pause the plan keeps (inside a piece) with a sound at speech level in it: a stutter the transcript missed
    (teste 45.2 "diferente, d-... delas") is heard. The engine can't tell it from a word Parakeet timed too short
    (teste2 "artísticos"), so it is listed for review, not cut."""
    # "diferente" ends at 1.9; a 0.6 s pause (the style keeps it: the cut would be under its min_cut); "delas." 2.5
    WS = words(phrase("Eu tive uma reação diferente", 0.0) + [("delas.", 2.5, 2.8)] + phrase("Uma frase depois.", 3.2))

    def run_with(self, extra, edit=None, ws=None):
        ws = ws or self.WS
        db = room([(w["start"], w["end"], None) for w in ws] + extra)
        found = []
        plan, _, _ = decide(self, ws, edit, total=6.0, db=db, floor=-120.0, sounds=found)
        return plan, found

    def test_a_stutter_inside_a_piece_is_listed_with_its_place_and_level(self):
        plan, found = self.run_with([(2.05, 2.25, -28.0)])
        self.assertEqual(len(plan), 1)  # the pause is kept: the stutter is heard
        (a, b, peak, speech, before, after), = found
        self.assertAlmostEqual(a, 2.05, delta=0.03); self.assertAlmostEqual(b, 2.25, delta=0.03)
        self.assertAlmostEqual(peak, -28.0, delta=0.5); self.assertAlmostEqual(speech, -30.0, delta=0.5)
        self.assertEqual((before, after), ("diferente", "delas."))
        md = cuts.report(plan, [], [], 6.0, sounds=found, fps=30)
        self.assertIn("## Sound in kept pauses", md)
        self.assertRegex(md, r"- 2\.0\d-2\.2\d \(0:02\.0\)"); self.assertIn("\"diferente\" and \"delas.\"", md)
        self.assertIn("2 dB above the speech level", md)
        self.assertNotIn("Sound in kept pauses", cuts.report(plan, [], [], 6.0, fps=30))

    def test_not_listed_a_breath_a_word_tail_a_trimmed_or_a_cut_sound(self):
        self.assertEqual(self.run_with([(2.0, 2.3, -52.0)])[1], [])  # a breath: the pause's own sound
        self.assertEqual(self.run_with([(1.9, 2.15, -40.0)])[1], [])  # the drawn end of "diferente" (voice_ends)
        plan, found = self.run_with([(2.05, 2.25, -28.0)], {"trim": [[2.0, 2.3]]})
        self.assertEqual(found, [])  # the author's trim took it out
        ws = words(phrase("Eu tive uma reação diferente", 0.0) + [("delas.", 4.5, 4.8)])
        plan, found = self.run_with([(3.0, 3.2, -28.0)], ws=ws)
        self.assertEqual(len(plan), 2); self.assertEqual(found, [])  # in the part of the pause the style cut
        ws = words(phrase("Eu tive uma reação diferente", 0.0) + [("delas.", 2.15, 2.5)])
        self.assertEqual(self.run_with([(1.92, 2.05, -28.0)], ws=ws)[1], [])  # a pause under 0.3 s: a joined word


if __name__ == "__main__":
    unittest.main()
