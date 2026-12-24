"""Author profiles (src/vtk/authors.py): profile/<author>/, edit.json "author", the flat legacy profile/ and its
migration. Every test works in a temp profile/ (authors.PROFILES patched), never the real one.

    bin/test tests.test_authors
"""
import ast, contextlib, glob, io, json, os, re, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import authors, brand, palette, thumb, video as workspace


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
        for mod, name, value in ((authors, "PROFILES", self.dir), (workspace, "VIDEOS", videos)):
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
        with contextlib.redirect_stdout(out): authors.main(list(argv))
        return out.getvalue()


class Resolve(Profiles):
    def test_two_authors_get_their_own_brand(self):
        self.author("ana", "#AA0000"); self.author("bruno", "#0000BB")
        self.assertEqual(brand.for_author("ana")["colors"]["accent"], "#AA0000")
        self.assertEqual(brand.for_author("bruno")["colors"]["accent"], "#0000BB")
        v = self.video("clip", {"author": "bruno"})
        self.assertEqual(authors.of_video(v), os.path.join(self.dir, "bruno"))
        self.assertEqual(brand.for_author(authors.author_of(v))["colors"]["accent"], "#0000BB")

    def test_one_profile_needs_no_author(self):
        self.author("ana", "#AA0000")
        self.assertEqual(authors.root(), os.path.join(self.dir, "ana"))
        self.assertEqual(authors.of_video(self.video("clip")), os.path.join(self.dir, "ana"))
        self.assertEqual(brand.for_author(None)["colors"]["accent"], "#AA0000")

    def test_several_profiles_need_an_author(self):
        self.author("ana"); self.author("bruno")
        with self.assertRaises(SystemExit) as e: authors.root()
        self.assertIn("ana, bruno", str(e.exception)); self.assertIn('"author"', str(e.exception))
        self.assertIn("--author", str(e.exception))

    def test_unknown_author_and_bad_slug_are_refused(self):
        self.author("ana")
        with self.assertRaises(SystemExit) as e: authors.root("carla")
        self.assertIn("profile/carla/", str(e.exception)); self.assertIn("ana", str(e.exception))
        for bad in ("Ana", "../ana", "", "a b", 3):
            with self.assertRaises(SystemExit): authors.root(bad)

    def test_no_profile_is_the_default(self):
        self.assertIsNone(authors.root())
        self.assertIsNone(authors.file(None, "brand.json"))
        self.assertEqual(brand.for_author(None), brand.load(None))

    def test_a_missing_part_is_the_default(self):
        self.author("ana")  # no brand.json
        self.assertEqual(brand.for_author("ana"), brand.load(None))

    def test_flat_legacy_profile_works_until_migrated(self):
        self.flat()
        self.assertEqual(authors.root(), self.dir)
        self.assertEqual(authors.authors(), [])  # its fonts/ is its own, not an author
        self.assertEqual(brand.for_author(None)["colors"]["accent"], "#112233")
        with self.assertRaises(SystemExit) as e: authors.root("ana")
        self.assertIn("migrate", str(e.exception))

    def test_author_folders_and_stray_files_are_refused(self):
        """A profile/ with author folders and files at its top is neither flat nor per author: refused, naming them."""
        self.author("ana", "#AA0000"); write(os.path.join(self.dir, "voice.md"), "# Voice\n")
        for call in (authors.authors, lambda: authors.root(), lambda: authors.root("ana"),
                     lambda: brand.for_author(None)):
            with self.assertRaises(SystemExit) as e: call()
            self.assertIn("voice.md", str(e.exception))

    def test_flat_profile_may_keep_its_fonts_luts_and_palettes(self):
        self.flat(); write(os.path.join(self.dir, "luts", "warm.cube"), ""); write(os.path.join(self.dir, "palettes", "sand.json"), {})
        self.assertTrue(authors.is_flat())
        self.assertEqual(authors.root(), self.dir)

    def test_null_author_is_refused(self):
        self.author("ana")
        v = self.video("clip", {"author": None})
        with self.assertRaises(SystemExit) as e: authors.of_video(v)
        self.assertIn("slug", str(e.exception))

    def test_hidden_files_are_ignored(self):
        self.author("ana"); write(os.path.join(self.dir, ".DS_Store"), "")
        self.assertFalse(authors.is_flat())
        self.assertEqual(authors.root(), os.path.join(self.dir, "ana"))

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
        d = authors.new("ana")
        self.assertEqual(d, os.path.join(self.dir, "ana"))
        want = sorted(n for n in os.listdir(authors.EXAMPLE) if n != "README.md")
        self.assertEqual(sorted(os.listdir(d)), want)
        self.assertIn("voice.md", want)

    def test_refuses_an_existing_author(self):
        self.author("ana")
        with self.assertRaises(SystemExit): authors.new("ana")

    def test_refuses_a_flat_profile(self):
        self.flat()  # migrated first, or the new folder would read as one of its parts
        with self.assertRaises(SystemExit) as e: authors.new("bruno")
        self.assertIn("migrate", str(e.exception))
        self.assertFalse(os.path.exists(os.path.join(self.dir, "bruno")))


    def test_a_second_profile_lists_the_videos_with_no_author(self):
        """Adding an author makes every video with no "author" ambiguous: new prints them for the agent to fill in."""
        self.author("ana")
        self.video("plain", {"cut": []}); self.video("raw"); self.video("done", {"author": "ana"})
        out = self.run_cli("new", "--author", "bruno")
        listed = out.split("created", 1)[1]
        self.assertIn("plain", listed); self.assertIn("raw", listed); self.assertNotIn("done", listed)
        self.assertIn('"author"', listed)

    def test_a_first_profile_lists_nothing(self):
        self.video("plain", {"cut": []})
        out = self.run_cli("new", "--author", "ana")
        self.assertNotIn("plain", out)


