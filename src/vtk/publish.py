#!/usr/bin/env python3
"""Validates a video's publishing metadata and generates videos/<name>/publish.md (ready to copy and paste).

The creative part (titles, description, hashtags, cover recommendation) is written by Claude in
videos/<name>/meta.json, following .claude/skills/publish-video/SKILL.md, in the language spoken in the video.
This script is the DETERMINISTIC part: checks types and platform limits (presets/publish.json), hashtag format,
the chosen cover (thumb.json + the covers thumb.py lists in covers/covers.json) and the duration, and builds the
final file.
Below the cover's edit level (edit.json "level", src/vtk/levels.py) there is no cover: meta.json needs no "cover"
(one left there is ignored, with a WARNING), thumb.json and covers/ are not checked, and publish.md says nothing about
a cover. A checklist item {"text": ..., <conditions>} in presets/publish.json is listed only when each condition holds:
"step" (that step runs at the video's level), "kind" (the video's kind), "burned_captions": true (its captions are burned
into the picture: captions.burned, edit.json "burn_captions").
Same inputs (meta.json, thumb.json, preset, video duration; a derived Short: its long video's title) = same
publish.md, byte for byte (no date).
Exits with code 1 on any ERROR: nothing is generated and an old publish.md becomes publish.md.stale.
WARNINGS go at the top of publish.md.

Hashtags: the platform reads a hashtag in lowercase (#UsarIA is #usaria), so publish.md lists each one in that form.
The optional "never_use_hashtags" (list, with or without '#') is the author's never-use list: the skill copies it from
profile/<author>/channel.md "Hashtags" (this script never reads profile/). A hashtag on it, in any case, is an ERROR.
No key = no check.

Series: the optional "series" {"name", "part", "of", "previous" (part N-1's video folder), "days" ([min, max],
default SERIES_DAYS)} adds a "Series" section: when to post (relative to the previous part, never a date), the
Related video step (a short's: YouTube links a Short to another video that way; not on a long video), the playlist and
the next part. Craft rule: SERIES_DAYS, one part every 1 to 2 days and never
two parts the same day (issue #94: part N builds on part N-1, which needs time to reach viewers before the next
one goes up). An author's other cadence lives in profile/<author>/channel.md; the skill copies it into "days". pinned_comment that does not end with '?' is a WARNING.

A derived Short (edit.json "derived", src/vtk/derived.py: a Short made from a long video) gets a "From the long video"
section: post the long video first, then the Related video step picking it, by the title it has in Studio (its
meta.json's first) and its folder's name. Its folder is only read. No folder, meta.json or title there: named by the
folder alone, with a WARNING. A Short has one Related video: in a series too, the long video takes it and the Series
section says so. A "derived" derived.parse refuses is an ERROR. A title that is the long video's own is a WARNING (a
viewer and Studio's picker can't tell the two apart, but the choice is the author's). On a long video "derived" is
ignored, with a WARNING.

Subtitles: every videos/<name>/captions.<lang>.srt (src/vtk/srt.py) is listed in a "Subtitles" section, to upload as
the video's subtitles. A long video (the video preset's "kind") without one in its spoken language is an ERROR, and
so is an .srt older than plan.json (it may hold captions the plan no longer has). Below the captions' edit level
there are none, and none is needed: a leftover .srt there is neither listed nor checked.

A short whose final video is not as long as its plan.json gives is a WARNING: the cut changed after the render.
A short (the video preset's "kind" "short", preset.kind) past presets/publish.json's short_max_duration_s is a WARNING:
YouTube makes it a regular vertical video. A long video (kind "long") is not checked: it was never a Short.

TikTok is a short's: a long video is not posted there, so its meta.json needs no "tiktok_caption" and no
"hashtags.tiktok" (either one left there is ignored, with a WARNING) and publish.md has no TikTok section.

Covers: the files of cover.variant are the ones covers/covers.json names (thumb.py writes it), and they must hold the
kind's covers, else an ERROR: a long video (the video's preset.json "kind") its 16:9, listed first (thumb.py makes
only that one by default, so no 9:16 is needed); a short both its 9:16 and its 16:9. Below the cover's edit level
covers.json is not read. Craft rule: every 16:9 cover uploaded to YouTube (the variant and cover.compare's) is
limits.youtube.thumbnail's size and under its file-size limit, else an ERROR (YouTube rejects the upload).
cover.compare (optional, long videos only): the variants to upload to YouTube's Test & Compare, 2 to
limits.youtube.test_compare_max, cover.variant among them; publish.md lists them with the steps. On a short it is an
ERROR: Test & Compare does not take Shorts.

Chapters (a long video): edit.json "chapters" (src/vtk/chapters.py) go into the YouTube description, between the text
and the hashtags, as "0:00 Title" lines at each chapter's start in final time, computed from plan.json on the video
preset's fps (the timeline final.mp4 was rendered from). Craft rule: YouTube's chapter rules (--preset's
limits.youtube.chapters, presets/publish.json by default); a list that breaks one is refused whole, as YouTube does: no
timestamps, the reason a WARNING. ERRORs: chapters without plan.json, a final video whose length is not plan.json's
(rendered from another plan: the timestamps would be wrong), a timestamp line written into meta.json's description
(they come from edit.json), a preset without limits.youtube.chapters. A long video without chapters is a WARNING. A
short never reads them.

  bin/py src/vtk/publish.py --name <name>   # video: videos/<name>/final.mp4 (or --video); covers: videos/<name>/covers (or --covers)
"""
import argparse, json, os, re, struct, sys, unicodedata
from typing import NamedTuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vtk import captions
from vtk import chapters
from vtk import derived
from vtk import ff
from vtk import lang as lng
from vtk import levels
from vtk import preset
from vtk import srt
from vtk import timeline
from vtk import video as workspace

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PRESET = "presets/publish.json"

