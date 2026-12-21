#!/usr/bin/env python3
"""The performance log: videos/<name>/stats.json, a video's numbers at 48 h and 7 days, compared across videos.

Shorts have no A/B test, so a hook, cover or length is judged by comparing videos at the same age, with what each one
used kept next to its numbers. A long video's covers have YouTube's Test & Compare (publish.py, cover.compare), which
judges the cover inside the video; its hook, title and length are still judged against other long videos.
Local only: nothing is fetched. The numbers come from what the author pastes (a YouTube Studio screenshot or an Ask
Studio answer); the agent reads them and writes them with `set`. A value not legible in what was pasted is left out
(null), never guessed.

stats.json:
    {"used": {"hook": "boxed", "cover": "A", "title": "...", "title_pattern": "comparison", "duration_s": 42.3},
     "snapshots": {"48h": {"date": "2026-12-08", "views": 1200, "viewed_pct": 71.5, "avg_viewed_pct": 88,
                           "drops_s": [2.5, 11]},
                   "7d": {...}}}

- used: what the video tried, filled by `set` from the video's files. hook: edit.json "hook" style, or "none";
  cover: meta.json cover.variant; title: meta.json's first title (the one posted); duration_s: final.mp4's length;
  title_pattern: the publish-video skill's pattern the posted title follows (TITLE_PATTERNS, given with
  --title-pattern; "other" when none fits). A value the files don't have is null.
- snapshots: at most one per AGES. date: the day the numbers were read (YYYY-MM-DD, required). views: whole number
  >= 0. viewed_pct: "Viewed (vs. swiped away)" %, 0-100, a short's only (below). avg_viewed_pct: average percentage viewed, >= 0
  (a Short replayed in a loop shows more than 100 in Studio: kept as shown). drops_s: the second(s) of the final
  video where the retention curve drops. A long video's only (below): impressions (whole number >= 0), ctr_pct
  (impressions click-through rate %, 0-100) and avg_view_s (average view duration, seconds >= 0; `set` takes
  Studio's m:ss or h:mm:ss too). Any metric may be null (not legible).
Every write is validated (validate()); an invalid one exits and the file is left as it was.

The video's kind is its preset's "kind" (preset.kind, read from the folder, not stored). Each kind has its own metrics
(KIND_METRICS): "Viewed (vs. swiped away)" is the Shorts feed's, so a long video (kind "long") has none; impressions,
click-through rate and average view duration are the long video's (a thumbnail clicked in browse and search), so a
short has none. `set` refuses a metric of the other kind and writes only its kind's; `compare` lists long videos in
their own table with their own columns (a short's numbers and a long video's don't compare).

    python3 src/vtk/stats.py set --name <name> --age 48h --date 2026-12-08 --views 1200 --viewed 71.5 \\
        --avg-viewed 88 --drops 2.5,11 --title-pattern comparison
    python3 src/vtk/stats.py set --name <long> --age 7d --date 2026-12-13 --views 900 --impressions 15000 \\
        --ctr 4.8 --avg-duration 3:24 --avg-viewed 41 --drops 30,95
    python3 src/vtk/stats.py compare            # every video: all 48 h snapshots side by side, then all 7 d ones
    python3 src/vtk/stats.py compare --age 7d   # one age only
"""
import argparse, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vtk import preset
from vtk import publish
from vtk import video as workspace

AGES = ("48h", "7d")
TITLE_PATTERNS = ("comparison", "warning", "release", "search", "other")  # publish-video skill, "Title"
USED = ("hook", "cover", "title", "title_pattern", "duration_s")
KIND_METRICS = {"short": ("views", "viewed_pct", "avg_viewed_pct", "drops_s"),
                "long": ("views", "impressions", "ctr_pct", "avg_view_s", "avg_viewed_pct", "drops_s")}
