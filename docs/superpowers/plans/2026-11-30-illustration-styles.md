# Illustration Styles Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A catalog of documented illustration styles with named variants, a per-author brand over a toolkit default, and a scaffold command that builds a video's HyperFrames project from a style + variant + brand.

**Architecture:** `src/vtk/brand.py` loads and merges the brand and writes `brand.css`. `src/vtk/illustration.py` reads the catalog in `presets/illustration/styles/<id>/` and scaffolds projects (`init`, `previews`). Styles are plain HTML + GSAP examples that read only brand CSS variables. Skills (`illustrations`, new `branding`) tell the agent how to use them.

**Tech Stack:** Python 3.13 stdlib (unittest, argparse, re, json, subprocess, shutil), HyperFrames `npx hyperframes@0.9.16`, GSAP 3.15.0 (bundled by HyperFrames), SVG filters, Lucide static SVGs.

**Spec:** `docs/superpowers/specs/2026-11-30-illustration-styles-design.md` (read it before any task).

## Global Constraints

- HyperFrames pinned: `npx hyperframes@0.9.16`. Local commands only; never `snapshot --describe`.
- GSAP only via exactly `https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js`. Never vendored.
- Panel 882×850: `#root` has `data-width="882" data-height="850"`, `data-composition-id`, `data-start`, `data-duration`; timed elements `.clip` with `data-start`/`data-duration`; one paused timeline in `window.__timelines["main"]`.
- No `Math.random`, `Date.now`, `performance.now`, `fetch(` in any file under `presets/illustration/styles/` or `assets/illustration/`.
- No literal colors (hex, `rgb(`, `rgba(`, `hsl(`) and no font-family other than `brand-title`/`brand-text` in a style's `example.html`. Colors only through the brand variables; derived shades with `color-mix(in srgb, …)`.
- Brand color slots, fixed: `surface line ink muted accent success danger`. Font slots, fixed: `title text`. No `ground` slot: `--ground` comes from the video preset's `canvas.bg` (`"0x141B2D"` form → `#141B2D`).
- Font families in `brand.css`: `brand-title`, `brand-text`.
- Example content in English, generic, no made-up data presented as real.
- Tests: `unittest`, run with `.venv/bin/python -m unittest discover tests`. Tests needing Node/Chrome are opt-in via env `VTK_HF_TESTS=1`.
- Every third-party file gets an entry in `THIRD_PARTY_LICENSES.md` (source, version, license).
- Repo text in English. Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

