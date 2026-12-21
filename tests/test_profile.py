"""Author profiles (src/vtk/profile.py): profile/<author>/, edit.json "author", the flat legacy profile/ and its
migration. Every test works in a temp profile/ (profile.PROFILES patched), never the real one.

    .venv/bin/python -m unittest discover tests
"""
import ast, contextlib, glob, io, json, os, re, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import brand, profile, video as workspace


def write(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content if isinstance(content, str) else json.dumps(content))
    return path


def files(d):
    """{relative path: content} of every file under d."""
    out = {}
    for p in glob.glob(os.path.join(d, "**", "*"), recursive=True):
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as f: out[os.path.relpath(p, d)] = f.read()
    return out


class Profiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.dir = os.path.join(tmp.name, "profile")
        videos = os.path.join(tmp.name, "videos")
        os.makedirs(videos)
        for mod, name, value in ((profile, "PROFILES", self.dir), (workspace, "VIDEOS", videos)):
            old = getattr(mod, name); setattr(mod, name, value)
            self.addCleanup(setattr, mod, name, old)
        self.videos = videos

    def author(self, slug, accent=None):
        d = os.path.join(self.dir, slug)
        write(os.path.join(d, "brand.md"), "# Brand\n")
        if accent: write(os.path.join(d, "brand.json"), {"colors": {"accent": accent}})
        return d

    def flat(self):
        write(os.path.join(self.dir, "voice.md"), "# Voice\n")
        write(os.path.join(self.dir, "brand.md"), "- **Look**: `profile/luts/warm.cube`. decided.\n")
        write(os.path.join(self.dir, "brand.json"),
              {"colors": {"accent": "#112233"},
               "fonts": {"title": {"family": "Inter", "file": "profile/fonts/Inter.ttf", "weight": 800}}})
        write(os.path.join(self.dir, "fonts", "Inter.ttf"), "font bytes")

    def video(self, name, edit=None):
        v = workspace.Video(name).ensure()
        if edit is not None: write(v.path("edit.json"), edit)
        return v

    def run_cli(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out): profile.main(list(argv))
        return out.getvalue()


class Resolve(Profiles):
    def test_two_authors_get_their_own_brand(self):
        self.author("ana", "#AA0000"); self.author("bruno", "#0000BB")
        self.assertEqual(brand.for_author("ana")["colors"]["accent"], "#AA0000")
        self.assertEqual(brand.for_author("bruno")["colors"]["accent"], "#0000BB")
        v = self.video("clip", {"author": "bruno"})
        self.assertEqual(profile.of_video(v), os.path.join(self.dir, "bruno"))
        self.assertEqual(brand.for_author(profile.author_of(v))["colors"]["accent"], "#0000BB")

    def test_one_profile_needs_no_author(self):
        self.author("ana", "#AA0000")
        self.assertEqual(profile.root(), os.path.join(self.dir, "ana"))
        self.assertEqual(profile.of_video(self.video("clip")), os.path.join(self.dir, "ana"))
        self.assertEqual(brand.for_author(None)["colors"]["accent"], "#AA0000")

    def test_several_profiles_need_an_author(self):
        self.author("ana"); self.author("bruno")
        with self.assertRaises(SystemExit) as e: profile.root()
        self.assertIn("ana, bruno", str(e.exception)); self.assertIn('"author"', str(e.exception))

    def test_unknown_author_and_bad_slug_are_refused(self):
        self.author("ana")
        with self.assertRaises(SystemExit) as e: profile.root("carla")
        self.assertIn("profile/carla/", str(e.exception)); self.assertIn("ana", str(e.exception))
        for bad in ("Ana", "../ana", "", "a b", 3):
            with self.assertRaises(SystemExit): profile.root(bad)

    def test_no_profile_is_the_default(self):
        self.assertIsNone(profile.root())
        self.assertIsNone(profile.file(None, "brand.json"))
        self.assertEqual(brand.for_author(None), brand.load(None))

    def test_a_missing_part_is_the_default(self):
        self.author("ana")  # no brand.json
        self.assertEqual(brand.for_author("ana"), brand.load(None))

    def test_flat_legacy_profile_works_until_migrated(self):
        self.flat()
        self.assertEqual(profile.root(), self.dir)
        self.assertEqual(profile.authors(), [])  # its fonts/ is its own, not an author
        self.assertEqual(brand.for_author(None)["colors"]["accent"], "#112233")
        with self.assertRaises(SystemExit) as e: profile.root("ana")
        self.assertIn("migrate", str(e.exception))

    def test_hidden_files_are_ignored(self):
        self.author("ana"); write(os.path.join(self.dir, ".DS_Store"), "")
        self.assertFalse(profile.is_flat())
        self.assertEqual(profile.root(), os.path.join(self.dir, "ana"))

    def test_which(self):
        self.author("ana"); self.author("bruno")
        self.video("clip", {"author": "bruno"})
        self.assertEqual(self.run_cli("which", "--name", "clip").strip(), os.path.join(self.dir, "bruno") + os.sep)
        self.assertEqual(self.run_cli("which", "--author", "ana").strip(), os.path.join(self.dir, "ana") + os.sep)
        with self.assertRaises(SystemExit): self.run_cli("which")  # two profiles, no author

    def test_which_without_a_profile_says_how_to_make_one(self):
        with self.assertRaises(SystemExit) as e: self.run_cli("which")
        self.assertIn("new --author", str(e.exception))


