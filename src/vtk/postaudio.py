#!/usr/bin/env python3
"""Deterministic audio treatment, in 2 passes, over the assembled video.

Chain (fixed order, parameters in the preset): high-pass filter -> voice EQ (optional) -> exciter
(optional: synthetic high harmonics, "air" a band-limited recording lacks) -> noise reduction (afftdn, OFF in the preset:
it made the voice robotic with the microphone used) -> gentle compressor -> pre-limiter -> loudnorm measured
(pass 1) and applied LINEAR (pass 2: fixed gain, no pumping) -> final limiter.
The video is copied without re-encoding; audio comes out as AAC 48 kHz. Accepts render.py's final.mov (h264 + PCM).

Passthrough ("chain": "off" in the preset's audio; default "on", the chain above, by a craft rule: the platforms
play every video at their own loudness, so a final off their target gets turned up or down on the phone and the
voice level jumps between videos): the voice as recorded, for a
recording whose own audio the author keeps (a phone's). No filter, no compressor, no loudnorm: only the effects mix,
the final peak limiter (TP - tp_margin_db, same check and retries as below), the AAC encode and the measurement.
There is no loudness target in that mode, so it needs only loudnorm.TP and bitrate; the ok line gives the mode and
the measured loudness, which is whatever the recording had. The chain settings a chain "off" preset still carries
(loudnorm.I/LRA, highpass_hz, eq, exciter, denoise, compressor, pre_limiter: usually inherited from the base preset)
are ignored, and one line says which: "chain off: ignoring loudnorm.I, compressor (from the preset)". A notice,
not a refusal: the base always carries them and a video preset cannot remove a base key.

Pre-limiter: loudnorm only applies linear gain if measured peak + gain <= target peak. Real speech has short peaks
(plosives) far above the average level; without a pre-limiter loudnorm silently falls back to dynamic mode. With
"pre_limiter": "auto" pass 1 computes the limit that makes linear possible (with headroom) and measures again.
A number < 1 in the preset is a fixed limit (linear, 0-1) always applied; "auto" still lowers it further if needed.
Final peak: planned for TP - tp_margin_db (headroom for AAC, which raises the peak). The result is measured; if the
peak exceeds the target, it redoes it with more headroom. Off target (|I - target| > 0.5 LU or peak > TP):
exits with an error.
What the final limiter did, in both modes, ends the ok line: "limiter -1.9 dB (true peak in -0.6 dBTP, limit -2.5)"
or "limiter idle (...)". ebur128 measures the true peak of the stream entering the final limiter (192 kHz, before
AAC) inside the encode pass itself, no extra pass; the dB figure is that peak minus the limit (TP - tp_margin_db of
the last attempt): the gain reduction at the loudest peak, the most the limiter took off anywhere. In chain "off"
that peak is the recording's own (with the effects), and the final limiter is the only peak reduction. In chain "on"
it is after the linear gain, which pass 1 plans under the limit (the pre-limiter already took the peaks down), so
"idle" is the usual reading there and says nothing about how much was limited: chain "on" names the pre-limiter
first, "pre-limiter -3.0 dB (peak in -0.5 dBTP, limit -3.5), limiter idle (...)". Its dB figure is the true peak
going into it (pass 1's first measurement, which runs without it: no extra pass) minus its limit; "pre-limiter off"
when linear gain needed none; "pre-limiter limit -6.0 (peak in not measured)" for a fixed pre_limiter, which is in
pass 1 from the start. Compare on with off by the total: in "on" the peak reduction is pre-limiter + final limiter.
The returned dict has them as limiter_in_tp, limiter_limit, limiter_cut_db (0 when idle), pre_limiter_in_tp and
pre_limiter_cut_db (None in "off", or when not measured).

Sound effects (optional): --sfx videos/<name>/sfx.json (taken by --name when it exists) mixes the effects from sfx/ (src/vtk/sfx.py, skill
sound-effects) into an intermediate file before the chain, in both modes; the final loudness stays on target. They go
through the compressor together with the voice (2:1, gentle: doesn't change their sound audibly). The intermediate is
float PCM (pcm_f32le): a hot voice (chain off keeps a phone's, near 0 dBFS) plus an effect can sum
over full scale, and 16-bit PCM would clip those samples flat before the final limiter could act on them.
Before any ffmpeg call the effects are checked against plan.json's timeline.Timeline (sfx.check, as sfx.py check: a
whoosh on a J/L-cut join, or on a join the render punched in, as punch.json next to --in records it; a cue past
the end): --plan, default videos/<name>/plan.json with --name, else plan.json
next to --sfx. With cues and no plan found it refuses (--no-plan, only when there is no plan: the basic check only). It also refuses an --in whose duration differs from the
plan's by more than one frame (a render made from another plan, or one chapter's chapterNN.mov: the loudness runs once,
on the whole video), with or without effects, whenever it has the plan (--plan, or --name's plan.json), and warns when
plan.json is newer than sfx.json (the effect times may be stale after a re-cut).

Edit level (edit.json "level" with --name, src/vtk/levels.py): below the "chain" step's level the chain is "off"
whatever the preset says (the recording's sound, peak-limited), and below the "sfx" step's level sfx.json is not
mixed; each says so (levels.skipped()'s line). Without --name: levels.DEFAULT, everything as above.

Usage:
  python3 src/vtk/postaudio.py --name <name>   # videos/<name>/render/final.mov -> videos/<name>/final.mp4
  python3 src/vtk/postaudio.py --preset presets/tiktok-vertical.json --in final.mov --out final.mp4 [--sfx sfx.json]
                               [--plan plan.json | --no-plan]
--name fills --preset (videos/<name>/preset.json, or the default base preset, video.BASE_PRESET, when it has none),
--in, --out and --sfx (videos/<name>/sfx.json when it exists: no file, or [], mixes nothing; --no-sfx skips it). Each
flag given wins; without --name, --preset, --in and --out are required.
"""
import argparse, json, math, os, re, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.join(ROOT, "src") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import ff, levels, preset, punch, sfx, timeline, video as workspace

