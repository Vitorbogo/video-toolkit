"""Runs ffmpeg and ffprobe: how they are called, how they fail, and the few reads every tool shares. Two calls
stay outside for now: face.frames (a stream read frame by frame) and clock.audio_offset (stream start times). Filter graphs stay in their modules; this only runs them. Named ff, not ffmpeg: a script run by its path
(`bin/py src/vtk/x.py`) has src/vtk/ first on sys.path, so a vtk/ffmpeg.py would shadow a top-level `ffmpeg` package.

    run(args, cwd=None, binary=False, loglevel="error") -> CompletedProcess  ("ffmpeg" and its quiet flags prepended)
    probe(path) -> Probe(w, h, duration, fps, color)   1st video stream; w/h swapped for a 90/270 rotation;
                                                color = Color(matrix, range, transfer, primaries), "" where untagged
    tags(path) -> {key: value}                  the container's metadata tags (device make/model...), {} if none
    frames(path) -> [Frame(pts, crc)]           every decoded video frame (framecrc)
    measure(path, ar=48000) -> (frames, audio samples)
    grab(path, t, vf, size) -> bytes            one RGB24 frame at t s, after the filter vf, size = (w, h) expected
    pcm(path, sr, ch=1, af=None) -> bytes       the 1st audio stream as signed 16-bit PCM

Every failure, the binary missing included, raises FFmpegError (message: what failed and stderr's tail; .stderr:
all of it; .missing: the binary itself is not installed; .no_frame: grab got no frame of the asked size). Callers turn it into their own error (SystemExit for a
CLI).
"""
import json, subprocess
from collections import namedtuple

Color = namedtuple("Color", "matrix range transfer primaries", defaults=("",) * 4)  # ffprobe's names, "" untagged
Probe = namedtuple("Probe", "w h duration fps color", defaults=(Color(),))
Frame = namedtuple("Frame", "pts crc")
INSTALL = "Mac: brew install ffmpeg; Windows: winget install ffmpeg; Linux: sudo apt install ffmpeg"
TAIL = 400  # characters of stderr kept in the message


class FFmpegError(Exception):
    def __init__(self, msg, stderr="", missing=False, no_frame=False):
        super().__init__(msg + (f": {stderr.strip()[-TAIL:]}" if stderr.strip() else ""))
        self.stderr, self.missing, self.no_frame = stderr, missing, no_frame


def _call(argv, cwd=None):
    try:
        r = subprocess.run(argv, cwd=cwd, capture_output=True)
    except FileNotFoundError:
        raise FFmpegError(f"{argv[0]} not found in PATH ({INSTALL})", missing=True)
    return r, r.stderr.decode("utf-8", "replace")


def run(args, *, cwd=None, binary=False, loglevel="error"):
    """ffmpeg with args. stdout is bytes when binary, else text; stderr is always text (loglevel "info" for a filter
    that reports there, like loudnorm or showinfo). Non-zero exit -> FFmpegError."""
    argv = ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-v", loglevel, *args]
    r, err = _call(argv, cwd)
    out = r.stdout if binary else r.stdout.decode("utf-8", "replace")
    if r.returncode:
        raise FFmpegError(f"ffmpeg failed (exit {r.returncode})", err)
    return subprocess.CompletedProcess(argv, r.returncode, out, err)


def probe(path):
    """Size, duration (s), frame rate and colour tags of the 1st video stream. A recording with a 90/270 rotation (tag or display
    matrix) reports its upright size. A frame rate outside 23.5-60.5 (a variable-rate phone file's odd average)
    reads as 30."""
    r, err = _call(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                    "stream=width,height,r_frame_rate,color_space,color_range,color_transfer,color_primaries:stream_tags=rotate:stream_side_data=rotation:format=duration",
                    "-of", "json", path])
    try:
        out = json.loads(r.stdout or b"{}")
        st = out["streams"][0]
        w, h, dur = int(st["width"]), int(st["height"]), float(out["format"]["duration"])
    except (ValueError, KeyError, IndexError, TypeError):
        raise FFmpegError(f"ffprobe could not read the video of {path}", err)
    rot = st.get("tags", {}).get("rotate") or next((s.get("rotation") for s in st.get("side_data_list", [])
                                                     if "rotation" in s), 0)
    if abs(int(float(rot))) % 180 == 90:
        w, h = h, w
    num, _, den = str(st.get("r_frame_rate", "30/1")).partition("/")
    try:
        fps = float(num) / float(den or 1)
    except (ValueError, ZeroDivisionError):
        fps = 30.0
    color = Color(*("" if st.get(k) in (None, "unknown", "unspecified") else st[k]
                    for k in ("color_space", "color_range", "color_transfer", "color_primaries")))
    return Probe(w, h, dur, fps if 23.5 <= fps <= 60.5 else 30.0, color)


def tags(path):
    """The container's metadata tags ({} if none): a phone writes its model there (com.apple.quicktime.model,
    com.android.model)."""
    r, err = _call(["ffprobe", "-v", "error", "-show_entries", "format_tags", "-of", "json", path])
    if r.returncode:
        raise FFmpegError(f"ffprobe could not read {path}", err)
    try:
        return (json.loads(r.stdout or b"{}").get("format") or {}).get("tags") or {}
    except ValueError:
        raise FFmpegError(f"ffprobe could not read the tags of {path}", err)


def frames(path):
    """Every decoded frame of the 1st video stream: [Frame(pts, crc)]. Compares pictures without ffprobe."""
    r = run(["-i", path, "-map", "0:v:0", "-f", "framecrc", "-"])
    rows = [l.split(",") for l in r.stdout.splitlines() if l and not l.startswith("#")]
    return [Frame(int(x[2]), x[-1].strip()) for x in rows]


def measure(path, ar=48000):
    """(video frames, mono audio samples at ar) of a file, by decoding it."""
    return len(frames(path)), len(pcm(path, ar)) // 2


def grab(path, t, vf, size):
    """One frame at t seconds as RGB24 bytes (w * h * 3), after the filter vf (None: as it is). size = (w, h) that
    frame must have: anything else (no frame there, a wrong size) is an FFmpegError."""
    w, h = size
    r = run(["-ss", f"{t:.4f}", "-i", path, "-frames:v", "1", *(["-vf", vf] if vf else []),
             "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], binary=True)
    if len(r.stdout) != w * h * 3:
        raise FFmpegError(f"no {w}x{h} frame of {path} at {t:g} s (got {len(r.stdout)} bytes)", r.stderr,
                          no_frame=True)
    return r.stdout


def pcm(path, sr, ch=1, af=None):
    """The 1st audio stream as signed 16-bit little-endian PCM at sr Hz, ch channels, after the filter af."""
    return run(["-i", path, "-map", "0:a:0", *(["-af", af] if af else []), "-ac", str(ch), "-ar", str(sr),
                "-f", "s16le", "-"], binary=True).stdout
