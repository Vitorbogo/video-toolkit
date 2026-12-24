---
name: branding
description: "Sets the author's brand for video-toolkit illustrations with them (profile/<author>/brand.json colors and fonts) and records which illustration styles and palettes they approve or reject. Use when the author wants to set or change their brand, colors or fonts, see the illustration styles in their colors, or approve or reject a style or a palette (PT: marca, branding, cores, fontes, paleta, estilo das ilustrações)."
---

# Branding

Every illustration style draws with the same **brand slots**: seven colors and two fonts. The toolkit's default is
`presets/illustration/brand.json` (in git); the author's own is `profile/<author>/brand.json` (outside git, optional,
**partial**): only the slots that differ, merged over the default slot by slot. Which styles the author likes lives
in `profile/<author>/brand.md` → "Illustrations".

Not needed before the first video: without `profile/<author>/brand.json` the default applies. Run it when the author asks, or
when they want to change their look.

`profile/<author>/` is the folder of the author whose brand this is: `bin/py src/vtk/authors.py which
--author <slug>` prints it (with one profile, `which` alone). With several profiles, ask whose brand it is and pass
`--author <slug>` to `illustration.py previews` too. A font path in `brand.json` names that folder.

## Steps

1. **Read.** `presets/illustration/brand.json`, `profile/<author>/brand.json` (if it exists), `profile/<author>/brand.md` →
   "Illustrations", and the **Variants** of each `presets/illustration/styles/*/style.md`. **Done when** you can
   tell the author each slot's current value and where it comes from (default or theirs).
