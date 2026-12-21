---
name: edit-video
description: The agent's playbook for editing a video-toolkit video, from the recording (.mov) to publish.md, for videos spoken in Portuguese or English. Use when a new recording arrives or the user asks to cut, caption, render, preview, fix the audio, make a cover or resume an edit (PT: editar vídeo, gravação nova, cortar, legendar, renderizar, prévia, áudio, capa, retomar a edição).
---

# Edit a video (recording → publish.md)

The author runs nothing: you run everything and stop at the **review checkpoints** (marked 👀) for them to decide. Exact commands and flags: the "Flow" block of `README.md` (read it before starting). This skill gives the order, when a step is done and the gotchas the code doesn't tell.

`<name>` is a short nickname for the video (e.g. `instructions`). Every output goes to `videos/<name>/` (outside git). The original stays in the video's files folder given in `profile/<author>/recording.md`; with no folder there, ask where it is.

**Author profile.** A video belongs to one author, and each author's preferences live in their own folder: `profile/<author>/` below is the folder `authors.py which --name <name>` prints. On a new recording, if it may be someone else's than the profile you know (a friend's video, a name you haven't seen), ask whose it is. Step 2 writes their slug into `"author"` in `edit.json`, always: with no `"author"`, adding a second profile later leaves the video with none and `which` refuses it. Before step 2, read `profile/<author>/recording.md` (setup, habits on camera, files), `profile/<author>/voice.md` (voice treatment) and `profile/<author>/brand.md` ("Look" for the preset, "Covers" for step 7). Their entries override this skill's defaults; a part the folder lacks means the default. No profile for this author yet: `authors.py new --author <slug>`, then fill it as `profile.example/README.md` says; when it makes a second profile it lists the videos with no `"author"`: set each one's with the author. `which` reports a flat `profile/` (an older clone's single profile): confirm the author's name with them, run `authors.py migrate --author <slug>` (it moves, never deletes) and update the lines it lists.

**Languages.** Talk to the author in the language the author writes in. Captions, cover texts (`thumb.json`) and metadata are in the video's spoken language (`pt` or `en`, `"lang"` in `transcript.json`).

**Edit level.** At the start of every video, before step 2, ask how much editing it gets: run `.venv/bin/python src/vtk/levels.py` and show its four lines, one per level (propose the one `profile/<author>/brand.md` "Level" gives, if any). Write the answer as `"level"` in `videos/<name>/edit.json` (left out: 4, the whole flow). Then run `levels.py --name <name>`, show its output and skip every step it marks `skips`: the scripts its line names and what goes with them here (captions: the caption text at Review 1; hook, sound effects, illustrations: their proposals at Review 1; cover: step 7). The scripts read the same table and print `skipped: level N` if run anyway. Run the rest of the flow in order. **Raising the level** later: change `"level"` and never re-run `cuts.py` (the plan and Review 1 stand); run `levels.py --name <name>` again and do what now `runs` that was skipped before (`voice.py`, the proposals at Review 1's place), then steps 5 and 6 again.

## Steps

1. **Environment.** Python packages live in `.venv/`: run every script with `.venv/bin/python`, never `python3` (README's commands included; each shell call starts without the environment activated). Check `ffmpeg -version`, `ffprobe -version` and `.venv/bin/python -c "import PIL, numpy, sherpa_onnx, mediapipe"`, and the models `models/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8/` and `models/face_landmarker.task` (how to download: README, "Transcription model"). Without `.venv/`: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt` (ffmpeg: `brew install ffmpeg` on a Mac, `sudo apt install ffmpeg python3-venv` on Debian/Ubuntu) and say what you installed. **Done when** the four commands run without error.

2. **Format and video preset.** First write `{"author": "<slug>"}` into `videos/<name>/edit.json`, even with one profile: the slug is the folder name `authors.py which` prints (with several profiles, the one whose video it is). Then propose the format, confirm with the author: `layout.py --name <name> --video RECORDING.mov` prints the proposed format (vertical or horizontal) and why, and writes nothing. 👀 Tell the author the proposal and its reason (a landscape recording within a Short's 3 min has none: ask whether it is a Short or a horizontal video) and wait for the answer. Then run it again with `--format vertical|horizontal`, extract frames from the whole recording (e.g. 5 s, 30 s, middle, end) and look at each one, whatever it wrote.
   - **Portrait** (a phone: 9:16, 3:4...): it writes a camera-only `preset.json` (`presets/camera-vertical.json`, or `camera-horizontal.json`: no slide panel, the camera fills the canvas) with the largest centered crop of the canvas's shape. On the frames, move `camera_crop`'s `x`/`y` (same size) so the face stays inside it all video long.
   - **Landscape**: it writes nothing and asks for a choice. A screen to show (screen recording with the camera window): measure the camera window and the slide/screen panel (`width, height, x, y` in recording pixels) and write `videos/<name>/preset.json` with only what changes:
     `{"base": "presets/tiktok-vertical.json", "source": {"w": .., "h": .., "camera_crop": [..], "slide_crop": [..]}}`.
     Horizontal: base `presets/youtube-horizontal.json` (the screen fills the canvas, so `slide_crop` is 16:9; the camera is a picture-in-picture, `camera_crop` 16:9) plus the `"canvas": {"fps": N}` the message gives: a horizontal video keeps the recording's frame rate, and `render.py` refuses another.
     Only the camera (nothing on screen worth showing): run it again with `--camera-only` (full-height crop of the canvas's shape), unless the video will get an illustration: `--panel` needs the slide panel, so keep the screen + camera base (`tiktok-vertical`, `youtube-horizontal`) with `camera_crop` around the face.
   - **4K**: a horizontal video renders 1920x1080, a 4K recording too. Only when the author asks for a 4K upload (for this video, or as a standing choice in `profile/<author>/recording.md` "Setup", such as "always 4K when I record in 4K"), write `"resolution": "4k"` in `edit.json`: the final render comes out 3840x2160, every size in the preset doubled, several times slower; the preview stays light and the covers 1280x720. A `"camera"` shot upscales the camera window twice as much as at 1080p, a softness the 540p preview can't show: judge it on a frame of the 4K render. `cuts.py` and `render.py` refuse it for a recording under 3840x2160 (the message gives its size) or a vertical video, and `render.py` refuses an illustration (`--panel`, drawn at 1920x1080) at 4K: tell the author (4K without the illustration, or the illustration at 1080p), never upscale.
   An old preset copied whole (with `fontsdir` `/usr/share/...`) no longer runs: rewrite it as a `"base"` plus only what changes, as above. A camera-only preset made by hand before `camera-vertical.json` (an off-canvas 2x2 slide): redo it with `layout.py --format vertical --force`.
   **Camera look** (`profile/<author>/brand.md` "Look" gives one for this setup, or the picture looks pale, too warm or too cold): `look.py --name <name>` (`--lut` for each `.cube` the author keeps, `--video` for the SDR copy of an HDR recording) draws the same frames under every `camera_filter` look into `looks.jpg`. Show it, then set the chosen key as `camera_filter.mode` in the video's preset (a new look, or a stronger `temperature`, goes in as a new key: format in `src/vtk/look.py`).
   **Done when** a 1-piece preview (step 5) shows face and screen whole (camera only: the face, edge to edge), with no black border or crop.
   The voice chain (`audio`) is not picked here: `voice.py` picks it after transcribing (step 3), from the pauses.

3. **Transcribe** (`transcribe_words.py --video ... --name <name>`) and read the whole `transcript.txt`. Note wrong terms (Parakeet turns "IA" into "Ya", tool names). Check the detected language (printed as `language: ...` and in `"lang"` of `transcript.json`): if it is wrong or missing (`null`: short text, mixed speech), set `"lang"` in `edit.json`.
   **Voice chain:** `voice.py --name <name>` measures the noise in the pauses between words and writes the near-neutral chain (`"highpass_hz": 20`, `"compressor": {"ratio": 1}`, a target that keeps the noise down) into `preset.json` when the default chain (its compressor and the gain to the target) would lift the noise past -60 dBFS; otherwise it writes nothing and the default chain stays. Tell the author its line (the noise, the loudness, the pick). It may run again (another `--video`, a new take): it replaces only what it wrote itself (marked in `audio._voice`). `profile/<author>/voice.md` overrides it: write the author's treatment into `audio` by hand, after `voice.py` (EQ, exciter and how to compare treatments: `voice.md` in this skill); from then on `voice.py` refuses to touch those keys (`--force` would put its own pick back over them). `chain off` (`"audio": {"chain": "off"}`) is for when the recording's own level must stay, with no target: `voice.py` leaves it alone. **Done when** you read everything, the language is right, and you have the list of fixes and of words you didn't understand.

4. **Cuts.** Put the decisions in `videos/<name>/edit.json`, the single source of manual decisions: `replace` (caption fixes, works with several words and with punctuation; keys don't chain; write the key as the caption shows it, kept words only: a filler or cut word inside the phrase stops it matching; an empty value deletes the phrase), `cut`, `keep`, `trim`, `zoom`, `blur`, `lang`, `intro`, `outro`, `jcut`, `lcut`, `pause`, `max_duration`, `hook`, `shots`, `punch`, `level`, `burn_captions`, `chapters`, `resolution`, `soft_retake_cues`, and the engine's `retake_cues`, `fillers`, `extra_fillers`, `style`, `pauses`, `stutters`, `retakes`, `voiced_gaps` (keys and format: docstring of `src/vtk/cuts.py`). Run `cuts.py --video ... --name <name>`.
   - **Engine keys** (the defaults suit a talking-head short; leave them out unless one of these applies): a crutch of the author's the language preset lacks (`profile/<author>/recording.md`) goes in `"fillers"` when it is one word that is never ordinary speech (a phrase there never matches), else in `"extra_fillers"` (a phrase, or a word cut only next to a comma), `"retake_cues"` for an author cue that always means start over; `"style"` (`"tight"`, `"podcast"`) or `"pauses"` (`{"max": s}`) only when `profile/<author>/brand.md` ("Cuts") asks for another pace; `"stutters"`, `"retakes"` or `"voiced_gaps"` `false` only when, at Review 1, that automatic cut keeps removing what the author wants kept (a repetition said on purpose).
   - **Max duration:** for a short (preset `"kind": "short"`), if `profile/<author>/brand.md` ("Cuts") gives the author's max length, write it into `"max_duration"` (seconds) in `edit.json`; left out, `cuts.py` warns above the default 60 s. A long video gets `"max_duration"` only when the author asks for one for that video (that entry is a short's); left out, `cuts.py` sets no target. `cuts.py` never reads `profile/`.
   - Check the `Language:` line at the top of `edit-plan.md` (language, why, filler list used). Wrong: set `"lang"` in `edit.json` and run again with `--force`.
   - **Retakes**: the engine cuts the ones announced by a cue from the language preset ("vamos de novo", "pera aí", "let me start over") when the words after the cue restart an earlier sentence. It also cuts some it guesses with no cue: a short unfinished sentence (8 words or fewer, no final punctuation) when the next one opens with the same words, and the sentence before a `"retake_cues"` cue when the restart shares half its words; `edit-plan.md` shows both as "retake", so check them at Review 1. Check "Possible retakes" in `edit-plan.md` (a cue with no restart found, or two sentences with the same opening) and read the transcript for the rest: a restart worded differently, or a take abandoned with no cue. An author cue the preset lacks (`profile/<author>/recording.md`) goes in `"soft_retake_cues"` in `edit.json`. Remove what's left with `cut`.
   - **Sensitive data on screen** (chat titles, e-mails, client names, tabs): look at frames of the screen area throughout the video and cover it with `blur` (times and pixels of the original recording).
   - **Zoom** (`cuts.py --zoom`) stays off, and where the punch-in runs it is refused (`edit-plan.md`'s "Punch-in"
     says so): the punch-in already changes the framing at each join. Elsewhere (the vertical screen + camera layout,
     the pip) use it only if the author finds the jump cuts abrupt. A framing the author asks for on one piece goes
     in `"zoom"`: it wins over the punch-in.
   - **Punch-in** (level 2+, on by default where the camera fills the canvas; a craft rule, not a preference): if
     `profile/<author>/brand.md` ("Cuts") rejects it, write `"punch": false` (or the video stays at `"level": 1`).
     A punch-in that lands badly on one join at Review 2: `"punch": [{"at": <recording s>, "punch": false}]` keeps
     the framing across that join (the alternation goes on after it), then render again; no `cuts.py --force`
     needed. `edit-plan.md`'s "Punch-in" lists each camera join: punched, or skipped or refused and why.
   - **A video approved at Review 2 before the punch-in existed** (no `render/punch.json`, no "Punch-in" section in
     `edit-plan.md`) on a camera-only preset or with `"camera"` shots: its next render at level 2+ punches in, so it
     looks different from what the author approved. Render the preview again and show Review 2 again (with its
     `punch-in:` lines) before the final.
   - **Sound in kept pauses** (`edit-plan.md`): before Review 1, listen to each item (its range in the recording, or
     its pitch and level against the words around it). A stutter, an "ééé" or a stray sound: `trim` it, leaving
     ~0.05 s before the next word's onset. The end of a word the transcript timed short stays.
   - **Hook** (text over the opening, `"hook"` in `edit.json`), only for a short (preset `"kind": "short"`; a long
     video gets one only when the author asks) and only if `profile/<author>/brand.md` ("Hook") is not
     `rejected`: at Review 1 propose one from the author's own first sentence (a few of its words, in the spoken
     language, never invented), in the style `profile/<author>/brand.md` names (`"boxed"` or `"quote"`; none named: ask).
     Written only once approved; `"until"` (default 1.5 s) must end inside the first piece. Left out: no overlay.
   - **Views** (horizontal screen + camera only, `youtube-horizontal`): every stretch is the pip (the screen, the
     camera in its corner box) unless `"shots"` says otherwise. At Review 1 propose a `"camera"` shot where the screen
     shows nothing worth seeing (an intro, a talking stretch), each with its recording times and why; write only the
     approved ones: `"shots": [{"from": 12.0, "to": 31.5, "view": "camera"}]` (recording time). `"screen"` (no camera)
     only fits a recording whose `slide_crop` leaves the camera window out: when the window is inside it (the
     shipped geometry: the camera recorded in a corner of the screen) the screen view would show that window, so
     `cuts.py` and `render.py` refuse it. A change moves onto a join within 0.5 s (else a hard cut), and no stretch
     between two changes is under 0.5 s: `edit-plan.md`'s "Shots" says where each shot lands, or why it is not in
     the video (cut away, under 0.5 s once on the joins, too short); show it at Review 1.
     **The pip's frame** (border, radius, brand color slot: the preset's `views`) is none by default. If
     `profile/<author>/brand.md` ("Look") gives the author's frame, write it into `views` of the video's
     `preset.json`. A radius is refused while the recording's camera window sits under the pip box's corners (they
     would uncover its square corners): there, a border only.
   - **Chapters** (a long video, preset `"kind": "long"`; a short has none): before the first `cuts.py` run, propose
     chapters from `transcript.txt`, one where the topic changes, each with a short title in the spoken language, the
     first at 0. Once the author confirms them, write `"chapters": [{"at": <recording s>, "title": "..."}]` in
     `edit.json`. `edit-plan.md` then groups the removals by chapter, each with its length before and after the cuts.
     A list that breaks YouTube's rules is refused in its warnings (see Gotchas): fix it with the author.
   - 👀 **Review 1, a long video: one chapter at a time,** in order, after the `Opening:` line and the warnings. Per
     chapter: its line in the `## Chapters` table, the count of obvious cuts (silence, filler, stutter, a retake a cue
     confirmed: accepted, don't list them unless asked) and every doubtful cut and possible retake in full, with the caption text of that
     stretch. Once the author approves it, write the stamp `edit-plan.md` gives into its `"approved"` and go on to
     the next: a resumed edit starts at the first chapter not `yes` in the table (`changed`: its cuts or possible retakes changed since,
     ask again). The rest of Review 1 below holds for the whole video.
     **A chapter's preview:** once a chapter is approved, offer to render it before reviewing the next one:
     `render.py --name <name> --video RECORDING.mov --preview --chapter N` writes `render_prev/chapterNN.mov` (540p,
     its slice of the sound, no voice chain). The whole preview (step 5) reuses those clips, and a later change
     re-renders only the chapter it touches. Only chapters `edit-plan.md` groups by (not refused) can be rendered alone.
   - 👀 **Review 1:** show `edit-plan.md` (the `Opening:` line, what was removed and why, warnings, possible retakes, a long video's "Subtitles refused") and the caption text. A word you didn't understand: ask, never invent. Adjust `edit.json` and run again with `--force` until approved.
   - **Held pauses** (silence as content: a beat for the audience to think), only if `profile/<author>/brand.md` ("Cuts")
     wants them: in the same review, propose a few pauses to hold, each with its sentence and why: after a question
     put to the audience, after a strong statement, before a reveal. Judge from the transcript and from frames of
     the pause (a held look at the camera reads as intent; looking away or getting ready to speak does not). Only
     the ones the author approves go in `"pause"` in `edit.json` (`[t]` keeps the natural pause up to 1.5 s,
     `[t, secs]` sets it), then run again with `--force` and check "Pauses kept" in `edit-plan.md`. Judge them on the
     preview.
   - In the same review, propose the **sound effects** (skill `sound-effects`, `videos/<name>/sfx.json`) and, if the video lacks visual content or when asked, the **illustrations** (skill `illustrations`). Each item with the sentence where it goes.
   - Right after approval, write `meta.json` (skill `publish-video`).
   - **J-cuts** (the next piece's voice starts before its picture), if `profile/<author>/brand.md` uses them:
     pick joins from "J-cut candidates" in `edit-plan.md`, put them in `"jcut"` in `edit.json` (just `[t]`: length and
     area are chosen per join; if `profile/<author>/brand.md` says only the camera or only the slide waits, write that area
     in each item: `[t, "camera"]`) and run again with `--force`.
   - **L-cuts** (the mirror: the next piece's picture comes in under the last words of the one before), only if
     `profile/<author>/brand.md` uses them: same way, from "L-cut candidates", into `"lcut"`.
   - **Burned-in captions on a long video** (`"burn_captions": true` in `edit.json`), only if `profile/<author>/brand.md`
     ("Look") wants them or the author asks: by default a long video gets an `.srt` and no captions on the picture.
     `false` takes them off a short (only on the author's request: a short is watched muted).
   **Done when** cuts and captions are approved.

5. **Preview** (`render.py --name <name> --video RECORDING.mov --preview`, plus `--panel videos/<name>/illustration.mp4` if there is an illustration). It comes out at `render_prev/final.mov`. Look at a few frames (blur in place, caption whole inside the screen, face framed; inside each J/L-cut lead, a closed mouth; the hook, if any, readable and gone by its `until`; each shot's view where `edit-plan.md`'s "Shots" says it landed). 👀 **Review 2:** give the preview path so it can be watched with headphones, with the time of each J/L-cut (`sfx.py marks` prints them) so the author judges each one, and `render.py`'s `punch-in:` lines (how many joins alternate, which were skipped or refused and why; also in `render_prev/punch.json`). **Done when** the preview is approved; changes go back to `edit.json` (step 4).
   A long video: the chapters already previewed alone (`--chapter`) are not encoded again.

6. **Final.** `render.py --name <name> --video RECORDING.mov` (no `--preview`), into `videos/<name>/render`, plus `clean.mp4` (no captions, for the covers) and, for a long video from level 2 (the captions' level), `captions.<lang>.srt` (a short's on request: `srt.py --name <name>`). Then `postaudio.py --name <name>`: it reads `render/final.mov`, writes `final.mp4` and mixes `sfx.json` when it exists (`--no-sfx` to skip it), after checking it against `plan.json` (a refusal names the cue to fix in `sfx.json`; a duration refusal means `final.mov` came from another plan: render again). **Done when** `postaudio.py` ends with `ok (chain on)` (the preset's `loudnorm.I`: -14 LUFS, or the lower target `voice.py` wrote for a noisy recording, e.g. -16.2; peak ≤ -1.5 dBTP, `normalization_type=linear`), or with `ok (chain off)` (peak ≤ -1.5 dBTP; the loudness is the recording's own, no target). The ok line ends with what the final limiter did: `limiter idle`, or `limiter -1.9 dB (true peak in -0.6 dBTP, limit -2.5)`, the most it took off the loudest peak. In chain on the pre-limiter comes before it: `pre-limiter -3.0 dB (peak in -0.5 dBTP, limit -3.5)` (`pre-limiter off` when linear gain needed none; `pre-limiter limit ... (peak in not measured)` for a fixed `pre_limiter`). In chain on the final limiter is usually idle because the pre-limiter already took the peaks down: the total peak reduction is pre-limiter + final limiter, and that total is what compares with chain off, where the final limiter is the only one. In chain off on a phone recording a cut of about 2 dB is normal (it peaks near 0 dBFS); tell the author the figure. A `chain off: ignoring ...` line lists chain settings the preset carries (usually from its base) that off does not use: not an error. Never mix the final by hand: it skips the effects check and the peak check.

7. **Cover.** `face.py --name <name>` and look at `face_candidates.jpg`. Write `thumb.json` (following `profile/<author>/brand.md` "Covers", texts in the video's language, `"time_s": "auto"` and `"face_x": "auto"` in the variants) and run `thumb.py --name <name>`. A variant can try another arrangement with `"layout"`: `reaction` (big face, 2 short uppercase lines; run `face.py --name <name> --expression reaction` first, for `face_reaction.json`), `screen_banner` (the slide panel + a banner; not for camera-only videos) or `boxed` (title on boxes over the face); copy the author's default layout and `"expression"` from "Covers". **A long video** (`"kind": "long"` in its preset): `thumb.py` makes only the 16:9, its primary cover; add `"formats": ["youtube", "vertical"]` to `thumb.json` only when the author asks for a 9:16. Propose 3 variants (`v1`, `v2`, `v3`), each with another layout, expression or text, for YouTube's Test & Compare. 👀 **Review 3:** show the covers in `videos/<name>/covers/` and wait for the variant choice: update `cover` in `meta.json` (without "PROVISIONAL"). **Done when** the cover is chosen.

8. **Publish.** `levels.py --name <name>` says whether `publish.md` is required or optional: when optional (the cuts of a video someone else publishes, say), ask the author whether they want it; if they decline, skip `meta.json` and `publish.py`, and the video is done once `final.mp4` is delivered (copied, if there is a folder). Otherwise run `publish.py --name <name>` until it exits without `ERROR` (a level that skips the cover: no `"cover"` in `meta.json`, and `publish.py` checks no cover; a long video's chapters go into its description: skill `publish-video`). If `profile/<author>/recording.md` gives a files folder for the video, copy `final.mp4`, the covers (`covers/`, when the level made them) and `publish.md` there, under the file names it gives. **Done when** the files are copied (if there is a folder) and you delivered `publish.md`, or `final.mp4` when the author declined `publish.md` at level 1. Then ask for the numbers at 48 h and 7 days (skill `publish-video`, "After publishing").

## Gotchas

- **A script error is to be read and its cause fixed**, not worked around. Crop outside the frame, resolution different from the preset's, missing font, audio off target, unsupported or undetected language: all stop the script on purpose.
- **Redoing is running the same command.** `render.py` resumes where it stopped and redoes only the clips whose piece, preset or option changed. If the shell kills long processes, run in stages with `--budget`.
- **The clips are cached by content** (`render/clips/<hash>.mov`, not by their place): a cut that moves later clips in the timeline does not redo them, and an older render's `c00.mov`... are moved there, not redone. `--jobs N` encodes N clips at once.
- **The recording is never split into files, and the sound is processed once:** a chapter is a stretch of the one plan, and its preview's sound is a slice of the whole `sound.wav`. `postaudio.py` (voice chain, loudness) runs on the whole `render/final.mov` (what `--name` reads), never with `--in` on a `chapterNN.mov`: a chapter measured alone would land at another level than its neighbours. `postaudio.py` refuses an `--in` that does not last as long as `plan.json` (with `--name` or `--plan`).
- **The original `.mov` stays until the video is published** (the hook blocks deleting it or moving it to the trash). Your own test files: use `.mp4` or `.mkv`.
- **`plan.json` is generated.** Hand edits to it are lost on the next `--force` (the previous one goes to `plan.json.bak`). Every decision goes in `edit.json`.
- **A short hesitation inside a sentence stays whole** (craft rule, `src/vtk/pauses.py`): `cuts.py` doesn't cut a
  pause of up to 1.6 s that removes no words and doesn't end a sentence when the cut would leave a piece under 1.5 s
  or the face jumps visibly across it. The voice runs on there, so the cut only shows as a jump in the face ("E" |
  "eu fui pra Auschwitz."). Each one is under "Pauses kept" in `edit-plan.md`; one that still feels slow goes away
  with a `trim`, which always wins. A pause with a sound at speech level in it (a stutter or "ééé" the transcript
  missed) is never kept whole nor held by `"pause"`: the warning gives its time. Whatever of it is still heard (in a
  pause the style keeps, or the part its cut left) is under "Sound in kept pauses": the engine can't tell a stutter
  from a word Parakeet timed too short ("artísticos" ending in the "gap"), so it lists them and you decide.
- **A hard cut's kept tail ends before the mouth opens** (craft rule, `src/vtk/tails.py`, #11): the engine keeps a
  beat of silence after the last word before each cut, and the mouth can already move in it: getting ready for the
  next sentence after a long pause, or forming an "éé" a `trim` removed. Seen at the jump it reads as a word the edit
  swallowed. `cuts.py` measures the mouth there (MediaPipe) and ends the piece on the frame before it opens, never
  inside the voice; each one is under "Tails cut before the mouth opens" in `edit-plan.md`. On four videos it fired
  on 3 of 31 tails. The meter misreads a hand over the mouth, a pout and a face in profile, so only a mouth still
  open at the cut counts and a turned face is not measured: if a listed tail looks wrong on the preview, look at its
  frames before blaming the cut.
- **The opening decides whether the viewer stays** (a short, preset `"kind": "short"`: the Shorts feed autoplays it
  in place of the cover). `edit-plan.md`'s `Opening:` line gives the final time of the first word (counting `intro`,
  cuts and J-cuts; a warning above 0.5 s, for a short only) and the first ~2 s of captions. A long video gets the same
  line and the same reading at Review 1, without the 0.5 s warning: its intro matters for retention too, but no feed
  autoplays it. At Review 1, read that first second and say: any technical jargon or unexplained term in it, and
  whether it opens on a concrete symptom ("your export keeps failing at 99%") or a contrarian opinion, or on a
  preamble ("today I'm going to show you..."). **Point out, never rewrite** the author's script: the fix is theirs
  (a cut that starts later, `intro`, a retake, or leaving it as is).
- **Testing a hook (a short): one variable at a time.** Shorts have no A/B Test & Compare, so a hook is judged between
  videos: change one thing per video (hook on vs off, or one style against the other), never together with a new
  cover or a new opening, and compare "Viewed (vs. swiped away)" in Studio across videos of similar age. Record the
  result in `profile/<author>/brand.md` ("Hook": testing / decided / rejected).
- **A cut over the target length** (the `edit-plan.md` warning "N s long: above the T s target"; T is
  `"max_duration"` or, for a short, the default 60 s; a long video has a target only from `"max_duration"`): at
  Review 1, propose ranges to `cut`, each with its reason. For any video: one explanation per idea (a second example
  or a restatement is the first candidate). For a short also (the Shorts feed's): the tip or main point lands by
  ~15 s, and the video ends on the strongest line, not on a recap or a sign-off. **Propose, never rewrite** the
  author's text: they decide which ranges go, or keep the length.
- **YouTube's chapter rules** (craft rule, `src/vtk/chapters.py`): the first chapter starts at 0:00, there are at
  least 3, and each lasts 10 s or more of final video; with one broken YouTube shows no chapters at all. `cuts.py`
  checks them on the plan and refuses the whole list (a warning in `edit-plan.md`, the review falls back to one group):
  merge a short chapter into a neighbour, or move the first `"at"` to before the first word. `publish.py` checks them
  again on the final video and writes no timestamps for a refused list (a warning in `publish.md`). The numbers live
  in `presets/publish.json` (`limits.youtube.chapters`).
- **A recording the app cut off** (Instagram stories stop at 60 s) ends mid-sentence: `cut` the unfinished words,
  and say so at Review 1.
- **Trimming an "éé" Parakeet missed, right before a word:** Parakeet often starts that next word a few hundredths
  early, so `cuts.py` warns that the `trim` "cuts part of" it. Check the onset on the waveform or the lips (an "M"
  closes them) before moving the `trim`: the warning is often only the transcriber's early start.
- **Covers show on the channel tab, in search and on shelves**, not in the Shorts feed (it autoplays the opening), so
  they matter less than the opening. The channel's profile grid crops covers to 3:4: text and face stay in the
  central band (`safe`, y 240-1680 on 9:16). `thumb.py` checks every layout box against it and refuses a picture
  enlarged past `layouts.max_zoom` (a split strip in a big face box): use a taller `"face_region"` or another layout.
- **A long video's cover is the 16:9** (YouTube shows it in the feed, search and suggestions; it decides the click),
  and its face comes from the video's own 16:9 frame: the camera box of its layout, the whole frame on
  `camera-horizontal`, the picture-in-picture box on `youtube-horizontal` (480x270: a face layout that enlarges it
  past `layouts.max_zoom` is refused, and so is the default arrangement, which would enlarge it 2.67x: propose
  `screen_banner` there). `thumb.py`
  refuses two variants that draw the same 16:9 (Test & Compare learns nothing from twins) and any 16:9 over YouTube's
  thumbnail size or file-size limit (`presets/publish.json` `limits.youtube.thumbnail`; a busy frame compresses
  worse: pick another).
- **The cover uses the final render at 1080×1920**, and so does `face.py`: with `--name` both read `clean.mp4`, the
  final render's picture without the captions (the final `render.py --name` writes it; the same frames as
  `final.mp4`, so `face.json` and `covers.json` times hold for both), else `final.mp4`; never the preview. Any other
  `render.py --name` (a preview, another `--out`) deletes `clean.mp4`: run the final again before the covers.
  `thumb.py` refuses a `face.json` made on the other strip (its face positions point elsewhere): run `face.py` again.
- **The cover's face strip comes from the video's layout** (`layout.camera` in its `preset.json`, which `--name`
  reads), because a caption burned across the chin is no cover: never hand-patch the frames or `covers.json`. On `clean.mp4` it is the whole camera box. On `final.mp4` (a video rendered before `clean.mp4`) it
  stops above the captions when they sit on the camera (a full-width split), and a `bottom` cut in `face.py`'s
  warning means the captions sit on the face: run the final `render.py --name` again (cached clips: only the clean
  ones are encoded), not a hand-set `"face_region"`. A camera-only strip is cut around the face for the cover. The 9:16 face box takes the room the title leaves above the footer (`face.min_h`-`face.max_h` in `presets/thumbnail.json`), never taller than the strip at its width (no zoom), because the title is the hook and keeps its size first: a long title gives a smaller face, and the title shrinks only when the face would drop under `min_h`. A strip under `min_h` at that width is refused (no zoom): set a taller `"face_region"`. A per-video copy of the thumbnail preset without `min_h`/`max_h` (or with the old `y_min`) is refused: add them or inherit with `"base"`. A face
  the strip cuts (EDGE on `face_candidates.jpg`) ranks after every uncut one. `face.py` warns only when a candidate
  is cut or a large share of the face frames are (`EDGE_SHARE` in `face.py`); fewer is the author leaning out for
  a moment: a one-line note, nothing to do. On `clean.mp4` a warning means the layout doesn't match the video or the
  author leaned out often. When the layout is right for the render but its camera box still doesn't frame this
  video's face, set `"face_region": {"x", "y", "w", "h"}` (canvas pixels) in `thumb.json` and run `face.py` again:
  both read it there, it wins over `--layout` and the thumbnail preset's. One outside the canvas is refused, and so
  is one across the burned captions of `final.mp4` (render the final again for `clean.mp4`). `layout.camera` has
  only `y` and `h`: `render.py` draws the camera across the whole canvas width, so a preset with `layout.camera.x`
  or `w` is refused (render and the strip would ignore it, and the strip would hold what sits beside the camera).
- **The caption highlights the spoken word** using `"wt"` from `plan.json` (start of each word). It is generated by `cuts.py`; an old plan without `"wt"` or a `replace` that changes the word count still works, with the time estimated from word length (it can be slightly off: check it in the preview).
- **Where a caption breaks** (craft rule, `lang.break_cost`, same rule between captions and between the two lines
  of one): never right after a word that leans on the next one nor before one that leans on the previous
  (`short_words`, `break_before`, `binds_next`, `binds_prev` of `presets/fillers-<lang>.json`: "um limite | de
  memória", "alguma | coisa", "nada quando | a IA"); then as few captions as possible, so a long sentence may take
  one more; then after punctuation or before "e", "mas"..., and balance last. A line may hold one word ("ela" /
  "tem um limite de memória,") when every other break splits a phrase; a forbidden break left at Review 1 means
  no clean one fit the limits. A break still wrong at Review 1 in a common pattern: add the word to the list (it is
  language-wide, not one video's), not a `replace`.
- **A piece ends after the voice fades, not at the transcript's word end** (craft rule, `engine.voice_ends`):
  Parakeet ends a drawn or final vowel early ("é que(eee)", the last "organizado."), so `cuts.py` pushes each piece's
  end out while the sound stays near speech level, up to 0.6 s, never into the next word. A drawn vowel that still
  sounds chopped is next to a removed word (the cut can't enter it) or longer than 0.6 s (a sound that doesn't fade
  by then counts as a hum, not the word: the word ends where its level first dips, or at its end + 0.03 s): fix it
  with `keep`/`trim`.
- **A piece that starts right after a hand `cut` can keep the tail of the cut word** (Parakeet's word end comes before the sound fades: a "-o" was audible on the "fluxo-de-trabalho" video). When the author hears a leftover syllable, measure the level around the join (RMS in 20 ms windows) and add a `trim` up to the silence before the next kept word, leaving ~0.05 s before its onset.
- **Opening without speech (an entrance before the first word):** the engine drops everything before the first
  word. If `profile/<author>/recording.md` lists an entrance, look for it on every video. `"intro": t` in `edit.json` opens the video raw at `t`; leave ~0.3–0.4 s of empty frame before the
  author shows up *inside the camera crop* (with a tight crop they appear later than in the full frame).
- **Last words missing from the transcript:** Parakeet can drop the final words (on "grilling" it turned "eles ficam
  melhores" into "é que você ficou", ending 0.7 s early) and the last piece then cuts the speech. Measure the RMS
  after the last word; if there is speech, `"outro": t` ends the video there and `replace` fixes the caption.
- **Every time is the recording's picture time (pts), and the audio can start later than the picture** (the Mac's
  `.mov`: 0.08-0.10 s, `ffprobe -show_entries stream=codec_type,start_time`). The scripts decode the audio aligned
  (`src/vtk/clock.py`). When you measure the audio yourself (RMS windows, a stutter's onset, a `trim`'s edges), decode
  with `-af aresample=first_pts=0` or seek with `-ss`, never plain from sample 0: those times come out early by the
  offset and the trim eats the next word. A video transcribed before this (`transcript.json` without `"clock"`):
  `cuts.py` refuses it when the audio starts late; run `src/vtk/clock.py --name <name> --video RECORDING.mov` once. It
  moves the transcript and the `edit.json` times read off it or the audio (cut, keep, trim, jcut, lcut, pause, intro,
  outro), not zoom/blur (read off the picture) nor chapters (a YouTube timestamp is whole seconds), so `edit.json`, `transcript.txt` and `edit-plan.md` read the
  same times.
- **Camera-only recording:** the face moves as the author leans in and back. Measure `camera_crop` on frames from
  the whole video, not only the first ones, or the crop cuts the chin. `layout.py` centers the crop on the frame,
  not on the face: on a 3:4 or landscape recording, slide it sideways to the face. With a camera-only preset the
  camera crop must keep the canvas's shape, 9:16 or 16:9 (`render.py` refuses another shape: it would stretch), J/L-cuts move only the camera
  (`"both"` becomes `"camera"`, `"slide"` is skipped) and there is no `--panel`.
- **A jump cut inside a camera-full stretch reads as a glitch** (craft rule, `src/vtk/punch.py`): the face jumps
  in place. From level 2 `render.py` alternates the camera's scale between 1.0 and the preset's `"punch"` `"scale"`
  (1.15, grown from the eye line) at each join where the camera fills the canvas (a camera-only preset, the
  `"camera"` view), so the jump reads as an edit; each stretch opens at 1.0. A join that already hides the jump keeps
  the scale across it (one transition per join): a J/L-cut, a whoosh in `sfx.json`, a view change, the author's
  `"zoom"` (it wins, and its neighbours never take its scale, so its joins show the change). No change of framing
  into or out of a piece under 1 s: two changes that close read as a glitch of their own. A `"punch"` item on the
  author's zoom, outside a camera-full stretch or in a video with none is refused, the reason in `edit-plan.md`'s
  "Punch-in" and `render.py`'s lines. The vertical screen + camera layout and the pip get none: the camera is a box
  there. `render/punch.json` records the joins the render punched: `sfx.py check` and `postaudio.py` refuse a whoosh
  on one (one transition per join); render again, it leaves a join with a whoosh unchanged.
- **The `"camera"` view scales the camera window up to the whole canvas** (a 480x270 window is 4x on 1920x1080):
  check it on the preview, and if it looks soft keep that stretch on the pip. The crop must keep the canvas's shape
  there too (`render.py` refuses it, it would stretch).
- **A phone recording can be stored landscape with a rotation** (`.MOV`/`.mp4`): `layout.py` and `render.py` read
  it upright (ffprobe's rotation), so measure crops on upright frames (`ffmpeg -i REC -ss T -frames:v 1 f.png`
  rotates them for you).
- **A new cut technique (L-cut, a new transition...) gets a variant render watched by the author before it gets
  code:** `variants.py` renders one join N ways (hard cut, punch-in, J/L-cut lengths) and checks they have the same
  length. A join is judged on its ~6 s excerpt; a voice treatment still needs full previews.
- **The default voice chain brings up the noise of a noisy recording** (craft rule, `voice.py`): the 2:1
  compressor and the gain to -14 LUFS lift the quiet parts with the voice. Measured on a phone recording (noise
  -49 dBFS in the pauses, -16 LUFS): the compressor took the speech 6 dB down and the gain gives those 6 dB back to
  the pauses too, so the noise would end near -41 dBFS, not -47. By ear: the default chain sounded worse (more mic noise), and the near-neutral chain sounded
  like the raw recording, as did `chain off` (its 2-3 dB of peak limiting is inaudible). Gated recordings (a Mac's
  mic: digital silence in the pauses, about -90 dBFS) keep the default. With under 1 s of pauses to measure, the
  device decides: a phone (from the recording's metadata) gets the near-neutral chain at its own level, from that
  same one-phone A/B; on a phone with a better mic, listen and say so to the author.
- **A long video's captions are an `.srt`** (`src/vtk/srt.py`, craft rules): at most 2 lines of 42 characters, each
  cue 1-7 s on screen, none across a join unless a piece is too short to hold 1 s of its words. A cue that breaks
  one is listed under "Subtitles refused" in `edit-plan.md` (from level 2): fix it at Review 1 in `edit.json` (a
  `keep` that lengthens a tiny piece, a `replace` for a word over 42 characters), never the `.srt` by hand. Left
  unfixed, the final render writes no `.srt` (it says why) and `publish.py` refuses the video.
  `publish.py` lists it in `publish.md` and refuses a long video without one (from level 2), or with one older
  than `plan.json`.
  Burned in (`"burn_captions": true`), the horizontal presets draw one discreet line (`"style": "line"`) left of
  the camera box in the `pip` view, and centered across the canvas in the `camera` and `screen` views (craft rule:
  centered on what the viewer sees, never under the camera; `captions.for_view`): look at it on the preview.
- **Temporary files of yours:** `.mkv`/`.mp4`, never `.mov` (the guard blocks `rm` on any `.mov`).
- **Changed a toolkit script?** Run `.venv/bin/python -m unittest discover tests` before going on.
