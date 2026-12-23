// What page.tsx gives every variant (the content box, the brand, the duration) and what it wants back, plus text
// measured in the brand's font.
import type React from 'react';
import type { Look } from './cinetic/shared';

/** The smallest text (px) that reads on a phone: page.tsx refuses anything smaller on screen. */
export const MIN_TEXT = 40;

export type Stage = { L: Look; /** The content box (px). */ w: number; h: number; /** Seconds. */ duration: number };

/** A variant: window.CONTENT checked and laid out. `instants`: seconds at which, together, everything has shown. */
export type Screen = (content: unknown, stage: Stage) => { view: React.ReactElement; instants: number[] };

/** Stop the render with what to change in content.js. */
export const refuse = (why: string): never => {
  throw new Error(`content.js: ${why}`);
};

/** `value` as an object holding every `required` key and no key outside `required` and `optional`. */
export const fields = (value: unknown, where: string, required: string[], optional: string[] = []): Record<string, any> => {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) return refuse(`${where} must be an object`);
  for (const k of Object.keys(value)) if (![...required, ...optional].includes(k)) refuse(`${where}: unknown key "${k}" (known: ${[...required, ...optional].join(', ')})`);
  for (const k of required) if (!(k in value)) refuse(`${where} needs "${k}"`);
  return value;
};

const ctx = document.createElement('canvas').getContext('2d')!;

/** Width (px) of one line of text. Only once the brand's fonts have loaded (page.tsx waits for them). */
export const textWidth = (text: string, size: number, font: string) => {
  ctx.font = `700 ${size}px ${font}`;
  return ctx.measureText(text).width;
};

const greedy = (words: string[], size: number, font: string, max: number) => {
  const lines: string[] = [];
  for (const word of words) {
    const last = lines.length - 1;
    if (last >= 0 && textWidth(`${lines[last]} ${word}`, size, font) <= max) lines[last] += ` ${word}`;
    else lines.push(word);
  }
  return lines;
};

/** `text` broken at its spaces into as few lines as fit in `max`, evened out so the last one is not a lone word.
 * Refused when one word alone is wider. */
export const wrap = (text: string, size: number, font: string, max: number) => {
  const words = text.split(/\s+/);
  const widest = Math.max(...words.map((word) => textWidth(word, size, font)));
  if (widest > max) refuse(`"${text}" has a word wider than its line: shorten it`);
  let lines = greedy(words, size, font, max);
  for (let w = max - size / 4; w >= widest; w -= size / 4) {
    const tighter = greedy(words, size, font, w);
    if (tighter.length > lines.length) break;
    lines = tighter;
  }
  return lines;
};
