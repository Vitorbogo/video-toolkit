"""Retakes: a spoken cue to start over ("vamos de novo", "let me start over") and the take it throws away.
The cues live in the language presets (presets/fillers-<lang>.json); src/vtk/engine.py decides how far back to cut.

    python3 -m unittest discover tests
"""
import json, os, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import cuts, engine as ev


def preset(code):
    with open(os.path.join(ROOT, f"presets/fillers-{code}.json"), encoding="utf-8") as f:
        return json.load(f)


PT, EN = preset("pt"), preset("en")


def words(text, gap=0.1):
    """Words of 0.3 s each with a short pause between them."""
    out, t = [], 0.0
    for w in text.split():
        out.append({"w": w, "start": round(t, 3), "end": round(t + 0.3, 3)}); t += 0.3 + gap
    return out


def kept(text, spec):
    """The words that stay, and the possible retakes listed for review."""
    ws = words(text)
    reason, maybe = ev.mark(ws, spec)
    return " ".join(w["w"] for w, r in zip(ws, reason) if not r), maybe


class RetakesPT(unittest.TestCase):
    def test_cue_as_its_own_sentence(self):
        text, _ = kept("Hoje eu vou mostrar e. Pera aí, vamos de novo. Hoje eu vou mostrar uma ferramenta.", PT)
        self.assertEqual(text, "Hoje eu vou mostrar uma ferramenta.")

    def test_bare_cue(self):
        text, _ = kept("O segredo está no e. Vamos de novo. O segredo está no contexto.", PT)
        self.assertEqual(text, "O segredo está no contexto.")

    def test_cue_in_the_middle_of_a_sentence(self):
        text, _ = kept("Primeiro isso. O que você quer, vamos de novo. O que você quer é clareza.", PT)
        self.assertEqual(text, "Primeiro isso. O que você quer é clareza.")

    def test_bad_take_several_sentences_long(self):
        # the restart repeats a sentence 2 sentences before the cue, not the one right before it
        text, _ = kept("Comece pelo problema. Primeiro você abre o arquivo. Depois copia o texto. E aí cola no. "
                       "Pera aí, vamos de novo. Primeiro você abre o arquivo. Depois copia o texto. E cola no chat.", PT)
        self.assertEqual(text, "Comece pelo problema. Primeiro você abre o arquivo. Depois copia o texto. E cola no chat.")

    def test_several_retakes_in_a_row_keep_the_last(self):
        text, _ = kept("Gostou? Então é isso e. Vamos de novo. Então é isso, até. Pera aí. Então é isso, até a. "
                       "Vamos de novo. Então é isso, até a próxima.", PT)
        self.assertEqual(text, "Gostou? Então é isso, até a próxima.")

    def test_restart_without_a_period_after_the_cue(self):
        # the transcriber often glues the cue to the restart: "Pera aí, hoje eu vou..."
        text, _ = kept("Hoje eu vou mostrar e. Pera aí, hoje eu vou mostrar uma ferramenta.", PT)
        self.assertEqual(text, "hoje eu vou mostrar uma ferramenta.")

    def test_hesitations_do_not_hide_the_restart(self):
        text, _ = kept("Ééé, hoje eu vou mostrar e. Pera aí. Hum, hoje eu vou mostrar uma ferramenta.", PT)
        self.assertEqual(text, "hoje eu vou mostrar uma ferramenta.")

    def test_long_cue_glued_to_the_restart(self):
        text, _ = kept("Hoje eu vou mostrar. Deixa eu começar de novo, hoje eu vou mostrar uma coisa.", PT)
        self.assertEqual(text, "hoje eu vou mostrar uma coisa.")

    def test_cue_words_inside_a_clause_are_ordinary_speech(self):
        # a cue counts only where a cue can be said: opening its sentence or right after a comma
        for s in ("Depois você lê de novo. E confirma tudo.",
                  "Você abre o arquivo de novo. Você abre o painel e salva.",
                  "Você testa, ajusta, testa de novo. Você testa com outro prompt.",
                  "Mas pera aí, isso não faz sentido. Isso não faz falta.",
                  "Aí você ajusta e vamos de novo, pede outro resumo.",
                  "Se der erro, vou começar de novo do zero. Isso resolve.",
                  "Agora deixa eu começar de novo o servidor. Pronto."):
            text, maybe = kept(s, PT)
            self.assertEqual(text, s)
            self.assertEqual(maybe, kept(s, dict(PT, soft_retake_cues=[]))[1], s)  # the cues add nothing

    def test_said_again_on_purpose_is_listed_not_cut(self):
        # the sentence before the cue is finished: the repeat is emphasis, not a restart of an abandoned take
        for s, listed in (("A culpa é do cache. Já falei isso. De novo: a culpa é do cache.", "Já falei isso. De novo:"),
                          ("A culpa é do cache. Já falei isso. De novo, a culpa é do cache.", "Já falei isso. De novo,")):
            text, maybe = kept(s, PT)  # the comma one is how Parakeet wrote it
            self.assertEqual(text, s)
            self.assertEqual([m[1] for m in maybe], [listed])

    def test_cue_with_no_restart_is_listed_not_cut(self):
        # "Pera aí." can be rhetorical: without a restart nothing is cut, a person decides
        s = "O plano está pronto. Pera aí. Isso não faz sentido."
        text, maybe = kept(s, PT)
        self.assertEqual(text, s)
        self.assertEqual([m[1:] for m in maybe], [("O plano está pronto. Pera aí.", "Isso não faz sentido.")])
        for s, listed in (("Hoje eu vou mostrar e. Pera aí, vamos de novo, agora eu vou mostrar uma ferramenta.",
                           "Hoje eu vou mostrar e. Pera aí, vamos de novo,"),
                          ("O que você quer, vamos de novo. Clareza é tudo.", "O que você quer, vamos de novo."),
                          ("Deixa eu repetir porque é importante: nunca mande a senha.", "Deixa eu repetir")):
            text, maybe = kept(s, PT)
            self.assertEqual(text, s)
            self.assertEqual([m[1] for m in maybe], [listed], s)

    def test_restart_must_repeat_three_opening_words(self):
        # 2 words ("o que", "a gente", "tudo certo") open too many sentences to prove a restart: listed, not cut
        for s in ("Hoje eu quero. Pera aí. Hoje eu vou mostrar uma coisa.",
                  "Tudo certo. Pera aí, tudo certo mesmo?",
                  "É simples. Pera aí. É simples mesmo?"):
            text, maybe = kept(s, PT)
            self.assertEqual(text, s)
            self.assertEqual(len(maybe), 1, s)

    def test_restart_further_back_must_repeat_the_whole_sentence(self):
        # past the sentence right before the cue, 3 words in common is not enough: that may be real content
        s = ("Primeiro você abre o painel. Depois você salva. Aí você clica e. Pera aí. "
             "Primeiro você abre a aba de configurações.")
        text, maybe = kept(s, PT)
        self.assertEqual(text, s)
        self.assertEqual(len(maybe), 1)

    def test_restart_further_back_than_the_window_is_not_reached(self):
        # the same opening 25 s before the cue is earlier content, not the bad take: nothing is cut, it is listed
        ws = words("Primeiro você abre o arquivo. Depois salva.") + [
            dict(w, start=w["start"] + 25, end=w["end"] + 25)
            for w in words("Agora o resumo e. Vamos de novo. Primeiro você abre o arquivo novo.")]
        reason, maybe = ev.mark(ws, PT)
        self.assertEqual(reason, [None] * len(ws))
        self.assertEqual([m[1] for m in maybe], ["Agora o resumo e. Vamos de novo."])



