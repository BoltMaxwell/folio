import test from 'node:test';
import assert from 'node:assert/strict';
import {paragraphAround, renderTokens, diffTokens, locateSentence, utf16ToCodePoint, codePointToUtf16, applyRefine, applyState, clampPaneWidth, refineTarget} from './refine.ts';

test('paragraph stops at blank lines', () => {
  const doc = 'A.\n\nB one. B two.\n\nC.'; const i = doc.indexOf('B two');
  assert.deepEqual(paragraphAround(doc, i, i + 6), {text: 'B one. B two.', start: 4});
});
test('paragraph stops at \\section and display environments', () => {
  const doc = '\\section{X}\nAlpha beta.\n\\begin{equation}\nx\n\\end{equation}\nGamma.';
  assert.equal(paragraphAround(doc, doc.indexOf('beta'), doc.indexOf('beta') + 4).text, 'Alpha beta.');
});
test('selection across a blank line takes both blocks', () => {
  const doc = 'One.\n\nTwo.'; assert.equal(paragraphAround(doc, 0, doc.length).text, 'One.\n\nTwo.');
});
test('renderTokens: cite, ref, emph, escapes, dashes, unknown macro', () => {
  const keys = renderTokens('See~\\citep{a,b} and \\cref{fig:x}, \\emph{very} 2\\% -- \\foo{bar} \\baz.').map(t => t.key);
  assert.deepEqual(keys, ['See', '[a, b]', 'and', '[fig:x],', 'very', '2%', '–', 'bar', '\\baz.']);
});
test('math is one token rendered by KaTeX', () => {
  const [t] = renderTokens('$N = 10^4$'); assert.equal(t.key, '$N=10^4$'); assert.match(t.html, /katex/);
});
test('renderTokens survives unbalanced math and comments', () => {
  assert.doesNotThrow(() => renderTokens('half $x + 1 % trailing comment'));
});
test('diffTokens flags only changed words', () => {
  const [a, b] = diffTokens(renderTokens('it is good enough here'), renderTokens('it is sufficient here'));
  assert.deepEqual(a, [false, false, true, true, false]); assert.deepEqual(b, [false, false, true, false]);
});
test('locateSentence: offsets, then nearest occurrence, else null', () => {
  assert.equal(locateSentence('xx S. yy', 'S.', 3), 3);
  assert.equal(locateSentence('S. mid S. end', 'S.', 6), 7);
  assert.equal(locateSentence('nothing', 'S.', 0), null);
});
test('html is escaped (untrusted model output)', () => {
  const html = renderTokens('<img src=x onerror=alert(1)> \\texttt{<b>} \\foo{<i>} \\cite{<k>} $x') .map(t => t.html).join(' ');
  assert.doesNotMatch(html, /<img|<b>|<i>|<k>/);
  assert.match(html, /&lt;img/);
});
test('styles, quotes, spaces flags', () => {
  const t = renderTokens("``hi'' \\textbf{a b}---c");
  assert.deepEqual(t.map(x => x.key), ['“hi”', 'a', 'b—c']);
  assert.deepEqual(t.map(x => x.space), [false, true, true]);
  assert.match(t[1].html, /<strong>a<\/strong>/);
});

