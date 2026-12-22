# Running a swarm over an epic

For the **orchestrator**: the agent that runs an epic's tickets through implementer, reviewer and fixer agents and
merges their PRs. The briefs it sends are below. They are written so that each agent can work alone from its brief.
Epics #100 and #130 ran this way.

## The cycle

A step is over when its **done when** holds, not when its agent replies.

1. **Plan the waves.** Group the epic's tickets into waves by dependency, then by file ownership. Two tickets that
   edit the same test file, doc section or hot spot (below) go in different waves. Each brief's `{EXTRA}` names
   which sibling owns which files or lines.
   *Done when* every ticket has a wave, no two tickets in one wave edit the same file region, and the epic's
   checklist shows the waves.
2. **Implement.** Start one implementer per ticket of the wave, in its own worktree, using the implementer brief.
   *Done when* each one replied with its last line `PR <url>, head <sha>, checks and reviews <state>`, its push
   passed the pre-push hook, and the PR's `test` check ran.
3. **Review.** Start one independent reviewer per PR, using the reviewer brief. The reviewer only reports. A small,
   mechanical PR (a message, a pin, a rename) can be verified by the orchestrator itself instead: `bin/ci --merged`
   at the PR head, plus one mutation the tests must catch.
   *Done when* each PR has a verdict (MERGEABLE or CHANGES NEEDED) for a named head SHA, with a caught/missed
   mutation table.
4. **Fix.** For CHANGES NEEDED, verify the findings yourself, then start a fixer with the blockers, the should-fixes
   and any cheap nits, using the fixer brief. Re-review (step 3) when the fix is large: a new code path, a new test
   file, or a rewrite beyond the lines the findings named. Otherwise read the fix diff and its mutation table.
   *Done when* every blocker and should-fix is fixed with a mutation that proves it, or answered in the PR body
   with a reason.
5. **Merge,** one PR at a time, by the merge rules below.
   *Done when* the PR is merged at the head SHA that was verified, and the epic's checklist is ticked.
6. **Follow up.** Children file issues for what they found outside their scope. Link each one in the epic's
   checklist and give it a wave. After a merge that changes the environment (a `requirements.txt` pin), update the
   shared venv: `bin/py -m pip install -r requirements.txt` (from any checkout, `bin/py` uses the main checkout's
   `.venv/`).
   *Done when* every follow-up issue is in the checklist, and `bin/test` passes on the new main.

## Merge rules

- **Order by dependency.** A wave merges after the wave it depends on.
- **Green on the merge, not the head.** Before each merge, the PR's `test` check must be green (GitHub tests the
  merge into main), or `bin/ci --merged` must pass at the PR head when no check ran. In #100, #125 and #128 were
  green on their head and red once merged. In #128 the bad line was outside the conflict hunks: a clean merge is not
  a green one.
- **Merge with the expected head:** `gh pr merge {P} --merge --match-head-commit {SHA}`, with the SHA that was
  reviewed or verified. A push after that point makes the merge fail instead of going through unseen.
- **Main moved: re-check.** A `test` check that ran before the last merge tested the old main. Re-verify the next
  PR with `bin/ci --merged` at its head, or have its branch merge `origin/main` and push, which reruns the check.
