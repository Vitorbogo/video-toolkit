"""Edit levels (src/vtk/levels.py): the table, the refusal of an invalid level, what each script skips per level and
a real render at each level (lavfi recording), with plan.json untouched when the level goes up.

    python3 -m unittest discover tests
"""
import contextlib, io, json, os, re, shutil, sys, tempfile, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media
from media import dump
from test_cuts import PROBE, phrase, words
from vtk import cuts, face, ff, illustration, levels, postaudio, render, sfx, thumb, video, voice

SKILL = os.path.join(ROOT, ".claude", "skills", "edit-video", "SKILL.md")


class Table(unittest.TestCase):
    def test_absent_is_level_4_and_each_valid_level_reads_back(self):
        self.assertEqual(levels.of({}), 4)
        for n in (1, 2, 3, 4): self.assertEqual(levels.of({"level": n}), n)

    def test_an_invalid_level_is_refused_with_the_valid_values(self):
        for bad in (0, 5, "2", 2.5, 3.0, True, None):
            with self.assertRaises(levels.LevelError) as e: levels.of({"level": bad})
            self.assertIn("1 (cuts), 2 (basic), 3 (full), 4 (animated)", str(e.exception))
            self.assertIn(repr(bad), str(e.exception))

    def test_each_level_adds_to_the_one_below(self):
        self.assertTrue(all(1 < n <= 4 for n, _, _ in levels.STEPS.values()))  # cuts and render run at every level
        for step, (n, _, _) in levels.STEPS.items():
            self.assertEqual([levels.runs(step, lv) for lv in (1, 2, 3, 4)], [lv >= n for lv in (1, 2, 3, 4)])

    def test_the_skip_line_names_the_level_and_where_the_step_starts(self):
        self.assertEqual(levels.skipped("captions", 1), "captions: skipped: level 1 (cuts); from level 2 (basic)")
        self.assertIsNone(levels.skipped("captions", 2))

    def test_one_line_per_level_from_the_table(self):
        self.assertEqual(levels.lines(), [
            "1 cuts: silences, mistakes and repeats removed, rendered with the recording's own sound",
            "2 basic: + voice chain and loudness, captions, punch-in",
            "3 full: + zooms, sound effects, hook, cover",
            "4 animated: + illustrations"])

    def test_the_skill_shows_the_table_instead_of_its_own_copy(self):
        with open(SKILL, encoding="utf-8") as f: skill = f.read()
        self.assertIn(".venv/bin/python src/vtk/levels.py", skill)
        self.assertIn("levels.py --name <name>", skill)
        self.assertIn('"level"', skill)
        para = next(l for l in skill.splitlines() if l.startswith("**Edit level.**"))
        self.assertNotRegex(para, r"\b(below|from|level) [1-4]\b")  # which step drops where: levels.py's to say


