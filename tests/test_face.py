"""face.py (neutral-face score) and the "auto" in thumb.py/publish.py.

    bin/test tests.test_face
"""
import contextlib, io, json, math, os, shutil, sys, tempfile, types, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import face, thumb, publish, video

WEIGHTS = face.DEFAULTS["weights"]


def quiet():
    return contextlib.redirect_stdout(io.StringIO())


class Score(unittest.TestCase):
    def test_neutral_scores_lower_than_blink_and_open_mouth(self):
        neutral = face.penalties({"eyeBlinkLeft": 0.1, "eyeBlinkRight": 0.1})
        blink = face.penalties({"eyeBlinkLeft": 0.9, "eyeBlinkRight": 0.8})
        talking = face.penalties({"jawOpen": 0.5})
        self.assertLess(face.score(neutral, WEIGHTS), face.score(blink, WEIGHTS))
        self.assertLess(face.score(neutral, WEIGHTS), face.score(talking, WEIGHTS))

    def test_pose_and_sharpness(self):
        self.assertAlmostEqual(face.penalties({}, yaw=15, pitch=0)["pose"], 0.5)
        self.assertEqual(face.penalties({}, yaw=90)["pose"], 1.0)
        self.assertEqual(face.penalties({}, sharpness=2.0)["sharpness"], 0.0)  # sharper than the median: no penalty
        self.assertAlmostEqual(face.penalties({}, sharpness=0.25)["sharpness"], 0.75)

    def test_baseline_subtracts_the_persons_normal(self):
        dets = [face.penalties({"browInnerUp": 0.4 + i / 100}) for i in range(20)] + [None]
        base = face.baseline(dets)
        self.assertAlmostEqual(base["brow"], 0.41, places=2)
        p = face.subtract_baseline(face.penalties({"browInnerUp": 0.45}, yaw=15), base)
        self.assertAlmostEqual(p["brow"], 0.04, places=2)
        self.assertAlmostEqual(p["pose"], 0.5)  # pose is not an expression: not subtracted
        self.assertEqual(face.subtract_baseline(face.penalties({}), base)["brow"], 0.0)  # never negative

    def test_smooth_uses_worst_neighbour_and_no_face_spreads(self):
        self.assertEqual(face.smooth([1, 0, 1, 0.1, 0.1, 0.1]), [1, 1, 1, 1, 0.1, 0.1])
        self.assertEqual(face.smooth([0.1, None, 0.1, 0.1]), [None, None, None, 0.1])

    def test_pick_respects_spacing_and_margins(self):
        ts = [i * 0.25 for i in range(40)]  # 10 s
        scores = [1.0] * 40
        scores[0] = 0.0; scores[8] = 0.1; scores[9] = 0.05; scores[30] = 0.2; scores[39] = 0.0
        idx = face.pick(ts, scores, 3, 1.5, start=0.5, end=9.5)
        self.assertEqual(idx[:2], [9, 30])  # 0 and 39 fall in the margin; 8 is too close to 9
        self.assertTrue(all(abs(ts[a] - ts[b]) >= 1.5 for a in idx for b in idx if a != b))

    def test_pick_puts_faces_the_strip_cuts_last(self):
        ts = [i * 0.5 for i in range(10)]
        scores = [0.1, 1, 1, 0.9, 1, 1, 0.5, 1, 1, 1]
        cut = [True] + [False] * 9  # the best score has its chin cut by the strip
        self.assertEqual(face.pick(ts, scores, 2, 1.5, cut=cut), [6, 3])
        self.assertEqual(face.pick(ts, scores, 4, 1.5, cut=cut)[-1], 0)  # still offered, after every uncut face

    def test_pose_from_matrix(self):
        a = math.radians(20)
        yaw = [[math.cos(a), 0, math.sin(a), 0], [0, 1, 0, 0], [-math.sin(a), 0, math.cos(a), 0], [0, 0, 0, 1]]
        y, p = face.pose(yaw)
        self.assertAlmostEqual(y, 20, places=3); self.assertAlmostEqual(p, 0, places=3)
        scaled = [[2 * v for v in row[:3]] + [0] for row in yaw[:3]] + [[0, 0, 0, 1]]
        self.assertAlmostEqual(face.pose(scaled)[0], 20, places=3)  # face scale does not change the angle


