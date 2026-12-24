// What the editor shows. Every text here is content: approved by the author, in the video's spoken language.
// Times are seconds in the illustration, from `sfx.py marks`: the word that names the line.
window.CONTENT = {
  file: "session.ts",          // the tab's name; its extension picks the syntax colors (style.md: which ones)
  // firstLine: 40,            // the first line's number, for a part of a longer file (default 1)
  // enter: 0.5,               // when the window comes in (default: there from the start)
  // leave: 11.5,              // when it goes (default: stays to the end)

  // The code already there, as it is in the file (leave out for an empty file). Between backticks: write \` for a
  // backtick of the code's own, \${ for ${ and \\ for a backslash.
  code: `
const HOUR = 3600;
const MAX_AGE = 0.25 * HOUR;

function isActive(session) {
  const age = session.age();
  return age < MAX_AGE;
}
`,

  // What happens to it, in order. A line is named by a part of its text that no other line has; of several alike, add
  // nth: 2 for the second from the top.
  steps: [
    // mark: highlights that line at `at`, until the next step
    // through: the last of several lines, the first with that text from `mark` down
    // tone: "bad" in red, for the line that is wrong; "good" in green, for one that is right (default: it only points);
    // on a line just added or removed, only the bar at its edge takes that color
    { at: 1.8, mark: "return age" },
    { at: 3.8, mark: "0.25 * HOUR", tone: "bad" },
    // remove and add: a change, shown as a diff at `at` (either one can go alone; add takes `after` or `before`,
    // as type does)
    { at: 6, remove: "0.25 * HOUR", add: "const MAX_AGE = 8 * HOUR;" },
    // type: new lines, typed just before `at` and all there on it; after: the line they go under (default: the last),
    // or before: the line they go above, for an import on top of the first one
    { at: 9.6, type: "// 8 hours: one working day", after: "const HOUR" },
  ],
};
