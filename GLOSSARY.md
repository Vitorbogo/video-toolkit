# video-toolkit

Local tools and agent skills that turn one person's screen-and-camera recording into a video ready to publish: a vertical short or a horizontal (16:9) one. Anyone can clone it and use it for their own videos.

## Language

**Author**:
The person a video belongs to: who records, reviews and publishes it. One clone can serve several authors; each video names its own in `edit.json` `"author"` (a slug), optional while there is only one profile.
_Avoid_: user, creator

**Preference**:
A choice that is right for one author and could be wrong for another: how their voice is treated, which effects they like, their look, their habits on camera.
_Avoid_: taste, setting, style (alone)

**Craft rule**:
Something that holds for any author: a technical limit, a platform rule, or a lesson about what fails no matter who is recording.
_Avoid_: best practice, preference

**Default**:
What the toolkit does for an author who has not decided a preference: the neutral choice, such as the voice left untouched.
_Avoid_: standard, fallback

## Author profile

**Author profile**:
The private record of one author's preferences, split into four parts: voice, brand, channel and recording. One folder per author, `profile/<author>/`, outside git; `src/vtk/authors.py` is the only code that finds it. A part the folder lacks means the default.
_Avoid_: settings, config, personal context

**Flat profile**:
An older clone's single author profile, its files straight in `profile/`. Used as the only profile until `authors.py migrate` moves it into `profile/<author>/`.
_Avoid_: legacy profile, old profile

**Voice profile**:
How the author's voice is treated, and the mic and room facts behind it.

**Brand profile**:
How the author's videos look and sound: colors, captions, illustrations, sound effects, covers.

**Channel profile**:
Who the author's videos are for and how they talk: audience, tone, hashtags, calls to action.

**Recording profile**:
The author's setup and habits on camera, and where their recordings and finished files live.

**Status**:
Where a preference stands: decided, testing (still being compared across videos) or rejected (heard and turned down, never proposed again). A setup fact has no status, only when it was seen.
For a set of options (illustration styles, palettes), decided means in the pool the agent picks from, not used every time.

**Spoken language**:
The language a video is spoken in, detected per video from its audio. A property of the toolkit, not a preference.
_Avoid_: channel language

## Illustrations

**Style**:
A documented way of drawing an illustration (technique, structure, motion rules), the same for every author, with no colors or fonts of its own. The catalog: `presets/illustration/styles/`.
_Avoid_: theme, template

**Style variant**:
One of a style's fixed, named looks (a whiteboard's `white` or `black` board). Chosen with the style, never at random. The illustration commands call it `--variant`.
_Avoid_: theme, template, variant (alone)

**Reserved area**:
The part of the slide panel the camera covers: the 16:9 picture-in-picture's corner (`layout.camera` over `layout.slide`). No illustration content goes there; the vertical panel has none.
_Avoid_: safe area, PiP area

**Content box**:
Where a style lays out its content: the largest strip of the panel clear of the reserved area, the whole panel when there is none. `assets/brand.css` `--content-x/y/w/h`.
_Avoid_: safe area, stage

**Brand slots**:
The fixed names every style draws with: seven colors (surface, line, ink, muted, accent, success, danger) and two fonts (title, text). Their values are the author's brand, in the video's palette when it has one.
_Avoid_: theme, template

**Palette**:
A named set of colors one video picks (`"palette"` in edit.json): the background (`ground`) and the seven color slots (and an optional `accent_text`), over the author's brand. It colors the background, the illustrations, the hook, the pip's frame and the captions together; never the fonts or the covers. `presets/palettes/`, or the author's own in `profile/<author>/palettes/` (`src/vtk/palette.py`).
_Avoid_: theme, color scheme, skin

## Layout

