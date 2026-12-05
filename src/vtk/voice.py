#!/usr/bin/env python3
"""The starting voice chain of a video, picked by measuring the recording: writes "audio" into
videos/<name>/preset.json when the default chain would bring up the noise.

Usage (after transcribe_words.py: the pauses come from transcript.json's word times):
  python3 src/vtk/voice.py --name <name> [--video RECORDING.mov] [--force]

Measures, on the original recording (before any filter, the cuts not applied yet):
  - noise: the median RMS (dBFS) of 50 ms windows inside the pauses between words (each pause trimmed by PAD at both
    ends, so word onsets and tails stay out; pauses shorter than MIN_PAUSE skipped). The median, not the minimum: a
    phone or a Mac often gates the pauses to digital silence for a moment, and breaths sit in them too;
  - loudness: integrated loudness and loudness range (LRA) from ffmpeg's ebur128;
  - the gain the default chain adds: the preset's loudnorm target minus the integrated loudness. Every dB of gain
    lifts the noise by the same dB, so the noise at the target = noise + gain.

Craft rules (also in the edit-video skill's gotchas):
  - Noise at the target above NOISE_MAX (-60 dBFS, ACX's noise-floor limit for spoken audio) means the default chain
    makes the noise audible: the compressor lifts the quiet parts and the linear gain lifts everything. The pick is
    the near-neutral chain: highpass at 20 Hz (none, in effect), compressor at ratio 1 (off), and a loudness target
    no higher than what keeps the noise at NOISE_MAX, never below the recording's own level (no gain is ever
    negative because of the noise). Measured on a phone recording: noise -46.5 dBFS, -16.2 LUFS -> target -16.2;
    an A/B found it sounding like the raw recording, and the default chain sounding worse (more mic noise).
  - Otherwise the default chain stays: nothing is written.
  - Pauses adding up to less than MIN_GAPS_S (a tightly spoken take) can't be measured: the device decides instead,
    from the recording's metadata (a phone: com.apple.quicktime.model "iPhone...", or Android's com.android.model):
    a phone gets the near-neutral chain at its own level, anything else keeps the default.
The pick only starts the chain: the author's voice treatment (profile/voice.md, which the skill reads) overrides
it. Keys the video's preset already sets to another value (highpass_hz, compressor.ratio, loudnorm.I) are never
replaced without --force.

In code: pauses(words, duration) -> [(a, b)]; noise_db(samples, sr, spans) -> (median dBFS, seconds measured);
pick(m, target) -> Pick(audio dict or None, reason); is_phone(tags) -> model or None.
"""
import argparse, json, math, os, re, sys
from collections import namedtuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.join(ROOT, "src") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import ff, preset
from vtk import video as workspace

NOISE_MAX = -60.0   # dBFS: the loudest the noise may sit at the target (ACX's noise floor)
PAD = 0.08          # s trimmed off each end of a pause
MIN_PAUSE = 0.15    # s: shorter pauses (after the trim) are skipped
WINDOW = 0.05       # s: RMS window
MIN_GAPS_S = 1.0    # s of pauses below which the noise isn't measured
SILENCE_DB = -120.0  # floor for an all-zero window (digital silence)
SR = 48000
NEAR_NEUTRAL = {"highpass_hz": 20, "compressor": {"ratio": 1}}
OWN_KEYS = (("highpass_hz",), ("compressor", "ratio"), ("loudnorm", "I"))

Measure = namedtuple("Measure", "noise gap_s I lra model")  # noise None when gap_s < MIN_GAPS_S
Pick = namedtuple("Pick", "audio reason")                   # audio None: keep the default chain


def pauses(words, duration):
    """The pauses between words (and before the first, after the last) as [(a, b)] in seconds, each trimmed by PAD
    at both ends; those shorter than MIN_PAUSE after the trim are left out."""
    if not words:
        return [(PAD, duration - PAD)] if duration - 2 * PAD >= MIN_PAUSE else []
    edges = [(0.0, words[0]["start"])] + [(words[i]["end"], words[i + 1]["start"]) for i in range(len(words) - 1)] \
        + [(words[-1]["end"], duration)]
    return [(a + PAD, b - PAD) for a, b in edges if (b - PAD) - (a + PAD) >= MIN_PAUSE]


def noise_db(x, sr, spans):
    """Median RMS (dBFS) of the WINDOW-long windows inside spans, over float samples x (full scale 1.0), and the
    seconds measured: (None, s) when there is no whole window. An all-zero window reads SILENCE_DB."""
    import numpy as np
    win = int(WINDOW * sr); levels = []
    for a, b in spans:
        seg = x[max(0, int(a * sr)):max(0, int(b * sr))]
        n = len(seg) // win
        if n:
            rms = np.sqrt(np.mean(seg[:n * win].reshape(n, win).astype(np.float64) ** 2, axis=1))
            levels.extend(20 * np.log10(np.maximum(rms, 10 ** (SILENCE_DB / 20))))
    return (float(np.median(levels)) if levels else None), len(levels) * WINDOW


def is_phone(tags):
    """The phone's model from a recording's format tags, or None (a camera, a computer, no tags)."""
    model = tags.get("com.apple.quicktime.model", "")
    if model.startswith("iPhone"):
        return model
    if tags.get("com.android.model") or tags.get("com.android.manufacturer"):
        return " ".join(t for t in (tags.get("com.android.manufacturer"), tags.get("com.android.model")) if t)
    return None


