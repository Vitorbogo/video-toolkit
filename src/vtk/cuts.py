#!/usr/bin/env python3
"""Decide the cuts with the engine (src/vtk/engine.py, derived from the dev-video-editing skill, MIT) and write render.py's plan.json.

Usage:
  python3 src/vtk/cuts.py --video RECORDING.mov --name <name>
      [--transcript T] [--edit E] [--preset P] [--zoom [1.1]] [--no-scenes] [--force]
Defaults: --transcript videos/<name>/transcript.json; --edit videos/<name>/edit.json (if it exists);
--preset videos/<name>/preset.json (if it exists) or presets/tiktok-vertical.json (canvas fps, default 30).
Writes videos/<name>/plan.json (draft: captions with Parakeet's text, REVIEW with the author) and
videos/<name>/edit-plan.md (every removal, rebuilt from the final pieces, with its reasons). Does not overwrite
an existing plan.json without --force; with --force the previous one is kept in plan.json.bak.

Spoken language (pt, en): "lang" in edit.json > "lang" in transcript.json > detected from the transcript
words (src/vtk/lang.py). It picks presets/fillers-<lang>.json: fillers, crutch words, retake cues and caption line
breaks.

Times: the recording's picture timeline (pts: what a player shows, what render.py seeks), also when its audio
stream starts later (src/vtk/clock.py). plan.json, edit-plan.md and edit.json are all on it. A transcript.json from
before that clock (no "clock": "pts") was measured on the audio's own samples, ~0.1 s early, and so was the edit.json
written against it: cuts.py refuses it until `src/vtk/clock.py --name <name> --video RECORDING.mov` converts the video
once (otherwise edit-plan.md and edit.json would read different clocks). The conversion moves the edit.json times read
off the transcript or the audio (cut, keep, trim, jcut, lcut, pause, intro, outro); zoom, blur and chapters were read
off the picture and stay.

edit.json (optional; times in seconds in the original recording). The skill's keys (style, pauses, cut, keep,
replace, extra_fillers...) and ours (trim, zoom, blur, lang):
  "cut":  [[a, b, "note"]]  removes the whole words inside the range (warning if it catches none)
  "keep": [[a, b, "note"]]  keeps the words in the range (wins over the automatic cuts; note optional)
  "replace": {"chat GPT": "ChatGPT"}  applied to each caption's text (keys may have more than one word)
  "trim": [[a, b, "note"]]  removes the raw range, with or without words (warning if it cuts part of a kept word)
  "zoom": [[t, z]]          "z" on the piece that contains time t (max 1.2; z <= 1 removes the zoom)
  "blur": [[t0, t1, x, y, w, h, "note"]]  blur box; x/y/w/h in pixels of the original recording
  "lang": "en"              spoken language, when detection gets it wrong or can't tell
  "soft_retake_cues": ["refazendo"]  a retake cue the preset lacks (cuts only when the restart is confirmed;
                            "retake_cues" cut even without one). See engine.cue_retakes
  "intro": 6.2              the video opens at this time, raw (an opening without speech the engine would drop,
                            e.g. the author sitting down); only moves the first piece's start earlier
  "outro": 65.6             the video ends at this time, raw (speech the transcript missed, a closing beat);
                            only moves the last piece's end later
  "jcut": [[t, 0.25, "both", "note"]]  J-cut at the join nearest t: the next piece's voice starts 0.25 s (voice
                            before picture, from its first word) before its picture. Area "both", "slide" (only the
                            slide/screen waits) or "camera" (only the camera waits). Length and area are optional:
                            left out, src/vtk/jcut.py picks them per join (0.25 at a sentence end, 0.6 at a topic
                            change; camera only when the slide changes and the next words point at it). Checked
                            against its craft rules (silent gap, mouth closed, enough footage, one transition per
                            join: skipped where the zoom changes, src/vtk/transitions.py): shortened or skipped, the
                            reason in edit-plan.md. Joins that could take one are listed there with that choice.
  "pause": [[t, 1.2, "note"]]  hold the pause between the kept words nearest t (within 2 s): heard for 1.2 s (word
                            end to word start, on the frame) instead of the style's beat. Length optional: the natural
                            pause, up to 1.5 s. Never past the real silence (kept whole, with a warning); refused when
                            words were removed inside it or it has a sound at speech level (a word the transcript
                            missed), or kept whole over black frames or a shot change. Listed
                            under "Pauses kept" in edit-plan.md. See src/vtk/pauses.py
  "lcut": [[t, 0.25, "both", "note"]]  L-cut at the join nearest t, the J-cut's mirror: the next piece's picture
                            comes in under the last 0.25 s of the previous piece's voice (V measured to its last word),
                            showing raw footage from before the next piece. Same form, defaults (area "both") and length
                            choice as "jcut"; same checks, on the footage before the next piece: silent gap, sentence
                            end, mouth closed until the next piece starts (it often opens just before speaking: then the
                            L-cut is refused), the piece before keeps 1.5 s of its own picture, one transition per join
                            (a join asked for both a J-cut and an L-cut takes neither: keep one). Candidates in
                            edit-plan.md as for "jcut".
A short hesitation inside a sentence is not cut when the cut would leave a piece under 1.5 s or a visible face jump
(craft rule, src/vtk/pauses.py): the pause stays whole, listed under "Pauses kept" in edit-plan.md; not when a sound
at speech level is in it (a stutter the transcript missed: the warning says so). A "trim" over it wins. Such a
sound still heard in a kept pause is listed under "Sound in kept pauses" in edit-plan.md, for review (pauses.stray).
Every manual decision goes in edit.json: --force rebuilds plan.json without losing anything (a repeated caption
fix goes in "replace"). The language's fillers and retake cues (presets/fillers-<lang>.json) always apply;
edit.json's add to them.
Automatic zoom is optional and OFF: use --zoom only when the jump cuts feel abrupt. With it, the skill's rule
(alternate zoom/no zoom at cuts of 1 s or more, or after 4 s on the same framing) sets "z" on the pieces; edit.json's
"zoom" goes on top.

plan.json: [{"s", "e", "ev": [[x0, x1, "text"]], "wt": [[start of each word]], "z"?, "blur"?: [[t0, t1, x, y, w, h]],
"j"?: [lead, area]}]; s/e on the frame, ev and blur relative to s (blur may start before 0 on an L-cut's borrowed
footage). "j" = J-cut (lead > 0) or L-cut (lead < 0) into this piece (render.py).
"""
import argparse, json, math, os, re, shutil, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import captions as cap
from vtk import clock
from vtk import engine as ev
from vtk import jcut
from vtk import lang as lng
from vtk import pauses
from vtk import preset
from vtk import transitions

