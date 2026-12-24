// Text typed so that it is all there on its frame: when it starts, and the frame of each character.
import { chars, typingTimes } from './cinetic/type.ts';

/** Characters a second when there is time, and characters a frame at the very fastest. */
const CPS = 24;
const FASTEST = 3;

/** Frames `lines` take to type at the least, and when there is time. */
export const typingLead = (lines: string[], seed: number) => {
  const typed = lines.map((l) => l.trimStart()).join('\n');
  const times = typingTimes(typed, CPS, seed);
  return { least: Math.max(6, Math.ceil(chars(typed).length / FASTEST)), natural: (times[times.length - 1] ?? 0) + 4 };
};

/** Per line, the frame each character is typed on, from `start` to just before `f`; an indent comes with its line. */
export const typeLines = (lines: string[], seed: number, start: number, f: number) => {
  const typed = typingTimes(lines.map((l) => l.trimStart()).join('\n'), CPS, seed);
  const pace = (f - start) / (typed[typed.length - 1] ?? 1);
  let k = 0;
  let last = start;
  return lines.map((line, i) => {
    if (i) last = start + typed[k++] * pace; // the line break
    const begun = last;
    const indent = chars(line.slice(0, line.length - line.trimStart().length)).map(() => begun);
    const rest = chars(line.trimStart()).map(() => (last = start + typed[k++] * pace));
    return { begun, times: [...indent, ...rest] };
  });
};
