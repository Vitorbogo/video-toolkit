"""stats.py: the performance log videos/<name>/stats.json (48 h and 7 d snapshots) and the comparison across videos.

    python3 -m unittest discover tests
"""
import contextlib, io, json, os, sys, tempfile, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import stats, video

SNAP = {"date": "2026-12-08", "views": 1200, "viewed_pct": 71.5, "avg_viewed_pct": 88, "drops_s": [2.5, 11]}


def snap(**over):
    s = dict(SNAP)
    s.update(over)
    return s


class Validate(unittest.TestCase):
    def assertError(self, S, snippet):
        errors = stats.validate(S)
        self.assertTrue(any(snippet in e for e in errors), f"expected '{snippet}' in {errors}")

    def test_valid_log(self):
        S = {"used": {"hook": "boxed", "cover": "A", "duration_s": 42.3, "title_pattern": "comparison"},
             "snapshots": {"48h": SNAP, "7d": snap(views=5000)}}
        self.assertEqual(stats.validate(S), [])

    def test_age_is_48h_or_7d(self):
        self.assertError({"used": {}, "snapshots": {"24h": SNAP}}, "24h")

    def test_viewed_pct_between_0_and_100(self):
        for bad in (-1, 100.5, "70", True):
            self.assertError({"used": {}, "snapshots": {"48h": snap(viewed_pct=bad)}}, "viewed_pct")
        for ok in (0, 100, 55.5):
            self.assertEqual(stats.validate({"used": {}, "snapshots": {"48h": snap(viewed_pct=ok)}}), [])

    def test_avg_viewed_pct_can_pass_100_when_a_short_loops(self):
        for bad in (-1, "70", True):
            self.assertError({"used": {}, "snapshots": {"48h": snap(avg_viewed_pct=bad)}}, "avg_viewed_pct")
        for ok in (0, 100, 137.5):
            self.assertEqual(stats.validate({"used": {}, "snapshots": {"48h": snap(avg_viewed_pct=ok)}}), [])

    def test_a_value_not_legible_is_null_never_guessed(self):
        S = {"used": {}, "snapshots": {"48h": snap(views=None, viewed_pct=None, avg_viewed_pct=None, drops_s=None)}}
        self.assertEqual(stats.validate(S), [])

    def test_views_whole_and_not_negative(self):
        for bad in (-3, 1.5, "1k"):
            self.assertError({"used": {}, "snapshots": {"48h": snap(views=bad)}}, "views")

    def test_date_read_is_required(self):
        self.assertError({"used": {}, "snapshots": {"48h": snap(date="08/12")}}, "date")
        S = {"used": {}, "snapshots": {"48h": {k: v for k, v in SNAP.items() if k != "date"}}}
        self.assertError(S, "date")

    def test_drops_are_seconds(self):
        self.assertError({"used": {}, "snapshots": {"48h": snap(drops_s=[-1])}}, "drops_s")
        self.assertError({"used": {}, "snapshots": {"48h": snap(drops_s=3)}}, "drops_s")

    def test_unknown_keys(self):
        self.assertError({"used": {}, "snapshots": {"48h": snap(likes=3)}}, "likes")
        self.assertError({"used": {"mood": "x"}, "snapshots": {}}, "mood")

    def test_a_long_video_has_no_swiped_metric(self):
        # "Viewed (vs. swiped away)" is the Shorts feed's: a long video (preset kind "long") has none to read
        S = {"used": {}, "snapshots": {"48h": SNAP}}
        self.assertEqual(stats.validate(S, kind="short"), stats.validate(S))
        self.assertEqual(stats.validate(S), [])
        errors = stats.validate(S, kind="long")
        self.assertTrue(any("48h.viewed_pct" in e and "long" in e for e in errors), errors)
        self.assertEqual(stats.validate({"used": {}, "snapshots": {"48h": snap(viewed_pct=None)}}, kind="long"), [])

    def test_a_long_videos_metrics(self):
        # impressions, click-through rate and average view duration (#113): a long video's, refused on a short
        L = {"date": "2026-12-08", "views": 900, "impressions": 15000, "ctr_pct": 4.8, "avg_view_s": 204.0,
             "avg_viewed_pct": 41, "drops_s": [30]}
        self.assertEqual(stats.validate({"used": {}, "snapshots": {"7d": L}}, kind="long"), [])
        errors = stats.validate({"used": {}, "snapshots": {"7d": L}}, kind="short")
        for k in ("impressions", "ctr_pct", "avg_view_s"):
            self.assertTrue(any(f"7d.{k}: a short has no" in e for e in errors), (k, errors))
        for bad, snippet in ((dict(impressions=-1), "impressions"), (dict(impressions=2.5), "impressions"),
                             (dict(ctr_pct=101), "ctr_pct"), (dict(avg_view_s=-3), "avg_view_s"),
                             (dict(avg_view_s="3:24"), "avg_view_s")):
            errors = stats.validate({"used": {}, "snapshots": {"7d": {**L, **bad}}}, kind="long")
            self.assertTrue(any(snippet in e for e in errors), (bad, errors))

    def test_title_pattern_is_one_of_the_known(self):
        self.assertError({"used": {"title_pattern": "clickbait"}, "snapshots": {}}, "title_pattern")


