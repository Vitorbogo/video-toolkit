"""cuts.decide: Parakeet words -> render.py's plan.json, with engine.py deciding the cuts. Caption text and line
breaks on their own: test_caption_text.py.

    bin/test tests.test_cuts
"""
import contextlib, io, json, os, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media
from vtk import cuts, timeline


def words(spec):
    """[(word, start, end), ...] -> transcript.json format"""
    return [{"w": w, "start": s, "end": e} for w, s, e in spec]


def text_of(plan):
    return " ".join(cuts.caption_texts(plan))


def invariants(tc, plan, fps=30.0):
    """What render.py expects from any plan.json: increasing pieces, no overlap, on the frame, at least 0.4 s long,
    and captions inside the piece, blur in recording time ("blur_rec", never the old piece-relative "blur")."""
    tc.assertTrue(plan, "empty plan")
    tl = timeline.Timeline(plan, fps)
    for k, c in enumerate(plan):
        d = c["e"] - c["s"]
        tc.assertGreaterEqual(c["s"], 0, c)
        tc.assertGreaterEqual(d, 0.4 - 1e-6, c)
        if k: tc.assertGreater(c["s"], plan[k - 1]["e"], (plan[k - 1], c))
        for t in (c["s"], c["e"]):
            tc.assertAlmostEqual(t * fps, round(t * fps), delta=1e-3, msg=f"{t} off the frame")
            tc.assertEqual(t, round(t, 6))
        for x0, x1, t in c["ev"]:
            tc.assertTrue(0 <= x0 < x1 <= d + 1e-6, (x0, x1, t, d))
        tc.assertLessEqual(c.get("z", 1), 1.2)
        tc.assertNotIn("blur", c)
        for b in c.get("blur_rec", []):
            tc.assertTrue(b[0] < b[1] and len(b) == 6, b)


def decide(tc, ws, edit=None, lang="pt", **kw):
    plan, removed, maybe = cuts.decide(ws, edit or {}, lang=lang, **kw)
    invariants(tc, plan, kw.get("fps", 30.0))
    return plan, removed, maybe


def phrase(text, t0=0.0, dur=0.3, gap=0.1):
    """Words of dur seconds with gap between them, from t0."""
    out, t = [], t0
    for w in text.split():
        out.append((w, round(t, 3), round(t + dur, 3))); t += dur + gap
    return out


def room(voice, n=600):
    """10 ms levels of a real recording: [(a, b, dB or None)] of sound (None: speech, -30 dB), room tone at -65 dB
    elsewhere. Digital silence between takes makes the noise floor -120 dB (teste, teste2): "floor + 6 dB" never
    finds where a voice ends."""
    lvl = lambda t: next(((-30.0 if l is None else l) for a, b, l in voice if a <= t < b), -65.0)
    return [lvl(k * 0.01) for k in range(n)]


PROBE = lambda p: cuts.ff.Probe(100, 100, 5.0, 60.0)  # no recording: a 5 s one


