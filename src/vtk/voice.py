#!/usr/bin/env python3
"""The starting voice chain of a video, picked by measuring the recording: writes "audio" into
videos/<name>/preset.json when the default chain would bring up the noise.

Usage (after transcribe_words.py: the pauses come from transcript.json's word times):
  python3 src/vtk/voice.py --name <name> [--video RECORDING.mov] [--force]

Measures, on the original recording (before any filter, the cuts not applied yet; decoded with clock.ALIGN, so its
samples sit on the transcript's picture clock, and a transcript from before that clock is refused like cuts.py does):
  - noise: the median RMS (dBFS, the mean power of the channels: what each channel of the output carries) of 50 ms
    windows inside the pauses between words (each pause trimmed by PAD at both
    ends, so word onsets and tails stay out; pauses shorter than MIN_PAUSE skipped). The median, not the minimum: a
    phone or a Mac often gates the pauses to digital silence for a moment, and breaths sit in them too;
  - loudness: integrated loudness and loudness range (LRA) from ffmpeg's ebur128;
  - the gain the default chain adds to the pauses: the preset's loudnorm target minus the integrated loudness measured
    after the chain's filters before loudnorm (postaudio.chain: highpass, EQ, compressor). The compressor turns the
    speech down and leaves the quieter pauses alone, so loudnorm's gain lifts the pauses by the compressor's cut on
    top of the gap to the target; the noise at the target = noise + that gain. Not counted: the pre-limiter, which
    takes off only short peaks (a fraction of a dB of loudness).

Craft rules (also in the edit-video skill's gotchas):
  - Noise at the target above NOISE_MAX (-60 dBFS, ACX's noise-floor limit for spoken audio) means the default chain
    makes the noise audible: the compressor lifts the quiet parts and the linear gain lifts everything. The pick is
    the near-neutral chain: highpass at 20 Hz (none, in effect), compressor at ratio 1 (off), and a loudness target
    no higher than what keeps the noise at NOISE_MAX, never below the recording's own level (no gain is ever
    negative because of the noise). Measured on a phone recording: noise -49.2 dBFS, -16.2 LUFS -> target -16.2;
    an A/B found it sounding like the raw recording, and the default chain sounding worse (more mic noise).
  - Otherwise the default chain stays: nothing is written.
  - Pauses adding up to less than MIN_GAPS_S (a tightly spoken take) can't be measured: the device decides instead,
    from the recording's metadata (a phone: com.apple.quicktime.model "iPhone...", or Android's com.android.model):
    a phone gets the near-neutral chain at its own level (the phone that A/B was on), anything else keeps the default.
  - A preset with "chain": "off" ignores these keys (postaudio): nothing is written.
  - Below the "chain" step's edit level (edit.json "level", src/vtk/levels.py) there is no voice chain: it measures
    nothing, writes nothing and says it skipped.
The pick only starts the chain: the author's voice treatment (profile/<author>/voice.md, which the skill reads) overrides
it. What voice.py wrote is marked in "_voice" ({"wrote": ..., "why": ...}): a re-run may replace those values, and
measures against the target the preset has without them. Any other value of highpass_hz, compressor.ratio or
loudnorm.I (the author's) is never replaced without --force.

In code: pauses(words, duration) -> [(a, b)]; noise_db(samples, sr, spans) -> (median dBFS, seconds measured);
pick(m, target) -> Pick(audio dict or None, reason); is_phone(tags) -> model or None; apply(own, pick, force) -> the
preset dict to write; without_own(own) -> the preset without what voice.py wrote.
"""
import argparse, copy, json, math, os, re, sys
from collections import namedtuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.join(ROOT, "src") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import clock, ff, levels, postaudio, preset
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