USED_A = {"hook": "boxed", "cover": "A", "title": "Which phone is better", "title_pattern": "comparison", "duration_s": 42.3}
USED_B = {"hook": "none", "cover": "B", "title": "The truth about desks", "title_pattern": "warning", "duration_s": 58}


class Compare(unittest.TestCase):
    LOGS = {"video-a": {"used": USED_A, "snapshots": {"48h": SNAP, "7d": snap(views=5000, date="2026-12-13")}},
            "video-b": {"used": USED_B, "snapshots": {"48h": snap(views=300, viewed_pct=55, drops_s=[1])}},
            "video-c": None}  # published, no stats.json yet

    def test_one_row_per_video_with_the_snapshot(self):
        out = stats.compare(self.LOGS, "48h")
        rows = [l for l in out.splitlines() if l.startswith("video-")]
        self.assertEqual([r.split()[0] for r in rows], ["video-a", "video-b"])
        a, b = rows
        for x in ("boxed", "A", "comparison", "42.3", "1200", "71.5", "88", "2.5,11"):
            self.assertIn(x, a)
        for x in ("none", "B", "warning", "58", "300", "55", "1"):
            self.assertIn(x, b)

    def test_videos_missing_the_snapshot_are_listed(self):
        out = stats.compare(self.LOGS, "7d")
        rows = [l for l in out.splitlines() if l.startswith("video-")]
        self.assertEqual([r.split()[0] for r in rows], ["video-a"])
        self.assertIn("5000", rows[0])
        missing = [l for l in out.splitlines() if l.startswith("Missing")]
        self.assertEqual(len(missing), 1)
        self.assertIn("video-b", missing[0])
        self.assertIn("video-c", missing[0])

    def test_a_value_not_legible_shows_as_unknown(self):
        logs = {"v": {"used": {"hook": "none"}, "snapshots": {"48h": snap(views=None, drops_s=None)}}}
        row = next(l for l in stats.compare(logs, "48h").splitlines() if l.startswith("v "))
        self.assertIn("?", row)

    def test_long_videos_get_their_own_table_without_the_swiped_metric(self):
        out = stats.compare(self.LOGS, "48h", {"video-b": "long"})
        self.assertEqual(stats.compare(self.LOGS, "48h", {"video-a": "short"}), stats.compare(self.LOGS, "48h"))
        short, long = out.split("long videos")
        self.assertIn("video-a", short); self.assertNotIn("video-b", short)
        self.assertIn("viewed %  avg", short)
        self.assertIn("video-b", long); self.assertNotIn("video-a", long)
        self.assertNotIn("viewed %  avg", long)
        row = next(l for l in long.splitlines() if l.startswith("video-b"))
        self.assertNotIn("55", row)  # its viewed_pct, were one stored, is not shown
        for x in ("none", "B", "warning", "58", "300", "1"):
            self.assertIn(x, row)

    def test_a_long_videos_table_has_its_own_metrics(self):
        logs = {"video-l": {"used": USED_B, "snapshots": {"48h": {"date": "2026-12-08", "views": 900,
                "impressions": 15000, "ctr_pct": 4.8, "avg_view_s": 204, "avg_viewed_pct": 41, "drops_s": [30]}}}}
        out = stats.compare(logs, "48h", {"video-l": "long"})
        head = next(l for l in out.splitlines() if l.startswith("video "))
        self.assertRegex(head, r"views\s+impressions\s+CTR %\s+avg view\s+avg viewed %\s+drops at s")
        row = next(l for l in out.splitlines() if l.startswith("video-l"))
        for x in ("900", "15000", "4.8", "3:24", "41", "30"):  # the average view duration as Studio shows it
            self.assertIn(x, row)
        self.assertNotIn("204", row)
        self.assertEqual([stats._clock(t) for t in (204.4, 59.6, 3725.0, None)], ["3:24", "1:00", "1:02:05", "?"])

    def test_the_short_table_is_unchanged(self):
        head = next(l for l in stats.compare(self.LOGS, "48h").splitlines() if l.startswith("video "))
        self.assertEqual(head.split("  ")[-1].strip(), "read on")
        self.assertNotIn("impressions", stats.compare(self.LOGS, "48h"))
        self.assertEqual([h for h, _ in stats.COLUMNS], ["video", "hook", "cover", "title", "length s", "views",
                                                         "viewed %", "avg viewed %", "drops at s", "read on"])

    def test_no_video_has_the_snapshot(self):
        out = stats.compare({"video-c": None}, "48h")
        self.assertIn("No video has a 48h snapshot", out)
        self.assertIn("video-c", out)


