"""render.py by chapter (#112): the clips cut where each chapter starts, the cache keyed by content (a change in one
chapter re-renders only its clips), --chapter's preview of one chapter, and one sound track and one loudness pass for
the whole video.

    bin/test tests.test_render_chapters
"""
import contextlib, io, os, shutil, sys, tempfile, threading, time, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media
from media import dump
from vtk import chapters, ff, postaudio, preset, render, timeline, video

REC = {}  # the module's one 46 s recording: setUpModule

FPS = 30
# seven 6 s pieces, 0.5 s cut between each: 42 s of final video
PLAN = [{"s": 0.5 + 6.5 * i, "e": 6.5 + 6.5 * i, "ev": [[0.2, 2.0, f"Piece {i}."], [3.0, 5.5, "And more."]]}
        for i in range(7)]
# chapter 2 starts in the cut before piece 2 (a join, 12 s of final video); chapter 3 inside piece 4 (26.5 s)
CHAPTERS = [{"at": 0, "title": "One"}, {"at": 13.2, "title": "Two"}, {"at": 29.0, "title": "Three"}]
FRAMES = [(0, 360), (360, 795), (795, 1260)]  # each chapter's [f0, f1) in the final video


def long_preset():
    """youtube-horizontal (kind "long") shrunk to a 320x180 canvas over the 320x180 recording."""
    return preset.merge(preset.load(os.path.join(ROOT, "presets/youtube-horizontal.json")), {
        "canvas": {"w": 320, "h": 180, "fps": FPS},
        "source": media.shipped_source("youtube-horizontal", 320, 180),
        "layout": {"camera": {"x": 224, "y": 124, "w": 80, "h": 45}, "slide": {"x": 0, "y": 0, "w": 320, "h": 180}},
        "subtitles": {"size": 14, "outline": 2, "margin_v": 10, "x": 10, "w": 210,  # 1/6 of the preset, like the canvas
                      "max_chars_per_line": 30, "max_chars_per_event": 60}})


def setUpModule():
    if shutil.which("ffmpeg") is None: return
    REC["d"] = tempfile.mkdtemp()
    REC["path"] = media.recording(os.path.join(REC["d"], "rec.mov"), d=46, video=f"testsrc2=s=320x180:r={FPS}:d=46")


def tearDownModule():
    if REC: shutil.rmtree(REC["d"])


