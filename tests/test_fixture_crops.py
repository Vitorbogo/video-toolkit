"""Crop geometry in test fixtures comes from a shipped preset (CODING_STANDARDS.md rule 4, #138).

A test fixture's camera_crop/slide_crop is built with media.shipped_source(<preset>, w, h): the shipped preset's
source scaled to the test recording, so the camera window keeps its place in the screen. A literal crop in tests/
fails here unless its scope is in ALLOWED, with the reason its shape is on purpose. #123's Views fixture is why: its
slide_crop left the camera window out, which no screen + camera recording does, and the suite stayed green while
the shipped geometry rendered the camera inside the "screen" view.

The scan reads the AST, so spacing, quotes and line breaks don't matter. A literal crop is a list or tuple of numbers
written out ([160, 90, 480, 270]). It sees one given to a "camera_crop"/"slide_crop" key in a dict literal, as a
keyword (dict(S, camera_crop=[...]), f(slide_crop=(...))), as the argument after the key (S.setdefault("camera_crop",
[...])) or by a subscript assignment (S["camera_crop"] = [...]), and a name or attribute there (CAM, self.CAM) that
the same file binds to one, plain or annotated (CAM: list = [...]), directly or through other names (C2 = CAM). In a
string it sees the JSON text of a key, a colon and a list that starts with a number (either quote). It does not see
a crop with a computed element ([w // 2, ...]: arithmetic, a comprehension, a function's result), a constant bound
in another module or by unpacking, a key built at run time, or JSON text whose key and list are split across string
pieces.

    bin/test tests.test_fixture_crops
"""
import ast, glob, os, re, sys, unittest, warnings

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media

KEYS = ("camera_crop", "slide_crop")
JSON_CROP = re.compile(r"""["'](camera_crop|slide_crop)["']\s*:\s*\[\s*-?\d""")  # "camera_crop": [1 in a string
HELPER = "media.shipped_source(<preset>, w, h)"

# (file under tests/, scope) -> why the literal crop is on purpose. A scope is a dotted name (Class.method, function,
# a module- or class-level constant); it covers everything inside it.
ALLOWED = {
    ("media.py", "tiny_preset"):
        "the vertical layout's shape (camera top right, screen on the left, apart, like tiktok-vertical) on the 4:3 "
        "W x H recording; every short render test is built on it",
    ("media.py", "tiny_camera_preset"):
        "layout.py's crop for a camera-only recording: the largest centered 9:16 crop of the W x H recording",
    ("test_render.py", "Crops"): "render.check_source's checks: crops it accepts and the ones it refuses",
    ("test_render.py", "Resume.test_hash_changes_with_what_affects_the_clip"):
        "a clip_hash input: any other crop must change the hash, the value is not a geometry",
    ("test_layout.py", "Start.test_horizontal_camera_only_is_16_9_at_the_recordings_rate"):
        "layout.py's computed crops: the expected values of what it writes",
    ("test_fixture_crops.py", "ShippedSource"): "shipped_source's expected values, worked out by hand",
    ("test_fixture_crops.py", "LiteralCrops.test_the_scan_sees_every_form"): "the scan's own probes, one per form",
    ("test_preset.py", "Load.test_override_merges_onto_base"):
        "preset.merge's override of a list: any value, not a geometry",
}


