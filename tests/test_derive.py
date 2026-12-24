"""derive.py: a Short's folder from one stretch of an edited long video: the sentences listed, what a range must keep to,
the four files written, what is carried, --force, the face a camera-only crop goes on, and the parent's folder left as it
was.

    bin/test tests.test_derive
"""
import contextlib, hashlib, io, json, os, random, re, sys, tempfile, unittest
from types import SimpleNamespace as NS
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chapters_fixture, media
from chapters_fixture import say
from vtk import chapters, cuts, derive, derived, preset, render, timeline, video

# A long video at 60 fps, the shape cuts.py gives: words of 0.3 s, 0.1 s apart. Every bound below is worked out by hand
# on these times.
WORDS = say(
    ("Hello and welcome back to the channel.", 6.0),     # ends 8.7
    ("um", 9.65),                                         # removed: 0.05 of its 0.3 s is left in the next piece
    ("Today we record the whole screen.", 10.0),          # ends 12.3
    ("The camera sits in a corner.", 13.2),               # ends 15.5, in the same piece
    ("The export takes", 16.5),                           # a removed retake
    ("the export chat GPT wrote", 20.0),                  # ends 21.9, then a pause cut inside the sentence
    ("takes two minutes.", 24.0),                         # ends 25.1
    ("Nobody tells you this part.", 30.0),                # ends 31.9
    ("So try it.", 32.2),                                 # ends 33.3
)
PLAN = [{"s": 2.0, "e": 9.0}, {"s": 9.9, "e": 15.8}, {"s": 19.9, "e": 22.1, "j": [0.3, "both"]},
        {"s": 23.9, "e": 25.4}, {"s": 29.9, "e": 33.8}]  # the first from the author's "intro"
CHAPTERS = [{"at": 0, "title": "Start", "approved": "aaaaaaaa"}, {"at": 19.0, "title": "Export", "approved": "bbbbbbbb"},
            {"at": 28.0, "title": "Close"}]
JOIN = [17.0, 0.3, "both", "topic"]     # the join 15.8 | 19.9
EDGE = [9.95, 0.25]                     # inside the range below by its time, but at the join before it, 9.0 | 9.9
MAIL = [14.0, 16.5, 100, 100, 300, 40, "e-mail"]
EDIT = {"author": "ana", "lang": "en", "level": 2, "replace": {"chat GPT": "ChatGPT"}, "intro": 2.0,
        "cut": [[16.4, 17.8, "retake"]], "style": "tight", "shots": [{"from": 6, "to": 9, "view": "camera"}],
        "chapters": CHAPTERS, "jcut": [EDGE, JOIN], "max_duration": 600, "punch": False, "blur": [MAIL]}
AUDIO = {"highpass_hz": 20, "compressor": {"ratio": 1}, "loudnorm": {"I": -16.2},
         "_voice": {"wrote": {"highpass_hz": 20}, "why": "noise"}}
PRESET = {"base": "presets/youtube-horizontal.json", "canvas": {"fps": 60}, "audio": AUDIO,
          "camera_filter": {"mode": "warm"}, "views": {"border": 4}}
RANGE = ("--from", "9.9", "--to", "25.4")  # sentences 2 to 4: 5.9 + 2.2 + 1.5 = 9.6 s in three pieces


def files(d):
    """{path: (hash, mtime)} of everything under d, the folders' mtimes too."""
    out = {}
    for base, _, names in os.walk(d):
        out[base] = os.stat(base).st_mtime_ns
        for n in names:
            p = os.path.join(base, n)
            with open(p, "rb") as f: out[p] = (hashlib.sha256(f.read()).hexdigest(), os.stat(p).st_mtime_ns)
    return out


class Case(unittest.TestCase):
    rec = "/recordings/my talk.mov"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.parent = os.path.join(self.tmp, "long-talk")
        self.write(self.parent)

    def write(self, d, words=WORDS, plan=PLAN, edit=EDIT, own=PRESET):
        os.makedirs(d, exist_ok=True)
        media.dump({"source": "x", "audio": self.rec, "duration": 40.0, "clock": "pts", "lang": "en",
                    "words": words, "sentences": []}, os.path.join(d, "transcript.json"))
        for name, obj in (("plan.json", plan), ("edit.json", edit), ("preset.json", own)):
            if obj is not None: media.dump(obj, os.path.join(d, name))
            elif os.path.exists(os.path.join(d, name)): os.remove(os.path.join(d, name))

    def run_main(self, *argv, name=None):
        """(stdout, the exit message or None). Whatever the command, the parent's folder stays as it was."""
        out, code, before = io.StringIO(), None, files(self.parent)
        with contextlib.redirect_stdout(out):
            try: derive.main(["--name", name or self.parent, *argv])
            except SystemExit as e: code = e.code
        self.assertEqual(files(self.parent), before, argv)
        return out.getvalue(), code

    def refused(self, *argv):
        """The refusals of a run that must write nothing: the exit message."""
        before = sorted(os.listdir(self.tmp))
        _, code = self.run_main(*argv)
        self.assertIsInstance(code, str, argv)  # a message: exit code 1
        self.assertEqual(sorted(os.listdir(self.tmp)), before)
        return code

    def read(self, n, name):
        with open(os.path.join(f"{self.parent}-short-{n}", name), encoding="utf-8") as f:
            return json.load(f) if name.endswith(".json") else f.read()

    def create(self, *argv):
        log, code = self.run_main(*(argv or RANGE), "--create")
        self.assertIsNone(code)
        return log


