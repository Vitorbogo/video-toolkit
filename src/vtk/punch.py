"""Punch-in (#109): inside a camera-full stretch the camera's framing alternates at each join, so a jump cut reads as
an edit. render.py draws it (from level 2: levels.STEPS "punch"); this module only decides the scale of each piece.

Camera-full: the camera fills the canvas. Everywhere on a camera-only preset ("layout": {"slide": null}), and where
the view is "camera" on a preset with views (src/vtk/shots.py). The vertical screen + camera presets and the "pip"
and "screen" views have none: the camera is a box over the screen there, or not drawn.

Craft rules:
- A hard cut between two pieces of one unchanged framing is a jump cut: the face jumps in place and reads as a
  glitch. A change of framing at the cut makes it read as an edit. So at each join inside a camera-full stretch the
  camera's scale alternates between 1.0 and the preset's "punch" "scale" (SCALE without one), grown from the eye line
  like every zoom (render.zoom_crop); a stretch opens at 1.0.
- One transition per join (src/vtk/transitions.py): a join that already hides the jump gets no punch-in and keeps the
  scale before it (the alternation goes on after it). That is a J-cut or an L-cut, a whoosh in sfx.json
  (transitions.at), a zoom in the plan on either piece ("z": edit.json "zoom" or cuts.py --zoom; the author's zoom
  wins, that piece keeps its own), and a view change (the camera is full on one side of the picture switch only).

edit.json "punch" (render.py reads it; left out: on):
  false                               no punch-in in this video
  [{"at": 41.2, "scale": 1.0}, ...]   the scale after the join nearest "at" (recording time, within jcut.JOIN_WITHIN
                                      s), 1.0 to MAX_SCALE; the alternation goes on from it. Refused, with the reason in
                                      render.py's report: a scale that would add a change of framing to a skipped join,
                                      an item with no join near or on a join outside a camera-full stretch, a second
                                      item on one join.
check() refuses a bad form (PunchError). Pure: no ffmpeg, no files.
"""
from vtk import jcut, preset, transitions

SCALE = 1.15     # the punch-in's scale when the preset has none: a visible change of framing, under MAX_SCALE
MAX_SCALE = 1.2  # render.MAX_ZOOM: above it the zoom is too noticeable
ITEM_KEYS = ("at", "scale")


class PunchError(ValueError):
    """An edit.json "punch" or a preset "punch" block render.py can't use: the message is for the author."""


def number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def check(spec):
    """edit.json's "punch" -> None (left out: on), False (off) or [(at, scale)]. Raises PunchError."""
    if spec is None or spec is False: return spec
    if not isinstance(spec, list):
        raise PunchError(f"\"punch\" in edit.json is false or a list of {{\"at\", \"scale\"}}, not {spec!r}")
    out = []
    for it in spec:
        if not isinstance(it, dict) or set(it) != set(ITEM_KEYS) or not all(number(it[k]) for k in ITEM_KEYS):
            raise PunchError(f"\"punch\" item {it!r}: expected {{\"at\": <recording s>, \"scale\": <1.0 to {MAX_SCALE:g}>}}")
        if not 1.0 <= it["scale"] <= MAX_SCALE:
            raise PunchError(f"\"punch\" item {it!r}: scale from 1.0 (no punch-in) to {MAX_SCALE:g}")
        out.append((float(it["at"]), float(it["scale"])))
    return out


def scale_of(P):
    """The preset's punch-in scale ("punch": {"scale"}), SCALE without one. Raises PunchError."""
    s = (P.get("punch") or {}).get("scale", SCALE)
    if not number(s) or not 1.0 < s <= MAX_SCALE:
        raise PunchError(f"the preset's \"punch\" \"scale\" is above 1.0 and at most {MAX_SCALE:g}, not {s!r}")
    return float(s)


def camera_full(P, used=None):
    """Does any clip show the camera full canvas? used: the views the clips show (None: a preset without views)."""
    return not preset.has_slide(P) or bool(used and "camera" in used)


def zoomed(plan):
    """Indices of the pieces with a zoom in the plan ("z" > 1): they keep it, and no punch-in touches them."""
    return {i for i, c in enumerate(plan) if float(c.get("z", 1)) > 1.001}


def scales(tl, P, switches=None, spec=None, zoomed=frozenset(), cues=()):
    """The punch-in of timeline.Timeline tl with preset P -> (scales, lines). scales: per piece, the scale its
    camera-full picture is drawn at (None: no punch-in on it, its own zoom stays: a piece in `zoomed`, or every piece
    when no clip is camera-full or spec is False). lines: for render.py's report. switches: shots.switches' [(frame,
    view)] (None: a preset without views). spec: edit.json's "punch". cues: sfx.json's, for the whooshes. Raises
    PunchError."""
    items, n = check(spec), len(tl.plan)
    if items is False: return [None] * n, ["punch-in: off (edit.json \"punch\": false)"]
    scale, fps = scale_of(P), tl.fps
    views = dict(switches or [])
    view = lambda f: views[max(g for g in views if g <= f)]
    full = (lambda f: True) if not preset.has_slide(P) else (lambda f: bool(switches) and view(f) == "camera")
    lines, asked = [], {}
    for at, s in items or []:
        j = jcut.nearest_join(tl.plan, at)
        if j is None: lines.append(f"punch at {at:g} s: refused, no join within {jcut.JOIN_WITHIN:g} s")
        elif j in asked: lines.append(f"punch at {at:g} s: refused, join {j} already has the item at {asked[j][0]:g} s")
        else: asked[j] = (at, s)
    found = transitions.at(tl, cues)
    out, z, inside, moved = [1.0] * n, 1.0, 0, 0
    for J in tl.joins():
        k, f = J.n, round(J.camera * fps)
        where = f"{J.sound:.2f} s (join {k})"
        want = asked.get(k)
        if not (full(f - 1) and full(f)):  # not inside a camera-full stretch: the next one opens at 1x
            if full(f - 1) or full(f): lines.append(f"{where}: no punch-in, the view change already hides the jump")
            if want: lines.append(f"punch at {want[0]:g} s: refused, join {k} is not inside a camera-full stretch")
            z = out[k + 1] = 1.0
            continue
        inside += 1
        others = transitions.names([g for g in found.get(k, ()) if g[0] != "zoom"])  # zoom: `zoomed`, below
        why = ("a zoom in the plan (the author's)" if {k, k + 1} & set(zoomed) else others and "the " + others)
        if why:
            lines.append(f"{where}: no punch-in, {why} already hides the jump")
            if want and want[1] != z:
                lines.append(f"punch at {want[0]:g} s: refused, {want[1]:g}x on join {k} would add a change of framing "
                             f"to {why} (one transition per join)")
        else:
            moved += 1
            if want: z = want[1]; lines.append(f"{where}: {z:g}x, from edit.json \"punch\"")
            else: z = scale if z == 1.0 else 1.0
        out[k + 1] = z
    if not camera_full(P, set(views.values()) or None): out = [None] * n
    else: out = [None if i in zoomed else s for i, s in enumerate(out)]
    if inside: lines.insert(0, f"punch-in: {moved} of {inside} camera joins alternate 1x / {scale:g}x")
    return out, lines
