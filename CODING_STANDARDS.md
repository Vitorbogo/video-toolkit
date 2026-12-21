# Coding standards

Read by the **reviewer** of a change, not the implementer. It holds only judgement calls a reviewer has to make
by reading the diff; anything a script or test can check gets that check instead of a rule here. Terms
(preference, craft rule, default, author profile): `GLOSSARY.md`.

Each rule has a **Look for**: what to check in a diff.

## 1. Code holds the default; the author's choice comes from `profile/`

The code holds the **default**. A **preference** lives in `profile/`: the skill reads it there and writes it into
`edit.json`, and the code reads the choice only from `edit.json`. The code never reads `profile/` and never bakes
one author's choice into a constant, a default argument or an `else` branch.

**Look for:** a constant, default value or `else` branch that picks between options (which area waits, which
effect, which look). Ask: "does a craft rule decide this?"
- Yes: the code holds that option, and the rule is in the docstring's list of craft rules (and the skill's
  gotchas), with its reason. A rule written only next to the default, to justify it, does not count.
- No: it is a preference, and the code's default is the neutral one, said as such in the docstring: for *whether*
  to do something, off (the video as it would be without the feature, like the voice left untouched); for *how*,
  the feature's plain form (what the term means anywhere, not one author's variant). Any other choice arrives
  through `edit.json`.

Also check that the skill says which `profile/` file it reads (the `edit.json` key it writes falls under rule 3).

*Example (PR #9):* `jcut.py` first picked the J-cut area `"both"` (camera and slide both wait) and its docstring
called it "the author's preference, profile/brand.md": an author's choice hard-coded, with nothing carrying
another author's choice. No craft rule picks an area, so the fix keeps `"both"` as the neutral default because it
is the J-cut's plain form (the whole picture waits), says so in the docstring, and an author who prefers another
area has it in `profile/brand.md`, which the skill writes into each `"jcut"` item.

## 2. A rule the code can verify is a refusal, not a warning

When the code can tell that a requested decision breaks a craft rule (a J-cut at a join that does not end a
sentence), it refuses that decision: skips it or shortens it to the limit, and writes the reason into
`edit-plan.md` (or the tool's report) where the author reviews it. A warning that lets the broken decision
through is only for an explicit override: an `edit.json` key the author sets after seeing the refusal at review,
documented like any key (rule 3). No such key exists today, so today every checkable rule refuses. A plain
request (a `[t]` in `"jcut"`) is not an override.

**Look for:** a warning printed or appended while the offending decision still reaches `plan.json` or the render.
Ask: "is this rule checkable from the data we have?" If yes, it must refuse, even when the check is a heuristic
(a sentence end read from punctuation), and the reason must show up in the file the author reviews, not only on
stdout.

*Example (PR #9):* a J-cut at a join that does not end a sentence only warned and was still applied; it is now
skipped. A J-cut on a join where the zoom also changes is skipped too (#12), and so is the later of two J/L-cuts
closer than the spacing rule allows (#34).

## 3. A new `edit.json` key is documented in two places

The agent learns `edit.json`'s keys from the docs, not the code. A new key (or a new form of an existing one) goes in:

- the `src/vtk/cuts.py` docstring, with its format and what it does;
- the `edit-video` skill (`.claude/skills/edit-video/SKILL.md`, or `long-form.md` beside it for a key only a long
  video uses): the step or gotcha that says when to use it (step 4's key list only names it).

**Look for:** that each new key has a real line in both files, saying *when* to use it, not only a mention. That
the key is named in both is `tests/test_edit_keys.py`'s job: it fails when `cuts.py` or the engine reads a key
missing from `cuts.EDIT_KEYS`, or when a key there is not named (in quotes or backticks) in either file. It sees
`spec.get("k"`, `spec["k"]` and `"k" in spec` (or `edit.`); a key read another way (through another variable, a
name built at run time) escapes it: add it to `EDIT_KEYS` by hand.