class ThroughCuts(unittest.TestCase):
    """cuts.decide loads the cues from the video's language preset and adds edit.json's."""

    def decide(self, text, edit=None, lang="pt"):
        ws = words(text)
        plan, removed, maybe = cuts.decide(ws, edit or {}, total=ws[-1]["end"] + 0.5, lang=lang)
        return " ".join(cuts.caption_texts(plan)), removed, maybe

    def test_portuguese_retake_is_cut_and_reported(self):
        text, removed, _ = self.decide("Hoje eu vou mostrar e. Pera aí, vamos de novo. Hoje eu vou mostrar uma ferramenta.")
        self.assertEqual(text, "Hoje eu vou mostrar uma ferramenta.")
        self.assertTrue(any("retake" in r[2] and "vamos de novo" in r[3] for r in removed), removed)

    def test_author_cue_from_edit_json(self):
        s = "Hoje eu vou. Refazendo. Hoje eu vou mostrar uma coisa."
        self.assertEqual(self.decide(s)[0], s)
        text, _, _ = self.decide(s, {"soft_retake_cues": ["refazendo"]})
        self.assertEqual(text, "Hoje eu vou mostrar uma coisa.")

    def test_unconfirmed_cue_reaches_edit_plan(self):
        text, removed, maybe = self.decide("O plano está pronto. Pera aí. Isso não faz sentido.")
        md = cuts.report([{"s": 0.0, "e": 5.0, "ev": []}], removed, maybe, 5.5, fps=30)
        self.assertIn("Possible retakes", md)
        self.assertIn("\"O plano está pronto. Pera aí.\" then \"Isso não faz sentido.\"", md)

    def test_english_cues_come_from_the_preset(self):
        text, _, _ = self.decide("So the plan is. Let me start over. So the plan is simple.", lang="en")
        self.assertEqual(text, "So the plan is simple.")