class Decide(unittest.TestCase):
    def test_article_stays_and_hesitation_leaves_video_and_captions(self):
        ws = words([("Estou", 0.0, 0.3), ("com", 0.4, 0.6), ("um", 0.7, 0.8), ("contrato.", 0.9, 1.4),
                    ("ééé", 1.6, 2.4), ("Quero", 2.6, 2.9), ("um", 3.0, 3.1), ("resumo.", 3.2, 3.8)])
        plan, removed, _ = decide(self, ws, total=4.5)
        self.assertEqual(text_of(plan), "Estou com um contrato. Quero um resumo.")
        # no bit of the "ééé" (1.6 to 2.4 s) may stay: the engine leaves the "breath" inside it
        for c in plan:
            self.assertFalse(c["s"] < 2.4 and c["e"] > 1.6, c)
        self.assertTrue(any("filler" in r[2] and "ééé" in r[3] for r in removed), removed)

    def test_fixed_caption_relative_to_the_piece_after_long_pause(self):
        ws = words([("Use", 0.0, 0.3), ("a", 0.4, 0.5), ("Ya.", 0.6, 1.0),
                    ("Ela", 5.0, 5.3), ("resume.", 5.4, 6.0)])
        plan, _, _ = decide(self, ws, {"replace": {"Ya": "IA"}}, total=6.5)
        self.assertEqual(len(plan), 2)  # the 4 s pause becomes a cut
        second = plan[1]
        self.assertEqual([t for _, _, t in plan[0]["ev"]], ["Use a IA."])
        x0, x1, t = second["ev"][0]
        self.assertEqual(t, "Ela resume.")
        self.assertAlmostEqual(second["s"] + x0, 5.0, delta=0.01)
        self.assertAlmostEqual(second["s"] + x1, 6.0, delta=0.01)

    def test_sentence_crossing_a_cut_stays_whole_on_both_sides(self):
        # the "ééé" mid-sentence becomes a cut: "Hoje" alone in the 1st piece would be an orphan caption
        ws = words(phrase("Bom dia.", 0.0) + [("Hoje", 1.2, 1.5), ("ééé", 1.8, 2.6)] + phrase("o contrato tem três cláusulas.", 2.9))
        plan, _, _ = decide(self, ws, total=5.5)
        self.assertEqual(len(plan), 2)
        self.assertEqual(plan[0]["ev"][-1][2], "Hoje o contrato tem três cláusulas.")
        self.assertEqual(plan[1]["ev"][0][:1] + plan[1]["ev"][0][2:], [0.0, "Hoje o contrato tem três cláusulas."])
        self.assertAlmostEqual(plan[0]["ev"][-1][1], plan[0]["e"] - plan[0]["s"], places=5)
        self.assertEqual(text_of(plan), "Bom dia. Hoje o contrato tem três cláusulas.")

    def test_edit_json_crutch_word_adds_to_the_pt_list(self):
        ws = words([("Isso", 0.0, 0.3), ("muda,", 0.4, 0.8), ("né,", 1.0, 1.3), ("sabe,", 1.5, 1.8), ("tudo.", 2.0, 2.4)])
        plan, _, _ = decide(self, ws, {"extra_fillers": ["sabe"]}, total=3.0)
        self.assertEqual(text_of(plan), "Isso muda, tudo.")

    def test_word_glued_to_filler_is_not_cut(self):
        # "Quero" starts 20 ms after the "ééé": less than a frame
        ws = words([("Contrato.", 0.0, 0.5), ("ééé", 0.6, 1.21), ("Quero", 1.23, 1.5), ("resumo.", 1.6, 2.0)])
        plan, removed, _ = decide(self, ws, total=2.5)
        self.assertEqual(text_of(plan), "Contrato. Quero resumo.")
        quero = next(c for c in plan if "Quero" in " ".join(t for _, _, t in c["ev"]))
        self.assertLessEqual(quero["s"], 1.23 - cuts.PRE_ROLL + 1e-6)  # the skill's pre-roll before the word

    def test_filler_glued_on_both_sides_comes_back_to_captions(self):
        # cutting the "hum" would leave a jump cut under 0.12 s: no cut, and the caption shows what is heard
        ws = words([("Isso", 0.0, 0.4), ("é", 0.45, 0.6), ("hum", 0.62, 0.74), ("bom.", 0.76, 1.2)])
        plan, _, _ = decide(self, ws, total=1.6)
        self.assertEqual(len(plan), 1)
        self.assertEqual(text_of(plan), "Isso é hum bom.")

    def test_capital_after_removed_opening(self):
        ws = words(phrase("Isso é bom.", 0.0) + phrase("Então, quando você fala isso.", 1.5))
        plan, removed, _ = decide(self, ws, total=4.5)
        self.assertEqual(text_of(plan), "Isso é bom. Quando você fala isso.")

    def test_capital_at_start_after_manual_cut(self):
        ws = words(phrase("Bom dia. vamos lá.", 0.0))
        plan, _, _ = decide(self, ws, {"cut": [[0.0, 0.75]]}, total=2.5)
        self.assertEqual(text_of(plan), "Vamos lá.")

    def test_keep_keeps_what_the_skill_would_remove(self):
        ws = words(phrase("Isso muda, né, tudo."))
        plan, _, _ = decide(self, ws, {"keep": [[0.8, 1.1]]}, total=2.5)
        self.assertEqual(text_of(plan), "Isso muda, né, tudo.")

    def test_keep_takes_a_note_like_cut_and_trim(self):
        ws = words(phrase("Isso muda, né, tudo."))
        plan, _, _ = decide(self, ws, {"keep": [[0.8, 1.1, "the author's crutch word, on purpose"]]}, total=2.5)
        self.assertEqual(text_of(plan), "Isso muda, né, tudo.")
        # a kept range in a gap (a silent demo) with a note too
        ws = words(phrase("Olha isso.", 0.0) + phrase("Pronto, funcionou.", 6.0))
        plan, _, _ = decide(self, ws, {"keep": [[2.0, 4.0, "silent demo"]]}, total=8.0)
        self.assertTrue(any(c["s"] <= 2.0 + 1e-6 and c["e"] >= 4.0 - 1e-6 for c in plan), plan)

    def test_manual_cut(self):
        ws = words(phrase("Primeiro isso.", 0.0) + phrase("Frase abandonada que.", 1.5) + phrase("Depois aquilo.", 3.5))
        plan, removed, _ = decide(self, ws, {"cut": [[1.5, 2.6, "abandonada"]]}, total=5.0)
        self.assertEqual(text_of(plan), "Primeiro isso. Depois aquilo.")
        self.assertTrue(any("cut by hand" in r[2] and r[3] == "Frase abandonada que." for r in removed), removed)

    def test_manual_cut_without_words_warns(self):
        warnings = []
        ws = words(phrase("Primeiro isso.", 0.0) + phrase("Depois aquilo.", 3.5))
        decide(self, ws, {"cut": [[1.5, 2.6]]}, total=5.0, warnings=warnings)
        self.assertTrue(any("cut 1.5-2.6" in a and "trim" in a for a in warnings), warnings)

    def test_stutter(self):
        ws = words([("Isso", 0.0, 0.3), ("é", 0.5, 0.65), ("é", 0.85, 1.0), ("importante.", 1.1, 1.7)])
        plan, removed, _ = decide(self, ws, total=2.2)
        self.assertEqual(text_of(plan), "Isso é importante.")
        self.assertTrue(any("stutter" in r[2] for r in removed), removed)

    def test_retake_and_possible_retake(self):
        # unfinished sentence restarted right after: the skill cuts it on its own
        ws = words(phrase("O contrato tem", 0.0) + phrase("O contrato tem três cláusulas.", 2.0))
        plan, removed, _ = decide(self, ws, total=4.5)
        self.assertEqual(text_of(plan), "O contrato tem três cláusulas.")
        self.assertTrue(any("retake" in r[2] for r in removed), removed)
        # complete sentence repeated: only suggested; leaves the report when a manual cut removes the first one
        ws = words(phrase("O contrato tem duas.", 0.0) + phrase("O contrato tem três cláusulas.", 2.0))
        _, _, maybe = decide(self, ws, total=4.5)
        self.assertEqual(len(maybe), 1)
        plan, removed, maybe = decide(self, ws, {"cut": [[0.0, 1.5]]}, total=4.5)
        self.assertEqual(maybe, [])
        self.assertNotIn("Possible retakes", cuts.report(plan, removed, maybe, 4.5, fps=30))

    def test_trim_removes_range_without_words_and_warns_on_words(self):
        # 0.45 s pause inside the sentence: the skill keeps it; trim removes it
        ws = words([("Um", 0.0, 0.4), ("dois", 0.5, 0.9), ("três", 1.35, 1.8), ("quatro.", 1.9, 2.4)])
        plan, removed, _ = decide(self, ws, total=3.0)
        self.assertEqual(len(plan), 1)
        warnings = []
        plan, removed, _ = decide(self, ws, {"trim": [[0.95, 1.25, "breath"]]}, total=3.0, warnings=warnings)
        self.assertEqual(len(plan), 2)
        self.assertAlmostEqual(plan[0]["e"], 0.95, delta=1 / 30)
        self.assertAlmostEqual(plan[1]["s"], 1.25, delta=1 / 30)
        self.assertTrue(any("trim" in r[2] for r in removed), removed)
        self.assertEqual(text_of(plan), "Um dois três quatro.")
        self.assertEqual(warnings, [])
        decide(self, ws, {"trim": [[0.95, 1.5]]}, total=3.0, warnings=warnings)
        self.assertTrue(any("três" in a for a in warnings), warnings)

    def test_intro_keeps_the_raw_opening_before_the_first_word(self):
        # 3 s with no speech before the first word (author sitting down): the engine drops it; "intro" keeps it
        ws = words(phrase("Bom, vamos começar agora.", t0=3.0))
        plan, _, _ = decide(self, ws, total=6.0)
        self.assertGreater(plan[0]["s"], 2.5)
        plan, removed, _ = decide(self, ws, {"intro": 1.0}, total=6.0)
        self.assertAlmostEqual(plan[0]["s"], 1.0, delta=1e-6)
        self.assertEqual(text_of(plan), "Bom, vamos começar agora.")
        self.assertAlmostEqual(plan[0]["ev"][0][0], 2.0, delta=0.05)  # caption still on the first word
        self.assertTrue(all(r[1] <= 1.0 + 1e-6 for r in removed if r[0] < 1.0), removed)
        warnings = []
        decide(self, ws, {"intro": 4.0}, total=6.0, warnings=warnings)
        self.assertTrue(any("intro" in a for a in warnings), warnings)

    def test_outro_keeps_speech_the_transcript_missed_at_the_end(self):
        ws = words(phrase("Bom, vamos começar agora.", t0=1.0))  # last word ends at 2.5
        plan, _, _ = decide(self, ws, total=6.0)
        self.assertLess(plan[-1]["e"], 3.0)
        plan, _, _ = decide(self, ws, {"outro": 4.2}, total=6.0)
        self.assertAlmostEqual(plan[-1]["e"], 4.2, delta=1e-6)
        plan, _, _ = decide(self, ws, {"outro": 9.0}, total=6.0)
        self.assertAlmostEqual(plan[-1]["e"], 6.0, delta=1e-6)  # never past the recording
        warnings = []
        decide(self, ws, {"outro": 2.0}, total=6.0, warnings=warnings)
        self.assertTrue(any("outro" in a for a in warnings), warnings)

    def test_zoom_from_edit_json(self):
        ws = words(phrase("Primeira frase.", 0.0) + phrase("Segunda frase.", 4.0) + phrase("Terceira frase.", 8.0))
        plan, _, _ = decide(self, ws, {"zoom": [[4.3, 1.15], [8.2, 1.5]]}, total=10.0)
        self.assertEqual([c.get("z", 1) for c in plan], [1, 1.15, 1.2])
        plan, _, _ = decide(self, ws, {"zoom": [[4.3, 1]]}, total=10.0, zoom=1.1)
        self.assertEqual([c.get("z", 1) for c in plan], [1, 1, 1])
        # --zoom's are marked as the engine's (a punch-in replaces them); the author's "zoom" over one is the author's
        plan, _, _ = decide(self, ws, {"zoom": [[8.2, 1.15]]}, total=10.0, zoom=1.1)
        self.assertEqual([(c.get("z", 1), c.get(cuts.punch.AUTO)) for c in plan], [(1, None), (1.1, True), (1.15, None)])

    def test_blur_stays_in_recording_time_on_one_piece(self):
        ws = words(phrase("Primeira frase.", 0.0) + phrase("Segunda frase.", 4.0) + phrase("Terceira frase.", 8.0))
        plan, _, _ = decide(self, ws, {"blur": [[0.5, 4.3, 10, 20, 300, 400, "sidebar"]]}, total=10.0)
        a, b, c = plan
        self.assertEqual(a["blur_rec"], [[0.5, 4.3, 10, 20, 300, 400]])  # unclipped, as edit.json has it
        self.assertNotIn("blur_rec", b); self.assertNotIn("blur_rec", c)
        tl = timeline.Timeline(plan, 30.0)
        self.assertEqual(tl.blur_in(b["s"], 1.0), [[0.0, round(4.3 - b["s"], 3), 10, 20, 300, 400]])
        self.assertEqual(tl.blur_in(c["s"], 1.0), [])

    def test_blur_in_removed_footage_is_kept_for_a_later_split_edit(self):
        ws = words(phrase("Primeira frase.", 0.0) + phrase("Segunda frase.", 4.0))
        w = []
        plan, _, _ = decide(self, ws, {"blur": [[2.5, 2.7, 0, 0, 10, 10]]}, total=6.0, warnings=w)
        self.assertTrue(any("blur 2.5-2.7" in x for x in w), w)
        self.assertEqual(sum(len(c.get("blur_rec", [])) for c in plan), 1)

    def test_report_adds_up_the_real_ranges(self):
        ws = words(phrase("Bom dia.", 1.0) + [("ééé", 2.0, 2.6)] + phrase("Hoje tem contrato.", 2.9)
                   + phrase("Agora outra coisa.", 7.0))
        plan, removed, maybe = decide(self, ws, total=10.0)
        gaps = [(0.0, plan[0]["s"])] + [(p["e"], q["s"]) for p, q in zip(plan, plan[1:])] + [(plan[-1]["e"], 10.0)]
        self.assertEqual([(a, b) for a, b, *_ in removed], [(a, b) for a, b in gaps if b - a >= 0.05 - 1e-6])
        self.assertAlmostEqual(sum(b - a for a, b, *_ in removed) + sum(c["e"] - c["s"] for c in plan), 10.0, places=6)
        md = cuts.report(plan, removed, maybe, 10.0, fps=30)
        self.assertEqual(md.count("\n| "), len(removed) + 1)

    def test_a_removal_that_shows_as_0_0_s_is_no_row(self):
        # openings of 0.02 s and of one frame (teste2: the first piece at 0.033): nothing to review; 2 frames show
        ws = words(phrase("Um dois.", 0.1) + phrase("Três quatro.", 1.2))
        reason = [None] * len(ws)
        for s0 in (0.02, 1 / 30):
            rows = cuts.removals(ws, reason, [(s0, 1.0), (1.0 + 2 / 30, 2.0)], 2.01, fps=30.0)
            self.assertEqual([(round(a, 3), round(b, 3)) for a, b, *_ in rows], [(1.0, round(1 + 2 / 30, 3))])
            self.assertNotIn(" 0.0 s |", cuts.report([{"s": s0, "e": 2.0, "ev": []}], rows, [], 2.01, fps=30))

    def test_audio_energy_extends_the_edges(self):
        # the sound of "frase." lasts until 1.35 s, past Parakeet's end (1.2 s); "Outra" starts sounding 0.12 s earlier
        ws = words([("Uma", 0.3, 0.7), ("frase.", 0.8, 1.2), ("Outra", 4.0, 4.4), ("frase.", 4.5, 5.0)])
        voice = [(0.3, 1.35), (3.88, 5.0)]
        db = [-20.0 if any(a <= k * 0.01 < b for a, b in voice) else -70.0 for k in range(600)]
        without, _, _ = decide(self, ws, total=6.0)
        with_db, _, _ = decide(self, ws, total=6.0, db=db, floor=-70.0)
        self.assertGreater(with_db[0]["e"], 1.35 + 0.03)
        self.assertGreater(with_db[0]["e"], without[0]["e"])
        self.assertLess(with_db[1]["s"], without[1]["s"])
        self.assertLessEqual(with_db[1]["s"], 3.88 - 0.03)
        # high noise floor (everything below floor + 6 dB counts as silence): the edge goes back near Parakeet's
        high, _, _ = decide(self, ws, total=6.0, db=db, floor=-15.0)
        self.assertLess(high[0]["e"], with_db[0]["e"])


    def test_a_drawn_vowel_past_the_word_end_is_not_chopped(self):
        # "frase." is drawn: its voice (-40 dB, speech level) goes on 0.45 s past Parakeet's end (1.2 s)
        ws = words([("Uma", 0.3, 0.7), ("frase.", 0.8, 1.2), ("Outra", 4.0, 4.4), ("frase.", 4.5, 5.0)])
        db = room([(0.3, 1.2, None), (1.2, 1.65, -40.0), (4.0, 5.0, None)])
        plan, _, _ = decide(self, ws, total=6.0, db=db, floor=-120.0)
        self.assertGreaterEqual(plan[0]["e"], 1.65)
        self.assertLess(plan[0]["e"], 1.65 + 0.45)  # then the style's beat, not the whole pause
        # the last piece too: its end pads after the voice, not after the word
        db = room([(0.3, 1.2, None), (1.2, 1.65, -40.0), (4.0, 5.0, None), (5.0, 5.4, -42.0)])
        plan, _, _ = decide(self, ws, total=6.0, db=db, floor=-120.0)
        self.assertGreaterEqual(plan[-1]["e"], 5.4 + 0.3)

    def test_a_sound_that_never_fades_is_not_the_word(self):
        # sound at speech level that doesn't fade within FADE_CAP (a hum, an "ééé" glued to the word): the word ends
        # at Parakeet's end + 30 ms, not at the cap, so the piece doesn't keep 0.6 s of it
        from vtk import engine
        ws = words([("Uma", 0.3, 0.7), ("frase.", 0.8, 1.2), ("Outra", 4.0, 4.4), ("frase.", 4.5, 5.0)])
        db = room([(0.3, 1.2, None), (1.2, 3.5, -40.0), (4.0, 5.0, None)])
        self.assertAlmostEqual(engine.voice_ends(ws, [None] * 4, db, -120.0, 6.0)[1], 1.23)
        plan, _, _ = decide(self, ws, total=6.0, db=db, floor=-120.0)
        self.assertLessEqual(plan[0]["e"], 1.23 + 0.45 * 0.6 + 1 / 30)

    def test_a_drawn_vowel_then_a_hum_ends_where_the_voice_first_dips(self):
        # teste2 25.0: "não" drawn to 25.38, a breath-quiet dip, then a closed-lip hum: no quiet run inside the cap
        # (the hum fills it), but the word's voice did end at the dip; the word end + 30 ms would chop the vowel
        from vtk import engine
        ws = words([("Uma", 0.3, 0.7), ("frase.", 0.8, 1.2), ("Outra", 4.0, 4.4), ("frase.", 4.5, 5.0)])
        db = room([(0.3, 1.2, None), (1.2, 1.5, -40.0), (1.5, 1.55, -70.0), (1.55, 2.2, -30.0), (4.0, 5.0, None)])
        self.assertAlmostEqual(engine.voice_ends(ws, [None] * 4, db, -120.0, 6.0)[1], 1.5)

    def test_a_voice_that_runs_into_the_next_word_ends_at_it(self):
        # no quiet before the next word (pre-roll included): the voice runs on into it, as before the cap rule
        from vtk import engine
        ws = words([("Uma", 0.3, 0.7), ("frase", 0.8, 1.2), ("longa.", 1.5, 2.0)])
        db = room([(0.3, 1.2, None), (1.2, 1.5, -40.0), (1.5, 2.0, None)])
        self.assertAlmostEqual(engine.voice_ends(ws, [None] * 3, db, -120.0, 3.0)[1], 1.4)

    def test_a_glued_hum_past_the_cap_refuses_the_hold(self):
        # the hum (1.2-1.85) outlasts the cap: from the cap (1.8) only 0.05 s of it was left for spoken() to see and
        # the hold went through, the hum heard; measured from the word end + 30 ms it is found and the hold refused
        ws = words([("Uma", 0.3, 0.7), ("frase.", 0.8, 1.2), ("Outra", 4.0, 4.4), ("frase.", 4.5, 5.0)])
        db = room([(0.3, 1.2, None), (1.2, 1.85, -30.0), (4.0, 5.0, None)])
        w = []
        decide(self, ws, {"pause": [[2.0, 1.0]]}, total=6.0, db=db, floor=-120.0, warnings=w)
        self.assertTrue(any(x.startswith("pause at") and "refused" in x for x in w), w)

    def test_speech_level_and_voice_ends_once_on_one_word_set(self):
        # plan_spans, the J/L-cut context and stray() all read the same speech level and voice ends, measured once
        # on the words marked to stay (not the set exclude/finish leave after each pass)
        from vtk import engine
        ws = words(phrase("Primeira frase bem longa aqui.", 0.0) + phrase("Segunda e.", 2.5)
                   + phrase("Terceira frase longa aqui hoje.", 4.5))
        db = room([(0.0, 1.9, None), (2.5, 3.2, None), (3.4, 3.55, -32.0), (4.5, 6.5, None)], n=700)
        calls = {"speech_level": [], "voice_ends": []}
        real = {k: getattr(engine, k) for k in calls}
        def spy(k):
            return lambda *a, **kw: (calls[k].append(list(a[2] if k == "speech_level" else a[1])), real[k](*a, **kw))[1]
        with mock.patch.object(engine, "speech_level", spy("speech_level")), \
                mock.patch.object(engine, "voice_ends", spy("voice_ends")):
            decide(self, ws, {"cut": [[2.5, 3.2]]}, total=7.0, db=db, floor=-120.0, sounds=[], held=[],
                   jcuts={}, warnings=[])
        self.assertEqual(len(calls["speech_level"]), 1, calls["speech_level"])
        self.assertEqual(len(calls["voice_ends"]), 1)
        self.assertEqual(calls["speech_level"][0], calls["voice_ends"][0])

    def test_the_l_cut_measures_from_the_voice_end(self):
        # V (voice over the next picture) counts from where the voice fades, not from Parakeet's early word end
        ws = words(phrase("Primeira frase bem longa aqui hoje sim.", 0.0) + phrase("Segunda frase longa aqui.", 5.0))
        db = room([(0.0, 2.7, None), (2.7, 3.05, -40.0), (5.0, 6.5, None)], n=700)
        plan, _, _ = decide(self, ws, {"lcut": [[3.8, 0.25]]}, total=7.0, db=db, floor=-120.0,
                            mouth=lambda t0, t1, last=False: None)
        lead = -plan[1]["j"][0]
        self.assertLessEqual(lead, 0.25 + (plan[0]["e"] - 3.05) + 1 / 30 + 1e-6)

