"""hook.py: edit.json's "hook" (on-screen text over the opening), its checks and its picture.

    bin/test tests.test_hook
"""
import functools, os, sys, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from PIL import ImageFont
from vtk import brand, hook, preset

P = preset.load(os.path.join(ROOT, "presets/tiktok-vertical.json"))
B = brand.load(None)  # the default brand slots only


class Check(unittest.TestCase):
    def test_absent_is_no_hook(self):
        self.assertIsNone(hook.check(None, 2.0))

    def test_a_valid_hook_keeps_its_text_style_and_until(self):
        self.assertEqual(hook.check({"text": "  Stop doing this  ", "style": "quote", "until": 1.2}, 2.0),
                         {"text": "Stop doing this", "style": "quote", "until": 1.2})

    def test_until_left_out_is_the_craft_default(self):
        self.assertEqual(hook.check({"text": "Hi", "style": "boxed"}, 3.0)["until"], hook.DEFAULT_UNTIL)

    def test_until_past_the_first_piece_is_refused(self):
        with self.assertRaises(hook.HookError) as e:
            hook.check({"text": "Hi", "style": "boxed", "until": 2.5}, 2.0)
        self.assertIn("first piece", str(e.exception)); self.assertIn("2.0", str(e.exception))

    def test_the_default_until_past_a_short_first_piece_is_refused_too(self):
        with self.assertRaises(hook.HookError):
            hook.check({"text": "Hi", "style": "boxed"}, 1.0)

    def test_bad_values_are_clear_errors(self):
        for h, words in [({"text": "", "style": "boxed"}, "text"), ({"text": "   ", "style": "boxed"}, "text"),
                         ({"text": "Hi", "style": "banner"}, "banner"), ({"text": "Hi"}, "style"),
                         ({"text": "Hi", "style": "boxed", "until": 0}, "until"),
                         ({"text": "Hi", "style": "boxed", "until": True}, "until"),
                         ({"text": "Hi", "style": "boxed", "size": 3}, "size"), ("Hi", "object")]:
            with self.subTest(h=h), self.assertRaises(hook.HookError) as e:
                hook.check(h, 2.0)
            self.assertIn(words, str(e.exception))
            self.assertIn("\"hook\"", str(e.exception))


class Picture(unittest.TestCase):
    def test_both_styles_draw_with_the_brand_slots(self):
        for style in hook.STYLES:
            with self.subTest(style=style):
                img, y = hook.picture({"text": "Three things nobody tells you", "style": style, "until": 1.5},
                                      P, B, 1080)
                self.assertEqual(img.width, 1080)
                self.assertEqual(y, P["hook"]["top"])
                colors = {c for _, c in img.getcolors(1 << 20)}
                ink = tuple(int(B["colors"]["ink"][i:i + 2], 16) for i in (1, 3, 5)) + (255,)
                self.assertIn(ink, colors)  # boxed: the boxes; quote: the text

    def test_pictures_are_unchanged_pixel_for_pixel(self):
        # the boxed drawing is shared with thumb.py's "boxed" cover layout: sharing it must not move a pixel of the
        # hook (hashes taken before it was shared; they change only with Pillow/FreeType or the fonts). Taken with
        # Pillow's basic text layout: where Pillow has raqm (with libfribidi, as on Ubuntu) raqm is its default and
        # places the glyphs differently, so the test asks for the basic one
        import hashlib
        basic = functools.partial(ImageFont.truetype, layout_engine=ImageFont.Layout.BASIC)
        self.enterContext(mock.patch.object(ImageFont, "truetype", basic))
        want = {"boxed": ((1080, 326), "c52c8e8981c3a00bd0c4991c2d347aeb"),
                "quote": ((1080, 284), "ec3b0e8d0f463e105936493ce58b9695")}
        for style, (size, md5) in want.items():
            with self.subTest(style=style):
                h = hook.check({"text": "Nobody tells you this about the context window", "style": style}, 3.0)
                img, y = hook.picture(h, P, B, 1080)
                self.assertEqual((y, img.size, hashlib.md5(img.tobytes()).hexdigest()), (790, size, md5))

    def test_a_long_video_draws_a_hook_only_when_asked(self):
        # kind "long": the skill proposes no hook (a Shorts feed craft), but one edit.json asks for is drawn the same
        L = preset.load(os.path.join(ROOT, "presets/youtube-horizontal.json"))
        self.assertEqual(preset.kind(L), "long")
        self.assertIsNone(hook.check(None, 2.0))
        img, y = hook.picture(hook.check({"text": "Nobody tells you this", "style": "boxed"}, 2.0), L, B,
                              L["canvas"]["w"])
        self.assertEqual(img.size[0], L["canvas"]["w"])
        self.assertLess(y + img.size[1], L["canvas"]["h"])

    def test_boxed_has_one_box_per_line(self):
        img, _ = hook.picture({"text": "One two three four five six seven eight nine ten eleven twelve",
                               "style": "boxed", "until": 1.5}, P, B, 1080)
        a = img.getchannel("A"); col = [a.getpixel((img.width // 2, y)) for y in range(img.height)]
        runs = sum(1 for y in range(1, len(col)) if col[y] and not col[y - 1]) + (1 if col[0] else 0)
        self.assertGreaterEqual(runs, 2)  # separate boxes, a gap between lines

    def test_long_text_shrinks_then_errors(self):
        short, _ = hook.picture({"text": "Short", "style": "boxed", "until": 1.5}, P, B, 1080)
        long_, _ = hook.picture({"text": "A much longer hook that needs a smaller font to fit in its lines",
                                 "style": "boxed", "until": 1.5}, P, B, 1080)
        self.assertLessEqual(long_.height, P["hook"]["max_lines"] * P["hook"]["size"] * 2)
        with self.assertRaises(hook.HookError) as e:
            hook.picture({"text": " ".join(["word"] * 80), "style": "quote", "until": 1.5}, P, B, 1080)
        self.assertIn("does not fit", str(e.exception))
        self.assertGreater(short.height, 0)

    def test_half_scale_is_half_the_size(self):
        h = {"text": "Hook", "style": "boxed", "until": 1.5}
        full, y = hook.picture(h, P, B, 1080)
        half, y2 = hook.picture(h, P, B, 540, k=0.5)
        self.assertEqual(half.width, 540); self.assertAlmostEqual(half.height, full.height / 2, delta=4)
        self.assertAlmostEqual(y2, y / 2, delta=2)

    def test_a_hook_reaching_the_captions_is_an_error(self):
        Q = preset.merge(P, {"hook": {"top": 1500}})
        with self.assertRaises(hook.HookError) as e:
            hook.picture({"text": "One two three four five six seven", "style": "boxed", "until": 1.5}, Q, B, 1080)
        self.assertIn("caption", str(e.exception))


if __name__ == "__main__":
    unittest.main()
