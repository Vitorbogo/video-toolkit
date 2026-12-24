"""The illustration brand: colors and fonts that every illustration style draws with.

Default: presets/illustration/brand.json. The author's own: brand.json in their profile (profile/<author>/brand.json,
found by src/vtk/authors.py; optional, partial), merged over the default slot by slot: for_author(author). Slots are
fixed, an unknown one is an error (catches typos):

    colors: surface line ink muted accent success danger  (#RRGGBB)
    fonts: title text  ({family, file, weight}: family and file strings, weight an integer)
    styles: per-style settings; only {"whiteboard": {"board": "#RRGGBB"}} exists

There is no ground color slot: --ground comes from the video preset's canvas.bg (0xRRGGBB or #RRGGBB). A video's
palette goes over these colors: src/vtk/palette.py, the one place that resolves a video's.
A slot a style also writes text in has a readable twin, --accent-text and --success-text (text_vars). Craft rule: text
reads at READ (4.5:1) on the ground and on the surface; the slot itself when it already does, so only a color that
doesn't is moved. The optional color "accent_text" (OPTIONAL) is --accent-text chosen by hand, for an accent whose moved
version looks wrong; refused when it doesn't read. On a light ground large text is never in --accent-text: --key-ink on --key-fill
(illustration.accent_vars). write_css() copies the fonts next to the illustration and writes brand.css (variables, @font-face as
"brand-title"/"brand-text", and warm-up rules so the fonts are loaded before the first frame). Each @font-face
covers every weight (font-weight: 1 1000), so the file is drawn as is at the 700/800 the styles ask for, never
faux-bolded; a font's `weight` is metadata only. recolor_css() changes the colors of a written one in place: the file
may have been edited by hand since, and nothing else keeps a copy of it.
"""
import json, os, re, shutil

from vtk import authors
from vtk.preset import merge, resolve

DEFAULT = "presets/illustration/brand.json"
TOP = ("colors", "fonts", "styles")
STYLE_KEYS = {"whiteboard": ("board",)}
FORMATS = {".ttf": "truetype", ".otf": "opentype", ".woff": "woff", ".woff2": "woff2"}


HEX = r"#[0-9A-Fa-f]{6}"
FONT_KEYS = {"family": str, "file": str, "weight": int}
READ = 4.5  # WCAG AA, text
TEXT_SLOTS = ("accent", "success")  # the color slots a style writes text in (tests/test_catalog.py)
OPTIONAL = ("accent_text",)  # colors a brand.json or a palette may leave out: not in the default brand
CSS_OPAQUE = re.compile(r"/\*.*?\*/|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'", re.S)  # comments and strings


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError as e:
        raise SystemExit("brand: %s is not valid JSON: %s" % (path, e))
    if not isinstance(data, dict):
        raise SystemExit("brand: %s must be a JSON object" % path)
    return data


def _check_font(slot, f):
    if not isinstance(f, dict):
        raise SystemExit("brand: fonts.%s must be an object {family, file, weight}" % slot)
    for key in f:
        if key not in FONT_KEYS:
            raise SystemExit("brand: unknown key '%s' in fonts.%s (allowed: %s)" % (key, slot, ", ".join(FONT_KEYS)))
    for key in ("family", "file"):
        if key not in f:
            raise SystemExit("brand: fonts.%s needs '%s'" % (slot, key))
    for key, kind in FONT_KEYS.items():
        if key in f and (not isinstance(f[key], kind) or isinstance(f[key], bool)):
            raise SystemExit("brand: fonts.%s.%s must be %s, got %r"
                             % (slot, key, "an integer" if kind is int else "a string", f[key]))


def for_author(author):
    """The brand of author's profile (None: the only profile; no profile or no brand.json: the default)."""
    return load(authors.file(author, "brand.json"))


def sets_colors(author):
    """Whether author's brand.json sets colors: they have chosen how their videos with no palette look."""
    path = authors.file(author, "brand.json")
    return bool(path and os.path.exists(path) and _read(path).get("colors"))


