"""Punch-in (#109): inside a camera-full stretch the camera's framing alternates at each join, so a jump cut reads as
an edit. render.py draws it (from level 2: levels.STEPS "punch"); cuts.py lists it in edit-plan.md's "Punch-in";
this module only decides the scale of each piece.

Camera-full: the camera fills the canvas. Everywhere on a camera-only preset ("layout": {"slide": null}), and where
the view is "camera" on a preset with views (src/vtk/shots.py). The vertical screen + camera presets and the "pip"
and "screen" views have none: the camera is a box over the screen there, or not drawn.

Craft rules:
- A hard cut between two pieces of one unchanged framing is a jump cut: the face jumps in place and reads as a
  glitch. A change of framing at the cut makes it read as an edit. So at each join inside a camera-full stretch the
  camera's scale alternates between 1.0 and the preset's "punch" "scale" (SCALE without one), grown from the eye line
  like every zoom (render.zoom_crop); a stretch opens at 1.0.
- One transition per join (src/vtk/transitions.py): a join that already hides the jump gets no punch-in, the scale
  stays the same across it (the alternation goes on after it). That is a J-cut or an L-cut, a whoosh in sfx.json
  (transitions.at), and a view change (the camera is full on one side of the picture switch only).
- The author's zoom wins: a piece with a "z" from edit.json "zoom" keeps it, and its joins are the zoom's
  transition (transitions.at's "zoom": the scale changes across them), so a piece next to it never takes its scale.
  cuts.py --zoom's zooms (marked AUTO in the plan) are not the author's: the punch-in replaces them, and cuts.py
  refuses --zoom where the punch-in runs.
- No change of framing into or out of a piece under MIN_PIECE s: two changes that close read as a glitch of their
  own (the same reason engine.zoom_plan holds a scale for a second), so the scale stays across both its joins.
Each piece gets 1.0 or the scale so that as many joins as possible change (pick_scales), within those rules; a join
left unchanged says why in the lines.

edit.json "punch" (render.py and cuts.py read it; left out: on):
  false                               no punch-in in this video
  [{"at": 41.2, "punch": false}, ...] no change of framing on the join nearest "at" (recording time, within
                                      jcut.JOIN_WITHIN s): the scale stays across it, the alternation goes on after
                                      it. Refused, with the reason in the lines: an item with no join near, on a join
                                      outside a camera-full stretch (or a video with none), on the author's zoom, or a
                                      second item on one join.
check() refuses a bad form (PunchError). Pure: no ffmpeg, no files.
"""
from vtk import jcut, preset, transitions

SCALE = 1.15     # the punch-in's scale when the preset has none: a visible change of framing, under MAX_SCALE
MAX_SCALE = 1.2  # any camera zoom's ceiling (render.MAX_ZOOM, cuts.MAX_ZOOM): above it the zoom is too noticeable
MIN_PIECE = 1.0  # s: no change of framing into or out of a shorter piece (craft rule above)
AUTO = "z_auto"  # plan.json key: true on a piece whose "z" came from cuts.py --zoom, not from edit.json "zoom"
ITEM_KEYS = ("at", "punch")
EPS = 1e-3


class PunchError(ValueError):
    """An edit.json "punch" or a preset "punch" block render.py can't use: the message is for the author."""


def number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def check(spec):
    """edit.json's "punch" -> None (left out: on), False (off) or [at]: the joins left unchanged. Raises PunchError."""
    if spec is None or spec is False: return spec
    if not isinstance(spec, list):
        raise PunchError(f"\"punch\" in edit.json is false or a list of {{\"at\", \"punch\": false}}, not {spec!r}")
    out = []
    for it in spec:
        if not isinstance(it, dict) or set(it) != set(ITEM_KEYS) or not number(it["at"]) or it["punch"] is not False:
            raise PunchError(f"\"punch\" item {it!r}: expected {{\"at\": <recording s>, \"punch\": false}}, no change "
                             "of framing on that join (a join the punch-in leaves alone already has its reason)")
        out.append(float(it["at"]))
    return out


def scale_of(P):
    """The preset's punch-in scale ("punch": {"scale"}), SCALE without one. Raises PunchError."""
    s = (P.get("punch") or {}).get("scale", SCALE)
    if not number(s) or not 1.0 < s <= MAX_SCALE:
        raise PunchError(f"the preset's \"punch\" \"scale\" is above 1.0 and at most {MAX_SCALE:g}, not {s!r}")
    return float(s)


def camera_full(P, views=(None,)):
    """Does a clip showing one of `views` fill the canvas with the camera? None: a preset without views."""
    return not preset.has_slide(P) or "camera" in views


def zoomed(plan):
    """{index: z} of the pieces with the author's zoom in the plan ("z" > 1, not AUTO): they keep it."""
    return {i: min(MAX_SCALE, float(c["z"])) for i, c in enumerate(plan)
            if float(c.get("z", 1)) > 1 + EPS and not c.get(AUTO)}


