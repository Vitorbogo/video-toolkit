"""Illustration styles: the catalog under presets/illustration/styles/ and the scaffold.

  bin/py src/vtk/illustration.py init --name N --style S --variant V --duration D [--force]
  bin/py src/vtk/illustration.py duration --name N --duration D
  bin/py src/vtk/illustration.py recolor --name N
  bin/py src/vtk/illustration.py previews [--out <repo>/work/previews] [--preset P] [--author A] [--palette C]
  bin/py src/vtk/illustration.py check [--out <repo>/work/check] [--preset P] [--style S [--variant V]] [--author A] [--palette C]
  bin/py src/vtk/illustration.py check --name N
  bin/py src/vtk/illustration.py icons find <word>...
  bin/py src/vtk/illustration.py icons add --name N <icon>...

`init` scaffolds videos/<name>/illustration/ from a style; `duration` gives that project another length once the cuts
change, #root and the clips that last all of it, and touches nothing else (what appears when is the timeline's, or
content.js's, to change), but names on stderr the clips that start later and ran to the old end; `recolor` gives it the video's colors as they are
now (edit.json "palette", src/vtk/palette.py): only the colors of its assets/brand.css, each printed old -> new, every
other byte of the project kept, and the illustration.mp4 drawn in the old ones moved to illustration.old-N.mp4 (it names the
lines of index.html that keep a color of their own); `previews` (contact sheets of every
style x variant in the author's brand, or in it with --palette's colors, one contact sheet each) renders them for review; `check` renders
every style x variant, puts it in a video with render.py --panel (a stand-in gray recording, one piece,
no captions) and fails when the panel's edge differs from canvas.bg (it shows as a box), the content box is
blank or the camera's reserved area is anything but the ground (canvas.bg); `check --name` measures a video's own
videos/<name>/illustration.mp4 the same way (blank, reserved area), every 0.5 s, against its preset, and refuses one
drawn in another palette than the video's; `icons` finds
Lucide icons by name or tag and copies them into a video's illustration/assets/ (flat-icons style). `init` below
the "illustration" step's edit level (edit.json "level", src/vtk/levels.py) scaffolds nothing and says it skipped.

A style is its example.html, or a script that draws from data (screens): with a src/page.tsx, `init` bundles it into the
project's assets/page.js (src/vtk/jsbundle.py), and copies content/<variant>.js, the example's content, as the project's
content.js, the one file to edit. The bundle holds no content, so editing content.js needs no new bundle.

The panel is sized from the video's preset (panel_of): layout.slide, 882x850 on tiktok-vertical, the whole 1920x1080
canvas on youtube-horizontal. A camera-only preset has no panel and is refused. Where the camera box overlaps the
panel (the 16:9 picture-in-picture), that part is the **reserved area**: the camera covers it, so a style puts no
content there. The **content box** is the largest strip of the panel clear of it (the whole panel when nothing
overlaps); every style lays its content out inside it. A style takes them as parameters: {{panel-w}}/{{panel-h}}
in its example.html (the viewport and #root's data-width/data-height, filled by init) and the CSS variables
--panel-w/h, --reserve-x/y/w/h and --content-x/y/w/h in assets/brand.css (px).
"""
import argparse, datetime, json, math, os, re, shutil, subprocess, sys
from dataclasses import dataclass


ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
AUTHOR_HELP = "whose brand (a profile/<author>/ slug); default: the only profile (src/vtk/authors.py)"
PALETTE_HELP = ("draw in this palette's colors (presets/palettes/, profile/<author>/palettes/: src/vtk/palette.py); "
                "default: the author's brand on the preset's background")
if os.path.join(ROOT, "src") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import brand as brand_mod, ff, jsbundle, levels, lucide, palette, preset, video as workspace  # noqa: E402
STYLES_DIR = "presets/illustration/styles"
GSAP_URL = "https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"
HF = ["npx", "hyperframes@0.9.16"]
BOARDS = {"white": "#FFFFFF", "black": "#161616"}
INKS = {"light": "#1A1A1A", "dark": "#F5F5F5"}
ROOT_TAG = re.compile(r'<[^>]*(?<![\w-])id="root"[^>]*>')
TIMED_TAG = re.compile(r'<[^>]*(?<![\w-])data-duration="[^"]*"[^>]*>')
# own_colors blanks what holds no color of the page's. Outside the code (group 1): HTML comments and the text shown
NOT_CODE = re.compile(r"(?is)<!--.*?-->|(<(style|script)\b.*?</\2\s*>|<[^>]*>)|[^<]+")
# in it: comments (not a URL's //), references, attributes that name something, a var()'s fallback
NO_COLOR = re.compile(r"""(?is)/\*.*?\*/|(?<![:"'\w])//[^\n]*|url\(\s*["']?\#[^)]*\)"""
                      r"""|(?<![\w-])(?:href|id|class|data-[\w-]+)\s*=\s*(?:"[^"]*"|'[^']*')"""
                      r"""|(?<=var\()\s*--[\w-]+\s*,[^()]*(?:\([^()]*\)[^()]*)*(?=\))""")
OWN_COLOR = re.compile(r"(?i)(?<![\w&.])#([0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})(?![\w-])|\b(?:rgb|hsl)a?\("
                       r"|[:=(\"',\s](?:white|black)\s*(?:[;,)}\"'!\d]|$)")