test('offsets convert between UTF-16 and code points around astral characters', () => {
  const doc = 'Let \u{1D465} vary. We fit \u{1D466} to data. End.';
  const s = 'We fit \u{1D466} to data.'; const u = doc.indexOf(s);
  assert.equal(u, 13); // 'Let ' + surrogate pair + ' vary. '
  assert.equal(utf16ToCodePoint(doc, u), 12); // astral char before the sentence counts once
  const end = utf16ToCodePoint(doc, u + s.length);
  assert.equal(end - utf16ToCodePoint(doc, u), Array.from(s).length); // astral char inside counts once
  assert.equal(codePointToUtf16(doc, 12), u);
  assert.equal(codePointToUtf16(doc, end), u + s.length);
  assert.equal(codePointToUtf16(doc, 999), doc.length);
  assert.equal(utf16ToCodePoint('plain', 3), 3); assert.equal(codePointToUtf16('plain', 3), 3);
});
test('applyRefine replaces at code-point offsets and refuses with the author-facing messages', () => {
  const s = 'Same \u{1D465}.'; const doc = 'A \u{1D465}. ' + s + ' ' + s;
  const second = doc.lastIndexOf(s);
  const round = {path: 'main.tex', sentence: s, start: utf16ToCodePoint(doc, second), results: {sol: {sentence: 'New.'}}};
  assert.equal(applyRefine(doc, 'main.tex', round, 'sol'), doc.slice(0, second) + 'New.');
  assert.equal(applyRefine('XX' + doc, 'main.tex', round, 'sol'), 'XX' + doc.slice(0, second) + 'New.'); // nearest occurrence
  assert.throws(() => applyRefine(doc, 'other.tex', round, 'sol'), {message: 'Open main.tex before applying this edit.'});
  assert.throws(() => applyRefine('gone', 'main.tex', round, 'sol'), {message: 'The sentence changed since the request; edit it by hand or refine again.'});
  assert.throws(() => applyRefine(doc, 'main.tex', round, 'opus'), {message: 'This model has no finished sentence to apply.'});
});

test('clampPaneWidth keeps 390 min and 360 for editor+PDF', () => {
  assert.equal(clampPaneWidth(200, 1600, false), 390);
  assert.equal(clampPaneWidth(1500, 1600, false), 1240);
  assert.equal(clampPaneWidth(1500, 1200, true), 1176);
  assert.equal(clampPaneWidth(800, 700, false), 390);
  assert.equal(clampPaneWidth(800, 400, true), 376);
});

test('refineTarget trims whitespace off the selection and keeps it inside its paragraph', () => {
  const doc = 'Intro.\n\nFirst sentence here. Second one.\n\nNext para.\n';
  const para = 'First sentence here. Second one.', pstart = doc.indexOf(para);
  const check = (from: number, to: number, sentence: string) => {
    const t = refineTarget(doc, from, to)!;
    assert.equal(t.sentence, sentence); assert.equal(t.paragraph, para); assert.equal(t.paragraphStart, pstart);
    assert.equal(doc.slice(t.start, t.end), sentence);
    assert.equal(t.paragraph.slice(t.start - t.paragraphStart, t.end - t.paragraphStart), sentence);
  };
  const second = doc.indexOf('Second one.');
  check(second, second + 'Second one.\n'.length, 'Second one.');            // trailing newline
  check(pstart - 1, pstart + 'First'.length, 'First');                       // starts on the blank line
  check(pstart - 2, pstart + para.length + 2, para);                         // paragraph plus blank lines around it
  check(second + 'Second one.'.length + 1, second, 'Second one.');           // backwards selection
  check(second, second + 'Second one.'.length, 'Second one.');               // already tight
  assert.equal(refineTarget(doc, pstart - 2, pstart), null);                 // whitespace only
  assert.equal(refineTarget(doc, 3, 3), null);                               // empty
});

test('applyState: after one Apply every Apply in that round locks', () => {
  const doc = 'Uses the velocity field. Later, the velocity field. ';
  const round = {id: 'r1', path: 'main.tex', sentence: 'the velocity field', start: 5,
    results: {sol: {sentence: 'the flow field'}, opus: {sentence: 'the speed field'}}};
  assert.equal(applyState(null, 'r1', 'sol'), 'ready');
  const after = applyRefine(doc, 'main.tex', round, 'sol');
  assert.equal(after, 'Uses the flow field. Later, the velocity field. ');
  const mark = {id: 'r1', model: 'sol'};
  assert.equal(applyState(mark, 'r1', 'sol'), 'applied');
  assert.equal(applyState(mark, 'r1', 'opus'), 'locked');
  // What the lock prevents: a second Apply would rewrite the other occurrence and report success.
  assert.equal(applyRefine(after, 'main.tex', round, 'opus'), 'Uses the flow field. Later, the speed field. ');
  assert.equal(applyState(mark, 'r2', 'opus'), 'ready');                     // a new round is free again
});
