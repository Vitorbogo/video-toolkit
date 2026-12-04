"""caption_text: what a caption says (fix) and where a sentence breaks into captions (events).

    python3 -m unittest tests.test_caption_text
"""
import os, re, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from vtk import caption_text as ct
from vtk import captions as cap
from vtk import lang as lng

PT, EN = lng.load("pt"), lng.load("en")


def phrase(text, t0=0.0, dur=0.3, gap=0.1):
    """[(t0, t1, word)] of dur seconds with gap between them, from t0."""
    out, t = [], t0
    for w in text.split():
        out.append((round(t, 3), round(t + dur, 3), w)); t += dur + gap
    return out


def texts(evs):
    return [e[2] for e in evs]


class Fix(unittest.TestCase):
    def test_multi_word_key(self):
        self.assertEqual(ct.fix("Abra o chat GPT agora", {"chat GPT": "ChatGPT"}), "Abra o ChatGPT agora")

    def test_key_matches_whole_phrase_only_any_case(self):
        self.assertEqual(ct.fix("Aquele aquecimento.", {"que": "X"}), "Aquele aquecimento.")
        self.assertEqual(ct.fix("Use a ya.", {"Ya": "IA"}), "Use a IA.")

    def test_key_ending_in_punctuation(self):
        self.assertEqual(ct.fix("Explicando o quê? Ou o porquê.", {"o quê?": "o quê", "o porquê.": "o porquê!"}),
                         "Explicando o quê Ou o porquê!")

    def test_doubled_comma_collapses(self):
        # Parakeet already wrote the comma the fix adds
        self.assertEqual(ct.fix("Apelido, ocupação, mais.", {"ocupação": "ocupação,"}), "Apelido, ocupação, mais.")

    def test_key_starting_in_punctuation(self):
        self.assertEqual(ct.fix("Bom, né, tudo", {", né": ""}), "Bom, tudo")

    def test_empty_value_deletes_without_leaving_spaces(self):
        self.assertEqual(ct.fix("Abra né o chat", {"né": ""}), "Abra o chat")
        self.assertEqual(ct.fix("Bom dia né. Tudo bem.", {"né": ""}), "Bom dia. Tudo bem.")
        self.assertEqual(ct.fix("Isso, né, muda.", {"né": ""}), "Isso, muda.")

    def test_longest_key_first_and_no_chaining(self):
        rep = {"chat": "conversa", "chat GPT": "ChatGPT", "ChatGPT": "o ChatGPT"}
        # "chat GPT" wins over "chat"; its output is never fed to the "ChatGPT" key
        self.assertEqual(ct.fix("o chat GPT e o chat", rep), "o ChatGPT e o conversa")


def check(tc, ws, evs, d, max_chars, rep):
    """The invariants every events() result keeps (issue #23)."""
    for t0, t1, t, starts in evs:  # over the limit only when one word or one fixed key is longer
        tc.assertTrue(len(t) <= max_chars or len(starts) == 1 or t in rep.values(), (t, max_chars))
    tc.assertEqual(" ".join(texts(evs)), ct.fix(" ".join(w[2] for w in ws), rep))       # joins to the fixed text
    tc.assertEqual(sum(len(e[3]) for e in evs), len(ws))                                # one start per word
    tc.assertEqual([s for e in evs for s in e[3]], [w[0] for w in ws])
    for k, (t0, t1, t, starts) in enumerate(evs):
        tc.assertLess(t0, t1, evs)
        tc.assertLessEqual(t1, d + 1e-9, evs)
        if k: tc.assertGreaterEqual(t0, evs[k - 1][1] - 1e-9, evs)                      # in order, no overlap
        nxt = evs[k + 1][0] if k + 1 < len(evs) else d
        if nxt - t0 >= ct.MIN_CAP: tc.assertGreaterEqual(t1 - t0, ct.MIN_CAP - 1e-9, evs)  # 1 s when there is room


