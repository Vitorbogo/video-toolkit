#!/usr/bin/env python3
"""Camera looks: turns a preset's camera_filter entry into the ffmpeg filters render.py appends to the camera, and
draws a sheet of the same frames under every look, so a look is picked by looking at it.

A camera_filter entry is either an ffmpeg filter string ("" = none), used as is, or an object:
  {"lut": "profile/<author>/luts/x.cube", "lut_mix": 0.6, "temperature": 5600, "vibrance": 0.15, "filters": "eq=gamma=0.98"}
every key optional, applied in that order:
  lut          a 3D LUT (.cube), relative to the repository root or absolute. LUT files stay out of git (their
               licences vary and the repo is public): the author keeps theirs in profile/<author>/luts/.
  lut_mix      0..1, how much of the LUT (default 1): the LUT is blended with the identity before it is used.
  temperature  white balance in kelvin (ffmpeg colortemperature): 6500 = neutral, lower = warmer, higher = cooler.
  vibrance     -2..2 (ffmpeg vibrance): saturates the dull colours more than the vivid ones (skin back after an
               HDR-to-SDR conversion).
  filters      any other ffmpeg filters, appended last.
The LUT is written, blended, into the output folder as look-<hash>.cube and named there without a path: ffmpeg runs
with cwd = that folder (render.py's clips do), so no path needs escaping inside the filter graph. The name is the
hash of the blended content, so a changed LUT or mix changes the clips' hash and render.py redoes them.

Sheet:
  bin/py src/vtk/look.py --name <name>                          # frames at 20/50/80% of the recording
  bin/py src/vtk/look.py --name <name> --at 5,30 --lut profile/<author>/luts/a.cube --lut profile/<author>/luts/b.cube
One row per time, one column per camera_filter look of the preset (each --lut adds a column, the LUT alone), on the
camera crop of the preset. Output: videos/<name>/looks.jpg (or --out). The recording comes from transcript.json
(or --video), brought to bt709 as render.py does (src/vtk/color.py).
"""
import argparse, hashlib, os, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.join(ROOT, "src") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import color, ff, preset
from vtk import video as workspace

# the sheet's last step: swscale's default yuv to rgb is 2 levels off on a Mac and up to 4 on Linux x86
TO_RGB = "scale=flags=accurate_rnd+full_chroma_int,format=rgb24"
KEYS = ("lut", "lut_mix", "temperature", "vibrance", "filters")


class LookError(Exception):
    pass


def read_cube(path):
    """A .cube file -> (size, domain_min, domain_max, rows [(r, g, b)], red fastest). Raises LookError."""
    size, lo, hi, rows = None, [0.0] * 3, [1.0] * 3, []
    try:
        with open(path, encoding="utf-8", errors="replace") as f: lines = f.read().splitlines()
    except OSError as e:
        raise LookError(f"look: LUT {path}: {e.strerror}")
    for n, line in enumerate(lines, 1):
        w = line.split("#", 1)[0].split()
        if not w or w[0] == "TITLE": continue
        try:
            if w[0] == "LUT_3D_SIZE": size = int(w[1])
            elif w[0] == "LUT_1D_SIZE": raise LookError(f"look: LUT {path} is a 1D LUT: only 3D LUTs (LUT_3D_SIZE)")
            elif w[0] == "DOMAIN_MIN": lo = [float(x) for x in w[1:4]]
            elif w[0] == "DOMAIN_MAX": hi = [float(x) for x in w[1:4]]
            elif len(w) == 3: rows.append(tuple(float(x) for x in w))
            else: raise ValueError
        except (ValueError, IndexError):
            raise LookError(f"look: LUT {path} line {n} can't be read: {line.strip()!r}")
    if not size or size < 2: raise LookError(f"look: LUT {path} has no LUT_3D_SIZE")
    if len(rows) != size ** 3:
        raise LookError(f"look: LUT {path} has {len(rows)} rows, LUT_3D_SIZE {size} needs {size ** 3}")
    return size, lo, hi, rows


