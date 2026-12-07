import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import paper_projects
from folio_config import DEFAULT_EDITABLE as EDITABLE
from latex_server import Workspace
from paper_projects import Projects


class DeckProjectTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        paper = self.root / 'first' / 'manuscript'
        paper.mkdir(parents=True)
        for name in EDITABLE:
            (paper / name).write_text('A neutral test sentence.\n')
        self.ws = Workspace(paper.parent, self.root / 'runtime' / 'first')
        self.projects = Projects(self.ws, self.root / 'projects.json', self.root / 'Papers')
        starter = self.root / 'deck-starter'
        starter.mkdir()
        (starter / 'main.tex').write_text('\\documentclass{beamer}\n\\begin{document}\n\\begin{frame}x\\end{frame}\n\\end{document}\n')
        patcher = patch.dict(paper_projects.STARTERS, {'deck': starter})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_registry_without_kind_lists_papers_unchanged(self):
        self.assertEqual(self.projects.listing(), [{'id': 'my-paper', 'name': 'My Paper'}])
        self.assertEqual(self.projects.get('my-paper').kind, 'paper')

    def test_create_deck_records_kind_and_copies_deck_starter(self):
        with patch.object(Workspace, 'compile'):
            made = self.projects.create('Group meeting', kind='deck')
        self.assertEqual(made['kind'], 'deck')
        self.assertIn({'id': made['id'], 'name': 'Group meeting', 'kind': 'deck'}, self.projects.listing())
        ws = self.projects.get(made['id'])
        self.assertEqual(ws.kind, 'deck')
        self.assertIn('\\begin{frame}', (ws.project / 'main.tex').read_text())
        self.assertIn('deck', (ws.root / 'AGENTS.md').read_text().lower())

    def test_create_rejects_unknown_kind(self):
        with self.assertRaises(ValueError):
            self.projects.create('X', kind='poster')

    def test_deck_file_list_is_main_plus_inputs_with_no_skip_warnings(self):
        with patch.object(Workspace, 'compile'):
            made = self.projects.create('Group meeting', kind='deck')
        ws = self.projects.get(made['id'])
        self.assertEqual(ws.files, ('main.tex',))
        self.assertEqual(ws.warnings, [])

    def test_paper_create_still_copies_manuscript_starter(self):
        with patch.object(Workspace, 'compile'):
            made = self.projects.create('P')
        self.assertNotIn('kind', made)
        self.assertNotIn('kind', next(p for p in self.projects.items if p['id'] == made['id']))
        self.assertIn('Paper workspace', (self.projects.get(made['id']).root / 'AGENTS.md').read_text())
