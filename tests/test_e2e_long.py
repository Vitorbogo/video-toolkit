"""End to end (#114): a long horizontal video from the recording to publish.md, through the scripts the edit-video
skill runs, in its order: layout.py (format), transcribe_words.py (or a fixture transcript), voice.py, cuts.py with
chapters (each approved with its stamp, as at Review 1), render.py --preview --chapter N for each chapter, then the
whole preview, the final render, postaudio.py and publish.py at level 2; then the level raised to 3 without re-running
cuts.py: the final render again, postaudio.py, thumb.py (3 variants for Test & Compare) and publish.py again.
It checks that the outputs exist and agree: 1920x1080 at the recording's fps, the .srt inside the video's timeline,
publish.md's chapter timestamps where the chapters start in the final video (read back against the .srt cue of each
chapter's first words and render/views.json's "camera" shot), no TikTok in a long video's publish.md, three 1280x720
covers.

The recording is lavfi: a 1920x1080 "screen" (testsrc2) with a "camera" window in the bottom-right corner, where
presets/youtube-horizontal.json expects it. Its speech: macOS `say`, transcribed by Parakeet, when both are there;
otherwise tone bursts where a fixture transcript puts its words. No face in it, so face.py is not run: the covers'
times are picked from render/views.json (a pip stretch and the "camera" shot), as an agent picks face.py's candidates.
No author profile is read: authors.PROFILES points at an empty folder.

Slow (about 30 s on an Apple M4): it runs only with VTK_E2E=1 (VTK_E2E_NO_SPEECH=1 takes the fixture path where `say`
and the model are). Level 4 (an illustration through HyperFrames) also needs
VTK_E2E_HYPERFRAMES=1 and Node (npx): about 30 s more.

    VTK_E2E=1 bin/test tests.test_e2e_long
"""
import contextlib, io, json, os, re, shutil, subprocess, sys, tempfile, unittest, wave
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media  # noqa: E402
from vtk import (authors, cuts, ff, illustration, layout, postaudio, publish, render, thumb,  # noqa: E402
                 timeline, transcribe_words, voice)

FPS, AR = 30, 48000
TOPICS = [
    ("Setting up", ["Today we set up a small video project from scratch.",
                    "First, um, open the terminal and create a new folder for it.",
                    "Then copy the recording into that folder and give it a clear name."]),
    ("Cutting", ["Now we cut the recording into pieces that keep the story moving.",
                 "Every long pause goes away, and so does every filler word.",
                 "The cuts are reviewed one chapter at a time, in the order they come.",
                 "Each chapter gets a short preview before the next one is reviewed."]),
    ("Publishing", ["Finally we publish the video with its chapters and its subtitles.",
                    "The description carries a timestamp for the start of each chapter.",
                    "Thanks for watching, and see you in the next one."]),
]
GAP, PAUSE, TOPIC_GAP, START = 0.7, 1.8, 1.0, 0.6  # silences between sentences (s); a long one after the first "um"
BITS = 12  # of a frame counter (recording): 4096 frames, 136 s
SAY = shutil.which("say")
MODEL = os.path.isdir(transcribe_words.MODEL)
SPEECH = bool(SAY and MODEL) and not os.environ.get("VTK_E2E_NO_SPEECH")  # 1: the fixture path on a Mac


def run_main(fn, *argv, sys_argv=None):
    """A script's main() in this process, its stdout captured -> (return value, stdout). sys_argv: for the scripts
    that read sys.argv (cuts.py, transcribe_words.py)."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), mock.patch.object(sys, "argv", sys_argv or [fn.__module__] + list(argv)):
        r = fn(*([list(argv)] if sys_argv is None else []))
    return r, out.getvalue()


def sentences():
    """[(chapter k, text)] in order."""
    return [(k, s) for k, (_, ss) in enumerate(TOPICS) for s in ss]


def place(durs):
    """Each sentence's (start, end) in the recording, from its duration, with the silences above."""
    t, out, prev = START, [], 0
    for n, ((k, text), d) in enumerate(zip(sentences(), durs)):
        if n: t += TOPIC_GAP if k != prev else (PAUSE if "um," in sentences()[n - 1][1] else GAP)
        out.append((t, t + d)); t += d; prev = k
    return out, t + 1.0


