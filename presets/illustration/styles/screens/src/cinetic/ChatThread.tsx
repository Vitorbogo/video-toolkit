// Adapted from cinetic (MIT, Copyright (c) 2026 Leonxlnx; notice in THIRD_PARTY_LICENSES.md):
// https://github.com/Leonxlnx/cinetic
// skills/cinetic/kit/src/kit/library/ui/ChatThread.tsx at 3f7836b6b7b49f09c4b9768d8930b1ca8004164b
// Changed: flat (no glow under a sent bubble, no gradient, no blur); a message wraps; the thread fills from the top
// and scrolls only once full; an icon for the avatar's initials; every word is a prop; no zoom, push, speed or logo.
import React from 'react';
import { useFrame } from '../frame';
import { Icon, type IconName } from '../icons';
import { MIN_TEXT } from '../stage';
import { at, clamp, ease, mix, springAt } from './motion';
import { Caret, InkTyped, type Look, Presence, pressOf, surfaceStyle } from './shared';
import { mixColor } from './type';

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

/** Every size of the window, from the text size `s` and its width `w`. */
export const metrics = (s: number, w: number) => {
  const pad = s * 0.9;
  const face = s * 1.4;
  const headFace = s * 1.9;
  const button = s * 1.5;
  const padX = s * 0.8;
  const compH = s * 3;
  const fieldX = pad + button + s * 0.45;
  return {
    s, w, pad, face, headFace, button, padX, compH, fieldX,
    headH: s * 3.2,
    lineH: s * 1.3,
    padY: s * 0.45,
    small: MIN_TEXT,
    smallH: MIN_TEXT * 1.4,
    receivedX: pad + face + s * 0.4,
    /** Widest line of a received and of a sent message. */
    receivedW: w - pad * 2 - face - s * 0.4 - padX * 2,
    sentW: w - pad * 2 - s * 1.6 - padX * 2,
    nameW: w - pad * 2 - s * 1.1 - headFace - button * 2 - s * 1.5,
    fieldW: w - pad - fieldX - s * 2.8 - 4,
  };
};
type Metrics = ReturnType<typeof metrics>;

const bubbleH = (m: Metrics, lines: number) => m.lineH * lines + m.padY * 2;
/** The space above a message: small inside a run of the same sender, larger where the sender changes. */
const above = (m: Metrics, msgs: Msg[], i: number) => (i === 0 ? 0 : msgs[i].me === msgs[i - 1].me ? m.s * 0.25 : m.s * 0.6);
const dayH = (m: Metrics) => m.smallH + m.s * 0.5;

/** The thread's height once every message is in: the window's, between the header and the composer. */
export const threadHeight = (m: Metrics, msgs: Msg[], day: boolean, read: boolean) =>
  m.pad * 1.6 + (day ? dayH(m) : 0) + msgs.reduce((h, x, i) => h + above(m, msgs, i) + bubbleH(m, x.lines.length), 0) + (read ? m.smallH : 0);

/** Frames a sent message takes from the composer to its place. */
const TRAVEL = 14;

const wipe = (p: number) => `linear-gradient(90deg, black ${mix(p, -30, 100)}%, transparent ${mix(p, 0, 130)}%)`;

