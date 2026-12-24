"""render.py: frame grid, resume by hash (and that clip_hash sees every input clip_cmd draws), captions, crops, blur
and a real render (if ffmpeg is available).

    bin/test tests.test_render
"""
import array, ast, builtins, contextlib, functools, inspect, io, os, shutil, sys, tempfile, textwrap, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media
from media import dump
from vtk import ff, layout, preset, render, video

P = preset.load(os.path.join(ROOT, "presets/tiktok-vertical.json"))
def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def listed(out, name):
    """The clip files <out>/<name>.txt joins, in order."""
    return [os.path.join(out, line[len("file '"):-1]) for line in read(os.path.join(out, name + ".txt")).splitlines()]


SEG = {"s": 1.0, "e": 2.5, "ev": [[0.1, 1.2, "Oi, tudo bem?"]]}


class CheckPlan(unittest.TestCase):
    """The frame rule itself: tests/test_timeline.py. Here: render's own checks and its error message."""

    def test_end_before_start_is_a_clear_error(self):
        with self.assertRaises(render.RenderError) as e:
            render.check_plan([dict(SEG)] * 3 + [{"s": 2, "e": 2, "ev": []}], 30)
        self.assertEqual(str(e.exception), "render: piece 3 with end (2) <= start (2). Fix plan.json.")
        with self.assertRaises(render.RenderError):
            render.check_plan([{"s": 2, "e": 2.01, "ev": []}], 30)

    def test_plan_zoom_capped_and_blur_validated(self):
        with contextlib.redirect_stdout(io.StringIO()):
            tl, zooms = render.check_plan([dict(SEG), dict(SEG, z=1.5), dict(SEG, z=1.1)], 30)
        self.assertEqual((tl.frames, zooms), ((45, 45, 45), [1.0, 1.2, 1.1]))
        with self.assertRaises(render.RenderError):
            render.check_plan([dict(SEG, blur=[[0.5, 0.2, 0, 0, 10, 10]])], 30)
        with self.assertRaises(render.RenderError):
            render.check_plan([dict(SEG, blur=[[0, 1, 0, 0, 10]])], 30)
        with self.assertRaises(render.RenderError) as e:
            render.check_plan([dict(SEG, blur_rec=[[3.0, 2.0, 0, 0, 10, 10]])], 30)
        self.assertIn("blur_rec", str(e.exception))


class Crops(unittest.TestCase):
    S = {"w": 320, "h": 240, "camera_crop": [160, 120, 160, 0], "slide_crop": [160, 240, 0, 0]}

    def test_all_inside(self):
        self.assertEqual(render.check_source(self.S, (320, 240), [SEG]), [])

    def test_different_resolution(self):
        errs = render.check_source(self.S, (640, 480), [SEG])
        self.assertEqual(len(errs), 1)
        self.assertIn("640x480", errs[0])

    def test_old_preset_without_wh_only_checks_crops(self):
        S = {k: v for k, v in self.S.items() if k not in ("w", "h")}
        self.assertEqual(render.check_source(S, (640, 480), [SEG]), [])
        self.assertEqual(len(render.check_source(S, (300, 240), [SEG])), 1)  # camera goes out on the right

    def test_blur_box_outside(self):
        errs = render.check_source(self.S, (320, 240), [dict(SEG, blur=[[0, 1, 300, 10, 40, 10]])])
        self.assertEqual(len(errs), 1)
        self.assertIn("blur", errs[0])
        errs = render.check_source(self.S, (320, 240), [dict(SEG, blur_rec=[[0, 1, 300, 10, 40, 10]])])
        self.assertEqual(len(errs), 1)
        self.assertIn("blur_rec", errs[0])

    def test_camera_only_needs_no_slide_crop_but_the_boxs_shape(self):
        S, fill = {"w": 320, "h": 240, "camera_crop": [136, 240, 92, 0]}, {"shapes": [(180, 320)], "slide": False}
        self.assertEqual(render.check_source(S, (320, 240), [SEG], **fill), [])
        errs = render.check_source(dict(S, camera_crop=[320, 240, 0, 0]), (320, 240), [SEG], **fill)
        self.assertEqual(len(errs), 1)
        self.assertIn("stretch", errs[0]); self.assertIn("135x240", errs[0]); self.assertIn("layout.py", errs[0])
        errs = render.check_source(dict(S, camera_crop=[136, 240, 200, 0]), (320, 240), [SEG], **fill)
        self.assertEqual(len(errs), 1); self.assertIn("outside", errs[0])

    def test_a_picture_in_picture_needs_the_boxs_shape(self):
        # screen + camera with an explicit camera box (youtube-horizontal's PiP): the crop is scaled into the box too
        box = [(480, 270)]
        self.assertEqual(render.check_source(dict(self.S, camera_crop=[160, 90, 160, 0]), (320, 240), [SEG], box), [])
        errs = render.check_source(dict(self.S, camera_crop=[120, 120, 160, 0]), (320, 240), [SEG], box)
        self.assertEqual(len(errs), 1); self.assertIn("stretch", errs[0]); self.assertIn("213x120", errs[0])
        S = {"w": 320, "h": 240, "camera_crop": [160, 90, 160, 0]}
        errs = render.check_source(S, (320, 240), [SEG], box)
        self.assertEqual(len(errs), 1); self.assertIn("slide_crop", errs[0])  # the slide panel is still drawn
        # the pip box and the canvas of the "camera" view share a shape: one message, not two
        errs = render.check_source(dict(self.S, camera_crop=[120, 120, 160, 0]), (320, 240), [SEG], box + [(1920, 1080)])
        self.assertEqual(len(errs), 1)

    def test_which_camera_box_shape_is_checked(self):
        yt = preset.load(os.path.join(ROOT, "presets/youtube-horizontal.json"))
        cam = preset.load(os.path.join(ROOT, "presets/camera-vertical.json"))
        no_views = {k: v for k, v in yt.items() if k != "views"}
        self.assertEqual(render.camera_shape(no_views), {"shapes": [(480, 270)], "slide": True})  # declares w: a pip
        self.assertEqual(render.camera_shape(cam), {"shapes": [(1080, 1920)], "slide": False})  # camera only
        self.assertEqual(render.camera_shape(P), {"shapes": [], "slide": True})  # vertical: full width, unchecked
        # with views, per the views the clips show: the pip box, the canvas for "camera"; the screen when drawn
        self.assertEqual(render.camera_shape(yt, {"pip"}), {"shapes": [(480, 270)], "slide": True})
        self.assertEqual(render.camera_shape(yt, {"camera"}), {"shapes": [(1920, 1080)], "slide": False})
        self.assertEqual(render.camera_shape(yt, {"screen"}), {"shapes": [], "slide": True})
        self.assertEqual(render.camera_shape(yt, {"pip", "camera", "screen"}),
                         {"shapes": [(480, 270), (1920, 1080)], "slide": True})

    def test_a_slide_panel_without_slide_crop_is_a_problem(self):
        S = {k: v for k, v in self.S.items() if k != "slide_crop"}
        errs = render.check_source(S, (320, 240), [SEG])
        self.assertEqual(len(errs), 1); self.assertIn("slide_crop", errs[0])

    def test_base_preset_has_resolution(self):
        self.assertEqual((P["source"]["w"], P["source"]["h"]), (2518, 1726))
        self.assertEqual(render.check_source(P["source"], (2518, 1726), [SEG]), [])


class EvenBox(unittest.TestCase):
    def test_odd_box_grows_outwards_to_even_pixels(self):
        self.assertEqual(render.even_box(11, 21, 30, 30, 320, 240), (10, 20, 32, 32))
        self.assertEqual(render.even_box(20, 40, 120, 80, 320, 240), (20, 40, 120, 80))  # already even

    def test_clipped_to_the_frame(self):
        self.assertEqual(render.even_box(301, 0, 40, 9, 320, 240), (300, 0, 20, 10))