EQ_TYPES = {"lowshelf": "lowshelf", "highshelf": "highshelf", "peak": "equalizer"}  # audio.eq: [type, Hz, dB, q]
TOL_I = 0.5           # LU tolerance on the integrated loudness of the result
LIMIT_MIN_DB = -24.0  # lowest alimiter limit (0.0625)
STEP_DB = 0.2         # extra headroom on each new pre-limit / new attempt


def mode(A): return A.get("chain", "on")  # audio.chain: "on" (the chain) or "off" (passthrough)


def db(x): return 20 * math.log10(x)
def lin(d): return 10 ** (d / 20)


def parse_loudnorm(stderr):
    """loudnorm JSON (print_format=json) in ffmpeg's stderr -> dict with floats ('-inf' becomes -inf)."""
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", stderr, re.S)
    if not m: return None
    out = {}
    for k, v in json.loads(m.group(0)).items():
        try: out[k] = float(v)
        except ValueError: out[k] = v
    return out


def check_preset(A):
    if mode(A) not in ("on", "off"): sys.exit("preset: audio.chain must be \"on\" or \"off\" (got %r)" % (mode(A),))
    if mode(A) == "off":
        if "bitrate" not in A: sys.exit("preset: missing audio.bitrate")
        if "TP" not in A.get("loudnorm", {}): sys.exit("preset: missing audio.loudnorm.TP (the final peak)")
        tm = A.get("tp_margin_db", 1.0)
        if not isinstance(tm, (int, float)) or tm < 0: sys.exit("preset: audio.tp_margin_db must be a number >= 0 (got %r)" % (tm,))
        return
    for k in ("highpass_hz", "compressor", "loudnorm", "bitrate"):
        if k not in A: sys.exit("preset: missing audio.%s" % k)
    for k in ("I", "TP", "LRA"):
        if k not in A["loudnorm"]: sys.exit("preset: missing audio.loudnorm.%s" % k)
    pl = A.get("pre_limiter", "auto")
    if pl != "auto" and not (isinstance(pl, (int, float)) and 0.0625 <= pl <= 1):
        sys.exit("preset: audio.pre_limiter must be \"auto\" or a number between 0.0625 and 1 (got %r)" % (pl,))
    tm = A.get("tp_margin_db", 1.0)
    if not isinstance(tm, (int, float)) or tm < 0: sys.exit("preset: audio.tp_margin_db must be a number >= 0 (got %r)" % (tm,))
    eq = A.get("eq", [])
    if not isinstance(eq, list): sys.exit("preset: audio.eq must be a list of [type, freq_hz, gain_db, q]")
    for b in eq:
        ok = (isinstance(b, list) and len(b) == 4 and b[0] in EQ_TYPES and all(isinstance(v, (int, float)) for v in b[1:])
              and 20 <= b[1] <= 20000 and abs(b[2]) <= 12 and 0.1 <= b[3] <= 10)
        if not ok: sys.exit("preset: audio.eq band %r: use [lowshelf|highshelf|peak, 20-20000 Hz, -12..12 dB, q 0.1-10]" % (b,))
    ex = A.get("exciter")
    if ex is not None:
        keys = ("amount", "drive", "freq", "ceil")
        if not (isinstance(ex, dict) and all(isinstance(ex.get(k), (int, float)) for k in keys)
                and 0 < ex["amount"] <= 64 and 0.1 <= ex["drive"] <= 10 and 2000 <= ex["freq"] < ex["ceil"] <= 20000):
            sys.exit("preset: audio.exciter must be {amount 0-64, drive 0.1-10, freq 2000-20000 Hz, ceil > freq} (got %r)" % (ex,))
    if "limiter" in A:
        print("warning: the preset's audio.limiter is no longer used (final limit = TP - tp_margin_db)")


