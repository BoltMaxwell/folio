import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from scripts.package_clean import build_payload, package, validate_payload, ROOT


class PackageTests(unittest.TestCase):
    def test_neutral_complete_payload(self):
        payload = build_payload()
        config = json.loads(payload['folio.json'])
        self.assertEqual(config['initial_project']['name'], 'My Paper')
        self.assertEqual(config['papers_directory'], 'papers')
        self.assertEqual(json.loads(payload['objectives_seed.json']), [])
        self.assertEqual(json.loads(payload['lib/solution-manual.json'])['pages'], [])
        for name in config['editable']:
            self.assertEqual(payload['workspace/manuscript/' + name],
                             (ROOT / 'starter/manuscript' / name).read_bytes())
        for name in ('assistant_store.py', 'refine_store.py', 'test_refine.py', 'folio_mcp.py', 'connector_store.py',
                     'paper_projects.py', 'paper_versions.py', 'lib/paper-project.ts',
                     'scripts/setup.py', 'requirements-connector.txt',
                     '.agents/skills/math-paper-writing/SKILL.md', 'PERSONAL_CONNECTIONS.md'):
            self.assertIn(name, payload)
        self.assertIn(b'workspace/', payload['.gitignore'])
        self.assertEqual({k for k in payload if k.startswith('workspace/')},
                         {'workspace/manuscript/' + name for name in [*config['editable'], '.folio.json']})

    def test_forbidden_files_and_credentials_rejected(self):
        for name in ('../escape', '.folio/settings.json', 'workspace/reviews/chat.md',
                     '.git/config', 'image.pdf', '._metadata'):
            with self.assertRaises(ValueError):
                validate_payload({name: b'neutral'})
        with self.assertRaises(ValueError):
            validate_payload({'README.md': b'sk-' + b'Z' * 30})

    def test_zip_manifest_permissions_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / 'share'
            result = package(output)
            with zipfile.ZipFile(result['archive']) as archive:
                self.assertIsNone(archive.testzip())
                manifest = archive.read('folio/SHA256SUMS').decode().splitlines()
                for line in manifest:
                    digest, path = line.split('  ', 1)
                    self.assertEqual(hashlib.sha256(archive.read('folio/' + path)).hexdigest(), digest)
                self.assertTrue(archive.getinfo('folio/Open Folio.command').external_attr >> 16 & 0o111)
            with self.assertRaises(ValueError):
                package(output)

    def test_archive_ships_starter_deck(self):
        with tempfile.TemporaryDirectory() as temp:
            result = package(Path(temp) / 'share')
            with zipfile.ZipFile(result['archive']) as archive:
                for name in ('starter/deck/main.tex', 'starter/deck/foliodeck.sty', 'starter/deck/foliofig.sty', 'starter/deck/foliocat.sty'):
                    self.assertEqual(archive.read('folio/' + name), (ROOT / name).read_bytes())
                for name in ('deck.py', 'lib/deck.ts', 'scripts/deck_draft.py', 'starter/deck/notes.md',
                             'lib/notes.ts', 'lib/notes.test.ts', 'lib/present.ts', 'lib/present.test.ts',
                             'lib/line-edits.ts', 'scripts/check_present.mjs'):
                    self.assertEqual(archive.read('folio/' + name), (ROOT / name).read_bytes())


if __name__ == '__main__':
    unittest.main()
