#!/usr/bin/env python3
"""Decide the cuts with the engine (src/vtk/engine.py, derived from the dev-video-editing skill, MIT) and write render.py's plan.json.

Usage:
  bin/py src/vtk/cuts.py --video RECORDING.mov --name <name>
      [--transcript T] [--edit E] [--preset P] [--zoom [1.1]] [--no-scenes] [--force]
Defaults: --transcript videos/<name>/transcript.json; --edit videos/<name>/edit.json (if it exists);
--preset videos/<name>/preset.json (if it exists) or the default base preset video.BASE_PRESET (canvas fps,
default 30).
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
off the transcript or the audio (cut, keep, trim, jcut, lcut, pause, intro, outro); zoom and blur were read off the
picture and stay, and so do chapters (a YouTube timestamp is whole seconds: the ~0.1 s is nothing).

edit.json (optional; times in seconds in the original recording). Every key is in EDIT_KEYS below; the engine's
(cut, keep, fillers, style...: src/vtk/engine.py) and ours (trim, zoom, blur, lang...):
  "cut":  [[a, b, "note"]]  removes the whole words inside the range (warning if it catches none)
  "keep": [[a, b, "note"]]  keeps the words in the range (wins over the automatic cuts; note optional)
  "replace": {"chat GPT": "ChatGPT"}  applied to each caption's text (keys may have more than one word or end in
                            punctuation; matched whole, never split across captions; all keys in one pass,
                            longest first, so a key never matches another key's output: src/vtk/caption_text.py)
  "trim": [[a, b, "note"]]  removes the raw range, with or without words (warning if it cuts part of a kept word)
  "zoom": [[t, z]]          "z" on the piece that contains time t (max 1.2; z <= 1 removes the zoom)
  "blur": [[t0, t1, x, y, w, h, "note"]]  blur box; x/y/w/h in pixels of the original recording
  "lang": "en"              spoken language, when detection gets it wrong or can't tell
  "author": "ana"           whose video it is: the profile/<author>/ the skills read and the brand render.py, thumb.py
                            and the illustrations draw with (src/vtk/authors.py; cuts.py never reads it). Left out:
                            the only profile; with several, required (refused). An unknown author or null is refused.
                            The skill writes it on every video, so a second profile added later breaks none
  "soft_retake_cues": ["refazendo"]  a retake cue the preset lacks (cuts only when the restart is confirmed;
                            "retake_cues" cut even without one). See engine.cue_retakes
  "retake_cues": ["de novo do zero"]  a cue that only ever means "start over": with no restart found, the cue's own
                            sentence still goes. Added to the preset's, like "soft_retake_cues"
  "fillers": ["tipo"]       single words cut as fillers wherever said (not when fused to both neighbours), added
                            to the preset's (presets/fillers-<lang>.json)
  "extra_fillers": ["sabe"] cut as fillers only as a phrase of two or more words, or a word next to a comma (a word
                            that is also ordinary speech); added to the preset's
  "style": "tight"          the engine's pause limits and, with --zoom, how often the zoom alternates: "youtube"
                            (default), "tight" or "podcast" (engine.PRESETS)
  "pauses": {"max": 0.4}    "max": a pause longer than this (s) shrinks to a beat; overrides the style's
  "stutters": false         turns off that automatic cut (a repeated word or two-word phrase); default on. So do "retakes": false
                            (restarted sentences, cue retakes included) and "voiced_gaps": false (a pause over
                            0.35 s but under "max" with sound in it)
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
                            join: skipped where the zoom changes, src/vtk/transitions.py; at most one J/L-cut every
                            10 s of final video: the later one skipped): shortened or skipped, the reason in
                            edit-plan.md. Joins that could take one are listed there with that choice. With a
                            camera-only preset (no slide panel) the area is always "camera"; "slide" is skipped.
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
  "max_duration": 45        the author's max length of a video, in seconds (a preference: for a short the skill copies it
                            from profile/<author>/brand.md, for a long video it is set only when the author asks;
                            cuts.py never reads profile/). Left out: DEFAULT_MAX_DURATION (60 s,
                            a craft rule, below) for a short, no target for a long video. A final video longer than it
                            is a warning in edit-plan.md naming the target and its source; what to cut is the author's
                            call at review
  "hook": {"text": "Nobody tells you this", "style": "boxed", "until": 1.5}  on-screen text over the opening, drawn by
                            render.py while the author speaks (src/vtk/hook.py): the author's own words, "style"
                            "boxed" or "quote" (brand colors and title font), gone at "until" s of final time
                            (default 1.5). Left out: no overlay. Refused: an empty text, an unknown style or key, an
                            "until" past the first piece. Never on clean.mp4 (the covers)
  "burn_captions": true     burn the captions into the picture (render.py, in the preset's subtitles "style"), or
                            false for none. Left out: a short's are burned (watched muted in the feed), a long video's
                            are not: its final render writes captions.<lang>.srt to upload (src/vtk/srt.py). Set it
                            only when the author asks; anything but true or false is refused. cuts.py never reads it
  "level": 2                how much editing the video gets, 1 to 4, each adding to the one below. Which steps each
                            level runs: the table in src/vtk/levels.py (`levels.py` prints the lines the skill shows).
                            Left out: 4 (every step, as before levels). cuts.py only checks it (anything but 1-4 is
                            refused, before the slow part): the plan is the same at every level, so raising it never
                            re-runs the cuts; render.py and the later scripts skip what the level leaves out
  "chapters": [{"at": 0, "title": "Intro"}, {"at": 95.2, "title": "Setup", "approved": "3f9a1c2e"}]  a long video's
                            chapters (preset kind "long"; a short never reads them), "at" in recording time: the
                            agent proposes them from the transcript, the author confirms. edit-plan.md then groups the
                            removals by chapter, each with its length before and after the cuts: the obvious ones
                            (silence, filler, stutter, a retake a cue confirmed) accepted and collapsed with a count,
                            the rest (a retake the engine only guessed among them) in full, for the author to review
                            chapter by chapter. "approved": the stamp edit-plan.md gives for that chapter once the
                            author approves it; it changes when the chapter's cuts or possible retakes change, which
                            asks again. YouTube's rules (craft rules, src/vtk/chapters.py: the first at 0:00, at least
                            3, each 10 s or more of final video) refuse the whole list in edit-plan.md's warnings; a
                            bad form (not a list, no title, an "at" not after the one before) exits before the slow part
  "shots": [{"from": 12.0, "to": 31.5, "view": "camera"}]  the view of a stretch of a horizontal screen + camera
                            video, drawn by render.py (src/vtk/shots.py): "pip" (the screen, the camera in its corner
                            box), "camera" (the camera fills the canvas) or "screen" (no camera). The rest takes the
                            preset's views.default. A change within 0.5 s of a join moves onto it, else it is a hard
                            cut; no stretch between two changes is under 0.5 s (a shorter shot is dropped, a shorter
                            gap between two shots takes the view before it). Refused here and by render.py:
                            overlapping shots, one past the recording, any on a preset without views (vertical, camera
                            only), "screen" while slide_crop holds the recording's camera window. edit-plan.md's
                            "Shots" lists where each one lands in the final video, or why it is not in it
  "punch": [{"at": 41.2, "punch": false}]  the punch-in (src/vtk/punch.py, drawn by render.py from level 2): where
                            the camera fills the canvas (a camera-only preset, the "camera" view) its scale alternates
                            between 1.0 and the preset's "punch" "scale" at each join, so a jump cut reads as an edit
                            (craft rule); skipped on a join that already hides the jump (a J/L-cut, a whoosh, a view
                            change, the author's "zoom", which wins) and on the joins of a piece under 1 s. Left out:
                            on. An item leaves the join nearest "at" (within 2 s) unchanged, the alternation goes on
                            after it; refused on the author's zoom, outside a camera-full stretch (or in a video with
                            none) or with no join near. false: no punch-in in this video (the author finds it
                            distracting). edit-plan.md's "Punch-in" lists each camera join (punched, or skipped or
                            refused and why), as render.py will draw it at the video's level
  "resolution": "4k"        a horizontal video's final render at 3840x2160 instead of the preset's 1920x1080, only
                            when the author asks (it renders several times slower). Refused here and by render.py for
                            a recording under 3840x2160 or a vertical canvas (src/vtk/preset.py output_scale), and
                            by render.py with an illustration (--panel, drawn at 1920x1080: no upscaling). The
                            preview stays light; the covers stay 1280x720. Left out: the preset's canvas
  "palette": "graphite"     the video's colors: background, illustrations, hook and captions together (src/vtk/palette.py). A name in presets/palettes/ or, the author's own, in
                            profile/<author>/palettes/. The skill writes it on every new video (palette.ORDER's
                            first when its author has chosen none); the covers keep the brand. Left out, as on a video
                            from before: the preset's background and captions and the author's brand. render.py and
                            illustration.py refuse an unknown name, a file with a missing slot or a bad color, and
                            one next to a canvas.bg, subtitles.highlight,
                            subtitles.outline_color or (a light one) subtitles.color in the video's own preset.json.
                            cuts.py never reads it
  "derived": {"from": "long-talk", "range": [312.4, 358.1], "pieces": [...], "words": [...], "carried": {...}}  a Short
                            made from a stretch of an edited long video, with no new recording. src/vtk/derive.py writes
                            it, never by hand (form: src/vtk/derived.py). The cuts start from "pieces" and "words", the
                            ones approved in the long video, and no automatic cut runs (craft rule: on another crop and fps the engine
                            decides other cuts than the approved ones). The Short's own "cut" and "trim" take more
                            away (to get it under "max_duration"), a cut sentence with its silences; the other keys work
                            as on any short, except the ones that do nothing here (DERIVED_REFUSES), refused before the
                            slow part, as is a preset of kind "long". An edge moves by less than a frame, onto the
                            Short's grid: never into a kept word; off a removed one unless that would clip the kept.
                            edit-plan.md measures the range and lists only what the Short itself removes
A short hesitation inside a sentence is not cut when the cut would leave a piece under 1.5 s or a visible face jump
(craft rule, src/vtk/pauses.py): the pause stays whole, listed under "Pauses kept" in edit-plan.md; not when a sound
at speech level is in it (a stutter the transcript missed: the warning says so). A "trim" over it wins. Such a
sound still heard in a kept pause is listed under "Sound in kept pauses" in edit-plan.md, for review (pauses.stray).
A hard cut's kept tail (the beat after the last word) ends before the mouth opens in it (craft rule,
src/vtk/tails.py): getting ready for the next sentence, or forming a sound the cut removed. Listed under "Tails cut
before the mouth opens" in edit-plan.md; without MediaPipe nothing is capped (warning).
edit-plan.md's "Opening" line gives the final time of the first word (after "intro", cuts and J-cuts) and the first
OPENING_WORDS s of captions, for every video. Shorts-only craft rules (the preset's "kind" "short", preset.kind; a
"long" video skips them):
- the opening is what the Shorts feed autoplays: a first word after FIRST_WORD_MAX (0.5 s: silence, a breath, a long
  intro) is a warning, for the author to judge (an "intro" is theirs). A long video's opening is still reported, not
  checked: no feed autoplays it;
- a final video past DEFAULT_MAX_DURATION (60 s) is a warning ("Length" in
  docs/research/2026-12-06-short-video-performance.md: a short past ~60 s loses viewers in the middle and its
  "% viewed" falls with the bigger denominator). Only a warning, since what to cut is the author's call; edit.json's
  "max_duration" replaces the target, and is a long video's only one.
A long video from the captions' level (src/vtk/levels.py) gets its captions as an .srt, whose cues have craft rules
(src/vtk/srt.py): edit-plan.md's "Subtitles refused" lists every cue that breaks one (srt.check), with the fix, so it
is fixed at Review 1 and not met at the final render (which then writes no .srt).
Every manual decision goes in edit.json: --force rebuilds plan.json without losing anything (a repeated caption
fix goes in "replace"). The language's fillers and retake cues (presets/fillers-<lang>.json) always apply;
edit.json's add to them.
Automatic zoom is optional and OFF: use --zoom only when the jump cuts feel abrupt. With it, the skill's rule
(alternate zoom/no zoom at cuts of 1 s or more, or after 4 s on the same framing) sets "z" on the pieces, marked
punch.AUTO (not the author's: a punch-in replaces it); edit.json's "zoom" goes on top. Refused, the reason in
edit-plan.md's "Punch-in", where the punch-in runs (a camera-full clip, level 2 up, "punch" not false): it already
changes the framing at each join, and one transition per join.

plan.json: [{"s", "e", "ev": [[x0, x1, "text"]], "wt": [[start of each word]], "z"?, "blur_rec"?: [[t0, t1, x, y, w,
h]], "j"?: [lead, area]}]; s/e on the frame, ev relative to s; blur_rec in recording time, unclipped, as edit.json has
it (src/vtk/timeline.py; an old plan's piece-relative "blur" is still read). "j" = J-cut (lead > 0) or L-cut
(lead < 0) into this piece (render.py).
"""
import argparse, json, math, os, re, shutil, sys
from typing import NamedTuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import caption_text
from vtk import chapters
from vtk import clock
from vtk import derived
from vtk import engine as ev
from vtk import ff
from vtk import hook
from vtk import jcut
from vtk import lang as lng
from vtk import levels
from vtk import pauses
from vtk import preset
from vtk import punch
from vtk import srt
from vtk import shots as shots_mod
from vtk import tails
from vtk import timeline
from vtk.timeline import snap
from vtk import video as workspace

