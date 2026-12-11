import {test} from 'node:test';
import assert from 'node:assert/strict';
import {matchNotes, parseNotes, parseTimeLimit, plainTitle, renderNotes} from './notes.ts';
import type {Frame} from './deck.ts';

const f = (title: string, label = ''): Frame => ({first: 1, last: 1, file: 'main.tex', line: 1, title, label});

test('plainTitle strips TeX markup', () => {
  assert.equal(plainTitle('Why $L^2$ \\emph{fails}'), 'Why L^2 fails');
  assert.equal(plainTitle('  R\\&D \\textbf{ plan } '), 'R&D plan');
});
test('parseNotes splits on level-two headings only', () => {
  const s = parseNotes('reminder\n\n## A\none\n### sub\ntwo\n\n## B\n');
  assert.deepEqual(s, [{key: 'A', body: 'one\n### sub\ntwo'}, {key: 'B', body: ''}]);
});
test('parseNotes tolerates CRLF, closing hashes and trailing spaces', () => {
  assert.deepEqual(parseNotes('## Results ##  \r\nline\r\n'), [{key: 'Results', body: 'line'}]);
});
test('label wins over title', () => {
  const m = matchNotes([{key: 'results', body: 'L'}], [f('Results'), f('Other', 'results')]);
  assert.deepEqual(m, {byFrame: [null, 'L'], unmatched: []});
});
test('title match ignores case, spacing and markup', () => {
  const m = matchNotes([{key: 'why l^2  fails', body: 'T'}], [f('Why $L^2$ \\emph{fails}')]);
  assert.deepEqual(m.byFrame, ['T']);
});
test('repeated titles are taken in order, extras reported', () => {
  const m = matchNotes([{key: 'Demo', body: '1'}, {key: 'Demo', body: '2'}, {key: 'Demo', body: '3'}], [f('Demo'), f('X'), f('Demo')]);
  assert.deepEqual(m, {byFrame: ['1', null, '2'], unmatched: ['Demo']});
});
test('untitled frames are reached only by label', () => {
  const m = matchNotes([{key: '', body: 'a'}, {key: 'cover', body: 'b'}], [f('', 'cover'), f('')]);
  assert.deepEqual(m, {byFrame: ['b', null], unmatched: ['']});
});
test('frames cached without label or title do not throw', () => {
  const old = {first: 1, last: 1, file: null, line: null} as unknown as Frame;
  assert.deepEqual(matchNotes([{key: 'x', body: 'b'}], [old]), {byFrame: [null], unmatched: ['x']});
});
test('renderNotes escapes HTML and renders the subset', () => {
  const html = renderNotes('<img src=x onerror=alert(1)>\n\n- **bold** and *it*\n- $x^2$');
  assert.ok(!html.includes('<img'));
  assert.ok(html.includes('&lt;img'));
  assert.match(html, /<ul>[\s\S]*<strong>bold<\/strong>[\s\S]*<em>it<\/em>[\s\S]*katex[\s\S]*<\/ul>/);
});
test('plainTitle turns a TeX line break and a tie into spaces', () => {
  assert.equal(plainTitle('A \\\\ B~C'), 'A B C');
});
test('renderNotes escapes HTML inside math', () => {
  for (const src of ['$<img src=x onerror=alert(1)>$', '$\\href{javascript:alert(1)}{x}$']) {
    const html = renderNotes(src);
    assert.ok(!html.includes('<img'), src);
    assert.ok(!html.includes('href="javascript:'), src);
  }
});

test('parseTimeLimit reads a time line above the first heading, in seconds', () => {
  assert.equal(parseTimeLimit('notes\ntime: 20\n\n## A\n'), 1200);
  assert.equal(parseTimeLimit('Time limit: 12:30\r\n## A\n'), 750);
  assert.equal(parseTimeLimit('  time : 7.5 min  \n'), 450);
  assert.equal(parseTimeLimit('time: 45 minutes\n'), 2700);
});
test('parseTimeLimit ignores other text, zero, and lines under a heading', () => {
  assert.equal(parseTimeLimit('no limit here\n## A\ntime: 20\n'), null);
  assert.equal(parseTimeLimit('time: 0\n'), null);
  assert.equal(parseTimeLimit('The time: 20 of day\n'), null);
  assert.equal(parseTimeLimit(''), null);
});
