// Adapted from cinetic (MIT, Copyright (c) 2026 Leonxlnx; notice in THIRD_PARTY_LICENSES.md):
// https://github.com/Leonxlnx/cinetic
// skills/cinetic/kit/src/kit/library/ui/ChatThread.tsx at 3f7836b6b7b49f09c4b9768d8930b1ca8004164b
// Changed: its sizes and motion as plain functions of the frame, apart from the drawing (ChatThread.tsx); a message
// wraps; the thread fills from the top, and scrolls so that at rest no message is cut.
import { MIN_TEXT } from '../stage.ts';
import { at, ease, mix } from './motion.ts';

export type Msg = {
  me: boolean;
  text: string;
  /** The text on one line (px), as it is typed. */
  textW: number;
  /** The text as wrapped, and its widest line (px). */
  lines: string[];
  width: number;
  /** The frame it lands: sent, or the dots start turning into it. */
  f: number;
  /** Frames before `f` it starts being typed: the dots, or the composer. */
  lead: number;
  /** A sent message: the frame each character is typed on. */
  times: number[];
  /** Already in the thread when the window shows. */
  there: boolean;
};

const BORDER = 2;

/** Every size of the window, from the text size `s` and its width `w`. */
export const metrics = (s: number, w: number) => {
  const pad = s * 0.9;
  const face = s * 1.4;
  const headFace = s * 1.9;
  const button = s * 1.5;
  const padX = s * 0.8;
  const compH = s * 3;
  const fieldX = pad + button + s * 0.45;
  const inner = w - BORDER * 2;
  const fieldGap = s * 0.55;
  return {
    s, w, inner, border: BORDER, pad, face, headFace, button, padX, compH, fieldX, fieldGap,
    headH: s * 3.2,
    fieldH: s * 1.9,
    lineH: s * 1.3,
    padY: s * 0.45,
    small: MIN_TEXT,
    smallH: MIN_TEXT * 1.4,
    receivedX: pad + face + s * 0.4,
    dotsW: s * 3,
    /** Between two messages: of the same sender, and where the sender changes. */
    run: s * 0.25,
    turn: s * 0.6,
    /** Widest line of a received and of a sent message. */
    receivedW: inner - pad * 2 - face - s * 0.4 - padX * 2,
    sentW: inner - pad * 2 - s * 1.6 - padX * 2,
    nameW: inner - pad * 2 - s * 1.1 - headFace - button * 2 - s * 1.5,
    fieldW: inner - pad - fieldX - BORDER * 2 - padX - fieldGap - button - s * 0.2,
  };
};
export type Metrics = ReturnType<typeof metrics>;

export const bubbleH = (m: Metrics, lines: number) => m.lineH * lines + m.padY * 2;

/** Frames a sent message takes from the composer to its place, and the thread to make room for any message. */
export const TRAVEL = 14;
/** Frames the dots take to widen into their message. */
const WIDEN = 9;
/** Frames a bubble takes to grow from one line's height to its own. */
const GROW = 5;
/** Frames from the last message's landing to `read` showing. */
export const READ_AFTER = 20;

/** Where everything goes down the thread, in px from its top (before scrolling). */
export type Layout = {
  m: Metrics;
  msgs: Msg[];
  viewH: number;
  tops: number[];
  foots: number[];
  /** The thread's whole height, `read` included. */
  total: number;
  /** How far it has scrolled once each message is in: 0, or the foot of what has just gone, so nothing rests cut. */
  scrolls: number[];
};

export const layout = (m: Metrics, msgs: Msg[], day: boolean, read: boolean, viewH = Infinity): Layout => {
  const edge = m.pad * 0.8;
  const tops: number[] = [];
  const foots: number[] = [];
  const scrolls: number[] = [];
  const gone = day ? [edge + m.smallH] : [];
  let y = edge + (day ? m.smallH + m.s * 0.5 : 0);
  let end = y;
  msgs.forEach((msg, i) => {
    if (i) y += msg.me === msgs[i - 1].me ? m.run : m.turn;
    tops.push(y);
    y += bubbleH(m, msg.lines.length);
    foots.push(y);
    end = y + (read && i === msgs.length - 1 ? m.smallH : 0) + edge;
    // a little of the space under the last message is given up before a whole message has to go
    const need = end - viewH - m.s * 0.4;
    scrolls.push(need <= 0 ? 0 : gone.find((foot) => foot >= need) ?? need);
    gone.push(y);
  });
  return { m, msgs, viewH, tops, foots, total: end, scrolls };
};

/** The frame a message starts to take room: a sent one leaves the composer, a received one shows its dots. */
export const born = (msg: Msg) => msg.f - (msg.me ? 0 : msg.lead);

export const scrollAt = ({ msgs, scrolls }: Layout, frame: number) =>
  msgs.reduce((y, msg, i) => y + (scrolls[i] - (scrolls[i - 1] ?? 0)) * at(frame, born(msg), TRAVEL, ease.travel), 0);

/** The soft edge a message leaves through, no taller than the smallest space above a message at rest. */
export const fadeAt = (l: Layout, frame: number) => Math.min(scrollAt(l, frame), l.m.run);

/** The lines a bubble `h` px tall holds whole: one is never cut by its lower edge. */
const linesIn = (m: Metrics, h: number, lines: number) => Math.min(lines, Math.floor((h - m.padY) / m.lineH + 0.001));

/** A sent bubble on its way from the composer's field to its place, in px from the view's corner (not scrolled). */
export const sentAt = (l: Layout, i: number, frame: number) => {
  const { m, msgs, viewH, foots, scrolls } = l;
  const { f, width: textW, lines } = msgs[i];
  const p = at(frame, f, TRAVEL, ease.travel);
  const width = textW + m.padX * 2;
  const height = mix(at(frame, f, GROW), bubbleH(m, 1), bubbleH(m, lines.length));
  const foot = mix(p, viewH + m.compH / 2 + bubbleH(m, 1) / 2, foots[i] - scrolls[i]);
  return { left: mix(p, m.fieldX, m.inner - m.pad - width), top: foot - height, width, height, lines: linesIn(m, height, lines.length) };
};

/** Frames after a message is sent until its bubble is clear of the composer's field. */
export const clearOf = (l: Layout, i: number) => {
  const field = l.viewH + (l.m.compH - l.m.fieldH) / 2;
  let k = 0;
  while (k < TRAVEL) {
    const { top, height } = sentAt(l, i, l.msgs[i].f + k);
    if (top + height <= field) break;
    k++;
  }
  return k;
};

/** A received bubble: its size as the dots widen into it, and per line how far (px) its text shows, soft over `fade`. */
export const receivedAt = ({ m, msgs }: Layout, i: number, frame: number) => {
  const { f, lead, width: textW, lines } = msgs[i];
  const wide = (t: number) => (lead ? at(t, f, WIDEN, ease.travel) : 1);
  const p = wide(frame);
  const fade = m.padX;
  return {
    fade,
    width: mix(p, m.dotsW, textW + m.padX * 2),
    height: mix(lead ? at(frame, f, GROW) : 1, bubbleH(m, 1), bubbleH(m, lines.length)),
    // the text follows the bubble's own edge, so no letter is cut by it; each line two frames after the one above
    shown: lines.map((_, k) => wide(frame - k * 2) * (textW + fade)),
  };
};
