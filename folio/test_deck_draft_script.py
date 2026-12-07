import json
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
import unittest.mock
from pathlib import Path
from types import SimpleNamespace

import test_deck_builds
from test_deck_builds import DECK
from latex_server import LocalHTTPServer
from paper_projects import project_handler

SCRIPT = Path(__file__).resolve().parent / 'scripts' / 'deck_draft.py'
PNG = b'\x89PNG\r\n\x1a\n' + b'fake'


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


class DeckDraftScriptTests(unittest.TestCase):
    def setUp(self):
        # Reuse the Task 4 fixture (temp deck project, fake compiler) without inheriting its tests.
        fixture = test_deck_builds.DeckBuildTests('test_paper_build_metadata_keys_unchanged')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.__dict__.update({k: v for k, v in fixture.__dict__.items()
                              if k in ('temp', 'root', 'paper', 'projects', 'deck_id', 'deck', 'fake')})
        original = type(self.fake).__call__
        fake = self.fake

        def call(command, cwd=None, **kwargs):
            if 'pdftoppm' in command[0]:
                fake.renders.append(command)
                Path(command[-1] + '.png').write_bytes(PNG + command[command.index('-f') + 1].encode()
                                                       if '-f' in command else PNG)
                return SimpleNamespace(returncode=0, stdout=b'', stderr=b'')
            result = original(fake, command, cwd=cwd, **kwargs)
            nav = Path(command[command.index('--outdir') + 1]) / 'main.nav' if '--outdir' in command else None
            if nav and nav.exists() and fake.pages == 4:  # frame 1 has one step, frame 2 has three
                nav.write_text('\\headcommand {\\beamer@framepages {1}{1}}\n\\headcommand {\\beamer@framepages {2}{4}}\n')
            return result
        patcher = unittest_patch(call)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.server = LocalHTTPServer(('127.0.0.1', 0), project_handler(self.projects))
        worker = threading.Thread(target=self.server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close(), worker.join(10)))
        self.out = Path(self.temp.name) / 'out'

    def script(self, *args, port=None):
        return subprocess.run([sys.executable, str(SCRIPT), self.deck_id, '--port', str(port or self.server.server_port), *args],
                              capture_output=True, text=True, timeout=60)

    def test_default_fetches_last_step_of_every_frame(self):
        done = self.script('--out', str(self.out))
        self.assertEqual(done.returncode, 0, done.stderr)
        lines = done.stdout.splitlines()
        self.assertTrue(lines[0].startswith('draft '))
        self.assertIn('  1  steps 1', done.stdout)
        self.assertIn('  2  steps 1', done.stdout)
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ['slide-01-step-01.png', 'slide-02-step-01.png'])
        for page in self.out.iterdir():
            self.assertEqual(page.read_bytes()[:8], b'\x89PNG\r\n\x1a\n')

    def test_overflow_flagged_and_unmapped_note_matches_mapped_flag(self):
        done = self.script('--out', str(self.out), '--slides', '1')
        self.assertEqual(done.returncode, 0, done.stderr)
        rows = {l[:3].strip(): l for l in done.stdout.splitlines() if 'steps' in l}
        self.assertNotIn('OVERFLOW', rows['1'])  # the fake log's Overfull box sits between pages 1 and 2
        self.assertTrue(rows['2'].endswith('  OVERFLOW'), rows['2'])
        build = json.loads(self.post_draft())['build']
        self.assertEqual('frames not mapped to source' in done.stdout, not build['mapped'])
        self.assertEqual([p.name for p in self.out.iterdir()], ['slide-01-step-01.png'])

    def post_draft(self):
        import urllib.request
        request = urllib.request.Request(f'http://127.0.0.1:{self.server.server_port}/latex-api/p/{self.deck_id}/draft',
                                         b'{"files": {}}', headers={'Content-Type': 'application/json', 'X-Folio-Write': '1'})
        return urllib.request.urlopen(request, timeout=10).read()

    def test_slides_2_step_all_fetches_every_step_and_last_uses_real_number(self):
        self.fake.pages = 4
        done = self.script('--out', str(self.out), '--slides', '2', '--step', 'all')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('  2  steps 3', done.stdout)
        self.assertEqual(sorted(p.name for p in self.out.iterdir()),
                         ['slide-02-step-01.png', 'slide-02-step-02.png', 'slide-02-step-03.png'])
        last = self.script('--out', str(self.out / 'b'), '--slides', '1,2')
        self.assertEqual(sorted(p.name for p in (self.out / 'b').iterdir()), ['slide-01-step-01.png', 'slide-02-step-03.png'])
        self.assertEqual(last.returncode, 0)

    def test_nonexistent_frame_or_step_exits_2_before_downloading(self):
        for args, text in [(('--slides', '3'), 'frames 1-2'), (('--slides', '1', '--step', '2'), 'steps 1-1')]:
            renders = len(self.fake.renders)
            done = self.script('--out', str(self.out), *args)
            self.assertEqual(done.returncode, 2)
            self.assertIn(text, done.stderr)
            self.assertEqual(len(self.fake.renders), renders)
            self.assertFalse(self.out.exists())

    def test_file_overlay_sent_and_server_400_exits_2(self):
        source = Path(self.temp.name) / 'new.tex'
        source.write_text(DECK.replace('One', 'Zebra'), encoding='utf-8')
        done = self.script('--out', str(self.out), '--file', f'main.tex={source}', '--grid')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('Zebra', self.fake.calls[-1]['main'])
        self.assertTrue(self.fake.calls[-1]['grid'])
        bad = self.script('--out', str(self.out), '--file', f'../x={source}')
        self.assertEqual(bad.returncode, 2)
        self.assertIn('not an editable', bad.stderr)

    def test_compile_error_prints_log_tail_and_exits_1(self):
        self.fake.fail = '\n'.join(f'line {i}' for i in range(100)) + '\nerror: main.tex:3: Undefined control sequence.'
        done = self.script('--out', str(self.out))
        self.assertEqual(done.returncode, 1)
        self.assertIn('Undefined control sequence', done.stdout + done.stderr)
        self.assertLessEqual(len(done.stdout.splitlines()), 60)
        self.assertFalse(self.out.exists())

    def test_compile_error_prints_only_first_error_line_to_stderr(self):
        self.fake.fail = '\n'.join(f'line {i}' for i in range(100)) + '\nerror: main.tex:3: Undefined control sequence.'
        done = self.script('--out', str(self.out))
        self.assertEqual(done.returncode, 1)
        self.assertEqual(len(done.stderr.splitlines()), 1, done.stderr[:500])

    def test_unmapped_build_without_frames_lists_one_entry_per_page(self):
        import latex_server
        with unittest.mock.patch.object(latex_server, 'frame_table',
                                        lambda *a: {'frames': [], 'overflow': [], 'mapped': False}):
            done = self.script('--out', str(self.out))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('frames not mapped to source; one entry per page', done.stdout)
        rows = [l for l in done.stdout.splitlines() if 'steps' in l]
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertIn('  -  ', row)
            self.assertNotIn('main.tex:', row)

    def test_offline_exits_2(self):
        done = self.script('--out', str(self.out), port=free_port())
        self.assertEqual(done.returncode, 2)
        self.assertIn('Folio is offline', done.stderr)

    def test_read_prints_version_and_content(self):
        done = self.script('--read', 'main.tex')
        self.assertEqual(done.returncode, 0, done.stderr)
        found = json.loads(done.stdout)
        self.assertEqual(found['content'], DECK)
        self.assertTrue(found['version'])

    def test_out_required_without_read(self):
        self.assertEqual(self.script().returncode, 2)


def unittest_patch(call):
    from unittest.mock import patch
    return patch('latex_server.subprocess.run', call)

