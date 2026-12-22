# A long video (preset `"kind": "long"`)

Read this once the format is **horizontal**: both horizontal presets (`youtube-horizontal`, `camera-horizontal`) are
`"kind": "long"`. `SKILL.md` stays the flow; each section here adds to its step of the same number, and its parts
marked "(a short)" don't apply.

## 2. Format and video preset

- **Screen + camera:** base `presets/youtube-horizontal.json`. The screen fills the canvas, so `slide_crop` is 16:9;
  the camera is a picture-in-picture, `camera_crop` 16:9. Add the `"canvas": {"fps": N}` that `layout.py`'s message
  gives: a horizontal video keeps the recording's frame rate, and `render.py` refuses another. Camera only:
  `layout.py --format horizontal --camera-only` writes `camera-horizontal.json` with that rate.
- **4K:** a horizontal video renders at the preset's `canvas` size (1080p), a 4K recording too. Only when the author
  asks for a 4K upload (for this video, or as a standing choice in `profile/<author>/recording.md` "Setup", such as
  "always 4K when I record in 4K"), write `"resolution": "4k"` in `edit.json`: the final render comes out at
  `preset.RESOLUTIONS`' size, several times slower; the preview stays light and the covers at YouTube's thumbnail size
  (`presets/publish.json` `limits.youtube.thumbnail`). What it scales and what it refuses: `render.py`'s docstring,
  "4K". A `"camera"` shot upscales the camera window twice as much as at 1080p, a softness the preview (a fraction of
  the canvas, `render.py` `PREVIEW_RENDER`) can't show: judge it on a frame of the 4K render. `cuts.py` and
  `render.py` refuse it for a recording smaller than that size (the message gives its size), and `render.py` refuses
  an illustration (`--panel`, drawn at the 1080p canvas) at 4K: tell the author (4K without the illustration, or the
  illustration at 1080p), never upscale.

## 4. Cuts and Review 1

- **Chapters** (before the first `cuts.py` run): propose chapters from `transcript.txt`, one where the topic changes,
  each with a short title in the spoken language, the first at 0. Once the author confirms them, write
  `"chapters": [{"at": <recording s>, "title": "..."}]` in `edit.json`. `edit-plan.md` then groups the removals by
  chapter, each with its length before and after the cuts.
- **YouTube's chapter rules** (craft rule, `src/vtk/chapters.py`): the first chapter starts at 0:00, with a minimum
  count and a minimum length of final video each (`presets/publish.json` `limits.youtube.chapters`); with one broken
  YouTube shows no chapters at all. Propose chapters that clear those numbers. `cuts.py` checks them on the plan and
  refuses the whole list (a warning in `edit-plan.md` naming the rule, the review falls back to one group): merge a
  short chapter into a neighbour, or move the first `"at"` to before the first word. `publish.py` checks them again
  on the final video and writes no timestamps for a refused list (a warning in `publish.md`).
