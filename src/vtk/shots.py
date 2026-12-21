"""Views of a horizontal screen + camera video, per stretch: the preset's "views" and edit.json's "shots" (#105).

A view is how a stretch of the picture shows the recording:
  "pip"     the screen (slide_crop) fills its panel, the camera in layout.camera over it (a picture-in-picture),
            framed by the preset's views.border (px) in the brand color slot views.color, corners rounded to
            views.radius (px; canvas pixels, scaled with --scale);
  "camera"  the camera crop fills the canvas (zoom as always), no screen;
  "screen"  the screen alone, no camera.
No side-by-side view: it would shrink the screen, the reason a tutorial is horizontal.

The preset's "views" block turns them on: {"default": "pip", "border": 4, "radius": 16, "color": "line"}
(presets/youtube-horizontal.json). A preset without one (the vertical presets, the camera-only ones:
camera-horizontal.json sets "views": null) draws as before and refuses "shots".

edit.json "shots": [{"from": 12.0, "to": 31.5, "view": "camera"}], recording time like every manual cut decision.
Whatever no shot covers takes views.default. Refused (ShotsError): an unknown view or key, "to" not after "from",
a shot that runs past the recording, two shots that overlap.

Switching (craft rule): a view change lands on the nearest picture switch of a join (or on the video's start or end)
when one is within SNAP_S s of where the shot asks for it: the eye already expects a change at a cut, and two changes
a few frames apart read as a glitch. Farther, it is a hard cut on the frame. No animated transition.
Pure: no ffmpeg, no files (render.py draws the views, src/vtk/timeline.py gives the joins).
"""
VIEWS = ("pip", "camera", "screen")
VIEW_KEYS = ("default", "border", "radius", "color")
SHOT_KEYS = ("from", "to", "view")
SNAP_S = 0.5  # craft rule (docstring): a view change this close to a join moves onto it


class ShotsError(ValueError):
    """A "views" block or "shots" list render.py can't use: the message is for the author."""


def views(P):
    """The preset's checked "views" block (a dict), or None when it has none. Raises ShotsError."""
    v = P.get("views")
    if v is None: return None
    if not isinstance(v, dict):
        raise ShotsError(f"preset \"views\" must be an object {{{', '.join(VIEW_KEYS)}}} or null, not {v!r}")
    extra = [k for k in v if k not in VIEW_KEYS and not k.startswith("_")]
    if extra:
        raise ShotsError(f"preset \"views\": unknown key {', '.join(map(repr, extra))} (allowed: {', '.join(VIEW_KEYS)})")
    if v.get("default") not in VIEWS:
        raise ShotsError(f"preset \"views\": \"default\" must be one of {', '.join(VIEWS)}, not {v.get('default')!r}")
    for k in ("border", "radius"):
        x = v.get(k, 0)
        if isinstance(x, bool) or not isinstance(x, int) or x < 0:
            raise ShotsError(f"preset \"views\": \"{k}\" must be whole pixels, 0 or more, not {x!r}")
    if not isinstance(v.get("color"), str):
        raise ShotsError(f"preset \"views\": \"color\" must name a brand color slot, not {v.get('color')!r}")
    return v


def frame(v, brand):
    """The pip view's frame: {"border", "radius", "color": "#RRGGBB"} from the views block v and the brand's
    color slots. Raises ShotsError on a slot the brand lacks."""
    colors = brand["colors"]
    if v["color"] not in colors:
        raise ShotsError(f"preset \"views\": \"color\" {v['color']!r} is not a brand color slot "
                         f"({', '.join(colors)})")
    return {"border": v.get("border", 0), "radius": v.get("radius", 0), "color": colors[v["color"]]}