class List(Case):
    def test_each_kept_sentence_by_chapter_with_its_bounds_length_and_captions(self):
        log, code = self.run_main()
        self.assertIsNone(code)
        rows = re.findall(r"^ +([\d.]+) - +([\d.]+) +([\d.]+) s  (.*)$", log, re.M)
        self.assertEqual(rows, [
            ("5.60", "9.00", "3.4", "Hello and welcome back to the channel."),    # 0.4 s of the 4 s intro
            ("9.90", "12.90", "3.0", "Today we record the whole screen."),        # inside a piece: word end + 0.6
            ("13.10", "15.80", "2.7", "The camera sits in a corner."),            # inside a piece: first word - 0.1
            ("19.90", "25.40", "3.7", "The export ChatGPT wrote takes two minutes."),  # 2.2 + 1.5, without the pause
            ("29.90", "32.10", "2.2", "Nobody tells you this part."),             # up to the next word's pre-roll
            ("32.10", "33.80", "1.7", "So try it.")])
        heads = re.findall(r"^Chapter .*$", log, re.M)
        self.assertEqual([h.split(" (")[0] for h in heads], ["Chapter 1: Start", "Chapter 2: Export", "Chapter 3: Close"])
        self.assertEqual(["not approved" in h for h in heads], [False, False, True])
        self.assertLess(log.index("The camera sits"), log.index("Chapter 2"))
        self.assertLess(log.index("Chapter 2"), log.index("The export"))
        self.assertEqual(os.listdir(self.tmp), ["long-talk"])

    def test_the_words_listed_are_the_ones_cuts_py_captioned(self):
        """On the plan the real cuts.decide makes, removals of every kind in it: the same words, in the same order, and
        every sentence listed is accepted as a range when typed as printed."""
        F = chapters_fixture
        edit = dict(F.EDIT, lang="pt", chapters=[dict(c, approved="x") for c in F.CHAPTERS])
        plan, _, _ = cuts.decide(F.WORDS, F.EDIT, F.TOTAL, fps=60, lang="pt")
        self.write(self.parent, F.WORDS, plan, edit)
        log, _ = self.run_main()
        rows = re.findall(r"^ +([\d.]+) - +([\d.]+) +([\d.]+) s  (.*)$", log, re.M)
        self.assertGreater(len(rows), 8)
        self.assertEqual(" ".join(r[3] for r in rows).lower(), " ".join(cuts.caption_texts(plan)).lower())
        for a, b, d, text in rows:
            with self.subTest(text):
                out, code = self.run_main("--from", a, "--to", b)
                self.assertIsNone(code)
                for x in (f"range {a}-{b} s", f"first: {text}", f"last:  {text}"): self.assertIn(x, out)

    def test_a_transcript_without_punctuation_says_where_to_add_it(self):
        words = say((" ".join(["word"] * 200), 1.0))  # 80 s without a stop
        self.write(self.parent, words, [{"s": 0.9, "e": 81.0}], {"lang": "en"})
        log, _ = self.run_main()
        self.assertIn("no . ? or ! from 0.90 to 81.00", log)
        code = self.refused("--from", "20", "--to", "50")
        self.assertEqual(code.count("no . ? or !"), 1)
        self.assertIn(os.path.join(self.parent, "transcript.json"), code)
        words[60]["w"] = words[100]["w"] = "word."  # what the message asks for: 25.0-25.3 and 41.0-41.3
        self.write(self.parent, words, [{"s": 0.9, "e": 81.0}], {"lang": "en"})
        out, code = self.run_main("--from", "25.35", "--to", "41.35")
        self.assertIsNone(code)
        self.assertIn("range 25.30-41.30 s", out)