def chain(A, pre_db=None):
    """Filters before loudnorm. pre_db = pre-limiter limit in dBFS (None = no pre-limiter).
    Everything at 192 kHz in both passes: pass 1's loudnorm forces 192 kHz and ffmpeg pulled the whole chain to
    that rate, but in pass 2 (linear) it ran at 48 kHz. A limiter at 48 kHz doesn't see inter-sample peaks,
    and the true peak came out ~2 dB above the measured one. At 192 kHz the limiter acts on the true peak."""
    f = ["aresample=192000", f"highpass=f={A['highpass_hz']}"]
    for kind, hz, g, q in A.get("eq", []):
        f.append(f"{EQ_TYPES[kind]}=f={hz}:g={g}:t=q:w={q}")
    ex = A.get("exciter")
    if ex:
        f.append(f"aexciter=amount={ex['amount']}:drive={ex['drive']}:blend=0:freq={ex['freq']}:ceil={ex['ceil']}:listen=0")
    dn = A.get("denoise") or {}
    if dn.get("enabled"):
        f.append(f"afftdn=nr={dn['nr_db']}:nf={dn['noise_floor_db']}")
    c = A["compressor"]
    f.append(f"acompressor=threshold={c['threshold_linear']}:ratio={c['ratio']}:attack={c['attack_ms']}"
             f":release={c['release_ms']}:makeup={c['makeup']}")
    if pre_db is not None:
        # level=0: alimiter's auto-level would raise the gain back; latency=1: no ~5 ms audio delay
        f.append(f"alimiter=limit={lin(pre_db):.6f}:attack=5:release=50:level=0:latency=1")
    return ",".join(f)


def final_limiter(A, margin):
    """The last filters of both modes: the true-peak limit at TP - margin (at 192 kHz), then back to 48 kHz.
    Right before it, ebur128 measures the true peak going in (it passes the audio through untouched; its summary
    lands in the same pass's stderr, so the report costs no extra pass): read back with limiter_input."""
    return (f"ebur128=peak=true:framelog=quiet,"
            f"alimiter=limit={lin(A['loudnorm']['TP'] - margin):.6f}:level=0:latency=1,aresample=48000")


def limiter_input(stderr):
    """ebur128's summary in an encode pass's stderr -> the true peak (dBTP, 0.1 dB steps) entering the final
    limiter, or None."""
    m = re.search(r"True peak:\s*Peak:\s*(-?inf|-?[\d.]+) dBFS", stderr)
    return float(m.group(1)) if m else None


def limiter_report(tp_in, limit):
    """What the final limiter did: (cut in dB, words for the ok line). The cut is how far the true peak going in
    sat above the limit: the gain reduction at the loudest peak, the most the limiter took off anywhere (quieter
    peaks lose less, and most of the voice nothing). 0 = idle: no peak reached the limit."""
    cut = tp_in - limit if tp_in > limit else 0.0
    what = "idle" if cut == 0 else "-%.1f dB" % cut
    return cut, "limiter %s (true peak in %.1f dBTP, limit %.1f)" % (what, tp_in, limit)


