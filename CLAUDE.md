# video-toolkit

Local tools (ffmpeg + Python) for vertical shorts and horizontal (16:9) videos, spoken in Portuguese or English. The author runs nothing by hand: the agent runs the whole flow and stops at the review checkpoints with them.

- **Edit a video** (new recording, cuts, captions, preview, audio, cover, resuming an edit): skill `edit-video`. It has the order, the review checkpoints and the gotchas.
- **Publishing metadata** (title, description, hashtags, cover): skill `publish-video`.
- **Sound effects** (whoosh, pops, click): skill `sound-effects`. **Animated illustrations** in place of the slide (HyperFrames): skill `illustrations`, when the video lacks visual content or when asked. **The author's brand** (colors, fonts, which illustration styles they like): skill `branding`.
- **Reviewing a change** (a PR, a diff, a code review): judge it against `CODING_STANDARDS.md`.
- **Running a swarm over an epic** (implementer, reviewer and fixer agents per ticket): `docs/agents/swarm.md`.
- **Pushing:** with the pre-push hook on, `git push` runs `bin/ci --merged` (the suite once, on a trial merge with `origin/main`; about 40 s on an Apple M4, more under load): give it a timeout of at least 5 min and don't run the check again first; by hand only when not pushing or with the hook off. README "Checks".
- Commands and tool status: `README.md`. Python runs through `bin/py` (any checkout, a worktree included), the tests through `bin/test`, never the system `python3`. Terms (preference, craft rule, author profile): `GLOSSARY.md`.
- **Author profile** (an author's preferences, setup and where their files live): `profile/<author>/`, outside git, one folder per author; a video names its author in `edit.json` `"author"`. Each skill names the file it reads; `src/vtk/authors.py which --name <name>` gives the folder. No profile for this author yet: create it with `profile.example/README.md` before their first video.

## Fixed rules
- Everything local and free. No paid API, no sending audio/video out, without an explicit request. (The `.claude/hooks/guard.py` hook blocks the obvious.)
- Media, models and `videos/` (transcripts, cuts, metadata, clips, covers) never go into git: the repo is public. Every output of a video goes to `videos/<name>/`, never to the root. Keep the original recording (`.mov`) until the video is published.
- Manual cut decisions (replace, cut, keep, trim, zoom, blur, lang) go in `videos/<name>/edit.json`, not in `plan.json`: `cuts.py --force` rebuilds the plan.
- Cuts and captions are reviewed with the author. A word you didn't understand: ask, never invent.
- Sort every lesson: a **preference** goes in the author's `profile/<author>/` the moment the author decides it, a **craft rule** in the skill's gotchas. The test and the entry format: `profile.example/README.md`.
- Reply to the author in the language they write in. Video outputs (captions, cover texts, metadata) follow the video's spoken language.
- Every video ends with `videos/<name>/publish.md` delivered to the author; at edit level 1 (cuts only) it is optional: ask the author (`levels.py --name <name>` says which). Platform limits live in `presets/publish.json`, not in the conversation.
