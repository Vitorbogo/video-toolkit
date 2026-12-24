// The `chat` variant's window.CONTENT (content/chat.js documents it) checked, timed and laid out. Content that would
// not be seen, or not for long enough to read, is refused here: no frame shows that a message is missing.
import { born, clearOf, layout, metrics, type Msg, READ_AFTER, TRAVEL } from './cinetic/thread.ts';
import { typingTimes } from './cinetic/type.ts';
import { FPS, frames } from './frame.ts';
import { type Box, fields, MIN_TEXT, refuse, wrap } from './stage.ts';

const AVATARS = ['user', 'bot', 'users'];
/** Lines a bubble may take: longer is a paragraph, which the captions already show. */
const MAX_LINES = 3;
/** Frames from a message landing to the next one starting to be typed: the thread has settled. */
const BEAT = TRAVEL;
/** The least frames to type a message in, and the most the dots bounce for. */
const MIN_LEAD = 6;
const DOTS = 27;
/** Characters a second in the composer when there is time; faster when there is not. */
const CPS = 17;
/** The least frames a message, or `read`, stays before the window or the video goes, or a later message pushes it out. */
const HOLD = 30;

const text = (o: Record<string, any>, k: string, where: string): string | undefined => {
  if (o[k] === undefined) return undefined;
  if (typeof o[k] !== 'string' || !o[k].trim()) refuse(`${where}"${k}" must be a text`);
  return o[k].trim().replace(/\s+/g, ' '); // a line break would spill out of the composer
};
const seconds = (o: Record<string, any>, k: string, where: string): number | undefined => {
  if (o[k] !== undefined && !(Number.isFinite(o[k]) && o[k] >= 0)) refuse(`${where}"${k}" must be a number of seconds, 0 or more`);
  return o[k];
};
/** A frame as the seconds to write in content.js: rounded down, or up. */
const sec = (f: number, round = Math.floor) => String(round((f / FPS) * 100 + (round === Math.floor ? 1e-6 : -1e-6)) / 100);

