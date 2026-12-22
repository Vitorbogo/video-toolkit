"""Captions with the spoken word highlighted: each word's timing, blocks and the drawn strip.

    bin/test tests.test_captions
"""
import json, os, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import captions, cuts, lang

with open(os.path.join(ROOT, "presets/tiktok-vertical.json"), encoding="utf-8") as f: SUB = json.load(f)["subtitles"]


class Words(unittest.TestCase):
    def test_uses_each_word_timing(self):
        ws = captions.words([1.0, 3.0, "uma frase curta"], [1.0, 1.4, 2.2])
        self.assertEqual(ws, [(1.0, 1.4, "uma"), (1.4, 2.2, "frase"), (2.2, 3.0, "curta")])

    def test_text_edited_in_review_falls_back_to_estimate(self):
        # the author changed "Ya" to "a IA": 3 words, 2 times -> split by length, without breaking
        ws = captions.words([0.0, 2.0, "Use a IA"], [0.0, 1.0])
        self.assertEqual([w[2] for w in ws], ["Use", "a", "IA"])
        self.assertEqual((ws[0][0], ws[-1][1]), (0.0, 2.0))
        self.assertTrue(all(a < b for a, b, _ in ws))

    def test_old_plan_without_wt(self):
        st = captions.states({"ev": [[0.0, 1.0, "oi tudo"], [1.5, 2.0, "bem"]]}, 60)
        self.assertEqual([(b, i) for _, _, b, i in st], [(["oi", "tudo"], 0), (["oi", "tudo"], 1), (["bem"], 0)])


class States(unittest.TestCase):
    def test_long_event_becomes_blocks_and_nothing_overlaps(self):
        text = "uma frase bem comprida que nao cabe inteira na tela de uma vez so e precisa dividir"
        n = len(text.split())
        st = captions.states({"ev": [[0.0, 6.0, text]], "wt": [[i * 0.25 for i in range(n)]]}, 30)
        self.assertGreater(len({tuple(b) for _, _, b, _ in st}), 1)
        self.assertTrue(all(len(" ".join(b)) <= 30 for _, _, b, _ in st))
        self.assertTrue(all(a1 <= a2 and z1 <= a2 + 1e-9 for (a1, z1, _, _), (a2, _, _, _) in zip(st, st[1:])))


class Wrap(unittest.TestCase):
    """#59: the line break inside a caption follows lang.break_cost, then balance; as few lines as fit."""
    PT, EN = lang.load("pt"), lang.load("en")

    def test_never_ends_a_line_on_a_word_that_leans_on_the_next(self):
        self.assertEqual(captions.wrap("a IA compacta a tua conversa?", 26, self.PT), ["a IA compacta", "a tua conversa?"])
        self.assertEqual(captions.wrap("E às vezes quando você faz uma pergunta", 26, self.PT),
                         ["E às vezes quando você", "faz uma pergunta"])
        self.assertEqual(captions.wrap("Eu desci do trem e parei na estação", 26, self.PT),
                         ["Eu desci do trem", "e parei na estação"])
        self.assertEqual(captions.wrap("when the AI compacts your whole conversation?", 26, self.EN),
                         ["when the AI compacts", "your whole conversation?"])
        self.assertEqual(captions.wrap("Well, every conversation with the AI", 26, self.EN),
                         ["Well, every conversation", "with the AI"])
        # "de" leans on the word before ("binds_prev"): a lone "ela" is the only clean break
        self.assertEqual(captions.wrap("ela tem um limite de memória,", 26, self.PT), ["ela", "tem um limite de memória,"])
        self.assertEqual(captions.wrap("importante pro teu momento atual,", 26, self.PT),
                         ["importante", "pro teu momento atual,"])

    def test_a_comma_outranks_balance(self):
        self.assertEqual(captions.wrap("Bom, ela guarda tudo isso aí", 26, self.PT), ["Bom,", "ela guarda tudo isso aí"])

    def test_language_unknown_keeps_punctuation_and_balance(self):
        self.assertEqual(captions.wrap("Bom, toda conversa com a IA", 26), ["Bom,", "toda conversa com a IA"])
        self.assertEqual(captions.wrap("um dois três quatro cinco seis sete", 26), ["um dois três quatro", "cinco seis sete"])

    def test_as_few_lines_as_greedy_and_long_words_alone(self):
        self.assertEqual(captions.wrap("palavraenormemaiorquealinhatoda e mais", 26, self.PT),
                         ["palavraenormemaiorquealinhatoda", "e mais"])
        self.assertEqual(captions.wrap("", 26, self.PT), [])
        for text in ("Eu desci do trem e parei na estação no ponto, porque", "a b c d e f g h i j k l m n o p q r s t"):
            self.assertEqual(len(captions.wrap(text, 26, self.PT)), len(captions.wrap(text, 26)))
            self.assertTrue(all(len(ln) <= 26 for ln in captions.wrap(text, 26, self.PT)))


