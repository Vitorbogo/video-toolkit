"""Chapters of a long video (src/vtk/chapters.py) and the edit-plan.md grouped by chapter (cuts.report, kind "long").
A short keeps today's edit-plan.md byte for byte (tests/fixtures/edit-plan-short.md, written by main before #110).

    python3 -m unittest discover tests
"""
import io, json, os, re, sys, tempfile, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from vtk import chapters, cuts, engine as ev, timeline
import chapters_fixture as F

FPS = 30.0


def decide(edit=F.EDIT):
    w, held = [], []
    plan, removed, maybe = cuts.decide(F.WORDS, edit, F.TOTAL, FPS, lang="pt", warnings=w, held=held)
    return plan, removed, maybe, w, held


def report(kind, chs=None, edit=F.EDIT):
    plan, removed, maybe, w, held = decide(edit)
    return cuts.report(plan, removed, maybe, F.TOTAL, w, ("pt", "edit.json"), {}, held, fps=FPS, kind=kind,
                       chs=chs)


def section(md, head):
    """The text of a "## head..." section of edit-plan.md, up to the next "## "."""
    m = re.search(rf"^## {re.escape(head)}.*?(?=^## |\Z)", md, re.S | re.M)
    return m.group(0) if m else ""


def plan_of(*pieces):
    return [{"s": s, "e": e, "ev": []} for s, e in pieces]


class Parse(unittest.TestCase):
    def test_left_out_is_no_chapters(self):
        self.assertEqual(chapters.parse(None), [])

    def test_a_chapter_is_at_and_title_and_an_optional_stamp(self):
        chs = chapters.parse([{"at": 0, "title": " Intro "}, {"at": 12.5, "title": "Two", "approved": "ab12cd34"}])
        self.assertEqual(chs, [chapters.Chapter(0.0, "Intro", None), chapters.Chapter(12.5, "Two", "ab12cd34")])

    def test_a_title_is_one_line_its_spaces_collapsed(self):
        # a stamp line is "0:00 Title": a newline would split it, and the rest would not be a chapter
        self.assertEqual(chapters.parse([{"at": 0, "title": " Intro\t  part  one "}])[0].title, "Intro part one")
        for nl in ("Intro\nDemo", "Intro\r\nDemo", "Intro\u2028Demo"):
            with self.assertRaisesRegex(chapters.ChapterError, "one line", msg=nl):
                chapters.parse([{"at": 0, "title": nl}])

    def test_a_bad_form_is_refused(self):
        for bad in ({"at": 0}, [[0, "Intro"]], [{"at": 0}], [{"title": "x"}], [{"at": "0:10", "title": "x"}],
                    [{"at": True, "title": "x"}], [{"at": -1, "title": "x"}], [{"at": 0, "title": "  "}],
                    [{"at": 0, "title": "x", "approved": True}], [{"at": 0, "title": "x", "start": 1}],
                    [{"at": 5, "title": "a"}, {"at": 5, "title": "b"}], [{"at": 9, "title": "a"}, {"at": 5, "title": "b"}]):
            with self.assertRaises(chapters.ChapterError, msg=bad):
                chapters.parse(bad)


class FinalTime(unittest.TestCase):
    def setUp(self):
        self.tl = timeline.Timeline(plan_of((1.0, 5.0), (8.0, 12.0)), FPS)

    def test_recording_time_through_the_cuts(self):
        self.assertEqual(chapters.final_time(self.tl, 0.0), 0.0)       # before the first piece: 0:00
        self.assertEqual(chapters.final_time(self.tl, 3.0), 2.0)       # inside a piece
        self.assertEqual(chapters.final_time(self.tl, 6.0), 4.0)       # removed footage: where the next piece starts
        self.assertEqual(chapters.final_time(self.tl, 9.5), 5.5)
        self.assertEqual(chapters.final_time(self.tl, 30.0), 8.0)      # past the last piece: the end
        t = chapters.final_time(self.tl, 2.011)
        self.assertAlmostEqual(t * FPS, round(t * FPS), places=6)     # on the frame grid

    def test_spans_cover_the_video_in_both_times(self):
        chs = chapters.parse([{"at": 0, "title": "a"}, {"at": 6.0, "title": "b"}, {"at": 10.0, "title": "c"}])
        sp = chapters.spans(chs, self.tl)
        self.assertEqual([s.rec for s in sp], [(0.0, 6.0), (6.0, 10.0), (10.0, 12.0)])
        self.assertEqual([s.final for s in sp], [(0.0, 4.0), (4.0, 6.0), (6.0, 8.0)])
        self.assertEqual(chapters.spans([], self.tl), [])