export const planChat = (content: unknown, { w: boxW, h: boxH, margin, duration, measure }: Box) => {
  const c = fields(content, 'CONTENT', ['person', 'placeholder', 'messages'], ['avatar', 'status', 'typing', 'day', 'read', 'enter', 'leave']);
  const [person, placeholder, status, typing, day, read] = ['person', 'placeholder', 'status', 'typing', 'day', 'read'].map((k) => text(c, k, ''));
  const avatar = c.avatar ?? 'user';
  if (!AVATARS.includes(avatar)) refuse(`"avatar" must be one of ${AVATARS.join(', ')}`);
  if (typing && !status) refuse('"typing" shows in the place of "status": add "status", or take "typing" out');
  const enter = seconds(c, 'enter', '') ?? 0;
  const leave = seconds(c, 'leave', '');
  if (!Array.isArray(c.messages) || !c.messages.length) refuse('"messages" needs at least one message');

  // what is on screen goes at `end`: with the window, or with the video
  if (leave !== undefined && leave >= duration) refuse(`"leave" ${leave} is not before the illustration's end (${duration} s): take it out for a window that stays`);
  const end = frames(leave ?? duration);
  const until = leave === undefined ? `the illustration ends (${duration} s)` : `"leave" (${leave})`;
  const later = leave === undefined ? '' : ', or a later "leave"';
  if (frames(enter) + HOLD > end) refuse(`"enter" ${enter} is less than ${HOLD / FPS} s before ${until}, too late to be read: ${sec(end - HOLD)} at the latest${later}`);

  // 44 px text on the vertical panel (882 px wide), 54 px on the 16:9 content box
  const s = Math.min(54, Math.max(44, Math.round(boxW / 20)));
  const w = Math.min(boxW - 80, s * 20);
  const m = metrics(s, w);
  const fit = (value: string | undefined, key: string, size: number, max: number) => {
    if (value && measure(value, size) > max) refuse(`"${key}" ("${value}") is ${Math.round(measure(value, size))} px wide, ${Math.round(max)} fit: shorten it`);
  };
  fit(person, 'person', s, m.nameW);
  fit(status, 'status', MIN_TEXT, m.nameW);
  fit(typing, 'typing', MIN_TEXT, m.nameW);
  fit(placeholder, 'placeholder', s, m.fieldW);
  fit(day, 'day', MIN_TEXT, w / 2);
  fit(read, 'read', MIN_TEXT, w / 2);

  const start = enter > 0 ? frames(enter) + BEAT : 0;
  const msgs: Msg[] = [];
  c.messages.forEach((raw: unknown, i: number) => {
    const where = `message ${i + 1}: `;
    const o = fields(raw, `message ${i + 1}`, ['at', 'from', 'text']);
    const line = text(o, 'text', where)!;
    const t = seconds(o, 'at', where)!;
    if (o.from !== 'me' && o.from !== 'them') refuse(`${where}"from" must be "me" or "them"`);
    if (t > duration) refuse(`${where}"at" ${t} is past the illustration's end (${duration} s)`);
    const me = o.from === 'me';
    const lines = wrap(line, s, measure, me ? m.sentW : m.receivedW);
    if (lines.length > MAX_LINES) refuse(`${where}takes ${lines.length} lines, ${MAX_LINES} at most: shorten it`);
    const base = { me, text: line, textW: measure(line, s), lines, width: Math.max(...lines.map((l) => measure(l, s))) };
    const prev = msgs[i - 1];
    if (t <= enter) {
      if (prev && !prev.there) refuse(`${where}"at" ${t} is before the message above it`);
      msgs.push({ ...base, f: -1000, lead: 0, times: [], there: true });
      return;
    }
    const f = frames(t);
    const from = prev && !prev.there ? Math.max(start, prev.f + BEAT) : start;
    if (f - from < MIN_LEAD) refuse(`${where}"at" ${t} is too close to what comes before it: ${sec(from + MIN_LEAD, Math.ceil)} at the earliest`);
    if (f + HOLD > end) refuse(`${where}"at" ${t} is less than ${HOLD / FPS} s before ${until}, too late to be read: ${sec(end - HOLD)} at the latest${later}`);
    const natural = typingTimes(line, CPS, i + 1);
    const typed = natural[natural.length - 1];
    const lead = Math.min(me ? typed + 8 : DOTS, f - from);
    // typed within its lead, the last quarter second or so left to read it before it is sent
    const pace = (lead - Math.min(8, lead / 3)) / typed;
    msgs.push({ ...base, f, lead, times: me ? natural.map((k) => f - lead + k * pace) : [], there: false });
  });
  const last = msgs[msgs.length - 1];
  if (read && !last.me) refuse('"read" goes under the last message, which must be from "me"');
  if (read && last.f + READ_AFTER + HOLD > end) refuse(`"read" shows ${sec(READ_AFTER)} s after message ${msgs.length}, too late to be read before ${until}: take it out, or move the message to ${sec(end - READ_AFTER - HOLD)} at the latest${later}`);
  if (typing && !msgs.some((x) => !x.me && !x.there)) refuse('"typing" shows while a message from "them" is on its way, and none arrives after "enter": take it out');

  // no taller than the thread needs, so a short chat has no empty half; a longer one scrolls
  const around = m.headH + m.compH + m.border * 2;
  const h = Math.min(boxH - margin * 2, around + layout(m, msgs, !!day, !!read).total);
  const thread = layout(m, msgs, !!day, !!read, h - around);
  const there = msgs.filter((x) => x.there).length;
  if (there && thread.scrolls[there - 1] > 0) refuse(`messages 1 to ${there} are there when the window shows, and they don't all fit: take out the first ones, or give the last ones an "at" after "enter"`);
  msgs.forEach((msg, i) => {
    const j = thread.scrolls.findIndex((y) => y > thread.tops[i]);
    if (j < 0) return;
    const next = msgs[j];
    const from = msg.there ? frames(enter) : msg.f;
    const stays = born(next) - from;
    if (stays >= HOLD - 1e-6) return;
    // the dots of a received message make room for it before it lands
    const free = from + HOLD + (next.me ? 0 : DOTS);
    refuse(`message ${i + 1} ("${msg.text}") has ${sec(stays)} s on screen before message ${j + 1} pushes it out, ${HOLD / FPS} s at least: give message ${j + 1} an "at" of ${sec(free, Math.ceil)} or later, or shorten or take out a message up to it`);
  });

  const seen = end / FPS - 0.01;
  return {
    ...thread, h, x: (boxW - w) / 2, y: (boxH - h) / 2,
    person: person!, placeholder: placeholder!, avatar, status, typing, day, read,
    enter: enter > 0 ? frames(enter) : undefined,
    leave: leave === undefined ? undefined : end,
    /** Per message, the frame the composer is free of it: its placeholder comes back. */
    cleared: msgs.map((x, i) => (x.me && !x.there ? x.f + clearOf(thread, i) : born(x))),
    instants: [...msgs.filter((x) => !x.there).flatMap((x) => [(x.f - 2) / FPS, x.f / FPS + 0.6]), seen].map((t) => Math.min(t, seen)),
  };
};
export type ChatPlan = ReturnType<typeof planChat>;
