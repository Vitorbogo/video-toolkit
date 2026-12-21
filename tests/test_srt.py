"""srt.py: a long video's captions as a SubRip file: cues inside the caption-file rules (2 lines of 42 characters,
1-7 s, no cue across a join), refused when broken, and timed on the video render.py makes.

    python3 -m unittest discover tests
"""
import contextlib, io, os, random, re, shutil, sys, tempfile, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media
from media import dump
from vtk import ff, lang, preset, render, srt, timeline, video

PT = lang.load("pt")
CUE = re.compile(r"(\d+)\n(\d\d):(\d\d):(\d\d),(\d{3}) --> (\d\d):(\d\d):(\d\d),(\d{3})\n((?:[^\n]+\n)+)\n")


def parse(text):
    """A SubRip file -> [(start ms, end ms, [lines])]; AssertionError on anything that isn't one."""
    out, at = [], 0
    for m in CUE.finditer(text):
        assert m.start() == at, f"not SubRip at {at}: {text[at:at + 40]!r}"
        assert int(m.group(1)) == len(out) + 1, m.group(0)
        g = [int(x) for x in m.groups()[1:9]]
        ms = lambda h, mi, s, f: ((h * 60 + mi) * 60 + s) * 1000 + f
        out.append((ms(*g[:4]), ms(*g[4:]), m.group(10).splitlines()))
        at = m.end()
    assert at == len(text) and out, f"not SubRip at {at}: {text[at:at + 40]!r}"
    return out


def piece(s, e, words):
    """A plan piece from [(recording time, word)]: one caption from its first word to the piece's end."""
    return {"s": s, "e": e, "ev": [[round(words[0][0] - s, 3), round(e - s - 0.05, 3), " ".join(w for _, w in words)]],
            "wt": [[round(t - s, 3) for t, _ in words]]}


def joins(plan, fps=30):
    tl = timeline.Timeline(plan, fps)
    return [round(tl.start(i) * 1000) for i in range(1, len(plan))]


class Cues(unittest.TestCase):
    def test_one_cue_per_caption_at_its_first_word(self):
        plan = [piece(1.0, 3.0, [(1.1, "Oi,"), (1.5, "tudo"), (1.9, "bem?")]),
                piece(5.0, 7.0, [(5.2, "Hoje"), (5.6, "eu"), (5.8, "mostro"), (6.2, "isso.")])]
        cs = srt.cues(plan, 30, PT)
        self.assertEqual([(c.start, c.lines) for c in cs], [(100, ["Oi, tudo bem?"]), (2200, ["Hoje eu mostro isso."])])
        self.assertEqual(cs[0].end, 1950)  # the caption's end, before the join at 2000
        self.assertEqual(srt.problems(cs, joins(plan)), [])

    def test_a_caption_across_a_join_is_split_there_without_repeating_words(self):
        # cuts.py writes a caption that crosses a cut into both pieces, same text and word starts
        text = "isso aqui é muito importante pra quem edita vídeo"
        a = {"s": 0.0, "e": 2.0, "ev": [[0.1, 2.0, text]], "wt": [[0.1, 0.4, 0.7, 1.0, 1.3, 2.4, 2.7, 3.0, 3.3]]}
        b = {"s": 10.0, "e": 12.0, "ev": [[0.0, 1.6, text]], "wt": [[x - 2.0 for x in a["wt"][0]]]}
        cs = srt.cues([a, b], 30, PT)
        self.assertEqual([" ".join(c.lines) for c in cs], ["isso aqui é muito importante", "pra quem edita vídeo"])
        self.assertEqual([(c.start, c.end) for c in cs], [(100, 2000), (2400, 3600)])
        self.assertEqual(srt.problems(cs, joins([a, b])), [])

    def test_a_piece_too_short_for_one_second_joins_its_words_across_the_join(self):
        plan = [piece(1.0, 3.0, [(1.1, "Primeiro"), (1.5, "a"), (1.7, "ideia.")]),
                piece(5.0, 5.6, [(5.05, "Então.")]),
                piece(8.0, 10.0, [(8.1, "Agora"), (8.5, "o"), (8.7, "resto.")])]
        cs = srt.cues(plan, 30, PT)
        self.assertEqual([" ".join(c.lines) for c in cs], ["Primeiro a ideia.", "Então. Agora o resto."])
        self.assertEqual([c.start for c in cs], [100, 2050])  # "Então." in the 0.6 s piece starting at 2.0 s
        self.assertEqual(srt.problems(cs, joins(plan)), [])
        alone = [srt.Cue(100, 1950, ["Primeiro a ideia."]), srt.Cue(2050, 2600, ["Então."])]
        self.assertIn("0.550 s on screen", srt.problems(alone, joins(plan))[0])  # what it would have been

    def test_long_speech_is_split_into_cues_of_two_lines_of_42_at_most(self):
        ws = ("Quando você grava um vídeo longo de dez minutos, o editor precisa cortar as pausas, "
              "as repetições e os vícios de linguagem sem perder o ritmo natural da fala de quem está gravando.").split()
        plan = [piece(0.0, 12.0, [(0.1 + 0.35 * k, w) for k, w in enumerate(ws)])]
        cs = srt.cues(plan, 30, PT)
        self.assertGreater(len(cs), 1)
        self.assertEqual(srt.problems(cs, []), [])
        self.assertEqual(" ".join(" ".join(c.lines) for c in cs), " ".join(ws))
        for c in cs:
            self.assertTrue(len(c.lines) <= 2 and all(len(x) <= 42 for x in c.lines), c)
            self.assertTrue(1000 <= c.end - c.start <= 7000, c)

    def test_a_long_silence_ends_the_cue_at_seven_seconds(self):
        plan = [{"s": 0.0, "e": 12.0, "ev": [[0.1, 11.9, "Pensa nisso."]], "wt": [[0.1, 0.5]]}]
        cs = srt.cues(plan, 30, PT)
        self.assertEqual([(c.start, c.end) for c in cs], [(100, 7100)])

    def test_a_plan_without_word_starts_estimates_them(self):
        plan = [{"s": 0.0, "e": 3.0, "ev": [[0.2, 2.8, "Uma frase sem tempos por palavra."]]}]
        cs = srt.cues(plan, 30, PT)
        self.assertEqual((len(cs), cs[0].start, cs[0].end), (1, 200, 2800))

    def test_no_captions_no_cues(self):
        self.assertEqual(srt.cues([{"s": 0, "e": 2, "ev": []}], 30), [])


