// What the terminal shows. Every text here is content: approved by the author, in the video's spoken language.
// Times are seconds in the illustration, from `sfx.py marks`: the word that names the line.
window.CONTENT = {
  title: "login-service",      // the window's name
  // prompt: "~/app $",        // before each command (default "$")
  // enter: 0.5,               // when the window comes in (default: there from the start)
  // leave: 11.5,              // when it goes (default: stays to the end)
  lines: [
    // at: when the line is there. Each line is one of:
    //   run: a command, typed just before `at` and entered on it
    //   print: what the program prints; ok: a success, with a check; error: a failure, with a cross
    // At or before `enter`: already there when the window shows.
    { at: 1.6, run: "npm test session" },
    { at: 2.8, error: "stays logged in for 8 hours" },
    { at: 3.8, print: "expected 8 h, got 0.25 h" },
    { at: 4.6, print: "1 failed, 2 passed" },
    { at: 8, run: "npm test session" },
    { at: 9.2, ok: "stays logged in for 8 hours" },
    { at: 10, print: "3 passed" },
  ],
};
