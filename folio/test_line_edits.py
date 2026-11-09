import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest.mock import patch

import line_edits
from assistant_store import Assistant
from folio_config import DEFAULT_EDITABLE as EDITABLE
from latex_server import LocalHTTPServer, Workspace, handler
from paper_versions import PaperVersions
from line_edits import (LineEdits, SYSTEM_PROMPT, apply_spans, locate_span, merge_items, paper_macros, prose_blocks,
                        style_problems)
from test_refine import FAKE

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


DOC = r"""\documentclass{article}
\newcommand{\fast}{quick}
\begin{document}
\section{Intro}
We study fast surrogates. They are quick.

\subsection{Method}
The method is simple and it works well.
\end{document}
"""
FIRST, SECOND, THIRD = 'We study fast surrogates.', 'They are quick.', 'The method is simple and it works well.'


def item(orig, ref, sec='Topic', note='smoother'):
    return {'sec': sec, 'orig': orig, 'ref': ref, 'note': note}


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        for name in EDITABLE:
            path = root / 'manuscript' / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('Neutral test source')
        (root / 'manuscript' / 'main.tex').write_text(DOC)
        bin_dir = root / 'bin'
        bin_dir.mkdir()
        for kind in ('codex', 'claude'):
            fake = bin_dir / kind
            fake.write_text(FAKE.format(python=sys.executable, kind=kind))
            fake.chmod(0o755)
        self.log = root / 'calls.jsonl'
        env = patch.dict(os.environ, {'FOLIO_CODEX': str(bin_dir / 'codex'), 'FOLIO_CLAUDE': str(bin_dir / 'claude'),
                                      'FAKE_LOG': str(self.log), 'MODE': 'ok', 'ANTHROPIC_API_KEY': 'sk-ant-test',
                                      'OPENAI_API_KEY': 'sk-test',
                                      'FAKE_ITEMS': json.dumps([item(FIRST, 'We study fast surrogate models.'),
                                                                item(THIRD, 'The method is simple and works well.')])})
        env.start()
        self.addCleanup(env.stop)
        account = patch.object(Assistant, 'account', return_value={'connected': True, 'message': 'Using your ChatGPT sign-in'})
        account.start()
        self.addCleanup(account.stop)
        self.workspace = Workspace(root, root / 'runtime')
        self.workspace.versions = PaperVersions(self.workspace.project)
        self.assistant = Assistant(self.workspace)
        self.store = LineEdits(self.workspace, self.assistant)
        self.addCleanup(self.stop)

    def stop(self):
        self.store.cancel({'path': 'main.tex'})
        self.join()

    def join(self):
        for thread in list(self.store.threads):
            thread.join(timeout=20)
            self.assertFalse(thread.is_alive())

    def generate(self, models=('sol',), mode='all'):
        started = self.store.start({'path': 'main.tex', 'models': list(models), 'effort': 'high', 'mode': mode})
        self.assertEqual(started['status'], 'running')
        self.join()
        return self.store.session('main.tex')

    def calls(self, kind):
        return [c for c in map(json.loads, self.log.read_text().splitlines()) if c['kind'] == kind]

    def rewrite(self, text):
        current = self.workspace.file('main.tex')
        self.workspace.save('main.tex', text, current['version'], message='Author edit')

    def test_generate_keeps_valid_items_and_counts_dropped(self):
        raw = [item(FIRST, 'We study fast surrogate models.', sec='Scope'),
               item('They  are\nquick.', 'Two parts: they are quick.'),      # colon in ref
               item('A sentence that is not in the file.', 'Anything.'),
               item(r'\newcommand{\fast}{quick}', 'Preamble is not prose.'),
               item(THIRD, THIRD),                                             # unchanged, dropped silently
               {'orig': 3}]
        with patch.dict(os.environ, {'FAKE_ITEMS': json.dumps(raw)}):
            session = self.generate()
        self.assertEqual(session['status'], 'complete')
        self.assertEqual(session['dropped'], {'style': 1, 'unmatched': 3})
        [only] = session['items']
        self.assertEqual((only['id'], only['sec'], only['orig']), (1, 'Scope', FIRST))
        self.assertEqual(only['options'], [{'model': 'sol', 'ref': 'We study fast surrogate models.', 'note': 'smoother',
                                            'warnings': []}])
        self.assertEqual(session['macros'], {'fast': 'quick'})
        self.assertNotIn('items', session['jobs']['sol'])

    def test_prompt_contains_prose_blocks_only_and_rules(self):
        self.generate(models=('opus',))
        [call] = self.calls('claude')
        self.assertIn('They are quick.', call['stdin'])
        self.assertIn('Section: Method', call['stdin'])
        self.assertNotIn('newcommand', call['stdin'])
        argv = call['argv']
        self.assertEqual(argv[argv.index('--system-prompt') + 1], SYSTEM_PROMPT)
        self.assertIn('no colons and no semicolons', SYSTEM_PROMPT.replace('\n', ' ').lower())
        self.assertIn('--json-schema', argv)
        self.assertIsNone(call['env']['ANTHROPIC_API_KEY'])

    def test_both_models_merge_into_options(self):
        with patch.dict(os.environ, {'FAKE_ITEMS_codex': json.dumps([item(FIRST, 'Sol version.')]),
                                     'FAKE_ITEMS_claude': json.dumps([item(FIRST, 'Opus version.'),
                                                                      item(THIRD, 'Opus only.')])}):
            session = self.generate(models=('opus', 'sol'))
        self.assertEqual([i['orig'] for i in session['items']], [FIRST, THIRD])
        self.assertEqual([(o['model'], o['ref']) for o in session['items'][0]['options']],
                         [('sol', 'Sol version.'), ('opus', 'Opus version.')])
        self.assertEqual(set(session['jobs']), {'sol', 'opus'})

    def test_one_model_failing_keeps_the_other(self):
        with patch.dict(os.environ, {'FAKE_ITEMS_claude': 'not json'}):
            session = self.generate(models=('sol', 'opus'))
        self.assertEqual(session['status'], 'complete')
        self.assertEqual(session['jobs']['opus']['status'], 'failed')
        self.assertEqual(len(session['items']), 2)

    def test_submit_applies_in_one_commit_and_keeps_history(self):
        self.generate()
        self.store.decide({'path': 'main.tex', 'accepted': [1, 2], 'edits': {'2': 'The method works.'}, 'choices': {}})
        before = len(self.workspace.versions.history('main.tex'))
        result = self.store.submit({'path': 'main.tex'})
        self.assertEqual((result['applied'], result['stale']), ([1, 2], []))
        text = self.workspace.file('main.tex')['content']
        self.assertIn('We study fast surrogate models. They are quick.', text)
        self.assertIn('The method works.\n', text)
        history = self.workspace.versions.history('main.tex')
        self.assertEqual(history[0]['message'], 'Line edits: 2 sentences in main.tex')
        self.assertLessEqual(len(history) - before, 2)   # at most the "Before" snapshot and the edit itself
        session = result['session']
        self.assertTrue(all(i['applied'] for i in session['items']))
        self.assertEqual(session['decisions'], {'accepted': [], 'edits': {}, 'choices': {}})
        [submission] = session['submissions']
        self.assertEqual(submission['text'], {'1': 'We study fast surrogate models.', '2': 'The method works.'})
        with self.assertRaises(ValueError):
            self.store.decide({'path': 'main.tex', 'accepted': [1], 'edits': {}, 'choices': {}})

    def test_submit_skips_changed_text_as_stale(self):
        self.generate()
        self.rewrite(DOC.replace(THIRD, 'The author rewrote this sentence.'))
        self.store.decide({'path': 'main.tex', 'accepted': [1, 2], 'edits': {}, 'choices': {}})
        result = self.store.submit({'path': 'main.tex'})
        self.assertEqual((result['applied'], result['stale']), ([1], [2]))
        stale = result['session']['items'][1]
        self.assertTrue(stale['stale'] and not stale['applied'])
        self.assertEqual(self.workspace.versions.history('main.tex')[0]['message'],
                         'Line edits: 1 sentence in main.tex')
        self.assertEqual(result['session']['decisions']['accepted'], [])

    def test_submit_requires_an_accepted_item(self):
        self.generate()
        with self.assertRaises(ValueError):
            self.store.submit({'path': 'main.tex'})

    def test_regenerate_revises_undecided_only(self):
        with patch.dict(os.environ, {'FAKE_ITEMS': json.dumps([item(FIRST, 'First v1.'), item(SECOND, 'Second v1.'),
                                                               item(THIRD, 'Third v1.')])}):
            self.generate()
        self.store.decide({'path': 'main.tex', 'accepted': [1], 'edits': {}, 'choices': {}})
        self.rewrite(DOC.replace(SECOND, 'Entirely new words here.'))
        with patch.dict(os.environ, {'FAKE_ITEMS': json.dumps([item(FIRST, 'First v2.'), item(THIRD, 'Third v2.')])}):
            session = self.generate(mode='undecided')
        self.assertEqual([i['id'] for i in session['items']], [1, 3])          # item 2's sentence is gone
        first, third = session['items']
        self.assertEqual(first['options'][0]['ref'], 'First v1.')              # accepted, left alone
        self.assertFalse(first['revised'])
        self.assertEqual(third['options'][0]['ref'], 'Third v2.')
        self.assertTrue(third['revised'])
        self.assertEqual(session['decisions']['accepted'], [1])
        self.assertEqual(session['dropped']['unmatched'], 1)                    # the suggestion for accepted item 1
        self.assertIn('Sentences to revise', self.calls('codex')[-1]['stdin'])
        self.assertIn('Third v1.', self.calls('codex')[-1]['stdin'])

    def test_regenerate_keeps_old_suggestion_when_model_declines(self):
        self.generate()
        with patch.dict(os.environ, {'FAKE_ITEMS': '[]'}):
            session = self.generate(mode='undecided')
        self.assertEqual([i['options'][0]['ref'] for i in session['items']],
                         ['We study fast surrogate models.', 'The method is simple and works well.'])
        self.assertFalse(any(i['revised'] for i in session['items']))

    def test_start_validates_and_refuses_while_running(self):
        for bad in ({'models': []}, {'models': ['gpt']}, {'effort': 'huge'}, {'mode': 'some'}, {'path': '../x.tex'},
                    {'path': 7}, {'mode': 'undecided'}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.store.start({'path': 'main.tex', 'models': ['sol'], 'effort': 'high', **bad})
        with patch.object(line_edits, 'FILE_LIMIT', 10), self.assertRaises(ValueError):
            self.store.start({'path': 'main.tex', 'models': ['sol']})
        self.assertFalse(self.log.exists())
        with patch.dict(os.environ, {'MODE': 'sleep'}):
            self.store.start({'path': 'main.tex', 'models': ['sol']})
            with self.assertRaisesRegex(ValueError, 'already running'):
                self.store.start({'path': 'main.tex', 'models': ['sol']})
            deadline = time.monotonic() + 10
            while not self.store.processes:
                self.assertLess(time.monotonic(), deadline, 'fake CLI never started')
                time.sleep(0.01)
            self.assertEqual(self.store.cancel({'path': 'main.tex'}), {'ok': True})
            self.join()
        session = self.store.session('main.tex')
        self.assertEqual(session['status'], 'cancelled')
        self.assertEqual(session['jobs']['sol']['status'], 'cancelled')

    def test_restart_marks_running_session_failed(self):
        self.store.store({'path': 'main.tex', 'status': 'running', 'items': [], 'jobs': {'sol': {'status': 'running'}}})
        session = LineEdits(self.workspace, self.assistant).session('main.tex')
        self.assertEqual((session['status'], session['error']), ('failed', 'Interrupted by server restart.'))
        self.assertEqual(session['jobs']['sol']['status'], 'failed')

    def test_decide_validates(self):
        self.generate()
        bad = [{'accepted': [9]}, {'accepted': ['1']}, {'accepted': 1}, {'edits': {'1': 'x' * 20_001}},
               {'edits': {'x': 'y'}}, {'edits': {'1': 3}}, {'choices': {'1': 1}}, {'choices': {'1': True}}]
        for overrides in bad:
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                self.store.decide({'path': 'main.tex', 'accepted': [], 'edits': {}, 'choices': {}, **overrides})
        saved = self.store.decide({'path': 'main.tex', 'accepted': [2, 2], 'edits': {'1': 'Mine.'}, 'choices': {'1': 0}})
        self.assertEqual(saved, {'accepted': [2], 'edits': {'1': 'Mine.'}, 'choices': {'1': 0}})
        self.assertEqual(self.store.session('main.tex')['decisions'], saved)

    def test_discard_removes_session(self):
        self.generate()
        self.assertEqual(self.store.discard({'path': 'main.tex'}), {})
        self.assertEqual(self.store.session('main.tex'), {})

    def test_http_routes(self):
        server = LocalHTTPServer(('127.0.0.1', 0), handler(self.workspace))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def stop():
            server.shutdown()
            server.server_close()
            thread.join(timeout=10)
        self.addCleanup(stop)
        base = f'http://127.0.0.1:{server.server_address[1]}/latex-api/line-edits'

        def get(path):
            try:
                with urllib.request.urlopen(base + '?path=' + urllib.parse.quote(path), timeout=10) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as error:
                with error:
                    return error.code, json.loads(error.read())

        def post(route, body, write=True):
            headers = {'Content-Type': 'application/json', **({'X-Folio-Write': '1'} if write else {})}
            try:
                with urllib.request.urlopen(urllib.request.Request(f'{base}/{route}', json.dumps(body).encode(), headers),
                                            timeout=10) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as error:
                with error:
                    return error.code, json.loads(error.read())

        self.assertEqual(get('main.tex'), (200, {}))
        self.assertEqual(get('../x.tex')[0], 400)
        for route in ('start', 'cancel', 'decide', 'submit', 'discard'):
            self.assertEqual(post(route, {'path': 'main.tex'}, write=False)[0], 403)
        self.assertEqual(post('start', {'path': 'main.tex', 'models': []})[0], 409)
        self.assertEqual(post('unknown', {'path': 'main.tex'})[0], 404)
        self.assertEqual(post('cancel', {'path': 'main.tex'}), (200, {'ok': False}))
        self.assertEqual(post('discard', {'path': 'main.tex'}), (200, {}))


if __name__ == '__main__':
    unittest.main()
