"""One transition per join: the single check of that craft rule (issue #12), for cuts.py (through jcut.py) and
sfx.py check.

A join is plan[n] | plan[n+1]. Its transitions, in final time (src/vtk/timeline.py, the render's own times):
  - "zoom":   the zoom ("z") changes across the join (a punch-in or punch-out);
  - "J-cut":  "j" on plan[n+1] with a positive lead (voice before picture, jcut.py);
  - "L-cut":  "j" with a negative lead (picture before voice);
  - "whoosh": a whoosh in sfx.json on the join's span, PAD s of slack each side;
  - "punch-in": render.py's punch-in changed the framing there (src/vtk/punch.py). Not in the plan: only when the
    caller passes the joins a render punched (its punch.json, punch.punched).
The join's span runs from the sound cut to the picture cut (one point without a J/L-cut).

Craft rule (true for any author): one transition per join. Two devices
on one cut compete for the same moment and the edit shows.

A new transition type = one entry in ON_PLAN (read from the two pieces) or ON_CUES (read from an sfx.json cue).
"""

import re

PAD = 0.5  # s around a join's span where a whoosh counts as on it


def lead(B):
    """Picture lead of the split edit into piece B (s): > 0 J-cut, < 0 L-cut, 0 none."""
    j = B.get("j")
    return float(j[0]) if j else 0.0


# name -> test on the two pieces of the join (A, B), in the order they are reported
ON_PLAN = {
    "zoom": lambda A, B: A.get("z", 1) != B.get("z", 1),
    "J-cut": lambda A, B: lead(B) > 0,
    "L-cut": lambda A, B: lead(B) < 0,
}
# name -> test on one sfx.json cue
ON_CUES = {
    "whoosh": lambda c: str(c.get("sound", "")).startswith("whoosh"),
}


def spans(tl):
    """timeline.Timeline -> [(n, a, b)]: final-time span of each join, from the sound cut to the picture cut,
    whichever comes first."""
    return [(j.n, round(min(j.sound, j.picture), 3), round(max(j.sound, j.picture), 3)) for j in tl.joins()]


def at(tl, cues=(), punched=()):
    """timeline.Timeline -> {n: [(name, cue index or None)]}: the transitions at each join (joins with none left
    out). punched: the joins a render punched in."""
    out = {}
    for n, a, b in spans(tl):
        A, B = tl.plan[n], tl.plan[n + 1]
        got = [(k, None) for k, test in ON_PLAN.items() if test(A, B)] + [("punch-in", None)] * (n in punched)
        got += [(k, i) for i, c in enumerate(cues) for k, test in ON_CUES.items()
                if test(c) and isinstance(c.get("t"), (int, float)) and a - PAD <= c["t"] <= b + PAD]
        if got: out[n] = got
    return out


def conflicts(tl, cues=(), punched=()):
    """timeline.Timeline -> [(n, a, b, [(name, cue index or None)])]: the joins with more than one kind of
    transition (empty = ok). The same kind twice (two whooshes on one join) is not a second device: sfx.py's
    MIN_GAP_S check reports it. punched: as at()."""
    found = at(tl, cues, punched)
    return [(n, a, b, found[n]) for n, a, b in spans(tl) if len({k for k, _ in found.get(n, ())}) > 1]


def article(text):
    """"L-cut and zoom" -> "an L-cut and zoom": "an" before a vowel sound (a vowel, or a letter read by name with one:
    F, H, L, M, N, R, S, X before a hyphen)."""
    return ("an " if re.match(r"[aeiouAEIOU]|[AEFHILMNORSX]-", text) else "a ") + text


def names(got):
    """[(name, i)] -> "zoom and J-cut"."""
    ks = [k for k, _ in got]
    return ", ".join(ks[:-1]) + " and " + ks[-1] if len(ks) > 1 else "".join(ks)
