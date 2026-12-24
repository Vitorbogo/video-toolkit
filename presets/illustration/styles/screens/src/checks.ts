// The checks every variant's plan shares: texts, seconds, and the window's time on screen.
import { FPS, frames } from './frame.ts';
import { refuse } from './stage.ts';

/** The least frames something new stays before the window or the video goes: enough to be read. */
export const HOLD = 30;
/** Frames the window takes to come in. */
const COME = 12;
/** Frames each line after the first takes to be read, on top of HOLD. */
const MORE = 10;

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

/** `enter` and `leave`, and the frame everything goes at: with the window, or with the video. The rest is for the
 * refusals: `until` is what comes at `end`, `longer` what would put it off, `later` the same when it is in content.js. */
export const stay = (c: Record<string, any>, duration: number) => {
  const enter = seconds(c, 'enter', '') ?? 0;
  const leave = seconds(c, 'leave', '');
  if (leave !== undefined && leave >= duration) refuse(`"leave" ${leave} is not before the illustration's end (${duration} s): take it out for a window that stays`);
  const end = frames(leave ?? duration);
  const until = leave === undefined ? `the illustration ends (${duration} s)` : `"leave" (${leave})`;
  const longer = leave === undefined ? 'a longer illustration' : 'a later "leave"';
  const later = leave === undefined ? '' : `, or ${longer}`;
  if (frames(enter) + HOLD > end) refuse(`"enter" ${enter} is less than ${HOLD / FPS} s before ${until}, too late to be read: ${end < HOLD ? longer : `${sec(end - HOLD)} at the latest${later}`}`);
  return { enter, leave, end, until, later, longer };
};

/** `at` of a step or a line: before the video ends, and before the window goes. */
export const landsAt = (o: Record<string, any>, where: string, duration: number, leave?: number) => {
  const t = seconds(o, 'at', where)!;
  if (t > duration) refuse(`${where}"at" ${t} is past the illustration's end (${duration} s)`);
  if (leave !== undefined && t >= leave) refuse(`${where}"at" ${t} is not before "leave" (${leave})`);
  return t;
};

/** Something to read, there at `t` seconds: `lead` frames at least after the window came in or, once something has
 * landed, `gap` after that. `still`: it may be there from the start, with `t` at or before `enter`. */
export type Landing = { t: number; lines: number; lead: number; gap: number; still?: boolean };

/** Per landing: its frame, the earliest it can have, and the queue it is read in. Those that come before the ones above
 * them are read queue behind them: from which landing, how many lines, and the frame all is read by. */
export const schedule = (enter: number, landings: Landing[]) => {
  let last: number | undefined;
  let queue = { done: -Infinity, from: 0, lines: 0 };
  return landings.map(({ t, lines, lead, gap, still }, i) => {
    const there = !!still && last === undefined && t <= enter;
    const f = frames(there ? enter : t);
    const earliest = there ? f : last === undefined ? (enter > 0 ? frames(enter) + COME : 0) + lead : last + gap;
    if (!there) last = f;
    const alone = f + HOLD + MORE * Math.max(0, lines - 1);
    const behind = f < queue.done ? queue.done + MORE * lines : -Infinity;
    queue = behind > alone ? { done: behind, from: queue.from, lines: queue.lines + lines } : { done: alone, from: i, lines };
    return { there, f, earliest, ...queue };
  });
};

/** `step 2`, or `steps 2 to 4`. */
export const span = (one: string, from: number, to: number) => (from === to ? `${one} ${from + 1}` : `${one}s ${from + 1} to ${to + 1}`);

/** Refuses landings that are not all read by the end. A time or a move is named only when it works, the fewest landings
 * moved: with none, what is left is less to read, or longer to read it. `name`: what the landings are called. */
export const readable = (stays: ReturnType<typeof stay>, landings: Landing[], name: (from: number, to: number) => string, unit: string) => {
  const { enter, end, until, leave, longer } = stays;
  const plan = schedule(enter, landings);
  const to = plan.length - 1;
  const { from, lines, done, there } = plan[to]; // a queue is never done before the one above it
  if (done <= end) return;
  const by = Number(sec(done - end, Math.ceil));
  const sooner = (t: number) => Math.round((t - by) * 1000) / 1000;
  /** The last landing to start moving at, with the window coming in at `open`; -1 when no move is enough. */
  const movable = (open: number, k: number): number => {
    const moved = landings.map((l, i) => (i < k ? l : { ...l, t: sooner(l.t) }));
    const works = open >= 0 && moved.every((l) => l.t >= 0) && schedule(open, moved).every((x) => x.f >= x.earliest && x.done <= end);
    return works || k < 0 ? k : movable(open, k - 1);
  };
  const k = movable(enter, to);
  const opening = k < 0 ? movable(sooner(enter), to + 1) : -1;
  const move = k === to ? `${sooner(landings[to].t)} at the latest`
    : k >= 0 ? `move ${name(k, to)} ${by} s earlier`
    : opening > to ? `"enter" at ${sooner(enter)} at the latest`
    : opening >= 0 ? `move "enter" and ${name(opening, to)} ${by} s earlier` : '';
  const ways = [move, lines > 1 ? `fewer ${unit}s` : '', move && leave === undefined ? '' : longer].filter(Boolean).join(', or ');
  const need = sec(done - plan[from].f, Math.ceil);
  if (from === to && !there) refuse(`${name(to, to)}: "at" ${landings[to].t} is less than ${need} s before ${until}, too late to be read: ${ways}`);
  refuse(`${name(from, to)} ${from === to ? `takes ${need} s to read` : `take ${need} s to read one after another`} (${lines} ${unit}${lines === 1 ? '' : 's'}), with ${sec(end - plan[from].f)} s left before ${until}: ${ways}`);
};