# noise None when gap_s < MIN_GAPS_S; chain_I: the loudness after the default chain's filters (None: I, no compressor)
Measure = namedtuple("Measure", "noise gap_s I lra model chain_I", defaults=(None,))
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
    """Median RMS (dBFS) of the WINDOW-long windows inside spans, over float samples x (full scale 1.0; shape (n,)
    or (n, channels): the mean power of the channels), and the seconds measured: (None, s) when there is no whole
    window. An all-zero window reads SILENCE_DB."""
    import numpy as np
    x = np.asarray(x); x = x.reshape(len(x), -1)
    win = int(WINDOW * sr); levels = []
    for a, b in spans:
        seg = x[max(0, int(a * sr)):max(0, int(b * sr))]
        n = len(seg) // win
        if n:
            rms = np.sqrt(np.mean(seg[:n * win].reshape(n, win * x.shape[1]).astype(np.float64) ** 2, axis=1))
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


def _near_neutral(target, level, why):
    """Pick of the near-neutral chain at level LUFS (rounded down to 0.1, never above the target)."""
    t = min(target, math.floor(level * 10) / 10)
    return Pick({**NEAR_NEUTRAL, "loudnorm": {"I": t}}, why(t))


def pick(m, target):
    """The chain for a Measure at the preset's loudness target (LUFS): Pick(audio, reason). audio is what to merge
    into the video preset's "audio" (None: the default chain stays); reason is the sentence the tool prints."""
    if m.noise is None:
        if m.model:
            return _near_neutral(target, m.I, lambda t: f"pauses too short to measure ({m.gap_s:.1f} s), phone "
                                 f"recording ({m.model}): near-neutral chain at its own level, target {t:g} LUFS")
        return Pick(None, f"pauses too short to measure ({m.gap_s:.1f} s), not a phone recording: default chain kept")
    chain_I = m.I if m.chain_I is None else m.chain_I
    at_target = m.noise + target - chain_I
    said = (f"noise {m.noise:.1f} dBFS in {m.gap_s:.0f} s of pauses, {m.I:.1f} LUFS"
            + (f" ({chain_I:.1f} after the compressor)" if m.chain_I is not None else "")
            + f", LRA {m.lra:.1f} LU; at {target:g} LUFS the noise would sit at {at_target:.1f} dBFS")
    if at_target <= NOISE_MAX:
        return Pick(None, f"{said} (<= {NOISE_MAX:g}): default chain kept")
    # no compressor in the near-neutral chain: the gain is measured against the recording's own loudness
    return _near_neutral(target, max(m.I, m.I + (NOISE_MAX - m.noise)), lambda t:
                         f"{said} (> {NOISE_MAX:g}): near-neutral chain (no compressor, highpass 20 Hz), target {t:g} "
                         f"LUFS (noise at {m.noise + t - m.I:.1f} dBFS)")


def loudness(path, af="anull"):
    """(integrated loudness LUFS, LRA LU) of the 1st audio stream after the filters af, from ebur128's summary."""
    r = ff.run(["-i", path, "-map", "0:a:0", "-af", f"{af},ebur128=framelog=quiet", "-f", "null", "-"],
               loglevel="info")
    summary = r.stderr[r.stderr.rfind("Summary:"):]
    i = re.search(r"I:\s*(-?inf|-?[\d.]+) LUFS", summary); lra = re.search(r"LRA:\s*(-?[\d.]+) LU", summary)
    if not i or not lra:
        raise ff.FFmpegError(f"could not measure the loudness of {path}", r.stderr[-800:])
    return float(i.group(1)), float(lra.group(1))


def measure(path, words, duration, A):
    """Measure of a recording: the pause noise (from words' times), loudness, LRA, the phone model and the loudness
    after the filters of the chain A (the resolved preset's "audio") before loudnorm."""
    import numpy as np
    x = (np.frombuffer(ff.pcm(path, SR, ch=2, af=clock.ALIGN), np.int16).astype(np.float32) / 32768.0).reshape(-1, 2)
    noise, gap_s = noise_db(x, SR, pauses(words, duration or len(x) / SR))
    I, lra = loudness(path)
    if not math.isfinite(I):
        raise ff.FFmpegError(f"silent audio in {path}")
    chain_I = loudness(path, postaudio.chain(A))[0]
    return Measure(noise if gap_s >= MIN_GAPS_S else None, gap_s, I, lra, is_phone(ff.tags(path)), chain_I)