class Check(Case):
    def test_a_good_candidate_shows_its_length_sentences_pieces_and_framing(self):
        out, code = self.run_main(*RANGE)
        self.assertIsNone(code)
        self.assertIn("range 9.90-25.40 s", out)
        self.assertIn("9.6 s final, 3 piece(s), 3 sentence(s)", out)
        self.assertIn("first: Today we record the whole screen.", out)
        self.assertIn("last:  The export ChatGPT wrote takes two minutes.", out)
        self.assertIn("1120x1080 at 136,0", out)  # youtube-horizontal's screen, left of its window (test_layout)
        self.assertEqual(out.count("warning"), 1)  # the parent has no edit-plan.md
        self.assertEqual(os.listdir(self.tmp), ["long-talk"])
        self.assertIn("152x270", self.run_main(*RANGE, "--camera-only")[0])

    def test_a_bound_typed_anywhere_in_the_pause_gives_the_same_range(self):
        # 9.2: in the cut before the first word. 10.1: a third into it. 12.6 and 28: in the pauses after the last ones
        for a, b, got in (("9.2", "28", "9.90-25.40"), ("10.1", "25.0", "9.90-25.40"), ("13", "15.51", "13.10-15.80"),
                          ("3", "12.6", "5.60-12.90")):
            with self.subTest(a=a, b=b):
                out, code = self.run_main("--from", a, "--to", b)
                self.assertIsNone(code)
                self.assertIn(f"range {got} s", out)

    def test_a_range_inside_a_sentence_is_refused_with_the_nearest_bounds(self):
        code = self.refused("--from", "10.9", "--to", "20.9")  # from "record" to "chat"
        self.assertIn("starts inside a sentence, on \"record\" (10.80 s): --from 9.90", code)
        self.assertIn("or 13.10 (\"The camera", code)
        self.assertIn("ends inside a sentence, on \"export\" (20.40 s): --to 15.80", code)
        self.assertIn("or 25.40", code)

    def test_a_chapter_not_approved_refuses_only_the_ranges_with_its_words(self):
        code = self.refused("--from", "19.9", "--to", "32.1")
        self.assertIn("chapter 3 (\"Close\") is not approved", code)
        self.assertNotIn("chapter 2", code)
        self.write(self.parent, edit=dict(EDIT, chapters=[CHAPTERS[0], {"at": 15.7, "title": "Export"}, CHAPTERS[2]]))
        self.assertIsNone(self.run_main("--from", "13.1", "--to", "15.8")[1])  # it shares 0.1 s of silence, no word

    def test_no_chapters_is_a_warning(self):
        self.write(self.parent, edit={k: v for k, v in EDIT.items() if k != "chapters"})
        out, code = self.run_main("--from", "19.9", "--to", "32.1")
        self.assertIsNone(code)
        self.assertIn("warning: the long video has no chapters", out)

    def test_past_60_s_warns_and_past_a_shorts_limit_refuses(self):
        # twenty sentences of 25 words, 10 s each, in one piece: sentence k ends at 10 k + 10.9, 0.1 s before the next
        words = say(*((" ".join(["word"] * 24 + ["stop."]), 1.0 + 10 * k) for k in range(20)))
        self.write(self.parent, words, [{"s": 0.9, "e": 201.0}], {"lang": "en"})
        out, code = self.run_main("--from", "0.9", "--to", "50.9")
        self.assertIsNone(code); self.assertNotIn("long: above", out)
        out, code = self.run_main("--from", "0.9", "--to", "70.9")
        self.assertIsNone(code); self.assertRegex(out, r"warning: 70 s long: above the 60 s")
        self.assertIn("a Short is at most 180 s", self.refused("--from", "0.9", "--to", "190.9"))

    def test_a_sliver_at_an_end_is_refused(self):
        # "Yes." (5.3-5.6) follows "stop." (ends 5.2), and its piece ends on frame 335 of 60 fps, 5.583: 0.38 s of it
        words = say(("We never stop.", 4.1), ("Yes.", 5.3), ("Then we go on.", 8.0))
        self.write(self.parent, words, [{"s": 4.0, "e": round(335 / 60, 6)}, {"s": 7.9, "e": 9.8}], {"lang": "en"})
        code = self.refused("--from", "5.2", "--to", "9.8")
        self.assertIn("opens on a piece of 0.38 s", code)
        self.assertIsNone(self.run_main("--from", "4", "--to", "9.8")[1])

    def test_a_chapter_changed_after_its_approval_is_refused(self):
        path = os.path.join(self.parent, "edit-plan.md")
        def review(first, second):
            with open(path, "w", encoding="utf-8") as f:
                f.write(f"# Cut plan\n\n## Chapter 1: Start\n\nRecording 0:00.0-0:19.0, final 0:00-0:09.\n{first}\n\n"
                        f"## Chapter 2: Export\n\nRecording 0:19.0-0:28.0, final 0:09-0:12.\n{second}\n\n"
                        f"## Chapter 3: Close\n\nRecording 0:28.0-0:40.0, final 0:12-0:16.\nNot approved yet.\n")
        needs = "Approved, but its cuts changed since: review it again (then \"approved\": \"{}\")."
        self.assertIn("whether a chapter changed after its approval is unknown", self.run_main(*RANGE)[0])
        review("Approved.", needs.format("bbbbbbbb"))  # the stamp was written after this review file: approved
        log, code = self.run_main(*RANGE)
        self.assertIsNone(code); self.assertNotIn("unknown", log)
        review("Approved.", needs.format("cccccccc"))
        self.assertIn("chapter 2 (\"Export\") changed after its approval", self.refused(*RANGE))
        self.assertIsNone(self.run_main("--from", "9.9", "--to", "15.8")[1])  # chapter 1 alone
        with open(path, "w", encoding="utf-8") as f: f.write("# Cut plan\n\n## Whole video\n")  # chapters refused there
        self.assertIn("are not the ones edit-plan.md reviewed", self.refused(*RANGE))

    def test_chapters_moved_since_the_review_are_refused_on_the_file_cuts_py_writes(self):
        F = chapters_fixture
        chs = [dict(c) for c in F.CHAPTERS]
        def review():
            plan, removed, maybe = cuts.decide(F.WORDS, F.EDIT, F.TOTAL, fps=60, lang="pt")
            md = cuts.report(plan, removed, maybe, F.TOTAL, fps=60, kind="long", chs=chapters.parse(chs))
            self.write(self.parent, F.WORDS, plan, dict(F.EDIT, lang="pt", chapters=chs))
            with open(os.path.join(self.parent, "edit-plan.md"), "w", encoding="utf-8") as f: f.write(md)
            return re.findall(r'"approved": "(\w+)"', md)
        for c, stamp in zip(chs, review()): c["approved"] = stamp
        P = lambda: derive.Parent(video.Video(self.parent))
        verdict = lambda: derive.check(P(), P().sentences[0].a, P().sentences[0].b).refusals
        self.write_chapters(chs); self.assertEqual(verdict(), [])       # stamps newer than the file
        review(); self.assertEqual(verdict(), [])                       # and the file that says "Approved."
        for change in (chs[:1] + chs[2:], [chs[0], dict(chs[1], at=chs[1]["at"] + 2), *chs[2:]], chs[:1]):
            self.write_chapters(change)
            self.assertIn("run cuts.py --force", " ".join(verdict()))
        self.write_chapters([dict(chs[0], title="Renamed"), *chs[1:]]); self.assertEqual(verdict(), [])

    def write_chapters(self, chs):
        with open(os.path.join(self.parent, "edit.json"), encoding="utf-8") as f: edit = json.load(f)
        media.dump(dict(edit, chapters=chs), os.path.join(self.parent, "edit.json"))

    def test_a_range_that_clips_a_piece_under_its_j_cuts_lead(self):
        # the last piece's picture waits 1.5 s, and the range keeps 0.9 s of it
        self.write(self.parent, say(("One two three.", 1.0), ("Look.", 5.0), ("Then the rest follows here.", 5.9)),
                   [{"s": 0.7, "e": 3.0}, {"s": 4.7, "e": 9.0, "j": [1.5, "both"]}], {"lang": "en"})
        out, code = self.run_main("--from", "0.7", "--to", "5.6")
        self.assertIsNone(code); self.assertIn("2 piece(s), 2 sentence(s)", out)

    def test_a_parent_without_a_crop_is_refused(self):
        source = lambda **kw: dict(PRESET, source=kw)  # over youtube-horizontal's, which has both
        self.write(self.parent, own=source(slide_crop=None))
        self.assertIn("has no slide_crop", self.refused(*RANGE))
        self.assertIsNone(self.run_main(*RANGE, "--camera-only")[1])
        self.write(self.parent, own=source(camera_crop=None))
        self.assertIn("has no camera_crop", self.refused(*RANGE, "--camera-only"))

    def test_a_replace_that_opens_a_sentence_in_lowercase_is_listed_as_the_caption_will_read(self):
        self.write(self.parent, edit=dict(EDIT, replace={"Nobody tells": "nobody tells"}))
        self.assertIn("  nobody tells you this part.", self.run_main()[0])

    def test_every_refusal_is_listed_at_once(self):
        self.write(self.parent, own={"base": "presets/camera-vertical.json"})
        code = self.refused("--from", "10.9", "--to", "32.1", "--create")
        self.assertEqual(len(code.splitlines()), 4, code)  # the header, the kind, the start, the chapter
        self.assertIn("is not a long video", code)

    def test_a_parent_without_a_plan_or_a_range_without_words_is_refused(self):
        self.assertIn("keeps no word between 26 and 29", self.refused("--from", "26", "--to", "29"))
        self.assertIn("is not before", self.refused("--from", "20", "--to", "10"))
        self.write(self.parent, plan=None)
        for argv in ((), RANGE, (*RANGE, "--create")):
            self.assertIn("no reviewed cuts", self.refused(*argv))

    def test_options_that_need_each_other(self):
        for argv in (("--from", "1"), ("--create",), ("--force", "--n", "1"), (*RANGE, "--n", "1"),
                     (*RANGE, "--create", "--force"), (*RANGE, "--create", "--n", "0")):
            with self.subTest(argv), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(self.run_main(*argv)[1], 2)


