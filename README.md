# video-toolkit

A local, free toolkit (ffmpeg + Python) that turns a screen + camera recording into a captioned vertical short
(TikTok, YouTube Shorts) or a horizontal 16:9 video (YouTube): cuts fillers and pauses, draws word-by-word captions, levels the audio, makes covers and
writes the publishing metadata. A Claude Code agent runs the whole flow and stops at review checkpoints with the
author. Works for videos spoken in Portuguese or English. Nothing leaves the machine and no paid API is used. Each
author's preferences, setup and folders live in `profile/<author>/`, outside git (one clone can serve several
authors; a video names its own); the agent creates the folder from the `profile.example/` template on their first video.

## Layout

| Folder | What it holds |
|--------|---------------|
| `src/vtk/` | Our scripts: `engine.py` (cut engine: fillers, stutters, retakes, pauses, punch-ins, from per-word timing and the audio; decides only, renders nothing; started as a copy of the dev-video-editing skill, MIT, see `THIRD_PARTY_LICENSES.md`), `transcribe_words.py` (per-word timing, free), `cuts.py` (cuts through `engine.py` → `plan.json`), `caption_text.py` (what a caption says and where a sentence breaks into captions), `lang.py` (spoken language: presets and detection), `jcut.py` (J-cuts and L-cuts: picture timeline, rules, mouth check), `pauses.py` (pauses inside the talking kept whole or held: the hesitation rule, its face-jump check, edit.json's `pause`), `tails.py` (a hard cut's kept tail ends before the mouth opens), `variants.py` (one join or range rendered N ways, to compare a new cut technique side by side), `render.py` (captions drawn by `captions.py`: how a caption looks), `srt.py` (a long video's captions as `captions.<lang>.srt`, inside the caption-file rules), `look.py` (camera looks: filters and LUTs, and a sheet to compare them), `color.py` (refuses an HDR recording and makes its SDR copy; brings every input to bt709), `sheets.py` (the preview as images to look at before Review 2: the frames around every join, and one frame per piece), `postaudio.py` (sound effects with `--sfx`), `sfx.py` (sound effect library and per-video list), `face.py` (frames with a neutral face for the cover), `facestrip.py` (where the face is in the final video, from its layout: read by `face.py` and `thumb.py`), `thumb.py`, `publish.py` (publishing metadata), `stats.py` (performance log: a video's numbers at 48 h and 7 d, compared across videos), `preset.py` (loads a preset with inheritance), `layout.py` (proposes the format from the recording: portrait → vertical, landscape past 3 min → horizontal, else ask; then writes the starting `preset.json`: portrait → camera only, landscape → a choice), `derive.py` (a Short from a stretch of an edited long video: its folder, with the approved cuts and a vertical preset; `derived.py` reads the `edit.json` key it writes), `ff.py` (the one place that runs ffmpeg/ffprobe: `run`, `probe`, frame and audio reads; filter graphs stay in their modules), `clock.py` (one timeline: the picture's pts, even when the audio starts later; converts an older transcript and its edit.json onto it, once), `illustration.py` (scaffolds a video's illustration from a style: `init`; gives it another length: `duration`; or the video's new colors: `recolor`; contact sheets of every style in the author's brand: `previews`; every style through `render.py --panel`, failing when the panel shows as a box: `check`; Lucide icons for `flat-icons`: `icons find|add`, through `lucide.py`), `jsbundle.py` (bundles a style's React sources into the one script its page loads, with the packages pinned in `js/`), `brand.py` (brand slots: the default merged with `profile/<author>/brand.json`, written as `brand.css`), `palette.py` (a video's colors in one place: edit.json's `palette` over the author's brand), `palette_sheet.py` (one instant of a video in every palette, side by side, for its author to pick), `authors.py` (where each author's profile is: `profile/<author>/`, the video's `edit.json` `"author"`; creates one, migrates an older flat `profile/`), `models.py` (where `models/` is: a git worktree without one uses the main checkout's; and `.cache/`, always the main checkout's), `shots.py` (the views of a horizontal screen + camera video per stretch: edit.json's `shots`, snapped to the joins).), `levels.py` (edit levels: the step → lowest level table every script after the cuts reads). |
| `models/` | Transcription (487 MB) and face (3.7 MB) models, **outside git**. See below. |
| `presets/` | Base presets: the parameters of each canvas and layout (kind, layout, cuts, captions, audio, image): vertical (`"kind": "short"`) `tiktok-vertical.json` (screen + camera: camera on top, slide panel in the middle) and `camera-vertical.json` (camera only: no slide panel, the camera fills the canvas); horizontal 16:9 (`"kind": "long"`) `youtube-horizontal.json` (the screen fills the canvas, the camera a picture-in-picture in the bottom-right corner) and `camera-horizontal.json` (camera only), covers (`thumbnail.json`), fillers per language (`fillers-pt.json`, `fillers-en.json`), platform limits (`publish.json`), the palettes a video can pick (`palettes/<name>.json`) and the illustration styles (`illustration/styles/<style>/`: `style.md`, `example.html`, assets) with the default brand (`illustration/brand.json`). |
| `assets/fonts/` | Poppins (captions, covers and the default illustration brand, SIL OFL 1.1, `OFL-Poppins.txt`). |
| `.cache/` | Lucide icons for the `flat-icons` illustration style (`lucide-static`, pinned version, ISC/MIT), downloaded by `npm` the first time `illustration.py icons` runs, and React + esbuild (MIT, pinned in `src/vtk/js/`), installed the first time an illustration of the `screens` style is made. **Outside git.** |
| `sfx/` | Short sound effects (whoosh, pops, click), **generated** by `src/vtk/sfx.py generate`. The only `.wav` files in git. |
| `tests/` | Tests (`bin/test`; the ones that need ffmpeg or the model are skipped without them). Media tests run real ffmpeg on a lavfi recording (`tests/media.py`) and assert properties of the output (frames, samples, pixels), never filter text. End to end, only with `VTK_E2E=1` (slow): the whole long-video flow, `tests/test_e2e_long.py`, and a Short derived from a long video, `tests/test_e2e_derive.py`. |
| `.claude/` | `skills/edit-video` (the agent's playbook: recording → `publish.md`, with the review checkpoints), `skills/publish-video` (how to write the metadata), `skills/sound-effects` (where each effect goes), `skills/illustrations` (animations in place of the slide, with HyperFrames), `skills/branding` (the author's colors, fonts and illustration styles) and `hooks/guard.py` (blocks media in git, deleting/moving a `.mov`, sending media out, paid APIs, paid or cloud HyperFrames commands and `snapshot --describe`, the third-party skill's `transcribe.py` without `--engine local`, `upload_parts.py`). |
| `videos/<name>/` | **Everything for each video**: transcript, `edit.json`, `plan.json`, `preset.json`, clips (`render/`), final video, covers (`covers/`), `meta.json`, `publish.md`. **Outside git** (the repo is public and the content must not leak before the video is out). |

Requirements: `ffmpeg` (with `ffprobe`), Python 3 with `Pillow`, `numpy`, `sherpa-onnx` and `mediapipe` (only for `face.py`).
Runs on macOS and Linux (Windows untested). ffmpeg: `brew install ffmpeg` (Mac), `sudo apt install ffmpeg python3-venv`
(Debian/Ubuntu), `sudo dnf install ffmpeg` (Fedora, from RPM Fusion); the SDR copy of an HDR recording needs version 8
or later. The pinned Python packages have wheels for Linux x86_64 and ARM64. Illustrations also need Node 22+ (HyperFrames runs through `npx`); the
tests of the `screens` style need Node 22.18+, which runs TypeScript as it is, and are skipped without it.
The Python packages live in a project environment, `.venv/` (outside git):
`python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`. The commands below run it through `bin/py`,
which finds that environment from any checkout (the checkout's own `.venv/` first, else the main checkout's, so a git
worktree without one uses the main's) and never falls back to the system `python3`; `bin/test` runs the tests with it,
their modules in parallel on half the cores (`-j N` sets how many at once, `-j 1` runs one process; `-k`, `-v` and
the other `unittest` options go to every module, `tests.<module>` runs just those: `tests/runner.py`'s docstring
says which combine). A module still running past its time limit (`bin/test --timeout S`) is killed and fails the
run, so a hung test never holds it; an asked-for `-j 1` or `tests.<module>` runs `unittest` itself, without one. The
run ends naming its slowest modules.
Optional: run the `branding` skill to set your colors, fonts and illustration styles (without it, the default
brand in `presets/illustration/brand.json` applies).

## Flow

The hexagons are the review checkpoints where the agent stops and waits for the author.

```mermaid
flowchart LR
    A[Recording .mov] --> L[layout.py<br/>preset.json from the format]
    L --> B[transcribe_words.py<br/>per-word timing, local]
    B --> V[voice.py<br/>voice chain from the noise]
    V --> C[cuts.py<br/>plan.json]
    C --> R1{{Review with the author<br/>cuts + captions}}
    R1 -->|adjustments in edit.json| C
    R1 --> D[sfx.json<br/>sound effects]
    D --> E[render.py<br/>0.5x preview]
    E --> S[sheets.py<br/>joins + overview images]
    S --> R2{{Preview review}}
    R2 --> F[render.py final]
    F --> G[postaudio.py<br/>-14 LUFS or voice.py's target]
    G --> H[face.py + thumb.py<br/>covers]
    H --> I[publish.py<br/>publish.md]
```

```bash
# author profile: the folder the skills read for this video (edit.json "author", or the only profile)
bin/py src/vtk/authors.py which --name <name>
bin/py src/vtk/authors.py new --author <slug>       # a new author: profile/<slug>/ from profile.example/
bin/py src/vtk/authors.py migrate --author <slug>   # an older clone's flat profile/ into profile/<slug>/

# 0. per-video preset, started from the recording (ffprobe: size, a phone's rotation included, duration, fps)
bin/py src/vtk/layout.py --name <name> --video RECORDING.mov
#    refuses an HDR recording (HLG, PQ): make its SDR copy, RECORDING-sdr.mov, and use that one (slow: in the background)
bin/py src/vtk/color.py --video RECORDING.mov
#    proposes the format and why, writes nothing: portrait -> vertical; landscape longer than a Short can be
#    (3 min, presets/publish.json) -> horizontal; shorter landscape -> the author's choice. Confirm it, then:
bin/py src/vtk/layout.py --name <name> --video RECORDING.mov --format vertical|horizontal [--camera-only] [--force]
#    portrait (9:16, 3:4, a phone): writes videos/<name>/preset.json, camera only (presets/camera-vertical.json or
#    camera-horizontal.json: no slide panel, the camera fills the canvas) with the largest centered crop of the
#    canvas's shape; move it where the face is
#    landscape: writes nothing and says to choose. Camera only (no screen to show): run again with --camera-only
#    (full-height crop). Screen + camera: measure the crops on frames and write only what changes:
#    videos/<name>/preset.json = {"base": "presets/tiktok-vertical.json",
#                                 "source": {"w": 2940, "h": 1612, "camera_crop": [...], "slide_crop": [...]}}
#    horizontal: base presets/youtube-horizontal.json (slide_crop 16:9: it fills the canvas) plus
#    "canvas": {"fps": N}, the recording's rate; --format horizontal writes it into a camera-only preset
#    never replaces an existing preset.json without --force
#    render.py stops with an error if the recording has another resolution, a crop falls outside the frame,
#    (camera only) the camera crop is not the canvas's shape (it would stretch) or (horizontal) the canvas fps is
#    not the recording's; with a camera-only preset render.py takes no --panel
# 1. transcribe with per-word timing (free, local): audio, silences and windows are handled inside the script
bin/py src/vtk/transcribe_words.py --video RECORDING.mov --name <name>   # videos/<name>/transcript.json + .txt
#    (--audio x.wav instead of --video; --out DIR instead of --name; --model-dir if the model is not in models/)
#    transcript.json gets "lang" (spoken language detected from the words; null when it can't tell)
#    and "clock": "pts": every time is the recording's picture time, even when its audio starts later (src/vtk/clock.py;
#    cuts.py refuses an older transcript without it; clock.py --name <name> --video RECORDING.mov converts it once)
bin/py src/vtk/voice.py --name <name> [--video RECORDING.mov] [--force]
#    measures the noise in the pauses between words (transcript.json) and the loudness (ebur128): when the default
#    chain's gain would lift the noise past -60 dBFS, writes the near-neutral chain into videos/<name>/preset.json
#    (no compressor, highpass 20 Hz, a target that keeps the noise down); otherwise writes nothing. Pauses under 1 s:
#    the device decides (a phone, from the recording's metadata). Never replaces audio keys the preset sets without --force
# 2. cuts decided by engine.py (the language's fillers, shortened pauses, edges from the audio) -> draft
#    plan.json + edit-plan.md. Review cuts and captions with the author.
bin/py src/vtk/cuts.py --video RECORDING.mov --name <name> [--zoom] [--no-scenes] [--force]
#    reads videos/<name>/transcript.json, edit.json and preset.json by default (if they exist)
#    adjustments in videos/<name>/edit.json, with times of the original recording (they survive --force):
#      "cut": [[a, b, "note"]]           removes the words in the range (warns if it catches none)
#      "keep": [[a, b]]                  protects the range
#      "trim": [[a, b, "note"]]          removes the raw range, even without words (long pause, noise)
#      "replace": {"chat GPT": "ChatGPT"}  fixes the caption (works with more than one word)
#      "zoom": [[t, 1.1]]                zoom on the camera only, in the piece that contains t (max 1.2; 1 removes it)
#      "blur": [[t0, t1, x, y, w, h, "note"]]  blurs the box (recording pixels) between t0 and t1
#      "lang": "en"                      spoken language, when detection gets it wrong or can't tell
#      "intro": 6.2                      the video opens at this time, raw (the author sitting down before speaking)
#      "outro": 65.6                     the video ends at this time, raw (speech the transcript missed, a closing beat)
#      "jcut": [[t]]                     J-cut at the join nearest t: the next piece's voice starts before its picture
#                                        ([t, 0.6, "slide"] sets length and area; left out, cuts.py picks them per
#                                        join). Joins that can take one: "J-cut candidates" in edit-plan.md (mouth
#                                        checked)
#      "lcut": [[t]]                     L-cut, the mirror: the next piece's picture comes in under the last words
#                                        of the one before (same form; "L-cut candidates" in edit-plan.md)
#      "shots": [{"from": 12, "to": 31.5, "view": "camera"}]  horizontal screen + camera: the view of a stretch
#                                        (pip, camera, screen; the rest the preset's views.default): edit-plan.md
#                                        "Shots" says where each lands; drawn by render.py
#      "punch": [{"at": 41.2, "punch": false}]  no change of framing on that join (src/vtk/punch.py; false:
#                                        none in this video)
#      "style", "pauses", "extra_fillers"  engine.py keys
#      "level": 2                        edit level, 1 to 4 (left out: 4): bin/py src/vtk/levels.py lists what each
#                                        adds; the later scripts skip what it leaves out and say so
#      "palette": "graphite"             the video's colors (background, illustrations, hook, captions): a
#                                        name in presets/palettes/ or profile/<author>/palettes/ (palette_sheet.py
#                                        draws them side by side)
#      "chapters": [{"at": 0, "title": "Intro"}, ...]  a long video's chapters (src/vtk/chapters.py): edit-plan.md
#                                        groups the removals by chapter (obvious ones collapsed, doubtful ones in full),
#                                        each approved with its "approved" stamp; YouTube's rules refuse a broken list
#      "resolution": "4k"                a horizontal video's final render at 3840x2160 (the preset's sizes doubled),
#                                        only when the author asks; refused for a recording under 3840x2160
#    zoom is optional and off: only if the jump cuts feel abrupt (--zoom suggests, edit.json decides)
#    --no-scenes ignores slide changes when placing cuts
#    --force rebuilds plan.json (the previous one goes to plan.json.bak); captions edited directly in plan.json are lost
#    plan.json keeps in "wt" the start of each word: the caption highlights the spoken word (text changed by
#    a replace with a different word count falls back to an estimate from word length)
# 2b. sound effects (skill sound-effects): videos/<name>/sfx.json, reviewed together with the cuts
bin/py src/vtk/sfx.py marks --name <name>   # times in the final video (plan.json), to pick the moments
bin/py src/vtk/sfx.py check --name <name>   # sfx.json against plan.json
# 2c. illustrations (skill illustrations), only when the video lacks visual content or when asked
bin/py src/vtk/illustration.py init --name <name> --style <style> --variant <variant> --duration <final video s>
#    videos/<name>/illustration/ (HyperFrames project from the style's example, brand.css, fonts) + style.json;
#    screens: the video's content goes in its content.js
#    --force replaces an existing project. Styles and variants: presets/illustration/styles/*/style.md
#    Sized from the video's preset (its layout.slide; on 16:9 the camera's corner reserved)
bin/py src/vtk/illustration.py duration --name <name> --duration <final video s>   # the cuts changed: the new length,
#    the project's content kept; names the clips that started later and ran to the old end, to move by hand
bin/py src/vtk/illustration.py recolor --name <name>   # "palette" changed: the new colors, the content kept; render it again
bin/py src/vtk/illustration.py previews [--out work/previews] [--preset presets/youtube-horizontal.json] [--palette graphite]   # every style x variant in the author's brand:
#    lint + snapshot each, prints the contact-sheet paths (skill branding)
bin/py src/vtk/illustration.py check [--preset videos/<name>/preset.json] [--style S [--variant V]] [--palette graphite]
#    every style x variant rendered and put through render.py --panel (stand-in gray recording): fails when the
#    panel shows as a box against canvas.bg, comes out blank or has anything but the ground under the 16:9 camera.
#    ~3 min for all; needs Node
bin/py src/vtk/illustration.py check --name <name>   # the video's own illustration.mp4, every VIDEO_STEP s:
#    refuses it when blank, drawn in another palette or with anything but the ground under the camera (its preset's
#    reserved area)
# 3. preview and final: resumes where it stopped and redoes only the clips whose piece, preset or options changed
#    output: render/clips/<hash>.mov (picture only, cut at the picture edit points, cached by content: a cut that
#    moves clips does not redo them), render/sound.wav (the sound track, PCM, cut at the plan's pieces),
#    render/list.txt and, when all are ready, render/final.mov (no drift at the joins)
bin/py src/vtk/render.py --name <name> --video RECORDING.mov --preview   # render_prev/, --scale 0.5 --crf 30
bin/py src/vtk/render.py --name <name> --video RECORDING.mov             # render/ + clean.mp4 (no captions)
bin/py src/vtk/render.py --name <name> --video RECORDING.mov --preview --chapter 2   # a long video's chapter 2
#    alone (540p): render_prev/chapter02.mov, from the clips the whole preview reuses. --jobs N: clips encoded at once
#    the final render also writes videos/<name>/clean.mp4: the same frames without the captions, for face.py/thumb.py
#    a long video: no captions on the picture unless edit.json "burn_captions": true (then one discreet line); its
#    final render (level 2 up) writes videos/<name>/captions.<lang>.srt first; a cue that breaks a caption-file rule
#    skips it (cuts.py lists that cue in edit-plan.md's "Subtitles refused") and the render goes on
#    --name fills --preset (videos/<name>/preset.json, or the base preset when the folder has none), --plan and --out;
#    a flag given wins. + --panel videos/<name>/illustration.mp4 with an illustration; --budget S limits the time per run
#    horizontal screen + camera: edit.json "shots" switch each stretch's view (src/vtk/shots.py); a change moves
#    onto a join within 0.5 s, else a hard cut, no stretch under 0.5 s; render/views.json keeps each stretch's
#    view for face.py
#    punch-in (src/vtk/punch.py, level 2+): where the camera fills the canvas (camera only, the "camera" view) its
#    scale alternates 1x / the preset's "punch" "scale" at each join, except a join with a J/L-cut, a whoosh, a view
#    change, the author's zoom or a piece under 1 s; its "punch-in:" lines (also in edit-plan.md and punch.json in
#    the render folder) say how many joins alternate and which were skipped or refused
#    edit.json "resolution": "4k": the final render (only) at 3840x2160, clean.mp4 too; the preview stays at 0.5
bin/py src/vtk/sheets.py --name <name>   # the preview (or --video videos/<name>/final.mp4) as images, in sheets/ next to it:
#    every join with the frames on each side, one frame per piece; refused when the video is not plan.json's
bin/py src/vtk/palette_sheet.py --name <name> [--video RECORDING.mov] [--at S] [--palettes graphite,light]   # the
#    same instant in every palette, the author's own (and brand.json's colors) included: videos/<name>/palettes/palettes.jpg. Nothing
#    else in the folder changes; an illustration's stills need Node
bin/py src/vtk/srt.py --name <name>   # the .srt alone, from plan.json (a short's, on request)
# 4. audio: fixed filters + automatic pre-limiter + LINEAR loudnorm in 2 passes (-14 LUFS, or the lower target voice.py wrote; peak <= -1.5 dBTP
#    measured on the result; off target it exits with an error). Noise reduction off in the preset (robotic voice).
#    "audio": {"chain": "off"} in the video's preset: the voice as recorded, only effects + peak limiter + AAC
#    the ok line ends with what the final limiter did: "limiter idle" or "limiter -1.9 dB (true peak in ..., limit ...)";
#    chain on names the pre-limiter before it ("pre-limiter -3.0 dB (peak in ..., limit ...)" or "pre-limiter off")
bin/py src/vtk/postaudio.py --name <name>   # render/final.mov -> final.mp4, with sfx.json when it exists (--no-sfx skips it),
                                              # effects checked against plan.json and the render's duration first
# 5. covers. First the frames with a neutral face (eyes open, mouth closed, head straight, sharp image), in ~3 s:
bin/py src/vtk/face.py --name <name>   # reads videos/<name>/clean.mp4 (else final.mp4) -> face.json + face_candidates.jpg
bin/py src/vtk/face.py --name <name> --expression reaction   # -> face_reaction.json, for a thumb.json "reaction" layout
#    in thumb.json: "time_s": "auto" (variant A = 1st candidate, B = 2nd...) or "auto:3"; "face_x": "auto" centres
#    the 16:9 on the face. Score weights in presets/thumbnail.json ("neutral"). A fixed number in time_s still works.
#    The face strip is the camera box of the video's layout (videos/<name>/preset.json, or --layout): whole on
#    clean.mp4; on final.mp4 above the captions when they sit on it. "face_region": {x, y, w, h} in thumb.json sets
#    it by hand for that video (face.py and thumb.py; it wins over --layout). face.py warns when a candidate is cut
#    by its edge, or a large share of the frames are (EDGE_SHARE in face.py).
bin/py src/vtk/thumb.py --name <name>   # videos/<name>/clean.mp4 (else final.mp4) + thumb.json -> covers/
#    covers -> videos/<name>/covers/ (default). Each format and variant can have its own frame and texts:
#    "youtube": {"title": .., "highlight": ..} in thumb.json; --only vertical|youtube generates one format only
#    a variant's "layout" (reaction, screen_banner, boxed: presets/thumbnail.json "layouts") changes its arrangement
#    a long video (preset "kind": "long") makes only the 16:9, its primary cover: 3 variants for YouTube Test & Compare;
#    "formats": ["youtube", "vertical"] in thumb.json adds the 9:16
bin/py src/vtk/thumb.py --name <name> --sheet 5,20,40,62,95  # candidate sheet
# 6. publishing: checks platform limits and generates videos/<name>/publish.md (titles, description, caption, hashtags, cover)
#    meta.json is written by Claude (skill publish-video) right after the plan.json review, with the cover
#    PROVISIONAL; after thumb.py, pick the cover and update it. On ERROR nothing is generated (the old one becomes .stale)
bin/py src/vtk/publish.py --name <name>   # video videos/<name>/final.mp4, covers videos/<name>/covers
#    a long video: edit.json "chapters" go into the YouTube description as "0:00 Title" lines (final time, from
#    plan.json); a list YouTube's rules refuse gets no timestamps. Level 1: publish.md only if the author wants it
# 7. after posting: the numbers the author pastes at 48 h and 7 d (Studio screenshot / Ask Studio) -> videos/<name>/stats.json
bin/py src/vtk/stats.py set --name <name> --age 48h --date 2026-12-08 --views 1200 --viewed 71.5 --avg-viewed 88 --drops 2.5,11
#    a long video: --impressions N --ctr P --avg-duration 3:24 in place of --viewed (its own table in compare)
bin/py src/vtk/stats.py compare   # published videos side by side at the same age (48 h, then 7 d), missing ones listed
```

A long horizontal video, in order (the same scripts; what changes is in `edit.json` and the preset's `"kind": "long"`;
the agent's side: `.claude/skills/edit-video/long-form.md`):

```bash
bin/py src/vtk/layout.py --name <name> --video REC.mov                          # proposes the format; then
bin/py src/vtk/layout.py --name <name> --video REC.mov --format horizontal [--camera-only]
#    screen + camera: preset.json = {"base": "presets/youtube-horizontal.json", "canvas": {"fps": N}, "source": {...}}
bin/py src/vtk/transcribe_words.py --video REC.mov --name <name>
bin/py src/vtk/voice.py --name <name>
bin/py src/vtk/cuts.py --video REC.mov --name <name>          # edit.json: "level", "chapters", "shots", ...
#    review chapter by chapter: each approved chapter's stamp into its "approved", then cuts.py ... --force
bin/py src/vtk/render.py --name <name> --video REC.mov --preview --chapter N   # render_prev/chapterNN.mov, 540p
bin/py src/vtk/render.py --name <name> --video REC.mov --preview               # the whole preview, from those clips
bin/py src/vtk/sheets.py --name <name>                                         # its joins and pieces as images, to look at
bin/py src/vtk/render.py --name <name> --video REC.mov                         # render/final.mov, clean.mp4, captions.<lang>.srt
bin/py src/vtk/postaudio.py --name <name>                                      # final.mp4: one loudness pass, whole video
bin/py src/vtk/face.py --name <name> && bin/py src/vtk/thumb.py --name <name>  # the 16:9 covers: 3 variants
bin/py src/vtk/publish.py --name <name>                                        # publish.md: chapters in the description
```

`VTK_E2E=1 bin/test tests.test_e2e_long` runs this flow end to end on a synthetic recording (about 30 s;
`VTK_E2E_HYPERFRAMES=1` adds level 4, an illustration through HyperFrames).

Shorts from an edited long video, with no new recording (the agent's side:
`.claude/skills/edit-video/shorts-from-long.md`):

```bash
bin/py src/vtk/derive.py --name <long>                      # the kept sentences, with the times to cut at; writes nothing
bin/py src/vtk/derive.py --name <long> --from A --to B      # checks one candidate: length, framing, refusals
bin/py src/vtk/derive.py --name <long> --from A --to B --create [--camera-only]   # videos/<long>-short-<n>/
#    the long video's folder is only read; its approved cuts come along and are not decided again. --n N --force derives
#    Short N again (another range, or the long video's cuts changed) and keeps its own decisions
bin/py src/vtk/cuts.py --video REC.mov --name <long>-short-1   # then the first flow from here on: no transcribing, no voice.py
```

`VTK_E2E=1 bin/test tests.test_e2e_derive` runs it on a synthetic recording, from the long video's cuts to the
Short's `publish.md` (about 15 s).

Camera image: `camera_filter` in the preset, its `"mode"` by default (`--camera-filter <key>` in `render.py` picks
another). The base preset has `off`, `natural`, `skin` (colour back in the dull tones, the skin above all, nothing warmed), `warm` (warmer midtones, whites left neutral) and `cool`; a look can also be a 3D LUT (`.cube`, kept outside
git, e.g. `profile/<author>/luts/`) with a mix, a white balance and vibrance (`src/vtk/look.py`). To choose by looking:

```bash
bin/py src/vtk/look.py --name <name>   # videos/<name>/looks.jpg: the same frames under every look
bin/py src/vtk/look.py --name <name> --at 5,30 --lut profile/<author>/luts/a.cube   # chosen times, plus a LUT
```

Testing a new cut technique: render one join (or a range of the recording) several ways and watch them side by side.
Every output has the same frame count and audio length (checked); `<tag>_report.json` has the join's measurements.

```bash
# default variants: hard cut, punch-in 1.1, J-cut V 0.25 and 0.6 (V = voice before picture, from B's first word)
bin/py src/vtk/variants.py --name <name> --video RECORDING.mov --join 2   # out: videos/<name>/variants
# your own list: any plan.json key set on the target piece (null removes it); a negative "j" is an L-cut
#   --variants '[{"name": "hard", "j": null}, {"name": "L0.3", "j": [-0.3, "both"]}, {"name": "J-cam", "V": 0.4, "area": "camera"}]'
#   the J-cut tests of #8 also had one area only: {"name": "J0.25-slide", "V": 0.25, "area": "slide", "z": null}
# --range T0,T1 (recording seconds) instead of --join: each variant then names its "piece" (index in plan.json);
#   a variant with only a name renders the range as the plan has it
```

## Long videos: render times

`tests/bench_long.py` runs the whole flow on a synthetic recording (testsrc2 at 1920x1080, 30 fps, speech from macOS
`say`, 5 chapters). On an Apple M4 (10 cores), a 14.6-minute recording cut to 12.2 minutes (87 pieces):

| Step | Time |
|---|---|
| transcribe | 27 s |
| cuts | 53 s |
| 540p preview of one chapter (`--chapter N`) | 8.4-11.1 s each |
| whole 540p preview, every chapter already previewed | 0.5 s |
| final render (1080p, with `clean.mp4`) | 113 s |
| final render again, nothing changed | 3.3 s |
| postaudio | 49 s |

The final render encodes each clip once: a long video's captions are not burned in by default (they go to the
`.srt`), so its captioned clip is the clean picture and `clean.mp4` shares its clips.

**Ceiling:** on such a machine, a chapter's 540p preview stays under 30 s and the final render under half the final
video's length. Above that, something in `render.py` got slower: run the benchmark again before merging.
`--jobs` (clips encoded at once) defaults to 4 on it: before #122 and #111, the whole preview from scratch took 57 s with 1, 44 s with 4, 48 s with 8,
the same bytes each time (x264 already threads each encode).

## Languages

Supported spoken languages: Portuguese (`pt`) and English (`en`). The language picks the filler preset
(`presets/fillers-<lang>.json`): hesitations always cut, crutch words cut next to a comma, words a caption line
should not end on, and where a caption line breaks naturally.

- `transcribe_words.py` detects the language from the transcript words and writes it as `"lang"` in
  `transcript.json` (`null` when it can't tell). The transcription model (Parakeet TDT v3) is multilingual but
  does not report the language: detection is `src/vtk/lang.py`, local and deterministic (it counts each
  language's function words).
- `cuts.py` uses, in this order: `"lang"` in `edit.json` > `"lang"` in `transcript.json` > detection.
  Unsupported or undetectable language: it stops with an error asking for `"lang"` in `edit.json`. The choice and
  why are on the `Language:` line at the top of `edit-plan.md`.
- `meta.json` takes an optional `"lang"` (shown in the `publish.md` header; `publish.py` stops if it differs from the spoken language, resolved like `cuts.py` does; warns when the language can't be told). Captions, cover texts and metadata
  follow the video's spoken language.

Limits:
- Short text (few function words) is not detected: set `"lang"` in `edit.json`.
- Detection only chooses among the supported languages: a video in another language may come out as the closest one.
- Mixed speech (both languages in one video) is not detected as either: set `"lang"` to the main one.
- Retake cues come from the language preset (`retake_cues`, `soft_retake_cues`). A cue cuts the take that the words
  after it restart: the sentence right before it when the restart opens with its first 3 words, or one further back
  (within 20 s) that the restart repeats whole, when the words right before the cue were left unfinished ("E aí cola
  no.", "mostrar e..."). A soft cue ("pera aí", "vamos de novo") with no restart found is not cut but listed under
  "Possible retakes" in `edit-plan.md`. Missed: a restart worded differently (2 opening words in common), a misheard
  word at its start, a take abandoned with no cue. Cut by mistake: a step really done again right after a cue ("Rode
  o comando. Vamos de novo. Rode o comando com sudo."). Both show in `edit-plan.md`.

Adding a language: create `presets/fillers-<code>.json` (two-letter code) with `fillers`, `extra_fillers`,
`retake_cues`, `soft_retake_cues`, `short_words`, `break_before`, `binds_next`, `binds_prev` and `function_words` (see the `_note` in
`fillers-en.json` and `fillers-pt.json` for what each one means and what to leave out), and add cases to
`tests/test_fillers.py` and `tests/test_retakes.py`. Nothing else changes: `lang.py` finds the
presets by file name. The language must be one Parakeet TDT v3 transcribes.

## Transcription model

`models/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8/` (487 MB, not in git). To download again: release `asr-models` of
`github.com/k2-fsa/sherpa-onnx`, file `sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8.tar.bz2`, extracted into `models/`.
Needs `sherpa-onnx` and `numpy` (in `.venv/`, from `requirements.txt`). No API key, no audio sent out.

Face (for `face.py`): `models/face_landmarker.task` (3.7 MB, Apache 2.0, not in git), from
`https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/face_landmarker.task`.
Needs `mediapipe` (in `.venv/`, from `requirements.txt`). Runs locally; the video never leaves the machine.
OpenCV (`opencv-contrib-python`, which `mediapipe` needs, pinned in `requirements.txt`) serves only `thumb.py`'s
fallback for a cover with no `face_x` and no `face.json`: it centres on the face its Haar cascade finds. The 5.0.0.93
wheel that `mediapipe` 1.2.2 pulled in unpinned ships no cascade file (`cv2/data/` is empty): a `.venv/` made before
the pin needs `.venv/bin/pip install -r requirements.txt` again, and `tests/test_thumb.py` fails until then. Without a
detector, `thumb.py` refuses a cover that needs `face_x` and has none ("set face_x, or run face.py and use "auto"");
a missing `face_y` alone is centred, with `WARNING: face detection unavailable` once. The flow runs `face.py` and sets
`"face_x": "auto"`, which never needs the fallback.

## Checks

`bin/ci` is the check a branch passes before its push. With the pre-push hook on (below), `git push` runs
`bin/ci --merged` itself: don't run it again by hand before pushing, and give the push time (an agent's command
timeout of at least 5 min: its time grows with the machine's load). By hand, run it when not pushing, or with the
hook off. It runs its stages in order, stops at the first that fails and prints one line per stage
(`suite: N OK (skipped=K) (slowest: ...)`, the slowest test modules); for a failed stage, its failing tests and
the path of its log. The suites run under
`nice`, so the machine stays usable meanwhile.

```bash
bin/ci            # the suite (bin/test) in this checkout, uncommitted changes included
bin/ci --merged   # instead, the suite once on HEAD merged with origin/main (fetched first), in a temporary worktree
bin/ci --e2e      # then the long flow and a derived Short (VTK_E2E=1, tests.test_e2e_*, slow) in this checkout as it is, even --merged
```

`bin/ci --merged` tests the tree that will land, so it catches a branch that is green on its own and red once merged
with main. It tests what the push sends, the committed HEAD: uncommitted changes are left out, and its line says so.
When HEAD already contains `origin/main` and nothing is uncommitted, it runs in the checkout itself. It leaves no
worktree, branch or stash behind, even when interrupted; a run killed outright leaves its worktree, and the next run
removes it. It takes about 40 s on an Apple M4 (10 cores) at a load average of 12 to 18, more on a busier machine.

**Pre-push hook** (`.githooks/pre-push`): refuses a push to main, and runs `bin/ci --merged` before a push to any
other branch, refusing the push when it fails. It also refuses to push a branch other than the checkout's HEAD (that
is what `bin/ci` tests): push it from its own checkout. Enable it once per clone:
`git config core.hooksPath .githooks`. The clone's worktrees share that setting, but the path is relative: each runs
the `.githooks/pre-push` it has checked out, so one on a commit from before the hook existed has none. In an
emergency, `git push --no-verify` skips it.

**GitHub Actions** (`.github/workflows/test.yml`, job `test`): on each PR into main, the suite on Ubuntu, run on
GitHub's merge of the PR into main, so it also catches a push that skipped the hook. It runs on every core, and again
on main after each merge, which keeps the `.venv` and the runner's timings in the cache the PRs restore. Its time
limits (the job's `timeout-minutes`, the suite's `bin/test --timeout`) are in the workflow. ffmpeg is a pinned 9.1 static
build, checked against its sha256 (Ubuntu's apt 6.1 pads AAC audio, and `tests/test_ff.py` counts samples). No models
are downloaded and no media but the tests' own lavfi, so the tests that need a model or macOS `say` skip. To require it
before a merge (a repo setting, changed by hand): Settings → Branches → the rule for `main` → "Require status checks
to pass before merging" → `test`.

## Licenses

See `THIRD_PARTY_LICENSES.md`.