@media.skip_without_ffmpeg
class Chapters(unittest.TestCase):
    """One recording; each test renders into its own folder under the class's temp dir."""

    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        cls.rec = REC["path"]
        cls.P = long_preset()
        cls.chs = chapters.parse(CHAPTERS)
        Chapters.prev = Chapters.whole = None  # renders made once, when a test first asks: seeded(), by_chapter()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d)

    def render(self, out, plan=PLAN, **opts):
        with contextlib.redirect_stdout(io.StringIO()):
            return render.render_plan(plan, self.P, self.rec, os.path.join(self.d, out), **opts)

    def seeded(self, out):
        """out with the clips of PLAN's whole preview by chapter already in its cache, as after an earlier preview:
        for a test about the chapter files, not about which clips get encoded."""
        if Chapters.prev is None:
            Chapters.prev = self.render("seed", chapters=self.chs, scale=0.5, crf="30", jobs=2).out
        shutil.copytree(os.path.join(Chapters.prev, render.CLIPS), os.path.join(self.d, out, render.CLIPS))
        return out

    def chapter_of(self, r, n):
        """The chapter (from 0) clip n of r starts in."""
        f = sum(len(ff.frames(p)) for p in r.files[:n])
        return next(k for k, (a, b) in enumerate(FRAMES) if a <= f < b)

    def test_the_chapters_frames(self):
        tl = timeline.Timeline(PLAN, FPS)
        self.assertIsNone(chapters.refusal(self.chs, tl))  # they keep YouTube's rules: render uses them
        self.assertEqual([(a, b) for _, a, b in render.chapter_parts(self.chs, tl)], FRAMES)

    def test_a_cut_changed_in_chapter_2_re_renders_only_chapter_2(self):
        first = self.render("cache", chapters=self.chs, jobs=3)
        self.assertEqual(first.rendered, list(range(first.clips)))
        self.assertEqual([line.split(": ")[1] for line in first.chapters],
                         ["2 of 2 clips rendered", "3 of 3 clips rendered", "3 of 3 clips rendered"])
        plan = [dict(c) for c in PLAN]
        plan[3]["e"] = 25.5  # half a second less of piece 3: every later clip moves 15 frames earlier
        r = self.render("cache", plan, chapters=self.chs, jobs=3)
        self.assertEqual(r.rendered, [3])  # piece 3's clip, in chapter 2
        self.assertEqual(self.chapter_of(r, 3), 1)
        self.assertEqual([line.split(": ")[1] for line in r.chapters],
                         ["0 of 2 clips rendered", "1 of 3 clips rendered", "0 of 3 clips rendered"])
        kept = set(first.files) & set(r.files)
        self.assertEqual(len(kept), first.clips - 1)  # the same files, though chapter 3's moved in the timeline
        self.assertFalse(os.path.exists(first.files[3]))  # the old clip left the plan: deleted
        self.assertEqual(len(ff.frames(r.final)), 1260 - 15)
        # a new cut inside piece 2 makes one clip two: every later clip moves one place, and keeps its file
        plan = plan[:2] + [dict(plan[2], e=16.0, ev=[[0.2, 2.0, "Piece 2."]]),
                           dict(plan[2], s=16.5, ev=[[0.5, 3.0, "And more."]])] + plan[3:]
        r2 = self.render("cache", plan, chapters=self.chs, jobs=3)
        self.assertEqual((r2.clips, r2.rendered), (9, [2, 3]))
        self.assertEqual(r2.files[4:], r.files[3:])

    def by_chapter(self):
        """PLAN rendered by chapter, once for the class."""
        if Chapters.whole is None:
            Chapters.whole = self.render("by-chapter", chapters=self.chs, jobs=2)
        return Chapters.whole

    def test_joined_like_a_one_pass_render(self):
        by = self.by_chapter()
        one = self.render("one-pass")
        self.assertEqual((by.clips, one.clips), (8, 7))  # one more cut: chapter 3 starts inside piece 4
        fa, fb = ff.frames(by.final), ff.frames(one.final)
        self.assertEqual([f.pts for f in fa], [f.pts for f in fb])  # the same frames, no gap or repeat at the joins
        self.assertEqual(len(fa), 1260)
        self.assertEqual(ff.measure(by.final), (1260, 1260 * 1600))  # sound = picture, sample for sample
        self.assertEqual(ff.pcm(by.final, 48000), ff.pcm(one.final, 48000))  # one sound track, the same

    def test_one_chapters_preview_is_the_same_frames_and_sound_the_whole_render_joins(self):
        r = self.render("prev", chapters=self.chs, chapter=3, scale=0.5, crf="30", jobs=2)
        self.assertIsNone(r.final)
        self.assertEqual(r.chapter, os.path.join(self.d, "prev", "chapter03.mov"))
        self.assertEqual(r.rendered, [5, 6, 7])
        self.assertEqual(ff.probe(r.chapter)[:2], (160, 90))  # --preview's scale: 540p on a 1080p canvas
        self.assertEqual(ff.measure(r.chapter), (465, 465 * 1600))
        whole = self.render("prev", chapters=self.chs, scale=0.5, crf="30", jobs=2)
        self.assertEqual(whole.rendered, [0, 1, 2, 3, 4])  # chapter 3's clips were ready
        crc = [f.crc for f in ff.frames(whole.final)]
        self.assertEqual([f.crc for f in ff.frames(r.chapter)], crc[795:1260])
        self.assertEqual(ff.pcm(r.chapter, 48000), ff.pcm(whole.final, 48000)[795 * 1600 * 2:])  # 16-bit mono

    def test_a_whole_render_removes_the_chapter_files_of_an_older_cut(self):
        opts = dict(chapters=self.chs, scale=0.5, crf="30", jobs=2)
        self.seeded("stale")
        for n in (1, 2, 3):
            self.assertEqual(self.render("stale", chapter=n, **opts).rendered, [])  # the seed's clips: opts agree
        out = os.path.join(self.d, "stale")
        self.render("stale", **opts)  # nothing changed: every chapter file still holds the plan's cut
        self.assertTrue(all(os.path.exists(os.path.join(out, f"chapter0{n}.mov")) for n in (1, 2, 3)))
        plan = [dict(c) for c in PLAN]
        plan[3]["e"] = 25.5  # chapter 2's cut changes; chapter 3 moves in the timeline but holds the same
        self.render("stale", plan, **opts)
        self.assertEqual([os.path.exists(os.path.join(out, f"chapter0{n}.mov")) for n in (1, 2, 3)],
                         [True, False, True])
        self.assertFalse(os.path.exists(os.path.join(out, "chapter02.json")))
        self.assertFalse(os.path.exists(os.path.join(out, "list-chapter02.txt")))
        self.render("stale", plan, chapters=self.chs[:2], scale=0.5, crf="30")  # refused: no chapters any more
        self.assertFalse([f for f in os.listdir(out) if f.startswith(("chapter", "list-chapter"))])

    def test_a_whole_render_keys_only_the_chapter_files_it_finds(self):
        # a chapter's key hashes its slice of sound.wav: not worth it for a chapter file that is not there
        opts = dict(chapters=self.chs, scale=0.5, crf="30", jobs=2)
        with mock.patch.object(render, "chapter_key", wraps=render.chapter_key) as spy:
            r = self.render(self.seeded("lazy"), **opts)
        self.assertEqual((spy.call_count, r.rendered), (0, []))
        self.render("lazy", chapter=2, **opts)
        with mock.patch.object(render, "chapter_key", wraps=render.chapter_key) as spy:
            self.render("lazy", **opts)
        self.assertEqual([c.args[2] for c in spy.call_args_list], [(360 * 1600, 795 * 1600)])  # chapter 2's samples
        self.assertTrue(os.path.exists(os.path.join(self.d, "lazy", "chapter02.mov")))  # its key still matches

    def test_a_chapter_file_from_before_its_key_is_removed_by_a_whole_render(self):
        out = os.path.join(self.d, self.seeded("old-chapter"))
        with open(os.path.join(out, "chapter01.mov"), "w") as f: f.write("old")
        r = self.render("old-chapter", chapters=self.chs, scale=0.5, crf="30", jobs=2)
        self.assertEqual(r.rendered, [])  # the seed's clips: the options agree
        self.assertFalse(os.path.exists(os.path.join(out, "chapter01.mov")))

    def test_a_chapter_the_video_does_not_have_is_refused(self):
        for chs, n, why in ((self.chs, 4, "chapters 1 to 3"), ([], 1, "no chapters"),
                            (self.chs[:2], 1, "YouTube's rules")):  # two chapters: refused, as cuts.py does
            with self.subTest(why), self.assertRaises(render.RenderError) as e:
                self.render("refused", chapters=chs, chapter=n)
            self.assertIn(why, str(e.exception))

    def test_refused_chapters_cut_nothing(self):
        r = self.render("refused-whole", chapters=self.chs[:2], budget=0)  # the clips are planned, none encoded
        self.assertEqual((r.clips, r.chapters), (7, []))

    def test_the_voice_chain_and_loudness_run_on_the_whole_video(self):
        r = self.by_chapter()
        seen, measure = [], postaudio.measure
        def spy(inp, af, base):
            seen.append(ff.probe(inp).duration); return measure(inp, af, base)
        with mock.patch.object(postaudio, "measure", spy), contextlib.redirect_stdout(io.StringIO()):
            got = postaudio.run(r.final, os.path.join(self.d, "audio.mp4"), self.P["audio"])
        self.assertEqual(got["normalization_type"], "linear")  # one gain for the whole video
        self.assertTrue(seen)
        for d in seen:  # pass 1 and the result: always the whole joined video, never a chapter
            self.assertAlmostEqual(d, 42.0, delta=0.05)