class Create(Case):
    def test_the_four_files(self):
        log = self.create()
        self.assertEqual(sorted(os.listdir(self.parent + "-short-1")),
                         ["edit.json", "preset.json", "transcript.json", "transcript.txt"])
        edit = self.read(1, "edit.json")
        carried = {"author": "ana", "lang": "en", "level": 2, "replace": {"chat GPT": "ChatGPT"}, "blur": [MAIL],
                   "jcut": [JOIN], "punch": False}
        self.assertEqual(edit, {
            "derived": {"from": self.parent, "range": [9.9, 25.4], "pieces": [[9.9, 15.8], [19.9, 22.1], [23.9, 25.4]],
                        # "Today" to "corner.", then "the export" after the retake to "minutes."
                        "words": [[8, 19], [23, 30]], "carried": carried},
            "author": "ana", "lang": "en", "level": 2, "replace": {"chat GPT": "ChatGPT"}, "blur": [MAIL],
            "jcut": [JOIN], "punch": False})
        self.assertEqual(derived.parse(edit).pieces[1], (19.9, 22.1))
        with open(os.path.join(self.parent, "transcript.json"), "rb") as f, \
                open(self.parent + "-short-1/transcript.json", "rb") as g:
            self.assertEqual(f.read(), g.read())
        self.assertEqual(self.read(1, "transcript.txt").splitlines(),
                         ["[00:10.0-00:12.3] Today we record the whole screen.",
                          "[00:13.2-00:15.5] The camera sits in a corner.",
                          "[00:20.0-00:25.1] the export chat GPT wrote takes two minutes."])
        self.assertIn("cut, intro, style (settled in the approved pieces)", log)
        self.assertIn("shots (framing judged on 16:9)", log)
        self.assertIn("chapters, max_duration (the long video's own)", log)
        self.assertIn("jcut: 1 of 2 (outside the range)", log)
        self.assertIn("from preset.json: views", log)
        self.assertIn(f"cuts.py --video '/recordings/my talk.mov' --name {self.parent}-short-1", log)

    def test_the_preset_is_vertical_with_the_parents_voice_and_look(self):
        for argv in ((), ("--camera-only",)): self.create(*RANGE, *argv)
        for n, slide in ((1, True), (2, False)):
            own = self.read(n, "preset.json")
            self.assertEqual((own["audio"], own["camera_filter"]), (AUDIO, {"mode": "warm"}))
            P = preset.load(f"{self.parent}-short-{n}/preset.json")
            self.assertEqual((preset.kind(P), preset.has_slide(P), preset.fps(P)), ("short", slide, 30))
            self.assertEqual((P["canvas"]["w"], P["canvas"]["h"]), (1080, 1920))
            self.assertEqual(render.check_source(P["source"], (1920, 1080), [], **render.camera_shape(P)), [])
        self.write(self.parent, own={k: v for k, v in PRESET.items() if k in ("base", "canvas")})
        self.create()
        self.assertEqual(sorted(self.read(3, "preset.json")), ["base", "source"])  # nothing inherited is copied

    def test_blur_boxes_near_the_range_come_along_whole(self):
        box = [10, 10, 50, 50]
        near = [[7.0, 8.0], [14.0, 16.5], [22.5, 23.0], [25.0, 40.0], [27.0, 29.0]]  # the range is 9.9-25.4, 2 s around
        far = [[1.0, 7.8], [27.5, 29.0]]
        self.write(self.parent, edit=dict(EDIT, blur=[[*t, *box] for t in near + far]))
        self.create()
        self.assertEqual(self.read(1, "edit.json")["blur"], [[*t, *box] for t in near])

    def test_a_join_at_the_edge_keeps_its_jl_cut_with_the_parent(self):
        self.write(self.parent, edit=dict(EDIT, jcut=[EDGE], lcut=[[23.0], [26.0]]))  # 26: the join 25.4 | 29.9
        self.create()
        edit = self.read(1, "edit.json")
        self.assertNotIn("jcut", edit); self.assertEqual(edit["lcut"], [[23.0]])

    def test_punch_items_stay_and_only_false_is_carried(self):
        self.write(self.parent, edit=dict(EDIT, punch=[{"at": 17.0, "punch": False}]))
        self.assertIn("shots, punch (framing", self.create())
        self.assertNotIn("punch", self.read(1, "edit.json"))

    def test_the_palette_comes_along_and_the_short_can_set_its_own(self):
        self.write(self.parent, edit=dict(EDIT, palette="graphite"))
        self.create()
        self.assertEqual(self.read(1, "edit.json")["palette"], "graphite")
        media.dump({**self.read(1, "edit.json"), "palette": "light"}, self.parent + "-short-1/edit.json")
        self.assertIn("kept as the Short has it: palette", self.create(*RANGE, "--n", "1", "--force"))
        self.assertEqual(self.read(1, "edit.json")["palette"], "light")

    def test_every_key_left_behind_has_a_reason(self):
        """A new edit.json key has to be placed: carried, or left behind and why."""
        placed = {*derive.SETTLED, *derive.FRAMING, *derive.OWN, *derive.CARRIED, *derive.SPLIT, "blur", "derived"}
        self.assertEqual(set(cuts.EDIT_KEYS) - placed, set())

    def test_a_plain_name_stays_under_videos(self):
        with mock.patch.object(video, "VIDEOS", self.tmp):
            log, code = self.run_main(*RANGE, "--create", name="long-talk")
        self.assertIsNone(code)
        self.assertEqual(self.read(1, "edit.json")["derived"]["from"], "long-talk")
        self.assertIn("--name long-talk-short-1\n", log)

    def test_the_number_is_the_first_free_one_or_the_one_asked(self):
        self.create(); self.create(*RANGE, "--n", "3"); self.create(); self.create()
        self.assertEqual(sorted(os.listdir(self.tmp)), ["long-talk"] + [f"long-talk-short-{n}" for n in (1, 2, 3, 4)])

    def test_the_pieces_are_the_same_stretch_of_the_parents_timeline(self):
        self.create()
        d = derived.parse(self.read(1, "edit.json"))
        own = timeline.Timeline([{"s": s, "e": e} for s, e in d.pieces], 60)
        self.assertEqual(own.frames, (354, 132, 90))  # 5.9, 2.2 and 1.5 s at 60 fps


