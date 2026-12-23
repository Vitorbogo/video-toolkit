// Adapted from cinetic (MIT, Copyright (c) 2026 Leonxlnx; notice in THIRD_PARTY_LICENSES.md):
// https://github.com/Leonxlnx/cinetic
// skills/cinetic/kit/src/kit/library/ui/ChatThread.tsx at 3f7836b6b7b49f09c4b9768d8930b1ca8004164b
// Changed: flat (no glow under a sent bubble, no gradient, no blur); sizes and motion in thread.ts; an icon for the
// avatar's initials; every word is a prop; no zoom, push, speed or logo.
import React from 'react';
import type { ChatPlan } from '../chat-plan';
import { useFrame } from '../clock';
import { Icon, type IconName } from '../icons';
import { at, clamp, ease, mix, springAt } from './motion';
import { Caret, InkTyped, type Look, Presence, pressOf, surfaceStyle } from './shared';
import { born, bubbleH, fadeAt, type Metrics, type Msg, READ_AFTER, receivedAt, scrollAt, sentAt, TRAVEL } from './thread';
import { mixColor } from './type';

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

/** In the accent from the composer to its place: a fill that turned into it would pass through the text's own tone. */
const Sent: React.FC<{ L: Look; m: Metrics; msg: Msg; box: ReturnType<typeof sentAt> }> = ({ L, m, msg, box: { lines, ...box } }) => (
  <div style={{ ...bubble(m, true), ...box, background: L.accent, color: L.accentInk }}>
    {msg.lines.slice(0, lines).map((l, i) => <div key={i}>{l}</div>)}
  </div>
);

/** Bouncing dots that widen into the message, its words following the edge. */
const Received: React.FC<{ L: Look; m: Metrics; msg: Msg; top: number; box: ReturnType<typeof receivedAt> }> = ({ L, m, msg, top, box }) => {
  const frame = useFrame();
  const pop = at(frame, born(msg), 7);
  return (
    <div style={{ ...bubble(m, false), left: m.receivedX, top, width: box.width, height: box.height, background: L.fill, transform: `scale(${mix(pop, 0.6, 1)})`, transformOrigin: '0 100%', opacity: clamp(pop * 2) }}>
      {frame < msg.f + 1 && (
        <div style={{ position: 'absolute', left: 0, top: 0, width: m.dotsW, height: bubbleH(m, 1), display: 'flex', alignItems: 'center', justifyContent: 'center', gap: m.s * 0.26, opacity: 1 - at(frame, msg.f - 2, 3, ease.linear) }}>
          {[0, 1, 2].map((k) => {
            const up = Math.max(0, Math.sin((frame - born(msg)) / 3.2 - k * 0.9));
            return <div key={k} style={{ width: m.s * 0.36, height: m.s * 0.36, borderRadius: m.s, background: mixColor(L.muted, L.ink, up * 0.6), transform: `translateY(${-up * m.s * 0.18}px)` }} />;
          })}
        </div>
      )}
      {frame >= msg.f && msg.lines.map((l, i) => (
        <div key={i} style={{ color: L.ink, width: msg.width + box.fade, WebkitMaskImage: `linear-gradient(90deg, black ${box.shown[i] - box.fade}px, transparent ${box.shown[i]}px)` }}>{l}</div>
      ))}
    </div>
  );
};

/**
 * A chat in its window: header, thread, composer. A received message is announced by bouncing dots, and the same bubble
 * widens into it; a sent one is typed in the composer and travels from the field to its place.
 */
