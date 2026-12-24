// Adapted from cinetic (MIT, Copyright (c) 2026 Leonxlnx; notice in THIRD_PARTY_LICENSES.md):
// https://github.com/Leonxlnx/cinetic
// skills/cinetic/kit/src/kit/library/hosts/VSCodeWindow.tsx at 3f7836b6b7b49f09c4b9768d8930b1ca8004164b
// Changed: a generic window (no VS Code menus, bars, icons, themes or explorer): the tab, the line numbers, the code and
// the highlight that grows over a line. Lines can be typed, added and removed (../code-plan.ts, ../code-motion.ts); the
// syntax colours are the brand's (../tokens.ts, ../colors.ts).
import React from 'react';
import { useFrame } from '../clock';
import { caretAt, fillsOf, markAt, rowsAt } from '../code-motion';
import type { CodePlan } from '../code-plan';
import { codeColors } from '../colors';
import { Icon } from '../icons';
import { type Token, tokenize } from '../tokens';
import { presence } from '../window';
import { CODE_STROKE, CODE_WEIGHT, type Look, surfaceStyle } from './shared';
import { chars, mixColor } from './type';

/** Every line's tokens: a removed line is read with the file as it was, the others with the file as it became. */
const tokensOf = ({ rows, file }: CodePlan): Token[][] => {
  const [was, is] = [rows.filter((r) => r.removed !== undefined || r.open < 0), rows.filter((r) => r.removed === undefined)].map((part) => {
    const lines = tokenize(part.map((r) => r.text), file);
    return new Map(part.map((r, i) => [r, lines[i]]));
  });
  return rows.map((r) => is.get(r) ?? was.get(r) ?? [{ text: r.text, kind: 'name' as const }]);
};

/** The first `n` characters of a line, coloured. */
const Tokens: React.FC<{ tokens: Token[]; n: number; colors: Record<Token['kind'], string> }> = ({ tokens, n, colors }) => {
  let left = n;
  return (
    <>
      {tokens.map((t, i) => {
        const part = left === Infinity ? t.text : chars(t.text).slice(0, left).join('');
        left -= chars(t.text).length;
        return part && left > -Infinity ? <span key={i} style={{ color: colors[t.kind] }}>{part}</span> : null;
      })}
    </>
  );
};

/** A code editor's window. Everything that changes in it is worked out in the plan; this draws a frame of it. */
export const CodeWindow: React.FC<{ L: Look; plan: CodePlan }> = ({ L, plan }) => {
  const frame = useFrame();
  const { win, m, file, rows, marks } = plan;
  const { ui } = win;
  const C = codeColors(L);
  const tokens = React.useMemo(() => tokensOf(plan), [plan]);
  const lines = rowsAt(plan, frame);
  const caret = caretAt(plan, frame);
  const strip = mixColor(L.surface, L.line, 0.45);
  const line: React.CSSProperties = { position: 'absolute', left: 0, right: 0 };
  return (
    <div style={{ ...surfaceStyle(L, ui * 0.9), position: 'absolute', left: win.x, top: plan.y, width: win.w, height: plan.h, ...presence(plan.enter, plan.leave, frame, ui) }}>
      <div style={{ ...line, top: 0, height: win.headH, boxSizing: 'border-box', background: strip, borderBottom: `2px solid ${L.line}`, display: 'flex', alignItems: 'center', fontSize: ui, whiteSpace: 'nowrap' }}>
        <div style={{ position: 'relative', alignSelf: 'stretch', marginBottom: -2, display: 'flex', alignItems: 'center', gap: ui * 0.4, padding: `0 ${win.headPad}px 2px`, background: L.surface, borderRight: `2px solid ${L.line}`, boxSizing: 'border-box' }}>
          <div style={{ ...line, top: 0, height: 4, background: L.accent }} />
          <div style={{ display: 'flex', color: L.muted }}><Icon name="file-code" size={ui * 0.95} /></div>
          {file}
        </div>
        <div style={{ marginLeft: 'auto', marginRight: win.headPad * 0.8, display: 'flex', color: L.muted }}><Icon name="ellipsis-vertical" size={ui * 0.95} /></div>
      </div>
      <div style={{ ...line, top: win.headH + m.padY, fontFamily: L.code, fontWeight: CODE_WEIGHT, fontVariantLigatures: 'none', fontSize: m.s, lineHeight: `${m.lineH}px`, whiteSpace: 'pre' }}>
        {rows.map((r, i) => {
          const { top, height, opacity, removed } = lines[i];
          return (
            <React.Fragment key={i}>
              {r.added !== undefined && <div style={{ ...line, top, height, background: C.added, opacity }} />}
              {removed > 0 && <div style={{ ...line, top, height, background: C.removed, opacity: removed }} />}
            </React.Fragment>
          );
        })}
        {marks.map((k, i) => {
          const { width, opacity } = markAt(k, frame);
          const top = lines[k.from].top;
          const [ground, bar] = k.tone === 'bad' ? [C.removed, L.danger] : k.tone === 'good' ? [C.added, L.success] : [C.band, L.accent];
          return width > 0 && opacity > 0 && (
            <div key={i} style={{ ...line, top, height: lines[k.to].top + lines[k.to].height - top, opacity }}>
              {fillsOf(k, lines).map((b) => (
                <div key={b.top} style={{ ...line, top: b.top - top, height: b.height, background: ground, opacity: b.opacity, transformOrigin: '0 50%', transform: `scaleX(${width})` }} />
              ))}
              <div style={{ position: 'absolute', left: 0, top: 0, bottom: 0, width: m.s * 0.16, background: bar }} />
            </div>
          );
        })}
        {rows.map((r, i) => {
          const { top, number, typed, opacity, removed } = lines[i];
          const sign = removed > 0 ? { icon: 'minus' as const, color: C.minus, opacity: removed } : { icon: 'plus' as const, color: C.plus, opacity: r.added === undefined ? 0 : opacity };
          return frame >= r.begun - 4 && (
            <div key={i} style={{ ...line, top, height: m.lineH }}>
              {number !== undefined && <span style={{ position: 'absolute', left: m.pad, width: plan.digits * m.cell, textAlign: 'right', color: C.lineNumber }}>{number}</span>}
              {sign.opacity > 0 && <span style={{ position: 'absolute', left: m.signX, width: m.cell, height: m.lineH, display: 'flex', alignItems: 'center', justifyContent: 'center', color: sign.color, opacity: sign.opacity }}><Icon name={sign.icon} size={m.s * 0.74} stroke={m.s * CODE_STROKE} /></span>}
              <span style={{ position: 'absolute', left: m.codeX, height: m.lineH, opacity }}>
                <Tokens tokens={tokens[i]} n={typed} colors={C.token} />
                {i === caret && <span style={{ position: 'absolute', marginLeft: 2, top: '50%', height: m.s * 1.1, marginTop: -m.s * 0.55, width: m.s * 0.09, borderRadius: m.s, background: L.accent }} />}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
};
