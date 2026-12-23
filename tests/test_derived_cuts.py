"""cuts.py on a derived Short (edit.json "derived", issue #115): the long video's approved pieces become the Short's plan
on its own frame grid, with no automatic cut; the Short's "cut" and "trim" take more away; edit-plan.md measures the
range and lists only what the Short removes.

The long video here is at 60 fps and the Short at 30, as presets/youtube-horizontal.json on a 60 fps recording and
presets/camera-vertical.json are. Expected times are worked out by hand from the words below and the 1/30 s grid.

    bin/test tests.test_derived_cuts
"""
import json, math, os, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media
from test_cuts import invariants, phrase, room, run_main, text_of, words
from vtk import cuts, preset

TOTAL = 120.0
# recording time. The long video cut "éé" (its first cut, 41.8-42.7167) and kept, on review, what the engine would cut
# again: "né," (a pt crutch word next to a comma) and the 1.2 s pause before "Agora"
WS = words(phrase("Abertura do vídeo.", 2.0)
           + phrase("Primeiro abra o painel.", 40.0)       # 40.0 - 41.5
           + [("éé", 42.0, 42.4)]
           + phrase("Depois escolha a conta certa.", 43.0)  # 43.0 - 44.9
           + phrase("Confira, né, o nome.", 45.35)          # 45.35 - 46.85
           + phrase("Agora salve tudo.", 48.05)             # 48.05 - 49.15
           + phrase("Fim do vídeo.", 60.0))
SAID = "Primeiro abra o painel. Depois escolha a conta certa. Confira, né, o nome. Agora salve tudo."
# frames of the long video's 60 fps grid, rounded as plan.json has them: 2385, 2508, 2563 and 2973 / 60
PIECES = [[39.75, 41.8], [42.716667, 49.55]]


def derive(pieces, ws=WS, said=None):
    """The "derived" of these pieces. said: the words' texts the long video kept (default: the ones with their middle in
    a piece)."""
    inside = lambda w: any(s <= (w["start"] + w["end"]) / 2 < e for s, e in pieces)
    return {"from": "long-talk", "range": [pieces[0][0], pieces[-1][1]], "pieces": pieces, "carried": {},
            "words": [[n, n] for n, w in enumerate(ws) if (inside(w) if said is None else w["w"] in said)]}


D = derive(PIECES)
NOME = [45.3, 46.9, "off topic"]  # a "cut" of the sentence "Confira, né, o nome."


def decide(tc, edit=None, ws=WS, pieces=None, said=None, **kw):
    """cuts.decide on the Short -> (plan, removed, warnings)."""
    d = derive(pieces or PIECES, ws, said)
    w = []
    plan, removed, maybe = cuts.decide(ws, {"derived": d, **(edit or {})}, TOTAL, 30.0, lang="pt", warnings=w, **kw)
    invariants(tc, plan)
    tc.assertEqual(maybe, [])
    return plan, removed, w


def spans(plan):
    return [(round(c["s"] * 30, 3), round(c["e"] * 30, 3)) for c in plan]  # in frames of the Short


