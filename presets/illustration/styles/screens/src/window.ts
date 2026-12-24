// What the editor and the terminal share: a window as wide as the content box allows, with rows of monospaced text in
// the largest size that fits them all.
import { at, ease, mix } from './cinetic/motion.ts';
import { frames } from './frame.ts';
import { type Box, MIN_TEXT } from './stage.ts';

/** The largest code on the vertical panel and on the 16:9 content box. */
const LARGEST = { narrow: 48, wide: 54 };
const BORDER = 2;
/** Frames for lines to move over and make room for others. */
export const OPEN = 8;

export const windowAt = ({ w: boxW, h: boxH, margin }: Box) => {
  const ui = Math.min(54, Math.max(44, Math.round(boxW / 20))); // the chat's text size, for the header
  const w = boxW - 80;
  const headH = ui * 2;
  return { ui, w, inner: w - BORDER * 2, x: (boxW - w) / 2, headH, headPad: ui * 0.8, border: BORDER, maxH: boxH - margin * 2, boxH };
};
export type WindowBox = ReturnType<typeof windowAt>;

/** Every size of the text area, from the text size. `cell`: one character. */
export const grid = (win: WindowBox, s: number, code: Box['code']) => {
  const lineH = Math.round(s * 1.45);
  const padY = s * 0.5;
  const height = (rows: number) => win.border * 2 + win.headH + padY * 2 + rows * lineH;
  return { s, cell: code('0', s), lineH, padY, height, rows: Math.floor((win.maxH - height(0)) / lineH) };
};
export type Grid = ReturnType<typeof grid>;

/** The largest size `fits` accepts, or undefined when not even MIN_TEXT does. */
export const largest = (box: Box, fits: (s: number) => boolean) => {
  for (let s = box.w > 1000 ? LARGEST.wide : LARGEST.narrow; s >= MIN_TEXT; s -= 2) if (fits(s)) return s;
  return undefined;
};

/** The window coming in and going, as the chat's does. Nothing in between: a transform, even of 0 px, leaves text a
 * shade off, or not, by the frames drawn before. */
export const presence = (enter: number | undefined, leave: number | undefined, frame: number, s: number) => {
  const come = enter === undefined ? 1 : at(frame, enter, 12);
  const go = leave === undefined ? 0 : at(frame, leave, 9, ease.in);
  if (come === 1 && go === 0) return {};
  return { opacity: Math.min(1, come * 2) * (1 - go), transform: `translateY(${mix(come, s, 0) + mix(go, 0, s)}px)` };
};

/** `enter` and `leave` as frames for presence(). */
export const inOut = (enter: number, leave: number | undefined) => ({
  enter: enter > 0 ? frames(enter) : undefined,
  leave: leave === undefined ? undefined : frames(leave),
});
