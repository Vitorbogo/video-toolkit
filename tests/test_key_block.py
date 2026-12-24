"""The block behind the key word on a light ground (kinetic, flat-icons outline): from the numbers in each example.html
and the default font's own glyphs, that it covers the word and touches nothing else. Without a browser; the same on
rendered frames, opt-in: tests/test_styles_lint.py.

    bin/test tests.test_key_block
"""
import os, re, sys, unittest

from PIL import ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import illustration, preset

FONTS = os.path.join(ROOT, "assets", "fonts")
STACK = '.block[data-variant="stack"] '
WORD = '.block[data-variant="word"] '
HUG = ".block .hug::before"
EDGE = 30  # px of ground at least between a block and the panel's edge


def page(style):
    with open(os.path.join(ROOT, illustration.STYLES_DIR, style, "example.html"), encoding="utf-8") as f: return f.read()


def rules(style):
    """[(selectors, declarations)] of the style's CSS, comments out."""
    css = re.sub(r"(?s)/\*.*?\*/", "", re.search(r"(?s)<style>(.*?)</style>", page(style)).group(1))
    return [([s.strip() for s in sel.split(",")], dict(re.findall(r"([\w-]+):\s*([^;]+)", body)))
            for sel, body in re.findall(r"([^{}]+)\{([^}]*)\}", css)]


def css(style, selector, prop, shared=False):
    """The value in the one rule for this selector alone (shared: for it among others). None there is an error, not the
    value of a rule it shares: a selector spelled another way would leave the test reading another rule."""
    found = [d[prop] for sels, d in rules(style) if prop in d and (selector in sels if shared else sels == [selector])]
    if len(found) != 1: raise AssertionError(f"{style}: {len(found)} rules set {prop} for {selector!r}: update this test")
    return found[0]


def inset(style, selector, unit="em", shared=False):
    """How far a block goes past its element: (top, side, bottom)."""
    v = [-float(x) for x in re.findall(rf"(-?[\d.]+)(?:{unit})?(?=\s|$)", css(style, selector, "inset", shared))]
    return v[0], v[1] if len(v) > 1 else v[0], v[2] if len(v) > 2 else v[0]


def ink(text, font="Poppins-ExtraBold.ttf", line=1.0):
    """(top, bottom) of the text's ink in em, from the top of its line box."""
    f = ImageFont.truetype(os.path.join(FONTS, font), 1000)
    up, down = f.getmetrics()
    _, top, _, bottom = f.getbbox(text, anchor="ls")
    base = line / 2 + (up - down) / 2000
    return base + top / 1000, base + bottom / 1000