class Approved(unittest.TestCase):
    """With no cut of its own, the Short is the long video's cut."""

    def test_the_pieces_words_and_pauses_are_the_long_videos(self):
        plan, removed, w = decide(self)
        # 39.75 = 1192.5 frames, 42.716667 = 1281.5 and 49.55 = 1486.5: half a frame inwards; 41.8 = 1254 stays
        self.assertEqual(spans(plan), [(1193, 1254), (1282, 1486)])
        self.assertEqual(text_of(plan), SAID)
        self.assertEqual((removed, w), ([], []))

    def test_the_same_words_without_the_key_are_cut_by_the_engine(self):
        # the fixture does hold what the engine cuts: without "derived", "né," and the 1.2 s pause go
        plan, _, _ = cuts.decide(WS, {}, TOTAL, 30.0, lang="pt")
        self.assertNotIn("né", text_of(plan))
        self.assertTrue(any(46.85 < c["e"] < 48.05 for c in plan), spans(plan))

    def test_every_caption_keeps_its_word_starts_and_the_presets_width(self):
        S = preset.load(os.path.join(media.ROOT, "presets", "camera-vertical.json"))["subtitles"]
        plan, _, _ = decide(self, max_chars=S["max_chars_per_event"], line_chars=S["max_chars_per_line"])
        self.assertEqual(text_of(plan), SAID)
        for c in plan:
            self.assertEqual(len(c["ev"]), len(c["wt"]))
            for (_, _, text), starts in zip(c["ev"], c["wt"]):
                self.assertEqual(len(starts), len(text.split()), text)
                self.assertLessEqual(len(text), 52)
        # "Depois" is said at 43.0, 0.267 s into the piece that starts at frame 1282 (42.7333)
        self.assertAlmostEqual(plan[1]["wt"][0][0], 0.267, delta=0.001)

    def test_sounds_and_held_pauses_are_not_reviewed_again(self):
        # a sound at speech level in the 1.2 s pause: the long video listed it, the author kept it
        voice = [(w["start"], w["end"], None) for w in WS] + [(47.3, 47.5, -30.0)]
        sounds, held = [], []
        plan, _, _ = decide(self, db=room(voice, 12000), sounds=sounds, held=held)
        self.assertEqual((sounds, held), ([], []))
        self.assertEqual(spans(plan), [(1193, 1254), (1282, 1486)])


class Grid(unittest.TestCase):
    """An approved edge moves by less than a frame: never into a kept word, off anything the long video removed."""

    def one(self, piece, ws, **kw):
        return spans(decide(self, ws=words(ws), pieces=[piece], **kw)[0])[0]

    def test_an_edge_on_the_grid_stays_through_plan_jsons_rounding(self):
        # frames 302 and 361 rounded to 6 decimals: just past the first and just short of the second, so a plain ceil
        # and floor would each lose a frame
        self.assertEqual(self.one([10.066667, 12.033333], phrase("Tudo certo aqui.", 10.3)), (302, 361))

    def test_a_start_near_a_kept_word_moves_out(self):
        # 10.016667 = 300.5: in is 10.0333, past the word's start at 10.02
        self.assertEqual(self.one([10.016667, 12.0], phrase("Tudo certo aqui.", 10.02)), (300, 360))
        self.assertEqual(self.one([10.016667, 12.0], phrase("Tudo certo aqui.", 10.04)), (301, 360))

    def test_an_end_keeps_the_voice_past_the_transcribers_word_end(self):
        # the word ends at 11.5 but the voice fades at 11.68; 11.683333 = 350.5: in is 11.6667, inside the voice
        ws = [("Tudo", 10.3, 10.6), ("certo.", 11.2, 11.5)]
        voice = lambda until: room([(10.3, 10.6, None), (11.2, until, None)], 12000)
        self.assertEqual(self.one([10.0, 11.683333], ws, db=voice(11.68)), (300, 351))
        self.assertEqual(self.one([10.0, 11.683333], ws, db=voice(11.6)), (300, 350))

    def test_an_approved_piece_of_the_shortest_length_is_not_dropped(self):
        # 10.016667-10.416667 is 0.4 s, 300.5 to 312.5: in on both sides it is 11 frames, under MIN_PIECE. The side
        # that moves out is the one with no removed word beside it
        before, after = [("éé", 9.7, 10.015)], [("éé", 10.42, 10.8)]
        self.assertEqual(self.one([10.016667, 10.416667], before + [("Sim.", 10.1, 10.3)]), (301, 313))
        self.assertEqual(self.one([10.016667, 10.416667], [("Sim.", 10.1, 10.3)] + after), (300, 312))

    def test_a_word_across_an_edge_is_said_when_the_long_video_says_it(self):
        ws = words([("éé", 9.9, 10.06), ("certo", 10.06, 10.4), ("agora.", 10.4, 11.0), ("aqui", 11.1, 11.4)])
        for said, text in ((("certo", "agora."), "Certo agora."), (("éé", "certo", "agora.", "aqui"), "Éé certo agora. Aqui")):
            with self.subTest(text):  # the middle of "éé" is inside, the one of "aqui" is not
                plan, removed, w = decide(self, ws=ws, pieces=[[9.966667, 11.2]], said=said)
                self.assertEqual((text_of(plan), spans(plan)), (text, [(299, 336)]))
                self.assertEqual((removed, w), ([], []))

    def test_a_join_narrower_than_a_jump_cut_stays(self):
        # a 0.05 s click the author trimmed at 41.8: 41.85 = 1255.5 goes to 1256, 2 frames after the end
        plan, removed, _ = decide(self, pieces=[[39.75, 41.8], [41.85, 49.55]])
        self.assertEqual(spans(plan)[0][1], 1254)
        self.assertEqual(spans(plan)[1][0], 1256)
        self.assertEqual(removed, [])

    def test_two_pieces_the_grid_makes_touch_are_one(self):
        # kept voice up to 11.78 (the word end + 30 ms) and from 11.82: 11.783333 = 353.5 and 11.816667 = 354.5 both
        # move out, to frame 354
        plan, removed, _ = decide(self, ws=words([("Tudo", 11.2, 11.75), ("certo.", 11.82, 12.3)]),
                                  pieces=[[11.0, 11.783333], [11.816667, 12.6]])
        self.assertEqual(spans(plan), [(330, 378)])
        self.assertEqual((text_of(plan), removed), ("Tudo certo.", []))


