"""End to end (#115): a Short derived from an edited long video, through the scripts the edit-video skill runs
(shorts-from-long.md), in its order: the long video cut by cuts.py and its chapters approved with their stamps, then
derive.py (list, check, --create), and on the Short the cuts.py command it prints, the final render, postaudio.py,
thumb.py and publish.py at level 3.

It checks the outputs against the recording, not against the plan: every frame of the recording carries its number in
the camera window and on the screen (test_e2e_long.recording's counters), read back from final.mp4's pixels, and the
words are where the fixture transcript puts them. The stretch is sentences 2 to 4 of test_e2e_long.TOPICS: the "um," the
long video cut is in the first of them, and it crosses into the second chapter.

Tone bursts and a fixture transcript, so neither `say` nor a model is needed. No face in the picture: face.py is not run
and the cover's time is picked by hand. No author profile is read.

Slow (about 15 s on an Apple M4), so it runs only with VTK_E2E=1:

    VTK_E2E=1 bin/test tests.test_e2e_derive
"""
import json, os, re, shlex, shutil, sys, tempfile, unittest
from unittest import mock

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media, test_e2e_long as long_e2e  # noqa: E402
from test_derive import files  # noqa: E402
from test_e2e_long import AR, BITS, FPS, META, TOPICS, run_main  # noqa: E402
from vtk import authors, cuts, derive, ff, postaudio, publish, render, thumb, transcribe_words  # noqa: E402

# the counters: in the camera window (480x270 at 1392,762), and on the screen left of it
CAMERA, SCREEN = (1440, 870, 384, 48), (216, 500, 960, 60)
# where the Short's stack puts them, by hand from presets/tiktok-vertical.json: the camera window fills 1080x607 at 0,120
# (2.25x); the screen is the 1120x1080 left of the window, centered in its 1392 px (from x 136), in 882x850 at 99,745
# (0.7875x). A band inside each counter
ON_CANVAS = {"camera": (864, 40, 108, 397), "screen": (756, 20, 162, 1152)}
SAID = "First, open the terminal and create a new folder for it. " + TOPICS[0][1][2] + " " + TOPICS[1][1][0]
LUFS = -16  # the long video's own loudness target; the presets' is -14
SHORT_META = {"titles": ["Name the Folder First", "Where Your Recording Goes"],
              "description": "One folder, one clear name, then the cuts.",
              "tiktok_caption": "One folder, one clear name, then the cuts.",
              "hashtags": {p: ["#VideoEditing", "#Tutorial", "#YouTube"] for p in ("tiktok", "youtube")},
              "hashtags_reason": "PROPOSAL: broad audience.", "lang": "en",
              "cover": {"variant": "A", "reason": "The title reads at a glance."}}


def bare(text):
    """The words of a text, lowercase, without punctuation."""
    return re.sub(r"[^\w\s]", "", text.lower()).split()