class Resume(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.video = os.path.join(self.d.name, "g.mov")
        dump("x", self.video)

    def tearDown(self):
        self.d.cleanup()

    def h(self, c=SEG, z=1.0, P=P, cam="", scale=1.0, crf="20"):
        return render.clip_hash(c, z, P, cam, scale, crf, self.video)

    def test_hash_changes_with_what_affects_the_clip(self):
        base = self.h()
        self.assertEqual(base, self.h())
        self.assertNotEqual(base, render.clip_hash(SEG, 1.0, P, "", 1.0, "20", self.video, (self.video, 2.0)))
        # #122's inputs: the captions shown are ev and wt, the caption style per view the subtitles block, and the
        # bare clip hashes as the clean one (test_clean_clip_hash_leaves_the_captions_out)
        changes = [self.h(c=dict(SEG, ev=[[0.1, 1.2, "other"]])), self.h(c=dict(SEG, wt=[[0.1, 0.5, 0.9]])), self.h(c=dict(SEG, e=2.6)), self.h(z=1.1),
                    self.h(c=dict(SEG, blur=[[0, 1, 0, 0, 10, 10]])), self.h(cam=",eq"), self.h(scale=0.5),
                    self.h(crf="30"), self.h(P=preset.merge(P, {"subtitles": {"size": 70}})),
                    self.h(P=preset.merge(P, {"source": {"camera_crop": [1, 2, 3, 4]}})),
                    self.h(c=dict(SEG, ss=3.0)), self.h(c=dict(SEG, ss=3.0, bs=[[0, 1, 0, 0, 10, 10]]))]
        self.assertEqual(len(set(changes + [base])), len(changes) + 1)
        # sound lives in sound.wav now: the fades don't touch the picture clips
        self.assertEqual(base, self.h(P=preset.merge(P, {"source": {"_note": "other"}, "audio": {"limiter": 0.5},
                                                         "cut": {"audio_fade_out_s": 0.05}})))
        os.utime(self.video, (1, 1))
        self.assertNotEqual(base, self.h())

    def test_clean_clip_hash_leaves_the_captions_out(self):
        h = lambda c=SEG, P=P, lang=None, z=1.0: render.clip_hash(c, z, P, "", 1.0, "20", self.video, lang=lang,
                                                                    captions=False)
        base = h()
        self.assertNotEqual(base, self.h())  # never the captioned clip's
        self.assertEqual({base}, {h(c=dict(SEG, ev=[[0.1, 1.2, "other"]], wt=[[0.1, 0.5, 0.9]])), h(lang="en"),
                                  h(P=preset.merge(P, {"subtitles": {"size": 70}}))})
        self.assertNotEqual(base, h(z=1.1))

    def test_cleans_leftovers_and_clips_left_out(self):
        d = os.path.join(self.d.name, "clips"); os.makedirs(d)
        a, b = "a" * 16, "b" * 16
        for f in [f"{a}.mov", f"{a}.json", f"{a}-cap-000.png", f"{a}-cap.txt", f"{a}-hook.png", f"{a}.mov.part",
                  f"{b}.mov", f"{b}.json", f"{b}-cap-empty.png", "stray.txt"]:
            open(os.path.join(d, f), "w").close()
        render.clean(d, {a})
        self.assertEqual(sorted(os.listdir(d)), [f"{a}-cap-000.png", f"{a}-cap.txt", f"{a}-hook.png", f"{a}.json",
                                                 f"{a}.mov"])

    def test_an_older_renders_positional_clips_move_under_their_hash(self):
        d = self.d.name; os.makedirs(os.path.join(d, "clips"))
        h, k = "c" * 64, "c" * 16
        for f in ["c00.mov", "c00-clean.mov", "c03.mov", "c00.mov.part", "c01.mp4", "c01.z", "c12.ass",
                  "c00-cap-000.png", "c00-cap.txt", "c00-hook.png", "final.mov", "list.txt", "chapter01.mov"]:
            open(os.path.join(d, f), "w").close()
        dump({"hash": h, "frames": 12, "z": 1.0}, os.path.join(d, "c00.json"))
        dump({"hash": "d" * 64}, os.path.join(d, "c00-clean.json"))
        dump({"hash": "e" * 64}, os.path.join(d, "c02.json"))  # its .mov is gone: not a clip
        render.adopt(d)
        self.assertEqual(sorted(os.listdir(d)), ["chapter01.mov", "clips", "final.mov", "g.mov", "list.txt"])
        self.assertEqual(sorted(os.listdir(os.path.join(d, "clips"))),
                         [f"{k}.json", f"{k}.mov", f"{'d' * 16}.json", f"{'d' * 16}.mov"])
        self.assertTrue(render.ready(os.path.join(d, "clips"), h))

    def test_ready_only_with_the_same_hash(self):
        d = self.d.name
        h = "f" * 64
        self.assertFalse(render.ready(d, h))
        open(os.path.join(d, "f" * 16 + ".mov"), "w").close()
        self.assertFalse(render.ready(d, h))  # no sidecar = not finished
        dump({"hash": h}, os.path.join(d, "f" * 16 + ".json"))
        self.assertTrue(render.ready(d, h))
        self.assertFalse(render.ready(d, "f" * 16 + "0" * 48))  # the same key, another hash

    def test_the_view_and_its_frame_change_the_clip(self):
        fr = {"border": 4, "radius": 16, "color": "#2C3757"}
        hs = {render.clip_hash(dict(SEG, **x), 1.0, P, "", 1.0, "20", self.video)
              for x in ({}, {"view": "pip", "frame": fr}, {"view": "pip", "frame": dict(fr, color="#FFFFFF")},
                        {"view": "camera"}, {"view": "screen"})}
        self.assertEqual(len(hs), 5)


# clip_cmd's parameters that clip_hash does not take by name, each with where the hash sees it instead. Parameters
# only: every segment key and preset block clip_cmd reads must be one clip_hash reads, with no exception.
NOT_HASHED = {
    "nq": "the clip's frames: (e - s) * canvas.fps, and e, s and canvas are hashed (clips() writes e = s + nq / fps)",
    "size": "the recording's frame size: hashed through the recording's path, size and mtime",
    "caption": "the caption PNGs: drawn from c's ev/wt, P's subtitles, scale and lang, hashed while captions is True",
    "out": "the file written: its name, never its pixels",
    "colors": "the recording's and the panel's colour tags: hashed through each file's path, size and mtime",
}
READERS = ("get", "setdefault", "pop")  # dict methods that read the one key they are given
PROJECT = tuple(os.path.join(ROOT, d) + os.sep for d in ("src", "tests"))  # code whose reads are followed


class Unreadable(AssertionError):
    """A read of a tracked dict the scanner cannot name a key for: the message names the function and the code."""


@functools.lru_cache(maxsize=None)
def syntax(fn):
    """fn's FunctionDef (or Lambda) node, parsed from its source."""
    try:
        tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    except SyntaxError:
        raise Unreadable(f"{fn.__qualname__}: its source does not parse on its own") from None
    nodes = [n for n in ast.walk(tree) if isinstance(n, ast.Lambda)] if fn.__name__ == "<lambda>" else tree.body[:1]
    if len(nodes) != 1: raise Unreadable(f"{fn.__qualname__}: not the only lambda on its line")
    return nodes[0]


def project(obj):
    """(plain function, how many leading parameters the call fills itself) if obj is project code (src/, tests/),
    else None: builtins, the standard library, classes. They can't know the preset's blocks or the segment's keys."""
    fn, skip = (obj.__func__, 1) if inspect.ismethod(obj) else (obj, 0)
    if not inspect.isfunction(fn): return None
    try: path = os.path.abspath(inspect.getsourcefile(fn) or "")
    except TypeError: return None
    return (fn, skip) if path.startswith(PROJECT) else None


def keys_read(fn, param):
    """The keys fn reads off its dict parameter `param`: name["k"] and name.get("k" (or setdefault, pop) on the
    parameter and on its plain aliases (Q = P; a, b = P, c), and, followed with the same rules, in every project
    function or local lambda/def that gets one of them as an argument (any position, or by keyword). Read on the
    syntax tree: comments, strings and spacing don't count. Raises Unreadable on a read it can't name: a key that is
    not a string literal (P[k]), the whole dict spread or walked (**P, P.items()), or a call it can't resolve to code."""
    return scan(syntax(fn), {param}, fn.__globals__, fn.__qualname__, set())


def scan(node, names, glb, where, seen):
    if (id(node), frozenset(names)) in seen: return set()
    seen.add((id(node), frozenset(names)))
    tracked, local = set(names), {}
    while True:  # aliases of aliases, to a fixpoint
        size = len(tracked)
        for n in ast.walk(node):
            if isinstance(n, ast.Assign):
                for target in n.targets:
                    pairs = (zip(target.elts, n.value.elts) if isinstance(target, (ast.Tuple, ast.List))
                             and isinstance(n.value, (ast.Tuple, ast.List)) else [(target, n.value)])
                    for t, v in pairs:
                        if isinstance(t, ast.Name) and isinstance(v, ast.Name) and v.id in tracked: tracked.add(t.id)
                        if isinstance(t, ast.Name) and isinstance(v, ast.Lambda): local[t.id] = v
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n is not node:
                local[n.name] = n
        if len(tracked) == size: break
    is_tracked = lambda x: isinstance(x, ast.Name) and x.id in tracked
    code = lambda n: f"{where}: `{ast.unparse(n)}`"

    def literal(key, n):
        if isinstance(key, ast.Constant) and isinstance(key.value, str): return key.value
        raise Unreadable(f"{code(n)} reads a key the test can't name: use a string literal")

    keys = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Subscript) and is_tracked(n.value):
            keys.add(literal(n.slice, n))
        elif isinstance(n, ast.Attribute) and is_tracked(n.value) and n.attr not in READERS:
            raise Unreadable(f"{code(n)} reads the dict another way than a key at a time: read each key by name")
        elif isinstance(n, ast.Call):
            if isinstance(n.func, ast.Attribute) and is_tracked(n.func.value) and n.func.attr in READERS:
                keys.add(literal(n.args[0] if n.args else None, n))
            handed = [(i, a.id) for i, a in enumerate(n.args) if is_tracked(a)]
            handed += [(k.arg, k.value.id) for k in n.keywords if is_tracked(k.value)]
            if any(arg is None for arg, _ in handed): raise Unreadable(f"{code(n)} spreads the dict: read each key by name")
            if handed: keys |= scan_call(n, handed, local, glb, where, seen)
    return keys