METRICS = tuple(dict.fromkeys(m for ms in KIND_METRICS.values() for m in ms))  # every kind's, each once
RX_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
FILE = "stats.json"


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def snapshot_errors(age, s, kind="short"):
    """Errors of one snapshot (each message starts with its age). kind: the video's; a metric of another kind's
    (KIND_METRICS) is refused when it holds a value."""
    if not isinstance(s, dict):
        return [f"{age}: must be an object"]
    errors = []
    if not (isinstance(s.get("date"), str) and RX_DATE.match(s["date"])):
        errors.append(f"{age}.date must be the day the numbers were read, YYYY-MM-DD (got {s.get('date')!r})")
    v = s.get("views")
    if v is not None and not (isinstance(v, int) and not isinstance(v, bool) and v >= 0):
        errors.append(f"{age}.views must be a whole number >= 0 or null (got {v!r})")
    p = s.get("viewed_pct")
    if p is not None and not (_number(p) and 0 <= p <= 100):
        errors.append(f"{age}.viewed_pct must be a percentage 0-100 or null (got {p!r})")
    if p is not None and kind == "long":
        errors.append(f"{age}.viewed_pct: a {kind} video has no \"Viewed (vs. swiped away)\" (the Shorts feed's "
                      "metric): leave it out")
    v = s.get("impressions")
    if v is not None and not (isinstance(v, int) and not isinstance(v, bool) and v >= 0):
        errors.append(f"{age}.impressions must be a whole number >= 0 or null (got {v!r})")
    p = s.get("ctr_pct")
    if p is not None and not (_number(p) and 0 <= p <= 100):
        errors.append(f"{age}.ctr_pct must be a percentage 0-100 or null (got {p!r})")
    p = s.get("avg_view_s")
    if p is not None and not (_number(p) and p >= 0):
        errors.append(f"{age}.avg_view_s must be seconds >= 0 or null (got {p!r})")
    for k in ("impressions", "ctr_pct", "avg_view_s"):
        if s.get(k) is not None and kind == "short":
            errors.append(f"{age}.{k}: a short has no {k} (a long video's metric: the Shorts feed shows no "
                          "thumbnail to click): leave it out")
    p = s.get("avg_viewed_pct")
    if p is not None and not (_number(p) and p >= 0):
        errors.append(f"{age}.avg_viewed_pct must be a percentage >= 0 or null (got {p!r})")
    d = s.get("drops_s")
    if d is not None and not (isinstance(d, list) and all(_number(x) and x >= 0 for x in d)):
        errors.append(f"{age}.drops_s must be a list of seconds >= 0 or null (got {d!r})")
    for k in sorted(set(s) - {"date", *METRICS}):
        errors.append(f"{age}: unknown key '{k}'")
    return errors


def validate(S, kind="short"):
    """Errors of a whole stats.json (empty list = valid). kind: the video's (preset.kind)."""
    if not isinstance(S, dict):
        return ['stats.json must be {"used": {...}, "snapshots": {...}}']
    errors = []
    used, snaps = S.get("used", {}), S.get("snapshots", {})
    if not isinstance(used, dict):
        errors.append("used must be an object")
    else:
        tp = used.get("title_pattern")
        if tp is not None and tp not in TITLE_PATTERNS:
            errors.append(f"used.title_pattern must be one of {', '.join(TITLE_PATTERNS)} (got {tp!r})")
        d = used.get("duration_s")
        if d is not None and not (_number(d) and d > 0):
            errors.append(f"used.duration_s must be seconds > 0 or null (got {d!r})")
        for k in sorted(set(used) - set(USED)):
            errors.append(f"used: unknown key '{k}'")
    if not isinstance(snaps, dict):
        errors.append("snapshots must be an object")
    else:
        for age, s in snaps.items():
            if age not in AGES:
                errors.append(f"snapshot age '{age}' must be one of {', '.join(AGES)}")
            else:
                errors += snapshot_errors(age, s, kind)
    for k in sorted(set(S) - {"used", "snapshots"}):
        errors.append(f"unknown key '{k}'")
    return errors


COLUMNS = (("video", None), ("hook", "hook"), ("cover", "cover"), ("title", "title_pattern"), ("length s", "duration_s"),
           ("views", "views"), ("viewed %", "viewed_pct"), ("avg viewed %", "avg_viewed_pct"),
           ("drops at s", "drops_s"), ("read on", "date"))
