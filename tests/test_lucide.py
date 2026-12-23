"""Lucide icons (src/vtk/lucide.py), with npm faked: the pinned package cached once, unsafe archive members
skipped, find by name or tag, and add copying icons into the illustration's assets.

    bin/test tests.test_lucide
"""
import contextlib, io, json, os, sys, tarfile, tempfile, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from vtk import lucide

SVG = '<svg xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor"><path d="M1 1"/></svg>\n'
TAGS = {"rocket": ["launch", "deploy"], "clock": ["time", "hour"], "alarm-clock": ["time", "wake"],
        "user": ["person"]}


def tarball(path, members):
    """A fake `npm pack` tarball: {name inside the archive: text}."""
    with tarfile.open(path, "w:gz") as t:
        for name, text in members.items():
            data = text.encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))


class Lucide(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cache = os.path.join(self.tmp.name, "cache")
        self.npm_calls = []
        orig = lucide.run_npm
        lucide.run_npm = self.fake_npm
        self.addCleanup(lambda: setattr(lucide, "run_npm", orig))
        self.stderr = self.enterContext(contextlib.redirect_stderr(io.StringIO()))  # ensure's "downloading" line
        self.members = {"package/LICENSE": "ISC\n", "package/tags.json": json.dumps(TAGS),
                        "package/package.json": "{}", "package/font/lucide.css": "x"}
        for name in TAGS:
            self.members[f"package/icons/{name}.svg"] = SVG

    def fake_npm(self, args, cwd):
        self.npm_calls.append(args)
        tarball(os.path.join(cwd, f"lucide-static-{lucide.VERSION}.tgz"), self.members)

    def test_ensure_downloads_once(self):
        d = lucide.ensure(self.cache)
        self.assertEqual(self.npm_calls, [["pack", lucide.PACKAGE, "--silent"]])
        self.assertEqual(sorted(os.listdir(os.path.join(d, "icons"))),
                         ["alarm-clock.svg", "clock.svg", "rocket.svg", "user.svg"])
        self.assertTrue(os.path.isfile(os.path.join(d, "LICENSE")))
        self.assertTrue(os.path.isfile(os.path.join(d, "tags.json")))
        self.assertFalse(os.path.exists(os.path.join(d, "font")))  # only icons, tags and the license
        lucide.ensure(self.cache)
        self.assertEqual(len(self.npm_calls), 1)
        self.assertEqual(self.stderr.getvalue(), f"lucide: downloading {lucide.PACKAGE} (once)\n")

    def test_a_download_finished_meanwhile_by_another_run_is_used(self):
        def slower(args, cwd):
            self.fake_npm(args, cwd)
            lucide.run_npm = self.fake_npm
            lucide.ensure(self.cache)
        lucide.run_npm = slower
        self.assertEqual(lucide.ensure(self.cache), self.cache)
        self.assertEqual(os.listdir(self.tmp.name), ["cache"])

    def test_ensure_ignores_unsafe_members(self):
        self.members["package/icons/../../evil.svg"] = SVG
        self.members["/abs.svg"] = SVG
        d = lucide.ensure(self.cache)
        self.assertNotIn("evil.svg", os.listdir(os.path.join(d, "icons")))
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "evil.svg")))

    def test_ensure_failure_leaves_no_cache(self):
        def failing(args, cwd):
            raise SystemExit("npm failed")
        lucide.run_npm = failing
        with self.assertRaises(SystemExit):
            lucide.ensure(self.cache)
        self.assertFalse(os.path.exists(lucide.icon_dir(self.cache)))

    def test_ensure_missing_icons_is_an_error(self):
        self.members = {"package/LICENSE": "ISC\n"}
        with self.assertRaises(SystemExit) as c:
            lucide.ensure(self.cache)
        self.assertIn("lucide", str(c.exception))
        self.assertFalse(os.path.exists(lucide.icon_dir(self.cache)))

    def test_find_by_name_and_tag(self):
        lucide.ensure(self.cache)
        self.assertEqual(lucide.find(["clock"], self.cache), ["clock", "alarm-clock"])  # exact name first
        self.assertEqual(lucide.find(["launch"], self.cache), ["rocket"])
        self.assertEqual(lucide.find(["time"], self.cache), ["alarm-clock", "clock"])
        self.assertEqual(lucide.find(["TIME", "person"], self.cache), ["alarm-clock", "clock", "user"])
        self.assertEqual(lucide.find(["nothing"], self.cache), [])

    def test_add_copies_into_assets(self):
        lucide.ensure(self.cache)
        dest = os.path.join(self.tmp.name, "illustration", "assets")
        paths = lucide.add(["rocket", "clock"], dest, self.cache)
        self.assertEqual([os.path.basename(p) for p in paths], ["rocket.svg", "clock.svg"])
        with open(paths[0], encoding="utf-8") as f:
            self.assertEqual(f.read(), SVG)

    def test_add_unknown_suggests(self):
        lucide.ensure(self.cache)
        dest = os.path.join(self.tmp.name, "assets")
        with self.assertRaises(SystemExit) as c:
            lucide.add(["rocket", "alarm"], dest, self.cache)
        self.assertIn("alarm-clock", str(c.exception))
        self.assertFalse(os.path.exists(dest))  # nothing copied when one name is wrong

    def test_add_rejects_paths(self):
        lucide.ensure(self.cache)
        with self.assertRaises(SystemExit):
            lucide.add(["../LICENSE"], os.path.join(self.tmp.name, "assets"), self.cache)


if __name__ == "__main__":
    unittest.main()
