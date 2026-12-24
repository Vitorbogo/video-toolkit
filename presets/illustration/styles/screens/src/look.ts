// The brand (assets/brand.css) as the components' Look: they blend colours, which needs the values, not var(--...).
import type { Look } from './cinetic/shared';
import { mixColor } from './cinetic/type';

export const brandLook = (): Look => {
  const css = getComputedStyle(document.documentElement);
  const slot = (name: string) => css.getPropertyValue(`--${name}`).trim();
  return {
    surface: slot('surface'), ink: slot('ink'), muted: slot('muted'), line: slot('line'), success: slot('success'), danger: slot('danger'),
    accent: slot('accent'), accentText: slot('accent-text'), accentInk: slot('accent-ink'),
    fill: mixColor(slot('surface'), slot('muted'), 0.24),
    font: '"brand-text"', code: '"screens-code"',
  };
};