- **Hot spots** (`render.py`, the edit-video skill's step 4 key list, the `cuts.py` docstring): when two parallel
  PRs touch the same one, merge one first. The other then merges `origin/main`, resolves the conflicts, pushes
  (the hook runs `bin/ci --merged`), and merges after that.

## Worktree gotchas

- **`gh pr checkout` fails in a worktree** when the branch is checked out in another one. To read a PR, use
  `git fetch origin pull/{P}/head && git checkout --detach FETCH_HEAD`. To fix one, use
  `git fetch origin {BRANCH} && git checkout -B fix-{N} FETCH_HEAD`, then push it as a fast-forward with
  `git push origin HEAD:{BRANCH}`.
- **The pre-push hook** refuses to push anything but the checkout's HEAD: `HEAD:{BRANCH}` passes, another local
  branch does not. The hook runs `bin/ci --merged` (about 40 s on an Apple M4, more under load), so give `git push`
  a command timeout of at least 5 min, and don't run `bin/ci --merged` again by hand before pushing.
- **Git config is shared** by every worktree of the clone, and so is the stash. An agent leaves `git config` alone:
  to try a hook, use a temp repo, or `git -c core.hooksPath=<dir> push` for one command. To set work aside, make a
  WIP commit, not a stash.
- **A worktree has no `.venv/`:** `bin/py` and `bin/test` use the main checkout's. Don't create one in it.

## Briefs

Fill the placeholders and send the brief as the agent's whole prompt.

| Placeholder | What |
|---|---|
| `{E}` | the epic's issue number |
| `{N}`, `{T}` | the ticket's issue number and its short code in the epic (R8, T5) |
| `{BRANCH}` | the PR branch, `<type>/{N}-<slug>` (`docs/137-swarm-guide`) |
| `{P}`, `{SHA}` | the PR number, and the head SHA that was reviewed or verified |
| `{EXTRA}` | what this ticket's agent must know beyond the ticket: the siblings in its wave and the files or lines each one owns, the hot spots it shares, decisions taken since the ticket was written. Empty is fine. |
| `{FINDINGS}` | the fixer's list: severity, `file:line`, defect, failure scenario, suggested fix |
| `{TRAILER}`, `{FOOTER}` | the commit trailer and PR footer lines your harness asks for |

Every brief carries the binding rules: never touch `videos/` or `profile/`; nothing author-specific in git;
only lavfi-generated media in tests; the trailer and footer; the reply's last line. They are written into each
brief rather than referenced, because the brief is all the agent reads first.

### Implementer

```text
You implement ticket #{N} ({T}) of epic #{E} in this repo (public) in your own worktree, and open one PR. Other
agents implement sibling tickets in parallel on other branches; stay inside your ticket's scope.

Read the ticket (`gh issue view {N}`) and the epic (`gh issue view {E}`); its "Decisions" section is settled. The
ticket's Proposal and Acceptance criteria are your spec. If something in it is wrong against the code, do the
sensible thing and say so in the PR body under "Deviations". Before coding, read CLAUDE.md, CODING_STANDARDS.md (a
reviewer will judge your diff against it), GLOSSARY.md, and the skills you touch under .claude/skills/.

Rules that bind you:
- Python always through `bin/py` (it finds the project's venv from any worktree); the suite is `bin/test`.
- Test first where practical, with lavfi-generated media, never real recordings. The whole suite passes before you
  push. Prefer a mechanical check (a test) to a prose rule.
- Never touch videos/ or profile/. Nothing author-specific in git: no media, no absolute home paths, no user or
  machine names, no e-mail addresses. Everything local and free.
- Keep skill and doc text tight and in English, in the existing style. Update the docs and skills for what you
  change.
- Out of scope but worth doing: file an issue (`gh issue create`) and name it in your reply.
{EXTRA}
Git: branch `{BRANCH}` from the current origin/main. If the branch is checked out in another worktree, work on a
local branch and push with `git push origin HEAD:{BRANCH}`. Small commits; each message ends with the line
{TRAILER}
The pre-push hook runs `bin/ci --merged` (about 40 s, more under load): give `git push` a timeout of at least
5 min, and don't run bin/ci by hand before it. Open the PR with `gh pr create --base main`, titled
"{T}: <short title> (#{N})". Body: what changed and why, Deviations (if any), how you tested (commands and result
counts), "Closes #{N}.", and the last line exactly:
{FOOTER}
Never push to main, never merge, never force-push, never write git config, never watch the PR.

Reply with a 5-10 line summary (files touched, what a reviewer should look at, what you could not do), then as the
very last line: PR <full URL>, head <SHA>, checks and reviews <state>.
```

### Reviewer

```text
You review PR #{P}, which implements ticket #{N} of epic #{E} in this repo (public). You did not write it and you
are independent: find real problems.

Read `gh pr view {P}`, `gh pr diff {P}`, `gh issue view {N}`, `gh issue view {E}` (its "Decisions" are settled),
CODING_STANDARDS.md, CLAUDE.md and GLOSSARY.md. Check out the head in your worktree (`gh pr checkout` fails when
the branch is checked out elsewhere): `git fetch origin pull/{P}/head && git checkout --detach FETCH_HEAD`, and
note its SHA. Run `bin/ci --merged`: the suite on the head merged with origin/main (a PR can be green on its
head and red once merged). Also read `gh pr checks {P}`. Run the new code paths yourself where cheap, with lavfi
media in a temp dir, never under videos/. Python only through `bin/py`.

Judge on two axes:
1. Spec: every acceptance criterion of #{N} is met (name the ones that are not, with evidence), and nothing a
   sibling ticket owns was changed.
2. Standards and correctness: CODING_STANDARDS, bugs, regressions, untested branches, docs and skills updated for
   what changed, nothing author-specific or media committed. Try to break the tests: apply a mutation to the code
   each new test guards (a removed line, a flipped condition), run that test, revert. Report each as caught or
   missed.
{EXTRA}
Report only: do not commit, push, comment on GitHub, approve or merge.

Reply with "MERGEABLE" or "CHANGES NEEDED" on the first line, then the head SHA you reviewed, the result of
bin/ci --merged (tests ran, failures) and the mutation table (mutation, test, caught/missed). Then the findings,
most severe first. Each one: severity (blocker | should-fix | nit), file:line, the defect, and a concrete failure
scenario or the missing criterion. Blockers and should-fixes must be fixed before merging; at most 5 nits.
```

### Fixer

```text
You fix verified review findings on PR #{P} (branch {BRANCH}), ticket #{N} of epic #{E} in this repo (public).
Read `gh pr view {P}`, `gh pr diff {P}`, `gh issue view {N}`, CODING_STANDARDS.md and CLAUDE.md first.

Get the branch: `git fetch origin {BRANCH} && git checkout -B fix-{N} FETCH_HEAD`, and push with
`git push origin HEAD:{BRANCH}` (a fast-forward, never a force-push). If origin/main moved, merge it first and
resolve the conflicts. Python through `bin/py`; the suite is `bin/test`. Never touch videos/ or profile/; nothing
author-specific in git; lavfi media only in tests.
{EXTRA}
Findings to fix:
{FINDINGS}

Prove each fix with a mutation: undo the fix (or break the guarded code), see its test fail, restore it. A finding
you think is wrong: leave the code, and say why in the PR body. Commit with each message ending in the line
{TRAILER}
then push: the pre-push hook runs `bin/ci --merged` (about 40 s, more under load), so give `git push` a timeout
of at least 5 min, and don't run bin/ci by hand before it. Update the PR body for what changed. Never push to main,
never merge, never write git config, never watch the PR.

Reply with what you changed for each finding, the mutation table (finding, mutation, caught/missed), the test
counts, then as the very last line: PR <full URL>, head <SHA>, checks and reviews <state>.
```
