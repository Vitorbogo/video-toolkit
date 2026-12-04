"""What a caption says, and where a sentence breaks into captions. Runs at cut time (cuts.py) and produces plan.json's
"ev" text and "wt"; how a caption looks (drawn at render time, Pillow) is captions.py.

    fix(text, replace)                                    -> text with edit.json's "replace" applied
    events(words, duration, max_chars, replace, lang_preset, line_chars=None) -> [[t0, t1, text, starts]]

Craft rules:
- A replace key matches only as a whole phrase, case-insensitive, even when it starts or ends in punctuation
  ("o quê?", "chat GPT,", ", né"). All keys apply in one pass, longest first, so a key never matches text another
  key produced (no chaining). An empty value deletes the phrase, and the spaces it leaves are tidied.
- A key's words always land in one caption, even across a sentence end ("quê? Ou"), so a fix applies whole or not
  at all. fix() replaces exactly the spans events() refuses to break inside: both read the same matcher.
- A caption fits the screen (_fits): at most max_chars after fixes and, with line_chars, at most captions.LINES lines
  as captions.py wraps it (a third line would go under the slide panel), unless one word or one glued key is longer.
- A sentence breaks where the language allows first (lang.break_cost: never after "short_words", "break_before" or
  "binds_next" words nor before "binds_prev" ones, so "um limite | de memória", "alguma | coisa", "nada quando |
  a IA" don't happen), counting the line break inside each caption too (captions.wrap), even at the price of one
  more caption; then into as few pieces as possible; then balanced, weighed against the natural breaks (after
  punctuation, then before "e", "mas"...), so a caption is never a lone "Bom,". Inside a caption the lines put
  the natural break before balance (captions.wrap): a comma ends a line whenever one can.
- A caption stays at least 1 s on screen, stretching up to the next one; if even that does not reach 1 s, it joins a
  neighbour when the two still fit. A caption a fix leaves empty always joins a neighbour.
"""
import functools, re

from vtk import captions as cap
from vtk import lang as lng

MIN_CAP = 1.0     # a caption stays at least this long on screen, if there is room
JOIN_GAP = 1.0    # a short caption joins a neighbour only when the silence between them is under this


@functools.lru_cache(maxsize=32)
def _pattern(items):
    """replace.items() -> (keys longest first, one regex with a group per key). Cached: the line breaker calls fix()
    once per candidate piece."""
    keys = sorted((k for k, _ in items if k), key=len, reverse=True)
    # whole phrase: no word character glued on a side that is itself a word character. Not \b, and not a
    # lookaround on a punctuation edge: "(?<!\w), né" would refuse the comma right after "Bom"
    alt = "|".join("(" + r"(?<!\w)" * bool(re.match(r"\w", k)) + re.escape(k)
                   + r"(?!\w)" * bool(re.search(r"\w$", k)) + ")" for k in keys)
    return keys, (re.compile(alt, re.I) if keys else None)


def _matches(text, replace):
    """Spans of text that replace keys match: [(start, end, replacement)], in order, never overlapping."""
    keys, pat = _pattern(tuple(replace.items()))
    if pat is None: return []
    return [(m.start(), m.end(), replace[keys[m.lastindex - 1]]) for m in pat.finditer(text)]


def fix(text, replace):
    """text with the replace keys applied, then tidied: spaces a deletion left collapsed, no space before
    punctuation, and a doubled ,;: collapsed ("ocupação," -> "ocupação,," when Parakeet already wrote the comma)."""
    out, at = [], 0
    for a, b, new in _matches(text, replace):
        out += [text[at:a], new]; at = b
    t = re.sub(r" +([.,;:?!])", r"\1", re.sub(r"\s+", " ", "".join(out) + text[at:])).strip()
    return re.sub(r"([,;:])\1+", r"\1", t)


def events(words, duration, max_chars, replace, lang_preset, line_chars=None):
    """Kept words [(t0, t1, word)] in the time of the cut video -> [[t0, t1, text, starts]], with starts = start of
    each word of the caption (plan.json's "wt", to highlight the spoken word). Breaks at sentence ends, then into
    balanced pieces (_break_sentence); a caption shorter than MIN_CAP stretches up to the next one, or joins a
    neighbour."""
    groups, cur, glued = [], [], _glued(words, replace)
    for i, w in enumerate(words):
        cur.append(w)
        if w[2].endswith((".", "?", "!")) and i not in glued:
            groups += _break_sentence(cur, max_chars, replace, lang_preset, line_chars); cur = []
    if cur: groups += _break_sentence(cur, max_chars, replace, lang_preset, line_chars)

    def nxt(k): return groups[k + 1][0][0] if k + 1 < len(groups) else duration  # next caption's start
    k = 0
    while k < len(groups):
        g = groups[k]
        empty = not _text(g, replace)  # a fix deleted all of it: it joins a neighbour whatever the gap
        if empty or nxt(k) - g[0][0] < MIN_CAP:  # not 1 s even stretched
            if k and (empty or g[0][0] - groups[k - 1][-1][1] < JOIN_GAP
                      and _fits(_text(groups[k - 1] + g, replace), max_chars, line_chars)):
                groups[k - 1:k + 1] = [groups[k - 1] + g]; k -= 1; continue
            if k + 1 < len(groups) and (empty or nxt(k) - g[-1][1] < JOIN_GAP
                                        and _fits(_text(g + groups[k + 1], replace), max_chars, line_chars)):
                groups[k:k + 2] = [g + groups[k + 1]]; continue
        k += 1
    return [[g[0][0], max(g[-1][1], min(g[0][0] + MIN_CAP, nxt(k))), _text(g, replace), [w[0] for w in g]]
            for k, g in enumerate(groups)]


def _fits(text, max_chars, line_chars=None):
    """A caption fits the screen: up to max_chars and, with line_chars, at most captions.LINES wrapped lines."""
    return len(text) <= max_chars and (not line_chars or cap.fits(text, line_chars))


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


def _break_sentence(ws, max_chars, replace, lang_preset, line_chars=None):
    """Sentence -> pieces, never inside a matched replace key, chosen in this order: all fit (_fits); fewest breaks
    lang.break_cost forbids, between captions and between the lines inside each (captions.wrap); fewest pieces;
    then balance weighed against the natural breaks (a comma is worth a quarter of max_chars squared: enough to
    move a break, not to leave "Bom," alone on screen)."""
    glued = _glued(ws, replace)

    def cost(i, j):
        if j < len(ws) and j - 1 in glued: return None
        text = _text(ws[i:j], replace)
        atomic = all(k in glued for k in range(i, j - 1))  # one word or one glued key: can't break further
        fits = _fits(text, max_chars, line_chars)
        b = lng.break_cost(ws[j - 1][2], ws[j][2], lang_preset) if j < len(ws) else 0.0
        inner = cap.forbidden_breaks(cap.wrap(text, line_chars, lang_preset), lang_preset) if line_chars and fits else 0
        # a forbidden break between captions counts double: one inside a caption is still read in one go
        return int(not fits and not atomic), 2 * int(b >= lng.NEVER) + inner, 1, len(text) ** 2 + b * max_chars ** 2 / 4
    return [ws[i:j] for i, j in cap.split(len(ws), cost)]
