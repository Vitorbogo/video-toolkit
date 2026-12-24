#!/usr/bin/env python3
"""Renders one excerpt of a plan N ways (hard cut, punch-in, J-cut at two lengths, an L-cut...) so the author can
watch them side by side BEFORE a new cut technique gets code (issue #10). This step decided the J-cut (#8) and
caught two design bugs before any code.

Usage:
  bin/py src/vtk/variants.py --name <name> --video REC.mov --join 2 --variants variants.json
  # --name fills --preset (videos/<name>/preset.json, or the default base preset, video.BASE_PRESET, when it has none),
  # --plan (videos/<name>/plan.json) and --out (videos/<name>/variants); each flag given wins
  # --join N: the join plan[N] | plan[N+1], --ctx seconds of each piece around it (default 3)
  # --range T0,T1: any range of the RECORDING instead (the plan's pieces clipped to it, snapped to the frame grid)

Variants (a JSON file or inline JSON): a list of {"name": .., key: value, ...}. Each variant changes ONE piece of
the excerpt, the target: in --join mode the piece the join leads into (plan[N+1]), else "piece" (index in the full
plan). Every other key is set on the target as it is ("z": 1.1, "j": [-0.3, "both"] = an L-cut); null removes it.
Shortcuts: "V" = voice-before-picture in seconds, measured from the target's first word (jcut.py's convention),
written as "j": [lead, "area"] with "area" (default "both"). A V whose borrowed footage would reach the target's
first word is skipped, and so is an L-cut longer than the removed gap. Every variant's whole excerpt is checked by
src/vtk/timeline.py, render's own rule: one whose leads leave a piece no picture (the variant's, or a J-cut the plan
already has on a piece the range shortens) is skipped before anything renders.
Unlike cuts.py, WHY the gap was removed is not checked (filler, retake): the author is watching. A variant with only
a name renders the excerpt as the plan has it; in --range mode the plan's own J-cuts stay on the other pieces.
Default in --join mode: hard cut, punch-in 1.1, J-cut V 0.25 and 0.6 (add {"V": .., "area": "camera"} or "slide"
for one area only). With a camera-only preset (no slide panel) the camera is the only area: "both" becomes
"camera", and "slide" is an error.

The excerpt is rendered by render.render_plan, as the real video will be (captions burned in as captions.burned says),
without the automatic punch-in (src/vtk/punch.py): each variant states its own framing ("z"). Out: <tag>_<k>-<name>.mkv per variant (picture
and PCM sound copied from render.py's final.mov; its work/ is deleted) and <tag>_report.json (join measurements,
picture lead, frames, audio samples). The sound is the same in every variant; every output must have the same frame
count and audio length, or this exits with an error. Loudness (postaudio.py) is not applied: same for all,
irrelevant to the comparison.
"""
import argparse, copy, json, os, re, shutil, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.join(ROOT, "src") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import captions, ff, jcut, palette, preset, render, timeline, video as workspace

CTX = 3.0  # seconds of each piece around a join
DEFAULT = [{"name": "hard", "j": None, "z": None}, {"name": "punch-in", "j": None, "z": 1.1},
           {"name": "J0.25", "V": 0.25, "z": None}, {"name": "J0.6", "V": 0.6, "z": None}]
NAME_RE = re.compile(r"^[\w.+-]+$")
RESERVED = ("name", "piece", "V", "area")  # variant keys that are not plan.json keys


def join_range(plan, n, ctx=CTX):
    """Recording range around the join plan[n] | plan[n+1]: ctx s before A's end, ctx s after B's start."""
    if not 0 <= n < len(plan) - 1:
        raise SystemExit(f"variants: no join {n} (the plan has {len(plan)} pieces, joins 0..{len(plan) - 2})")
    return plan[n]["e"] - ctx, plan[n + 1]["s"] + ctx


def check_names(vs):
    names = [v.get("name") for v in vs]
    for n in names:
        if not isinstance(n, str) or not NAME_RE.match(n):
            raise SystemExit(f"variants: every variant needs a \"name\" usable in a file name (got {n!r})")
    if len(set(names)) != len(names):
        raise SystemExit("variants: two variants with the same name")


def _problem(plan, k, fps):
    """Why the variant's plan can't be rendered, or None. The whole excerpt goes through render's own timeline
    (timeline.Timeline), so every piece's J/L-cut counts, not only the target's. On the target k: a J/L-cut needs a
    piece before it, and an L-cut (negative lead) longer than the removed gap would show the piece before still
    speaking under the next voice."""
    lead = float(plan[k]["j"][0]) if k is not None and plan[k].get("j") else 0.0
    if k == 0 and lead: return "a J/L-cut needs a piece before the target in the excerpt"
    try:
        timeline.Timeline(plan, fps)
    except timeline.TimelineError as e:
        return f"{e} (excerpt too short: --ctx, or a J-cut next to it)"
    if lead < 0:
        A, B = plan[k - 1], plan[k]
        if -lead > B["s"] - A["e"] + 1e-6:
            return f"an L-cut of {-lead:g} s reaches past the removed gap ({B['s'] - A['e']:.2f} s): A still speaking"
    return None


