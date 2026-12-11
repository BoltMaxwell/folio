// Pure helpers for speaker notes: parse notes.md into per-slide sections, match
// them to Beamer frames, and render a section to safe HTML. No React/DOM imports.
import katex from 'katex';
import type {Frame} from './deck.ts';

export type NoteSection = {key: string; body: string};
export type NoteMatch = {byFrame: (string | null)[]; unmatched: string[]};

/** Display text of a TeX title: `\\` and `~` as spaces, command names, braces and `$` removed, whitespace collapsed. */
export function plainTitle(tex: string): string {
  return (tex ?? '')
    .replace(/\\\\/g, ' ')
    .replace(/(?<!\\)~/g, ' ')
    .replace(/\\([^A-Za-z])/g, '$1')
    .replace(/\\[A-Za-z]+\*?/g, '')
    .replace(/[{}$]/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}

const HEADING = /^##[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$/;

/** Sections of notes.md: one per `## ` heading; text before the first heading is dropped. */
export function parseNotes(text: string): NoteSection[] {
  const out: {key: string; lines: string[]}[] = [];
  for (const line of text.split(/\r?\n/)) {
    const m = HEADING.exec(line);
    if (m) out.push({key: m[1].trim(), lines: []});
    else if (out.length) out[out.length - 1].lines.push(line);
  }
  return out.map(({key, lines}) => ({key, body: lines.join('\n').replace(/^(?:[ \t]*\n)+/, '').trimEnd()}));
}

const TIME_LIMIT = /^[ \t]*time(?:[ \t]+limit)?[ \t]*:[ \t]*(\d+(?:\.\d+)?)(?::([0-5]\d))?[ \t]*(?:m|min|mins|minutes)?[ \t]*$/i;

/** The talk's time limit in seconds, from a `time: 20` (minutes, or `12:30`) line above the first heading; null if none. */
export function parseTimeLimit(text: string): number | null {
  for (const line of text.split(/\r?\n/)) {
    if (HEADING.test(line)) break;
    const m = TIME_LIMIT.exec(line);
    if (!m) continue;
    const seconds = Math.round(Number(m[1]) * 60) + (m[2] ? Number(m[2]) : 0);
    return seconds > 0 ? seconds : null;
  }
  return null;
}

const norm = (s: string | undefined) => plainTitle(s ?? '').toLowerCase();

/** byFrame[i] is the notes body of frames[i] or null; unmatched lists the keys that found no frame. */
export function matchNotes(sections: NoteSection[], frames: Frame[]): NoteMatch {
  const labels = frames.map((fr) => norm(fr.label));
  const titles = frames.map((fr) => norm(fr.title));
  const byFrame: (string | null)[] = frames.map(() => null);
  const taken = frames.map(() => false);
  const unmatched: string[] = [];
  for (const sec of sections) {
    const key = norm(sec.key);
    let i = key ? labels.findIndex((l, j) => !taken[j] && l === key) : -1;
    if (i < 0 && key) i = titles.findIndex((t, j) => !taken[j] && t === key);
    if (i < 0) { unmatched.push(sec.key); continue; }
    taken[i] = true;
    byFrame[i] = sec.body;
  }
  return {byFrame, unmatched};
}

const escapeHtml = (s: string) =>
  s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const unescapeHtml = (s: string) =>
  s.replace(/&quot;/g, '"').replace(/&gt;/g, '>').replace(/&lt;/g, '<').replace(/&amp;/g, '&');

function emphasis(s: string): string {
  return s
    .replace(/\*\*(\S(?:[^*]*?\S)?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*(\S(?:[^*]*?\S)?)\*/g, '<em>$1</em>');
}

// Input is already HTML-escaped; math sources are unescaped for KaTeX, whose output is safe.
function inline(escaped: string): string {
  return escaped.split(/\$([^$\n]+)\$/).map((part, i) =>
    i % 2
      ? katex.renderToString(unescapeHtml(part), {throwOnError: false, trust: false, strict: 'ignore'})
      : emphasis(part)).join('');
}

/** Safe HTML for a notes body: paragraphs, `-`/`*` and `1.` lists, **bold**, *italic*, inline `$math$`. */
export function renderNotes(body: string): string {
  const html: string[] = [];
  let para: string[] = [];
  let list: {tag: 'ul' | 'ol'; items: string[]} | null = null;
  const flushPara = () => { if (para.length) html.push(`<p>${para.map(inline).join(' ')}</p>`); para = []; };
  const flushList = () => {
    if (list) html.push(`<${list.tag}>${list.items.map((x) => `<li>${inline(x)}</li>`).join('')}</${list.tag}>`);
    list = null;
  };
  for (const raw of escapeHtml(body).split(/\r?\n/)) {
    const line = raw.trim();
    const item = /^(?:([-*])|\d+\.)\s+(.*)$/.exec(line);
    if (!line) { flushPara(); flushList(); }
    else if (item) {
      flushPara();
      const tag = item[1] ? 'ul' : 'ol';
      if (list && list.tag !== tag) flushList();
      (list ??= {tag, items: []}).items.push(item[2]);
    } else { flushList(); para.push(line); }
  }
  flushPara(); flushList();
  return html.join('');
}