R = {"video": "final.mp4", "candidates": [{"t": 12.5, "score": 0.3, "face_x": 0.42},
                                          {"t": 30.0, "score": 0.4, "face_x": 0.55}],
     "all": [[10.0, 0.5, 0.40], [20.0, 0.6, 0.61], [30.0, 0.4, 0.55]]}


class ThumbAuto(unittest.TestCase):
    def test_auto_by_variant_position_and_auto_n(self):
        o = thumb.auto({"time_s": "auto", "face_x": "auto"}, R, 1)
        self.assertEqual((o["time_s"], o["face_x"]), (30.0, 0.55))
        o = thumb.auto({"time_s": "auto:1", "face_x": None}, R, 1)
        self.assertEqual((o["time_s"], o["face_x"]), (12.5, None))

    def test_face_x_auto_with_fixed_time_uses_nearest_frame(self):
        self.assertEqual(thumb.auto({"time_s": 19, "face_x": "auto"}, R, 0)["face_x"], 0.61)

    def test_missing_candidate_is_an_error(self):
        with self.assertRaises(SystemExit) as e:
            thumb.auto({"time_s": "auto:3", "face_x": None}, R, 0)
        self.assertIn("face.json has 2", str(e.exception))

    def test_validation_accepts_auto_and_rejects_junk(self):
        thumb.validate({"title": "x", "time_s": "auto", "face_x": "auto"})
        thumb.validate({"title": "x", "variants": [{"name": "A", "time_s": "auto:2"}]})
        for bad in ({"time_s": "automatic"}, {"time_s": "auto:0"}, {"time_s": 3, "face_x": "middle"}):
            with self.assertRaises(SystemExit):
                thumb.validate({"title": "x", **bad})
        self.assertEqual(thumb.auto_expressions({"title": "x", "time_s": 3, "youtube": {"face_x": "auto"}}), {"neutral"})
        self.assertEqual(thumb.auto_expressions({"title": "x", "time_s": 3}), set())

    def test_missing_face_json_explains_what_to_run(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(SystemExit) as e:
                thumb.read_face(os.path.join(d, "face.json"), "final.mp4")
            self.assertIn("face.py", str(e.exception))

    def test_face_json_of_another_strip_is_refused(self):
        # face_x/face_y are fractions of face.json's strip: on another strip (final.mp4's above the captions, now
        # clean.mp4's whole camera box) they point elsewhere
        on_final = {"x": 0, "y": 0, "w": 1080, "h": 672, "canvas": [1080, 1920]}
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "face.json")
            with open(p, "w") as f: json.dump({"video": "final.mp4", "strip": on_final, "candidates": []}, f)
            self.assertEqual(thumb.read_face(p, "final.mp4", dict(on_final))["strip"], on_final)
            with self.assertRaises(SystemExit) as e, quiet() as out:
                thumb.read_face(p, "clean.mp4", dict(on_final, h=864))
            self.assertIn("face.py", str(e.exception)); self.assertIn("face_region or layout", str(e.exception))
            self.assertIn("made from final.mp4, not clean.mp4", out.getvalue())