class Opening(unittest.TestCase):
    """edit-plan.md's "Opening": seconds to the first word and the first words, in final time (issue #91)."""

    def opening(self, md):
        return next(l for l in md.splitlines() if l.startswith("Opening:"))

    def test_intro_delays_the_first_word_and_warns(self):
        ws = words(phrase("Seu export trava em noventa e nove por cento.", t0=3.0))
        plan, removed, maybe = decide(self, ws, {"intro": 1.0}, total=8.0)
        md = cuts.report(plan, removed, maybe, 8.0, fps=30)
        self.assertIn("first word at 2.0 s", self.opening(md))
        self.assertIn("\"Seu export trava", self.opening(md))
        self.assertIn("first word at 2.0 s: above 0.5 s", md.split("## Warnings")[1])

    def test_a_long_video_reports_the_opening_without_the_warning(self):
        # kind "long" (a horizontal YouTube video): no feed autoplays it, so the 0.5 s rule is a Shorts one
        ws = words(phrase("Seu export trava em noventa e nove por cento.", t0=3.0))
        plan, removed, maybe = decide(self, ws, {"intro": 1.0}, total=8.0)
        md = cuts.report(plan, removed, maybe, 8.0, fps=30, kind="long")
        self.assertIn("first word at 2.0 s", self.opening(md))
        self.assertIn("\"Seu export trava", self.opening(md))
        self.assertNotIn("above 0.5 s", md)
        self.assertNotIn("## Warnings", md)

    def test_without_intro_the_engine_opens_on_the_word(self):
        ws = words(phrase("Seu export trava em noventa e nove por cento.", t0=3.0))
        plan, removed, maybe = decide(self, ws, total=8.0)
        md = cuts.report(plan, removed, maybe, 8.0, fps=30)
        self.assertIn("first word at 0.3 s", self.opening(md))  # the style's beat (engine "mid")
        self.assertNotIn("first word at 0.3 s:", md)  # no opening warning

    def test_first_piece_starting_mid_silence(self):
        # a "keep" from 2.2 s holds 0.8 s of the silence before the first word (3.0 s)
        ws = words(phrase("Seu export trava em noventa e nove por cento.", t0=3.0))
        plan, removed, maybe = decide(self, ws, {"intro": 2.2}, total=8.0)
        md = cuts.report(plan, removed, maybe, 8.0, fps=30)
        self.assertIn("first word at 0.8 s", self.opening(md))
        self.assertIn("first word at 0.8 s: above 0.5 s", md)

    def test_a_cut_opening_measures_the_words_left(self):
        # the preamble is cut by hand: the video opens on the symptom, the time counted from it
        ws = words(phrase("Hoje eu vou mostrar.", t0=1.0) + phrase("Seu export trava.", t0=4.0))
        plan, removed, maybe = decide(self, ws, {"cut": [[0.9, 2.6]]}, total=7.0)
        line = self.opening(cuts.report(plan, removed, maybe, 7.0, fps=30))
        self.assertIn("first word at 0.3 s", line)
        self.assertIn("\"Seu export trava.\"", line)
        self.assertNotIn("Hoje", line)

    def test_a_jcut_on_the_first_join_counts_the_voice_not_the_picture(self):
        # a silent first piece (1 s), then a J-cut: the voice of piece 1 is heard at the join, 0.5 s before its picture
        plan = [{"s": 0.0, "e": 1.0, "ev": [], "wt": []},
                {"s": 3.0, "e": 5.0, "ev": [[0.0, 1.0, "Seu export trava."]], "wt": [[0.0, 0.3, 0.6]],
                 "j": [0.5, "both"]}]
        self.assertEqual(cuts.opening(plan, 30), (1.0, "Seu export trava."))

    def test_first_words_are_the_first_two_seconds_of_captions(self):
        plan = [{"s": 0.0, "e": 6.0, "wt": [],
                 "ev": [[0.1, 1.0, "Um dois"], [1.0, 2.0, "três quatro"], [2.2, 3.0, "cinco"]]}]
        self.assertEqual(cuts.opening(plan, 30), (0.1, "Um dois três quatro"))
        self.assertIsNone(cuts.opening([{"s": 0.0, "e": 2.0, "ev": []}], 30))


