# Shorts from a long video

Read this when Shorts are to come out of an edited long video, or to resume a video whose `edit.json` has `"derived"`.
A **derived Short** is one stretch of the long video as a video of its own (`videos/<long>-short-<n>/`): same
recording, transcript and approved cuts, vertical. `SKILL.md` stays the flow; this file is what comes before its step 4
and what differs from there on. What `src/vtk/derive.py` carries, writes and refuses: its docstring.

`<long>` is the long video's `--name`, `<short>` the Short's (`<long>-short-1`, ...).

## When

- The author asks, or the long video is finished (step 8): then offer it **once**, in one line. Never make one unasked.
- **Every chapter the stretch touches is approved as it is now** (`derive.py` refuses the others): review it first
  (`long-form.md`, step 4). A long video without chapters gets a warning, not a refusal: derive only if the author
  approved its whole plan at Review 1.

## 1. Candidates

`derive.py --name <long>` lists every kept sentence with the times to cut at and its final length. Read it all, then
pick stretches a viewer who never saw the long video would follow to the end. Each one:

- holds **one idea with its payoff inside** (the problem and its fix, the claim and its proof), not a setup for later;
- **opens on a strong sentence**: a concrete symptom or a contrarian claim, not a preamble, a greeting or "so, next"
  (why: "The opening decides..." in `SKILL.md`'s Gotchas). The strong sentence often comes second: start there;
- **leans on nothing outside it**: no "as I said", no "this one here", no pronoun whose noun came before the range;
- **makes sense with the screen it will have**: when the words need a part of the screen the vertical crop can't show
  readably (step 2), it is not a candidate;
- **ends on its strongest line**, before the recap or the bridge to the next topic.

Run `derive.py --name <long> --from A --to B` on each before proposing it: fix what it refuses, and drop one that only
works with a sentence it can't start or end on. One stretch only: a Short can skip a sentence (its own `cut`), not
join two far-apart moments. Over the length target, propose it only with the sentences you would cut.

👀 **The author picks.** Show the few good ones, best first; fewer good ones beat many, and when none stands alone, say
so and why instead of filling the list. For each: its first line quoted, its final length, its chapter, the idea in one
sentence, why it works, and its weak point (a soft ending, a screen hard to read, a term nobody explains). Ask only
which ones: the author, the language and the edit level come from the long video. One exception: when that level
leaves out something a Short needs (`levels.py --name <long>`: captions, for a feed watched muted; the hook, the sound
effects, the cover), propose a higher one for the Shorts (`"level"` in each Short's `edit.json`).
**Done when** the author has picked, or wants none.

## 2. Create and frame

`derive.py --name <long> --from A --to B --create` for each pick (the bounds as checked), then look at frames of the
recording inside that range, never of another part: the camera and the screen may have changed since.

- **The stack or the camera alone** (a screen + camera long video). The stack (the default: camera on top, screen under
  it) when the words are about what the screen shows. `--camera-only` when the screen adds nothing there: the
  stretches where the long video has a `"camera"` shot are the first to consider. A camera-only long video gives
  camera-only Shorts.
- **The notes' factor** is canvas pixels per recording pixel: above 1 the crop is enlarged, and softer the higher it
  is. A small camera window filling the whole canvas is where it gets high: compare both layouts' notes (the check
  prints them with and without `--camera-only`), and judge the softness on a frame cropped and scaled to the canvas,
  never on the preview, which is itself reduced. Too soft: the stack.
- **The crops are a starting place.** In `videos/<short>/preset.json` move `x`/`y` (same size): `slide_crop` onto what
  the words talk about. A camera-only `camera_crop` is already placed on the face measured across the range; the note
  gives the times where its edge still cuts the face: look at those, the range's first frame above all (the feed's
  opening image). "A taller crop is possible", with its place: looser and sharper than the long video's own crop allows,
  but it shows what that crop left out: propose it when the face is tight, and ask the author.
- **"WARNING: the recording's camera window shows in it":** no clear part of the screen is big enough, so the face would
  be there twice. Take `--camera-only`; if that is too soft and the words need the screen, tell the author and
  propose another candidate.

**Done when** you looked at frames from the start, middle and end of the range in the crops chosen.

## 3. Cuts and Review 1

Run the `cuts.py` command `derive.py` printed. No automatic cut runs: `edit-plan.md` counts the cuts the long video
brings and lists only what the Short itself removes, so there is nothing to approve again. Before showing it, add what
any short gets from the author's profile (`SKILL.md`, step 4: max duration, hook, J/L-cuts).

👀 **Review 1, short:**
- **The opening:** the `Opening:` line, read as for any short.
- **The caption text**, whole: it is broken again for 9:16. Check the first caption most: a `replace` made for the
  middle of a sentence can now open the video in lowercase (fix it in the Short's own `replace`).
- **What to tighten**, over the length target (how to choose: "A cut over the target length" in `SKILL.md`'s Gotchas):
  whole sentences for the Short's own `cut`, whose silences go with them, or a `trim`. The long video keeps them.
- **Hook and sound effects**, as for a short. The long video's `sfx.json` and illustration don't come along: their
  times are its own.

The Short keeps the long video's `"palette"`, or none when that has none, so the two match: don't add one or ask at
Review 2. Another only when the author asks for it.

After approval, `meta.json` (skill `publish-video`, "Derived Short").

## 4. From the preview to publish.md

`SKILL.md`'s steps 5 to 8 with `--name <short>` and the long video's recording, their reviews included. What is already
settled: the opening questions, step 2's `layout.py`, and step 3: the transcript and the voice chain came along
(`levels.py` still lists `voice.py`; run it only when the long video's level skipped it and the Short's doesn't).

**The long video goes up first:** the Short's Related video points to it (`publish.md`, "From the long video"), so
finish and deliver its `publish.md` before the Shorts'.

## Changing the range, or bringing something back

- **Another range:** `derive.py --name <long> --from A --to B --create --n N --force`. What
  changed in the long video follows; the Short's own decisions stay, and are printed: read each against the new range (a
  hook that quotes a sentence no longer there). Its `preset.json` stays as it is, so look at frames of the new range in
  its crops. Then `cuts.py` with `--force`, Review 1 for what changed, and everything made from the old cut again: the
  effects' times (from `sfx.py marks --name <short>`: `check` can't tell a time that moved), `meta.json`, and steps 5
  to 8.
- **From the stack to the camera alone, or back:** move the Short's `preset.json` away and run that `derive.py`
  command again, with or without `--camera-only`. A look the Short set there itself (`camera_filter`) goes with it: put
  it back.
- **Something the long video cut:** it comes back there, not in the Short (`keep` is refused on it). Change the long
  video's `edit.json`, run its `cuts.py --force`, have that chapter approved again, then derive again as above. Tell the
  author first: the long video changes too, so its final render is made again, and one already published no longer
  matches its folder.
- **A change made in the long video later** (a cut, a `replace`, a blur) does not reach the Short until it is derived again.