def literal_crops(tree):
    """[(line, key, scope)] of every literal crop the module's AST gives a crop key (see the module docstring)."""
    def numbers(v):
        num = lambda e: isinstance(e, ast.Constant) and type(e.value) in (int, float) or \
            isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.USub) and num(e.operand)
        return isinstance(v, (ast.List, ast.Tuple)) and all(num(e) for e in v.elts)

    def assigned(node):
        """(targets, value) of a plain or annotated assignment with a value, else ([], None)."""
        if isinstance(node, ast.Assign): return node.targets, node.value
        if isinstance(node, ast.AnnAssign) and node.value is not None: return [node.target], node.value
        return [], None

    def name(v):
        return v.id if isinstance(v, ast.Name) else v.attr if isinstance(v, ast.Attribute) else None

    # the names bound to a literal crop anywhere in the file (CAM = [...], cls.CAM: list = [...], C2 = CAM)
    pairs = [assigned(node) for node in ast.walk(tree)]
    consts, grew = set(), True
    while grew:
        bound = {name(t) for targets, v in pairs if v is not None and (numbers(v) or name(v) in consts)
                 for t in targets if name(t)}
        grew, consts = not bound <= consts, consts | bound

    def literal(v):
        return numbers(v) or name(v) in consts

    def key(k):
        return k.value if isinstance(k, ast.Constant) and k.value in KEYS else None

    hits = []

    def visit(node, scope, in_def):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            scope = f"{scope}.{node.name}" if scope else node.name
        targets, value = assigned(node)
        if targets and not in_def and isinstance(targets[0], ast.Name):
            scope = f"{scope}.{targets[0].id}" if scope else targets[0].id  # a module or class constant
        if isinstance(node, ast.Dict):
            hits.extend((v.lineno, key(k), scope) for k, v in zip(node.keys, node.values) if key(k) and literal(v))
        elif isinstance(node, ast.Call):
            hits.extend((kw.value.lineno, kw.arg, scope) for kw in node.keywords
                        if kw.arg in KEYS and literal(kw.value))
            hits.extend((v.lineno, key(k), scope) for k, v in zip(node.args, node.args[1:]) if key(k) and literal(v))
        elif targets and literal(value):
            hits.extend((node.lineno, key(t.slice), scope) for t in targets
                        if isinstance(t, ast.Subscript) and key(t.slice))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            hits.extend((node.lineno + node.value.count("\n", 0, m.start()), m[1], scope)
                        for m in JSON_CROP.finditer(node.value))
        in_def = in_def or isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda))
        for child in ast.iter_child_nodes(node):
            visit(child, scope, in_def)

    visit(tree, "", False)
    return sorted(hits)


def covers(entry, scope):
    """True when the ALLOWED scope entry is scope or holds it."""
    return scope == entry or scope.startswith(entry + ".")


def allowed(name, scope):
    return any(f == name and covers(s, scope) for f, s in ALLOWED)


def scan():
    """{(file, scope): [(line, key)]} of the literal crops in tests/*.py."""
    found = {}
    for path in sorted(glob.glob(os.path.join(ROOT, "tests", "*.py"))):
        with open(path, encoding="utf-8") as f, warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)  # a module's own escape sequences are not this test's
            tree = ast.parse(f.read(), path)
        for line, k, scope in literal_crops(tree):
            found.setdefault((os.path.basename(path), scope), []).append((line, k))
    return found