class MaxDuration(unittest.TestCase):
    """edit-plan.md warns when the final video runs past the author's max duration (issue #92): edit.json's
    "max_duration" (the skill writes it from profile/), else the neutral 60 s; the warning names the source."""

    def md(self, seconds, max_duration=None):
        plan = [{"s": 0.0, "e": seconds, "ev": [[0.1, 1.0, "Oi."]], "wt": [[0.1]]}]
        return cuts.report(plan, [], [], seconds, fps=30, max_duration=max_duration)

    def test_without_the_key_the_default_is_60_s(self):
        md = self.md(61.0)
        self.assertIn("61 s long: above the 60 s target (default", md.split("## Warnings")[1])
        self.assertNotIn("## Warnings", self.md(59.0))

    def test_the_edit_json_value_wins(self):
        md = self.md(50.0, max_duration=45)
        self.assertIn("50 s long: above the 45 s target (\"max_duration\" in edit.json", md.split("## Warnings")[1])
        self.assertNotIn("## Warnings", self.md(61.0, max_duration=90))

    def test_a_long_video_has_no_default_target(self):
        # kind "long": the 60 s rule is the Shorts feed's; only an edit.json "max_duration" sets a target
        plan = [{"s": 0.0, "e": 600.0, "ev": [[0.1, 1.0, "Oi."]], "wt": [[0.1]]}]
        self.assertNotIn("## Warnings", cuts.report(plan, [], [], 600.0, fps=30, kind="long"))
        md = cuts.report(plan, [], [], 600.0, fps=30, kind="long", max_duration=540)
        self.assertIn("600 s long: above the 540 s target (\"max_duration\" in edit.json", md.split("## Warnings")[1])

    def test_only_a_number_of_seconds_above_0_is_a_max_duration(self):
        for good in (None, 45, 90.5):
            self.assertEqual(cuts.check_max_duration(good), good)
        for bad in (0, -5, True, "60", [60]):
            with self.assertRaisesRegex(ValueError, "must be a number of seconds above 0"):
                cuts.check_max_duration(bad)

    def test_a_short_is_the_default_kind(self):
        self.assertEqual(self.md(61.0), cuts.report([{"s": 0.0, "e": 61.0, "ev": [[0.1, 1.0, "Oi."]], "wt": [[0.1]]}],
                                                    [], [], 61.0, fps=30, kind="short"))

    def test_exactly_at_the_limit_is_no_warning(self):
        self.assertNotIn("## Warnings", self.md(60.0))
        self.assertNotIn("## Warnings", self.md(45.0, max_duration=45))