- 👀 **Review 1, one chapter at a time,** in order, after the `Opening:` line and the warnings. Per chapter: its line
  in the `## Chapters` table, the count of obvious cuts (silence, filler, stutter, a retake a cue confirmed: accepted,
  don't list them unless asked) and every doubtful cut and possible retake in full, with the caption text of that
  stretch. Once the author approves it, write the stamp `edit-plan.md` gives into its `"approved"` and go on to the
  next: a resumed edit starts at the first chapter not `yes` in the table (`changed`: its cuts or possible retakes
  changed since, ask again). The rest of Review 1 (`SKILL.md`) holds for the whole video.
- **A chapter's preview:** once a chapter is approved, offer to render it before reviewing the next one:
  `render.py --name <name> --video RECORDING.mov --preview --chapter N` writes `render_prev/chapterNN.mov` (preview
  size, its slice of the sound, no voice chain). The whole preview (step 5) reuses those clips, and a later change
  re-renders only the chapter it touches. Only chapters `edit-plan.md` groups by (not refused) can be rendered alone.
- **Views** (screen + camera, `youtube-horizontal`): every stretch is the pip (the screen, the camera in its corner
  box) unless `"shots"` says otherwise. At Review 1 propose a `"camera"` shot where the screen shows nothing worth
  seeing (an intro, a talking stretch), each with its recording times and why; write only the approved ones:
  `"shots": [{"from": 12.0, "to": 31.5, "view": "camera"}]` (recording time). `"screen"` (no camera) only fits a
  recording whose `slide_crop` leaves the camera window out: when the window is inside it (the shipped geometry: the
  camera recorded in a corner of the screen) the screen view would show that window, so `cuts.py` and `render.py`
  refuse it. A change moves onto a join within `shots.SNAP_S` (else a hard cut), and no stretch between two changes
  is shorter (craft rule, the `shots.py` docstring): `edit-plan.md`'s "Shots" says where each shot lands, or why it
  is not in the video (cut away, too short once on the joins); show it at Review 1.
- **The `"camera"` view scales the camera window up to the whole canvas** (by the canvas width over `camera_crop`'s
  width, both in the video's `preset.json`): check it on the preview, and if it looks soft keep that stretch on the
  pip. The crop must keep the canvas's shape (`render.py` refuses another: it would stretch). The punch-in
  (`SKILL.md`) runs on it as on a camera-only video.
- **The pip's frame** (border, radius, brand color slot: the preset's `views`) is none by default. If
  `profile/<author>/brand.md` ("Look") gives the author's frame, write it into `views` of the video's `preset.json`.
  A radius is refused while the recording's camera window sits under the pip box's corners (they would uncover its
  square corners): there, a border only.
- **Captions are an `.srt`** (craft rules: the line length and count and a cue's time on screen are in the
  `src/vtk/srt.py` docstring): no cue across a join unless a piece is too short to hold its words long enough. A cue
  that breaks one is listed under "Subtitles refused" in `edit-plan.md` (from the captions' level) with the limit it
  breaks: fix it at Review 1 in `edit.json` (a `keep` that lengthens a tiny piece, a `replace` for a word longer than
  a line), never the `.srt` by hand. Left unfixed, the final render writes no `.srt` (it says why) and `publish.py`
  refuses the video.
- **Burned-in captions** (`"burn_captions": true` in `edit.json`), only if `profile/<author>/brand.md` ("Look") wants
  them or the author asks. The horizontal presets then draw one discreet line (`"style": "line"`) left of the camera
  box in the pip view, and centered across the canvas in the `camera` and `screen` views (craft rule: centered on
  what the viewer sees, never under the camera; `captions.for_view`): look at it on the preview.
- **The opening:** the same `Opening:` line and reading as a short (`SKILL.md`, Gotchas), without the warning on a
  late first word (a Shorts-only craft rule, the `cuts.py` docstring): its intro matters for retention too, but no
  feed autoplays it.
- **Length and hook:** `"max_duration"` only when the author asks for one for this video (left out, `cuts.py` sets
  no target); a `"hook"` only when the author asks.

## 5. Preview

The chapters already previewed alone (`--chapter`) are not encoded again. A whole preview removes each
`chapterNN.mov` whose cut is no longer the plan's (a re-cut since; its line names it): render that chapter again to
watch it alone.

**The recording is never split into files, and the sound is processed once:** a chapter is a stretch of the one
plan, and its preview's sound is a slice of the whole `sound.wav`. `postaudio.py` (voice chain, loudness) runs on the
whole `render/final.mov` (what `--name` reads), never with `--in` on a `chapterNN.mov`: a chapter measured alone
would land at another level than its neighbours. `postaudio.py` refuses an `--in` that does not last as long as
`plan.json`.

## 6. Final

From the captions' level (`levels.py --name <name>` prints it) the final render writes `captions.<lang>.srt` first.
`publish.py` lists it in `publish.md` and refuses a long video without one, or with one older than `plan.json`.

## 7. Cover

The 16:9 is the primary cover (YouTube shows it in the feed, search and suggestions; it decides the click), and
`thumb.py` makes only it; add `"formats": ["youtube", "vertical"]` to `thumb.json` only when the author asks for a
9:16. Propose as many variants as YouTube's Test & Compare takes (`presets/publish.json`
`limits.youtube.test_compare_max`; `v1`, `v2`, ...), each with another layout, expression, frame or text: `thumb.py`
refuses two variants that draw the same 16:9 (Test & Compare learns nothing from twins) and any 16:9 over YouTube's
thumbnail size or file-size limit (`limits.youtube.thumbnail`; a busy frame compresses worse: pick another).

The face comes from the video's own 16:9 frame, in the view at the cover's time (`render/views.json`, read by
`face.py` and `thumb.py` alike): the whole frame on `camera-horizontal` and in a `"camera"` shot; the
picture-in-picture box (the preset's `layout.camera`) in the pip, where a face layout that enlarges it past
`layouts.max_zoom` (`presets/thumbnail.json`) is refused, and so is the default arrangement on the shipped geometry
(the `thumb.py` docstring gives the factor): there propose `screen_banner`, or a candidate inside a `"camera"` shot.
A `"screen"` stretch has no camera: a cover with a face there is refused, `screen_banner` is not. A `"camera"` stretch
has no screen: `screen_banner` there is refused (its screen box would show the camera).

## 8. Publish

`publish.py` puts the chapters into the YouTube description as `0:00 Title` lines (final time) and lists the `.srt`;
`publish.md` has no TikTok section (`meta.json` needs no TikTok caption or hashtags). Skill `publish-video` has a long
video's title, description, cover and numbers.

Once it is delivered, offer Shorts made from it, once: `shorts-from-long.md`, in this folder.