class Search(unittest.TestCase):
    """cues() finds a split problems() accepts whenever its placements allow one: the search places each cue after
    the previous one and ranks every rule problems() checks first."""

    def test_a_short_cue_starts_earlier_before_it_holds_past_its_last_word(self):
        # "Deploy de código." (0.806 s) held to 10.416 left "Ver deploy." 0.960 s; it starts earlier instead
        plan = [{"s": 0.0, "e": 14.0, "ev": [[5.858, 8.010, "Hoje vemos como o código funciona e isso"],
                                             [9.510, 10.316, "Deploy de código."], [10.416, 11.276, "Ver deploy."],
                                             [11.376, 12.782, "No fim terminamos isso."]],
                 "wt": [[5.858, 6.045, 6.238, 6.538, 6.799, 7.214, 7.382, 7.804], [9.51, 9.792, 10.178],
                        [10.416, 10.836], [11.376, 11.739, 11.979, 12.382]]}]
        cs = srt.cues(plan, 30, PT)
        self.assertEqual(srt.problems(cs, []), [])
        self.assertEqual([" ".join(c.lines) for c in cs],
                         ["Hoje vemos como o código funciona e isso", "Deploy de código.", "Ver deploy.",
                          "No fim terminamos isso."])
        self.assertEqual([(c.start, c.end) for c in cs][1:3], [(9316, 10316), (10316, 11316)])

    def test_a_cue_carried_across_a_join_keeps_under_a_second_on_one_side(self):
        # "Fim." sits in a 0.6 s piece after two empty ones: its cue crosses 5.133, so it starts after 4.133
        plan = [piece(0.0, 1.167, [(0.1, "Primeiro"), (0.5, "isso.")]),
                piece(10.0, 10.6, [(10.05, "Então.")]),
                piece(20.0, 23.366, [(20.1, "Agora"), (20.5, "a"), (20.8, "gente"), (21.3, "vê"), (21.9, "como"),
                                     (22.672, "funciona"), (23.0, "tudo.")]),
                {"s": 30.0, "e": 30.4, "ev": []}, {"s": 40.0, "e": 40.3, "ev": []},
                piece(50.0, 50.6, [(50.05, "Fim.")])]
        cs = srt.cues(plan, 30, PT)
        self.assertEqual(srt.problems(cs, joins(plan)), [])
        self.assertGreater(cs[-1].start, 5133 - srt.MIN_CUE)
        self.assertEqual(" ".join(" ".join(c.lines) for c in cs), "Primeiro isso. Então. Agora a gente vê como funciona tudo. Fim.")

    def test_random_plans_with_a_valid_split_get_one(self):
        # pieces of 1.1 s or more, each with at most 8 words of at most 8 characters: one cue per piece always
        # keeps the rules, so problems() must find nothing in what cues() returns. Short captions close together.
        rnd = random.Random(106)
        vocab = "a o e de que isso aqui vídeo código deploy agora então tudo bem funciona gente mostro corta".split()
        for n in range(600):
            plan, t = [], 0.0
            for _ in range(rnd.randint(1, 6)):
                s = round(t, 3); e = round(s + rnd.uniform(1.1, 4.0), 3); t = e + rnd.uniform(0.2, 3.0)
                ev, wt, x = [], [], rnd.uniform(0.0, 0.6)
                for _ in range(rnd.choice([0, 1, 2, 3])):
                    ws = []
                    for _ in range(rnd.randint(1, 3)):
                        if x < e - s - 0.06 and sum(map(len, wt)) + len(ws) < 8: ws.append(round(x, 3))
                        x += rnd.uniform(0.1, 0.4)
                    if not ws: break
                    end = round(min(ws[-1] + rnd.uniform(0.05, 0.5), e - s - 0.01), 3)
                    ev.append([ws[0], end, " ".join(rnd.choice(vocab) for _ in ws)]); wt.append(ws)
                    x = max(x, end) + rnd.uniform(0.0, 0.6)
                plan.append({"s": s, "e": e, "ev": ev, "wt": wt} if ev else {"s": s, "e": e, "ev": []})
            cs = srt.cues(plan, 30, PT)
            self.assertEqual(srt.problems(cs, joins(plan)), [], f"plan {n}: {plan}")


