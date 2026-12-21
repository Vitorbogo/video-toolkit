#!/usr/bin/env python3
"""Edit levels: how much editing a video gets, from the cuts only to the illustrations. edit.json "level", 1 to 4;
each level adds to the one below it.

  python3 src/vtk/levels.py                 # the four levels, one line each (what the skill shows the author)
  python3 src/vtk/levels.py --name <name>   # that video's level and which steps run

STEPS is the one table: each step (a script, or a feature of one) and the lowest level that runs it. The scripts read
it through skipped() and say so when they skip ("captions: skipped: level 1 (cuts); from level 2 (basic)"); the
edit-video skill shows this script's lines, so the two never disagree. The cuts (cuts.py, plan.json, the review) and
the render itself run at every level, so raising the level never re-runs the cuts: only the added steps run.

publish.md (publish.py) is required from PUBLISH_MD on; below it (the cuts of a video someone else publishes, say) the
agent asks the author whether they want it (epic #100, decision 11). publish_md() gives the line --name prints.

No "level" in edit.json: DEFAULT (4, the whole pipeline, as before levels; illustrations still only when the video
needs one). Anything else than 1, 2, 3 or 4 is refused, with the valid values listed.
"""
import argparse, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.join(ROOT, "src") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import video as workspace

NAMES = {1: "cuts", 2: "basic", 3: "full", 4: "animated"}
DEFAULT = 4
BASE = "silences, mistakes and repeats removed, rendered with the recording's own sound"  # what level 1 is
# step: (the lowest level that runs it, what it adds, where)
STEPS = {
    "chain": (2, "voice chain and loudness", "voice.py; postaudio.py below it: the recording's sound, peak-limited"),
    "captions": (2, "captions", "render.py"),
    "punch": (2, "punch-in", "render.py: the camera's framing alternates at the joins of a camera-full stretch"),
    "zoom": (3, "zooms", "render.py: the plan's \"z\""),
    "sfx": (3, "sound effects", "sfx.py check, postaudio.py"),
    "hook": (3, "hook", "render.py: edit.json \"hook\""),
    "cover": (3, "cover", "render.py's clean.mp4, face.py, thumb.py"),
    "illustration": (4, "illustrations", "illustration.py init, render.py --panel"),
}
PUBLISH_MD = 2  # the lowest level publish.md is required at; below it, optional: the agent asks


class LevelError(ValueError):
    pass


def valid():
    return ", ".join(f"{n} ({name})" for n, name in NAMES.items())


def of(edit):
    """edit.json's "level" (edit: its dict) -> 1..4; absent: DEFAULT. Raises LevelError naming the valid values."""
    n = edit.get("level", DEFAULT)
    if type(n) is not int or n not in NAMES:  # not a bool, nor 3.0 (== 3)
        raise LevelError(f"\"level\" in edit.json must be one of {valid()}, not {n!r}")
    return n


def of_video(v):
    """The level of a workspace.Video (None, no --name: DEFAULT). An invalid one exits naming edit.json. A folder
    with no edit.json, or none at all, is DEFAULT: the script's own check names what is missing."""
    if v is None or not os.path.exists(v.path("edit.json")): return DEFAULT
    try: return of(v.edit())
    except LevelError as e: raise SystemExit(f"ERROR: {v.path('edit.json')}: {e}")


def runs(step, level):
    return level >= STEPS[step][0]


def skipped(step, level):
    """None when the step runs at this level, else the line that says it is skipped."""
    n, what, _ = STEPS[step]
    return None if level >= n else f"{what}: skipped: level {level} ({NAMES[level]}); from level {n} ({NAMES[n]})"


def publish_md(level):
    """What this level says about publish.md: required, or optional and the agent asks the author."""
    if level >= PUBLISH_MD: return "publish.md: required"
    return (f"publish.md: optional at level {level} ({NAMES[level]}): ask the author; required from level "
            f"{PUBLISH_MD} ({NAMES[PUBLISH_MD]})")


def lines():
    """One line per level: its number, name and what it adds."""
    out = []
    for n, name in NAMES.items():
        adds = [what for lv, what, _ in STEPS.values() if lv == n]
        out.append(f"{n} {name}: " + (BASE if n == 1 else "+ " + ", ".join(adds)))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--name", help="video folder videos/<name>/: its level (edit.json) and the steps it runs")
    a = ap.parse_args(argv)
    print("\n".join(lines()))
    if a.name is None: return None
    v = workspace.named(ap, a.name).require()
    level = of_video(v)
    print(f"\n{v.name}: level {level} ({NAMES[level]})" + ("" if "level" in v.edit() else " (no \"level\" in edit.json)"))
    for step, (n, what, where) in STEPS.items():
        print(f"  {'runs' if runs(step, level) else 'skips'}  {what} ({where})")
    print(f"  {publish_md(level)}")
    return level


if __name__ == "__main__":
    main()