def camera_only(plan, name):
    """No slide panel (a camera-only preset): the camera is the whole picture, so every J/L-cut's area becomes
    "camera"; a slide-only one would move nothing and is an error."""
    for c in plan:
        j = c.get("j")
        if not j: continue
        if len(j) > 1 and j[1] == "slide":
            raise SystemExit(f"variants: {name}: a slide-only J/L-cut, and the preset has no slide panel (camera "
                             "only): use \"camera\" or leave the area out")
        c["j"] = [j[0], "camera"]


def apply(ex, variant, k, fps, slide=True):
    """Excerpt + one variant on its piece k -> (plan for render.py, report entry). The entry has "skipped" when
    the variant can't be rendered (a V longer than the silent footage, a lead that leaves a piece no picture). k
    None: a variant that changes nothing (the excerpt as the plan has it). slide=False: a camera-only preset
    (camera_only())."""
    check_names([variant])
    plan = copy.deepcopy(ex)
    if k is None:
        if any(key != "name" for key in variant):
            raise SystemExit(f"variants: {variant['name']}: say which piece it changes (\"piece\": index in plan.json)")
        if not slide: camera_only(plan, variant["name"])
        for c in plan: c.pop("_i", None)
        info = {"name": variant["name"]}
        why = _problem(plan, None, fps)
        if why: info["skipped"] = why
        return plan, info
    T = plan[k]
    info = {"name": variant["name"], "piece": T["_i"]}
    for key, val in variant.items():
        if key in RESERVED: continue
        if val is None: T.pop(key, None)
        else: T[key] = copy.deepcopy(val)
    if "area" in variant and "V" not in variant:
        raise SystemExit(f"variants: {variant['name']}: \"area\" goes with \"V\" (or write \"j\": [lead, area])")
    if "V" in variant:
        area = variant.get("area", "both")
        if area not in jcut.AREAS:
            raise SystemExit(f"variants: {variant['name']}: area {area!r}, expected one of {', '.join(jcut.AREAS)}")
        if k == 0:
            raise SystemExit(f"variants: {variant['name']}: V needs a piece before the target in the excerpt")
        w = jcut.onset(T)
        if w is None:
            raise SystemExit(f"variants: {variant['name']}: the target piece has no word to measure V from")
        V = variant["V"]
        if isinstance(V, bool) or not isinstance(V, (int, float)) or V <= 0:
            raise SystemExit(f"variants: {variant['name']}: V must be seconds > 0 (an L-cut is \"j\": [-lead, area])")
        V, pre = float(V), w - T["s"]
        avail = jcut.silent_footage(plan[k - 1], T)
        lead = jcut.snap_lead(V, pre, avail - pre, fps)
        T["j"] = [round(lead, 6), area]
        info.update(V=V, picture_lead_s=round(lead, 3), lead_silence_s=round(min(lead, pre), 3),
                    lead_speech_s=round(max(0.0, lead - pre), 3))
        if lead < V + pre - 1.0 / fps:
            info["skipped"] = f"needs {V + pre:.2f} s of silent footage after the cut, only {max(0.0, avail):.2f} s"
    if not slide: camera_only(plan, variant["name"])
    if T.get("j"): info.setdefault("picture_lead_s", round(float(T["j"][0]), 3))
    if not info.get("skipped"):
        why = _problem(plan, k, fps)
        if why: info["skipped"] = why
    for c in plan: c.pop("_i", None)
    return plan, info


def mismatches(measured):
    """{name: (frames, samples)} -> one error per variant whose length differs from the first one's."""
    items = list(measured.items())
    if not items: return []
    ref, (q0, a0) = items[0]
    return [f"{n}: {q} frames / {a} audio samples, {ref} has {q0} / {a0}" for n, (q, a) in items[1:]
            if (q, a) != (q0, a0)]