class Migrate(Profiles):
    def test_moves_every_file_and_deletes_none(self):
        self.flat()
        before = files(self.dir)
        d, _ = authors.migrate("ana")
        self.assertEqual(d, os.path.join(self.dir, "ana"))
        after = files(d)
        self.assertEqual(sorted(after), sorted(before))
        self.assertEqual([n for n in os.listdir(self.dir)], ["ana"])
        for rel in before:
            if rel != "brand.json": self.assertEqual(after[rel], before[rel])
        self.assertFalse(authors.is_flat())
        self.assertEqual(authors.root(), d)

    def test_a_flat_profiles_palettes_work_before_and_after(self):
        with open(os.path.join(palette.DIR, "navy.json"), encoding="utf-8") as f: navy = json.load(f)
        self.flat(); write(os.path.join(self.dir, "palettes", "sand.json"), dict(navy, ground="#201810"))
        self.assertEqual(palette.load("sand")["ground"], "#201810")
        authors.migrate("ana")
        self.assertEqual(palette.load("sand", "ana")["ground"], "#201810")

    def test_points_the_brand_fonts_at_the_new_folder(self):
        self.flat()
        d, _ = authors.migrate("ana")
        with open(os.path.join(d, "brand.json"), encoding="utf-8") as f: b = json.load(f)
        self.assertEqual(b["fonts"]["title"]["file"], "profile/ana/fonts/Inter.ttf")
        self.assertEqual(b["colors"]["accent"], "#112233")

    def test_lists_the_paths_left_to_update(self):
        self.flat()
        write(os.path.join(self.videos, "old", "preset.json"), {"camera_filter": {"warm": {"lut": "profile/luts/warm.cube"}}})
        _, stale = authors.migrate("ana")
        text = "\n".join(stale)
        self.assertIn("brand.md:1", text); self.assertIn(os.path.join("old", "preset.json"), text)
        self.assertNotIn("brand.json", text)  # rewritten, not listed

    def test_refuses_when_the_target_exists(self):
        self.flat()  # its fonts/ is the one subfolder a flat profile/ may hold, so the one target that can exist
        before = files(self.dir)
        with self.assertRaises(SystemExit) as e: authors.migrate("fonts")
        self.assertIn("profile/fonts/", str(e.exception))
        self.assertEqual(files(self.dir), before)

    def test_refuses_without_a_flat_profile(self):
        self.author("ana")
        with self.assertRaises(SystemExit): authors.migrate("bruno")
        self.assertFalse(os.path.exists(os.path.join(self.dir, "bruno")))

    def test_refuses_author_folders_with_stray_files(self):
        self.author("ana"); write(os.path.join(self.dir, "voice.md"), "# Voice\n")
        before = files(self.dir)
        with self.assertRaises(SystemExit) as e: authors.migrate("bruno")
        self.assertIn("voice.md", str(e.exception))
        self.assertEqual(files(self.dir), before)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "bruno")))

    def test_cli(self):
        self.flat()
        out = self.run_cli("migrate", "--author", "ana")
        self.assertIn("ana", out); self.assertIn("brand.md:1", out)
        self.assertTrue(os.path.isfile(os.path.join(self.dir, "ana", "voice.md")))


