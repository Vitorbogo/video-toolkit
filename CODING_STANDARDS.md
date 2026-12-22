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
missing from `cuts.EDIT_KEYS`, when a key there is not named (in quotes or backticks) in either file, or when step
4's key list and `EDIT_KEYS` differ. It sees `spec.get("k"`, `spec["k"]` and `"k" in spec` (or `edit.`); a key read
another way (through another variable, a name built at run time) escapes it: add it to `EDIT_KEYS` by hand.

## 4. A test checks against reality, not against itself

A green test is worth what its fixture and its expected value are worth.

- The fixture has the shape of real input: what a real recording, transcript or plan can be, taken from what the
  toolkit ships (a preset, a language preset) and scaled down when the test needs it small. Never a shape no real
  input has.
- The expected value comes from somewhere the code under test didn't compute: a number worked out by hand, a
  property of the output (pixels, durations, samples, a file read back), or an independent source. A test that
  re-runs the code's own arithmetic passes whatever that arithmetic does.

**Look for:**
- a fixture built for the code's convenience. Ask: "could a real recording give this?";
- an expected value produced by calling the function under test, or a function it calls: `assertEqual(f(x), f(x))`
  in disguise;
- a new or changed test that pins a behaviour the PR's review calls a bug. The fix changes the test too, and the
  test says why the old value was wrong.

*Examples:* #123's `Views` fixture used a `slide_crop` that left the camera window out, which no screen + camera
recording does: the suite was green while the shipped `youtube-horizontal` geometry rendered the camera inside the
"screen" view. In #127, `tests/test_punch.py` asserted that the joins next to the author's zoom kept the scale even
when the framing didn't change: the test enshrined the blocker. In #129, `test_e2e_long.py` compared `publish.md`'s
chapter lines with `chapters.stamps()`, the function `publish.py` calls, so they could not fail; the fix reads each
time back against the `.srt` cue of the chapter's first words and `render/views.json`.

## 5. A skill points to the table the code owns; it does not copy it

The code owns what it reads: a table, a list, a limit, a preset value. A skill or the README says *when* to use it
and *why*, and for *what* names the command that prints it (`levels.py --name <name>`) or the file that holds it
(`presets/publish.json`, the `cuts.py` docstring). A copy is right the day it is written and silently wrong the
first time the code changes. The same holds for what a value means: one place explains it, the others point there.

**Look for:** a skill or README paragraph that restates a table, a list or a threshold the code owns (the edit
levels, platform limits, `EDIT_KEYS`, a preset's sizes or targets), or explains a value in its own words beside the
code's explanation. Ask: "if the code changes this, what fails?"
- Nothing: replace the copy with the pointer and keep the skill to *when* and *why*.
- A test, failing when the two differ in either direction (the copy names something the code lacks, or the code has
  something the copy leaves out): the copy may stay. Step 4's key list and `cuts.EDIT_KEYS`
  (`tests/test_edit_keys.py`), the sound-effects table and `sfx.CATALOG` (`tests/test_sfx.py`), and the HyperFrames
  version in the skills' commands and `illustration.HF` (`tests/test_skill_commands.py`) are kept that way. A test
  that checks one direction only does not count. A different check, not this one: `tests/test_skill_commands.py`
  makes every flag the docs cite an option of its script (or, for a flag alone, of the command named before it), and
  every edit.json example one `cuts.py` accepts. It catches a wrong flag or example, not a missing one, so it does not
  make a copied option list fine.

*Examples:* in #118, `edit-video/SKILL.md` copied the step-to-level table of `src/vtk/levels.py` by hand, though #102
said the two must never disagree, and the next ticket (the punch-in at level 2) would have made them disagree. The
skill now runs `levels.py` and shows its lines. In #127, what a punch item's `"scale"` means was described three
ways (the skill, the `cuts.py` docstring, a `punch.py` message), and all three were wrong.

## 6. A comment carries facts the code can't

A **fact** is what a comment or docstring states that the code cannot: `# increment the counter` over `n += 1`
carries none; `# lavfi's aac pads 1024 samples, so the count is off by one frame` carries one. With none, remove it;
with roughly one per line, keep it at any length; with far fewer than its lines, rewrite it to about one line per
fact, every fact carried across and nothing added. Length never decides, and a close count keeps. Never dropped:
version-specific behaviour and workarounds (ffmpeg, OpenCV, Pillow, macOS), non-obvious reasons, issue and PR
references, intent and trade-offs, and the craft rules and formats a docstring documents (rule 1; some tests read
them). A module docstring is the tool's help text: trim its padding only.

**Look for:** a new or changed comment that restates the line below it, narrates the obvious, is a banner, or pads
one fact over several lines; a rewrite that lost one of the facts above, or states something nobody checked.