class RealTranscripts(unittest.TestCase):
    """Parakeet's own punctuation and timing, which the hand-written words above only imitate.
    tests/fixtures/retakes_pt.json: the "spoken" text (pauses in ms) said by a local synthetic voice
    (macOS `say -v Luciana`) and transcribed by src/vtk/transcribe_words.py. Synthetic speech, no recording.
    What Parakeet changed: "e" before a pause became "e..." or "e."; "De novo:" became "De novo,"; "Ééé" became
    "E é," and "Hum" became "Lulu" (the voice can't hesitate)."""
    with open(os.path.join(ROOT, "tests/fixtures/retakes_pt.json"), encoding="utf-8") as f:
        FIX = json.load(f)

    def run_cuts(self, name):
        fx = self.FIX[name]
        plan, removed, maybe = cuts.decide(fx["words"], {}, total=fx["duration"], lang="pt")
        return " ".join(cuts.caption_texts(plan)), maybe

    def test_retakes_are_cut(self):
        for name, good in (("s1_deixa_frase", "Hoje eu vou mostrar uma ferramenta que organiza seus prontes."),
                           ("s2_deixa_nua", "O segredo está no contexto que você dá para a IA."),
                           ("s3_meio_frase", "Primeiro pense nisso. O que você quer é clareza no pedido."),
                           ("s4_varias_frases", "Comece pelo problema. Primeiro você abre o arquivo. "
                                                "Depois copia o texto. E cola no chat."),
                           ("s5_seguidas", "Gostou? Então é isso, até a próxima."),
                           ("s7_pausa_curta", "Hoje eu vou mostrar uma ferramenta nova.")):
            self.assertEqual(self.run_cuts(name)[0], good, name)

    def test_ordinary_speech_stays(self):
        for name in ("c1_fala_normal", "c2_enfase", "c3_tutorial"):
            text, _ = self.run_cuts(name)
            self.assertEqual(text, " ".join(w["w"] for w in self.FIX[name]["words"]), name)

    def test_restart_hidden_by_a_misheard_word_is_listed(self):
        # "Hum" heard as "Lulu": the restart doesn't open like the take, so a person decides
        text, maybe = self.run_cuts("s6_hesitacao")
        self.assertEqual(text, " ".join(w["w"] for w in self.FIX["s6_hesitacao"]["words"]))
        self.assertEqual([m[1] for m in maybe], ["E é, hoje eu vou mostrar e. Pera aí,"])