PRE_ROLL = 0.10   # same as the skill's PRE_ROLL: a piece never opens less than this before a word
TAIL = 0.03       # slack after a word (the skill's, when there is no audio measurement)
MIN_GAP = 0.12    # a cut shorter than this is a pointless jump cut (same limit as the skill)
MIN_PIECE = 0.4   # a piece shorter than this flickers (same limit as the skill)
MIN_ROW = 0.05    # a removal shorter than this is no edit-plan.md row (it would show as "0.0 s")
MIN_CAP = 1.0     # a caption stays at least this long on screen, if there is room
MAX_ZOOM = 1.2
REASONS = {"cut": "cut by hand", "short": "short piece"}  # engine reason -> edit-plan.md (others as they are)


def fr(t, fps, how=round):
    """Time on the frame (round, math.floor or math.ceil), without floating point noise."""
    return how(round(t * fps, 6)) / fps


def inside(w, a, b):
    """Same rule as the skill's 'cut'/'keep': whole word inside the range, with 20 ms of slack."""
    return w["start"] >= a - 0.02 and w["end"] <= b + 0.02


def overlap(x, y, w):
    """How much of word w falls in [x, y] (negative if none)."""
    return min(y, w["end"]) - max(x, w["start"])


def kept_words(words, reason):
    return [w for w, r in zip(words, reason) if r is None]


def exclude(words, reason, spans, fps):
    """Remove the sound of the removed words from the pieces. The skill leaves part of the pause (a 'breath') and,
    when the removed word sits in that pause, a bit of it stays audible. The cut goes from the frame before the word
    to the frame after (a short word takes some of the pause with it, up to 0.12 s), without entering the previous
    kept word's tail nor the next one's pre-roll; leftover without speech shorter than 0.4 s goes too. If the cut
    would leave a jump cut < 0.12 s or a piece with speech < 0.4 s, it doesn't cut and the word comes back
    (reason None), so captions and audio match."""
    for i, w in enumerate(words):
        if reason[i] is None or not any(overlap(s, e, w) > 0 for s, e in spans): continue
        kept = kept_words(words, reason)
        has_speech = lambda x, y: any(overlap(x, y, k) > 0.01 for k in kept)
        prv = [k["end"] for k in kept if k["end"] <= w["start"]]
        nxt = [k["start"] for k in kept if k["start"] >= w["end"]]
        lo = fr(max(prv) + TAIL, fps, math.ceil) if prv else 0.0
        hi = fr(min(nxt) - PRE_ROLL, fps, math.floor) if nxt else math.inf
        a, b = max(lo, fr(w["start"], fps, math.floor)), min(hi, fr(w["end"], fps, math.ceil))
        if b - a < MIN_GAP: b = min(hi, fr(a + MIN_GAP, fps, math.ceil))  # short word: takes the pause with it
        if b - a < MIN_GAP: a = max(lo, fr(b - MIN_GAP, fps, math.floor))
        out, ok = [], b - a >= MIN_GAP
        for s, e in (spans if ok else ()):
            if e <= a or s >= b: out.append((s, e)); continue
            for x, y in ((s, a), (b, e)):
                if y <= x or (y - x < MIN_PIECE and not has_speech(x, y)): continue
                ok = ok and y - x >= MIN_PIECE
                out.append((x, y))
        holes = set(zip([e for _, e in spans], [s for s, _ in spans[1:]]))
        if ok and all(q - p >= MIN_GAP or (p, q) in holes for (_, p), (q, _) in zip(out, out[1:])):
            spans = out
        elif sum(max(0, overlap(s, e, w)) for s, e in spans) > (w["end"] - w["start"]) / 2:
            reason[i] = None
    return spans


