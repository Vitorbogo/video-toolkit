// Adapted from cinetic (MIT, Copyright (c) 2026 Leonxlnx; notice in THIRD_PARTY_LICENSES.md):
// https://github.com/Leonxlnx/cinetic
// skills/cinetic/kit/src/kit/library/ui/_shared.tsx (Look, surfaceStyle, Presence, Caret, InkTyped) and Pointer.tsx (pressOf)
// at 3f7836b6b7b49f09c4b9768d8930b1ca8004164b
// Changed: flat (no shadow, no lit top edge); the Look holds only the brand's colours; no playback speed.
import React from 'react';
import { useFrame } from '../clock';
import { bezier } from '../frame';
import { at, ease } from './motion';
import { chars, mixColor } from './type';

/** What the components draw with: #RRGGBB colours and a font family (../look.ts fills it from the brand). */
export type Look = {
  surface: string;
  ink: string;
  muted: string;
  line: string;
  /** A quiet fill on the surface: a received bubble, a round button. */
  fill: string;
  accent: string;
  /** The accent as text: the brand's --accent-text. */
  accentText: string;
  /** Text and icons on the accent. */
  accentInk: string;
  success: string;
  danger: string;
  font: string;
  /** The monospaced font, the style's own (example.html). */
  code: string;
};

/** The one weight of the code font in assets/. */
export const CODE_WEIGHT = 600;
/** The width of its strokes, in em: what a sign or a mark beside the code is drawn with. */
export const CODE_STROKE = 0.11;

/** The surface of a window. */
export const surfaceStyle = (L: Look, radius: number): React.CSSProperties => ({
  background: L.surface,
  borderRadius: radius,
  border: `2px solid ${L.line}`,
  color: L.ink,
  fontFamily: L.font,
  fontWeight: 700,
  boxSizing: 'border-box',
  overflow: 'hidden',
});

/** A presence dot ringed in the surface, for the corner of an avatar of `size`. */
export const Presence: React.FC<{ L: Look; size: number }> = ({ L, size }) => (
  <div style={{ position: 'absolute', right: -size * 0.05, bottom: -size * 0.05, width: size * 0.26, height: size * 0.26, borderRadius: size, background: L.success, border: `${size * 0.06}px solid ${L.surface}`, boxSizing: 'content-box' }} />
);

/** A text caret: solid while typing, blinking (15 f) from `since` on. */
export const Caret: React.FC<{ color: string; height: number; since: number }> = ({ color, height, since }) => {
  const frame = useFrame();
  const on = frame < since || Math.floor((frame - since) / 15) % 2 === 0;
  return <span style={{ display: 'inline-block', width: height * 0.1, height, marginLeft: height * 0.06, verticalAlign: 'middle', transform: `translateY(-${height * 0.06}px)`, borderRadius: height, background: color, opacity: on ? 1 : 0 }} />;
};

/** Typed text: each character appears on its frame in `born` and cools to `color` over 6 frames. */
export const InkTyped: React.FC<{ text: string; times: number[]; color: string; born: string }> = ({ text, times, color, born }) => {
  const frame = useFrame();
  return (
    <>
      {chars(text).map((c, i) => (frame >= times[i] ? <span key={i} style={{ color: mixColor(born, color, at(frame, times[i], 6, ease.linear)) }}>{c}</span> : null))}
    </>
  );
};

const release = bezier(0.3, 1.5, 0.5, 1);

/** A press at frame `f`: 0..1, in over 3 frames, springing back over 7. */
export const pressOf = (frame: number, f: number) => Math.max(0, at(frame, f - 3, 3) - at(frame, f, 7, release));