class Folder(unittest.TestCase):
    """A videos/<name>/ folder "clip" under a temp VIDEOS, with edit.json at a level."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.dir = os.path.join(self.tmp.name, "clip"); os.makedirs(os.path.join(self.dir, "render"))
        p = mock.patch.object(video, "VIDEOS", self.tmp.name); p.start(); self.addCleanup(p.stop)

    def level(self, n, **edit):
        dump({"level": n, **edit}, os.path.join(self.dir, "edit.json"))

    def run_main(self, fn, argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out): r = fn(argv)
        return r, out.getvalue()


class LevelsCli(Folder):
    def test_prints_the_four_levels_and_the_videos_steps(self):
        self.level(2)
        r, out = self.run_main(levels.main, ["--name", "clip"])
        self.assertEqual(r, 2)
        self.assertIn("4 animated: + illustrations", out)
        self.assertIn("clip: level 2 (basic)", out)
        self.assertRegex(out, r"runs  captions \(render.py\)")
        self.assertRegex(out, r"skips  sound effects")

    def test_publish_md_is_optional_at_level_1_only(self):
        # epic #100 decision 11: at level 1 the agent asks; from level 2 on publish.md is required (#113)
        self.level(1)
        _, out = self.run_main(levels.main, ["--name", "clip"])
        self.assertIn("publish.md: optional at level 1 (cuts): ask the author; required from level 2 (basic)", out)
        for n in (2, 3, 4):
            self.assertEqual(levels.publish_md(n), "publish.md: required")

    def test_an_invalid_level_exits_naming_edit_json(self):
        self.level(7)
        with self.assertRaises(SystemExit) as e: self.run_main(levels.main, ["--name", "clip"])
        self.assertIn("edit.json", str(e.exception.code))
        self.assertIn("1 (cuts)", str(e.exception.code))


class Scripts(Folder):
    """Each script after the cuts at the level below its step: says it skipped and does nothing; at its level it
    goes on (stopped here by a missing input or a stub)."""

    class Ran(Exception): pass

    def setUp(self):
        super().setUp()
        open(os.path.join(self.dir, "render", "final.mov"), "w").close()
        dump([{"s": 0.0, "e": 9.0, "ev": []}], os.path.join(self.dir, "plan.json"))
        dump([{"t": 1.0, "sound": "click"}], os.path.join(self.dir, "sfx.json"))

    def postaudio(self, n):
        self.level(n); calls = []
        with mock.patch.object(postaudio, "run", lambda *a: calls.append(a)):
            _, out = self.run_main(postaudio.main, ["--name", "clip"])
        inp, o, audio, cues, tl, punched = calls[0]
        return postaudio.mode(audio), list(cues), out

    def test_postaudio_level_1_has_no_voice_chain_and_no_effects(self):
        mode, cues, out = self.postaudio(1)
        self.assertEqual((mode, cues), ("off", []))
        self.assertIn("voice chain and loudness: skipped: level 1 (cuts); from level 2 (basic)", out)
        self.assertIn("sound effects: skipped: level 1", out)

    def test_postaudio_level_2_has_the_chain_and_no_effects(self):
        self.assertEqual(self.postaudio(2)[:2], ("on", []))

    def test_postaudio_level_3_mixes_the_effects(self):
        self.assertEqual(self.postaudio(3)[:2], ("on", [{"t": 1.0, "sound": "click"}]))

    def test_voice_skips_at_level_1(self):
        self.level(1)
        r, out = self.run_main(voice.main, ["--name", "clip"])
        self.assertIsNone(r)
        self.assertIn("voice: voice chain and loudness: skipped: level 1", out)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "preset.json")))
        self.level(2)
        with self.assertRaises(SystemExit) as e: self.run_main(voice.main, ["--name", "clip"])
        self.assertIn("transcribe_words.py", str(e.exception.code))  # past the skip: it needs the transcript

    def test_sfx_check_skips_below_level_3(self):
        self.level(2)
        _, out = self.run_main(sfx.main, ["check", "--name", "clip"])
        self.assertIn("sfx: sound effects: skipped: level 2 (basic); from level 3 (full)", out)
        self.level(3)
        _, out = self.run_main(sfx.main, ["check", "--name", "clip"])
        self.assertIn("ok: 1 effects", out)

    def test_marks_runs_at_every_level(self):
        self.level(1)
        _, out = self.run_main(sfx.main, ["marks", "--name", "clip"])
        self.assertNotIn("skipped", out)

    def test_face_and_thumb_skip_below_level_3(self):
        open(os.path.join(self.dir, "final.mp4"), "w").close()
        self.level(2)
        for fn in (face.main, thumb.main):
            r, out = self.run_main(fn, ["--name", "clip"])
            self.assertIsNone(r)
            self.assertIn("cover: skipped: level 2 (basic); from level 3 (full)", out)
        self.level(3)
        with mock.patch.object(face, "analyze", mock.Mock(side_effect=self.Ran)), self.assertRaises(self.Ran):
            self.run_main(face.main, ["--name", "clip"])
        with self.assertRaises(SystemExit) as e: self.run_main(thumb.main, ["--name", "clip"])
        self.assertIn("thumb.json", str(e.exception.code))  # past the skip: it needs the spec

    def test_illustration_init_skips_below_level_4(self):
        argv = ["init", "--name", "clip", "--style", "s", "--variant", "v", "--duration", "3"]
        with mock.patch.object(illustration, "init", mock.Mock(side_effect=self.Ran)):
            self.level(3)
            _, out = self.run_main(illustration.main, argv)
            self.assertIn("illustration: illustrations: skipped: level 3 (full); from level 4 (animated)", out)
            self.level(4)
            with self.assertRaises(self.Ran): self.run_main(illustration.main, argv)

    def test_every_script_refuses_an_invalid_level(self):
        self.level("full")
        for fn, argv in ((postaudio.main, ["--name", "clip"]), (voice.main, ["--name", "clip"]),
                         (sfx.main, ["check", "--name", "clip"]), (thumb.main, ["--name", "clip"]),
                         (render.main, ["--name", "clip", "--video", "x.mov"])):
            with self.assertRaises(SystemExit) as e: self.run_main(fn, argv)
            self.assertIn("1 (cuts), 2 (basic), 3 (full), 4 (animated)", str(e.exception.code), fn.__module__)


class Cuts(unittest.TestCase):
    """cuts.py refuses an invalid level before the slow part, and writes the same plan.json at every level."""
    STUBS = dict(check_tools=lambda: None, audio_energy=lambda p: ([], -60.0), visual_events=lambda p: ([], []))

    def run_cuts(self, d, level):
        v = os.path.join(d, "videos", "x")
        dump({"level": level}, os.path.join(v, "edit.json"))
        argv = ["cuts.py", "--video", "v.mov", "--name", "x", "--no-scenes", "--force"]
        with mock.patch.object(cuts.workspace, "VIDEOS", os.path.join(d, "videos")), \
                mock.patch.multiple(cuts.ev, **self.STUBS), mock.patch.object(cuts.ff, "probe", PROBE), \
                mock.patch("sys.stdout", new=io.StringIO()), mock.patch.object(sys, "argv", argv):
            cuts.main()
        with open(os.path.join(v, "plan.json"), encoding="utf-8") as f: return f.read()

    def test_the_plan_is_the_same_at_every_level_and_an_invalid_one_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            v = os.path.join(d, "videos", "x"); os.makedirs(v)
            ws = words(phrase("Primeiro isso.", 0.0) + phrase("Depois aquilo.", 1.5))
            dump({"clock": "pts", "lang": "pt", "words": ws}, os.path.join(v, "transcript.json"))
            plans = {n: self.run_cuts(d, n) for n in (1, 3)}
            self.assertEqual(plans[1], plans[3])
            with self.assertRaises(SystemExit) as e: self.run_cuts(d, 5)
            self.assertIn("1 (cuts), 2 (basic), 3 (full), 4 (animated), not 5", str(e.exception.code))


@media.skip_without_ffmpeg
class RenderAtEachLevel(Folder):
    """One folder rendered at level 1, then 2, 3 and 4 (render.py --name, final): the steps each level adds, and
    plan.json never rewritten."""
    PLAN = [{"s": 0.5, "e": 1.2, "ev": [[0, 0.5, "Um dois"]]},
            {"s": 1.6, "e": 2.4, "z": 1.1, "ev": [[0, 0.6, "três"]]}]
    HOOK = {"text": "Oi", "style": "boxed", "until": 0.3}

    def setUp(self):
        super().setUp()
        self.rec = media.recording(os.path.join(self.tmp.name, "rec.mp4"))
        pp = media.tiny_preset(os.path.join(self.dir, "preset.json"))
        with open(pp, encoding="utf-8") as f: P = json.load(f)
        dump({**P, "subtitles": {"size": 18, "outline": 2, "margin_v": 30, "max_chars_per_line": 14},
              "hook": {"top": 40, "margin_x": 10, "size": 16, "size_min": 10, "pad_x": 4, "pad_y": 2, "gap": 2,
                       "rule": 1}}, pp)  # sized for the 180x320 canvas
        dump(self.PLAN, os.path.join(self.dir, "plan.json"))
        self.panel = os.path.join(self.tmp.name, "panel.mp4")
        ff.run(["-y", "-f", "lavfi", "-i", "color=c=red:s=160x150:r=30:d=2", "-pix_fmt", "yuv420p", self.panel])

    def render(self, n):
        self.level(n, hook=self.HOOK)
        return self.run_main(render.main, ["--name", "clip", "--video", self.rec, "--panel", self.panel])

    def files(self, pattern):
        return sorted(f for f in os.listdir(os.path.join(self.dir, "render", "clips")) if re.search(pattern, f))

    def zooms(self, r):
        def z(path):
            with open(path[:-4] + ".json", encoding="utf-8") as f: return json.load(f)["z"]
        return [z(p) for p in r.files]

    def test_each_level_adds_its_steps_and_the_plan_stays(self):
        with open(os.path.join(self.dir, "plan.json"), "rb") as f: plan = f.read()
        clean = os.path.join(self.dir, "clean.mp4")

        r, out = self.render(1)
        self.assertTrue(r.final)
        self.assertEqual(self.files(r"-cap"), [])  # no captions
        self.assertEqual(self.zooms(r), [1.0, 1.0])
        self.assertEqual(self.files(r"-hook"), [])
        self.assertFalse(os.path.exists(clean))
        self.assertEqual([x.split(":")[0] for x in r.skipped], ["captions", "zooms", "hook", "illustrations", "cover"])
        self.assertIn("captions: skipped: level 1 (cuts); from level 2 (basic)", out)

        r, _ = self.render(2)
        self.assertTrue(self.files(r"-cap"))
        self.assertEqual((r.rendered, self.zooms(r)), ([0, 1], [1.0, 1.0]))  # the captions redo every clip
        self.assertEqual([x.split(":")[0] for x in r.skipped], ["zooms", "hook", "illustrations", "cover"])

        r, _ = self.render(3)
        self.assertEqual(self.zooms(r), [1.0, 1.1])
        self.assertEqual(self.files(r"-hook"), [os.path.basename(r.files[0])[:-4] + "-hook.png"])  # clip 0's
        self.assertEqual(r.clean, clean)
        self.assertEqual([x.split(":")[0] for x in r.skipped], ["illustrations"])

        r, _ = self.render(4)
        self.assertEqual((r.skipped, r.rendered), ([], [0, 1]))  # the panel goes in
        with open(os.path.join(self.dir, "plan.json"), "rb") as f: self.assertEqual(f.read(), plan)

    def test_postaudio_on_the_render_level_1_has_no_voice_chain_and_level_3_mixes_the_effects(self):
        dump([{"t": 0.3, "sound": "click"}], os.path.join(self.dir, "sfx.json"))
        target = postaudio.preset.load(os.path.join(self.dir, "preset.json"))["audio"]["loudnorm"]["I"]
        got = {}
        for n in (1, 3):
            self.render(n)
            got[n] = self.run_main(postaudio.main, ["--name", "clip"])
        r, out = got[1]
        self.assertEqual(r["mode"], "off")
        self.assertIn("(no loudness target", out)
        self.assertNotIn("mixed", out)
        self.assertIn("voice chain and loudness: skipped: level 1 (cuts)", out)
        self.assertIn("sound effects: skipped: level 1 (cuts)", out)
        r3, out = got[3]
        self.assertEqual(r3["mode"], "on")
        self.assertIn("sound effects: 1 mixed", out)
        self.assertAlmostEqual(r3["I"], target, delta=postaudio.TOL_I)
        self.assertNotIn("skipped", out)

    def test_lowering_the_level_removes_a_clean_mp4_that_no_longer_matches(self):
        self.render(3)
        self.assertTrue(os.path.exists(os.path.join(self.dir, "clean.mp4")))
        self.render(2)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "clean.mp4")))


if __name__ == "__main__":
    unittest.main()