FIELDS = {
    "titles": "list of 1 to 3 titles (the first is the recommended one)",
    "description": "YouTube description, without hashtags or timestamps (hook in the first 100 characters)",
    "tiktok_caption": "TikTok caption, without hashtags (a short's only)",
    "hashtags": '{"tiktok": [...] (a short\'s only), "youtube": [...]}, each with "#"',
    "hashtags_reason": "1 sentence: why these hashtags (or why none)",
    "cover": '{"variant": "A|B|C" (from thumb.json), "reason": "..."} (long video, optional: "compare": [...])',
}
OPTIONAL = ("youtube_tags", "pinned_comment", "notes", "lang", "never_use_hashtags", "series")
SERIES_DAYS = (1, 2)  # craft rule (docstring): one part every 1-2 days, never two the same day
# keys of the Portuguese-era meta.json: no backward compatibility, but a clear error pointing to the new name
OLD_KEYS = {"titulos": "titles", "descricao": "description", "legenda_tiktok": "tiktok_caption",
            "hashtags_motivo": "hashtags_reason", "capa": "cover", "tags_youtube": "youtube_tags",
            "comentario_fixado": "pinned_comment", "notas": "notes"}
PLATFORMS = ("tiktok", "youtube")

RX_SRT = re.compile("^" + re.escape(srt.FILE).replace(re.escape("{lang}"), r"(\w+)") + "$")  # srt.py's file name
RX_HASHTAG = re.compile(r"^#\w+$")
RX_HASH_IN_TEXT = re.compile(r"(?<![\w&/])#\w+")
RX_STAMP_LINE = re.compile(r"^[^\w\n]*\d{1,2}:\d{2}(:\d{2})?\b", re.M)  # "0:00 Intro", "(1:02:03) Demo"
RX_EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿⬀-⯿️‍]")


def nfc(x):
    """Normalizes (NFC) every string: "ã" counts as 1 character, wherever it came from."""
    if isinstance(x, str): return unicodedata.normalize("NFC", x)
    if isinstance(x, list): return [nfc(v) for v in x]
    if isinstance(x, dict): return {k: nfc(v) for k, v in x.items()}
    return x


def text(v):
    return isinstance(v, str) and v.strip() != ""


def text_list(v):
    return isinstance(v, list) and all(text(x) for x in v)


def platform_form(h):
    """A hashtag as the platform reads it: lowercase, '#' first. "#UsarIA" and "usaria" are both "#usaria"."""
    return "#" + h.strip().lstrip("#").lower()


def count(v, low=1):
    """An integer (not a bool) >= low."""
    return isinstance(v, int) and not isinstance(v, bool) and v >= low


def series_errors(s):
    """Errors of meta.json "series" (one message per problem, each starting with "series")."""
    if not isinstance(s, dict):
        return ['series must be {"name": "...", "part": N, "of": M} (optional: "previous", "days")']
    errors = []
    if not text(s.get("name")): errors.append("series.name missing or empty (the series' playlist name)")
    if not count(s.get("of")): errors.append(f"series.of must be a whole number >= 1 (got {s.get('of')!r})")
    if not count(s.get("part")): errors.append(f"series.part must be a whole number >= 1 (got {s.get('part')!r})")
    elif count(s.get("of")) and s["part"] > s["of"]: errors.append(f"series.part is {s['part']} but the series has {s['of']} parts")
    if "previous" in s and not text(s["previous"]):
        errors.append("series.previous must be the previous part's video folder name (videos/<name>)")
    d = s.get("days")
    if "days" in s and not (isinstance(d, list) and len(d) == 2 and all(count(x) for x in d) and d[0] <= d[1]):
        errors.append(f"series.days must be [min, max] whole days, 1 <= min <= max (got {d!r})")
    for k in sorted(set(s) - {"name", "part", "of", "previous", "days"}): errors.append(f"series: unknown key '{k}'")
    return errors


class LongVideo(NamedTuple):
    """The long video a derived Short comes from, as publish.md names it."""
    folder: str        # the folder's name, never its path
    title: str | None  # meta.json's first title, on one line; None when it can't be read


def long_video(edit, kind):
    """edit.json "derived" -> (LongVideo or None, errors, warnings). The warnings go into publish.md: no path in them,
    so no exception text either."""
    try:
        d = derived.parse(edit)
        if d is None: return None, [], []
        src = workspace.Video(d.source)
    except derived.DerivedError as e: return None, [str(e)], []
    except ValueError as e: return None, [f"\"derived\" in edit.json: \"from\" {e}"], []
    if kind == "long":
        return None, [], ["\"derived\" in edit.json ignored: only a Short is derived from a long video, and this "
                          "video's preset is a long one's"]
    title = why = None
    try:
        with open(src.path("meta.json"), encoding="utf-8") as f: M = json.load(f)
        ts = M.get("titles") if isinstance(M, dict) else None
        if isinstance(ts, list) and ts and text(ts[0]): title = " ".join(nfc(ts[0]).split())
        else: why = "its meta.json has no title"
    except FileNotFoundError:
        why = "it has no meta.json" if os.path.isdir(src.dir) else "the folder is not there"
    except (OSError, ValueError): why = "its meta.json is unreadable"
    warnings = [] if title else [f"the long video `{src.name}` is named by its folder only: {why}. In Studio, look for "
                                 "the title it was posted with"]
    return LongVideo(src.name, title), [], warnings


