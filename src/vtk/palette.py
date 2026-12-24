"""A video's colors, resolved in one place: every tool that draws a video takes its background, brand slots and caption
colors from a Colors, and none merges a palette by itself.

A palette is a named set of colors, picked per video: "palette": "graphite" in its edit.json. The file is
presets/palettes/<name>.json, or the author's own, profile/<author>/palettes/<name>.json (src/vtk/authors.py finds it;
it wins over a shipped one of the same name; the name is a slug, like an author's): the seven color slots of
src/vtk/brand.py plus "ground", all of them, and, if its accent looks wrong as text, "accent_text" (brand.OPTIONAL).

Order: the default brand, then the author's brand.json, then the palette. Colors only: the fonts and "styles" (the
whiteboard's own board) stay the author's. What a palette sets:
  - the background: the preset's canvas.bg, from "ground" (the illustrations' --ground is read from there);
  - the brand's color slots: illustrations, the hook, the pip's frame;
  - the captions. On a dark palette: subtitles.highlight from "accent", subtitles.outline_color from "ground", and the
    text keeps the preset's color (white). On a light one ("ground" lighter than "ink"): the text in "ink", its outline
    in "surface" and the spoken word in the accent's text color (--accent-text), so it reads on the ground and over a
    dark camera. On both, subtitles.descender_room, the room for the whole of that outline under a "g"
    (src/vtk/captions.py), which shows on a ground of another color.
Without a palette the preset and the brand are the ones their files give, unchanged (a neutral default).
The covers (src/vtk/thumb.py) never follow it: a channel's grid keeps the author's brand.

Craft rules, refused by load(): "ink" and "muted" read (brand.READ, 4.5:1) on "ground" and on "surface", where every style
writes them, and so does an "accent_text". "accent" need not: a style writes text in it through --accent-text
(brand.text_vars).
Refused by Colors: a palette next to a preset.json of the video's own that sets one of SETS, or subtitles.color next to
a light one (only one can win).

In code: of(preset_path, author, name) and of_video(v, preset_path) -> Colors; drawn(colors) -> what an illustration
drawn in them records in its style.json; stale_illustration(v, colors) -> why the video's is not in its colors, or None.
"""
import functools, glob, os, re

from vtk import authors, brand as brand_mod, preset
from vtk import video as workspace

DIR = os.path.join(preset.ROOT, "presets", "palettes")
SETS = (("canvas", "bg"), ("subtitles", "highlight"), ("subtitles", "outline_color"))  # the preset keys it replaces
# the shipped ones as they are shown to an author: the neutral ones, then the default brand's own colors. The first is the
# neutral default the edit-video skill writes on a new video whose author has chosen none
ORDER = ("graphite", "black", "light", "navy")


def _folders(author):
    own = authors.file(author, "palettes")
    return ([own] if own else []) + [DIR]


def names(author=None):
    """The palettes a video of author's can take: the shipped ones in ORDER, then the author's own."""
    found = {os.path.splitext(os.path.basename(p))[0] for d in _folders(author) for p in glob.glob(os.path.join(d, "*.json"))}
    return sorted(found, key=lambda n: (ORDER.index(n) if n in ORDER else len(ORDER), n))


def load(name, author=None):
    """The palette `name` -> {slot: "#RRGGBB"}, "ground" and the brand's color slots. SystemExit naming what is wrong:
    an unknown name or one that is no slug, a missing or unknown slot, a bad color, text that doesn't read."""
    known = names(author)
    if name not in known:
        raise SystemExit(f"palette: unknown palette {name!r}; palettes: {', '.join(known)}")
    if not authors.SLUG.fullmatch(name):
        raise SystemExit(f"palette: a palette's name is a slug (lowercase letters, digits, \"-\"), got {name!r}: rename "
                         f"its file")
    path = next(p for p in (os.path.join(d, f"{name}.json") for d in _folders(author)) if os.path.exists(p))
    pal = workspace.load(path)
    if not isinstance(pal, dict):
        raise SystemExit(f"palette: {path} must be a JSON object")
    slots = ("ground", *brand_mod.load(None)["colors"])
    known = (*slots, *brand_mod.OPTIONAL)
    for what, odd in (("has no", [s for s in slots if s not in pal]), ("has an unknown slot", [s for s in pal if s not in known])):
        if odd: raise SystemExit(f"palette: {path} {what} {', '.join(odd)} (its slots: {', '.join(slots)}; optional: "
                                 f"{', '.join(brand_mod.OPTIONAL)})")
    for slot, value in pal.items():
        if not isinstance(value, str) or not re.fullmatch(brand_mod.HEX, value):
            raise SystemExit(f"palette: {path}: {slot} must be a #RRGGBB color, got {value!r}")
    brand_mod.check_reads(f"palette: {path}", pal, ("ink", "muted", *brand_mod.OPTIONAL),
                          {on: pal[on] for on in ("ground", "surface")})
    return pal