export const ChatThread: React.FC<{ L: Look; plan: ChatPlan }> = ({ L, plan }) => {
  const frame = useFrame();
  const { m, msgs, viewH, tops, foots, person, placeholder, status, typing, day, read, enter, leave } = plan;
  const { s } = m;
  const avatar = plan.avatar as IconName;
  const scroll = scrollAt(plan, frame);
  const fade = fadeAt(plan, frame);
  const shown = (o: Msg) => frame >= born(o);
  // on its way from the composer a bubble is drawn over it; once in place, inside the thread, which clips and scrolls
  const travels = (o: Msg) => o.me && shown(o) && frame < o.f + TRAVEL;

  // one avatar slides along each received run
  const runs: { first: Msg; foot: number }[] = [];
  msgs.forEach((o, i) => {
    if (o.me || !shown(o)) return;
    const foot = tops[i] + receivedAt(plan, i, frame).height;
    if (i === 0 || msgs[i - 1].me) runs.push({ first: o, foot });
    else runs[runs.length - 1].foot = mix(at(frame, born(o), 10), runs[runs.length - 1].foot, foot);
  });
  const last = msgs.length - 1;
  const readP = read ? at(frame, msgs[last].f + READ_AFTER, 8) : 0;

  const mine = msgs.find((o) => o.me && !o.there && frame >= o.f - o.lead && frame < o.f);
  const typed = mine ? mine.times.filter((k) => frame >= k).length : 0;
  const press = mine ? pressOf(frame, mine.f - 3) : 0;
  const theirs = msgs.some((o) => !o.me && !o.there && frame >= born(o) && frame < o.f);
  const sent = msgs.findLastIndex((o) => o.me && !o.there && frame >= o.f);
  const empty = sent < 0 ? 1 : at(frame, plan.cleared[sent], 4, ease.linear);

  const come = enter === undefined ? 1 : at(frame, enter, 12);
  const go = leave === undefined ? 0 : at(frame, leave, 9, ease.in);
  const row: React.CSSProperties = { position: 'absolute', left: 0, right: 0, display: 'flex', alignItems: 'center', padding: `0 ${m.pad}px`, boxSizing: 'border-box' };
  const disc: React.CSSProperties = { width: m.button, height: m.button, borderRadius: s, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0, color: L.muted };
  return (
    <div style={{ ...surfaceStyle(L, s * 0.9), position: 'absolute', left: plan.x, top: plan.y, width: m.w, height: plan.h, opacity: clamp(come * 2) * (1 - go), transform: `translateY(${mix(come, s, 0) + mix(go, 0, s)}px)` }}>
      <div style={{ position: 'absolute', left: 0, right: 0, top: m.headH, height: viewH, overflow: 'hidden', WebkitMaskImage: fade > 0 ? `linear-gradient(to bottom, transparent, black ${fade}px)` : undefined }}>
        <div style={{ position: 'absolute', inset: 0, transform: `translateY(${-scroll}px)` }}>
          {day && (
            <div style={{ ...row, top: m.pad * 0.8, height: m.smallH, gap: s * 0.6, fontSize: m.small, color: L.muted, whiteSpace: 'nowrap' }}>
              <div style={{ flex: 1, height: 2, background: L.line }} />
              {day}
              <div style={{ flex: 1, height: 2, background: L.line }} />
            </div>
          )}
          {runs.map((run, i) => (
            <div key={i} style={{ position: 'absolute', left: m.pad, top: run.foot - m.face, transform: `scale(${springAt(frame, born(run.first) + 2)})` }}>
              <Face L={L} icon={avatar} size={m.face} />
            </div>
          ))}
          {msgs.map((o, i) => shown(o) && !travels(o) && (o.me
            ? <Sent key={i} L={L} m={m} msg={o} box={{ ...sentAt(plan, i, frame), top: tops[i] }} />
            : <Received key={i} L={L} m={m} msg={o} top={tops[i]} box={receivedAt(plan, i, frame)} />))}
          {readP > 0 && <div style={{ ...row, justifyContent: 'flex-end', top: foots[last], height: m.smallH, fontSize: m.small, color: L.muted, opacity: readP }}>{read}</div>}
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
        <div style={{ flex: 1, height: m.fieldH, borderRadius: s, border: `${m.border}px solid ${L.line}`, display: 'flex', alignItems: 'center', padding: `0 ${s * 0.2}px 0 ${m.padX}px`, boxSizing: 'border-box', fontSize: s, minWidth: 0 }}>
          {/* a text longer than the field shows its end, as in a real one: the span overflows to the left */}
          <div style={{ width: m.fieldW, marginRight: m.fieldGap, overflow: 'hidden', display: 'flex', justifyContent: 'flex-end', whiteSpace: 'pre', WebkitMaskImage: mine && (mine.textW * typed) / mine.times.length > m.fieldW ? `linear-gradient(90deg, transparent, black ${s * 0.5}px)` : undefined }}>
            <span style={{ flex: '1 0 auto' }}>
              {typed > 0 ? <InkTyped text={mine!.text} times={mine!.times} color={L.ink} born={L.accent} /> : !mine && <span style={{ color: L.muted, opacity: empty }}>{placeholder}</span>}
              {mine && <Caret color={L.accent} height={s * 1.05} since={mine.times[mine.times.length - 1] + 2} />}
            </span>
          </div>
          <div style={{ ...disc, marginLeft: 'auto', background: typed ? L.accent : L.fill, color: typed ? L.accentInk : L.muted, transform: `scale(${1 - press * 0.12})` }}><Icon name="arrow-up" size={s * 0.9} /></div>
        </div>
      </div>
      <div style={{ position: 'absolute', left: 0, right: 0, top: m.headH }}>
        {msgs.map((o, i) => travels(o) && <Sent key={i} L={L} m={m} msg={o} box={sentAt(plan, i, frame)} />)}
      </div>
    </div>
  );
};