def related_video_step(pick, what):
    """The Related video step (issue #94). pick: the video, as the author finds it; what: the one that must be up."""
    return (f"- Related video (YouTube Shorts): YouTube Studio > Content > open this Short > Related video: "
            f"pick {pick} > Save (needs advanced features; {what} must be public or unlisted).")


def long_video_section(src):
    """publish.md's "From the long video" block of a derived Short. src: LongVideo."""
    folder = f"folder `{src.folder}`"
    made, pick = ((f"\"{src.title}\" ({folder})", f"\"{src.title}\"") if src.title else
                  (f"the video in {folder}", f"the long video ({folder})"))
    return (f"Made from {made}.\n\n- When: after the long video is up; the Related video step needs it.\n"
            + related_video_step(pick, "the long video") + "\n")


def series_section(s, kind="short", from_long=False):
    """publish.md's "Series" block. Dates are relative to the previous part (no date from today: same input, same file).
    kind: the video's (preset.kind); the Related video step is a Short's, so a long video gets none. from_long: a
    derived Short, whose one Related video is the long video."""
    part, of = s["part"], s["of"]
    lo, hi = s.get("days", SERIES_DAYS)
    days = f"{lo} day" if lo == hi == 1 else f"{lo} days" if lo == hi else f"{lo} to {hi} days"
    o = [f"**{s['name']}**: part {part} of {of}.\n"]
    o.append("- When: " + ("post it first; every later part waits for it." if part == 1 else
                           f"{days} after part {part - 1} is up. Never two parts the same day."))
    if part > 1 and from_long:
        o.append(f"- Related video: not part {part - 1}. A Short has only one, and here it is the long video (see "
                 "\"From the long video\").")
    elif part > 1 and kind == "short":
        prev = f"`{s['previous']}`" if s.get("previous") else f"part {part - 1}"
        o.append(related_video_step(prev, f"part {part - 1}"))
    o.append(f"- Playlist: add it to the playlist \"{s['name']}\""
             + (" (create it with this part)." if part == 1 else ", with the other parts."))
    o.append(f"- Next: part {part + 1} of {of}. Once it is up, point the pinned comment to it." if part < of else
             "- Next: none, this is the last part.")
    return "\n".join(o) + "\n"


def cover_list(used, var, kind="short"):
    """[(format, file)] of variant var as thumb.py made them (covers/covers.json "file"), the 16:9 first on a long
    video. Empty when covers.json does not list it (missing, or written before it named the files)."""
    fs = (used or {}).get(var) or {}
    order = ("youtube", "vertical") if kind == "long" else ("vertical", "youtube")
    return [(f, fs[f]["file"]) for f in order if isinstance(fs.get(f), dict) and fs[f].get("file")]


def png_info(path):
    """((w, h) from the PNG header, or None when the file is not a PNG; its size in bytes)."""
    with open(path, "rb") as f: head = f.read(24)
    ok = head[:8] == b"\x89PNG\r\n\x1a\n" and head[12:16] == b"IHDR"
    return (struct.unpack(">II", head[16:24]) if ok else None), os.path.getsize(path)


def thumbnail_errors(name, size, nbytes, P):
    """Errors of a 16:9 cover against YouTube's custom thumbnail (P's limits.youtube.thumbnail): its size (None:
    not a PNG) and its bytes. thumb.py runs the same check before writing."""
    T, errors = P["limits"]["youtube"]["thumbnail"], []
    if size is None: errors.append(f"{name} is not a PNG (run thumb.py)")
    elif tuple(size) != (T["w"], T["h"]):
        errors.append(f"{name} is {size[0]}x{size[1]}: YouTube's thumbnail is {T['w']}x{T['h']}")
    if nbytes > T["max_bytes"]:
        errors.append(f"{name} is {nbytes} bytes, over YouTube's thumbnail limit of {T['max_bytes']}")
    return errors


NEEDED = {"short": ("vertical", "youtube"), "long": ("youtube",)}  # the covers a video of that kind must have
RATIO = {"vertical": "9:16", "youtube": "16:9"}


def cover_errors(var, used, covers, P, kind, fmt=None):
    """Errors of the covers of variant var (only its fmt one, when given): its kind's covers (NEEDED: a long video's
    16:9; a short's 9:16 and 16:9) listed in covers.json, present in covers/ ({file: png_info}), and each 16:9 within
    YouTube's thumbnail limits."""
    have = dict(cover_list(used, var, kind))
    if not have and fmt is None:
        return [f"covers/covers.json lists no cover of variant '{var}' (run thumb.py)"]
    errors = [f"covers/covers.json lists no {RATIO[f]} cover of variant '{var}', which a {kind} video needs (run "
              "thumb.py)" for f in ((fmt,) if fmt else NEEDED[kind]) if f not in have]
    for which, f in have.items():
        if fmt not in (None, which): continue
        if f not in covers: errors.append(f"cover not found: {f} (run thumb.py)")
        elif which == "youtube": errors += thumbnail_errors(f, *covers[f], P)
    return errors


def tiktok_caption(M):
    hs = M["hashtags"]["tiktok"]
    return M["tiktok_caption"] + ("\n\n" + " ".join(hs) if hs else "")


def youtube_description(M, stamps=()):
    """The description as pasted: the text, a long video's chapter lines (chapter_stamps), the hashtags."""
    hs = M["hashtags"]["youtube"]
    return (M["description"] + ("\n\n" + "\n".join(stamps) if stamps else "")
            + ("\n\n" + " ".join(hs) if hs else ""))


