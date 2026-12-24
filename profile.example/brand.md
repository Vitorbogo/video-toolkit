# Brand

Default: the look in `presets/` and the illustration brand in `presets/illustration/brand.json`.

## Look

<!-- Colors, fonts, caption style, camera filter: say whether the author keeps the default or what they changed. The palette
     pool (one `decided` entry listing the ones they like, which the skill picks from for each video's edit.json
     "palette") and one `rejected` entry per palette turned down; format in profile.example/README.md; none = the
     skill asks at the next preview, unless brand.json or a preset named here sets the colors. Long videos: captions
     burned in or only the .srt (the default). -->

## Illustrations

<!-- The style pool (one `decided` entry listing the approved styles) and one `rejected` entry per style or
     style + variant turned down; format in profile.example/README.md. Colors and fonts that differ from the
     default go in the optional profile/<author>/brand.json (partial, over presets/illustration/brand.json). The `branding`
     skill fills both. -->

## Cuts

<!-- How joins between pieces are made: hard cuts only (the default), or J-cuts too (the next piece's voice before
     its picture) and/or L-cuts (the next piece's picture under the last words of the one before), and on
     screen+camera videos whether the camera, the slide or both move. Whether to hold pauses on purpose (silence as
     content: a beat after a question or before a reveal, edit.json "pause"), and how often; left out = none. The
     pace, if not the default: a tighter or looser cut (edit.json "style" "tight" / "podcast", or "pauses"
     {"max": s}); left out = the default style. The max length of a short in seconds (the skill writes it into a
     short's edit.json "max_duration"; cuts.py warns above it); left out = 60 s. A long video takes no max length
     from here: only one the author asks for that video. -->

## Hook

<!-- The on-screen text over the opening (edit.json "hook"): whether the author uses it and which style ("boxed"
     or "quote"), with its status: testing (which videos, which variable), decided or rejected. Left out = no hook
     (the default). Colors and font come from the brand (profile/<author>/brand.json). -->

## Sound effects

<!-- Which sounds of the catalog the author approved or rejected, and how much they like effects at all. -->

## Covers

<!-- What the author wants on covers: text style, face framing, variants they keep picking. -->
<!-- Default layout: (none = the default arrangement | reaction | screen_banner | boxed): the agent writes it as
     "layout" in thumb.json. Default expression: (neutral | reaction): "expression" in thumb.json (otherwise the
     layout's). -->

## Level

<!-- The edit level the author usually wants (1 to 4: `src/vtk/levels.py` lists them), if any: the
     agent proposes it when it asks at the start of each video and writes the answer as "level" in edit.json. Left
     out = the agent asks with no proposal. -->
