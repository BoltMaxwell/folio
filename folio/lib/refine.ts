// Pure helpers for "Refine sentence": paragraph detection, LaTeX -> HTML tokens
// (KaTeX for maths), word diff and sentence location. No React/DOM imports.
import katex from 'katex';

export type Token = {key: string; html: string; space: boolean};

// ---------- paragraphs ----------

const BOUNDARY = /^\s*(?:$|\\(?:sub)*section\b|\\chapter\b|\\(?:sub)?paragraph\b|\\(?:begin|end)\{)/;

export function paragraphAround(doc: string, from: number, to: number): {text: string; start: number} {
  const lo = Math.max(0, Math.min(from, to, doc.length));
  const hi = Math.max(lo, Math.min(Math.max(from, to), doc.length));
  const starts: number[] = [];
  const lines = doc.split('\n');
  let off = 0;
  for (const l of lines) { starts.push(off); off += l.length + 1; }
  const lineOf = (pos: number) => {
    let i = starts.length - 1;
    while (i > 0 && starts[i] > pos) i--;
    return i;
  };
  let a = lineOf(lo);
  let b = lineOf(hi > lo ? hi - 1 : hi);
  if (!BOUNDARY.test(lines[a])) while (a > 0 && !BOUNDARY.test(lines[a - 1])) a--;
  if (!BOUNDARY.test(lines[b])) while (b < lines.length - 1 && !BOUNDARY.test(lines[b + 1])) b++;
  const raw = doc.slice(starts[a], Math.min(doc.length, starts[b] + lines[b].length));
  const lead = raw.length - raw.trimStart().length;
  return {text: raw.trim(), start: starts[a] + lead};
}

// The text to refine for an editor selection [from, to) (UTF-16): the selection shrunk past leading and trailing
// whitespace, plus its paragraph, so that paragraph.slice(start - paragraphStart, end - paragraphStart) === sentence.
// A selection that ends on a newline or starts on a blank line would otherwise fall outside the trimmed paragraph.
// Null when nothing but whitespace is selected.
export function refineTarget(doc: string, from: number, to: number):
    {sentence: string; start: number; end: number; paragraph: string; paragraphStart: number} | null {
  let start = Math.max(0, Math.min(from, to, doc.length));
  let end = Math.max(start, Math.min(Math.max(from, to), doc.length));
  while (start < end && /\s/.test(doc[start])) start++;
  while (end > start && /\s/.test(doc[end - 1])) end--;
  if (start === end) return null;
  const para = paragraphAround(doc, start, end);
  return {sentence: doc.slice(start, end), start, end, paragraph: para.text, paragraphStart: para.start};
}

// ---------- rendering ----------

function esc(s: string): string {
  return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

const STYLE_TAGS: Record<string, [string, string]> = {
  em: ['<em>', '</em>'],
  strong: ['<strong>', '</strong>'],
  code: ['<code>', '</code>'],
  sc: ['<span style="font-variant:small-caps">', '</span>'],
};
const STYLE_CMDS: Record<string, string> = {
  emph: 'em', textit: 'em', textbf: 'strong', texttt: 'code', textsc: 'sc',
};
const CITE = /^(?:[Cc]ite[A-Za-z]*|parencite|textcite|autocite|footcite|nocite)$/;
const REF = /^(?:ref|cref|Cref|eqref|autoref|vref|pageref|labelcref)$/;
const SYMBOLS = '%&_#${}';

function renderMath(inner: string, display: boolean): string {
  try {
    return katex.renderToString(inner, {throwOnError: false, trust: false, strict: 'ignore', displayMode: display});
  } catch {
    return esc(inner);
  }
}

// Index just past the matching closing brace of the group opening at `i`.
function groupEnd(src: string, i: number): number {
  let depth = 0;
  for (let j = i; j < src.length; j++) {
    const c = src[j];
    if (c === '\\') { j++; continue; }
    if (c === '{') depth++;
    else if (c === '}' && --depth === 0) return j + 1;
  }
  return -1;
}

function findClose(src: string, from: number, close: string): number {
  for (let j = from; j < src.length; j++) {
    if (src[j] === '\\') {
      if (close === '\\)' && src[j + 1] === ')') return j;
      j++;
    } else if (src.startsWith(close, j) && close !== '\\)') return j;
  }
  return -1;
}

export type RenderOptions = {citeChip?: boolean; macros?: Record<string, string>};
const MACRO_DEPTH = 4;

export function renderTokens(src: string, opts: RenderOptions = {}, depth = 0): Token[] {
  const tokens: Token[] = [];
  let html = '';
  let key = '';
  let space = false;
  let pendingSpace = false;

  const flush = () => {
    if (key !== '' || html !== '') {
      tokens.push({key, html, space});
    }
    html = ''; key = '';
  };
  const gap = () => { flush(); pendingSpace = true; };
  const add = (text: string, styles: string[], rawHtml?: string, rawKey?: string) => {
    if (text === '' && rawHtml === undefined) return;
    if (key === '' && html === '') { space = pendingSpace && tokens.length > 0; pendingSpace = false; }
    let h = rawHtml ?? esc(text);
    for (const s of styles) h = STYLE_TAGS[s][0] + h + STYLE_TAGS[s][1];
    html += h;
    key += rawKey ?? text;
  };

  const run = (s: string, styles: string[]) => {
    let i = 0;
    while (i < s.length) {
      const c = s[i];
      if (c === '%') { while (i < s.length && s[i] !== '\n') i++; continue; }
      if (c === '\\') {
        const n = s[i + 1];
        if (n === undefined) { i++; continue; }
        if (n === '(') {
          const e = findClose(s, i + 2, '\\)');
          if (e >= 0) {
            const src2 = s.slice(i, e + 2);
            add('', styles, renderMath(s.slice(i + 2, e), false), src2.replace(/\s+/g, ''));
            i = e + 2; continue;
          }
          add('\\(', styles); i += 2; continue;
        }
        if (n === '\\' || n === ',' || n === ';' || n === ':' || n === '!' || n === ' ' || n === '\n') { gap(); i += 2; continue; }
        if (SYMBOLS.includes(n) || n === '|') { add(n, styles); i += 2; continue; }
        const m = /^[A-Za-z]+\*?/.exec(s.slice(i + 1));
        if (!m) { add(n, styles); i += 2; continue; }
        const name = m[0].replace(/\*$/, '');
        let j = i + 1 + m[0].length;
        if (CITE.test(name) || REF.test(name)) {
          while (s[j] === '[') { const e = s.indexOf(']', j); if (e < 0) break; j = e + 1; }
          if (s[j] === '{') {
            const e = groupEnd(s, j);
            const body = s.slice(j + 1, e < 0 ? s.length : e - 1);
            const keys = body.split(',').map(k => k.trim()).filter(Boolean);
            if (opts.citeChip && CITE.test(name)) {
              const chip = `[${keys.length} ref${keys.length === 1 ? '' : 's'}]`;
              add('', styles, `<span class="cite-chip" title="${esc(keys.join(', '))}">${chip}</span>`,
                `\\${m[0]}{${keys.join(',')}}`);
            } else {
              add(`[${keys.join(', ')}]`, styles);
            }
            i = e < 0 ? s.length : e; continue;
          }
          add('\\' + m[0], styles); i = j; continue;
        }
        if (s[j] === '{') {
          const e = groupEnd(s, j);
          const body = s.slice(j + 1, e < 0 ? s.length : e - 1);
          const st = STYLE_CMDS[name];
          run(body, st ? [...styles, st] : styles);
          i = e < 0 ? s.length : e; continue;
        }
        const body = opts.macros && Object.hasOwn(opts.macros, name) ? opts.macros[name] : undefined;
        if (body !== undefined && depth < MACRO_DEPTH) {
          const inner = renderTokens(body, opts, depth + 1).map((t, k) => (k && t.space ? ' ' : '') + t.html).join('');
          add('', styles, `<span class="tex-macro-body">${inner}</span>`, '\\' + m[0]);
          i = j;
          continue;
        }
        // bare macro: muted monospace (styled by .tex-macro in app/research.css)
        add('', styles, `<span class="tex-macro">${esc('\\' + m[0])}</span>`, '\\' + m[0]);
        i = j;
        continue;
      }
      if (c === '$') {
        const display = s[i + 1] === '$';
        const open = display ? 2 : 1;
        const e = findClose(s, i + open, display ? '$$' : '$');
        if (e > i + open - 1 && e >= 0) {
          const close = display ? 2 : 1;
          add('', styles, renderMath(s.slice(i + open, e), display), s.slice(i, e + close).replace(/\s+/g, ''));
          i = e + close; continue;
        }
        add('$', styles); i++; continue;
      }
      if (c === '{' || c === '}') { i++; continue; }
      if (c === '~' || /\s/.test(c)) { gap(); i++; continue; }
      if (s.startsWith('---', i)) { add('—', styles); i += 3; continue; }
      if (s.startsWith('--', i)) { add('–', styles); i += 2; continue; }
      if (s.startsWith('``', i)) { add('“', styles); i += 2; continue; }
      if (s.startsWith("''", i)) { add('”', styles); i += 2; continue; }
      add(c, styles); i++;
    }
  };

  run(src, []);
  flush();
  return tokens;
}

// ---------- diff ----------

export function diffTokens(a: Token[], b: Token[]): [boolean[], boolean[]] {
  const n = a.length, m = b.length;
  const dp: number[][] = Array.from({length: n + 1}, () => new Array<number>(m + 1).fill(0));
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) {
      dp[i][j] = a[i].key === b[j].key ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
    }
  }
  const ca = new Array<boolean>(n).fill(true);
  const cb = new Array<boolean>(m).fill(true);
  let i = 0, j = 0;
  while (i < n && j < m) {
    if (a[i].key === b[j].key) { ca[i] = false; cb[j] = false; i++; j++; }
    else if (dp[i + 1][j] >= dp[i][j + 1]) i++;
    else j++;
  }
  return [ca, cb];
}