class Edge(unittest.TestCase):
    """A face whose landmarks reach the edge of the strip is cut by it: the layout's strip is wrong for this video."""
    P = lambda self, x, y: types.SimpleNamespace(x=x, y=y)

    def test_face_inside_the_strip(self):
        self.assertEqual(face.at_edge([self.P(0.3, 0.2), self.P(0.6, 0.8)]), ())

    def test_names_the_sides_that_cut_the_face(self):
        for pts, sides in (([(0.3, 0.2), (0.6, 0.995)], ("bottom",)), ([(0.003, 0.2), (0.6, 0.8)], ("left",)),
                           ([(0.3, -0.02), (0.6, 0.8)], ("top",)), ([(0.3, 0.2), (1.01, 1.0)], ("right", "bottom"))):
            with self.subTest(pts=pts): self.assertEqual(face.at_edge([self.P(*p) for p in pts]), sides)

    def test_warning_counts_the_frames_and_names_the_captions_on_a_bottom_cut(self):
        R = {"frames": 10, "no_face": 2, "edge_frames": 6, "edge_sides": ["bottom"],
             "candidates": [{"edge": []}, {"edge": ["bottom"]}]}
        w = face.edge_line(R)
        self.assertTrue(w.startswith("WARNING")); self.assertIn("6 of 8 frames", w); self.assertIn("1 of the 2 candidates", w)
        self.assertIn("bottom", w); self.assertIn("captions sit on the face", w)
        self.assertNotIn("captions", face.edge_line(dict(R, edge_sides=["top", "left"])))
        self.assertIn("layout.camera, --layout", w)  # no source recorded: the layout
        named = face.edge_line(dict(R, strip={"source": "face_region of videos/x/thumb.json"}))
        self.assertIn("face_region of videos/x/thumb.json", named); self.assertNotIn("--layout", named)
        self.assertIsNone(face.edge_line(dict(R, edge_frames=0, edge_sides=[])))

    def test_a_few_cut_frames_and_no_cut_candidate_is_a_note(self):
        # one frame of 242 (the author leaning out for a second): a one-line note, not a WARNING
        R = {"frames": 250, "no_face": 8, "edge_frames": 1, "edge_sides": ["left"], "candidates": [{"edge": []}] * 6}
        n = face.edge_line(R)
        self.assertTrue(n.startswith("note:")); self.assertIn("1 of 242 frames", n); self.assertNotIn("WARNING", n)
        self.assertNotIn("\n", n)

    def test_the_share_of_cut_frames_decides_both_sides_of_the_threshold(self):
        R = {"frames": 100, "no_face": 0, "edge_sides": ["top"], "candidates": [{"edge": []}]}
        at = int(face.EDGE_SHARE * 100)
        self.assertTrue(face.edge_line(dict(R, edge_frames=at)).startswith("note:"))  # at the threshold: a note
        self.assertTrue(face.edge_line(dict(R, edge_frames=at + 1)).startswith("WARNING"))

    def test_the_threshold_counts_only_the_frames_with_a_face(self):
        R = {"frames": 60, "no_face": 10, "edge_sides": ["top"], "candidates": [{"edge": []}]}
        at = int(face.EDGE_SHARE * 50)
        self.assertTrue(face.edge_line(dict(R, edge_frames=at)).startswith("note:"))
        self.assertTrue(face.edge_line(dict(R, edge_frames=at + 1)).startswith("WARNING"))

    def test_no_candidates(self):
        R = {"frames": 100, "no_face": 0, "edge_sides": ["left"], "candidates": []}
        self.assertTrue(face.edge_line(dict(R, edge_frames=1)).startswith("note:"))
        self.assertIn("0 of the 0 candidates", face.edge_line(dict(R, edge_frames=90)))

    def test_a_cut_candidate_warns_even_below_the_threshold(self):
        R = {"frames": 250, "no_face": 8, "edge_frames": 1, "edge_sides": ["left"],
             "candidates": [{"edge": []}, {"edge": ["left"]}]}
        self.assertTrue(face.edge_line(R).startswith("WARNING"))