def trim(words, reason, spans, ranges, fps, warnings):
    """edit.json's 'trim': removes the raw range from the pieces (on the nearest frame)."""
    for it in ranges:
        a, b = fr(float(it[0]), fps), fr(float(it[1]), fps)
        for w, r in zip(words, reason):
            if r is None and overlap(a, b, w) > 0:
                warnings.append(f"trim {a:.2f}-{b:.2f} cuts part of \"{w['w']}\" ({w['start']:.2f}-{w['end']:.2f}), a kept word")
        spans = [(x, y) for s, e in spans for x, y in (((s, e),) if e <= a or s >= b else ((s, a), (b, e))) if y > x]
    return spans


def finish(words, reason, spans, fps, total, warnings):
    """Edges on the frame: the start moves up to after the previous kept word, the end down to before the next one;
    touching pieces become one; a piece < 0.4 s goes (with a warning, if it had speech)."""
    kept = kept_words(words, reason)
    out = []
    for s, e in sorted(spans):
        s2, e2 = max(0.0, fr(s, fps)), min(fr(e, fps), fr(total, fps, math.floor))
        if s2 < s and any(s2 < k["end"] <= s for k in kept): s2 = fr(s, fps, math.ceil)
        if e2 > e and any(e <= k["start"] < e2 for k in kept): e2 = fr(e, fps, math.floor)
        if out and s2 <= out[-1][1] + 1e-6: out[-1] = (out[-1][0], max(out[-1][1], e2))
        elif e2 > s2: out.append((s2, e2))
    final = []
    for s, e in out:
        if e - s >= MIN_PIECE - 1e-6: final.append((round(s, 6), round(e, 6))); continue
        ws = [k for k in kept if overlap(s, e, k) > 0.01]
        if ws:
            warnings.append(f"piece {s:.2f}-{e:.2f} shorter than {MIN_PIECE} s removed, and with it \"{' '.join(k['w'] for k in ws)}\"")
            for k in ws: reason[words.index(k)] = "short"
    return final


def removals(words, reason, spans, total, trims=(), fps=30.0):
    """Removals from the final pieces (opening, gaps, end): (start, end, reasons, words).
    Reasons = those of the removed words inside, "trim" if an edit.json trim covers the gap, and "silence" when most
    of it has no word. A gap under MIN_ROW (or one frame) is no row: it shows as "0.0 s" and there is nothing to
    review (an opening of one frame; a gap between pieces is at least MIN_GAP)."""
    b = [0.0] + [t for s, e in spans for t in (s, e)] + [total]
    out = []
    for x, y in zip(b[::2], b[1::2]):
        if y - x < max(MIN_ROW, 1 / fps) - 1e-6: continue
        ins = [(w, r) for w, r in zip(words, reason) if x <= (w["start"] + w["end"]) / 2 < y]
        why = {REASONS.get(r.split(":")[0], r.split(":")[0]) for _, r in ins if r}
        if any(min(y, float(t[1])) - max(x, float(t[0])) > 0.01 for t in trims): why.add("trim")
        why = sorted(why)
        if sum(max(0, overlap(x, y, w)) for w, _ in ins) < (y - x) / 2 or not why: why.append("silence")
        out.append((x, y, ", ".join(why), " ".join(w["w"] for w, r in ins if r)))
    return out


def caption_text(ws, rep):
    t = ev.apply_replace(" ".join(w[2] for w in ws), rep)
    return re.sub(r"([,;:])\1+", r"\1", t)  # "ocupação" -> "ocupação," when Parakeet already added the comma


def fits(text, max_chars, line_chars=None):
    """A caption event fits the screen: up to max_chars and, with line_chars, at most captions.LINES lines of it
    (captions.py wraps at the preset's max_chars_per_line; a third line would go under the slide panel)."""
    return len(text) <= max_chars and (not line_chars or cap.fits(text, line_chars))