class OwnCuts(unittest.TestCase):
    """The Short's "cut" and "trim" take more away, with no dead air left at the new join."""

    def test_a_middle_sentence_goes_with_its_silences(self):
        plan, removed, w = decide(self, {"cut": [NOME]})
        # "certa." ends at 44.9 and "Agora" starts at 48.05. Before: up to "Confira," (45.35 = 1360.5: frame 1360).
        # After: 0.1 s before "Agora" and 40% of the engine's 0.9 s beat for a gap over 3 s: 47.59, frame 1428
        self.assertEqual(spans(plan), [(1193, 1254), (1282, 1360), (1428, 1486)])
        self.assertEqual(text_of(plan), "Primeiro abra o painel. Depois escolha a conta certa. Agora salve tudo.")
        self.assertEqual([(round(r.start * 30), round(r.end * 30), r.why, r.words) for r in removed],
                         [(1360, 1428, "cut by hand", "Confira, né, o nome.")])
        self.assertEqual(w, [])

    def test_the_first_sentence_leaves_no_silent_opening(self):
        # its own piece goes whole; the next opens where the long video approved it
        plan, removed, _ = decide(self, {"cut": [[39.9, 41.6]]})
        self.assertEqual(spans(plan), [(1282, 1486)])
        self.assertEqual([(r.start, round(r.end * 30), r.words) for r in removed],
                         [(39.75, 1282, "Primeiro abra o painel.")])  # from the range, not from 0; no "éé"
        # inside a piece: the engine's opening, 0.25 s before "Confira," (45.1 = frame 1353)
        plan, _, _ = decide(self, {"cut": [[39.9, 41.6], [42.9, 45.0]]})
        self.assertEqual(spans(plan), [(1353, 1486)])
        self.assertEqual(plan[0]["ev"][0][2][:8], "Confira,")

    def test_the_last_sentence_leaves_no_silent_ending(self):
        # "nome." ends at 46.85 + 30 ms, then the engine's 0.4 s ending: 47.28, frame 1418 of a 1.2 s pause
        plan, removed, _ = decide(self, {"cut": [[48.0, 49.2]]})
        self.assertEqual(spans(plan), [(1193, 1254), (1282, 1418)])
        self.assertEqual([(round(r.start * 30), r.end, r.words) for r in removed], [(1418, 49.55, "Agora salve tudo.")])

    def test_a_sentence_in_its_own_piece_joins_the_approved_edges(self):
        # the long video cut around "Depois escolha a conta certa.": its neighbours keep the tail and the lead they had
        plan, removed, _ = decide(self, {"cut": [[42.9, 45.0]]},
                                  pieces=[[39.75, 41.8], [42.7, 45.0], [45.2, 49.55]])
        self.assertEqual(spans(plan), [(1193, 1254), (1356, 1486)])
        self.assertEqual([r.words for r in removed], ["Depois escolha a conta certa."])

    def test_an_uncut_opening_and_ending_stay_as_approved(self):
        # the long video opened 1 s before the first word and closed 1.5 s after the last (its "intro" and "outro")
        plan, _, _ = decide(self, {"cut": [NOME]}, pieces=[[39.0, 41.8], [42.7, 50.6]])
        self.assertEqual((spans(plan)[0][0], spans(plan)[-1][1]), (1170, 1518))

    def test_a_cut_of_what_the_long_video_removed_warns(self):
        plan, removed, w = decide(self, {"cut": [[41.9, 42.5]]})
        self.assertEqual((spans(plan), removed), ([(1193, 1254), (1282, 1486)], []))
        self.assertIn("catches no whole word", " ".join(w))

    def test_a_cut_or_a_trim_outside_the_range_says_so(self):
        plan, removed, w = decide(self, {"cut": [[2.0, 3.5]], "trim": [[60.0, 60.4], [30.0, 39.75]]})
        self.assertEqual((spans(plan), removed), ([(1193, 1254), (1282, 1486)], []))
        self.assertEqual([x.split(":")[0] for x in w],
                         [f"{x} is outside the Short's range (39.75-49.55)" for x in
                          ("cut 2.0-3.5", "trim 60.0-60.4", "trim 30.0-39.75")])

    def test_a_trims_leftover_with_no_word_does_not_stop_the_split_edits(self):
        # 47.0-47.6 leaves the end of the pause and nothing said before the end of the video
        plan, _, _ = decide(self, {"trim": [[47.0, 47.4]]}, pieces=[[39.75, 41.8], [42.716667, 47.95]], jcuts={},
                            mouth=lambda t0, t1, last=False: None)
        self.assertEqual((len(plan), plan[-1]["ev"]), (3, []))

    def test_a_trim_shortens_a_pause(self):
        plan, removed, _ = decide(self, {"trim": [[47.0, 47.6, "tighter"]]})
        self.assertEqual(spans(plan), [(1193, 1254), (1282, 1410), (1428, 1486)])
        self.assertEqual([r.why for r in removed], ["trim, silence"])
        self.assertEqual(text_of(plan), SAID)

    def test_what_is_left_too_short_goes_and_its_words_with_it(self):
        # the trims leave 42.98-43.35 of "Depois" (0.37 s) as a piece
        plan, removed, w = decide(self, {"trim": [[42.6, 42.98], [43.35, 44.15]]})
        self.assertNotIn("Depois", text_of(plan))
        self.assertIn("shorter than 0.4 s removed", " ".join(w))
        self.assertEqual(len(removed), 1)
        self.assertIn("short piece", removed[0].why)

    def test_nothing_left_exits(self):
        with self.assertRaisesRegex(SystemExit, "no piece left"): decide(self, {"cut": [[39.0, 50.0]]})

    def test_the_mouth_caps_only_the_shorts_own_joins(self):
        # a mouth that closes and reopens in every kept tail
        opens = lambda t0, t1: [(t0 + k / 15, 0.01 if k < 2 else 0.3) for k in range(math.ceil((t1 - t0) * 15))]
        capped = []
        plan, _, _ = decide(self, tail=opens, capped=capped)
        self.assertEqual((spans(plan), capped), ([(1193, 1254), (1282, 1486)], []))
        plan, _, _ = decide(self, {"cut": [NOME]}, tail=opens, capped=capped)
        self.assertEqual([round(c[0] * 30) for c in capped], [1360])
        self.assertEqual(spans(plan)[0], (1193, 1254))
        self.assertLess(spans(plan)[1][1], 1360)

    def test_a_split_edit_still_sees_what_the_long_video_removed(self):
        # "éé" in the gap: the mouth moves there, so no J-cut (src/vtk/jcut.py's rule)
        _, _, w = decide(self, {"jcut": [[41.8]]}, mouth=lambda t0, t1, last=False: None)
        self.assertIn("cut in the long video", " ".join(w))


