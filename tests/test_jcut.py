"""J-cut and L-cut (src/vtk/jcut.py): the craft rules that accept or refuse a join (the picture timeline and the
captions that follow the sound: tests/test_timeline.py), cuts.py's "jcut" and "lcut" keys, and a real render
(if ffmpeg is available).

    bin/test tests.test_jcut
"""
import contextlib, io, json, os, shutil, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vtk import cuts, ff, jcut, preset, render, sfx, timeline
from test_cuts import words, phrase, invariants
import media

CLOSED = lambda t0, t1, last=False: None  # mouth stays closed
OPENS_AT = lambda d: (lambda t0, t1: t0 + d)  # mouth opens d s after the cut


def two(j=None, A_ev="Primeira ideia.", wt0=0.3):
    """A = 0-2 s, B = 3-6 s (removed gap 1 s of silence); B's first word 0.3 s into it."""
    B = {"s": 3.0, "e": 6.0, "ev": [[wt0, 1.5, "Agora a segunda."]], "wt": [[wt0, 0.8, 1.1]]}
    if j: B["j"] = j
    return [{"s": 0.0, "e": 2.0, "ev": [[0.1, 1.8, A_ev]], "wt": [[0.1, 0.6]]}, B]


SILENT = [(2.0, 3.0, "silence", "")]


class Rules(unittest.TestCase):
    def test_silent_gap_with_closed_mouth_passes(self):
        v, why = jcut.check(two(), 0, SILENT, 30, "both", CLOSED)
        self.assertEqual(why, "silence")
        self.assertAlmostEqual(v, 0.95, delta=1 / 30)  # footage up to 0.05 s before B's word (1.25 s) - 0.3 s pre

    def test_filler_or_retake_gap_is_refused(self):
        for why in ("filler", "cut by hand", "retake", "repeat"):
            v, msg = jcut.check(two(), 0, [(2.0, 3.0, why, "x")], 30, "both", CLOSED)
            self.assertIsNone(v, why); self.assertIn(why, msg)

    def test_mouth_opening_caps_the_lead_and_too_little_skips(self):
        v, why = jcut.check(two(), 0, SILENT, 30, "both", OPENS_AT(0.8))
        self.assertEqual(why, "mouth opens"); self.assertAlmostEqual(v, 0.5, delta=0.04)
        v, why = jcut.check(two(), 0, SILENT, 30, "both", OPENS_AT(0.4))
        self.assertIsNone(v); self.assertIn("mouth opens", why)

    def test_a_frame_with_no_face_is_not_a_closed_mouth(self):
        # per-frame states at 15 fps from 2.0 s: closed, closed, no face (turned away), ...
        st = [False, False, None, False, True]
        self.assertEqual(jcut.scan(st, 2.0, 3.0), (2.0 + 2 / 15, jcut.NO_FACE))
        self.assertEqual(jcut.scan([False, True, None], 2.0, 3.0), (2.0 + 1 / 15, "mouth opens"))
        self.assertEqual(jcut.scan([False, False], 2.0, 3.0), None)
        self.assertEqual(jcut.scan([True, None, False], 2.0, 3.0, last=True), (2.0 + 2 / 15, jcut.NO_FACE))
        self.assertEqual(jcut.scan([None, True, False], 2.0, 3.0, last=True), (2.0 + 2 / 15, "mouth opens"))

    def test_a_turned_face_is_not_a_closed_mouth(self):
        # #15, teste2 1:16: at 20 degrees of yaw the mouth opened to breathe and scored closed
        st = [False, jcut.FACE_TURNED, True]
        self.assertEqual(jcut.scan(st, 2.0, 3.0), (2.0 + 1 / 15, jcut.FACE_TURNED))
        self.assertEqual(jcut.scan([jcut.FACE_TURNED, False], 2.0, 3.0, last=True), (2.0 + 1 / 15, jcut.FACE_TURNED))
        turned = lambda t0, t1, last=False: (t0 + 0.4, jcut.FACE_TURNED)
        v, why = jcut.check(two(), 0, SILENT, 30, "both", turned)
        self.assertIsNone(v); self.assertIn(jcut.FACE_TURNED, why)

    def test_face_not_found_caps_the_lead_with_its_reason(self):
        lost = lambda t0, t1, last=False: (t0 + 0.8, jcut.NO_FACE)  # turns away 0.8 s after the cut
        v, why = jcut.check(two(), 0, SILENT, 30, "both", lost)
        self.assertEqual(why, jcut.NO_FACE); self.assertAlmostEqual(v, 0.5, delta=0.04)
        lost = lambda t0, t1, last=False: (t0 + 0.4, jcut.NO_FACE)
        v, why = jcut.check(two(), 0, SILENT, 30, "both", lost)
        self.assertIsNone(v); self.assertIn(jcut.NO_FACE, why)
        self.assertIsNotNone(jcut.check(two(), 0, SILENT, 30, "slide", lost)[0])  # no face to show

    def test_unmeasured_mouth_refuses_the_camera_not_the_slide(self):
        self.assertIsNone(jcut.check(two(), 0, SILENT, 30, "both", None)[0])
        self.assertIsNone(jcut.check(two(), 0, SILENT, 30, "camera", None)[0])
        self.assertIsNotNone(jcut.check(two(), 0, SILENT, 30, "slide", None)[0])

    def test_next_piece_keeps_its_own_picture(self):
        plan = two(); plan[1]["e"] = 4.7  # 1.7 s long: only 0.2 s of lead, less than B's 0.3 s pre
        self.assertIsNone(jcut.check(plan, 0, SILENT, 30, "both", CLOSED)[0])
        # B's own L-cut into the piece after it ends B's picture 1.2 s early: 1.8 s left, 0.3 s of lead
        plan = two() + [{"s": 7.0, "e": 9.0, "ev": [], "j": [-1.2, "both"]}]
        self.assertIsNone(jcut.check(plan, 0, SILENT, 30, "both", CLOSED)[0])
        plan[2]["j"] = None
        self.assertIsNotNone(jcut.check(plan, 0, SILENT, 30, "both", CLOSED)[0])

    def test_length_short_at_sentence_end_long_at_topic_change(self):
        self.assertEqual(jcut.choose(two(), 0, [(0.1, 0.5), (0.6, 1.8), (3.3, 3.7)])[:2], ("both", jcut.SHORT_V))
        area, v, why = jcut.choose(two(), 0, [(0.1, 0.2), (3.3, 3.7)])  # A's last word ends at 0.2: 3.1 s silent
        self.assertEqual(v, jcut.LONG_V); self.assertIn("topic change", why)

    def test_pointing_at_a_new_slide_delays_only_the_camera(self):
        plan = two(); plan[1]["ev"][0][2] = "Olha aqui o resultado."
        self.assertEqual(jcut.choose(plan, 0, (), [2.6], {"olha", "aqui"})[0], "camera")
        self.assertEqual(jcut.choose(plan, 0, (), [], {"olha", "aqui"})[0], "both")  # no slide change
        self.assertEqual(jcut.choose(plan, 0, (), [10.0], {"olha"})[0], "both")      # change elsewhere

    def test_parse_and_nearest_join(self):
        self.assertEqual(jcut.parse([4.2]), (4.2, None, None, ""))
        self.assertEqual(jcut.parse([4.2, 0.6, "slide", "topic"]), (4.2, 0.6, "slide", "topic"))
        self.assertEqual(jcut.parse([4.2, "nota"]), (4.2, None, None, "nota"))
        plan = two() + [{"s": 7.0, "e": 9.0, "ev": [[0.3, 1, "x."]]}]
        self.assertEqual(jcut.nearest_join(plan, 2.5), 0)
        self.assertEqual(jcut.nearest_join(plan, 5.9), 1)
        self.assertIsNone(jcut.nearest_join(plan, 20))