def split_lines(ws, max_chars, rep, lp, line_chars=None):
    """Sentence -> pieces that fit (fits()): as few as possible, balanced (no orphan word). Avoids breaking after a
    short word (lp["short_words"]), prefers after a comma or before "and", "but"... (lp["break_before"]); never
    breaks inside a replace key ("chat GPT")."""
    raw, pos = "", []
    for w in ws:
        pos.append(len(raw) + bool(raw)); raw += " " * bool(raw) + w[2]
    glued = set()
    for a in rep:
        for m in ev.key_pattern(a).finditer(raw):
            glued |= set([k for k, p in enumerate(pos) if p < m.end() and p + len(ws[k][2]) > m.start()][:-1])
    penalty = max_chars ** 2 / 12
    best = [(0, 0, 0.0, None)] + [None] * len(ws)  # (pieces too long, pieces, cost, start)
    for j in range(1, len(ws) + 1):
        if j < len(ws) and j - 1 in glued: continue
        for i in range(j):
            if best[i] is None: continue
            text = caption_text(ws[i:j], rep)
            n = len(text)
            c = n * n
            if j < len(ws):
                last = ws[j - 1][2]
                c += (penalty * (ev.clean(last) in lp["short_words"]) - penalty * (last[-1:] in ",;:")
                      - penalty / 2 * (ev.clean(ws[j][2]) in lp["break_before"]))
            cand = (best[i][0] + (not fits(text, max_chars, line_chars) and j - i > 1), best[i][1] + 1, best[i][2] + c, i)
            if best[j] is None or cand[:3] < best[j][:3]: best[j] = cand
    out, j = [], len(ws)
    while j: out.insert(0, ws[best[j][3]:j]); j = best[j][3]
    return out


def captions(ws, d, max_chars, rep, lp, line_chars=None):
    """Kept words [(t0, t1, word)] in the time of the cut video (d = duration) -> [[t0, t1, text, starts]],
    with starts = start of each word of the caption (plan.json's "wt", to highlight the spoken word).
    Breaks at sentences, in balanced pieces that fit (fits()); each caption stays at least 1 s on screen, stretching
    up to the next; if even that doesn't reach 1 s, it joins a neighbour when the two still fit."""
    groups, cur = [], []
    for w in ws:
        cur.append(w)
        if w[2][-1:] in ".?!": groups += split_lines(cur, max_chars, rep, lp, line_chars); cur = []
    if cur: groups += split_lines(cur, max_chars, rep, lp, line_chars)
    ok = lambda g: fits(caption_text(g, rep), max_chars, line_chars)
    k = 0
    while k < len(groups):
        g = groups[k]
        if (groups[k + 1][0][0] if k + 1 < len(groups) else d) - g[0][0] < MIN_CAP:  # not 1 s even stretched
            if k and g[0][0] - groups[k - 1][-1][1] < 1.0 and ok(groups[k - 1] + g):
                groups[k - 1:k + 1] = [groups[k - 1] + g]; k -= 1; continue
            if k + 1 < len(groups) and groups[k + 1][0][0] - g[-1][1] < 1.0 and ok(g + groups[k + 1]):
                groups[k:k + 2] = [g + groups[k + 1]]; continue
        k += 1
    return [[g[0][0], max(g[-1][1], min(g[0][0] + MIN_CAP, groups[k + 1][0][0] if k + 1 < len(groups) else d)),
             caption_text(g, rep), [w[0] for w in g]] for k, g in enumerate(groups)]