class Rules(unittest.TestCase):
    """YouTube's chapter rules, a craft rule: refused, never a warning that lets them through (CODING_STANDARDS 2)."""

    def setUp(self):
        self.tl = timeline.Timeline(decide()[0], FPS)

    def test_the_fixture_keeps_them(self):
        self.assertIsNone(chapters.refusal(chapters.parse(F.CHAPTERS), self.tl))

    def test_at_least_three(self):
        why = chapters.refusal(chapters.parse(F.CHAPTERS[:2]), self.tl)
        self.assertIn("at least 3", why)

    def test_the_first_starts_at_0_00(self):
        chs = chapters.parse([dict(F.CHAPTERS[0], at=5.0)] + F.CHAPTERS[1:])
        why = chapters.refusal(chs, self.tl)
        self.assertIn("0:00", why)
        self.assertIn("Abertura", why)
        # before the first piece is 0:00 too: the opening the engine dropped is no video
        self.assertIsNone(chapters.refusal(chapters.parse([dict(F.CHAPTERS[0], at=0.2)] + F.CHAPTERS[1:]), self.tl))

    def test_each_lasts_ten_seconds_of_final_video(self):
        # the second topic split in two: 22.5-32 and 32-43.5 s of recording, each well under 10 s once cut
        chs = chapters.parse(F.CHAPTERS[:2] + [{"at": 32.0, "title": "Curto"}] + F.CHAPTERS[2:])
        why = chapters.refusal(chs, self.tl)
        self.assertRegex(why, r"^chapter 2 \(\"O objeto\"\) lasts \d\.\d s; chapter 3 \(\"Curto\"\) lasts \d\.\d s: ")
        self.assertIn("at least 10 s", why)

    def test_every_broken_rule_at_once(self):
        chs = chapters.parse([{"at": 5.0, "title": "Abertura"}, {"at": 60.0, "title": "Fim"}])
        why = chapters.refusal(chs, self.tl)
        self.assertIn("2 chapter(s): YouTube needs at least 3", why)
        self.assertIn("starts at", why)
        self.assertIn("chapter 2 (\"Fim\") lasts", why)

    def test_the_numbers_are_the_publish_presets(self):
        # platform limits live in presets/publish.json, not in code
        with open(os.path.join(ROOT, "presets", "publish.json"), encoding="utf-8") as f:
            self.assertEqual(chapters.rules(), json.load(f)["limits"]["youtube"]["chapters"])
        chs = chapters.parse(F.CHAPTERS)
        self.assertIn("at least 4", chapters.refusal(chs, self.tl, {"min_count": 4, "min_seconds": 10}))
        self.assertIn("at least 30 s", chapters.refusal(chs, self.tl, {"min_count": 3, "min_seconds": 30}))


class Stamps(unittest.TestCase):
    """The YouTube description's chapter lines (#113): each at its chapter's start in the rendered video."""

    # final time: piece 1 0-4, piece 2 4-26, piece 3 26-53, piece 4 53-71
    TL = timeline.Timeline(plan_of((1.0, 5.0), (8.0, 30.0), (33.0, 60.0), (62.0, 80.0)), FPS)

    def test_cuts_before_and_inside_chapters(self):
        chs = chapters.parse([{"at": 0, "title": "Intro"},           # before the first piece: 0:00
                              {"at": 20.0, "title": "Setup"},        # inside piece 2, after the 5-8 s cut: 4 + 12
                              {"at": 31.0, "title": "Demo"},         # in removed footage: where piece 3 starts
                              {"at": 70.0, "title": "Wrap-up"}])     # inside piece 4: 53 + 8
        self.assertIsNone(chapters.refusal(chs, self.TL))
        self.assertEqual(chapters.stamps(chs, self.TL), ["0:00 Intro", "0:16 Setup", "0:26 Demo", "1:01 Wrap-up"])

    def test_a_start_between_seconds_is_rounded_down(self):
        chs = chapters.parse([{"at": 0, "title": "A"}, {"at": 20.5, "title": "B"}, {"at": 50.0, "title": "C"}])
        self.assertEqual(chapters.stamps(chs, self.TL)[1], "0:16 B")  # 16.5 s: never past the start

    def test_clock(self):
        for t, want in ((0.0, "0:00"), (9.99, "0:09"), (59.9999999, "1:00"), (95.6, "1:35"), (600.0, "10:00"),
                        (3725.9, "1:02:05"), (36000.0, "10:00:00")):
            self.assertEqual(chapters.clock(t), want, t)