class Apply(unittest.TestCase):
    def test_writes_the_lead_on_the_next_piece(self):
        plan, w = two(), []
        done = jcut.apply(plan, [[2.5]], SILENT, 30, CLOSED, w)
        lead, area = plan[1]["j"]  # 0.25 s voice + 0.3 s pre, on the frame grid
        self.assertEqual(area, "both"); self.assertLessEqual(abs(lead - 0.55), 1 / 60 + 1e-6)
        self.assertAlmostEqual(lead * 30, round(lead * 30), delta=1e-4)
        self.assertAlmostEqual(done[0][1], 0.25, delta=1 / 60 + 1e-3); self.assertEqual(w, [])

    def test_camera_only_moves_the_camera_and_refuses_the_slide(self):
        # no slide panel (preset.has_slide false): "both" and the default are the camera, "slide" moves nothing
        for item in ([2.5], [2.5, "both"], [2.5, "camera"]):
            plan, w = two(), []
            done = jcut.apply(plan, [item], SILENT, 30, CLOSED, w, slide=False)
            self.assertEqual((plan[1]["j"][1], done[0][2], w), ("camera", "camera", []), item)
        plan, w = two(), []
        self.assertEqual(jcut.apply(plan, [[2.5, "slide"]], SILENT, 30, CLOSED, w, slide=False), [])
        self.assertNotIn("j", plan[1]); self.assertIn("no slide panel", w[0])
        # the pointing-at-the-slide rule has no slide to point at
        plan, w = two(), []; plan[1]["ev"][0][2] = "Olha aqui o resultado."
        done = jcut.apply(plan, [[2.5]], SILENT, 30, CLOSED, w, scenes=[2.6], pointing={"olha"}, slide=False)
        self.assertNotIn("slide changes", done[0][3])
        cands = jcut.candidates(two(), SILENT, 30, CLOSED, slide=False)
        self.assertEqual([c[3] for c in cands], ["camera"])
        self.assertEqual([c[3] for c in jcut.candidates(two(), SILENT, 30, CLOSED)], ["both"])

    def test_too_long_is_shortened_with_a_warning(self):
        plan, w = two(), []
        jcut.apply(plan, [[2.5, 2.0]], SILENT, 30, OPENS_AT(0.8), w)
        self.assertAlmostEqual(plan[1]["j"][0], 0.8, delta=0.001)
        self.assertIn("shortened", w[0])

    def test_long_wanted_but_mouth_opens_falls_back_to_short(self):
        plan, w = two(), []
        done = jcut.apply(plan, [[2.5]], SILENT, 30, OPENS_AT(0.8), w, kept=[(0.1, 0.2), (3.3, 3.7)])
        self.assertAlmostEqual(done[0][1], jcut.SHORT_V, delta=1 / 60 + 1e-3); self.assertIn("only", done[0][3])

    def test_refused_join_and_not_a_sentence_end_warn(self):
        plan, w = two(A_ev="Primeira ideia e"), []
        jcut.apply(plan, [[2.5], [30]], [(2.0, 3.0, "filler", "ééé")], 30, CLOSED, w)
        self.assertNotIn("j", plan[1])
        self.assertTrue(any("skipped" in x for x in w) and any("no join" in x for x in w), w)
        plan, w = two(A_ev="Primeira ideia e"), []
        jcut.apply(plan, [[2.5]], SILENT, 30, CLOSED, w)
        self.assertNotIn("j", plan[1]); self.assertIn("does not end a sentence", w[0])

    def test_caption_line_across_the_join_is_no_sentence_end(self):
        # videos/teste: the line "E eu fui pra Ost." spans two pieces; A holds only "E" (its later words start past
        # A's end), yet A's caption event carries the whole line
        line = "E eu fui pra Ost."
        A = {"s": 0.0, "e": 1.1, "ev": [[0.27, 1.1, line]], "wt": [[0.27, 1.3, 1.55, 1.8, 1.95]]}
        B = {"s": 3.0, "e": 5.0, "ev": [[0.0, 1.1, line]], "wt": [[-0.83, 0.2, 0.45, 0.7, 0.85]]}
        self.assertFalse(jcut.sentence_end(A)); self.assertTrue(jcut.sentence_end(B))
        removed = [(1.1, 3.0, "silence", "")]
        self.assertEqual(jcut.candidates([A, B], removed, 30, CLOSED), [])
        self.assertEqual(jcut.candidates([A, B], removed, 30, CLOSED, kind=jcut.LCUT), [])
        for kind in (jcut.JCUT, jcut.LCUT):
            plan, w = [dict(A), dict(B)], []
            self.assertEqual(jcut.apply(plan, [[2.0]], removed, 30, CLOSED, w, kind=kind), [])
            self.assertNotIn("j", plan[1]); self.assertIn("does not end a sentence", w[0])

    def test_sentence_end_is_the_last_word_spoken_in_the_piece(self):
        piece = lambda text, wt: {"s": 0.0, "e": 2.0, "ev": [[0.1, 2.0, text]], "wt": [wt]}
        # a caption merged across a sentence end, the piece stopping after "ideia."
        self.assertTrue(jcut.sentence_end(piece("Primeira ideia. Agora", [0.1, 0.6, 2.5])))
        self.assertFalse(jcut.sentence_end(piece("Primeira ideia e agora", [0.1, 0.6, 1.0, 2.5])))
        # replace changed the word count and the line goes on past the piece: unsure, so no sentence end
        self.assertFalse(jcut.sentence_end(piece("Primeira ideia. Agora mesmo", [0.1, 0.6, 2.5])))
        # the whole line in the piece: its end is the piece's end, whatever replace did to the word count
        self.assertTrue(jcut.sentence_end(piece("Primeira ideia.", [0.1, 0.6, 0.9])))
        self.assertFalse(jcut.sentence_end({"s": 0.0, "e": 2.0, "ev": [[0.1, 2.0, "Sem wt."]]}))  # old plan

    def test_zoom_on_the_same_join_refuses_the_jcut(self):
        plan, w = two(), []
        plan[1]["z"] = 1.15
        self.assertEqual(jcut.apply(plan, [[2.5]], SILENT, 30, CLOSED, w), [])
        self.assertNotIn("j", plan[1]); self.assertEqual(plan[1]["z"], 1.15)  # the zoom stays, the J-cut goes
        self.assertTrue(any("skipped" in x and "one transition per join" in x for x in w), w)
        self.assertEqual(jcut.candidates(plan, SILENT, 30, CLOSED), [])  # nor is it offered as a candidate

    def test_spacing(self):
        def many(k, d=4.0):  # k pieces of d s, each ending a sentence, 1 s of silence removed between them
            plan = [{"s": i * (d + 1), "e": i * (d + 1) + d, "ev": [[0.3, d - 0.2, "Uma ideia."]], "wt": [[0.3, 1.0]]}
                    for i in range(k)]
            return plan, [(i * (d + 1) + d, (i + 1) * (d + 1), "silence", "") for i in range(k - 1)]
        plan, removed = many(6)  # joins at 4, 8, 12, 16, 20 s of final video
        w = []
        done = jcut.apply(plan, [[4.5], [9.5], [24.5]], removed, 30, CLOSED, w)  # 4 s apart, then 12 s after
        done, _ = jcut.skip_too_close(plan, 30, w, done, [])
        self.assertEqual([n for n, *_ in done], [0, 4])  # the later of the close pair is skipped, the third stays
        self.assertNotIn("j", plan[2]); self.assertIn("j", plan[1]); self.assertIn("j", plan[5])
        self.assertTrue(any("J-cut at 8.0 s" in x and "skipped" in x and "J-cut at 4.0 s" in x
                            and f"{jcut.MIN_SPACING:g} s" in x for x in w), w)
        plan, removed = many(6)
        joins = timeline.Timeline(plan, 30).joins()
        got = [joins[c[0]].sound for c in jcut.candidates(plan, removed, 30, CLOSED)]
        self.assertEqual(got, [4.0, 16.0])

    def test_close_candidates_keep_the_one_with_the_most_footage(self):
        # #15, grilling: the earliest of three close joins had 0.27 s of closed mouth, the middle one 1.1 s
        plan = [{"s": i * 5.0, "e": i * 5.0 + 4.0, "ev": [[0.3, 3.8, "Uma ideia."]], "wt": [[0.3, 1.0]]}
                for i in range(3)]
        removed = [(4.0, 5.0, "silence", ""), (9.0, 10.0, "silence", "")]
        opens = lambda t0, t1, last=False: (t0 + (0.55 if t0 < 5 else 0.9), "mouth opens")  # join 0 short, 1 long
        got = jcut.candidates(plan, removed, 30, opens)
        self.assertEqual([c[0] for c in got], [1])
        self.assertEqual([c[0] for c in jcut.candidates(plan, removed, 30, CLOSED)], [0])  # a tie: the earlier

    def test_too_close_is_one_boundary_for_asked_and_candidates(self):
        M = jcut.MIN_SPACING  # exactly MIN_SPACING apart (float noise included) is far enough, a frame less is not
        self.assertFalse(jcut.too_close(0.1 + 0.2, 0.3 + M)); self.assertTrue(jcut.too_close(0.0, M - 1 / 30))


