"""Sound effects: times in the final video, sfx.json validation and the mix in postaudio.

    python3 -m unittest discover tests
"""
import contextlib, io, json, os, re, sys, tempfile, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import sfx, timeline, video


def T(plan):
    return timeline.Timeline(plan, 30)


class Check(unittest.TestCase):
    def test_valid_list(self):
        self.assertEqual(sfx.check([{"t": 1.0, "sound": "whoosh-short"}, {"t": 7.0, "sound": "pop-blip", "vol": 0.2}], 10), [])

    def test_unknown_sound_and_outside_the_video(self):
        errors = sfx.check([{"t": 1.0, "sound": "pop"}, {"t": 99.0, "sound": "click"}], 10)
        self.assertTrue(any("'pop'" in e for e in errors))
        self.assertTrue(any("outside the video" in e for e in errors))

    def test_old_portuguese_names_say_the_new_one(self):
        errors = sfx.check([{"t": 1.0, "som": "clique"}, {"t": 5.0, "sound": "whoosh-curto"}], 10)
        self.assertTrue(any("'som'" in e and "'sound'" in e for e in errors), errors)
        self.assertTrue(any("'whoosh-short'" in e for e in errors), errors)

    def test_whoosh_on_a_jcut_join(self):
        plan = [{"s": 0.0, "e": 4.0, "ev": []}, {"s": 5.0, "e": 9.0, "ev": [], "j": [0.5, "both"]}]
        errors = sfx.check([{"t": 4.2, "sound": "whoosh-short"}], 10, T(plan))
        self.assertTrue(any("J-cut" in e and "one transition per join" in e for e in errors), errors)
        self.assertEqual(sfx.check([{"t": 4.2, "sound": "pop-blip"}], 10, T(plan)), [])
        self.assertEqual(sfx.check([{"t": 4.2, "sound": "whoosh-short"}], 10, T([dict(c, j=None) for c in plan])), [])

    def test_two_whooshes_on_one_plain_join_are_reported_once(self):
        plan = [{"s": 0.0, "e": 4.0, "ev": []}, {"s": 5.0, "e": 9.0, "ev": []}]
        errors = sfx.check([{"t": 3.8, "sound": "whoosh-short"}, {"t": 4.2, "sound": "whoosh-short"}], 10, T(plan))
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("apart", errors[0])

    def test_with_the_timeline_the_duration_is_the_plans(self):
        plan = [{"s": 0.0, "e": 4.0, "ev": []}, {"s": 5.0, "e": 9.0, "ev": []}]  # 8 s video
        self.assertEqual(sfx.check([{"t": 8.5, "sound": "click"}], tl=T(plan)), ["#0: t=8.5 outside the video"])
        self.assertEqual(sfx.check([{"t": 7.9, "sound": "click"}], tl=T(plan)), [])

    def test_effects_too_close(self):
        errors = sfx.check([{"t": 1.0, "sound": "click"}, {"t": 3.0, "sound": "pop-blip"}])
        self.assertTrue(any("less than" in e for e in errors))


class Mix(unittest.TestCase):
    def test_whoosh_starts_early_to_hit_on_time(self):
        f = sfx.mix_filter([{"t": 11.0, "sound": "whoosh-short"}])
        hit = sfx.CATALOG["whoosh-short"]["hit"]
        self.assertIn(f"[1:a]adelay={int(round((11.0 - hit) * 1000))}:all=1", f)
        self.assertIn("amix=inputs=2:normalize=0:duration=first[mix]", f)

    def test_list_vol_overrides_the_default(self):
        self.assertIn("volume=0.1[s0]", sfx.mix_filter([{"t": 2.0, "sound": "click", "vol": 0.1}]))

    def test_catalog_has_a_file_for_each_sound(self):
        for sound in sfx.CATALOG:
            self.assertTrue(os.path.exists(sfx.path(sound)), sound)

    def test_the_skill_says_when_to_use_each_sound_in_the_catalog(self):
        # the code owns the sound names, the skill when to use each (CODING_STANDARDS rule 5): one row per sound
        with open(os.path.join(ROOT, ".claude", "skills", "sound-effects", "SKILL.md"), encoding="utf-8") as f:
            self.assertEqual(sorted(table_sounds(f.read())), sorted(sfx.CATALOG))
        self.assertEqual(table_sounds("| `whoosh-short` | change of topic |\n| `pop-new` | x |\n`click` in prose"),
                         ["whoosh-short", "pop-new"])


def table_sounds(text):
    """The sounds named in the first column of a markdown table (the skill's "Sounds")."""
    return re.findall(r"^\| `([\w-]+)` \|", text, re.M)