OWN_SHOWN, OWN_CHARS = 10, 120  # recolor's warnings: lines named, characters of each (an inlined SVG has thousands)
HEADINGS = ["Fits", "Doesn't fit", "Structure", "Motion", "Variants", "Assets", "Gotchas"]
# check: the panel's edge against the frame around it. Both sides pass through the same yuv420 encode, so a panel
# whose background is canvas.bg measures 0 (videos/grilling: 0.0 on every channel); 2 leaves room for the scaler.
SEAM_MAX = 2.0
SEAM_DEPTH, SEAM_SKIP = 4, 40
# check (rendered_problems, on the illustration itself): the reserved area must be the ground. Its spread
# (panel_spread) is 0 for the ground alone through the encode, tens for text or a shape; its mean may differ from the
# ground by the encode's rounding (GROUND_MAX per channel). The ring at its edge is left out: the scaler and yuv420
# blur it. The content box with a spread under BLANK_MAX at every sampled instant is blank.
RESERVE_MAX, RESERVE_INSET, GROUND_MAX, BLANK_MAX = 1.0, 4, 3.0, 1.0
# check --name: the video's illustration.mp4 is sampled every VIDEO_STEP seconds (catalog examples: 4 instants)
VIDEO_STEP = 0.5
# px (font-size) from which a word is large: in --key-ink, not --accent-text (accent_vars). A table's total (32 px)
# passes for amber in it; a key word (about 100 px) is brown.
LARGE = 48
# HyperFrames init's canvas shapes (w / h); init takes the one closest to the panel's (in log ratio)
HF_SHAPES = {"square": 1.0, "landscape": 16 / 9, "portrait": 9 / 16}


@dataclass(frozen=True)
class Panel:
    """The illustration's size (px) and, in panel px, the camera's reserved area (x, y, w, h) or None."""
    w: int
    h: int
    reserve: tuple = None

    @property
    def content(self):
        """(x, y, w, h): the largest strip of the panel left, right, above or below the reserved area (the first of
        those on a tie); the whole panel without one."""
        if not self.reserve:
            return (0, 0, self.w, self.h)
        x, y, w, h = self.reserve
        strips = [(0, 0, x, self.h), (x + w, 0, self.w - x - w, self.h),
                  (0, 0, self.w, y), (0, y + h, self.w, self.h - y - h)]
        return max(strips, key=lambda b: b[2] * b[3])

    def hf_resolution(self):
        """HyperFrames init's --resolution: the shape closest to the panel's (882x850 square, 1920x1080 landscape)."""
        r = math.log(self.w / self.h)
        return min(HF_SHAPES, key=lambda k: abs(math.log(HF_SHAPES[k]) - r))

    def css_vars(self):
        """--panel-w/h, --reserve-x/y/w/h (0 without one) and --content-x/y/w/h, in px, for brand.css."""
        boxes = {"reserve": self.reserve or (0, 0, 0, 0), "content": self.content}
        out = {"panel-w": f"{self.w}px", "panel-h": f"{self.h}px"}
        for name, box in boxes.items():
            out.update({f"{name}-{k}": f"{v}px" for k, v in zip("xywh", box)})
        return out


def panel_of(P):
    """The Panel of a loaded preset: layout.slide's size, and the camera box's overlap with it as the reserved area.
    SystemExit for a camera-only preset (no slide panel to put an illustration in)."""
    if not preset.has_slide(P):
        raise SystemExit("illustration: the preset is camera only (\"layout\": {\"slide\": null}): the illustration "
                         "goes in place of the slide panel, and it has none. Keep the screen + camera base "
                         "(tiktok-vertical, youtube-horizontal) with camera_crop around the face.")
    sl = P["layout"]["slide"]
    cx, cy, cw, ch = preset.camera_box(P)
    x0, y0 = max(cx, sl["x"]), max(cy, sl["y"])
    x1, y1 = min(cx + cw, sl["x"] + sl["w"]), min(cy + ch, sl["y"] + sl["h"])
    reserve = (x0 - sl["x"], y0 - sl["y"], x1 - x0, y1 - y0) if x1 > x0 and y1 > y0 else None
    return Panel(sl["w"], sl["h"], reserve)


def styles():
    d = os.path.join(ROOT, STYLES_DIR)
    return sorted(n for n in os.listdir(d) if os.path.isdir(os.path.join(d, n)))


def variants(style):
    if style not in styles():
        raise SystemExit(f"unknown style '{style}'; styles: {', '.join(styles())}")
    with open(os.path.join(ROOT, STYLES_DIR, style, "style.md"), encoding="utf-8") as f:
        text = f.read()
    m = re.search(r"(?ms)^## Variants\s*\n(.*?)(?=^## |\Z)", text)
    return re.findall(r"(?m)^- `([^`]+)`:", m.group(1)) if m else []


def _brand_board(brand):
    return brand.get("styles", {}).get("whiteboard", {}).get("board")


def available_variants(style, brand):
    vs = variants(style)
    if style == "whiteboard" and not _brand_board(brand):
        vs = [v for v in vs if v != "brand"]
    return vs


def run_hf(args, cwd, quiet=False):
    """HyperFrames with its output on stderr (fd 2), so stdout carries only this script's results. quiet: nothing shown,
    the output in the CalledProcessError."""
    subprocess.run(HF + args, cwd=cwd, check=True, **({"capture_output": True, "text": True} if quiet else {"stdout": 2}))