@media.skip_without_ffmpeg
class ChapterCli(unittest.TestCase):
    """render.py --name ... --preview --chapter N on a long video's folder."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.dir = os.path.join(self.tmp.name, "talk"); os.makedirs(self.dir)
        p = mock.patch.object(video, "VIDEOS", self.tmp.name); p.start(); self.addCleanup(p.stop)
        self.rec = REC["path"]
        dump(long_preset(), os.path.join(self.dir, "preset.json"))
        dump(PLAN, os.path.join(self.dir, "plan.json"))
        dump({"chapters": CHAPTERS}, os.path.join(self.dir, "edit.json"))

    def main(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            r = render.main(["--name", "talk", "--video", self.rec, *argv])
        return r, out.getvalue()

    def test_one_chapters_preview(self):
        r, out = self.main("--preview", "--chapter", "1", "--jobs", "2")
        self.assertEqual(r.chapter, os.path.join(self.dir, "render_prev", "chapter01.mov"))
        self.assertEqual(ff.measure(r.chapter), (360, 360 * 1600))
        self.assertIn('chapter 1 "One" (0.0-12.0 s): 2 of 2 clips rendered', out)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "render_prev", "final.mov")))
        with self.assertRaises(SystemExit) as e:
            self.main("--preview", "--chapter", "9")
        self.assertIn("chapters 1 to 3", str(e.exception))

    def test_a_chapter_render_starts_by_deleting_its_older_file(self):
        prev = os.path.join(self.dir, "render_prev")
        os.makedirs(prev)
        for f in ("chapter02.mov", "list-chapter02.txt"):
            with open(os.path.join(prev, f), "w") as fh: fh.write("old")
        with mock.patch.object(render, "concat"):  # the clips ready, the join not done: no chapter02.mov this run
            r, _ = self.main("--preview", "--chapter", "2")
        for f in ("chapter02.mov", "list-chapter02.txt"):
            self.assertFalse(os.path.exists(os.path.join(prev, f)), f)

    def test_chapter_goes_with_preview(self):
        with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit):
            self.main("--chapter", "1")
        self.assertIn("--chapter goes with --preview", err.getvalue())
        self.assertFalse(os.path.exists(os.path.join(self.dir, "render")))

    def test_a_short_has_no_chapters(self):
        media.tiny_preset(os.path.join(self.dir, "preset.json"))  # vertical: kind "short"
        with self.assertRaises(SystemExit) as e:
            self.main("--preview", "--chapter", "1")
        self.assertIn("no chapters", str(e.exception))


@media.skip_without_ffmpeg
class Pool(unittest.TestCase):
    """--jobs N on a short (tiny preset): the first failure stops the clips not yet started, --budget, and two clips
    with the same hash encoded once."""
    PLAN = [{"s": 0.1 + 0.5 * i, "e": 0.5 + 0.5 * i, "ev": []} for i in range(6)]

    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        cls.rec = media.recording(os.path.join(cls.d, "rec.mov"), d=4)
        cls.P = preset.load(media.tiny_preset(os.path.join(cls.d, "tiny.json")))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d)

    def render(self, out, plan=None, run=None, **opts):
        """render_plan with ff.run wrapped: run(args, real, first) handles each clip's encode (real() runs it, first:
        the first encode to start). -> (result or exception, the
        clip encodes started)."""
        started, lock, real = [], threading.Lock(), ff.run
        def wrap(args, *a, **k):
            if os.sep + render.CLIPS + os.sep not in args[-1]: return real(args, *a, **k)
            with lock: started.append(args[-1]); first = len(started) == 1
            return (run or (lambda args, go, first: go()))(args, lambda: real(args, *a, **k), first)
        with mock.patch.object(ff, "run", wrap), contextlib.redirect_stdout(io.StringIO()):
            try: res = render.render_plan(plan or self.PLAN, self.P, self.rec, os.path.join(self.d, out), **opts)
            except BaseException as e: res = e
        return res, started

    def test_the_first_failure_stops_the_clips_not_yet_started(self):
        for exc in (ff.FFmpegError("boom"), KeyboardInterrupt()):
            with self.subTest(type(exc).__name__):
                beside = threading.Event()
                def run(args, real, first):
                    # fail only once the clip beside it has started: under load (a parallel suite) the second
                    # worker may not have reached ff.run yet
                    if first: beside.wait(10); raise exc
                    beside.set(); time.sleep(0.3); return real()
                res, started = self.render(f"fail-{type(exc).__name__}", run=run, jobs=2)
                self.assertIsInstance(res, render.RenderError if isinstance(exc, ff.FFmpegError) else KeyboardInterrupt)
                self.assertEqual(len(started), 2)  # the failed clip and the one running beside it; 4 never started

    def test_budget_with_jobs(self):
        def run(args, real, first):
            time.sleep(0.4); return real()
        res, started = self.render("budget", run=run, jobs=2, budget=0.3)
        self.assertEqual((res.rendered, res.final, len(started)), ([0, 1], None, 2))  # none starts after 0.3 s
        res, started = self.render("budget", jobs=2)
        self.assertEqual(res.rendered, [2, 3, 4, 5])
        self.assertIsNotNone(res.final)

    def test_two_clips_with_the_same_hash_are_encoded_once(self):
        res, started = self.render("same", self.PLAN[:2] + [self.PLAN[0]], jobs=3)
        self.assertEqual(res.rendered, [0, 1, 2])
        self.assertEqual(len(started), 2)
        self.assertEqual(res.files[0], res.files[2])
        self.assertEqual(len(ff.frames(res.final)), 36)  # 3 x 12 frames: the shared clip joined twice


if __name__ == "__main__":
    unittest.main()
