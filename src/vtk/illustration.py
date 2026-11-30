"""Illustration styles: the catalog under presets/illustration/styles/ and the scaffold.

Subcommands (to come): `init` (scaffold a video's illustration project from a style, Task 3) and
`previews` (contact sheets of every style x variant in the author's brand, Task 7).
Only the catalog functions exist for now.
"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STYLES_DIR = "presets/illustration/styles"
GSAP_URL = "https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"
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
