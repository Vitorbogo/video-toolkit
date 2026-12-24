#!/usr/bin/env python3
"""The recording's colour: which recordings are refused (HDR), how their SDR copy is made, and how every picture gets
to bt709, the standard SDR colour the final video is tagged with. The one place that decides them; render.py, layout.py
and look.py call it.

  bin/py src/vtk/color.py --video RECORDING.mov     # an HDR recording -> RECORDING-sdr.mov, beside it

HDR is a transfer of HLG or PQ (HDR below), read from the file's tags (ff.probe's color). Everything here is SDR:
rendered as it is, an HDR picture comes out with the wrong brightness and colours. A recording with no tags is
accepted: many screen recorders write none.

The SDR copy keeps every frame at its own time (a phone's rate varies: ffmpeg would round the times to a grid of the
nominal rate without -enc_time_base demux), the sound as it is (decoded to PCM only when .mov can't hold its codec:
FLAC, Opus) and the phone's model tag (voice.py reads it). It is slow (SPEED), so a run may be stopped halfway: the
picture is written to RECORDING-sdr.mov.part, which gets its final name only once ffmpeg finished. Run again after a
stop, it starts over; it never writes over a finished copy.
Tone mapping, with a stock ffmpeg 8 or later (its scale converts HDR; Homebrew's build has no zscale):
  - HLG: swscale's perceptual intent;
  - PQ: the BT.2390 roll-off from 1000 to 203 nits (SDR white), on the luma, then a colorimetric conversion. Swscale's
    perceptual intent takes a file without mastering metadata for a 10000-nit one: white came out at 156 of 255. With
    the roll-off, grays, skin and white land within 3 levels of macOS's avconvert. Light past 1000 nits clips, and very
    saturated colours differ from macOS's: bringing them into bt709 is swscale's own.

    hdr(path, c) -> the refusal (reason and fix), or None
    make_sdr(path) -> the SDR copy's path, once it is finished
    to_bt709(c) -> the filters that go right after a video of colour c is decoded
    TAG -> the filter that tags frames already in bt709

Why right after decoding, and not only a tag at the end (measured on ffmpeg 9.1 with solid colours):
  - setparams relabels, it converts nothing: tagging a bt601 or full-range picture bt709 shifts its colours;
  - scale reads an untagged picture as bt601, so converting one shifts it. Untagged is taken as bt709, what players
    assume at HD sizes: tagged, its pixels stay;
  - scale's default rounding leaves a bt601 panel 2 levels darker than the canvas around it (a faint box): CONVERT asks
    for the accurate one. It resizes nothing, so neighbor blurs no chroma and is the fastest of the exact ones;
  - overlay converts one input to the other's matrix when they differ, an untagged one as if it were bt601: an
    untagged --panel over a bt709 recording came out shifted.
Only the matrix and the range are converted, not the primaries: a Display P3 or bt2020 SDR recording keeps its
values, as players already showed them.
"""
import argparse, contextlib, os, shlex, signal, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.join(ROOT, "src") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import ff

HDR = {"arib-std-b67": "HLG", "smpte2084": "PQ"}  # ffprobe's color_transfer -> its name
TAG = "setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709"
CONVERT = "scale=out_color_matrix=bt709:out_range=limited:flags=neighbor+accurate_rnd+full_chroma_int"
PQ_PEAK, SDR_WHITE = 1000, 203  # nits: the peak HLG assumes and most HDR10 is mastered for; BT.2408's SDR white
SPEED = "about the recording's length at 1080p, several times it at 4K"


class CopyError(Exception):
    """The SDR copy was not made: the message is for the author."""


def sdr_path(path):
    return os.path.splitext(path)[0] + "-sdr.mov"


def pq(nits):
    """SMPTE ST 2084: nits -> signal, 0..1."""
    y = (nits / 10000) ** 0.1593017578125
    return ((0.8359375 + 18.8515625 * y) / (1 + 18.6875 * y)) ** 78.84375


