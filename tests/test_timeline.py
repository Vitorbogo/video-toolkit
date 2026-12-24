"""timeline.py: final time, the picture timeline and plan rebasing, one rule for every reader (render, sfx, jcut,
cuts, variants). Plans: tests/timeline_fixtures.py.

    bin/test tests.test_timeline
"""
import contextlib, io, json, os, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vtk import render, sfx
from vtk.timeline import Clip, Timeline, TimelineError, blur_boxes, excerpt, snap
from timeline_fixtures import PLANS, many, plan, two

FPS = 30


def tl(name, fps=FPS):
    return Timeline(plan(name), fps)


class Frames(unittest.TestCase):
    def test_frames_on_the_grid(self):
        self.assertEqual(Timeline([{"s": 0, "e": 1.0}], FPS).frames, (30,))
        self.assertEqual(Timeline([{"s": 0.864, "e": 8.114}], FPS).frames, (218,))
        self.assertEqual(Timeline([{"s": 5.66, "e": 8.511}], FPS).frames, (86,))  # old plan, off the grid

    def test_start_and_duration_count_whole_frames(self):
        t = tl("off-grid")  # 0.413, 0.41, 0.57, 1.01 s -> 12, 12, 17, 30 frames
        self.assertEqual(t.frames, (12, 12, 17, 30))
        self.assertEqual([t.start(i) for i in range(4)], [0.0, 0.4, 0.8, 41 / 30])
        self.assertEqual(t.duration, 71 / 30)

    def test_snap(self):
        self.assertEqual(snap(2.01, FPS), 2.0)
        self.assertEqual(snap(0.7, FPS), 0.7)  # 21.000000000000004 frames is 21, not 22
        self.assertEqual(snap(0.71, FPS, round), 0.7)
        import math
        self.assertEqual(snap(0.71, FPS, math.ceil), 22 / 30)
        self.assertEqual(snap(0.7, FPS, math.floor), 0.7)

    def test_an_l_cut_lead_says_l_cut(self):
        with self.assertRaises(TimelineError) as e:
            Timeline(two([-2.5, "both"]), FPS)  # A has 2 s of picture
        self.assertIn("piece 1: L-cut lead", str(e.exception))

    def test_bad_pieces_name_the_piece(self):
        with self.assertRaises(TimelineError) as e:
            Timeline([{"s": 0, "e": 1}, {"s": 2, "e": 2}], FPS)
        self.assertEqual(e.exception.piece, 1)
        self.assertEqual(str(e.exception), "piece 1 with end (2) <= start (2). Fix plan.json.")
        with self.assertRaises(TimelineError) as e:
            Timeline([{"s": 2, "e": 2.01}], FPS)
        self.assertEqual(e.exception.piece, 0)
        self.assertIn("piece 0 too short (0.010 s, less than 1 frame at 30 fps)", str(e.exception))

    def test_a_lead_that_leaves_no_picture_names_the_piece(self):
        with self.assertRaises(TimelineError) as e:
            Timeline(two([3.0, "both"]), FPS)
        self.assertEqual(e.exception.piece, 1)
        self.assertIn("leaves no picture", str(e.exception))
        self.assertIsInstance(e.exception, ValueError)


class Picture(unittest.TestCase):
    def test_no_split_edit_is_one_clip_per_piece(self):
        self.assertEqual(Timeline(two(), FPS).clips(), [Clip(0, 60, 0, 0, 0.0, 0.0), Clip(60, 90, 1, 1, 3.0, 3.0)])

    def test_jcut_both_moves_the_picture_edit_later(self):
        # A's picture runs on 0.5 s past its end (2.0); B's starts 0.5 s into B
        self.assertEqual(tl("jcut-both").clips(), [Clip(0, 75, 0, 0, 0.0, 0.0), Clip(75, 75, 1, 1, 3.5, 3.5)])

    def test_one_area_splits_the_join_in_three(self):
        self.assertEqual(tl("jcut-slide").clips(), [Clip(0, 60, 0, 0, 0.0, 0.0), Clip(60, 15, 1, 0, 3.0, 2.0),
                                                    Clip(75, 75, 1, 1, 3.5, 3.5)])
        self.assertEqual(tl("jcut-camera").clips()[1], Clip(60, 15, 0, 1, 2.0, 3.0))
        self.assertEqual(tl("lcut-camera").clips(), [Clip(0, 45, 0, 0, 0.0, 0.0), Clip(45, 15, 1, 0, 2.5, 1.5),
                                                     Clip(60, 90, 1, 1, 3.0, 3.0)])

    def test_negative_lead_is_an_l_cut(self):
        self.assertEqual(tl("lcut").clips(), [Clip(0, 45, 0, 0, 0.0, 0.0), Clip(45, 105, 1, 1, 2.5, 2.5)])

    def test_picture_extent_covers_borrowed_footage(self):
        self.assertEqual([tl("jcut-both").picture_extent(i) for i in (0, 1)], [(0.0, 2.5), (3.5, 6.0)])
        self.assertEqual([tl("lcut").picture_extent(i) for i in (0, 1)], [(0.0, 1.5), (2.5, 6.0)])
        # slide-only J-cut: A's slide runs on, B's camera starts on time
        self.assertEqual([tl("jcut-slide").picture_extent(i) for i in (0, 1)], [(0.0, 2.5), (3.0, 6.0)])
        self.assertEqual(Timeline(two(), FPS).picture_extent(1), (3.0, 6.0))


