// tests/test_screens_chat.py's other half: runs the `chat` variant's plan and motion in plain Node, no browser and no
// packages. stdin: {content, ...} cases as JSON; stdout: per case the refusal's message, or what each frame shows.
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const src = new URL('../presets/illustration/styles/screens/src/', import.meta.url);
const { planChat } = await import(new URL('chat-plan.ts', src));
const { checkSizes, contentOf } = await import(new URL('stage.ts', src));
const { born, fadeAt, receivedAt, scrollAt, sentAt, TRAVEL } = await import(new URL('cinetic/thread.ts', src));

// Poppins Bold is about 0.6 em a character
const measure = (text, size) => [...text].length * size * 0.6;

/** content.js run as the page's script: a file with a syntax error leaves no CONTENT. */
const load = (js) => {
  const window = {};
  try {
    vm.runInNewContext(js, { window });
  } catch (e) {
    if (e.name !== 'SyntaxError') throw e;
  }
  return JSON.parse(JSON.stringify(contentOf(window)));
};

const frame = (plan, f) => {
  const { msgs } = plan;
  return {
    f, scroll: scrollAt(plan, f), fade: fadeAt(plan, f),
    // a message on its way from the composer, and one widening
    sent: msgs.flatMap((o, i) => (o.me && f >= o.f && f <= o.f + TRAVEL ? [{ i, ...sentAt(plan, i, f) }] : [])),
    received: msgs.flatMap((o, i) => (!o.me && !o.there && f >= o.f && f <= o.f + TRAVEL ? [{ i, ...receivedAt(plan, i, f) }] : [])),
  };
};

const run = ({ content, sizes, box }) => {
  try {
    if (sizes) return { ok: checkSizes(sizes, 1) ?? true };
    const plan = planChat(load(content), { ...box, measure });
    const all = Array.from({ length: Math.round(box.duration * 30) }, (_, f) => frame(plan, f));
    return { plan: { ...plan, born: plan.msgs.map(born), TRAVEL }, frames: all };
  } catch (e) {
    if (!/^(content\.js|screens): /.test(e.message)) throw e;
    return { refused: e.message };
  }
};

console.log(JSON.stringify(JSON.parse(readFileSync(0, 'utf8')).map(run)));