class Words(Case):
    """The Short says what the long video says, on plans the real cuts.decide makes."""

    def both(self, ws, edit, fps=60):
        """The captions of the parent and of its Short over everything the parent keeps, and the Short's derived."""
        total = ws[-1]["end"] + 1.0
        plan = cuts.decide(ws, edit, total, fps=fps, lang="en")[0]
        self.write(self.parent, ws, plan, dict(edit, lang="en"))
        P = derive.Parent(video.Video(self.parent))
        cand = derive.check(P, P.sentences[0].a, P.sentences[-1].b)
        d = {"from": "x", "range": [cand.a, cand.b], "pieces": [[c["s"], c["e"]] for c in cand.pieces],
             "words": cand.words, "carried": {}}
        own = cuts.decide(ws, {"derived": d}, total, fps=30, lang="en")[0]
        text = lambda p: " ".join(cuts.caption_texts(p))
        return text(plan), text(own), d

    def test_a_removed_word_glued_to_the_next_stays_out(self):
        # the piece starts 0.1 s before "click", so it holds the middle of "Um," (4.08)
        glued = [{"w": "Um,", "start": 4.0, "end": 4.16}, {"w": "click", "start": 4.16, "end": 4.5}]
        ws = say(("We begin here.", 1.0)) + glued + say(("the big button now.", 4.6))
        for edit in ({}, {"cut": [[3.99, 4.17, "twice"]], "extra_fillers": []}):
            with self.subTest(edit):
                parent, own, d = self.both(ws, edit)
                self.assertEqual((parent, own), ("We begin here. Click the big button now.",) * 2)
                self.assertLess(next(s for s, _ in d["pieces"] if s > 3), 4.08)
                self.assertNotIn("Um", self.run_main()[0])

    def test_two_words_that_start_together_are_told_apart(self):
        w = lambda t, a, b: {"w": t, "start": a, "end": b}
        # the plan captions one of each pair, from 3.0; both, when it lists that start twice
        for pair, text, starts, said in (
                ((w("I", 3.0, 3.0), w("I", 3.0, 3.2)), "We say I click.", [0.4, 0.7, 1.0, 1.2], [0, 1, 3, 4]),
                ((w("um", 3.0, 3.0), w("I", 3.0, 3.2)), "We say I click.", [0.4, 0.7, 1.0, 1.2], [0, 1, 3, 4]),
                ((w("so.", 3.0, 3.0), w("uh", 3.0, 3.2)), "We say so. click.", [0.4, 0.7, 1.0, 1.2], [0, 1, 2, 4]),
                ((w("I", 3.0, 3.0), w("I", 3.0, 3.2)), "We say I I click.", [0.4, 0.7, 1.0, 1.0, 1.2], [0, 1, 2, 3, 4])):
            with self.subTest(text=text, pair=pair):
                ws = [w("We", 2.4, 2.7), w("say", 2.7, 3.0), *pair, w("click.", 3.2, 3.6)]
                plan = [{"s": 2.0, "e": 4.0, "ev": [[0.4, 1.6, text]], "wt": [starts]}]
                ks = derive.kept(ws, plan)
                self.assertEqual([k.n for k in ks], said)
                d = {"from": "x", "range": [2.0, 4.0], "pieces": [[2.0, 4.0]], "words": derive.runs(ks), "carried": {}}
                own = cuts.decide(ws, {"derived": d}, 5.0, fps=30, lang="en")[0]
                self.assertEqual(" ".join(cuts.caption_texts(own)).lower(), text.lower())

    def test_a_printed_end_does_not_reach_the_next_sentence(self):
        # at 24 fps the end, 2.315, is printed as frame 56 (2.33), past the middle of a "Now" with no length
        ws = [{"w": t, "start": a, "end": b} for t, a, b in (("Press", 1.0, 1.6), ("it.", 1.6, 2.315),
                                                            ("Now", 2.315, 2.315), ("wait.", 2.315, 3.0))]
        self.write(self.parent, ws, cuts.decide(ws, {}, 4.0, fps=24, lang="en")[0], {"lang": "en"},
                   dict(PRESET, canvas={"fps": 24}))
        P = derive.Parent(video.Video(self.parent))
        s = P.sentences[0]
        cand = derive.check(P, round(s.a, 2), round(s.b, 2))
        self.assertEqual((s.b > 2.33, cand.refusals, cand.words), (True, [], [[0, 1]]))

    def test_a_sentence_that_ends_on_a_word_with_no_length_keeps_it(self):
        ws = [*say(("We press the", 1.0)), {"w": "button.", "start": 2.3, "end": 2.3},
              {"w": "Now", "start": 2.3, "end": 2.5}, *say(("we wait here.", 2.55))]
        self.write(self.parent, ws, cuts.decide(ws, {}, 5.0, fps=60, lang="en")[0], {"lang": "en"})
        P = derive.Parent(video.Video(self.parent))
        self.assertEqual([s.text for s in P.sentences], ["We press the button.", "Now we wait here."])
        for s, want in zip(P.sentences, ("We press the button.", "Now we wait here.")):
            cand = derive.check(P, round(s.a, 2), round(s.b, 2))  # typed as printed
            self.assertEqual((cand.refusals, [x.text for x in cand.sentences]), ([], [want]))
            d = {"from": "x", "range": [cand.a, cand.b], "pieces": [[c["s"], c["e"]] for c in cand.pieces],
                 "words": cand.words, "carried": {}}
            own = cuts.decide(ws, {"derived": d}, 5.0, fps=30, lang="en")[0]
            self.assertEqual(" ".join(cuts.caption_texts(own)), want)

    def test_a_word_that_starts_at_a_cut_counts_once(self):
        # the caption crosses the cut at 2 s: both pieces list its two starts
        ws = [{"w": "Press", "start": 0.5, "end": 0.9}, {"w": "here.", "start": 1.999, "end": 2.4}]
        plan = [{"s": 0.0, "e": 2.0, "ev": [[0.5, 2.0, "Press here."]], "wt": [[0.5, 2.0]]},
                {"s": 2.0, "e": 3.0, "ev": [[0.0, 0.4, "Press here."]], "wt": [[-1.5, 0.0]]}]
        self.assertEqual([(k.word["w"], k.piece) for k in derive.kept(ws, plan)], [("Press", 0), ("here.", 1)])

    def test_on_many_parents_with_short_glued_words(self):
        rnd, fillers = random.Random(115), 0
        for n in range(150):
            ws, t = [], 1.0
            for i in range(40):
                w = rnd.choice(["um", "uh", "a", "a", "we", "press", "the", "button", "now"])
                if i % 8 == 7: w += "."
                d = rnd.choice([0, 0.08, 0.16, 0.16, 0.24, 0.4])  # 0: the next word starts with it
                ws.append({"w": w, "start": round(t, 2), "end": round(t + d, 2)})
                t += d + rnd.choice([0, 0, 0, 0.08, 0.5, 1.5])
            a = ws[rnd.randrange(30)]
            edit = {"cut": [[a["start"], a["end"]]], "trim": [[ws[33]["start"] + 0.05, ws[33]["end"]]]}
            parent, own, _ = self.both(ws, edit, rnd.choice([24, 30, 60]))
            fillers += sum(w["w"] in ("um", "uh") for w in ws)
            with self.subTest(n): self.assertEqual(own.lower().split(), parent.lower().split())
        self.assertGreater(fillers, 500)