def _own_presets(path):
    """[(path, dict)]: the presets of path's "base" chain that are not the toolkit's (presets/), as written."""
    out = []
    while path and os.path.dirname(preset.resolve(path)) != os.path.dirname(DIR):
        path = preset.resolve(path)
        out.append((path, workspace.load(path)))
        path = out[-1][1].get("base")
    return out


class Colors:
    """name: the palette (None: none). preset: the merged preset at preset_path in its colors. brand: brand.load()'s
    slots in its colors, read when asked for (a render that draws none needs no author). where: who asked for the
    palette, for the refusal."""

    def __init__(self, preset_path, author=lambda: None, name=None, where="--palette"):
        self.name, self._author = name, author
        self.preset = preset.load(preset_path)
        self._pal = None if name is None else load(name, author())
        if self._pal is None: return
        ground, ink = self._pal["ground"], self._pal["ink"]
        light = brand_mod.light(ground, ink)
        for path, own in _own_presets(preset_path):
            keys = [f"{a}.{b}" for a, b in (*SETS, *([("subtitles", "color")] if light else ())) if b in (own.get(a) or {})]
            if keys:
                raise SystemExit(f"palette: {where} \"{name}\" and {', '.join(keys)} in {path} both set the video's "
                                 "colors, and only one can win: take out of that preset what the palette gives, or "
                                 "leave the palette out")
        spoken = brand_mod.text_vars({"colors": self._pal}, ground)["accent-text"]
        captions = ({"color": ink, "highlight": spoken, "outline_color": self._pal["surface"]} if light else
                    {"highlight": self._pal["accent"], "outline_color": ground})
        self.preset = preset.merge(self.preset, {"canvas": {"bg": "0x" + ground[1:]},
                                                 "subtitles": {**captions, "descender_room": True}})

    @functools.cached_property
    def brand(self):
        b = brand_mod.for_author(self._author())
        if self._pal is None: return b
        return {**b, "colors": {k: v for k, v in self._pal.items() if k != "ground"}}  # every slot, so none of b's stays

    @property
    def ground(self):
        """The background as "#RRGGBB" (brand.ground_from_preset)."""
        return brand_mod.ground_from_preset(self.preset)


def of(preset_path, author=None, name=None):
    """The Colors of a preset with no video: author's brand (None: the only profile), palette `name` (None: none)."""
    return Colors(preset_path, lambda: author, name)


def of_video(v, preset_path=None):
    """The Colors of a video (None: no video, so no palette) in its edit.json "palette", on its preset or
    preset_path."""
    edit = v.edit() if v else {}
    if "palette" in edit and edit["palette"] is None:
        raise SystemExit(f"palette: \"palette\" in {v.path(workspace.EDIT)} is null: name one of "
                         f"{', '.join(names(authors.author_of(v)))}, or leave it out")
    return Colors(preset_path or v.preset_path(), lambda: authors.author_of(v), edit.get("palette"),
                  "edit.json's \"palette\"")


def drawn(colors):
    """What an illustration drawn in `colors` records (style.json "drawn"): the palette's name, or None, and the colors
    of its brand.css, so a later edit of that file by hand is not taken for another palette."""
    slots = brand_mod.color_vars(colors.brand, colors.ground)
    return {"palette": colors.name, "colors": {name: c.upper() for name, c in slots.items()}}


def stale_illustration(v, colors):
    """Why the video's illustration (illustration/style.json "drawn") is not drawn in the video's colors, naming the
    command that recolors it; None when it is, when there is none, or when no palette is involved (an illustration
    keeps the author's brand of the day it was made, and one from before palettes has no record)."""
    if not os.path.exists(v.path("illustration", "assets", "brand.css")): return None
    record = v.path("illustration", "style.json")
    was = workspace.load(record) if os.path.exists(record) else {}
    was = was.get("drawn") if isinstance(was, dict) else None
    if not isinstance(was, dict): was = {}
    if was.get("palette") is None and colors.name is None: return None
    if was.get("colors") == drawn(colors)["colors"]: return None
    says = lambda name: f"palette \"{name}\"" if name else "no palette"
    now = f"{says(colors.name)}" + (", whose colors changed since" if was.get("palette") == colors.name else "")
    return (f"{v.path('illustration')} was drawn with {says(was.get('palette'))}, and the video has {now}: run "
            f"`illustration.py recolor --name {v.arg}` (its content stays), then render it again")
