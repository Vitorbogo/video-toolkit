// Adapted from cinetic (MIT, Copyright (c) 2026 Leonxlnx; notice in THIRD_PARTY_LICENSES.md):
// https://github.com/Leonxlnx/cinetic
// skills/cinetic/kit/src/kit/type.tsx at 3f7836b6b7b49f09c4b9768d8930b1ca8004164b
// Changed: only mixColor and typingTimes; mixColor takes #RRGGBB (the brand's format); typingTimes has no "burst" and
// counts an emoji as one character.
import { FPS } from '../frame.ts';
import { clamp, rand } from './motion.ts';

const rgbOf = (c: string) => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16));

/** Blend two #RRGGBB colours, as #RRGGBB: p 0 gives a, 1 gives b. */
export const mixColor = (a: string, b: string, p: number) => {
  const B = rgbOf(b);
  return '#' + rgbOf(a).map((v, i) => Math.round(v + (B[i] - v) * clamp(p)).toString(16).padStart(2, '0')).join('');
};

/** What a reader sees as characters: an emoji made of several code points is one. */
export const chars = (text: string) => Array.from(new Intl.Segmenter().segment(text), (g) => g.segment);

/**
 * The frame each character of `text` appears on, from 0, at about `cps` characters a second: an uneven, human pace
 * with a pause after a space and a longer one after a comma or a period.
 */
export const typingTimes = (text: string, cps: number, seed: number) => {
  const per = FPS / cps;
  let t = 0;
  return chars(text).map((c, i) => {
    t += per + (rand(i * 7.3 + seed) - 0.5) * per * 0.9 + (c === ' ' ? per * 0.6 : c === ',' || c === '.' ? per * 2.5 : 0);
    return t;
  });
};
