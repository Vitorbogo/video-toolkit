// The clock the components read, in place of the video library cinetic was written for: the frame of the instant
// being drawn, and a spring. Each is a pure function of the time asked for, so any order of instants gives the same
// frames.
import { createContext, useContext } from 'react';

export const FPS = 30;

/** The instant being drawn, in frames at FPS (fractional when HyperFrames renders at another rate). */
export const FrameCtx = createContext(0);
export const useFrame = () => useContext(FrameCtx);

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

export type SpringConfig = { damping: number; stiffness: number; mass: number };

/** An underdamped spring from 0 to 1 at `f` frames after its start, solved exactly (no stepping from frame to frame). */
export const spring = (f: number, { damping, stiffness, mass }: SpringConfig) => {
  const t = Math.max(0, f) / FPS;
  const w0 = Math.sqrt(stiffness / mass);
  const z = damping / (2 * Math.sqrt(stiffness * mass));
  if (z >= 1) return 1 - Math.exp(-w0 * t) * (1 + w0 * t); // critically damped: the closest without a bounce
  const wd = w0 * Math.sqrt(1 - z * z);
  return 1 - Math.exp(-z * w0 * t) * (Math.cos(wd * t) + ((z * w0) / wd) * Math.sin(wd * t));
};
