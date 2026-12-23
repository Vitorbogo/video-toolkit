// The brand (assets/brand.css) as the components' Look: they blend colours, which needs the values, not var(--...).
import { mixColor } from './cinetic/type';
import type { Look } from './cinetic/shared';

const luminance = (c: string) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const contrast = (a: string, b: string) => {
  const [lo, hi] = [luminance(a), luminance(b)].sort((x, y) => x - y);
  return (hi + 0.05) / (lo + 0.05);
};

export const brandLook = (): Look => {
  const css = getComputedStyle(document.documentElement);
  const slot = (name: string) => css.getPropertyValue(`--${name}`).trim();
  const [ground, surface, ink, accent] = ['ground', 'surface', 'ink', 'accent'].map(slot);
  return {
    surface, ink, accent,
    muted: slot('muted'), line: slot('line'), success: slot('success'),
    fill: mixColor(surface, slot('muted'), 0.24),
    // the accent can be any colour: its text is whichever of the brand's two extremes reads better on it
    accentInk: contrast(ground, accent) > contrast(ink, accent) ? ground : ink,
    font: '"brand-text"',
  };
};