def other_cut(dur, tl, fps):
    """Why a final video of dur s is not the plan's timeline tl, or None: one frame, plus dur's rounding to 0.1 s."""
    if abs(dur - tl.duration) <= 1 / fps + 0.05: return None
    return (f"the final video lasts {dur:.1f} s but plan.json gives {tl.duration:.1f} s: rendered from another plan? "
            "Render it again")


def short_plan_warnings(v, dur, errors):
    """A short's final video against its plan.json (none: not checked): the texts and covers may be of the old cut."""
    if dur is None or not os.path.exists(v.path(workspace.PLAN)): return []
    fps = preset.fps(v.preset())
    try: why = other_cut(dur, timeline.Timeline(read_json(v.path(workspace.PLAN), "plan.json", errors) or [], fps), fps)
    except timeline.TimelineError: return []
    return [f"{why}, and check that the texts and the cover still fit the new cut"] if why else []


def chapter_stamps(edit, plan, fps, dur, limits):
    """A long video's chapter lines for the description -> (stamps, errors, warnings). edit: edit.json; plan:
    plan.json or None (missing); fps: the video preset's; dur: final video seconds or None (not checked); limits: the
    publish preset's limits.youtube.chapters, or None when it has none (an ERROR)."""
    try: chs = chapters.parse(edit.get("chapters"))
    except chapters.ChapterError as e: return [], [str(e)], []
    if not chs:
        return [], [], ["no \"chapters\" in edit.json: the description has no chapter timestamps (the edit-video "
                        "skill proposes them from the transcript)"]
    if plan is None:
        return [], ["plan.json is missing: the chapter timestamps are computed from it (run cuts.py)"], []
    try: tl = timeline.Timeline(plan, fps)
    except timeline.TimelineError as e: return [], [f"plan.json: {e}"], []
    if dur is not None and (why := other_cut(dur, tl, fps)):
        return [], [f"{why}: the chapter timestamps follow plan.json"], []
    if not isinstance(limits, dict) or not {"min_count", "min_seconds"} <= set(limits):
        return [], ["the publish preset (--preset) has no limits.youtube.chapters {\"min_count\", \"min_seconds\"}: "
                    "the chapter rules can't be checked"], []
    why = chapters.refusal(chs, tl, limits)
    if why:
        return [], [], [f"chapters refused, the description has no timestamps: {why}. Fix \"chapters\" in edit.json "
                        "and run publish.py again"]
    return chapters.stamps(chs, tl), [], []


def tags_total(tags):
    """How YouTube counts the tags field: commas between them + 2 quotes on each tag with a space."""
    return len(",".join(tags)) + 2 * sum(1 for t in tags if " " in t)


def duration(video):
    """Duration in seconds (1 decimal) via ff.probe. Raises ValueError with a readable message."""
    if not os.path.isfile(video):
        raise ValueError(f"video not found: {video}")
    try:
        return round(ff.probe(video).duration, 1)
    except ff.FFmpegError as e:
        raise ValueError(f"could not read the duration of {video}: {e}")