def board_vars(brand, style, variant):
    """CSS variables for a style's board: --board and --board-ink (whiteboard only).

    Ink is picked from the board's luminance. Ink below 4.5:1 on the board is an error; accent,
    success or danger below 3:1 is a warning (use that slot for shapes, never for text).
    """
    if style != "whiteboard":
        return {}
    board = _brand_board(brand) if variant == "brand" else BOARDS.get(variant)
    if not board:
        raise SystemExit(f"whiteboard variant '{variant}' has no board color"
                         + (" (set styles.whiteboard.board in the author's brand.json)" if variant == "brand" else ""))
    ink = INKS["light"] if brand_mod.luminance(board) > 0.179 else INKS["dark"]
    ratio = brand_mod.contrast(ink, board)
    if ratio < 4.5:
        raise SystemExit(f"whiteboard: board {board} has too little contrast with its ink {ink} "
                         f"({ratio:.1f}:1, needs 4.5:1); pick a lighter or darker board")
    for slot in ("accent", "success", "danger"):
        r = brand_mod.contrast(brand["colors"][slot], board)
        if r < 3.0:
            print(f"warning: whiteboard {variant}: {slot} {r:.1f}:1 on board {board} (under 3:1); "
                  f"use {slot} for shapes and underlines, never for text", file=sys.stderr)
    return {"board": board, "board-ink": ink}


def accent_vars(brand, ground, style):
    """--accent-ink, what is written or drawn on the accent: whichever of the brand's ground, surface and ink reads best
    on it. Under 4.5:1 is a warning in a style that uses it: only another accent fixes it.
    --key-ink and --key-fill, the large word or icon that matters and the block behind it. Craft rule: on a light ground
    (brand.light) nothing large is in --accent-text, since an accent darkened until it reads there is brown at that size:
    it is in the accent-ink, on a block of the accent. On a dark ground it is in --accent-text, the block transparent."""
    c = brand["colors"]
    best = max((ground, c["surface"], c["ink"]), key=lambda x: brand_mod.contrast(x, c["accent"]))
    light = brand_mod.light(ground, c["ink"])
    ratio = brand_mod.contrast(best, c["accent"])
    if ratio < 4.5 and (page_source(style) or "var(--accent-ink)" in example(style) or light and has_key(style)):
        print(f"warning: {style}: text on the accent {c['accent']} reaches {ratio:.2f}:1 at best (needs 4.5:1), in "
              f"{best}; a darker or lighter accent in the author's brand.json fixes it", file=sys.stderr)
    return {"accent-ink": best, "key-ink": best if light else brand_mod.text_vars(brand, ground)["accent-text"],
            "key-fill": c["accent"] if light else "transparent"}


def has_key(style):
    """Whether the style has a large word or icon in the key colors (accent_vars)."""
    return "var(--key-ink" in example(style)


def style_vars(brand, ground, style, variant):
    """The color variables a style adds to the brand's in brand.css (its contrast checks run here)."""
    return {**board_vars(brand, style, variant), **accent_vars(brand, ground, style)}


def example(style):
    """The style's example.html."""
    with open(os.path.join(ROOT, STYLES_DIR, style, "example.html"), encoding="utf-8") as f:
        return f.read()


def example_duration(style):
    """data-duration of the #root in the style's example.html."""
    m = ROOT_TAG.search(example(style))
    duration = _num_attr(m.group(0), "data-duration") if m else None
    if duration is None:
        raise SystemExit(f"illustration: {style}/example.html: #root has no data-duration")
    return duration



def page_source(style):
    """The entry of a style drawn by a bundled script (src/page.tsx), or None (a style that is only example.html)."""
    p = os.path.join(ROOT, STYLES_DIR, style, "src", "page.tsx")
    return p if os.path.isfile(p) else None


def _num_attr(tag, name):
    """The numeric value of attribute `name` in an HTML tag, or None (missing or not a number)."""
    m = re.search(rf'(?<![\w-]){name}="([^"]*)"', tag)
    try:
        return float(m.group(1)) if m else None
    except ValueError:
        return None


def _set_duration(html, duration, where):
    """The page with #root's duration set, and the full-length clips' (start 0, the root's duration) with it. `where`:
    the file, for the errors."""
    m = ROOT_TAG.search(html)
    if not m:
        raise SystemExit(f"illustration: {where} has no #root")
    orig = _num_attr(m.group(0), "data-duration")
    if orig is None:
        raise SystemExit(f"illustration: {where}: #root has no data-duration")

    def fix(tm):
        tag = tm.group(0)
        if _num_attr(tag, "data-duration") == orig and (tm.start() == m.start() or _num_attr(tag, "data-start") == 0):
            tag = re.sub(r'(?<![\w-])data-duration="[^"]*"', f'data-duration="{duration:g}"', tag)
        return tag

    return TIMED_TAG.sub(fix, html)


def _late_clips(html):
    """(line number, tag) of the clips that start after 0 and run to #root's end: _set_duration leaves them as they are."""
    end = _num_attr(ROOT_TAG.search(html).group(0), "data-duration")
    clips = [(m, _num_attr(m.group(0), "data-start"), _num_attr(m.group(0), "data-duration")) for m in TIMED_TAG.finditer(html)]
    return [(html.count("\n", 0, m.start()) + 1, m.group(0)) for m, start, length in clips
            if start and length and start + length >= end - 0.001]


def _rewrite(html, variant, duration, panel):
    """The example with #root's variant and duration set (_set_duration), and {{panel-w}}/{{panel-h}} filled with the
    panel's size. An example whose #root doesn't take the size is refused: it would render at a fixed one."""
    html = _set_duration(html, duration, "example.html")
    m = ROOT_TAG.search(html)
    if 'data-width="{{panel-w}}"' not in m.group(0) or 'data-height="{{panel-h}}"' not in m.group(0):
        raise SystemExit('illustration: example.html: #root needs data-width="{{panel-w}}" data-height="{{panel-h}}" '
                         "(init fills in the panel's size)")
    root = re.sub(r'(?<![\w-])data-variant="[^"]*"', f'data-variant="{variant}"', m.group(0))
    html = html[:m.start()] + root + html[m.end():]
    return html.replace("{{panel-w}}", str(panel.w)).replace("{{panel-h}}", str(panel.h))