def decide(words, edit, total, fps=30.0, db=(), floor=-60.0, blacks=(), scenes=(), max_chars=60, zoom=0,
           warnings=None, *, lang, mouth=None, jcuts=None, line_chars=None, jump=None, held=None,
           sounds=None):
    """Returns (plan, removed, possible_retakes). Times of 'removed' and 'possible_retakes' in the original recording.
    max_chars / line_chars = the preset's subtitles max_chars_per_event / max_chars_per_line: each caption event fits
    both (fits()). zoom > 1 turns on the skill's zoom suggestion (camera only, in render.py); 0 leaves every piece unzoomed.
    lang = spoken language (main() resolves it): its preset's 'fillers', 'extra_fillers', 'retake_cues' and
    'soft_retake_cues' are merged with edit.json's;
    the skill's other keys go straight to it. 'warnings' (list) gets what needs review.
    mouth = jcut.mouth_meter(...) (None: not measured, camera J/L-cuts refused); 'jcuts' (dict) gets "applied"
    [(join, V, area, note)] and "candidates" [(join, time, V, area, why)] for edit-plan.md, and the same for L-cuts
    in "l_applied" and "l_candidates".
    jump = pauses.jump_meter(...) (None: not measured, only the short-piece test of the pause rule runs); 'held'
    (list) gets [(recording time, seconds heard, why)] for each pause kept whole or held (edit-plan.md); 'sounds'
    (list) gets pauses.stray(): the sounds at speech level heard in the kept pauses, for review (edit-plan.md)."""
    warnings = [] if warnings is None else warnings
    lang_preset = lng.load(lang)
    spec = {**edit, **{k: lang_preset[k] + [x for x in edit.get(k, []) if x not in lang_preset[k]]
                       for k in ("fillers", "extra_fillers", "retake_cues", "soft_retake_cues")},
            "short_words": lang_preset["short_words"]}
    for it in spec.get("cut", []):
        if not any(inside(w, float(it[0]), float(it[1])) for w in words):
            warnings.append(f"cut {it[0]}-{it[1]} catches no whole word (range without words: use \"trim\")")
    reason, maybe = ev.mark(words, spec)
    for it in spec.get("trim", []):
        for i, w in enumerate(words):
            if inside(w, float(it[0]), float(it[1])): reason[i] = reason[i] or "trim: " + (it[2] if len(it) > 2 else "by hand")
    marked = list(reason)
    # one speech level and one set of voice ends for the whole decision, on the words marked to stay: plan_spans
    # (every pass), the J/L-cut context and stray() read the same ones
    speech = ev.speech_level(db, words, marked) if db else None
    vends = ev.voice_ends(words, marked, list(db), floor, total, speech)
    asked = pauses.requested(words, reason, spec.get("pause", []), fps, spec.get("trim", []), warnings)
    holds = {p: v[0] for p, v in asked.items()}

    def build():  # the pieces for the current holds, from the marked words (exclude and finish change reason)
        reason[:] = marked
        log, w = [], []
        spans, _ = ev.plan_spans(words, reason, spec, total, fps, list(db), floor, list(blacks), list(scenes),
                                 holds, log, ends=vends, speech=speech)
        spans = exclude(words, reason, spans, fps)
        spans = trim(words, reason, spans, spec.get("trim", []), fps, w)
        return finish(words, reason, spans, fps, total, w), dict(log), w

    rule = {}  # craft rule (pauses.py): hesitations inside a sentence kept whole, until nothing changes
    for _ in range(pauses.ROUNDS):
        spans, log, built_w = build()
        new = pauses.hesitations(words, reason, spans, fps, jump, spec.get("trim", []), set(holds))
        if not new: break
        rule.update(new)
        holds.update({p: math.inf for p in new})
    else:
        spans, log, built_w = build()
    warnings += built_w
    if not spans: sys.exit("cuts: no piece left; check 'cut' and 'trim' in edit.json")
    held = [] if held is None else held
    for p, (_, t, note) in asked.items():
        if isinstance(log.get(p), str): warnings.append(f"pause at {t:.2f} s refused: {log[p]}"); continue
        held.append((words[p]["end"], round(pauses.heard(spans, words[p]["end"], words[p + 1]["start"]), 3),
                     "held by the author" + (f": {note}" if note else "")))
    for p, why in rule.items():  # plan_spans may refuse the hold: the pause was then cut, not kept
        a, b = words[p]["end"], words[p + 1]["start"]
        if isinstance(log.get(p), str): warnings.append(f"pause at {a:.2f} s not kept whole ({why}): {log[p]}"); continue
        held.append((a, round(pauses.heard(spans, a, b), 3), why))
    if "intro" in spec:
        t = max(0.0, fr(float(spec["intro"]), fps))
        if t < spans[0][0]: spans[0] = (round(t, 6), spans[0][1])
        else: warnings.append(f"intro {t:.2f} s is not before the first piece ({spans[0][0]:.2f} s): ignored")
    if "outro" in spec:
        t = min(fr(float(spec["outro"]), fps), fr(total, fps, math.floor))
        if t > spans[-1][1]: spans[-1] = (spans[-1][0], round(t, 6))
        else: warnings.append(f"outro {t:.2f} s is not after the last piece ({spans[-1][1]:.2f} s): ignored")
    if sounds is not None: sounds += pauses.stray(words, reason, spans, list(db), floor, total, vends, speech)
    removed = removals(words, reason, spans, total, spec.get("trim", []), fps)
    first = {w["start"]: i for i, w in reversed(list(enumerate(words)))}
    maybe = [m for m in maybe if not all(reason[first[m[0]]:first[m[0]] + len(m[1].split())])]
    # captions in the time of the cut video (a sentence may cross a cut), then split across the pieces;
    # capital letter at the start and after a sentence end (kept or removed), like the skill's caption_events
    rep, prv, out, off = spec.get("replace", {}), None, [], [0.0]
    for s, e in spans: off.append(off[-1] + e - s)
    for i, (w, r) in enumerate(zip(words, reason)):
        if r is not None: continue
        t = w["w"]
        if (prv is None or prv[-1:] in ".?!" or (reason[i - 1] and words[i - 1]["w"][-1:] in ".?!")) and t[:1].islower():
            t = t[:1].upper() + t[1:]
        prv = t
        ov = [overlap(s, e, dict(w, end=max(w["end"], w["start"] + 0.02))) for s, e in spans]
        j = max(range(len(spans)), key=ov.__getitem__)
        if ov[j] <= 0.01:
            warnings.append(f"\"{w['w']}\" ({w['start']:.2f} s) fell outside the pieces and the captions"); continue
        s, e = spans[j]
        out.append((off[j] + max(0.0, w["start"] - s), off[j] + min(w["end"], e) - s, t))
    plan = [{"s": s, "e": e, "ev": [], "wt": []} for s, e in spans]
    for t0, t1, t, starts in captions(out, off[-1], max_chars, rep, lang_preset, line_chars):
        for c, o in zip(plan, off):
            d = round(c["e"] - c["s"], 6)
            a, b = round(max(0.0, t0 - o), 3), min(round(t1 - o, 3), d)
            if b - a >= 0.01:
                # "wt": start of each word, relative to the piece (may fall outside it when the caption crosses
                # a cut; render clamps it to the event). If replace changed the word count, render estimates.
                c["ev"].append([a, b, t]); c["wt"].append([round(x - o, 3) for x in starts])
    if zoom > 1:
        zs = ev.zoom_plan(spans, {"style": spec.get("style", "youtube"), "punch_in": zoom}, list(scenes), list(blacks))
        for c, z in zip(plan, zs):
            if z > 1: c["z"] = z
    for it in spec.get("zoom", []):
        t, z = float(it[0]), float(it[1])
        c = next((c for c in plan if c["s"] <= t < c["e"]), None)
        if c is None: warnings.append(f"zoom at {t} s: outside the kept pieces"); continue
        c.pop("z", None)
        if z > 1: c["z"] = round(min(MAX_ZOOM, z), 3)
    # the split edits measure V to the voice's end (engine.voice_ends), not to the transcriber's early word end
    ends = vends if db else [w["end"] for w in words]
    ctx = {"kept": [(w["start"], x) for w, x, r in zip(words, ends, reason) if r is None], "scenes": list(scenes),
           "pointing": lang_preset["pointing_words"]}
    # a join asked for both a J-cut and an L-cut takes neither (one transition per join, no craft rule picks one)
    jitems, litems = jcut.same_join(plan, spec.get("jcut", []), spec.get("lcut", []), warnings)
    applied = jcut.apply(plan, jitems, removed, fps, mouth, warnings, **ctx)
    l_applied = jcut.apply(plan, litems, removed, fps, mouth, warnings, **ctx, kind=jcut.LCUT)
    if jcuts is not None:
        jcuts["applied"], jcuts["candidates"] = applied, jcut.candidates(plan, removed, fps, mouth, **ctx)
        jcuts["l_applied"], jcuts["l_candidates"] = l_applied, jcut.candidates(plan, removed, fps, mouth, **ctx,
                                                                              kind=jcut.LCUT)
    # a piece followed by a J-cut shows footage past its end, a piece with an L-cut footage before its start: its
    # blur covers that too
    starts = [c["s"] + min(0.0, transitions.lead(c)) for c in plan]
    ends = [c["e"] + max(0.0, transitions.lead(nx)) for c, nx in zip(plan, plan[1:] + [{}])]
    for it in spec.get("blur", []):
        t0, t1, box = float(it[0]), float(it[1]), list(it[2:6])
        hit = [(c, a, e) for c, a, e in zip(plan, starts, ends) if min(t1, e) - max(t0, a) > 0.001]
        if not hit: warnings.append(f"blur {t0}-{t1}: outside the kept pieces")
        for c, a, e in hit:
            d = round(e - c["s"], 6)
            c.setdefault("blur", []).append([max(round(t0 - c["s"], 3), round(a - c["s"], 6)), min(round(t1 - c["s"], 3), d)] + box)
    return plan, removed, maybe