def scan_call(call, handed, local, glb, where, seen):
    """The keys read by the function `call` calls, off the tracked dicts it hands it ([(position or keyword, name)])."""
    f, unresolved = call.func, Unreadable(f"{where}: `{ast.unparse(call)}` hands the dict to code the test can't find")
    if isinstance(f, ast.Name) and f.id in local:
        node, callee_glb, name, skip = local[f.id], glb, f"{where}.{f.id}", 0
    else:
        chain = []
        while isinstance(f, ast.Attribute): chain.insert(0, f.attr); f = f.value
        if isinstance(f, ast.Constant): return set()  # a method of a literal: ", ".join(P)
        if not isinstance(f, ast.Name): raise unresolved
        obj = glb[f.id] if f.id in glb else getattr(builtins, f.id) if hasattr(builtins, f.id) else None
        if obj is None: raise unresolved  # a local variable holding a callable
        for attr in chain:
            if not hasattr(obj, attr): raise unresolved
            obj = getattr(obj, attr)
        found = project(obj)
        if found is None: return set()
        fn, skip = found
        node, callee_glb, name = syntax(fn), fn.__globals__, fn.__qualname__
    a = node.args
    positional, named = [p.arg for p in a.posonlyargs + a.args][skip:], {p.arg for p in a.args + a.kwonlyargs}
    params = set()
    for arg, _ in handed:
        if isinstance(arg, int) and arg < len(positional): params.add(positional[arg])
        elif isinstance(arg, str) and arg in named: params.add(arg)
        else: raise Unreadable(f"{where}: `{ast.unparse(call)}` hands the dict to *args or **kwargs")
    return scan(node, params, callee_glb, name, seen)


def _grade(P): return P["grade"]
def _via(x, preset_): return _grade(preset_)  # a helper calling a helper, handed the preset second
def _tilt(seg): return seg.get( "tilt")  # noqa: E201 (the spacing is the test)


def _draws(c, P):
    # P["comment"] and c["comment"] are no reads
    Q, seg = P, c
    pick = lambda d: d["pick"]
    P = dict(P, extra=1)
    return (Q["alias"], seg["seg_alias"], _via(1, preset_=P), _tilt(c), pick(P), len(P), preset.camera_box(P),
            c.get("pan", 0), ", ".join(P))


class HashCoverage(unittest.TestCase):
    """clip_hash must see every input clip_cmd draws: one it misses reuses a stale clip without a word (#132). Each
    check fails naming the input; add it to clip_hash (or, a parameter only, to NOT_HASHED with where the hash sees
    it). keys_read reads the code, so the comparison has limits:
    - it fails, rather than guesses, on a read it can't name a key for (P[k], **P, P.items(), a call it can't find);
    - what escapes it: a dict that flows through a container or an expression (f([P]), d = {"p": P}, P if x else Q),
      an alias other than a plain assignment, a dict method handed on uncalled (map(c.get, keys)), and code
      outside src/ and tests/ (json.dumps(P) is not followed). An input clip_cmd reads that way must be added to
      clip_hash by hand, like a key that escapes tests/test_edit_keys.py (CODING_STANDARDS rule 3);
    - it compares what clip_hash reads, not what it hashes or when: a key read only under a condition (c's view and
      frame only when there is a view, P's hook only with a hook and captions) passes whatever condition clip_cmd
      reads it under. The behaviour tests in Resume cover those conditions."""
    def test_every_parameter_is_hashed(self):
        cmd, hashed = (set(inspect.signature(f).parameters) for f in (render.clip_cmd, render.clip_hash))
        self.assertEqual(sorted(cmd - hashed - set(NOT_HASHED)), [], "clip_cmd parameter clip_hash does not take")
        self.assertEqual(sorted(set(NOT_HASHED) - cmd), [], "NOT_HASHED names no clip_cmd parameter: drop it")

    def test_every_segment_key_is_hashed(self):
        cmd, hashed = (keys_read(f, "c") for f in (render.clip_cmd, render.clip_hash))
        self.assertLessEqual({"s", "ss", "blur", "view"}, cmd)  # the scanner still finds clip_cmd's reads
        self.assertEqual(sorted(cmd - hashed), [], "segment key clip_cmd reads, clip_hash does not")

    def test_every_preset_block_is_hashed(self):
        cmd, hashed = (keys_read(f, "P") for f in (render.clip_cmd, render.clip_hash))
        self.assertLessEqual({"canvas", "layout", "source"}, cmd)  # the scanner still finds clip_cmd's reads
        self.assertEqual(sorted(cmd - hashed), [], "preset block clip_cmd reads, clip_hash does not")

    def test_the_scanner_catches_a_new_read(self):
        self.assertEqual(keys_read(_draws, "P"), {"alias", "grade", "pick", "layout", "canvas"})
        self.assertEqual(keys_read(_draws, "c"), {"seg_alias", "tilt", "pan"})
        def var(P, k): return P[k]
        def walk(P): return P.items()
        def spread(P): return dict(**P)
        def handed(P, f): return f(P)
        for fn, code in ((var, r"P\[k\]"), (walk, r"P\.items"), (spread, r"dict\(\*\*P\)"), (handed, r"f\(P\)")):
            with self.subTest(fn.__name__), self.assertRaisesRegex(Unreadable, rf"{fn.__name__}: `{code}"):
                keys_read(fn, "P")


class CaptionLang(unittest.TestCase):
    """The caption line breaks follow the spoken language, resolved as cuts.py does (#59)."""
    def test_from_the_folder_else_none(self):
        self.assertIsNone(render.caption_lang(None))
        with tempfile.TemporaryDirectory() as d:
            v = video.Video(d)
            self.assertIsNone(render.caption_lang(v))  # no transcript, no "lang": punctuation and balance only
            with open(v.path("edit.json"), "w", encoding="utf-8") as f: f.write('{"lang": "en"}')
            self.assertEqual(render.caption_lang(video.Video(d)), "en")  # Video caches edit.json: a fresh one


class Font(unittest.TestCase):
    def test_repository_font(self):
        render.captions.check_font(P["subtitles"])
        self.assertTrue(os.path.exists(render.captions.font_path(P["subtitles"])))

    def test_missing_font_aborts(self):
        with self.assertRaises(SystemExit) as e:
            render.captions.check_font(dict(P["subtitles"], font_file="assets/fonts/does-not-exist.ttf"))
        self.assertIn("font_file", str(e.exception))




def detail(path, t, box):
    """Mean gray difference between horizontal neighbours inside box = (x, y, w, h) of the frame at t: a blurred
    area is under 1, testsrc2's sharp picture over 2 (measured at 320x240 scaled into the tiny preset)."""
    x, y, w, h = box
    px = ff.grab(path, t, f"crop={w}:{h}:{x}:{y},format=gray", (w, h))[::3]
    return sum(abs(px[i] - px[i + 1]) for i in range(len(px) - 1) if (i + 1) % w) / len(px)


BLURRED, SHARP = 1.2, 1.8
CAMERA, SLIDE = (10, 15, 160, 80), (20, 115, 140, 100)  # inside the tiny preset's camera and slide areas
FADE = 0.03  # the base preset's audio_fade_in_s / audio_fade_out_s


REC = {}  # the module's one recording and preset: setUpModule
SEEDS = {}  # Rendered.SEED -> the out folder of that render, made once: Rendered.setUpClass


def setUpModule():
    if shutil.which("ffmpeg") is None: return
    REC["d"] = d = tempfile.mkdtemp()
    REC["video"] = media.recording(os.path.join(d, "g.mov"))
    REC["preset"] = media.tiny_preset(os.path.join(d, "preset.json"))


def tearDownModule():
    if REC: shutil.rmtree(REC["d"])


class Rendered(unittest.TestCase):
    """One render_plan of PLAN (of the module's recording) into a temp dir, shared by the class. Classes with the
    same SEED render the same PLAN and OPTS: each starts from a copy of one render's clips, so its own is a resume."""
    PLAN = None
    OPTS = {}
    SEED = None

    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        cls.video, cls.preset = REC["video"], REC["preset"]
        cls.out = os.path.join(cls.d, "out")
        if cls.SEED:
            if cls.SEED not in SEEDS:
                SEEDS[cls.SEED] = cls.render(cls.PLAN, out=os.path.join(REC["d"], cls.SEED, "out"), **cls.OPTS).out
            shutil.copytree(os.path.join(SEEDS[cls.SEED], render.CLIPS), os.path.join(cls.out, render.CLIPS))
        cls.result = cls.render(cls.PLAN, **cls.OPTS)
        if cls.SEED and cls.result.rendered:  # PLAN or OPTS drifted from the seed's: every clip re-encoded
            raise AssertionError(f"{cls.__name__} re-encoded {cls.result.rendered} from seed {cls.SEED!r}")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d)

    @classmethod
    def render(cls, plan, out=None, **opts):
        with contextlib.redirect_stdout(io.StringIO()):
            return render.render_plan(plan, preset.load(cls.preset), cls.video, out or cls.out, **opts)

    def path(self, f):
        return os.path.join(self.out, f)


