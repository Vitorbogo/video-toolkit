// Adapted from cinetic (MIT, Copyright (c) 2026 Leonxlnx; notice in THIRD_PARTY_LICENSES.md):
// https://github.com/Leonxlnx/cinetic
// skills/cinetic/kit/src/kit/ui.tsx (Terminal, TermCmd) at 3f7836b6b7b49f09c4b9768d8930b1ca8004164b
// Changed: in the brand's colours; a line is there on its frame instead of starting then (../terminal-plan.ts); the
// prompt comes back after the output; success and errors carry a mark, not only a colour; a long line wraps.
import React from 'react';
import { useFrame } from '../clock';
import { codeColors } from '../colors';
import { Icon } from '../icons';
import { SHOW, type TerminalPlan } from '../terminal-plan';
import { presence } from '../window';
import { at, ease, mix } from './motion';
import { CODE_STROKE, CODE_WEIGHT, type Look, surfaceStyle } from './shared';
import { chars } from './type';

/** A terminal's window: commands typed at the prompt, and what they print. */
export const Terminal: React.FC<{ L: Look; plan: TerminalPlan }> = ({ L, plan }) => {
  const frame = useFrame();
  const { win, m, title, prompt, lines, back } = plan;
  const { ui } = win;
  const C = codeColors(L);
  const color = { run: L.ink, print: C.output, ok: C.plus, error: C.minus };
  const top = (row: number) => row * m.lineH;
  const line: React.CSSProperties = { position: 'absolute', left: m.pad, height: m.lineH };
  // a height of its own: empty, the cursor would hang from the line's top
  const text: React.CSSProperties = { position: 'absolute', left: m.promptW, height: m.lineH };
  const cursor = <span style={{ position: 'absolute', marginLeft: 1, top: '50%', height: m.s * 1.15, marginTop: -m.s * 0.575, width: m.cell * 0.9, background: L.accent }} />;
  const ask = <span style={{ color: C.token.keyword }}>{prompt}</span>;
  return (
    <div style={{ ...surfaceStyle(L, ui * 0.9), position: 'absolute', left: win.x, top: plan.y, width: win.w, height: plan.h, ...presence(plan.enter, plan.leave, frame, ui) }}>
      <div style={{ position: 'absolute', left: 0, right: 0, top: 0, height: win.headH, boxSizing: 'border-box', borderBottom: `2px solid ${L.line}`, display: 'flex', alignItems: 'center', gap: ui * 0.4, padding: `0 ${win.headPad}px`, fontSize: ui, whiteSpace: 'nowrap' }}>
        <div style={{ display: 'flex', color: L.muted }}><Icon name="terminal" size={ui * 0.95} /></div>
        {title}
        <div style={{ marginLeft: 'auto', marginRight: -win.headPad * 0.2, display: 'flex', color: L.muted }}><Icon name="ellipsis-vertical" size={ui * 0.95} /></div>
      </div>
      <div style={{ position: 'absolute', left: 0, right: 0, top: win.headH + m.padY, fontFamily: L.code, fontWeight: CODE_WEIGHT, fontVariantLigatures: 'none', fontSize: m.s, lineHeight: `${m.lineH}px`, whiteSpace: 'pre' }}>
        {lines.map((l, i) => {
          if (l.kind === 'run') {
            if (frame < l.shows) return null;
            const typed = l.rows.map((r, k) => (l.times.length ? chars(r).slice(0, l.times[k].filter((t) => frame >= t).length).join('') : r));
            const now = Math.max(0, typed.findLastIndex((r) => r));
            return l.rows.map((_, k) => (
              <div key={`${i}.${k}`} style={{ ...line, top: top(l.row + k) }}>
                {k === 0 && ask}
                <span style={{ ...text, color: color.run }}>
                  {typed[k]}
                  {k === now && frame < l.f && cursor}
                </span>
              </div>
            ));
          }
          const p = at(frame, l.shows, SHOW, ease.linear);
          const rise = mix(at(frame, l.shows, SHOW + 2), 8, 0);
          // none once settled: even at 0 px it leaves the text a shade off, or not, by the frames drawn before
          const moving: React.CSSProperties = rise > 0 ? { opacity: p, transform: `translateY(${rise}px)` } : {};
          return p > 0 && l.rows.map((r, k) => (
            <div key={`${i}.${k}`} style={{ ...line, top: top(l.row + k), ...moving, color: color[l.kind] }}>
              {k === 0 && l.kind !== 'print' && <span style={{ position: 'absolute', width: m.cell, height: m.lineH, display: 'flex', alignItems: 'center', justifyContent: 'center' }}><Icon name={l.kind === 'ok' ? 'check' : 'x'} size={m.s * 0.9} stroke={m.s * CODE_STROKE} /></span>}
              <span style={{ position: 'absolute', left: m.markW }}>{r}</span>
            </div>
          ));
        })}
        {back && frame >= back.f && <div style={{ ...line, top: top(back.row) }}>{ask}<span style={text}>{cursor}</span></div>}
      </div>
    </div>
  );
};