class Events(unittest.TestCase):
    def events(self, ws, d, max_chars=60, rep=None, lp=PT):
        evs = ct.events(ws, d, max_chars, rep or {}, lp)
        check(self, ws, evs, d, max_chars, rep or {})
        return evs

    def test_breaks_at_sentence_ends(self):
        evs = self.events(phrase("Bom dia.", dur=0.6) + phrase("Hoje o contrato tem três cláusulas.", 2.0), 5.0)
        self.assertEqual(texts(evs), ["Bom dia.", "Hoje o contrato tem três cláusulas."])

    def test_long_sentence_breaks_at_char_limit(self):
        text = "Quero um resumo executivo com objeto obrigações principais cláusulas de rescisão e riscos."
        evs = self.events(phrase(text), 6.0, max_chars=30)
        self.assertTrue(all(len(t) <= 30 for t in texts(evs)), evs)

    def test_balanced_break_without_orphan_word(self):
        # 69 characters with a 60 limit: it used to give "... tenho que arrumar" + "o texto." (0.7 s on screen)
        evs = self.events(phrase("O chat acha que eu sou homem e toda vez eu tenho que arrumar o texto.", dur=0.2, gap=0.05), 5.0)
        self.assertEqual(texts(evs), ["O chat acha que eu sou homem", "e toda vez eu tenho que arrumar o texto."])

    def test_english_break_avoids_ending_on_a_short_word(self):
        ws = phrase("We send the report to the client every week of the year.", dur=0.2, gap=0.05)
        self.assertEqual(texts(self.events(ws, 5.0, max_chars=40, lp=EN)),
                         ["We send the report to the client", "every week of the year."])
        self.assertEqual(texts(self.events(ws, 5.0, max_chars=40, lp=PT)),  # "the" is not a Portuguese short word
                         ["We send the report to the", "client every week of the year."])

    def test_short_caption_joins_neighbour_and_stays_1_s(self):
        ws = [(0.0, 0.3, "Sim."), (0.5, 0.8, "Isso"), (0.9, 1.3, "mesmo."), (1.5, 1.8, "Ok.")]
        evs = self.events(ws, 2.0)  # "Ok." alone would get 0.5 s before the video ends
        self.assertEqual(texts(evs), ["Sim. Isso mesmo. Ok."])
        self.assertGreaterEqual(evs[0][1] - evs[0][0], 1.0)

    def test_short_caption_stretches_up_to_the_next(self):
        evs = self.events([(0.0, 0.3, "Sim."), (2.0, 2.4, "Isso"), (2.5, 3.2, "mesmo.")], 4.0)
        self.assertEqual([e[:3] for e in evs], [[0.0, 1.0, "Sim."], [2.0, 3.2, "Isso mesmo."]])

    def test_multi_word_replace_stays_in_one_caption(self):
        evs = self.events(phrase("Abra o chat GPT agora e peça um resumo do contrato inteiro."), 6.0, max_chars=12,
                          rep={"chat GPT": "ChatGPT"})
        self.assertTrue(any("ChatGPT" in t for t in texts(evs)), evs)

    def test_replace_key_ending_in_punctuation(self):
        evs = self.events(phrase("Explicando o quê? Ou o porquê.", gap=0.6), 6.0,
                          rep={"o quê?": "o quê", "o porquê.": "o porquê!"})
        self.assertEqual(" ".join(texts(evs)), "Explicando o quê Ou o porquê!")

    def test_replace_key_is_never_split(self):
        # #19: a key ending in punctuation used to be breakable, and then neither half got the fix
        for key, sentence in (("chat GPT", "Hoje eu abri o chat GPT e testei tudo."),
                              ("chat GPT,", "Hoje eu abri o chat GPT, e testei tudo."),
                              ("chat GPT?", "Hoje eu abri o chat GPT? Testei tudo.")):
            fixed = key.replace("chat GPT", "ChatGPT")
            for n in range(10, 41):
                with self.subTest(key=key, max_chars=n):
                    caps = texts(self.events(phrase(sentence), 5.0, max_chars=n, rep={key: fixed}))
                    self.assertTrue(any(fixed in c for c in caps), caps)
                    self.assertFalse(any(re.search(r"(?i)\bchat\b|(?<!Chat)GPT", c) for c in caps), caps)

    def test_key_across_a_sentence_end_stays_in_one_caption(self):
        evs = self.events(phrase("Explicando o quê? Ou o porquê.", gap=0.6), 6.0, rep={"quê? Ou": "QUE-OU"})
        self.assertIn("QUE-OU", " ".join(texts(evs)))

    def test_overlapping_keys_glue_only_what_is_replaced(self):
        # "chat GPT" wins: "GPT agora" is not glued, so the line may break after "ChatGPT"
        rep = {"chat GPT": "ChatGPT", "GPT agora": "GPT já"}
        evs = self.events(phrase("Abra o chat GPT agora e peça um resumo."), 6.0, max_chars=14, rep=rep)
        self.assertIn("ChatGPT", " ".join(texts(evs)))
        self.assertNotIn("já", " ".join(texts(evs)))

    def test_word_longer_than_the_limit_gets_its_own_caption(self):
        evs = self.events(phrase("Veja otorrinolaringologista agora."), 3.0, max_chars=10)
        self.assertIn("otorrinolaringologista", texts(evs))


    def test_fixed_key_longer_than_the_limit_gets_its_own_caption(self):
        evs = self.events(phrase("Abra o chat GPT agora e peça."), 6.0, max_chars=8, rep={"chat GPT": "ChatGPT-4o"})
        self.assertIn("ChatGPT-4o", texts(evs))
        self.assertTrue(all(len(t) <= 8 for t in texts(evs) if t != "ChatGPT-4o"), evs)

    def test_empty_word_is_not_a_sentence_end(self):
        ws = [(0.0, 0.3, "Hoje"), (0.4, 0.5, ""), (0.6, 0.9, "eu"), (1.0, 1.5, "testei."), (3.0, 3.5, "Ok.")]
        self.assertEqual(texts(ct.events(ws, 4.0, 60, {}, PT))[0], "Hoje eu testei.")

    def test_caption_emptied_by_a_fix_joins_a_neighbour(self):
        ws = phrase("Bom dia.", dur=0.6) + phrase("Né.", 3.0, dur=0.4) + phrase("Tudo bem?", 5.0, dur=0.6)
        evs = self.events(ws, 7.0, rep={"né.": ""})
        self.assertTrue(all(t for t in texts(evs)), evs)


