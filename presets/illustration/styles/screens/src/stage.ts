// What page.tsx gives every variant (the content box, the brand, the duration, a ruler) and what it wants back, plus
// the checks they share. No browser in here (frame.ts says why): the ruler comes in as `measure`.
import type React from 'react';
import type { Look } from './cinetic/shared';

/** The smallest text (px) that reads on a phone. */
export const MIN_TEXT = 40;

/** Width (px) of one line of text at a size (px), in the brand's font. */
export type Measure = (text: string, size: number) => number;

/** `w`, `h`: the content box (px). `margin`: px to leave free above and below. `duration`: seconds. `code`: the
 * ruler of the monospaced font. */
export type Box = { w: number; h: number; margin: number; duration: number; measure: Measure; code: Measure };
export type Stage = Box & { L: Look };

/** A variant: window.CONTENT checked and laid out. `instants`: seconds at which, together, everything has shown. */
export type Screen = (content: unknown, stage: Stage) => { view: React.ReactElement; instants: number[] };

/** Stop the render with what to change in content.js. */
export const refuse = (why: string): never => {
  throw new Error(`content.js: ${why}`);
};

/** What content.js left in `win`: nothing when the browser could not read the file. `variant`: `code` is the one
 * written between backticks. */
export const contentOf = (win: { CONTENT?: unknown }, variant?: string) => {
  const ticks = variant === 'code' ? ', an unescaped backtick or ${ in the code (write \\` and \\${)' : '';
  return win.CONTENT === undefined ? refuse(`the file did not load: look for an unescaped quote in a text${ticks}, or a missing comma (it must set window.CONTENT)`) : win.CONTENT;
};

/** `value` as an object holding every `required` key and no key outside `required` and `optional`. */
export const fields = (value: unknown, where: string, required: string[], optional: string[] = []): Record<string, any> => {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) return refuse(`${where} must be an object`);
  for (const k of Object.keys(value)) if (![...required, ...optional].includes(k)) refuse(`${where}: unknown key "${k}" (known: ${[...required, ...optional].join(', ')})`);
  for (const [k, v] of Object.entries(value)) if (v === undefined) refuse(`${where}: "${k}" is undefined: look for a misspelt name in what it is set to`);
  for (const k of required) if (!(k in value)) refuse(`${where} needs "${k}"`);
  return value;
};

/** Refuses text under MIN_TEXT: `shown` is every text on screen at `t` seconds with its size (px). */
export const checkSizes = (shown: { text: string; size: number }[], t: number) => {
  for (const { text, size } of shown) if (size < MIN_TEXT) throw new Error(`screens: "${text}" is ${size} px at ${t} s, under the ${MIN_TEXT} px a phone needs`);
};

const greedy = (words: string[], width: (text: string) => number, max: number) => {
  const lines: string[] = [];
  for (const word of words) {
    const last = lines.length - 1;
    if (last >= 0 && width(`${lines[last]} ${word}`) <= max) lines[last] += ` ${word}`;
    else lines.push(word);
  }
  return lines;
};

const wordsOf = (text: string, width: (text: string) => number, max: number) => {
  const words = text.split(' ');
  const widest = Math.max(...words.map(width));
  if (widest > max) refuse(`"${text}" has a word wider than its line: shorten it`);
  return { words, widest };
};

/** `text` broken at its spaces, each line filled before the next one starts, as a terminal does. Refused when one word
 * alone is wider than `max`. */
export const fill = (text: string, size: number, measure: Measure, max: number) => {
  const width = (line: string) => measure(line, size);
  return greedy(wordsOf(text, width, max).words, width, max);
};

/** `text` broken at its spaces into as few lines as fit in `max`, evened out so the last one is not a lone word.
 * Refused when one word alone is wider. */
export const wrap = (text: string, size: number, measure: Measure, max: number) => {
  const width = (line: string) => measure(line, size);
  const { words, widest } = wordsOf(text, width, max);
  let lines = greedy(words, width, max);
  for (let w = max - size / 4; w >= widest; w -= size / 4) {
    const tighter = greedy(words, width, w);
    if (tighter.length > lines.length) break;
    lines = tighter;
  }
  return lines;
};
