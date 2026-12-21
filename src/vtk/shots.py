"""Views of a horizontal screen + camera video, per stretch: the preset's "views" and edit.json's "shots" (#105).

A view is how a stretch of the picture shows the recording:
  "pip"     the screen (slide_crop) fills its panel, the camera in layout.camera over it (a picture-in-picture),
            framed by the preset's views.border (px) in the brand color slot views.color, corners rounded to
            views.radius (px; canvas pixels, scaled with --scale);
  "camera"  the camera crop fills the canvas (zoom as always), no screen;
  "screen"  the screen alone, no camera.
No side-by-side view: it would shrink the screen, the reason a tutorial is horizontal.

The preset's "views" block turns them on: {"default": "pip", "border": 0, "radius": 0, "color": "line"}
(presets/youtube-horizontal.json). The frame's neutral default is none (border 0, radius 0: the plain
picture-in-picture); an author's frame is a preference, written into the video's preset.json by the edit-video skill.
A preset without a views block (the vertical presets, the camera-only ones: camera-horizontal.json sets
"views": null) draws as before and refuses "shots".

edit.json "shots": [{"from": 12.0, "to": 31.5, "view": "camera"}], recording time like every manual cut decision.
Whatever no shot covers takes views.default. Refused (ShotsError): an unknown view or key, "to" not after "from",
a shot that runs past the recording, two shots that overlap.

Craft rules:
- Switching: a view change lands on the nearest picture switch of a join (or on the video's start or end) when one
  is within SNAP_S s of where the shot asks for it: the eye already expects a change at a cut, and two changes a few
  frames apart read as a glitch. Farther, it is a hard cut on the frame. No animated transition.
- For the same reason no stretch between two view changes is shorter than SNAP_S (switches): a shot that ends up
  shorter (all cut away, squeezed by the snapping, or just short) is dropped, and a shorter gap of the default view
  between two shots takes the view of the shot before it (at the start, after it). Each is reported with its reason.
- The "screen" view shows slide_crop with nothing over it: when the recording's camera window (camera_crop) is inside
  slide_crop, it shows that window, so "screen" (as a shot or as views.default) is refused (camera_in_screen).
- Rounded corners (views.radius > 0) uncover the corners of the pip box: when the screen layer draws the recording's
  camera window under them, its square corners show, so that radius is refused (corners_show).
Pure: no ffmpeg, no files (render.py draws the views, src/vtk/timeline.py gives the joins).
"""
from vtk import preset

VIEWS = ("pip", "camera", "screen")
VIEW_KEYS = ("default", "border", "radius", "color")
SHOT_KEYS = ("from", "to", "view")
SNAP_S = 0.5  # craft rule (docstring): a view change this close to a join moves onto it; no stretch is shorter
CAMERA_SHOWS = "the recording's camera window is inside the screen crop: a screen-only view cannot hide it"


class ShotsError(ValueError):
    """A "views" block or "shots" list render.py can't use: the message is for the author."""


def camera_in_screen(P):
    """Does the recording's camera window (source.camera_crop) share pixels with the screen crop (source.slide_crop)?
    Then the screen layer shows it (craft rule: no "screen" view)."""
    S = P.get("source") or {}
    a, b = S.get("camera_crop"), S.get("slide_crop")
    return bool(a and b) and a[2] < b[2] + b[0] and b[2] < a[2] + a[0] and a[3] < b[3] + b[1] and b[3] < a[3] + a[1]


def window_on_screen(P):
    """Where the screen layer (slide_crop scaled into layout.slide) draws the recording's camera window: (x0, y0, x1,
    y1) in canvas px, or None when slide_crop leaves it out."""
    L = (P.get("layout") or {}).get("slide")
    if not (L and camera_in_screen(P)): return None
    (sw, sh, sx, sy), (cw, ch, cx, cy) = P["source"]["slide_crop"], P["source"]["camera_crop"]
    to = lambda x, y: (L["x"] + (x - sx) * L["w"] / sw, L["y"] + (y - sy) * L["h"] / sh)
    return (*to(max(cx, sx), max(cy, sy)), *to(min(cx + cw, sx + sw), min(cy + ch, sy + sh)))


def corners_show(P, r):
    """Would the pip box's corners, rounded to r px, uncover the recording's camera window on the screen layer? (any
    r x r corner square of layout.camera over window_on_screen)"""
    win = window_on_screen(P)
    if win is None or not r: return False
    x, y, w, h = preset.camera_box(P)
    return any(win[0] < qx + r and qx < win[2] and win[1] < qy + r and qy < win[3]
               for qx in (x, x + w - r) for qy in (y, y + h - r))


