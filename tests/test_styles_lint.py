"""Opt-in: the real `hyperframes lint` on every style x variant (needs Node and network for npx).

    VTK_HF_TESTS=1 .venv/bin/python -m unittest tests.test_styles_lint -v
"""
import os, shutil, subprocess, sys, tempfile, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from vtk import brand, illustration


@unittest.skipUnless(os.environ.get("VTK_HF_TESTS") == "1" and shutil.which("npx"),
                     "set VTK_HF_TESTS=1 (and have npx) to run the real HyperFrames lint")
class StylesLint(unittest.TestCase):
    def test_every_variant_lints(self):
        b = brand.load("/nonexistent.json")
        for style in illustration.styles():
            for variant in illustration.available_variants(style, b):
                with self.subTest(style=style, variant=variant), tempfile.TemporaryDirectory() as tmp:
                    project = os.path.join(tmp, "illustration")
                    illustration.scaffold(project, style, variant, illustration.example_duration(style), b, "#141B2D")
                    r = subprocess.run(illustration.HF + ["lint"], cwd=project, capture_output=True, text=True)
                    self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