class Face(Case):
    """A camera-only parent, the whole 1920x1080 recording. MediaPipe and the recording are stubbed: the face is from
    600 to 804 px of it, so the 608 px wide crop (1080 * 9 / 16 = 607.5) goes to 702 - 304 = 398 (centered: 656)."""
    CAMERA = [1920, 1080, 0, 0]
    OWN = {"base": "presets/camera-horizontal.json", "canvas": {"fps": 60}}

    def setUp(self):
        super().setUp()
        self.rec = os.path.join(self.tmp, "talk.mov")
        with open(self.rec, "w"): pass
        self.write(self.parent, own=self.OWN)
        self.times, self.opened, self.face = [], [], lambda t: (600, 804)
        for name, stub in (("face_tools", lambda warnings, who, consequence: "tools"), ("face_reader", self.reader)):
            p = mock.patch.object(derive.jcut, name, stub); p.start(); self.addCleanup(p.stop)

    def reader(self, video, crop, tools, pose=False):
        """jcut.face_reader on a face at self.face(t), recording px (None: no face in that frame; "none": no frame)."""
        self.opened.append((video, crop))

        def read(t0, t1):
            self.times.append(t0)
            at = self.face(t0)
            if at == "none": return
            yield t0, NS(face_landmarks=[[NS(x=(x - crop[2]) / crop[0], y=0.5) for x in at]] if at else [])
        return read

    def test_the_check_and_the_short_have_the_crop_on_the_face(self):
        out, code = self.run_main(*RANGE)
        self.assertIsNone(code)
        self.assertIn("608x1080 at 398,0", out)
        self.assertIn("found in 20 of 20 frames", out)
        self.assertEqual(self.opened, [(self.rec, self.CAMERA)])
        self.create()
        self.assertEqual(self.read(1, "preset.json")["source"]["camera_crop"], [608, 1080, 398, 0])
        self.assertEqual(len(self.opened), 2)  # one measure per run

    def test_it_looks_only_at_what_the_short_shows(self):
        # the first frame, then 5.9 + 2.2 + 1.5 = 9.6 s: 19 frames, 0.505 s apart from 0.253: 12 before 5.9, 4 before
        # 8.1, 3 after
        self.run_main(*RANGE)
        ts = sorted(self.times)
        self.assertEqual([sum(s <= t < e for t in ts) for s, e in ((9.9, 15.8), (19.9, 22.1), (23.9, 25.4))], [13, 4, 3])
        self.assertEqual(ts[0], 9.9); self.assertAlmostEqual(ts[1], 9.9 + 0.2526, 3)
        self.assertAlmostEqual(ts[-1], 25.4 - 0.2526, 3)

    def test_a_long_short_is_measured_on_thirty_frames(self):
        self.write(self.parent, say((" ".join(["word"] * 149 + ["stop."]), 1.0)), [{"s": 0.9, "e": 61.0}], {"lang": "en"},
                   self.OWN)
        self.assertIn("in 30 of 30 frames", self.run_main("--from", "0.9", "--to", "61")[0])

    def test_frames_without_a_face_and_faces_cut_are_counted_with_their_times(self):
        self.face = lambda t: None if t < 11 else (1200, 1402) if t > 24.9 else (600, 804)
        # no face at 9.9, 10.15 and 10.66; the last at 25.15, the one before it at 24.64
        self.assertIn("found in 17 of 20 frames; the crop's edge cuts it in 1 of them (recording s 25.1)",
                      self.run_main(*RANGE)[0])

    def test_what_can_not_be_measured_leaves_the_crop_centered_and_says_why(self):
        def no_tools(warnings, who, consequence): warnings.append(f"{who}: MediaPipe missing, {consequence}")
        gone = lambda: os.remove(self.rec)
        nameless = lambda: setattr(self, "rec", None) or self.write(self.parent, own=self.OWN)
        for why, change in (("no face found in 20 frames", lambda: setattr(self, "face", lambda t: None)),
                            ("no frame of", lambda: setattr(self, "face", lambda t: "none")),
                            ("face: MediaPipe missing", lambda: setattr(derive.jcut, "face_tools", no_tools)),
                            (f"no recording at {self.rec}", gone), ("transcript.json names no recording", nameless)):
            with self.subTest(why):
                change()
                out, code = self.run_main(*RANGE)
                self.assertIsNone(code)
                self.assertRegex(out, r"608x1080 at 656,0 .*; centered, the face was not measured \(" + re.escape(why))
        self.assertIn("cuts.py --video RECORDING.mov", self.create())

    def test_the_face_models_logs_are_not_shown(self):
        def lowest_free(): n = os.dup(2); os.close(n); return n
        log, saved = tempfile.TemporaryFile(), os.dup(2)
        free = lowest_free()
        try:
            os.dup2(log.fileno(), 2)
            with derive.quiet(): os.write(2, b"W0000 log\n")
            os.write(2, b"error\n")
            self.assertEqual(lowest_free(), free)
        finally: os.dup2(saved, 2); os.close(saved)
        with log: log.seek(0); self.assertEqual(log.read(), b"error\n")

    def test_video_names_another_file(self):
        moved = os.path.join(self.tmp, "moved.mov"); os.rename(self.rec, moved)
        log = self.create(*RANGE, "--video", moved)
        self.assertEqual(self.opened, [(moved, self.CAMERA)])
        self.assertIn(f"cuts.py --video {moved} --name", log)

    def test_only_a_camera_only_short_is_measured(self):
        self.write(self.parent)  # screen + camera: the stack
        self.assertNotIn("face", self.run_main(*RANGE)[0])
        self.assertEqual(self.opened, [])
        self.face = lambda t: (1500, 1600)  # in the window, 480x270 at 1392,762: a 152 wide crop at 1550 - 76
        self.assertIn("152x270 at 1474,762", self.run_main(*RANGE, "--camera-only")[0])
        self.assertEqual(self.opened, [(self.rec, [480, 270, 1392, 762])])