class Expression(unittest.TestCase):
    """reaction: the same score, but an open mouth and raised brows count as good instead of bad."""
    from vtk import preset as _preset
    P = _preset.load(os.path.join(ROOT, "presets/thumbnail.json"))

    def frame_score(self, bs, expression):
        N = face.settings(self.P, expression)
        return face.score(face.toward(face.penalties(bs), expression), N["weights"])

    def test_reaction_prefers_the_open_mouth_and_raised_brows_neutral_avoids(self):
        rest, wow = {}, {"jawOpen": 0.7, "browInnerUp": 0.8}
        self.assertLess(self.frame_score(rest, "neutral"), self.frame_score(wow, "neutral"))
        self.assertLess(self.frame_score(wow, "reaction"), self.frame_score(rest, "reaction"))

    def test_a_blink_is_bad_in_both(self):
        wow = {"jawOpen": 0.7, "browInnerUp": 0.8}
        blink = dict(wow, eyeBlinkLeft=0.9, eyeBlinkRight=0.9)
        for e in face.EXPRESSIONS:
            with self.subTest(e=e): self.assertLess(self.frame_score(wow, e), self.frame_score(blink, e))

    def test_reaction_weights_come_from_the_preset_the_rest_from_neutral(self):
        N = face.settings(self.P, "reaction")
        self.assertEqual(N["weights"], {**face.DEFAULTS["weights"], **self.P["reaction"]["weights"]})
        self.assertEqual(N["fps"], self.P["neutral"]["fps"])
        self.assertEqual(face.settings(self.P, "neutral")["weights"], {**face.DEFAULTS["weights"], **self.P["neutral"]["weights"]})

    def test_each_expression_has_its_own_files(self):
        self.assertEqual(face.files("neutral"), ("face.json", "face_candidates.jpg"))
        self.assertEqual(face.files("reaction"), ("face_reaction.json", "face_reaction_candidates.jpg"))


