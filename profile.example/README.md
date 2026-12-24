# Author profile (template)

`profile/<author>/` holds one author's **preferences**: choices that are right for them and could be wrong for
another author. It lives outside git, one folder per author (`<author>` a slug: lowercase letters, digits, `-`), so
one clone can edit videos for several people. This folder is its template: the same four files, each saying what goes
in it.

| File | Part |
|------|------|
| `voice.md` | voice treatment, and the mic and room facts behind it |
| `brand.md` | how the videos look and sound (with the optional `brand.json`, below) |
| `channel.md` | audience, tone, hashtags, calls to action |
| `recording.md` | setup and habits on camera, where files live |

The spoken language is not a preference: the toolkit supports Portuguese and English and detects it per video.

## Which profile a video uses

The video's `edit.json` `"author"` names it (the edit-video skill writes it on every video). Left out, the only
profile is used; with several, `"author"` is required.
`bin/py src/vtk/authors.py which --name <name>` prints the folder (and refuses an unknown or missing
author); `src/vtk/authors.py` is the only code that finds it.

## Creating it (a new author)

1. `bin/py src/vtk/authors.py new --author <slug>`: copies this folder, without this README, to
   `profile/<slug>/`. It refuses a folder that exists.
2. Ask the author only what the first video needs: where the recording is and where the finished files go, and who
   the channel is for. Write the answers in `recording.md` and `channel.md`.
3. Leave every other section empty. An empty section, or a missing file, means the toolkit's **default** applies.

**Done when** `profile/<slug>/` exists with those answers, before step 2 of the `edit-video` skill.

## An older clone's flat `profile/`

A clone from before several authors keeps its files straight in `profile/`. It keeps working as the only profile;
`which` says so. To move it into its author's folder, confirm the name with the author, then run
`bin/py src/vtk/authors.py migrate --author <slug>`. It moves every file into `profile/<slug>/` and deletes
none, refuses when that folder exists, points `brand.json`'s font paths at the new folder, and lists the lines that
still name an old `profile/...` path (in the profile's notes and the videos' `preset.json` LUTs): update them with the
author. A new author can only be added after the migration.

## Filling it over time

Sort every lesson with one test: would it still be true with a different author, voice, room and mic? Then it is a
**craft rule** and goes in the skill's gotchas (a topic with its own file, like `edit-video/voice.md`, keeps them
there). Otherwise it is a preference and goes here, in the file and section
it belongs to, the moment the author decides it (usually at a review checkpoint):

```md
- **<what>**: <the choice, with the values to reuse>. <decided | testing | rejected>, <YYYY-MM-DD>, video "<name>".
  <the author's reason, in their words when they gave one>
```

- **decided**: apply it on every video.
- **testing**: apply it and offer the comparison again until the author decides.
- **rejected**: the author heard it and turned it down. Keep it, so it is never proposed again (a rejected hashtag
  is on the never-use list that `publish.py` enforces).

For a set of options the agent picks from per video (the illustration styles, the palettes), `decided` means **in the pool**, not
used every time: one pool entry listing every approved option, updated when the pool changes, and one `rejected`
entry per option turned down (a palette, a whole style, or one style + variant):

```md
- **Style pool**: cards, whiteboard (`white`, `black`). decided, <YYYY-MM-DD>, video "<name>".
- **kinetic `stack`**. rejected, <YYYY-MM-DD>, video "<name>". <the author's reason>
- **Palette pool**: <name>, <name>. decided, <YYYY-MM-DD>, video "<name>".
- **Palette `<name>`**. rejected, <YYYY-MM-DD>, video "<name>". <the author's reason>
```

An option with no entry was never rated: the agent may propose it, flagged as new.

A **setup fact** (measured or observed, not chosen: levels, framing, where a window sits) has no status, only when
it was seen: `seen <YYYY-MM-DD>, video "<name>"`.

## Brand file (optional)

`profile/<author>/brand.json` holds the values of the illustrations' brand slots (colors and fonts) and the whiteboard's
own board color. It is **partial**: only the slots that differ from `presets/illustration/brand.json`, merged over
it slot by slot; an unknown slot is an error. No file means the default applies. The author's font files go in
`profile/<author>/fonts/` (its `file` paths name that folder). This template has no `brand.json` on purpose: a copy
would freeze today's default into the profile. The `branding` skill writes it with the author.

## Palettes (optional)

`profile/<author>/palettes/<name>.json` is a palette of the author's own: the background (`ground`) and the seven color
slots, all of them (`accent_text` is optional), picked per video by its name in `edit.json` (`"palette"`), like the ones in `presets/palettes/`
(`src/vtk/palette.py`). The `branding` skill writes it with the author. Which palettes they like, shipped or their own:
`brand.md`, "Look", as a pool (above).
