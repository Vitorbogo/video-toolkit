// The page's script (assets/page.js once bundled): draws the variant named by #root's data-variant into #screen from
// window.CONTENT (content.js), one frame per HyperFrames `hf-seek`. A new variant is one entry in SCREENS and its
// content/<variant>.js.
import { flushSync } from 'react-dom';
import { createRoot } from 'react-dom/client';
import { chat } from './chat';
import { FrameCtx, frames } from './frame';
import { brandLook } from './look';
import { MIN_TEXT, type Screen } from './stage';

const SCREENS: Record<string, Screen> = { chat };

const root = document.getElementById('root')!;
const mount = document.getElementById('screen')!;
const react = createRoot(mount);
let view: React.ReactElement | null = null;
let now = 0;

const draw = (t: number) => flushSync(() => react.render(<FrameCtx.Provider value={frames(t)}>{view}</FrameCtx.Provider>));

/** Every text on screen is at least MIN_TEXT, as the browser sets it. */
const checkText = (t: number) => {
  const walk = document.createTreeWalker(mount, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) {
    const size = parseFloat(getComputedStyle(walk.currentNode.parentElement!).fontSize);
    if (size < MIN_TEXT) throw new Error(`screens: "${walk.currentNode.textContent}" is ${size} px at ${t} s, under the ${MIN_TEXT} px a phone needs`);
  }
};

const setUp = async () => {
  await Promise.all(['brand-text', 'brand-title'].map((f) => document.fonts.load(`700 ${MIN_TEXT}px "${f}"`)));
  const screen = SCREENS[root.dataset.variant!]((window as any).CONTENT, {
    L: brandLook(), w: mount.clientWidth, h: mount.clientHeight, duration: Number(root.dataset.duration),
  });
  view = screen.view;
  for (const t of screen.instants) {
    draw(t);
    checkText(t);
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