def validate(M, P, dur=None, thumb=None, covers=None, spoken=None, cover=True, used=None, kind="short", stamps=(),
             source=None):
    """Checks meta.json (already NFC) against the preset. Returns (errors, warnings).
    dur: seconds or None (not checked); thumb: thumb.json or None (missing); covers: {file in covers/: png_info} or
    None (no folder); spoken: the video's language from lang.resolve (edit.json, transcript.json, detection), or None
    (not checked); cover: False below the cover's level: "cover", thumb and covers are not checked; used:
    covers/covers.json (thumb.py), which names the covers; kind: the video preset's (preset.kind):
    the Shorts length warning and the TikTok fields are a "short"'s only, a long video takes cover.compare and lists
    the 16:9 first;
    stamps: a long video's chapter lines (chapter_stamps), counted in the description and checked like its text;
    source: a derived Short's LongVideo: a title that is its own is a warning, and a series part needs no "previous"."""
    errors, warnings = [], []
    if not isinstance(M, dict):
        return ["meta.json must be a JSON object {...}"], []
    old = sorted(k for k in M if k in OLD_KEYS)
    if old:
        return [f"meta.json uses the old Portuguese key '{k}': rename it to '{OLD_KEYS[k]}'" for k in old], []
    has = lambda k: k in M and M[k] not in ("", [], {}, None)
    tiktok = kind != "long"
    plats = PLATFORMS if tiktok else ("youtube",)
    if not tiktok:
        h = M["hashtags"] if isinstance(M.get("hashtags"), dict) else {}
        left = [k for k, val in (("tiktok_caption", M.get("tiktok_caption")), ("hashtags.tiktok", h.get("tiktok")))
                if val not in ("", [], {}, None)]
        if left:
            warnings.append(f"{', '.join(left)} in meta.json ignored: a long video is not posted to TikTok (publish.md "
                            "has no TikTok section): remove it")
    for k in FIELDS:
        if k == "cover" and not cover: continue
        if k == "tiktok_caption" and not tiktok: continue
        if not has(k): errors.append(f"required field missing or empty: {k} ({FIELDS[k]})")
    for k in ("description", "tiktok_caption", "hashtags_reason"):
        if k == "tiktok_caption" and not tiktok: continue
        if has(k) and not text(M[k]): errors.append(f"{k} must be text")
    t = M.get("titles")
    if has("titles") and not (isinstance(t, list) and 1 <= len(t) <= 3 and text_list(t)):
        errors.append("titles must be a list of 1 to 3 non-empty texts")
    h = M.get("hashtags")
    if has("hashtags"):
        if not isinstance(h, dict): errors.append('hashtags must be {"tiktok": [...], "youtube": [...]}')
        else:
            for p in sorted(set(h) - set(PLATFORMS)): errors.append(f"hashtags: unknown platform '{p}' (use {', '.join(PLATFORMS)})")
            for p in plats:
                if p not in h: errors.append(f"hashtags.{p} missing (empty list [] if there are none)")
                elif not (isinstance(h[p], list) and all(isinstance(x, str) for x in h[p])): errors.append(f"hashtags.{p} must be a list of texts")
    c = M.get("cover")
    if "cover" in M and not cover:
        warnings.append("\"cover\" in meta.json ignored: this video's edit level makes no cover")
    elif has("cover"):
        if not isinstance(c, dict): errors.append('cover must be {"variant": "...", "reason": "..."}')
        else:
            for k in ("variant", "reason"):
                if not text(c.get(k)): errors.append(f"cover.{k} missing or empty")
            if "compare" in c and not text_list(c["compare"]):
                errors.append("cover.compare must be a list of thumb.json variant names (YouTube Test & Compare)")
    if "youtube_tags" in M and not text_list(M["youtube_tags"]):
        errors.append("youtube_tags must be a list of non-empty texts")
    for k in ("pinned_comment", "notes"):
        if k in M and not isinstance(M[k], str): errors.append(f"{k} must be text")
    if "never_use_hashtags" in M and not text_list(M["never_use_hashtags"]):
        errors.append("never_use_hashtags must be a list of non-empty texts (the hashtags, with or without '#')")
    if "series" in M: errors += series_errors(M["series"])
    if "lang" in M and M["lang"] not in lng.supported():
        errors.append(f"lang must be one of {', '.join(lng.supported())} (got {M['lang']!r})")
    elif "lang" in M and spoken and M["lang"] != spoken:
        errors.append(f"lang is {M['lang']!r} but the video is spoken in {spoken!r} (edit.json, transcript.json or detected from its words): "
                      "titles, description and caption must be in the spoken language")
    for k in sorted(set(M) - set(FIELDS) - set(OPTIONAL)): warnings.append(f"unknown field in meta.json (ignored): {k}")
    if errors:
        return errors, warnings

    never = {platform_form(x) for x in M.get("never_use_hashtags", [])}
    L, H = P["limits"], P["hashtags"]
    yt, tt = L["youtube"], L["tiktok"]
    for i, t in enumerate(M["titles"], 1):
        if len(t) > yt["title_max"]: errors.append(f"title {i} has {len(t)} characters (max {yt['title_max']})")
        elif len(t) > yt["title_visible_feed"]:
            warnings.append(f"title {i} has {len(t)} characters; the feed only shows ~{yt['title_visible_feed']}. Put the key point first.")

    same = lambda t: " ".join(t.split()).casefold()
    if source and source.title:
        warnings += [f"title {i} is the long video's own ({source.title!r}): give the Short a title for what it says"
                     for i, t in enumerate(M["titles"], 1) if same(t) == same(source.title)]

    texts = [(f"title {i}", t) for i, t in enumerate(M["titles"], 1)] + [("description", M["description"])]
    if tiktok: texts.append(("tiktok_caption", M["tiktok_caption"]))
    if stamps: texts.append(("chapters", "\n".join(stamps)))
    stamp = kind == "long" and RX_STAMP_LINE.search(M["description"])
    if stamp:
        errors.append(f"description has a timestamp line ({stamp.group(0)!r}...): the "
                      "chapter timestamps come from edit.json \"chapters\" (publish.py adds them); remove it")
    for name, s in texts:
        found = RX_HASH_IN_TEXT.findall(s)
        if found: errors.append(f"{name} has a hashtag in the text {found}: hashtags go only in the hashtag lists")
        if name != "tiktok_caption" and re.search("[<>]", s): errors.append(f"{name} has '<' or '>' (YouTube does not accept them)")
    with_emoji = [n for n, s in texts if RX_EMOJI.search(s)]
    if with_emoji: warnings.append(f"emoji in {', '.join(with_emoji)}: the platform may count differently (check the limit when pasting)")

    for p in plats:
        hs = M["hashtags"][p]
        bad = [x for x in hs if not RX_HASHTAG.match(x)]
        if bad: errors.append(f"invalid hashtags in {p} (need '#' and no space/punctuation): {bad}")
        seen, rep = set(), []
        for x in hs:
            if x.casefold() in seen: rep.append(x)
            seen.add(x.casefold())
        if rep: errors.append(f"repeated hashtags in {p} (case-insensitive): {rep}")
        banned = [x for x in hs if platform_form(x) in never]
        if banned: errors.append(f"never-use hashtags in {p} (never_use_hashtags, case-insensitive): {banned}")
        if hs and not (H["recommended_min"] <= len(hs) <= H["recommended_max"]):
            warnings.append(f"{p}: {len(hs)} hashtags (recommended {H['recommended_min']} to {H['recommended_max']}). If on purpose, explain it in hashtags_reason.")
    if len(M["hashtags"]["youtube"]) > yt["hashtags_max"]:
        errors.append(f"{len(M['hashtags']['youtube'])} hashtags on YouTube (max {yt['hashtags_max']}): above that all of them are ignored")

    n = len(tiktok_caption(M)) if tiktok else 0
    if n > tt["caption_max"]: errors.append(f"TikTok caption + hashtags has {n} characters (max {tt['caption_max']})")
    d = youtube_description(M, stamps)
    if len(d) > yt["description_max"]: errors.append(f"description + hashtags has {len(d)} characters (max {yt['description_max']})")
    elif len(d.encode("utf-8")) > yt["description_max"]:
        warnings.append(f"description + hashtags has {len(d.encode('utf-8'))} bytes in UTF-8 (> {yt['description_max']}); if the limit is in bytes, YouTube truncates it")
    if M.get("pinned_comment", "").strip() and not M["pinned_comment"].rstrip().endswith("?"):
        warnings.append("pinned_comment does not end with '?': end it with a yes/no question (one tap to answer)")
    s = M.get("series")
    if s and s["part"] > 1 and "previous" not in s and not source:
        warnings.append(f"series part {s['part']} has no \"previous\" (part {s['part'] - 1}'s video folder): "
                        "publish.md cannot name the related video")
    tg = M.get("youtube_tags", [])
    if tags_total(tg) > yt["tags_total_max"]:
        errors.append(f"YouTube tags add up to {tags_total(tg)} characters, counting commas and quotes on tags with a space (max {yt['tags_total_max']})")

    if dur is not None:
        if dur <= 0: errors.append(f"video duration is {dur:.1f} s: empty or corrupted file")
        elif kind == "short" and dur > yt["short_max_duration_s"]:
            warnings.append(f"video is {dur:.1f} s long: above {yt['short_max_duration_s']} s, YouTube does not treat it as a Short (it becomes a regular vertical video).")

    if not cover:
        return errors, warnings
    var, reason = M["cover"]["variant"], M["cover"]["reason"]
    if reason.strip().upper().startswith("PROVIS"):
        errors.append("cover still provisional: look at the thumb.py covers and update cover.variant and cover.reason")
    names = None
    if thumb is None:
        errors.append("the video's thumb.json is missing: the cover is chosen among its variants")
    else:
        names = [v.get("name") for v in thumb.get("variants") or [] if isinstance(v, dict)]
        if var not in names:
            opts = names or 'none; add "variants" to thumb.json'
            errors.append(f"cover variant '{var}' does not exist in thumb.json (variants: {opts})")
    if covers is None:
        errors.append("covers folder not found (run thumb.py; an old capas/ folder must be regenerated as covers/)")
    else:
        errors += cover_errors(var, used, covers, P, kind)
    cmp, most = M["cover"].get("compare"), yt["test_compare_max"]
    if cmp is not None and kind != "long":
        errors.append("cover.compare is YouTube's Test & Compare, which does not take Shorts: remove it")
    elif cmp is not None and not (2 <= len(cmp) <= most and len(set(cmp)) == len(cmp) and var in cmp):
        errors.append(f"cover.compare must list 2 to {most} different variants, cover.variant '{var}' among them "
                      f"(YouTube's Test & Compare takes up to {most}; got {cmp})")
    elif cmp is not None:
        for name in cmp:
            if name == var: continue
            if names is not None and name not in names:
                errors.append(f"cover.compare: variant '{name}' does not exist in thumb.json (variants: {names})")
            elif covers is not None:
                errors += cover_errors(name, used, covers, P, kind, "youtube")
    return errors, warnings


