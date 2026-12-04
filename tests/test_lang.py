"""Spoken language: presets per language and detection from the transcript (src/vtk/lang.py).

    python3 -m unittest discover tests
"""
import os, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from vtk import lang

PT = ("Hoje eu quero mostrar para vocês como eu edito os meus vídeos curtos usando só ferramentas locais, sem "
      "mandar nada para a internet. O processo começa com a gravação da tela junto com a câmera.")
EN = ("Today I want to show you how I edit my short videos using only local tools, without sending anything to "
      "the internet. The process starts with the screen recording together with the camera.")


class Presets(unittest.TestCase):
    def test_supported(self):
        self.assertEqual(lang.supported(), ["en", "pt"])

    def test_every_preset_has_the_lists(self):
        for code in lang.supported():
            p = lang.load(code)
            for k in ("fillers", "extra_fillers", "short_words", "break_before", "binds_next", "binds_prev", "function_words"):
                self.assertTrue(p[k] or k == "extra_fillers", (code, k))
            self.assertTrue(all(w == w.lower() for w in p["fillers"]), code)

    def test_unknown_language(self):
        with self.assertRaises(ValueError):
            lang.load("es")


class Detect(unittest.TestCase):
    def test_portuguese(self):
        self.assertEqual(lang.detect(PT), "pt")

    def test_english(self):
        self.assertEqual(lang.detect(EN), "en")
        self.assertEqual(lang.detect("It’s what we’re going to do, and it’s free."), "en")

    def test_word_list_from_transcript(self):
        self.assertEqual(lang.detect([{"w": w, "start": 0, "end": 0} for w in EN.split()]), "en")

    def test_too_short_or_no_function_words(self):
        for t in ("", "Ok.", "Primeira frase. Segunda frase.", "ChatGPT Claude Gemini.", "Estou com um contrato."):
            self.assertIsNone(lang.detect(t), t)

    def test_words_shared_by_both_languages_dont_count(self):
        # "no", "do", "as", "me" are function words in both
        self.assertIsNone(lang.detect("no do as me no do as me no do as me"))

    def test_portuguese_heavy_on_the_article_a(self):
        # "a" is the most common Portuguese word; it must not tip PT speech towards English
        self.assertIn("a", lang.load("pt")["function_words"])
        self.assertNotIn("a", lang.load("en")["function_words"])
        self.assertEqual(lang.detect("A IA vai ajudar a equipe a fazer a tarefa toda."), "pt")
        for t in ("Então, a primeira coisa que você precisa entender é que a IA não sabe a resposta. Ela calcula a "
                  "palavra mais provável, e a chance de acertar sobe muito quando a pergunta traz o contexto todo.",
                  "Quando eu comecei a usar a IA no trabalho, a primeira coisa que eu percebi foi que a resposta mudava."):
            self.assertEqual(lang.detect(t), "pt", t)

    def test_mixed_without_a_clear_winner(self):
        self.assertIsNone(lang.detect("isso é de você and the it is"))

    def test_english_terms_in_portuguese_speech(self):
        self.assertEqual(lang.detect("Eu abro o ChatGPT, colo o prompt e peço um resumo do contract review que "
                                     "fiz para o meu cliente, porque isso é o que mais tempo leva."), "pt")

    def test_english_with_the_article_a(self):
        # "a" counts for Portuguese only, but in real English speech the other function words outweigh it
        self.assertEqual(lang.detect("So I have a quick tip for you: when you write a prompt, give the model the context "
                                     "it needs, and it will give you a much better answer."), "en")

    def test_clean_reads_curly_apostrophe_as_straight(self):
        self.assertEqual(lang.clean("Don’t,"), "don't")

    def test_english_filler_um_does_not_count_as_portuguese(self):
        self.assertEqual(lang.detect("Um, so, um, the thing is, uh, I think it works and um, that is it."), "en")


def transcript(text, **over):
    return dict({"words": [{"w": w, "start": 0, "end": 0} for w in text.split()]}, **over)


class Resolve(unittest.TestCase):
    T_PT = transcript("Hoje eu quero mostrar para vocês como isso é feito.")
    T_EN = transcript("Today I want to show you how this is done and why it is free.")

    def test_order_edit_transcript_detection(self):
        both = dict(self.T_PT, lang="en")
        self.assertEqual(lang.resolve({"lang": "pt"}, both), ("pt", "edit.json"))
        self.assertEqual(lang.resolve({}, both), ("en", "transcript.json"))
        code, why = lang.resolve({}, self.T_PT)
        self.assertEqual(code, "pt"); self.assertIn("detected", why)
        self.assertEqual(lang.resolve({}, dict(self.T_EN, lang=None))[0], "en")

    def test_unsupported_language_says_how_to_fix(self):
        for args in (({"lang": "es"}, self.T_PT), ({}, dict(self.T_PT, lang="es"))):
            with self.assertRaises(ValueError) as e:
                lang.resolve(*args)
            self.assertNotIsInstance(e.exception, lang.Undetected)
            self.assertIn("'es'", str(e.exception)); self.assertIn("\"lang\" in videos/<name>/edit.json", str(e.exception))

    def test_undetectable_language_says_how_to_fix(self):
        for t in (transcript("Primeira frase. Segunda frase."), {}):
            with self.assertRaises(lang.Undetected) as e:
                lang.resolve({}, t)
            self.assertIn("could not tell", str(e.exception)); self.assertIn("edit.json", str(e.exception))


if __name__ == "__main__":
    unittest.main()
