// tests/test_screens_chat.py's other half: runs the `chat` variant's plan and motion in plain Node, no browser and no
// packages. stdin: {content, ...} cases as JSON; stdout: per case the refusal's message, or what each frame shows.
import { answer, load, measure, source } from './screens_load.mjs';

const { planChat } = await source('chat-plan.ts');
const { checkSizes } = await source('stage.ts');
const { born, fadeAt, receivedAt, scrollAt, sentAt, TRAVEL } = await source('cinetic/thread.ts');

const frame = (plan, f) => {
  const { msgs } = plan;
  return {
    f, scroll: scrollAt(plan, f), fade: fadeAt(plan, f),
    // a message on its way from the composer, and one widening
    sent: msgs.flatMap((o, i) => (o.me && f >= o.f && f <= o.f + TRAVEL ? [{ i, ...sentAt(plan, i, f) }] : [])),
    received: msgs.flatMap((o, i) => (!o.me && !o.there && f >= o.f && f <= o.f + TRAVEL ? [{ i, ...receivedAt(plan, i, f) }] : [])),
  };
};

answer(({ content, sizes, box }) => {
  if (sizes) return { ok: checkSizes(sizes, 1) ?? true };
  const plan = planChat(load(content), { ...box, measure });
  const all = Array.from({ length: Math.round(box.duration * 30) }, (_, f) => frame(plan, f));
  return { plan: { ...plan, born: plan.msgs.map(born), TRAVEL }, frames: all };
});
