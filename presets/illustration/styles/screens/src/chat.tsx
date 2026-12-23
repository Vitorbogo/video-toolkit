// The `chat` variant: window.CONTENT (content/chat.js documents it) checked, timed and laid out for ChatThread.
import { ChatThread, metrics, threadHeight, type Msg } from './cinetic/ChatThread';
import { typingTimes } from './cinetic/type';
import { frames } from './frame';
import type { IconName } from './icons';
import { fields, MIN_TEXT, refuse, type Screen, textWidth, wrap } from './stage';

const AVATARS = ['user', 'bot', 'users'];
/** Lines a bubble may take: longer is a paragraph, which the captions already show. */
const MAX_LINES = 3;
/** Frames a message has on screen before the next one starts being typed. */
const BEAT = 12;
/** The least frames to type a message in, and the most the dots bounce for. */
const MIN_LEAD = 6;
const DOTS = 27;
/** Characters a second in the composer when there is time; faster when there is not. */
const CPS = 17;

const text = (o: Record<string, any>, k: string, where: string): string | undefined => {
  if (o[k] !== undefined && (typeof o[k] !== 'string' || !o[k].trim())) refuse(`${where}"${k}" must be a text`);
  return o[k];
};
const seconds = (o: Record<string, any>, k: string, where: string): number | undefined => {
  if (o[k] !== undefined && !Number.isFinite(o[k])) refuse(`${where}"${k}" must be a number of seconds`);
  return o[k];
};

export const chat: Screen = (content, { L, w: boxW, h: boxH, duration }) => {
  const c = fields(content, 'CONTENT', ['person', 'placeholder', 'messages'], ['avatar', 'status', 'typing', 'day', 'read', 'enter', 'leave']);
  for (const k of ['person', 'placeholder', 'status', 'typing', 'day', 'read']) text(c, k, '');
  const avatar = c.avatar ?? 'user';
  if (!AVATARS.includes(avatar)) refuse(`"avatar" must be one of ${AVATARS.join(', ')}`);
  const enter = seconds(c, 'enter', '') ?? 0;
  const leave = seconds(c, 'leave', '');
  if (!Array.isArray(c.messages) || !c.messages.length) refuse('"messages" needs at least one message');

  // 44 px text on the vertical panel (882 px wide), 54 px on the 16:9 content box
  const s = Math.min(54, Math.max(44, Math.round(boxW / 20)));
  const w = Math.min(boxW - 80, s * 20);
  const m = metrics(s, w);
  const fit = (value: string | undefined, key: string, size: number, max: number) => {
    if (value && textWidth(value, size, L.font) > max) refuse(`"${key}" ("${value}") is ${Math.round(textWidth(value, size, L.font))} px wide, ${Math.round(max)} fit: shorten it`);
  };
  fit(c.person, 'person', s, m.nameW);
  fit(c.status, 'status', MIN_TEXT, m.nameW);
  fit(c.typing, 'typing', MIN_TEXT, m.nameW);
  fit(c.placeholder, 'placeholder', s, m.fieldW);
  fit(c.day, 'day', MIN_TEXT, w / 2);
  fit(c.read, 'read', MIN_TEXT, w / 2);

  const start = enter > 0 ? frames(enter) + BEAT : 0;
  const msgs: Msg[] = [];
  c.messages.forEach((raw: unknown, i: number) => {
    const where = `message ${i + 1}: `;
    const o = fields(raw, `message ${i + 1}`, ['at', 'from', 'text']);
    text(o, 'text', where);
    const t = seconds(o, 'at', where)!;
    if (o.from !== 'me' && o.from !== 'them') refuse(`${where}"from" must be "me" or "them"`);
    if (t > duration) refuse(`${where}"at" ${t} is past the illustration's end (${duration} s)`);
    const me = o.from === 'me';
    const line = o.text.trim();
    const lines = wrap(line, s, L.font, me ? m.sentW : m.receivedW);
    if (lines.length > MAX_LINES) refuse(`${where}takes ${lines.length} lines, ${MAX_LINES} at most: shorten it`);
    const base = { me, text: line, textW: textWidth(line, s, L.font), lines, width: Math.max(...lines.map((l) => textWidth(l, s, L.font))) };
    const prev = msgs[i - 1];
    if (t <= enter) {
      if (prev && !prev.there) refuse(`${where}"at" ${t} is before the message above it`);
      msgs.push({ ...base, f: -1000, lead: 0, times: [], there: true });
      return;
    }
    const f = frames(t);
    const from = prev && !prev.there ? Math.max(start, prev.f + BEAT) : start;
    if (f - from < MIN_LEAD) refuse(`${where}"at" ${t} is too close to what comes before it: ${((from + MIN_LEAD) / 30).toFixed(2)} s at the earliest`);
    const natural = typingTimes(line, CPS, i + 1);
    const typed = natural[natural.length - 1];
    const lead = Math.min(me ? typed + 8 : DOTS, f - from);
    // typed within its lead, the last quarter second or so left to read it before it is sent
    const pace = (lead - Math.min(8, lead / 3)) / typed;
    msgs.push({ ...base, f, lead, times: me ? natural.map((k) => f - lead + k * pace) : [], there: false });
  });
  if (c.read && !msgs[msgs.length - 1].me) refuse('"read" goes under the last message, which must be from "me"');
  if (leave !== undefined && leave <= Math.max(enter, ...msgs.map((x) => x.f / 30))) refuse(`"leave" ${leave} is before everything has shown`);

  // no taller than the thread needs, so a short chat has no empty half; a longer one scrolls
  const h = Math.min(boxH - 60, m.headH + m.compH + threadHeight(m, msgs, !!c.day, !!c.read));
  const end = leave ?? duration;
  return {
    view: (
      <ChatThread L={L} m={m} x={(boxW - w) / 2} y={(boxH - h) / 2} h={h} msgs={msgs} person={c.person} avatar={avatar as IconName}
        status={c.status} typing={c.typing} day={c.day} read={c.read} placeholder={c.placeholder}
        enter={enter > 0 ? frames(enter) : undefined} leave={leave === undefined ? undefined : frames(leave)} />
    ),
    instants: [...msgs.filter((x) => !x.there).flatMap((x) => [(x.f - 2) / 30, x.f / 30 + 0.6]), end - 0.01].map((t) => Math.min(t, end - 0.01)),
  };
};