// ---------- locate ----------

export function locateSentence(doc: string, sentence: string, start: number): number | null {
  if (!sentence) return null;
  if (doc.slice(start, start + sentence.length) === sentence) return start;
  let best: number | null = null;
  for (let i = doc.indexOf(sentence); i >= 0; i = doc.indexOf(sentence, i + 1)) {
    if (best === null || Math.abs(i - start) < Math.abs(best - start)) best = i;
  }
  return best;
}

// The Apply button of `model` in round `roundId`. Once any line of a round is applied the original sentence is gone from
// the file, so every Apply in that round locks (a second Apply would search for the original and could overwrite a
// different occurrence of it); the applied line stays marked. Undo restores the original.
export function applyState(applied: {id: string; model: string} | null, roundId: string, model: string): 'applied' | 'locked' | 'ready' {
  if (applied?.id !== roundId) return 'ready';
  return applied.model === model ? 'applied' : 'locked';
}

// ---------- offsets ----------
// The editor and JS strings count UTF-16 code units; the refine API (Python) counts code points. Offsets are converted
// at the API boundary, so an astral character such as U+1D465 (math italic x) counts once on the server.

export function utf16ToCodePoint(text: string, offset: number): number {
  return Array.from(text.slice(0, Math.max(0, Math.min(offset, text.length)))).length;
}

export function codePointToUtf16(text: string, offset: number): number {
  let i = 0;
  for (let n = 0; n < offset && i < text.length; n++) i += (text.codePointAt(i) ?? 0) > 0xffff ? 2 : 1;
  return Math.min(i, text.length);
}

// ---------- apply ----------

export type ApplyRound = {path: string; sentence: string; start: number; results: Partial<Record<string, {sentence: string}>>};

// The document after applying `model`'s sentence from `round` (whose `start` is in code points), or an Error with the
// message the author sees. Tolerates edits elsewhere in the file (spec 002 §5.5).
export function applyRefine(content: string, path: string, round: ApplyRound, model: string): string {
  if (round.path !== path) throw Error('Open ' + round.path + ' before applying this edit.');
  const at = locateSentence(content, round.sentence, codePointToUtf16(content, round.start));
  if (at === null) throw Error('The sentence changed since the request; edit it by hand or refine again.');
  const text = round.results[model]?.sentence;
  if (!text) throw Error('This model has no finished sentence to apply.');
  return content.slice(0, at) + text + content.slice(at + round.sentence.length);
}
