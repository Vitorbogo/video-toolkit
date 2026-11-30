"""Illustration styles: the catalog under presets/illustration/styles/ and the scaffold.

  python3 src/vtk/illustration.py init --name N --style S --variant V --duration D [--force]

`init` scaffolds videos/<name>/illustration/ from a style; `previews` (contact sheets of every
style x variant in the author's brand, Task 7) is still to come.
"""
import argparse, datetime, json, os, re, shutil, subprocess, sys


ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.join(ROOT, "src") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import brand as brand_mod, preset  # noqa: E402
STYLES_DIR = "presets/illustration/styles"
GSAP_URL = "https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"
HF = ["npx", "hyperframes@0.9.16"]
BOARDS = {"white": "#FFFFFF", "black": "#161616"}
INKS = {"light": "#1A1A1A", "dark": "#F5F5F5"}
HEADINGS = ["Fits", "Doesn't fit", "Structure", "Motion", "Variants", "Assets", "Gotchas"]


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
    subprocess.run(HF + args, cwd=cwd, check=True)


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


def _rewrite(html, variant, duration):
    m = re.search(r'<[^>]*\bid="root"[^>]*>', html)
    if not m:
        raise SystemExit("example.html has no #root")
    tag = m.group(0)
    dm = re.search(r'data-duration="([^"]*)"', tag)
    orig = float(dm.group(1)) if dm else None
    new = f"{duration:g}"

    def fix_dur(mm):
        try:
            return f'data-duration="{new}"' if float(mm.group(1)) == orig else mm.group(0)
        except ValueError:
            return mm.group(0)

    html = re.sub(r'data-duration="([^"]*)"', fix_dur, html)
    m = re.search(r'<[^>]*\bid="root"[^>]*>', html)
    tag = re.sub(r'data-variant="[^"]*"', f'data-variant="{variant}"', m.group(0))
    return html[:m.start()] + tag + html[m.end():]


def scaffold(project, style, variant, duration, brand, ground, force=False):
    vs = available_variants(style, brand)
    if variant not in vs:
        hint = ""
        if variant in variants(style):
            hint = " ('brand' needs styles.whiteboard.board in profile/brand.json)"
        raise SystemExit(f"unknown variant '{variant}' for style '{style}'; variants: {', '.join(vs)}{hint}")
    if os.path.exists(project):
        if not force:
            raise SystemExit(f"{project} already exists; use --force to replace it")
        shutil.rmtree(project)
    parent = os.path.dirname(project)
    os.makedirs(parent, exist_ok=True)
    run_hf(["init", os.path.basename(project), "--example", "blank", "--non-interactive",
            "--skip-skills", "--resolution", "square"], cwd=parent)
    src = os.path.join(ROOT, STYLES_DIR, style)
    with open(os.path.join(src, "example.html"), encoding="utf-8") as f:
        html = _rewrite(f.read(), variant, duration)
    with open(os.path.join(project, "index.html"), "w", encoding="utf-8") as f:
        f.write(html)
    assets = os.path.join(project, "assets")
    os.makedirs(assets, exist_ok=True)
    if os.path.isdir(os.path.join(src, "assets")):
        shutil.copytree(os.path.join(src, "assets"), assets, dirs_exist_ok=True)
    brand_mod.write_css(brand, ground, assets, board_vars(brand, style, variant))


def init(name, style, variant, duration, force=False, videos_dir=None):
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


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("init", help="scaffold videos/<name>/illustration from a style")
    i.add_argument("--name", required=True)
    i.add_argument("--style", required=True)
    i.add_argument("--variant", required=True)
    i.add_argument("--duration", type=float, required=True)
    i.add_argument("--force", action="store_true")
    a = ap.parse_args()
    print(init(a.name, a.style, a.variant, a.duration, a.force))


if __name__ == "__main__":
    main()
