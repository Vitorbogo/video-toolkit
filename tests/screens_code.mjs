// tests/test_screens_code.py's other half: the `code` and `terminal` variants' plans and motion, the tokenizer and the
// colours, in plain Node.
import { answer, load, measure, source } from './screens_load.mjs';

const { planCode } = await source('code-plan.ts');
const { planTerminal } = await source('terminal-plan.ts');
const { caretAt, markAt, rowsAt } = await source('code-motion.ts');
const { tokenize } = await source('tokens.ts');
const { codeColors, contrast } = await source('colors.ts');

const codeFrame = (plan, f) => ({
  f, caret: caretAt(plan, f), marks: plan.marks.map((k) => markAt(k, f)),
  // JSON has no Infinity: a line nobody types is whole
  rows: rowsAt(plan, f).map((r, i) => ({ ...r, typed: Math.min(r.typed, [...plan.rows[i].text].length) })),
});

const contrasts = (L) => {
  const { band, added, removed, plus, minus, lineNumber, output, token } = codeColors(L);
  const out = {};
  for (const [name, c] of Object.entries({ plus, minus, lineNumber, output, ...token })) {
    for (const [on, g] of Object.entries({ surface: L.surface, band, added, removed })) out[`${name} on ${on}`] = contrast(c, g);
  }
  return out;
};

answer(({ variant, content, box, lines, file, brand }) => {
  if (lines) return tokenize(lines, file);
  if (brand) return contrasts(brand);
  const stage = { ...box, measure, code: measure };
  if (variant === 'terminal') return { plan: planTerminal(load(content), stage) };
  const plan = planCode(load(content), stage);
  return { plan, frames: Array.from({ length: Math.round(box.duration * 30) }, (_, f) => codeFrame(plan, f)) };
});
