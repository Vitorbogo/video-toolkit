"""The author's brand (src/vtk/brand.py): profile/<author>/brand.json merged onto the defaults and validated,
the illustration ground taken from the preset, contrast, and the CSS it writes for the illustrations.

    bin/test tests.test_brand
"""
import json, os, sys, tempfile, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from vtk import brand


def write(d, name, data):
    p = os.path.join(d, name)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(data, f)
    return p


def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


class Load(unittest.TestCase):
    def test_default_when_no_profile(self):
        self.assertEqual(brand.load("/nonexistent.json")["colors"]["accent"], "#F5A623")

    def test_partial_profile_merges(self):
        default = brand.load("/nonexistent.json")
        with tempfile.TemporaryDirectory() as d:
            b = brand.load(write(d, "b.json", {"colors": {"accent": "#00AAFF"}}))
        self.assertEqual(b["colors"]["accent"], "#00AAFF")
        self.assertEqual(b["colors"]["surface"], "#1E2740")
        self.assertEqual(b["fonts"], default["fonts"])

    def test_unknown_slot_fails(self):
        for bad, name in [({"colors": {"acent": "#000"}}, "acent"),
                          ({"fonts": {"hand": {"family": "X", "file": "x.ttf", "weight": 400}}}, "hand"),
                          ({"colour": {}}, "colour")]:
            with tempfile.TemporaryDirectory() as d:
                with self.assertRaises(SystemExit) as c:
                    brand.load(write(d, "b.json", bad))
                self.assertIn(name, str(c.exception))

    def test_styles_key_accepted(self):
        with tempfile.TemporaryDirectory() as d:
            b = brand.load(write(d, "b.json", {"styles": {"whiteboard": {"board": "#FDF6E3"}}}))
        self.assertEqual(b["styles"]["whiteboard"]["board"], "#FDF6E3")

    def test_brand_styles_validation(self):
        for bad, name in [({"styles": {"cards": {}}}, "cards"),
                          ({"styles": {"whiteboard": {"paper": "#FFF"}}}, "paper"),
                          ({"styles": {"whiteboard": {"board": "white"}}}, "board"),
                          ({"styles": {"whiteboard": "#FFFFFF"}}, "whiteboard")]:
            with tempfile.TemporaryDirectory() as d:
                with self.assertRaises(SystemExit) as c:
                    brand.load(write(d, "b.json", bad))
                self.assertIn(name, str(c.exception))

    def test_color_values_validated(self):
        for value in ["#FFF", "red", "#12345G", "#1234567", "0x141B2D", 123]:
            with self.subTest(value=value), tempfile.TemporaryDirectory() as d:
                with self.assertRaises(SystemExit) as c:
                    brand.load(write(d, "b.json", {"colors": {"accent": value}}))
                self.assertIn("colors.accent", str(c.exception))
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(brand.load(write(d, "b.json", {"colors": {"accent": "#00aaff"}}))["colors"]["accent"],
                             "#00aaff")

    def test_font_slots_validated(self):
        ok = {"family": "Inter", "file": "profile/fonts/Inter.ttf", "weight": 800}
        for slot, name in [("Inter", "fonts.title"),
                           ({**ok, "style": "italic"}, "style"),
                           ({"file": "x.ttf", "weight": 800}, "family"),
                           ({"family": "Inter", "weight": 800}, "file"),
                           ({**ok, "family": 1}, "family"),
                           ({**ok, "file": ["x.ttf"]}, "file"),
                           ({**ok, "weight": "800"}, "weight"),
                           ({**ok, "weight": 800.5}, "weight"),
                           ({**ok, "weight": True}, "weight")]:
            with self.subTest(slot=slot), tempfile.TemporaryDirectory() as d:
                with self.assertRaises(SystemExit) as c:
                    brand.load(write(d, "b.json", {"fonts": {"title": slot}}))
                self.assertIn(name, str(c.exception))
                self.assertIn("title", str(c.exception))
        with tempfile.TemporaryDirectory() as d:
            b = brand.load(write(d, "b.json", {"fonts": {"title": {"family": "Inter", "file": "x.ttf"}}}))
        self.assertEqual(b["fonts"]["title"]["family"], "Inter")

    def test_sections_must_be_objects(self):
        for key, value in [("colors", ["#FFFFFF"]), ("fonts", "Inter"), ("styles", [])]:
            with self.subTest(key=key), tempfile.TemporaryDirectory() as d:
                with self.assertRaises(SystemExit) as c:
                    brand.load(write(d, "b.json", {key: value}))
                self.assertIn(key, str(c.exception))
                self.assertIn("object", str(c.exception))

    def test_authors_must_be_json_object(self):
        for text in ['{"colors": {"accent": "#00AAFF",}}', "[]"]:
            with self.subTest(text=text), tempfile.TemporaryDirectory() as d:
                p = os.path.join(d, "brand.json")
                with open(p, "w", encoding="utf-8") as f:
                    f.write(text)
                with self.assertRaises(SystemExit) as c:
                    brand.load(p)
                self.assertIn(p, str(c.exception))