def check(shots, duration, v):
    """edit.json's "shots" -> [(from, to, view)] sorted by from ([] when absent). duration: the recording's (s); v:
    views(P). Raises ShotsError on a preset without views, an unknown view or key, to <= from, a shot past the
    recording or two that overlap."""
    if shots is None: return []
    where = "\"shots\" in edit.json"
    if not isinstance(shots, list):
        raise ShotsError(f"{where} must be a list of {{\"from\", \"to\", \"view\"}}, not {shots!r}")
    if shots and v is None:
        raise ShotsError(f"{where}: this preset has no views (vertical or camera only). Shots switch between the "
                         "views of a horizontal screen + camera video: base presets/youtube-horizontal.json.")
    out = []
    for n, s in enumerate(shots):
        if not isinstance(s, dict):
            raise ShotsError(f"{where}: shot {n} must be an object {{\"from\", \"to\", \"view\"}}, not {s!r}")
        extra = [k for k in s if k not in SHOT_KEYS]
        if extra:
            raise ShotsError(f"{where}: shot {n}: unknown key {', '.join(map(repr, extra))} "
                             f"(allowed: {', '.join(SHOT_KEYS)})")
        a, b, view = s.get("from"), s.get("to"), s.get("view")
        if view not in VIEWS:
            raise ShotsError(f"{where}: shot {n}: \"view\" must be one of {', '.join(VIEWS)}, not {view!r}")
        if not all(isinstance(t, (int, float)) and not isinstance(t, bool) for t in (a, b)) or a < 0 or b <= a:
            raise ShotsError(f"{where}: shot {n}: \"from\" and \"to\" must be recording seconds with to > from >= 0, "
                             f"not {a!r}-{b!r}")
        if b > duration + 1e-3:
            raise ShotsError(f"{where}: shot {n} ({a:g}-{b:g} s) runs past the recording ({duration:.2f} s)")
        out.append((float(a), float(b), view))
    out.sort()
    for (a0, b0, _), (a1, b1, _) in zip(out, out[1:]):
        if a1 < b0 - 1e-6:
            raise ShotsError(f"{where}: the shots {a0:g}-{b0:g} and {a1:g}-{b1:g} overlap: one view at a time")
    return out


def final_time(tl, t):
    """Recording time t -> the final time that shows it: inside a piece, its moment; in a cut-away stretch (or
    before the first piece), the join after it; past the last piece, the end."""
    for i, c in enumerate(tl.plan):
        if t <= c["s"]: return tl.start(i)
        if t < c["e"]: return min(tl.start(i) + t - c["s"], tl.start(i + 1))
    return tl.duration


def place(tl, t):
    """Final time t -> (frame, snapped): the nearest join's picture switch, or the video's start or end, within
    SNAP_S (snapped True); else t's own frame."""
    targets = [0.0, tl.duration] + [j.picture for j in tl.joins()]
    near = min(targets, key=lambda x: abs(x - t))
    snapped = abs(near - t) <= SNAP_S + 1e-9
    return round(round((near if snapped else t) * tl.fps, 6)), snapped


def switches(tl, shots, default):
    """check()'s shots on the Timeline tl -> (switches, lines). switches: [(frame, view)], the first at frame 0, each
    a different view from the one before, in final frames. lines: one per shot, where it landed (for render.py's
    report)."""
    total, spans, lines = round(tl.duration * tl.fps), [], []
    for a, b, view in shots:
        (fa, sa), (fb, sb) = place(tl, final_time(tl, a)), place(tl, final_time(tl, b))
        if fb <= fa:
            lines.append(f"shot {a:g}-{b:g} s {view}: not in the video (cut away, or under {SNAP_S:g} s once on the joins)")
            continue
        edge = lambda f, s: f"{f / tl.fps:.2f} s" + (" (on a join)" if s and 0 < f < total else "")
        lines.append(f"shot {a:g}-{b:g} s {view}: {edge(fa, sa)} to {edge(fb, sb)} of the video")
        spans.append((fa, fb, view))
    out, cur = [], 0
    for fa, fb, view in spans:
        fa = max(fa, cur)
        if fa > cur: out.append((cur, default))
        if fb > fa: out.append((fa, view)); cur = fb
    if cur < total: out.append((cur, default))
    merged = []
    for f, view in out:
        if not merged or merged[-1][1] != view: merged.append((f, view))
    return merged, lines