class Decide(unittest.TestCase):
    WS = words(phrase("Isso é a primeira ideia.", 0.0) + phrase("Agora vem a segunda ideia completa.", 3.5))

    def test_jcut_key_and_candidates(self):
        jc, w = {}, []
        plan, _, _ = cuts.decide(self.WS, {"jcut": [[2.5]]}, 6.5, lang="pt", warnings=w, mouth=CLOSED, jcuts=jc)
        invariants(self, plan)
        self.assertEqual(plan[1]["j"][1], "both")
        self.assertAlmostEqual(jc["applied"][0][1], 0.25, delta=1 / 60 + 1e-3)  # on the frame grid
        jc = {}
        plan, _, _ = cuts.decide(self.WS, {}, 6.5, lang="pt", mouth=CLOSED, jcuts=jc)
        self.assertNotIn("j", plan[1])
        self.assertEqual([c[0] for c in jc["candidates"]], [0])
        md = cuts.report(plan, [], [], 6.5, jcuts=jc, fps=30)
        self.assertIn("## J-cut candidates", md); self.assertIn("sentence end", md)

    def test_camera_only_preset_writes_camera(self):
        jc, w = {}, []
        plan, _, _ = cuts.decide(self.WS, {"jcut": [[2.5, "both"]]}, 6.5, lang="pt", warnings=w, mouth=CLOSED,
                                 jcuts=jc, slide=False)
        self.assertEqual((plan[1]["j"][1], w), ("camera", []))
        jc, w = {}, []
        plan, _, _ = cuts.decide(self.WS, {"lcut": [[2.5, "slide"]]}, 6.5, lang="pt", warnings=w, mouth=CLOSED,
                                 jcuts=jc, slide=False)
        self.assertNotIn("j", plan[1]); self.assertIn("no slide panel", " ".join(w))
        self.assertEqual({c[3] for c in jc["candidates"] + jc["l_candidates"]}, {"camera"})

    def test_sentence_across_a_cut_is_no_candidate(self):
        ws = words(phrase("Então eu fui", 0.0) + phrase("pra Ost ontem.", 3.5))
        jc = {}
        plan, _, _ = cuts.decide(ws, {}, 5.5, lang="pt", mouth=CLOSED, jcuts=jc)
        self.assertEqual(len(plan), 2); self.assertEqual(plan[0]["ev"][-1][2], "Então eu fui pra Ost ontem.")
        self.assertEqual((jc["candidates"], jc["l_candidates"]), ([], []))

    def test_zoom_at_the_join_refuses_the_jcut_in_edit_plan(self):
        jc, w = {}, []
        plan, _, _ = cuts.decide(self.WS, {"jcut": [[2.5]], "zoom": [[4.0, 1.15]]}, 6.5, lang="pt", warnings=w,
                                 mouth=CLOSED, jcuts=jc)
        self.assertNotIn("j", plan[1]); self.assertEqual(plan[1]["z"], 1.15); self.assertEqual(jc["applied"], [])
        md = cuts.report(plan, [], [], 6.5, w, jcuts=jc, fps=30)
        self.assertIn("one transition per join", md.split("## Warnings")[1])

    def test_jcuts_too_close_skip_the_later_in_edit_plan(self):
        ws = words(phrase("Isso é a primeira ideia.", 0.0) + phrase("Agora vem a segunda ideia.", 3.5)
                   + phrase("E por fim a terceira ideia.", 7.0))
        jc, w = {}, []
        plan, _, _ = cuts.decide(ws, {"jcut": [[2.5], [6.0]]}, 10.0, lang="pt", warnings=w, mouth=CLOSED, jcuts=jc)
        invariants(self, plan)
        self.assertEqual(len(plan), 3)
        self.assertIn("j", plan[1]); self.assertNotIn("j", plan[2])
        self.assertEqual([n for n, *_ in jc["applied"]], [0])
        md = cuts.report(plan, [], [], 10.0, w, jcuts=jc, fps=30)
        self.assertIn("skipped", md.split("## Warnings")[1].split("##")[0])
        self.assertNotIn("into piece 2", md.split("## J-cuts")[1].split("##")[0])

    def test_filler_join_is_not_a_candidate(self):
        ws = words(phrase("Isso é a primeira ideia.", 0.0) + [("ééé", 2.2, 3.0)] + phrase("Agora vem a segunda ideia.", 3.5))
        jc, w = {}, []
        plan, _, _ = cuts.decide(ws, {"jcut": [[2.5]]}, 6.5, lang="pt", warnings=w, mouth=CLOSED, jcuts=jc)
        self.assertNotIn("j", plan[-1]); self.assertEqual(jc["candidates"], [])
        self.assertTrue(any("filler" in x for x in w), w)

    def test_blur_reaches_the_borrowed_footage(self):
        plan, _, _ = cuts.decide(self.WS, {"jcut": [[2.5]], "blur": [[2.3, 2.6, 0, 0, 10, 10]]}, 6.5, lang="pt",
                                 mouth=CLOSED)
        invariants(self, plan)
        a, z = timeline.Timeline(plan, 30).picture_extent(0)  # 2.3-2.6 is after piece 0's end, in its borrowed footage
        self.assertLess(2.3, z)
        self.assertTrue(timeline.Timeline(plan, 30).blur_in(a, z - a), plan)