def load(profile_path):
    """The default brand with the brand.json at profile_path over it (None or a missing file: the default alone)."""
    base = _read(resolve(DEFAULT))
    over = {}
    if profile_path and os.path.exists(resolve(profile_path)):
        over = _read(resolve(profile_path))
    for k in over:
        if k not in TOP:
            raise SystemExit("brand: unknown key '%s' (allowed: %s)" % (k, ", ".join(TOP)))
        if not isinstance(over[k], dict):
            raise SystemExit("brand: %s must be an object" % k)
    for k in ("colors", "fonts"):
        for slot in over.get(k, {}):
            allowed = (*base[k], *(OPTIONAL if k == "colors" else ()))
            if slot not in allowed:
                raise SystemExit("brand: unknown %s slot '%s' (allowed: %s)" % (k, slot, ", ".join(allowed)))
    for slot, value in over.get("colors", {}).items():
        if not isinstance(value, str) or not re.fullmatch(HEX, value):
            raise SystemExit("brand: colors.%s must be a #RRGGBB color, got '%s'" % (slot, value))
    for slot, f in over.get("fonts", {}).items():
        _check_font(slot, f)
    for style, opts in over.get("styles", {}).items():
        if style not in STYLE_KEYS:
            raise SystemExit("brand: unknown style '%s' in styles (allowed: %s)" % (style, ", ".join(STYLE_KEYS)))
        if not isinstance(opts, dict):
            raise SystemExit("brand: styles.%s must be an object" % style)
        for key, value in opts.items():
            if key not in STYLE_KEYS[style]:
                raise SystemExit("brand: unknown key '%s' in styles.%s (allowed: %s)"
                                 % (key, style, ", ".join(STYLE_KEYS[style])))
            if not re.fullmatch(HEX, str(value)):
                raise SystemExit("brand: styles.%s.%s must be a #RRGGBB color, got '%s'" % (style, key, value))
    return merge(base, over)


def ground_from_preset(preset):
    """--ground from the video preset's canvas.bg ("0x141B2D" or "#141B2D") as "#141B2D"."""
    bg = preset["canvas"]["bg"]
    m = re.fullmatch(r"(?:0[xX]|#)([0-9A-Fa-f]{6})", bg) if isinstance(bg, str) else None
    if not m:
        raise SystemExit("brand: the video preset's canvas.bg must be a 6-digit hex (0xRRGGBB or #RRGGBB) "
                         "for illustrations, got %r" % (bg,))
    return "#" + m.group(1).upper()


def luminance(hex):
    h = hex.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    r, g, b = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def light(ground, ink):
    """A light ground: lighter than what is written on it. By the colors, never by a palette's name."""
    return luminance(ground) > luminance(ink)


def contrast(a, b):
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def check_fonts(brand):
    """Every font file exists; SystemExit naming the slot and the path otherwise."""
    for slot, f in brand["fonts"].items():
        if not os.path.exists(resolve(f["file"])):
            raise SystemExit("brand: font '%s' not found: %s" % (slot, f["file"]))


def readable(color, ink, grounds):
    """color, moved towards ink only as far as it takes to read (READ) on all the grounds: itself when it already
    does, ink when nothing before it does."""
    rgb = lambda c: [int(c[i:i + 2], 16) for i in (1, 3, 5)]
    for p in range(100):
        c = "#%02X%02X%02X" % tuple(round(a + (b - a) * p / 100) for a, b in zip(rgb(color), rgb(ink))) if p else color
        if all(contrast(c, g) >= READ for g in grounds): return c
    return ink


def text_vars(brand, ground):
    """--accent-text and --success-text: TEXT_SLOTS as they read on the ground and the surface; the brand's own
    "accent_text" when it has one, refused when it doesn't read."""
    c, grounds = brand["colors"], {"ground": ground, "surface": brand["colors"]["surface"]}
    check_reads("brand: colors", c, OPTIONAL, grounds)
    return {f"{slot}-text": c.get(f"{slot}_text") or readable(c[slot], c["ink"], grounds.values()) for slot in TEXT_SLOTS}


