"""variants.py: an excerpt of the plan rendered N ways (hard cut, punch-in, J-cut...) to watch side by side.

    python3 -m unittest discover tests
"""
import contextlib, io, json, os, shutil, sys, tempfile, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media
from media import dump
from vtk import ff, preset, render, timeline, variants, video

PLAN = [{"s": 0.0, "e": 5.0, "ev": [[0.5, 2.0, "Primeira."], [3.0, 4.8, "Segunda ideia."]],
         "wt": [[0.5, 1.0], [3.0, 3.6]], "blur": [[1.0, 4.5, 0, 0, 10, 10]]},
        {"s": 6.0, "e": 12.0, "ev": [[0.4, 2.0, "Agora outra."], [4.0, 5.9, "Fim."]],
         "wt": [[0.4, 1.1], [4.0]], "z": 1.1, "j": [0.6, "both"]}]


class JoinRange(unittest.TestCase):
    """The excerpt itself (clipping, rebasing, snapping): tests/test_timeline.py."""

    def test_join_range_takes_ctx_on_each_side(self):
        self.assertEqual(variants.join_range(PLAN, 0, 3.0), (2.0, 9.0))


class Apply(unittest.TestCase):
    def ex(self):
        return timeline.excerpt(PLAN, 2.0, 9.0, 30)

    def test_hard_cut_removes_keys_set_to_null(self):
        plan, info = variants.apply(self.ex(), {"name": "hard", "j": None, "z": None}, 1, 30)
        self.assertNotIn("j", plan[1]); self.assertNotIn("z", plan[1])
        self.assertFalse(any(k.startswith("_") for c in plan for k in c))
        self.assertIsNone(info.get("skipped"))

    def test_other_keys_are_set_on_the_target(self):
        plan, _ = variants.apply(self.ex(), {"name": "punch", "z": 1.15}, 1, 30)
        self.assertEqual(plan[1]["z"], 1.15)
        self.assertEqual(plan[0].get("z"), None)

    def test_V_is_voice_before_picture_from_the_first_word(self):
        # B's first word at 6.4: lead = 0.4 (silence) + 0.25 = 0.65, next frame up at 30 fps
        plan, info = variants.apply(self.ex(), {"name": "J", "V": 0.25}, 1, 30)
        self.assertEqual(plan[1]["j"], [0.666667, "both"])
        self.assertEqual(info["picture_lead_s"], 0.667)
        self.assertEqual(info["lead_silence_s"], 0.4)
        plan, _ = variants.apply(self.ex(), {"name": "J", "V": 0.2, "area": "camera"}, 1, 30)
        self.assertEqual(plan[1]["j"][1], "camera")

    def test_V_longer_than_the_silent_footage_is_skipped(self):
        # A ends at 5.0, B's voice at 6.4: borrowed footage must end by 6.35 -> lead at most 1.35
        _, info = variants.apply(self.ex(), {"name": "J", "V": 1.0}, 1, 30)
        self.assertIn("silent footage", info["skipped"])

    def test_V_over_the_limit_by_under_a_frame_is_shortened_like_jcut(self):
        # limit 1.35 s; V 0.95 -> 1.35 rounds up to 1.367: floored to 1.333 (V 0.933, < 1 frame short)
        plan, info = variants.apply(self.ex(), {"name": "J", "V": 0.95}, 1, 30)
        self.assertEqual(plan[1]["j"], [1.333333, "both"])
        self.assertIsNone(info.get("skipped"))
        _, info = variants.apply(self.ex(), {"name": "J", "V": 0.97}, 1, 30)  # 1.4 frames short
        self.assertIn("silent footage", info["skipped"])

    def test_lead_that_leaves_no_picture_is_skipped(self):
        _, info = variants.apply(self.ex(), {"name": "J", "j": [3.5, "both"]}, 1, 30)  # B has 3 s here
        self.assertIn("picture", info["skipped"])

    def test_l_cut_longer_than_the_removed_gap_is_skipped(self):
        # gap 5.0 -> 6.0: B's picture 1.2 s early would show A still speaking
        _, info = variants.apply(self.ex(), {"name": "L", "j": [-1.2, "both"]}, 1, 30)
        self.assertIn("speaking", info["skipped"])

    def test_l_cut_that_crosses_the_piece_befores_own_jcut_is_skipped(self):
        # piece 1 (1 s) keeps its own J-cut: its picture starts 0.5 s late, so an L-cut of 0.6 s on piece 2
        # would switch to piece 2 before piece 1's picture even appears
        plan = [{"s": 0.0, "e": 2.0, "ev": [[0.1, 1.9, "Um."]]}, {"s": 3.0, "e": 4.0, "ev": [[0.1, 0.9, "Dois."]], "j": [0.5, "both"]},
                {"s": 5.0, "e": 8.0, "ev": [[0.2, 2.0, "Três."]]}]
        ex = timeline.excerpt(plan, 0.0, 8.0, 30)
        _, info = variants.apply(ex, {"name": "L", "j": [-0.6, "both"]}, 2, 30)
        self.assertIn("picture", info["skipped"])
        _, info = variants.apply(ex, {"name": "L", "j": [-0.3, "both"]}, 2, 30)
        self.assertIsNone(info.get("skipped"))

    def test_a_range_that_shortens_a_piece_with_a_plan_jcut_skips_every_variant(self):
        # A = 0-2 s, B = 3-6 s with a 0.5 s J-cut; --range 0,3.4 leaves B 0.4 s: the plan's own J-cut can't render.
        # Every variant is skipped before anything renders (it used to pass, then render.py exited mid-run)
        plan = [{"s": 0.0, "e": 2.0, "ev": [[0.1, 1.8, "Um."]]},
                {"s": 3.0, "e": 6.0, "ev": [[0.3, 1.5, "Dois."]], "j": [0.5, "both"]}]
        ex = timeline.excerpt(plan, 0.0, 3.4, 30)
        for v, k in (({"name": "as-is"}, None), ({"name": "punch", "piece": 0, "z": 1.1}, 0)):
            with self.subTest(v["name"]):
                _, info = variants.apply(ex, v, k, 30)
                self.assertIn("leaves no picture", info["skipped"])
        _, info = variants.apply(timeline.excerpt(plan, 0.0, 6.0, 30), {"name": "as-is"}, None, 30)
        self.assertNotIn("skipped", info)

    def test_a_variant_without_changes_needs_no_target(self):
        plan, info = variants.apply(self.ex(), {"name": "as-is"}, None, 30)
        self.assertEqual(plan[1]["j"], [0.6, "both"])
        with self.assertRaises(SystemExit):
            variants.apply(self.ex(), {"name": "x", "z": 1.1}, None, 30)

    def test_raw_negative_j_is_an_l_cut(self):
        plan, info = variants.apply(self.ex(), {"name": "L", "j": [-0.3, "both"]}, 1, 30)
        self.assertEqual(plan[1]["j"], [-0.3, "both"])
        self.assertIsNone(info.get("skipped"))

    def test_camera_only_moves_the_camera_and_refuses_the_slide(self):
        plan, _ = variants.apply(self.ex(), {"name": "J", "V": 0.25}, 1, 30, slide=False)
        self.assertEqual(plan[1]["j"], [0.666667, "camera"])
        plan, _ = variants.apply(self.ex(), {"name": "L", "j": [-0.3, "both"]}, 1, 30, slide=False)
        self.assertEqual(plan[1]["j"], [-0.3, "camera"])
        for v in ({"name": "x", "V": 0.2, "area": "slide"}, {"name": "x", "j": [0.3, "slide"]}):
            with self.assertRaises(SystemExit) as e:
                variants.apply(self.ex(), v, 1, 30, slide=False)
            self.assertIn("no slide panel", str(e.exception.code))

    def test_bad_variants_are_clear_errors(self):
        for v in ({"V": 0.2}, {"name": "a/b"}, {"name": "x", "V": 0.2, "area": "face"}, {"name": "x", "area": "camera"},
                  {"name": "x", "V": -0.2}, {"name": "x", "V": 0}, {"name": "x", "V": "long"}):
            with self.assertRaises(SystemExit):
                variants.apply(self.ex(), v, 1, 30)
        with self.assertRaises(SystemExit):  # V needs a piece before the target
            variants.apply(self.ex(), {"name": "x", "V": 0.2}, 0, 30)
        with self.assertRaises(SystemExit):
            variants.check_names([{"name": "a"}, {"name": "a"}])