class Classify(unittest.TestCase):
    def test_each_reason(self):
        for why in ("silence", "filler", "stutter", "retake", "filler, silence", "retake, silence"):
            self.assertTrue(chapters.obvious(why), why)
        for why in ("cut by hand", "trim", "short piece", "trim, silence", "cut by hand, filler", "pause"):
            self.assertFalse(chapters.obvious(why), why)
        self.assertFalse(chapters.obvious("retake, silence", guessed=True))  # no cue confirmed it

    def test_the_reasons_are_the_ones_removals_writes(self):
        # every reason cuts.removals() can write is sorted: the engine's word reasons (cuts.REASONS renames two)
        # and the two it adds itself
        written = {cuts.REASONS.get(r, r) for r in ("filler", "stutter", "retake", "cut", "trim", "short")}
        self.assertEqual(written | {"silence"}, set(chapters.OBVIOUS) | {"cut by hand", "trim", "short piece"})

    def test_the_fixture_has_every_kind(self):
        rows = decide()[1]
        kinds = {r for row in rows for r in row.why.split(", ")}
        self.assertEqual(kinds, {"silence", "filler", "stutter", "retake", "cut by hand", "trim"})


class GuessedRetakes(unittest.TestCase):
    """A retake only a cue confirms is obvious; one the engine guessed (a restarted opening, no cue) is doubtful.
    What edit-plan.md shows stays "retake" either way."""

    def removal(self, *parts, lang="pt"):
        ws = F.say(*parts)
        rows = cuts.decide(ws, {}, ws[-1]["end"] + 0.5, FPS, lang=lang)[1]
        return next(r for r in rows if "retake" in r.why)

    def test_a_restarted_opening_is_doubtful(self):
        r = self.removal(("Você abre o arquivo antigo", 0.5), ("você abre o terminal e roda o comando.", 3.4))
        self.assertEqual((r.why, r.words), ("retake, silence", "Você abre o arquivo antigo"))
        self.assertTrue(r.guessed)
        self.assertFalse(chapters.obvious(r.why, r.guessed))

    def test_a_retake_a_cue_confirmed_is_obvious(self):
        r = self.removal(("O segredo está no e.", 0.5), ("Vamos de novo.", 3.0), ("O segredo está no contexto.", 5.0))
        self.assertIn("Vamos de novo.", r.words)
        self.assertFalse(r.guessed)
        self.assertTrue(chapters.obvious(r.why, r.guessed))

    def test_a_strong_cue_confirms_its_own_sentence_not_the_one_before(self):
        # with no restart found, "Let me start over." still goes; the sentence before it only by word overlap
        ws = F.say(("Simple and cheap, that is the plan.", 0.5), ("Let me start over.", 4.0),
                   ("The plan is simple and cheap.", 6.0))
        reason, _ = ev.mark(ws, {"retake_cues": ev.RETAKE_CUES})
        self.assertEqual(reason[:7], [ev.GUESSED_RETAKE] * 7)
        self.assertEqual(reason[7:11], ["retake"] * 4)
        self.assertEqual(reason[11:], [None] * 6)