class Colors(unittest.TestCase):
    def test_ground_from_preset(self):
        self.assertEqual(brand.ground_from_preset({"canvas": {"bg": "0x141B2D"}}), "#141B2D")
        self.assertEqual(brand.ground_from_preset({"canvas": {"bg": "#141b2d"}}), "#141B2D")
        self.assertEqual(brand.ground_from_preset({"canvas": {"bg": "0X141b2d"}}), "#141B2D")

    def test_ground_must_be_six_digit_hex(self):
        for bg in ["black", "#FFF", "0x141B2", "141B2D", "0x141B2DFF", "#14 1B2D", 0x141B2D]:
            with self.subTest(bg=bg):
                with self.assertRaises(SystemExit) as c:
                    brand.ground_from_preset({"canvas": {"bg": bg}})
                self.assertIn("canvas.bg", str(c.exception))
                self.assertIn("6-digit hex", str(c.exception))

    def test_contrast(self):
        self.assertEqual(round(brand.contrast("#FFFFFF", "#000000"), 2), 21.0)
        self.assertLess(round(brand.contrast("#F5A623", "#FFFFFF"), 1), 3)


class TextSlots(unittest.TestCase):
    def test_a_slot_that_reads_is_itself(self):
        self.assertEqual(brand.text_vars(brand.load(None), "#141B2D"),
                         {"accent-text": "#F5A623", "success-text": "#3DDC84"})

    def test_one_that_does_not_moves_only_as_far_as_it_takes(self):
        """#808080 on white is 3.95:1; #767676 is the lightest grey that reads there (4.54:1), so 1% steps towards
        black stop within one of it."""
        c = brand.readable("#808080", "#000000", ["#FFFFFF"])
        self.assertIn(c, ("#767676", "#757575", "#747474"))

    def test_it_reads_on_the_ground_and_on_the_surface(self):
        """#767676 reads on white (4.54:1) and not on #EEEEEE (3.9:1), whichever of the two is which."""
        for ground, surface in (("#FFFFFF", "#EEEEEE"), ("#EEEEEE", "#FFFFFF")):
            b = {"colors": {"ink": "#000000", "surface": surface, "accent": "#767676", "success": "#767676"}}
            for name, c in brand.text_vars(b, ground).items():
                self.assertGreaterEqual(brand.contrast(c, "#EEEEEE"), 4.5, name)

    def test_an_accent_text_of_the_brands_own(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "brand.json")
            with open(p, "w") as f: json.dump({"colors": {"accent_text": "#FFD080"}}, f)
            b = brand.load(p)
        self.assertEqual(brand.text_vars(b, "#141B2D")["accent-text"], "#FFD080")
        self.assertEqual(brand.color_vars(b, "#141B2D")["accent"], "#F5A623")
        for ground, surface, on in (("#FFFFFF", "#000000", "ground"), ("#000000", "#FFFFFF", "surface")):
            with self.assertRaises(SystemExit) as c:
                brand.text_vars({"colors": {**b["colors"], "surface": surface}}, ground)
            self.assertRegex(str(c.exception), rf"accent_text #FFD080 reaches 1\.\d\d:1 on {on}")

    def test_ink_when_nothing_before_it_reads(self):
        self.assertEqual(brand.readable("#808080", "#777777", ["#FFFFFF"]), "#777777")


class Css(unittest.TestCase):
    def test_css(self):
        with tempfile.TemporaryDirectory() as d:
            css = read(brand.write_css(brand.load(None), "#141B2D", d))
            for s in ["--ground: #141B2D", "--accent: #F5A623", 'font-family: "brand-title"',
                      'font-family: "brand-text"', 'url("brand-title.ttf")',
                      "body::before", "body::after"]:
                self.assertIn(s, css)
            # a weight range: the styles ask for 700/800, and a regular-weight brand font must not be faux-bolded
            self.assertEqual(css.count("font-weight: 1 1000;"), 2)
            self.assertNotIn("font-weight: 800", css)
            self.assertTrue(os.path.exists(os.path.join(d, "brand-title.ttf")))
            self.assertTrue(os.path.exists(os.path.join(d, "brand-text.ttf")))

    def test_css_extra(self):
        with tempfile.TemporaryDirectory() as d:
            css = read(brand.write_css(brand.load(None), "#141B2D", d, extra={"board": "#FFFFFF"}))
            self.assertIn("--board: #FFFFFF", css)

    def test_missing_font_fails(self):
        b = brand.load(None)
        b["fonts"]["title"]["file"] = "/nope/x.ttf"
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(SystemExit) as c:
                brand.write_css(b, "#141B2D", d)
        self.assertIn("title", str(c.exception))
        self.assertIn("/nope/x.ttf", str(c.exception))

    def test_font_extension_kept(self):
        for ext, fmt in [(".woff2", "woff2"), (".otf", "opentype"), (".ttf", "truetype")]:
            with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as out:
                src = os.path.join(d, "x" + ext)
                with open(src, "wb") as f:
                    f.write(b"font")
                b = brand.load(None)
                b["fonts"]["text"]["file"] = src
                css = read(brand.write_css(b, "#141B2D", out))
                self.assertTrue(os.path.exists(os.path.join(out, "brand-text" + ext)))
                self.assertIn('url("brand-text%s") format("%s")' % (ext, fmt), css)


if __name__ == "__main__":
    unittest.main()