- **Author font file missing** (`profile/brand.json` points to a file that doesn't exist): `init` stops with an error naming the slot and the path, before running HyperFrames. → test in Task 1.
- **Video without `preset.json`**: `--ground` comes from `presets/tiktok-vertical.json`; no crash. → test in Task 3.
- **Example clips shorter than the composition**: `init --duration` rewrites only `data-duration` values equal to the root's original duration; a shorter clip keeps its own. → test in Task 3.
- **`--variant brand` with no board color set**: error listing the valid variants for this brand. → test in Task 4.
- **Author font in `.otf`/`.woff2`**: the copied file keeps its extension and `@font-face` points to it with the right `format()`. → test in Task 1.

---

### Task 1: Brand module

**Files:**
- Create: `presets/illustration/brand.json`
- Create: `src/vtk/brand.py`
- Test: `tests/test_brand.py`

**Interfaces:**
- Produces:
  - `DEFAULT = "presets/illustration/brand.json"`, `PROFILE = "profile/brand.json"` (repo-relative, resolved with `preset.resolve`)
  - `load(profile_path: str | None = PROFILE) -> dict` — default merged with the profile file if it exists (`preset.merge`); unknown key under `colors`/`fonts`/top level → `SystemExit` naming it; top-level keys allowed: `colors`, `fonts`, `styles`. `styles` validation is Task 4's.
  - `ground_from_preset(preset: dict) -> str` — `"0x141B2D"` / `"#141b2d"` → `"#141B2D"`.
  - `luminance(hex: str) -> float`, `contrast(a: str, b: str) -> float` — WCAG 2.x relative luminance and ratio.
  - `write_css(brand: dict, ground: str, assets_dir: str, extra: dict[str, str] | None = None) -> str` — copies each font file to `assets_dir/brand-<slot><ext>` (error naming slot + path if missing), writes `assets_dir/brand.css`, returns its path. `extra` adds more `--name: value` variables (Task 4 uses it for `--board`, `--board-ink`).

- [ ] **Step 1: Write `presets/illustration/brand.json`** with the spec's values: colors `surface #1E2740, line #2C3757, ink #FFFFFF, muted #8C97B5, accent #F5A623, success #3DDC84, danger #FF5A4F`; fonts `title {family Poppins, file assets/fonts/Poppins-ExtraBold.ttf, weight 800}`, `text {family Poppins, file assets/fonts/Poppins-Bold.ttf, weight 700}`.

- [ ] **Step 2: Write the failing tests** in `tests/test_brand.py` (same import pattern as `tests/test_preset.py`):
  - `test_default_when_no_profile`: `load("/nonexistent.json")["colors"]["accent"] == "#F5A623"`.
  - `test_partial_profile_merges`: profile `{"colors": {"accent": "#00AAFF"}}` → accent `#00AAFF`, `surface` still `#1E2740`, fonts unchanged.
  - `test_unknown_slot_fails`: `{"colors": {"acent": "#000"}}` → `SystemExit`, message contains `acent`; same for `{"fonts": {"hand": {...}}}` and top-level `{"colour": {}}`.
  - `test_ground_from_preset`: `{"canvas": {"bg": "0x141B2D"}}` → `"#141B2D"`; `"#141b2d"` → `"#141B2D"`.
  - `test_contrast`: `contrast("#FFFFFF", "#000000") == 21.0` (rounded to 2), `round(contrast("#F5A623", "#FFFFFF"), 1) < 3`.
  - `test_css`: in a temp dir, `write_css(load(None), "#141B2D", d)` → `brand.css` contains `--ground: #141B2D`, `--accent: #F5A623`, `font-family: "brand-title"`, `font-family: "brand-text"`, `font-weight: 800`, `url("brand-title.ttf")`; `brand-title.ttf` and `brand-text.ttf` exist in `d`; contains `body::before` and `body::after` warm-up rules using each family.
  - `test_css_extra`: `extra={"board": "#FFFFFF"}` → `--board: #FFFFFF` in the css.
  - `test_missing_font_fails`: brand with `fonts.title.file = "/nope/x.ttf"` → `SystemExit` naming `title` and `/nope/x.ttf`.
  - `test_font_extension_kept`: a temp `x.woff2` as `text` font → `brand-text.woff2` copied and css has `url("brand-text.woff2") format("woff2")`; `.otf` → `format("opentype")`; `.ttf` → `format("truetype")`.

- [ ] **Step 3: Run** `.venv/bin/python -m unittest tests.test_brand -v`. Expected: FAIL (`No module named vtk.brand`).

- [ ] **Step 4: Implement `src/vtk/brand.py`.** Warm-up rules: `body::before { content: "Aa"; font-family: "brand-title"; position: absolute; left: -9999px; opacity: 0; }` and the same in `body::after` with `brand-text`. Docstring at the top in the style of `src/vtk/sfx.py` (what it is, the slot contract, where the files live).

- [ ] **Step 5: Run** the tests again. Expected: all PASS.

- [ ] **Step 6: Commit** `presets/illustration/brand.json src/vtk/brand.py tests/test_brand.py` — "Add brand module: default brand, profile merge, brand.css".

### Task 2: Catalog + `cards` style

**Files:**
- Create: `presets/illustration/styles/cards/style.md`, `presets/illustration/styles/cards/example.html`, `presets/illustration/styles/cards/assets/{man_office_worker_3d_default.png,face_with_symbols_on_mouth_3d.png,anger_symbol_3d.png}`
- Delete: `presets/illustration/example-spreadsheet.html` (`git mv` to `styles/cards/example.html`, then edit)
- Create: `src/vtk/illustration.py` (catalog part only)
- Modify: `THIRD_PARTY_LICENSES.md`
- Test: `tests/test_catalog.py`

**Interfaces:**
- Produces (in `src/vtk/illustration.py`):
  - `STYLES_DIR = "presets/illustration/styles"`, `GSAP_URL = "https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"`
  - `HEADINGS = ["Fits", "Doesn't fit", "Structure", "Motion", "Variants", "Assets", "Gotchas"]` (as `## <heading>` in `style.md`, in this order)
  - `styles() -> list[str]` — sorted folder names under `STYLES_DIR`.
  - `variants(style: str) -> list[str]` — ids from the `## Variants` section, lines `- \`<id>\`: …`. Unknown style → `SystemExit` listing `styles()`.

- [ ] **Step 1: Write the failing catalog tests** in `tests/test_catalog.py`. For every `s in illustration.styles()`:
  - `test_files`: `style.md` and `example.html` exist.
  - `test_headings`: the `## ` headings of `style.md` equal `HEADINGS`, in order.
  - `test_variants_present`: `variants(s)` non-empty. (Whether each variant looks right is checked by the opt-in lint and `previews` in Task 7, not by string search.)
  - `test_root_contract`: `example.html` has an element `id="root"` with `data-composition-id`, `data-start`, `data-duration`, `data-width="882"`, `data-height="850"`, `data-variant="<first variant>"`; contains `window.__timelines`; links `assets/brand.css`.
  - `test_no_literal_colors`: no match of `(?i)(?<![\w-])#[0-9a-f]{3,8}(?![\w-])` inside `<style>` blocks or `style="…"`/`fill="…"`/`stroke="…"` attributes; no `rgba?\(` or `hsla?\(` anywhere.
  - `test_fonts_only_brand`: every `font-family:` value in `example.html` is `"brand-title"`, `"brand-text"` or starts with `var(`.
  - `test_deterministic`: no `Math.random`, `Date.now`, `performance.now`, `fetch(` in any text file under `STYLES_DIR` or `assets/illustration/` (skip if that folder doesn't exist yet).
  - `test_gsap_url`: every `<script src=` with `http` equals `GSAP_URL`.
  - `test_unknown_style`: `variants("nope")` → `SystemExit`.

- [ ] **Step 2: Run** `.venv/bin/python -m unittest tests.test_catalog -v`. Expected: FAIL (no module / no styles).

- [ ] **Step 3: Implement the catalog functions** in `src/vtk/illustration.py` (module docstring lists the subcommands of Tasks 3 and 6).

- [ ] **Step 4: Build the `cards` style.** `git mv presets/illustration/example-spreadsheet.html presets/illustration/styles/cards/example.html`, then: replace its `@font-face` and `:root` literals with `<link rel="stylesheet" href="assets/brand.css">`; map `--ground/--card/--line/--ink/--muted/--orange/--red/--green` to `--ground/--surface/--line/--ink/--muted/--accent/--danger/--success`; the two remaining literals (`.bar` `#263052`, `.dot` `#3a4670`) become `color-mix(in srgb, var(--surface), var(--ink) 6%)` / `12%` (tune by eye); `font-family` → `"brand-text"`, bold numbers/titles → `"brand-title"`; `#root` gets `data-variant="default"`. Download the three PNGs it uses from `https://raw.githubusercontent.com/microsoft/fluentui-emoji/main/assets/<Name>/…` (paths as in the `illustrations` skill) into `styles/cards/assets/`.
  Write `style.md` with the `HEADINGS`: today's "Default style" bullets from `.claude/skills/illustrations/SKILL.md` (minus colors/fonts, now brand), the Fluent Emoji rule and "don't draw faces in SVG", `## Variants` with `- \`default\`: the only one`.
  Add Fluent Emoji to `THIRD_PARTY_LICENSES.md` (Microsoft, MIT, files in `presets/illustration/styles/cards/assets/`, per-video downloads too).

- [ ] **Step 5: Run** the catalog tests. Expected: PASS.

- [ ] **Step 6: Commit** — "Add style catalog and the cards style (today's look on brand slots)".

### Task 3: `illustration.py init`

**Files:**
- Modify: `src/vtk/illustration.py`
- Test: `tests/test_illustration.py`

**Interfaces:**
- Consumes: `brand.load`, `brand.ground_from_preset`, `brand.write_css` (Task 1); `styles`, `variants`, `STYLES_DIR` (Task 2); `preset.load`.
- Produces:
  - `HF = ["npx", "hyperframes@0.9.16"]`
  - `run_hf(args: list[str], cwd: str) -> None` — `subprocess.run(HF + args, cwd=cwd, check=True)`; tests replace it.
  - `board_vars(brand: dict, style: str, variant: str) -> dict[str, str]` — `{}` here; Task 4 fills it.
  - `scaffold(project: str, style: str, variant: str, duration: float, brand: dict, ground: str, force: bool = False) -> None` — the work of `init` on any target folder (`project` is the final `…/illustration` path). Steps: validate style/variant (`SystemExit` listing valid ones); refuse if `project` exists and not `force`; `run_hf(["init", basename(project), "--example", "blank", "--non-interactive", "--skip-skills", "--resolution", "square"], cwd=dirname(project))`; copy `example.html` → `index.html` rewriting `#root`'s `data-variant` and every `data-duration="<root's original>"` to `duration` (`%g`); copy the style's `assets/` into `project/assets/`; `brand.write_css(brand, ground, project/assets, board_vars(...))`.
  - `init(name: str, style: str, variant: str, duration: float, force: bool = False) -> str` — `project = videos/<name>/illustration`; preset = `videos/<name>/preset.json` if it exists, else `presets/tiktok-vertical.json`; calls `scaffold(..., brand.load(), ground_from_preset(preset.load(p)))`; writes `videos/<name>/illustration/style.json` = `{"style", "variant", "created": "<YYYY-MM-DD>"}`; returns `project`.
  - CLI: `python3 src/vtk/illustration.py init --name N --style S --variant V --duration D [--force]`.

- [ ] **Step 1: Write the failing tests** in `tests/test_illustration.py` (temp dir as repo-like root: patch `illustration.ROOT`/paths or pass absolute paths; `illustration.run_hf` replaced by a fake that creates the project folder and records args):
  - `test_scaffold_cards`: `index.html` exists, has `data-variant="default"`, root `data-duration="12.5"` when `duration=12.5`; `assets/brand.css` and `assets/man_office_worker_3d_default.png` exist; fake recorded `["init", "illustration", "--example", "blank", "--non-interactive", "--skip-skills", "--resolution", "square"]`.
  - `test_only_full_length_clips_rewritten`: an example whose root is `19.2` and one clip `data-duration="3"` → after `duration=10`, root and full-length clips are `10`, that clip stays `3`.
  - `test_unknown_variant`: `variant="nope"` → `SystemExit` with the valid ids in the message.
  - `test_no_overwrite`: existing `project` → `SystemExit` without `force`; with `force=True` it runs.
  - `test_init_writes_style_json`: `style.json` has `style`, `variant`, and `created` matching `\d{4}-\d{2}-\d{2}`.
  - `test_ground_default_preset`: video folder without `preset.json` → `brand.css` has `--ground: #141B2D`; with a `preset.json` `{"base": "presets/tiktok-vertical.json", "canvas": {"bg": "0x000000"}}` → `--ground: #000000`.

- [ ] **Step 2: Run** `.venv/bin/python -m unittest tests.test_illustration -v`. Expected: FAIL.

- [ ] **Step 3: Implement** `run_hf`, `board_vars` (returns `{}`), `scaffold`, `init` and the `init` subcommand (argparse with subparsers, as in `src/vtk/sfx.py`).

- [ ] **Step 4: Run** the tests. Expected: PASS. Then the whole suite: `.venv/bin/python -m unittest discover tests`. Expected: no new failures.

- [ ] **Step 5: Manual check** (needs Node): `init` a scratch video `videos/_style-test` with `cards/default`, `--duration 19.2`; in its `illustration/` run `npx hyperframes@0.9.16 lint` (expected: no errors) and `npx hyperframes@0.9.16 snapshot --at 5,8,16`; open `contact-sheet.jpg` and compare with the old spreadsheet example: same look. Delete `videos/_style-test/` afterwards (outside git; no `.mov` in it).

- [ ] **Step 6: Commit** — "Add illustration.py init: scaffold a video's illustration from a style".

### Task 4: `whiteboard` style + board contrast

**Files:**
- Create: `presets/illustration/styles/whiteboard/style.md`, `presets/illustration/styles/whiteboard/example.html`
- Modify: `src/vtk/illustration.py` (`board_vars`, variant availability), `src/vtk/brand.py` (`styles` validation)
- Test: `tests/test_illustration.py`, `tests/test_brand.py`

**Interfaces:**
- Produces:
  - `BOARDS = {"white": "#FFFFFF", "black": "#161616"}` in `illustration.py`; inks `"#1A1A1A"` on a light board, `"#F5F5F5"` on a dark one (light = `luminance > 0.179`).
  - `available_variants(style: str, brand: dict) -> list[str]` — `variants(style)` minus `brand` when `brand["styles"]["whiteboard"]["board"]` is not set. `scaffold` validates against this, not `variants`.
  - `board_vars(brand, "whiteboard", v)` → `{"board": <color>, "board-ink": <ink>}`; checks: `contrast(ink, board) < 4.5` → `SystemExit`; `accent`/`success`/`danger` below `3.0` → warning on stderr naming the slot and the ratio (`print(..., file=sys.stderr)`), not an error.
  - `brand.load`: `styles` may only contain `whiteboard` with key `board` (hex); anything else → `SystemExit` naming it.

- [ ] **Step 1: Write the failing tests:**
  - `test_board_white`: `board_vars(load(None), "whiteboard", "white") == {"board": "#FFFFFF", "board-ink": "#1A1A1A"}`; stderr mentions `accent` (orange on white ≈ 2:1).
  - `test_board_black`: `board-ink` is `#F5F5F5`.
  - `test_brand_variant_needs_board`: without `styles` → `available_variants("whiteboard", b) == ["white", "black"]` and `scaffold(..., variant="brand")` → `SystemExit` listing `white, black`; with `{"styles": {"whiteboard": {"board": "#FDF6E3"}}}` → `brand` available and `board` is `#FDF6E3`.
  - `test_board_low_contrast_fails`: board `#808080` → `SystemExit` mentioning contrast (both inks under 4.5:1 on mid grey).
  - `test_brand_styles_validation` (test_brand): `{"styles": {"cards": {}}}` and `{"styles": {"whiteboard": {"paper": "#FFF"}}}` → `SystemExit`.

- [ ] **Step 2: Run** them. Expected: FAIL.

- [ ] **Step 3: Implement** `BOARDS`, `available_variants`, `board_vars`, the `styles` check in `brand.load`.

- [ ] **Step 4: Build the style.** `example.html`: a board (`var(--board)`, rounded, inset ~40 px from the panel edges, subtle frame from `color-mix` of `--board` and `--board-ink`) on `var(--ground)`; content drawn with SVG paths revealed by `stroke-dashoffset` tweens, text in `"brand-text"` with `var(--board-ink)`, accent used for underlines/circles/arrows, never text. Hand-drawn wobble: `<filter>` with `feTurbulence` (`seed="7"`, fixed `baseFrequency`) + `feDisplacementMap` applied to the strokes. The board and ink colors come from `brand.css` (`--board`, `--board-ink`), so the variants need no CSS branching of their own. `style.md`: Fits (explaining a process, a diagram, "let me draw it"), Doesn't fit (screen content already on the slide), the contrast rule and the accent-not-for-text rule in Gotchas, variants `white`, `black`, `brand`.

- [ ] **Step 5: Run** tests (unit + catalog). Expected: PASS. Manual: `init` `whiteboard/white` and `whiteboard/black` into scratch videos, `lint` (no errors), `snapshot`, look at both contact sheets.

- [ ] **Step 6: Commit** — "Add whiteboard style: white/black/brand board with contrast check".

### Task 5: `kinetic` style

**Files:**
- Create: `presets/illustration/styles/kinetic/style.md`, `presets/illustration/styles/kinetic/example.html`

**Interfaces:**
- Consumes: catalog tests (Task 2), `scaffold` (Task 3). No new code.

- [ ] **Step 1: Write the style.** Typography only: keywords and numbers on the spoken word, `"brand-title"` large, `var(--accent)` for the one word that matters. Variants: `word` (one keyword at a time, replaces the previous, centred) and `stack` (keywords pile up top to bottom, earlier ones dim to `var(--muted)`). Example: ~12 s, 5–6 keywords, one number counted up. Words inserted by the script must use brand fonts (the warm-up in `brand.css` covers loading). `style.md` "Doesn't fit": whole sentences (the captions already show them), more than ~6 words on screen at once.

- [ ] **Step 2: Run** the catalog tests. Expected: PASS.

- [ ] **Step 3: Manual:** `init` both variants into scratch videos, `lint`, `snapshot`, look: the words must render in the brand font in every frame (no fallback serif/sans in the first frames).

- [ ] **Step 4: Commit** — "Add kinetic style (keywords and numbers on the spoken word)".

### Task 6: `flat-icons` style + Lucide

**Files:**
- Create: `assets/illustration/lucide/` (the `icons/*.svg` of `lucide-static` at a pinned version, plus `LICENSE`)
- Create: `presets/illustration/styles/flat-icons/style.md`, `presets/illustration/styles/flat-icons/example.html`, `presets/illustration/styles/flat-icons/assets/` (the icons the example uses, copied from the vendored set)
- Modify: `THIRD_PARTY_LICENSES.md`

**Interfaces:**
- Consumes: catalog tests, `scaffold`.

- [ ] **Step 1: Vendor Lucide.** `npm pack lucide-static@<current version>` in a fresh empty scratch folder, extract, copy `icons/` and `LICENSE` to `assets/illustration/lucide/`. Write the version in a `assets/illustration/lucide/VERSION` file. `THIRD_PARTY_LICENSES.md`: Lucide, ISC, plus the MIT notice for the icons derived from Feather (Cole Bemis), both texts as in the package's `LICENSE`.

- [ ] **Step 2: Write the style.** Inline the icon SVGs in `example.html` (so `stroke`/`fill` can take brand variables; copy from `styles/flat-icons/assets/`), stroke `currentColor` with `color: var(--ink)`. Variants: `outline` (icons on the ground, 2 px strokes scaled up) and `tile` (outline icon on a solid tile `var(--accent)` or `var(--surface)`, icon `var(--ground)` or `var(--ink)` for contrast). Flat shapes (circles, bars, arrows) for connections. `style.md` Assets: where the vendored set is, how to pick an icon (`ls assets/illustration/lucide/icons | grep <word>`), copy it into the video's `illustration/assets/` or inline it; Gotchas: never `fill` a Lucide path.

- [ ] **Step 3: Run** the catalog tests. Expected: PASS (the determinism test now scans `assets/illustration/`).

- [ ] **Step 4: Manual:** `init` both variants, `lint`, `snapshot`, look.

- [ ] **Step 5: Commit** — "Add flat-icons style and vendor Lucide icons".

### Task 7: Guard + previews + opt-in lint check

**Files:**
- Modify: `.claude/hooks/guard.py`, `tests/test_guard_hyperframes.py`
- Modify: `src/vtk/illustration.py`
- Create: `tests/test_styles_lint.py`

**Interfaces:**
- Consumes: `scaffold`, `available_variants`, `run_hf`, `brand.load`.
- Produces:
  - `previews(out: str, brand: dict, ground: str, times: list[float] | None = None) -> list[str]` — for each style × available variant: `scaffold` into `out/<style>-<variant>/illustration` (`force=True`, duration from the example's root), `run_hf(["lint"])`, `run_hf(["snapshot", "--at", ",".join(times)])` (default: 4 times evenly spread inside the duration), returns the contact-sheet paths.
  - CLI: `python3 src/vtk/illustration.py previews [--out work/previews]` (default `work/previews`, gitignored), prints one path per line.

- [ ] **Step 1: Guard test** in `tests/test_guard_hyperframes.py`: `HF + "snapshot --at 4 --describe"` and `HF + "snapshot --describe 'is it ok?'"` → not `None`; `HF + "snapshot --at 4,8"` still `None`.

- [ ] **Step 2: Run** `.venv/bin/python -m unittest tests.test_guard_hyperframes -v`. Expected: FAIL on `--describe`.

- [ ] **Step 3: Add the rule** to `RULES` in `guard.py`: `CMD + r"hyperframes(?:@\S+)?\s+snapshot\b" + S + r"--describe\b"` with a message saying `--describe` sends frames to Gemini; add `snapshot --describe` to `MSG_HF`'s list. Run: PASS.

- [ ] **Step 4: Previews.** Unit test in `tests/test_illustration.py`: `test_previews_calls`: with the fake `run_hf`, `previews(tmp, load(None), "#141B2D")` scaffolds `cards-default`, `whiteboard-white`, `whiteboard-black`, `kinetic-word`, `kinetic-stack`, `flat-icons-outline`, `flat-icons-tile` (no `whiteboard-brand`), and calls `lint` and `snapshot` once each per folder. Run (FAIL), implement, run (PASS).

- [ ] **Step 5: Opt-in lint check** `tests/test_styles_lint.py`: `@unittest.skipUnless(os.environ.get("VTK_HF_TESTS") == "1" and shutil.which("npx"), …)`; for each style × available variant (default brand), real `scaffold` into a temp dir and real `npx hyperframes@0.9.16 lint`; assert exit code 0 and print its output on failure. Run it once: `VTK_HF_TESTS=1 .venv/bin/python -m unittest tests.test_styles_lint -v`. Expected: PASS. Then run `previews` for real and look at every contact sheet.

- [ ] **Step 6: Commit** — "Block snapshot --describe; add previews and the opt-in style lint check".

### Task 8: Skills, docs, profile

**Files:**
- Modify: `.claude/skills/illustrations/SKILL.md`
- Create: `.claude/skills/branding/SKILL.md`
- Modify: `README.md`, `CLAUDE.md`, `GLOSSARY.md`, `profile.example/README.md`, `profile.example/brand.md`
- Local only (not in git): `profile/brand.md`

**Interfaces:**
- Consumes: CLI of Tasks 3 and 7, the four `style.md` files.

- [ ] **Step 1: `illustrations` skill.** Load `superpowers:writing-skills` and `mattpocock-skills:writing-for-agents` first. "Default style" → "Styles": read `presets/illustration/styles/*/style.md` and `profile/brand.md` → "Illustrations" (pool, rejections); in step 1's proposal add **style + variant + one-line reason** (never random; an unrated style may be proposed, flagged as new; repeating the last one is fine). Step 2 → `python3 src/vtk/illustration.py init --name <name> --style <s> --variant <v> --duration <final video duration>`. Resuming: read `illustration/style.json`. Move style-specific gotchas into the style's `style.md`; keep cross-style gotchas (entrance on the word, sound effect pairing, times follow the final video). Remove the "without internet, download gsap" gotcha (HyperFrames serves its bundled 3.15.0). Add `snapshot --describe` to the blocked list.

- [ ] **Step 2: `branding` skill** (new, same frontmatter style as the others, PT trigger words: marca, branding, cores, fontes, estilo das ilustrações). Flow: read `presets/illustration/brand.json` and the current `profile/brand.json`; ask the author for colors (the 7 slots, explaining each in one line) and two fonts (a local font file; OFL/free fonts only, saved in `profile/fonts/`); write `profile/brand.json` with only what differs from the default; if the author wants a custom whiteboard board, set `styles.whiteboard.board` (the contrast check runs on `init`/`previews`); run `illustration.py previews` and show the contact sheets; record in `profile/brand.md` → "Illustrations" the pool (`decided`) and rejections (`rejected`, per style or style + variant) in the entry format of `profile.example/README.md`. Done when `profile/brand.json` (if anything differs) and the "Illustrations" entries exist. Background color: a preset change (`canvas.bg`), say so.

- [ ] **Step 3: Docs.** `README.md`: setup line "optional: run the `branding` skill to set your colors, fonts and illustration styles"; flow block 2c gets `python3 src/vtk/illustration.py init …` and `previews`; Layout table mentions `illustration.py`, `brand.py`, `presets/illustration/styles/`, `assets/illustration/lucide/`; the `presets/` row says "illustration styles" instead of "the illustration example". `CLAUDE.md`: `branding` skill next to `illustrations`. `GLOSSARY.md`: **Style**, **Variant**, **Brand slots** (_Avoid_: theme, template) and, under **Status**, one line: for a set of options (illustration styles), `decided` means in the pool, not every time. `profile.example/README.md` + `brand.md` "Illustrations": optional `profile/brand.json` (partial, over `presets/illustration/brand.json`), the pool + rejections format.

- [ ] **Step 4: Migrate this author's profile** (local file): `profile/brand.md` → "Illustrations": replace "The skill's default style. decided" with the pool entry `- **Style pool**: cards. decided, 2026-11-05, video "teste ilustração".` (keeping the original date and reason). No `profile/brand.json` needed (the default equals today's look).

- [ ] **Step 5: Verify:** `.venv/bin/python -m unittest discover tests` (all PASS), `grep -rn "example-spreadsheet\|Default style" README.md CLAUDE.md .claude/ presets/` returns nothing.

- [ ] **Step 6: Commit** (everything except `profile/`) — "Update illustrations skill, add branding skill and docs for styles". Update issue #17's checklist in a comment.