PRE_ROLL = 0.10   # same as the skill's PRE_ROLL: a piece never opens less than this before a word
TAIL = 0.03       # slack after a word (the skill's, when there is no audio measurement)
MIN_GAP = 0.12    # a cut shorter than this is a pointless jump cut (same limit as the skill)
MIN_PIECE = 0.4   # a piece shorter than this flickers (same limit as the skill)
MIN_ROW = 0.05    # a removal shorter than this is no edit-plan.md row (it would show as "0.0 s")
MAX_ZOOM = punch.MAX_SCALE
# craft rules for edit-plan.md's "Opening" (issue #91): the Shorts feed autoplays the opening, so a first word after
# FIRST_WORD_MAX s (silence, a breath, a long intro) is a warning, for a short only; the line shows the captions of
# OPENING_WORDS s
FIRST_WORD_MAX = 0.5
OPENING_WORDS = 2.0
DEFAULT_MAX_DURATION = 60  # craft rule (docstring), a short's: past ~60 s it loses retention; edit.json "max_duration" wins
REASONS = {"cut": "cut by hand", "short": "short piece"}  # engine reason -> edit-plan.md (others as they are)
# edit.json's top-level keys (CODING_STANDARDS rule 3): each one is named in this docstring and in the edit-video
# skill, and nothing here or in the engine reads a key missing from this list (tests/test_edit_keys.py checks both)
PRESET_LISTS = ("fillers", "extra_fillers", "retake_cues", "soft_retake_cues")  # added to the language preset's
EDIT_KEYS = ("cut", "keep", "replace", "trim", "zoom", "blur", "lang", "intro", "outro", "jcut", "lcut", "pause",
             "max_duration", "hook", *PRESET_LISTS, "style", "pauses", "stutters", "retakes", "voiced_gaps")