class Main(unittest.TestCase):
    """cuts.py --name on the Short's folder."""

    def run_on(self, edit, base="camera-vertical", total=TOTAL, probe=None):
        with tempfile.TemporaryDirectory() as d:
            v = os.path.join(d, "videos", "long-talk-short-1"); os.makedirs(v)
            for f, data in (("transcript.json", {"clock": "pts", "lang": "pt", "words": WS}), ("edit.json", edit),
                            ("preset.json", {"base": os.path.join(media.ROOT, "presets", f"{base}.json")})):
                media.dump(data, os.path.join(v, f))
            run_main(os.path.join(d, "videos"), "--video", "v.mov", "--name", "long-talk-short-1",
                     probe=probe or (lambda p: cuts.ff.Probe(1920, 1080, total, 60.0)))
            read = lambda f: open(os.path.join(v, f), encoding="utf-8")
            with read("plan.json") as p, read("edit-plan.md") as m: return json.load(p), m.read()

    def refused(self, edit, **kw):
        with self.assertRaises(SystemExit) as e: self.run_on(edit, **kw)
        return str(e.exception)

    def test_the_plan_and_the_review_file(self):
        plan, md = self.run_on({"derived": D, "cut": [NOME]})
        self.assertEqual(spans(plan), [(1193, 1254), (1282, 1360), (1428, 1486)])
        # the range is 9.8 s; the pieces 61 + 78 + 58 frames = 6.57 s, 33% shorter; 12 words in it, 110 a minute
        self.assertIn("0:09 -> 0:06 (33% shorter), 2 cuts, 110 words per minute.", md)
        self.assertIn("Derived Short of long-talk: 0:39.8-0:49.5 of its recording, which the lengths above measure. "
                      "Cuts already approved in the long video: 1, not listed again", md)
        self.assertIn("Language: pt (transcript.json). Wrong?", md)
        self.assertNotIn("## Warnings", md)
        rows = [l for l in md.splitlines() if l.startswith("| 0:")]
        self.assertEqual(rows, ["| 0:45.3 | 2.3 s | cut by hand | Confira, né, o nome. |"])

    def test_with_no_cut_of_its_own_it_says_so(self):
        _, md = self.run_on({"derived": D})
        self.assertIn("None: the long video's approved cut of this stretch, as it is.", md)
        self.assertNotIn("| Original |", md)

    def test_only_its_own_cuts_can_be_too_much(self):
        # half of the range was cut in the long video: approved there. Then the Short cuts most of what is left
        wide = {**D, "range": [30.0, 49.55]}
        self.assertNotIn("usually a wrong cut", self.run_on({"derived": wide})[1])
        md = self.run_on({"derived": wide, "cut": [[42.9, 46.9]]})[1]
        self.assertIn("usually a wrong cut", md)

    def test_the_shorts_length_target_applies(self):
        self.assertIn("above the 5 s target", self.run_on({"derived": D, "max_duration": 5})[1])

    def test_a_key_that_does_nothing_here_is_refused_before_the_slow_part(self):
        values = {"keep": [[41.9, 42.5]], "pause": [[47.0]], "style": "tight", "pauses": {"max": 0.3}, "stutters": False,
                  "retakes": False, "voiced_gaps": False, "fillers": ["tipo"], "extra_fillers": ["sabe"],
                  "retake_cues": ["de novo do zero"], "soft_retake_cues": ["refazendo"],
                  "chapters": [{"at": 0, "title": "Um"}], "shots": []}
        slow = mock.Mock(side_effect=AssertionError("the recording was read"))  # ff.probe, right before the slow part
        for k, v in values.items():
            with self.subTest(k):
                msg = self.refused({"derived": D, k: v}, probe=slow)
                self.assertIn(f'"{k}" in edit.json: does nothing on a derived Short', msg)
                self.assertIn("derive.py", msg)

    def test_a_bad_form_a_long_preset_or_another_recording_is_refused(self):
        self.assertIn('"range" must be', self.refused({"derived": {**D, "range": [50, 40]}}))
        self.assertIn('not kind "long"', self.refused({"derived": D}, base="youtube-horizontal"))
        self.assertIn("must be the long video's recording", self.refused({"derived": D}, total=45.0))

    def test_an_intro_or_outro_past_the_blur_that_came_along_is_refused(self):
        for k, near, far in (("intro", 37.8, 37.7), ("outro", 51.5, 51.6)):  # the range is 39.75-49.55, 2 s around
            with self.subTest(k):
                self.assertIn("what it hides would show", self.refused({"derived": D, k: far}))
                plan, _ = self.run_on({"derived": D, k: near})
                self.assertAlmostEqual(plan[0]["s"] if k == "intro" else plan[-1]["e"], near, delta=0.04)


if __name__ == "__main__":
    unittest.main()
