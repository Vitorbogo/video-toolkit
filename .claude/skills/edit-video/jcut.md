# J-cuts and L-cuts (split edits)

## J-cut

At a join, the next piece's voice starts before its picture; the picture of the piece before runs on into footage
the cut removed. Sound never moves; only the picture edit point does (`src/vtk/jcut.py`, `"j"` in `plan.json`).

Craft rules, true for any author:

- Only over a removed **silence** at a sentence end. Over a removed filler or retake the borrowed footage shows the
  mouth forming other words, which reads as a dubbing error. `cuts.py` refuses those joins.
- **Silence in the audio is not a closed mouth.** On the first test, 4 of 6 "silent" joins had the mouth opening
  before the next word (getting ready to speak). `cuts.py` measures the mouth (MediaPipe) and caps the lead there;
  without MediaPipe a camera J-cut is refused. A frame where no face is found (turned away, in profile) is not a
  closed mouth: the lead stops before it too ("face not found" in `edit-plan.md`). Nor is a face turned 15 degrees
  or more ("face turned"): in three-quarter view the meter reads an open mouth as closed (#15: teste2 1:16 opened to
  breathe and scored under 0.07, so a candidate would have shown it under the next voice). The meter errs on the safe
  side: a hand over the mouth or a pout can read as open (#11 found 4 such frames in 31 kept tails), so a J-cut
  refused for "mouth opens" may be fine. Look at the frames before asking for a shorter one.
- **Length is measured as voice-before-picture, from the next piece's first word**, not from the cut: the engine
  already leaves a beat of silence there, so a lead measured from the cut is mostly silence and looks like a hard
  cut. Pick it per join: ~0.25 s at a normal sentence end (continuity without calling attention), ~0.6 s only at a
  topic change (`cuts.py` uses a 3 s speech gap, like the engine's long_gap) and only when the mouth stays closed
  for all of it; otherwise fall back to 0.25 s; under 0.2 s skip the join (no frozen frame). `cuts.py` makes this
  choice when `"jcut"` gives only `[t]`; a length in `edit.json` overrides it.
- **When the slide changes at the join and the next words point at the screen** ("olha", "look"), the screen must
  change with the voice: only the camera waits (`"camera"`). `cuts.py` picks that from `pointing_words` in
  `presets/fillers-<lang>.json`.
- **Not too often:** at most one J-cut or L-cut every ~10 s of final video, or the device shows. Candidates keep
  that spacing, the join with the most closed-mouth footage winning (the safest); of two asked for closer together, `cuts.py` skips the later one in the video (reason in
  `edit-plan.md`). To keep the later one, drop the earlier from `edit.json`.
- One transition per join: a J-cut takes no whoosh or zoom punch-in on the same join (one check,
  `src/vtk/transitions.py`: `cuts.py` skips a J-cut where the zoom changes, reason in `edit-plan.md`; `sfx.py
  check --plan` and `postaudio.py --sfx` refuse the whoosh, so a J-cut added after the effects were approved
  is caught at the audio step: move or drop that whoosh in `sfx.json`). A join that doesn't end a sentence is skipped.
- Approve J-cuts on the preview, never from `edit-plan.md`: nobody can judge one from a table.

## L-cut

The J-cut's mirror (`"lcut"`; `"j"` with a negative lead): the next piece's picture comes in while the previous
piece's last words still play, showing raw footage from before the next piece. The J-cut's rules hold, on that
footage. Use it where the next picture should land before its voice (a new slide the closing words lead into); it
is not yet watched by an author on a real video, so judge the first ones carefully on the preview. The mouth usually
opens right before the next word, just where the borrowed footage must end, so `cuts.py` often refuses an L-cut or
keeps it short: that is correct, don't force it. A join takes a J-cut or an L-cut, not both: asked for both,
`cuts.py` applies neither (reason in `edit-plan.md`); ask the author which one stays and keep only that one in
`edit.json`.
