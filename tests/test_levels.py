"""Edit levels (src/vtk/levels.py): the table and the refusal of an invalid level.

    python3 -m unittest discover tests
"""
import contextlib, io, os, sys, tempfile, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from media import dump
from test_cuts import PROBE, phrase, words
from vtk import cuts, levels, video

SKILL = os.path.join(ROOT, ".claude", "skills", "edit-video", "SKILL.md")


class Table(unittest.TestCase):
    def test_absent_is_level_4_and_each_valid_level_reads_back(self):
        self.assertEqual(levels.of({}), 4)
        for n in (1, 2, 3, 4): self.assertEqual(levels.of({"level": n}), n)

    def test_an_invalid_level_is_refused_with_the_valid_values(self):
        for bad in (0, 5, "2", 2.5, True, None):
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
            "2 basic: + voice chain and loudness, captions",
            "3 full: + zooms, sound effects, hook, cover",
            "4 animated: + illustrations"])

    def test_the_skill_shows_the_table_instead_of_its_own_copy(self):
        with open(SKILL, encoding="utf-8") as f: skill = f.read()
        self.assertIn(".venv/bin/python src/vtk/levels.py", skill)
        self.assertIn('"level"', skill)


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

    def test_an_invalid_level_exits_naming_edit_json(self):
        self.level(7)
        with self.assertRaises(SystemExit) as e: self.run_main(levels.main, ["--name", "clip"])
        self.assertIn("edit.json", str(e.exception.code))
        self.assertIn("1 (cuts)", str(e.exception.code))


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


if __name__ == "__main__":
    unittest.main()
