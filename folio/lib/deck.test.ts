import test from 'node:test';
import assert from 'node:assert/strict';
import {frameStarts, fileOffset, frameAtCursor, lineOfFrame, frameOfPage, stepPage} from './deck.ts';
import type {Frame} from './deck.ts';

const fr = (file: string | null, line: number | null, first: number, last = first): Frame => ({first, last, file, line, title: '', label: ''});
// main.tex has frames 0,1 ; b.tex has frames 2,3
const built = [fr('main.tex', 1, 1), fr('main.tex', 5, 2), fr('b.tex', 2, 3, 4), fr('b.tex', 6, 5)];
const bText = 'x\n\\begin{frame}\na\n\\end{frame}\ny\n\\begin{frame}\nb\n\\end{frame}\n';

test('frameStarts matches test_deck.py: comments ignored, escaped percent counts', () => {
  const src = '% \\begin{frame}{No}\nx % \\begin{frame}{No}\n\\% \\begin{frame}{Yes}\n';
  assert.deepEqual(frameStarts(src), [3]);
});
test('frameStarts: double backslash before % is a comment; two frames on a line', () => {
  assert.deepEqual(frameStarts('\\\\% \\begin{frame}\n'), []);
  assert.deepEqual(frameStarts('\\begin{frame}\\begin{frame}\n\n\\begin{frame}'), [1, 1, 3]);
});
test('fileOffset: first built frame of the file, null when absent', () => {
  assert.equal(fileOffset(built, 'b.tex'), 2);
  assert.equal(fileOffset(built, 'c.tex'), null);
});
test('cursor in the second frame of a second file maps to offset + 1', () => {
  assert.equal(frameAtCursor(built, 'b.tex', bText, 7), 3);
  assert.equal(frameAtCursor(built, 'b.tex', bText, 3), 2);
});
test('a line between frames belongs to the earlier frame; before the first is null', () => {
  assert.equal(frameAtCursor(built, 'b.tex', bText, 5), 2);
  assert.equal(frameAtCursor(built, 'b.tex', bText, 1), null);
});
test('a line typed above frame 1 does not change the mapping', () => {
  assert.equal(frameAtCursor(built, 'b.tex', 'new\n' + bText, 8), 3);
});
test('buffer with one more frame than the build: the extra frame is null', () => {
  const text = bText + '\\begin{frame}\nc\n';
  assert.equal(frameAtCursor(built, 'b.tex', text, 10), null);
  assert.equal(frameAtCursor(built, 'b.tex', text, 7), 3);
});
test('buffer with fewer frames still maps the ones it has', () => {
  assert.equal(frameAtCursor(built, 'b.tex', 'x\n\\begin{frame}\na\n', 3), 2);
});
test('unmapped frames give null from frameAtCursor and lineOfFrame', () => {
  const un = [fr(null, null, 1), fr(null, null, 2)];
  assert.equal(frameAtCursor(un, 'main.tex', bText, 7), null);
  assert.equal(lineOfFrame(un, 1, 'main.tex', bText), null);
});
test('lineOfFrame: live line, other file, vanished frame, bad index', () => {
  assert.equal(lineOfFrame(built, 3, 'b.tex', 'new\n' + bText), 7);
  assert.equal(lineOfFrame(built, 1, 'b.tex', bText), null);
  assert.equal(lineOfFrame(built, 3, 'b.tex', 'x\n\\begin{frame}\n'), null);
  assert.equal(lineOfFrame(built, 9, 'b.tex', bText), null);
});
test('frameOfPage: containing frame, fallback to earlier frame, empty is 0', () => {
  assert.equal(frameOfPage(built, 4), 2);
  assert.equal(frameOfPage(built, 5), 3);
  assert.equal(frameOfPage(built, 99), 3);
  assert.equal(frameOfPage([fr('a', 1, 3)], 1), 0);
  assert.equal(frameOfPage([], 7), 0);
});
test('stepPage clamps to 1..pageCount', () => {
  assert.equal(stepPage(built, 5, 1, 5), 5);
  assert.equal(stepPage(built, 1, -1, 5), 1);
  assert.equal(stepPage(built, 2, 1, 5), 3);
  assert.equal(stepPage([], 1, 1, 0), 1);
});
test('an \\input between two frames of main.tex: main maps through its own frames', () => {
  // main.tex: frame A, \input{part}, frame C ; part.tex: frame B. Built order A, B, C.
  const frames = [fr('main.tex', 1, 1), fr('part.tex', 1, 2), fr('main.tex', 3, 3)];
  const main = '\\begin{frame}{A}\\end{frame}\n\\input{part}\n\\begin{frame}{C}\\end{frame}\n';
  assert.equal(frameAtCursor(frames, 'main.tex', main, 3), 2);
  assert.equal(frameAtCursor(frames, 'main.tex', main, 1), 0);
  assert.equal(frameAtCursor(frames, 'part.tex', '\\begin{frame}{B}\\end{frame}\n', 1), 1);
  assert.equal(lineOfFrame(frames, 2, 'main.tex', main), 3);
  assert.equal(lineOfFrame(frames, 1, 'main.tex', main), null);
});
