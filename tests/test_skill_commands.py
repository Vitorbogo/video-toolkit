"""The skills run the toolkit with the project's environment: `.venv/bin/python src/vtk/...`, never the system
`python3`, which lacks the packages (each agent shell starts without `.venv` activated). They name a profile file in
the video's author's folder, `profile/<author>/...`.

    .venv/bin/python -m unittest discover tests
"""
import glob, os, re, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILLS = sorted(glob.glob(os.path.join(ROOT, ".claude", "skills", "**", "*.md"), recursive=True))
# python3 running a toolkit script or module; `python3 -m venv` (creating .venv) is allowed
BARE = re.compile(r"(?<![\w/.-])python3?\s+(?:src/|-m\s+(?!venv\b))")
# a file or folder under profile/ that skips the author's folder (src/vtk/authors.py)
OLD_PROFILE = re.compile(r"(?<![\w.-])profile/(?!<author>/)[\w.-]")


class SkillCommands(unittest.TestCase):
    def test_skills_found(self):
        self.assertTrue(SKILLS)

    def test_no_system_python(self):
        bad = []
        for path in SKILLS:
            with open(path, encoding="utf-8") as f:
                for n, line in enumerate(f, 1):
                    if BARE.search(line): bad.append(f"{os.path.relpath(path, ROOT)}:{n}: {line.strip()[:100]}")
        self.assertEqual(bad, [], "use .venv/bin/python, not python3:\n" + "\n".join(bad))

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