def _get_path(d, k):
    return d.get(k[0]) if len(k) == 1 else (d.get(k[0]) or {}).get(k[1])


def _drop_path(d, k):
    if len(k) == 1:
        d.pop(k[0], None)
    elif isinstance(d.get(k[0]), dict):
        d[k[0]] = {kk: vv for kk, vv in d[k[0]].items() if kk != k[1]}
        if not d[k[0]]:
            del d[k[0]]


def without_own(own):
    """The video preset's own dict with the values voice.py wrote (still as "_voice" records them) taken out."""
    audio = dict(own.get("audio", {}))
    mark = audio.pop("_voice", None)
    wrote = mark.get("wrote", {}) if isinstance(mark, dict) else {}
    for k in OWN_KEYS:
        if _get_path(audio, k) is not None and _get_path(audio, k) == _get_path(wrote, k):
            _drop_path(audio, k)
    out = {kk: vv for kk, vv in own.items() if kk != "audio"}
    return {**out, "audio": audio} if audio else out


def apply(own, p, force=False):
    """The video preset's own dict with the Pick p's audio merged in and recorded in "_voice". Without force, a key of
    OWN_KEYS the preset sets (and voice.py didn't write) to another value raises ValueError naming it."""
    base = without_own(own)
    authors = base.get("audio", {})
    if not force:
        clash = [".".join(k) for k in OWN_KEYS
                 if _get_path(authors, k) is not None and _get_path(authors, k) != _get_path(p.audio, k)]
        if clash:
            raise ValueError(", ".join(f"audio.{k}" for k in clash))
    audio = copy.deepcopy(p.audio)
    return {**base,
            "audio": preset.merge(authors, {**audio, "_voice": {"wrote": copy.deepcopy(audio), "why": p.reason}})}


def _write(path, P):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(P, f, indent=1, ensure_ascii=False); f.write("\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Measure the recording's noise and pick the starting voice chain.")
    ap.add_argument("--name", required=True, help="video folder videos/<name>/ (needs transcript.json)")
    ap.add_argument("--video", help="the recording (default: transcript.json's \"audio\")")
    ap.add_argument("--force", action="store_true", help="replace the author's audio keys with the pick")
    a = ap.parse_args(argv)
    v = workspace.named(ap, a.name).require()
    skipped = levels.skipped("chain", levels.of_video(v))
    if skipped:
        print(f"voice: {skipped}")
        return None
    transcript = v.transcript()
    rec = a.video or v.recording()
    why = clock.refusal(transcript, rec, v.path(workspace.TRANSCRIPT))
    if why:
        raise SystemExit("voice: " + why.replace("--name <name>", f"--name {v.arg}"))
    out = v.path("preset.json")
    own = workspace.load(out) if os.path.exists(out) else {"base": os.path.relpath(workspace.BASE_PRESET, ROOT)}
    authors = without_own(own)
    A = preset.inherit(authors).get("audio", {})
    if A.get("chain") == "off":
        print(f"voice: {out} has \"chain\": \"off\" (the voice as recorded, no target): nothing to pick")
        return None
    target = A.get("loudnorm", {}).get("I")
    if target is None:
        raise SystemExit(f"voice: {out} has no audio.loudnorm.I (a preset without \"base\"?)")
    try:
        m = measure(rec, transcript.get("words") or [], transcript.get("duration"), A)
    except ff.FFmpegError as e:
        raise SystemExit(f"voice: {e}")
    p = pick(m, target)
    if p.audio is None:
        if authors != own:
            _write(out, authors)  # an earlier pick no longer holds: back to the default
        print(f"voice: {p.reason}")
        return p
    try:
        new = apply(own, p, a.force)
    except ValueError as e:
        raise SystemExit(f"voice: {p.reason}. Not written: {out} sets {e} to another value (the author's choice); "
                         f"--force replaces it with this pick")
    _write(out, new)
    print(f"voice: {p.reason}: {out}")
    return p


if __name__ == "__main__":
    main()
