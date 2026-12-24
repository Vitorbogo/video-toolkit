// The `code` variant's window.CONTENT (content/code.js documents it) checked, timed and laid out. What would not fit,
// or not stay long enough to be read, is refused: nothing scrolls and nothing is cut.
import { HOLD, sec, seconds, stay } from './checks.ts';
import { FPS, frames } from './frame.ts';
import { type Box, fields, MIN_TEXT, refuse } from './stage.ts';
import { typeLines, typingLead } from './typing.ts';
import { grid, inOut, largest, OPEN, windowAt } from './window.ts';

/** The least frames a step stays before the next one starts. */
const BEAT = 15;
/** Frames a line longer than one takes to be read, on top of HOLD. */
const MORE = 10;

/** A line of the file, from the first frame it may show to the last. Frames are -1000 for what is there from the start. */
export type Row = {
  text: string;
  /** Its slot starts opening. */
  open: number;
  /** It counts in the line numbers from here, and its own number shows. */
  counts: number;
  begun: number;
  /** Typed: the frame of each character. */
  times?: number[];
  /** Shown as a line added, or removed, from this frame. */
  added?: number;
  removed?: number;
};
/** Lines `from` to `to` (indexes) highlighted from `f` until the next step starts. */
export type Mark = { from: number; to: number; f: number; until: number };

const THERE = -1000;
const block = (o: Record<string, any>, k: string, where: string): string[] => {
  if (typeof o[k] !== 'string' || !o[k].trim()) refuse(`${where}"${k}" must be a text`);
  // between backticks on lines of their own, the first and last line breaks are not the code's
  const lines = (o[k] as string).replace(/^\r?\n([^]*\n[ \t]*)$/, '$1').replace(/\t/g, '  ').split(/\r?\n/).map((l) => l.trimEnd());
  while (!lines[lines.length - 1]) lines.pop();
  return lines;
};

