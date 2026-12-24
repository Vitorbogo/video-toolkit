// The `terminal` variant's window.CONTENT (content/terminal.js documents it) checked, timed and laid out. What would
// not fit, or not stay long enough to be read, is refused: nothing scrolls and nothing is cut.
import { before, reading, sec, seconds, stay } from './checks.ts';
import { FPS, frames } from './frame.ts';
import { type Box, fields, fill, MIN_TEXT, refuse } from './stage.ts';
import { typeLines, typingLead } from './typing.ts';
import { grid, inOut, largest, windowAt } from './window.ts';

const KINDS = ['run', 'print', 'ok', 'error'] as const;
export type LineKind = (typeof KINDS)[number];
/** Frames from the last output to the prompt coming back, and from there to the next command starting. */
const BACK = 8;
const READY = 4;
/** Rows one line may take when it is too long for the window. */
const MAX_WRAP = 2;
const THERE = -1000;

export type Entry = {
  kind: LineKind;
  /** As wrapped, one string a row. */
  rows: string[];
  /** The frame it is there: entered, or printed. */
  f: number;
  /** A command: the frame its prompt shows, and of each character. */
  prompt: number;
  times: number[][];
  /** Rows above it. */
  row: number;
};

export const planTerminal = (content: unknown, box: Box) => {
  const { duration, measure, code } = box;
  const c = fields(content, 'CONTENT', ['title', 'lines'], ['prompt', 'enter', 'leave']);
  for (const k of ['title', 'prompt']) if (c[k] !== undefined && (typeof c[k] !== 'string' || !c[k].trim())) refuse(`"${k}" must be a text`);
  const title = c.title.trim();
  const prompt = (c.prompt ?? '$').trim();
  const { enter, leave, end, until, later } = stay(c, duration);
  if (!Array.isArray(c.lines) || !c.lines.length) refuse('"lines" needs at least one line');

  const raw = (c.lines as unknown[]).map((line, i) => {
    const where = `line ${i + 1}: `;
    const o = fields(line, `line ${i + 1}`, ['at'], [...KINDS]);
    const kinds = KINDS.filter((k) => o[k] !== undefined);
    if (kinds.length !== 1) refuse(`${where}needs one of ${KINDS.map((k) => `"${k}"`).join(', ')}`);
    const kind = kinds[0];
    if (typeof o[kind] !== 'string' || !o[kind].trim()) refuse(`${where}"${kind}" must be a text`);
    let texts = (o[kind] as string).replace(/\t/g, '  ').split(/\r?\n/).map((l) => l.trimEnd());
    while (!texts[texts.length - 1]) texts.pop();
    if (kind === 'run') {
      if (texts.length > 1) refuse(`${where}one command each: put the next one in its own line`);
      texts = [texts[0].trim()];
    }
    // the window draws the mark itself
    if (kind === 'ok' || kind === 'error') {
      texts[0] = texts[0].replace(/^\s*[✓✔✗✘×]\s*/, '');
      if (!texts[0]) refuse(`${where}"${kind}" must be a text: the window draws the mark`);
    }
    const t = seconds(o, 'at', where)!;
    if (t > duration) refuse(`${where}"at" ${t} is past the illustration's end (${duration} s)`);
    return { where, kind, texts, t };
  });

  // the largest size at which no line wraps; at the smallest, a long one takes a second row
  const win = windowAt(box);
  const area = (s: number) => {
    const g = grid(win, s, code);
    const pad = win.headPad; // on the header's margin; less on the right, where a line seldom ends
    const w = win.inner - pad - s * 0.6;
    return { ...g, pad, markW: g.cell * 2, promptW: code(`${prompt} `, s), textW: w - g.cell * 2, runW: w - code(`${prompt} `, s) - g.cell };
  };
  const room = (s: number, kind: LineKind) => (kind === 'run' ? area(s).runW : area(s).textW);
  const total = raw.reduce((n, l) => n + l.texts.length, 0);
  const s = largest(box, (size) => total <= area(size).rows && raw.every((l) => l.texts.every((x) => code(x, size) <= room(size, l.kind)))) ?? MIN_TEXT;
  const m = area(s);
  if (room(s, 'run') < m.cell * 10) refuse(`"prompt" ("${prompt}") leaves no room for a command: shorten it`);
  const folded = (l: (typeof raw)[number]) => l.texts.flatMap((x) => {
    const max = room(s, l.kind);
    if (code(x, s) <= max) return [x];
    const indent = x.slice(0, x.length - x.trimStart().length);
    const rows = fill(x.trimStart(), s, code, max - code(indent, s)).map((r) => indent + r);
    if (rows.length > MAX_WRAP) refuse(`${l.where}"${x.trim()}" takes ${rows.length} rows, ${MAX_WRAP} at most (${Math.floor(max / m.cell)} characters each): shorten it`);
    return rows;
  });

  let free = enter > 0 ? frames(enter) + 12 : 0;
  let row = 0;
  const read = reading();
  const queues: (ReturnType<typeof read> & { i: number })[] = [];
  const lines: Entry[] = [];
  raw.forEach((l, i) => {
    const { where, kind, t } = l;
    const rows = folded(l);
    const prev = lines[i - 1];
    const there = t <= enter;
    let f = frames(t);
    let shows = THERE;
    let times: number[][] = [];
    if (there) {
      if (prev && prev.f !== THERE) refuse(`${where}"at" ${t} is before the line above it`);
      f = THERE;
    } else {
      if (kind === 'run') {
        const { least, natural } = typingLead(rows, i + 1);
        // the prompt is there from the start, or comes back once the last command is done
        if (prev) shows = prev.f === THERE ? THERE : prev.f + BACK;
        const from = Math.max(free, shows + READY);
        if (before(f, from + least)) refuse(`${where}"at" ${t} is too close to what comes before it: ${sec(from + least, Math.ceil)} at the earliest`);
        times = typeLines(rows, i + 1, Math.max(from, f - natural), f - 2).map((x) => x.times);
      } else if (before(f, prev && prev.f !== THERE ? prev.f : free)) refuse(`${where}"at" ${t} is ${prev && prev.f !== THERE ? 'before the line above it' : `too close to "enter": ${sec(free, Math.ceil)} at the earliest`}`);
    }
    queues.push({ ...read(i, there ? frames(enter) : f, rows.length), i });
    lines.push({ kind, rows, f, prompt: shows, times, row });
    row += rows.length;
  });
  const late = queues.find((q) => before(end, q.done));
  if (late) {
    // the whole queue at once, not its first line too many
    const { i, from, lines: n, done } = queues.findLast((q) => q.from === late.from)!;
    const there = lines[from].f === THERE;
    const [since, what] = there ? [frames(enter), '"enter"'] : [lines[from].f, `line ${from + 1}`];
    const latest = end - done + since;
    if (from === i && !there) refuse(`${raw[i].where}"at" ${raw[i].t} is less than ${sec(done - since, Math.ceil)} s before ${until}, too late to be read: ${sec(latest)} at the latest${later}`);
    refuse(`lines ${from + 1} to ${i + 1} take ${sec(done - since, Math.ceil)} s to read one after another (${n} rows), with ${sec(end - since)} s left before ${until}: ${latest < 0 ? '' : `${what} at ${sec(latest)} at the latest, with the rest close behind it, or `}fewer rows${later}`);
  }
  if (row > m.rows) refuse(`${row} rows, ${m.rows} fit: keep the lines the video talks about`);
  if (measure(title, win.ui) > win.inner - win.headPad * 2 - win.ui * 3.6) refuse(`"title" ("${title}") is too wide for the header: shorten it`);

  // the prompt comes back at the end too, when there is a row for it
  const last = lines[lines.length - 1];
  const back = row < m.rows ? { row, f: last.f === THERE ? THERE : last.f + BACK } : undefined;
  const h = m.height(row + (back ? 1 : 0));
  const seen = end / FPS - 0.01;
  return {
    win, m, h, y: (box.h - h) / 2, title, prompt, lines, back, ...inOut(enter, leave),
    instants: [...lines.filter((l) => l.f !== THERE).flatMap((l) => [(l.f - 2) / FPS, l.f / FPS + 0.4]), seen].map((t) => Math.min(Math.max(0, t), seen)),
  };
};
export type TerminalPlan = ReturnType<typeof planTerminal>;