class TwoLines(unittest.TestCase):
    # teste2: 52 characters, within max_chars_per_event, wrapped at 26 per line = 3 lines, the top one under the slide
    TEXT = "Eu desci do trem e parei na estação no ponto, porque"

    def test_fits_counts_wrapped_lines(self):
        self.assertEqual(len(self.TEXT), 52)
        self.assertFalse(captions.fits(self.TEXT, 26))
        self.assertTrue(captions.fits("Eu desci do trem e parei na estação", 26))

    def test_a_block_never_takes_more_than_two_lines(self):
        n = len(self.TEXT.split())
        seg = {"ev": [[0.0, 4.0, self.TEXT]], "wt": [[i * 0.35 for i in range(n)]]}
        st = captions.states(seg, SUB["max_chars_per_event"], SUB["max_chars_per_line"])
        self.assertEqual(" ".join(dict.fromkeys(" ".join(b) for _, _, b, _ in st)), self.TEXT)
        self.assertTrue(all(captions.fits(" ".join(b), SUB["max_chars_per_line"]) for _, _, b, _ in st), st)

    def test_cuts_splits_events_to_two_lines_of_the_wrap_width(self):
        ws = [{"w": w, "start": i * 0.4, "end": i * 0.4 + 0.3} for i, w in enumerate((self.TEXT + " eu vi.").split())]
        plan, _, _ = cuts.decide(ws, {}, total=6.0, lang="pt", max_chars=SUB["max_chars_per_event"],
                                 line_chars=SUB["max_chars_per_line"])
        evs = cuts.caption_texts(plan)
        self.assertEqual(" ".join(evs), self.TEXT + " eu vi.")
        self.assertTrue(all(captions.fits(t, SUB["max_chars_per_line"]) for t in evs), evs)


class FromCuts(unittest.TestCase):
    def test_cuts_writes_wt_parallel_to_ev(self):
        ws = [{"w": w, "start": s, "end": e} for w, s, e in
              [("Primeira", 0.0, 0.5), ("frase.", 0.6, 1.2), ("Segunda", 1.4, 1.9), ("frase.", 2.0, 2.5)]]
        plan, _, _ = cuts.decide(ws, {}, total=3.0, lang="pt")
        for c in plan:
            self.assertEqual([len(t.split()) for _, _, t in c["ev"]], [len(x) for x in c["wt"]])


class Overlay(unittest.TestCase):
    def test_writes_png_and_concat_list(self):
        with tempfile.TemporaryDirectory() as d:
            lst, height = captions.overlay({"ev": [[0.5, 1.5, "Teste da legenda."]], "wt": [[0.5, 0.9, 1.1]]},
                                          d, "c00-cap", SUB, 540, 0.5)
            with open(lst, encoding="utf-8") as f: txt = f.read()
            self.assertTrue(txt.startswith("ffconcat version 1.0"))
            self.assertEqual(txt.count(".png'"), 6)  # leading empty + 3 words + trailing empty + required repeat
            self.assertEqual(height % 2, 0)


if __name__ == "__main__":
    unittest.main()