EDIT_KEYS += ("level",)  # the edit level (src/vtk/levels.py): main only validates it; the scripts after the cuts use it
EDIT_KEYS += ("author",)  # read by src/vtk/authors.py, not here
EDIT_KEYS += ("burn_captions",)  # read by src/vtk/render.py (captions.burned), not here
EDIT_KEYS += ("chapters",)  # a long video's (src/vtk/chapters.py): the review by chapter and the YouTube timestamps
EDIT_KEYS += ("shots",)  # checked and placed here for edit-plan.md, drawn by render.py (src/vtk/shots.py)
EDIT_KEYS += ("punch",)  # listed here (edit-plan.md "Punch-in"), drawn by render.py (src/vtk/punch.py)
EDIT_KEYS += ("resolution",)  # checked here against the recording, used by render.py's final render (preset.output_scale)
EDIT_KEYS += ("palette",)  # read by src/vtk/palette.py (render.py, variants.py, illustration.py), not here
EDIT_KEYS += ("derived",)  # a Short made from a long video (src/vtk/derived.py), written by src/vtk/derive.py
# a derived Short: the keys that only steer the automatic cuts, which don't run on it, and a long video's own
DERIVED_REFUSES = ("keep", "pause", "style", "pauses", "stutters", "retakes", "voiced_gaps", *PRESET_LISTS, "chapters",
                   "shots")
NO_AUTO = {**{k: [] for k in PRESET_LISTS}, "stutters": False, "retakes": False, "voiced_gaps": False,
           "pauses": {"max": math.inf}}  # the engine's spec with every automatic cut off
CARRIED = "cut in the long video"  # a derived Short's reason for a word the long video's cuts removed
GRID_SLACK = 0.02  # frames: an edge this close to the grid is on it (plan.json rounds its times)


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
        lo = snap(max(prv) + TAIL, fps, math.ceil) if prv else 0.0
        hi = snap(min(nxt) - PRE_ROLL, fps, math.floor) if nxt else math.inf
        a, b = max(lo, snap(w["start"], fps, math.floor)), min(hi, snap(w["end"], fps, math.ceil))
        if b - a < MIN_GAP: b = min(hi, snap(a + MIN_GAP, fps, math.ceil))  # short word: takes the pause with it
        if b - a < MIN_GAP: a = max(lo, snap(b - MIN_GAP, fps, math.floor))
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
        a, b = snap(float(it[0]), fps), snap(float(it[1]), fps)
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
        s2, e2 = max(0.0, snap(s, fps)), min(snap(e, fps), snap(total, fps, math.floor))
        if s2 < s and any(s2 < k["end"] <= s for k in kept): s2 = snap(s, fps, math.ceil)
        if e2 > e and any(e <= k["start"] < e2 for k in kept): e2 = snap(e, fps, math.floor)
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


class Removal(NamedTuple):
    start: float
    end: float
    why: str               # "filler, silence": what edit-plan.md shows
    words: str             # the removed words in it
    guessed: bool = False  # it removes a retake the engine guessed (engine.GUESSED_RETAKE): no cue confirmed it


def removals(words, reason, spans, total, trims=(), fps=30.0, start=0.0):
    """Removals from the final pieces (opening, gaps, end): [Removal].
    Reasons = those of the removed words inside, "trim" if an edit.json trim covers the gap, and "silence" when most
    of it has no word. A gap under MIN_ROW (or one frame) is no row: it shows as "0.0 s" and there is nothing to
    review (an opening of one frame; a gap between pieces is at least MIN_GAP). start/total: the stretch it covers."""
    b = [start] + [t for s, e in spans for t in (s, e)] + [total]
    out = []
    for x, y in zip(b[::2], b[1::2]):
        if y - x < max(MIN_ROW, 1 / fps) - 1e-6: continue
        ins = [(w, r) for w, r in zip(words, reason) if x <= (w["start"] + w["end"]) / 2 < y]
        why = {REASONS.get(r.split(":")[0], r.split(":")[0]) for _, r in ins if r}
        if any(min(y, float(t[1])) - max(x, float(t[0])) > 0.01 for t in trims): why.add("trim")
        why = sorted(why)
        if sum(max(0, overlap(x, y, w)) for w, _ in ins) < (y - x) / 2 or not why: why.append("silence")
        out.append(Removal(x, y, ", ".join(why), " ".join(w["w"] for w, r in ins if r),
                           any(r == ev.GUESSED_RETAKE for _, r in ins)))
    return out


def automatic(words, reason, spec, total, fps, db, floor, blacks, scenes, ends, speech, asked, jump, held, warnings):
    """The engine's pieces for the marked words (reason: ev.mark's, updated in place), with the pauses the author asked
    for (asked: pauses.requested) and the hesitation rule (pauses.py). ends/speech: engine.voice_ends and speech_level.
    held (list) gets decide()'s rows."""
    marked = list(reason)
    holds = {p: v[0] for p, v in asked.items()}

    def build():  # the pieces for the current holds, from the marked words (exclude and finish change reason)
        reason[:] = marked
        log, w = [], []
        spans, _ = ev.plan_spans(words, reason, spec, total, fps, list(db), floor, list(blacks), list(scenes),
                                 holds, log, ends=ends, speech=speech)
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
    for p, (_, t, note) in asked.items():
        if isinstance(log.get(p), str): warnings.append(f"pause at {t:.2f} s refused: {log[p]}"); continue
        held.append((words[p]["end"], round(pauses.heard(spans, words[p]["end"], words[p + 1]["start"]), 3),
                     "held by the author" + (f": {note}" if note else "")))
    for p, why in rule.items():  # plan_spans may refuse the hold: the pause was then cut, not kept
        a, b = words[p]["end"], words[p + 1]["start"]
        if isinstance(log.get(p), str): warnings.append(f"pause at {a:.2f} s not kept whole ({why}): {log[p]}"); continue
        held.append((a, round(pauses.heard(spans, a, b), 3), why))
    return spans