**Format**:
The video's output frame: **vertical** (9:16, a 1080x1920 canvas by default) or **horizontal** (16:9, 1920x1080 by default; 4K when the recording is 4K and the author asks: `edit.json` `"resolution": "4k"`). `src/vtk/layout.py` proposes it from the recording's orientation and duration and the author confirms it; the video's `preset.json` `"base"` holds it.
_Avoid_: orientation (that is the recording's), aspect ratio

**Video kind**:
`"kind"` in the preset: **short** (a Short or TikTok: the vertical presets) or **long** (a horizontal YouTube video). The Shorts-only craft rules apply only to a short.
_Avoid_: type, length

**Layout**:
Where the recording goes on the format's canvas, set by the video's preset. Two: **screen + camera** (vertical: camera window on top, slide panel in the middle, `presets/tiktok-vertical.json`; horizontal: the screen fills the canvas and the camera is a picture-in-picture in a corner, `presets/youtube-horizontal.json`) and **camera only** (no slide panel, the camera fills the canvas: `presets/camera-vertical.json`, `presets/camera-horizontal.json`, `"layout": {"slide": null}`). The starting one comes from the recording (`src/vtk/layout.py`). A property of the recording, not a preference.
_Avoid_: template, format

**View**:
How one stretch of a horizontal screen + camera video shows the recording: **pip** (the screen, the camera in its corner box, framed only when the author's brand asks for it), **camera** (the camera fills the canvas) or **screen** (no camera). The preset's `"views"` block gives the default view and the pip's frame; `src/vtk/shots.py`.
_Avoid_: layout (that is the whole video's), mode

**Shot**:
An `edit.json` `"shots"` item: a recording-time stretch and the view it takes. Whatever no shot covers takes the default view.
_Avoid_: scene, segment

**Slide panel**:
The area of the canvas that shows the screen (the cropped slide) or, with `--panel`, an illustration. A camera-only layout has none.
_Avoid_: screen area, slide window

## Timeline

**Recording time**:
Seconds in the original recording. edit.json, the transcript and plan.json's `s`/`e` speak it.
_Avoid_: raw time, source time

**Final time**:
Seconds in the finished video, after the cuts. sfx.json, the illustration and `sfx.py marks` speak it. Always on the frame grid (`src/vtk/timeline.py`).
_Avoid_: output time, video time

**Piece**:
One kept stretch of the recording, `s` to `e`. plan.json is the list of pieces in order.
_Avoid_: segment, cut

**Join**:
Where one piece's sound ends and the next begins.
_Avoid_: cut (alone), transition

**Lead**:
How much later than the join the picture switches, in whole frames. Negative is an L-cut.

**Joins sheet**:
The frames on each side of every join of a rendered preview, on numbered image pages (`src/vtk/sheets.py`). The agent looks at it before Review 2.
_Avoid_: cut sheet, contact sheet (the illustration styles' and the covers')

**Overview**:
One frame per piece of a rendered preview, on the same kind of pages. It misses whatever a piece shows only briefly.

**Borrowed footage**:
Recording the picture shows that no piece's sound covers: what a J-cut or an L-cut uses.

**Clip**:
One stretch of the picture timeline, rendered as one file.
Cached under the hash of what it shows, not its place in the timeline.
_Avoid_: segment

**Punch-in**:
A change of the camera's framing at a join (render.py zooms it, from the eye line) so a jump cut reads as an edit. On a camera-full stretch it alternates 1x / the preset's scale by itself from level 2 (`src/vtk/punch.py`); edit.json's `"zoom"` is the author's own and wins over it; it replaces a `cuts.py --zoom` zoom.
_Avoid_: zoom (alone: that is any scale change, the author's included)

**Render variant**:
One excerpt of a plan rendered one of N ways by `variants.py` (hard cut, punch-in, a J-cut length), to compare side by side. Not a style variant.
_Avoid_: variant (alone)

## Review

**Chapter**:
One stretch of a long video, from its `"at"` (recording time) to the next chapter's, with a title: `"chapters"` in edit.json. The unit of the cut review, and the video's YouTube timestamps (`src/vtk/chapters.py`). A short has none.
Also the unit of the 540p preview (`render.py --chapter N`): its clips are cut where it starts, so a change in one chapter re-renders only that chapter. The recording itself is never split.
_Avoid_: section, part

**Obvious cut**:
A removal accepted without review: every reason it has is a silence, a filler, a stutter or a retake a spoken cue confirmed. A retake the engine only guessed (two sentences opening alike, with no cue) is a doubtful cut, though `edit-plan.md` shows it as "retake" too. `edit-plan.md` lists them collapsed, with a count. Any other removal (a hand `cut` or `trim`, a piece too short to keep) is a **doubtful cut**, shown in full.
_Avoid_: safe cut, automatic cut

**Approved chapter**:
A chapter the author has reviewed: its `"approved"` holds the stamp of its cuts that `edit-plan.md` gave. A change to the chapter's cuts changes the stamp, and it is reviewed again.

## Shorts from a long video

**Derived Short**:
A Short made from one stretch of an edited long video, with no new recording: its own folder, the long video's transcript and approved cuts, a vertical preset. A short in every other way. `"derived"` in its edit.json says which video and range (`src/vtk/derive.py`).
_Avoid_: clip, excerpt, child

**Candidate**:
A stretch of a long video the agent proposes as a derived Short, with its reason, before the author picks. It starts and ends with a sentence and stands alone: one idea, nothing leaning on what was said outside it.
_Avoid_: highlight, segment

## Edit level

**Edit level**:
How much editing one video gets, `"level"` in its edit.json, 1 to 4, each adding to the one below. Left out: 4. Any layout takes any level. Which steps each level runs: the one table in `src/vtk/levels.py` (`levels.py` prints it).
_Avoid_: tier, mode, quality