class LongReport(unittest.TestCase):
    def setUp(self):
        self.md = report("long", chapters.parse(F.CHAPTERS))

    def test_grouped_by_chapter_with_before_and_after(self):
        self.assertNotIn("## Removals", self.md)
        summary = section(self.md, "Chapters")
        for n, title in enumerate(("Abertura", "O objeto", "Prazo e pagamento"), 1):
            self.assertRegex(summary, rf"\| {n} \| \d:\d\d \| {title} \| \d:\d\d -> \d:\d\d \|")
            self.assertTrue(section(self.md, f"Chapter {n}: {title}"), n)
        self.assertIn("| 1 | 0:00 | Abertura |", summary)

    def test_obvious_collapsed_with_a_count_doubtful_in_full(self):
        rows = decide()[1]
        groups = chapters.group(rows, chapters.parse(F.CHAPTERS))
        self.assertEqual(sum(map(len, groups)), len(rows))  # every removal in one chapter
        for n, (title, g) in enumerate(zip(("Abertura", "O objeto", "Prazo e pagamento"), groups), 1):
            sec = section(self.md, f"Chapter {n}: {title}")
            ob = [r for r in g if chapters.obvious(r.why, r.guessed)]
            doubt = [r for r in g if not chapters.obvious(r.why, r.guessed)]
            self.assertIn(f"Obvious cuts, accepted: {len(ob)}", sec)
            self.assertEqual(sec.count("<details>"), 1 if ob else 0)
            self.assertIn(f"Doubtful cuts, to review: {len(doubt)}", sec)
            self.assertEqual(sec.count("\n| "), len(g) + (1 if ob else 0) + (1 if doubt else 0))
            details = sec.split("<details>")[1].split("</details>")[0] if ob else ""
            for r in doubt: self.assertNotIn(cuts.table([r])[2], details)
        two = section(self.md, "Chapter 2")
        self.assertIn("cut by hand | Isso aqui eu não sei se vale a pena dizer. |", two.split("</details>")[1])
        self.assertIn("trim, silence", two.split("</details>")[1])
        self.assertIn("stutter", two.split("</details>")[0])
        self.assertIn("filler", section(self.md, "Chapter 1").split("</details>")[0])
        # "O contrato tem" restarted with no cue: a guess, so the author sees it
        self.assertIn("retake, silence | O contrato tem |", section(self.md, "Chapter 1").split("</details>")[1])

    def test_possible_retakes_go_in_their_chapter(self):
        self.assertNotIn("## Possible retakes", self.md)
        self.assertIn("Possible retakes", section(self.md, "Chapter 3"))
        self.assertIn("\"O prazo é a data final.\" then", section(self.md, "Chapter 3"))
        self.assertNotIn("Possible retakes", section(self.md, "Chapter 1") + section(self.md, "Chapter 2"))

    def test_approval_by_stamp(self):
        chs = chapters.parse(F.CHAPTERS)
        groups = chapters.group(decide()[1], chs)
        stamp = chapters.signature(groups[1])
        self.assertIn(f"\"approved\": \"{stamp}\"", section(self.md, "Chapter 2"))
        chs[1] = chs[1]._replace(approved=stamp)
        md = report("long", chs)
        self.assertIn("| 2 | ", md)
        self.assertRegex(section(md, "Chapters"), r"\| 2 \| .* \| yes \|")
        self.assertIn("Approved.", section(md, "Chapter 2"))
        # a change to its cuts asks again; the other chapters' stamps don't move
        edit = dict(F.EDIT, trim=[[36.0, 37.3, "breath"]])
        md = report("long", chs, edit)
        self.assertRegex(section(md, "Chapters"), r"\| 2 \| .* \| changed \|")
        self.assertIn("review it again", section(md, "Chapter 2"))
        self.assertEqual(chapters.signature(chapters.group(decide(edit)[1], chs)[0]), chapters.signature(groups[0]))

    def test_a_new_possible_retake_asks_again(self):
        chs = chapters.parse(F.CHAPTERS)
        plan, removed, maybe, w, held = decide()
        stamp = re.search(r'"approved": "(\w+)"', section(self.md, "Chapter 2")).group(1)
        chs[1] = chs[1]._replace(approved=stamp)
        more = maybe + [(33.0, "Ela diz o que vai ser entregue", "Ela diz o que vai ser entregue ao cliente.")]
        md = cuts.report(plan, removed, more, F.TOTAL, w, ("pt", "edit.json"), {}, held, fps=FPS, kind="long", chs=chs)
        self.assertRegex(section(md, "Chapters"), r"\| 2 \| .* \| changed \|")
        self.assertRegex(section(md, "Chapters"), r"\| 1 \| .* \| no \|")

    def test_without_chapters_one_group_and_a_request(self):
        md = report("long")
        self.assertIn("No chapters to group by", md)
        sec = section(md, "Whole video")
        self.assertIn("Obvious cuts, accepted: 10", sec)
        self.assertIn("Doubtful cuts, to review: 3", sec)