LONG_COLUMNS = (COLUMNS[:6] + (("impressions", "impressions"), ("CTR %", "ctr_pct"), ("avg view", "avg_view_s"))
                + COLUMNS[7:])  # no swiped metric; the thumbnail's and the watch time's instead
ALL_COLUMNS = COLUMNS[:7] + LONG_COLUMNS[6:9] + COLUMNS[7:]  # a video of unknown kind: every metric
UNKNOWN = "unknown"  # the kind of a video whose preset can't be read (kinds_of)


def _cell(v):
    if v is None: return "?"
    if isinstance(v, list): return ",".join(_cell(x) for x in v) or "-"
    if _number(v): return f"{v:g}"
    return str(v)


def _clock(v):
    """Seconds as Studio shows a duration: m:ss, h:mm:ss from an hour; "?" when None."""
    if v is None: return "?"
    t = int(round(v))
    return f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


CELLS = {"avg_view_s": _clock}  # a column shown another way than _cell's


def _table(title, logs, names, age, columns):
    rows = [[h for h, _ in columns]]
    for n in names:
        used, s = logs[n].get("used", {}), logs[n]["snapshots"][age]
        rows.append([n] + [CELLS.get(k, _cell)(used.get(k) if k in USED else s.get(k)) for _, k in columns[1:]])
    widths = [max(len(r[i]) for r in rows) for i in range(len(columns))]
    return [title] + ["  ".join(c.ljust(w) for c, w in zip(r, widths)).rstrip() for r in rows]


def compare(logs, age, kinds=None):
    """The comparison at one age: one row per video that has that snapshot (what it used, then its numbers), then
    the videos that don't, listed by name. logs: {video name: stats.json content, or None (no stats.json)}.
    kinds: {video name: preset kind}, "short" when absent; long videos get their own table (LONG_COLUMNS: no "viewed
    %", their impressions, CTR and average view duration), and a video whose preset can't be read (UNKNOWN) its own,
    with every column.
    A value not legible (null) or not known shows as "?"."""
    kinds = kinds or {}
    have = sorted(n for n, S in logs.items() if S and age in S.get("snapshots", {}))
    missing = sorted(n for n in logs if n not in have)
    out = [] if have else [f"No video has a {age} snapshot."]
    for k, title, columns in (("short", f"At {age}:", COLUMNS),
                              ("long", f"At {age}, long videos (no \"viewed %\": the Shorts feed's metric):",
                               LONG_COLUMNS),
                              (UNKNOWN, f"At {age}, kind unknown (the video's preset can't be read):", ALL_COLUMNS)):
        names = [n for n in have if kinds.get(n, "short") == k]
        if names:
            out += ([""] if out else []) + _table(title, logs, names, age, columns)
    if missing:
        out.append(f"Missing the {age} snapshot: {', '.join(missing)}")
    return "\n".join(out)


def used_by(v, previous=None, title_pattern=None):
    """What the video used, read from its files (None where a file or key is missing). title_pattern: the one given,
    else the one already in stats.json."""
    def optional(f):
        try:
            with open(v.path(f), encoding="utf-8") as fh: return json.load(fh)
        except (OSError, ValueError): return {}
    edit, meta = optional(workspace.EDIT), optional("meta.json")
    hook, cover, titles = edit.get("hook"), meta.get("cover"), meta.get("titles")
    try: dur = publish.duration(v.path(workspace.FINAL))
    except ValueError: dur = None
    return {"hook": hook.get("style") if isinstance(hook, dict) else "none",
            "cover": cover.get("variant") if isinstance(cover, dict) else None,
            "title": titles[0] if isinstance(titles, list) and titles else None,
            "title_pattern": title_pattern or (previous or {}).get("title_pattern"),
            "duration_s": dur}


def kinds_of(names, notes):
    """{name: the preset kind of videos/<name>/} (preset.kind; a folder without preset.json is a short). A preset
    that can't be read (a missing base, a bad "kind") is UNKNOWN, with a line appended to notes: one bad folder
    doesn't stop the comparison of the others."""
    kinds = {}
    for n in names:
        try: kinds[n] = preset.kind(workspace.Video(n).preset())
        except (OSError, ValueError, SystemExit) as e:
            kinds[n] = UNKNOWN
            notes.append(f"note: {n}: preset unreadable ({e}); compared under \"kind unknown\"")
    return kinds