export const planCode = (content: unknown, box: Box) => {
  const { duration, measure, code } = box;
  const c = fields(content, 'CONTENT', ['file', 'steps'], ['code', 'firstLine', 'enter', 'leave']);
  if (typeof c.file !== 'string' || !c.file.trim()) refuse('"file" must be a text');
  const file = c.file.trim();
  const first = c.firstLine ?? 1;
  if (!Number.isInteger(first) || first < 1) refuse('"firstLine" must be a line number, 1 or more');
  const { enter, leave, end, until, later } = stay(c, duration);
  if (!Array.isArray(c.steps)) refuse('"steps" must be a list (empty for code that only stays on screen)');

  const rows: Row[] = (c.code === undefined ? [] : block(c, 'code', '')).map((text) => ({ text, open: THERE, counts: THERE, begun: THERE }));
  while (rows.length && !rows[0].text) rows.shift(); // the line break after the opening `
  if (!rows.length && !c.steps.length) refuse('nothing to show: give it "code", or a step that types some');

  const find = (o: Record<string, any>, k: string, where: string): Row => {
    if (typeof o[k] !== 'string' || !o[k].trim()) refuse(`${where}"${k}" must be a text: part of the line it names`);
    const want = o[k].trim();
    const live = rows.filter((r) => r.removed === undefined);
    const whole = live.filter((r) => r.text.trim() === want);
    const found = whole.length ? whole : live.filter((r) => r.text.includes(want));
    if (!found.length) refuse(`${where}no line has "${want}" at that point`);
    if (found.length > 1) refuse(`${where}"${want}" is in ${found.length} lines: write more of the one it means`);
    return found[0];
  };

  let free = enter > 0 ? frames(enter) + 12 : 0;
  const marks: { rows: Row[]; f: number; until: number }[] = [];
  const instants: number[] = [];
  (c.steps as unknown[]).forEach((raw, i) => {
    const name = `step ${i + 1}`;
    const where = `${name}: `;
    const o = fields(raw, name, ['at'], ['type', 'after', 'mark', 'through', 'remove', 'add']);
    const kinds = [o.type !== undefined, o.mark !== undefined, o.remove !== undefined || o.add !== undefined];
    if (kinds.filter(Boolean).length !== 1) refuse(`${where}needs one of "type", "mark", or "remove" and "add"`);
    const t = seconds(o, 'at', where)!;
    if (t > duration) refuse(`${where}"at" ${t} is past the illustration's end (${duration} s)`);
    if (o.after !== undefined && (o.mark !== undefined || o.remove !== undefined)) refuse(`${where}"after" says where "type" or "add" puts new lines; with "remove" they take its place`);
    if (o.through !== undefined && o.mark === undefined && o.remove === undefined) refuse(`${where}"through" goes with "mark" or "remove": the last of several lines`);

    const f = frames(t);
    const range = (k: string) => {
      const a = rows.indexOf(find(o, k, where));
      const b = o.through === undefined ? a : rows.indexOf(find(o, 'through', where));
      if (b < a) refuse(`${where}"through" names a line above "${k}"`);
      return rows.slice(a, b + 1).filter((r) => r.removed === undefined);
    };
    const lines = o.type !== undefined ? block(o, 'type', where) : o.add !== undefined ? block(o, 'add', where) : [];
    const typing = o.type !== undefined ? typingLead(lines, i + 1) : { least: 0, natural: 0 };
    const opening = lines.length ? OPEN : 0;
    const early = free + opening + typing.least;
    if (f < early) refuse(`${where}"at" ${t} is too close to what comes before it: ${sec(early, Math.ceil)} at the earliest`);
    const hold = HOLD + MORE * Math.max(0, lines.length - 1);
    if (f + hold > end) refuse(`${where}"at" ${t} is less than ${sec(hold, Math.ceil)} s before ${until}, too late to be read: ${sec(end - hold)} at the latest${later}`);
    const start = Math.max(free, f - opening - typing.natural);
    for (const m of marks) m.until = Math.min(m.until, start);

    if (o.mark !== undefined) marks.push({ rows: range('mark'), f, until: Infinity });
    else {
      const gone = o.remove === undefined ? [] : range('remove');
      const after = gone.length ? gone[gone.length - 1] : o.after === undefined ? rows[rows.length - 1] : find(o, 'after', where);
      for (const r of gone) r.removed = f;
      const typed = o.type === undefined ? undefined : typeLines(lines, i + 1, start + opening, f - 2);
      rows.splice(after ? rows.indexOf(after) + 1 : 0, 0, ...lines.map((text, k) => (typed
        ? { text, open: start, counts: typed[k].begun, begun: typed[k].begun, times: typed[k].times }
        : { text, open: start, counts: f, begun: f, added: f })));
    }
    free = f + BEAT;
    instants.push((f + 1) / FPS, f / FPS + 0.5);
  });

  const win = windowAt(box);
  const digits = String(first + rows.length - 1).length;
  const area = (s: number) => {
    const g = grid(win, s, code);
    const pad = s * 0.4;
    const signX = pad + digits * g.cell + g.cell * 0.55;
    const codeX = pad + digits * g.cell + g.cell * 2.05;
    return { ...g, pad, signX, codeX, codeW: win.inner - codeX - pad };
  };
  const wide = (s: number) => rows.find((r) => code(r.text, s) > area(s).codeW);
  const least = area(MIN_TEXT);
  const s = largest(box, (size) => !wide(size) && rows.length <= area(size).rows);
  if (s === undefined) {
    const over = wide(MIN_TEXT);
    if (over) refuse(`the line "${over.text.trim()}" is ${Math.ceil(code(over.text, MIN_TEXT) / least.cell)} characters wide with its indent, ${Math.floor(least.codeW / least.cell)} fit: break it in two, or shorten it`);
    refuse(`${rows.length} lines, counting the ones the steps add and remove, and ${least.rows} fit: keep the part the video talks about`);
  }
  const m = area(s!);
  const nameW = win.inner - win.headPad * 2 - win.ui * 3.6;
  if (measure(file, win.ui) > nameW) refuse(`"file" ("${file}") is ${Math.round(measure(file, win.ui))} px wide, ${Math.round(nameW)} fit: the name alone, without its folder`);
  const h = m.height(rows.length);
  const seen = end / FPS - 0.01;
  return {
    win, m, h, y: (box.h - h) / 2, file, first, digits, rows, ...inOut(enter, leave),
    marks: marks.map(({ rows: on, f, until: u }): Mark => ({ from: rows.indexOf(on[0]), to: rows.indexOf(on[on.length - 1]), f, until: u === Infinity ? 1e6 : u })),
    instants: [...instants, seen].map((t) => Math.min(t, seen)),
  };
};
export type CodePlan = ReturnType<typeof planCode>;
