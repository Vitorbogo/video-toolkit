"""The recording's colour: which recordings are refused (HDR), and how every picture gets to bt709, the standard SDR
colour the final video is tagged with. The one place that decides both; render.py and layout.py call it.

HDR is a transfer of HLG or PQ (HDR below), read from the file's tags (ff.probe's color). Everything here is SDR:
rendered as it is, an HDR picture comes out with the wrong brightness and colours. The refusal gives the command that
makes an SDR copy, checked on a stock ffmpeg 9.1: swscale's own tone mapping, so no zscale (Homebrew's ffmpeg has
none), with the options ffmpeg 8 added to scale. A recording with no tags is accepted: many screen recorders write none.

    hdr(path, c) -> the refusal (reason and fix), or None
    sdr_copy(path) -> the command's arguments, sdr_path(path) the file it writes
    to_bt709(c) -> the filters that go right after a video of colour c is decoded
    TAG -> the filter that tags frames already in bt709

Why right after decoding, and not only a tag at the end (measured on ffmpeg 9.1 with solid colours):
  - setparams relabels, it converts nothing: tagging a bt601 or full-range picture bt709 shifts its colours;
  - scale reads an untagged picture as bt601, so converting one shifts it. Untagged is taken as bt709, what players
    assume at HD sizes: tagged, its pixels stay;
  - overlay converts one input to the other's matrix when they differ, an untagged one as if it were bt601: an
    untagged --panel over a bt709 recording came out shifted.
Only the matrix and the range are converted, not the primaries: a Display P3 or bt2020 SDR recording keeps its
values, as players already showed them.
"""
import os, shlex

HDR = {"arib-std-b67": "HLG", "smpte2084": "PQ"}  # ffprobe's color_transfer -> its name
TAG = "setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709"
CONVERT = "scale=out_color_matrix=bt709:out_range=limited"


def sdr_path(path):
    return os.path.splitext(path)[0] + "-sdr.mov"


def sdr_copy(path):
    """The SDR copy of an HDR recording, beside it (never over a file: -n): tone mapped to bt709, every frame at its
    own time (a phone's rate varies), the sound untouched and the phone's model tag kept (voice.py reads it)."""
    return ["ffmpeg", "-n", "-i", path, "-map", "0:v:0", "-map", "0:a:0?",
            "-vf", "scale=out_primaries=bt709:out_transfer=bt709:out_color_matrix=bt709:out_range=limited:"
                   "intent=perceptual,format=yuv420p",
            "-fps_mode", "passthrough", "-c:v", "libx264", "-crf", "16", "-c:a", "copy",
            "-movflags", "use_metadata_tags", sdr_path(path)]


def hdr(path, c):
    """The message that refuses the recording at path, of colour c (ff.Color), or None when it is not HDR."""
    if c.transfer not in HDR: return None
    return (f"the recording is HDR ({HDR[c.transfer]}: transfer {c.transfer}, primaries {c.primaries or 'untagged'}) "
            "and the video is SDR (bt709): its colours would come out wrong. Make an SDR copy (ffmpeg 8 or later), "
            f"with the same frames, times and sound, and use it as --video from here on:\n  {shlex.join(sdr_copy(path))}")


def to_bt709(c):
    """Filters that turn a picture of colour c (ff.Color) into tagged bt709, limited range. Already that, or
    untagged: only the tag, no pixel changes."""
    if c.matrix in ("", "bt709") and c.range != "pc": return TAG
    known = "" if c.matrix else ":in_color_matrix=bt709"
    return f"{CONVERT}{known},{TAG}"