def in_pieces(w, pieces):
    """Is word w in one of the pieces: its middle is (as removals() places a word)."""
    return any(s <= (w["start"] + w["end"]) / 2 < e for s, e in pieces)


def on_grid(pieces, words, reason, ends, fps):
    """A derived Short's pieces on its frame grid (a long video at 60 fps, a Short at 30): each edge moves by less than
    a frame. In order of weight: no kept voice of the piece is lost (ends: engine.voice_ends), it isn't made shorter
    than MIN_PIECE, no other word gets in, then nothing else the long video removed does (a trimmed click has no
    word)."""
    def sides(t):
        near = round(t * fps)
        return [near / fps] if abs(t * fps - near) <= GRID_SLACK else [snap(t, fps, math.floor), snap(t, fps, math.ceil)]

    def cost(s, e, x, y):
        lost = sum(max(0.0, max(0.0, min(v, e) - max(u, s)) - max(0.0, min(v, y) - max(u, x)))
                   for u, v in ((w["start"], v) for w, v, r in zip(words, ends, reason) if r is None))
        others = sum(max(0.0, overlap(x, s, w)) + max(0.0, overlap(e, y, w))
                     for w in words if not in_pieces(w, [(s, e)]))
        return round(lost, 3), y - x < MIN_PIECE - 1e-6, round(others, 3), max(0.0, s - x) + max(0.0, y - e)

    return [min(((x, y) for x in sides(s) for y in sides(e)), key=lambda p: cost(s, e, *p)) for s, e in pieces]


def carried(D, words, reason, spec, total, fps, db, floor, blacks, scenes, ends, speech, warnings):
    """A derived Short's pieces: the long video's (D.pieces) on this fps, less what the Short's own "cut" and "trim"
    take (reason: theirs, CARRIED for the words the long video removed; updated in place). The engine places only the
    cuts of the Short's own words, with its beat; a join of the long video stays where it was approved,
    also under MIN_GAP (a short trim); two pieces the grid makes touch become one (finish())."""
    spans = on_grid(D.pieces, words, reason, ends, fps)
    mine = [i for i, r in enumerate(reason) if r != CARRIED]  # the engine never sees the words the long video removed
    ws, rs = [words[i] for i in mine], [reason[i] for i in mine]
    if None not in rs: return []
    if any(rs):
        keep, _ = ev.plan_spans(ws, rs, spec, total, fps, list(db), floor, list(blacks), list(scenes),
                                ends=[ends[i] for i in mine], speech=speech)
        # an opening or an ending the Short didn't cut is the approved one, not the engine's
        if rs[0] is None: keep[0] = (0.0, keep[0][1])
        if rs[-1] is None: keep[-1] = (keep[-1][0], total)
        spans = [(max(s, a), min(e, b)) for s, e in spans for a, b in keep if min(e, b) - max(s, a) > 1e-6]
        spans = exclude(ws, rs, spans, fps)
        for i, r in zip(mine, rs): reason[i] = r  # exclude may bring a word back
    spans = trim(words, reason, spans, spec.get("trim", []), fps, warnings)
    return finish(words, reason, spans, fps, total, warnings)


def approved_joins(spans, D, fps):
    """The joins n (spans[n] | spans[n + 1]) that are the long video's own: both sides less than a frame from one of its
    cuts. The others are the Short's. Empty without D (derived.parse)."""
    near = lambda x, y: abs(x - y) < 1 / fps - 1e-6
    holes = [(p[1], q[0]) for p, q in zip(D.pieces, D.pieces[1:])] if D else []
    return {n for n, (p, q) in enumerate(zip(spans, spans[1:]))
            if any(near(p[1], a) and near(q[0], b) for a, b in holes)}


def own_removals(words, reason, spans, D, trims, fps):
    """removals() of a derived Short: only what it takes out of the long video's pieces."""
    approved = {spans[n][1] for n in approved_joins(spans, D, fps)}
    ours = [(w, r) for w, r in zip(words, reason) if r != CARRIED]
    rows = removals([w for w, _ in ours], [r for _, r in ours], spans, D.pieces[-1][1], trims, fps, D.pieces[0][0])
    return [r for r in rows if r.start not in approved]