class Problems(unittest.TestCase):
    """problems() is the refusal: every rule a written cue must keep."""
    OK = srt.Cue(0, 2000, ["Oi."])

    def bad(self, *cs, joins=()):
        return srt.problems(list(cs), list(joins))

    def test_a_good_cue_passes(self):
        self.assertEqual(self.bad(self.OK, srt.Cue(2000, 9000, ["a", "b"])), [])

    def test_lines(self):
        self.assertIn("3 line(s)", self.bad(srt.Cue(0, 2000, ["a", "b", "c"]))[0])
        self.assertIn("43 characters", self.bad(srt.Cue(0, 2000, ["x" * 43]))[0])

    def test_duration(self):
        self.assertIn("0.999 s on screen", self.bad(srt.Cue(0, 999, ["a"]))[0])
        self.assertIn("7.001 s on screen", self.bad(srt.Cue(0, 7001, ["a"]))[0])

    def test_overlap(self):
        self.assertIn("starts before the previous cue ends", self.bad(self.OK, srt.Cue(1500, 3000, ["b"]))[0])

    def test_a_join_crossed_with_a_second_on_each_side(self):
        self.assertIn("crosses the join at 00:00:01,000", self.bad(srt.Cue(0, 2000, ["a"]), joins=[1000])[0])
        self.assertEqual(self.bad(srt.Cue(0, 1900, ["a"]), joins=[1000]), [])  # 0.9 s on one side: the floor wins


class Text(unittest.TestCase):
    def test_subrip_format(self):
        cs = [srt.Cue(100, 1950, ["Oi, tudo bem?"]), srt.Cue(3_723_004, 3_725_000, ["linha um", "linha dois"])]
        t = srt.text(cs)
        self.assertEqual(t, "1\n00:00:00,100 --> 00:00:01,950\nOi, tudo bem?\n\n"
                            "2\n01:02:03,004 --> 01:02:05,000\nlinha um\nlinha dois\n\n")
        self.assertEqual(parse(t), [(100, 1950, ["Oi, tudo bem?"]), (3_723_004, 3_725_000, ["linha um", "linha dois"])])


