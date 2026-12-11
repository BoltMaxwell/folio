import unittest

from deck import frame_label, frame_pages, frame_sources, frame_table, overflow_pages

# Real output of: tectonic --only-cached --untrusted --synctex --keep-logs --keep-intermediates --reruns 2
# on three frames (three steps, an overflowing frame, a plain frame).
NAV = r'''\headcommand {\beamer@framepages {1}{3}}
\headcommand {\beamer@framepages {4}{4}}
\headcommand {\beamer@framepages {5}{5}}
'''
LOG = r'''
) (main.nav) [1

] [2

] [3

]
Overfull \vbox (353.46657pt too high) detected at line 4
 []

[4

] [5

]
'''
# The starter deck with one frame edited to \place{0.9}{0.5}[0.3]{x}: one warning per overlay step (pages 9 and 10).
PLACE_LOG = r'''
] [8

]

Package foliodeck Warning: placed box leaves the slide.

[9

]

Package foliodeck Warning: placed box leaves the slide.

[10

]
'''
MAIN = '\\begin{frame}{One} a \\pause b \\pause c \\end{frame}\n\\begin{frame}\n  x\n\\end{frame}\n'


class DeckTests(unittest.TestCase):
    def test_frame_label_forms(self):
        cases = {
            r'\begin{frame}[label=results]': 'results',
            r'\begin{frame}[plain,label=x]{T}': 'x',
            r'\begin{frame}[label=x,fragile]{T}': 'x',
            r'\begin{frame}<2->[label={a,b}]{T}': 'a,b',
            r'\begin{frame}[ label = spaced ]{T}': 'spaced',
            r'\begin{frame}{T}': '',
            r'\begin{frame}[plain]{T}': '',
            r'\begin{frame}' + '\n' + r'\frametitle{T}[label=no]': '',
            r'\begin{frame}[<+->][label=x]{T}': 'x',
        }
        for source, want in cases.items():
            self.assertEqual(frame_label(source, len(r'\begin{frame}')), want, source)

    def test_frame_sources_carry_label_and_title(self):
        text = '\\begin{frame}[label=intro]\n\\frametitle{Hello}\n\\end{frame}\n% \\begin{frame}[label=no]\n'
        frames = frame_sources({'main.tex': text}, ['main.tex'])
        self.assertEqual([(f['label'], f['title']) for f in frames], [('intro', 'Hello')])

    def test_frame_sources_read_title_after_two_option_groups(self):
        frames = frame_sources({'main.tex': '\\begin{frame}[<+->][label=x]{T}\n\\end{frame}\n'}, ['main.tex'])
        self.assertEqual([(f['label'], f['title']) for f in frames], [('x', 'T')])

    def test_frame_table_fallback_has_empty_labels(self):
        table = frame_table('', '', {'main.tex': ''}, ['main.tex'], 2)
        self.assertEqual([f['label'] for f in table['frames']], ['', ''])

    def test_frame_pages_reads_ranges(self):
        self.assertEqual(frame_pages(NAV), [(1, 3), (4, 4), (5, 5)])
        self.assertEqual(frame_pages(''), [])

    def test_frame_sources_order_lines_titles(self):
        sources = {
            'main.tex': MAIN + '\\begin{frame}<1->[t]{The $\\mathbb{E}$ step}\\end{frame}\n',
            'b.tex': '% c\n\\begin{frame}[fragile]\n\\frametitle{Later}\nx\n\\end{frame}\n\\begin{frame}\\end{frame}\n',
        }
        got = frame_sources(sources, ['b.tex', 'main.tex'])
        self.assertEqual([(g['file'], g['line'], g['title']) for g in got], [
            ('b.tex', 2, 'Later'), ('b.tex', 6, ''), ('main.tex', 1, 'One'), ('main.tex', 2, ''),
            ('main.tex', 5, 'The $\\mathbb{E}$ step')])

    def test_commented_frame_is_not_counted(self):
        src = '% \\begin{frame}{No}\nx % \\begin{frame}{No}\n\\% \\begin{frame}{Yes}\n'
        self.assertEqual(frame_sources({'a.tex': src}, ['a.tex']), [{'file': 'a.tex', 'line': 3, 'title': 'Yes', 'label': ''}])

    def test_frame_sources_follows_input_between_frames(self):
        sources = {
            'main.tex': '\\begin{frame}{A}\\end{frame}\n\\input{part}\n\\begin{frame}{C}\\end{frame}\n',
            'part.tex': '\\begin{frame}{B}\\end{frame}\n',
        }
        got = frame_sources(sources, ['main.tex', 'part.tex'])
        self.assertEqual([(g['file'], g['line'], g['title']) for g in got],
                         [('main.tex', 1, 'A'), ('part.tex', 1, 'B'), ('main.tex', 3, 'C')])

    def test_frame_sources_input_cycle_terminates(self):
        sources = {'a.tex': '\\begin{frame}{A}\\end{frame}\n\\input{b}\n',
                   'b.tex': '\\input{a.tex}\n\\begin{frame}{B}\\end{frame}\n'}
        got = frame_sources(sources, ['a.tex', 'b.tex'])
        self.assertEqual([(g['file'], g['title']) for g in got], [('a.tex', 'A'), ('b.tex', 'B')])

    def test_overflow_attributed_to_next_page(self):
        self.assertEqual(overflow_pages(LOG), {4})

    def test_wrapped_marker_and_warning(self):
        # TeX wraps log lines at 79 characters: a warning or a page number can be cut mid-token.
        warning = 'Package foliodeck Warning: placed box leaves the slide.'
        line = 'q' * 30 + warning[:49]
        self.assertEqual(overflow_pages(line + warning[49:] + '\n\n[8\n]'), {8})
        self.assertEqual(overflow_pages(line + '\n' + warning[49:] + '\n\n[7\n]'), {7})
        self.assertEqual(overflow_pages('Overfull \\vbox x\n\n' + 'q' * 78 + '[\n12\n]'), {12})
        self.assertEqual(overflow_pages('Overfull \\vbox x\n\n' + 'q' * 76 + ' [1\n2\n]'), {12})
        self.assertEqual(overflow_pages('Overfull \\vbox x\n\n] done'), set())

    def test_echoed_bracketed_number_is_not_a_page_marker(self):
        for echo in ('[0.3]', '[12]'):
            log = '[1\n] [2\n] [3\n]\nOverfull \\vbox (5pt too high) detected\n' + echo + '\n[4\n]\n'
            self.assertEqual(overflow_pages(log), {4}, echo)

    def test_place_warning_counts_as_overflow(self):
        self.assertEqual(overflow_pages(PLACE_LOG), {9, 10})

    def test_frame_table_happy_path(self):
        sources = {'main.tex': MAIN + '\\begin{frame}{Three} z \\end{frame}\n'}
        t = frame_table(NAV, LOG, sources, ['main.tex'], 5)
        self.assertTrue(t['mapped'])
        self.assertEqual(t['overflow'], [1])
        self.assertEqual(t['frames'][0], {'first': 1, 'last': 3, 'file': 'main.tex', 'line': 1, 'title': 'One', 'label': ''})

    def test_frame_table_falls_back_on_count_mismatch(self):
        t = frame_table(NAV, LOG, {'main.tex': MAIN}, ['main.tex'], 5)
        self.assertFalse(t['mapped'])
        self.assertEqual(len(t['frames']), 5)
        self.assertEqual(t['frames'][3], {'first': 4, 'last': 4, 'file': None, 'line': None, 'title': '', 'label': ''})
        self.assertEqual(t['overflow'], [3])

    def test_frame_table_falls_back_when_ranges_do_not_tile(self):
        sources = {'main.tex': MAIN + '\\begin{frame}\\end{frame}\n'}
        t = frame_table(NAV, LOG, sources, ['main.tex'], 6)
        self.assertFalse(t['mapped'])
        self.assertEqual(len(t['frames']), 6)

    def test_frame_table_empty_nav_and_zero_pages(self):
        t = frame_table('', '', {}, [], 0)
        self.assertEqual(t, {'frames': [], 'overflow': [], 'mapped': False})
        t = frame_table('garbage', LOG, {'main.tex': MAIN}, ['main.tex'], 0)
        self.assertEqual(t['frames'], [])
        self.assertEqual(t['overflow'], [])


if __name__ == '__main__':
    unittest.main()
