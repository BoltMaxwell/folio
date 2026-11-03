"""Exercise the actual HTTP contract using temporary documents, never the paper."""

import json
import tempfile
import threading
import unittest
import uuid
import urllib.error
import urllib.request
from pathlib import Path

from latex_server import LocalHTTPServer, Workspace, handler
from folio_config import DEFAULT_EDITABLE as EDITABLE
from folio_config import FRONTEND_PORT


class ObjectivesHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        (root / 'manuscript').mkdir()
        for name in EDITABLE:
            (root / 'manuscript' / name).write_text('Untouched author text\n')
        self.workspace = Workspace(root, root / 'runtime')
        self.workspace.objectives.create({'title': 'Example objective', 'checks': ['Checked'], 'requestId': str(uuid.uuid4())})
        self.server = LocalHTTPServer(('127.0.0.1', 0), handler(self.workspace))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f'http://127.0.0.1:{self.server.server_port}/latex-api/'

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temp.cleanup()

    def call(self, path, body=None, headers=None):
        raw = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.url + path, data=raw, headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=5) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            return error.code, json.load(error)

    def test_queue_update_handoff_review_and_persistence_without_source_changes(self):
        before = self.workspace.sources()
        _, board = self.call('objectives')
        task = board['tasks'][0]
        patch = {'id': task['id'], 'version': task['version'], 'patch': {'owner': 'codex', 'status': 'queued', 'notes': 'Please check these facts.'}}
        headers = {'Content-Type': 'application/json', 'X-Folio-Write': '1', 'Origin': f'http://127.0.0.1:{FRONTEND_PORT}'}
        code, next_board = self.call('objectives/update', patch, headers)
        self.assertEqual(code, 200)
        self.assertEqual(next_board['tasks'][0]['status'], 'queued')
        self.assertEqual(self.call('objectives/handoff')[1]['count'], 1)
        self.assertEqual(self.call('objectives/update', patch, headers)[0], 409)
        current = next_board['tasks'][0]
        code, review = self.call('objectives/update', {'id': current['id'], 'version': current['version'], 'patch': {'status': 'review'}}, headers)
        self.assertEqual(code, 200)
        self.assertEqual(review['tasks'][0]['status'], 'review')
        self.assertEqual(self.call('objectives/handoff')[1]['count'], 0)
        self.assertEqual(self.workspace.sources(), before)

    def test_cross_origin_and_missing_write_header_rejected(self):
        task = self.call('objectives')[1]['tasks'][0]
        payload = {'id': task['id'], 'version': task['version'], 'patch': {'notes': 'Not allowed'}}
        for headers in [{}, {'X-Folio-Write': '1', 'Origin': 'https://untrusted.example'}]:
            self.assertEqual(self.call('objectives/update', payload, headers)[0], 403)
        self.assertEqual(self.call('objectives')[1]['tasks'][0]['notes'], '')


if __name__ == '__main__':
    unittest.main(verbosity=2)