def check_reads(where, colors, slots, grounds):
    """SystemExit naming the first of `slots` (those `colors` has) under READ on one of `grounds` ({name: color})."""
    for slot in slots:
        for on, under in grounds.items() if slot in colors else ():
            ratio = contrast(colors[slot], under)
            if ratio < READ:
                raise SystemExit(f"{where}: {slot} {colors[slot]} reaches {ratio:.2f}:1 on {on} {under} (needs "
                                 f"{READ}:1, it is text there): move it away from the {on}")


def color_vars(brand, ground, extra=None):
    """brand.css's color variables, in order; extra: the style's own (a board, the panel's boxes)."""
    slots = {k: v for k, v in brand["colors"].items() if k not in OPTIONAL}  # accent_text is --accent-text
    return {"ground": ground, **slots, **text_vars(brand, ground), **(extra or {})}


def recolor_css(css, colors, where="brand.css"):
    """css (a brand.css's text) with the custom properties in `colors` ({name: value}) set to it wherever a `:root` rule
    sets them, every other byte as it was -> (the new text, {name: (old, new)}). One no rule sets is added to the first
    (old None). A comment or a string is never read as a rule. where: the file, for the refusal."""
    bare = CSS_OPAQUE.sub(lambda m: " " * len(m.group(0)), css)
    rules = [r for r in re.finditer(r"([^{};]*)\{([^{}]*)\}", bare) if ":root" in map(str.strip, r.group(1).split(","))]
    if not rules: raise SystemExit(f"brand: {where} has no `:root` rule to color: add `:root {{}}` at its top")
    edits, changed, seen = [], {}, set()
    for rule in rules:
        for m in re.finditer(r"(?<![\w-])--([\w-]+)\s*:\s*([^;!]*[^;!\s])", rule.group(2)):
            name, start, end = m.group(1), rule.start(2) + m.start(2), rule.start(2) + m.end(2)
            if name not in colors: continue
            seen.add(name)
            if css[start:end].upper() != colors[name].upper():
                changed[name] = (css[start:end], colors[name]); edits.append((start, end, colors[name]))
    added = {name: value for name, value in colors.items() if name not in seen}
    changed.update({name: (None, value) for name, value in added.items()})
    at = rules[0].start(2)
    edits.append((at, at, "".join(f"\n  --{name}: {value};" for name, value in added.items())))
    for start, end, value in sorted(edits, reverse=True):
        css = css[:start] + value + css[end:]
    return css, changed


def write_css(brand, ground, assets_dir, extra=None):
    check_fonts(brand)
    os.makedirs(assets_dir, exist_ok=True)
    faces, warm = [], []
    for slot, f in brand["fonts"].items():
        src = resolve(f["file"])
        ext = os.path.splitext(src)[1].lower()
        name = "brand-%s%s" % (slot, ext)
        shutil.copyfile(src, os.path.join(assets_dir, name))
        fmt = ' format("%s")' % FORMATS[ext] if ext in FORMATS else ""
        # a weight range, not the file's weight: the styles ask for 700/800, and a single declared weight
        # makes the browser faux-bold a lighter brand font. The brand's `weight` stays as metadata.
        faces.append('@font-face {\n  font-family: "brand-%s";\n  src: url("%s")%s;\n  font-weight: 1 1000;\n}\n'
                     % (slot, name, fmt))
    for pseudo, slot in zip(("before", "after"), brand["fonts"]):
        warm.append('body::%s { content: "Aa"; font-family: "brand-%s"; position: absolute; left: -9999px; opacity: 0; }\n'
                    % (pseudo, slot))
    root = ":root {\n%s}\n" % "".join("  --%s: %s;\n" % kv for kv in color_vars(brand, ground, extra).items())
    path = os.path.join(assets_dir, "brand.css")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join([root] + faces + warm))
    return path
