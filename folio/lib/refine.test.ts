import test from 'node:test';
import assert from 'node:assert/strict';
import {paragraphAround, renderTokens, diffTokens, locateSentence} from './refine.ts';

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