def lplan(j=None):
    """A = 0-3 s (last word ends 2.8), B = 4-7 s (first word 4.3): 1 s of silence removed between them."""
    B = {"s": 4.0, "e": 7.0, "ev": [[0.3, 1.5, "Agora a segunda."]], "wt": [[0.3, 0.8, 1.1]]}
    if j: B["j"] = j
    return [{"s": 0.0, "e": 3.0, "ev": [[0.1, 2.8, "Primeira ideia."]], "wt": [[0.1, 1.2]]}, B]


LKEPT = [(0.1, 1.0), (1.2, 2.8), (4.3, 4.7)]
LSILENT = [(3.0, 4.0, "silence", "")]
OPEN_UNTIL = lambda x: (lambda t0, t1, last=False: x if t0 < x else None)  # mouth last open until x


class LCutRules(unittest.TestCase):
    def check(self, plan=None, removed=LSILENT, area="both", mouth=CLOSED):
        return jcut.check_l(plan or lplan(), 0, removed, 30, area, mouth, LKEPT)

    def test_whole_gap_with_closed_mouth_passes(self):
        v, why = self.check()
        self.assertAlmostEqual(v, 0.8, delta=1 / 30)  # 1 s of gap, minus the 0.2 s A keeps after its last word
        self.assertIn("gap", why)

    def test_filler_retake_or_hand_cut_gap_is_refused(self):
        for why in ("filler", "cut by hand", "retake", "repeat"):
            v, msg = self.check(removed=[(3.0, 4.0, why, "x")])
            self.assertIsNone(v, why); self.assertIn(why, msg)

    def test_mouth_open_before_the_next_piece_caps_or_refuses(self):
        v, why = self.check(mouth=OPEN_UNTIL(3.4))  # closed for the last 0.6 s of the gap
        self.assertAlmostEqual(v, 0.4, delta=1 / 30); self.assertIn("mouth", why)
        v, why = self.check(mouth=OPEN_UNTIL(3.7))  # only 0.3 s closed: 0.1 s of A's voice, too little
        self.assertIsNone(v); self.assertIn("mouth", why)
        v, why = self.check(mouth=OPEN_UNTIL(4.0))  # getting ready to speak right up to the cut
        self.assertIsNone(v); self.assertIn("mouth", why)

    def test_face_not_found_before_the_next_piece_caps_or_refuses(self):
        lost = lambda t0, t1, last=False: (3.4, jcut.NO_FACE)  # face last missing until 3.4: 0.6 s left
        v, why = self.check(mouth=lost)
        self.assertAlmostEqual(v, 0.4, delta=1 / 30); self.assertIn(jcut.NO_FACE, why)
        v, why = self.check(mouth=lambda t0, t1, last=False: (3.9, jcut.NO_FACE))
        self.assertIsNone(v); self.assertIn(jcut.NO_FACE, why)

    def test_unmeasured_mouth_refuses_the_camera_not_the_slide(self):
        self.assertIsNone(self.check(mouth=None)[0])
        self.assertIsNone(self.check(area="camera", mouth=None)[0])
        self.assertIsNotNone(self.check(area="slide", mouth=None)[0])

    def test_piece_before_keeps_its_own_picture(self):
        plan = lplan(); plan[0]["s"] = 1.2  # A 1.8 s long: 0.3 s of lead, only 0.1 s of A's voice
        self.assertIsNone(self.check(plan)[0])
        plan = [{"s": -2.0, "e": -1.5, "ev": []}] + lplan(); plan[1]["j"] = [1.2, "both"]  # A's own J-cut eats 1.2 s
        self.assertIsNone(jcut.check_l(plan, 1, LSILENT, 30, "both", CLOSED, LKEPT)[0])