class Joins(unittest.TestCase):
    def test_a_join_without_split_edit_switches_with_the_sound(self):
        j = Timeline(two(), FPS).joins()
        self.assertEqual([(x.n, x.sound, x.camera, x.slide, x.lead_frames) for x in j], [(0, 2.0, 2.0, 2.0, 0)])

    def test_split_edits(self):
        j = tl("jcut-slide").joins()[0]
        self.assertEqual((j.sound, j.camera, j.slide, j.area, j.lead_frames), (2.0, 2.0, 2.5, "slide", 15))
        j = tl("lcut").joins()[0]
        self.assertEqual((j.sound, j.camera, j.slide, j.area, j.lead_frames), (2.0, 1.5, 1.5, "both", -15))

    def test_an_off_grid_lead_lands_on_a_whole_frame(self):
        j = tl("jcut-off-grid-lead").joins()[0]  # 0.51 s = 15.3 frames
        self.assertEqual((j.lead_frames, j.camera), (15, 2.5))
        self.assertIn("picture changes at 2.50s", "\n".join(sfx.marks(plan("jcut-off-grid-lead"), FPS)))


class Invariants(unittest.TestCase):
    """For every fixture: what sfx and illustration times read is what render draws."""

    def test_clips_cover_the_duration_and_the_sound(self):
        for name in PLANS:
            t = tl(name)
            with self.subTest(name):
                cs = t.clips()
                self.assertEqual(cs[0].f0, 0)
                self.assertEqual([a.f0 + a.n for a in cs[:-1]], [b.f0 for b in cs[1:]])
                self.assertEqual(sum(c.n for c in cs), sum(t.frames))
                self.assertEqual(cs[-1].f0 + cs[-1].n, round(t.duration * FPS))

    def test_join_times_are_the_clip_boundaries(self):
        for name in PLANS:
            t = tl(name)
            with self.subTest(name):
                cuts = {round(c.f0 / FPS, 9) for c in t.clips()[1:]}
                self.assertEqual(cuts, {round(x, 9) for j in t.joins() for x in (j.camera, j.slide)})
                self.assertEqual([j.sound for j in t.joins()], [t.start(i) for i in range(1, len(t.frames))])

    def test_sfx_marks_end_where_render_ends(self):
        # 20 pieces of 2.2027 s: 66 frames each. The sum of e - s would say 44.05 s; render makes 44.00 s
        p = many()
        lines = sfx.marks(p, FPS)
        last = [x for x in lines if x.startswith("piece 19")][0]
        self.assertIn("-   44.00s", last)
        self.assertEqual(Timeline(p, FPS).duration, 44.0)


class Captions(unittest.TestCase):
    def test_captions_follow_the_sound(self):
        t = tl("jcut-both")
        c = t.captions()[1]
        self.assertEqual((c.piece, c.x0, c.x1, c.text), (1, 2.3, 3.5, "Agora a segunda."))
        # clip 0 runs to 2.5 s: B's sentence already shows in its last 0.2 s, its first word highlighted
        e0, w0 = t.captions_in(0.0, 2.5)
        self.assertEqual([x[2] for x in e0], ["Primeira ideia.", "Agora a segunda."])
        self.assertEqual(e0[1][:2], [2.3, 2.5]); self.assertEqual(w0[1][0], 2.3)
        e1, w1 = t.captions_in(2.5, 4.0)
        self.assertEqual(e1, [[0.0, 1.0, "Agora a segunda."]])
        self.assertEqual(w1[0], [-0.2, 0.3, 0.6])  # captions.words clamps the started word to 0

    def test_l_cut_captions_stay_with_the_sound(self):
        e1, _ = tl("lcut").captions_in(1.5, 4.0)
        self.assertEqual(e1, [[0.0, 0.3, "Primeira ideia."], [0.8, 2.0, "Agora a segunda."]])

    def test_old_plan_event_past_the_frames_does_not_leak(self):
        p = [{"s": 0.0, "e": 1.01, "ev": [[0, 1.01, "Um."]]}, {"s": 2.0, "e": 3.0, "ev": [[0, 1.0, "Dois."]]}]
        self.assertEqual(Timeline(p, FPS).captions_in(1.0, 2.0)[0], [[0.0, 1.0, "Dois."]])


