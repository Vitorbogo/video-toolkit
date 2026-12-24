// Colours worked out from the brand's, each kept readable (4.5:1) on every ground it is drawn on. Plain functions of
// #RRGGBB strings: tests/test_screens_code.py measures them on a dark and a light brand.
import type { Look } from './cinetic/shared';
import { mixColor } from './cinetic/type.ts';

const luminance = (c: string) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
export const contrast = (a: string, b: string) => {
  const [lo, hi] = [luminance(a), luminance(b)].sort((x, y) => x - y);
  return (hi + 0.05) / (lo + 0.05);
};

/** `color`, moved towards the ink only as far as it takes to read on all the `grounds`. */
export const readable = (color: string, ink: string, grounds: string[]) => {
  for (let p = 0; p < 1; p += 0.05) {
    const c = mixColor(color, ink, p);
    if (grounds.every((g) => contrast(c, g) >= 4.5)) return c;
  }
  return ink;
};

export type Brand = Pick<Look, 'surface' | 'ink' | 'muted' | 'accentText' | 'success' | 'danger'>;

/** The editor's and the terminal's: grounds (a highlighted, an added and a removed line) and what is written on them. */
export const codeColors = (L: Brand) => {
  const band = mixColor(L.surface, L.muted, 0.22);
  const added = mixColor(L.surface, L.success, 0.16);
  const removed = mixColor(L.surface, L.danger, 0.18);
  const on = (c: string) => readable(c, L.ink, [L.surface, band, added, removed]);
  return {
    band, added, removed,
    plus: on(L.success),
    minus: on(L.danger),
    lineNumber: on(L.muted),
    /** A program's plain output. */
    output: on(mixColor(L.muted, L.ink, 0.45)),
    token: {
      name: L.ink,
      punct: on(mixColor(L.muted, L.ink, 0.45)),
      comment: on(L.muted),
      keyword: on(L.accentText),
      string: on(L.success),
      number: on(mixColor(L.accentText, L.ink, 0.5)),
    },
  };
};
export type CodeColors = ReturnType<typeof codeColors>;