def resolve_lang(edit, transcript):
    """Spoken language and why: edit.json "lang" > transcript.json "lang" > detected from the words.
    Exits with a clear error when it is unsupported or can't be told."""
    fix = "Set \"lang\" in videos/<name>/edit.json to one of: " + ", ".join(lng.supported()) + "."
    for code, why in ((edit.get("lang"), "edit.json"), (transcript.get("lang"), "transcript.json")):
        if code:
            if code not in lng.supported():
                sys.exit(f"cuts: language '{code}' (from {why}) is not supported: no presets/fillers-{code}.json. {fix}")
            return code, why
    words = transcript.get("words", [])
    code = lng.detect(words)
    if code is None:
        sys.exit(f"cuts: could not tell the spoken language from the transcript ({lng.describe(words)}). {fix}")
    return code, f"detected from the transcript: {lng.describe(words)}"


def read_json(p):
    with open(p, encoding="utf-8") as f: return json.load(f)


def write_text(p, txt):
    with open(p, "w", encoding="utf-8") as f: f.write(txt)


def caption_texts(plan):
    """Caption texts in order; one that crosses a cut (continues at the start of the next piece) counts once."""
    out, last = [], None
    for c in plan:
        out += [t for n, (x0, _, t) in enumerate(c["ev"]) if n or x0 > 0 or t != last]
        last = c["ev"][-1][2] if c["ev"] else None
    return out


