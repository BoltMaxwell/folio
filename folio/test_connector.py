import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
import urllib.request

from assistant_store import Assistant
from connector_store import Connector, version
from latex_server import Workspace, LocalHTTPServer, handler
from folio_config import DEFAULT_EDITABLE as EDITABLE


class ConnectorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        (root / 'manuscript').mkdir()
        for name in EDITABLE:
            path = root / 'manuscript' / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('A neutral test sentence.')
        self.workspace = Workspace(root, root / 'runtime')
        self.assistant = Assistant(self.workspace)
        self.connector = Connector(self.workspace, self.assistant)

    def enable(self):
        self.connector.configure(True)

    def proposal(self):
        return {'path': 'main.tex', 'version': version('A neutral test sentence.'),
                'selection': 'neutral', 'replacement': 'clear', 'explanation': 'Improve wording.'}

    def test_disabled_fails_closed_and_toggle_survives_restart(self):
        with self.assertRaisesRegex(ValueError, 'paused'):
            self.connector.invoke('folio_context', {})
        self.enable()
        self.assertTrue(Connector(self.workspace, self.assistant).enabled)
        self.connector.configure(False)
        self.assertFalse(Connector(self.workspace, self.assistant).enabled)

    def test_context_has_fresh_sources_and_explicit_draft(self):
        self.enable()
        self.connector.publish_editor({'path': 'main.tex', 'document': 'Unsaved new draft', 'selection': 'new'})
        context = self.connector.invoke('folio_context', {})
        self.assertEqual(set(context['sources']), set(EDITABLE))
        self.assertTrue(context['activeEditor']['differsFromSavedFile'])
        self.assertEqual(context['activeEditor']['selection'], 'new')
        (self.workspace.project / 'references.bib').write_text('A new reference')
        self.assertEqual(self.connector.invoke('folio_context', {})['sources']['references.bib']['content'], 'A new reference')

    def test_traversal_unknown_tools_and_symlinks_rejected(self):
        self.enable()
        for path in ('../folio.json', '/etc/passwd', '.env'):
            with self.assertRaises(ValueError):
                self.connector.invoke('folio_read_source', {'path': path})
        with self.assertRaises(ValueError):
            self.connector.invoke('shell', {'command': 'pwd'})
        (self.workspace.project / 'main.tex').unlink()
        (self.workspace.project / 'main.tex').symlink_to('/etc/passwd')
        with self.assertRaises(ValueError):
            self.connector.invoke('folio_context', {})

    def test_proposal_does_not_write_and_accept_requires_saved_content(self):
        self.enable()
        before = self.workspace.sources()
        result = self.connector.invoke('folio_propose_edit', self.proposal())
        self.assertEqual(self.workspace.sources(), before)
        with self.assertRaisesRegex(ValueError, 'not been saved'):
            self.connector.accept(result['proposalId'])
        current = self.workspace.file('main.tex')
        self.workspace.save('main.tex', 'A clear test sentence.', current['version'])
        self.connector.accept(result['proposalId'])
        self.assertEqual(self.connector.status()['proposals'][0]['decision'], 'applied')

    def test_stale_and_ambiguous_proposals_rejected(self):
        self.enable()
        with self.assertRaisesRegex(ValueError, 'Source changed'):
            self.connector.invoke('folio_propose_edit', {**self.proposal(), 'version': 'stale'})
        with self.assertRaisesRegex(ValueError, 'unique'):
            self.connector.invoke('folio_propose_edit', {**self.proposal(), 'selection': ''})

    def test_remote_cannot_accept_proposal_or_enable_access(self):
        self.enable()
        for name in ('accept', 'configure', 'folio_accept_edit'):
            with self.assertRaises(ValueError):
                self.connector.invoke(name, {'enabled': True})

    def test_mcp_stdio_roundtrip(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        server = LocalHTTPServer(('127.0.0.1', 0), handler(self.workspace))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        port = server.server_address[1]
        req = urllib.request.Request(f'http://127.0.0.1:{port}/latex-api/connector/configure',
            data=b'{"enabled":true}', headers={'X-Folio-Write': '1', 'Content-Type': 'application/json'})
        with urllib.request.urlopen(req) as response:
            self.assertEqual(response.status, 200)

        async def check():
            params = StdioServerParameters(command=sys.executable, args=[str(Path(__file__).parent / 'folio_mcp.py')],
                env={**os.environ, 'FOLIO_API_PORT': str(port)})
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    tools = (await session.list_tools()).tools
                    self.assertEqual(len(tools), 5)
                    self.assertTrue(next(t for t in tools if t.name == 'folio_context').annotations.readOnlyHint)
                    result = await session.call_tool('folio_context', {})
                    self.assertFalse(result.isError)
                    self.assertIn('main.tex', json.loads(result.content[0].text)['sources'])
                    bad = await session.call_tool('folio_read_source', {'path': '../private'})
                    self.assertTrue(bad.isError)
                    proposed = await session.call_tool('folio_propose_edit', self.proposal())
                    self.assertFalse(proposed.isError)
                    self.assertEqual(self.workspace.file('main.tex')['content'], 'A neutral test sentence.')
        try:
            asyncio.run(check())
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == '__main__':
    unittest.main()
