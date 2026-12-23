"""edit.json "derived": where a derived Short comes from (issue #115). A derived Short is a short video made from one
stretch of an edited long video, with no new recording: videos/<long>-short-<n>/, written by src/vtk/derive.py.

    "derived": {"from": "long-talk", "range": [312.4, 358.1], "pieces": [[312.4, 330.02], [331.5, 358.1]],
                "words": [[1204, 1261], [1263, 1330]], "carried": {"lang": "en"}}

- from: the long video's folder, as its --name takes it (a plain name under videos/, or an absolute folder).
- range: the stretch, recording time (s).
- pieces: the long video's approved pieces inside the range (its plan.json, clipped), in order, recording time. They
  are the cuts the author approved: cuts.py starts from them and runs no automatic cut, because the engine on the
  Short's own crop and frame rate would decide other cuts than the approved ones.
- words: the words the long video says there, as runs of transcript.json's "words": [index of the first, of the last].
  The pieces alone don't tell: the end of a removed word glued to the next one stays in a piece, and captioned it would
  bring back a filler or a stutter the author cut. Nor does a time: the two words of a stutter can start together.
  So a word of the Short's transcript.json can be corrected, but none added or taken out.
- carried: what derive.py copied from the long video's edit.json. derive.py --force compares with it to tell the Short's
  own decisions from the long video's.
Written by derive.py, never by hand. Read by cuts.py (the pieces) and publish.py (the long video to point back to).
Pure: no files.
"""
import math
from typing import NamedTuple

KEYS = ("from", "range", "pieces", "words", "carried")
EPS = 1e-6
BLUR_PAD = 2.0  # s around the range whose blur boxes come along: past it cuts.py lets no "intro" or "outro" go


class DerivedError(ValueError):
    """edit.json "derived" in a form the scripts can't read: the message is for the author."""


class Derived(NamedTuple):
    source: str   # the long video's --name ("from")
    range: tuple  # (a, b) recording time
    pieces: list  # [(s, e)] recording time, in order
    words: list   # [(first, last)] index of each run of kept words
    carried: dict

    def says(self, n):
        """Does the long video keep the transcript's word n?"""
        return any(a <= n <= b for a, b in self.words)


def _span(x):
    return (isinstance(x, (list, tuple)) and len(x) == 2
            and all(isinstance(t, (int, float)) and not isinstance(t, bool) and math.isfinite(t) for t in x)
            and 0 <= x[0] < x[1])


def _run(x):
    return isinstance(x, (list, tuple)) and len(x) == 2 and all(type(n) is int for n in x) and 0 <= x[0] <= x[1]


def parse(edit):
    """edit.json (a dict) -> Derived, or None without the key. DerivedError: other keys than KEYS, a range or
    a piece that is not [start, end] seconds, pieces out of order, overlapping or outside the range."""
    if "derived" not in edit: return None
    d, where = edit["derived"], "\"derived\" in edit.json"
    fix = "derive.py writes it: run it again with --force"
    if not isinstance(d, dict) or set(d) != set(KEYS):
        raise DerivedError(f"{where} must be {{{', '.join(KEYS)}}}, not {d!r} ({fix})")
    if not isinstance(d["from"], str) or not d["from"].strip():
        raise DerivedError(f"{where}: \"from\" must name the long video's folder, not {d['from']!r} ({fix})")
    if not _span(d["range"]):
        raise DerivedError(f"{where}: \"range\" must be [start, end] in recording seconds, not {d['range']!r} ({fix})")
    if not isinstance(d["pieces"], list) or not d["pieces"] or not all(_span(p) for p in d["pieces"]):
        raise DerivedError(f"{where}: \"pieces\" must be a list of [start, end] in recording seconds ({fix})")
    if not isinstance(d["words"], list) or not d["words"] or not all(_run(r) for r in d["words"]):
        raise DerivedError(f"{where}: \"words\" must be a list of [first, last] word indexes ({fix})")
    if not isinstance(d["carried"], dict):
        raise DerivedError(f"{where}: \"carried\" must be an object, not {d['carried']!r} ({fix})")
    (a, b), at = d["range"], d["range"][0]
    for s, e in d["pieces"]:
        if s < at - EPS or e > b + EPS:
            raise DerivedError(f"{where}: piece {s:g}-{e:g} overlaps the one before it or leaves the range "
                               f"{a:g}-{b:g} ({fix})")
        at = e
    return Derived(d["from"], (float(a), float(b)), [(float(s), float(e)) for s, e in d["pieces"]],
                   [tuple(r) for r in d["words"]], d["carried"])
