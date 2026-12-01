"""Illustration styles: the catalog under presets/illustration/styles/ and the scaffold.

  python3 src/vtk/illustration.py init --name N --style S --variant V --duration D [--force]
  python3 src/vtk/illustration.py previews [--out <repo>/work/previews]
  python3 src/vtk/illustration.py check [--out <repo>/work/check] [--preset P] [--style S [--variant V]]
  python3 src/vtk/illustration.py icons find <word>...
  python3 src/vtk/illustration.py icons add --name N <icon>...

`init` scaffolds videos/<name>/illustration/ from a style; `previews` (contact sheets of every
style x variant in the author's brand, one contact sheet each) renders them for review; `check` renders
every style x variant, puts it in a video with render.py --panel (a stand-in gray recording, one segment,
no captions) and fails when the panel's edge differs from canvas.bg (it shows as a box) or the panel is
blank; `icons` finds Lucide icons by name or tag and copies them into a video's illustration/assets/
(flat-icons style).
"""
import argparse, datetime, json, os, re, shutil, subprocess, sys


ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.join(ROOT, "src") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import brand as brand_mod, lucide, preset  # noqa: E402
STYLES_DIR = "presets/illustration/styles"
GSAP_URL = "https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"
HF = ["npx", "hyperframes@0.9.16"]
BOARDS = {"white": "#FFFFFF", "black": "#161616"}
INKS = {"light": "#1A1A1A", "dark": "#F5F5F5"}
ROOT_TAG = re.compile(r'<[^>]*(?<![\w-])id="root"[^>]*>')
TIMED_TAG = re.compile(r'<[^>]*(?<![\w-])data-duration="[^"]*"[^>]*>')
HEADINGS = ["Fits", "Doesn't fit", "Structure", "Motion", "Variants", "Assets", "Gotchas"]
# check: the panel's edge against the frame around it. Both sides pass through the same yuv420 encode, so a panel
# whose background is canvas.bg measures 0 (videos/grilling: 0.0 on every channel); 2 leaves room for the scaler.
SEAM_MAX = 2.0
SEAM_DEPTH, SEAM_SKIP = 4, 40


def styles():
    d = os.path.join(ROOT, STYLES_DIR)
    return sorted(n for n in os.listdir(d) if os.path.isdir(os.path.join(d, n)))


def variants(style):
    if style not in styles():
        raise SystemExit(f"unknown style '{style}'; styles: {', '.join(styles())}")
    with open(os.path.join(ROOT, STYLES_DIR, style, "style.md"), encoding="utf-8") as f:
        text = f.read()
    m = re.search(r"(?ms)^## Variants\s*\n(.*?)(?=^## |\Z)", text)
    return re.findall(r"(?m)^- `([^`]+)`:", m.group(1)) if m else []


def _brand_board(brand):
    return brand.get("styles", {}).get("whiteboard", {}).get("board")


def available_variants(style, brand):
    vs = variants(style)
    if style == "whiteboard" and not _brand_board(brand):
        vs = [v for v in vs if v != "brand"]
    return vs


def run_hf(args, cwd):
    """HyperFrames with its output on stderr (fd 2), so stdout carries only this script's results."""
    subprocess.run(HF + args, cwd=cwd, check=True, stdout=2)


def board_vars(brand, style, variant):
    """CSS variables for a style's board: --board and --board-ink (whiteboard only).

    Ink is picked from the board's luminance. Ink below 4.5:1 on the board is an error; accent,
    success or danger below 3:1 is a warning (use that slot for shapes, never for text).
    """
    if style != "whiteboard":
        return {}
    board = _brand_board(brand) if variant == "brand" else BOARDS.get(variant)
    if not board:
        raise SystemExit(f"whiteboard variant '{variant}' has no board color"
                         + (" (set styles.whiteboard.board in profile/brand.json)" if variant == "brand" else ""))
    ink = INKS["light"] if brand_mod.luminance(board) > 0.179 else INKS["dark"]
    ratio = brand_mod.contrast(ink, board)
    if ratio < 4.5:
        raise SystemExit(f"whiteboard: board {board} has too little contrast with its ink {ink} "
                         f"({ratio:.1f}:1, needs 4.5:1); pick a lighter or darker board")
    for slot in ("accent", "success", "danger"):
        r = brand_mod.contrast(brand["colors"][slot], board)
        if r < 3.0:
            print(f"warning: whiteboard {variant}: {slot} {r:.1f}:1 on board {board} (under 3:1); "
                  f"use {slot} for shapes and underlines, never for text", file=sys.stderr)
    return {"board": board, "board-ink": ink}


