import unittest

from refine_store import MARK_CLOSE, MARK_OPEN, OUTPUT_SCHEMA, SYSTEM_PROMPT, build_prompt, meaning_warnings


class GuardTests(unittest.TestCase):
    def test_identical_has_no_warnings(self):
        s = r'Trained on $N=10^4$ samples \citep{smith2024}, error is 2\% (Fig.~\ref{fig:a}).'
        self.assertEqual(meaning_warnings(s, s), [])

    def test_dropped_citation(self):
        self.assertIn('Dropped citation `smith2024`', meaning_warnings(r'x \citep{smith2024,lee}', r'x \citep{lee}'))

    def test_added_citation(self):
        self.assertIn('Added citation `new`', meaning_warnings(r'x \cite{a}', r'x \cite{a,new}'))

    def test_number_changed(self):
        self.assertIn('Number changed: `2` → `3`', meaning_warnings('an error of 2 percent', 'an error of 3 percent'))

    def test_number_dropped_and_added_separately(self):
        w = meaning_warnings('values 1 and 2', 'value 1')
        self.assertIn('Dropped number `2`', w)
        w = meaning_warnings('value 1', 'values 1 and 2')
        self.assertIn('Added number `2`', w)

    def test_label_dropped(self):
        self.assertIn('Dropped reference `eq:1`', meaning_warnings(r'see \eqref{eq:1}', 'see above'))

    def test_math_whitespace_is_ignored_but_change_is_not(self):
        self.assertEqual(meaning_warnings('$a + b$', '$a+b$'), [])
        self.assertIn('Maths changed', meaning_warnings('$a+b$', '$a-b$'))

    def test_math_digits_are_not_numbers(self):
        self.assertEqual(meaning_warnings('$x^2$ here', 'here $x^2$'), [])

    def test_reordered_citations_are_fine(self):
        self.assertEqual(meaning_warnings(r'\cite{a,b} x', r'x \cite{b, a}'), [])


class PromptTests(unittest.TestCase):
    def test_prompt_marks_sentence_once(self):
        p = build_prompt('One. Two here. Three.', 5, 'Two here.', 'tighter')
        self.assertIn('One. <<<SENTENCE>>>Two here.<<<END SENTENCE>>> Three.', p)
        self.assertIn('tighter', p)
        self.assertEqual(p.count(MARK_OPEN), 1)

    def test_empty_instruction_says_none(self):
        self.assertIn('none', build_prompt('A b.', 0, 'A b.', '  ').lower())

    def test_offset_mismatch_raises(self):
        with self.assertRaises(ValueError):
            build_prompt('One. Two here. Three.', 4, 'Two here.', '')

    def test_constants(self):
        self.assertEqual(OUTPUT_SCHEMA['required'], ['sentence', 'note'])
        self.assertIn(MARK_OPEN, SYSTEM_PROMPT)


if __name__ == '__main__':
    unittest.main()