class NaturalBreaks(unittest.TestCase):
    """#59: a caption breaks where the language allows (lang.break_cost), between captions and between the lines
    inside each (captions.wrap), even at the price of one more caption. Sentences from a Portuguese talking-head
    video, at the preset's 52 per caption and 26 per line."""

    def captions(self, text, lp):
        """[[lines of each caption]] as they reach the screen."""
        ws = phrase(text)
        evs = ct.events(ws, ws[-1][1] + 1, 52, {}, lp, 26)
        check(self, ws, evs, ws[-1][1] + 1, 52, {})
        return [cap.wrap(t, 26, lp) for t in texts(evs)]

    def assertNatural(self, caps, lp):
        """No break, between captions or lines, that lang.break_cost forbids."""
        lines = [ln for c in caps for ln in c]
        bad = [(a, b) for a, b in zip(lines, lines[1:]) if lng.break_cost(a.split()[-1], b.split()[0], lp) >= lng.NEVER]
        self.assertEqual(bad, [], caps)

    def test_portuguese(self):
        caps = self.captions("Bom, toda conversa com a IA ela tem um limite de memória, seja nas coisas pra lembrar "
                             "ou nos comandos que você deu.", PT)
        self.assertEqual([" ".join(c) for c in caps][:2], ["Bom, toda conversa com a IA", "ela tem um limite de memória,"])
        self.assertEqual(self.captions("Como não perder nada quando a IA compacta a tua conversa?", PT),
                         [["Como não perder nada"], ["quando a IA compacta", "a tua conversa?"]])
        for text in (
                "Bom, toda conversa com a IA ela tem um limite de memória, seja nas coisas pra lembrar ou nos "
                "comandos que você deu.",
                "E às vezes quando você faz uma pergunta tem muita coisa que não é necessária pra ela.",
                "E aquele momento que você pediu pra ela te ajudar com alguma coisa pra segunda-feira e daí ela tá te "
                "falando com alguma coisa que você tem que fazer pra terça, é, talvez ela tenha perdido esse espaço "
                "da memória.",
                "Se você tá procurando uma resposta que tava no começo da conversa, que ela entendeu que já não era "
                "mais importante pro teu momento atual, talvez esse conteúdo seja predido.",
                "E se você não tem isso registrado em nenhum lugar e a tua decisão, a tua ideia, ela pode ser "
                "perdida assim.",
                "Como não perder nada quando a IA compacta a tua conversa?"):
            with self.subTest(text=text[:30]):
                self.assertNatural(self.captions(text, PT), PT)

    def test_english(self):
        self.assertEqual(self.captions("How do you lose nothing when the AI compacts your whole conversation?", EN),
                         [["How do you lose nothing"], ["when the AI compacts", "your whole conversation?"]])
        for text in ("Well, every conversation with the AI has a limited amount of memory, both for things to "
                     "remember and for the commands you gave.",
                     "And sometimes when you ask a question there is some stuff it doesn't need at all.",
                     "How do you lose nothing when the AI compacts your whole conversation?"):
            with self.subTest(text=text[:30]):
                self.assertNatural(self.captions(text, EN), EN)

    def test_a_short_sentence_is_not_split_at_its_comma(self):
        self.assertEqual(self.captions("Bom, toda conversa tem um limite.", PT), [["Bom, toda conversa", "tem um limite."]])


if __name__ == "__main__":
    unittest.main()
