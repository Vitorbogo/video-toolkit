---
name: publish-video
description: 'Writes the titles, description, TikTok caption, hashtags and cover recommendation of a video-toolkit video (videos/<name>/meta.json), in the video''s spoken language, and generates publish.md. Use when a video''s plan.json has been reviewed, when the final video/covers are generated, or when the user asks for a title, description, hashtags or "everything to post", and when the author pastes a published video''s numbers (PT: título, descrição, legenda, hashtags, publicar, "tudo para postar", visualizações, retenção).'
---

# Publishing metadata

Goal: the author reaches the end of the edit and only copies and pastes. No researching platform rules again.

`profile/<author>/` below is the video's author's folder: `bin/py src/vtk/authors.py which --name <name>`.

## When
- **Write `meta.json` right after reviewing `plan.json` with the author** (the `cuts.py` draft doesn't have the fixed captions yet; after the review the content is fresh). Don't wait for the render.
  The cover doesn't exist yet at that point (`thumb.json` depends on the final video): write `"cover": {"variant": "A", "reason": "PROVISIONAL: ..."}`.
- **After `thumb.py`**, look at the covers in `videos/<name>/covers/`, pick the `thumb.json` variant and rewrite `cover` (without "PROVISIONAL").
- **Run `publish.py` after `postaudio.py` and `thumb.py`**, with the final mp4. Covers are read from `videos/<name>/covers/` (or `publish.py --covers`).
- **A video at an edit level where `publish.md` is optional** (`levels.py --name <name>` says so): the author answered whether they want it at edit-video's opening questions (not asked yet: ask before writing `meta.json`); if they declined, write no `meta.json` and run nothing here.
- **A video whose edit level makes no cover** (`levels.py --name <name>` shows the cover as skipped): leave `"cover"` out of `meta.json` and run `publish.py` after `postaudio.py`. It says `publish: cover: skipped: ...`, checks no `thumb.json` or covers, and `publish.md` has no cover section (a `"cover"` left in `meta.json` is ignored with a warning: remove it).

```bash
bin/py src/vtk/publish.py --name <name>   # reads videos/<name>/final.mp4 (after postaudio.py); another file: --video
```
On `ERROR` it names each problem and generates nothing: fix `meta.json` and run again. A short (preset `"kind": "short"`) longer than a Short can be is a warning (YouTube makes it a regular vertical video); a long video is not checked. A long video's `"chapters"` (`edit.json`) go into the YouTube description by themselves, as `0:00 Title` lines between your text and the hashtags, at each chapter's start in the final video; a list YouTube's rules refuse gets none (a warning says why), and so does a long video without chapters. Don't edit `publish.md` by hand (it is regenerated). The limits live in `presets/publish.json`, not here.

## Format of `videos/<name>/meta.json`
```json
{
  "titles": ["recommended", "alternative 1", "alternative 2"],
  "description": "text without hashtags",
  "tiktok_caption": "text without hashtags",
  "hashtags": { "tiktok": ["#Broad", "#OnTopic"], "youtube": ["#Broad", "#OnTopic"] },
  "hashtags_reason": "1 sentence",
  "cover": { "variant": "A", "reason": "1 sentence", "compare": ["A", "B", "C"] },
  "lang": "en",
  "youtube_tags": ["optional"],
  "pinned_comment": "optional",
  "notes": "optional",
  "never_use_hashtags": ["#optional"],
  "series": { "name": "optional: playlist name", "part": 2, "of": 3, "previous": "part 1's video folder", "days": [1, 2] }
}
```

## Content rules
- **Language:** the video's spoken language (the `"lang"` set in `edit.json`, else the one in `videos/<name>/transcript.json`, else detected from its words, the same order as `cuts.py`), whatever language the author talks to you in. Put it in the optional `"lang"` (`"pt"`, `"en"`); `publish.md` shows it in the header.
- **Source of truth:** what the video actually says (`plan.json`/captions) and the source material, if the author points to one (`profile/<author>/channel.md`). Don't promise what the video doesn't deliver.
- **Audience:** follow the video's content. The default is the broadest audience the topic serves; the channel's default audience, if any, is in `profile/<author>/channel.md`. A **niche** video (a specific audience or field) only when the content only serves that audience or the author says so. Niche source material doesn't make the video niche: an example from one field in a video on a general topic is an example, not the audience. Say in `hashtags_reason` which audience you assumed.
- **Tone:** the one in `profile/<author>/channel.md`; without one, an experienced colleague talking to a colleague. Always: no condescension, no shouted CAPITALS, no promise of results (financial, professional or other).
- **Title:** the concrete promise in the part the feed shows (`title_visible_feed` in `presets/publish.json`; `publish.py` warns past it). Give 3 options, the recommended one first, one per pattern where the video fits it:
  1. `comparison`: a direct comparison or capability test ("Which Phone Takes Better Night Photos?");
  2. `warning`: a counterintuitive warning, "the truth about" ("The Truth About Standing Desks");
  3. `release`: the exact name of a new release + its practical change ("Python 3.14: Faster Startup, Fewer Imports").
  Skip a pattern the content doesn't fit (write another option instead): never force one into bait the video doesn't deliver. No `<` or `>` (YouTube rejects them).
- **Long video title** (preset `"kind": "long"`): found by search and browse, not swiped to, so it is more searchable and less hook-driven: the words a viewer would type come first (the task, tool or question: "How to Write a Service Contract in Google Docs"), then the outcome. The concrete promise still fits the part the feed shows. Besides the three patterns above, a fourth: 4. `search`: the search, a how-to or the question itself.
- **Title vs recording:** before writing `meta.json`, check each title against the captions (`plan.json`) or `transcript.json` (a derived Short: `plan.json` only, see below): every claim and every name in it is said in the video. One that isn't: rewrite the title, don't keep it.
- **Long video, no TikTok** (preset `"kind": "long"`): leave `"tiktok_caption"` and `"hashtags"."tiktok"` out of `meta.json`. A long video is not posted to TikTok: `publish.md` has no TikTok section, and either field left in is ignored with a warning (remove it).
- **Description and caption:** the hook fits in what shows before "more" (`description_visible`, `caption_visible` in `presets/publish.json`; `publish.md` shows that excerpt). Then: 1 to 2 sentences on what the viewer takes from the video and a call to the next step (next video, related material). No made-up links: if there is no real link, don't add one.
- **Long video description:** the part before "more" says what the video teaches in the words people search (search shows them); then 2 to 4 sentences covering the topics in the order of the chapters. Never write timestamps: `publish.py` adds the chapters and refuses a timestamp line in `description`.
- **Hashtags:** by default as many per platform as `presets/publish.json` `hashtags` recommends (a long video: YouTube only): one broad on the topic + the rest specific to the video's content, in the video's language. An audience hashtag (e.g. `#<Topic>For<Profession>`) only on a niche video. Use the hashtags `profile/<author>/channel.md` marks as decided. For the rest, propose them, mark them as a proposal in `hashtags_reason`, and treat each video's earlier choices as proposals too. CamelCase (`#VideoEditing`, `#EdicaoDeVideo`), but the platform reads a hashtag in lowercase, no spaces: before proposing one, read it that way and look for an accidental word across the joins (`#UsarIA` is `#usaria`, another word and another page). `publish.md` lists each in that form. Never propose one `profile/<author>/channel.md` lists as never-use, and copy that list into `meta.json` `"never_use_hashtags"` (`publish.py` refuses a match, in any case; no list = no check). YouTube's first ones may show above the title (not confirmed on Shorts): the most important go first. No generic "reach" hashtag by default. Going outside that range only with a justification in `hashtags_reason` (`publish.py` warns).
- **Pinned comment:** ends with a yes/no question (one tap to answer; `publish.py` warns otherwise). In a series, it points to the next part once that part is up.
- **Series** (a topic recorded as several parts): add `"series"`; `publish.md` gets the posting order, the Related video step (a short's only), the playlist and the next part. `previous` is part N-1's `videos/<name>` folder. Default cadence one part every 1 to 2 days, never two the same day; a different one in `profile/<author>/channel.md` ("Series") goes into `"days"`. Before writing part 1's `meta.json`, check its captions (`plan.json`) or `transcript.json` (a derived Short: `plan.json` only): part 1 delivers something complete without the rest (a viewer from the feed may never see part 2). If it doesn't, tell the author what is missing. Later parts open with one line of context for a viewer who skipped part 1; check that it is in the recording (a derived Short: in its captions).
- **Derived Short** (`edit.json` has `"derived"`: made from a stretch of a long video): a short like any other, with its own `meta.json`, never the long video's reworded.
  - **Check every title and claim against its own `plan.json` captions only.** Its `transcript.json` is the whole long video's: a claim found there may not be in the Short.
  - It stands alone: a viewer from the feed never saw the long video. Read its captions as that viewer: if they lean on something said outside the Short ("as we saw"), tell the author. The texts promise only what the Short delivers, not what the full video does.
  - The title is for the Short's one idea, not the long video's title (`publish.py` warns about that one).
  - The description's next step may be the full video, named by its title. No link unless the author gave the real one: the way there is the Related video step. TikTok has no such step: its caption may only say where the full video is.
  - The long video goes up first (public or unlisted), so its `meta.json` comes first too, with the posted title at the top of `titles`: `publish.md`'s "From the long video" section tells the author to pick it in Studio by that title, and warns when it can't read one. In a series as well, the long video takes the Short's one Related video.
- **Cover:** choose among the `thumb.json` variants (its `name` goes in `cover.variant`, whatever its `"layout"`), following `profile/<author>/brand.md` ("Covers"), and justify it in one sentence (open face, text readable on a phone, a frame that represents the video, text and face inside the central 3:4 band the channel grid keeps).
- **Long video cover:** the covers from `thumb.py`'s variants (edit-video step 7). The 16:9 is the primary cover (`publish.md` lists it first; there is no 9:16 unless `thumb.json` asked for one). When the author keeps 2 or more variants for an A/B test, list them in `cover.compare` (`cover.variant` among them, first on upload): `publish.md` gives the YouTube Test & Compare steps. `publish.py` refuses `compare` on a short (Test & Compare does not take Shorts), more variants than `presets/publish.json` `limits.youtube.test_compare_max` allows, and any uploaded 16:9 over YouTube's thumbnail limits (`limits.youtube.thumbnail`).
- **Platform facts** (limits, cover rules) don't go here: if you need a new number, update `presets/publish.json` after checking the official source.
- **No paid API and no sending audio/video out.**

## After publishing: the performance log
When you deliver `publish.md`, ask the author for the video's numbers at **48 h** and at **7 days** after posting: a YouTube Studio screenshot or an Ask Studio answer. Shorts have no A/B test, so a short's hook, cover or length is judged against other videos at the same age. A long video's covers are judged by Test & Compare inside the video (ask for its result at 7 d); its hook, title and length against other long videos.
```bash
bin/py src/vtk/stats.py set --name <name> --age 48h --date <day read> --views N --viewed P --avg-viewed P --drops 2.5,11 --title-pattern comparison
bin/py src/vtk/stats.py compare   # every published video side by side, 48 h then 7 d; lists the ones missing each
```
- **A long video:** `--impressions N --ctr P --avg-duration 3:24` (impressions, impressions click-through rate %, average view duration as Studio shows it) in place of `--viewed`. `stats.py` refuses them on a short.
- Write only what is legible in what was pasted. A number you can't read: leave its flag out (it stays null) and tell the author, never estimate it. `--viewed` is "Viewed (vs. swiped away)", a short's only: a long video (preset `"kind": "long"`) has no such number, `stats.py` refuses it and `compare` lists long videos in their own table. `--drops` are the seconds where the retention curve falls.
- `--title-pattern` is the pattern of the posted title (`meta.json`'s first), by its name under "Title" above, or `other` when none fits. The hook, cover, title and length come from the video's files.
- `stats.py` refuses an age not in `stats.AGES` and a viewed % outside 0 to 100 (average percentage viewed can pass 100: a Short that loops). Nothing is fetched: the numbers only come from the author.
