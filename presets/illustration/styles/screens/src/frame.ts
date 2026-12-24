// Time and curves, in place of the video library cinetic was written for: pure functions of the time asked for, so any
// order of instants gives the same frames. Nothing here, nor in what the plan of a variant imports, needs React or a
// browser: Node runs those files as they are (tests/test_screens_chat.py), hence the `.ts` in their imports.
export const FPS = 30;

/** Seconds to frames, rounded past the float error that would put 1.2 s at frame 35.999. */
export const frames = (t: number) => Math.round(t * FPS * 1000) / 1000;

/** A CSS cubic-bezier as a function: progress of time in, progress of the move out. */
export const bezier = (x1: number, y1: number, x2: number, y2: number) => {
  const axis = (a: number, b: number, u: number) => ((1 - 3 * b + 3 * a) * u + (3 * b - 6 * a)) * u * u + 3 * a * u;
  return (x: number) => {
    if (x <= 0) return 0;
    if (x >= 1) return 1;
    let lo = 0;
    let hi = 1;
    for (let i = 0; i < 40; i++) {
      const u = (lo + hi) / 2;
      if (axis(x1, x2, u) < x) lo = u;
      else hi = u;
    }
    return axis(y1, y2, (lo + hi) / 2);
  };
};
