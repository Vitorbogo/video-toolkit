#!/usr/bin/env python3
"""One clock for every time in the toolkit: the recording's picture timeline (pts), the one a player shows and
render.py seeks with -ss.

A recording's audio stream can start later than its picture (the Mac's .mov: 0.08-0.10 s; ffprobe
stream=start_time). Decoded plainly, the audio's sample 0 is its first sample, so a time measured on it (the
transcript's words, the engine's loudness, the silences) would be early by that offset, and every cut, caption and
J-cut with it. ALIGN goes in every decode of the recording's audio: it pads the start with silence so sample 0 is
pts 0. Audio that starts before the picture needs nothing: the file's start is then the audio's, so the offset is 0,
ALIGN changes nothing, and the picture starts at +d on that same timeline (render.py's -ss included).

transcript.json written since carries "clock": "pts". One without it was measured on the audio's own samples, and
the edit.json written against it with it. cuts.py and engine.py refuse it (refusal()) when the recording's audio
does start late: converting it only in memory would put edit-plan.md on the picture's clock while edit.json stays on
the audio's, and a time copied from one to the other would move twice. The one conversion, once:
  python3 src/vtk/clock.py --name <name> --video RECORDING.mov
rewrites videos/<name>/transcript.json, transcript.txt and edit.json (the previous ones go to .bak) and marks the
transcript, so a second run does nothing. In edit.json it moves the times read off the transcript or the audio (SPANS,
POINTS, SCALARS), not those in PICTURE. Notes inside edit.json items keep their text (a time
written in a note is not moved).
"""
import argparse, json, os, shutil, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import video as workspace
ALIGN = "aresample=first_pts=0"   # ffmpeg audio filter: sample 0 = pts 0 of the recording
CLOCK = "pts"                     # transcript.json "clock" of a transcript measured on the picture's timeline
# edit.json times that move with an older transcript: the ones read off it or off the audio (intro and outro are
# measured by RMS, edit-video's gotchas)
SPANS = ("cut", "keep", "trim")         # [[a, b, ...]]: a and b are times
POINTS = ("jcut", "lcut", "pause")      # [[t, ...]]: t is a time
SCALARS = ("intro", "outro")            # t
# never moved: zoom and blur are read off the picture (a frame, a player), already pts; chapters come from the
# transcript, but a YouTube timestamp is whole seconds (the ~0.1 s is nothing)
PICTURE = ("zoom", "blur", "chapters")


def audio_offset(video):
    """Seconds the first audio stream starts after the file's start (0 when it doesn't, or there is no audio)."""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,start_time:format=start_time",
                            "-of", "json", video], capture_output=True, text=True)
    except FileNotFoundError:
        sys.exit("clock: ffprobe not found (it comes with ffmpeg): the recording's audio offset can't be read.")
    if r.returncode: sys.exit(f"clock: ffprobe could not read {video}: {r.stderr.strip()[:200]}")
    info = json.loads(r.stdout or "{}")
    starts = [float(s["start_time"]) for s in info.get("streams", []) if s.get("codec_type") == "audio"
              and s.get("start_time") not in (None, "N/A")]
    if not starts: return 0.0
    try: t0 = float(info.get("format", {}).get("start_time", 0) or 0)
    except ValueError: t0 = 0.0
    return round(max(0.0, starts[0] - t0), 6)


def _at(t, dt):
    return round(float(t) + dt, 4)  # 0.1 ms: finer than any analysis here


def shift_edit(edit, dt):
    """Copy of edit.json with the times read off the transcript or the audio moved by dt (SPANS, POINTS, SCALARS).
    PICTURE keys, notes, factors, lengths and pixels are untouched."""
    out = dict(edit)
    for k in SPANS + POINTS:
        if isinstance(edit.get(k), list):
            n = 2 if k in SPANS else 1
            out[k] = [[_at(x, dt) if i < n and isinstance(x, (int, float)) else x for i, x in enumerate(it)]
                      if isinstance(it, list) else it for it in edit[k]]
    for k in SCALARS:
        if isinstance(edit.get(k), (int, float)): out[k] = _at(edit[k], dt)
    return out


def shift_transcript(transcript, dt):
    """Copy of transcript.json with its words and sentences moved by dt, marked as on the clock."""
    out = dict(transcript, clock=CLOCK)
    for k in ("words", "sentences"):
        if k in transcript:
            out[k] = [dict(w, start=_at(w["start"], dt), end=_at(w["end"], dt)) for w in transcript[k]]
    if isinstance(transcript.get("duration"), (int, float)): out["duration"] = _at(transcript["duration"], dt)
    return out


def refusal(transcript, video, where, offset=None):
    """Why this transcript can't be used as it is, or None. Only an older one (no clock mark) whose recording's audio
    starts after its picture is refused; one on the clock passes without a probe."""
    if transcript.get("clock") == CLOCK: return None
    dt = (offset or audio_offset)(video)
    if not dt: return None
    return (f"{where} is from before the picture's clock: its times (and edit.json's) are {dt:.3f} s early, the "
            f"recording's audio starting {dt:.3f} s after its picture. Convert the video once: python3 src/vtk/clock.py "
            f"--name <name> --video {video}")


def stamp(t):
    return "%02d:%04.1f" % divmod(t, 60)


def migrate(vdir, video, offset=None):
    """Rewrites vdir's transcript.json, transcript.txt and edit.json on the clock (the old ones to .bak). Returns dt
    (0 when the transcript already had the mark: nothing written)."""
    tp, ep = os.path.join(vdir, "transcript.json"), os.path.join(vdir, "edit.json")
    with open(tp, encoding="utf-8") as f: transcript = json.load(f)
    edit = {}
    if os.path.exists(ep):
        with open(ep, encoding="utf-8") as f: edit = json.load(f)
    if transcript.get("clock") == CLOCK:
        print(f"{os.path.relpath(tp, ROOT)} is already on the picture's clock: nothing to do."); return 0.0
    dt = (offset or audio_offset)(video)
    t, e = shift_transcript(transcript, dt), shift_edit(edit, dt)
    for p, obj in ((tp, t), (ep, e)):
        if p == ep and not os.path.exists(ep): continue
        shutil.copyfile(p, p + ".bak")
        with open(p, "w", encoding="utf-8") as f: json.dump(obj, f, ensure_ascii=False, indent=None if p == tp else 2)
    with open(os.path.join(vdir, "transcript.txt"), "w", encoding="utf-8") as f:
        for s in t.get("sentences", []): f.write("[%s-%s] %s\n" % (stamp(s["start"]), stamp(s["end"]), s["text"]))
    print(f"moved {dt:+.4f} s (the audio starts {dt:.4f} s after the picture): transcript.json, transcript.txt"
          + (" and edit.json" if os.path.exists(ep) else "") + " (previous ones in .bak)")
    return dt


def main(argv=None):
    ap = argparse.ArgumentParser(description="Bring an older video's transcript and edit.json onto the picture's clock.")
    ap.add_argument("--name", required=True); ap.add_argument("--video", required=True)
    a = ap.parse_args(argv)
    v = workspace.named(ap, a.name).require()
    if not os.path.isfile(v.path(workspace.TRANSCRIPT)): sys.exit(f"clock: {v.dir} has no {workspace.TRANSCRIPT}")
    migrate(v.dir, a.video)


if __name__ == "__main__":
    main()