@unittest.skipUnless(os.environ.get("VTK_E2E"), "slow end-to-end test: VTK_E2E=1 runs it")
@media.skip_without_ffmpeg
class DerivedShort(unittest.TestCase):
    """One run of the flow (setUpClass); each test checks one property of what it made."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(); cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        profiles = os.path.join(cls.tmp, "profile"); os.mkdir(profiles)
        no = mock.Mock(side_effect=AssertionError("a derived Short is never transcribed"))
        cls.transcribed = no
        for p in (mock.patch.object(authors, "PROFILES", profiles), mock.patch.object(long_e2e, "SPEECH", False),
                  mock.patch.object(transcribe_words, "main", no), mock.patch.object(transcribe_words, "load_model", no),
                  mock.patch.dict(sys.modules, {"sherpa_onnx": None})):  # None: importing it fails
            p.start(); cls.addClassCleanup(p.stop)
        cls.long_video()
        cls.short()

    @staticmethod
    def write(folder, name, data):
        with open(os.path.join(folder, name), "w", encoding="utf-8") as f: json.dump(data, f, ensure_ascii=False)

    @staticmethod
    def read(folder, name):
        with open(os.path.join(folder, name), encoding="utf-8") as f:
            return json.load(f) if name.endswith(".json") else f.read()

    @classmethod
    def long_video(cls):
        """videos/long-talk: cut, every chapter approved, its title written. Not rendered: a Short needs only its cuts."""
        cls.parent = v = os.path.join(cls.tmp, "long-talk"); os.mkdir(v)
        wav, spans, total, cls.words = long_e2e.speech(cls.tmp)
        cls.rec = rec = long_e2e.recording(cls.tmp, wav, total, (CAMERA, SCREEN))
        first = [spans[[k for k, _ in long_e2e.sentences()].index(k)][0] for k in range(len(TOPICS))]
        chapters = [{"at": 0 if k == 0 else round(t - 0.4, 1), "title": TOPICS[k][0]} for k, t in enumerate(first)]
        cls.write(v, "preset.json", {"base": os.path.join(ROOT, "presets/youtube-horizontal.json"),
                                     "canvas": {"fps": FPS}, "audio": {"loudnorm": {"I": LUFS}}})
        cls.write(v, "transcript.json", {"audio": rec, "clock": "pts", "lang": "en", "words": cls.words})
        cls.write(v, "edit.json", {"level": 3, "chapters": chapters})
        argv = ["cuts.py", "--video", rec, "--name", v]
        run_main(cuts.main, sys_argv=argv)
        stamps = re.findall(r'"approved": "(\w+)"', cls.read(v, "edit-plan.md"))
        cls.write(v, "edit.json", {"level": 3, "chapters": [dict(c, approved=s) for c, s in zip(chapters, stamps)]})
        run_main(cuts.main, sys_argv=argv + ["--force"])
        cls.write(v, "meta.json", META)

    @classmethod
    def short(cls):
        cls.before = files(cls.parent)
        # the list, then the bounds as it prints them for the first and the last sentence of the stretch
        _, listed = run_main(derive.main, "--name", cls.parent)
        a = re.search(r"([\d.]+) - +[\d.]+ +[\d.]+ s  First, open", listed).group(1)
        b = re.search(r"([\d.]+) +[\d.]+ s  Now we cut", listed).group(1)
        run_main(derive.main, "--name", cls.parent, "--from", a, "--to", b)
        _, log = run_main(derive.main, "--name", cls.parent, "--from", a, "--to", b, "--create")
        cls.v = v = cls.parent + "-short-1"
        run_main(cuts.main, sys_argv=shlex.split(re.search(r"^next: bin/py (.*)$", log, re.M).group(1)))
        run_main(render.main, "--name", v, "--video", cls.rec)
        run_main(postaudio.main, "--name", v)
        cls.write(v, "thumb.json", {"title": "Name the folder first", "face_x": 0.5,
                                    "variants": [{"name": "A", "time_s": 2.0}]})
        cls.covers, _ = run_main(thumb.main, "--name", v)
        cls.write(v, "meta.json", SHORT_META)
        cls.rc, cls.published = run_main(publish.main, "--name", v)
        cls.final = os.path.join(v, "final.mp4")
        cls.shown = {k: cls.counter(box) for k, box in ON_CANVAS.items()}

    @classmethod
    def counter(cls, box):
        """The recording's frame number in each frame of final.mp4, off the counter in box (w, h, x, y)."""
        r = ff.run(["-i", cls.final, "-vf", "crop={}:{}:{}:{}".format(*box) + f",scale={BITS}:1:flags=area,format=gray",
                    "-f", "rawvideo", "-"], binary=True)
        cells = np.frombuffer(r.stdout, np.uint8).reshape(-1, BITS)
        return (cells > 127) @ (1 << np.arange(BITS))

    def said(self):
        """The fixture's words in the stretch: sentences 2 to 4 (12, 13 and 12 words, after the first one's 10)."""
        return self.words[10:47]

    def test_it_is_a_1080x1920_video_that_lasts_the_long_videos_pieces(self):
        # by hand: the stretch opens 0.1 s before "First," (5.2 s) and ends 0.1 s before "Every" (23.2 s), the long
        # video keeping both joins; between them, the frames its plan.json keeps
        plan = self.read(self.parent, "plan.json")
        want = [f for c in plan for f in range(round(c["s"] * FPS), round(c["e"] * FPS)) if 153 <= f < 693]
        self.assertGreater(sum(b - a > 1 for a, b in zip(want, want[1:])), 0)  # at least two pieces
        p = ff.probe(self.final)
        self.assertEqual((p.w, p.h, round(p.fps)), (1080, 1920, FPS))
        self.assertAlmostEqual(p.duration, len(want) / FPS, delta=1.5 / FPS)
        self.assertEqual(self.shown["camera"].tolist(), want)

    def test_camera_and_screen_show_the_same_moment(self):
        self.assertEqual(self.shown["screen"].tolist(), self.shown["camera"].tolist())

    def test_every_word_said_is_shown_and_the_um_is_not(self):
        shown = set(self.shown["camera"].tolist())
        for w in self.said():
            inside = set(range(round(w["start"] * FPS), round(w["end"] * FPS)))
            if w["w"] == "um,": self.assertFalse(shown & inside, w)
            else: self.assertLessEqual(inside, shown, w)

    def test_the_sound_is_the_pictures(self):
        x = np.frombuffer(ff.pcm(self.final, AR), np.int16).astype(float)
        n, at = AR // FPS, {int(f): i for i, f in enumerate(self.shown["camera"])}
        level = lambda t: 20 * np.log10(np.sqrt(np.mean(x[at[round(t * FPS)] * n:][:n] ** 2)) + 1)
        loud = [level((w["start"] + w["end"]) / 2) for w in self.said() if w["w"] != "um,"]
        # 0.1 s after a sentence's last word: silence the cut kept
        quiet = [level(w["end"] + 0.1) for w in self.said() if w["w"].endswith(".")]
        self.assertGreater(min(loud) - max(quiet), 20, (loud, quiet))

    def test_the_captions_are_the_long_videos_words_without_the_um(self):
        text = lambda v: " ".join(bare(" ".join(cuts.caption_texts(self.read(v, "plan.json")))))
        self.assertEqual(text(self.v), " ".join(bare(SAID)))
        self.assertIn(text(self.v), text(self.parent))

    def test_the_review_has_nothing_to_approve_again(self):
        md = self.read(self.v, "edit-plan.md")
        self.assertIn("Opening: first word at 0.1 s", md)
        self.assertIn("## Removals\n\nNone", md)

    def test_the_voice_keeps_the_long_videos_loudness(self):
        log = ff.run(["-i", self.final, "-af", "ebur128=framelog=quiet", "-f", "null", "-"], loglevel="info").stderr
        self.assertAlmostEqual(float(re.findall(r"I: +(-[\d.]+) LUFS", log)[-1]), LUFS, delta=0.5)

    def test_nothing_was_transcribed(self):
        self.transcribed.assert_not_called()
        with open(os.path.join(self.v, "transcript.json"), "rb") as f, \
                open(os.path.join(self.parent, "transcript.json"), "rb") as g: self.assertEqual(f.read(), g.read())

    def test_the_long_videos_folder_is_untouched(self):
        self.assertEqual(files(self.parent), self.before)

    def test_it_has_a_9x16_cover(self):
        sizes = sorted(publish.png_info(p)[0] for p in self.covers.values())
        self.assertIn((1080, 1920), sizes)

    def test_publish_md_points_to_the_long_video(self):
        self.assertEqual(self.rc, 0, self.published)
        md = self.read(self.v, "publish.md")
        self.assertIn("\n## From the long video\n", md)
        section = md.split("\n## From the long video\n")[1].split("\n## ")[0]
        self.assertIn(f"Related video: pick \"{META['titles'][0]}\"", section)
        self.assertIn("`long-talk`", section)
        self.assertIn("## TikTok", md)  # a short's, which the long video has none of


if __name__ == "__main__":
    unittest.main()
