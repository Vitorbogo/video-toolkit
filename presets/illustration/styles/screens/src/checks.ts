// The checks every variant's plan shares: texts, seconds, and the window's time on screen.
import { FPS, frames } from './frame.ts';
import { refuse } from './stage.ts';

/** The least frames something new stays before the window or the video goes: enough to be read. */
export const HOLD = 30;

export const text = (o: Record<string, any>, k: string, where: string): string | undefined => {
  if (o[k] === undefined) return undefined;
  if (typeof o[k] !== 'string' || !o[k].trim()) refuse(`${where}"${k}" must be a text`);
  return o[k].trim().replace(/\s+/g, ' '); // a line break would spill out of the composer
};

export const seconds = (o: Record<string, any>, k: string, where: string): number | undefined => {
  if (o[k] !== undefined && !(Number.isFinite(o[k]) && o[k] >= 0)) refuse(`${where}"${k}" must be a number of seconds, 0 or more`);
  return o[k];
};

/** A frame as the seconds to write in content.js: rounded down, or up. */
export const sec = (f: number, round = Math.floor) => String(round((f / FPS) * 100 + (round === Math.floor ? 1e-6 : -1e-6)) / 100);

/** `enter` and `leave`, and the frame everything goes at: with the window, or with the video. `until` and `later` are
 * for the refusals: what comes at `end`, and the other way out when it is `leave`. */
export const stay = (c: Record<string, any>, duration: number) => {
  const enter = seconds(c, 'enter', '') ?? 0;
  const leave = seconds(c, 'leave', '');
  if (leave !== undefined && leave >= duration) refuse(`"leave" ${leave} is not before the illustration's end (${duration} s): take it out for a window that stays`);
  const end = frames(leave ?? duration);
  const until = leave === undefined ? `the illustration ends (${duration} s)` : `"leave" (${leave})`;
  const later = leave === undefined ? '' : ', or a later "leave"';
  if (frames(enter) + HOLD > end) refuse(`"enter" ${enter} is less than ${HOLD / FPS} s before ${until}, too late to be read: ${sec(end - HOLD)} at the latest${later}`);
  return { enter, leave, end, until, later };
};