class Compare(unittest.TestCase):
    def test_same_length_or_an_error(self):
        self.assertEqual(variants.mismatches({"a": (90, 144000), "b": (90, 144000)}), [])
        errs = variants.mismatches({"a": (90, 144000), "b": (91, 144000), "c": (90, 140000)})
        self.assertEqual(len(errs), 2)
        self.assertIn("b", errs[0]); self.assertIn("c", errs[1])


def frame(path, i):
    """Frame i (counted, not sought), 45x80 gray (as RGB bytes)."""
    return ff.grab(path, 0, f"select=eq(n\\,{i}),scale=45:80,format=gray", (45, 80))


def mean_diff(a, b):
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


@media.skip_without_ffmpeg
class RealRender(unittest.TestCase):
    PLAN = [{"s": 0.2, "e": 1.0, "ev": [[0.1, 0.7, "Um."]], "wt": [[0.1]]},
            {"s": 1.6, "e": 2.6, "ev": [[0.3, 0.9, "Dois três."]], "wt": [[0.3, 0.6]]}]

    @classmethod
    def setUpClass(cls):
        cls.rec = tempfile.mkdtemp()
        cls.video = media.recording(os.path.join(cls.rec, "g.mkv"))
        cls.preset = media.tiny_preset(os.path.join(cls.rec, "preset.json"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.rec)

    def setUp(self):
        self.d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.d)
        self.plan = os.path.join(self.d, "plan.json"); dump(self.PLAN, self.plan)
        self.vs = os.path.join(self.d, "v.json")
        dump([{"name": "hard"}, {"name": "punch-in", "z": 1.1}, {"name": "J0.2", "V": 0.2},
              {"name": "J1", "V": 1.0}], self.vs)
        self.out = os.path.join(self.d, "out")

    def test_every_variant_same_length_and_a_report(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            variants.main(["--preset", self.preset, "--video", self.video, "--plan", self.plan, "--join", "0",
                           "--ctx", "1.0", "--variants", self.vs, "--out", self.out, "--tag", "t"])
        files = sorted(f for f in os.listdir(self.out) if f.endswith(".mkv"))
        self.assertEqual(files, ["t_0-hard.mkv", "t_1-punch-in.mkv", "t_2-J0.2.mkv"])
        with open(os.path.join(self.out, "t_report.json"), encoding="utf-8") as f:
            rep = json.load(f)
        ok = [v for v in rep["variants"] if "skipped" not in v]
        self.assertEqual({(v["frames"], v["samples"]) for v in ok}, {(54, 54 * 1600)})  # A clipped to its 0.8 s + B's 1.0 s, 30 fps
        self.assertIn("skipped", rep["variants"][3])
        self.assertEqual(rep["join"]["removed_gap_s"], 0.6)
        self.assertFalse(os.path.exists(os.path.join(self.out, "work")))  # its .mov files can't be rm'd later
        # the J-cut moves the picture: its frames differ from the hard cut's after the join
        diff = lambda i: mean_diff(*(frame(os.path.join(self.out, f), i) for f in ("t_0-hard.mkv", "t_2-J0.2.mkv")))
        self.assertLess(diff(12), 1)    # same picture before the sound join (frame 24)
        self.assertGreater(diff(30), 3)  # after it A's picture runs on 0.5 s in the J-cut


    def test_every_variant_skipped_is_an_error(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()):
            variants.main(["--preset", self.preset, "--video", self.video, "--plan", self.plan, "--join", "0",
                           "--variants", '[{"name": "J1", "V": 1.0}]', "--out", self.out])


class Name(unittest.TestCase):
    """--name fills --preset (cuts' fallback), --plan and --out (videos/<name>/variants); explicit flags win."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.dir = os.path.join(self.tmp.name, "clip"); os.mkdir(self.dir)
        dump(PLAN, os.path.join(self.dir, "plan.json"))
        p = mock.patch.object(video, "VIDEOS", self.tmp.name); p.start(); self.addCleanup(p.stop)

    def main(self, argv):
        calls = []
        def fake(plan, P, vid, out, **kw):
            calls.append(dict(plan=plan, P=P, out=out, burn=kw.get("burn"), punch=kw.get("punch")))
            return render.RenderResult(out=out, final=None, clips=1)
        with mock.patch.object(render, "render_plan", fake), contextlib.redirect_stdout(io.StringIO()), \
                self.assertRaises(SystemExit):  # the fake render leaves no final.mov
            variants.main(argv + ["--video", "rec.mov", "--join", "0", "--variants", '[{"name": "hard"}]'])
        return calls[0]

    def test_name_fills_plan_preset_and_out(self):
        c = self.main(["--name", "clip"])
        self.assertEqual(c["plan"][0]["e"], PLAN[0]["e"])
        self.assertEqual(c["P"], preset.load(os.path.join(ROOT, "presets/tiktok-vertical.json")))
        self.assertEqual(c["out"], os.path.join(self.dir, "variants", "work", "hard"))

    def test_the_report_says_the_snapped_range_it_rendered(self):
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):  # the one variant is skipped
            variants.main(["--name", "clip", "--video", "rec.mov", "--range", "0.01,8.02",
                           "--variants", '[{"name": "L", "piece": 1, "j": [-5.0, "both"]}]'])
        with open(os.path.join(self.dir, "variants", "r0.01-8.02_report.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["range"], [0.0, 8.033])  # 0.3 and 240.6 frames at 30 fps

    def test_burn_captions_as_the_final_render(self):
        # captions.burned, as render.py's main(): a short's burned by default, edit.json's "burn_captions" wins
        self.assertTrue(self.main(["--name", "clip"])["burn"])
        dump({"burn_captions": False}, os.path.join(self.dir, "edit.json"))
        self.assertFalse(self.main(["--name", "clip"])["burn"])
        dump({"burn_captions": "no"}, os.path.join(self.dir, "edit.json"))
        with self.assertRaises(SystemExit) as e, contextlib.redirect_stdout(io.StringIO()):
            variants.main(["--name", "clip", "--video", "rec.mov", "--join", "0"])
        self.assertIn("\"burn_captions\" in edit.json must be true or false", str(e.exception.code))

    def test_no_automatic_punch_in_a_variant_states_its_own_framing(self):
        self.assertIs(self.main(["--name", "clip"])["punch"], False)

    def test_explicit_out_wins(self):
        out = os.path.join(self.tmp.name, "o")
        self.assertEqual(self.main(["--name", "clip", "--out", out])["out"], os.path.join(out, "work", "hard"))

    def test_a_missing_plan_says_to_run_cuts(self):
        os.remove(os.path.join(self.dir, "plan.json"))
        with self.assertRaises(SystemExit) as e:
            variants.main(["--name", "clip", "--video", "rec.mov", "--join", "0"])
        self.assertIn("plan.json not found: run cuts.py --name clip", str(e.exception.code))

    def test_without_name_the_flags_are_still_required(self):
        with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit):
            variants.main(["--video", "rec.mov", "--plan", "p.json", "--out", "o", "--join", "0"])
        self.assertIn("--preset or --name is required", err.getvalue())


if __name__ == "__main__":
    unittest.main()