class ShortUnchanged(unittest.TestCase):
    def test_edit_plan_md_byte_for_byte(self):
        with open(os.path.join(ROOT, "tests", "fixtures", "edit-plan-short.md"), encoding="utf-8") as f:
            golden = f.read()
        self.assertEqual(report("short"), golden)
        self.assertEqual(report("short", chapters.parse(F.CHAPTERS)), golden)  # a short never groups

    def test_the_plan_ignores_chapters(self):
        self.assertEqual(decide()[0], decide(dict(F.EDIT, chapters=F.CHAPTERS))[0])


class Cli(unittest.TestCase):
    def run_cuts(self, d, edit, preset="presets/youtube-horizontal.json", force=False):
        v = os.path.join(d, "videos", "x")
        os.makedirs(v, exist_ok=True)
        for f, data in (("transcript.json", {"clock": "pts", "lang": "pt", "words": F.WORDS}), ("edit.json", edit)):
            with open(os.path.join(v, f), "w", encoding="utf-8") as fh: json.dump(data, fh)
        stubs = dict(check_tools=lambda: None, audio_energy=lambda p: ([], -60.0), visual_events=lambda p: ([], []))
        argv = ["cuts.py", "--video", "v.mov", "--name", "x", "--preset", os.path.join(ROOT, preset)]
        out = io.StringIO()
        with mock.patch.object(cuts.workspace, "VIDEOS", os.path.join(d, "videos")), \
                mock.patch.multiple(cuts.ev, **stubs), \
                mock.patch.object(cuts.ff, "probe", lambda p: cuts.ff.Probe(100, 100, F.TOTAL, 30.0)), \
                mock.patch("sys.stdout", new=out), mock.patch.object(sys, "argv", argv + ["--force"] * force):
            cuts.main()
        with open(os.path.join(v, "edit-plan.md"), encoding="utf-8") as fh: return fh.read(), out.getvalue()

    def test_approval_survives_force(self):
        with tempfile.TemporaryDirectory() as d:
            md, _ = self.run_cuts(d, dict(F.EDIT, chapters=F.CHAPTERS))
            stamp = re.search(r'"approved": "(\w+)"', section(md, "Chapter 1")).group(1)
            edit = dict(F.EDIT, chapters=[dict(F.CHAPTERS[0], approved=stamp)] + F.CHAPTERS[1:])
            md, _ = self.run_cuts(d, edit, force=True)
            self.assertRegex(section(md, "Chapters"), r"\| 1 \| .* \| yes \|")
            self.assertRegex(section(md, "Chapters"), r"\| 2 \| .* \| no \|")

    def test_broken_rules_are_refused_in_edit_plan_md(self):
        with tempfile.TemporaryDirectory() as d:
            md, out = self.run_cuts(d, dict(F.EDIT, chapters=F.CHAPTERS[:2]))
            self.assertIn("chapters refused: 2 chapter(s): YouTube needs at least 3", section(md, "Warnings"))
            self.assertIn("chapters refused", out)
            self.assertTrue(section(md, "Whole video"))  # one group, as without chapters
            self.assertNotIn("## Chapter 1", md)

    def test_a_bad_form_exits_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(SystemExit, "chapter 1 in edit.json"):
                self.run_cuts(d, {"chapters": [{"at": 0}]})
            self.assertFalse(os.path.exists(os.path.join(d, "videos", "x", "plan.json")))

    def test_a_publish_json_without_chapter_limits_exits_with_a_clear_error(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(ROOT, "presets", "publish.json"), encoding="utf-8") as f: Q = json.load(f)
            del Q["limits"]["youtube"]["chapters"]
            path = os.path.join(d, "publish.json")
            with open(path, "w", encoding="utf-8") as f: json.dump(Q, f)
            with mock.patch.object(chapters, "PUBLISH", path):
                with self.assertRaisesRegex(SystemExit, r"^ERROR: .*limits\.youtube\.chapters"):
                    self.run_cuts(d, dict(F.EDIT, chapters=F.CHAPTERS))
            self.assertFalse(os.path.exists(os.path.join(d, "videos", "x", "plan.json")))

    def test_a_short_never_reads_them(self):
        with tempfile.TemporaryDirectory() as d:
            short, _ = self.run_cuts(d, F.EDIT, preset="presets/tiktok-vertical.json")
            md, _ = self.run_cuts(d, dict(F.EDIT, chapters=[{"at": 0}]), preset="presets/tiktok-vertical.json", force=True)
            self.assertEqual(md, short)
            self.assertIn("## Removals", md)


if __name__ == "__main__":
    unittest.main()