def scaffold(project, style, variant, duration, brand, ground, panel, force=False, record=None, render=None):
    """Build the project in a sibling temp folder and swap it in only when everything worked. `panel`: its Panel
    (panel_of), the size HyperFrames inits and the example is sized to. `record`: its style.json (None: none, a
    catalog render). `render`: the mp4 made from the project this one replaces, moved aside with it (set_aside).

    Every check (variant, contrast, font files) runs before anything is touched; a failure
    later (HyperFrames init, a copy) leaves the existing project as it was and removes the temp folder.
    """
    vs = available_variants(style, brand)
    if variant not in vs:
        hint = ""
        if variant in variants(style):
            hint = " ('brand' needs styles.whiteboard.board in the author's brand.json)"
        raise SystemExit(f"unknown variant '{variant}' for style '{style}'; variants: {', '.join(vs)}{hint}")
    extra = {**style_vars(brand, ground, style, variant), **panel.css_vars()}
    brand_mod.check_fonts(brand); brand_mod.text_vars(brand, ground)  # refuses an accent_text that doesn't read
    tmp, old = project + ".new", project + ".old"
    if os.path.exists(old):  # a crash mid-swap in an earlier run: the old project is the one to keep
        if os.path.exists(project):
            shutil.rmtree(old)
        else:
            os.rename(old, project)
    if os.path.exists(project) and not force:
        raise SystemExit(f"{project} already exists; use --force to replace it")
    parent, base = os.path.split(os.path.abspath(project))
    os.makedirs(parent, exist_ok=True)
    if os.path.exists(tmp):  # left over by a crash in an earlier run
        shutil.rmtree(tmp)
    os.makedirs(tmp)
    try:
        # HyperFrames `init <name>` creates <cwd>/<name>: init in the temp folder with the same basename
        run_hf(["init", base, "--example", "blank", "--non-interactive",
                "--skip-skills", "--resolution", panel.hf_resolution()], cwd=tmp)
        built = os.path.join(tmp, base)
        src = os.path.join(ROOT, STYLES_DIR, style)
        html = _rewrite(example(style), variant, duration, panel)
        with open(os.path.join(built, "index.html"), "w", encoding="utf-8") as f:
            f.write(html)
        assets = os.path.join(built, "assets")
        os.makedirs(assets, exist_ok=True)
        if os.path.isdir(os.path.join(src, "assets")):
            shutil.copytree(os.path.join(src, "assets"), assets, dirs_exist_ok=True)
        content = os.path.join(src, "content", variant + ".js")
        if os.path.isfile(content):
            shutil.copyfile(content, os.path.join(built, "content.js"))
        if page_source(style):
            jsbundle.bundle(page_source(style), os.path.join(assets, "page.js"))
        brand_mod.write_css(brand, ground, assets, extra)
        if record is not None: write_record(built, record)
        if os.path.exists(project):
            if render: set_aside(render, "was drawn from the project this one replaces")
            os.rename(project, old)
        try:
            os.rename(built, project)
        except OSError:
            if os.path.exists(old):
                os.rename(old, project)
            raise
        if os.path.exists(old):
            shutil.rmtree(old)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def video_of(name):
    """--name as a Video: a plain folder name under videos/, or an absolute folder (src/vtk/video.py)."""
    try:
        return workspace.Video(name)
    except ValueError as e:
        raise SystemExit(f"--name {e}")


def check_duration(duration):
    if not duration > 0:
        raise SystemExit(f"--duration must be greater than 0 (seconds), got {duration:g}")


def set_duration(name, duration):
    """Another length for a video's project (the cuts changed), its content kept: only the durations in index.html.
    The page is written whole or not at all: for most styles it is the only copy of the hand-written timeline."""
    check_duration(duration)
    page = video_of(name).require().path("illustration", "index.html")
    if not os.path.exists(page):
        raise SystemExit(f"illustration: {page} doesn't exist; run `init` first")
    with open(page, encoding="utf-8") as f:
        old = f.read()
    html = _set_duration(old, duration, page)
    write_whole(page, html)
    if html != old:
        for line, tag in _late_clips(old):
            print(f"warning: this clip ran to the old end and keeps its times, change them by hand: index.html:{line}: {tag}", file=sys.stderr)
    return page


def init(name, style, variant, duration, force=False):
    v = video_of(name).require()  # a mistyped --name exits listing the folders, instead of starting a new one
    check_duration(duration)
    project = v.path("illustration")
    panel = panel_of(v.preset())  # a camera-only preset exits here, before anything is built
    colors = palette.of_video(v)
    scaffold(project, style, variant, duration, colors.brand, colors.ground, panel, force,
             {"style": style, "variant": variant, "created": datetime.date.today().isoformat(),
              "drawn": palette.drawn(colors)}, v.path("illustration.mp4"))
    return project


def write_whole(path, text):
    """The file whole or not at all, its line ends as in `text`: a project's files are the only copy of what was edited
    in them by hand."""
    with open(path + ".tmp", "w", encoding="utf-8", newline="") as f:
        f.write(text)
    os.replace(path + ".tmp", path)


def write_record(project, record):
    write_whole(os.path.join(project, "style.json"), json.dumps(record, indent=2))


def read_record(project):
    """A project's style.json, its style and variant ones the catalog has (SystemExit naming the file otherwise). None
    on disk: made before the catalog, when there was only cards."""
    path = os.path.join(project, "style.json")
    if not os.path.exists(path): return {"style": "cards", "variant": "default"}
    record = workspace.load(path)
    if not isinstance(record, dict): raise SystemExit(f"illustration: {path} must be a JSON object")
    for key, known in (("style", styles), ("variant", lambda: variants(record["style"]))):
        if record.get(key) not in known():
            raise SystemExit(f"illustration: {path}: \"{key}\" is {record.get(key)!r}, not one of "
                             f"{', '.join(known())}: set the one it was made with")
    return record