def pre_limiter_report(pre, peak_in):
    """What the pre-limiter did (chain "on"): (cut in dB, words for the ok line). pre = its limit in dBFS (None = not
    in the chain); peak_in = the true peak going into it, from pass 1's first measurement when that one ran without
    it (auto), else None (a fixed pre_limiter is there from the start: the cut is unknown and not claimed, None)."""
    if pre is None: return 0.0, "pre-limiter off"
    if peak_in is None: return None, "pre-limiter limit %.1f (peak in not measured)" % pre
    cut = max(peak_in - pre, 0.0)
    return cut, "pre-limiter -%.1f dB (peak in %.1f dBTP, limit %.1f)" % (cut, peak_in, pre)


# Chain-only settings (the preset key, and what makes it act in chain "on"): chain "off" reads none of them.
CHAIN_ONLY = (("loudnorm.I", lambda A: "I" in A.get("loudnorm", {})), ("loudnorm.LRA", lambda A: "LRA" in A.get("loudnorm", {})),
              ("highpass_hz", lambda A: "highpass_hz" in A), ("eq", lambda A: bool(A.get("eq"))),
              ("exciter", lambda A: bool(A.get("exciter"))), ("denoise", lambda A: bool((A.get("denoise") or {}).get("enabled"))),
              ("compressor", lambda A: "compressor" in A), ("pre_limiter", lambda A: "pre_limiter" in A))


def ignored_chain_keys(A):
    """The chain settings present in a chain "off" preset, which off ignores ([] in chain "on"). An empty eq and a
    denoise with enabled false would do nothing in "on" either, so they are not named."""
    return [] if mode(A) != "off" else [k for k, present in CHAIN_ONLY if present(A)]


def excess(m, I, tp_plan):
    """How much (dB) the peak would exceed tp_plan with linear gain up to I. <= 0: linear is possible."""
    return m["input_tp"] + (I - m["input_i"]) - tp_plan


def next_pre_db(m, I, tp_plan, cur_db):
    """Next pre-limiter limit: lowers the peak by the excess, plus headroom (the loudness drops a little too)."""
    base = m["input_tp"] if cur_db is None else min(cur_db, m["input_tp"])
    return base - excess(m, I, tp_plan) - STEP_DB


def ffmpeg_ln(args):
    """ff.run at loglevel info (loudnorm reports there) -> (result, loudnorm's JSON or None). A failed run comes back
    as a result with its stderr, for the caller's own message; ffmpeg missing exits."""
    try: r = ff.run(args, loglevel="info")
    except ff.FFmpegError as e:
        if e.missing: sys.exit(str(e))
        r = subprocess.CompletedProcess(args, 1, "", e.stderr)
    return r, parse_loudnorm(r.stderr)


def measure(inp, af, base):
    r, m = ffmpeg_ln(["-i", inp, "-map", "0:a:0", "-af", f"{af},loudnorm={base}:print_format=json", "-f", "null", "-"])
    if m is None:
        if "matches no streams" in r.stderr: sys.exit("%s has no audio track" % inp)
        print(r.stderr[-800:]); sys.exit("could not measure the loudness of %s" % inp)
    if not math.isfinite(m["input_i"]) or m["input_i"] <= -70:
        sys.exit("silent audio (loudness %s LUFS) in %s: check the audio track" % (m["input_i"], inp))
    return m


def find_pre_limit(inp, A, base, margin):
    """Pass 1 (+ re-measurements): finds the pre-limit that keeps linear gain within TP - margin.
    -> (pre-limit dBFS or None, the last measurement, the true peak going into the pre-limiter or None): that peak is
    the first measurement's when it ran without a pre-limiter (auto), free; a fixed pre_limiter leaves it unknown."""
    I, tp_plan = A["loudnorm"]["I"], A["loudnorm"]["TP"] - margin
    pl = A.get("pre_limiter", "auto")
    pre = db(pl) if isinstance(pl, (int, float)) and pl < 1 else None
    peak_in = None
    for i in range(6):
        m = measure(inp, chain(A, pre), base)
        if i == 0 and pre is None: peak_in = m["input_tp"]
        print("measured%s: %.2f LUFS, peak %.2f dBTP, LRA %.2f -> gain %+.2f dB, predicted peak %.2f (plan %.2f)" % (
            "" if pre is None else " (pre-limit %.2f dBFS)" % pre, m["input_i"], m["input_tp"], m["input_lra"],
            I - m["input_i"], m["input_tp"] + I - m["input_i"], tp_plan))
        if excess(m, I, tp_plan) <= 0: return pre, m, peak_in
        pre = next_pre_db(m, I, tp_plan, pre)
        if pre < LIMIT_MIN_DB:
            sys.exit("peaks too high to reach %s LUFS with peak %s: would need to limit to %.1f dBFS (minimum %.0f)"
                     % (I, A["loudnorm"]["TP"], pre, LIMIT_MIN_DB))
    sys.exit("could not find a pre-limit that allows linear loudnorm")