class LCutApply(unittest.TestCase):
    def test_writes_a_negative_lead_on_the_next_piece(self):
        plan, w = lplan(), []
        done = jcut.apply(plan, [[3.5]], LSILENT, 30, CLOSED, w, kept=LKEPT, kind=jcut.LCUT)
        lead, area = plan[1]["j"]  # 0.25 s of A's voice + the 0.2 s A keeps after its last word, on the frame grid
        self.assertEqual(area, "both"); self.assertLess(lead, 0)
        self.assertLessEqual(abs(-lead - 0.45), 1 / 30 + 1e-6)
        self.assertAlmostEqual(lead * 30, round(lead * 30), delta=1e-4)
        self.assertAlmostEqual(done[0][1], jcut.SHORT_V, delta=1 / 30 + 1e-3); self.assertEqual(w, [])

    def test_too_long_is_shortened(self):
        plan, w = lplan(), []
        jcut.apply(plan, [[3.5, 2.0, "slide"]], LSILENT, 30, CLOSED, w, kept=LKEPT, kind=jcut.LCUT)
        self.assertEqual(plan[1]["j"], [-1.0, "slide"]); self.assertIn("shortened", w[0])

    def test_join_with_a_split_edit_or_zoom_or_no_sentence_end_is_refused(self):
        plan, w = lplan(), []
        jcut.apply(plan, [[3.5]], LSILENT, 30, CLOSED, w, kept=LKEPT, kind=jcut.LCUT)  # a split edit already there
        jcut.apply(plan, [[3.5]], LSILENT, 30, CLOSED, w, kept=LKEPT)
        self.assertLess(plan[1]["j"][0], 0)
        self.assertTrue(any("jcut" in x and "already has an L-cut" in x and "one transition per join" in x for x in w), w)
        plan, w = lplan(), []; plan[1]["z"] = 1.15
        self.assertEqual(jcut.apply(plan, [[3.5]], LSILENT, 30, CLOSED, w, kept=LKEPT, kind=jcut.LCUT), [])
        self.assertNotIn("j", plan[1]); self.assertIn("zoom", w[0])
        plan, w = lplan(), []; plan[0]["ev"][0][2] = "Primeira ideia e"
        jcut.apply(plan, [[3.5]], LSILENT, 30, CLOSED, w, kept=LKEPT, kind=jcut.LCUT)
        self.assertNotIn("j", plan[1]); self.assertIn("does not end a sentence", w[0])

    def test_refused_gap_writes_the_reason(self):
        plan, w = lplan(), []
        jcut.apply(plan, [[3.5]], [(3.0, 4.0, "filler", "ééé")], 30, CLOSED, w, kept=LKEPT, kind=jcut.LCUT)
        self.assertNotIn("j", plan[1]); self.assertTrue(any("lcut" in x and "filler" in x for x in w), w)

    def test_spacing_counts_j_and_l_cuts_together(self):
        plan = [{"s": i * 5.0, "e": i * 5.0 + 4.0, "ev": [[0.3, 3.8, "Uma ideia."]], "wt": [[0.3, 1.0]]}
                for i in range(4)]
        removed = [(i * 5.0 + 4.0, (i + 1) * 5.0, "silence", "") for i in range(3)]
        w = []  # J-cuts are applied before L-cuts, yet the later in the video is the one skipped, whatever its kind
        j = jcut.apply(plan, [[9.5]], removed, 30, CLOSED, w)  # join at 8 s of final video
        l = jcut.apply(plan, [[4.5]], removed, 30, CLOSED, w, kind=jcut.LCUT)  # join at 4 s
        j, l = jcut.skip_too_close(plan, 30, w, j, l)
        self.assertEqual((j, [n for n, *_ in l]), ([], [0]))
        plan[3]["j"] = [0.5, "both"]  # a split edit already in the plan, later in the video: it goes, the L-cut stays
        self.assertEqual(jcut.skip_too_close(plan, 30, w, [], l), ([], l))
        self.assertNotIn("j", plan[3]); self.assertIn("j", plan[1])
        self.assertNotIn("j", plan[2]); self.assertLess(plan[1]["j"][0], 0)
        self.assertTrue(any("J-cut at 8.0 s" in x and "skipped" in x and "L-cut at 4.0 s" in x for x in w), w)

    def test_jcut_and_lcut_asked_for_one_join_are_both_dropped(self):
        plan, w = lplan(), []
        j, l = jcut.same_join(plan, [[3.5, "first"], [20.0]], [[3.2]], w)
        self.assertEqual((j, l), ([[20.0]], []))
        self.assertTrue(any("jcut at 3.50 s and lcut at 3.20 s skipped" in x and "keep one" in x for x in w), w)
        w = []
        self.assertEqual(jcut.same_join(plan, [[3.5]], [], w), ([[3.5]], [])); self.assertEqual(w, [])

    def test_candidates(self):
        plan = lplan()
        got = jcut.candidates(plan, LSILENT, 30, CLOSED, kept=LKEPT, kind=jcut.LCUT)
        self.assertEqual([(n, t) for n, t, *_ in got], [(0, 3.0)])
        self.assertEqual(jcut.candidates(plan, LSILENT, 30, OPEN_UNTIL(4.0), kept=LKEPT, kind=jcut.LCUT), [])


