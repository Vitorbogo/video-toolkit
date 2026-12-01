#!/usr/bin/env python3
"""A video's workspace: the videos/<name>/ folder and the file names inside it.

  v = Video("my-video")          # plain name under videos/, or an absolute folder (tests, other disks)
  v.dir, v.name, v.path("covers")
  fill(ap, a, {"video": "final.mp4"})   # --video given wins; else videos/<name>/final.mp4; else usage error

First slice of #25: the readers (edit, transcript, plan, preset, lang) come with it.
"""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
VIDEOS = os.path.join(ROOT, "videos")  # the single seam tests patch


class Video:
    def __init__(self, arg):
        """A plain folder name under VIDEOS, or an absolute folder. Rejects "", ".", ".." and separators. No I/O."""
        if arg and os.path.isabs(arg):
            self.dir = os.path.normpath(arg)
        elif not arg or arg in (".", "..") or "/" in arg or "\\" in arg:
            raise ValueError(f"--name must be a plain folder name (no '/', '\\', '..'), got '{arg}'")
        else:
            self.dir = os.path.join(VIDEOS, arg)
        self.name = os.path.basename(self.dir)

    def path(self, *parts):
        return os.path.join(self.dir, *parts)


def fill(ap, a, defaults):
    """For each {flag: file name} in defaults, a flag left out takes videos/<name>/<file>. Returns the Video, or None
    without --name. A flag left out without --name, or a bad --name, is a usage error (ap.error)."""
    v = None
    if a.name is not None:
        try: v = Video(a.name)
        except ValueError as e: ap.error(str(e))
    for flag, file in defaults.items():
        if getattr(a, flag) is None:
            if v is None: ap.error(f"--{flag.replace('_', '-')} or --name is required")
            setattr(a, flag, v.path(file))
    return v