def set_aside(mp4, why):
    """mp4, if there is one, moved to the first free <its name>.old-N.mp4 next to it, and said so with why."""
    if not os.path.exists(mp4): return
    n = 1
    while os.path.exists(to := f"{os.path.splitext(mp4)[0]}.old-{n}.mp4"): n += 1
    os.rename(mp4, to)
    print(f"{mp4} {why}: moved to {to}; render it again", file=sys.stderr)


def unread(html, colors, variant, key=False):
    """[(line, slot, use)]: where a page draws in a slot that has a better one in `colors` (brand.css's variables): text
    in --accent or --success (their -text), something large in the accent or its -text (--key-ink), or anything in
    --ground on an accent fill (--accent-ink). Large: by the size its own rule, or its tag's inline style, states in px or
    rem (LARGE); with none stated, `key`, whether the style has a large key word (has_key). A rule only another variant
    takes is left out.
    It reads one rule at a time, so a size set in another rule, by the script, in em or vw or by a function (clamp, calc)
    counts as not stated: in a style with a large key word it can name a small text, in another it misses a large one."""
    out = []
    for m in re.finditer(r"(?<![\w-])(color|fill|stroke):\s*var\(--([\w-]+)\)", html):
        prop, slot = m.groups()
        a, b = html.rfind("{", 0, m.start()), html.find("}", m.end())
        if html.rfind("}", 0, m.start()) >= a:  # in no rule: an inline style, in its tag
            a, b = html.rfind("<", 0, m.start()), html.find(">", m.end())
        selector = html[max(html.rfind(c, 0, max(a, 0)) for c in ("{", "}", "*/")) + 1:max(a, 0)]
        size = re.search(r"(?<![\w-])font(?:-size)?:[^;(/]*?(?<![\w.])([\d.]+)(px|rem)\b", html[a + 1:b])
        large = float(size.group(1)) * (16 if size.group(2) == "rem" else 1) >= LARGE if size else key
        if slot in ("accent", "accent-text") and prop == "color" and large: use = "key-ink"
        elif slot in brand_mod.TEXT_SLOTS and prop == "color": use = f"{slot}-text"
        elif slot == "ground" and re.search(r"background(-color)?:\s*var\(--accent\)", html[a + 1:b]): use = "accent-ink"
        else: continue
        named = [re.findall(r'\[data-variant="?([\w-]+)', s) for s in selector.split(",")]
        if colors.get(use, colors[slot]) != colors[slot] and not all(v and variant not in v for v in named):
            out.append((html.count("\n", 0, m.start()) + 1, slot, use))
    return out


def own_colors(html):
    """The lines (from 1) where a page's styles, attributes or script write a color out (hex, rgb(), hsl(), white, black):
    no palette changes it. A hex that is also an id on the page (#add) is taken for the id. Approximate: other
    color names are not seen, and a word of an attribute or the script that looks like a color is named too."""
    blank = lambda m: m.group(0) if m.lastindex else re.sub(r"[^\n]", " ", m.group(0))
    ids = set(re.findall(r"""(?<![\w-])id=["']([\w-]+)""", html))
    code = NO_COLOR.sub(blank, NOT_CODE.sub(blank, html))
    return [n for n, line in enumerate(code.split("\n"), 1)
            if any(m.group(1) not in ids for m in OWN_COLOR.finditer(line))]


def recolor(name):
    """A video's project in the video's colors as they are now (its palette, else the author's brand): the colors in
    assets/brand.css, in place (brand.recolor_css), and the record of them in style.json; never the content. Prints each
    color it changed. An illustration.mp4 with a color that changed is moved aside first (set_aside), so a run cut
    short leaves none that passes as current. Returns the brand.css."""
    v = video_of(name).require()
    project = v.path("illustration")
    path = os.path.join(project, "assets", "brand.css")
    if not os.path.exists(path):
        raise SystemExit(f"illustration: {path} doesn't exist; run `init` first")
    record, colors = read_record(project), palette.of_video(v)
    want = brand_mod.color_vars(colors.brand, colors.ground,
                                style_vars(colors.brand, colors.ground, record["style"], record["variant"]))
    with open(path, encoding="utf-8", newline="") as f: old = f.read()
    css, changed = brand_mod.recolor_css(old, want, path)
    now, was, mp4 = palette.drawn(colors), record.get("drawn"), v.path("illustration.mp4")
    redrawn = any(before for before, _ in changed.values()) or (isinstance(was, dict) and was.get("colors") != now["colors"])
    if redrawn: set_aside(mp4, "is in the old colors")
    if changed: write_whole(path, css)
    write_record(project, {**record, "drawn": now})
    for name, (before, after) in changed.items():
        print(f"--{name}: {before or '(none)'} -> {after}")
    page = os.path.join(project, "index.html")
    if os.path.exists(page):
        with open(page, encoding="utf-8") as f: html = f.read()
        for n, slot, use in unread(html, want, record["variant"], has_key(record["style"])):
            why, use = (("too dull or too faint for something large", "--key-ink on a --key-fill block, as kinetic's .acc")
                        if use == "key-ink" else ("which doesn't read there", f"--{use}"))
            print(f"warning: index.html:{n} draws in --{slot}, {why} in these colors: use {use}: "
                  f"{html.splitlines()[n - 1].strip()}", file=sys.stderr)
        lines, own = html.split("\n"), own_colors(html)
        for n in own[:OWN_SHOWN]:
            line = lines[n - 1].strip()
            print(f"warning: index.html:{n} has a color of its own, which stays: {line[:OWN_CHARS]}"
                  + ("..." if len(line) > OWN_CHARS else ""), file=sys.stderr)
        if len(own) > OWN_SHOWN: print(f"warning: index.html: and {len(own) - OWN_SHOWN} more lines with a color of their own", file=sys.stderr)
    return path


