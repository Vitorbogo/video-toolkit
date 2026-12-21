"""The skills and the docs an agent follows run the toolkit through `bin/py src/vtk/...` (the suite: `bin/test`), the
one spelling: never the system `python3`, which lacks the packages, nor `.venv/bin/python`, which a git worktree does
not have. The skills name a profile file in the video's author's folder, `profile/<author>/...`.

    bin/test tests.test_skill_commands
"""
import glob, os, re, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILLS = sorted(glob.glob(os.path.join(ROOT, ".claude", "skills", "**", "*.md"), recursive=True))
# commands an agent copies: the skills, the README, CLAUDE.md, the profile template and the illustration styles
DOCS = SKILLS + [os.path.join(ROOT, f) for f in ("README.md", "CLAUDE.md", "profile.example/README.md")] + sorted(
    glob.glob(os.path.join(ROOT, "presets", "illustration", "styles", "*", "style.md")))
# any python (python3.12, /usr/bin/python3, interpreter flags first) running a toolkit script, a test, a module or
# code; `python3 -m venv` (creating .venv) is allowed
BARE = re.compile(r"(?<![\w/.~-])(?:[\w.~-]*/)*python[\d.]*\s+(?:-\S+\s+)*(?:\./)?(?:src/|tests/|-[mc]\s+(?!venv\b))")
# a venv's python by path, whichever venv (.venv/, venv/, another checkout's)
VENV = re.compile(r"bin/python")
# a file or folder under profile/ that skips the author's folder (src/vtk/authors.py)
OLD_PROFILE = re.compile(r"(?<![\w.-])profile/(?!<author>/)[\w.-]")


class SkillCommands(unittest.TestCase):
    def test_skills_found(self):
        self.assertTrue(SKILLS)

    def test_python_runs_through_bin_py(self):
        bad = []
        for path in DOCS:
            with open(path, encoding="utf-8") as f:
                for n, line in enumerate(f, 1):
                    if BARE.search(line) or VENV.search(line):
                        bad.append(f"{os.path.relpath(path, ROOT)}:{n}: {line.strip()[:100]}")
        self.assertEqual(bad, [], "use bin/py (the suite: bin/test), not python3 or .venv/bin/python:\n" + "\n".join(bad))

    def test_the_python_check_catches_both_spellings(self):
        for line in ("python3 src/vtk/cuts.py", "python3 -m unittest discover tests", "`.venv/bin/python -c 'x'`",
                     "VTK_E2E=1 python -m unittest tests.test_e2e_long", ".venv/bin/python src/vtk/x.py",
                     "python3 -u src/vtk/render.py", "python3.12 src/vtk/cuts.py", "/usr/bin/python3 src/vtk/cuts.py",
                     "python3 ./src/vtk/cuts.py", "python3 -B -m unittest", "venv/bin/python src/vtk/x.py",
                     "~/.pyenv/shims/python3 tests/test_render.py", "python3 -m pip install -r requirements.txt"):
            self.assertTrue(BARE.search(line) or VENV.search(line), line)
        for line in ("python3 -m venv .venv && .venv/bin/pip install -r requirements.txt", "bin/py src/vtk/cuts.py",
                     "sudo apt install ffmpeg python3-venv", "bin/test tests.test_render", "python3 -B -m venv .venv",
                     "Python 3.11 or newer; Python tests/ live in tests/", "bin/py -u src/vtk/render.py"):
            self.assertFalse(BARE.search(line) or VENV.search(line), line)

    def test_authors_files_are_the_authors(self):
        """A skill names a profile file in the video's author's folder, profile/<author>/..., never profile/x."""
        bad = []
        for path in SKILLS:
            with open(path, encoding="utf-8") as f:
                for n, line in enumerate(f, 1):
                    if OLD_PROFILE.search(line): bad.append(f"{os.path.relpath(path, ROOT)}:{n}: {line.strip()[:100]}")
        self.assertEqual(bad, [], "write profile/<author>/<file> (src/vtk/authors.py):\n" + "\n".join(bad))

    def test_the_long_form_reference_is_checked_and_pointed_to(self):
        """edit-video's long-form.md is a skill file these checks read, and SKILL.md points a horizontal video to it."""
        ref = os.path.join(ROOT, ".claude", "skills", "edit-video", "long-form.md")
        self.assertIn(ref, SKILLS)
        with open(os.path.join(os.path.dirname(ref), "SKILL.md"), encoding="utf-8") as f: skill = f.read()
        self.assertRegex(skill, r"horizontal video .*read `long-form\.md`")

    def test_the_profile_check_catches_a_flat_path(self):
        self.assertTrue(OLD_PROFILE.search("read `profile/brand.md`"))
        self.assertFalse(OLD_PROFILE.search("read `profile/<author>/brand.md`; no `profile/` yet"))


if __name__ == "__main__":
    unittest.main()
