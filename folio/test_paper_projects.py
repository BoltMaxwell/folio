import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.request

from assistant_store import Assistant
from connector_store import Connector
from latex_server import Workspace, LocalHTTPServer, pdf_filename
from folio_config import DEFAULT_EDITABLE as EDITABLE
from paper_projects import Projects, project_handler


class PaperProjectTests(unittest.TestCase):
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
        self.connector = Connector(self.ws, Assistant(self.ws))
        self.connector.configure(True)

    def edit(self, connector=None):
        connector = connector or self.connector
        context = connector.context()
        return {'path':'main.tex', 'version':context['sources']['main.tex']['version'],
                'selection':'neutral', 'replacement':'clear', 'explanation':'Improve wording'}

    def test_automatic_edit_commits_and_restores_without_approval(self):
        initial = self.ws.versions.run('rev-parse', 'HEAD')
        result = self.connector.invoke('folio_propose_edit', self.edit())
        self.assertEqual(result['status'], 'applied')
        self.assertNotEqual(result['commit'], initial)
        self.assertEqual(self.ws.file('main.tex')['content'], 'A clear test sentence.\n')
        old = self.ws.versions.content(initial, 'main.tex')
        self.ws.save('main.tex', old, self.ws.file('main.tex')['version'], 'Restore main.tex')
        self.assertEqual(self.ws.file('main.tex')['content'], 'A neutral test sentence.\n')
        self.assertEqual(len(self.ws.versions.history('main.tex')), 3)

    def test_wrong_project_stale_and_unsaved_rejected(self):
        data = self.edit()
        with self.assertRaisesRegex(ValueError, 'Wrong project'):
            self.connector.propose({**data, 'version':data['version'].replace(self.ws.project_id + '/', 'other/')})
        self.connector.publish_editor({'path':'main.tex', 'document':'Unsaved draft', 'selection':''})
        with self.assertRaisesRegex(ValueError, 'unsaved'):
            self.connector.propose(data)
        self.connector.editor = None
        self.connector.propose(data)
        with self.assertRaisesRegex(ValueError, 'Source changed'):
            self.connector.propose(data)

    def test_git_failure_preserves_source(self):
        with patch.object(self.ws.versions, 'snapshot', side_effect=[None, ValueError('disk full')]):
            with self.assertRaisesRegex(ValueError, 'disk full'):
                self.connector.propose(self.edit())
        self.assertEqual(self.ws.file('main.tex')['content'], 'A neutral test sentence.\n')

    def test_new_project_has_own_history_sources_and_chat(self):
        with patch.object(Workspace, 'compile'):
            new = self.projects.create('Another paper')
        other = self.projects.get(new['id'])
        self.assertNotEqual(other.project, self.ws.project)
        self.assertTrue((other.project / '.git').is_dir())
        self.assertNotIn('neutral test', other.file('main.tex')['content'])
        self.connector.propose(self.edit())
        self.assertEqual(Assistant(other).jobs(), [])
        self.assertEqual(len(Assistant(self.ws).jobs()), 1)

    def test_http_routes_do_not_share_selected_project(self):
        with patch.object(Workspace, 'compile'):
            new = self.projects.create('Second paper')
        server = LocalHTTPServer(('127.0.0.1', 0), project_handler(self.projects))
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            base = f'http://127.0.0.1:{server.server_port}/latex-api/'
            def get(path):
                with urllib.request.urlopen(base + path) as r:
                    return json.load(r)
            first = get('p/' + self.ws.project_id + '/file?path=main.tex')
            second = get('p/' + new['id'] + '/file?path=main.tex')
            self.assertNotEqual(first['content'], second['content'])
            self.assertEqual(get('file?path=main.tex'), first)
            self.assertEqual(len(get('projects')['projects']), 2)
            with self.assertRaises(urllib.error.HTTPError):
                get('p/unknown/file?path=main.tex')
        finally:
            server.shutdown()
            server.server_close()
            worker.join()

    def test_pdf_route_downloads_under_the_paper_name_only_when_asked(self):
        with patch.object(Workspace, 'compile'):
            new = self.projects.create('Second paper')
        build = Path(self.temp.name) / 'fake-build'
        (build / 'output').mkdir(parents=True)
        (build / 'output' / 'main.pdf').write_bytes(b'%PDF-test')
        server = LocalHTTPServer(('127.0.0.1', 0), project_handler(self.projects))
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}/latex-api/p/{new['id']}/build/{'a' * 32}/manuscript.pdf"
            with patch.object(Workspace, 'build', return_value=build):
                with urllib.request.urlopen(url) as r:
                    self.assertIsNone(r.headers['Content-Disposition'])
                with urllib.request.urlopen(url + '?download=1') as r:
                    self.assertEqual(r.headers['Content-Disposition'], 'attachment; filename="Second-paper.pdf"')
                    self.assertEqual(r.headers['Content-Type'], 'application/pdf')
                    self.assertEqual(r.read(), b'%PDF-test')
        finally:
            server.shutdown()
            server.server_close()
            worker.join()

    def test_pdf_filename_cannot_break_out_of_the_header(self):
        self.assertEqual(pdf_filename('A "paper"\r\nX-Evil: 1'), 'A-paper-X-Evil-1.pdf')
        self.assertEqual(pdf_filename('../../etc'), 'etc.pdf')
        self.assertEqual(pdf_filename('流れ'), 'manuscript.pdf')

    def test_configured_initial_paper_and_existing_registry(self):
        with patch.dict('paper_projects.CONFIG', {'initial_project': {
                'id': 'my-paper', 'name': 'My Paper', 'journal': 'Not specified'}}):
            projects = Projects(self.ws, self.root / 'fresh.json', self.root / 'FreshPapers')
            self.assertEqual(projects.listing(), [{'id': 'my-paper', 'name': 'My Paper'}])
            self.assertEqual(projects.get('my-paper').journal, 'Not specified')
            existing = Projects(self.ws, self.root / 'projects.json', self.root / 'Papers')
            self.assertEqual(existing.listing(), self.projects.listing())


if __name__ == '__main__':
    unittest.main()
