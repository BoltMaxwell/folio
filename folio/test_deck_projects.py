import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

import latex_server
import paper_projects
from assistant_store import Assistant
import connector_store
from connector_store import Connector
from folio_config import DEFAULT_EDITABLE as EDITABLE
from latex_server import LocalHTTPServer, Workspace
from paper_projects import Projects, project_handler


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
        agents = (ws.root / 'AGENTS.md').read_text()
        self.assertIn(str(paper_projects.ROOT / 'scripts' / 'deck_draft.py'), agents)
        self.assertIn('<3->', agents)  # a \\place after a \\pause needs its own overlay

    def test_create_rejects_unknown_kind(self):
        with self.assertRaises(ValueError):
            self.projects.create('X', kind='poster')

    def test_deck_file_list_is_main_plus_inputs_with_no_skip_warnings(self):
        with patch.object(Workspace, 'compile'):
            made = self.projects.create('Group meeting', kind='deck')
        ws = self.projects.get(made['id'])
        self.assertEqual(ws.files, ('main.tex', 'notes.md'))
        self.assertEqual(ws.warnings, [])

    def deck(self):
        with patch.object(Workspace, 'compile'):
            made = self.projects.create('Group meeting', kind='deck')
        return self.projects.get(made['id'])

    def test_notes_listed_last_with_label_even_when_missing(self):
        ws = self.deck()
        self.assertFalse((ws.project / 'notes.md').exists())
        self.assertEqual(ws.file_list()[-1], {'path': 'notes.md', 'label': 'Speaker notes'})
        self.assertFalse(any('notes.md' in w for w in ws.warnings))

    def test_missing_notes_read_as_template_and_first_save_creates(self):
        ws = self.deck()
        got = ws.file('notes.md')
        self.assertEqual(got['content'], latex_server.NOTES_TEMPLATE)
        saved = ws.save('notes.md', '## A\nsay this\n', got['version'])
        self.assertEqual((ws.project / 'notes.md').read_text(), '## A\nsay this\n')
        self.assertEqual(saved['path'], 'notes.md')

    def test_missing_flag_only_while_notes_file_is_absent(self):
        ws = self.deck()
        got = ws.file('notes.md')
        self.assertIs(got['missing'], True)
        saved = ws.save('notes.md', '## A\nsay this\n', got['version'])
        self.assertNotIn('missing', saved)
        self.assertNotIn('missing', ws.file('notes.md'))
        self.assertNotIn('missing', ws.file('main.tex'))

    def test_notes_never_reach_compile_or_revision(self):
        ws = self.deck()
        before = ws.revision
        ws.save('notes.md', '## A\nx\n', ws.file('notes.md')['version'])
        self.assertNotIn('notes.md', ws.sources())
        self.assertEqual(ws.revision, before)

    def test_draft_refuses_notes(self):
        ws = self.deck()
        with self.assertRaises(ValueError):
            ws.draft({'notes.md': 'x'})

    def test_other_markdown_and_paper_projects_refused(self):
        ws = self.deck()
        for name in ('other.md', 'sub/notes.md', 'NOTES.md'):
            self.assertIsNotNone(latex_server.source_problem(ws.project, name, 'deck'), name)
        self.assertIsNotNone(latex_server.source_problem(self.ws.project, 'notes.md', 'paper'))
        with self.assertRaises(ValueError):
            self.ws.file('notes.md')

    def test_deck_without_notes_file_still_reports_status(self):
        ws = self.deck()
        self.assertIn('files', ws.status())

    def test_connector_context_survives_editor_on_notes(self):
        ws = self.deck()
        connector = Connector(ws, Assistant(ws))
        connector.configure(True)
        connector.publish_editor({'path': 'notes.md', 'document': 'x', 'selection': ''})
        context = connector.invoke('folio_context', {})
        self.assertEqual(list(context['sources']), ['main.tex'])
        self.assertIsNone(context['activeEditor'])
        self.assertEqual(connector_store.NOTES_FILE, latex_server.NOTES_FILE)

    def test_paper_create_still_copies_manuscript_starter(self):
        with patch.object(Workspace, 'compile'):
            made = self.projects.create('P')
        self.assertNotIn('kind', made)
        self.assertNotIn('kind', next(p for p in self.projects.items if p['id'] == made['id']))
        self.assertIn('Paper workspace', (self.projects.get(made['id']).root / 'AGENTS.md').read_text())

    def test_create_route_over_http_takes_kind(self):
        server = LocalHTTPServer(('127.0.0.1', 0), project_handler(self.projects))
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), worker.join(10)))

        def post(body):
            request = urllib.request.Request(f'http://127.0.0.1:{server.server_port}/latex-api/projects',
                                             json.dumps(body).encode(), method='POST',
                                             headers={'Content-Type': 'application/json', 'X-Folio-Write': '1'})
            try:
                with urllib.request.urlopen(request, timeout=10) as response:
                    return response.status, json.load(response)
            except urllib.error.HTTPError as error:
                return error.code, json.load(error)

        with patch.object(Workspace, 'compile'):
            status, paper = post({'name': 'Plain'})
            self.assertEqual(status, 200)
            self.assertNotIn('kind', paper)
            self.assertEqual(self.projects.get(paper['id']).kind, 'paper')
            status, deck = post({'name': 'Talk', 'kind': 'deck'})
            self.assertEqual(status, 200)
            self.assertEqual(deck['kind'], 'deck')
            self.assertEqual(self.projects.get(deck['id']).kind, 'deck')
            status, error = post({'name': 'Poster', 'kind': 'poster'})
            self.assertEqual(status, 400)
            self.assertIn('kind', error['error'])