class English(unittest.TestCase):
    def test_um_is_a_filler_in_english_and_an_article_in_portuguese(self):
        en = words([("I", 0.0, 0.2), ("have", 0.3, 0.6), ("a", 0.7, 0.8), ("contract.", 0.9, 1.4),
                    ("Um", 1.6, 2.2), ("I", 2.4, 2.5), ("want", 2.6, 2.9), ("a", 3.0, 3.1), ("summary.", 3.2, 3.8)])
        plan, removed, _ = decide(self, en, total=4.5, lang="en")
        self.assertEqual(text_of(plan), "I have a contract. I want a summary.")
        self.assertTrue(any("filler" in r[2] and "Um" in r[3] for r in removed), removed)
        pt = words([("Estou", 0.0, 0.3), ("com", 0.4, 0.6), ("um", 0.7, 0.8), ("contrato.", 0.9, 1.4)])
        plan, _, _ = decide(self, pt, total=2.0, lang="pt")
        self.assertEqual(text_of(plan), "Estou com um contrato.")

    def test_portuguese_hesitation_is_not_cut_in_english(self):
        ws = words(phrase("This is, né, important."))
        self.assertEqual(text_of(decide(self, ws, total=2.5, lang="en")[0]), "This is, né, important.")
        self.assertEqual(text_of(decide(self, ws, total=2.5, lang="pt")[0]), "This is, important.")

    def test_edit_json_fillers_add_to_the_english_list(self):
        ws = words(phrase("It is, like, really, basically, done."))
        plan, _, _ = decide(self, ws, {"extra_fillers": ["like"]}, total=3.0, lang="en")
        self.assertEqual(text_of(plan), "It is, really, done.")