class LCutDecide(unittest.TestCase):
    WS = Decide.WS
    MOUTH = staticmethod(lambda t0, t1, last=False: None)

    def test_lcut_key_and_candidates_in_edit_plan(self):
        jc, w = {}, []
        plan, _, _ = cuts.decide(self.WS, {"lcut": [[2.5]]}, 6.5, lang="pt", warnings=w, mouth=self.MOUTH, jcuts=jc)
        invariants(self, plan)
        self.assertLess(plan[1]["j"][0], 0); self.assertEqual(plan[1]["j"][1], "both")
        self.assertEqual([x[0] for x in jc["l_applied"]], [0])
        md = cuts.report(plan, [], [], 6.5, w, jcuts=jc, fps=30)
        self.assertIn("## L-cuts", md)
        jc = {}
        plan, _, _ = cuts.decide(self.WS, {}, 6.5, lang="pt", mouth=self.MOUTH, jcuts=jc)
        self.assertEqual([c[0] for c in jc["l_candidates"]], [0])
        self.assertIn("## L-cut candidates", cuts.report(plan, [], [], 6.5, jcuts=jc, fps=30))

    def test_jcut_and_lcut_on_the_same_join_take_neither(self):
        jc, w = {}, []
        plan, _, _ = cuts.decide(self.WS, {"jcut": [[2.5]], "lcut": [[2.5]]}, 6.5, lang="pt", warnings=w,
                                 mouth=self.MOUTH, jcuts=jc)
        self.assertNotIn("j", plan[1]); self.assertEqual((jc["applied"], jc["l_applied"]), ([], []))
        md = cuts.report(plan, [], [], 6.5, w, jcuts=jc, fps=30).split("## Warnings")[1]
        self.assertIn("one transition per join", md); self.assertIn("keep one of them in edit.json", md)

    def test_blur_reaches_the_footage_before_the_next_piece(self):
        plan, _, _ = cuts.decide(self.WS, {"lcut": [[2.5]], "blur": [[2.0, 6.0, 0, 0, 10, 10]]}, 6.5, lang="pt",
                                 mouth=self.MOUTH)
        invariants(self, plan)
        tl = timeline.Timeline(plan, 30)
        a, _ = tl.picture_extent(1)  # B's picture starts with the borrowed footage, before its own start
        self.assertLess(a, plan[1]["s"])
        self.assertEqual(tl.blur_in(a, 0.1), [[0.0, 0.1, 0, 0, 10, 10]])