def pick(m, target):
    """The chain for a Measure at the preset's loudness target (LUFS): Pick(audio, reason). audio is what to merge
    into the video preset's "audio" (None: the default chain stays); reason is the sentence the tool prints."""
    if m.noise is None:
        if m.model:
            t = min(target, round(m.I, 1))
            return Pick({**NEAR_NEUTRAL, "loudnorm": {"I": t}},
                        f"pauses too short to measure ({m.gap_s:.1f} s), phone recording ({m.model}): near-neutral "
                        f"chain at its own level, target {t:g} LUFS")
        return Pick(None, f"pauses too short to measure ({m.gap_s:.1f} s), not a phone recording: default chain kept")
    gain = target - m.I
    at_target = m.noise + gain
    said = (f"noise {m.noise:.1f} dBFS in {m.gap_s:.0f} s of pauses, {m.I:.1f} LUFS, LRA {m.lra:.1f} LU; "
            f"at {target:g} LUFS the noise would sit at {at_target:.1f} dBFS")
    if at_target <= NOISE_MAX:
        return Pick(None, f"{said} (<= {NOISE_MAX:g}): default chain kept")
    t = round(min(target, max(m.I, m.I + (NOISE_MAX - m.noise))), 1)
    return Pick({**NEAR_NEUTRAL, "loudnorm": {"I": t}},
                f"{said} (> {NOISE_MAX:g}): near-neutral chain (no compressor, highpass 20 Hz), target {t:g} LUFS "
                f"(noise at {m.noise + t - m.I:.1f} dBFS)")


def loudness(path):
    """(integrated loudness LUFS, LRA LU) of the 1st audio stream, from ebur128's summary."""
    r = ff.run(["-i", path, "-map", "0:a:0", "-af", "ebur128=framelog=quiet", "-f", "null", "-"], loglevel="info")
    summary = r.stderr[r.stderr.rfind("Summary:"):]
    i = re.search(r"I:\s*(-?inf|-?[\d.]+) LUFS", summary); lra = re.search(r"LRA:\s*(-?[\d.]+) LU", summary)
    if not i or not lra:
        raise ff.FFmpegError(f"could not measure the loudness of {path}", r.stderr[-800:])
    return float(i.group(1)), float(lra.group(1))


def measure(path, words, duration):
    """Measure of a recording: the pause noise (from words' times), loudness, LRA and the phone model."""
    import numpy as np
    x = np.frombuffer(ff.pcm(path, SR), np.int16).astype(np.float32) / 32768.0
    noise, gap_s = noise_db(x, SR, pauses(words, duration or len(x) / SR))
    I, lra = loudness(path)
    if not math.isfinite(I):
        raise ff.FFmpegError(f"silent audio in {path}")
    return Measure(noise if gap_s >= MIN_GAPS_S else None, gap_s, I, lra, is_phone(ff.tags(path)))


def apply(own, audio, force=False):
    """The video preset's own dict (no base resolved) with audio merged in. Without force, a key of OWN_KEYS the
    preset already sets to another value raises ValueError naming it (the same value: a re-run, fine)."""
    have = own.get("audio", {})
    def get(d, k):
        return d.get(k[0]) if len(k) == 1 else (d.get(k[0]) or {}).get(k[1])
    if not force:
        set_ = [".".join(k) for k in OWN_KEYS if get(have, k) is not None and get(have, k) != get(audio, k)]
        if set_:
            raise ValueError(", ".join(f"audio.{k}" for k in set_))
    return {**own, "audio": preset.merge(have, audio)}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Measure the recording's noise and pick the starting voice chain.")
    ap.add_argument("--name", required=True, help="video folder videos/<name>/ (needs transcript.json)")
    ap.add_argument("--video", help="the recording (default: transcript.json's \"audio\")")
    ap.add_argument("--force", action="store_true", help="replace audio keys the video's preset already sets")
    a = ap.parse_args(argv)
    v = workspace.named(ap, a.name).require()
    t = v.transcript()
    rec = a.video or v.recording()
    try:
        m = measure(rec, t.get("words") or [], t.get("duration"))
    except ff.FFmpegError as e:
        raise SystemExit(f"voice: {e}")
    target = v.preset().get("audio", {}).get("loudnorm", {}).get("I")
    if target is None:
        raise SystemExit(f"voice: {v.preset_path()} has no audio.loudnorm.I (a preset without \"base\"?)")
    p = pick(m, target)
    if p.audio is None:
        print(f"voice: {p.reason}")
        return p
    out = v.path("preset.json")
    own = workspace.load(out) if os.path.exists(out) else {"base": os.path.relpath(workspace.BASE_PRESET, ROOT)}
    try:
        new = apply(own, {**p.audio, "_voice": p.reason}, a.force)
    except ValueError as e:
        raise SystemExit(f"voice: {p.reason}. Not written: {out} already sets {e} (the author's choice?); "
                         f"--force to replace")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(new, f, indent=1, ensure_ascii=False); f.write("\n")
    print(f"voice: {p.reason}: {out}")
    return p


if __name__ == "__main__":
    main()