def encode(inp, out, A, base, pre, m, margin):
    """Pass 2: linear loudnorm with the measured values -> AAC. Returns (normalization_type, true peak entering the
    final limiter)."""
    ln2 = (f"loudnorm={base}:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
           f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true:print_format=json")
    af = f"{chain(A, pre)},{ln2},{final_limiter(A, margin)}"
    r, j = ffmpeg_ln(["-y", "-i", inp, "-map", "0:v?", "-map", "0:a:0", "-c:v", "copy", "-af", af,
                      "-c:a", "aac", "-b:a", A["bitrate"], "-ar", "48000", "-movflags", "+faststart", out])
    tp_in = limiter_input(r.stderr)
    if r.returncode or j is None or tp_in is None:
        print(r.stderr[-800:]); sys.exit("ffmpeg failed in pass 2")
    return j["normalization_type"], tp_in


def encode_passthrough(inp, out, A, margin):
    """chain "off": the audio as it is, only the final limiter (at 192 kHz, like the chain, to see the true peak)
    -> AAC. Returns the true peak entering the final limiter: the recording's (or the effects mix's) own."""
    af = f"aresample=192000,{final_limiter(A, margin)}"
    r, _ = ffmpeg_ln(["-y", "-i", inp, "-map", "0:v?", "-map", "0:a:0", "-c:v", "copy", "-af", af,
                      "-c:a", "aac", "-b:a", A["bitrate"], "-ar", "48000", "-movflags", "+faststart", out])
    tp_in = limiter_input(r.stderr)
    if r.returncode or tp_in is None:
        print(r.stderr[-800:]); sys.exit("ffmpeg failed encoding the audio (chain off)")
    return tp_in


def check_duration(inp, tl):
    """Exits when inp's duration differs from the plan's by more than one frame: a render made from another plan,
    where the effect times (final time of plan.json) would land in the wrong place, or a part of the video (render.py
    --chapter's chapterNN.mov), whose loudness measured alone would differ from its neighbours'."""
    try: got = ff.probe(inp).duration
    except ff.FFmpegError as e: sys.exit(f"could not read the duration of {inp}: {e}")
    if abs(got - tl.duration) > 1 / tl.fps + 1e-6:
        sys.exit(f"{inp} lasts {got:.2f} s but plan.json gives {tl.duration:.2f} s: rendered from another plan, or "
                 f"one chapter (chapterNN.mov: the loudness runs once, on the whole final.mov)? Run render.py again "
                 f"(or check --plan)")


def mix_sfx(inp, cues, tmp, tl=None, punched=()):
    """Mixes the effects into the audio track (float PCM, so a sum over 0 dBFS reaches the final limiter unclipped;
    video copied) and returns the path of the intermediate file.
    With tl (plan.json's timeline.Timeline), the cues get sfx.check against it (a whoosh on a J/L-cut join, a cue
    past the end) and inp must last as long as the plan; without it, only the basic check. Every refusal comes
    before any ffmpeg call."""
    errors = sfx.check(cues, tl=tl, punched=punched)
    if errors: sys.exit("sfx.json has problems:\n  " + "\n  ".join(errors))
    if tl is not None: check_duration(inp, tl)
    missing = sorted({c["sound"] for c in cues if not os.path.exists(sfx.path(c["sound"]))})
    if missing: sys.exit("missing files in sfx/: %s (run src/vtk/sfx.py generate)" % missing)
    ins = [x for c in cues for x in ("-i", sfx.path(c["sound"]))]
    try:
        ff.run(["-y", "-i", inp, *ins, "-filter_complex", "[0:a:0]anull[voice];" + sfx.mix_filter(cues),
                "-map", "0:v?", "-map", "[mix]", "-c:v", "copy", "-c:a", "pcm_f32le", "-ar", "48000", "-f", "mov", tmp])
    except ff.FFmpegError as e: sys.exit(f"could not mix the effects: {e}")
    print("sound effects: %d mixed" % len(cues))
    return tmp


def run(inp, out, A, cues=(), tl=None, punched=()):
    check_preset(A)
    ignored = ignored_chain_keys(A)
    if ignored:
        # A notice, not a refusal (CODING_STANDARDS rule 2): these values usually come from the preset's base
        # (tiktok-vertical always carries loudnorm.I and the compressor), and a video preset can only add keys, not
        # remove them, so refusing would make chain "off" unusable over a base. Off reads none of them.
        print("chain off: ignoring %s (from the preset)" % ", ".join(ignored))
    if cues:
        inp = mix_sfx(inp, list(cues), os.path.splitext(out)[0] + ".sfx.mov", tl, punched)
    elif tl is not None:
        check_duration(inp, tl)
    passthrough = mode(A) == "off"
    ln = A["loudnorm"]
    # in chain "off" I and LRA are only loudnorm's measuring arguments: the result is never pulled toward them
    base = f"I={ln.get('I', -14)}:TP={ln['TP']}:LRA={ln.get('LRA', 11)}"
    root, ext = os.path.splitext(out); tmp = root + ".tmp" + ext
    margin = float(A.get("tp_margin_db", 1.0))
    pre = nt = peak_in = None
    for attempt in range(3):
        if passthrough:
            tp_in = encode_passthrough(inp, tmp, A, margin)
        else:
            pre, m, peak_in = find_pre_limit(inp, A, base, margin)
            nt, tp_in = encode(inp, tmp, A, base, pre, m, margin)
            print("pass 2: normalization_type=%s" % nt)
            if nt != "linear":
                print("warning: loudnorm fell back to dynamic mode (loudness varies over the video); check the pre-limiter")
        k = measure(tmp, "anull", base)
        target = "no loudness target" if passthrough else "target %s LUFS" % ln["I"]
        print("result: %.2f LUFS, peak %.2f dBTP (%s, peak <= %s)" % (k["input_i"], k["input_tp"], target, ln["TP"]))
        if k["input_tp"] > ln["TP"] and attempt < 2:
            margin += k["input_tp"] - ln["TP"] + STEP_DB
            print("peak above target after AAC: redoing with %.2f dB headroom" % margin); continue
        break
    if passthrough and k["input_tp"] > ln["TP"]:
        sys.exit("off target: peak %.2f dBTP (max %s, chain off). File kept at %s for checking" % (k["input_tp"], ln["TP"], tmp))
    if not passthrough and (abs(k["input_i"] - ln["I"]) > TOL_I or k["input_tp"] > ln["TP"]):
        sys.exit("off target: %.2f LUFS (target %s +-%s), peak %.2f dBTP (max %s). File kept at %s for checking"
                 % (k["input_i"], ln["I"], TOL_I, k["input_tp"], ln["TP"], tmp))
    os.replace(tmp, out)
    limit = ln["TP"] - margin
    cut, lim = limiter_report(tp_in, limit)
    pre_cut = None
    if not passthrough:  # chain on: the pre-limiter's share of the peak reduction comes first
        pre_cut, pre_words = pre_limiter_report(pre, peak_in)
        lim = pre_words + ", " + lim
    print("ok (chain %s): %s, %.1f LUFS, peak %.1f dBTP%s, %s" % (mode(A), out, k["input_i"], k["input_tp"],
                                                                   "" if nt is None else ", normalization_type=" + nt, lim))
    if cues and os.path.exists(inp): os.remove(inp)  # the intermediate file with the effects
    return {"mode": mode(A), "I": k["input_i"], "TP": k["input_tp"], "normalization_type": nt, "pre_limit_db": pre,
            "pre_limiter_in_tp": peak_in, "pre_limiter_cut_db": pre_cut, "margin_db": margin, "limiter_in_tp": tp_in, "limiter_limit": limit, "limiter_cut_db": cut}


def plan_timeline(a, v, cues):
    """The timeline.Timeline of the plan the effects and --in's duration are checked against, or None (no plan to
    find: no --plan, no --name's and no effects; or --no-plan with no plan). --plan, else videos/<name>/plan.json
    with --name, else plan.json next to --sfx; the fps is sfx.py check's (sfx.plan_fps), so both give the same
    verdict. Exits: an explicit --plan missing, effects with no plan found, --no-plan while the plan exists (a
    checkable rule refuses: fix sfx.json), a plan render would refuse. Warns when plan.json is newer than sfx.json
    (the effect times may be stale after a re-cut)."""
    if a.plan:
        path = a.plan
    elif v:
        path = v.path(workspace.PLAN)
    elif cues:
        path = os.path.join(os.path.dirname(os.path.abspath(a.sfx)), workspace.PLAN)
    else:
        return None
    if not cues and a.plan is None and not os.path.exists(path):
        return None  # no effects to place: nothing needs the plan
    if a.no_plan:
        if os.path.exists(path):
            if cues:
                sys.exit(f"--no-plan, but {path} exists: the effects and --in's duration are checked against it. Fix "
                         "sfx.json (or --in) instead")
            sys.exit(f"--no-plan, but {path} exists: --in's duration is checked against it (no effects to mix). Drop "
                     "--no-plan; if the duration is then refused, --in came from another plan: render again")
        print("--no-plan: effects get the basic check only (no J-cut joins, no video duration)")
        return None
    if a.plan is None and not os.path.exists(path):
        sys.exit(f"{path} not found: the effects are checked against the plan (J-cut joins, the video's end). "
                 f"Pass --plan, or --no-plan for the basic check only")
    plan = workspace.load_plan(path, v)
    if cues and os.path.getmtime(path) > os.path.getmtime(a.sfx):
        print(f"warning: {path} is newer than {a.sfx}: after a re-cut the effect times may be stale "
              f"(check them with sfx.py marks)")
    try: return timeline.Timeline(plan, sfx.plan_fps(a.preset, path))
    except timeline.TimelineError as e: sys.exit(f"{path}: {e}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--name", help="video folder videos/<name>/: fills --preset, --in, --out and --sfx")
    ap.add_argument("--preset", help=workspace.PRESET_HELP)
    ap.add_argument("--in", dest="inp", help="default: videos/<name>/render/final.mov")
    ap.add_argument("--out", help="output video (.mp4); default: videos/<name>/final.mp4")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--sfx", help="sound effects (skill sound-effects); default: videos/<name>/sfx.json, if it exists")
    g.add_argument("--no-sfx", action="store_true", help="mix no effects, even with videos/<name>/sfx.json")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--plan", help="plan.json the effects are checked against; default: videos/<name>/plan.json, "
                                  "or plan.json next to --sfx")
    g.add_argument("--no-plan", action="store_true", help="when there is no plan.json: only the basic check of the "
                                                         "effects (no J-cut joins, no video duration)")
    a = ap.parse_args(argv)
    v = workspace.fill(ap, a, {"preset": workspace.Video.preset_path, "inp": os.path.join(workspace.RENDER, "final.mov"),
                               "out": workspace.FINAL})
    level = levels.of_video(v)
    if v and a.sfx is None and not a.no_sfx and os.path.exists(v.path(workspace.SFX)):
        a.sfx = v.path(workspace.SFX)
    if not os.path.exists(a.inp): sys.exit("%s not found" % a.inp)
    if os.path.abspath(a.inp) == os.path.abspath(a.out): sys.exit("--out must be different from --in")
    cues = workspace.load(a.sfx) if a.sfx else []
    no_sfx, no_chain = levels.skipped("sfx", level), levels.skipped("chain", level)
    if cues and no_sfx: print(no_sfx); cues = []
    tl = plan_timeline(a, v, cues)
    A = preset.load(a.preset)["audio"]
    if no_chain: print(no_chain); A = {**A, "chain": "off"}  # the recording's own sound, only peak-limited
    rec = os.path.join(os.path.dirname(os.path.abspath(a.inp)), workspace.PUNCH)  # the punch-ins of the render
    punched = punch.punched(workspace.load(rec), tl) if cues and tl and os.path.exists(rec) else ()
    return run(a.inp, a.out, A, cues, tl, punched)


if __name__ == "__main__":
    main()