def load_variants(arg):
    if arg is None: return None
    if os.path.exists(arg):
        with open(arg, encoding="utf-8") as f: return json.load(f)
    return json.loads(arg)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Render one excerpt of a plan N ways, to compare side by side.")
    ap.add_argument("--name", help="video folder videos/<name>/: fills --preset, --plan and --out")
    ap.add_argument("--preset", help=workspace.PRESET_HELP)
    ap.add_argument("--video", required=True)
    ap.add_argument("--plan", help="default: videos/<name>/plan.json")
    ap.add_argument("--out", help="default: videos/<name>/variants")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--join", type=int, help="the join plan[N] | plan[N+1]")
    g.add_argument("--range", help="T0,T1 in recording seconds")
    ap.add_argument("--ctx", type=float, default=CTX, help="--join: seconds of each piece around the join")
    ap.add_argument("--variants", help="JSON file or inline JSON list (default in --join mode: hard, punch-in, J-cuts)")
    ap.add_argument("--tag", help="file name prefix (default j<N> or r<T0>-<T1>)")
    ap.add_argument("--scale", type=float, default=1.0); ap.add_argument("--crf", default="20")
    a = ap.parse_args(argv)
    v = workspace.fill(ap, a, {"preset": workspace.Video.preset_path, "plan": workspace.PLAN, "out": "variants"})
    lang = render.caption_lang(v)

    colors = palette.of_video(v, a.preset); P = colors.preset; fps = P["canvas"]["fps"]
    plan = workspace.load_plan(a.plan, v)
    try: burn = captions.burned(P, v.edit() if v else {})  # as the final render draws them
    except ValueError as e: raise SystemExit(f"variants: {e}")
    vs = load_variants(a.variants)
    if a.join is not None:
        t0, t1 = join_range(plan, a.join, a.ctx); target = a.join + 1
        tag = a.tag or f"j{a.join}"
        vs = DEFAULT if vs is None else vs
    else:
        try: t0, t1 = (float(x) for x in a.range.split(","))
        except ValueError: raise SystemExit("variants: --range T0,T1 (recording seconds)")
        target = None
        tag = a.tag or f"r{t0:g}-{t1:g}"
        if vs is None: raise SystemExit("variants: --range needs --variants")
    check_names(vs)
    t0, t1 = timeline.snap(t0, fps), timeline.snap(t1, fps)  # what the excerpt renders (excerpt snaps the same way)
    try:
        ex = timeline.excerpt(plan, t0, t1, fps)
    except timeline.TimelineError as e:
        raise SystemExit(f"variants: {e}")
    out = os.path.abspath(a.out); os.makedirs(out, exist_ok=True)

    report = {"tag": tag, "range": [round(t0, 3), round(t1, 3)], "variants": []}
    if a.join is not None:
        A, B = plan[a.join], plan[a.join + 1]; w = jcut.onset(B)
        report["join"] = {"n": a.join, "A_end": A["e"], "B_start": B["s"], "removed_gap_s": round(B["s"] - A["e"], 3)}
        if w is not None:
            report["join"].update(pre_silence_before_B_voice_s=round(w - B["s"], 3),
                                  silent_footage_after_A_s=round(jcut.silent_footage(A, B), 3))
    measured = {}
    for n, v in enumerate(vs):
        i = v.get("piece", target)
        k = next((k for k, c in enumerate(ex) if c["_i"] == i), None)
        if k is None and i is not None:
            raise SystemExit(f"variants: {v.get('name')}: piece {i} is not in the excerpt "
                             f"(pieces {[c['_i'] for c in ex]}; set \"piece\")")
        vplan, info = apply(ex, v, k, fps, slide=preset.has_slide(P))
        report["variants"].append(info)
        if info.get("skipped"):
            print(f"skipped {v['name']}: {info['skipped']}"); continue
        try:
            r = render.render_plan(vplan, P, a.video, os.path.join(out, "work", v["name"]), scale=a.scale, crf=a.crf,
                                   lang=lang, burn=burn, brand=colors.brand if colors.name else None,
                                   punch=False)  # a variant states its own treatment
        except render.RenderError as e:
            raise SystemExit(f"variants: {v['name']}: {e}")
        if r.final is None:
            raise SystemExit(f"variants: {v['name']}: render stopped before final.mov")
        name = f"{tag}_{n}-{v['name']}.mkv"  # not .mov: the guard treats every .mov as an original recording
        try:
            ff.run(["-y", "-i", r.final, "-c", "copy", os.path.join(out, name)])
            info["frames"], info["samples"] = measured[v["name"]] = ff.measure(os.path.join(out, name), render.AR)
        except ff.FFmpegError as e:
            raise SystemExit(f"variants: {name}: {e}")
        info["file"] = name
    with open(os.path.join(out, f"{tag}_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    shutil.rmtree(os.path.join(out, "work"), ignore_errors=True)  # render.py's .mov clips: the guard keeps .mov
    if not measured:
        raise SystemExit("variants: every variant was skipped (see the report): nothing to compare")
    if len(measured) == 1: print("only one variant rendered: nothing to compare it with")
    errs = mismatches(measured)
    if errs:
        raise SystemExit("variants: the outputs differ in length (they must not):\n  " + "\n  ".join(errs))
    print(f"{len(measured)} variants in {out} ({tag}_report.json), all {next(iter(measured.values()), (0, 0))[0]} frames")


if __name__ == "__main__":
    main()
