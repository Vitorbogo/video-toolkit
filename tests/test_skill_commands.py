"""The skills run the toolkit with the project's environment: `.venv/bin/python src/vtk/...`, never the system
`python3`, which lacks the packages (each agent shell starts without `.venv` activated).

    .venv/bin/python -m unittest discover tests
"""
import glob, os, re, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILLS = sorted(glob.glob(os.path.join(ROOT, ".claude", "skills", "**", "*.md"), recursive=True))
# python3 running a toolkit script or module; `python3 -m venv` (creating .venv) is allowed
BARE = re.compile(r"(?<![\w/.-])python3?\s+(?:src/|-m\s+(?!venv\b))")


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


if __name__ == "__main__":
    unittest.main()
