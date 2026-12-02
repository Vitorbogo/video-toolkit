#!/usr/bin/env python3
"""A video's workspace: the videos/<name>/ folder and the file names inside it.

  v = Video("my-video")          # plain name under videos/, or an absolute folder (tests, other disks)
  v.dir, v.name, v.path("covers")
  fill(ap, a, {"video": FINAL})  # --video given wins; else videos/<name>/final.mp4; else usage error
  fill(ap, a, {"preset": Video.preset_path})  # a callable default: called with the Video, picks the file
  load(path), load_plan(path, v)  # JSON file -> content; missing or invalid: an exit naming the file

This is the part of issue #25 that the --name defaults need; #25 adds the readers (edit, transcript, plan, preset,
lang).
"""
import json, os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
VIDEOS = os.path.join(ROOT, "videos")  # the single seam tests patch
FINAL = "final.mp4"   # the final video (postaudio.py output), read by face, thumb and publish
THUMB = "thumb.json"  # the covers spec (thumb.py)
PLAN = "plan.json"    # the reviewed cuts and captions (cuts.py output)
SFX = "sfx.json"      # the sound effects (skill sound-effects)
RENDER = "render"     # render.py's final render folder (render/final.mov goes to postaudio.py)
BASE_PRESET = os.path.join(ROOT, "presets", "tiktok-vertical.json")


class Video:
    def __init__(self, arg):
        """A plain folder name under VIDEOS, or an absolute folder. Rejects "", ".", "..", separators and the
        filesystem root. No I/O."""
        if arg and os.path.isabs(arg):
            self.dir = os.path.normpath(arg)
        elif arg and arg not in (".", "..") and "/" not in arg and "\\" not in arg:
            self.dir = os.path.join(VIDEOS, arg)
        else:
            self.dir = ""
        self.name = os.path.basename(self.dir)
        if not self.name:
            raise ValueError(f"must be a plain folder name (no '/', '\\', '..') or an absolute folder, got '{arg}'")

    def path(self, *parts):
        return os.path.join(self.dir, *parts)

    def preset_path(self):
        """videos/<name>/preset.json if it exists, else the base preset."""
        p = self.path("preset.json")
        return p if os.path.exists(p) else BASE_PRESET


def load(path, fix=None):
    """A JSON file -> its content. Missing or invalid: SystemExit naming the file (and fix: what makes it)."""
    try:
        with open(path, encoding="utf-8") as f: return json.load(f)
    except FileNotFoundError:
        raise SystemExit(f"{path} not found" + (f": {fix}" if fix else ""))
    except json.JSONDecodeError as e:
        raise SystemExit(f"{path} is not valid JSON: {e}")


def load_plan(path, v=None):
    """plan.json; when it is the --name folder's own and missing, the exit says to run cuts.py."""
    return load(path, f"run cuts.py --name {v.name}" if v and os.path.abspath(path) == os.path.abspath(v.path(PLAN)) else None)


def fill(ap, a, defaults):
    """For each {dest: file name} in defaults, a flag left out takes videos/<name>/<file>; a callable file is called
    with the Video and returns the path. Returns the Video, or None without --name. A flag left out without --name,
    or a bad --name, is a usage error (ap.error) that names the flag as typed (--in for dest "inp")."""
    v = None
    if a.name is not None:
        try: v = Video(a.name)
        except ValueError as e: ap.error(f"--name {e}")
    for flag, file in defaults.items():
        if getattr(a, flag) is None:
            if v is None:
                opt = next((x.option_strings[0] for x in ap._actions if x.dest == flag and x.option_strings), f"--{flag}")
                ap.error(f"{opt} or --name is required")
            setattr(a, flag, file(v) if callable(file) else v.path(file))
    return v
