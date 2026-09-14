import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from latex_server import EDITABLE, Workspace, digest, mapped_line


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / 'project'
        self.root.mkdir()
        source = self.root / 'manuscript'
        source.mkdir()
        for name in EDITABLE:
            (source / name).write_text('First line.\nSecond line.\n')
        (source / 'figures').mkdir()
        (source / 'figures' / 'figure.pdf').write_bytes(b'unchanged figure')
        self.runtime = Path(self.temp.name) / 'runtime'
        self.workspace = Workspace(self.root, self.runtime)

    def tearDown(self):
        self.temp.cleanup()

    def test_save_preserves_previous_source_and_survives_restart(self):
        before = self.workspace.file('manuscript.tex')
        self.workspace.save('manuscript.tex', 'Edited conclusion.', before['version'])
        history = list(self.workspace.history.glob('*.json'))
        self.assertEqual(json.loads(history[0].read_text())['content'], before['content'])
        self.assertEqual(Workspace(self.root, self.runtime).file('manuscript.tex')['content'], 'Edited conclusion.')

    def test_stale_window_cannot_overwrite_saved_work(self):
        before = self.workspace.file('manuscript.tex')
        self.workspace.save('manuscript.tex', 'Newer', before['version'])
        with self.assertRaises(ValueError):
            self.workspace.save('manuscript.tex', 'Stale', before['version'])
        self.assertEqual(self.workspace.file('manuscript.tex')['content'], 'Newer')

    def test_unchanged_save_does_not_create_history(self):
        before = self.workspace.file('main.tex')
        self.workspace.save('main.tex', before['content'], before['version'])
        self.assertEqual(list(self.workspace.history.iterdir()), [])

    def test_file_allowlist_rejects_traversal_and_figures(self):
        for name in ['../manuscript.tex', '/etc/passwd', 'figures/figure.pdf', 'cas-sc.cls']:
            with self.assertRaises(ValueError):
                self.workspace.file(name)

    def test_symlink_escape_rejected(self):
        file = self.root / 'manuscript' / 'main.tex'
        file.unlink()
        file.symlink_to('/etc/hosts')
        with self.assertRaises(ValueError):
            self.workspace.file('main.tex')

    def test_each_file_has_independent_save_version(self):
        main = self.workspace.file('main.tex')
        method = self.workspace.file('materials_and_methods.tex')
        self.workspace.save('main.tex', 'A', main['version'])
        self.workspace.save('materials_and_methods.tex', 'B', method['version'])
        self.assertEqual(self.workspace.file('main.tex')['content'], 'A')
        self.assertEqual(self.workspace.file('materials_and_methods.tex')['content'], 'B')

    def test_failed_compile_keeps_last_good_pdf_and_all_sources(self):
        self.workspace.latest = {'id': 'previous-success'}
        sources = self.workspace.sources()
        with patch('latex_server.subprocess.run', return_value=SimpleNamespace(returncode=1, stdout='', stderr='Test compile failure')):
            self.workspace._compile(sources, self.workspace.revision)
        self.assertEqual(self.workspace.latest['id'], 'previous-success')
        self.assertIn('Test compile failure', self.workspace.last_error)
        self.assertFalse(self.workspace.building)
        self.assertEqual(self.workspace.sources(), sources)

    def test_compiler_is_local_only_and_untrusted_with_synctex(self):
        with patch('latex_server.subprocess.run', return_value=SimpleNamespace(returncode=1, stdout='', stderr='stop')) as run:
            self.workspace._compile(self.workspace.sources(), self.workspace.revision)
        args = run.call_args.args[0]
        self.assertIn('--only-cached', args)
        self.assertIn('--untrusted', args)
        self.assertIn('--synctex', args)
        self.assertNotIn('--shell-escape', args)

    def test_invalid_build_ids_rejected(self):
        for identifier in ['../', '', 'anything', 'x' * 32]:
            with self.assertRaises(ValueError):
                self.workspace.build(identifier)

    def test_export_contains_current_sources_and_exact_figures(self):
        before = self.workspace.file('manuscript.tex')
        self.workspace.save('manuscript.tex', 'New source', before['version'])
        with zipfile.ZipFile(io.BytesIO(self.workspace.export())) as archive:
            self.assertEqual(archive.read('manuscript.tex'), b'New source')
            self.assertEqual(archive.read('figures/figure.pdf'), b'unchanged figure')
            self.assertFalse(any('history' in name for name in archive.namelist()))

    def test_insertions_shift_synctex_lines(self):
        self.assertEqual(mapped_line('a\nb\nc', 'intro\na\nb\nc', 2), (3, True))

    def test_deleted_text_is_marked_approximate(self):
        line, exact = mapped_line('a\nb\nc', 'a\nc', 2)
        self.assertEqual(line, 2)
        self.assertFalse(exact)

    def test_replaced_text_is_marked_approximate(self):
        self.assertEqual(mapped_line('a\nb\nc', 'a\nupdated\nc', 2), (2, False))


if __name__ == '__main__':
    unittest.main(verbosity=2)