def subtitles(v, spoken, long, level):
    """(the .srt files of v's folder, sorted; errors): a long video needs the spoken language's (any, when the
    language is unknown), and none may be older than plan.json. Below the captions' level: none, and no error (a
    leftover .srt is not this edit's)."""
    if not levels.runs("captions", level):
        return [], []
    names = sorted(f for f in os.listdir(v.dir) if RX_SRT.match(f)) if os.path.isdir(v.dir) else []
    errors = []
    if long and not any(spoken in (None, RX_SRT.match(f).group(1)) for f in names):
        errors.append(f"a long video's subtitles are missing: captions.{spoken or '<lang>'}.srt (the final render.py "
                      f"writes it; or run srt.py --name {v.arg})")
    plan = v.path(workspace.PLAN)
    for f in names:
        if os.path.exists(plan) and os.path.getmtime(v.path(f)) < os.path.getmtime(plan):
            errors.append(f"{f} is older than plan.json: run srt.py --name {v.arg} (or the final render.py) again")
    return names, errors


def cover_section(M, thumb, used, kind="short"):
    """publish.md's "Cover" section: the variant's files as covers.json names them (the 16:9 first on a long video)
    and how to use them (long: the YouTube thumbnail or Test & Compare steps)."""
    var = M["cover"]["variant"]
    files = cover_list(used, var, kind)
    vinfo = next((v for v in (thumb or {}).get("variants") or [] if isinstance(v, dict) and v.get("name") == var), None)
    o = ["## Cover\n", f"**Recommended: variant {var}.** {M['cover']['reason']}\n"]
    if files:
        label = {"vertical": "vertical", "youtube": "YouTube"}
        o.append("- Files: " + " and ".join(f"`{f}` ({label[fmt]})" for fmt, f in files))
    t = ((used or {}).get(var) or {}).get("vertical", {}).get("time_s")
    if t is None and vinfo and isinstance(vinfo.get("vertical"), dict):
        t = vinfo["vertical"].get("time_s")
    if isinstance(t, (int, float)) and not isinstance(t, bool) and (kind != "long" or "vertical" in dict(files)):
        o.append(f"- TikTok: in the cover editor, pick the frame at ~{t:g} s (the frame used in variant {var}).")
    if kind == "long":
        return o + [long_cover_steps(M, used, var)]
    o.append("- YouTube: upload the 16:9 cover as a custom thumbnail. _For Shorts, check whether Studio accepts a custom thumbnail in your case (not verified)._\n")
    return o