class Write(unittest.TestCase):
    PLAN = [piece(1.0, 3.0, [(1.1, "Oi,"), (1.5, "tudo"), (1.9, "bem?")])]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.dir = os.path.join(self.tmp.name, "clip"); os.mkdir(self.dir)
        dump(self.PLAN, os.path.join(self.dir, "plan.json"))
        dump({"lang": "pt"}, os.path.join(self.dir, "edit.json"))
        p = mock.patch.object(video, "VIDEOS", self.tmp.name); p.start(); self.addCleanup(p.stop)

    def test_writes_captions_lang_srt_from_the_folder(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            dest = srt.main(["--name", "clip"])
        self.assertEqual(dest, os.path.join(self.dir, "captions.pt.srt"))
        self.assertIn("ok:", out.getvalue())
        with open(dest, encoding="utf-8") as f:
            self.assertEqual(parse(f.read()), [(100, 1950, ["Oi, tudo bem?"])])

    def test_a_broken_rule_is_refused_and_the_old_file_set_aside(self):
        old = os.path.join(self.dir, "captions.pt.srt")
        with open(old, "w") as f: f.write("old")
        word = "supercalifragilisticexpialidocious-de-novo-agora"  # 48 characters, one word
        dump([piece(1.0, 3.0, [(1.1, word)])], os.path.join(self.dir, "plan.json"))
        with self.assertRaises(SystemExit) as e:
            srt.main(["--name", "clip"])
        self.assertIn("not written, 1 cue(s)", str(e.exception.code))
        self.assertIn('"replace"', str(e.exception.code))
        self.assertFalse(os.path.exists(old))
        self.assertTrue(os.path.exists(old + ".stale"))

    def test_an_unknown_language_is_refused(self):
        os.remove(os.path.join(self.dir, "edit.json"))
        with self.assertRaises(srt.SrtError) as e:
            srt.write(video.Video("clip"))
        self.assertIn('set "lang" in edit.json', str(e.exception))


# second k of the recording has color (k & 1, k & 2, k & 4) as (R, G, B): which second a frame comes from
SECONDS = ("color=c=black:s=320x240:r=30:d=6,format=rgb24,"
           "geq=r='255*mod(floor(T),2)':g='255*mod(floor(T/2),2)':b='255*mod(floor(T/4),2)'")

WORDS = {"Alfa": 0.6, "bravo": 1.3, "charlie": 1.7, "delta.": 2.2, "Eco.": 3.3,  # recording time of each word
         "Foxtrot": 4.2, "golf": 4.6, "hotel": 5.1, "india": 5.4, "juliett.": 5.6}


@media.skip_without_ffmpeg
class Rendered(unittest.TestCase):
    """The cue times match the rendered video: on a plan with cuts (and a piece too short for its own cue), the frame
    of final.mov at each cue's start shows the second of the recording its first word was said in."""
    WORDS = WORDS
    PLAN = [piece(0.5, 2.6, [(WORDS[w], w) for w in ("Alfa", "bravo", "charlie", "delta.")]),
            piece(3.2, 3.8, [(WORDS["Eco."], "Eco.")]),
            piece(4.1, 5.9, [(WORDS[w], w) for w in ("Foxtrot", "golf", "hotel", "india", "juliett.")])]

    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        rec = media.recording(os.path.join(cls.d, "rec.mp4"), d=6, video=SECONDS)
        P = preset.merge(preset.load(media.tiny_preset(os.path.join(cls.d, "p.json"))),  # captions low on the slide
                         {"subtitles": {"size": 18, "outline": 2, "margin_v": 30, "max_chars_per_line": 14}})
        with contextlib.redirect_stdout(io.StringIO()):
            cls.final = render.render_plan(cls.PLAN, P, rec, os.path.join(cls.d, "out")).final
        cls.cues = parse(srt.text(srt.cues(cls.PLAN, P["canvas"]["fps"], PT)))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d)

    def test_each_cue_starts_on_the_footage_of_its_first_word(self):
        self.assertEqual(srt.problems([srt.Cue(a, b, ls) for a, b, ls in self.cues], joins(self.PLAN)), [])
        self.assertEqual([c[2][0].split()[0] for c in self.cues], ["Alfa", "Foxtrot"])  # "Eco." joined "Alfa"'s cue
        for start, _, lines in self.cues:
            rec_second = int(self.WORDS[lines[0].split()[0]])
            px = ff.grab(self.final, start / 1000 + 1 / 60, None, (180, 320))
            r, g, b = (px[(50 * 180 + 90) * 3 + i] > 128 for i in range(3))  # the camera, above the captions
            self.assertEqual((r, g, b), (bool(rec_second & 1), bool(rec_second & 2), bool(rec_second & 4)),
                             (start, lines))
        self.assertEqual(self.cues[1][0], 2800)  # "Foxtrot": 0.1 s into the third piece, which starts at 2.7 s

    def test_the_last_cue_ends_inside_the_video(self):
        self.assertEqual(len(ff.frames(self.final)), 63 + 18 + 54)
        self.assertLessEqual(self.cues[-1][1], 4500)


if __name__ == "__main__":
    unittest.main()