def speech(folder):
    """The recording's sound and its transcript: `say` + Parakeet, else tone bursts + fixture words.
    -> (wav path, placements, total s, fixture words or None)."""
    texts = [s for _, s in sentences()]
    if SPEECH:
        clips = []
        for n, s in enumerate(texts):
            p = os.path.join(folder, f"s{n}.aiff")
            subprocess.run([SAY, "-o", p, s], check=True)
            clips.append(ff.pcm(p, AR))
        spans, total = place([len(c) / 2 / AR for c in clips])
        words = None
    else:
        spans, total = place([len(s.split()) * 0.4 - 0.1 for s in texts])  # 0.3 s a word, 0.1 s between
        words, clips = [], []
        for s, (t0, _) in zip(texts, spans):
            for i, w in enumerate(s.split()):
                words.append({"w": w, "start": round(t0 + 0.4 * i, 3), "end": round(t0 + 0.4 * i + 0.3, 3)})
    import numpy as np
    pcm = np.zeros(int(total * AR), np.int16)
    if SPEECH:
        for c, (t0, _) in zip(clips, spans):
            a = np.frombuffer(c, np.int16); i = int(t0 * AR); pcm[i:i + len(a)] = a
    else:
        for w in words:  # a voiced burst per word: 180 Hz with harmonics, at speech level
            i, j = int(w["start"] * AR), int(w["end"] * AR)
            t = np.arange(j - i) / AR
            tone = sum(np.sin(2 * np.pi * 180 * h * t) / h for h in (1, 2, 3)) * np.hanning(j - i)
            pcm[i:j] = (tone / 1.9 * 12000).astype(np.int16)
    path = os.path.join(folder, "speech.wav")
    with wave.open(path, "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(AR); f.writeframes(pcm.tobytes())
    return path, spans, total, words


def recording(folder, wav, total, counters=()):
    """rec.mp4: a 1920x1080 screen (testsrc2) with a 480x270 camera window (testsrc, another picture) at 1392,762.
    counters: boxes (x, y, w, h) that show the frame's number in BITS black or white cells, the lowest bit first."""
    rec, graph, last = os.path.join(folder, "rec.mp4"), "[0:v][1:v]overlay=1392:762[v]", "v"
    for n, (x, y, w, h) in enumerate(counters):
        graph += (f";nullsrc=s={BITS}x1:r={FPS}:d={total:.3f},format=gray,geq=lum='255*mod(floor(N/pow(2,X)),2)',"
                  f"scale={w}:{h}:flags=neighbor,format=yuv420p[n{n}];[{last}][n{n}]overlay={x}:{y}[v{n}]")
        last = f"v{n}"
    ff.run(["-y", "-f", "lavfi", "-i", f"testsrc2=s=1920x1080:r={FPS}:d={total:.3f}",
            "-f", "lavfi", "-i", f"testsrc=s=480x270:r={FPS}:d={total:.3f}", "-i", wav,
            "-filter_complex", graph, "-map", f"[{last}]", "-map", "2:a",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", rec])
    return rec


META = {"titles": ["How to Edit a Long Video, Chapter by Chapter", "Cut a Long Video in Three Steps"],
        "description": "How to edit a long video chapter by chapter, from the recording to publishing.\n\n"
                       "Set up the project, cut it with a review per chapter, and publish it with its chapters.",
        "hashtags": {"youtube": ["#VideoEditing", "#Tutorial", "#YouTube"]},  # no TikTok: a long video's
        "hashtags_reason": "PROPOSAL: broad audience.", "lang": "en"}


@unittest.skipUnless(os.environ.get("VTK_E2E"), "slow end-to-end test: VTK_E2E=1 runs it")
@media.skip_without_ffmpeg
class LongVideo(unittest.TestCase):
    """One run of the whole flow (setUpClass); each test checks one agreement between its outputs."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        profiles = os.path.join(cls.tmp, "profile"); os.mkdir(profiles)
        cls.patch = mock.patch.object(authors, "PROFILES", profiles); cls.patch.start()
        try:
            cls.flow()
        except BaseException:
            cls.tearDownClass(); raise

    @classmethod
    def tearDownClass(cls):
        cls.patch.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def write(cls, name, data):
        with open(os.path.join(cls.v, name), "w", encoding="utf-8") as f: json.dump(data, f, ensure_ascii=False)

    @classmethod
    def read(cls, name):
        with open(os.path.join(cls.v, name), encoding="utf-8") as f:
            return json.load(f) if name.endswith(".json") else f.read()

    @classmethod
    def flow(cls):
        d, log = cls.tmp, {}
        cls.v = v = os.path.join(d, "long-talk"); os.mkdir(v)
        wav, spans, total, words = speech(d)
        cls.rec = rec = recording(d, wav, total)
        starts = [spans[[k for k, _ in sentences()].index(k)][0] for k in range(len(TOPICS))]
        cls.chapters = [{"at": 0 if k == 0 else round(t - 0.4, 1), "title": TOPICS[k][0]} for k, t in enumerate(starts)]
        cam = spans[[k for k, _ in sentences()].index(2)]  # the last chapter's first sentence: on camera
        cls.shot = {"from": round(cam[0] - 0.3, 2), "to": round(cam[1] + 0.3, 2), "view": "camera"}

        # opening questions: format (layout.py proposes), the author (none here: no profile), level 2
        _, log["layout"] = run_main(layout.main, "--name", v, "--video", rec)
        cls.write("preset.json", {"base": os.path.join(ROOT, "presets/youtube-horizontal.json"), "canvas": {"fps": FPS}})
        cls.write("edit.json", {"level": 2, "chapters": cls.chapters, "shots": [cls.shot]})
        if SPEECH:
            run_main(transcribe_words.main, sys_argv=["transcribe_words.py", "--video", rec, "--name", v])
        else:
            cls.write("transcript.json", {"clock": "pts", "lang": "en", "words": words})
        run_main(voice.main, "--name", v, "--video", rec)

        # cuts and Review 1, one chapter at a time: each approved with the stamp edit-plan.md gives
        argv = ["cuts.py", "--video", rec, "--name", v]
        run_main(cuts.main, sys_argv=argv)
        md = cls.read("edit-plan.md")
        stamps = [re.search(r'"approved": "(\w+)"', s).group(1) for s in re.split(r"^## Chapter \d", md, flags=re.M)[1:]]
        cls.write("edit.json", {"level": 2, "chapters": [dict(c, approved=s) for c, s in zip(cls.chapters, stamps)],
                                "shots": [cls.shot]})
        _, log["cuts"] = run_main(cuts.main, sys_argv=argv + ["--force"])
        cls.plan_md = cls.read("edit-plan.md")

        # preview: each chapter alone, then the whole one from the same clips
        cls.chapter_previews = [run_main(render.main, "--name", v, "--video", rec, "--preview", "--chapter", str(n))[0]
                                for n in range(1, len(TOPICS) + 1)]
        cls.preview, log["preview"] = run_main(render.main, "--name", v, "--video", rec, "--preview")

        # level 2: final, audio, publish.md (no cover at level 2)
        run_main(render.main, "--name", v, "--video", rec)
        _, log["postaudio2"] = run_main(postaudio.main, "--name", v)
        cls.write("meta.json", META)
        cls.rc2, log["publish2"] = run_main(publish.main, "--name", v)
        cls.publish2 = cls.read("publish.md")

        # level 3, cuts.py not run again: final again (clean.mp4 for the covers), audio, covers, publish.md
        cls.plan_before = cls.read("plan.json")
        edit = cls.read("edit.json"); edit["level"] = 3; cls.write("edit.json", edit)
        run_main(render.main, "--name", v, "--video", rec)
        _, log["postaudio3"] = run_main(postaudio.main, "--name", v)
        views = cls.read(os.path.join("render", "views.json"))
        mid = lambda s: round((s["from"] + s["to"]) / 2, 2)
        pip = mid(next(s for s in views if s["view"] == "pip")); camera = mid(next(s for s in views if s["view"] == "camera"))
        cls.write("thumb.json", {"title": "Edit a long video by chapter", "face_x": 0.5, "variants": [
            {"name": "v1", "time_s": pip, "layout": "screen_banner"},
            {"name": "v2", "time_s": camera, "title": "Cut by chapter, publish with chapters"},
            {"name": "v3", "time_s": camera, "layout": "boxed", "title": "Stop cutting long videos by hand"}]})
        cls.covers, log["thumb"] = run_main(thumb.main, "--name", v)
        cls.write("meta.json", dict(META, cover={"variant": "v1", "reason": "The screen reads at a glance.",
                                                 "compare": ["v1", "v2", "v3"]}))
        cls.rc3, log["publish3"] = run_main(publish.main, "--name", v)
        cls.publish3 = cls.read("publish.md")
        cls.log = log

    def plan(self):
        return self.read("plan.json")

    def final_s(self):
        return sum(timeline.Timeline(self.plan(), FPS).frames) / FPS

    def test_layout_leaves_a_short_landscape_recording_to_the_author(self):
        self.assertIn("the author's choice", self.log["layout"])
        self.assertIn("Nothing written", self.log["layout"])

    def test_raising_the_level_kept_the_plan(self):
        self.assertEqual(self.read("plan.json"), self.plan_before)

    def test_every_chapter_was_approved_at_review_1(self):
        table = re.search(r"^## Chapters.*?(?=^## )", self.plan_md, re.S | re.M).group(0)
        self.assertEqual(len(re.findall(r"^\| \d+ \|.*\| yes \|", table, re.M)), len(TOPICS), table)

    def test_the_chapter_previews_are_the_whole_previews_slices(self):
        frames = [ff.probe(r.chapter) for r in self.chapter_previews]
        for p in frames: self.assertEqual((p.w, p.h), (960, 540))
        self.assertEqual(self.preview.rendered, [])  # every clip came from the chapter previews
        self.assertEqual(sum(len(ff.frames(r.chapter)) for r in self.chapter_previews),
                         len(ff.frames(self.preview.final)))

    def test_the_final_video_is_1920x1080_at_the_recordings_fps_and_lasts_the_plan(self):
        p, rec = ff.probe(os.path.join(self.v, "final.mp4")), ff.probe(self.rec)
        self.assertEqual((p.w, p.h), (1920, 1080))
        self.assertEqual(round(p.fps), round(rec.fps))
        self.assertAlmostEqual(p.duration, self.final_s(), delta=1.5 / FPS)
        for k in ("postaudio2", "postaudio3"): self.assertIn("ok (chain", self.log[k])

    def cues(self):
        """captions.en.srt's cues -> [(start s, end s, text)]."""
        sec = lambda h, m, s, ms: int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000
        rx = r"(\d+):(\d\d):(\d\d),(\d{3}) --> (\d+):(\d\d):(\d\d),(\d{3})\n(.*?)(?:\n\n|\n?\Z)"
        return [(sec(*c[:4]), sec(*c[4:8]), c[8]) for c in re.findall(rx, self.read("captions.en.srt"), re.S)]

    def test_the_srt_lies_inside_the_final_video(self):
        text = self.read("captions.en.srt")
        spans = [(a, b) for a, b, _ in self.cues()]
        self.assertTrue(spans)
        self.assertTrue(all(a < b for a, b in spans))
        self.assertTrue(all(b1 <= a2 for (_, b1), (a2, _) in zip(spans, spans[1:])))
        self.assertGreaterEqual(spans[0][0], 0)
        self.assertLessEqual(spans[-1][1], self.final_s() + 1e-3)
        self.assertIn("Thanks for watching", text)

    def test_publish_md_carries_the_chapters_where_they_start(self):
        self.assertEqual((self.rc2, self.rc3), (0, 0), self.log["publish3"])
        # publish.md's own lines, not chapters.stamps() (the function publish.py calls): their times are read back
        # against the .srt and the views in the next test
        want = re.findall(r"^\d+:\d\d .+$", self.publish3, re.M)
        self.assertEqual([line.split(" ", 1)[1] for line in want], [t for t, _ in TOPICS])
        self.assertTrue(want[0].startswith("0:00 "))
        for md in (self.publish2, self.publish3):
            self.assertIn("\n".join(want), md)
            self.assertIn("captions.en.srt", md)
            self.assertNotIn("TikTok", md)  # a long video's meta.json has no TikTok fields, publish.md no section

    def test_publish_md_s_chapter_times_match_the_srt_and_the_views(self):
        # read back from publish.md, not chapters.stamps(): each chapter's time is where its first words are heard
        # (the .srt cue that holds them) and, for the last chapter, where the "camera" shot starts (render/views.json)
        stamps = {title: int(m) * 60 + int(s) for m, s, title in re.findall(r"^(\d+):(\d\d) (.+)$", self.publish3, re.M)}
        self.assertEqual(sorted(stamps), sorted(t for t, _ in TOPICS))
        words = lambda s: " ".join(re.sub(r"[^\w\s]", "", s.lower()).split())
        cues = self.cues()
        for title, ss in TOPICS:
            first = " ".join(words(ss[0]).split()[:3])
            start = next((a for a, _, text in cues if words(text).startswith(first)), None)
            self.assertIsNotNone(start, (title, first, cues))
            self.assertLess(abs(start - stamps[title]), 1.0, (title, start, stamps[title]))
        camera = next(s for s in self.read(os.path.join("render", "views.json")) if s["view"] == "camera")
        self.assertLess(abs(camera["from"] - stamps[TOPICS[-1][0]]), 1.0, (camera, stamps))

    def test_level_3_made_three_distinct_1280x720_covers_for_test_and_compare(self):
        names = sorted(os.path.basename(p) for p in self.covers.values())
        self.assertEqual(names, [f"cover_v{n}_16x9_1280x720.png" for n in (1, 2, 3)])
        for p in self.covers.values(): self.assertEqual(publish.png_info(p)[0], (1280, 720))
        self.assertNotIn("## Cover", self.publish2)  # level 2 makes no cover
        self.assertIn("Test & Compare", self.publish3)

    def test_the_camera_shots_covers_take_its_whole_canvas(self):
        # v2's default arrangement would enlarge the pip's 480x270 box past max_zoom (refused): it got the canvas
        self.assertIn("views:", self.log["thumb"])
        used = self.read(os.path.join("covers", "covers.json"))
        self.assertEqual(sorted(used), ["v1", "v2", "v3"])

    @unittest.skipUnless(os.environ.get("VTK_E2E_HYPERFRAMES") and shutil.which("npx"),
                         "level 4 renders an illustration with HyperFrames: VTK_E2E_HYPERFRAMES=1 and Node (npx)")
    def test_level_4_puts_an_illustration_in_place_of_the_screen(self):
        v = self.v + "-level4"  # a copy: the other tests read the level-3 video
        shutil.copytree(self.v, v)
        edit = self.read("edit.json"); edit["level"] = 4
        with open(os.path.join(v, "edit.json"), "w", encoding="utf-8") as f: json.dump(edit, f)
        run_main(illustration.main, "init", "--name", v, "--style", "cards", "--variant", "default",
                 "--duration", f"{self.final_s():.3f}")
        subprocess.run([*illustration.HF, "render", "-o", "../illustration.mp4"], cwd=os.path.join(v, "illustration"),
                       check=True, capture_output=True)
        run_main(illustration.main, "check", "--name", v)
        panel = os.path.join(v, "illustration.mp4")
        r, _ = run_main(render.main, "--name", v, "--video", self.rec, "--panel", panel)
        _, out = run_main(postaudio.main, "--name", v)
        self.assertIn("ok (chain", out)
        p = ff.probe(os.path.join(v, "final.mp4"))
        self.assertEqual((p.w, p.h, round(p.fps)), (1920, 1080, FPS))


if __name__ == "__main__":
    unittest.main()
