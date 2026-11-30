"""The illustration brand: colors and fonts that every illustration style draws with.

Default: presets/illustration/brand.json. The author's own: profile/brand.json (optional, partial), merged over the
default slot by slot. Slots are fixed, an unknown one is an error (catches typos):

    colors: surface line ink muted accent success danger        fonts: title text  ({family, file, weight})
    styles: per-style settings; only {"whiteboard": {"board": "#RRGGBB"}} exists

There is no ground color slot: --ground comes from the video preset's canvas.bg.
write_css() copies the fonts next to the illustration and writes brand.css (variables, @font-face as
"brand-title"/"brand-text", and warm-up rules so the fonts are loaded before the first frame).
"""
import json, os, re, shutil

from vtk.preset import merge, resolve

DEFAULT = "presets/illustration/brand.json"
PROFILE = "profile/brand.json"
TOP = ("colors", "fonts", "styles")
STYLE_KEYS = {"whiteboard": ("board",)}
FORMATS = {".ttf": "truetype", ".otf": "opentype", ".woff": "woff", ".woff2": "woff2"}


def load(profile_path=PROFILE):
    with open(resolve(DEFAULT), encoding="utf-8") as f:
        base = json.load(f)
    over = {}
    if profile_path and os.path.exists(resolve(profile_path)):
        with open(resolve(profile_path), encoding="utf-8") as f:
            over = json.load(f)
    for k in over:
        if k not in TOP:
            raise SystemExit("brand: unknown key '%s' (allowed: %s)" % (k, ", ".join(TOP)))
    for k in ("colors", "fonts"):
        for slot in over.get(k, {}):
            if slot not in base[k]:
                raise SystemExit("brand: unknown %s slot '%s' (allowed: %s)" % (k, slot, ", ".join(base[k])))
    for style, opts in over.get("styles", {}).items():
        if style not in STYLE_KEYS:
            raise SystemExit("brand: unknown style '%s' in styles (allowed: %s)" % (style, ", ".join(STYLE_KEYS)))
        if not isinstance(opts, dict):
            raise SystemExit("brand: styles.%s must be an object" % style)
        for key, value in opts.items():
            if key not in STYLE_KEYS[style]:
                raise SystemExit("brand: unknown key '%s' in styles.%s (allowed: %s)"
                                 % (key, style, ", ".join(STYLE_KEYS[style])))
            if not re.fullmatch(r"#[0-9A-Fa-f]{6}", str(value)):
                raise SystemExit("brand: styles.%s.%s must be a #RRGGBB color, got '%s'" % (style, key, value))
    return merge(base, over)


def ground_from_preset(preset):
    bg = preset["canvas"]["bg"]
    return "#" + (bg[2:] if bg.lower().startswith("0x") else bg.lstrip("#")).upper()


def luminance(hex):
    h = hex.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    r, g, b = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def check_fonts(brand):
    """Every font file exists; SystemExit naming the slot and the path otherwise."""
    for slot, f in brand["fonts"].items():
        if not os.path.exists(resolve(f["file"])):
            raise SystemExit("brand: font '%s' not found: %s" % (slot, f["file"]))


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
        faces.append('@font-face {\n  font-family: "brand-%s";\n  src: url("%s")%s;\n  font-weight: %s;\n}\n'
                     % (slot, name, fmt, f["weight"]))
    for pseudo, slot in zip(("before", "after"), brand["fonts"]):
        warm.append('body::%s { content: "Aa"; font-family: "brand-%s"; position: absolute; left: -9999px; opacity: 0; }\n'
                    % (pseudo, slot))
    vars_ = {"ground": ground, **brand["colors"], **(extra or {})}
    root = ":root {\n%s}\n" % "".join("  --%s: %s;\n" % kv for kv in vars_.items())
    path = os.path.join(assets_dir, "brand.css")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join([root] + faces + warm))
    return path
