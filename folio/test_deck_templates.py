"""Deck templates: the list, creating a deck from one, and each shipped template compiling offline."""
import json
import shutil
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch

import paper_projects
from deck import frame_sources
from folio_config import DEFAULT_EDITABLE as EDITABLE
from latex_server import LocalHTTPServer, Workspace
from paper_projects import Projects, deck_templates, project_handler
from test_deck_starter import build, cache_miss, page_count

FRAME = '\\documentclass{beamer}\n\\begin{document}\n\\begin{frame}x\\end{frame}\n\\end{document}\n'


class DeckTemplateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        paper = self.root / 'first' / 'manuscript'
        paper.mkdir(parents=True)
        for name in EDITABLE:
            (paper / name).write_text('A neutral test sentence.\n')
        self.projects = Projects(Workspace(paper.parent, self.root / 'runtime' / 'first'),
                                 self.root / 'projects.json', self.root / 'Papers')
        plain = self.root / 'plain'
        plain.mkdir()
        (plain / 'main.tex').write_text(FRAME)
        self.decks = self.root / 'decks'
        self.add('lab-look', 'Lab Look', extra={'lab.sty': '% look\n', 'logo.png': 'not really a png'})
        for target, value in ((paper_projects.STARTERS, {'deck': plain}),):
            patcher = patch.dict(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(paper_projects, 'DECK_TEMPLATES', self.decks)
        patcher.start()
        self.addCleanup(patcher.stop)

    def add(self, folder, name, extra=None, described=True, main=True):
        root = self.decks / folder
        root.mkdir(parents=True)
        if described:
            (root / 'template.json').write_text(json.dumps({'name': name}))
        if main:
            (root / 'main.tex').write_text(FRAME.replace('x', 'from ' + folder))
        for filename, text in (extra or {}).items():
            (root / filename).write_text(text)

    def test_list_is_plain_first_then_described_folders(self):
        self.add('a-first', 'A First')
        self.add('no-json', 'x', described=False)
        self.add('no-main', 'x', main=False)
        self.add('Bad Name', 'x')
        self.add('plain', 'Shadow')
        self.assertEqual(deck_templates(), [{'id': 'plain', 'name': 'Plain'}, {'id': 'a-first', 'name': 'A First'},
                                            {'id': 'lab-look', 'name': 'Lab Look'}])

    def test_list_without_templates_folder_is_plain_only(self):
        shutil.rmtree(self.decks)
        self.assertEqual(deck_templates(), [{'id': 'plain', 'name': 'Plain'}])

    def test_create_from_template_copies_its_files_but_not_its_description(self):
        with patch.object(Workspace, 'compile'):
            made = self.projects.create('Talk', kind='deck', template='lab-look')
        ws = self.projects.get(made['id'])
        self.assertEqual(ws.kind, 'deck')
        self.assertIn('from lab-look', (ws.project / 'main.tex').read_text())
        self.assertTrue((ws.project / 'lab.sty').is_file() and (ws.project / 'logo.png').is_file())
        self.assertFalse((ws.project / 'template.json').exists())

    def test_plain_and_missing_template_use_the_plain_starter(self):
        for template in (None, 'plain'):
            with patch.object(Workspace, 'compile'):
                made = self.projects.create('Talk', kind='deck', template=template)
            self.assertNotIn('from', (self.projects.get(made['id']).project / 'main.tex').read_text())

    def test_unknown_template_path_like_template_and_template_for_a_paper_are_refused(self):
        before = len(self.projects.items)
        for kind, template in (('deck', 'nope'), ('deck', '../first'), ('deck', 'lab-look/..'), ('paper', 'lab-look'), ('deck', 7)):
            with patch.object(Workspace, 'compile'), self.assertRaises(ValueError):
                self.projects.create('Talk', kind=kind, template=template)
        self.assertEqual(len(self.projects.items), before)
        self.assertFalse((self.root / 'Papers').exists() and any((self.root / 'Papers').iterdir()))

    def test_routes_list_templates_and_create_from_one(self):
        server = LocalHTTPServer(('127.0.0.1', 0), project_handler(self.projects))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f'http://127.0.0.1:{server.server_address[1]}/latex-api/'
        with urllib.request.urlopen(base + 'deck-templates', timeout=5) as response:
            self.assertEqual(json.loads(response.read()), {'templates': deck_templates()})
        request = urllib.request.Request(base + 'projects', data=json.dumps({'name': 'Talk', 'kind': 'deck', 'template': 'lab-look'}).encode(),
                                         headers={'Content-Type': 'application/json', 'X-Folio-Write': '1'})
        with patch.object(Workspace, 'compile'), urllib.request.urlopen(request, timeout=5) as response:
            made = json.loads(response.read())
        self.assertIn('from lab-look', (self.projects.get(made['id']).project / 'main.tex').read_text())


class ShippedTemplateTests(unittest.TestCase):
    """Every template in starter/decks compiles offline as Folio compiles it, and its frames map to the source."""

    def test_each_shipped_template_compiles_and_maps(self):
        for template in deck_templates()[1:]:
            with self.subTest(template=template['id']), tempfile.TemporaryDirectory() as temp:
                source = Path(temp) / 'deck'
                shutil.copytree(paper_projects.DECK_TEMPLATES / template['id'], source)
                result, out = build(source)
                if result.returncode and [n for n in cache_miss(result) if not (source / n).exists()]:
                    self.skipTest('TeX resources for this template are not cached; run scripts/prime_tex_cache.py once.')
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertNotIn('Overfull \\vbox', (out / 'main.log').read_text(errors='replace'))
                frames = frame_sources({'main.tex': (source / 'main.tex').read_text()}, ['main.tex'])
                self.assertGreaterEqual(len(frames), 3)
                self.assertGreaterEqual(page_count(out / 'main.pdf'), len(frames))


if __name__ == '__main__':
    unittest.main()
