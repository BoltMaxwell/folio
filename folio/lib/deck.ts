// Pure helpers mapping editor lines and PDF pages to Beamer frames for deck projects.
// No React/DOM imports; the type-only import below is erased by node's type stripping.
import type {Build} from '../components/latex-pdf';

export type Frame = {first: number; last: number; file: string | null; line: number | null; title: string; label: string};
export type DeckBuild = Build & {frames: Frame[]; overflow: number[]; mapped: boolean};

// Mirrors deck._uncomment: the line up to its first unescaped `%`.
function uncomment(line: string): string {
  for (let i = 0; i < line.length; i++) {
    if (line[i] === '\\') { i++; continue; }
    if (line[i] === '%') return line.slice(0, i);
  }
  return line;
}

const BEGIN_FRAME = /\\begin\{frame\}/g;

/** 1-based lines of every uncommented `\begin{frame}` (one entry per occurrence). */
export function frameStarts(text: string): number[] {
  const out: number[] = [];
  text.split('\n').forEach((l, i) => {
    for (const _ of uncomment(l).matchAll(BEGIN_FRAME)) out.push(i + 1);
  });
  return out;
}

/** Index of the first built frame in `path`, or null when none. */
export function fileOffset(frames: Frame[], path: string): number | null {
  const i = frames.findIndex(f => f.file === path);
  return i < 0 ? null : i;
}

// Indices of the built frames whose source is `path`, in build order; the k-th frame start in `path` is own[k].
function ownFrames(frames: Frame[], path: string): number[] {
  const own: number[] = [];
  frames.forEach((f, i) => { if (f.file === path) own.push(i); });
  return own;
}

/** Built frame index for the frame containing `line` in the live `text`. */
export function frameAtCursor(frames: Frame[], path: string, text: string, line: number): number | null {
  const own = ownFrames(frames, path);
  const starts = frameStarts(text);
  let k = -1;
  for (let i = 0; i < starts.length && starts[i] <= line; i++) k = i;
  return k < 0 ? null : own[k] ?? null;
}

/** Live 1-based line of built frame `index` in `path`, or null. */
export function lineOfFrame(frames: Frame[], index: number, path: string, text: string): number | null {
  const k = ownFrames(frames, path).indexOf(index);
  return k < 0 ? null : frameStarts(text)[k] ?? null;
}

/** Frame index for a 1-based PDF page. */
export function frameOfPage(frames: Frame[], page: number): number {
  const hit = frames.findIndex(f => f.first <= page && page <= f.last);
  if (hit >= 0) return hit;
  let best = 0;
  frames.forEach((f, i) => { if (f.first <= page) best = i; });
  return best;
}

/** One page forward or back, clamped to 1..pageCount. */
export function stepPage(_frames: Frame[], page: number, delta: 1 | -1, pageCount: number): number {
  return Math.max(1, Math.min(pageCount, page + delta));
}