class Generated(unittest.TestCase):
    """Every way of throwing a take away, before every sentence of a clean paragraph, gives the clean paragraph."""
    CLEAN = ["Hoje eu vou mostrar uma ferramenta nova.", "Ela organiza os seus prompts por assunto.",
             "Primeiro você cria uma pasta para cada cliente.", "Depois salva o prompt que funcionou melhor.",
             "Assim você nunca começa do zero."]
    CUES = ["Pera aí, vamos de novo.", "Vamos de novo.", "Peraí.", "De novo.", "Deixa eu falar de novo.",
            "Espera aí, deixa eu começar de novo."]

    def check(self, sentences, spec=PT):
        text, _ = kept(" ".join(sentences), spec)
        return text

    def test_abandoned_take_then_cue_before_any_sentence(self):
        for i, s in enumerate(self.CLEAN):
            w = s.split()
            for bad in (" ".join(w[:3]) + " e.", " ".join(w[:4]) + "...", " ".join(w[:5]) + " no."):
                for cue in self.CUES:
                    with self.subTest(sentence=i, bad=bad, cue=cue):
                        self.assertEqual(self.check(self.CLEAN[:i] + [bad, cue] + self.CLEAN[i:]), " ".join(self.CLEAN))

    def test_bad_take_of_two_sentences(self):
        for i in range(len(self.CLEAN) - 1):
            w = self.CLEAN[i + 1].split()
            for cue in self.CUES:
                for cut_off in (" ".join(w[:3]) + " a.", " ".join(w[:4]) + "..."):  # "Depois salva o prompt..."
                    with self.subTest(sentence=i, cue=cue, cut_off=cut_off):
                        bad = [self.CLEAN[i], cut_off]
                        self.assertEqual(self.check(self.CLEAN[:i] + bad + [cue] + self.CLEAN[i:]), " ".join(self.CLEAN))

    def test_cue_words_in_ordinary_sentences_change_nothing(self):
        ordinary = ["Depois você lê de novo.", "Se der erro, roda de novo o comando.", "Mas pera aí, por que isso?",
                    "Aí a gente vai de novo no menu.", "Vou começar de novo pelo básico."]
        for i in range(len(self.CLEAN) + 1):
            for o in ordinary:
                with self.subTest(at=i, sentence=o):
                    s = self.CLEAN[:i] + [o] + self.CLEAN[i:]
                    self.assertEqual(self.check(s), " ".join(s))


class RetakesEN(unittest.TestCase):
    """English cues only mean "start over": they cut even when no restart is found."""

    def test_cue_cuts_the_take_the_restart_repeats(self):
        text, _ = kept("So the plan is. Let me start over. So the plan is simple.", EN)
        self.assertEqual(text, "So the plan is simple.")

    def test_cue_mid_sentence_cuts_from_the_sentence_start(self):
        text, _ = kept("We open the file. And then we, scratch that, we save it.", EN)
        self.assertEqual(text, "We open the file. we save it.")

    def test_cue_without_restart_cuts_only_the_cue(self):
        text, _ = kept("The plan is ready. Let me start over. Budgets come first.", EN)
        self.assertEqual(text, "The plan is ready. Budgets come first.")

    def test_restart_of_a_take_several_sentences_long(self):
        text, _ = kept("Intro. We open the file. We save it. Then we, scratch that. We open the file. We save it twice.", EN)
        self.assertEqual(text, "Intro. We open the file. We save it twice.")


if __name__ == "__main__":
    unittest.main()