def published():
    """{name: stats.json or None} for every folder under videos/ that has a publish.md or a stats.json."""
    if not os.path.isdir(workspace.VIDEOS): return {}
    logs = {}
    for n in sorted(os.listdir(workspace.VIDEOS)):
        d = os.path.join(workspace.VIDEOS, n)
        if os.path.exists(os.path.join(d, FILE)):
            logs[n] = workspace.load(os.path.join(d, FILE))
        elif os.path.exists(os.path.join(d, "publish.md")):
            logs[n] = None
    return logs


def _seconds(text):
    """Studio's average view duration: "3:24", "1:02:05" or plain seconds -> seconds."""
    try:
        parts = [float(x) for x in text.split(":")]
        if len(parts) > 3 or any(x < 0 for x in parts) or any(x >= 60 for x in parts[1:]): raise ValueError
    except ValueError: raise argparse.ArgumentTypeError(f"m:ss, h:mm:ss or seconds, got {text!r}")
    t = 0.0
    for x in parts: t = t * 60 + x
    return t


def _drops(text):
    try: return [float(x) for x in text.split(",") if x.strip()]
    except ValueError: raise argparse.ArgumentTypeError(f"seconds separated by commas, got {text!r}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="The performance log videos/<name>/stats.json, compared across videos")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("set", help="writes one snapshot (what was pasted; a value not legible is left out)")
    s.add_argument("--name", required=True, help="folder videos/<name>/ (or absolute path of the folder)")
    s.add_argument("--age", required=True, choices=AGES)
    s.add_argument("--date", required=True, help="the day the numbers were read, YYYY-MM-DD")
    s.add_argument("--views", type=int)
    s.add_argument("--viewed", type=float, help='"Viewed (vs. swiped away)" %% (a short only; refused for a long video)')
    s.add_argument("--avg-viewed", type=float, help="average percentage viewed")
    s.add_argument("--impressions", type=int, help="impressions (a long video only; refused for a short)")
    s.add_argument("--ctr", type=float, help="impressions click-through rate %% (a long video only)")
    s.add_argument("--avg-duration", type=_seconds, help="average view duration, m:ss or seconds (a long video only)")
    s.add_argument("--drops", type=_drops, help="second(s) where retention drops, comma separated")
    s.add_argument("--title-pattern", choices=TITLE_PATTERNS)
    c = sub.add_parser("compare", help="every published video side by side at the same age")
    c.add_argument("--age", choices=AGES, help="one age only (default: both)")
    a = ap.parse_args(argv)

    if a.cmd == "compare":
        logs = published()
        notes = []
        k = kinds_of(logs, notes)
        for x in notes: print(x)
        print("\n\n".join(compare(logs, age, k) for age in ((a.age,) if a.age else AGES)))
        return 0

    v = workspace.named(ap, a.name).require()
    path = v.path(FILE)
    S = workspace.load(path) if os.path.exists(path) else {"used": {}, "snapshots": {}}
    S["used"] = used_by(v, S.get("used"), a.title_pattern)
    kind = preset.kind(v.preset())
    given = {"views": a.views, "viewed_pct": a.viewed, "avg_viewed_pct": a.avg_viewed, "drops_s": a.drops,
             "impressions": a.impressions, "ctr_pct": a.ctr, "avg_view_s": a.avg_duration}
    other = {k: x for k, x in given.items() if k not in KIND_METRICS[kind] and x is not None}  # refused below
    S.setdefault("snapshots", {})[a.age] = {"date": a.date, **{k: given[k] for k in KIND_METRICS[kind]}, **other}
    errors = validate(S, kind)
    if errors:
        print("\n".join("ERROR: " + e for e in errors) + f"\n{FILE} not written")
        return 1
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(S, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)
    print(f"ok: {path}  ({a.age}; {len(S['snapshots'])} snapshot(s))")
    return 0


if __name__ == "__main__":
    sys.exit(main())