class Blur(unittest.TestCase):
    def test_blur_in_reads_every_piece_in_recording_time(self):
        self.assertEqual(tl("jcut-both").blur_in(0.0, 2.5), [[2.05, 2.3, 0, 0, 10, 10]])
        self.assertEqual(tl("lcut").blur_in(2.5, 3.5), [[0.1, 0.4, 0, 0, 10, 10]])
        self.assertEqual(tl("lcut").blur_in(3.0, 3.0), [])

    def test_the_same_box_from_two_pieces_counts_once(self):
        box = [0, 0, 10, 10]
        p = [{"s": 0.0, "e": 2.0, "ev": [], "blur": [[1.0, 2.5] + box]},
             {"s": 2.5, "e": 4.0, "ev": [], "blur": [[-1.5, 0.0] + box]}]
        self.assertEqual(Timeline(p, FPS).blur_in(0.0, 2.0), [[1.0, 2.0] + box])

    def test_recording_time_blur_on_any_piece(self):
        box = [0, 0, 10, 10]
        p = two(); p[1]["blur_rec"] = [[1.5, 3.5] + box]  # on B, over A's footage, the removed gap and B's start
        tl = Timeline(p, FPS)
        self.assertEqual(tl.blur_in(0.0, 2.0), [[1.5, 2.0] + box])
        self.assertEqual(tl.blur_in(3.0, 3.0), [[0.0, 0.5] + box])

    def test_an_old_plan_reads_the_same_as_its_recording_time_copy(self):
        for name in PLANS:
            old = plan(name)
            new = [{**{k: v for k, v in c.items() if k != "blur"},
                    **({"blur_rec": [[round(c["s"] + b[0], 6), round(c["s"] + b[1], 6)] + b[2:] for b in c["blur"]]}
                       if c.get("blur") else {})} for c in old]
            with self.subTest(name):
                self.assertEqual(blur_boxes(old), blur_boxes(new))
                a, b = Timeline(old, FPS), Timeline(new, FPS)
                for c in a.clips():
                    for src in (c.cam_src, c.sl_src):
                        self.assertEqual(a.blur_in(src, c.n / FPS), b.blur_in(src, c.n / FPS), c)

    def test_a_split_edit_added_after_cut_time_finds_the_whole_box(self):
        # the box 2.2-2.8 s sits in the removed gap (A ends at 2, B starts at 3): no picture showed it at cut time,
        # and cuts keeps it whole on B. A 0.5 s J-cut added later (a variant) runs A's picture on to 2.5 s: 2.2-2.5
        # is blurred, in the full render and in an excerpt
        box = [0, 0, 10, 10]
        p = two(); p[1]["blur_rec"] = [[2.2, 2.8] + box]
        self.assertEqual(Timeline(p, FPS).picture_extent(0), (0.0, 2.0))
        p[1]["j"] = [0.5, "both"]
        full = Timeline(p, FPS)
        self.assertEqual(full.picture_extent(0), (0.0, 2.5))
        tail = next(c for c in full.clips() if c.cam == 0)
        self.assertEqual(full.blur_in(tail.cam_src, tail.n / FPS), [[2.2, 2.5] + box])
        ex = Timeline(excerpt(p, 0.0, 6.0, FPS), FPS)
        self.assertEqual(ex.blur_in(tail.cam_src, tail.n / FPS), full.blur_in(tail.cam_src, tail.n / FPS))


V_PLAN = [{"s": 0.0, "e": 5.0, "ev": [[0.5, 2.0, "Primeira."], [3.0, 4.8, "Segunda ideia."]],
           "wt": [[0.5, 1.0], [3.0, 3.6]], "blur": [[1.0, 4.5, 0, 0, 10, 10]]},
          {"s": 6.0, "e": 12.0, "ev": [[0.4, 2.0, "Agora outra."], [4.0, 5.9, "Fim."]],
           "wt": [[0.4, 1.1], [4.0]], "z": 1.1, "j": [0.6, "both"]}]