def decide(words, edit, total, fps=30.0, db=(), floor=-60.0, blacks=(), scenes=(), max_chars=60, zoom=0,
           warnings=None, *, lang, mouth=None, jcuts=None, line_chars=None, jump=None, held=None,
           sounds=None, tail=None, capped=None, slide=True):
    """Returns (plan, removed, possible_retakes). Times of 'removed' and 'possible_retakes' in the original recording.
    max_chars / line_chars = the preset's subtitles max_chars_per_event / max_chars_per_line: each caption event fits
    both (fits()). zoom > 1 turns on the skill's zoom suggestion (camera only, in render.py); 0 leaves every piece unzoomed.
    lang = spoken language (main() resolves it): its preset's 'fillers', 'extra_fillers', 'retake_cues' and
    'soft_retake_cues' are merged with edit.json's;
    the skill's other keys go straight to it. 'warnings' (list) gets what needs review.
    mouth = jcut.mouth_meter(...) (None: not measured, camera J/L-cuts refused); 'jcuts' (dict) gets "applied"
    [(join, V, area, note)] and "candidates" [(join, time, V, area, why)] for edit-plan.md, and the same for L-cuts
    in "l_applied" and "l_candidates". slide = the preset draws a slide panel (preset.has_slide); False (camera
    only): every J/L-cut's area is "camera" (src/vtk/jcut.py).
    jump = pauses.jump_meter(...) (None: not measured, only the short-piece test of the pause rule runs); 'held'
    (list) gets [(recording time, seconds heard, why)] for each pause kept whole or held (edit-plan.md); 'sounds'
    (list) gets pauses.stray(): the sounds at speech level heard in the kept pauses, for review (edit-plan.md).
    tail = tails.tail_meter(...) (None: not measured, no tail capped): each hard cut's piece ends before the mouth
    opens in its kept tail (src/vtk/tails.py); 'capped' (list) gets [(old end = the cut, new end, why)] (edit-plan.md).
    With edit.json's "derived" the pieces come from it (carried()), 'removed' is what the Short itself removes, and
    'jump', 'held' and 'sounds' are not used: the pauses were reviewed in the long video."""
    warnings = [] if warnings is None else warnings
    lang_preset = lng.load(lang)
    spec = {**edit, **{k: lang_preset[k] + [x for x in edit.get(k, []) if x not in lang_preset[k]]
                       for k in PRESET_LISTS},
            "short_words": lang_preset["short_words"]}
    D = derived.parse(edit)
    if D: spec.update(NO_AUTO)
    reason, maybe = ev.mark(words, spec)
    for it in spec.get("trim", []):
        for i, w in enumerate(words):
            if inside(w, float(it[0]), float(it[1])): reason[i] = reason[i] or "trim: " + (it[2] if len(it) > 2 else "by hand")
    if D:
        reason = [r if D.says(n) else CARRIED for n, r in enumerate(reason)]
        for k in ("cut", "trim"):
            off = [it for it in spec.get(k, []) if float(it[1]) <= D.range[0] or float(it[0]) >= D.range[1]]
            warnings += [f"{k} {it[0]}-{it[1]} is outside the Short's range ({D.range[0]:.2f}-{D.range[1]:.2f}): it does "
                         "nothing" for it in off]
            spec[k] = [it for it in spec.get(k, []) if it not in off]
    for it in spec.get("cut", []):
        if not any(r != CARRIED and inside(w, float(it[0]), float(it[1])) for w, r in zip(words, reason)):
            warnings.append(f"cut {it[0]}-{it[1]} catches no whole word (range without words: use \"trim\")")
    # one speech level and one set of voice ends for the whole decision, on the words marked to stay: plan_spans
    # (every pass), the J/L-cut context and stray() read the same ones
    speech = ev.speech_level(db, words, reason) if db else None
    vends = ev.voice_ends(words, reason, list(db), floor, total, speech)
    asked = pauses.requested(words, reason, spec.get("pause", []), fps, spec.get("trim", []), warnings)
    if D:
        spans = carried(D, words, reason, spec, total, fps, db, floor, blacks, scenes, vends, speech, warnings)
    else:
        spans = automatic(words, reason, spec, total, fps, db, floor, blacks, scenes, vends, speech, asked, jump,
                          [] if held is None else held, warnings)
    if not spans: sys.exit("cuts: no piece left; check 'cut' and 'trim' in edit.json")
    if "intro" in spec:
        t = max(0.0, snap(float(spec["intro"]), fps))
        if t < spans[0][0]: spans[0] = (round(t, 6), spans[0][1])
        else: warnings.append(f"intro {t:.2f} s is not before the first piece ({spans[0][0]:.2f} s): ignored")
    if "outro" in spec:
        t = min(snap(float(spec["outro"]), fps), snap(total, fps, math.floor))
        if t > spans[-1][1]: spans[-1] = (spans[-1][0], round(t, 6))
        else: warnings.append(f"outro {t:.2f} s is not after the last piece ({spans[-1][1]:.2f} s): ignored")
    if tail is not None:  # craft rule (tails.py): the kept tail ends before the mouth opens
        # joins the author decided keep their tail: a pause held in edit.json, a J/L-cut asked there, the long video's
        rough = [{"s": s, "e": e} for s, e in spans]
        leave = {n for n in range(len(spans) - 1) if any(spans[n][0] <= words[p]["end"] < spans[n][1] for p in asked)}
        leave |= {jcut.nearest_join(rough, jcut.parse(it)[0]) for it in spec.get("jcut", []) + spec.get("lcut", [])}
        leave |= approved_joins(spans, D, fps)
        spans = tails.cap(spans, words, reason, vends, removals(words, reason, spans, total, spec.get("trim", []), fps),
                          tail, fps, [] if capped is None else capped, MIN_PIECE, leave)
    if sounds is not None and not D: sounds += pauses.stray(words, reason, spans, list(db), floor, total, vends, speech)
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
    for t0, t1, t, starts in caption_text.events(out, off[-1], max_chars, rep, lang_preset, line_chars):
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
            if z > 1: c["z"], c[punch.AUTO] = z, True  # not the author's: a punch-in replaces it (src/vtk/punch.py)
    for it in spec.get("zoom", []):
        t, z = float(it[0]), float(it[1])
        c = next((c for c in plan if c["s"] <= t < c["e"]), None)
        if c is None: warnings.append(f"zoom at {t} s: outside the kept pieces"); continue
        c.pop("z", None); c.pop(punch.AUTO, None)
        if z > 1: c["z"] = round(min(MAX_ZOOM, z), 3)
    # the split edits measure V to the voice's end (engine.voice_ends), not to the transcriber's early word end
    ends = vends if db else [w["end"] for w in words]
    ctx = {"kept": [(w["start"], x) for w, x, r in zip(words, ends, reason) if r is None], "scenes": list(scenes),
           "pointing": lang_preset["pointing_words"], "slide": slide}
    # a join asked for both a J-cut and an L-cut takes neither (one transition per join, no craft rule picks one)
    jitems, litems = jcut.same_join(plan, spec.get("jcut", []), spec.get("lcut", []), warnings)
    applied = jcut.apply(plan, jitems, removed, fps, mouth, warnings, **ctx)
    l_applied = jcut.apply(plan, litems, removed, fps, mouth, warnings, **ctx, kind=jcut.LCUT)
    applied, l_applied = jcut.skip_too_close(plan, fps, warnings, applied, l_applied)  # the later one goes
    if jcuts is not None:
        jcuts["applied"], jcuts["candidates"] = applied, jcut.candidates(plan, removed, fps, mouth, **ctx)
        jcuts["l_applied"], jcuts["l_candidates"] = l_applied, jcut.candidates(plan, removed, fps, mouth, **ctx,
                                                                              kind=jcut.LCUT)
    # blur stays in recording time, unclipped (timeline.py): a J-cut or an excerpt made later still finds the whole
    # box. It goes on the piece whose picture (borrowed footage included) is nearest, the first one on a tie
    tl = timeline.Timeline(plan, fps)
    extent = [tl.picture_extent(i) for i in range(len(plan))]
    for it in spec.get("blur", []):
        t0, t1, box = float(it[0]), float(it[1]), list(it[2:6])
        gap = [max(a - t1, t0 - e, 0.0) for a, e in extent]
        if min(gap) > 0:
            warnings.append(f"blur {t0}-{t1}: outside the footage of the kept pieces (kept for a later J/L-cut)")
        plan[gap.index(min(gap))].setdefault("blur_rec", []).append([t0, t1] + box)
    return plan, own_removals(words, reason, spans, D, spec.get("trim", []), fps) if D else removed, maybe


def resolve_lang(edit, transcript):
    """lang.resolve (edit.json "lang" > transcript.json "lang" > detected from the words), exiting on error."""
    try: return lng.resolve(edit, transcript)
    except ValueError as e: sys.exit(f"cuts: {e}")


def check_max_duration(v):
    """edit.json's "max_duration" -> v (None when left out). ValueError unless a number of seconds above 0."""
    if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0):
        raise ValueError(f"\"max_duration\" in edit.json must be a number of seconds above 0, not {v!r}")
    return v