class Force(Case):
    def edit_child(self, n=1, **keys):
        """The author's review of the Short: keys set in its edit.json (None: removed)."""
        edit = {**self.read(n, "edit.json"), **keys}
        media.dump({k: v for k, v in edit.items() if v is not None}, f"{self.parent}-short-{n}/edit.json")

    def test_an_existing_folder_needs_force(self):
        self.create()
        before = files(self.parent + "-short-1")
        self.assertIn("already exists", self.refused(*RANGE, "--create", "--n", "1"))
        self.assertEqual(files(self.parent + "-short-1"), before)

    def test_it_keeps_the_shorts_decisions_and_refreshes_where_it_comes_from(self):
        self.create()
        hook, cut = {"text": "Nobody tells you this", "style": "boxed"}, [[13.1, 15.8, "slow"]]
        self.edit_child(hook=hook, cut=cut, level=3, punch=None, replace={"chat GPT": "Chat"}, jcut=[[23.0]])
        other = os.path.join(self.parent + "-short-1", "plan.json")
        media.dump([], other)
        log = self.create("--from", "13.1", "--to", "25.4", "--n", "1", "--force")
        edit = self.read(1, "edit.json")
        d = derived.parse(edit)
        self.assertEqual((d.source, d.range, d.pieces), (self.parent, (13.1, 25.4),
                                                         [(13.1, 15.8), (19.9, 22.1), (23.9, 25.4)]))
        self.assertEqual((edit["hook"], edit["cut"], edit["level"], edit["replace"]), (hook, cut, 3, {"chat GPT": "Chat"}))
        self.assertNotIn("punch", edit)               # the author turned the punch-in back on
        self.assertEqual(edit["jcut"], [[23.0]])      # and dropped the parent's J-cut for one of the Short's own
        with open(other, encoding="utf-8") as f: self.assertEqual(json.load(f), [])  # only the four files
        self.assertRegex(log, r"next: .* --force\n")  # a plan.json is there: cuts.py needs it
        self.assertTrue(self.read(1, "transcript.txt").startswith("[00:13.2"))

    def test_a_new_range_brings_its_own_items_and_drops_the_old_ones(self):
        early, late = [7.0, 7.5, 1, 1, 9, 9], [24.0, 24.5, 2, 2, 9, 9]
        self.write(self.parent, edit=dict(EDIT, blur=[early, late], jcut=[EDGE, JOIN]))
        self.create("--from", "5.6", "--to", "15.8")  # the join 9.0 | 9.9 is in it, 15.8 | 19.9 is not
        self.assertEqual([self.read(1, "edit.json")[k] for k in ("blur", "jcut")], [[early], [EDGE]])
        mine = [14.0, 14.5, 3, 3, 9, 9]
        self.edit_child(blur=[early, mine])
        self.create("--from", "13.1", "--to", "25.4", "--n", "1", "--force")
        self.assertEqual([self.read(1, "edit.json")[k] for k in ("blur", "jcut")], [[mine, late], [JOIN]])

    def test_what_changed_in_the_parent_follows_unless_the_short_decided_otherwise(self):
        """Each kind of key: new in the parent, changed, removed, against one the Short changed or dropped itself."""
        join2, moved = [23.0, 0.2, "both"], [14.0, 16.5, 700, 100, 300, 40, "e-mail"]
        self.write(self.parent, edit=dict(EDIT, replace={"a": "1", "b": "2", "c": "3", "d": "4"}))
        self.create()
        self.edit_child(replace={"a": "1", "b": "mine", "d": "4"}, hook={"text": "Try it"})   # b changed, c dropped
        parent = {k: v for k, v in EDIT.items() if k != "punch"}  # taken out of the parent since
        self.write(self.parent, edit=dict(parent, replace={"a": "9", "b": "8", "c": "3", "e": "5"}, level=4, blur=[moved],
                                          jcut=[EDGE], lcut=[join2]))
        for f in ("sfx.json", "final.mp4"): media.dump([], f"{self.parent}-short-1/{f}")
        log = self.create(*RANGE, "--n", "1", "--force")
        edit = self.read(1, "edit.json")
        self.assertEqual(edit["replace"], {"a": "9", "b": "mine", "e": "5"})
        self.assertEqual((edit["level"], edit["blur"], edit["lcut"]), (4, [moved], [join2]))
        self.assertEqual({"punch", "jcut"} & set(edit), set())
        self.assertIn("kept as the Short has it: hook, replace\n", log)
        self.assertIn("made for the old cut, check or make again: the hook, sfx.json, final.mp4\n", log)
        self.edit_child(level=None)
        self.assertIn("kept as the Short has it: hook, replace, level (dropped)\n",
                      self.create(*RANGE, "--n", "1", "--force"))
        self.assertNotIn("level", self.read(1, "edit.json"))

    def test_a_write_that_fails_leaves_no_half_folder_and_no_half_edit(self):
        full = mock.patch.object(derive.shutil, "copyfile", side_effect=OSError("disk full"))
        with full, self.assertRaises(OSError): self.create()
        self.assertEqual(os.listdir(self.tmp), ["long-talk"])
        self.create(); self.edit_child(hook={"text": "Mine"})
        before = files(self.parent + "-short-1")
        with full, self.assertRaises(OSError): self.create("--from", "13.1", "--to", "25.4", "--n", "1", "--force")
        self.assertEqual(files(self.parent + "-short-1"), before)

    def test_a_blur_box_dropped_from_the_short_comes_back(self):
        self.create()
        self.edit_child(blur=None)
        self.create(*RANGE, "--n", "1", "--force")
        self.assertEqual(self.read(1, "edit.json")["blur"], [MAIL])

    def test_force_keeps_the_shorts_own_preset(self):
        self.create()
        own = self.read(1, "preset.json"); own["source"]["slide_crop"][2] = 40; own["audio"] = {"lufs": -13}
        media.dump(own, self.parent + "-short-1/preset.json")
        self.assertIn("preset.json kept", self.create(*RANGE, "--n", "1", "--force"))
        self.assertEqual(self.read(1, "preset.json"), own)

    def test_force_frames_the_short_again_once_its_preset_is_moved_away(self):
        self.create()
        os.remove(self.parent + "-short-1/preset.json")
        self.assertNotIn("preset.json kept", self.create(*RANGE, "--n", "1", "--force"))
        self.assertEqual(self.read(1, "preset.json")["source"]["slide_crop"], [1120, 1080, 136, 0])

    def test_a_broken_derived_is_written_again(self):
        self.create()
        self.edit_child(derived={"from": self.parent, "range": [25, 9]}, cut=[[10, 11]])
        self.create(*RANGE, "--n", "1", "--force")
        edit = self.read(1, "edit.json")
        self.assertEqual((derived.parse(edit).range, edit["cut"], edit["blur"], edit["jcut"]),
                         ((9.9, 25.4), [[10, 11]], [MAIL], [JOIN]))

    def test_another_videos_folder_is_never_overwritten(self):
        self.write(self.parent + "-short-1", edit={"level": 2})
        self.create(*RANGE, "--n", "2"); self.edit_child(2, derived=dict(self.read(2, "edit.json")["derived"],
                                                                         **{"from": "another-talk"}))
        os.mkdir(self.parent + "-short-3")
        for n in ("1", "2", "3"):
            before = files(f"{self.parent}-short-{n}")
            self.assertIn("is not a Short derived from long-talk", self.refused(*RANGE, "--create", "--n", n, "--force"))
            self.assertEqual(files(f"{self.parent}-short-{n}"), before)


if __name__ == "__main__":
    unittest.main()
