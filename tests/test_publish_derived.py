"""publish.py on a derived Short (edit.json "derived", #115): publish.md points back to the long video, whose folder is
only read. The folders are the ones derive.py makes: videos/<long>/ and videos/<long>-short-1/, side by side.

    bin/test tests.test_publish_derived
"""
import contextlib, io, json, os, sys, tempfile, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import publish, video

LONG, SHORT = "contract-talk", "contract-talk-short-1"
TITLE = "How to Write a Service Contract"
DERIVED = {"from": LONG, "range": [312.4, 358.1], "pieces": [[312.4, 330.0], [331.5, 358.1]],
           "words": [[312.5, 357.4]], "carried": {}}
META = {  # level 2: no cover
    "titles": ["The Clause Everyone Forgets", "One Line That Saves a Contract"],
    "description": "One clause decides who pays.\n\nThe full contract is in the long video.",
    "tiktok_caption": "One clause decides who pays.",
    "hashtags": {"tiktok": ["#Contracts", "#Freelance", "#Business"],
                 "youtube": ["#Contracts", "#Freelance", "#Business"]},
    "hashtags_reason": "PROPOSAL: anyone who signs contracts.",
}
SERIES = {"name": "Contracts", "part": 2, "of": 3, "previous": "contract-talk-short-0"}
SECTION = """## From the long video

Made from "How to Write a Service Contract" (folder `contract-talk`).

- When: after the long video is up; the Related video step needs it.
- Related video (YouTube Shorts): YouTube Studio > Content > open this Short > Related video: pick "How to Write a \
Service Contract" > Save (needs advanced features; the long video must be public or unlisted).

"""
BY_FOLDER = """## From the long video

Made from the video in folder `contract-talk`.

- When: after the long video is up; the Related video step needs it.
- Related video (YouTube Shorts): YouTube Studio > Content > open this Short > Related video: pick the long video \
(folder `contract-talk`) > Save (needs advanced features; the long video must be public or unlisted).

"""


