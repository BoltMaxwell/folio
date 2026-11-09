import unittest

from line_edits import apply_spans, locate_span, merge_items, paper_macros, prose_blocks, style_problems

SOURCE = r"""\documentclass{article}
\newcommand{\guided}{guided search}
This preamble line is not prose.
\begin{document}
% An author comment that must be skipped.
\section{Intro}
\label{sec:intro}
We study surrogates. They are fast.

A second paragraph with $x^2$ maths
that wraps onto a second line. % trailing remark
\begin{figure}
\centering
Figure body text.
\caption{A caption that
spans two lines.}
\end{figure}
\begin{itemize}
\item A bullet scaffold.
\end{itemize}
\subsection{Detail}
Detail prose sits here.
\end{document}
"""


class HelperTests(unittest.TestCase):
    def test_prose_blocks_skip_scope(self):
        blocks = prose_blocks(SOURCE)
        self.assertEqual(len(blocks), 3, blocks)
        self.assertEqual([b['sec'] for b in blocks], ['Intro', 'Intro', 'Detail'])
        for b in blocks:
            self.assertEqual(SOURCE[b['start']:b['end']], b['text'])
            for banned in ('caption', r'\item', 'Figure body', 'preamble', 'author comment', r'\label'):
                self.assertNotIn(banned, b['text'])
        self.assertEqual(blocks[0]['text'], 'We study surrogates. They are fast.')
        self.assertTrue(blocks[1]['text'].endswith('% trailing remark'))

    def test_prose_blocks_without_document_environment(self):
        blocks = prose_blocks('\\section{A}\nOne sentence.\n\n\\begin{table}\nx\n\\end{table}\nTwo.\n')
        self.assertEqual([b['text'] for b in blocks], ['One sentence.', 'Two.'])

    def test_display_maths_stays_inside_its_paragraph(self):
        src = 'We minimise\n\\begin{equation}\nf(x)\n\\end{equation}\nwhere f is smooth.\n'
        [block] = prose_blocks(src)
        self.assertEqual(block['text'], src.strip())

    def test_locate_span_tolerates_reflowed_whitespace(self):
        text = 'Intro. We train\nthe model  quickly. Done.'
        start, end = locate_span(text, 'We train the model quickly.')
        self.assertEqual(text[start:end], 'We train\nthe model  quickly.')

    def test_locate_span_rejects_repeats_and_partial_words(self):
        self.assertIsNone(locate_span('Same here. Same here.', 'Same here.'))
        self.assertIsNone(locate_span('We train the model.', 'rain the'))
        self.assertIsNone(locate_span('Anything.', '   '))
        self.assertIsNone(locate_span('Anything.', 'Missing.'))

    def test_style_check_ignores_colons_in_keys_and_maths(self):
        self.assertEqual(style_problems(r'See Fig.~\ref{fig:a} and \cite{a:b}, with $f:X\to Y$ and \url{http://x}.'), [])
        self.assertEqual(style_problems(r'A thin\; space and \(a:b\) and \[c;d\].'), [])
        self.assertEqual(style_problems('Two parts: one.'), ['colon'])
        self.assertEqual(style_problems('One; two.'), ['semicolon'])
        self.assertEqual(style_problems('A: b; c.'), ['colon', 'semicolon'])

    def test_paper_macros(self):
        macros = paper_macros({'main.tex': SOURCE + r'\newcommand\fast{\textbf{fast}} \newcommand{\f}[1]{#1} \def\nn{nearest {neighbour}}',
                               'other.tex': r'\renewcommand*{\guided}{guided search}'})
        self.assertEqual(macros, {'guided': 'guided search', 'fast': r'\textbf{fast}', 'nn': 'nearest {neighbour}'})

    def test_apply_spans_multiline_and_one_pass(self):
        text = 'First one.\nSecond\nspans lines. Third.'
        new, applied, stale = apply_spans(text, {1: ('First one.', 'Opening.'), 2: ('Second\nspans lines.', 'Second.')})
        self.assertEqual(new, 'Opening.\nSecond. Third.')
        self.assertEqual((applied, stale), ([1, 2], []))

    def test_apply_skips_repeated_and_missing_spans(self):
        text = 'Keep me. Twice. Twice. End.'
        new, applied, stale = apply_spans(text, {1: ('Keep me.', 'Kept.'), 2: ('Twice.', 'Once.'), 3: ('Gone.', 'X.')})
        self.assertEqual(new, 'Kept. Twice. Twice. End.')
        self.assertEqual((applied, stale), ([1], [2, 3]))

    def test_apply_marks_overlapping_span_stale(self):
        text = 'Alpha beta gamma.'
        new, applied, stale = apply_spans(text, {1: ('Alpha beta', 'A b'), 2: ('beta gamma.', 'B g.')})
        self.assertEqual((new, applied, stale), ('A b gamma.', [1], [2]))

    def test_merge_joins_equal_spans_and_drops_overlaps(self):
        def item(orig, start, ref):
            return {'sec': 'S', 'orig': orig, 'start': start, 'end': start + len(orig), 'ref': ref, 'note': 'n', 'warnings': []}
        merged = merge_items({
            'opus': [item('Second.', 20, 'Opus 2.'), item('Firs', 0, 'overlap')],
            'sol': [item('Third.', 40, 'Sol 3.'), item('First one.', 0, 'Sol 1.'), item('Second.', 20, 'Sol 2.')],
        })
        self.assertEqual([m['id'] for m in merged], [1, 2, 3])
        self.assertEqual([m['orig'] for m in merged], ['First one.', 'Second.', 'Third.'])
        self.assertEqual([o['model'] for o in merged[1]['options']], ['sol', 'opus'])
        self.assertEqual([o['ref'] for o in merged[0]['options']], ['Sol 1.'])
        self.assertEqual(set(merged[0]), {'id', 'sec', 'orig', 'options', 'revised', 'applied', 'stale'})
        self.assertFalse(merged[0]['revised'] or merged[0]['applied'] or merged[0]['stale'])


if __name__ == '__main__':
    unittest.main()