def previews(out, brand, ground, panel, times=None):
    """Scaffold (at `panel`'s size), lint and snapshot every style x variant into out/<style>-<variant>/illustration.

    Returns the contact-sheet paths (snapshot --output <project>/snapshots writes contact-sheet.jpg there).
    A "== <style>-<variant>" line on stderr heads each project; the first HyperFrames failure stops it, naming
    that project.
    """
    sheets = []
    for style in styles():
        duration = example_duration(style)
        ts = times or [duration * (i + 1) / 5 for i in range(4)]
        at = ",".join(f"{t:g}" for t in ts)
        for variant in available_variants(style, brand):
            name = f"{style}-{variant}"
            print(f"== {name}", file=sys.stderr, flush=True)
            project = os.path.abspath(os.path.join(out, name, "illustration"))
            shots = os.path.join(project, "snapshots")
            try:
                scaffold(project, style, variant, duration, brand, ground, panel, force=True)
                run_hf(["lint"], cwd=project)
                run_hf(["snapshot", "--at", at, "--output", shots], cwd=project)
            except subprocess.CalledProcessError as e:
                cmd = " ".join(map(str, e.cmd)) if isinstance(e.cmd, (list, tuple)) else str(e.cmd)
                raise SystemExit(f"previews: {name} failed: `{cmd}` exited {e.returncode} (its output is above); "
                                 f"project: {project}")
            sheets.append(os.path.join(shots, "contact-sheet.jpg"))
    return sheets


def seam(frame, box, depth=SEAM_DEPTH, skip=SEAM_SKIP):
    """Largest per-channel difference (0-255) between the mean color just inside and just outside the panel's
    top, left and right edges (not the bottom: the captions sit there). `frame` is an H x W x 3 array, `box` the
    preset's layout.slide. The rings start 2 px from the edge (the scaler blurs the edge itself) and skip `skip` px
    at the corners. An edge at the canvas's own edge has no outside and is not measured: 0 when none has one (the
    16:9 panel fills the canvas, so it cannot show as a box; rendered_problems still refuses a background other
    than the ground in its reserved area)."""
    import numpy as np
    x, y, w, h = box["x"], box["y"], box["w"], box["h"]
    a = frame.astype(float)
    W, out = a.shape[1], 2 + depth
    edges = [(y >= out, a[y + 2:y + 2 + depth, x + skip:x + w - skip], a[y - 2 - depth:y - 2, x + skip:x + w - skip]),
             (x >= out, a[y + skip:y + h - skip, x + 2:x + 2 + depth], a[y + skip:y + h - skip, x - 2 - depth:x - 2]),
             (W - x - w >= out, a[y + skip:y + h - skip, x + w - 2 - depth:x + w - 2],
              a[y + skip:y + h - skip, x + w + 2:x + w + 2 + depth])]
    edges = [(i, o) for has, i, o in edges if has]
    if not edges:
        return 0.0
    ring = lambda parts: np.concatenate([p.reshape(-1, 3) for p in parts]).mean(0)
    return float(abs(ring([i for i, _ in edges]) - ring([o for _, o in edges])).max())


def panel_spread(frame, box):
    """Largest per-channel standard deviation of the pixels in `box` (x, y, w, h keys): about 0 when it is one flat
    color (rendered_problems: a blank content box, or nothing drawn in the reserved area)."""
    x, y, w, h = box["x"], box["y"], box["w"], box["h"]
    return float(frame[y:y + h, x:x + w].reshape(-1, 3).astype(float).std(0).max())


def _box(x, y, w, h):
    return {"x": x, "y": y, "w": w, "h": h}


def _times(ts, most=6):
    shown = ", ".join(f"{t:g}s" for t in ts[:most])
    return shown + (f" and {len(ts) - most} more" if len(ts) > most else "")


def rendered_problems(frames, panel, ground):
    """What the rendered illustration shows on its own. `frames`: (t, frame) pairs, each frame panel.h x panel.w x 3
    (RGB), read one at a time; `ground`: "#RRGGBB" (brand.ground_from_preset). Returns the problems (empty: passed):
    - the content box is one flat color at every t: the illustration is missing (a style that fails to render at the
      panel's size leaves only the ground);
    - the reserved area (when there is one) is not the ground at some t: something is drawn there, or the style
      paints its own background under the camera. The camera covers that area in the final video, so it is measured
      here and not on the final frame."""
    import numpy as np
    g = np.array([int(ground[i:i + 2], 16) for i in (1, 3, 5)], float)
    content = _box(*panel.content)
    if panel.reserve:
        rx, ry, rw, rh = panel.reserve
        k = RESERVE_INSET
        area = _box(rx + k, ry + k, rw - 2 * k, rh - 2 * k)
    spread, off = 0.0, []
    for t, frame in frames:
        spread = max(spread, panel_spread(frame, content))
        if panel.reserve:
            a = frame[area["y"]:area["y"] + area["h"], area["x"]:area["x"] + area["w"]].reshape(-1, 3).astype(float)
            if panel_spread(frame, area) > RESERVE_MAX or abs(a.mean(0) - g).max() > GROUND_MAX:
                off.append(t)
    problems = []
    if spread < BLANK_MAX:
        problems.append("the content box is one flat color in every sampled frame: the illustration is missing")
    if off:
        problems.append(f"the camera's reserved area ({rw}x{rh} at {rx},{ry}) is not the ground {ground} at "
                        f"{_times(off)}: the camera covers it in the final video; lay the content out in the content "
                        "box (--content-*) and leave the ground there")
    return problems


