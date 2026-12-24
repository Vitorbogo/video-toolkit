// The editor's lines at a frame: where each is, its number, how much of it is typed. Plain functions of the frame.
import type { CodePlan, Row } from './code-plan.ts';
import { at, ease } from './cinetic/motion.ts';
import { OPEN } from './window.ts';

/** Frames an added line's text takes to show, up to its own frame, once the lines below have made room. */
const SHOW = 4;

const THERE = -1000;
const openAt = (r: Row, frame: number) => (r.open < 0 ? 1 : at(frame, r.open, OPEN, ease.travel));

/** Per line: its top and height (px, from the first line's top), and its number, blank until it is written. */
export const rowsAt = ({ rows, m, first }: Pick<CodePlan, 'rows' | 'm' | 'first'>, frame: number) => {
  let y = 0;
  let number = first;
  let gone = 0; // lines removed together keep the numbers they had: 8 and 9, then the new 8
  return rows.map((r, i) => {
    const height = openAt(r, frame) * m.lineH;
    const top = y;
    y += height;
    const out = r.removed !== undefined && frame >= r.removed;
    gone = out && rows[i - 1]?.removed === r.removed ? gone + 1 : 0;
    const own = number + gone;
    if (frame >= r.counts && !out) number++;
    return {
      top, height,
      number: frame >= Math.max(r.begun, r.counts) ? own : undefined,
      typed: r.times ? r.times.filter((k) => frame >= k).length : Infinity,
      opacity: r.added === undefined ? 1 : at(frame, r.added - SHOW, SHOW, ease.linear),
      removed: r.removed === undefined ? 0 : at(frame, r.removed - SHOW, SHOW, ease.linear),
    };
  });
};

/** A highlight's width (0 to 1) and opacity: it grows over its lines, all but there on its frame, and fades as the next
 * step starts. */
export const markAt = (mark: { f: number; until: number }, frame: number) => ({
  width: at(frame, mark.f - 2, 6),
  opacity: 1 - at(frame, mark.until, 5, ease.linear),
});

/** The line being typed, or typed last while nothing else has started: where the caret is. */
export const caretAt = ({ rows, marks }: Pick<CodePlan, 'rows' | 'marks'>, frame: number) => {
  let row = -1;
  rows.forEach((r, i) => {
    if (r.times && frame >= r.begun && (row < 0 || r.begun >= rows[row].begun)) row = i;
  });
  if (row < 0) return -1;
  const since = rows[row].begun;
  const next = [...rows.flatMap((r) => [r.open, r.removed ?? THERE]), ...marks.map((k) => k.f)].some((f) => f > since && f <= frame);
  return next ? -1 : row;
};