2. **Colors.** Show the seven slots with their current value and ask which to change (`#RRGGBB`):
   - `surface`: cards, tiles and panels laid on the background.
   - `line`: the borders of those cards.
   - `ink`: main text and icons.
   - `muted`: secondary text, arrows, words already said.
   - `accent`: the one thing that matters on screen (highlight, key icon, key word). Written as text it is moved
     towards `ink` until it reads; when that looks wrong on the previews (a yellow turned olive), give the text its own
     color, the optional `accent_text`, here or in a palette (refused when it doesn't read).
   - `success`: "it worked".
   - `danger`: error or anger.

   The background is not a brand slot: it is the video's own (`canvas.bg` of its preset), so the panel always matches
   the frame. It comes with a **palette**: background and the seven colors together, per video (`"palette"` in
   `edit.json`). To choose, show them on a video of theirs with a reviewed plan: `bin/py src/vtk/palette_sheet.py
   --name <name>`, one image with the same instant in each, their own included, and first the colors of their
   `brand.json` when it sets any (`--at` for another instant). With no
   video yet: `illustration.py previews --palette <name>` (step 6), a contact sheet of every style each. None fits: write their own, `profile/<author>/palettes/<name>.json`, the seven
   slots plus `ground`, all of them (`src/vtk/palette.py` refuses a missing one, and an `ink` or `muted` that doesn't
   read on `ground` and `surface`); its name is a slug. A palette changes colors only: fonts and the whiteboard's `brand` board stay
   `brand.json`'s, and the covers keep the brand. The ones they like and the ones they turn down go in
   `profile/<author>/brand.md` → "Look" (step 7); `edit-video` picks from that pool for each video.
3. **Fonts.** Two slots: `title` (titles, keywords, numbers) and `text` (labels and smaller text), each
   `{"family", "file", "weight"}`. Only a font whose license allows use in published videos (SIL OFL or similar;
   check its license file). The font file goes in `profile/<author>/fonts/` (outside git), and `file` points there
   (`"profile/<author>/fonts/Inter-Bold.ttf"`); `weight` is the weight of that file, recorded only (`brand.css` draws the file
   as is at any weight the styles ask for, never faux-bolded). Formats: `.ttf`, `.otf`, `.woff`,
   `.woff2`. The author gives the file; download one (a Google Fonts TTF, with its license) only when the author
   asks.
4. **Whiteboard board** (optional). The `whiteboard` style has a `white` and a `black` board. A board in another
   color is the `brand` variant, which exists only when `profile/<author>/brand.json` sets
   `"styles": {"whiteboard": {"board": "#RRGGBB"}}`. A board color works only with enough contrast with its ink
   and the brand colors, checked in step 6. A preference of the author's about boards is recorded in step 7.
5. **Write `profile/<author>/brand.json`** with only what differs from the default, colors as `#RRGGBB`. With nothing different, write no file
   (and delete an old one that now equals the default). Example:

   ```json
   {
     "colors": {"accent": "#7C5CFF"},
     "fonts": {"title": {"family": "Inter", "file": "profile/<author>/fonts/Inter-ExtraBold.ttf", "weight": 800}},
     "styles": {"whiteboard": {"board": "#0F3D2E"}}
   }
   ```

   **Colors set, and a palette pool in `profile/<author>/brand.md` ("Look"):** every video takes a palette from the pool, and
   it replaces these colors: they would reach no video, though the previews show them. Tell the author, and ask which:
   retire the pool (delete its entry, keep the rejections: `edit-video` then leaves `"palette"` out), or write these
   colors as a palette of their own (step 2) and add it to the pool.
6. **Previews.** `bin/py src/vtk/illustration.py previews [--author <slug>]` (output in the repo's `work/previews/`, outside git).
   That is the vertical panel (the default preset's `layout.slide`); for the 16:9 look (the camera's corner left
   empty), add `--preset presets/youtube-horizontal.json` and a different `--out` (e.g. `work/previews-16x9`).
   In a palette's colors: `--palette <name>`, and a different `--out` for each.
   It loads the brand (an unknown slot, a malformed value or a missing font file stops it with the error), scaffolds
   every style × variant in the author's brand (`whiteboard-brand` too, when a board is set), runs the whiteboard contrast check
   (ink under 4.5:1 on the board stops it: pick a lighter or darker board; `accent`, `success` or `danger` under
   3:1 prints a warning naming the slot: tell the author that slot is used only for shapes there, never text),
   then `lint` and `snapshot` each one, and prints one `contact-sheet.jpg` path per style × variant (progress, as
   `== <style>-<variant>`, and HyperFrames output go to stderr; a failing lint or snapshot stops it naming that
   style-variant). It needs Node
   22+ and takes a few minutes. Look at every contact sheet yourself first: text that doesn't read on its
   background, or a word overflowing in `kinetic` (its sizes are tuned for Poppins ExtraBold), goes back to steps
   2-5 before the author sees it.
   👀 Give the author the contact-sheet paths. For each style (and variant), they say: in the pool, rejected, or no
   opinion yet. Changes to colors or fonts go back to step 2. **Done when** the author has seen every sheet and the
   brand looks right to them.
7. **Record** in `profile/<author>/brand.md` → "Illustrations" (a palette: "Look", as a pool and rejections of its own), in the entry format of `profile.example/README.md`:
   - **One pool entry** with every approved style (and variant, when only some are approved), `decided`. Update
     that entry when the pool changes; don't add a second one.
   - **One entry per rejection**, `rejected`: a whole style, or one style + variant. With the author's reason.
   - A style with no opinion gets no entry: the `illustrations` skill may propose it, flagged as new.
   - If `profile/<author>/brand.json` changed, one `decided` entry naming what changed and why (the values live in the JSON).

   With no video in the session, write `branding` where the format says `video "<name>"`:

   ```md
   - **Style pool**: cards, whiteboard (`white`, `black`), flat-icons. decided, 2026-12-01, branding.
   - **kinetic `stack`**. rejected, 2026-12-01, branding. "too much text at once"
   - **Palette pool**: graphite, light. decided, 2026-12-01, video "<name>".
   - **Palette `black`**. rejected, 2026-12-01, video "<name>". "too heavy"
   ```

**Done when** `profile/<author>/brand.json` holds every slot that differs from the default (no file when none differs) and
the section of what was rated ("Illustrations", "Look") has its pool entry and one entry per rejection.
