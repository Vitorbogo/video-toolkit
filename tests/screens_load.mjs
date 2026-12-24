// What the Node halves of the `screens` tests share (tests/screens_chat.mjs, tests/screens_code.mjs): the style's
// source, its content.js read as the page would, and rulers. No browser and no packages.
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

export const source = (file) => import(new URL(`../presets/illustration/styles/screens/src/${file}`, import.meta.url));
const { contentOf } = await source('stage.ts');

// every character of the code font (JetBrains Mono) is 0.6 em; Poppins Bold is about that on average
export const measure = (text, size) => [...text].length * size * 0.6;

/** content.js run as the page's script: a file that cannot be read leaves no CONTENT. */
export const load = (js, variant) => {
  const window = {};
  try {
    vm.runInNewContext(js, { window });
  } catch (e) {
    if (!['SyntaxError', 'ReferenceError'].includes(e.name)) throw e;
  }
  return contentOf(window, variant);
};

/** stdin: a list of cases; stdout: per case what `run` returns, or the refusal's message. */
export const answer = (run) => {
  const safe = (c) => {
    try {
      return run(c);
    } catch (e) {
      if (!/^(content\.js|screens): /.test(e.message)) throw e;
      return { refused: e.message };
    }
  };
  console.log(JSON.stringify(JSON.parse(readFileSync(0, 'utf8')).map(safe)));
};