def fake_ffprobe(bindir, duration):
    p = os.path.join(bindir, "ffprobe")
    out = json.dumps({"streams": [{"width": 1080, "height": 1920, "r_frame_rate": "30/1"}],
                      "format": {"duration": duration}})
    with open(p, "w") as f:
        f.write(f"#!/bin/sh\necho '{out}'\n")
    os.chmod(p, 0o755)


class Main(unittest.TestCase):
    """End to end: a temp videos/ folder (video.VIDEOS patched) and a fake ffprobe in PATH."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.videos = os.path.join(self.tmp.name, "videos")
        self.bin = os.path.join(self.tmp.name, "bin")
        os.makedirs(self.bin)
        fake_ffprobe(self.bin, "42.34")
        self.write("video-a", "edit.json", {"hook": {"text": "Nobody tells you this", "style": "quote"}})
        self.write("video-a", "meta.json", {"titles": ["Which phone is better", "Alt"], "cover": {"variant": "B", "reason": "x"}})
        self.write("video-a", "final.mp4", "")
        self.write("video-a", "publish.md", "# Publish")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, file, data):
        d = os.path.join(self.videos, name)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, file), "w", encoding="utf-8") as f:
            f.write(data if isinstance(data, str) else json.dumps(data))

    def read(self, name):
        with open(os.path.join(self.videos, name, "stats.json"), encoding="utf-8") as f:
            return json.load(f)

    def run_main(self, *argv):
        buf = io.StringIO()
        with mock.patch.object(video, "VIDEOS", self.videos), mock.patch.dict(os.environ, {"PATH": self.bin}), \
                contextlib.redirect_stdout(buf):
            rc = stats.main(list(argv))
        return rc, buf.getvalue()

    def test_set_writes_the_snapshot_and_what_the_video_used(self):
        rc, _ = self.run_main("set", "--name", "video-a", "--age", "48h", "--date", "2026-12-08", "--views", "1200",
                              "--viewed", "71.5", "--avg-viewed", "88", "--drops", "2.5,11", "--title-pattern", "comparison")
        self.assertEqual(rc, 0)
        self.assertEqual(self.read("video-a"), {
            "used": {"hook": "quote", "cover": "B", "title": "Which phone is better", "title_pattern": "comparison",
                     "duration_s": 42.3},
            "snapshots": {"48h": {"date": "2026-12-08", "views": 1200, "viewed_pct": 71.5, "avg_viewed_pct": 88,
                                  "drops_s": [2.5, 11]}}})

    def test_what_is_not_given_or_not_found_is_null(self):
        self.write("video-b", "publish.md", "# Publish")  # no edit.json, meta.json or final.mp4
        rc, _ = self.run_main("set", "--name", "video-b", "--age", "7d", "--date", "2026-12-13")
        self.assertEqual(rc, 0)
        S = self.read("video-b")
        self.assertEqual(S["used"], {"hook": "none", "cover": None, "title": None, "title_pattern": None, "duration_s": None})
        self.assertEqual(S["snapshots"]["7d"], {"date": "2026-12-13", "views": None, "viewed_pct": None,
                                                "avg_viewed_pct": None, "drops_s": None})

    def test_second_snapshot_keeps_the_first_and_the_title_pattern(self):
        self.run_main("set", "--name", "video-a", "--age", "48h", "--date", "2026-12-08", "--views", "10",
                      "--title-pattern", "warning")
        self.run_main("set", "--name", "video-a", "--age", "7d", "--date", "2026-12-13", "--views", "90")
        S = self.read("video-a")
        self.assertEqual(sorted(S["snapshots"]), ["48h", "7d"])
        self.assertEqual(S["used"]["title_pattern"], "warning")

    def test_invalid_write_is_refused_and_the_file_kept(self):
        self.run_main("set", "--name", "video-a", "--age", "48h", "--date", "2026-12-08", "--views", "10")
        before = self.read("video-a")
        rc, out = self.run_main("set", "--name", "video-a", "--age", "7d", "--date", "2026-12-13", "--viewed", "120")
        self.assertEqual(rc, 1)
        self.assertIn("viewed_pct", out)
        self.assertEqual(self.read("video-a"), before)

    def test_a_long_video_refuses_the_swiped_metric_and_compares_apart(self):
        self.write("video-l", "preset.json", {"base": "presets/youtube-horizontal.json"})
        self.write("video-l", "publish.md", "# Publish")
        rc, out = self.run_main("set", "--name", "video-l", "--age", "48h", "--date", "2026-12-08", "--viewed", "50")
        self.assertEqual(rc, 1)
        self.assertIn("long", out)
        self.assertFalse(os.path.exists(os.path.join(self.videos, "video-l", "stats.json")))
        rc, _ = self.run_main("set", "--name", "video-l", "--age", "48h", "--date", "2026-12-08", "--views", "900")
        self.assertEqual(rc, 0)
        self.run_main("set", "--name", "video-a", "--age", "48h", "--date", "2026-12-08", "--views", "1200")
        rc, out = self.run_main("compare", "--age", "48h")
        self.assertEqual(rc, 0)
        short, long = out.split("long videos")
        self.assertIn("video-a", short); self.assertIn("video-l", long)

    def test_a_long_video_takes_its_own_metrics_and_a_short_refuses_them(self):
        self.write("video-l", "preset.json", {"base": "presets/youtube-horizontal.json"})
        rc, out = self.run_main("set", "--name", "video-l", "--age", "7d", "--date", "2026-12-13", "--views", "900",
                                "--impressions", "15000", "--ctr", "4.8", "--avg-duration", "3:24", "--avg-viewed", "41",
                                "--drops", "30,95")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.read("video-l")["snapshots"]["7d"], {
            "date": "2026-12-13", "views": 900, "impressions": 15000, "ctr_pct": 4.8, "avg_view_s": 204.0,
            "avg_viewed_pct": 41, "drops_s": [30, 95]})
        rc, out = self.run_main("set", "--name", "video-a", "--age", "7d", "--date", "2026-12-13", "--ctr", "4.8")
        self.assertEqual(rc, 1)
        self.assertIn("7d.ctr_pct: a short has no", out)
        self.assertFalse(os.path.exists(os.path.join(self.videos, "video-a", "stats.json")))

    def test_average_view_duration_as_studio_shows_it(self):
        for text, want in (("3:24", 204.0), ("1:02:05", 3725.0), ("95.5", 95.5)):
            self.assertEqual(stats._seconds(text), want)
        for bad in ("3:75", "1:2:3:4", "x", "-5"):
            with self.assertRaises(Exception, msg=bad): stats._seconds(bad)

    def test_an_unreadable_preset_compares_under_kind_unknown(self):
        self.run_main("set", "--name", "video-a", "--age", "48h", "--date", "2026-12-08", "--views", "1200")
        self.write("video-x", "publish.md", "# Publish")
        self.run_main("set", "--name", "video-x", "--age", "48h", "--date", "2026-12-08", "--views", "300")
        self.write("video-x", "preset.json", {"base": "presets/no-such-base.json"})  # broken after the snapshot
        rc, out = self.run_main("compare", "--age", "48h")
        self.assertEqual(rc, 0)
        self.assertIn("note: video-x: preset unreadable", out)
        short, unknown = out.split("kind unknown (")
        self.assertIn("video-a", short); self.assertNotIn("video-a", unknown)
        self.assertIn("video-x", unknown); self.assertIn("viewed %", unknown)

    def test_compare_lists_both_ages_and_the_videos_missing_each(self):
        self.write("video-b", "publish.md", "# Publish")  # published, no numbers yet
        self.write("draft", "edit.json", {})  # not published: not part of the comparison
        self.run_main("set", "--name", "video-a", "--age", "48h", "--date", "2026-12-08", "--views", "1200")
        rc, out = self.run_main("compare")
        self.assertEqual(rc, 0)
        self.assertLess(out.index("At 48h"), out.index("7d"))
        self.assertIn("Missing the 48h snapshot: video-b", out)
        self.assertIn("Missing the 7d snapshot: video-a, video-b", out)
        self.assertNotIn("draft", out)
        rc, out = self.run_main("compare", "--age", "7d")
        self.assertNotIn("48h", out)


if __name__ == "__main__":
    unittest.main()