def long_cover_steps(M, used, var):
    """publish.md's YouTube thumbnail step of a long video: one 16:9 cover, or cover.compare's for Test & Compare."""
    cmp = M["cover"].get("compare")
    if not cmp:
        f = dict(cover_list(used, var, "long")).get("youtube", "the 16:9 cover")
        return f"- YouTube: Studio > Content > the video > Details > Thumbnail > Upload file: `{f}`.\n"
    up = [dict(cover_list(used, n, "long")).get("youtube", n) for n in [var] + [n for n in cmp if n != var]]
    return (f"- YouTube Test & Compare ({len(up)} thumbnails): Studio > Content > the video > Details > Thumbnail > "
            "Test & compare, upload " + ", ".join(f"`{f}`" for f in up) + " > Done. YouTube shows each to a share "
            "of the viewers and keeps the one with the most watch time; the result (a winner, Preferred, or None when "
            "they perform alike) can take up to 2 weeks.\n")


def checklist(P, level, kind="short", burned=True):
    """The preset's checklist for this video: a {"text", ...} item only when each of its conditions holds: "step"
    (levels.runs at this level), "kind" (the video's), "burned_captions": true (burned: its captions are burned in)."""
    holds = lambda c: (("step" not in c or levels.runs(c["step"], level)) and c.get("kind", kind) == kind
                       and (burned or not c.get("burned_captions")))
    return [c if isinstance(c, str) else c["text"] for c in P["checklist"] if isinstance(c, str) or holds(c)]


def render(name, M, P, dur, thumb, warnings, used=None, level=levels.DEFAULT, kind="short", subs=(), stamps=(),
           burned=True, source=None):
    """Builds publish.md. Depends only on the inputs (no date, no absolute path).
    used: covers/covers.json from thumb.py (the files and actual times, including the neutral-face "auto" ones);
    level: the edit level: no cover section below the cover's; kind: the video's (preset.kind), for cover_section
    and the TikTok section (a short's only); subs: the .srt file names (subtitles()); stamps: a long video's chapter
    lines, in the description; burned: the captions are burned into the picture (checklist());
    source: a derived Short's LongVideo."""
    yt, tt = P["limits"]["youtube"], P["limits"]["tiktok"]
    clip = lambda s, n: " ".join(s[:n].split()) + ("…" if len(s) > n else "")  # on a single line
    mmss = lambda s: f"{int(round(s)) // 60}:{int(round(s)) % 60:02d}"
    o = [f"# Publish — {name}\n"]
    o.append("_Generated by `publish.py`" + (f" · language {M['lang']}" if M.get("lang") else "")
             + (f" · duration {mmss(dur)}" if dur else "") + "_\n")
    if warnings:
        o.append("> [!warning] Warnings\n" + "\n".join(f"> - {x}" for x in warnings) + "\n")
    if levels.runs("cover", level): o += cover_section(M, thumb, used, kind)
    if kind != "long":
        o.append("## TikTok\n")
        o.append("Caption (paste all of it):\n\n```text\n" + tiktok_caption(M) + "\n```\n")
        o.append(f"Before \"more\" (~{tt['caption_visible']} characters): {clip(M['tiktok_caption'], tt['caption_visible'])}\n")
    o.append("## YouTube\n")
    o.append("**Recommended title:**\n\n```text\n" + M["titles"][0] + "\n```\n")
    if len(M["titles"]) > 1:
        o.append("Alternatives:\n" + "\n".join(f"- {t}" for t in M["titles"][1:]) + "\n")
    how = f"the first {yt['hashtags_above_title']} hashtags may appear above the title"
    if kind != "long": how += ", not verified for Shorts"
    elif stamps: how += f"; its {len(stamps)} timestamps make the video's chapters"
    o.append(f"Description (paste all of it; {how}):\n\n```text\n" + youtube_description(M, stamps) + "\n```\n")
    o.append(f"Before \"more\" (~{yt['description_visible']} characters): {clip(M['description'], yt['description_visible'])}\n")
    if M.get("youtube_tags"): o.append("Tags (hidden Studio field):\n\n```text\n" + ", ".join(M["youtube_tags"]) + "\n```\n")
    if M.get("pinned_comment"): o.append("Pinned comment:\n\n```text\n" + M["pinned_comment"] + "\n```\n")
    if subs:
        o.append("## Subtitles\n\n" + "\n".join(
            f"- `{f}`: upload it as the video's subtitles (YouTube Studio > Subtitles > the video's language > "
            "Upload file > With timing)." for f in subs) + "\n")
    if source: o.append("## From the long video\n\n" + long_video_section(source))
    if M.get("series"): o.append("## Series\n\n" + series_section(M["series"], kind, from_long=bool(source)))
    o.append("## Hashtags: why\n\n" + M["hashtags_reason"] + "\n")
    read_as = [f"- {label}: " + " ".join(f"`{platform_form(h)}`" for h in M["hashtags"][p])
               for p, label in (("tiktok", "TikTok"), ("youtube", "YouTube"))
               if M["hashtags"].get(p) and (p != "tiktok" or kind != "long")]
    if read_as:
        o.append("As the platform reads them (lowercase; check for an accidental word across the joins):\n\n"
                 + "\n".join(read_as) + "\n")
    if M.get("notes"): o.append("## Notes\n\n" + M["notes"] + "\n")
    o.append("## Before posting\n\n" + "\n".join(f"- [ ] {c}" for c in checklist(P, level, kind, burned)) + "\n")
    return "\n".join(o)


