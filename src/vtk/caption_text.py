"""What a caption says, and where a sentence breaks into captions. Runs at cut time (cuts.py) and produces plan.json's
"ev" text and "wt"; how a caption looks (drawn at render time, Pillow) is captions.py.

    fix(text, replace)                                    -> text with edit.json's "replace" applied
    events(words, duration, max_chars, replace, lang_preset) -> [[t0, t1, text, starts]]

Craft rules:
- A replace key matches only as a whole phrase, case-insensitive, even when it starts or ends in punctuation
  ("o quê?", "chat GPT,"). All keys apply in one pass, longest first, so a key never matches text another key
  produced (no chaining).
- A key's words always land in one caption, even across a sentence end ("quê? Ou"), so a fix applies whole or
  not at all. fix() replaces exactly the spans
  events() refuses to break inside: both read the same matcher.
- A caption is at most max_chars after fixes, unless one word or one glued key is longer. A sentence breaks into as
  few pieces as possible, balanced (no orphan word), avoiding a break after a short word and preferring one after a
  comma or before "and", "but"... (the language preset's "short_words" and "break_before").
- A caption stays at least 1 s on screen, stretching up to the next one; if even that does not reach 1 s, it joins a
  neighbour when the two fit in max_chars.
"""
import re

from vtk import lang as lng

MIN_CAP = 1.0     # a caption stays at least this long on screen, if there is room
JOIN_GAP = 1.0    # a short caption joins a neighbour only when the silence between them is under this


def _matches(text, replace):
    """Spans of text that replace keys match: [(start, end, replacement)], in order, never overlapping."""
    keys = sorted((k for k in replace if k), key=len, reverse=True)
    if not keys: return []
    alt = "|".join(f"({re.escape(k)})" for k in keys)  # one group per key: lastindex says which one matched
    # not \b: it fails on keys that start or end in punctuation
    pat = re.compile(rf"(?<!\w)(?:{alt})(?!\w)", re.I)
    return [(m.start(), m.end(), replace[keys[m.lastindex - 1]]) for m in pat.finditer(text)]


def fix(text, replace):
    """text with the replace keys applied, then a doubled ,;: collapsed ("ocupação," -> "ocupação,," when Parakeet
    already wrote the comma)."""
    out, at = [], 0
    for a, b, new in _matches(text, replace):
        out += [text[at:a], new]; at = b
    return re.sub(r"([,;:])\1+", r"\1", "".join(out) + text[at:])


def events(words, duration, max_chars, replace, lang_preset):
    """Kept words [(t0, t1, word)] in the time of the cut video -> [[t0, t1, text, starts]], with starts = start of
    each word of the caption (plan.json's "wt", to highlight the spoken word). Breaks at sentence ends, then into
    balanced pieces (_break_sentence); a caption shorter than MIN_CAP stretches up to the next one, or joins a
    neighbour."""
    groups, cur, glued = [], [], _glued(words, replace)
    for i, w in enumerate(words):
        cur.append(w)
        if w[2][-1:] in ".?!" and i not in glued: groups += _break_sentence(cur, max_chars, replace, lang_preset); cur = []
    if cur: groups += _break_sentence(cur, max_chars, replace, lang_preset)

    def nxt(k): return groups[k + 1][0][0] if k + 1 < len(groups) else duration  # next caption's start
    k = 0
    while k < len(groups):
        g = groups[k]
        if nxt(k) - g[0][0] < MIN_CAP:  # not 1 s even stretched
            if k and g[0][0] - groups[k - 1][-1][1] < JOIN_GAP and len(_text(groups[k - 1] + g, replace)) <= max_chars:
                groups[k - 1:k + 1] = [groups[k - 1] + g]; k -= 1; continue
            if k + 1 < len(groups) and nxt(k) - g[-1][1] < JOIN_GAP and len(_text(g + groups[k + 1], replace)) <= max_chars:
                groups[k:k + 2] = [g + groups[k + 1]]; continue
        k += 1
    return [[g[0][0], max(g[-1][1], min(g[0][0] + MIN_CAP, nxt(k))), _text(g, replace), [w[0] for w in g]]
            for k, g in enumerate(groups)]


def _text(ws, replace):
    """A caption's words [(t0, t1, word)] -> its fixed text."""
    return fix(" ".join(w[2] for w in ws), replace)


def _glued(ws, replace):
    """Indexes k where word k and word k + 1 are inside one matched replace key: no caption may end at k."""
    raw, pos = "", []
    for w in ws:
        pos.append(len(raw) + bool(raw)); raw += " " * bool(raw) + w[2]
    glued = set()
    for a, b, _ in _matches(raw, replace):
        glued |= set([k for k, p in enumerate(pos) if p < b and p + len(ws[k][2]) > a][:-1])
    return glued


def _break_sentence(ws, max_chars, replace, lang_preset):
    """Sentence -> pieces of up to max_chars: as few as possible, balanced, never inside a matched replace key."""
    glued = _glued(ws, replace)
    penalty = max_chars ** 2 / 12
    best = [(0, 0, 0.0, None)] + [None] * len(ws)  # (pieces too long, pieces, cost, start)
    for j in range(1, len(ws) + 1):
        if j < len(ws) and j - 1 in glued: continue
        for i in range(j):
            if best[i] is None: continue
            n = len(_text(ws[i:j], replace))
            c = n * n
            if j < len(ws):
                last = ws[j - 1][2]
                c += (penalty * (lng.clean(last) in lang_preset["short_words"]) - penalty * (last[-1:] in ",;:")
                      - penalty / 2 * (lng.clean(ws[j][2]) in lang_preset["break_before"]))
            cand = (best[i][0] + (n > max_chars and j - i > 1), best[i][1] + 1, best[i][2] + c, i)
            if best[j] is None or cand[:3] < best[j][:3]: best[j] = cand
    out, j = [], len(ws)
    while j: out.insert(0, ws[best[j][3]:j]); j = best[j][3]
    return out