class New(Profiles):
    def test_copies_the_template_without_its_readme(self):
        d = profile.new("ana")
        self.assertEqual(d, os.path.join(self.dir, "ana"))
        want = sorted(n for n in os.listdir(profile.EXAMPLE) if n != "README.md")
        self.assertEqual(sorted(os.listdir(d)), want)
        self.assertIn("voice.md", want)

    def test_refuses_an_existing_author(self):
        self.author("ana")
        with self.assertRaises(SystemExit): profile.new("ana")

    def test_refuses_a_flat_profile(self):
        self.flat()  # migrated first, or the new folder would read as one of its parts
        with self.assertRaises(SystemExit) as e: profile.new("bruno")
        self.assertIn("migrate", str(e.exception))
        self.assertFalse(os.path.exists(os.path.join(self.dir, "bruno")))


class Migrate(Profiles):
    def test_moves_every_file_and_deletes_none(self):
        self.flat()
        before = files(self.dir)
        d, _ = profile.migrate("ana")
        self.assertEqual(d, os.path.join(self.dir, "ana"))
        after = files(d)
        self.assertEqual(sorted(after), sorted(before))
        self.assertEqual([n for n in os.listdir(self.dir)], ["ana"])
        for rel in before:
            if rel != "brand.json": self.assertEqual(after[rel], before[rel])
        self.assertFalse(profile.is_flat())
        self.assertEqual(profile.root(), d)

    def test_points_the_brand_fonts_at_the_new_folder(self):
        self.flat()
        d, _ = profile.migrate("ana")
        with open(os.path.join(d, "brand.json"), encoding="utf-8") as f: b = json.load(f)
        self.assertEqual(b["fonts"]["title"]["file"], "profile/ana/fonts/Inter.ttf")
        self.assertEqual(b["colors"]["accent"], "#112233")

    def test_lists_the_paths_left_to_update(self):
        self.flat()
        write(os.path.join(self.videos, "old", "preset.json"), {"camera_filter": {"warm": {"lut": "profile/luts/warm.cube"}}})
        _, stale = profile.migrate("ana")
        text = "\n".join(stale)
        self.assertIn("brand.md:1", text); self.assertIn(os.path.join("old", "preset.json"), text)
        self.assertNotIn("brand.json", text)  # rewritten, not listed

    def test_refuses_when_the_target_exists(self):
        self.flat(); write(os.path.join(self.dir, "ana", "x.md"), "")  # profile/ana/ exists already
        before = files(self.dir)
        with self.assertRaises(SystemExit) as e: profile.migrate("ana")
        self.assertIn("profile/ana/", str(e.exception))
        self.assertEqual(files(self.dir), before)

    def test_refuses_without_a_flat_profile(self):
        self.author("ana")
        with self.assertRaises(SystemExit): profile.migrate("bruno")
        self.assertFalse(os.path.exists(os.path.join(self.dir, "bruno")))

    def test_cli(self):
        self.flat()
        out = self.run_cli("migrate", "--author", "ana")
        self.assertIn("ana", out); self.assertIn("brand.md:1", out)
        self.assertTrue(os.path.isfile(os.path.join(self.dir, "ana", "voice.md")))


class OneResolver(unittest.TestCase):
    def test_no_other_module_builds_a_profile_path(self):
        """No string in the code (docstrings aside) starts a path with profile/ outside src/vtk/profile.py."""
        bad = []
        for p in sorted(glob.glob(os.path.join(ROOT, "src", "vtk", "*.py"))):
            if os.path.basename(p) == "profile.py": continue
            with open(p, encoding="utf-8") as f: tree = ast.parse(f.read())
            docs = {id(n.body[0].value) for n in ast.walk(tree)
                    if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef)) and n.body
                    and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
            bad += [f"{os.path.relpath(p, ROOT)}:{n.lineno}" for n in ast.walk(tree)
                    if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs
                    and re.match(r"profile(/|$)", n.value)]
        self.assertEqual(bad, [], "only src/vtk/profile.py builds profile/ paths (profile.root / profile.file)")

    def test_the_check_sees_a_built_path(self):
        tree = ast.parse('"""profile/brand.json in a docstring"""\nP = os.path.join("profile", "brand.json")\n')
        found = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and re.match(r"profile(/|$)", n.value)]
        self.assertEqual(found, ["profile/brand.json in a docstring", "profile"])  # the test drops the first


if __name__ == "__main__":
    unittest.main()