class Language(unittest.TestCase):
    T_PT = {"words": words(phrase("Hoje eu quero mostrar para vocês como isso é feito."))}
    T_EN = {"words": words(phrase("Today I want to show you how this is done and why it is free."))}

    def test_resolve_lang_exits_with_the_lang_message(self):
        # the resolution order is tested in test_lang.py (lang.resolve)
        self.assertEqual(cuts.resolve_lang({"lang": "pt"}, self.T_EN), ("pt", "edit.json"))
        with self.assertRaises(SystemExit) as e:
            cuts.resolve_lang({"lang": "es"}, self.T_PT)
        self.assertTrue(str(e.exception).startswith("cuts: language 'es' (from edit.json) is not supported"))

    def test_report_shows_the_language(self):
        plan, removed, maybe = decide(self, self.T_EN["words"], total=6.0, lang="en")
        md = cuts.report(plan, removed, maybe, 6.0, lang=("en", "transcript.json"), fps=30)
        self.assertIn("Language: en (transcript.json)", md)
        self.assertIn("presets/fillers-en.json", md)


class Cli(unittest.TestCase):
    def test_force_keeps_bak_and_uses_edit_and_transcript_from_folder(self):
        with tempfile.TemporaryDirectory() as d:
            v = os.path.join(d, "videos", "x"); os.makedirs(v)
            ws = words(phrase("Primeiro isso.", 0.0) + phrase("Frase abandonada.", 1.5) + phrase("Depois aquilo.", 3.5))
            for f, data in (("transcript.json", {"clock": "pts", "words": ws}), ("edit.json", {"cut": [[1.5, 2.6]]}),
                            ("plan.json", ["revisado"])):
                with open(os.path.join(v, f), "w", encoding="utf-8") as fh: json.dump(data, fh)
            stubs = dict(check_tools=lambda: None,
                         audio_energy=lambda p: ([], -60.0), visual_events=lambda p: ([], []))
            argv = ["cuts.py", "--video", "v.mov", "--name", "x"]
            with open(os.devnull, "w") as nul, mock.patch.object(cuts.workspace, "VIDEOS", os.path.join(d, "videos")), \
                    mock.patch.multiple(cuts.ev, **stubs), mock.patch.object(cuts.ff, "probe", PROBE), mock.patch("sys.stdout", new=nul):
                with mock.patch.object(sys, "argv", argv), self.assertRaises(SystemExit):
                    cuts.main()  # without --force it doesn't overwrite
                with mock.patch.object(sys, "argv", argv + ["--force"]):
                    cuts.main()
            def read(f):
                with open(os.path.join(v, f), encoding="utf-8") as fh: return fh.read()
            self.assertEqual(json.loads(read("plan.json.bak")), ["revisado"])
            plan = json.loads(read("plan.json"))
            invariants(self, plan)
            self.assertEqual(text_of(plan), "Primeiro isso. Depois aquilo.")
            self.assertIn("cut by hand", read("edit-plan.md"))
            self.assertIn("Language: pt (detected from the transcript", read("edit-plan.md"))

    def test_english_transcript_and_lang_in_edit_json(self):
        with tempfile.TemporaryDirectory() as d:
            v = os.path.join(d, "videos", "x"); os.makedirs(v)
            ws = words(phrase("Today I want, um, to show you how it works.", 0.0))
            with open(os.path.join(v, "transcript.json"), "w", encoding="utf-8") as fh:
                json.dump({"clock": "pts", "lang": "en", "words": ws}, fh)
            stubs = dict(check_tools=lambda: None,
                         audio_energy=lambda p: ([], -60.0), visual_events=lambda p: ([], []))
            argv = ["cuts.py", "--video", "v.mov", "--name", "x", "--no-scenes"]
            out = io.StringIO()
            with mock.patch.object(cuts.workspace, "VIDEOS", os.path.join(d, "videos")), mock.patch.multiple(cuts.ev, **stubs), mock.patch.object(cuts.ff, "probe", PROBE), mock.patch("sys.stdout", new=out):
                with mock.patch.object(sys, "argv", argv):
                    cuts.main()
                self.assertIn("language: en (transcript.json)", out.getvalue())
                with open(os.path.join(v, "plan.json"), encoding="utf-8") as fh:
                    self.assertEqual(text_of(json.load(fh)), "Today I want, to show you how it works.")
                with open(os.path.join(v, "edit.json"), "w", encoding="utf-8") as fh:
                    json.dump({"lang": "pt"}, fh)
                with mock.patch.object(sys, "argv", argv + ["--force"]):
                    cuts.main()
                with open(os.path.join(v, "edit-plan.md"), encoding="utf-8") as fh:
                    self.assertIn("Language: pt (edit.json)", fh.read())

    def plan_md(self, d, edit, preset_json=None, argv=(), probe=PROBE):
        """cuts.main on a 5 s recording whose words say "Primeiro isso." at 0 s and "Depois aquilo." at 3.5 s (the
        silence between cut): edit-plan.md, or SystemExit."""
        v = os.path.join(d, "videos", "x"); os.makedirs(v, exist_ok=True)
        ws = words(phrase("Primeiro isso.", 0.0) + phrase("Depois aquilo.", 3.5))
        files = {"transcript.json": {"clock": "pts", "lang": "pt", "words": ws}, "edit.json": edit}
        if preset_json: files["preset.json"] = preset_json
        for f, data in files.items():
            with open(os.path.join(v, f), "w", encoding="utf-8") as fh: json.dump(data, fh)
        stubs = dict(check_tools=lambda: None, audio_energy=lambda p: ([], -60.0), visual_events=lambda p: ([], []))
        with mock.patch.object(cuts.workspace, "VIDEOS", os.path.join(d, "videos")), \
                mock.patch.multiple(cuts.ev, **stubs), mock.patch.object(cuts.ff, "probe", probe), \
                mock.patch("sys.stdout", new=io.StringIO()), \
                mock.patch.object(sys, "argv", ["cuts.py", "--video", "v.mov", "--name", "x", "--force", *argv]):
            cuts.main()
        with open(os.path.join(v, "edit-plan.md"), encoding="utf-8") as fh: return fh.read()

    def test_shots_are_placed_in_edit_plan_md(self):
        apart = {"base": "presets/youtube-horizontal.json", "canvas": {"fps": 30},  # the screen leaves the camera out
                 "source": media.shipped_source("youtube-horizontal", 1920, 1080, apart=True)}
        shots = [{"from": 0.2, "to": 1.0, "view": "camera"}, {"from": 3.6, "to": 3.8, "view": "screen"},
                 {"from": 1.7, "to": 2.9, "view": "screen"}]
        with tempfile.TemporaryDirectory() as d:
            md = self.plan_md(d, {"shots": shots}, apart)
        section = md.split("## Shots")[1].split("\n## ")[0]
        self.assertIn("- shot 0.2-1 s camera: 0.00 s to", section)  # 0.2 s from the start: moved onto it
        self.assertIn("- shot 1.7-2.9 s screen: not in the video (cut away", section)  # the silence cut
        self.assertIn("- shot 3.6-3.8 s screen: not in the video (too short: 0.20 s", section)

    def test_shots_are_refused_before_the_plan(self):
        shipped = {"base": "presets/youtube-horizontal.json", "canvas": {"fps": 30}}
        for preset_json, shots, why in (
                (shipped, [{"from": 1, "to": 2, "view": "screen"}], "camera window is inside the screen crop"),
                (shipped, [{"from": 1, "to": 3, "view": "camera"}, {"from": 2, "to": 4, "view": "pip"}], "overlap"),
                (shipped, [{"from": 4, "to": 6, "view": "camera"}], "past the recording"),
                (shipped, [{"from": 1, "to": 2, "view": "side"}], "\"view\" must be one of"),
                (None, [{"from": 1, "to": 2, "view": "camera"}], "no views")):
            with self.subTest(why), tempfile.TemporaryDirectory() as d, self.assertRaises(SystemExit) as e:
                self.plan_md(d, {"shots": shots}, preset_json)
            self.assertIn(why, str(e.exception.code))
            self.assertFalse(os.path.exists(os.path.join(d, "videos", "x", "plan.json")))

    def test_a_bad_punch_is_refused_before_the_plan(self):
        for bad in (True, [{"at": 1, "scale": 1.5}]):
            with self.subTest(bad), tempfile.TemporaryDirectory() as d, self.assertRaises(SystemExit) as e:
                self.plan_md(d, {"punch": bad})
            self.assertIn("\"punch\"", str(e.exception.code))
            self.assertFalse(os.path.exists(os.path.join(d, "videos", "x", "plan.json")))

    def test_the_punch_in_is_listed_in_edit_plan_md(self):
        camera = {"base": "presets/camera-vertical.json"}
        section = lambda md: md.split("## Punch-in")[1].split("\n## ")[0] if "## Punch-in" in md else None
        cases = (({}, camera, "- punch-in: 1 of 1 camera joins alternate 1x / 1.15x"),
                 ({"level": 1}, camera, "- punch-in: skipped: level 1 (cuts); from level 2 (basic)"),
                 ({"punch": False}, camera, "- punch-in: off (edit.json \"punch\": false)"),
                 ({"punch": [{"at": 4.0, "punch": False}]}, None,  # the vertical screen + camera layout: no camera full
                  "- punch at 4 s: refused, no clip of this video shows the camera full canvas"))
        for edit, preset_json, line in cases:
            with self.subTest(edit), tempfile.TemporaryDirectory() as d:
                self.assertIn(line, section(self.plan_md(d, edit, preset_json)))
        with tempfile.TemporaryDirectory() as d:  # no camera-full clip, nothing asked: no section
            self.assertIsNone(section(self.plan_md(d, {})))

    def test_zoom_is_refused_where_the_punch_in_runs(self):
        camera = {"base": "presets/camera-vertical.json"}
        plan = lambda d: cuts.workspace.load(os.path.join(d, "videos", "x", "plan.json"))
        with tempfile.TemporaryDirectory() as d:
            md = self.plan_md(d, {}, camera, argv=["--zoom"])
            self.assertIn("- cuts.py --zoom refused: the punch-in already changes the camera's framing at each join",
                          md.split("## Punch-in")[1])
            self.assertFalse(any("z" in c for c in plan(d)))
        for edit, preset_json in (({"punch": False}, camera), ({"level": 1}, camera), ({}, None)):
            with self.subTest(edit), tempfile.TemporaryDirectory() as d:
                self.assertNotIn("--zoom refused", self.plan_md(d, edit, preset_json, argv=["--zoom"]))
                self.assertEqual([(c.get("z"), c.get(cuts.punch.AUTO)) for c in plan(d)], [(None, None), (1.1, True)])

    def test_resolution_is_refused_before_the_plan(self):
        horizontal = {"base": "presets/youtube-horizontal.json", "canvas": {"fps": 30}}
        uhd = lambda p: cuts.ff.Probe(3840, 2160, 5.0, 60.0)
        for preset_json, probe, why in (
                (horizontal, PROBE, "this one is 100x100"),  # a recording under 4K
                (None, uhd, "16:9 (horizontal) video")):  # the default vertical preset
            with self.subTest(why), tempfile.TemporaryDirectory() as d, self.assertRaises(SystemExit) as e:
                self.plan_md(d, {"resolution": "4k"}, preset_json, probe=probe)
            self.assertIn(why, str(e.exception.code))
            self.assertFalse(os.path.exists(os.path.join(d, "videos", "x", "plan.json")))
        with tempfile.TemporaryDirectory() as d:  # a 4K recording on a horizontal preset goes on
            self.assertIn("Language:", self.plan_md(d, {"resolution": "4k"}, horizontal, probe=uhd))

    def test_without_shots_edit_plan_md_has_no_shots_section(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertNotIn("## Shots", self.plan_md(d, {}))
        with tempfile.TemporaryDirectory() as d:
            self.assertNotIn("## Shots", self.plan_md(d, {}, {"base": "presets/youtube-horizontal.json",
                                                          "canvas": {"fps": 30}}))

    def test_a_name_with_separators_is_a_usage_error_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            vids = os.path.join(d, "videos"); os.makedirs(vids)
            err = io.StringIO()
            with mock.patch.object(cuts.workspace, "VIDEOS", vids), contextlib.redirect_stderr(err), \
                    mock.patch.object(sys, "argv", ["cuts.py", "--video", "v.mov", "--name", "../x"]), \
                    self.assertRaises(SystemExit):
                cuts.main()
            self.assertIn("--name", err.getvalue())
            self.assertEqual(os.listdir(d), ["videos"])

    def test_a_mistyped_name_lists_the_existing_folders_and_creates_none(self):
        with tempfile.TemporaryDirectory() as d:
            vids = os.path.join(d, "videos"); os.makedirs(os.path.join(vids, "real"))
            with mock.patch.object(cuts.workspace, "VIDEOS", vids), \
                    mock.patch.object(sys, "argv", ["cuts.py", "--video", "v.mov", "--name", "rael"]), \
                    self.assertRaises(SystemExit) as e:
                cuts.main()
            self.assertIn("rael/ doesn't exist (existing: real)", str(e.exception.code))
            self.assertEqual(os.listdir(vids), ["real"])

    def test_a_transcript_from_elsewhere_starts_a_new_folder(self):
        with tempfile.TemporaryDirectory() as d:
            vids = os.path.join(d, "videos"); os.makedirs(vids)
            tp = os.path.join(d, "t.json")
            with open(tp, "w", encoding="utf-8") as fh:
                json.dump({"clock": "pts", "lang": "pt", "words": words(phrase("Primeiro isso.", 0.0))}, fh)
            stubs = dict(check_tools=lambda: None,
                         audio_energy=lambda p: ([], -60.0), visual_events=lambda p: ([], []))
            argv = ["cuts.py", "--video", "v.mov", "--name", "new", "--transcript", tp, "--no-scenes"]
            with mock.patch.object(cuts.workspace, "VIDEOS", vids), mock.patch.multiple(cuts.ev, **stubs), \
                    mock.patch.object(cuts.ff, "probe", PROBE), mock.patch("sys.stdout", new=io.StringIO()), \
                    mock.patch.object(sys, "argv", argv):
                cuts.main()
            self.assertTrue(os.path.exists(os.path.join(vids, "new", "plan.json")))

    def test_transcript_from_before_the_clock_is_refused(self):
        # words in the audio's own samples, the audio 0.2 s after the picture: an in-memory shift would put
        # edit-plan.md on another clock than edit.json (a time copied from one to the other moves twice)
        with tempfile.TemporaryDirectory() as d:
            v = os.path.join(d, "videos", "x"); os.makedirs(v)
            ws = words(phrase("Primeiro isso.", 0.0) + phrase("Depois aquilo.", 3.5))
            with open(os.path.join(v, "transcript.json"), "w", encoding="utf-8") as fh: json.dump({"words": ws}, fh)
            stubs = dict(check_tools=lambda: None,
                         audio_energy=lambda p: ([], -60.0), visual_events=lambda p: ([], []))
            argv = ["cuts.py", "--video", "v.mov", "--name", "x", "--no-scenes"]
            with mock.patch.object(cuts.workspace, "VIDEOS", os.path.join(d, "videos")), mock.patch.multiple(cuts.ev, **stubs), mock.patch.object(cuts.ff, "probe", PROBE), \
                    mock.patch("sys.stdout", new=io.StringIO()), mock.patch.object(sys, "argv", argv):
                with mock.patch.object(cuts.clock, "audio_offset", lambda p: 0.2), self.assertRaises(SystemExit) as e:
                    cuts.main()
                self.assertIn("clock.py --name x", str(e.exception))
                self.assertFalse(os.path.exists(os.path.join(v, "plan.json")))
                with mock.patch.object(cuts.clock, "audio_offset", lambda p: 0.0):
                    cuts.main()  # audio with the picture: nothing to convert
            self.assertTrue(os.path.exists(os.path.join(v, "plan.json")))

    def test_the_shorts_warnings_follow_the_video_preset_kind(self):
        # end to end: the first word at 2 s and a ~65 s cut warn with no preset.json (a short), not with a
        # youtube-horizontal base (kind long)
        def run(d, preset_json):
            v = os.path.join(d, "videos", "x"); os.makedirs(v)
            ws = words(phrase(" ".join(f"p{i}" for i in range(160)), t0=3.0))
            data = {"transcript.json": {"clock": "pts", "lang": "pt", "words": ws}, "edit.json": {"intro": 1.0}}
            if preset_json: data["preset.json"] = preset_json
            for f, x in data.items():
                with open(os.path.join(v, f), "w", encoding="utf-8") as fh: json.dump(x, fh)
            stubs = dict(check_tools=lambda: None,
                         audio_energy=lambda p: ([], -60.0), visual_events=lambda p: ([], []))
            argv = ["cuts.py", "--video", "v.mov", "--name", "x", "--no-scenes"]
            with mock.patch.object(cuts.workspace, "VIDEOS", os.path.join(d, "videos")), \
                    mock.patch.multiple(cuts.ev, **stubs), \
                    mock.patch.object(cuts.ff, "probe", lambda p: cuts.ff.Probe(100, 100, 70.0, 60.0)), \
                    mock.patch("sys.stdout", new=io.StringIO()), mock.patch.object(sys, "argv", argv):
                cuts.main()
            with open(os.path.join(v, "edit-plan.md"), encoding="utf-8") as fh: return fh.read()
        with tempfile.TemporaryDirectory() as d:
            short = run(d, None)
        with tempfile.TemporaryDirectory() as d:
            long = run(d, {"base": "presets/youtube-horizontal.json"})
        self.assertIn("first word at 2.0 s: above 0.5 s", short)
        self.assertIn("above the 60 s target", short)
        self.assertIn("first word at 2.0 s", long)  # the Opening line stays
        self.assertNotIn("above 0.5 s", long)
        self.assertNotIn("above the 60 s target", long)


if __name__ == "__main__":
    unittest.main()


class SrtAtReview1(unittest.TestCase):
    """A long video's .srt refusal (srt.check) shows in edit-plan.md at cut time, from the captions' level up."""
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    BAD = [{"s": 0.0, "e": 2.0, "ev": [[0.1, 1.9, "x" * 50]], "wt": [[0.1]]}]  # a word over 42 characters
    GOOD = [{"s": 0.0, "e": 2.0, "ev": [[0.1, 1.9, "Oi, tudo bem?"]], "wt": [[0.1, 0.5, 0.9]]}]

    def P(self, name):
        from vtk import preset
        return preset.load(os.path.join(self.ROOT, "presets", name))

    def test_a_long_video_at_the_captions_level_is_checked(self):
        long = self.P("youtube-horizontal.json")
        bad = cuts.srt_problems(self.BAD, long, "pt", 2)
        self.assertEqual(len(bad), 1)
        self.assertIn("50 characters", bad[0])
        self.assertEqual(cuts.srt_problems(self.GOOD, long, "pt", 4), [])

    def test_below_the_captions_level_or_a_short_is_not(self):
        self.assertEqual(cuts.srt_problems(self.BAD, self.P("youtube-horizontal.json"), "pt", 1), [])
        self.assertEqual(cuts.srt_problems(self.BAD, self.P("tiktok-vertical.json"), "pt", 4), [])

    def test_edit_plan_md_lists_the_refusal_with_its_fix(self):
        md = cuts.report(self.BAD, [], [], 2.0, fps=30, kind="long", subtitles=["cue 1 (00:00:00,100, \"xx\"): bad"])
        part = md.split("## Subtitles refused")[1].split("\n## ")[0]
        self.assertIn("- cue 1 (00:00:00,100, \"xx\"): bad", part)
        self.assertIn("\"keep\"", part); self.assertIn("--force", part)
        self.assertNotIn("Subtitles refused", cuts.report(self.GOOD, [], [], 2.0, fps=30, kind="long"))