def check_derived(edit, kind):
    """edit.json's "derived" -> derived.Derived, or None without it. DerivedError: a bad form (derived.parse), a preset
    of kind "long", a key that does nothing on a derived Short, an "intro" or "outro" past derived.BLUR_PAD."""
    D = derived.parse(edit)
    if D is None: return None
    if kind == "long":
        raise derived.DerivedError("\"derived\" in edit.json makes a Short of a long video: preset.json must be a "
                                   "vertical one (kind \"short\"), not kind \"long\"")
    bad = [f"\"{k}\"" for k in DERIVED_REFUSES if k in edit]
    if bad:
        raise derived.DerivedError(f"{', '.join(bad)} in edit.json: does nothing on a derived Short, whose cuts were "
                                   f"approved in the long video ({D.source}). Take it out. To take more away: \"cut\" or "
                                   "\"trim\"; to bring something back: change the long video, then run derive.py again "
                                   "with --force")
    for k, past in (("intro", lambda t: D.range[0] - t), ("outro", lambda t: t - D.range[1])):
        if k in edit and past(float(edit[k])) > derived.BLUR_PAD:
            raise derived.DerivedError(f"\"{k}\" in edit.json goes more than {derived.BLUR_PAD:g} s past the Short's range "
                                       f"({D.range[0]:.2f}-{D.range[1]:.2f}): the long video's blur boxes there did not "
                                       "come along, so what it hides would show. Derive a wider range instead")
    return D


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


def opening(plan, fps):
    """(first, words): final time of the first word heard and the captions that start in the OPENING_WORDS seconds
    after it, or None without captions. Captions follow the sound (timeline.py), so it counts "intro", a cut first
    piece and a J-cut on the first join (the voice is heard at the join, before its picture)."""
    caps = timeline.Timeline(plan, fps).captions()
    if not caps: return None
    first, texts = caps[0].x0, []  # a caption starts on its first word
    for c in caps:
        if c.x0 >= first + OPENING_WORDS: break
        if not texts or texts[-1] != c.text: texts.append(c.text)  # a caption across a cut counts once
    return first, " ".join(texts)


def srt_problems(plan, P, lang, level):
    """A long video's caption-file problems (srt.check) when its level has captions, else []: edit-plan.md lists
    them, so the .srt the final render would refuse is fixed at Review 1."""
    if preset.kind(P) != "long" or not levels.runs("captions", level):
        return []
    return srt.check(plan, preset.fps(P), lng.load(lang))[1]


def report(plan, removed, maybe, total, warnings=(), lang=None, jcuts=None, held=(), sounds=(), capped=(), *, fps,
           max_duration=None, kind="short", chs=None, shots=(), subtitles=(), punch_lines=(), D=None):
    """edit-plan.md. lang = (code, why) shown at the top, so the reviewer sees which filler list was used.
    jcuts = decide()'s {"applied", "candidates"}; held = decide()'s pauses kept whole or held; sounds = decide()'s
    sounds at speech level in the kept pauses; capped = decide()'s hard-cut tails ended before the mouth opens. fps: the duration is the render's (timeline.py).
    max_duration = edit.json's "max_duration" (None: DEFAULT_MAX_DURATION for a short, no target for a long video).
    kind = the preset's (preset.kind): the opening warning and the default target are a "short"'s only.
    chs = a long video's chapters (chapters.parse, that keep chapters.refusal's rules; None: one group): its removals are
    grouped by chapter (by_chapter) in place of the one table. A short ignores them.
    shots = shots.switches()' lines for edit.json "shots" (where each lands, or why it is not in the video).
    subtitles = srt_problems(): the cues the .srt would be refused for. punch_lines = punch_report()'s.
    D = check_derived()'s: a derived Short is measured against its range of the recording, and the "% removed" warning
    against the long video's approved pieces."""
    dur = timeline.Timeline(plan, fps).duration
    before = total
    if D: total, before = D.range[1] - D.range[0], sum(e - s for s, e in D.pieces)
    wpm = sum(len(t.split()) for t in caption_texts(plan)) / max(1.0, dur) * 60
    o = [f"# Cut plan\n\n{ev.stamp(total)} -> {ev.stamp(dur)} ({max(0.0, total - dur) / total * 100:.0f}% shorter), "
         f"{len(plan) - 1} cuts, {wpm:.0f} words per minute.\n"]
    if D:
        n = len(approved_joins([(c["s"], c["e"]) for c in plan], D, fps))
        o.append(f"Derived Short of {os.path.basename(os.path.normpath(D.source))}: {mmss(D.range[0])}-{mmss(D.range[1])} "
                 f"of its recording, which the lengths above measure. Cuts already approved in the long video: {n}, not "
                 "listed again; \"Removals\" has only what this Short takes out on top.\n")
    if lang:
        fillers = "" if D else f"; fillers from presets/fillers-{lang[0]}.json"
        o.append(f"Language: {lang[0]} ({lang[1]}){fillers}. "
                 "Wrong? Set \"lang\" in edit.json and run again with --force.\n")
    op = opening(plan, fps)
    if op:
        o.append(f"Opening: first word at {op[0]:.1f} s, \"{op[1][:120]}\" (the first {OPENING_WORDS:g} s of "
                 "captions, final time).\n")
    av = list(warnings)  # the skill's: pace and how much was removed; the opening's wait
    short = kind == "short"
    if short and op and op[0] > FIRST_WORD_MAX:
        av.append(f"first word at {op[0]:.1f} s: above {FIRST_WORD_MAX:g} s the feed plays a silent opening and the "
                  "viewer swipes away (start the first piece later, or a shorter \"intro\")")
    target, source = ((max_duration, "\"max_duration\" in edit.json") if max_duration is not None
                      else (DEFAULT_MAX_DURATION if short else None, "default; the author's goes in \"max_duration\""))
    if target is not None and dur > target:
        av.append(f"{dur:.0f} s long: above the {target:g} s target ({source}); propose ranges to cut, with the reason, "
                  "for the author to decide")
    if wpm > 190: av.append(f"pace of {wpm:.0f} words per minute: above 190 feels rushed")
    if (before - dur) / before > 0.45:
        av.append(f"{(before - dur) / before * 100:.0f}% removed: above 45% is usually a wrong cut")
    if av: o += ["## Warnings\n"] + [f"- {a}" for a in av] + [""]
    if subtitles:
        o.append("## Subtitles refused (the final render writes no captions.<lang>.srt while these stand: fix them in "
                 "edit.json, a \"keep\" that lengthens a piece, a \"cut\" of the words or a \"replace\" that shortens "
                 "them, and run again with --force)\n")
        o += [f"- {x}" for x in subtitles] + [""]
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
    if capped:
        o.append("## Tails cut before the mouth opens (hard cuts: the piece ends before the face gets ready to speak "
                 "or forms a removed sound; recording time)\n")
        o += [f"- {mmss(was)}: piece ends at {now:.2f} instead of {was:.2f} s ({was - now:.2f} s less; {why})"
              for was, now, why in capped] + [""]
    if sounds:
        o.append("## Sound in kept pauses (listen; a stutter or stray sound -> \"trim\" in edit.json; the end of a "
                 "word the transcript timed short stays; recording time)\n")
        o += [f"- {a:.2f}-{b:.2f} ({mmss(a)}), between \"{x}\" and \"{y}\": peak {peak:.0f} dB, {abs(peak - sp):.0f} "
              f"dB {'above' if peak >= sp else 'under'} the speech level ({sp:.1f} dB)"
              for a, b, peak, sp, x, y in sounds] + [""]
    if shots:
        o.append("## Shots (views; recording time -> final time; judge them on the preview)\n")
        o += [f"- {line}" for line in shots] + [""]
    if punch_lines:
        o.append("## Punch-in (drawn by render.py; joins in final time; as of this run's edit level and sfx.json: a later "
                 "change of either is in render.py's lines and punch.json; judge it on the preview)\n")
        o += [f"- {line}" for line in punch_lines] + [""]
    if maybe and short:  # a long video's go in their chapter
        o.append("## Possible retakes (not cut: decide and put them in \"cut\" in edit.json)\n")
        o += [f"- {ev.stamp(t)}: \"{a[:90]}\" then \"{b[:90]}\"" for t, a, b in maybe] + [""]
    if D and not removed: o += ["## Removals\n", "None: the long video's approved cut of this stretch, as it is."]
    elif short: o += ["## Removals\n"] + table(removed)
    else: o += by_chapter(plan, removed, maybe, chs or [], total, fps)
    return "\n".join(o) + "\n"