def mix_cube(cube, mix):
    """The .cube text of cube blended with the identity: mix 0 = the identity, 1 = the LUT as is."""
    size, lo, hi, rows = cube
    out = [f"LUT_3D_SIZE {size}", "DOMAIN_MIN %s %s %s" % tuple(lo), "DOMAIN_MAX %s %s %s" % tuple(hi)]
    for i, row in enumerate(rows):
        idx = (i % size, i // size % size, i // size ** 2)  # red changes fastest
        ident = [lo[c] + (hi[c] - lo[c]) * idx[c] / (size - 1) for c in range(3)]
        out.append(" ".join("%.6f" % (ident[c] + (row[c] - ident[c]) * mix) for c in range(3)))
    return "\n".join(out) + "\n"


def lut_path(p):
    return p if os.path.isabs(p) else os.path.join(ROOT, p)


def check(spec, name="look"):
    """Errors (list of str) of a camera_filter entry; [] = fine."""
    if isinstance(spec, str): return []
    if not isinstance(spec, dict): return [f"{name}: a look is an ffmpeg filter string or an object, not {spec!r}"]
    errs = [f"{name}: unknown key {k!r} (keys: {', '.join(KEYS)})" for k in spec if k not in KEYS]
    num = lambda k: isinstance(spec[k], (int, float)) and not isinstance(spec[k], bool)
    if "lut" in spec:
        if not isinstance(spec["lut"], str) or not spec["lut"].lower().endswith(".cube"):
            errs.append(f"{name}: \"lut\" is the path of a .cube file")
        elif not os.path.isfile(lut_path(spec["lut"])):
            errs.append(f"{name}: LUT not found: {lut_path(spec['lut'])}")
    if "lut_mix" in spec:
        if "lut" not in spec: errs.append(f"{name}: \"lut_mix\" without \"lut\"")
        if not num("lut_mix") or not 0 <= spec["lut_mix"] <= 1: errs.append(f"{name}: \"lut_mix\" goes from 0 to 1")
    if "temperature" in spec and (not num("temperature") or not 1000 <= spec["temperature"] <= 40000):
        errs.append(f"{name}: \"temperature\" goes from 1000 to 40000 K (6500 = neutral)")
    if "vibrance" in spec and (not num("vibrance") or not -2 <= spec["vibrance"] <= 2):
        errs.append(f"{name}: \"vibrance\" goes from -2 to 2")
    if "filters" in spec and not isinstance(spec["filters"], str):
        errs.append(f"{name}: \"filters\" is an ffmpeg filter string")
    return errs


def chain(spec, out, name="look"):
    """The ffmpeg filters of a camera_filter entry ("" = none). Writes the blended LUT into out (the folder ffmpeg
    will run in). Raises LookError."""
    errs = check(spec, name)
    if errs: raise LookError("\n".join(errs))
    if isinstance(spec, str): return spec
    parts = []
    if "lut" in spec:
        text = mix_cube(read_cube(lut_path(spec["lut"])), spec.get("lut_mix", 1))
        file = "look-%s.cube" % hashlib.sha256(text.encode()).hexdigest()[:12]
        os.makedirs(out, exist_ok=True)
        if not os.path.exists(os.path.join(out, file)):
            with open(os.path.join(out, file), "w", encoding="utf-8") as f: f.write(text)
        parts.append(f"lut3d=file={file}")
    if "temperature" in spec: parts.append(f"colortemperature=temperature={spec['temperature']:g}")
    if "vibrance" in spec: parts.append(f"vibrance=intensity={spec['vibrance']:g}")
    if spec.get("filters"): parts.append(spec["filters"])
    return ",".join(parts)


def looks(P, luts=()):
    """[(label, entry)]: every look in the preset's camera_filter, then each LUT path alone."""
    cf = P.get("camera_filter", {})
    out = [(k, v) for k, v in cf.items() if k != "mode" and not k.startswith("_")]
    return out + [(os.path.splitext(os.path.basename(p))[0], {"lut": p}) for p in luts]


def sheet(video, P, times, entries, out_jpg, width=320):
    """Contact sheet: one row per time, one column per (label, entry), on the camera crop. Returns out_jpg."""
    from PIL import Image, ImageDraw, ImageFont
    cw, ch, cx, cy = P["source"]["camera_crop"]
    h = int(round(width * ch / cw / 2)) * 2
    label_h = 36
    img = Image.new("RGB", (width * len(entries), label_h + h * len(times)), "white")
    d = ImageDraw.Draw(img)
    try: font = ImageFont.truetype(os.path.join(ROOT, P["subtitles"]["font_file"]), 22)
    except (OSError, KeyError): font = ImageFont.load_default()
    to_bt709 = color.to_bt709(ff.probe(video).color)
    with tempfile.TemporaryDirectory() as tmp:
        for col, (label, entry) in enumerate(entries):
            mark = " *" if label == P.get("camera_filter", {}).get("mode") else ""
            d.text((col * width + 10, 6), label + mark, fill="black", font=font)
            extra = chain(entry, tmp, label)
            for row, t in enumerate(times):
                png = os.path.join(tmp, f"{col}-{row}.png")
                vf = f"{to_bt709},crop={cw}:{ch}:{cx}:{cy},scale={width}:{h}" + ("," + extra if extra else "") + "," + TO_RGB
                ff.run(["-y", "-ss", f"{t:.3f}", "-i", os.path.abspath(video), "-frames:v", "1", "-vf", vf, png],
                       cwd=tmp)
                with Image.open(png) as im: img.paste(im.convert("RGB"), (col * width, label_h + row * h))
    img.save(out_jpg, quality=90)
    return out_jpg


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--name", help="video folder videos/<name>/: fills --preset, --video and --out")
    ap.add_argument("--preset", help=workspace.PRESET_HELP)
    ap.add_argument("--video", help="default: the recording in videos/<name>/transcript.json")
    ap.add_argument("--out", help="default: videos/<name>/looks.jpg")
    ap.add_argument("--at", help="times in the recording, s, comma-separated (default: 20%%, 50%%, 80%%)")
    ap.add_argument("--lut", action="append", default=[], help="a .cube to compare too (repeat the flag)")
    a = ap.parse_args(argv)
    v = workspace.fill(ap, a, {"preset": workspace.Video.preset_path, "out": "looks.jpg",
                               "video": lambda v: v.recording()})
    P = preset.load(a.preset)
    try:
        dur = ff.probe(a.video).duration
        times = [float(x) for x in a.at.split(",")] if a.at else [dur * f for f in (0.2, 0.5, 0.8)]
        print("looks:", sheet(a.video, P, times, looks(P, a.lut), a.out))
    except (LookError, ff.FFmpegError) as e:
        raise SystemExit(str(e))
    except ValueError:
        raise SystemExit("look: --at takes seconds separated by commas, e.g. --at 5,30,62")


if __name__ == "__main__":
    main()