def example_duration(style):
    """data-duration of the #root in the style's example.html."""
    with open(os.path.join(ROOT, STYLES_DIR, style, "example.html"), encoding="utf-8") as f:
        html = f.read()
    m = ROOT_TAG.search(html)
    duration = _num_attr(m.group(0), "data-duration") if m else None
    if duration is None:
        raise SystemExit(f"illustration: {style}/example.html: #root has no data-duration")
    return duration



def _num_attr(tag, name):
    """The numeric value of attribute `name` in an HTML tag, or None (missing or not a number)."""
    m = re.search(rf'(?<![\w-]){name}="([^"]*)"', tag)
    try:
        return float(m.group(1)) if m else None
    except ValueError:
        return None


def _rewrite(html, variant, duration):
    """The example with #root's variant and duration set; full-length clips (start 0, the root's duration) follow."""
    m = ROOT_TAG.search(html)
    if not m:
        raise SystemExit("illustration: example.html has no #root")
    orig = _num_attr(m.group(0), "data-duration")
    if orig is None:
        raise SystemExit("illustration: example.html: #root has no data-duration")
    new = f'data-duration="{duration:g}"'

    def fix(tm):
        tag = tm.group(0)
        is_root = tm.start() == m.start()
        full = _num_attr(tag, "data-duration") == orig and (is_root or _num_attr(tag, "data-start") == 0)
        if full:
            tag = re.sub(r'(?<![\w-])data-duration="[^"]*"', new, tag)
        if is_root:
            tag = re.sub(r'(?<![\w-])data-variant="[^"]*"', f'data-variant="{variant}"', tag)
        return tag

    return TIMED_TAG.sub(fix, html)


def scaffold(project, style, variant, duration, brand, ground, force=False):
    """Build the project in a sibling temp folder and swap it in only when everything worked.

    Every check (variant, whiteboard contrast, font files) runs before anything is touched; a failure
    later (HyperFrames init, a copy) leaves the existing project as it was and removes the temp folder.
    """
    vs = available_variants(style, brand)
    if variant not in vs:
        hint = ""
        if variant in variants(style):
            hint = " ('brand' needs styles.whiteboard.board in profile/brand.json)"
        raise SystemExit(f"unknown variant '{variant}' for style '{style}'; variants: {', '.join(vs)}{hint}")
    extra = board_vars(brand, style, variant)
    brand_mod.check_fonts(brand)
    tmp, old = project + ".new", project + ".old"
    if os.path.exists(old):  # a crash mid-swap in an earlier run: the old project is the one to keep
        if os.path.exists(project):
            shutil.rmtree(old)
        else:
            os.rename(old, project)
    if os.path.exists(project) and not force:
        raise SystemExit(f"{project} already exists; use --force to replace it")
    parent, base = os.path.split(os.path.abspath(project))
    os.makedirs(parent, exist_ok=True)
    if os.path.exists(tmp):  # left over by a crash in an earlier run
        shutil.rmtree(tmp)
    os.makedirs(tmp)
    try:
        # HyperFrames `init <name>` creates <cwd>/<name>: init in the temp folder with the same basename
        run_hf(["init", base, "--example", "blank", "--non-interactive",
                "--skip-skills", "--resolution", "square"], cwd=tmp)
        built = os.path.join(tmp, base)
        src = os.path.join(ROOT, STYLES_DIR, style)
        with open(os.path.join(src, "example.html"), encoding="utf-8") as f:
            html = _rewrite(f.read(), variant, duration)
        with open(os.path.join(built, "index.html"), "w", encoding="utf-8") as f:
            f.write(html)
        assets = os.path.join(built, "assets")
        os.makedirs(assets, exist_ok=True)
        if os.path.isdir(os.path.join(src, "assets")):
            shutil.copytree(os.path.join(src, "assets"), assets, dirs_exist_ok=True)
        brand_mod.write_css(brand, ground, assets, extra)
        if os.path.exists(project):
            os.rename(project, old)
        try:
            os.rename(built, project)
        except OSError:
            if os.path.exists(old):
                os.rename(old, project)
            raise
        if os.path.exists(old):
            shutil.rmtree(old)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def check_name(name):
    """--name is a plain folder name under videos/: not empty, no separators, not '.' or '..', not absolute."""
    if not name or name in (".", "..") or "/" in name or "\\" in name or os.path.isabs(name):
        raise SystemExit(f"--name must be a plain folder name (no '/', '\\', '..'), got '{name}'")