class Marks(unittest.TestCase):
    def test_marks_print_the_picture_edit_point_of_each_split_edit(self):
        out = "\n".join(sfx.marks(lplan([-0.5, "both"]), 30))
        self.assertIn("L-cut: picture changes at 2.50s", out)
        self.assertIn("J-cut: picture changes at 3.50s", "\n".join(sfx.marks(lplan([0.5, "both"]), 30)))


def sidecar(clip):
    """The .json render.py writes next to a clip."""
    with open(clip[:-4] + ".json", encoding="utf-8") as f: return json.load(f)


@media.skip_without_ffmpeg
class RealRender(unittest.TestCase):
    """2 pieces with a J-cut: frames and samples exact, the picture edit point where the plan puts it."""

    @classmethod
    def setUpClass(cls):
        cls.rec = tempfile.mkdtemp()
        # red for 1.5 s, then blue: the picture shows which moment of the recording it comes from
        cls.video = media.recording(os.path.join(cls.rec, "g.mov"),
                                    video="color=c=red:s=320x240:r=30:d=1.5[a];color=c=blue:s=320x240:r=30:d=1.5[b];"
                                          "[a][b]concat=n=2:v=1:a=0")
        cls.preset = media.tiny_preset(os.path.join(cls.rec, "preset.json"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.rec)

    def setUp(self):
        self.d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.d)
        self.out = os.path.join(self.d, "out")

    def render(self, plan):
        with contextlib.redirect_stdout(io.StringIO()):
            return render.render_plan(plan, preset.load(self.preset), self.video, self.out)

    def pixel(self, t, x, y):
        r = ff.grab(os.path.join(self.out, "final.mov"), t, f"crop=2:2:{x}:{y}", (2, 2))
        return "red" if r[0] > r[2] else "blue"

    def test_slide_only_jcut(self):
        # A = 0.3-1.0 s (red), B = 2.0-2.7 s (blue); slide waits 0.4 s: from 0.7 to 1.1 s of the final video the
        # camera is already B (blue) and the slide still shows A's footage from 1.0-1.4 s (red)
        plan = [{"s": 0.3, "e": 1.0, "ev": [[0, 0.6, "Um."]]},
                {"s": 2.0, "e": 2.7, "ev": [[0.1, 0.6, "Dois."]], "j": [0.4, "slide"]}]
        r = self.render(plan)
        self.assertEqual((r.clips, r.jcuts, r.final is not None), (3, 1, True))
        final = os.path.join(self.out, "final.mov")
        self.assertEqual(ff.measure(final), (42, 42 * 1600))  # 21 + 21 frames; sound = picture
        fr = ff.frames(final)
        self.assertEqual(len({b.pts - a.pts for a, b in zip(fr, fr[1:])}), 1)  # constant frame rate
        cam, sl = (90, 50), (90, 180)
        self.assertEqual((self.pixel(0.9, *cam), self.pixel(0.9, *sl)), ("blue", "red"))
        self.assertEqual((self.pixel(1.2, *cam), self.pixel(1.2, *sl)), ("blue", "blue"))
        self.assertEqual(sidecar(r.files[1])["frames"], 12)

    def test_camera_only_lcut(self):
        # A = 0.3-1.0 s (red), B = 2.0-2.7 s (blue); the camera leads 0.4 s: from 0.3 to 0.7 s of the final video the
        # camera already shows B's footage from 1.6-2.0 s (blue) while the slide and the sound are still A (red)
        plan = [{"s": 0.3, "e": 1.0, "ev": [[0, 0.6, "Um."]]},
                {"s": 2.0, "e": 2.7, "ev": [[0.1, 0.6, "Dois."]], "j": [-0.4, "camera"]}]
        r = self.render(plan)
        self.assertEqual((r.clips, r.lcuts, r.final is not None), (3, 1, True))
        final = os.path.join(self.out, "final.mov")
        self.assertEqual(ff.measure(final), (42, 42 * 1600))  # 21 + 21 frames; sound = picture
        fr = ff.frames(final)
        self.assertEqual(len({b.pts - a.pts for a, b in zip(fr, fr[1:])}), 1)  # constant frame rate
        cam, sl = (90, 50), (90, 180)
        self.assertEqual((self.pixel(0.15, *cam), self.pixel(0.15, *sl)), ("red", "red"))
        self.assertEqual((self.pixel(0.5, *cam), self.pixel(0.5, *sl)), ("blue", "red"))
        self.assertEqual((self.pixel(0.85, *cam), self.pixel(0.85, *sl)), ("blue", "blue"))
        self.assertEqual(sidecar(r.files[1])["frames"], 12)

    def test_hard_cut_plan_renders_like_before(self):
        plan = [{"s": 0.3, "e": 1.0, "ev": [[0, 0.6, "Um."]]}, {"s": 2.0, "e": 2.7, "ev": [[0.1, 0.6, "Dois."]]}]
        r = self.render(plan)
        self.assertEqual((r.clips, r.final is not None), (2, True))
        self.assertEqual((self.pixel(0.6, 90, 50), self.pixel(0.75, 90, 50)), ("red", "blue"))


if __name__ == "__main__":
    unittest.main()
