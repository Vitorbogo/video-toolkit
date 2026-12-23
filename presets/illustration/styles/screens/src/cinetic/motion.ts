// Adapted from cinetic (MIT, Copyright (c) 2026 Leonxlnx; notice in THIRD_PARTY_LICENSES.md):
// https://github.com/Leonxlnx/cinetic
// skills/cinetic/kit/src/kit/motion.ts at 3f7836b6b7b49f09c4b9768d8930b1ca8004164b
// Changed: only the helpers in use here; the clock and the spring come from ../frame.
import { bezier, spring, type SpringConfig } from '../frame.ts';

export type Ease = (t: number) => number;

/** The curves. Linear only for colour and clocks, never for something that moves. */
export const ease = {
  /** Expo out: the default arrival. */
  out: bezier(0.16, 1, 0.3, 1),
  /** Expo in: leaving, at full speed on its last frame. */
  in: bezier(0.7, 0, 0.84, 0),
  /** Travel: leaves briskly, settles long. */
  travel: bezier(0.3, 0, 0.1, 1),
  linear: (t: number) => t,
};

/** UI pop: a visible bounce that settles fast. */
export const POP: SpringConfig = { damping: 11, stiffness: 240, mass: 0.7 };

export const clamp = (v: number, lo = 0, hi = 1) => Math.min(hi, Math.max(lo, v));

/** Progress (0..1) of a move from frame `start` for `dur` frames through `curve`. */
export const at = (frame: number, start: number, dur: number, curve: Ease = ease.out) => curve(clamp((frame - start) / dur));

/** Progress 0..1 to a range. */
export const mix = (p: number, from: number, to: number) => from + (to - from) * p;

/** Spring progress from `start` (0 before it); overshoots. */
export const springAt = (frame: number, start: number, config: SpringConfig = POP) => (frame < start ? 0 : spring(frame - start, config));

/** Pseudo-random 0..1 from a seed, the same on every render. */
export const rand = (seed: number) => {
  const r = Math.sin(seed * 127.1 + 311.7) * 43758.5453;
  return r - Math.floor(r);
};
