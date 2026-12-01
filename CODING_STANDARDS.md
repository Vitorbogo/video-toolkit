# Coding standards

Read by the **reviewer** of a change, not the implementer. It holds only judgement calls a reviewer has to make
by reading the diff; anything a script or test can check gets that check instead of a rule here (one exception
for now: rule 3's presence check, until #35). Terms (preference, craft rule, default, author profile):
`GLOSSARY.md`.

Each rule ends with what to look for in a diff.

## 1. Code holds the default; the author's choice comes from `profile/`

The code holds the **default**. A **preference** lives in `profile/`: the skill reads it there and writes it into
`edit.json` (or the preset), and the code only reads those. The code never reads `profile/` and never bakes one
author's choice into a constant, a default argument or an `else` branch.

**Look for:** a constant, default value or `else` branch that picks between options an author could reasonably
want differently (which area waits, which effect, which look). Ask: "would a different author pick the other
one?" If yes, it is a preference, and the code's default must be the neutral one:
- the option a craft rule backs, with that rule named in the docstring; or, when no craft rule picks one,
- the option that leaves the video as it would be without the feature (like the voice left untouched).

Any other choice must arrive through `edit.json`. Also check that the skill says which `profile/` file it reads
and what it writes into `edit.json`.

*Example (PR #9):* `jcut.py` first picked the J-cut area `"both"` (camera and slide both wait) and its docstring
called it "the author's preference, profile/brand.md": an author's choice hard-coded, with nothing carrying
another author's choice. The fix: `"both"` stays as the default because a craft rule backs it (a J-cut in its
plain form holds the whole picture back), and an author who prefers another area has it in `profile/brand.md`,
which the skill writes into each `"jcut"` item.

## 2. A rule the code can verify is a refusal, not a warning

When the code can tell that a requested decision breaks a craft rule (a join not at a sentence end, two J-cuts
too close), it refuses that decision: skips it or shortens it to the limit, and writes the reason into
`edit-plan.md` (or the tool's report) where the author reviews it. A warning that lets the broken decision
through is only for something the author explicitly asked for: they saw the refusal at review and asked to keep
the decision anyway. A plain request (a `[t]` in `"jcut"`) is not that.

**Look for:** a warning printed or appended while the offending decision still reaches `plan.json` or the render.
Ask: "is this rule checkable from the data we have?" If yes, it must refuse, even when the check is a heuristic
(a sentence end read from punctuation), and the reason must show up in the file the author reviews, not only on
stdout.

*Example (PR #9):* a J-cut at a join that does not end a sentence only warned and was still applied; it is now
skipped. Two J-cuts closer than the spacing rule, and a J-cut on a join where the zoom also changes, still only
warn: #34.

## 3. A new `edit.json` key is documented in two places

The agent learns `edit.json`'s keys from the docs, not the code. A new key (or a new form of an existing one) goes in:

- the `src/vtk/cuts.py` docstring, with its format and what it does;
- the `edit-video` skill (`.claude/skills/edit-video/SKILL.md`): step 4's key list, or the gotcha that says when
  to use it.

**Look for:** that both places say *when* to use the key, not only its format. Until #35 adds a test, also check
by hand that a new key read in `cuts.py` (through `edit` or the merged `spec`: `spec.get("cut")`, `spec["intro"]`,
`"outro" in spec`) has a line in both files.