def roll_off():
    """The BT.2390 EETF from PQ_PEAK to SDR_WHITE as a filter on 10-bit limited-range PQ luma: unchanged up to the
    knee k, then a Hermite spline to white."""
    top = pq(PQ_PEAK); white = pq(SDR_WHITE) / top; k = 1.5 * white - 0.5
    t = "ld(1)"
    spline = (f"(2*{t}^3-3*{t}^2+1)*{k:.6f}+({t}^3-2*{t}^2+{t})*{1 - k:.6f}+(3*{t}^2-2*{t}^3)*{white:.6f}")
    return (f"lutyuv=y='st(0,min((val-64)/{876 * top:.4f},1));st(1,(ld(0)-{k:.6f})/{1 - k:.6f});"
            f"64+{876 * top:.4f}*if(lt(ld(0),{k:.6f}),ld(0),{spline})'")


def tone_map(transfer):
    """The filters from HDR (HDR's keys) to bt709."""
    to = "scale=out_primaries=bt709:out_transfer=bt709:out_color_matrix=bt709:out_range=limited:intent="
    if transfer == "smpte2084":
        return f"scale=out_range=limited,format=yuv420p10le,{roll_off()},{to}relative_colorimetric,format=yuv420p"
    return f"{to}perceptual,format=yuv420p"


def make_sdr(path):
    """The SDR copy of the HDR recording at path (rules: module docstring) -> its path. Raises CopyError."""
    try: c = ff.probe(path).color
    except ff.FFmpegError as e: raise CopyError(str(e))
    if c.transfer not in HDR: raise CopyError(f"{path} is not HDR: use it as it is")
    out = sdr_path(path); part = out + ".part"
    done = f"{out} is already there, finished: use it as --video (or rename it if it is another recording's)"
    if os.path.exists(out): raise CopyError(done)
    sound = ["-map", "0:a:0?", "-c:a", "copy"]
    try: ff.run(["-y", "-i", path, *sound, "-t", "0.1", "-f", "mov", os.devnull])
    except ff.FFmpegError: sound[-1] = "pcm_s24le"
    other = f"another run is making {out}: wait for that one"
    try:
        with contextlib.suppress(FileNotFoundError): os.remove(part)  # a stopped run's
        fd = os.open(part, os.O_CREAT | os.O_EXCL)
        mine = os.fstat(fd).st_ino; os.close(fd)
    except FileExistsError:  # made since the line above
        raise CopyError(other)
    except OSError as e:
        raise CopyError(f"can't write {part}: {e.strerror}")
    try:
        ff.run(["-y", "-i", path, "-map", "0:v:0", *sound, "-vf", tone_map(c.transfer), "-fps_mode", "passthrough",
                "-enc_time_base", "demux", "-c:v", "libx264", "-crf", "16", "-movflags", "use_metadata_tags", "-f", "mov", part])
        if not os.path.exists(part) or os.stat(part).st_ino != mine:  # its .part is not this run's to rename
            raise CopyError(other)
        if os.path.exists(out): raise CopyError(done)
        os.rename(part, out)
    except ff.FFmpegError as e:
        raise CopyError(f"the SDR copy of {path} failed: {e}")
    finally:
        if os.path.exists(part) and os.stat(part).st_ino == mine: os.remove(part)
    return out


def hdr(path, c):
    """The message that refuses the recording at path, of colour c (ff.Color), or None when it is not HDR."""
    if c.transfer not in HDR: return None
    return (f"the recording is HDR ({HDR[c.transfer]}: transfer {c.transfer}, primaries {c.primaries or 'untagged'}) "
            "and the video is SDR (bt709): its colours would come out wrong. Make an SDR copy (needs ffmpeg 8 or later; "
            f"same frames, times and sound), in the background because it is slow ({SPEED}), and "
            f"once it ends use {sdr_path(path)} as --video from here on:\n"
            f"  bin/py src/vtk/color.py --video {shlex.quote(path)}")


def to_bt709(c):
    """Filters that turn a picture of colour c (ff.Color) into tagged bt709, limited range. Already that, or
    untagged: only the tag, no pixel changes."""
    if c.matrix in ("", "bt709") and c.range != "pc": return TAG
    known = "" if c.matrix else ":in_color_matrix=bt709"
    return f"{CONVERT}{known},{TAG}"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Make the SDR copy of an HDR recording, <recording>-sdr.mov beside it.")
    ap.add_argument("--video", required=True, help="the HDR recording")
    a = ap.parse_args(argv)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))  # as an exception: ffmpeg is stopped and .part removed
    print(f"making {sdr_path(a.video)}: it takes {SPEED}", flush=True)
    try: print("done:", make_sdr(a.video))
    except CopyError as e: raise SystemExit(f"color: {e}")


if __name__ == "__main__":
    main()