def grab(video, t, w, h):
    """One frame of `video` at `t` seconds as an h x w x 3 uint8 array (RGB)."""
    import numpy as np
    try:
        return np.frombuffer(ff.grab(video, t, None, (w, h)), np.uint8).reshape(h, w, 3)
    except ff.FFmpegError as e:
        raise SystemExit(f"check: could not read a frame of {video} at {t:g}s: {e}")


def video_size(video):
    try:
        p = ff.probe(video)
        return p.w, p.h
    except ff.FFmpegError as e:
        raise SystemExit(f"check: could not read the size of {video}: {e}")


def stand_in(path, P, duration):
    """A stand-in recording for render.py: flat gray at the preset's source size (or just big enough for its crops),
    with silent audio. The camera and slide windows show gray; only the panel matters here."""
    S = P["source"]
    w = S.get("w") or max(c[0] + c[2] for c in (S["camera_crop"], S["slide_crop"]))
    h = S.get("h") or max(c[1] + c[3] for c in (S["camera_crop"], S["slide_crop"]))
    ff.run(["-y", "-f", "lavfi", "-i", f"color=c=gray:s={w}x{h}:r={P['canvas']['fps']}",
            "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", f"{duration:g}",
            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "pcm_s16le", path])


def check_one(work, style, variant, colors):
    """Scaffold one style x variant, render it with HyperFrames, put it in a video with render.py --panel (stand-in
    recording, one piece, no captions) and measure it. Returns a list of problems (empty: it passed)."""
    P, duration = colors.preset, example_duration(style)
    times = [duration * (i + 1) / 5 for i in range(4)]
    project = os.path.join(work, "illustration")
    panel = os.path.join(work, "illustration.mp4")
    box, size_of = P["layout"]["slide"], panel_of(P)
    scaffold(project, style, variant, duration, colors.brand, colors.ground, size_of, force=True)
    run_hf(["render", "--output", panel], cwd=project)
    size = video_size(panel)
    if size != (box["w"], box["h"]):
        return [f"panel is {size[0]}x{size[1]}, layout.slide is {box['w']}x{box['h']} (render.py would stretch it)"]
    problems = rendered_problems(((t, grab(panel, t, size_of.w, size_of.h)) for t in times), size_of,
                                 colors.ground)
    rec, plan = os.path.join(work, "recording.mov"), os.path.join(work, "plan.json")
    preset_path = os.path.join(work, "preset.json")  # the merged one: a palette's background is not in --preset's file
    with open(preset_path, "w", encoding="utf-8") as f:
        json.dump(P, f)
    stand_in(rec, P, duration)
    with open(plan, "w", encoding="utf-8") as f:
        json.dump([{"s": 0, "e": duration, "ev": [], "wt": []}], f)
    out = os.path.join(work, "render")
    r = subprocess.run([sys.executable, os.path.join(ROOT, "src", "vtk", "render.py"), "--preset", preset_path,
                        "--video", rec, "--plan", plan, "--out", out, "--panel", panel], capture_output=True, text=True)
    final = os.path.join(out, "final.mov")
    if r.returncode or not os.path.exists(final):
        return [f"render.py failed: {(r.stdout + r.stderr).strip()[-400:]}"]
    boxed = []
    for t in times:
        d = seam(grab(final, t, P["canvas"]["w"], P["canvas"]["h"]), box)
        if d > SEAM_MAX:
            boxed.append((t, d))
    if boxed:
        problems.append(f"the panel shows as a box: its edge differs from the background by up to "
                        f"{max(d for _, d in boxed):.1f} (max {SEAM_MAX:g}) at {', '.join(f'{t:g}s' for t, _ in boxed)}")
    return problems


def check_video(name):
    """check --name: the video's own rendered illustration (videos/<name>/illustration.mp4, illustrations skill step
    5) against its preset: its size is the panel's, rendered_problems sampled every VIDEO_STEP s, and its project is in
    the video's colors (palette.stale_illustration). SystemExit naming the file and the problems; returns the file when
    it passed."""
    v = video_of(name).require()
    colors = palette.of_video(v)
    panel = panel_of(colors.preset)
    stale = palette.stale_illustration(v, colors)
    if stale:
        raise SystemExit(f"check: {stale}")
    mp4 = v.path("illustration.mp4")
    if not os.path.exists(mp4):
        raise SystemExit(f"check: {mp4} doesn't exist: render it first "
                         f"({' '.join(HF)} render -o ../illustration.mp4, in illustration/)")
    try:
        p = ff.probe(mp4)
    except ff.FFmpegError as e:
        raise SystemExit(f"check: could not read {mp4}: {e}")
    if (p.w, p.h) != (panel.w, panel.h):
        raise SystemExit(f"check: {mp4} is {p.w}x{p.h}, the preset's panel is {panel.w}x{panel.h} (render.py "
                         "would stretch it): run init --force for this preset, or keep the data-width/data-height "
                         "init wrote")
    times = [i * VIDEO_STEP for i in range(max(1, math.ceil(p.duration / VIDEO_STEP)))]
    problems = rendered_problems(((t, grab(mp4, t, panel.w, panel.h)) for t in times), panel, colors.ground)
    if problems:
        raise SystemExit(f"check: {mp4}: " + "; ".join(problems))
    return mp4