const Face: React.FC<{ L: Look; icon: IconName; size: number }> = ({ L, icon, size }) => (
  <div style={{ width: size, height: size, borderRadius: size, flexShrink: 0, background: mixColor(L.surface, L.muted, 0.45), color: L.ink, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
    <Icon name={icon} size={size * 0.58} />
  </div>
);

/** The sender's side has the tight bottom corner. */
const bubble = (m: Metrics, me: boolean): React.CSSProperties => ({
  position: 'absolute', borderRadius: m.s * 0.95, [me ? 'borderBottomRightRadius' : 'borderBottomLeftRadius']: m.s * 0.25, padding: `${m.padY}px ${m.padX}px`, boxSizing: 'border-box', overflow: 'hidden',
  fontSize: m.s, lineHeight: `${m.lineH}px`, whiteSpace: 'pre',
});

/** Travels from the composer's field to its place at the right, its fill turning into the accent as it leaves. */
const Sent: React.FC<{ L: Look; m: Metrics; msg: Msg; top: number; from: number }> = ({ L, m, msg, top, from }) => {
  const frame = useFrame();
  const p = at(frame, msg.f, TRAVEL, ease.travel);
  const lit = at(frame, msg.f, 5, ease.linear); // well before it lands: halfway, text and fill are too close to read
  const width = msg.width + m.padX * 2;
  const h = bubbleH(m, msg.lines.length);
  return (
    <div style={{ ...bubble(m, true), left: mix(p, m.fieldX, m.w - m.pad - width), top: mix(p, from - h, top), width, height: h, background: mixColor(L.fill, L.accent, lit), color: mixColor(L.ink, L.accentInk, lit) }}>
      {msg.lines.map((l, i) => <div key={i}>{l}</div>)}
    </div>
  );
};

/** Bouncing dots that widen into the message, its words wiping in from the left. */
const Received: React.FC<{ L: Look; m: Metrics; msg: Msg; top: number; h: number; landed: number }> = ({ L, m, msg, top, h, landed }) => {
  const frame = useFrame();
  const born = msg.f - msg.lead;
  const pop = at(frame, born, 7);
  const dotsW = m.s * 3;
  const width = mix(msg.lead ? landed : 1, dotsW, msg.width + m.padX * 2);
  return (
    <div style={{ ...bubble(m, false), left: m.receivedX, top, width, height: h, background: L.fill, transform: `scale(${mix(pop, 0.6, 1)})`, transformOrigin: '0 100%', opacity: clamp(pop * 2) }}>
      {landed < 1 && msg.lead > 0 && (
        <div style={{ position: 'absolute', left: 0, top: 0, width: dotsW, height: bubbleH(m, 1), display: 'flex', alignItems: 'center', justifyContent: 'center', gap: m.s * 0.26, opacity: 1 - clamp(landed * 2) }}>
          {[0, 1, 2].map((k) => {
            const up = Math.max(0, Math.sin((frame - born) / 3.2 - k * 0.9));
            return <div key={k} style={{ width: m.s * 0.36, height: m.s * 0.36, borderRadius: m.s, background: mixColor(L.muted, L.ink, up * 0.6), transform: `translateY(${-up * m.s * 0.18}px)` }} />;
          })}
        </div>
      )}
      {frame >= msg.f && msg.lines.map((l, i) => <div key={i} style={{ color: L.ink, width: 'max-content', WebkitMaskImage: wipe(at(frame, msg.f + 1 + i * 3, 9)) }}>{l}</div>)}
    </div>
  );
};

/**
 * A chat in its window: header, thread, composer. A received message is announced by bouncing dots, and the same bubble
 * widens into it; a sent one is typed in the composer and travels from the field to its place. The window's top-left
 * corner is at `x`, `y`; `enter` and `leave` are the frames it comes in on and goes, left out: always there.
 */
export const ChatThread: React.FC<{
  L: Look;
  m: Metrics;
  x: number;
  y: number;
  h: number;
  msgs: Msg[];
  person: string;
  avatar: IconName;
  placeholder: string;
  status?: string;
  /** Takes the status's place while the other side's dots bounce. */
  typing?: string;
  day?: string;
  read?: string;
  enter?: number;
  leave?: number;
}> = ({ L, m, x, y, h, msgs, person, avatar, placeholder, status, typing, day, read, enter, leave }) => {
  const frame = useFrame();
  const { s } = m;
  const viewH = h - m.headH - m.compH;
  const fieldBottom = viewH + m.compH / 2 + s * 0.95; // in the thread's coordinates: Sent starts with its foot there

  // down the thread: each message opens its slot as it arrives, and one avatar slides along each received run
  let bottom = m.pad * 0.8 + (day ? dayH(m) : 0);
  const runs: { first: Msg; bottom: number }[] = [];
  const slots = msgs.map((msg, i) => {
    const open = at(frame, msg.f - (msg.me ? 0 : msg.lead), 10);
    const landed = at(frame, msg.f, 9, ease.travel);
    const full = bubbleH(m, msg.lines.length);
    const slotH = msg.me || !msg.lead ? full : mix(landed, bubbleH(m, 1), full);
    const top = bottom + above(m, msgs, i);
    const shown = frame >= msg.f - (msg.me ? 0 : msg.lead);
    bottom += (above(m, msgs, i) + slotH) * open;
    if (shown && !msg.me) {
      if (i === 0 || msgs[i - 1].me) runs.push({ first: msg, bottom: top + slotH });
      else runs[runs.length - 1].bottom = bottom;
    }
    return { msg, top, h: slotH, landed, shown };
  });
  const last = msgs[msgs.length - 1];
  const readP = read ? at(frame, last.f + 20, 8) : 0;
  const scroll = Math.max(0, bottom + m.smallH * readP + m.pad * 0.8 - viewH);
  // on its way from the composer it is drawn over it; once in place, inside the thread, which clips and scrolls
  const travels = (o: Msg) => o.me && frame < o.f + TRAVEL;

  const mine = msgs.find((o) => o.me && !o.there && frame >= o.f - o.lead && frame < o.f);
  const typed = mine ? mine.times.filter((k) => frame >= k).length : 0;
  const press = mine ? pressOf(frame, mine.f - 3) : 0;
  const theirs = msgs.some((o) => !o.me && !o.there && frame >= o.f - o.lead && frame < o.f);

  const come = enter === undefined ? 1 : at(frame, enter, 12);
  const go = leave === undefined ? 0 : at(frame, leave, 9, ease.in);
  const row: React.CSSProperties = { position: 'absolute', left: 0, right: 0, display: 'flex', alignItems: 'center', padding: `0 ${m.pad}px`, boxSizing: 'border-box' };
  const disc: React.CSSProperties = { width: m.button, height: m.button, borderRadius: s, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0, color: L.muted };
  return (
    <div style={{ ...surfaceStyle(L, s * 0.9), position: 'absolute', left: x, top: y, width: m.w, height: h, opacity: clamp(come * 2) * (1 - go), transform: `translateY(${mix(come, s, 0) + mix(go, 0, s)}px)` }}>
      <div style={{ position: 'absolute', left: 0, right: 0, top: m.headH, bottom: 0, overflow: 'hidden' }}>
        {/* once it scrolls, a message leaves through a soft edge, not cut in half by the header */}
        <div style={{ position: 'absolute', inset: 0, WebkitMaskImage: scroll > 0 ? `linear-gradient(to bottom, transparent, black ${Math.min(scroll, s * 0.9)}px)` : undefined }}>
          <div style={{ position: 'absolute', inset: 0, transform: `translateY(${-scroll}px)` }}>
            {day && (
              <div style={{ ...row, top: m.pad * 0.8, height: m.smallH, gap: s * 0.6, fontSize: m.small, color: L.muted, whiteSpace: 'nowrap' }}>
                <div style={{ flex: 1, height: 2, background: L.line }} />
                {day}
                <div style={{ flex: 1, height: 2, background: L.line }} />
              </div>
            )}
            {runs.map((run, i) => (
              <div key={i} style={{ position: 'absolute', left: m.pad, top: run.bottom - m.face, transform: `scale(${springAt(frame, run.first.f - run.first.lead + 2)})` }}>
                <Face L={L} icon={avatar} size={m.face} />
              </div>
            ))}
            {slots.map((o, i) => o.shown && !travels(o.msg) && (o.msg.me
              ? <Sent key={i} L={L} m={m} msg={o.msg} top={o.top} from={0} />
              : <Received key={i} L={L} m={m} msg={o.msg} top={o.top} h={o.h} landed={o.landed} />))}
            {readP > 0 && <div style={{ ...row, justifyContent: 'flex-end', top: bottom, height: m.smallH, fontSize: m.small, color: L.muted, opacity: readP }}>{read}</div>}
          </div>
        </div>
      </div>
      <div style={{ ...row, top: 0, height: m.headH, gap: s * 0.5, background: L.surface, borderBottom: `2px solid ${L.line}` }}>
        <div style={{ color: L.muted, marginLeft: -s * 0.2 }}><Icon name="chevron-left" size={s * 1.1} /></div>
        <div style={{ position: 'relative' }}>
          <Face L={L} icon={avatar} size={m.headFace} />
          {status && <Presence L={L} size={m.headFace} />}
        </div>
        <div style={{ flex: 1, whiteSpace: 'nowrap', lineHeight: 1.25 }}>
          <div style={{ fontSize: s }}>{person}</div>
          {status && <div style={{ fontSize: m.small, color: L.muted }}>{theirs && typing ? typing : status}</div>}
        </div>
        <div style={disc}><Icon name="search" size={s * 0.95} /></div>
        <div style={{ ...disc, marginLeft: -s * 0.4, marginRight: -s * 0.4 }}><Icon name="ellipsis-vertical" size={s * 0.95} /></div>
      </div>
      <div style={{ ...row, bottom: 0, height: m.compH, gap: s * 0.45, background: L.surface, borderTop: `2px solid ${L.line}` }}>
        <div style={{ ...disc, background: L.fill }}><Icon name="plus" size={s * 0.9} /></div>
        <div style={{ flex: 1, height: s * 1.9, borderRadius: s, border: `2px solid ${L.line}`, display: 'flex', alignItems: 'center', padding: `0 ${s * 0.2}px 0 ${m.padX}px`, boxSizing: 'border-box', fontSize: s, minWidth: 0 }}>
          {/* a text longer than the field shows its end, as in a real one: the span overflows to the left */}
          <div style={{ width: m.fieldW, marginRight: s * 0.3, overflow: 'hidden', display: 'flex', justifyContent: 'flex-end', whiteSpace: 'pre', WebkitMaskImage: mine && (mine.textW * typed) / mine.times.length > m.fieldW ? `linear-gradient(90deg, transparent, black ${s * 0.5}px)` : undefined }}>
            <span style={{ flex: '1 0 auto' }}>
              {typed > 0 ? <InkTyped text={mine!.text} times={mine!.times} color={L.ink} born={L.accent} /> : !mine && <span style={{ color: L.muted }}>{placeholder}</span>}
              {mine && <Caret color={L.accent} height={s * 1.05} since={mine.times[mine.times.length - 1] + 2} />}
            </span>
          </div>
          <div style={{ ...disc, marginLeft: 'auto', background: typed ? L.accent : L.fill, color: typed ? L.accentInk : L.muted, transform: `scale(${1 - press * 0.12})` }}><Icon name="arrow-up" size={s * 0.9} /></div>
        </div>
      </div>
      <div style={{ position: 'absolute', left: 0, right: 0, top: m.headH }}>
        {slots.map((o, i) => o.shown && travels(o.msg) && <Sent key={i} L={L} m={m} msg={o.msg} top={o.top - scroll} from={fieldBottom} />)}
      </div>
    </div>
  );
};