class Cli(unittest.TestCase):
    def test_expression_reaction_is_passed_to_the_analysis(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(video, "VIDEOS", d):
            os.mkdir(os.path.join(d, "clip")); open(os.path.join(d, "clip", "final.mp4"), "w").close()
            seen = []
            def analyze(video, P, model, region, expression="neutral"): seen.append(expression); raise SystemExit("stop")
            with mock.patch.object(face, "analyze", analyze), quiet(), self.assertRaises(SystemExit):
                face.main(["--name", "clip", "--expression", "reaction"])
            self.assertEqual(seen, ["reaction"])

    def test_name_alone_reads_the_final_video_of_that_folder(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(video, "VIDEOS", d):
            with self.assertRaises(SystemExit) as e:
                face.main(["--name", "clip"])
            self.assertIn(os.path.join(d, "clip", "final.mp4"), str(e.exception))

    def test_name_takes_the_face_region_of_the_folders_thumb_json(self):
        R = {"x": 0, "y": 200, "w": 1080, "h": 900}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(video, "VIDEOS", d):
            os.mkdir(os.path.join(d, "clip")); open(os.path.join(d, "clip", "final.mp4"), "w").close()
            with open(os.path.join(d, "clip", "thumb.json"), "w") as f: json.dump({"face_region": R}, f)
            seen = []
            def analyze(video, P, model, region, **kw): seen.append(region); raise SystemExit("stop")
            with mock.patch.object(face, "analyze", analyze), quiet(), self.assertRaises(SystemExit):
                face.main(["--name", "clip"])
            self.assertEqual([{k: s[k] for k in "xywh"} for s in seen], [R])
            self.assertIn("thumb.json", seen[0]["source"])

    def test_a_video_with_views_is_read_per_stretch(self):
        # render/views.json next to clean.mp4: the pip's strip, the whole canvas on "camera", nothing on "screen"
        with tempfile.TemporaryDirectory() as d, mock.patch.object(video, "VIDEOS", d):
            v = os.path.join(d, "clip"); os.makedirs(os.path.join(v, "render"))
            open(os.path.join(v, "clean.mp4"), "w").close()
            with open(os.path.join(v, "preset.json"), "w") as f:
                json.dump({"base": os.path.join(ROOT, "presets/youtube-horizontal.json")}, f)
            with open(os.path.join(v, "render", "views.json"), "w") as f:
                json.dump([{"from": 0, "to": 2, "view": "pip"}, {"from": 2, "to": 3, "view": "camera"},
                           {"from": 3, "to": 4, "view": "screen"}], f)
            seen = []
            def analyze(video, P, model, region, expression="neutral", views=None):
                seen.append((region, views)); raise SystemExit("stop")
            with mock.patch.object(face, "analyze", analyze), quiet(), self.assertRaises(SystemExit):
                face.main(["--name", "clip"])
        region, views = seen[0]
        self.assertEqual((region["x"], region["w"]), (1392, 480))
        self.assertEqual([(a, b, view) for a, b, view, _ in views], [(0, 2, "pip"), (2, 3, "camera"), (3, 4, "screen")])
        self.assertIs(views[0][3], region)
        self.assertEqual((views[1][3]["w"], views[1][3]["h"]), (1920, 1080))
        self.assertIsNone(views[2][3])

    def test_out_without_video_is_a_usage_error(self):
        with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit):
            face.main(["--out", "x"])
        self.assertIn("--video or --name is required", err.getvalue())


class PublishUsesActualTime(unittest.TestCase):
    def test_covers_json_time_beats_thumb_auto(self):
        with open(os.path.join(ROOT, "presets", "publish.json"), encoding="utf-8") as f: P = json.load(f)
        M = {"titles": ["Title"], "description": "d", "tiktok_caption": "l", "hashtags_reason": "m",
             "hashtags": {"tiktok": ["#a"], "youtube": ["#a"]}, "cover": {"variant": "A", "reason": "neutral"}}
        T = {"variants": [{"name": "A", "vertical": {"time_s": "auto"}}]}
        md = publish.render("x", M, P, 40.0, T, [], {"A": {"vertical": {"time_s": 12.5, "face_x": None}}})
        self.assertIn("frame at ~12.5 s", md)
        self.assertNotIn("auto", publish.render("x", M, P, 40.0, T, []))  # without covers.json: does not write "~auto s"


@unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
class Sampled(unittest.TestCase):
    """face.sampled reads each stretch through its own strip and skips the "screen" ones. The video (320x180, 10 fps):
    0-1 s the pip (a blue screen, a red camera box at 232,127), 1-2 s the camera view (all red), 2-3 s the screen
    (all blue)."""

    def test_each_stretch_through_its_strip(self):
        import subprocess
        pip = {"x": 232, "y": 127, "w": 80, "h": 45, "canvas": [320, 180]}
        canvas = {"x": 0, "y": 0, "w": 320, "h": 180, "canvas": [320, 180]}
        with tempfile.TemporaryDirectory() as d:
            v = os.path.join(d, "clean.mp4")
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "color=c=blue:s=320x180:r=10:d=3,drawbox=x=232:y=127:w=80:h=45:color=red:t=fill:"
                            "enable='lt(t,1)',drawbox=x=0:y=0:w=320:h=180:color=red:t=fill:enable='gte(t,1)*lt(t,2)'",
                            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", v], check=True)
            got = list(face.sampled(v, pip, 4, 40, [(0, 1, "pip", pip), (1, 2, "camera", canvas), (2, 3, "screen", None)]))
            whole = list(face.sampled(v, pip, 4, 40))  # without views: the pip's strip throughout, as before
        self.assertEqual([round(t, 2) for t, *_ in got], [0, 0.25, 0.5, 0.75, 1, 1.25, 1.5, 1.75])
        self.assertEqual([view for _, _, view, _ in got], ["pip"] * 4 + ["camera"] * 4)
        for t, img, view, strip in got:  # the camera, red, in every frame read
            r, g, b = (int(x) for x in img[img.shape[0] // 2, img.shape[1] // 2])
            self.assertTrue(r > 150 and b < 100, (t, view, (r, g, b)))
        self.assertEqual(got[0][1].shape, (22, 40, 3)); self.assertEqual(got[4][1].shape, (22, 40, 3))
        self.assertEqual(len(whole), 12)
        self.assertEqual({view for _, _, view, _ in whole}, {None})


MODEL = os.environ.get("VTK_FACE_MODEL", face.MODEL)


@unittest.skipUnless(shutil.which("ffmpeg") and os.path.isfile(MODEL), "needs ffmpeg and models/face_landmarker.task")
class Integration(unittest.TestCase):
    def test_video_without_face_gives_clear_error(self):
        try:
            import mediapipe  # noqa: F401
        except ImportError:
            self.skipTest("mediapipe not installed")
        import subprocess
        from vtk import preset
        with tempfile.TemporaryDirectory() as d:
            v = os.path.join(d, "v.mp4")
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1080x1920:r=10:d=3",
                            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", v], check=True)
            with self.assertRaises(SystemExit) as e:
                face.analyze(v, preset.load("presets/thumbnail.json"), MODEL)
            self.assertIn("no face", str(e.exception))


if __name__ == "__main__":
    unittest.main()