def check(out, colors, style=None, variant=None):
    """check_one for every style x variant (or the one asked); prints `ok`/`FAIL` per line on stdout. Returns
    {name: problems}."""
    results = {}
    for s in ([style] if style else styles()):
        vs = available_variants(s, colors.brand)
        if variant and variant not in vs:
            raise SystemExit(f"unknown variant '{variant}' for style '{s}'; variants: {', '.join(vs)}")
        for v in ([variant] if variant else vs):
            name = f"{s}-{v}"
            print(f"== {name}", file=sys.stderr, flush=True)
            work = os.path.abspath(os.path.join(out, name))
            os.makedirs(work, exist_ok=True)
            try:
                problems = check_one(work, s, v, colors)
            except subprocess.CalledProcessError as e:
                cmd = " ".join(map(str, e.cmd)) if isinstance(e.cmd, (list, tuple)) else str(e.cmd)
                problems = [f"`{cmd}` exited {e.returncode} (its output is above)"]
            results[name] = problems
            print(f"ok   {name}" if not problems else f"FAIL {name}: " + "; ".join(problems), flush=True)
    return results


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("init", help="scaffold videos/<name>/illustration from a style")
    i.add_argument("--name", required=True)
    i.add_argument("--style", required=True)
    i.add_argument("--variant", required=True)
    i.add_argument("--duration", type=float, required=True)
    i.add_argument("--force", action="store_true")
    du = sub.add_parser("duration", help="another length for a video's illustration, its content kept")
    du.add_argument("--name", required=True)
    du.add_argument("--duration", type=float, required=True)
    rc = sub.add_parser("recolor", help="a video's illustration in its colors as they are now (edit.json \"palette\"), "
                                        "its content kept")
    rc.add_argument("--name", required=True)
    pv = sub.add_parser("previews", help="contact sheet of every style x variant in the author's brand")
    pv.add_argument("--out", default=os.path.join(ROOT, "work", "previews"))
    pv.add_argument("--preset", default=workspace.BASE_PRESET,
                    help="the preset whose panel size and canvas.bg to preview at (presets/youtube-horizontal.json: 16:9)")
    pv.add_argument("--author", help=AUTHOR_HELP)
    pv.add_argument("--palette", help=PALETTE_HELP)
    ck = sub.add_parser("check", help="every style x variant through render.py --panel: does the panel show as a box?")
    ck.add_argument("--out", default=os.path.join(ROOT, "work", "check"))
    ck.add_argument("--name", help="check this video's own illustration.mp4 instead of the catalog")
    ck.add_argument("--preset", help="the video's preset (videos/<name>/preset.json) to check against its canvas.bg "
                                     "and layout; default: the base preset")
    ck.add_argument("--style")
    ck.add_argument("--variant", help="needs --style")
    ck.add_argument("--author", help=AUTHOR_HELP)
    ck.add_argument("--palette", help=PALETTE_HELP)
    ic = sub.add_parser("icons", help="Lucide icons for flat-icons: find by name or tag, add to a video")
    isub = ic.add_subparsers(dest="icons_cmd", required=True)
    f = isub.add_parser("find", help="icon names matching any word (name or Lucide tag)")
    f.add_argument("words", nargs="+")
    ad = isub.add_parser("add", help="copy icons into videos/<name>/illustration/assets/")
    ad.add_argument("--name", required=True)
    ad.add_argument("icons", nargs="+")
    a = ap.parse_args(argv)
    if a.cmd == "icons":
        if a.icons_cmd == "find":
            for n in lucide.find(a.words):
                print(n)
            return
        project = video_of(a.name).path("illustration")
        if not os.path.isdir(project):
            raise SystemExit(f"illustration: {project} doesn't exist; run `init` first")
        for p in lucide.add(a.icons, os.path.join(project, "assets")):
            print(p)
        return
    if a.cmd == "duration":
        print(set_duration(a.name, a.duration))
        return
    if a.cmd == "recolor":
        print(recolor(a.name))
        return
    if a.cmd == "check":
        if a.name:
            if a.style or a.variant or a.preset or a.author or a.palette:
                raise SystemExit("check: --name checks the video's own illustration, with its preset, brand and palette: "
                                 "no --style, --variant, --preset, --author or --palette with it")
            print(f"ok   {check_video(a.name)}")
            return
        a.preset = a.preset or workspace.BASE_PRESET
        if a.variant and not a.style:
            raise SystemExit("check: --variant needs --style")
        if not os.path.exists(a.preset):
            raise SystemExit(f"check: --preset {a.preset} does not exist")
        if a.style:
            variants(a.style)  # unknown style: the error lists them
        colors = palette.of(a.preset, a.author, a.palette)
        if not preset.has_slide(colors.preset):
            raise SystemExit(f"check: {a.preset} is camera only (\"layout\": {{\"slide\": null}}): the illustration goes "
                             "in place of the slide panel, and this preset has none")
        results = check(a.out, colors, a.style, a.variant)
        failed = [n for n, p in results.items() if p]
        print(f"{len(results) - len(failed)}/{len(results)} passed" + (f"; failed: {', '.join(failed)}" if failed else ""))
        if failed:
            sys.exit(1)
        return
    if a.cmd == "previews":
        colors = palette.of(a.preset, a.author, a.palette)
        for p in previews(a.out, colors.brand, colors.ground, panel_of(colors.preset)):
            print(p)
        return
    skipped = levels.skipped("illustration", levels.of_video(video_of(a.name).require()))
    if skipped:
        print(f"illustration: {skipped}"); return
    print(init(a.name, a.style, a.variant, a.duration, a.force))


if __name__ == "__main__":
    main()