class DerivedShort(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.videos = tmp.name
        p = mock.patch.object(video, "VIDEOS", self.videos); p.start(); self.addCleanup(p.stop)
        for n in (LONG, SHORT): os.mkdir(os.path.join(self.videos, n))
        self.write(LONG, "meta.json", {"titles": [TITLE, "Contracts, Step by Step"]})
        self.write(SHORT, "meta.json", META)
        self.write(SHORT, "preset.json", {"base": "presets/camera-vertical.json"})
        self.write(SHORT, "final.mp4", "")
        self.edit(derived=DERIVED)

    def write(self, name, file, data):
        with open(os.path.join(self.videos, name, file), "w", encoding="utf-8") as f:
            f.write(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False))

    def edit(self, **keys):
        self.write(SHORT, "edit.json", {"level": 2, "lang": "en", **keys})

    def run_main(self):
        """publish.main on the Short -> (exit code, stdout, publish.md or None)."""
        buf, out = io.StringIO(), os.path.join(self.videos, SHORT, "publish.md")
        probe = lambda v: publish.ff.Probe(1080, 1920, 44.2, 30.0)
        with mock.patch.object(publish.ff, "probe", probe), contextlib.redirect_stdout(buf):
            rc = publish.main(["--name", SHORT])
        if not os.path.exists(out): return rc, buf.getvalue(), None
        with open(out, encoding="utf-8", newline="") as f: return rc, buf.getvalue(), f.read()

    def test_a_final_from_an_older_cut_warns(self):
        for end, warned in ((44.2, False), (44.27, False), (23.9, True)):  # the final video lasts 44.2 s
            with self.subTest(end):
                self.write(SHORT, "plan.json", [{"s": 0.0, "e": end}])
                rc, out, _ = self.run_main()
                self.assertEqual((rc, "rendered from another plan" in out), (0, warned), out)

    def published(self):
        rc, out, md = self.run_main()
        self.assertEqual(rc, 0, out)
        self.assertNotIn(self.videos, md)  # no absolute path, in the warnings either
        return out, md

    def refused(self, snippet):
        rc, out, md = self.run_main()
        self.assertEqual((rc, md), (1, None), out)
        self.assertIn(snippet, out)

    def test_the_section_names_the_long_video_by_its_posted_title(self):
        out, md = self.published()
        self.assertIn("\n" + SECTION + "## Hashtags: why\n", md)
        self.assertIn("(0 warning(s))", out)
        self.assertEqual(self.published()[1], md)

    def test_without_derived_nothing_else_changes(self):
        _, md = self.published()
        self.edit()
        self.assertEqual(self.published()[1], md.replace(SECTION, ""))
        self.assertIn(SECTION, md)

    def test_the_long_videos_folder_is_only_read(self):
        def state():
            d = os.path.join(self.videos, LONG)
            return [(p, os.stat(p).st_mtime_ns) for p in [d] + sorted(os.path.join(d, f) for f in os.listdir(d))]
        before = state()
        self.published()
        self.assertEqual(state(), before)

    def test_a_long_video_on_another_disk_is_named_without_its_path(self):
        with tempfile.TemporaryDirectory() as other:
            os.mkdir(os.path.join(other, LONG))
            with open(os.path.join(other, LONG, "meta.json"), "w") as f: json.dump({"titles": [TITLE]}, f)
            self.edit(derived={**DERIVED, "from": os.path.join(other, LONG)})
            _, md = self.published()
            self.assertIn(SECTION, md)
            self.assertNotIn(other, md)

    def test_the_title_goes_on_one_line(self):
        self.write(LONG, "meta.json", {"titles": ["How to Write\n a Service Contract "]})
        self.assertIn(SECTION, self.published()[1])

    def test_an_unreadable_title_is_a_warning_and_the_folders_name(self):
        meta = os.path.join(self.videos, LONG, "meta.json")
        for data, why in (("{ not json", "its meta.json is unreadable"),
                          ([TITLE], "its meta.json has no title"),
                          ({"titles": TITLE}, "its meta.json has no title"),
                          ({"titles": []}, "its meta.json has no title"),
                          ({"titles": [" "]}, "its meta.json has no title"),
                          (None, "it has no meta.json"),
                          ("no folder", "the folder is not there")):
            with self.subTest(data=data):
                if data is None: os.remove(meta)
                elif data == "no folder": os.rmdir(os.path.dirname(meta))
                else: self.write(LONG, "meta.json", data)
                _, md = self.published()
                self.assertIn(BY_FOLDER, md)
                self.assertIn(f"> - the long video `contract-talk` is named by its folder only: {why}.", md)
        self.assertFalse(os.path.exists(os.path.join(self.videos, SHORT, "publish.md.stale")))

    def test_a_bad_form_is_an_error(self):
        for bad, snippet in (("contract-talk", 'ERROR: "derived" in edit.json must be'),
                             ({**DERIVED, "range": [358.1, 312.4]}, 'ERROR: "derived" in edit.json: "range" must be'),
                             ({**DERIVED, "from": "../contract-talk"}, 'ERROR: "derived" in edit.json: "from" must be')):
            with self.subTest(bad=bad):
                self.edit(derived=bad)
                self.refused(snippet)

    def test_a_long_video_ignores_it_with_a_warning(self):
        self.write(SHORT, "preset.json", {"base": "presets/camera-horizontal.json"})
        self.write(SHORT, "captions.en.srt", "1\n00:00:00,000 --> 00:00:01,000\nHello\n")
        _, md = self.published()
        self.assertIn('> - "derived" in edit.json ignored: only a Short is derived from a long video', md)
        self.assertNotIn("## From the long video", md)
        self.assertNotIn("Related video", md)

    def test_the_long_videos_own_title_is_a_warning(self):
        self.write(SHORT, "meta.json", {**META, "titles": [META["titles"][0], "how to write a  service contract"]})
        out, md = self.published()
        self.assertIn("(1 warning(s))", out)
        self.assertIn("> - title 2 is the long video's own ('How to Write a Service Contract')", md)

    def test_in_a_series_the_long_video_takes_the_one_related_video(self):
        self.write(SHORT, "meta.json", {**META, "series": SERIES})
        _, md = self.published()
        self.assertIn(SECTION + "## Series\n", md)
        self.assertEqual(md.count("open this Short > Related video"), 1)
        self.assertIn('- Related video: not part 1. A Short has only one, and here it is the long video (see "From the '
                      'long video").\n- Playlist:', md)
        self.assertIn("- When: 1 to 2 days after part 1 is up.", md)

    def test_a_series_part_needs_no_previous_when_the_long_video_is_the_related_one(self):
        self.write(SHORT, "meta.json", {**META, "series": {"name": "Contracts", "part": 2, "of": 3}})
        self.assertIn("(0 warning(s))", self.published()[0])
        self.edit()  # the same part, not derived: "previous" names its Related video
        self.assertIn('has no "previous"', self.published()[0])

    def test_part_1_says_nothing_about_another_related_video(self):
        self.write(SHORT, "meta.json", {**META, "series": {"name": "Contracts", "part": 1, "of": 3}})
        _, md = self.published()
        self.assertEqual(md.count("- Related video"), 1)
        self.assertIn(SECTION, md)


if __name__ == "__main__":
    unittest.main()