def init(name, style, variant, duration, force=False, videos_dir=None):
    check_name(name)
    if not duration > 0:
        raise SystemExit(f"--duration must be greater than 0 (seconds), got {duration:g}")
    videos_dir = videos_dir or os.path.join(ROOT, "videos")
    vdir = os.path.join(videos_dir, name)
    project = os.path.join(vdir, "illustration")
    p = os.path.join(vdir, "preset.json")
    if not os.path.exists(p):
        p = os.path.join(ROOT, "presets", "tiktok-vertical.json")
    ground = brand_mod.ground_from_preset(preset.load(p))
    scaffold(project, style, variant, duration, brand_mod.load(), ground, force)
    with open(os.path.join(project, "style.json"), "w", encoding="utf-8") as f:
        json.dump({"style": style, "variant": variant,
                   "created": datetime.date.today().isoformat()}, f, indent=2)
    return project


def previews(out, brand, ground, times=None):
    """Scaffold, lint and snapshot every style x variant into out/<style>-<variant>/illustration.

    Returns the contact-sheet paths (snapshot --output <project>/snapshots writes contact-sheet.jpg there).
    A "== <style>-<variant>" line on stderr heads each project; the first HyperFrames failure stops it, naming
    that project.
    """
    sheets = []
    for style in styles():
        duration = example_duration(style)
        ts = times or [duration * (i + 1) / 5 for i in range(4)]
        at = ",".join(f"{t:g}" for t in ts)
        for variant in available_variants(style, brand):
            name = f"{style}-{variant}"
            print(f"== {name}", file=sys.stderr, flush=True)
            project = os.path.abspath(os.path.join(out, name, "illustration"))
            shots = os.path.join(project, "snapshots")
            try:
                scaffold(project, style, variant, duration, brand, ground, force=True)
                run_hf(["lint"], cwd=project)
                run_hf(["snapshot", "--at", at, "--output", shots], cwd=project)
            except subprocess.CalledProcessError as e:
                cmd = " ".join(map(str, e.cmd)) if isinstance(e.cmd, (list, tuple)) else str(e.cmd)
                raise SystemExit(f"previews: {name} failed: `{cmd}` exited {e.returncode} (its output is above); "
                                 f"project: {project}")
            sheets.append(os.path.join(shots, "contact-sheet.jpg"))
    return sheets


def seam(frame, box, depth=SEAM_DEPTH, skip=SEAM_SKIP):
    """Largest per-channel difference (0-255) between the mean color just inside and just outside the panel's
    top, left and right edges (not the bottom: the captions sit there). `frame` is an H x W x 3 array, `box` the
    preset's layout.slide. The rings start 2 px from the edge (the scaler blurs the edge itself) and skip `skip` px
    at the corners."""
    import numpy as np
    x, y, w, h = box["x"], box["y"], box["w"], box["h"]
    a = frame.astype(float)
    ring = lambda parts: np.concatenate([p.reshape(-1, 3) for p in parts]).mean(0)
    inside = ring([a[y + 2:y + 2 + depth, x + skip:x + w - skip],
                   a[y + skip:y + h - skip, x + 2:x + 2 + depth],
                   a[y + skip:y + h - skip, x + w - 2 - depth:x + w - 2]])
    outside = ring([a[y - 2 - depth:y - 2, x + skip:x + w - skip],
                    a[y + skip:y + h - skip, x - 2 - depth:x - 2],
                    a[y + skip:y + h - skip, x + w + 2:x + w + 2 + depth]])
    return float(abs(inside - outside).max())