@media.skip_without_ffmpeg
class RealRender(Rendered):
    # piece 1 blurs the camera between 0.1 and 0.3 s of its own time: 0.5-0.7 s of the final video
    PLAN = [{"s": 0.5, "e": 0.913, "ev": [[0, 0.4, "Um {dois}"]]},
            {"s": 1.2, "e": 1.61, "ev": [[0, 0.4, "três"]], "blur": [[0.1, 0.3, 160, 0, 160, 120]]},
            {"s": 2.05, "e": 2.62, "z": 1.1, "ev": [[0, 0.5, "quatro"]]}]
    N = [12, 12, 17]
    SEED = "plain"

    def test_frames_on_the_grid(self):
        self.assertEqual(list(render.check_plan(self.PLAN, 30)[0].frames), self.N)
        self.assertEqual((self.result.clips, self.result.ready, self.result.final), (3, 3, self.path("final.mov")))
        fr = ff.frames(self.path("final.mov"))
        self.assertEqual(len(fr), sum(self.N))
        self.assertEqual(len({b.pts - a.pts for a, b in zip(fr, fr[1:])}), 1)  # constant frame rate
        self.assertEqual(ff.measure(self.path("final.mov")), (41, 41 * 1600))  # audio = video, nothing at the joins
        self.assertEqual(listed(self.out, "list"), self.result.files)
        self.assertTrue(all(os.path.dirname(f) == self.path("clips") for f in self.result.files))
        self.assertFalse(os.path.exists(self.path("views.json")))  # a preset without views: no view timeline

    def test_clips_are_picture_only_with_exact_frames(self):
        self.assertEqual([len(ff.frames(f)) for f in self.result.files], self.N)
        with self.assertRaises(ff.FFmpegError):  # no audio stream: the sound is sound.wav
            ff.pcm(self.result.files[0], 8000)

    def test_sound_track_pieces_fade_at_their_edges(self):
        x = array.array("h", ff.pcm(self.path("sound.wav"), render.AR))
        self.assertEqual(len(x), sum(self.N) * 1600)
        edge = round(FADE * render.AR) // 6  # the first/last sixth of a fade
        start = 0
        for q in self.N:
            end = start + q * 1600
            self.assertLess(max(map(abs, x[start:start + edge])), 1500)
            self.assertLess(max(map(abs, x[end - edge:end])), 1500)
            self.assertGreater(max(map(abs, x[(start + end) // 2:(start + end) // 2 + 480])), 3000)
            start = end

    def test_blur_only_inside_its_time(self):
        final = self.path("final.mov")
        self.assertLess(detail(final, 0.6, CAMERA), BLURRED)
        self.assertGreater(detail(final, 0.45, CAMERA), SHARP)
        self.assertGreater(detail(final, 0.75, CAMERA), SHARP)

    def test_caption_drawn_in_the_frame(self):
        key = os.path.basename(self.result.files[0])[:-4]
        self.assertTrue(any(f.startswith(key + "-cap-") and f.endswith(".png") for f in os.listdir(self.path("clips"))))


@media.skip_without_ffmpeg
class SlideFromAnotherMoment(Rendered):
    # slide-only J-cut: from 0.7 to 1.1 s of the final video the camera is B, the slide still A's footage of
    # 1.0-1.4 s, which A's blur covers (its box is the slide crop): blurred slide, sharp camera
    PLAN = [{"s": 0.3, "e": 1.0, "ev": [], "blur": [[0, 1.5, 0, 0, 160, 240]]},
            {"s": 2.0, "e": 2.7, "ev": [], "j": [0.4, "slide"]}]

    def test_borrowed_slide_keeps_its_own_blur(self):
        self.assertEqual((self.result.clips, self.result.jcuts), (3, 1))
        final = self.path("final.mov")
        self.assertLess(detail(final, 0.9, SLIDE), BLURRED)
        self.assertGreater(detail(final, 0.9, CAMERA), SHARP)
        self.assertGreater(detail(final, 1.2, SLIDE), SHARP)  # B's own slide, no blur


@media.skip_without_ffmpeg
class RecordingTimeBlur(SlideFromAnotherMoment):
    # the same render with the box in recording time ("blur_rec", issue #32), carried by B: 0.3-1.5 s of the
    # recording, A's own footage and the 1.0-1.4 s the slide-only J-cut borrows
    PLAN = [{"s": 0.3, "e": 1.0, "ev": []},
            {"s": 2.0, "e": 2.7, "ev": [], "j": [0.4, "slide"], "blur_rec": [[0.3, 1.5, 0, 0, 160, 240]]}]


@media.skip_without_ffmpeg
class ResumeAndPreview(Rendered):
    PLAN, SEED = RealRender.PLAN, RealRender.SEED

    def test_only_what_changed_is_redone(self):
        self.assertEqual(self.render(self.PLAN).rendered, [])
        r = self.render([self.PLAN[0], dict(self.PLAN[1], ev=[[0, 0.4, "other"]])])
        self.assertEqual((r.clips, r.rendered), (2, [1]))
        self.assertFalse(any(os.path.exists(f) for f in self.result.files[1:]))  # clips that left are deleted
        self.assertEqual(ff.measure(r.final), (24, 24 * 1600))
        # a preview (scale 0.5) redoes every clip, at half the size
        r = self.render(self.PLAN[:2], scale=0.5, crf="30")
        self.assertEqual(r.rendered, [0, 1])
        p = ff.probe(r.final)
        self.assertEqual((p.w, p.h), (90, 160))


@media.skip_without_ffmpeg
class Panel(Rendered):
    PLAN = RealRender.PLAN[:1]

    @classmethod
    def setUpClass(cls):
        cls.panel = os.path.join(tempfile.mkdtemp(), "panel.mp4")
        ff.run(["-y", "-f", "lavfi", "-i", "color=c=red:s=160x150:r=30:d=2", "-pix_fmt", "yuv420p", cls.panel])
        cls.OPTS = {"panel": cls.panel}
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass(); shutil.rmtree(os.path.dirname(cls.panel))

    def test_panel_in_place_of_the_slide(self):
        px = ff.grab(self.path("final.mov"), 0.2, "crop=4:4:88:183", (4, 4))
        self.assertGreater(px[0], 200); self.assertLess(px[1], 60)  # panel red in the middle of the slide area


CYAN = lambda px: px[0] < 60 and px[1] > 190 and px[2] > 190  # the red recording through camera_filter "negate"


@media.skip_without_ffmpeg
class CameraOnly(Rendered):
    """A camera-only preset (layout.slide null): the full-height 9:16 crop of the recording's middle fills the
    180x320 canvas, through the camera filter, with the captions on it. The recording is red in that middle, green
    and blue at the sides: a whole-frame scale would show them, a slide panel or a border would show canvas.bg."""
    PLAN = [{"s": 0.2, "e": 0.8, "ev": [[0, 0.5, "Um dois"]]}, {"s": 1.0, "e": 1.6, "z": 1.1, "ev": [[0, 0.5, "três"]]}]
    N = [18, 18]

    @classmethod
    def setUpClass(cls):
        cls.d0 = tempfile.mkdtemp()
        cls.rec = media.recording(os.path.join(cls.d0, "rgb.mov"), d=2,
                                  video=f"color=c=red:s={media.W}x{media.H}:r={media.FPS}:d=2,"
                                        "drawbox=x=0:y=0:w=60:h=240:color=green:t=fill,"
                                        "drawbox=x=260:y=0:w=60:h=240:color=blue:t=fill")
        cls.cam_preset = media.tiny_camera_preset(os.path.join(cls.d0, "camera.json"),
                                                  camera_filter={"mode": "negate", "negate": "negate"})
        super().setUpClass()

    @classmethod
    def render(cls, plan, **opts):
        with contextlib.redirect_stdout(io.StringIO()):
            return render.render_plan(plan, preset.load(cls.cam_preset), cls.rec, cls.out, **opts)

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass(); shutil.rmtree(cls.d0)

    def frame(self, t):
        b = ff.grab(self.path("final.mov"), t, None, (180, 320))
        return [b[i:i + 3] for i in range(0, len(b), 3)]

    def test_frames_and_size(self):
        self.assertEqual((self.result.clips, self.result.camera_filter), (2, "negate"))
        p = ff.probe(self.path("final.mov"))
        self.assertEqual((p.w, p.h), (180, 320))
        self.assertEqual(len(ff.frames(self.path("final.mov"))), sum(self.N))

    def test_camera_fills_the_canvas_through_its_filter(self):
        for t in (0.2, 0.9):  # plain and zoomed piece
            px = self.frame(t)
            top = px[:180 * 200]  # above the captions: every pixel is the filtered camera, edge to edge
            self.assertTrue(all(CYAN(p) for p in top), (t, [tuple(p) for p in top if not CYAN(p)][:3]))

    def test_captions_drawn_inside_the_frame(self):
        px = self.frame(0.2)
        white = [i // 180 for i, p in enumerate(px) if p[0] > 200]  # caption text (the camera is cyan: no red)
        self.assertGreater(len(white), 20)
        self.assertTrue(200 <= min(white) and max(white) < 320 - 10, (min(white), max(white)))


class CleanRendered(Rendered):
    """render_plan with clean_video: the same picture without the captions, joined into its own file (picture only)."""
    PLAN = RealRender.PLAN

    SMALL = {"size": 18, "outline": 2, "margin_v": 30, "max_chars_per_line": 14}  # captions low on the slide

    SEED = "clean"

    @classmethod
    def render(cls, plan, out=None, **opts):
        P = preset.merge(preset.load(cls.preset), {"subtitles": cls.SMALL})
        out = out or cls.out
        with contextlib.redirect_stdout(io.StringIO()):
            return render.render_plan(plan, P, cls.video, out, clean_video=os.path.join(os.path.dirname(out), "clean.mp4"),
                                      **opts)


@media.skip_without_ffmpeg
class Clean(CleanRendered):


    def test_same_frames_as_the_final_video(self):
        clean = os.path.join(self.d, "clean.mp4")
        self.assertEqual(self.result.clean, clean)
        self.assertEqual([f.pts for f in ff.frames(clean)], [f.pts for f in ff.frames(self.path("final.mov"))])
        clean_clips = listed(self.out, "list-clean")
        self.assertEqual(len(clean_clips), 3)
        self.assertFalse(set(clean_clips) & set(self.result.files))  # their own files
        with self.assertRaises(ff.FFmpegError):  # picture only
            ff.pcm(clean, 8000)

    def test_the_picture_without_the_captions(self):
        for t in (0.2, 0.6, 1.0):
            a, b = (ff.grab(p, t, None, (180, 320)) for p in (self.path("final.mov"), self.result.clean))
            diff = [sum(abs(a[i] - b[i]) for i in range(y * 540, (y + 1) * 540)) / 540 for y in range(320)]  # per row
            self.assertLess(max(diff[:200]), 2, t)  # camera and slide above the captions: the same picture
            self.assertGreater(max(diff[200:]), 20, t)  # the captions are only on the final video


@media.skip_without_ffmpeg
class CleanResume(CleanRendered):
    def test_a_caption_change_leaves_the_clean_clips_alone(self):
        clip = listed(self.out, "list-clean")[1]; before = os.stat(clip).st_mtime_ns
        r = self.render([self.PLAN[0], dict(self.PLAN[1], ev=[[0, 0.4, "other"]]), self.PLAN[2]])
        self.assertEqual((r.rendered, os.stat(clip).st_mtime_ns), ([1], before))
        self.assertTrue(os.path.exists(r.clean))

    def test_an_unfinished_run_leaves_no_stale_clean_video(self):
        d = os.path.join(self.d, "unfinished")  # its own copy: piece 1 at z=1.1 deletes the clean clip the other test reads
        shutil.copytree(self.out, os.path.join(d, "out")); shutil.copy(self.result.clean, d)
        self.assertTrue(os.path.exists(os.path.join(d, "clean.mp4")))
        r = self.render(self.PLAN[:1] + [dict(self.PLAN[1], z=1.1)], out=os.path.join(d, "out"), budget=0)
        self.assertEqual((r.final, r.clean), (None, None))
        self.assertFalse(os.path.exists(os.path.join(d, "clean.mp4")))


HOOK = {"text": "Hook", "style": "boxed", "until": 0.6}
SMALL_HOOK = {"top": 120, "margin_x": 10, "size": 16, "size_min": 10, "pad_x": 4, "pad_y": 2, "gap": 2, "rule": 1}
JPLAN = [{"s": 0.3, "e": 1.0, "ev": [[0, 0.6, "Um dois"]]},  # a J-cut on the first join: the voice of piece 1
         {"s": 2.0, "e": 2.7, "ev": [[0, 0.6, "três"]], "j": [0.4, "both"]}]  # starts 0.4 s before its picture


class HookTiming(unittest.TestCase):
    """The hook ends at "until" in final time, whatever the clips: per clip, the time it ends at (clip time)."""

    def ends(self, plan, until):
        return render.hook_ends(render.clips(*render.check_plan(plan, 30)), until)

    def test_a_j_cut_on_the_first_join_does_not_stretch_it(self):
        self.assertEqual(self.ends(JPLAN, 0.6), [0.6, None])  # clip 0 runs to 1.1 s: the hook still ends at 0.6

    def test_an_l_cut_carries_it_into_the_next_clip(self):
        plan = [JPLAN[0], dict(JPLAN[1], j=[-0.4, "both"])]  # the picture switches at 0.3 s
        ends = self.ends(plan, 0.6)
        self.assertEqual(ends[0], 0.6); self.assertAlmostEqual(ends[1], 0.3); self.assertEqual(len(ends), 2)

    def test_no_hook_no_ends(self):
        self.assertEqual(self.ends(JPLAN, None), [None, None])


class HookHash(unittest.TestCase):
    setUp, tearDown, h = Resume.setUp, Resume.tearDown, Resume.h  # Resume's fixture, not its tests

    def test_the_hook_changes_only_the_captioned_clip(self):
        hk = lambda **kw: dict({"spec": HOOK, "end": 0.6}, **kw)
        base = self.h()
        self.assertEqual(base, render.clip_hash(SEG, 1.0, P, "", 1.0, "20", self.video, hook=None))
        with_hook = {render.clip_hash(SEG, 1.0, P, "", 1.0, "20", self.video, hook=x)
                     for x in (hk(), hk(spec=dict(HOOK, text="Other")), hk(end=0.3))}
        self.assertEqual(len(with_hook), 3); self.assertNotIn(base, with_hook)
        clean = lambda x: render.clip_hash(SEG, 1.0, P, "", 1.0, "20", self.video, hook=x, captions=False)
        self.assertEqual(clean(hk()), clean(None))  # clean.mp4 has no hook


class HookRendered(CleanRendered):
    PLAN, SEED = JPLAN, "hook"

    @classmethod
    def render(cls, plan, out=None, **opts):
        P = preset.merge(preset.load(cls.preset), {"subtitles": cls.SMALL, "hook": SMALL_HOOK})
        out = out or cls.out
        with contextlib.redirect_stdout(io.StringIO()):
            return render.render_plan(plan, P, cls.video, out, clean_video=os.path.join(os.path.dirname(out), "clean.mp4"),
                                      **dict({"hook": HOOK}, **opts))

    def white(self, path, t, k=1):
        """Share of white pixels where the boxed hook sits (x 66-114, y 122-140 at k = 1; over the slide, which has
        no white there): over half with the hook, none without."""
        w, h = int(180 * k), int(320 * k)
        px = ff.grab(path, t, None, (w, h))
        box = [(x, y) for y in range(int(122 * k), int(140 * k)) for x in range(int(66 * k), int(114 * k))]
        return sum(all(c > 200 for c in px[(y * w + x) * 3:(y * w + x) * 3 + 3]) for x, y in box) / len(box)


@media.skip_without_ffmpeg
class Hook(HookRendered):
    def test_drawn_only_until_its_end_in_final_time(self):
        final = self.path("final.mov")
        for t in (0.1, 0.5):
            self.assertGreater(self.white(final, t), 0.5, t)
        for t in (0.7, 1.0, 1.3):  # 0.7-1.1 s is still clip 0 (the J-cut): the hook is gone all the same
            self.assertLess(self.white(final, t), 0.05, t)

    def test_clean_mp4_has_no_hook(self):
        for t in (0.1, 0.5):
            self.assertLess(self.white(self.result.clean, t), 0.05, t)

    def test_the_preview_shows_it(self):
        P = preset.merge(preset.load(self.preset), {"subtitles": self.SMALL, "hook": SMALL_HOOK})
        with contextlib.redirect_stdout(io.StringIO()):
            r = render.render_plan(self.PLAN, P, self.video, os.path.join(self.d, "prev"), scale=0.5, crf="30",
                                   hook=HOOK)
        self.assertGreater(self.white(r.final, 0.3, 0.5), 0.5)
        self.assertLess(self.white(r.final, 0.9, 0.5), 0.05)

    def test_until_past_the_first_piece_is_a_render_error(self):
        with self.assertRaises(render.RenderError) as e:
            self.render(self.PLAN, hook=dict(HOOK, until=0.9))
        self.assertIn("first piece", str(e.exception))


@media.skip_without_ffmpeg
class HookResume(HookRendered):
    def test_a_hook_change_redoes_only_the_clip_it_is_on(self):
        clean = listed(self.out, "list-clean")[0]; before = os.stat(clean).st_mtime_ns
        r = self.render(self.PLAN, hook=dict(HOOK, text="Other"))
        self.assertEqual((r.rendered, os.stat(clean).st_mtime_ns), ([0], before))  # never the clean clips
        self.assertGreater(self.white(r.final, 0.3), 0.5)
        r = self.render(self.PLAN, hook=None)  # the key removed: no overlay
        self.assertEqual(r.rendered, [0])
        self.assertLess(self.white(r.final, 0.3), 0.05)


@media.skip_without_ffmpeg
class Budget(Rendered):
    PLAN = RealRender.PLAN
    OPTS = {"budget": 0}

    def test_out_of_time_has_no_final(self):
        # no time left: the clips wait for the next run, and there is no final.mov yet
        self.assertEqual((self.result.final, self.result.ready), (None, len(self.result.rendered)))
        self.assertLess(self.result.ready, 3)
        self.assertFalse(os.path.exists(self.path("final.mov")))


class Errors(unittest.TestCase):
    def test_a_missing_panel_is_a_render_error(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(render.RenderError) as e:
                render.render_plan([SEG], P, os.path.join(d, "v.mov"), d, panel=os.path.join(d, "none.mp4"))
        self.assertIn("none.mp4", str(e.exception))

    def test_camera_only_refuses_a_panel_and_a_slide_only_split_edit(self):
        C = preset.load(os.path.join(ROOT, "presets/camera-vertical.json"))
        with tempfile.TemporaryDirectory() as d:
            panel = os.path.join(d, "panel.mp4"); open(panel, "w").close()
            with self.assertRaises(render.RenderError) as e:
                render.render_plan([SEG], C, os.path.join(d, "v.mov"), d, panel=panel)
            self.assertIn("slide panel", str(e.exception)); self.assertIn("camera only", str(e.exception))
            with self.assertRaises(render.RenderError) as e:
                render.render_plan([SEG, dict(SEG, s=3.0, e=4.5, j=[0.3, "slide"])], C, os.path.join(d, "v.mov"), d)
            self.assertIn("piece 1", str(e.exception)); self.assertIn("\"slide\"", str(e.exception))

    @media.skip_without_ffmpeg
    def test_a_missing_font_is_a_render_error(self):
        Q = preset.load(REC["preset"])
        Q["subtitles"] = dict(Q["subtitles"], font_file="assets/fonts/does-not-exist.ttf")
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(render.RenderError) as e:
                render.render_plan(RealRender.PLAN[:1], Q, REC["video"], d)
        self.assertIn("font_file", str(e.exception))

    def test_main_turns_a_render_error_into_an_exit(self):
        with tempfile.TemporaryDirectory() as d:
            plan = os.path.join(d, "plan.json"); dump([{"s": 2, "e": 2}], plan)
            with self.assertRaises(SystemExit) as e:
                render.main(["--preset", os.path.join(ROOT, "presets/tiktok-vertical.json"), "--video", plan,
                             "--plan", plan, "--out", d])
        self.assertIn("piece 0", str(e.exception.code))


@media.skip_without_ffmpeg
class Cli(unittest.TestCase):
    """The agent's interface: the same flags and summary lines as before render_plan."""

    def test_smoke(self):
        with tempfile.TemporaryDirectory() as d:
            plan = os.path.join(d, "plan.json"); dump(RealRender.PLAN[:1], plan)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                render.main(["--preset", REC["preset"], "--video", REC["video"], "--plan", plan,
                             "--out", os.path.join(d, "out"), "--scale", "0.5"])
        log = buf.getvalue()
        self.assertIn("ok 0", log)
        self.assertIn("1 / 1 clips ready; camera_filter=", log)
        self.assertIn("final: " + os.path.join(d, "out", "final.mov"), log)


class Name(unittest.TestCase):
    """--name fills --preset (cuts' fallback), --plan and --out from videos/<name>/; explicit flags win."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.dir = os.path.join(self.tmp.name, "clip"); os.mkdir(self.dir)
        dump([{"s": 0, "e": 1}], os.path.join(self.dir, "plan.json"))
        p = mock.patch.object(video, "VIDEOS", self.tmp.name); p.start(); self.addCleanup(p.stop)

    def main(self, argv, final=None):
        calls = []
        def fake(plan, P, vid, out, **kw):
            calls.append(dict(plan=plan, P=P, video=vid, out=out, **kw))
            return render.RenderResult(out=out, final=final, clips=1)
        with mock.patch.object(render, "render_plan", fake), contextlib.redirect_stdout(io.StringIO()) as log:
            render.main(argv)
        self.log = log.getvalue()
        return calls[0]

    def test_a_finished_preview_says_final_not_run_again(self):
        self.main(["--name", "clip", "--video", "rec.mov", "--preview"], final="f.mov")
        self.assertIn("final: f.mov", self.log); self.assertNotIn("run again", self.log)
        self.main(["--name", "clip", "--video", "rec.mov"])
        self.assertIn("run again", self.log)

    def test_a_render_that_does_not_write_clean_mp4_deletes_the_old_one(self):
        clean = os.path.join(self.dir, "clean.mp4")
        for argv in (["--preview"], ["--out", "o"]):
            open(clean, "w").close()
            self.assertIsNone(self.main(["--name", "clip", "--video", "rec.mov", *argv])["clean_video"])
            self.assertFalse(os.path.exists(clean), argv)  # it would no longer match the plan

    def test_the_hook_comes_from_edit_json_with_the_brand(self):
        c = self.main(["--name", "clip", "--video", "rec.mov", "--preview"])
        self.assertIsNone(c["hook"])  # no key: no overlay
        dump({"hook": HOOK}, os.path.join(self.dir, "edit.json"))
        c = self.main(["--name", "clip", "--video", "rec.mov", "--preview"])
        self.assertEqual(c["hook"], HOOK)
        self.assertLessEqual({"ink", "surface", "accent"}, set(c["brand"]["colors"]))

    def test_out_equal_to_the_render_folder_is_the_final_render(self):
        c = self.main(["--name", "clip", "--video", "rec.mov", "--out", os.path.join(self.dir, "render")])
        self.assertEqual(c["clean_video"], os.path.join(self.dir, "clean.mp4"))

    def test_name_fills_plan_out_and_the_base_preset_when_the_folder_has_none(self):
        c = self.main(["--name", "clip", "--video", "rec.mov"])
        self.assertEqual(c["plan"], [{"s": 0, "e": 1}])
        self.assertEqual(c["out"], os.path.join(self.dir, "render"))
        self.assertEqual((c["scale"], c["crf"]), (1.0, "20"))
        self.assertEqual(c["P"], P)
        self.assertEqual(c["clean_video"], os.path.join(self.dir, "clean.mp4"))  # the final render also writes clean.mp4

    def test_name_uses_the_folders_preset_when_it_exists(self):
        dump({"base": "presets/tiktok-vertical.json", "canvas": {"fps": 25}}, os.path.join(self.dir, "preset.json"))
        self.assertEqual(self.main(["--name", "clip", "--video", "rec.mov"])["P"]["canvas"]["fps"], 25)

    def test_preview_is_render_prev_at_half_scale_and_crf_30(self):
        c = self.main(["--name", "clip", "--video", "rec.mov", "--preview"])
        self.assertEqual((c["out"], c["scale"], c["crf"]), (os.path.join(self.dir, "render_prev"), 0.5, "30"))
        self.assertIsNone(c["clean_video"])  # the covers read the final render only

    def test_explicit_flags_win(self):
        other = os.path.join(self.tmp.name, "other.json"); dump([{"s": 5, "e": 6}], other)
        c = self.main(["--name", "clip", "--video", "rec.mov", "--preview", "--plan", other, "--out", "o", "--crf", "24"])
        self.assertEqual((c["plan"], c["out"], c["scale"], c["crf"]), ([{"s": 5, "e": 6}], "o", 0.5, "24"))
        self.assertIsNone(self.main(["--name", "clip", "--video", "rec.mov", "--out", "o"])["clean_video"])

    def test_a_missing_plan_says_to_run_cuts(self):
        os.remove(os.path.join(self.dir, "plan.json"))
        with self.assertRaises(SystemExit) as e:
            render.main(["--name", "clip", "--video", "rec.mov"])
        self.assertIn("plan.json not found: run cuts.py --name clip", str(e.exception.code))

    def test_without_name_the_flags_are_still_required(self):
        with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit):
            render.main(["--video", "rec.mov", "--plan", "p.json", "--out", "o"])
        self.assertIn("--preset or --name is required", err.getvalue())

    def test_punch_comes_from_edit_json_and_the_whooshes_from_sfx_json_at_their_level(self):
        c = self.main(["--name", "clip", "--video", "rec.mov", "--preview"])
        self.assertEqual((c["punch"], c["cues"]), (None, ()))  # no key: on; no sfx.json: no whoosh
        cues = [{"t": 1.0, "sound": "whoosh-short"}]
        dump(cues, os.path.join(self.dir, "sfx.json"))
        for level, want in ((3, cues), (2, ())):  # below the sfx step's level no whoosh is mixed: none takes a join
            dump({"punch": False, "level": level}, os.path.join(self.dir, "edit.json"))
            c = self.main(["--name", "clip", "--video", "rec.mov", "--preview"])
            self.assertEqual((c["punch"], c["cues"]), (False, want), level)

    def test_shots_come_from_edit_json_and_a_views_preset_gets_the_brand(self):
        self.assertIsNone(self.main(["--name", "clip", "--video", "rec.mov", "--preview"])["shots"])
        dump({"shots": [{"from": 1, "to": 2, "view": "camera"}]}, os.path.join(self.dir, "edit.json"))
        dump({"base": "presets/youtube-horizontal.json"}, os.path.join(self.dir, "preset.json"))
        c = self.main(["--name", "clip", "--video", "rec.mov", "--preview"])
        self.assertEqual(c["shots"], [{"from": 1, "to": 2, "view": "camera"}])
        self.assertIn("line", c["brand"]["colors"])


class NameCaptions(unittest.TestCase):
    """main(): burned in or not from edit.json and the kind; a long video's final render writes its .srt first."""
    setUp, main = Name.setUp, Name.main
    CAPTIONED = [{"s": 0, "e": 2, "ev": [[0.1, 1.9, "Oi, tudo bem?"]], "wt": [[0.1, 0.5, 0.9]]}]

    def long(self, plan=None):
        dump({"base": "presets/youtube-horizontal.json"}, os.path.join(self.dir, "preset.json"))
        dump(plan or self.CAPTIONED, os.path.join(self.dir, "plan.json"))
        dump({"lang": "pt"}, os.path.join(self.dir, "edit.json"))

    def test_burn_by_kind_and_edit_json(self):
        self.assertTrue(self.main(["--name", "clip", "--video", "rec.mov", "--preview"])["burn"])
        self.long()
        self.assertFalse(self.main(["--name", "clip", "--video", "rec.mov", "--preview"])["burn"])
        dump({"lang": "pt", "burn_captions": True}, os.path.join(self.dir, "edit.json"))
        self.assertTrue(self.main(["--name", "clip", "--video", "rec.mov", "--preview"])["burn"])
        dump({"burn_captions": "yes"}, os.path.join(self.dir, "edit.json"))
        with self.assertRaises(SystemExit) as e:
            self.main(["--name", "clip", "--video", "rec.mov", "--preview"])
        self.assertIn("\"burn_captions\" in edit.json must be true or false", str(e.exception.code))

    def test_a_long_videos_final_render_writes_the_srt(self):
        self.long()
        srt_path = os.path.join(self.dir, "captions.pt.srt")
        self.main(["--name", "clip", "--video", "rec.mov", "--preview"])
        self.assertFalse(os.path.exists(srt_path))  # a preview doesn't
        self.main(["--name", "clip", "--video", "rec.mov"])
        self.assertIn("subtitles: " + srt_path, self.log)
        self.assertIn("Oi, tudo bem?", read(srt_path))

    def test_no_srt_below_the_captions_level(self):
        self.long()
        dump({"lang": "pt", "level": 1}, os.path.join(self.dir, "edit.json"))
        self.main(["--name", "clip", "--video", "rec.mov"])
        self.assertFalse(os.path.exists(os.path.join(self.dir, "captions.pt.srt")))

    def test_a_short_gets_no_srt_from_the_render(self):
        dump(self.CAPTIONED, os.path.join(self.dir, "plan.json"))
        self.main(["--name", "clip", "--video", "rec.mov"])
        self.assertFalse(any(f.endswith(".srt") for f in os.listdir(self.dir)))

    def test_a_broken_cue_skips_the_srt_and_the_render_goes_on(self):
        # cuts.py already listed it in edit-plan.md; publish.py refuses a long video without its .srt
        self.long()
        self.main(["--name", "clip", "--video", "rec.mov"])
        srt_path = os.path.join(self.dir, "captions.pt.srt")
        dump([{"s": 0, "e": 2, "ev": [[0.1, 1.9, "x" * 50]], "wt": [[0.1]]}], os.path.join(self.dir, "plan.json"))
        r = self.main(["--name", "clip", "--video", "rec.mov"])
        self.assertIsNotNone(r)  # rendered
        self.assertIn("captions.pt.srt not written", self.log)
        self.assertFalse(os.path.exists(srt_path))
        self.assertTrue(os.path.exists(srt_path + ".stale"))


def rgb(rec, size, t=0.3):
    """The RGB pixel at (x, y) of rec's frame at t: a function of (x, y)."""
    b = ff.grab(rec, t, None, size)
    return lambda x, y: tuple(b[(y * size[0] + x) * 3:(y * size[0] + x) * 3 + 3])


RED = lambda px: px[0] > 180 and px[1] < 70 and px[2] < 70
BLUE = lambda px: px[2] > 180 and px[0] < 70 and px[1] < 70


@media.skip_without_ffmpeg
class Horizontal(unittest.TestCase):
    """A 16:9 recording (640x360: a blue screen with a red camera window in its bottom-right corner) rendered with
    youtube-horizontal and camera-horizontal: a 1920x1080 video at the recording's frame rate, the camera inside its
    picture-in-picture box over the screen."""
    PLAN = [{"s": 0.2, "e": 0.8, "ev": [[0, 0.5, "Um dois"]]}]

    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d)

    def recording(self, fps):
        return media.recording(os.path.join(self.d, f"wide{fps}.mov"), d=1,
                               video=f"color=c=blue:s=640x360:r={fps}:d=1,"
                                     "drawbox=x=464:y=254:w=160:h=90:color=red:t=fill")  # the camera window

    def render(self, P, rec, name):
        out = os.path.join(self.d, name)
        with contextlib.redirect_stdout(io.StringIO()):
            r = render.render_plan(self.PLAN, P, rec, out)
        return r.final

    def test_screen_and_camera_puts_the_camera_in_its_box_at_30_fps(self):
        p = os.path.join(self.d, "yt.json")
        # the screen crop leaves the camera window out: the red in the box can only be the camera layer
        dump({"base": "presets/youtube-horizontal.json", "canvas": {"fps": 30},
              "source": media.shipped_source("youtube-horizontal", 640, 360, apart=True)}, p)
        P = preset.load(p)
        final = self.render(P, self.recording(30), "yt")
        pr = ff.probe(final)
        self.assertEqual((pr.w, pr.h, pr.fps), (1920, 1080, 30.0))
        self.assertEqual(len(ff.frames(final)), 18)
        x, y, w, h = preset.camera_box(P)
        px = rgb(final, (1920, 1080))
        for cx, cy in ((x + 20, y + 20), (x + w // 2, y + h // 2), (x + w - 8, y + 20)):  # inside the frame: the camera
            self.assertTrue(RED(px(cx, cy)), (cx, cy, px(cx, cy)))
        for sx, sy in ((200, 200), (x - 6, y + 4), (x + 4, y - 6), (1900, 400)):  # around it: the screen
            self.assertTrue(BLUE(px(sx, sy)), (sx, sy, px(sx, sy)))

    def test_camera_only_from_layout_keeps_the_recordings_60_fps(self):
        rec = self.recording(60)
        with mock.patch.object(video, "VIDEOS", self.d), contextlib.redirect_stdout(io.StringIO()):
            layout.main(["--name", "cam60", "--video", rec, "--format", "horizontal", "--camera-only"])
        P = preset.load(os.path.join(self.d, "cam60", "preset.json"))
        self.assertEqual((preset.kind(P), P["canvas"]["fps"]), ("long", 60))
        final = self.render(P, rec, "cam60-out")
        pr = ff.probe(final)
        self.assertEqual((pr.w, pr.h, pr.fps), (1920, 1080, 60.0))
        self.assertEqual(len(ff.frames(final)), 36)
        self.assertTrue(BLUE(rgb(final, (1920, 1080))(200, 200)))  # the whole recording fills the canvas
        self.assertTrue(RED(rgb(final, (1920, 1080))(1700, 900)))

    def test_a_long_video_at_another_rate_than_the_recording_is_refused(self):
        P = preset.merge(preset.load("presets/camera-horizontal.json"),
                         {"canvas": {"fps": 30}, "source": media.shipped_source("camera-horizontal", 640, 360)})
        with self.assertRaises(render.RenderError) as e:
            self.render(P, self.recording(60), "refused")
        self.assertIn('"canvas": {"fps": 60}', str(e.exception))


class Zoom16x9(unittest.TestCase):
    def test_a_zoomed_16_9_crop_keeps_its_shape_and_eye_line(self):
        # camera-horizontal's crop: zoom_crop keeps the shape within STRETCH_PX and grows from EYE_LINE
        for z in (1.1, 1.2):
            w, h, x, y = render.zoom_crop([1920, 1080, 0, 0], z)
            self.assertLessEqual(abs(w - h * 16 / 9), render.STRETCH_PX, z)
            self.assertEqual((x, y), ((1920 - w) // 2, int(render.EYE_LINE * (1080 - h))))


class Frame(unittest.TestCase):
    """The pip's frame (render.framed) and its scaling with --scale."""
    FR = {"border": 4, "radius": 16, "color": "#2C3757"}

    def test_a_border_alone_or_a_radius_alone(self):
        cam, ring = render.framed(80, 46, 30, dict(self.FR, radius=0))
        self.assertEqual(cam, "")  # square corners: no mask on the camera
        self.assertIn("color=c=0x2C3757:s=80x46", ring); self.assertIn("[ring];", ring)
        self.assertIn(render.rounded(0), ring)
        cam, ring = render.framed(80, 46, 30, dict(self.FR, border=0))
        self.assertEqual(ring, "")
        self.assertIn("alphamerge", cam); self.assertIn(render.rounded(16), cam)
        self.assertEqual(render.framed(80, 46, 30, dict(self.FR, border=0, radius=0)), ("", ""))

    def test_the_frame_scales_with_the_preview(self):
        P = preset.merge(preset.load(os.path.join(ROOT, "presets/youtube-horizontal.json")),
                         {"source": media.shipped_source("youtube-horizontal", 1920, 1080, apart=True)})
        def graph(fr, scale):
            args = render.clip_cmd(dict(SEG, view="pip", frame=fr), 30, 1.0, P, (1920, 1080), "", scale, "30", "v.mov",
                                   None, "o.mov")
            return args[args.index("-filter_complex") + 1]
        g = graph(self.FR, 0.5)  # 4 px / 16 px at full size -> 2 px / 8 px on the half-size preview
        self.assertIn(render.rounded(8), g); self.assertIn(render.rounded(6, 2), g)
        self.assertIn("s=240x136", g)  # the pip box at half size
        self.assertNotIn(render.rounded(16), g)
        g = graph(dict(self.FR, border=1, radius=0), 0.5)  # a 1 px border stays 1 px, not 0
        self.assertIn(render.rounded(0, 1), g)
        self.assertIn(render.rounded(16), graph(self.FR, 1.0))


GREY = lambda px: all(abs(px[i] - (44, 55, 87)[i]) < 30 for i in range(3))  # the default brand's "line"


# presets/youtube-horizontal.json as shipped, scaled to the Views recording (640x360, a third) and canvas (320x180, a
# sixth): the camera window is inside slide_crop, and layout.camera sits right over it
SHIPPED = preset.merge(preset.load(os.path.join(ROOT, "presets/youtube-horizontal.json")), {
    "canvas": {"w": 320, "h": 180, "fps": 30},
    "source": media.shipped_source("youtube-horizontal", 640, 360),
    "layout": {"camera": {"x": 232, "y": 127, "w": 80, "h": 45}, "slide": {"x": 0, "y": 0, "w": 320, "h": 180}}})


@media.skip_without_ffmpeg
class Views(unittest.TestCase):
    """youtube-horizontal shrunk to a 320x180 canvas over a 640x360 recording (a blue screen, a red camera window in
    its bottom-right corner), two pieces (the join at 2.0 s of the final video) and edit.json "shots": the camera
    view 0.7-1.2 s (hard cuts: no join near), the screen view from 1.8 s (0.2 s before the join: it switches on the
    join) to the end, the pip (views.default) the rest. Frames sampled in each stretch."""
    PLAN = [{"s": 0.0, "e": 2.0, "ev": []}, {"s": 2.5, "e": 3.0, "ev": []}]
    SHOTS = [{"from": 0.7, "to": 1.2, "view": "camera"}, {"from": 1.8, "to": 3.0, "view": "screen"}]
    BOX = (224, 124, 80, 45)

    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        cls.rec = media.recording(os.path.join(cls.d, "wide.mov"), d=3,
                                  video="color=c=blue:s=640x360:r=30:d=3,drawbox=x=464:y=254:w=160:h=90:color=red:t=fill")
        x, y, w, h = cls.BOX
        cls.P = preset.merge(preset.load(os.path.join(ROOT, "presets/youtube-horizontal.json")), {
            "canvas": {"w": 320, "h": 180, "fps": 30},
            # the screen crop leaves the camera window out: the screen view is allowed and shows no camera
            "source": media.shipped_source("youtube-horizontal", 640, 360, apart=True),
            "layout": {"camera": {"x": x, "y": y, "w": w, "h": h}, "slide": {"x": 0, "y": 0, "w": 320, "h": 180}},
            "views": {"border": 2, "radius": 6}})
        with contextlib.redirect_stdout(io.StringIO()):
            cls.result = render.render_plan(cls.PLAN, cls.P, cls.rec, os.path.join(cls.d, "out"), shots=cls.SHOTS)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d)

    def px(self, t):
        return rgb(self.result.final, (320, 180), t)

    def test_one_clip_per_view_stretch_on_the_frame_grid(self):
        self.assertEqual(self.result.clips, 4)  # pip 0-21, camera 21-36, pip 36-60, screen 60-75
        self.assertEqual(len(ff.frames(self.result.final)), 75)
        self.assertEqual(len(self.result.shots), 2)
        self.assertIn("2.00 s (on a join)", self.result.shots[1])

    def test_pip_the_camera_framed_over_the_screen(self):
        x, y, w, h = self.BOX
        for t in (0.3, 1.5, 1.9):  # before, between and after the camera shot (1.9: the screen shot waits for the join)
            px = self.px(t)
            self.assertTrue(RED(px(x + w // 2, y + h // 2)), (t, px(x + w // 2, y + h // 2)))
            self.assertTrue(GREY(px(x, y + h // 2)), (t, px(x, y + h // 2)))  # the border, in the brand's color
            self.assertTrue(BLUE(px(x, y)), (t, px(x, y)))  # a rounded corner shows the screen
            self.assertTrue(BLUE(px(100, 60)), t)

    def test_camera_view_fills_the_canvas(self):
        px = self.px(0.9)
        for p in ((5, 5), (160, 90), (314, 174), (self.BOX[0], self.BOX[1])):
            self.assertTrue(RED(px(*p)), (p, px(*p)))

    def test_screen_view_has_no_camera(self):
        px = self.px(2.2)
        x, y, w, h = self.BOX
        for p in ((5, 5), (160, 90), (x + w // 2, y + h // 2), (x, y + h // 2)):
            self.assertTrue(BLUE(px(*p)), (p, px(*p)))

    def test_a_shot_overlap_or_past_the_recording_or_on_a_vertical_preset_is_refused(self):
        out = os.path.join(self.d, "refused")
        for P, sh, why in ((self.P, self.SHOTS + [{"from": 1.0, "to": 1.5, "view": "pip"}], "overlap"),
                           (self.P, [{"from": 2.0, "to": 3.5, "view": "camera"}], "past the recording"),
                           (preset.load(REC["preset"]), [{"from": 0.2, "to": 0.5, "view": "camera"}], "no views")):
            with self.subTest(why), self.assertRaises(render.RenderError) as e:
                render.render_plan(self.PLAN, P, self.rec, out, shots=sh)
            self.assertIn(why, str(e.exception))

    def test_the_view_timeline_is_written_next_to_final_mov(self):
        self.assertEqual(video.load(os.path.join(self.d, "out", "views.json")),
                         [{"from": 0.0, "to": 0.7, "view": "pip"}, {"from": 0.7, "to": 1.2, "view": "camera"},
                          {"from": 1.2, "to": 2.0, "view": "pip"}, {"from": 2.0, "to": 2.5, "view": "screen"}])

    def test_the_shipped_geometry_refuses_the_screen_view_and_rounded_corners(self):
        # youtube-horizontal as shipped, scaled down: slide_crop is the whole recording, so it holds the camera window
        out = os.path.join(self.d, "shipped")
        with self.subTest("screen"), self.assertRaises(render.RenderError) as e:
            render.render_plan(self.PLAN, SHIPPED, self.rec, out, shots=[{"from": 1.0, "to": 2.0, "view": "screen"}])
        self.assertIn("the recording's camera window is inside the screen crop", str(e.exception))
        with self.subTest("radius"), self.assertRaises(render.RenderError) as e:
            render.render_plan(self.PLAN, preset.merge(SHIPPED, {"views": {"radius": 6}}), self.rec, out)
        self.assertIn("square corners", str(e.exception))

    def test_a_panel_and_a_borrowed_slide_follow_the_views(self):
        # the panel (green) in place of the screen; a slide-only J-cut on the join borrows piece 0's screen there
        panel = os.path.join(self.d, "panel.mp4")
        ff.run(["-y", "-f", "lavfi", "-i", "color=c=green:s=320x180:r=30:d=3", "-pix_fmt", "yuv420p", panel])
        GREEN = lambda px: px[1] > 100 and px[0] < 70 and px[2] < 70
        plan = [self.PLAN[0], dict(self.PLAN[1], j=[0.2, "slide"])]
        for opts, screen in (({"panel": panel}, GREEN), ({}, BLUE)):
            with contextlib.redirect_stdout(io.StringIO()):
                r = render.render_plan(plan, self.P, self.rec, os.path.join(self.d, f"panel{bool(opts)}"),
                                       shots=[{"from": 0.7, "to": 1.2, "view": "camera"},
                                              {"from": 1.2, "to": 3.0, "view": "screen"}], **opts)
            x, y, w, h = self.BOX
            px = rgb(r.final, (320, 180), 0.3)
            self.assertTrue(screen(px(100, 60)) and RED(px(x + w // 2, y + h // 2)), opts)  # pip
            self.assertTrue(RED(rgb(r.final, (320, 180), 0.9)(100, 60)), opts)  # camera: no panel
            for t in (1.5, 2.1):  # screen, the borrowed slide (2.0-2.2 s) included
                px = rgb(r.final, (320, 180), t)
                self.assertTrue(screen(px(100, 60)) and screen(px(x + w // 2, y + h // 2)), (opts, t))