def pick_scales(allowed, kinds):
    """allowed: per piece, the scales it may take; kinds: per join, "free" (none), "differ", "same" or "flip" (a change
    is wanted). -> one scale per piece: every differ/same holds, the fewest flips are left unchanged, and among equals
    the earlier join changes. Always found: 1.0 on every piece that may take it satisfies differ and same."""
    def cost(k, a, b):
        same = abs(a - b) < EPS
        return {"free": 0, "differ": same and 1e9, "same": (not same) and 1e9, "flip": int(same)}[kinds[k]]
    n = len(allowed)
    best = [None] * n
    best[n - 1] = {v: 0 for v in allowed[n - 1]}
    for i in range(n - 2, -1, -1):
        best[i] = {v: min(cost(i, v, w) + best[i + 1][w] for w in allowed[i + 1]) for v in allowed[i]}
    out = [min(allowed[0], key=lambda v: (best[0][v], v))]
    for i in range(n - 1):
        v = out[-1]
        out.append(min(allowed[i + 1], key=lambda w: (cost(i, v, w) + best[i + 1][w], abs(w - v) < EPS, w)))
    return out


def scales(tl, P, switches=None, spec=None, zoomed=None, cues=()):
    """The punch-in of timeline.Timeline tl with preset P -> (scales, lines, punched). scales: per piece, the scale
    its camera-full picture is drawn at (None: no punch-in on it, its own zoom stays: a piece in `zoomed`, or every
    piece when no clip is camera-full or spec is False). lines: for render.py's report and edit-plan.md. punched: the
    joins whose framing the punch-in changes (render.py records them for sfx.py check). switches: shots.switches'
    [(frame, view)] (None: a preset without views). spec: edit.json's "punch". zoomed: punch.zoomed(plan) of the
    zooms that render. cues: sfx.json's, for the whooshes. Raises PunchError."""
    items, n, zoomed = check(spec), len(tl.plan), zoomed or {}
    if items is False: return [None] * n, ["punch-in: off (edit.json \"punch\": false)"], []
    scale, fps = scale_of(P), tl.fps
    views = dict(switches or [])
    if not camera_full(P, set(views.values()) or (None,)):
        return [None] * n, [f"punch at {at:g} s: refused, no clip of this video shows the camera full canvas"
                            for at in items or []], []
    full = lambda f: camera_full(P, (views[max(g for g in views if g <= f)] if views else None,))
    lines, asked = [], {}
    for at in items or []:
        j = jcut.nearest_join(tl.plan, at)
        if j is None: lines.append(f"punch at {at:g} s: refused, no join within {jcut.JOIN_WITHIN:g} s")
        elif j in asked: lines.append(f"punch at {at:g} s: refused, join {j} already has the item at {asked[j]:g} s")
        else: asked[j] = at
    found, joins = transitions.at(tl, cues), tl.joins()
    short = [q < round(MIN_PIECE * fps) for q in tl.frames]
    allowed = [{zoomed[i]} if i in zoomed else {1.0, scale} for i in range(n)]
    allowed[0] = allowed[0] if 0 in zoomed else {1.0}
    kinds, why, inside = [], {}, 0
    for J in joins:
        k, f = J.n, round(J.camera * fps)
        if not (full(f - 1) and full(f)):  # not inside a camera-full stretch: the next one opens at 1x
            if full(f - 1) or full(f): why[k] = "the view change already hides the jump"
            if k in asked: lines.append(f"punch at {asked[k]:g} s: refused, join {k} is not inside a camera-full stretch")
            if k + 1 not in zoomed: allowed[k + 1] = {1.0}
            kinds.append("free"); continue
        inside += 1
        z = {k, k + 1} & set(zoomed)
        others = transitions.names([g for g in found.get(k, ()) if g[0] != "zoom"])  # zoom: `zoomed`, above
        if z:
            if k in asked: lines.append(f"punch at {asked[k]:g} s: refused, join {k} is on the author's zoom (edit.json "
                                        "\"zoom\"), whose change of framing stays")
            if len(z) == 2 and abs(zoomed[k] - zoomed[k + 1]) < EPS:
                why[k] = f"both pieces keep the author's zoom ({zoomed[k]:g}x)"; kinds.append("free")
            else:
                why[k] = "the author's zoom already hides the jump"; kinds.append("differ")
            continue
        if others: why[k] = f"the {others} already hides the jump"
        elif k in asked: why[k] = f"edit.json \"punch\" at {asked[k]:g} s"
        elif short[k] or short[k + 1]:
            i = k if short[k] else k + 1
            why[k] = f"piece {i} lasts {tl.frames[i] / fps:.2f} s, under {MIN_PIECE:g} s (framing changes that close read as a glitch)"
        kinds.append("same" if k in why else "flip")
    out = pick_scales(allowed, kinds)
    punched = []
    for J, kind in zip(joins, kinds):
        k = J.n
        where = f"{J.sound:.2f} s (join {k})"
        if kind == "flip" and abs(out[k] - out[k + 1]) > EPS: punched.append(k)
        elif kind == "flip":
            lines.append(f"{where}: no punch-in, no scale fits it and the joins around it (a stretch opens at 1x, the "
                         "author's zoom changes on its joins, a hidden join keeps its scale)")
        elif k in why: lines.append(f"{where}: no punch-in, {why[k]}")
    out = [None if i in zoomed else s for i, s in enumerate(out)]
    if inside: lines.insert(0, f"punch-in: {len(punched)} of {inside} camera joins alternate 1x / {scale:g}x")
    return out, lines, punched


def punched(record, tl):
    """render.py's punch.json (its dict) -> the joins of timeline tl the render punched. A join whose time moved
    since (another plan) is not counted: that render is stale, and postaudio.py refuses its duration."""
    js = tl.joins()
    return {j["n"] for j in record.get("joins", [])
            if 0 <= j["n"] < len(js) and abs(js[j["n"]].sound - j["t"]) < 0.5 / tl.fps}
