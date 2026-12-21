"""Opt-in: the real `hyperframes lint` and `illustration.py check` on every style x variant, at the vertical panel
(882x850) and the 16:9 canvas (1920x1080) (needs Node and network for npx), and the GSAP version our styles load
matches the one HyperFrames vendors.

    VTK_HF_TESTS=1 .venv/bin/python -m unittest tests.test_styles_lint -v
"""
import glob, json, os, re, shutil, subprocess, sys, tempfile, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from vtk import brand, illustration, preset

PRESETS = [os.path.join(illustration.ROOT, "presets", n + ".json") for n in ("tiktok-vertical", "youtube-horizontal")]


@unittest.skipUnless(os.environ.get("VTK_HF_TESTS") == "1" and shutil.which("npx"),
                     "set VTK_HF_TESTS=1 (and have npx) to run the real HyperFrames lint")
class StylesLint(unittest.TestCase):
    def test_every_variant_lints(self):
        b = brand.load("/nonexistent.json")
        for path in PRESETS:
            panel = illustration.panel_of(preset.load(path))
            for style in illustration.styles():
                for variant in illustration.available_variants(style, b):
                    with self.subTest(preset=os.path.basename(path), style=style, variant=variant), \
                            tempfile.TemporaryDirectory() as tmp:
                        project = os.path.join(tmp, "illustration")
                        illustration.scaffold(project, style, variant, illustration.example_duration(style), b,
                                              "#141B2D", panel)
                        r = subprocess.run(illustration.HF + ["lint"], cwd=project, capture_output=True, text=True)
                        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_every_variant_fits_the_frame(self):
        """illustration.py check: rendered and put through render.py --panel, no variant shows as a box, and on 16:9
        the camera's reserved area stays clear."""
        b = brand.load("/nonexistent.json")
        for path in PRESETS:
            with self.subTest(preset=os.path.basename(path)), tempfile.TemporaryDirectory() as tmp:
                results = illustration.check(tmp, b, path)
                self.assertEqual({n: p for n, p in results.items() if p}, {})

    def test_gsap_matches_hyperframes(self):
        hf_version = illustration.HF[1].split("@", 1)[1]
        pkgs = []
        for pj in glob.glob(os.path.expanduser("~/.npm/_npx/*/node_modules/hyperframes/package.json")):
            with open(pj, encoding="utf-8") as f:
                if json.load(f).get("version") == hf_version:
                    pkgs.append(os.path.dirname(pj))
        if not pkgs:
            self.skipTest(f"hyperframes@{hf_version} not found in the npx cache (~/.npm/_npx)")
        ours = re.search(r"/gsap@([^/]+)/", illustration.GSAP_URL).group(1)
        for pkg in pkgs:
            vendored = [os.path.basename(d).split("@", 1)[1]
                        for d in glob.glob(os.path.join(pkg, "dist", "vendor", "npm", "gsap@*"))]
            self.assertEqual(vendored, [ours], f"{pkg}: HyperFrames vendors gsap {vendored}, GSAP_URL has {ours}")


if __name__ == "__main__":
    unittest.main()