def mmss(t):
    return f"{int(t // 60)}:{t % 60:04.1f}"


def report(plan, removed, maybe, total, warnings=(), lang=None, jcuts=None, held=(), sounds=()):
    """edit-plan.md. lang = (code, why) shown at the top, so the reviewer sees which filler list was used.
    jcuts = decide()'s {"applied", "candidates"}; held = decide()'s pauses kept whole or held; sounds = decide()'s
    sounds at speech level in the kept pauses."""
    dur = sum(c["e"] - c["s"] for c in plan)
    wpm = sum(len(t.split()) for t in caption_texts(plan)) / max(1.0, dur) * 60
    o = [f"# Cut plan\n\n{ev.stamp(total)} -> {ev.stamp(dur)} ({(total - dur) / total * 100:.0f}% shorter), "
         f"{len(plan) - 1} cuts, {wpm:.0f} words per minute.\n"]
    if lang:
        o.append(f"Language: {lang[0]} ({lang[1]}); fillers from presets/fillers-{lang[0]}.json. "
                 "Wrong? Set \"lang\" in edit.json and run again with --force.\n")
    av = list(warnings)  # the skill's: pace and how much was removed
    if wpm > 190: av.append(f"pace of {wpm:.0f} words per minute: above 190 feels rushed")
    if (total - dur) / total > 0.45: av.append(f"{(total - dur) / total * 100:.0f}% removed: above 45% is usually a wrong cut")
    if av: o += ["## Warnings\n"] + [f"- {a}" for a in av] + [""]
    zoomed = [(i, c) for i, c in enumerate(plan) if c.get("z", 1) > 1]
    if zoomed:
        o.append("## Camera zoom (optional: to remove it, \"zoom\": [[t, 1]] in edit.json, which survives --force)\n")
        o += [f"- piece {i} ({ev.stamp(c['s'])}): {c['z']:g}x" for i, c in zoomed] + [""]
    jc = jcuts or {}
    if jc.get("applied"):
        o.append("## J-cuts (voice before picture; judge them on the preview)\n")
        o += [f"- {ev.stamp(plan[n]['e'])}, into piece {n + 1}: voice {v:.2f} s before the picture, {area} ({why})"
              for n, v, area, why in jc["applied"]] + [""]
    if jc.get("candidates"):
        o.append("## J-cut candidates (not applied: silent gap, sentence end, mouth closed. "
                 "To try one: \"jcut\": [[t]] in edit.json, then judge it on the preview)\n")
        o += [f"- t = {t:.2f} ({ev.stamp(t)}), into piece {n + 1}: {v:.2f} s of voice before the picture, {area} ({why})"
              for n, t, v, area, why in jc["candidates"]] + [""]
    if jc.get("l_applied"):
        o.append("## L-cuts (picture before voice; judge them on the preview)\n")
        o += [f"- {ev.stamp(plan[n]['e'])}, into piece {n + 1}: the next picture comes in under the last {v:.2f} s of "
              f"voice, {area} ({why})" for n, v, area, why in jc["l_applied"]] + [""]
    if jc.get("l_candidates"):
        o.append("## L-cut candidates (not applied: silent gap, sentence end, mouth closed before the next piece. "
                 "To try one: \"lcut\": [[t]] in edit.json, then judge it on the preview)\n")
        o += [f"- t = {t:.2f} ({ev.stamp(t)}), into piece {n + 1}: the next picture under the last {v:.2f} s of voice, "
              f"{area} ({why})" for n, t, v, area, why in jc["l_candidates"]] + [""]
    if held:
        o.append("## Pauses kept (inside the talking; recording time)\n")
        o += [f"- {mmss(t)}: {secs:.1f} s, " + ("" if why.startswith("held") else "pause kept: ") + why
              for t, secs, why in sorted(held)] + [""]
    if sounds:
        o.append("## Sound in kept pauses (listen; a stutter or stray sound -> \"trim\" in edit.json; the end of a "
                 "word the transcript timed short stays; recording time)\n")
        o += [f"- {a:.2f}-{b:.2f} ({mmss(a)}), between \"{x}\" and \"{y}\": peak {peak:.0f} dB, {abs(peak - sp):.0f} "
              f"dB {'above' if peak >= sp else 'under'} the speech level ({sp:.1f} dB)"
              for a, b, peak, sp, x, y in sounds] + [""]
    if maybe:
        o.append("## Possible retakes (not cut: decide and put them in \"cut\" in edit.json)\n")
        o += [f"- {ev.stamp(t)}: \"{a[:90]}\" then \"{b[:90]}\"" for t, a, b in maybe] + [""]
    o += ["## Removals\n", "| Original | Removed | Reason | Words |", "|---|---|---|---|"]
    o += [f"| {mmss(s)} | {e - s:.1f} s | {why} | {txt[:80]} |" for s, e, why, txt in removed]
    return "\n".join(o) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True); ap.add_argument("--name", required=True)
    ap.add_argument("--transcript", help="default: videos/<name>/transcript.json")
    ap.add_argument("--edit", help="default: videos/<name>/edit.json, if it exists")
    ap.add_argument("--preset", help="default: videos/<name>/preset.json, if it exists, or presets/tiktok-vertical.json")
    ap.add_argument("--zoom", type=float, nargs="?", const=1.1, default=0,
                    help="suggest camera zoom at the cuts (off by default; no value = 1.1, max 1.2)")
    ap.add_argument("--no-scenes", action="store_true", help="ignore slide changes when placing cuts")
    ap.add_argument("--force", action="store_true", help="rebuild an existing plan.json (the previous one goes to plan.json.bak)")
    a = ap.parse_args()
    vdir = os.path.join(ROOT, "videos", a.name); os.makedirs(vdir, exist_ok=True)
    pp = os.path.join(vdir, "plan.json")
    if os.path.exists(pp) and not a.force: sys.exit(f"ERROR: {os.path.relpath(pp, ROOT)} already exists (reviewed captions?). Use --force to overwrite.")
    ep = a.edit or os.path.join(vdir, "edit.json")
    edit = read_json(ep) if a.edit or os.path.exists(ep) else {}
    pv = os.path.join(vdir, "preset.json")
    P = preset.load(a.preset or (pv if os.path.exists(pv) else "presets/tiktok-vertical.json"))
    fps = float(P.get("canvas", {}).get("fps", 30))
    transcript = read_json(a.transcript or os.path.join(vdir, "transcript.json"))
    why = clock.refusal(transcript, a.video, os.path.relpath(a.transcript or os.path.join(vdir, "transcript.json"), ROOT))
    if why: sys.exit("ERROR: " + why.replace("--name <name>", f"--name {a.name}"))
    words = transcript["words"]
    lang, why = resolve_lang(edit, transcript)
    print(f"language: {lang} ({why})", flush=True)
    ev.check_tools()
    _, _, total, _ = ev.probe(a.video)
    print("listening and looking...", flush=True)
    db, floor = ev.audio_energy(a.video)
    blacks, scenes = ev.visual_events(a.video)
    if a.no_scenes: scenes = []
    warnings, jcuts, held, sounds = [], {}, [], []
    mouth = jcut.mouth_meter(a.video, P["source"]["camera_crop"], warnings)
    jump = pauses.jump_meter(a.video, P["source"]["camera_crop"], warnings)
    plan, removed, maybe = decide(words, edit, total, fps, db, floor, blacks, scenes, P["subtitles"]["max_chars_per_event"],
                                  zoom=a.zoom, warnings=warnings, lang=lang, mouth=mouth, jcuts=jcuts,
                                  line_chars=P["subtitles"].get("max_chars_per_line"), jump=jump, held=held,
                                  sounds=sounds)
    bak = os.path.exists(pp)
    if bak: shutil.copyfile(pp, pp + ".bak")
    write_text(pp, json.dumps(plan, ensure_ascii=False, indent=1))
    md = report(plan, removed, maybe, total, warnings, (lang, why), jcuts, held, sounds)
    write_text(os.path.join(vdir, "edit-plan.md"), md)
    print(md.splitlines()[2])
    print(f"ok: {os.path.relpath(pp, ROOT)} and edit-plan.md" + (" (the previous one is in plan.json.bak)" if bak else "")
          + (f", with {os.path.relpath(ep, ROOT)}" if edit else ", without edit.json") + ".")
    print("Review cuts and captions with the author before rendering; then write meta.json (publish-video skill).")
    for w in warnings + ev.WARNINGS: print("  warning:", w)


if __name__ == "__main__":
    main()