def panel_spread(frame, box):
    """Standard deviation of the panel's pixels: about 0 when the panel is one flat color (the illustration is
    missing from the render)."""
    x, y, w, h = box["x"], box["y"], box["w"], box["h"]
    return float(frame[y:y + h, x:x + w].reshape(-1, 3).astype(float).std(0).max())


def grab(video, t, w, h):
    """One frame of `video` at `t` seconds as an h x w x 3 uint8 array (RGB)."""
    import numpy as np
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", video, "-frames:v", "1",
                        "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
    if r.returncode or len(r.stdout) != w * h * 3:
        raise SystemExit(f"check: could not read a frame of {video} at {t:g}s: {r.stderr.decode()[-300:]}")
    return np.frombuffer(r.stdout, np.uint8).reshape(h, w, 3)


def video_size(video):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                        "-of", "csv=p=0:s=x", video], capture_output=True, text=True)
    m = re.match(r"(\d+)x(\d+)", r.stdout.strip())
    if r.returncode or not m:
        raise SystemExit(f"check: could not read the size of {video}: {r.stderr.strip()[-300:]}")
    return int(m.group(1)), int(m.group(2))


def stand_in(path, P, duration):
    """A stand-in recording for render.py: flat gray at the preset's source size (or just big enough for its crops),
    with silent audio. The camera and slide windows show gray; only the panel matters here."""
    S = P["source"]
    w = S.get("w") or max(c[0] + c[2] for c in (S["camera_crop"], S["slide_crop"]))
    h = S.get("h") or max(c[1] + c[3] for c in (S["camera_crop"], S["slide_crop"]))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=gray:s={w}x{h}:r={P['canvas']['fps']}",
                    "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", f"{duration:g}",
                    "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "pcm_s16le", path], check=True)


def check_one(work, style, variant, brand, preset_path, P):
    """Scaffold one style x variant, render it with HyperFrames, put it in a video with render.py --panel (stand-in
    recording, one segment, no captions) and measure it. Returns a list of problems (empty: it passed)."""
    duration = example_duration(style)
    project = os.path.join(work, "illustration")
    panel = os.path.join(work, "illustration.mp4")
    box = P["layout"]["slide"]
    scaffold(project, style, variant, duration, brand, brand_mod.ground_from_preset(P), force=True)
    run_hf(["render", "--output", panel], cwd=project)
    size = video_size(panel)
    if size != (box["w"], box["h"]):
        return [f"panel is {size[0]}x{size[1]}, layout.slide is {box['w']}x{box['h']} (render.py would stretch it)"]
    rec, plan = os.path.join(work, "recording.mov"), os.path.join(work, "plan.json")
    stand_in(rec, P, duration)
    with open(plan, "w", encoding="utf-8") as f:
        json.dump([{"s": 0, "e": duration, "ev": [], "wt": []}], f)
    out = os.path.join(work, "render")
    r = subprocess.run([sys.executable, os.path.join(ROOT, "src", "vtk", "render.py"), "--preset", preset_path,
                        "--video", rec, "--plan", plan, "--out", out, "--panel", panel], capture_output=True, text=True)
    final = os.path.join(out, "final.mov")
    if r.returncode or not os.path.exists(final):
        return [f"render.py failed: {(r.stdout + r.stderr).strip()[-400:]}"]
    problems, boxed, spreads = [], [], []
    for t in [duration * (i + 1) / 5 for i in range(4)]:
        frame = grab(final, t, P["canvas"]["w"], P["canvas"]["h"])
        d = seam(frame, box)
        if d > SEAM_MAX:
            boxed.append((t, d))
        spreads.append(panel_spread(frame, box))
    if boxed:
        problems.append(f"the panel shows as a box: its edge differs from the background by up to "
                        f"{max(d for _, d in boxed):.1f} (max {SEAM_MAX:g}) at {', '.join(f'{t:g}s' for t, _ in boxed)}")
    if max(spreads) < 1:
        problems.append("the panel is one flat color in every sampled frame: the illustration is missing")
    return problems


