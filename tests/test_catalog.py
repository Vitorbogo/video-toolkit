import os, re, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import illustration

STYLES = os.path.join(ROOT, illustration.STYLES_DIR)
LITERAL = re.compile(r"(?i)(?<![\w-])#[0-9a-f]{3,8}(?![\w-])")


def read(*p):
    with open(os.path.join(*p), encoding="utf-8") as f:
        return f.read()


class Catalog(unittest.TestCase):
    def each(self):
        names = illustration.styles()
        self.assertTrue(names)
        return names

    def test_files(self):
        for s in self.each():
            for f in ("style.md", "example.html"):
                self.assertTrue(os.path.isfile(os.path.join(STYLES, s, f)), f"{s}/{f}")

    def test_headings(self):
        for s in self.each():
            heads = re.findall(r"(?m)^## (.+?)\s*$", read(STYLES, s, "style.md"))
            self.assertEqual(heads, illustration.HEADINGS, s)

    def test_variants_present(self):
        for s in self.each():
            self.assertTrue(illustration.variants(s), s)

    def test_root_contract(self):
        for s in self.each():
            html = read(STYLES, s, "example.html")
            m = re.search(r"<[^>]*\bid=\"root\"[^>]*>", html)
            self.assertTrue(m, s)
            tag = m.group(0)
            for a in ("data-composition-id", "data-start", "data-duration"):
                self.assertIn(a, tag, f"{s} {a}")
            self.assertIn('data-width="882"', tag)
            self.assertIn('data-height="850"', tag)
            self.assertIn(f'data-variant="{illustration.variants(s)[0]}"', tag)
            self.assertIn("window.__timelines", html)
            self.assertIn("assets/brand.css", html)

    def test_no_literal_colors(self):
        for s in self.each():
            html = read(STYLES, s, "example.html")
            zones = re.findall(r"(?is)<style[^>]*>(.*?)</style>", html)
            zones += re.findall(r"(?i)\b(?:style|fill|stroke)=\"([^\"]*)\"", html)
            for z in zones:
                self.assertEqual(LITERAL.findall(z), [], s)
            self.assertIsNone(re.search(r"(?i)\b(?:rgba?|hsla?)\(", html), s)

    def test_fonts_only_brand(self):
        for s in self.each():
            html = read(STYLES, s, "example.html")
            for v in re.findall(r"font-family:\s*([^;}]+)", html):
                v = v.strip()
                self.assertTrue(v in ('"brand-title"', '"brand-text"') or v.startswith("var("),
                                f"{s}: {v}")

    def test_deterministic(self):
        roots = [STYLES]
        extra = os.path.join(ROOT, "assets", "illustration")
        if os.path.isdir(extra):
            roots.append(extra)
        bad = ("Math.random", "Date.now", "performance.now", "fetch(")
        for r in roots:
            for dp, _, fs in os.walk(r):
                for f in fs:
                    try:
                        txt = read(dp, f)
                    except UnicodeDecodeError:
                        continue
                    for b in bad:
                        self.assertNotIn(b, txt, os.path.join(dp, f))

    def test_gsap_url(self):
        for s in self.each():
            for u in re.findall(r"<script[^>]*\bsrc=\"(http[^\"]*)\"", read(STYLES, s, "example.html")):
                self.assertEqual(u, illustration.GSAP_URL, s)

    def test_unknown_style(self):
        with self.assertRaises(SystemExit):
            illustration.variants("nope")


if __name__ == "__main__":
    unittest.main()
