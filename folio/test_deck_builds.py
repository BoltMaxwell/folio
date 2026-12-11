import io
import json
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pypdf import PdfWriter

import paper_projects
from folio_config import DEFAULT_EDITABLE as EDITABLE
from latex_server import PRIMING_HINT as HINT, Workspace, LocalHTTPServer
from paper_projects import Projects, project_handler

DECK = ('\\documentclass{beamer}\n\\begin{document}\n'
        '\\begin{frame}{One}a\\end{frame}\n\\begin{frame}{Two}b\\end{frame}\n\\end{document}\n')
RUN = subprocess.run  # latex_server.subprocess is the module itself, so Git must still reach the real one.
OVERFULL = '[1]\nOverfull \\vbox (3.0pt too high) detected at line 4\n[2]\n'


class FakeCompiler:
    """Stands in for Tectonic and pdftoppm; writes a real two-page PDF, SyncTeX, .nav and .log into --outdir."""

    def __init__(self, workspace=None):
        self.workspace, self.calls, self.renders = workspace, [], []
        self.pages, self.log, self.fail, self.timeout = 2, OVERFULL, None, False
        self.hold, self.entered, self.expected = None, threading.Event(), 0

    def __call__(self, command, cwd=None, **kwargs):
        if 'pdftoppm' in command[0]:
            self.renders.append(command)
            Path(command[-1] + '.png').write_bytes(b'png')
            return SimpleNamespace(returncode=0, stdout=b'', stderr=b'')
        if 'tectonic' not in command[0]:
            return RUN(command, cwd=cwd, **kwargs)
        source = Path(cwd)
        self.calls.append({'main': (source / 'main.tex').read_text(), 'grid': (source / 'folio-grid.on').exists(),
                           'building': self.workspace.building if self.workspace else None})
        if len(self.calls) >= self.expected:
            self.entered.set()
        if self.hold and not self.hold.wait(10):
            raise AssertionError('fake compiler was never released')
        if self.timeout:
            raise subprocess.TimeoutExpired(command, 180)
        if self.fail is not None:
            return SimpleNamespace(returncode=1, stdout='note: Running TeX ...\n', stderr=self.fail)
        output = Path(command[command.index('--outdir') + 1])
        writer = PdfWriter()
        for _ in range(self.pages):
            writer.add_blank_page(width=364, height=205)
        buffer = io.BytesIO()
        writer.write(buffer)
        (output / 'main.pdf').write_bytes(buffer.getvalue())
        (output / 'main.synctex.gz').write_bytes(b'synctex')
        (output / 'main.nav').write_text(''.join(f'\\headcommand {{\\beamer@framepages {{{p}}}{{{p}}}}}\n'
                                                 for p in range(1, self.pages + 1)))
        (output / 'main.log').write_text(self.log)
        return SimpleNamespace(returncode=0, stdout='note: Running TeX ...\n', stderr='')


class DeckBuildTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        paper = self.root / 'first' / 'manuscript'
        paper.mkdir(parents=True)
        for name in EDITABLE:
            (paper / name).write_text('A neutral test sentence.\n')
        self.paper = Workspace(paper.parent, self.root / 'runtime' / 'first')
        self.projects = Projects(self.paper, self.root / 'projects.json', self.root / 'Papers')
        starter = self.root / 'deck-starter'
        starter.mkdir()
        (starter / 'main.tex').write_text(DECK)
        (starter / 'foliodeck.sty').write_text('% placement\n')
        for patcher in (patch.dict(paper_projects.STARTERS, {'deck': starter}), patch.object(Workspace, 'prewarm')):
            self.prewarm = patcher.start()
            self.addCleanup(patcher.stop)
        with patch.object(Workspace, 'compile'):
            self.deck_id = self.projects.create('Group meeting', kind='deck')['id']
        self.deck = self.projects.get(self.deck_id)
        self.fake = FakeCompiler(self.deck)
        patcher = patch('latex_server.subprocess.run', self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)

    def builds(self, ws):
        folder = ws.cache / 'builds'
        return sorted(p.name for p in folder.iterdir()) if folder.exists() else []

    def compiled(self, ws):
        ws._compile(ws.sources(), ws.revision)
        self.assertEqual(ws.last_error, '')
        return ws.latest

    def test_paper_build_metadata_keys_unchanged(self):
        metadata = self.compiled(self.paper)
        self.assertEqual(set(metadata), {'id', 'builtAt', 'revision', 'seconds', 'pages', 'pdfHash'})
        self.assertEqual(json.loads((self.paper.cache / 'builds' / metadata['id'] / 'metadata.json').read_text()), metadata)

    def test_deck_build_metadata_has_frames_overflow_mapped(self):
        metadata = self.compiled(self.deck)
        self.assertTrue(metadata['mapped'])
        self.assertEqual(metadata['frames'], [
            {'first': 1, 'last': 1, 'file': 'main.tex', 'line': 3, 'title': 'One', 'label': ''},
            {'first': 2, 'last': 2, 'file': 'main.tex', 'line': 4, 'title': 'Two', 'label': ''}])
        self.assertEqual(metadata['overflow'], [1])
        self.assertNotIn('draft', metadata)
        self.assertFalse(self.fake.calls[-1]['grid'])

    def test_draft_leaves_latest_files_history_and_building_untouched(self):
        latest = self.compiled(self.deck)
        snapshot = lambda: (self.deck.latest, self.deck.latest_file.read_bytes(), (self.deck.project / 'main.tex').read_bytes(),
                            self.deck.versions.run('rev-parse', 'HEAD'), sorted(self.deck.history.iterdir()),
                            sorted(p.name for p in self.deck.project.iterdir()))
        before = snapshot()
        self.prewarm.reset_mock()
        result = self.deck.draft({'main.tex': DECK.replace('One', 'Uno')})
        self.assertEqual(snapshot(), before)
        self.assertEqual(self.deck.latest['id'], latest['id'])
        self.assertNotEqual(result['build']['id'], latest['id'])
        self.assertTrue(result['build']['draft'])
        self.assertEqual(result['build']['frames'][0]['title'], 'Uno')
        self.assertFalse(self.deck.status()['building'])
        self.assertIs(self.fake.calls[-1]['building'], False)
        self.prewarm.assert_not_called()

    def test_draft_overlay_reaches_the_compiler(self):
        self.deck.draft({'main.tex': '% overlay\n' + DECK})
        self.assertEqual(self.fake.calls[-1]['main'], '% overlay\n' + DECK)
        self.deck.draft({})
        self.assertEqual(self.fake.calls[-1]['main'], DECK)

    def test_draft_grid_flag_file_only_when_asked(self):
        plain = self.deck.draft({})
        grid = self.deck.draft({}, grid=True)
        self.assertEqual([c['grid'] for c in self.fake.calls], [False, True])
        builds = self.deck.cache / 'builds'
        self.assertFalse((builds / plain['build']['id'] / 'source' / 'folio-grid.on').exists())
        self.assertEqual((builds / grid['build']['id'] / 'source' / 'folio-grid.on').read_bytes(), b'')
        (self.deck.project / 'folio-grid.on').write_text('')  # A stray flag in the project never reaches a plain build.
        self.deck.draft({})
        self.compiled(self.deck)
        self.assertEqual([c['grid'] for c in self.fake.calls[2:]], [False, False])

    def test_draft_refuses_non_editable_overlay_names(self):
        for name in ['../x', 'foliodeck.sty', '/etc/passwd', '../main.tex']:
            with self.assertRaises(ValueError):
                self.deck.draft({name: 'x'})
        for bad in [None, 3, 'x' * 1_000_001]:
            with self.assertRaises(ValueError):
                self.deck.draft({'main.tex': bad})
        self.assertEqual(self.builds(self.deck), [])
        self.assertEqual(self.fake.calls, [])

    def test_draft_refuses_paper_projects(self):
        with self.assertRaisesRegex(ValueError, 'Drafts are for deck projects.'):
            self.paper.draft({})
        self.assertEqual(self.builds(self.paper), [])

    def test_draft_returns_error_dict_on_compile_failure_and_timeout(self):
        self.fake.fail = 'error: main.tex:3: Undefined control sequence.'
        result = self.deck.draft({})
        self.assertEqual(set(result), {'error', 'log'})
        self.assertIn('Undefined control sequence', result['error'])
        self.assertIn('Undefined control sequence', result['log'])
        self.fake.fail, self.fake.timeout = None, True
        result = self.deck.draft({})
        self.assertEqual(set(result), {'error', 'log'})
        self.assertIn('timed out', result['error'])
        self.assertEqual(self.builds(self.deck), [])  # Failed drafts leave no build directory behind.
        self.assertIsNone(self.deck.latest)
        self.assertEqual(self.deck.last_error, '')

    def test_drafts_pruned_to_five_and_normal_builds_never_pruned(self):
        normal = self.compiled(self.deck)['id']
        self.fake.fail = 'stop'
        self.deck._compile(self.deck.sources(), self.deck.revision)  # A failed normal build: a directory without metadata.
        failed = [name for name in self.builds(self.deck) if name != normal]
        self.assertEqual(len(failed), 1)
        self.fake.fail = None
        drafts = [self.deck.draft({})['build']['id'] for _ in range(7)]
        self.assertEqual(set(self.builds(self.deck)), {normal, *failed, *drafts[-5:]})
        self.assertEqual(self.deck.latest['id'], normal)

    def test_draft_during_compile_and_two_drafts_at_once(self):
        self.fake.hold, self.fake.expected = threading.Event(), 3
        before = set(threading.enumerate())
        self.deck.compile()
        compiling = [t for t in threading.enumerate() if t not in before]
        self.assertEqual(len(compiling), 1)
        results = []
        drafts = [threading.Thread(target=lambda: results.append(self.deck.draft({}))) for _ in range(2)]
        for thread in drafts:
            thread.start()
        try:
            self.assertTrue(self.fake.entered.wait(10), 'compile and both drafts should be inside the compiler at once')
            self.assertTrue(self.deck.status()['building'])
        finally:
            self.fake.hold.set()
        for thread in drafts + compiling:
            thread.join(10)
            self.assertFalse(thread.is_alive())
        self.assertEqual(len(results), 2)
        ids = {r['build']['id'] for r in results} | {self.deck.latest['id']}
        self.assertEqual(len(ids), 3)
        self.assertNotIn(self.deck.latest['id'], {r['build']['id'] for r in results})
        self.assertNotIn('draft', self.deck.latest)
        self.assertFalse(self.deck.status()['building'])

    def test_page_width_variants_and_invalid_width(self):
        identifier = self.compiled(self.deck)['id']
        build = self.deck.cache / 'builds' / identifier
        self.assertEqual(self.deck.page(identifier, 1), build / 'page-1.png')
        self.assertEqual(self.deck.page(identifier, 1, 2400), build / 'page-1.png')
        self.assertEqual(self.deck.page(identifier, 2, 320), build / 'page-2-w320.png')
        self.assertEqual(self.deck.page(identifier, 2, 1600), build / 'page-2-w1600.png')
        self.assertEqual([c[c.index('-scale-to') + 1] for c in self.fake.renders], ['2400', '320', '1600'])
        for width in [0, 100, 4800]:
            with self.assertRaisesRegex(ValueError, 'Invalid width.'):
                self.deck.page(identifier, 1, width)
        self.assertEqual(len(self.fake.renders), 3)

    def test_uncached_package_error_leads_with_priming_hint(self):
        missing = ('error: main.tex:3: ! LaTeX Error: File `chemfig.sty\' not found.\n'
                   + 'x' * 20000 + '\n! ! LaTeX Error: File `chemfig.sty\' not found..\n')
        self.fake.fail = missing
        result = self.deck.draft({})
        self.assertTrue(result['error'].startswith(HINT))
        self.assertIn("chemfig.sty' not found", result['error'])
        self.assertIn('misspelt', result['error'])  # The hint also covers a mistyped package name.
        self.deck._compile(self.deck.sources(), self.deck.revision)
        self.assertTrue(self.deck.last_error.startswith(HINT))
        self.assertLessEqual(len(self.deck.last_error), 14000)
        self.fake.fail = "error: main.tex:2: ! LaTeX Error: File `chapterz.tex' not found.\n"
        self.assertNotIn(HINT, self.deck.draft({})['error'])
        (self.deck.project / 'mymacros.sty').write_text('')  # A local package that exists is no cache miss.
        self.fake.fail = "error: main.tex:2: ! LaTeX Error: File `mymacros.sty' not found.\n"
        self.assertNotIn(HINT, self.deck.draft({})['error'])
        self.fake.fail = missing
        self.paper._compile(self.paper.sources(), self.paper.revision)
        self.assertNotIn(HINT, self.paper.last_error)

    def test_draft_route_over_http(self):
        server = LocalHTTPServer(('127.0.0.1', 0), project_handler(self.projects))
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            base = f'http://127.0.0.1:{server.server_port}/latex-api/p/'

            def post(project, body, write=True):
                request = urllib.request.Request(base + project + '/draft', json.dumps(body).encode(), method='POST',
                                                 headers={'Content-Type': 'application/json', **({'X-Folio-Write': '1'} if write else {})})
                with urllib.request.urlopen(request, timeout=10) as response:
                    return response.status, json.load(response)

            status, built = post(self.deck_id, {'files': {'main.tex': DECK}, 'grid': True})
            self.assertEqual(status, 200)
            self.assertEqual(len(built['build']['frames']), 2)
            self.assertTrue(self.fake.calls[-1]['grid'])
            with urllib.request.urlopen(f"{base}{self.deck_id}/build/{built['build']['id']}/page/2.png?w=320", timeout=10) as r:
                self.assertEqual(r.read(), b'png')
            self.assertEqual(self.fake.renders[-1][self.fake.renders[-1].index('-scale-to') + 1], '320')
            self.fake.fail = 'error: main.tex:3: Undefined control sequence.'
            status, failed = post(self.deck_id, {'files': {}, 'grid': False})
            self.assertEqual(status, 200)
            self.assertIn('Undefined control sequence', failed['error'])
            with self.assertRaises(urllib.error.HTTPError) as refused:
                post(self.deck_id, {'files': {}}, write=False)
            self.assertEqual(refused.exception.code, 403)
            refused.exception.close()
            builds, calls = self.builds(self.deck), len(self.fake.calls)
            for project, body, message in [
                    (self.paper.project_id, {'files': {}}, 'Drafts are for deck projects.'),
                    (self.deck_id, {'files': {'../x': 'x'}}, 'not an editable'),
                    (self.deck_id, {'files': {'foliodeck.sty': 'x'}}, 'not an editable'),
                    (self.deck_id, {'files': {'/etc/passwd': 'x'}}, 'not an editable'),
                    (self.deck_id, {'files': ['main.tex']}, 'Invalid draft.'),
                    (self.deck_id, {'grid': True}, 'files'),
                    (self.deck_id, {'files': {'main.tex': 3}}, 'too large or invalid'),
                    (self.deck_id, {'files': {'main.tex': 'x' * 1_000_001}}, 'too large or invalid')]:
                with self.assertRaises(urllib.error.HTTPError) as refused:
                    post(project, body)
                self.assertEqual(refused.exception.code, 400, body)
                self.assertIn(message, json.load(refused.exception)['error'])
                refused.exception.close()
            self.assertEqual((self.builds(self.deck), len(self.fake.calls)), (builds, calls))
            self.assertEqual(self.builds(self.paper), [])
            with self.assertRaises(urllib.error.HTTPError) as width:
                urllib.request.urlopen(f"{base}{self.deck_id}/build/{built['build']['id']}/page/1.png?w=99", timeout=10)
            self.assertEqual(width.exception.code, 400)
            width.exception.close()
        finally:
            server.shutdown()
            server.server_close()
            worker.join(10)


if __name__ == '__main__':
    unittest.main(verbosity=2)