class Name(unittest.TestCase):
    """marks|check --name read videos/<name>/plan.json and sfx.json; explicit flags win."""
    PLAN = [{"s": 0.0, "e": 4.0, "ev": [[0.5, 2.0, "Oi."]]}, {"s": 6.0, "e": 9.0, "ev": [[0.2, 1.5, "Fim."]]}]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.dir = os.path.join(self.tmp.name, "clip"); os.mkdir(self.dir)
        self.write("plan.json", self.PLAN)
        p = mock.patch.object(video, "VIDEOS", self.tmp.name); p.start(); self.addCleanup(p.stop)

    def write(self, name, data):
        with open(os.path.join(self.dir, name), "w") as f: json.dump(data, f)

    def main(self, argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            try: sfx.main(argv)
            except SystemExit: pass
        return out.getvalue()

    def test_marks_name_prints_the_marks_of_the_folders_plan(self):
        self.assertEqual(self.main(["marks", "--name", "clip"]),
                         self.main(["marks", "--plan", os.path.join(self.dir, "plan.json")]))
        self.assertIn("piece 01     4.00s -    7.00s", self.main(["marks", "--name", "clip"]))

    def test_fps_comes_from_the_preset_next_to_the_plan(self):
        # piece 0 is 4.03 s: 121 frames at 30 fps (4.03 s), 101 at 25 fps (4.04 s)
        self.write("plan.json", [dict(self.PLAN[0], e=4.03), self.PLAN[1]])
        self.assertIn("piece 01     4.03s", self.main(["marks", "--name", "clip"]))  # base preset: 30 fps
        self.write("preset.json", {"base": "presets/tiktok-vertical.json", "canvas": {"fps": 25}})
        self.assertIn("piece 01     4.04s", self.main(["marks", "--name", "clip"]))
        base = os.path.join(ROOT, "presets", "tiktok-vertical.json")
        self.assertIn("piece 01     4.03s", self.main(["marks", "--name", "clip", "--preset", base]))

    def test_a_plan_render_would_refuse_is_a_clean_error(self):
        self.write("plan.json", [self.PLAN[0], dict(self.PLAN[1], j=[5.0, "both"])])
        with self.assertRaises(SystemExit) as e, contextlib.redirect_stdout(io.StringIO()):
            sfx.main(["marks", "--name", "clip"])
        self.assertIn("sfx: piece 1: J-cut lead", str(e.exception.code))

    def test_check_name_checks_sfx_json_against_the_plan(self):
        self.write("sfx.json", [{"t": 2.0, "sound": "click"}, {"t": 8.0, "sound": "click"}])  # the video is 7 s
        out = self.main(["check", "--name", "clip"])
        self.assertIn("#1: t=8.0 outside the video", out)

    def test_check_name_refuses_a_whoosh_on_a_join_the_final_render_punched(self):
        self.write("sfx.json", [{"t": 4.0, "sound": "whoosh-short"}])
        self.assertEqual(self.main(["check", "--name", "clip"]), "ok: 1 effects\n")
        os.mkdir(os.path.join(self.dir, "render"))
        self.write(os.path.join("render", "punch.json"), {"lines": [], "joins": [{"n": 0, "t": 4.0}]})
        out = self.main(["check", "--name", "clip"])
        self.assertIn("#0: whoosh at 4.0s on the join 4.00s-4.00s, which has punch-in and whoosh", out)
        self.assertIn("run render.py again", out)

    def test_check_explicit_sfx_wins(self):
        self.write("sfx.json", [{"t": 8.0, "sound": "click"}])
        other = os.path.join(self.tmp.name, "other.json")
        with open(other, "w") as f: json.dump([{"t": 2.0, "sound": "click"}], f)
        self.assertEqual(self.main(["check", "--name", "clip", "--sfx", other]), "ok: 1 effects\n")

    def test_a_missing_file_is_a_clean_error_naming_it(self):
        for argv, msg in ((["check", "--name", "clip"], "sfx.json not found"),
                          (["marks", "--name", "nothing"], "plan.json not found: run cuts.py --name nothing")):
            with self.subTest(argv=argv), self.assertRaises(SystemExit) as e:
                sfx.main(argv)
            self.assertIn(msg, str(e.exception.code))

    def test_check_name_without_a_plan_refuses(self):
        os.remove(os.path.join(self.dir, "plan.json")); self.write("sfx.json", [{"t": 8.0, "sound": "click"}])
        with self.assertRaises(SystemExit) as e:
            sfx.main(["check", "--name", "clip"])
        self.assertIn("plan.json not found: run cuts.py --name clip", str(e.exception.code))

    def test_check_without_name_or_plan_runs_the_basic_check(self):
        self.write("sfx.json", [{"t": 8.0, "sound": "click"}])
        self.assertEqual(self.main(["check", "--sfx", os.path.join(self.dir, "sfx.json")]), "ok: 1 effects\n")

    def test_without_name_the_flags_are_still_required(self):
        with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit):
            sfx.main(["check"])
        self.assertIn("--sfx or --name is required", err.getvalue())


if __name__ == "__main__":
    unittest.main()