def table(rows):
    """edit-plan.md's table of removals."""
    return (["| Original | Removed | Reason | Words |", "|---|---|---|---|"]
            + [f"| {mmss(s)} | {e - s:.1f} s | {why} | {txt[:80]} |" for s, e, why, txt, *_ in rows])


def by_chapter(plan, removed, maybe, chs, total, fps):
    """A long video's removals, chapter by chapter (src/vtk/chapters.py): a summary, then each chapter's approval, its
    obvious cuts collapsed with a count, its doubtful ones in full and its possible retakes. chs = chapters that keep
    the craft rules (chapters.refusal None), or [] for one group, the whole video."""
    tl = timeline.Timeline(plan, fps)
    o = [] if chs else ["No chapters to group by (none in edit.json, or refused: see the warnings): propose them from "
                        "the transcript (where the topic changes, each with a title), and once the author confirms them "
                        "write \"chapters\" and run again with --force.\n"]
    spans = chapters.spans(chs, tl) or [chapters.Span(0, "Whole video", (0.0, plan[-1]["e"]), (0.0, tl.duration))]
    groups, retakes = (chapters.group(removed, chs), chapters.group(maybe, chs)) if chs else ([removed], [maybe])
    stamps = [chapters.signature(g, rt) for g, rt in zip(groups, retakes)]
    state = [("no" if c.approved is None else "yes" if c.approved == st else "changed")
             for c, st in zip(chs, stamps)] or ["-"]
    ends = [sp.rec[1] for sp in spans[:-1]] + [total]  # the last chapter runs to the recording's end
    ob = [[r for r in g if chapters.obvious(r.why, r.guessed)] for g in groups]
    o += ["## Chapters (reviewed one at a time: the obvious cuts are accepted, the doubtful ones are the author's; "
          "Starts is final time)\n", "| # | Starts | Title | Before -> after | Obvious | Doubtful | Approved |",
          "|---|---|---|---|---|---|---|"]
    o += [f"| {sp.n + 1} | {ev.stamp(sp.final[0])} | {sp.title} | {ev.stamp(end - sp.rec[0])} -> "
          f"{ev.stamp(sp.final[1] - sp.final[0])} | {len(k)} | {len(g) - len(k)} | {st} |"
          for sp, end, g, k, st in zip(spans, ends, groups, ob, state)] + [""]
    for sp, end, g, k, st, stamp, rt in zip(spans, ends, groups, ob, state, stamps, retakes):
        o.append(f"## Chapter {sp.n + 1}: {sp.title}\n" if chs else "## Whole video\n")
        o.append(f"Recording {mmss(sp.rec[0])}-{mmss(end)}, final {ev.stamp(sp.final[0])}-{ev.stamp(sp.final[1])}.")
        if chs:
            o.append({"no": f"Not approved yet: once the author approves it, write \"approved\": \"{stamp}\" in its "
                            "item of \"chapters\".",
                      "yes": "Approved.",
                      "changed": "Approved, but its cuts or possible retakes changed since: review it again "
                                 f"(then \"approved\": \"{stamp}\")."}[st])
        kinds = {}
        for r in k: kinds[r.why] = kinds.get(r.why, 0) + 1
        o.append(f"\nObvious cuts, accepted: {len(k)}"
                 + (" (" + "; ".join(f"{why}: {n}" for why, n in kinds.items()) + ")." if k else "."))
        if k: o += ["\n<details><summary>The obvious cuts</summary>\n"] + table(k) + ["\n</details>"]
        doubt = [r for r in g if not chapters.obvious(r.why, r.guessed)]
        o.append(f"\nDoubtful cuts, to review: {len(doubt)}." + ("\n" if doubt else ""))
        if doubt: o += table(doubt)
        if rt:
            o.append("\nPossible retakes (not cut: decide and put them in \"cut\" in edit.json):\n")
            o += [f"- {ev.stamp(t)}: \"{a[:90]}\" then \"{b[:90]}\"" for t, a, b in rt]
        o.append("")
    return o


def reviewed(md):
    """edit-plan.md (by_chapter's) -> [(where the chapter starts, mmss; the stamp its review needs, None when it says
    "Approved.")] of its chapters."""
    out = []
    for text in re.split(r"^## Chapter \d+: .*$", md, flags=re.M)[1:]:
        at, m = re.search(r"^Recording ([\d:.]+)-", text, re.M), re.search(r'"approved": "(\w+)"', text)
        out.append((at and at[1], m and m[1]))
    return out


def punch_applies(P, used, level, spec):
    """Does the punch-in run on this video: a camera-full clip (used: the views its clips show, None: a preset
    without views), from its level, not turned off in edit.json."""
    return levels.runs("punch", level) and spec is not False and punch.camera_full(P, used or (None,))