def read_json(path, label, errors):
    try:
        with open(path, encoding="utf-8") as f: return json.load(f)
    except (OSError, ValueError) as e:
        errors.append(f"{label} unreadable ({path}): {e}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Validates videos/<name>/meta.json and generates publish.md")
    ap.add_argument("--name", required=True, help="folder videos/<name>/ (or absolute path of the folder)")
    ap.add_argument("--video", help="final mp4, checks the duration (default: videos/<name>/final.mp4)")
    ap.add_argument("--covers", help="folder with the thumb.py covers (default: videos/<name>/covers)")
    ap.add_argument("--preset", default=PRESET)
    ap.add_argument("--out", help="default: videos/<name>/publish.md")
    a = ap.parse_args(argv)

    v = workspace.fill(ap, a, {"video": workspace.FINAL})
    out = os.path.abspath(a.out) if a.out else v.path("publish.md")
    covers = a.covers or v.path("covers")
    mp, tp = v.path("meta.json"), v.path(workspace.THUMB)
    errors, warnings = [], []

    P = read_json(a.preset if os.path.isabs(a.preset) else os.path.join(ROOT, a.preset), "preset", errors)
    M = None
    if not os.path.exists(mp):
        errors.append(f"{mp} is missing. Required fields:\n" + "\n".join(f"  - {k}: {v}" for k, v in FIELDS.items())
                      + f"\nOptional: {', '.join(OPTIONAL)}. Rules: .claude/skills/publish-video/SKILL.md")
    else:
        M = read_json(mp, "meta.json", errors)
    thumb = read_json(tp, "thumb.json", errors) if os.path.exists(tp) else None
    dur = None
    try: dur = duration(a.video)
    except ValueError as e: errors.append(str(e))
    def optional_json(f):
        return (read_json(v.path(f), f, errors) if os.path.exists(v.path(f)) else None) or {}
    edit, transcript = optional_json("edit.json"), optional_json("transcript.json")
    level = levels.DEFAULT
    try: level = levels.of(edit)
    except levels.LevelError as e: errors.append(f"{v.path('edit.json')}: {e}")
    skipped = levels.skipped("cover", level)
    if skipped: print(f"publish: {skipped}")
    spoken = why_unchecked = None
    try: spoken, _ = lng.resolve(edit, transcript)  # the language cuts.py used
    except lng.Undetected as e:  # too little text to tell: warn (issue #20's decision)
        why_unchecked = str(e) if os.path.exists(v.path("transcript.json")) else \
            "no transcript.json and no \"lang\" in edit.json"
    except ValueError as e:  # unsupported code: cuts.py refuses it, so publish does too
        errors.append(str(e))
    kind = "short"
    try: kind = preset.kind(v.preset())
    except (OSError, ValueError, SystemExit) as e:  # a missing base, a bad "kind": reported with the rest
        errors.append(f"video preset unreadable ({v.preset_path()}): {e}")
    burned = True
    try: burned = captions.burned({"kind": kind}, edit)
    except ValueError as e: errors.append(str(e))
    stamps, chapter_warnings, plan_warnings = [], [], []
    if kind == "long":  # a short never reads its chapters
        pp = v.path(workspace.PLAN)
        plan = read_json(pp, "plan.json", errors) if os.path.exists(pp) else None
        if plan is not None or not os.path.exists(pp):  # an unreadable plan.json is read_json's error already
            try: limits = P["limits"]["youtube"]["chapters"]
            except (KeyError, TypeError): limits = None  # chapter_stamps makes it an ERROR
            stamps, e2, chapter_warnings = chapter_stamps(edit, plan, preset.fps(v.preset()), dur, limits=limits)
            errors += e2
    else:
        try: plan_warnings = short_plan_warnings(v, dur, errors)
        except (OSError, ValueError, SystemExit): pass  # an unreadable preset: reported above
    source, e2, source_warnings = long_video(edit, kind)
    errors += e2
    cj = os.path.join(covers, "covers.json")  # thumb.py's list of the covers it made
    used = read_json(cj, "covers/covers.json", errors) if not skipped and os.path.exists(cj) else None
    subs, e2 = subtitles(v, spoken, kind == "long", level)
    errors += e2
    if M is not None and P is not None:
        M = nfc(M)
        files = ({f: png_info(os.path.join(covers, f)) for f in os.listdir(covers)
                  if os.path.isfile(os.path.join(covers, f))} if os.path.isdir(covers) else None)
        e2, warnings = validate(M, P, dur, thumb, files, spoken, cover=not skipped, used=used, kind=kind, stamps=stamps,
                                source=source)
        errors += e2
        warnings += plan_warnings + chapter_warnings + source_warnings
        if why_unchecked and isinstance(M, dict) and M.get("lang"):
            warnings.append(f"language not checked (lang {M['lang']!r} in meta.json): {why_unchecked}")

    stale = out + ".stale"
    if errors:
        print("\n".join("ERROR: " + e for e in errors))
        if os.path.exists(out):
            os.replace(out, stale)
            print(f"old {os.path.basename(out)} renamed to {os.path.basename(stale)} (do not use it: it does not match the current meta.json)")
        return 1
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(render(v.name, M, P, dur, thumb, warnings, used, level, kind, subs=subs, stamps=stamps, burned=burned,
                       source=source))
    os.replace(tmp, out)
    if os.path.exists(stale): os.remove(stale)
    print(f"ok: {out}  ({len(warnings)} warning(s))")
    for x in warnings: print("  WARNING:", x)
    return 0


if __name__ == "__main__":
    sys.exit(main())
