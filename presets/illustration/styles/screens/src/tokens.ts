// Syntax colours' first half: a line of code cut into words, strings, numbers, comments and punctuation. Enough to
// colour a snippet, not a parser: a regular expression holding a quote, or a string inside a template's ${}, comes out
// in one colour. A file whose extension is not in LANGUAGES is plain text.
export type Kind = 'name' | 'keyword' | 'string' | 'number' | 'comment' | 'punct';
export type Token = { text: string; kind: Kind };

type Language = {
  keywords: Set<string>;
  /** Written like words, coloured like numbers. */
  literals: Set<string>;
  comment?: RegExp;
  /** Openings and closings that may span lines. */
  spans: [string, string, Kind][];
  quotes: string;
  anyCase?: boolean;
  /** A word followed by ":" is a key (`type: "a"`), not a keyword. */
  keys?: boolean;
};
const set = (words: string) => new Set(words.split(' '));

const script: Language = {
  keywords: set('abstract as async await break case catch class const continue debugger declare default delete do else enum export extends finally for from function get if implements import in instanceof interface keyof let new of private protected public readonly return satisfies set static super switch this throw try type typeof var void while with yield'),
  literals: set('true false null undefined NaN Infinity'),
  comment: /\/\//y,
  spans: [['/*', '*/', 'comment'], ['`', '`', 'string']],
  quotes: `'"`,
  keys: true,
};
const python: Language = {
  keywords: set('and as assert async await break case class continue def del elif else except finally for from global if import in is lambda match nonlocal not or pass raise return self try while with yield'),
  literals: set('True False None'),
  comment: /#/y,
  spans: [['"""', '"""', 'string'], ["'''", "'''", 'string']],
  quotes: `'"`,
};
const json: Language = { keywords: set(''), literals: set('true false null'), spans: [], quotes: '"' };
const sql: Language = {
  keywords: set('add all alter and as asc begin between by case check column commit constraint create cross default delete desc distinct drop else end exists foreign from full group having if in index inner insert into is join key left like limit not offset on or order outer primary references returning right rollback select set table then union unique update using values view when where with'),
  literals: set('true false null'),
  comment: /--/y,
  spans: [['/*', '*/', 'comment']],
  quotes: `'"`,
  anyCase: true,
};
const shell: Language = {
  keywords: set('case do done elif else esac export fi for function if in local return set then until while'),
  literals: set('true false'),
  comment: /(?<=^|\s)#/y,
  spans: [],
  quotes: `'"`,
};

/** By file extension. style.md names the languages. */
export const LANGUAGES: Record<string, Language> = {
  js: script, jsx: script, mjs: script, cjs: script, ts: script, tsx: script, mts: script, cts: script,
  py: python, json, sql, sh: shell, bash: shell, zsh: shell,
};

const WORD = /[\p{L}_$][\p{L}\p{N}\p{M}_$]*/uy;
const NUMBER = /\d[\w.]*/y;
const SPACE = /\s+/y;

/** The lines' tokens; put back together they are the lines. A comment or a string may go on over several lines. */
export const tokenize = (lines: string[], file: string): Token[][] => {
  const dot = file.lastIndexOf('.');
  const language = dot < 0 ? undefined : LANGUAGES[file.slice(dot + 1).toLowerCase()];
  if (!language) return lines.map((text) => (text ? [{ text, kind: 'name' }] : []));
  let open: [string, string, Kind] | undefined;
  return lines.map((line) => {
    const out: Token[] = [];
    const push = (text: string, kind: Kind) => {
      const last = out[out.length - 1];
      if (last?.kind === kind) last.text += text;
      else if (text) out.push({ text, kind });
    };
    let i = 0;
    const take = (re: RegExp) => {
      re.lastIndex = i;
      return re.exec(line)?.[0];
    };
    /** Up to and with `close`, or the rest of the line; whether it closed. */
    const until = (close: string, from: number, kind: Kind) => {
      let j = from;
      while (j < line.length && !line.startsWith(close, j)) j += line[j] === '\\' && kind === 'string' ? 2 : 1;
      const closed = j < line.length;
      const stop = Math.min(line.length, closed ? j + close.length : j);
      push(line.slice(i, stop), kind);
      i = stop;
      return closed;
    };
    if (open && until(open[1], 0, open[2])) open = undefined;
    while (i < line.length) {
      const span = language.spans.find(([start]) => line.startsWith(start, i));
      if (language.comment && take(language.comment) !== undefined) {
        push(line.slice(i), 'comment');
        break;
      }
      if (span) {
        if (!until(span[1], i + span[0].length, span[2])) open = span;
        continue;
      }
      if (language.quotes.includes(line[i])) {
        const from = out.length;
        until(line[i], i + 1, 'string');
        // a JSON key names something, its value is the string
        if (language === json && /^\s*:/.test(line.slice(i)) && out.length > from) out[out.length - 1].kind = 'name';
        continue;
      }
      const space = take(SPACE);
      const number = space ? undefined : take(NUMBER);
      const word = space || number ? undefined : take(WORD);
      const text = space ?? number ?? word ?? line[i];
      let kind: Kind = number ? 'number' : word ? 'name' : 'punct';
      if (space) kind = out[out.length - 1]?.kind ?? 'name';
      if (word && (line[i - 1] !== '.' || line[i - 2] === '.')) {
        const w = language.anyCase ? word.toLowerCase() : word;
        const key = language.keys && w !== 'default' && /^\??:/.test(line.slice(i + word.length));
        if (language.literals.has(w)) kind = 'number';
        else if (language.keywords.has(w) && !key) kind = 'keyword';
      }
      push(text, kind);
      i += text.length;
    }
    return out;
  });
};
