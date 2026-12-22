"""The illustration style catalog (presets/illustration/styles/): each style's files and headings, the root
contract, no hardcoded panel size, literal colors or fonts outside the brand, and a deterministic render at both
panel sizes.

    bin/test tests.test_catalog
"""
import os, re, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import illustration, preset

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
            self.assertIn('data-width="{{panel-w}}"', tag)
            self.assertIn('data-height="{{panel-h}}"', tag)
            self.assertIn(f'data-variant="{illustration.variants(s)[0]}"', tag)
            self.assertIn("window.__timelines", html)
            self.assertIn("assets/brand.css", html)

    def test_no_hardcoded_panel_size(self):
        """The panel's size reaches a style only as parameters: {{panel-w}}/{{panel-h}} in the viewport and #root
        (init fills them), var(--panel-w/h) for html, body and #root, and the content box (--content-*) for where
        the content goes. No pixel size of a panel anywhere."""
        for s in self.each():
            html = read(STYLES, s, "example.html")
            self.assertIn('content="width={{panel-w}}, height={{panel-h}}"', html, s)
            css = "".join(re.findall(r"(?is)<style[^>]*>(.*?)</style>", html))
            for sel in ("html, body", "#root"):
                rule = re.search(r"(?m)^\s*" + re.escape(sel) + r"\s*\{([^}]*)\}", css)
                self.assertTrue(rule, f"{s}: {sel}")
                self.assertRegex(rule.group(1), r"(?<![\w-])width:\s*var\(--panel-w\)", f"{s}: {sel}")
                self.assertRegex(rule.group(1), r"(?<![\w-])height:\s*var\(--panel-h\)", f"{s}: {sel}")
            for v in ("--content-x", "--content-y", "--content-w", "--content-h"):
                self.assertIn(f"var({v})", css, s)
            sizes = {str(n) for P in ("tiktok-vertical", "youtube-horizontal")
                     for n in self.panel(P)[:2]}
            for n in sorted(sizes):
                self.assertIsNone(re.search(rf"(?<![\w.#-]){n}(?![\w.])", html), f"{s}: literal {n}")

    def panel(self, name):
        p = illustration.panel_of(preset.load(os.path.join(ROOT, "presets", name + ".json")))
        return p.w, p.h

    def test_renders_at_both_sizes(self):
        """Every style x variant scaffolds at the vertical panel (882x850) and the 16:9 canvas (1920x1080): the root
        takes the size and no placeholder is left."""
        for name in ("tiktok-vertical", "youtube-horizontal"):
            panel = illustration.panel_of(preset.load(os.path.join(ROOT, "presets", name + ".json")))
            for s in self.each():
                for v in illustration.variants(s):
                    with self.subTest(preset=name, style=s, variant=v):
                        html = illustration._rewrite(read(STYLES, s, "example.html"), v, 10, panel)
                        tag = illustration.ROOT_TAG.search(html).group(0)
                        self.assertIn(f'data-width="{panel.w}" data-height="{panel.h}"', tag)
                        self.assertIn(f'content="width={panel.w}, height={panel.h}"', html)
                        self.assertNotIn("{{panel", html)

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