def check(out, brand, preset_path, style=None, variant=None):
    """check_one for every style x variant (or the one asked); prints `ok`/`FAIL` per line on stdout. Returns
    {name: problems}."""
    P = preset.load(preset_path)
    results = {}
    for s in ([style] if style else styles()):
        vs = available_variants(s, brand)
        if variant and variant not in vs:
            raise SystemExit(f"unknown variant '{variant}' for style '{s}'; variants: {', '.join(vs)}")
        for v in ([variant] if variant else vs):
            name = f"{s}-{v}"
            print(f"== {name}", file=sys.stderr, flush=True)
            work = os.path.abspath(os.path.join(out, name))
            os.makedirs(work, exist_ok=True)
            try:
                problems = check_one(work, s, v, brand, preset_path, P)
            except subprocess.CalledProcessError as e:
                cmd = " ".join(map(str, e.cmd)) if isinstance(e.cmd, (list, tuple)) else str(e.cmd)
                problems = [f"`{cmd}` exited {e.returncode} (its output is above)"]
            results[name] = problems
            print(f"ok   {name}" if not problems else f"FAIL {name}: " + "; ".join(problems), flush=True)
    return results


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("init", help="scaffold videos/<name>/illustration from a style")
    i.add_argument("--name", required=True)
    i.add_argument("--style", required=True)
    i.add_argument("--variant", required=True)
    i.add_argument("--duration", type=float, required=True)
    i.add_argument("--force", action="store_true")
    pv = sub.add_parser("previews", help="contact sheet of every style x variant in the author's brand")
    pv.add_argument("--out", default=os.path.join(ROOT, "work", "previews"))
    ck = sub.add_parser("check", help="every style x variant through render.py --panel: does the panel show as a box?")
    ck.add_argument("--out", default=os.path.join(ROOT, "work", "check"))
    ck.add_argument("--preset", default=os.path.join(ROOT, "presets", "tiktok-vertical.json"),
                    help="the video's preset (videos/<name>/preset.json) to check against its canvas.bg and layout")
    ck.add_argument("--style")
    ck.add_argument("--variant", help="needs --style")
    ic = sub.add_parser("icons", help="Lucide icons for flat-icons: find by name or tag, add to a video")
    isub = ic.add_subparsers(dest="icons_cmd", required=True)
    f = isub.add_parser("find", help="icon names matching any word (name or Lucide tag)")
    f.add_argument("words", nargs="+")
    ad = isub.add_parser("add", help="copy icons into videos/<name>/illustration/assets/")
    ad.add_argument("--name", required=True)
    ad.add_argument("icons", nargs="+")
    a = ap.parse_args(argv)
    if a.cmd == "icons":
        if a.icons_cmd == "find":
            for n in lucide.find(a.words):
                print(n)
            return
        check_name(a.name)
        project = os.path.join(ROOT, "videos", a.name, "illustration")
        if not os.path.isdir(project):
            raise SystemExit(f"illustration: {project} doesn't exist; run `init` first")
        for p in lucide.add(a.icons, os.path.join(project, "assets")):
            print(p)
        return
    if a.cmd == "check":
        if a.variant and not a.style:
            raise SystemExit("check: --variant needs --style")
        if not os.path.exists(a.preset):
            raise SystemExit(f"check: --preset {a.preset} does not exist")
        if a.style:
            variants(a.style)  # unknown style: the error lists them
        results = check(a.out, brand_mod.load(), a.preset, a.style, a.variant)
        failed = [n for n, p in results.items() if p]
        print(f"{len(results) - len(failed)}/{len(results)} passed" + (f"; failed: {', '.join(failed)}" if failed else ""))
        if failed:
            sys.exit(1)
        return
    if a.cmd == "previews":
        ground = brand_mod.ground_from_preset(preset.load(os.path.join(ROOT, "presets", "tiktok-vertical.json")))
        for p in previews(a.out, brand_mod.load(), ground):
            print(p)
        return
    print(init(a.name, a.style, a.variant, a.duration, a.force))


if __name__ == "__main__":
    main()
