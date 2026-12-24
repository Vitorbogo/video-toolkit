// The `code` variant's window.CONTENT (content/code.js documents it) checked, timed and laid out. What would not fit,
// or not stay long enough to be read, is refused: nothing scrolls and nothing is cut.
import { HOLD, type Landing, landsAt, readable, schedule, sec, span, stay } from './checks.ts';
import { FPS, frames } from './frame.ts';
import { type Box, fields, MIN_TEXT, refuse } from './stage.ts';
import { typeLines, typingLead } from './typing.ts';
import { grid, inOut, largest, OPEN, windowAt } from './window.ts';

/** The least frames before the next step starts. After a highlight it is HOLD: nothing of it stays on screen. */
const BEAT = 15;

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
  /** Removed: the number it had, and keeps. */
  was?: number;
};
/** What a highlight says of its lines: these are wrong, or right. Without one it only points at them. */
const TONES = ['bad', 'good'] as const;
export type Tone = (typeof TONES)[number];
/** Lines `from` to `to` (indexes) highlighted from `f` until the next step starts. */
export type Mark = { from: number; to: number; f: number; until: number; tone?: Tone };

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
  const stays = stay(c, duration);
  const { enter, leave, end } = stays;
  if (!Array.isArray(c.steps)) refuse('"steps" must be a list (empty for code that only stays on screen)');

  const rows: Row[] = (c.code === undefined ? [] : block(c, 'code', '')).map((text) => ({ text, open: THERE, counts: THERE, begun: THERE }));
  while (rows.length && !rows[0].text) rows.shift(); // the line break after the opening `
  if (!rows.length && !c.steps.length) refuse('nothing to show: give it "code", or a step that types some');

  /** The line `o[k]` names among those still in the file: "nth" says which of several alike; "through" is the first
   * one from the line `from` on. */
  const find = (o: Record<string, any>, k: string, where: string, from?: Row): Row => {
    if (typeof o[k] !== 'string' || !o[k].trim()) refuse(`${where}"${k}" must be a text: part of the line it names`);
    const want = o[k].trim();
    const live = rows.slice(from ? rows.indexOf(from) : 0).filter((r) => r.removed === undefined);
    const whole = live.filter((r) => r.text.trim() === want);
    const found = whole.length ? whole : live.filter((r) => r.text.includes(want));
    if (!found.length) refuse(`${where}no line ${from ? `from "${from.text.trim()}" on ` : ''}has "${want}" at that point`);
    if (from) return found[0];
    if (o.nth > found.length) refuse(`${where}"nth" is ${o.nth}, and ${found.length === 1 ? 'only one line has' : `${found.length} lines have`} "${want}" at that point`);
    if (found.length > 1 && o.nth === undefined) refuse(`${where}"${want}" is in ${found.length} lines: write more of the one it means, or add which one it is from the top, "nth: 2" for the second`);
    return found[(o.nth ?? 1) - 1];
  };

  // what is there from the start is read first
  const landings: Landing[] = rows.length ? [{ t: 0, lines: rows.length, lead: 0, gap: 0, still: true }] : [];
  const there = landings.length;
  let lit = false;
  const marks: { rows: Row[]; f: number; until: number; tone?: Tone }[] = [];
  const instants: number[] = [];
  let most = rows.length;
  (c.steps as unknown[]).forEach((raw, i) => {
    const name = `step ${i + 1}`;
    const where = `${name}: `;
    const o = fields(raw, name, ['at'], ['type', 'after', 'before', 'mark', 'through', 'tone', 'remove', 'add', 'nth']);
    const kinds = [o.type !== undefined, o.mark !== undefined, o.remove !== undefined || o.add !== undefined];
    if (kinds.filter(Boolean).length !== 1) refuse(`${where}needs one of "type", "mark", or "remove" and "add"`);
    const t = landsAt(o, where, duration, leave);
    const place = (['after', 'before'] as const).filter((k) => o[k] !== undefined);
    if (place.length > 1) refuse(`${where}"after" or "before", not both`);
    if (place.length && (o.mark !== undefined || o.remove !== undefined)) refuse(`${where}"${place[0]}" says where "type" or "add" puts new lines; with "remove" they take its place`);
    if (o.through !== undefined && o.mark === undefined && o.remove === undefined) refuse(`${where}"through" goes with "mark" or "remove": the last of several lines`);
    if (o.tone !== undefined && o.mark === undefined) refuse(`${where}"tone" goes with "mark": a change is already red and green`);
    if (o.tone !== undefined && !TONES.includes(o.tone)) refuse(`${where}"tone" must be "bad" or "good"`);
    if (o.nth !== undefined && !(Number.isInteger(o.nth) && o.nth >= 1)) refuse(`${where}"nth" must be 1 or more: which of the lines alike, from the top`);
    if (o.nth !== undefined && o.mark === undefined && o.remove === undefined && !place.length) refuse(`${where}"nth" goes with "mark", "remove", "after" or "before": which of the lines alike`);

    const f = frames(t);
    const range = (k: string) => {
      const start = find(o, k, where);
      const stop = o.through === undefined ? start : find(o, 'through', where, start);
      return rows.slice(rows.indexOf(start), rows.indexOf(stop) + 1).filter((r) => r.removed === undefined);
    };
    const lines = o.type !== undefined ? block(o, 'type', where) : o.add !== undefined ? block(o, 'add', where) : [];
    const typing = o.type !== undefined ? typingLead(lines, i + 1) : { least: 0, natural: 0 };
    const opening = lines.length ? OPEN : 0;
    const lead = opening + typing.least;
    landings.push({ t, lines: lines.length, lead, gap: (lit ? HOLD : BEAT) + lead });
    const { earliest } = schedule(enter, landings)[there + i];
    if (f < earliest) {
      const both = lit && o.mark !== undefined ? ', or one highlight over both, with "through"' : '';
      refuse(`${where}"at" ${t} is too close to ${lit ? `the highlight before it, which stays ${HOLD / FPS} s at least` : 'what comes before it'}: ${sec(earliest, Math.ceil)} at the earliest${both}`);
    }
    const free = earliest - lead;
    const start = Math.max(free, f - opening - typing.natural);
    const gone = o.remove === undefined ? [] : range('remove');
    // lines already red for being wrong stay so until the red of what is removed is there
    for (const m of marks) m.until = Math.min(m.until, m.tone === 'bad' && m.rows.every((r) => gone.includes(r)) ? f : start);

    if (o.mark !== undefined) marks.push({ rows: range('mark'), f, until: Infinity, tone: o.tone });
    else {
      const spot = o.before !== undefined ? rows.indexOf(find(o, 'before', where))
        : gone.length ? rows.indexOf(gone[gone.length - 1]) + 1
        : o.after !== undefined ? rows.indexOf(find(o, 'after', where)) + 1 : rows.length;
      const live = rows.filter((r) => r.removed === undefined);
      for (const r of gone) Object.assign(r, { removed: f, was: first + live.indexOf(r) });
      const typed = o.type === undefined ? undefined : typeLines(lines, i + 1, start + opening, f - 2);
      rows.splice(spot, 0, ...lines.map((text, k) => (typed
        ? { text, open: start, counts: typed[k].begun, begun: typed[k].begun, times: typed[k].times }
        : { text, open: start, counts: f, begun: f, added: f })));
    }
    most = Math.max(most, rows.filter((r) => r.removed === undefined).length);
    lit = o.mark !== undefined;
    instants.push((f + 1) / FPS, f / FPS + 0.5);
  });

  readable(stays, landings, (a, b) => {
    if (a >= there) return span('step', a - there, b - there);
    return `the code already there${b ? ` and ${span('step', 0, b - there)}` : ''}`;
  }, 'line');

  const win = windowAt(box);
  const digits = String(first + most - 1).length; // the highest number shown
  const area = (s: number) => {
    const g = grid(win, s, code);
    const pad = win.headPad; // on the header's margin; less on the right, where a line seldom ends
    const signX = pad + (digits + 0.4) * g.cell; // nearer the number than the code
    const codeX = pad + (digits + 2) * g.cell;
    return { ...g, pad, signX, codeX, codeW: win.inner - codeX - s * 0.4 };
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
    marks: marks.map(({ rows: on, f, until: u, tone }): Mark => ({ tone, from: rows.indexOf(on[0]), to: rows.indexOf(on[on.length - 1]), f, until: u === Infinity ? 1e6 : u })),
    instants: [...instants, seen].map((t) => Math.min(t, seen)),
  };
};
export type CodePlan = ReturnType<typeof planCode>;