class Excerpt(unittest.TestCase):
    def test_clips_the_pieces_and_rebases_captions_and_blur(self):
        A, B = excerpt(V_PLAN, 2.0, 9.0, FPS)
        self.assertEqual((A["s"], A["e"], A["_i"]), (2.0, 5.0, 0))
        self.assertEqual(A["ev"], [[1.0, 2.8, "Segunda ideia."]])  # "Primeira." ends where the range starts
        self.assertEqual(A["wt"], [[1.0, 1.6]])
        self.assertEqual(A["blur_rec"], [[1.0, 4.5, 0, 0, 10, 10]])  # recording time: not rebased, not clipped
        self.assertEqual((B["s"], B["e"], B["_i"]), (6.0, 9.0, 1))
        self.assertEqual(B["ev"], [[0.4, 2.0, "Agora outra."]])
        self.assertEqual(B["j"], [0.6, "both"])  # the plan as it is: the variant decides

    def test_the_range_snaps_to_the_frame_grid(self):
        A, B = excerpt(V_PLAN, 2.01, 9.02, FPS)  # 60.3 and 270.6 frames
        self.assertEqual((A["s"], B["e"]), (2.0, 9.033333))

    def test_a_sentence_cut_in_the_middle_keeps_its_visible_part(self):
        A = excerpt(V_PLAN, 1.5, 5.0, FPS)[0]
        self.assertEqual(A["ev"][0], [0.0, 0.5, "Primeira."])
        self.assertEqual(A["wt"][0], [-1.0, -0.5])

    def test_first_piece_loses_its_split_edit(self):
        B = excerpt(V_PLAN, 7.0, 12.0, FPS)[0]
        self.assertNotIn("j", B)
        self.assertEqual(B["ev"], [[0.0, 1.0, "Agora outra."], [3.0, 4.9, "Fim."]])

    def test_blur_outside_the_range_is_dropped(self):
        A = excerpt(V_PLAN, 0.0, 0.9, FPS)[0]
        self.assertNotIn("blur", A); self.assertNotIn("blur_rec", A)

    def test_nothing_in_the_range_is_an_error(self):
        with self.assertRaises(TimelineError):
            excerpt(V_PLAN, 5.2, 5.8, FPS)

    def test_blur_only_in_borrowed_footage_is_kept(self):
        # A = 0-2 s blurs 2.05-2.3 s, footage only the 0.5 s J-cut into B shows: the full render blurs clip 0
        full, ex = tl("jcut-both"), Timeline(excerpt(plan("jcut-both"), 0.0, 6.0, FPS), FPS)
        self.assertEqual(full.blur_in(0.0, 2.5), [[2.05, 2.3, 0, 0, 10, 10]])
        self.assertEqual(ex.blur_in(0.0, 2.5), full.blur_in(0.0, 2.5))

    def test_blur_of_a_piece_outside_the_range_is_kept(self):
        # B (3-6 s) blurs 1.5-1.8 s of the recording, A's own footage: the full render blurs clip 0, and so must an
        # excerpt that leaves B out
        p = two(B_blur=[[-1.5, -1.2, 0, 0, 10, 10]])
        ex = excerpt(p, 0.0, 2.5, FPS)
        self.assertEqual([c["_i"] for c in ex], [0])
        self.assertEqual(Timeline(ex, FPS).blur_in(0.0, 2.0), [[1.5, 1.8, 0, 0, 10, 10]])
        self.assertEqual(Timeline(ex, FPS).blur_in(0.0, 2.0), Timeline(p, FPS).blur_in(0.0, 2.0))

    def test_any_window_inside_the_range_matches_the_full_plan(self):
        cases = [("on-grid", 1.0, 6.5), ("off-grid", 0.6, 3.5), ("jcut-both", 0.0, 6.0), ("jcut-slide", 0.5, 5.0),
                 ("lcut", 1.0, 6.0), ("lcut-camera", 0.0, 4.0)]
        for name, t0, t1 in cases:
            p = plan(name)
            full, ex = Timeline(p, FPS), Timeline(excerpt(p, t0, t1, FPS), FPS)
            pieces = excerpt(p, t0, t1, FPS)
            with self.subTest(name):
                # captions: each excerpt piece's sound window against the same stretch of the full plan
                for k, c in enumerate(pieces):
                    i = c["_i"]
                    u = full.start(i) + round((c["s"] - p[i]["s"]) * FPS) / FPS
                    d = ex.frames[k] / FPS
                    self.assertEqual(ex.captions_in(ex.start(k), ex.start(k) + d),
                                     full.captions_in(u, u + d), (k, c))
                # blur: every clip the excerpt renders reads the same boxes as the full plan
                for c in ex.clips():
                    for src in (c.cam_src, c.sl_src):
                        self.assertEqual(ex.blur_in(src, c.n / FPS), full.blur_in(src, c.n / FPS), c)


class Golden(unittest.TestCase):
    """render.clips output, pinned before the timeline refactor (#24): while it holds, the timeline needs no
    render.VERSION bump."""

    def test_render_clips_unchanged(self):
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "golden_clips.json"), encoding="utf-8") as f:
            golden = json.load(f)
        self.assertEqual(set(golden), set(PLANS))
        for name in PLANS:
            with self.subTest(name), contextlib.redirect_stdout(io.StringIO()):
                got = json.loads(json.dumps([list(x) for x in render.clips(*render.check_plan(plan(name), FPS))]))
                self.assertEqual(got, golden[name])


if __name__ == "__main__":
    unittest.main()