class Kinetic(unittest.TestCase):
    def covers(self, top, bottom, text, line=1.0):
        a, b = ink(text, line=line)
        self.assertLess(-top, a, text); self.assertGreater(line + bottom, b, text)

    def test_only_the_color_reaches_a_dark_ground(self):
        """Without .block, .acc changes nothing but the color."""
        for sels, d in rules("kinetic"):
            if any(".acc" in s and ".block" not in s for s in sels): self.assertEqual(list(d), ["color"], sels)

    def test_the_word_is_covered(self):
        top, _, bottom = inset("kinetic", HUG, shared=True)
        for text in ("\u00caxito", "\u00c0s", "liga\u00e7\u00e3o", "Qgjpy"): self.covers(top, bottom, text)

    def test_a_number_is_covered_and_clear_of_its_unit(self):
        """A comma's tail included. 20 to 24 px from the block to the top of the unit's "h", at any size of the number."""
        line = float(css("kinetic", '#root[data-variant="word"] .kw .n', "line-height"))
        top, _, bottom = inset("kinetic", WORD + ".acc .n::before")
        for text in ("3,5", "1,000", "42"): self.covers(top, bottom, text, line)
        em, px = map(float, re.fullmatch(r"calc\(([\d.]+)em \+ ([\d.]+)px\)",
                                         css("kinetic", WORD + ".acc .n:not(:last-child)", "margin-bottom")).groups())
        unit = '#root[data-variant="word"] .kw .unit'
        size, own = (float(css("kinetic", unit, p)[:-2]) for p in ("font-size", "margin-top"))
        for number in (100, 280):
            gap = (em - bottom) * number + px + own + ink("horas", "Poppins-Bold.ttf")[0] * size
            self.assertTrue(20 <= gap <= 24, (number, gap))

    def test_a_line_is_covered_and_clear_of_its_neighbours(self):
        top, _, bottom = inset("kinetic", STACK + ".acc::before")
        for text in ("\u00caxito", "\u00c0s", "liga\u00e7\u00e3o"): self.covers(top, bottom, text)
        gap = float(css("kinetic", '#root[data-variant="stack"] #words', "gap")[:-2])
        gap += float(re.fullmatch(r"([\d.]+)em 0", css("kinetic", STACK + ".acc", "margin")).group(1))
        for text in ("liga\u00e7\u00e3o", "Qgjpy"): self.assertGreater(gap - top, ink(text)[1] - 1, text)  # the line above
        for text in ("\u00caxito", "\u00c0s"): self.assertGreater(gap - bottom, -ink(text)[0], text)  # the line below

    def test_a_font_with_longer_tails_is_drawn_over_the_block(self):
        self.assertGreater(int(css("kinetic", STACK + ".kw:not(.acc)", "z-index")), 0)
        self.assertFalse([d for sels, d in rules("kinetic") if "z-index" in d and STACK + ".acc" in sels])

    def test_a_long_word_keeps_its_block_off_the_edge(self):
        """At the size the script gives it, which it works out from the letters' number alone."""
        script = page("kinetic")
        em, caps, side, most = (float(re.search(p, script).group(1)) for p in
                                (r"\bEM = ([\d.]+)", r"CAPS_EM = ([\d.]+)", r": EM\) \+ ([\d.]+)", r"word: (\d+)"))
        self.assertAlmostEqual(side, 2 * inset("kinetic", HUG, shared=True)[1])
        f = ImageFont.truetype(os.path.join(FONTS, "Poppins-ExtraBold.ttf"), 1000)
        for name in ("tiktok-vertical", "youtube-horizontal"):
            w = illustration.panel_of(preset.load(os.path.join(ROOT, "presets", name + ".json"))).content[2]
            for text in ("COMUNICA\u00c7\u00c3O", "ORGANIZA\u00c7\u00c3O", "AMANH\u00c3", "MAM\u00c3E", "WORKFLOW", "comunica\u00e7\u00e3o"):
                size = min(most, (w - 122) // (len(text) * (caps if text.isupper() else em) + side))
                room = (w - (f.getlength(text) / 1000 - 0.01 * len(text) + side) * size) / 2  # its letter-spacing
                self.assertGreaterEqual(room, EDGE, (name, text))
            # a number's block is as wide as its widest digits, all of them (0 to 9 in turn)
            most_n, side_n = int(re.search(r"number: (\d+)", script).group(1)), 2 * inset("kinetic", WORD + ".acc .n::before")[1]
            for n in range(1, 11):
                size = min(most_n, (w - 122) // (n * em + side))
                widest = max(f.getlength(d * n) for d in "0123456789") / 1000 - 0.01 * n
                self.assertGreaterEqual((w - (widest + side_n) * size) / 2, EDGE, (name, n))


class FlatIcons(unittest.TestCase):
    def test_the_key_icon_is_covered_and_clear_of_the_arrows_and_its_label(self):
        """The icon's strokes start 8 px inside its 200 px box (Lucide keeps 1 of 24 units clear)."""
        html = page("flat-icons")
        past = inset("flat-icons", '#root[data-variant="outline"] .key .tile::before', "px")[0]
        self.assertGreaterEqual(past, 4)
        num = lambda p: tuple(map(float, re.search(p, html).groups()))
        x, y = num(r'class="node key"[^>]*left: (\d+)px; top: (\d+)px')
        box, = num(r"\.tile \{ width: (\d+)px"); node, = num(r"\.node \{[^}]*width: (\d+)px")
        half, = num(r"\.head \{[^}]*stroke-width: (\d+)"); shaft, = num(r"\.shaft \{[^}]*stroke-width: (\d+)")
        tip, = num(r'id="h3" class="head" d="M\d+ \d+ L(\d+)'); start, = num(r'id="a4"[^>]*d="M\d+ (\d+)')
        label, = num(r"\.label \{ margin-top: (\d+)px")
        self.assertGreaterEqual(tip - half / 2 - (x + (node + box) / 2 + past), 14)  # the arrow that ends at it
        self.assertGreaterEqual(y - past - (start + shaft / 2), 14)  # the one that leaves it
        self.assertGreaterEqual(label - past, 10)


if __name__ == "__main__":
    unittest.main()