def views(P):
    """The preset's checked "views" block (a dict), or None when it has none. Raises ShotsError, also on the two
    geometry refusals (docstring): a "screen" default over the camera window, a radius over it."""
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
    if v["default"] == "screen" and camera_in_screen(P):
        raise ShotsError(f"preset \"views\": \"default\" \"screen\": {CAMERA_SHOWS}. Keep the default on pip, or crop "
                         "the camera window out of source.slide_crop")
    if corners_show(P, v.get("radius", 0)):
        raise ShotsError(f"preset \"views\": \"radius\" {v['radius']} rounds the corners of the pip box "
                         "(layout.camera), and the recording's camera window is under them on the screen: its square "
                         "corners would show. Set \"radius\": 0, or crop the camera window out of source.slide_crop")
    return v


def frame(v, brand):
    """The pip view's frame: {"border", "radius", "color": "#RRGGBB"} from the views block v and the brand's
    color slots. Raises ShotsError on a slot the brand lacks."""
    colors = brand["colors"]
    if v["color"] not in colors:
        raise ShotsError(f"preset \"views\": \"color\" {v['color']!r} is not a brand color slot "
                         f"({', '.join(colors)})")
    return {"border": v.get("border", 0), "radius": v.get("radius", 0), "color": colors[v["color"]]}


def check(shots, duration, v, P=None):
    """edit.json's "shots" -> [(from, to, view)] sorted by from ([] when absent). duration: the recording's (s); v:
    views(P). Raises ShotsError on a preset without views, an unknown view or key, to <= from, a shot past the
    recording, two that overlap, and (P given) a "screen" shot whose screen crop holds the camera window."""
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
        if view == "screen" and P is not None and camera_in_screen(P):
            raise ShotsError(f"{where}: shot {n} ({a:g}-{b:g} s) \"screen\": {CAMERA_SHOWS}. Use \"camera\" or the "
                             "pip there, or crop the camera window out of source.slide_crop in the video's preset.json")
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
    a different view from the one before, in final frames; no stretch between two of them under SNAP_S (craft rule,
    docstring). lines: for edit-plan.md and render.py's report, one per shot (where it landed, or why it is not in the
    video) and one per gap of the default view given to a shot."""
    fps, short = tl.fps, SNAP_S * tl.fps - 1e-6  # a stretch of fewer frames is too short
    total = round(tl.duration * fps)
    joins = {round(round(j.picture * fps, 6)) for j in tl.joins()}
    rows, spans = [], []  # rows: one per shot, a line or its span; spans: [from, to, view, name] in frames
    for a, b, view in shots:
        name = f"shot {a:g}-{b:g} s {view}"
        ta, tb = final_time(tl, a), final_time(tl, b)
        (fa, sa), (fb, sb) = place(tl, ta), place(tl, tb)
        if tb - ta < 0.5 / fps:
            rows.append(f"{name}: not in the video (cut away: none of its footage is kept)")
        elif (tb - ta) * fps < short:
            rows.append(f"{name}: not in the video (too short: {tb - ta:.2f} s, under {SNAP_S:g} s; two view changes "
                        "that close read as a glitch)")
        elif fb - fa < short:
            rows.append(f"{name}: not in the video (under {SNAP_S:g} s once its ends moved onto the joins: "
                        f"{max(fb - fa, 0) / fps:.2f} s)")
        else:
            spans.append([fa, fb, view, name]); rows.append(spans[-1])
    out, cur = [], 0  # the stretches of the video in order: the spans and the gaps of the default view (name None)
    for s in spans:
        if s[0] > cur: out.append([cur, s[0], default, None])
        out.append(s); cur = max(cur, s[1])
    if cur < total: out.append([cur, total, default, None])
    merged = []
    for i, s in enumerate(out):
        if s[3] is not None or s[1] - s[0] >= short or len(out) == 1:
            merged.append(s); continue
        before, after = (out[i - 1] if i else None), (out[i + 1] if i + 1 < len(out) else None)
        to = before or after
        if before: before[1] = s[1]
        else: after[0] = s[0]
        where = (f"between {before[3]} and {after[3]}" if before and after else
                 f"after {before[3]}" if before else f"before {after[3]}")
        rows.append(f"the {(s[1] - s[0]) / fps:.2f} s of {default} {where}: under {SNAP_S:g} s, shown as {to[2]} "
                    f"(part of {to[3]})")
    edge = lambda f: f"{f / fps:.2f} s" + (" (on a join)" if f in joins and 0 < f < total else "")
    lines = [r if isinstance(r, str) else f"{r[3]}: {edge(r[0])} to {edge(r[1])} of the video" for r in rows]
    sw = []
    for f, _, view, _ in merged:
        if not sw or sw[-1][1] != view: sw.append((f, view))
    return sw, lines