class Thumb(Profiles):
    def test_author_flag_picks_the_brand_without_a_video(self):
        self.author("ana", "#AA0000"); self.author("bruno", "#0000BB")
        self.assertEqual(thumb.cover_brand(None, "bruno")["colors"]["accent"], "#0000BB")
        with self.assertRaises(SystemExit) as e: thumb.cover_brand(None, None)
        self.assertIn("--author", str(e.exception))

    def test_author_flag_with_a_video_is_refused(self):
        self.author("ana")
        with self.assertRaises(SystemExit) as e: thumb.cover_brand(self.video("clip"), "ana")
        self.assertIn("--author", str(e.exception))

    def test_cli_takes_the_author_flag(self):
        with self.assertRaises(SystemExit) as e:
            with contextlib.redirect_stderr(io.StringIO()):
                thumb.main(["--author", "ana", "--video", "/nonexistent.mp4", "--spec", "/nonexistent.json"])
        self.assertIn("video not found", str(e.exception))  # past argparse


class OneResolver(unittest.TestCase):
    def test_no_module_shadows_the_standard_library(self):
        """A script run from src/vtk/ puts that folder first on sys.path: a vtk module named like a stdlib one
        (profile.py) hides it from every import, cProfile's included."""
        names = {os.path.splitext(os.path.basename(p))[0] for p in glob.glob(os.path.join(ROOT, "src", "vtk", "*.py"))}
        self.assertEqual(sorted(names & set(sys.stdlib_module_names)), [])


    def test_no_other_module_builds_a_profile_path(self):
        """No string in the code (docstrings aside) starts a path with profile/ outside src/vtk/authors.py."""
        bad = []
        for p in sorted(glob.glob(os.path.join(ROOT, "src", "vtk", "*.py"))):
            if os.path.basename(p) == "authors.py": continue
            with open(p, encoding="utf-8") as f: tree = ast.parse(f.read())
            docs = {id(n.body[0].value) for n in ast.walk(tree)
                    if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef)) and n.body
                    and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
            bad += [f"{os.path.relpath(p, ROOT)}:{n.lineno}" for n in ast.walk(tree)
                    if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs
                    and re.match(r"profile(/|$)", n.value)]
        self.assertEqual(bad, [], "only src/vtk/authors.py builds profile/ paths (authors.root / authors.file)")

    def test_the_check_sees_a_built_path(self):
        tree = ast.parse('"""profile/brand.json in a docstring"""\nP = os.path.join("profile", "brand.json")\n')
        found = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and re.match(r"profile(/|$)", n.value)]
        self.assertEqual(found, ["profile/brand.json in a docstring", "profile"])  # the test drops the first


if __name__ == "__main__":
    unittest.main()
