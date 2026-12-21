#!/usr/bin/env python3
"""A video's workspace: the videos/<name>/ folder and the file names inside it.

  v = Video("my-video")          # plain name under videos/, or an absolute folder (tests, other disks)
  v.dir, v.name, v.path("covers")
  fill(ap, a, {"video": FINAL})  # --video given wins; else videos/<name>/final.mp4; else usage error
  fill(ap, a, {"preset": Video.preset_path})  # a callable default: called with the Video, picks the file
  load(path), load_plan(path, v)  # JSON file -> content; missing or invalid: an exit naming the file
  v.ensure()                     # mkdir, for the writers only (transcribe_words, cuts)

Readers, lazy and cached (each file parsed once per Video, the same object returned each time: read-only); a
missing folder exits, under videos/ listing the existing ones (v.require() checks it alone):
  v.edit()        edit.json, {} if absent
  v.transcript()  transcript.json; absent: "run transcribe_words.py --name X"
  v.plan()        plan.json; absent: "run cuts.py --name X"
  v.preset()      preset_path()'s preset, with its "base" inheritance
  v.recording()   the original recording: transcript.json's "audio" (a CLI's --video overrides it)
  v.lang()        lang.resolve over edit.json and transcript.json (either may be absent): (code, why)
"""
import json, os

from vtk import lang as lng, preset as preset_mod

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
VIDEOS = os.path.join(ROOT, "videos")  # the single seam tests patch
FINAL = "final.mp4"   # the final video (postaudio.py output), read by face, thumb and publish
CLEAN = "clean.mp4"   # the final video's picture without the captions (render.py), read by face and thumb
THUMB = "thumb.json"  # the covers spec (thumb.py)
PLAN = "plan.json"    # the reviewed cuts and captions (cuts.py output)
EDIT = "edit.json"    # the author's manual cut decisions (cuts.py input)
TRANSCRIPT = "transcript.json"  # the per-word transcript (transcribe_words.py output)
SFX = "sfx.json"      # the sound effects (skill sound-effects)
RENDER = "render"     # render.py's final render folder (render/final.mov goes to postaudio.py)
VIEWS = "views.json"  # in RENDER, a preset with views: each stretch's view in final time (render.py), read by face
PUNCH = "punch.json"  # in a render folder: render.py's punch-in lines and the joins it punched (sfx.py check, postaudio.py)
BASE_PRESET = os.path.join(ROOT, "presets", "tiktok-vertical.json")  # a folder without preset.json (vertical)
PRESET_HELP = ("default: videos/<name>/preset.json, if it exists, or %s (src/vtk/layout.py writes the video's)"
               % os.path.relpath(BASE_PRESET, ROOT))  # every CLI's --preset help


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
        self.under_videos = os.path.dirname(self.dir) == os.path.normpath(VIDEOS)
        self.arg = self.name if self.under_videos else self.dir  # what --name takes to reach this folder again
        self._cache = {}

    def path(self, *parts):
        return os.path.join(self.dir, *parts)

    def ensure(self):
        """Creates the folder (writers only: transcribe_words, cuts). Returns the Video."""
        os.makedirs(self.dir, exist_ok=True)
        return self

    def require(self):
        """Exits when the folder doesn't exist; under videos/ the message lists the existing folders (a typo).
        Returns the Video."""
        if not os.path.isdir(self.dir):
            if not self.under_videos:
                raise SystemExit(f"{self.dir}/ doesn't exist")
            names = sorted(n for n in os.listdir(VIDEOS) if os.path.isdir(os.path.join(VIDEOS, n))) \
                if os.path.isdir(VIDEOS) else []
            shown = os.path.relpath(self.dir, ROOT) if self.dir.startswith(ROOT + os.sep) else self.dir
            raise SystemExit(f"{shown}/ doesn't exist (existing: {', '.join(names) or 'none'})")
        return self

    def _read(self, file, fix=None, optional=False):
        """A file of the folder, parsed once and cached: callers share the object and must not change it. A missing
        folder exits (require())."""
        if file not in self._cache:
            self.require()
            p = self.path(file)
            self._cache[file] = {} if optional and not os.path.exists(p) else load(p, fix)
        return self._cache[file]

    def edit(self):
        """edit.json, {} if absent. Invalid: SystemExit naming the file."""
        return self._read(EDIT, optional=True)

    def transcript(self):
        """transcript.json; absent: SystemExit saying to run transcribe_words.py."""
        return self._read(TRANSCRIPT, f"run transcribe_words.py --name {self.arg}")

    def plan(self):
        """plan.json; absent: SystemExit saying to run cuts.py."""
        return self._read(PLAN, f"run cuts.py --name {self.arg}")

    def preset_path(self):
        """videos/<name>/preset.json if it exists, else the base preset."""
        p = self.path("preset.json")
        return p if os.path.exists(p) else BASE_PRESET

    def preset(self):
        """The preset preset_path() names, with its "base" inheritance (src/vtk/preset.py). Cached and shared, like
        the other readers: don't change it."""
        if "preset" not in self._cache:
            self._cache["preset"] = preset_mod.load(self.preset_path())
        return self._cache["preset"]

    def recording(self):
        """The original recording: transcript.json's "audio" (absolute, written by transcribe_words.py). A CLI's
        --video overrides it."""
        rec = self.transcript().get("audio")
        if not rec:
            raise SystemExit(f"{self.path(TRANSCRIPT)} has no \"audio\": pass --video RECORDING.mov")
        return rec

    def lang(self):
        """lang.resolve over this folder: (code, why) from edit.json "lang" > transcript.json "lang" > detected
        from the words. Either file may be absent. Raises lang.resolve's ValueError (Undetected when it can't tell)."""
        edit = self.edit()
        transcript = self.transcript() if os.path.exists(self.path(TRANSCRIPT)) else {}
        return lng.resolve(edit, transcript)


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
    return load(path, f"run cuts.py --name {v.arg}" if v and os.path.abspath(path) == os.path.abspath(v.path(PLAN)) else None)


def named(ap, name):
    """--name as a Video; a bad one is a usage error (ap.error)."""
    try: return Video(name)
    except ValueError as e: ap.error(f"--name {e}")


def fill(ap, a, defaults):
    """For each {dest: file name} in defaults, a flag left out takes videos/<name>/<file>; a callable file is called
    with the Video and returns the path. Returns the Video, or None without --name. A flag left out without --name,
    or a bad --name, is a usage error (ap.error) that names the flag as typed (--in for dest "inp")."""
    v = named(ap, a.name) if a.name is not None else None
    for flag, file in defaults.items():
        if getattr(a, flag) is None:
            if v is None:
                opt = next((x.option_strings[0] for x in ap._actions if x.dest == flag and x.option_strings), f"--{flag}")
                ap.error(f"{opt} or --name is required")
            setattr(a, flag, file(v) if callable(file) else v.path(file))
    return v