class LiteralCrops(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.found = scan()

    def test_no_literal_crop_outside_the_allowlist(self):
        bad = [f"tests/{f}:{line}: a literal {k} in {scope or 'the module'}"
               for (f, scope), hits in self.found.items() if not allowed(f, scope) for line, k in hits]
        self.assertFalse(bad, "\n" + "\n".join(bad) + f"\nBuild the fixture's source with {HELPER} "
                              "(tests/media.py): a shipped preset scaled to the recording. If the shape is on purpose, "
                              "add (file, scope) to ALLOWED in tests/test_fixture_crops.py with the reason.")

    def test_every_allowlist_entry_still_covers_a_literal(self):
        stale = [(f, s) for f, s in ALLOWED if not any(g == f and covers(s, scope) for g, scope in self.found)]
        self.assertEqual(stale, [], "these ALLOWED entries cover no literal crop any more: remove them")

    def test_the_scan_sees_every_form(self):
        src = '''
CAM = (1, 2, 3, -4)
class T:
    S = {"camera_crop" : [1, 2, 3, 4]}
    def f(self):
        a = {'slide_crop':
             [1, 2, 3, 4]}
        b = dict(S, camera_crop=[1, 2, 3, 4])
        S["slide_crop"] = [1, 2, 3, 4]
        c = {"camera_crop": CAM, "slide_crop": self.CAM}
        ok = {"camera_crop": media.shipped_source("youtube-horizontal", 640, 360)["camera_crop"],
              "slide_crop": None, "other": [1, 2, 3, 4]}
        S["slide_crop"] = [w // 2, h, 0, 0]  # computed: not a literal
def g():
    return f(slide_crop=(1, 2, 3, 4))
CAM2: list = [1, 2, 3, 4]
C2 = CAM2
C3 = C2
def h(S):
    S.setdefault("camera_crop", [1, 2, 3, 4])
    S.setdefault("slide_crop", C3)
    S.setdefault("camera_crop", media.shipped_source("youtube-horizontal", 640, 360)["camera_crop"])
    json.loads('{"w": 640, "slide_crop" :[320, 180, 0, 0]}')
    json.loads("""{"source":
        {'camera_crop': [1, 2, 3, 4]}}""")
    "camera_crop: [1, 2, 3, 4] and 'camera_crop': [w, h, 0, 0]"  # no quoted key, no number: not a literal
'''
        self.assertEqual(literal_crops(ast.parse(src)),
                         [(4, "camera_crop", "T.S"), (7, "slide_crop", "T.f"), (8, "camera_crop", "T.f"),
                          (9, "slide_crop", "T.f"), (10, "camera_crop", "T.f"), (10, "slide_crop", "T.f"),
                          (15, "slide_crop", "g"), (20, "camera_crop", "h"), (21, "slide_crop", "h"),
                          (23, "slide_crop", "h"), (25, "camera_crop", "h")])


class ShippedSource(unittest.TestCase):
    """media.shipped_source against values worked out by hand from the shipped presets."""

    def test_youtube_horizontal_at_a_third(self):
        # presets/youtube-horizontal.json: 1920x1080, camera [480, 270, 1392, 762], screen [1920, 1080, 0, 0]
        self.assertEqual(media.shipped_source("youtube-horizontal", 640, 360),
                         {"w": 640, "h": 360, "camera_crop": [160, 90, 464, 254], "slide_crop": [640, 360, 0, 0]})

    def test_a_camera_only_preset_keeps_no_slide_crop(self):
        # presets/camera-vertical.json: 1080x1920, camera [1080, 1920, 0, 0], no screen
        self.assertEqual(media.shipped_source("camera-vertical", 720, 1280),
                         {"w": 720, "h": 1280, "camera_crop": [720, 1280, 0, 0], "slide_crop": None})

    def test_rounding_keeps_the_window_inside_and_in_place(self):
        # youtube-horizontal at 0.175: 336x189. Each edge rounds: x 1392 k = 243.6 -> 244, right 1872 k = 327.6 -> 328
        # (w 84); y 762 k = 133.35 -> 133, bottom 1032 k = 180.6 -> 181 (h 48). Truncating gives [84, 47, 243, 133],
        # rounding the size (270 k = 47.25) [84, 47, 244, 133].
        S = media.shipped_source("youtube-horizontal", 336, 189)
        self.assertEqual(S["camera_crop"], [84, 48, 244, 133])

    def test_apart_ends_the_screen_left_of_the_camera_window(self):
        # the window starts at x 1392/3 = 464; 464 = 29 x 16, so the 16:9 screen is 29 x (16, 9) = 464x261
        self.assertEqual(media.shipped_source("youtube-horizontal", 640, 360, apart=True),
                         {"w": 640, "h": 360, "camera_crop": [160, 90, 464, 254], "slide_crop": [464, 261, 0, 0]})
        with self.assertRaises(ValueError):  # tiktok-vertical's screen already leaves its camera window out
            media.shipped_source("tiktok-vertical", 2518, 1726, apart=True)

    def test_apart_needs_a_screen(self):
        with self.assertRaises(ValueError) as e:  # presets/camera-vertical.json records no screen
            media.shipped_source("camera-vertical", 720, 1280, apart=True)
        self.assertIn("no screen", str(e.exception))

    def test_another_shape_is_refused(self):
        with self.assertRaises(ValueError) as e:
            media.shipped_source("youtube-horizontal", 640, 480)
        self.assertIn("16:9", str(e.exception))


if __name__ == "__main__":
    unittest.main()