def punch_report(plan, P, fps, level, switches, spec, cues):
    """edit-plan.md's "Punch-in" lines: the punch-in render_plan will draw at this level (punch.scales on the same
    joins, J/L-cuts, zooms, views and whooshes), or why it won't. switches: shots.switches' (None: a preset without
    views). Raises punch.PunchError."""
    used = {x for _, x in switches} if switches else None
    if len(plan) < 2 or not (punch.camera_full(P, used or (None,)) or spec): return []
    skipped = levels.skipped("punch", level)
    if skipped: return [skipped]
    zoomed = punch.zoomed(plan) if levels.runs("zoom", level) else {}
    return punch.scales(timeline.Timeline(plan, fps), P, switches, spec, zoomed, cues)[1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True); ap.add_argument("--name", required=True)
    ap.add_argument("--transcript", help="default: videos/<name>/transcript.json")
    ap.add_argument("--edit", help="default: videos/<name>/edit.json, if it exists")
    ap.add_argument("--preset", help=workspace.PRESET_HELP)
    ap.add_argument("--zoom", type=float, nargs="?", const=1.1, default=0,
                    help="suggest camera zoom at the cuts (off by default; no value = 1.1, max 1.2)")
    ap.add_argument("--no-scenes", action="store_true", help="ignore slide changes when placing cuts")
    ap.add_argument("--force", action="store_true", help="rebuild an existing plan.json (the previous one goes to plan.json.bak)")
    a = ap.parse_args()
    v = workspace.named(ap, a.name)
    pp = v.path(workspace.PLAN)
    if os.path.exists(pp) and not a.force: sys.exit(f"ERROR: {os.path.relpath(pp, ROOT)} already exists (reviewed captions?). Use --force to overwrite.")
    # the transcript first: from the folder, a mistyped --name exits listing the existing folders, creating none;
    # a --transcript from elsewhere may start a new folder
    transcript = workspace.load(a.transcript) if a.transcript else v.transcript()
    v.ensure()
    ep = a.edit or v.path(workspace.EDIT)
    edit = workspace.load(a.edit) if a.edit else v.edit()
    P = preset.load(a.preset) if a.preset else v.preset()
    fps = preset.fps(P)
    why = clock.refusal(transcript, a.video, os.path.relpath(a.transcript or v.path(workspace.TRANSCRIPT), ROOT))
    if why: sys.exit("ERROR: " + why.replace("--name <name>", f"--name {a.name}"))
    words = transcript["words"]
    lang, why = resolve_lang(edit, transcript)
    try: max_duration = check_max_duration(edit.get("max_duration"))
    except ValueError as e: sys.exit(f"ERROR: {e}")
    try: hook.check(edit.get("hook"), math.inf)  # its text, style and keys before the slow part; "until" below
    except hook.HookError as e: sys.exit(f"ERROR: {e}")
    try: level = levels.of(edit)
    except levels.LevelError as e: sys.exit(f"ERROR: {e}")
    try: chs = chapters.parse(edit.get("chapters")) if preset.kind(P) == "long" else []  # a short never reads them
    except chapters.ChapterError as e: sys.exit(f"ERROR: {e}")
    try:  # the shots' form before the slow part; against the recording's length below
        views = shots_mod.views(P)
        shots_mod.check(edit.get("shots"), math.inf, views, P)
    except shots_mod.ShotsError as e: sys.exit(f"ERROR: {e}")
    try: punch.check(edit.get("punch"))  # its form before the slow part; render.py places it on the joins
    except punch.PunchError as e: sys.exit(f"ERROR: {e}")
    try: D = check_derived(edit, preset.kind(P))
    except derived.DerivedError as e: sys.exit(f"ERROR: {e}")
    print(f"language: {lang} ({why})", flush=True)
    ev.check_tools()
    try: rec = ff.probe(a.video); total = rec.duration
    except ff.FFmpegError as e: sys.exit(f"ERROR: {e}")
    try: shots = shots_mod.check(edit.get("shots"), total, views, P)
    except shots_mod.ShotsError as e: sys.exit(f"ERROR: {e}")
    try: preset.output_scale(P, edit.get("resolution"), (rec.w, rec.h))  # before the slow part; render.py uses it
    except ValueError as e: sys.exit(f"ERROR: {e}")
    if D and D.pieces[-1][1] > total + 1 / fps:
        sys.exit(f"ERROR: \"derived\" in edit.json ends at {D.pieces[-1][1]:.2f} s, past the recording's {total:.2f} s: "
                 "--video must be the long video's recording")
    zoom_refused = []
    if a.zoom and punch_applies(P, {views["default"], *(x for _, _, x in shots)} if views else None, level,
                                edit.get("punch")):  # one change of framing per join: the punch-in's
        zoom_refused = [f"cuts.py --zoom refused: the punch-in already changes the camera's framing at each join "
                        f"from level {levels.STEPS['punch'][0]} (src/vtk/punch.py). For the engine's zooms instead: "
                        "\"punch\": false in edit.json; the author's own zoom goes in \"zoom\""]
        print("  " + zoom_refused[0], flush=True)
        a.zoom = 0
    print("listening and looking...", flush=True)
    db, floor = ev.audio_energy(a.video)
    blacks, scenes = ev.visual_events(a.video)
    if a.no_scenes: scenes = []
    warnings, jcuts, held, sounds, capped = [], {}, [], [], []
    mouth = jcut.mouth_meter(a.video, P["source"]["camera_crop"], warnings)
    tail = tails.tail_meter(a.video, P["source"]["camera_crop"], warnings)
    jump = None if D else pauses.jump_meter(a.video, P["source"]["camera_crop"], warnings)
    try:
        plan, removed, maybe = decide(words, edit, total, fps, db, floor, blacks, scenes,
                                      P["subtitles"]["max_chars_per_event"], zoom=a.zoom, warnings=warnings, lang=lang,
                                      mouth=mouth, jcuts=jcuts, line_chars=P["subtitles"].get("max_chars_per_line"),
                                      jump=jump, held=held, sounds=sounds, tail=tail, capped=capped,
                                      slide=preset.has_slide(P))
    except timeline.TimelineError as e:
        sys.exit(f"cuts: {e}")
    try: hook.check(edit.get("hook"), timeline.Timeline(plan, fps).frames[0] / fps)
    except hook.HookError as e: sys.exit(f"ERROR: {e} (plan.json not written)")
    try: why_chs = chs and chapters.refusal(chs, timeline.Timeline(plan, fps))
    except chapters.ChapterError as e: sys.exit(f"ERROR: {e} (plan.json not written)")
    if why_chs:  # craft rule: the whole list goes, as YouTube does; the review falls back to one group
        warnings.append(f"chapters refused: {why_chs}. Fix \"chapters\" in edit.json and run again with --force")
        chs = []
    shot_lines = shots_mod.switches(timeline.Timeline(plan, fps), shots, views["default"])[1] if shots else []
    sw = shots_mod.switches(timeline.Timeline(plan, fps), shots, views["default"])[0] if views else None
    sfx = v.path(workspace.SFX)  # render.py's whooshes take their joins, from the level that mixes them
    cues = workspace.load(sfx) if levels.runs("sfx", level) and os.path.exists(sfx) else ()
    try: punch_lines = zoom_refused + punch_report(plan, P, fps, level, sw, edit.get("punch"), cues)
    except punch.PunchError as e: sys.exit(f"ERROR: {e} (plan.json not written)")
    bak = os.path.exists(pp)
    if bak: shutil.copyfile(pp, pp + ".bak")
    write_text(pp, json.dumps(plan, ensure_ascii=False, indent=1))
    subtitles = srt_problems(plan, P, lang, level)
    md = report(plan, removed, maybe, total, warnings, (lang, why), jcuts, held, sounds, capped, fps=fps,
                max_duration=max_duration, kind=preset.kind(P), chs=chs, shots=shot_lines, subtitles=subtitles,
                punch_lines=punch_lines, D=D)
    write_text(v.path("edit-plan.md"), md)
    print(md.splitlines()[2])
    print(f"ok: {os.path.relpath(pp, ROOT)} and edit-plan.md" + (" (the previous one is in plan.json.bak)" if bak else "")
          + (f", with {os.path.relpath(ep, ROOT)}" if edit else ", without edit.json") + ".")
    print("Review cuts and captions with the author before rendering; then write meta.json (publish-video skill).")
    for w in warnings: print("  warning:", w)
    if subtitles: print(f"  subtitles refused ({len(subtitles)} cue(s)): see \"Subtitles refused\" in edit-plan.md")


if __name__ == "__main__":
    main()
