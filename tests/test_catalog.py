"""The illustration style catalog (presets/illustration/styles/): each style's files and headings, the root
contract, no hardcoded panel size, literal colors or fonts outside the brand, and a deterministic render at both
panel sizes. For a style drawn by a bundled script (src/page.tsx), its sources too: what they import, the brand's
colors only, flat, no text of their own, and the notice of the copied files.

    bin/test tests.test_catalog
"""
import json, os, re, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import brand, illustration, jsbundle, preset

STYLES = os.path.join(ROOT, illustration.STYLES_DIR)
LITERAL = re.compile(r"(?i)(?<![\w-])#[0-9a-f]{3,8}(?![\w-])")


def read(*p):
    with open(os.path.join(*p), encoding="utf-8") as f:
        return f.read()


def written_text(tsx):
    """The words between a component's tags, comments left out."""
    code = re.sub(r"(?s:/\*.*?\*/)|(?m://.*$)", "", tsx)
    return re.findall(r"(?<!=)>\s*([A-Za-z][A-Za-z .,!?]+)\s*</", code)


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

    def test_text_in_a_color_slot_is_its_readable_twin(self):
        """A light palette's accent doesn't read on its ground: a style writes in --accent-text, --success-text
        (brand.TEXT_SLOTS), never in the slot itself."""
        for s in self.each():
            html = read(STYLES, s, "example.html")
            self.assertEqual(re.findall(r"(?<![\w-])color:\s*var\(--(accent|success|danger)\)", html), [], s)
            used = set(re.findall(r"var\(--(\w+)-text\)", html))
            self.assertLessEqual(used, set(brand.TEXT_SLOTS), s)

    def test_nothing_large_is_in_the_readable_accent(self):
        """On a light palette --accent-text is brown at a large size: what is written in it states its size, a small one
        (a size set elsewhere, by the script or by another rule, can't be told here). What is large is in --key-ink, on
        its --key-fill block. Not the bundled scripts: the windows of `screens` hold small text only."""
        for s in self.each():
            html = read(STYLES, s, "example.html").replace("var(--key-ink, var(--accent-text))", "var(--key-ink)")
            for use in re.finditer(r"var\(--accent-text\)", html):
                rule = html[max(html.rfind(c, 0, use.start()) for c in '{"'):use.end() + re.search('[}"]', html[use.end():]).start()]
                size = re.search(r"font-size:\s*(\d+)px", rule)
                self.assertTrue(size and int(size.group(1)) < illustration.LARGE, f"{s}: {rule}")
            self.assertEqual("var(--key-ink)" in html, "var(--key-fill)" in html, s)
            # an older brand.css has no --key-ink: the word stays in its accent, not in the ink of the others
            self.assertNotRegex(read(STYLES, s, "example.html"), r"var\(--key-ink(?!, var\(--accent-text\)\))", s)

    def test_the_whiteboard_draws_what_carries_meaning_in_ink(self):
        """The accent can be faint on a board: only what stresses something already drawn is in it."""
        html = read(STYLES, "whiteboard", "example.html")
        self.assertEqual(re.findall(r'id="([\w-]+)" class="acc"', html), ["underline", "circle"])

    def test_fonts_only_brand(self):
        """The brand's two, or one of the style's own: declared from its assets/, its licence there and on record."""
        notices = read(ROOT, "THIRD_PARTY_LICENSES.md")
        for s in self.each():
            html = read(STYLES, s, "example.html")
            own = {}
            for face in re.findall(r"@font-face\s*\{([^}]*)\}", html):
                family, = re.findall(r"font-family:\s*([^;]+)", face)
                own[family.strip()], = re.findall(r'url\("(assets/[^"]+)"\)', face)
            for f in own.values():
                self.assertTrue(os.path.isfile(os.path.join(STYLES, s, f)), f)
                path = "/".join((illustration.STYLES_DIR, s, f)).replace(os.sep, "/")
                self.assertIn(f"`{path}`", notices)
                licence, = re.findall(rf"(?s)`{re.escape(path)}`.*?`(presets/[^`]*OFL[^`]*)`", notices)[:1]
                self.assertTrue(os.path.isfile(os.path.join(ROOT, licence)), licence)
            html = re.sub(r"@font-face\s*\{[^}]*\}", "", html)
            for v in re.findall(r"font-family:\s*([^;}]+)", html):
                v = v.strip()
                self.assertTrue(v in ('"brand-title"', '"brand-text"', *own) or v.startswith("var("),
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

    def sources(self, sub="src"):
        """(style, path, text) of every file under a bundled style's `sub`."""
        out = [(s, os.path.join(dp, f), read(dp, f)) for s in self.each() if illustration.page_source(s)
               for dp, _, fs in os.walk(os.path.join(STYLES, s, sub)) for f in fs if not f.startswith(".")]
        self.assertTrue(out)
        return out

    def test_sources_import_only_the_pinned_packages(self):
        """Nothing outside src/vtk/js/package.json: Remotion above all (#175)."""
        with open(os.path.join(jsbundle.PINS, "package.json"), encoding="utf-8") as f:
            pinned = json.load(f)["dependencies"]
        for s, p, text in self.sources():
            names = re.findall(r"""(?m)^(?:import|export)\b[^;'"=]*['"]([^'"]+)['"]""", text)
            names += re.findall(r"""\b(?:import|require)\(\s*['"]([^'"]+)['"]""", text)
            for name in names:
                self.assertTrue(name.startswith(".") or name.split("/")[0] in pinned, f"{p}: {name}")

    def test_sources_take_the_brand_and_stay_flat(self):
        for s, p, text in self.sources():
            self.assertEqual(LITERAL.findall(text), [], p)
            self.assertIsNone(re.search(r"(?i)\b(?:rgba?|hsla?)\(|['\"](?:white|black)['\"]", text), p)
            # no shadow, glow or blur: gradients only as masks, in black and transparent
            self.assertIsNone(re.search(r"(?i)box-?shadow|text-?shadow|\bblur\(|radial-gradient|\bfilter:", text), p)
            for g in re.findall(r"linear-gradient\(([^`]*)`", text):
                self.assertNotIn("${L.", g, p)

    def test_sources_hold_no_text_of_their_own(self):
        """A word written in a component would be in one language for every video: it comes from content.js."""
        for s, p, text in self.sources():
            if p.endswith(".tsx"):
                self.assertEqual(written_text(text), [], p)

    def test_text_in_a_component_is_found(self):
        self.assertEqual(written_text("// a\nconst a = <b>Message</b>; /* <i>no</i>\n */ // <i>no</i>\n"), ["Message"])
        self.assertEqual(written_text("const f = (a) => <div>{a}</div>;"), [])

    def test_each_variant_has_its_content(self):
        for s in {s for s, _, _ in self.sources()}:
            have = sorted(f[:-3] for f in os.listdir(os.path.join(STYLES, s, "content")))
            self.assertEqual(have, sorted(illustration.variants(s)), s)
            for v in have:
                self.assertIn("window.CONTENT = {", read(STYLES, s, "content", v + ".js"))

    def test_copied_files_carry_their_notice(self):
        """src/cinetic/: the source path and commit in each file, the MIT notice in THIRD_PARTY_LICENSES.md."""
        notices = read(ROOT, "THIRD_PARTY_LICENSES.md")
        self.assertIn("Copyright (c) 2026 Leonxlnx", notices)
        copied = [(p, text) for _, p, text in self.sources() if f"{os.sep}cinetic{os.sep}" in p]
        self.assertTrue(copied)
        for p, text in copied:
            head = "\n".join(text.splitlines()[:7])
            for part in ("cinetic (MIT, Copyright (c) 2026 Leonxlnx", "skills/cinetic/kit/src/kit/", "Changed:"):
                self.assertIn(part, head, p)
            commit, = re.findall(r"\b[0-9a-f]{40}\b", head)
            self.assertIn(commit, notices, p)

    def test_unknown_style(self):
        with self.assertRaises(SystemExit):
            illustration.variants("nope")


if __name__ == "__main__":
    unittest.main()
