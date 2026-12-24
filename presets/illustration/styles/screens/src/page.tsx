// The page's script (assets/page.js once bundled): draws the variant named by #root's data-variant into #screen from
// window.CONTENT (content.js), one frame per HyperFrames `hf-seek`. A new variant is one entry in SCREENS and its
// content/<variant>.js.
import { flushSync } from 'react-dom';
import { createRoot } from 'react-dom/client';
import { chat } from './chat';
import { FrameCtx } from './clock';
import { frames } from './frame';
import { brandLook } from './look';
import { checkSizes, contentOf, type Measure, MIN_TEXT, type Screen } from './stage';

const SCREENS: Record<string, Screen> = { chat };
/** Free space (px) above and below a window on a panel without a camera over it. */
const MARGIN = 30;

const root = document.getElementById('root')!;
const mount = document.getElementById('screen')!;
const react = createRoot(mount);
let view: React.ReactElement | null = null;
let now = 0;

const draw = (t: number) => flushSync(() => react.render(<FrameCtx.Provider value={frames(t)}>{view}</FrameCtx.Provider>));

/** Every text on screen, as the browser sets it. */
const shown = () => {
  const out: { text: string; size: number }[] = [];
  const walk = document.createTreeWalker(mount, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) out.push({ text: walk.currentNode.textContent!, size: parseFloat(getComputedStyle(walk.currentNode.parentElement!).fontSize) });
  return out;
};

const ruler = (font: string): Measure => {
  const ctx = document.createElement('canvas').getContext('2d')!;
  return (text, size) => {
    ctx.font = `700 ${size}px ${font}`;
    return ctx.measureText(text).width;
  };
};

/** The camera's own space to the panel's edge, so a tall window lines up with it; MARGIN without a camera. */
const margin = () => {
  const px = (name: string) => parseFloat(getComputedStyle(document.documentElement).getPropertyValue(name)) || 0;
  const [y, h] = [px('--reserve-y'), px('--reserve-h')];
  return h ? Math.max(MARGIN, Math.min(y, px('--panel-h') - y - h)) : MARGIN;
};

const setUp = async () => {
  await Promise.all(['brand-text', 'brand-title'].map((f) => document.fonts.load(`700 ${MIN_TEXT}px "${f}"`)));
  const L = brandLook();
  const screen = SCREENS[root.dataset.variant!](contentOf(window as { CONTENT?: unknown }), {
    L, w: mount.clientWidth, h: mount.clientHeight, margin: margin(), duration: Number(root.dataset.duration), measure: ruler(L.font),
  });
  view = screen.view;
  for (const t of screen.instants) {
    draw(t);
    checkSizes(shown(), t);
  }
  draw(now);
};

const ready = setUp();
// HyperFrames waits for buildReady before the first frame, and a rejected one fails the render with its message
const hf = ((window as any).__hf ??= {});
(hf.buildReady ??= {}).screens = ready;
window.addEventListener('hf-seek', (e) => {
  now = (e as CustomEvent).detail.time;
  if (view) draw(now);
});
